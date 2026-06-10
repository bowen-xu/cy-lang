"""MIR lowering helpers for the current built-in exception model."""

from __future__ import annotations

from contextlib import contextmanager
from collections.abc import Iterator

from cyc.exceptions import BUILTIN_EXCEPTIONS, exception_matches
from cyc.hir.class_layout import direct_nominal_base_names
from cyc.hir.nodes import (
    HirBreak,
    HirCall,
    HirContinue,
    HirNameRef,
    HirPrimitiveType,
    HirRaise,
    HirReturn,
    HirRefType,
    HirTry,
    HirVarDecl,
    HirUnresolvedType,
    HirUrefType,
    PrimitiveKind,
)
from cyc.mir.exception_abi import (
    ExceptionObjectSlots,
    ExceptionLoweringMode,
    ExceptionStateSlots,
    ExceptionStateValues,
    builtin_exception_type_id,
    except_binding_object_slots,
    exception_record_field,
    exception_record_value_type,
    exception_object_slots,
    exception_object_value_type,
    exception_state_object_slots,
    exception_state_value_field,
    exception_state_value_slot,
    exception_state_values,
    set_except_binding_state,
)
from cyc.mir.eh import (
    build_catch_cleanup_layout,
    MirBuildStrValueInstr,
    MirCatchClause,
    MirCatchCleanupLayout,
    MirCatchLandingSequence,
    MirEHRegion,
    MirEndCatchInstr,
    MirRethrowTerminator,
    MirThrowTerminator,
    build_try_catch_layout,
)
from cyc.mir.ir import MirInstr, MirOperand, MirVar, Opcode
from cyc.mir.scalar_slots import ScalarSlotLoweringMixin


class ExceptionLoweringMixin(ScalarSlotLoweringMixin):
    """Lower local ``try``/``except`` with built-in exception type matching."""

    def _init_exception_lowering_state(self) -> None:
        self._exc_state: ExceptionStateSlots | None = None
        self._try_stack: list[dict] = []
        self._except_exception_type_stack: list[MirVar] = []
        self._except_exception_payload_class_stack: list[str | None] = []
        self._except_exception_decl_stack: list[object | None] = []
        self._finally_pending_exception_stack: list[ExceptionStateSlots | None] = []
        self._zero_cost_eh_region_stack: list[MirEHRegion] = []
        self._zero_cost_catch_sequence_stack: list[MirCatchLandingSequence] = []
        self._zero_cost_catch_cleanup_stack: list[MirCatchCleanupLayout] = []

    def _lower_raise(self, stmt: HirRaise):
        self._emit_finally_override_exception_cleanup()
        if stmt.expr is None:
            self._lower_bare_raise()
            return
        if self._is_except_binding_reraise(stmt):
            self._lower_except_binding_reraise(stmt)
            return
        if self._is_exception_record_raise(stmt) and self._uses_zero_cost_exceptions():
            self._lower_zero_cost_exception_record_raise(stmt)
            return
        if not self._exc_state:
            self._emit_pending_destructors()
            thrown_object = self._build_zero_cost_raise_object(stmt) if self._uses_zero_cost_exceptions() else None
            unwind_label = self._active_zero_cost_unwind_label() if thrown_object is not None else None
            if unwind_label is not None:
                self._current_block.terminator = MirThrowTerminator(
                    exception_object=thrown_object.object,
                    unwind_label=unwind_label,
                )
                return
            self._current_block.terminator = MirInstr(
                opcode=Opcode.THROW if thrown_object is not None else Opcode.TRAP,
                lhs=MirOperand(kind="var", value=thrown_object.object) if thrown_object is not None else None,
            )
            return

        is_exception_record_raise = self._is_exception_record_raise(stmt)
        if is_exception_record_raise:
            self._lower_exception_record_raise(stmt)
        elif self._is_user_exception_object_raise(stmt):
            self._emit_active_caught_exception_payload_cleanup()
            self._lower_user_exception_object_raise(stmt)
        elif self._is_user_exception_raise(stmt):
            self._emit_active_caught_exception_payload_cleanup()
            self._lower_user_exception_raise(stmt)
        else:
            self._emit_active_caught_exception_payload_cleanup()
            self._store_exception_payload(self._exc_state, stmt)
        self._emit_exception_transfer(self._exc_state, emit_pending_destructors=True)

    def _is_stop_iteration_raise(self, stmt: HirRaise) -> bool:
        if stmt.expr is None:
            return False
        expr = stmt.expr
        if isinstance(expr, HirNameRef):
            return expr.name == "StopIteration"
        if isinstance(expr, HirCall) and isinstance(expr.callee, HirNameRef):
            return expr.callee.name == "StopIteration"
        return False

    def _raise_exception_name(self, stmt: HirRaise) -> str:
        expr = stmt.expr
        if isinstance(expr, HirNameRef):
            return expr.name
        if isinstance(expr, HirCall) and isinstance(expr.callee, HirNameRef):
            return expr.callee.name
        raise NotImplementedError("raise currently supports only built-in exception names")

    def _uses_zero_cost_exceptions(self) -> bool:
        current_func = getattr(self, "_current_func", None)
        return (
            current_func is not None
            and getattr(current_func, "exception_lowering_mode", None) == ExceptionLoweringMode.ZERO_COST
        )

    def _active_zero_cost_unwind_label(self) -> str | None:
        if not self._uses_zero_cost_exceptions():
            return None
        stack = getattr(self, "_zero_cost_eh_region_stack", None)
        if not stack:
            return None
        return self._zero_cost_region_unwind_label(stack[-1])

    def _outer_zero_cost_unwind_label(self) -> str | None:
        if not self._uses_zero_cost_exceptions():
            return None
        stack = getattr(self, "_zero_cost_eh_region_stack", None)
        if not stack or len(stack) < 2:
            return None
        return self._zero_cost_region_unwind_label(stack[-2])

    def _zero_cost_region_unwind_label(self, region) -> str | None:
        landing_pad = getattr(region, "landing_pad", None)
        if landing_pad is not None:
            return getattr(landing_pad, "label", None)
        if isinstance(region, dict):
            return region.get("unwind_label") or region.get("landing_label")
        return None

    def _active_zero_cost_catch_cleanup_label(self) -> str | None:
        if not self._uses_zero_cost_exceptions():
            return None
        stack = getattr(self, "_zero_cost_catch_cleanup_stack", None)
        if not stack:
            return None
        return stack[-1].landing_block.label

    @contextmanager
    def _zero_cost_eh_region(self, region: MirEHRegion) -> Iterator[MirEHRegion]:
        self._zero_cost_eh_region_stack.append(region)
        try:
            yield region
        finally:
            popped = self._zero_cost_eh_region_stack.pop()
            if popped is not region:
                raise RuntimeError("zero-cost EH region stack was unbalanced")

    def _build_zero_cost_builtin_exception_object(self, stmt: HirRaise) -> ExceptionObjectSlots:
        obj = MirVar(name="%throw_exc_obj", type=exception_object_value_type())
        self._current_func.locals.append(obj)
        self._current_block.instructions.append(MirInstr(opcode=Opcode.ALLOCA, dest=obj))
        slots = exception_object_slots(obj)
        self._bind_exception_object_field_slots(obj, slots)
        exception_name = self._raise_exception_name(stmt)
        self._store_active_exception_object(
            slots,
            exception_state_values(
                type_id=self._exception_type_id(exception_name),
                message=self._raise_message_value(stmt),
                payload=None,
                payload_class_name=None,
            ),
        )
        return slots

    def _build_zero_cost_raise_object(self, stmt: HirRaise) -> ExceptionObjectSlots | None:
        if self._is_user_exception_raise(stmt):
            return self._build_zero_cost_user_exception_object(stmt)
        return self._build_zero_cost_builtin_exception_object(stmt)

    def _build_zero_cost_user_exception_object(self, stmt: HirRaise) -> ExceptionObjectSlots:
        class_name, ctor, ctor_call = self._zero_cost_user_exception_raise_parts(stmt)
        args = self._lower_constructor_arg_exprs(ctor, ctor_call)
        obj_ref = self._current_func.new_var("exception_obj")
        obj_ref.type = HirRefType(inner=HirUnresolvedType(name=class_name))
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.NEW_OBJECT,
            dest=obj_ref,
            rhs=MirOperand(kind="const", value={
                "class_name": class_name,
                "args": args,
                "ctor": ctor,
                "ctor_exception": None,
            }),
        ))
        payload = self._current_func.new_var("exception_payload")
        payload.type = HirUrefType()
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.BITCAST,
            dest=payload,
            lhs=MirOperand(kind="var", value=obj_ref),
            rhs=MirOperand(kind="type", value=HirUrefType()),
        ))

        thrown_object = self._build_zero_cost_exception_object_from_values(
            exception_state_values(
                type_id=self._type_id(HirUnresolvedType(name=class_name)),
                message=None,
                payload=payload,
                payload_class_name=class_name,
            ),
            "throw_user_exc",
        )
        return thrown_object

    def _zero_cost_user_exception_raise_parts(self, stmt: HirRaise):
        expr = stmt.expr
        if isinstance(expr, HirCall) and isinstance(expr.callee, HirNameRef):
            class_name = expr.callee.name
            ctor = getattr(expr, "resolved_ctor", None)
            return class_name, ctor, expr
        if isinstance(expr, HirNameRef):
            class_name = expr.name
            ctor = getattr(expr, "_resolved_exception_ctor", None)
            return class_name, ctor, HirCall(callee=HirNameRef(name=class_name), args=[], kwargs={})
        raise NotImplementedError("zero-cost user exception raise requires class constructor call or class name")

    def _lower_try(self, stmt: HirTry):
        if self._try_supports_zero_cost_fast_path(stmt):
            self._lower_zero_cost_try(stmt)
            return
        self._lower_explicit_state_try(stmt)

    def _lower_explicit_state_try(self, stmt: HirTry):
        mf = self._current_func
        prev_exc_state = self._exc_state
        finally_body = getattr(stmt, "finally_body", [])

        current_exc_state = self._alloc_exception_state("exc_state")
        self._exc_state = current_exc_state
        after_except = mf.new_block("after_except")
        check_block = mf.new_block("try_check")
        finally_frame = {
            "body": finally_body,
            "check_label": check_block.label,
            "exc_state": prev_exc_state,
            "pending_exception_state": current_exc_state,
        } if finally_body else None

        self._try_stack.append({"check_label": check_block.label})
        if finally_frame is not None:
            self._finally_stack.append(finally_frame)
        self._enter_scope()
        try:
            for s in stmt.body:
                if self._current_block.terminator is not None:
                    break
                self._lower_stmt(s)
            self._leave_scope()
        finally:
            self._try_stack.pop()
        if self._current_block.terminator is None:
            self._current_block.terminator = MirInstr(
                opcode=Opcode.BR,
                lhs=MirOperand(kind="const", value=check_block.label),
            )

        self._current_block = check_block
        if stmt.except_clauses:
            self._emit_except_dispatch(stmt, current_exc_state, after_except, prev_exc_state)
        else:
            self._current_block.terminator = MirInstr(
                opcode=Opcode.BR,
                lhs=MirOperand(kind="const", value=after_except.label),
            )

        self._current_block = after_except
        if finally_frame is not None:
            self._emit_finally_body(finally_frame)
            self._finally_stack.pop()
        if not stmt.except_clauses:
            self._emit_try_finally_uncaught_propagation(current_exc_state, prev_exc_state)
        self._exc_state = prev_exc_state

    def _try_supports_zero_cost_fast_path(self, stmt: HirTry) -> bool:
        if getattr(self, "_current_func", None) is not None and not self._uses_zero_cost_exceptions():
            return False
        if not stmt.except_clauses:
            return False
        if getattr(stmt, "finally_body", None):
            return False
        for nested in self._walk_statements(stmt.body):
            if nested is stmt:
                continue
            if isinstance(nested, HirRaise):
                if not self._raise_supports_zero_cost_fast_path(nested):
                    return False
                continue
            if isinstance(nested, HirReturn):
                continue
            if isinstance(nested, (HirTry, HirBreak, HirContinue)):
                return False
        for caught_name, as_name, body in stmt.except_clauses:
            if caught_name not in BUILTIN_EXCEPTIONS and caught_name not in getattr(self, "_class_fields", {}):
                return False
            for nested in self._walk_statements(body):
                if isinstance(nested, HirRaise):
                    if nested.expr is None:
                        continue
                    if self._is_exception_record_raise(nested):
                        continue
                    if (
                        as_name
                        and isinstance(nested.expr, HirNameRef)
                        and nested.expr.name == as_name
                    ):
                        continue
                    return False
                if isinstance(nested, HirReturn):
                    if self._zero_cost_catch_return_is_supported(caught_name):
                        continue
                    return False
                if isinstance(nested, (HirTry, HirBreak, HirContinue)):
                    return False
                if isinstance(nested, HirVarDecl) and not self._type_supports_zero_cost_fast_path(
                    nested.type_annotation or nested.resolved_type
                ):
                    return False
        return True

    def _zero_cost_catch_return_is_supported(self, caught_name: str | None) -> bool:
        if caught_name not in BUILTIN_EXCEPTIONS:
            return False
        return not any(
            self._exception_class_matches(class_name, caught_name)
            for class_name in getattr(self, "_class_fields", {})
        )

    def _raise_supports_zero_cost_fast_path(self, stmt: HirRaise) -> bool:
        if self._is_exception_record_raise(stmt):
            return True
        if self._is_except_binding_reraise(stmt):
            return True
        if stmt.expr is None:
            return False
        expr = stmt.expr
        if isinstance(expr, HirNameRef):
            return expr.name in BUILTIN_EXCEPTIONS or self._is_zero_cost_user_exception_name_raise(expr)
        if isinstance(expr, HirCall) and isinstance(expr.callee, HirNameRef):
            return expr.callee.name in BUILTIN_EXCEPTIONS or self._is_zero_cost_user_exception_constructor_raise(expr)
        return False

    def _is_zero_cost_user_exception_name_raise(self, expr: HirNameRef) -> bool:
        if expr.name not in getattr(self, "_class_fields", {}):
            return False
        ctor = getattr(expr, "_resolved_exception_ctor", None)
        return self._zero_cost_user_exception_ctor_is_trivial(ctor)

    def _is_zero_cost_user_exception_constructor_raise(self, expr: HirCall) -> bool:
        if not isinstance(expr.callee, HirNameRef):
            return False
        if expr.callee.name not in getattr(self, "_class_fields", {}):
            return False
        if expr.kwargs:
            return False
        if not self._zero_cost_user_exception_ctor_is_trivial(getattr(expr, "resolved_ctor", None)):
            return False
        return True

    def _zero_cost_user_exception_ctor_is_trivial(self, ctor) -> bool:
        if ctor is None:
            return True
        for stmt in self._walk_statements(getattr(ctor, "body", [])):
            if isinstance(stmt, (HirRaise, HirTry, HirReturn, HirBreak, HirContinue)):
                return False
            for expr in self._stmt_expressions(stmt):
                if not self._zero_cost_expr_is_call_free(expr):
                    return False
        return True

    def _zero_cost_expr_is_call_free(self, expr) -> bool:
        return not any(isinstance(node, HirCall) for node in self._walk_expressions(expr))

    def _lower_zero_cost_try(self, stmt: HirTry) -> None:
        mf = self._current_func
        catch_names = tuple(f"{index}_{caught_name or 'all'}" for index, (caught_name, _, _) in enumerate(stmt.except_clauses))
        catch_labels = tuple(f"zero_try_catch_{name}" for name in catch_names)
        catches = self._zero_cost_catch_clauses(stmt.except_clauses, list(catch_labels))
        layout = build_try_catch_layout(
            mf,
            name_prefix="zero_try",
            catch_names=catch_names,
            catches=catches,
        )

        with self._zero_cost_eh_region(layout.region):
            self._enter_scope()
            try:
                for s in stmt.body:
                    if self._current_block.terminator is not None:
                        break
                    self._lower_stmt(s)
            finally:
                self._leave_scope()

        if self._current_block.terminator is None:
            self._current_block.terminator = MirInstr(
                opcode=Opcode.BR,
                lhs=MirOperand(kind="const", value=layout.after_block.label),
            )

        except_decls = getattr(stmt, "_except_decls", [])
        old_bindings: list[tuple[str, MirVar | None]] = []
        catch_cleanup = build_catch_cleanup_layout(mf, name_prefix="zero_try")
        for index, (catch_block, (caught_name, as_name, body)) in enumerate(zip(layout.catch_blocks, stmt.except_clauses)):
            self._current_block = catch_block
            except_decl = except_decls[index] if index < len(except_decls) else None
            if as_name:
                old_bindings.append((as_name, self._var_map.get(as_name)))
                self._bind_zero_cost_exception_record_as_name(
                    as_name,
                    except_decl,
                    layout.landing_sequence,
                )
            self._except_exception_type_stack.append(layout.landing_sequence)
            self._except_exception_payload_class_stack.append(None)
            self._except_exception_decl_stack.append(except_decl if as_name else None)
            self._zero_cost_catch_sequence_stack.append(layout.landing_sequence)
            self._zero_cost_catch_cleanup_stack.append(catch_cleanup)
            try:
                self._enter_scope()
                for s in body:
                    if self._current_block.terminator is not None:
                        break
                    self._lower_stmt(s)
                self._leave_scope()
            finally:
                self._except_exception_type_stack.pop()
                self._except_exception_payload_class_stack.pop()
                self._except_exception_decl_stack.pop()
                self._zero_cost_catch_sequence_stack.pop()
                self._zero_cost_catch_cleanup_stack.pop()
            if self._current_block.terminator is None:
                self._current_block.instructions.append(MirEndCatchInstr())
                self._current_block.terminator = MirInstr(
                    opcode=Opcode.BR,
                    lhs=MirOperand(kind="const", value=layout.after_block.label),
                )
            if as_name:
                name, old_binding = old_bindings.pop()
                if old_binding is None:
                    self._var_map.pop(name, None)
                else:
                    self._var_map[name] = old_binding

        self._current_block = layout.after_block

    def _bind_zero_cost_exception_record_as_name(self, as_name: str, except_decl, landing_sequence) -> None:
        caught_name = getattr(
            except_decl,
            "_except_caught_name",
            getattr(except_decl, "_except_exception_type_name", None),
        )
        if caught_name in getattr(self, "_class_fields", {}):
            self._bind_zero_cost_user_exception_as_name(
                as_name,
                except_decl,
                caught_name,
                landing_sequence,
            )
            return
        record_type = exception_record_value_type()
        alloc = MirVar(name=f"%{as_name}_addr", type=record_type)
        self._current_func.locals.append(alloc)
        self._current_block.instructions.append(MirInstr(opcode=Opcode.ALLOCA, dest=alloc))

        message_value = self._current_func.new_var(f"{as_name}_message")
        message_value.type = HirPrimitiveType(kind=PrimitiveKind.STR)
        self._current_block.instructions.append(MirBuildStrValueInstr(
            ptr=landing_sequence.message_ptr,
            length=landing_sequence.message_len,
            dest=message_value,
        ))
        message_slot = self._exception_record_field_slot(alloc, "message", f"{as_name}_record_message_slot")
        self._store_var(message_slot, message_value)

        type_slot = self._exception_record_field_slot(alloc, "type_id", f"{as_name}_record_type_slot")
        self._store_var_int64(type_slot, landing_sequence.type_id)

        payload_slot = self._exception_record_field_slot(alloc, "payload", f"{as_name}_record_payload_slot")
        self._store_var(payload_slot, landing_sequence.payload)

        self._var_map[as_name] = alloc
        if except_decl is not None:
            except_decl.resolved_type = record_type
            state_object = MirVar(name=f"%{as_name}_exc_obj", type=exception_object_value_type())
            self._current_func.locals.append(state_object)
            self._current_block.instructions.append(MirInstr(opcode=Opcode.ALLOCA, dest=state_object))
            state_slots = exception_object_slots(state_object)
            self._bind_exception_object_field_slots(state_object, state_slots)
            self._store_var_int64(state_slots.type_id, landing_sequence.type_id)
            self._store_var(state_slots.message, message_value)
            self._store_var(state_slots.payload, landing_sequence.payload)
            set_except_binding_state(except_decl, state_slots, payload_class_name=None)

    def _bind_zero_cost_user_exception_as_name(self, as_name: str, except_decl, caught_name: str, landing_sequence) -> None:
        ref_type = HirRefType(inner=HirUnresolvedType(name=caught_name))
        alloc = MirVar(name=f"%{as_name}_addr", type=ref_type)
        self._current_func.locals.append(alloc)
        self._current_block.instructions.append(MirInstr(opcode=Opcode.ALLOCA, dest=alloc))
        payload = self._current_func.new_var(f"{as_name}_payload_ref")
        payload.type = ref_type
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.BITCAST,
            dest=payload,
            lhs=MirOperand(kind="var", value=landing_sequence.payload),
            rhs=MirOperand(kind="type", value=ref_type),
        ))
        self._store_var(alloc, payload)
        self._var_map[as_name] = alloc
        if except_decl is not None:
            except_decl.resolved_type = ref_type
            state_object = MirVar(name=f"%{as_name}_exc_obj", type=exception_object_value_type())
            self._current_func.locals.append(state_object)
            self._current_block.instructions.append(MirInstr(opcode=Opcode.ALLOCA, dest=state_object))
            state_slots = exception_object_slots(state_object)
            self._bind_exception_object_field_slots(state_object, state_slots)
            self._store_var_int64(state_slots.type_id, landing_sequence.type_id)
            message_value = self._current_func.new_var(f"{as_name}_message")
            message_value.type = HirPrimitiveType(kind=PrimitiveKind.STR)
            self._current_block.instructions.append(MirBuildStrValueInstr(
                ptr=landing_sequence.message_ptr,
                length=landing_sequence.message_len,
                dest=message_value,
            ))
            self._store_var(state_slots.message, message_value)
            self._store_var(state_slots.payload, landing_sequence.payload)
            set_except_binding_state(except_decl, state_slots, payload_class_name=caught_name)

    def _emit_except_dispatch(
        self,
        stmt: HirTry,
        exc_state: ExceptionStateSlots,
        after_except,
        outer_exc_state: ExceptionStateSlots | None,
    ) -> None:
        no_exception_block = after_except
        dispatch_start = self._current_func.new_block("except_dispatch")
        flag_value = self._load_int64(exc_state.flag, "exc_flag_value")
        has_exception = self._current_func.new_var("has_exception")
        has_exception.type = HirPrimitiveType(kind=PrimitiveKind.BOOL)
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.CMP_NE,
            dest=has_exception,
            lhs=MirOperand(kind="var", value=flag_value),
            rhs=MirOperand(kind="const", value=0),
        ))
        self._current_block.terminator = MirInstr(
            opcode=Opcode.BR_COND,
            lhs=MirOperand(kind="var", value=has_exception),
            rhs=MirOperand(kind="const", value=(dispatch_start.label, no_exception_block.label)),
        )

        self._current_block = dispatch_start
        exc_type_value = self._load_int64(exception_state_value_slot(exc_state, "type_id"), "exc_type_value")
        except_blocks = [self._current_func.new_block(f"except_{exc_type_name}") for exc_type_name, _, _ in stmt.except_clauses]
        unmatched_block = self._current_func.new_block("except_unmatched")
        self._emit_except_type_checks(exc_type_value, stmt.except_clauses, except_blocks, unmatched_block)

        except_decls = getattr(stmt, "_except_decls", [])
        old_bindings: list[tuple[str, MirVar | None]] = []
        for index, (except_block, (_, as_name, body)) in enumerate(zip(except_blocks, stmt.except_clauses)):
            caught_name = stmt.except_clauses[index][0]
            self._current_block = except_block
            saved_exc_state = self._exc_state
            self._exc_state = outer_exc_state
            try:
                if as_name:
                    except_decl = except_decls[index] if index < len(except_decls) else None
                    old_bindings.append((as_name, self._var_map.get(as_name)))
                    self._bind_except_as_name(as_name, except_decl, exc_state, caught_name)
                self._except_exception_type_stack.append(exc_state)
                self._except_exception_payload_class_stack.append(None)
                self._except_exception_decl_stack.append(except_decl if as_name else None)
                try:
                    self._enter_scope()
                    for s in body:
                        if self._current_block.terminator is not None:
                            break
                        self._lower_stmt(s)
                    self._leave_scope()
                finally:
                    self._except_exception_type_stack.pop()
                    self._except_exception_payload_class_stack.pop()
                    self._except_exception_decl_stack.pop()
                if self._current_block.terminator is None:
                    self._emit_caught_exception_payload_cleanup(exc_state)
                    self._clear_exception_state(exc_state)
                    self._current_block.terminator = MirInstr(
                        opcode=Opcode.BR,
                        lhs=MirOperand(kind="const", value=after_except.label),
                    )
                if as_name:
                    name, old_binding = old_bindings.pop()
                    if old_binding is None:
                        self._var_map.pop(name, None)
                    else:
                        self._var_map[name] = old_binding
            finally:
                self._exc_state = saved_exc_state

        self._current_block = unmatched_block
        if outer_exc_state is not None:
            self._copy_exception_state(exc_state, outer_exc_state, "unmatched_exc", flag_name="outer_exc_on")
            self._emit_exception_transfer(outer_exc_state, emit_pending_destructors=True)
        else:
            self._emit_active_finally_bodies()
            if self._current_block.terminator is not None:
                return
            self._emit_exception_payload_cleanup_before_trap(exc_state)
            self._current_block.terminator = MirInstr(opcode=Opcode.TRAP)

    def _bind_except_as_name(
        self,
        as_name: str,
        except_decl,
        exc_state: ExceptionStateSlots,
        caught_name: str,
    ) -> None:
        if caught_name in getattr(self, "_class_fields", {}):
            self._bind_user_exception_as_name(as_name, except_decl, exc_state, caught_name)
            return
        self._bind_exception_record_as_name(as_name, except_decl, exc_state)

    def _bind_user_exception_as_name(
        self,
        as_name: str,
        except_decl,
        exc_state: ExceptionStateSlots,
        class_name: str,
    ) -> None:
        ref_type = HirRefType(inner=HirUnresolvedType(name=class_name))
        alloc = MirVar(name=f"%{as_name}_addr", type=ref_type)
        self._current_func.locals.append(alloc)
        self._current_block.instructions.append(MirInstr(opcode=Opcode.ALLOCA, dest=alloc))
        exc_payload_value = self._load_payload(exception_state_value_slot(exc_state, "payload"), f"{as_name}_payload_ref")
        exc_payload_value.type = ref_type
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.STORE,
            lhs=MirOperand(kind="var", value=exc_payload_value),
            rhs=MirOperand(kind="var", value=alloc),
        ))
        self._var_map[as_name] = alloc
        if except_decl is not None:
            except_decl.resolved_type = ref_type
            set_except_binding_state(except_decl, exc_state, payload_class_name=exc_state.payload_class_name)

    def _bind_exception_record_as_name(self, as_name: str, except_decl, exc_state: ExceptionStateSlots) -> None:
        record_type = exception_record_value_type()
        alloc = MirVar(name=f"%{as_name}_addr", type=record_type)
        self._current_func.locals.append(alloc)
        self._current_block.instructions.append(MirInstr(opcode=Opcode.ALLOCA, dest=alloc))
        exc_message_value = self._load_str(exception_state_value_slot(exc_state, "message"), f"{as_name}_message")
        message_slot = self._exception_record_field_slot(alloc, "message", f"{as_name}_record_message_slot")
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.STORE,
            lhs=MirOperand(kind="var", value=exc_message_value),
            rhs=MirOperand(kind="var", value=message_slot),
        ))
        exc_type_value = self._load_int64(exception_state_value_slot(exc_state, "type_id"), f"{as_name}_type_id")
        type_slot = self._exception_record_field_slot(alloc, "type_id", f"{as_name}_record_type_slot")
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.STORE,
            lhs=MirOperand(kind="var", value=exc_type_value),
            rhs=MirOperand(kind="var", value=type_slot),
        ))
        record_payload_slot = self._exception_record_field_slot(alloc, "payload", f"{as_name}_record_payload_slot")
        exc_payload_value = self._load_payload(exception_state_value_slot(exc_state, "payload"), f"{as_name}_payload")
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.STORE,
            lhs=MirOperand(kind="var", value=exc_payload_value),
            rhs=MirOperand(kind="var", value=record_payload_slot),
        ))
        self._var_map[as_name] = alloc
        if except_decl is not None:
            except_decl.resolved_type = record_type
            set_except_binding_state(except_decl, exc_state, payload_class_name=None)

    def _lower_bare_raise(self) -> None:
        if not self._except_exception_type_stack:
            raise TypeError("bare raise is only valid inside except")
        if self._uses_zero_cost_exceptions() and self._zero_cost_catch_sequence_stack:
            self._emit_zero_cost_current_exception_rethrow()
            return
        caught_state = self._except_exception_type_stack[-1]
        if self._exc_state is None:
            self._current_block.terminator = MirInstr(opcode=Opcode.TRAP)
            return

        self._copy_exception_state(caught_state, self._exc_state, "bare_raise_exc", flag_name="exc_on")
        self._emit_exception_transfer(self._exc_state, emit_pending_destructors=True)

    def _is_except_binding_reraise(self, stmt: HirRaise) -> bool:
        expr = stmt.expr
        return (
            isinstance(expr, HirNameRef)
            and getattr(getattr(expr, "resolved_def", None), "_except_exception_binding", False)
        )

    def _lower_except_binding_reraise(self, stmt: HirRaise) -> None:
        expr = stmt.expr
        except_decl = getattr(expr, "resolved_def", None)
        if except_decl is None or not getattr(except_decl, "_except_exception_binding", False):
            raise TypeError("raise except binding requires except exception binding")

        if (
            self._uses_zero_cost_exceptions()
            and self._zero_cost_catch_sequence_stack
            and self._active_except_binding_decl() is except_decl
        ):
            self._emit_zero_cost_current_exception_rethrow()
            return

        if self._active_except_binding_decl() is not except_decl:
            self._emit_active_caught_exception_payload_cleanup()

        binding_slots = except_binding_object_slots(except_decl)
        if binding_slots is None:
            raise TypeError("except binding is missing exception state slots")

        if self._exc_state is None:
            self._emit_exception_payload_cleanup_by_slots(
                binding_slots.payload,
                binding_slots.type_id,
                binding_slots.payload_class_name,
            )
            self._current_block.terminator = MirInstr(opcode=Opcode.TRAP)
            return

        self._copy_exception_object_slots_to_state(
            binding_slots,
            self._exc_state,
            "except_raise_exc",
            flag_name="exc_on",
        )
        self._emit_exception_transfer(self._exc_state, emit_pending_destructors=True)

    def _emit_zero_cost_current_exception_rethrow(self) -> None:
        unwind_label = self._outer_zero_cost_unwind_label()
        caught = self._zero_cost_catch_sequence_stack[-1].caught_exception
        self._current_block.terminator = MirRethrowTerminator(
            caught_exception=caught,
            unwind_label=unwind_label,
        )

    def _is_exception_record_raise(self, stmt: HirRaise) -> bool:
        return bool(getattr(stmt, "_raise_exception_record", False))

    def _lower_exception_record_raise(self, stmt: HirRaise) -> None:
        if self._uses_zero_cost_exceptions():
            self._lower_zero_cost_exception_record_raise(stmt)
            return
        if self._exc_state is None:
            self._current_block.terminator = MirInstr(opcode=Opcode.TRAP)
            return
        record_addr = self._lower_lvalue_addr(stmt.expr) if self._is_lowerable_lvalue_expr(stmt.expr) else self._lower_record_temp_addr(stmt.expr)
        record_values = self._load_exception_record_values(record_addr, "record_raise")
        payload_value = exception_state_value_field(record_values, "payload")
        if not isinstance(payload_value, MirVar):
            raise TypeError("ExceptionRecord payload field did not lower to a MIR value")
        self._emit_active_caught_exception_payload_cleanup_unless_payload(payload_value)
        self._store_exception_values(
            self._exc_state,
            record_values,
            flag_name="exc_on",
        )

    def _lower_zero_cost_exception_record_raise(self, stmt: HirRaise) -> None:
        record_addr = self._lower_lvalue_addr(stmt.expr) if self._is_lowerable_lvalue_expr(stmt.expr) else self._lower_record_temp_addr(stmt.expr)
        record_values = self._load_exception_record_values(record_addr, "record_raise")
        thrown_object = self._build_zero_cost_exception_object_from_values(record_values, "record_raise")
        unwind_label = self._active_zero_cost_unwind_label()
        if unwind_label is not None:
            self._current_block.terminator = MirThrowTerminator(
                exception_object=thrown_object.object,
                unwind_label=unwind_label,
            )
            return
        self._current_block.terminator = MirInstr(
            opcode=Opcode.THROW,
            lhs=MirOperand(kind="var", value=thrown_object.object),
        )

    def _build_zero_cost_exception_object_from_values(
        self,
        values: ExceptionStateValues,
        name: str,
    ) -> ExceptionObjectSlots:
        obj = MirVar(name=f"%{name}_exc_obj", type=exception_object_value_type())
        self._current_func.locals.append(obj)
        self._current_block.instructions.append(MirInstr(opcode=Opcode.ALLOCA, dest=obj))
        slots = exception_object_slots(obj)
        self._bind_exception_object_field_slots(obj, slots)
        self._store_active_exception_object(slots, values)
        return slots

    def _lower_record_temp_addr(self, expr) -> MirVar:
        value, _ = self._lower_expr(expr)
        slot = self._current_func.new_var("record_raise_tmp")
        slot.type = getattr(value, "type", exception_record_value_type())
        self._current_block.instructions.append(MirInstr(opcode=Opcode.ALLOCA, dest=slot))
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.STORE,
            lhs=MirOperand(kind="var", value=value),
            rhs=MirOperand(kind="var", value=slot),
        ))
        return slot

    def _exception_record_field_slot(self, record_addr: MirVar, field_name: str, name: str) -> MirVar:
        field = exception_record_field(field_name)
        if field is None:
            raise KeyError(f"Unknown ExceptionRecord field {field_name}")
        slot = self._current_func.new_var(name)
        slot.type = field.type
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.GEP,
            dest=slot,
            lhs=MirOperand(kind="var", value=record_addr),
            rhs=MirOperand(kind="const", value=field.index),
        ))
        return slot

    def _load_exception_record_field(self, record_addr: MirVar, field_name: str, name: str) -> MirVar:
        slot = self._exception_record_field_slot(record_addr, field_name, f"{name}_slot")
        field = exception_record_field(field_name)
        if field is None:
            raise KeyError(f"Unknown ExceptionRecord field {field_name}")
        value = self._current_func.new_var(name)
        value.type = field.type
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.LOAD,
            dest=value,
            lhs=MirOperand(kind="var", value=slot),
        ))
        return value

    def _load_exception_record_values(self, record_addr: MirVar, name: str) -> ExceptionStateValues:
        return exception_state_values(
            type_id=self._load_exception_record_field(record_addr, "type_id", f"{name}_type"),
            message=self._load_exception_record_field(record_addr, "message", f"{name}_message"),
            payload=self._load_exception_record_field(record_addr, "payload", f"{name}_payload"),
            payload_class_name=None,
        )

    def _active_except_binding_decl(self):
        if not self._except_exception_decl_stack:
            return None
        return self._except_exception_decl_stack[-1]

    def _emit_exception_check_after_call(self) -> None:
        if not self._exc_state or self._current_block.terminator is not None:
            return

        mf = self._current_func
        flag_value = self._load_int64(self._exc_state.flag, "call_exc_flag")
        has_exception = mf.new_var("call_has_exception")
        has_exception.type = HirPrimitiveType(kind=PrimitiveKind.BOOL)
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.CMP_NE,
            dest=has_exception,
            lhs=MirOperand(kind="var", value=flag_value),
            rhs=MirOperand(kind="const", value=0),
        ))

        normal_block = mf.new_block("call_no_exception")
        cleanup_block = mf.new_block("call_exception_cleanup")
        self._current_block.terminator = MirInstr(
            opcode=Opcode.BR_COND,
            lhs=MirOperand(kind="var", value=has_exception),
            rhs=MirOperand(kind="const", value=(cleanup_block.label, normal_block.label)),
        )

        self._current_block = cleanup_block
        self._emit_current_scope_cleanups_for_exception()
        self._emit_module_global_init_rollback()
        if self._current_block.terminator is None:
            self._emit_exception_transfer(self._exc_state)

        self._current_block = normal_block

    def _emit_current_scope_cleanups_for_exception(self) -> None:
        start = self._scope_stack[-1] if self._scope_stack else 0
        self._emit_cleanup_range(start, len(self._cleanup_vars))

    def _emit_try_finally_uncaught_propagation(
        self,
        exc_state: ExceptionStateSlots,
        outer_exc_state: ExceptionStateSlots | None,
    ) -> None:
        if self._current_block.terminator is not None:
            return
        mf = self._current_func
        flag_value = self._load_int64(exc_state.flag, "finally_exc_flag")
        has_exception = mf.new_var("finally_has_exception")
        has_exception.type = HirPrimitiveType(kind=PrimitiveKind.BOOL)
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.CMP_NE,
            dest=has_exception,
            lhs=MirOperand(kind="var", value=flag_value),
            rhs=MirOperand(kind="const", value=0),
        ))
        propagate_block = mf.new_block("finally_exception")
        normal_block = mf.new_block("finally_no_exception")
        self._current_block.terminator = MirInstr(
            opcode=Opcode.BR_COND,
            lhs=MirOperand(kind="var", value=has_exception),
            rhs=MirOperand(kind="const", value=(propagate_block.label, normal_block.label)),
        )

        self._current_block = propagate_block
        transfer_state = exc_state
        if outer_exc_state is not None:
            self._copy_exception_state(exc_state, outer_exc_state, "finally_exc", flag_name="outer_exc_on")
            transfer_state = outer_exc_state
        self._emit_exception_transfer(transfer_state, emit_pending_destructors=True)

        self._current_block = normal_block

    def _emit_exception_transfer(
        self,
        exc_state: ExceptionStateSlots,
        *,
        emit_pending_destructors: bool = False,
    ) -> None:
        target_check_label = self._try_stack[-1]["check_label"] if self._try_stack else None
        self._emit_active_finally_bodies(target_check_label=target_check_label)
        if self._current_block.terminator is not None:
            return
        if target_check_label is not None:
            self._current_block.terminator = MirInstr(
                opcode=Opcode.BR,
                lhs=MirOperand(kind="const", value=target_check_label),
            )
            return
        if emit_pending_destructors:
            self._emit_pending_destructors()
            if self._current_block.terminator is not None:
                return
        if exc_state.propagates_to_caller:
            self._current_block.terminator = self._default_exception_return()
        else:
            self._emit_exception_payload_cleanup_before_trap(exc_state)
            self._current_block.terminator = MirInstr(opcode=Opcode.TRAP)

    def _emit_except_type_checks(self, exc_type_value: MirVar, except_clauses, except_blocks, unmatched_block) -> None:
        for index, ((caught_name, _, _), except_block) in enumerate(zip(except_clauses, except_blocks)):
            if caught_name not in BUILTIN_EXCEPTIONS and caught_name not in getattr(self, "_class_fields", {}):
                raise NotImplementedError(f"except currently supports built-in exceptions or class exception types, got {caught_name}")
            next_block = self._current_func.new_block(f"except_check_{index + 1}") if index + 1 < len(except_blocks) else unmatched_block
            match_var = self._except_match_var(exc_type_value, caught_name)
            self._current_block.terminator = MirInstr(
                opcode=Opcode.BR_COND,
                lhs=MirOperand(kind="var", value=match_var),
                rhs=MirOperand(kind="const", value=(except_block.label, next_block.label)),
            )
            if index + 1 < len(except_blocks):
                self._current_block = next_block

    def _zero_cost_catch_clauses(self, except_clauses, catch_labels: list[str]) -> tuple[MirCatchClause, ...]:
        """Translate source-order ``except`` clauses into exact EH dispatch cases.

        The current zero-cost EH dispatch uses stable runtime type ids. Source
        ``except`` clauses may name an exception base class, so one source
        clause can expand to multiple exact ids that all jump to the same catch
        block. Once ``BaseException`` is reached it becomes a real catch-all and
        later source clauses are unreachable by language semantics.
        """

        catches: list[MirCatchClause] = []
        seen_type_ids: set[int] = set()
        for (caught_name, as_name, _), target_label in zip(except_clauses, catch_labels):
            if caught_name == "BaseException":
                catches.append(MirCatchClause(
                    type_name=None,
                    type_id=None,
                    target_label=target_label,
                    binding_name=as_name,
                ))
                break

            expanded = self._zero_cost_exact_catch_types(caught_name)
            for type_name, type_id in expanded:
                if type_id in seen_type_ids:
                    continue
                seen_type_ids.add(type_id)
                catches.append(MirCatchClause(
                    type_name=type_name,
                    type_id=type_id,
                    target_label=target_label,
                    binding_name=as_name,
                ))
        return tuple(catches)

    def _zero_cost_exact_catch_types(self, caught_name: str) -> list[tuple[str, int]]:
        if caught_name not in BUILTIN_EXCEPTIONS and caught_name not in getattr(self, "_class_fields", {}):
            raise NotImplementedError(
                f"except currently supports built-in exceptions or class exception types, got {caught_name}"
            )

        result: list[tuple[str, int]] = []
        for name in sorted(BUILTIN_EXCEPTIONS):
            if exception_matches(name, caught_name):
                result.append((name, self._exception_type_id(name)))
        for class_name in sorted(getattr(self, "_class_fields", {})):
            if self._exception_class_matches(class_name, caught_name):
                result.append((class_name, self._type_id(HirUnresolvedType(name=class_name))))
        return result

    def _except_match_var(self, exc_type_value: MirVar, caught_name: str) -> MirVar:
        if caught_name == "BaseException":
            match_var = self._current_func.new_var("except_is_base")
            match_var.type = HirPrimitiveType(kind=PrimitiveKind.BOOL)
            self._current_block.instructions.append(MirInstr(
                opcode=Opcode.CMP_NE,
                dest=match_var,
                lhs=MirOperand(kind="var", value=exc_type_value),
                rhs=MirOperand(kind="const", value=0),
            ))
            return match_var

        matching_ids = [
            self._exception_type_id(name)
            for name in BUILTIN_EXCEPTIONS
            if exception_matches(name, caught_name)
        ]
        matching_ids.extend(
            self._type_id(HirUnresolvedType(name=class_name))
            for class_name in getattr(self, "_class_fields", {})
            if self._exception_class_matches(class_name, caught_name)
        )
        if len(matching_ids) == 1:
            return self._compare_exception_type(exc_type_value, matching_ids[0])
        result = self._current_func.new_var("except_match")
        result.type = HirPrimitiveType(kind=PrimitiveKind.BOOL)
        result_slot = self._alloc_bool("except_match_addr")
        self._store_bool(result_slot, 0, "except_no")
        merge_block = self._current_func.new_block("except_match_merge")
        for index, type_id in enumerate(matching_ids):
            set_block = self._current_func.new_block(f"except_match_set_{index}")
            next_block = self._current_func.new_block(f"except_match_next_{index}") if index + 1 < len(matching_ids) else merge_block
            is_match = self._compare_exception_type(exc_type_value, type_id)
            self._current_block.terminator = MirInstr(
                opcode=Opcode.BR_COND,
                lhs=MirOperand(kind="var", value=is_match),
                rhs=MirOperand(kind="const", value=(set_block.label, next_block.label)),
            )
            self._current_block = set_block
            self._store_bool(result_slot, 1, "except_yes")
            self._current_block.terminator = MirInstr(
                opcode=Opcode.BR,
                lhs=MirOperand(kind="const", value=merge_block.label),
            )
            self._current_block = next_block
        self._current_block = merge_block
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.LOAD,
            dest=result,
            lhs=MirOperand(kind="var", value=result_slot),
        ))
        return result

    def _exception_class_matches(self, raised_class: str, caught_name: str) -> bool:
        if caught_name in getattr(self, "_class_fields", {}):
            return self._is_subclass_name(raised_class, caught_name)
        if caught_name not in BUILTIN_EXCEPTIONS:
            return False
        seen: set[str] = set()
        stack = [raised_class]
        while stack:
            class_name = stack.pop()
            if class_name in seen:
                continue
            seen.add(class_name)
            current = self._classes.get(class_name)
            if current is None:
                continue
            for base_name in direct_nominal_base_names(current):
                if base_name in self._classes:
                    stack.append(base_name)
                    continue
                if base_name in BUILTIN_EXCEPTIONS:
                    return exception_matches(base_name, caught_name)
        return False

    def _store_exception_payload(self, state: ExceptionStateSlots, stmt: HirRaise) -> None:
        message_var = self._raise_message_value(stmt)
        self._store_builtin_exception_state(state, self._raise_exception_name(stmt), message_var)

    def _load_payload(self, slot: MirVar, name: str) -> MirVar:
        value = self._current_func.new_var(name)
        value.type = HirUrefType()
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.LOAD,
            dest=value,
            lhs=MirOperand(kind="var", value=slot),
        ))
        return value

    def _emit_active_caught_exception_payload_cleanup(self) -> None:
        if self._uses_zero_cost_exceptions() and self._zero_cost_catch_sequence_stack:
            return
        if not self._except_exception_type_stack or not self._except_exception_payload_class_stack:
            return
        self._emit_caught_exception_payload_cleanup(
            self._except_exception_type_stack[-1],
            self._except_exception_payload_class_stack[-1],
        )

    def _emit_active_zero_cost_end_catch(self) -> None:
        if (
            not self._uses_zero_cost_exceptions()
            or not self._zero_cost_catch_sequence_stack
            or self._current_block.terminator is not None
        ):
            return
        self._current_block.instructions.append(MirEndCatchInstr())

    def _emit_active_caught_exception_payload_cleanup_unless_payload(self, payload_value: MirVar) -> None:
        if not self._except_exception_type_stack or not self._except_exception_payload_class_stack:
            return
        caught_state = self._except_exception_type_stack[-1]
        active_payload = self._load_payload(exception_state_value_slot(caught_state, "payload"), "active_exc_payload")
        same_payload = self._current_func.new_var("record_raise_same_payload")
        same_payload.type = HirPrimitiveType(kind=PrimitiveKind.BOOL)
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.CMP_EQ,
            dest=same_payload,
            lhs=MirOperand(kind="var", value=active_payload),
            rhs=MirOperand(kind="var", value=payload_value),
        ))
        cleanup_block = self._current_func.new_block("record_raise_old_payload_cleanup")
        keep_block = self._current_func.new_block("record_raise_old_payload_keep")
        self._current_block.terminator = MirInstr(
            opcode=Opcode.BR_COND,
            lhs=MirOperand(kind="var", value=same_payload),
            rhs=MirOperand(kind="const", value=(keep_block.label, cleanup_block.label)),
        )
        self._current_block = cleanup_block
        self._emit_caught_exception_payload_cleanup(
            caught_state,
            self._except_exception_payload_class_stack[-1],
        )
        if self._current_block.terminator is None:
            self._current_block.terminator = MirInstr(
                opcode=Opcode.BR,
                lhs=MirOperand(kind="const", value=keep_block.label),
            )
        self._current_block = keep_block

    def _emit_caught_exception_payload_cleanup(
        self,
        exc_state: ExceptionStateSlots,
        class_name: str | None = None,
    ) -> None:
        self._emit_exception_object_payload_cleanup(
            exception_state_object_slots(exc_state),
            class_name,
        )

    def _emit_exception_object_payload_cleanup(
        self,
        slots: ExceptionObjectSlots,
        class_name: str | None = None,
    ) -> None:
        self._emit_exception_payload_cleanup_by_slots(slots.payload, slots.type_id, class_name)

    def _emit_exception_payload_cleanup_by_slots(
        self,
        payload_slot: MirVar,
        type_slot: MirVar,
        class_name: str | None = None,
    ) -> None:
        if class_name is not None:
            self._emit_exception_payload_slot_cleanup(payload_slot, class_name)
            return
        self._emit_exception_payload_dynamic_cleanup(payload_slot, type_slot)

    def _emit_exception_payload_dynamic_cleanup(self, payload_slot: MirVar, type_slot: MirVar) -> None:
        class_names = self._exception_payload_class_names()
        if not class_names:
            return

        exc_type_value = self._load_int64(type_slot, "payload_cleanup_type")
        merge_block = self._current_func.new_block("payload_cleanup_done")
        for index, class_name in enumerate(class_names):
            cleanup_block = self._current_func.new_block(f"payload_cleanup_{class_name}")
            next_block = (
                self._current_func.new_block(f"payload_cleanup_next_{index}")
                if index + 1 < len(class_names)
                else merge_block
            )
            is_match = self._compare_exception_type(
                exc_type_value,
                self._type_id(HirUnresolvedType(name=class_name)),
            )
            self._current_block.terminator = MirInstr(
                opcode=Opcode.BR_COND,
                lhs=MirOperand(kind="var", value=is_match),
                rhs=MirOperand(kind="const", value=(cleanup_block.label, next_block.label)),
            )

            self._current_block = cleanup_block
            self._emit_exception_payload_slot_cleanup(payload_slot, class_name)
            self._current_block.terminator = MirInstr(
                opcode=Opcode.BR,
                lhs=MirOperand(kind="const", value=merge_block.label),
            )
            self._current_block = next_block

        self._current_block = merge_block

    def _exception_payload_class_names(self) -> list[str]:
        return [
            class_name
            for class_name in getattr(self, "_class_fields", {})
            if self._exception_class_matches(class_name, "BaseException")
        ]

    def _emit_exception_payload_slot_cleanup(self, payload_slot: MirVar, class_name: str | None) -> None:
        if class_name is None:
            return
        payload = self._load_payload(payload_slot, "caught_exc_payload")
        payload.type = HirRefType(inner=HirUnresolvedType(name=class_name))
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.DELETE_OBJECT,
            lhs=MirOperand(kind="var", value=payload),
            rhs=MirOperand(kind="const", value={"class_name": class_name}),
        ))

    def _caught_payload_class_name(self, caught_name: str) -> str | None:
        if caught_name in getattr(self, "_class_fields", {}):
            return caught_name
        return None

    def _emit_exception_payload_cleanup_before_trap(self, exc_state: ExceptionStateSlots) -> None:
        self._emit_caught_exception_payload_cleanup(exc_state)

    def _clear_exception_state(self, exc_state: ExceptionStateSlots) -> None:
        self._store_inactive_exception_state(exc_state)

    def _copy_exception_state(
        self,
        source: ExceptionStateSlots,
        target: ExceptionStateSlots,
        name: str,
        *,
        flag_name: str = "exc_on",
    ) -> None:
        self._store_exception_values(
            target,
            self._load_exception_state_values(source, name),
            flag_name=flag_name,
        )

    def _copy_exception_object_slots_to_state(
        self,
        source: ExceptionObjectSlots,
        target: ExceptionStateSlots,
        name: str,
        *,
        flag_name: str = "exc_on",
    ) -> None:
        self._store_exception_values(
            target,
            self._load_exception_values_from_slots(
                source.type_id,
                source.message,
                source.payload,
                name,
                payload_class_name=source.payload_class_name,
            ),
            flag_name=flag_name,
        )

    def _load_exception_state_values(
        self,
        source: ExceptionStateSlots,
        name: str,
    ) -> ExceptionStateValues:
        return self._load_exception_object_values(exception_state_object_slots(source), name)

    def _load_exception_object_values(
        self,
        source: ExceptionObjectSlots,
        name: str,
    ) -> ExceptionStateValues:
        return self._load_exception_values_from_slots(
            source.type_id,
            source.message,
            source.payload,
            name,
            payload_class_name=source.payload_class_name,
        )

    def _load_exception_values_from_slots(
        self,
        type_slot: MirVar,
        message_slot: MirVar,
        payload_slot: MirVar,
        name: str,
        *,
        payload_class_name: str | None,
    ) -> ExceptionStateValues:
        return exception_state_values(
            type_id=self._load_int64(type_slot, f"{name}_type"),
            message=self._load_str(message_slot, f"{name}_message"),
            payload=self._load_payload(payload_slot, f"{name}_payload"),
            payload_class_name=payload_class_name,
        )

    def _store_exception_values(
        self,
        target: ExceptionStateSlots,
        values: ExceptionStateValues,
        *,
        flag_name: str = "exc_on",
    ) -> None:
        self._store_active_exception_state(
            target,
            values,
            flag_name=flag_name,
        )

    def _store_builtin_exception_state(
        self,
        target: ExceptionStateSlots,
        exception_name: str,
        message_value: MirVar | None,
    ) -> None:
        self._store_active_exception_state(
            target,
            exception_state_values(
                type_id=self._exception_type_id(exception_name),
                message=message_value,
                payload=None,
                payload_class_name=None,
            ),
        )

    def _store_user_exception_object_state(
        self,
        target: ExceptionStateSlots,
        class_name: str,
        payload_value: MirVar,
    ) -> None:
        self._store_active_exception_state(
            target,
            exception_state_values(
                type_id=self._type_id(HirUnresolvedType(name=class_name)),
                message=None,
                payload=payload_value,
                payload_class_name=class_name,
            ),
        )

    def _store_active_exception_state(
        self,
        target: ExceptionStateSlots,
        values: ExceptionStateValues,
        *,
        flag_name: str = "exc_on",
        type_name: str = "exc_type_value",
        message_name: str = "exc_message_empty",
    ) -> None:
        self._store_int64(target.flag, 1, flag_name)
        self._store_active_exception_object(
            exception_state_object_slots(target),
            values,
            type_name=type_name,
            message_name=message_name,
        )
        target.payload_class_name = exception_state_value_field(values, "payload_class_name")

    def _store_active_exception_object(
        self,
        target: ExceptionObjectSlots,
        values: ExceptionStateValues,
        *,
        type_name: str = "exc_type_value",
        message_name: str = "exc_message_empty",
    ) -> None:
        type_id_value = exception_state_value_field(values, "type_id")
        message_value = exception_state_value_field(values, "message")
        payload_value = exception_state_value_field(values, "payload")
        if isinstance(type_id_value, MirVar):
            self._store_var_int64(target.type_id, type_id_value)
        else:
            self._store_int64(target.type_id, type_id_value, type_name)
        if message_value is None:
            self._store_empty_str(target.message, message_name)
        else:
            self._store_var(target.message, message_value)
        if payload_value is None:
            self._store_null_payload(target.payload)
        else:
            self._store_var(target.payload, payload_value)

    def _store_inactive_exception_state(
        self,
        target: ExceptionStateSlots,
        *,
        flag_name: str = "exc_off",
        type_name: str = "exc_type_none",
        message_name: str = "exc_message_empty",
    ) -> None:
        self._store_int64(target.flag, 0, flag_name)
        self._store_inactive_exception_object(
            exception_state_object_slots(target),
            type_name=type_name,
            message_name=message_name,
        )
        target.payload_class_name = None

    def _store_inactive_exception_object(
        self,
        target: ExceptionObjectSlots,
        *,
        type_name: str = "exc_type_none",
        message_name: str = "exc_message_empty",
    ) -> None:
        self._store_int64(target.type_id, 0, type_name)
        self._store_empty_str(target.message, message_name)
        self._store_null_payload(target.payload)

    def _emit_finally_override_exception_cleanup(self) -> None:
        if not self._finally_pending_exception_stack or self._current_block.terminator is not None:
            return
        exc_state = self._finally_pending_exception_stack[-1]
        if exc_state is None:
            return

        flag_value = self._load_int64(exc_state.flag, "finally_override_exc_flag")
        has_exception = self._current_func.new_var("finally_override_has_exception")
        has_exception.type = HirPrimitiveType(kind=PrimitiveKind.BOOL)
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.CMP_NE,
            dest=has_exception,
            lhs=MirOperand(kind="var", value=flag_value),
            rhs=MirOperand(kind="const", value=0),
        ))
        cleanup_block = self._current_func.new_block("finally_override_payload_cleanup")
        done_block = self._current_func.new_block("finally_override_payload_done")
        self._current_block.terminator = MirInstr(
            opcode=Opcode.BR_COND,
            lhs=MirOperand(kind="var", value=has_exception),
            rhs=MirOperand(kind="const", value=(cleanup_block.label, done_block.label)),
        )

        self._current_block = cleanup_block
        self._emit_caught_exception_payload_cleanup(exc_state)
        self._clear_exception_state(exc_state)
        if self._current_block.terminator is None:
            self._current_block.terminator = MirInstr(
                opcode=Opcode.BR,
                lhs=MirOperand(kind="const", value=done_block.label),
            )
        self._current_block = done_block

    def _raise_message_value(self, stmt: HirRaise) -> MirVar | None:
        expr = stmt.expr
        if not isinstance(expr, HirCall) or not isinstance(expr.callee, HirNameRef) or not expr.args:
            return None
        message, _ = self._lower_expr(expr.args[0])
        return message

    def _is_user_exception_raise(self, stmt: HirRaise) -> bool:
        expr = stmt.expr
        if (
            isinstance(expr, HirCall)
            and isinstance(expr.callee, HirNameRef)
            and expr.callee.name not in BUILTIN_EXCEPTIONS
            and expr.callee.name in getattr(self, "_class_fields", {})
        ):
            return True
        return (
            isinstance(expr, HirNameRef)
            and expr.name not in BUILTIN_EXCEPTIONS
            and expr.name in getattr(self, "_class_fields", {})
        )

    def _is_user_exception_object_raise(self, stmt: HirRaise) -> bool:
        return getattr(stmt, "_raise_object_class_name", None) is not None

    def _lower_user_exception_object_raise(self, stmt: HirRaise) -> None:
        class_name = getattr(stmt, "_raise_object_class_name", None)
        mode = getattr(stmt, "_raise_object_mode", None)
        if class_name is None or mode not in {"ref", "value", "cref"}:
            raise TypeError("user exception object raise is missing lowering metadata")
        if mode == "ref":
            obj, _ = self._lower_expr(stmt.expr)
        else:
            obj = self._current_func.new_var("exception_obj")
            obj.type = HirRefType(inner=HirUnresolvedType(name=class_name))
            source = self._raise_cref_value_source(stmt) if mode == "cref" else self._raise_value_source(stmt)
            self._current_block.instructions.append(MirInstr(
                opcode=Opcode.NEW_OBJECT,
                dest=obj,
                rhs=MirOperand(kind="const", value={
                    "class_name": class_name,
                    "copy_from": source,
                    "ctor": None,
                    "ctor_exception": None,
                }),
            ))
        obj.type = HirRefType(inner=HirUnresolvedType(name=class_name))
        self._store_user_exception_object_state(self._exc_state, class_name, obj)

    def _raise_value_source(self, stmt: HirRaise) -> MirVar:
        if self._is_lowerable_lvalue_expr(stmt.expr):
            source = self._lower_lvalue_addr(stmt.expr)
            if isinstance(stmt.expr, HirNameRef):
                self._discard_class_cleanup_for_name(stmt.expr.name)
            else:
                self._discard_class_cleanup_for_var(source)
            return source
        source, _ = self._lower_expr(stmt.expr)
        self._discard_class_cleanup_for_var(source)
        return source

    def _raise_cref_value_source(self, stmt: HirRaise) -> MirVar:
        source_ref, _ = self._lower_expr(stmt.expr)
        return source_ref

    def _lower_user_exception_raise(self, stmt: HirRaise) -> None:
        expr = stmt.expr
        if isinstance(expr, HirCall) and isinstance(expr.callee, HirNameRef):
            class_name = expr.callee.name
            ctor = getattr(expr, "resolved_ctor", None)
            ctor_call = expr
        elif isinstance(expr, HirNameRef):
            class_name = expr.name
            ctor = getattr(expr, "_resolved_exception_ctor", None)
            ctor_call = HirCall(callee=HirNameRef(name=class_name), args=[], kwargs={})
        else:
            raise NotImplementedError("user exception raise requires class constructor call or class name")
        args = self._lower_constructor_arg_exprs(ctor, ctor_call)
        obj = self._current_func.new_var("exception_obj")
        obj.type = HirRefType(inner=HirUnresolvedType(name=class_name))
        ctor_exception = self._constructor_exception_meta(ctor, self._constructor_name(class_name, ctor))
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.NEW_OBJECT,
            dest=obj,
            rhs=MirOperand(kind="const", value={
                "class_name": class_name,
                "args": args,
                "ctor": ctor,
                "ctor_exception": ctor_exception,
            }),
        ))
        if ctor_exception:
            self._emit_exception_check_after_call()
            if self._current_block.terminator is not None:
                return
        self._store_user_exception_object_state(self._exc_state, class_name, obj)

    def _compare_exception_type(self, exc_type_value: MirVar, expected_type_id: int) -> MirVar:
        match_var = self._current_func.new_var("except_is_type")
        match_var.type = HirPrimitiveType(kind=PrimitiveKind.BOOL)
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.CMP_EQ,
            dest=match_var,
            lhs=MirOperand(kind="var", value=exc_type_value),
            rhs=MirOperand(kind="const", value=expected_type_id),
        ))
        return match_var

    def _exception_type_id(self, name: str) -> int:
        return builtin_exception_type_id(self._type_id, name)

    def _default_exception_return(self) -> MirInstr:
        return_type = getattr(self._current_func, "return_type", None)
        if return_type is None:
            return MirInstr(opcode=Opcode.RET_VOID)
        default_value = self._zero_value(self._current_func, return_type)
        return MirInstr(
            opcode=Opcode.RET,
            lhs=MirOperand(kind="var", value=default_value),
        )
