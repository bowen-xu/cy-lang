"""Exception lowering 的 zero_cost_lowering 职责分片 3。"""

from __future__ import annotations

__all__: list[str] = []

from cyc.hir.nodes import HirVarDecl
from cyc.mir.exceptions import (
    HirNameRef,
    HirPrimitiveType,
    HirRaise,
    HirRefType,
    HirTry,
    HirUnresolvedType,
    MirBuildStrValueInstr,
    MirFunction,
    MirInstr,
    MirOperand,
    MirRethrowTerminator,
    MirVar,
    Opcode,
    PrimitiveKind,
    build_try_catch_layout,
    exception_object_slots,
    exception_object_value_type,
    exception_record_value_type,
)

class _ExceptionLoweringZeroCostLowering03:
    """封装 zero_cost_lowering 相关的 zero-cost EH 行为。"""

    def _lower_zero_cost_try(self, stmt: HirTry) -> None:
        mf = self._current_func
        catch_names = tuple(f"{index}_{caught_name or 'all'}" for index, (caught_name, _, _) in enumerate(stmt.except_clauses))
        name_prefix = self._zero_cost_try_layout_name_prefix(mf, catch_names)
        catch_labels = tuple(f"{name_prefix}_catch_{name}" for name in catch_names)
        catches = self._zero_cost_catch_clauses(stmt.except_clauses, list(catch_labels))
        body_effect = self._zero_cost_try_body_effect_summary(
            stmt,
            self._current_func,
            **self._clean_callable_context_from_var_map(),
        )
        thrown_names = self._legacy_thrown_names_from_summary(body_effect)
        layout = build_try_catch_layout(
            mf,
            name_prefix=name_prefix,
            catch_names=catch_names,
            catches=catches,
        )
        outer_cleanup_vars = list(self._cleanup_vars)
        transferred_cleanup_names: set[str] = set()
        catch_cleanup_label = self._active_zero_cost_catch_cleanup_label()
        if catch_cleanup_label is not None:
            layout.unmatched_block.terminator = MirRethrowTerminator(
                caught_exception=layout.landing_sequence.caught_exception,
                unwind_label=catch_cleanup_label,
            )
        else:
            outer_unwind_label = self._active_zero_cost_unwind_label()
            if outer_unwind_label is not None:
                layout.unmatched_block.terminator = MirRethrowTerminator(
                    caught_exception=layout.landing_sequence.caught_exception,
                    unwind_label=outer_unwind_label,
                )

        def lower_try_body() -> None:
            self._enter_scope()
            try:
                for s in stmt.body:
                    if self._current_block.terminator is not None:
                        break
                    self._lower_stmt(s)
            finally:
                self._leave_scope()

        self._zero_cost_try_transferred_class_cleanup_stack.append(transferred_cleanup_names)
        try:
            with self._zero_cost_eh_region(layout.region):
                if self._zero_cost_catch_cleanup_stack:
                    with self._without_zero_cost_catch_body_consumption():
                        lower_try_body()
                else:
                    lower_try_body()
        finally:
            self._zero_cost_try_transferred_class_cleanup_stack.pop()

        if self._current_block.terminator is None:
            self._current_block.terminator = MirInstr(
                opcode=Opcode.BR,
                lhs=MirOperand(kind="const", value=layout.after_block.label),
            )
        self._cleanup_vars = list(outer_cleanup_vars)

        except_decls = getattr(stmt, "_except_decls", [])
        old_bindings: list[tuple[str, MirVar | None]] = []
        for index, (catch_block, (caught_name, as_name, body)) in enumerate(zip(layout.catch_blocks, stmt.except_clauses)):
            self._current_block = catch_block
            self._cleanup_vars = [
                entry
                for entry in outer_cleanup_vars
                if not (entry[0] == "class" and entry[1] in transferred_cleanup_names)
            ]
            except_decl = except_decls[index] if index < len(except_decls) else None
            cleanup_class_name = self._zero_cost_catch_cleanup_class_name(caught_name, thrown_names)
            catch_cleanup = self._build_zero_cost_catch_cleanup_layout(
                cleanup_class_name,
                layout.landing_sequence,
                name_prefix=f"zero_try_{index}",
            )
            if as_name:
                old_bindings.append((as_name, self._var_map.get(as_name)))
                self._bind_zero_cost_exception_record_as_name(
                    as_name,
                    except_decl,
                    layout.landing_sequence,
                )
            self._except_exception_type_stack.append(layout.landing_sequence)
            self._except_exception_payload_class_stack.append(
                cleanup_class_name
            )
            self._except_exception_decl_stack.append(except_decl if as_name else None)
            self._except_record_view_alias_stack.append(
                self._except_binding_record_view_alias_info(
                    as_name,
                    body,
                    payload_field_allowed=self._zero_cost_payload_field_allowed_for_catch_binding(
                        caught_name,
                        as_name,
                        body,
                        thrown_names,
                    ),
                    direct_alias_payload_field_allowed=True,
                )[0]
                if as_name
                else set()
            )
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
                self._except_record_view_alias_stack.pop()
                self._zero_cost_catch_sequence_stack.pop()
                self._zero_cost_catch_cleanup_stack.pop()
            if self._current_block.terminator is None:
                self._emit_zero_cost_catch_consumed_cleanup(
                    cleanup_class_name,
                    layout.landing_sequence,
                )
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
            self._cleanup_vars = list(outer_cleanup_vars)

        self._current_block = layout.after_block
        self._cleanup_vars = list(outer_cleanup_vars)

    def _zero_cost_try_layout_name_prefix(self, mf: MirFunction, catch_names: tuple[str, ...]) -> str:
        base = "zero_try"
        if not any(f"{base}_catch_{name}" in mf.blocks for name in catch_names):
            return base
        candidate = base
        index = 1
        while any(f"{candidate}_catch_{name}" in mf.blocks for name in catch_names):
            candidate = f"{base}_{index}"
            index += 1
        return candidate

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
            self._bind_exception_slots(
                except_decl,
                state_slots,
                payload_class_name=None,
            )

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
            self._bind_exception_slots(
                except_decl,
                state_slots,
                payload_class_name=caught_name,
            )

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
            and isinstance(expr.resolved_def, HirVarDecl)
            and expr.resolved_def.is_exception_binding
        )

    def _is_current_except_record_view_alias_reraise(self, stmt: HirRaise) -> bool:
        if not self._uses_zero_cost_exceptions() or not self._zero_cost_catch_sequence_stack:
            return False
        if not self._except_record_view_alias_stack:
            return False
        expr = stmt.expr
        return isinstance(expr, HirNameRef) and expr.name in self._except_record_view_alias_stack[-1]
