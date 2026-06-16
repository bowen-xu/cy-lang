"""MIR lowering helpers for the current built-in exception model."""

from __future__ import annotations

from contextlib import contextmanager
from collections.abc import Iterator
from enum import Enum

from cyc.exceptions import BUILTIN_EXCEPTIONS, exception_matches
from cyc.hir.class_layout import direct_nominal_base_names
from cyc.hir.nodes import (
    HirAssign,
    HirAttr,
    HirBinOp,
    HirBreak,
    HirCall,
    HirContinue,
    HirExpression,
    HirFor,
    HirFuncType,
    HirFunction,
    HirIf,
    HirIsinstance,
    HirLiteral,
    HirDictType,
    HirListType,
    HirMatch,
    HirNameRef,
    HirNewExpr,
    HirPrimitiveType,
    HirRaise,
    HirReturn,
    HirRefType,
    HirSetType,
    HirTry,
    HirTypeExpr,
    HirTupleType,
    HirVarDecl,
    HirVrefType,
    HirWhile,
    HirUnresolvedType,
    HirUrefType,
    PrimitiveKind,
)
from cyc.hir.traversal import direct_hir_children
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
    function_uses_exception_abi,
    set_except_binding_state,
)
from cyc.mir.eh import (
    DEFAULT_EH_PERSONALITY,
    MirBeginCatchInstr,
    MirBuildStrValueInstr,
    MirCatchClause,
    MirCatchCleanupLayout,
    MirCatchLandingSequence,
    MirCaughtExceptionField,
    MirCaughtExceptionFieldInstr,
    MirEHRegion,
    MirEndCatchInstr,
    MirLandingPad,
    MirResumeTerminator,
    MirRethrowTerminator,
    MirThrowTerminator,
    build_try_catch_layout,
)
from cyc.mir.ir import MirFunction, MirInstr, MirOperand, MirVar, Opcode
from cyc.mir.scalar_slots import ScalarSlotLoweringMixin


_ZERO_COST_DYNAMIC_PAYLOAD_CLEANUP = "__cy_dynamic_payload_cleanup__"
_ZERO_COST_RECORD_ONLY_BINDING_FIELDS = frozenset({"message", "type_id"})


class _ExceptBindingUseKind(Enum):
    UNUSED = "unused"
    ZERO_COST_RECORD_VIEW = "zero_cost_record_view"
    PAYLOAD_FIELD = "payload_field"
    DYNAMIC_PAYLOAD = "dynamic_payload"


class ExceptionLoweringMixin(ScalarSlotLoweringMixin):
    """Lower local ``try``/``except`` with built-in exception type matching."""

    def _init_exception_lowering_state(self) -> None:
        self._exc_state: ExceptionStateSlots | None = None
        self._try_stack: list[dict] = []
        self._except_exception_type_stack: list[MirVar] = []
        self._except_exception_payload_class_stack: list[str | None] = []
        self._except_exception_decl_stack: list[object | None] = []
        self._except_record_view_alias_stack: list[set[str]] = []
        self._finally_pending_exception_stack: list[ExceptionStateSlots | None] = []
        self._zero_cost_finally_pending_exception_stack: list[MirCatchLandingSequence | None] = []
        self._zero_cost_eh_region_stack: list[MirEHRegion] = []
        self._zero_cost_catch_sequence_stack: list[MirCatchLandingSequence] = []
        self._zero_cost_catch_cleanup_stack: list[MirCatchCleanupLayout] = []
        self._suppress_zero_cost_catch_body_consumption = False

    def _lower_raise(self, stmt: HirRaise):
        self._emit_finally_override_exception_cleanup()
        self._emit_zero_cost_finally_override_exception_cleanup()
        if stmt.expr is None:
            self._lower_bare_raise()
            return
        if self._is_except_binding_reraise(stmt):
            self._lower_except_binding_reraise(stmt)
            return
        if self._is_current_except_record_view_alias_reraise(stmt):
            self._emit_zero_cost_current_exception_rethrow()
            return
        if self._is_exception_record_raise(stmt) and self._uses_zero_cost_exceptions():
            self._lower_zero_cost_exception_record_raise(stmt)
            return
        if self._is_user_exception_object_raise(stmt) and self._uses_zero_cost_exceptions() and self._zero_cost_catch_sequence_stack:
            self._lower_zero_cost_user_exception_object_reraise(stmt)
            return
        if (
            self._uses_zero_cost_exceptions()
            and self._zero_cost_catch_sequence_stack
            and not self._suppress_zero_cost_catch_body_consumption
            and self._zero_cost_catch_new_exception_raise_supported(
                stmt,
                current_func=self._current_func,
            )
        ):
            self._lower_zero_cost_catch_new_exception_raise(stmt)
            return
        if not self._exc_state:
            active_unwind_label = self._active_zero_cost_unwind_label()
            can_use_cold_helper = (
                active_unwind_label is None
                and self._should_use_zero_cost_builtin_cold_throw_helper(stmt)
                and not self._cleanup_vars
                and not self._constructor_cleanup_has_initialized_fields()
            )
            if can_use_cold_helper:
                helper = self._zero_cost_builtin_cold_throw_helper(stmt)
                self._current_block.terminator = MirInstr(
                    opcode=Opcode.CALL_NORETURN,
                    lhs=MirOperand(kind="const", value=helper),
                    rhs=MirOperand(kind="const", value=[]),
                )
                return
            thrown_object = self._build_zero_cost_raise_object(stmt) if self._uses_zero_cost_exceptions() else None
            if active_unwind_label is None:
                self._emit_pending_destructors()
                self._emit_constructor_initialized_fields_cleanup()
            else:
                self._emit_current_scope_cleanups_for_exception()
            unwind_label = active_unwind_label if thrown_object is not None else None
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
        if self._explicit_catch_new_exception_can_store_before_cleanup(stmt):
            if self._is_user_exception_raise(stmt):
                self._lower_user_exception_raise(stmt)
            else:
                self._store_exception_payload(self._exc_state, stmt)
            self._emit_active_caught_exception_payload_cleanup()
            self._emit_exception_transfer(self._exc_state, emit_pending_destructors=True)
            return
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

    def _uses_zero_cost_exceptions(self, func: HirFunction | None = None) -> bool:
        current_func = func or getattr(self, "_current_func", None)
        if isinstance(current_func, HirFunction):
            if id(current_func) in getattr(self, "_zero_cost_support_stack", set()):
                return True
            return self._function_exception_lowering_mode(current_func) == ExceptionLoweringMode.ZERO_COST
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
        if self._current_block.zero_cost_finally_exception_consumed:
            if len(stack) < 2:
                return None
            return self._zero_cost_region_unwind_label(stack[-2])
        return self._zero_cost_region_unwind_label(stack[-1])

    def _zero_cost_function_cleanup_unwind_label(self, *, force: bool = False) -> str | None:
        if not self._uses_zero_cost_exceptions():
            return None
        if not self._current_func or not self._current_block:
            return None
        if not force and not self._cleanup_vars and not self._constructor_cleanup_has_initialized_fields():
            return None
        cleanup_block = self._current_func.new_block("function_cleanup_landing")
        landing_pad = MirLandingPad(label=cleanup_block.label, cleanup=True)
        landing_pad.result = MirVar(name=f"%{cleanup_block.label}_lp")
        self._current_func.locals.append(landing_pad.result)
        self._current_func.landing_blocks[cleanup_block.label] = landing_pad
        if self._current_func.personality is None:
            self._current_func.personality = DEFAULT_EH_PERSONALITY

        saved_block = self._current_block
        self._current_block = cleanup_block
        self._emit_cleanup_range(0, len(self._cleanup_vars))
        self._emit_constructor_initialized_fields_cleanup()
        self._current_block.terminator = MirResumeTerminator(landing_pad=landing_pad.result)
        self._current_block = saved_block
        return cleanup_block.label

    def _zero_cost_function_needs_cleanup(self) -> bool:
        if not self._uses_zero_cost_exceptions():
            return False
        cleanup_vars = getattr(self, "_cleanup_vars", [])
        range_has_effect = getattr(self, "_cleanup_range_has_effect", None)
        has_cleanup = (
            range_has_effect(0, len(cleanup_vars))
            if range_has_effect is not None
            else bool(cleanup_vars)
        )
        return has_cleanup or self._constructor_cleanup_has_initialized_fields()

    def _zero_cost_scope_cleanup_rethrow_unwind_label(self, parent_unwind_label: str | None) -> str | None:
        if not self._uses_zero_cost_exceptions() or parent_unwind_label is None:
            return None
        if not self._current_func or not self._current_block:
            return None
        scope_stack = getattr(self, "_scope_stack", [])
        cleanup_vars = getattr(self, "_cleanup_vars", [])
        start = scope_stack[-1] if scope_stack else 0
        range_has_effect = getattr(self, "_cleanup_range_has_effect", None)
        has_cleanup = (
            range_has_effect(start, len(cleanup_vars))
            if range_has_effect is not None
            else len(cleanup_vars) > start
        )
        if not has_cleanup:
            return parent_unwind_label

        cleanup_block = self._current_func.new_block("call_exception_cleanup")
        landing_pad = MirLandingPad(
            label=cleanup_block.label,
            cleanup=True,
            catches=[MirCatchClause(type_name=None, type_id=None, target_label=cleanup_block.label)],
        )
        landing_pad.result = MirVar(name=f"%{cleanup_block.label}_lp")
        self._current_func.locals.append(landing_pad.result)
        self._current_func.landing_blocks[cleanup_block.label] = landing_pad
        if self._current_func.personality is None:
            self._current_func.personality = DEFAULT_EH_PERSONALITY

        saved_block = self._current_block
        self._current_block = cleanup_block
        caught_exception = self._current_func.new_var(f"{cleanup_block.label}_exception")
        caught_exception.type = HirUrefType()
        cleanup_block.instructions.append(MirBeginCatchInstr(
            landing_pad=landing_pad.result,
            dest=caught_exception,
        ))
        self._emit_cleanup_range(start, len(cleanup_vars))
        previous = getattr(cleanup_block, "_cleanup_emitted_start", None)
        cleanup_block._cleanup_emitted_start = start if previous is None else min(previous, start)
        cleanup_block.terminator = MirRethrowTerminator(
            caught_exception=caught_exception,
            unwind_label=parent_unwind_label,
        )
        self._current_block = saved_block
        return cleanup_block.label

    def _active_zero_cost_region_handles_scope_cleanup(self) -> bool:
        if not self._uses_zero_cost_exceptions():
            return False
        stack = getattr(self, "_zero_cost_eh_region_stack", None)
        if not stack:
            return False
        region = stack[-1]
        name = region.get("name") if isinstance(region, dict) else getattr(region, "name", None)
        return isinstance(name, str) and name.startswith("zero_finally")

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
        if getattr(self, "_suppress_zero_cost_catch_body_consumption", False):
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

    def _build_zero_cost_builtin_exception_object(
        self,
        stmt: HirRaise,
        *,
        prelowered_message: MirVar | None = None,
    ) -> ExceptionObjectSlots:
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
                message=prelowered_message if prelowered_message is not None else self._raise_message_value(stmt),
                payload=None,
                payload_class_name=None,
            ),
        )
        return slots

    def _should_use_zero_cost_builtin_cold_throw_helper(self, stmt: HirRaise) -> bool:
        if not self._uses_zero_cost_exceptions():
            return False
        if self._active_zero_cost_unwind_label() is not None:
            return False
        if self._is_user_exception_raise(stmt) or self._is_user_exception_object_raise(stmt):
            return False
        expr = stmt.expr
        if isinstance(expr, HirNameRef):
            if expr.name in BUILTIN_EXCEPTIONS:
                return True
            if expr.name not in getattr(self, "_class_fields", {}):
                return False
            return getattr(expr, "_resolved_exception_ctor", None) is None
        if isinstance(expr, HirCall) and isinstance(expr.callee, HirNameRef):
            if expr.callee.name not in BUILTIN_EXCEPTIONS:
                return False
            if not expr.args:
                return True
            return len(expr.args) == 1 and isinstance(getattr(expr.args[0], "value", None), str)
        return False

    def _zero_cost_builtin_cold_throw_helper(self, stmt: HirRaise) -> str:
        helpers = getattr(self, "_zero_cost_builtin_throw_helpers", None)
        if helpers is None:
            helpers = {}
            self._zero_cost_builtin_throw_helpers = helpers
        exception_name = self._raise_exception_name(stmt)
        message_key = self._zero_cost_builtin_throw_message_key(stmt)
        key = (exception_name, message_key)
        if key in helpers:
            return helpers[key]
        helper_name = f"__cy_throw_{exception_name}_{len(helpers)}"
        helpers[key] = helper_name
        self._nested_functions.append(
            self._build_zero_cost_builtin_cold_throw_helper_function(
                helper_name,
                exception_name,
                message_key,
            )
        )
        return helper_name

    def _zero_cost_builtin_throw_message_key(self, stmt: HirRaise) -> tuple[str, str | None]:
        expr = stmt.expr
        if not isinstance(expr, HirCall) or not isinstance(expr.callee, HirNameRef) or not expr.args:
            return ("none", None)
        arg = expr.args[0]
        value = getattr(arg, "value", None)
        if isinstance(value, str):
            return ("literal", value)
        return ("dynamic", None)

    def _explicit_catch_new_exception_can_store_before_cleanup(self, stmt: HirRaise) -> bool:
        if not self._exc_state or not self._except_exception_payload_class_stack:
            return False
        if self._is_exception_record_raise(stmt) or self._is_user_exception_object_raise(stmt):
            return False
        expr = stmt.expr
        if self._is_user_exception_raise(stmt):
            if isinstance(expr, HirCall) and (
                getattr(expr, "_runtime_kwarg_sources", None) or getattr(expr, "kw_unpack_args", None)
            ):
                return False
            _, ctor, ctor_call = self._zero_cost_user_exception_raise_parts(stmt)
            if isinstance(ctor, HirFunction):
                if self._function_may_unwind_in_zero_cost_context(ctor, set()):
                    return False
                arg_exprs = self._complete_call_args(ctor, list(ctor_call.args), ctor_call.kwargs, skip_self=True)
            else:
                arg_exprs = list(ctor_call.args)
            return not any(self._expr_may_unwind_before_assignment_completes(arg, set()) for arg in arg_exprs)
        if isinstance(expr, HirNameRef):
            return expr.name in BUILTIN_EXCEPTIONS
        if isinstance(expr, HirCall) and isinstance(expr.callee, HirNameRef) and expr.callee.name in BUILTIN_EXCEPTIONS:
            return not any(self._expr_may_unwind_before_assignment_completes(arg, set()) for arg in expr.args)
        return False

    def _zero_cost_catch_new_exception_raise_supported(
        self,
        stmt: HirRaise,
        *,
        current_func: HirFunction | None = None,
        visiting: set[int] | None = None,
    ) -> bool:
        if stmt.expr is None:
            return False
        expr = stmt.expr
        if isinstance(expr, HirNameRef):
            if expr.name in BUILTIN_EXCEPTIONS:
                return True
            if expr.name not in getattr(self, "_class_fields", {}):
                return False
            return self._zero_cost_user_exception_ctor_is_trivial(
                getattr(expr, "_resolved_exception_ctor", None),
                visiting,
            )
        if not isinstance(expr, HirCall) or not isinstance(expr.callee, HirNameRef):
            return False
        if expr.callee.name not in BUILTIN_EXCEPTIONS:
            return self._zero_cost_catch_user_exception_constructor_raise_supported(
                expr,
                current_func=current_func,
                visiting=visiting,
            )
        return self._zero_cost_builtin_raise_supported_before_catch_cleanup(
            stmt,
            current_func=current_func,
        )

    def _zero_cost_catch_user_exception_constructor_raise_supported(
        self,
        expr: HirCall,
        *,
        current_func: HirFunction | None = None,
        visiting: set[int] | None = None,
    ) -> bool:
        if not isinstance(expr.callee, HirNameRef):
            return False
        if expr.callee.name not in getattr(self, "_class_fields", {}):
            return False
        if getattr(expr, "_runtime_kwarg_sources", None) or getattr(expr, "kw_unpack_args", None):
            return False
        current_func = current_func or self._current_func
        for arg in [*expr.args, *(expr.kwargs or {}).values()]:
            if self._expr_uses_dynamic_exception_abi_call(arg):
                return False
            if current_func is not None and self._expr_calls_explicit_exception_abi_function(arg, current_func):
                return False
        return self._zero_cost_user_exception_ctor_is_trivial(
            getattr(expr, "resolved_ctor", None),
            visiting,
        )

    @contextmanager
    def _without_zero_cost_catch_cleanup(self):
        saved = self._zero_cost_catch_cleanup_stack
        self._zero_cost_catch_cleanup_stack = []
        try:
            yield
        finally:
            self._zero_cost_catch_cleanup_stack = saved

    @contextmanager
    def _without_zero_cost_catch_body_consumption(self):
        saved = self._suppress_zero_cost_catch_body_consumption
        self._suppress_zero_cost_catch_body_consumption = True
        try:
            yield
        finally:
            self._suppress_zero_cost_catch_body_consumption = saved

    def _lower_zero_cost_catch_new_exception_raise(self, stmt: HirRaise) -> None:
        prelowered_user_exception_args = None
        prelowered_builtin_message = None
        if (
            self._zero_cost_builtin_raise_has_cleanup_safe_message(stmt)
            or self._zero_cost_catch_user_exception_raise_can_build_before_cleanup(stmt)
        ):
            thrown_object = self._build_zero_cost_raise_object(stmt)
        else:
            thrown_object = None
            if self._is_user_exception_raise(stmt):
                _, ctor, ctor_call = self._zero_cost_user_exception_raise_parts(stmt)
                prelowered_user_exception_args = self._lower_constructor_arg_exprs(ctor, ctor_call)
                if self._current_block.terminator is not None:
                    return
            elif self._is_builtin_exception_raise(stmt):
                prelowered_builtin_message = self._raise_message_value(stmt)
                if self._current_block.terminator is not None:
                    return
        self._emit_current_scope_cleanups_for_exception()
        current_class_name = (
            self._except_exception_payload_class_stack[-1]
            if self._except_exception_payload_class_stack
            else None
        )
        self._emit_zero_cost_catch_consumed_cleanup(
            current_class_name,
            self._zero_cost_catch_sequence_stack[-1],
        )
        if thrown_object is None:
            with self._without_zero_cost_catch_cleanup():
                thrown_object = self._build_zero_cost_raise_object(
                    stmt,
                    prelowered_user_exception_args=prelowered_user_exception_args,
                    prelowered_builtin_message=prelowered_builtin_message,
                )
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

    def _zero_cost_catch_user_exception_raise_can_build_before_cleanup(self, stmt: HirRaise) -> bool:
        expr = stmt.expr
        ctor = None
        arg_exprs = []
        if isinstance(expr, HirNameRef):
            if expr.name not in getattr(self, "_class_fields", {}) or expr.name in BUILTIN_EXCEPTIONS:
                return False
            ctor = getattr(expr, "_resolved_exception_ctor", None)
        elif isinstance(expr, HirCall) and isinstance(expr.callee, HirNameRef):
            if expr.callee.name not in getattr(self, "_class_fields", {}) or expr.callee.name in BUILTIN_EXCEPTIONS:
                return False
            if getattr(expr, "_runtime_kwarg_sources", None) or getattr(expr, "kw_unpack_args", None):
                return False
            ctor = getattr(expr, "resolved_ctor", None)
            arg_exprs.extend(expr.args)
            arg_exprs.extend((expr.kwargs or {}).values())
        else:
            return False
        if isinstance(ctor, HirFunction) and self._function_may_unwind_in_zero_cost_context(ctor, set()):
            return False
        for arg in arg_exprs:
            if self._expr_uses_dynamic_exception_abi_call(arg):
                return False
            if self._current_func is not None and self._expr_calls_explicit_exception_abi_function(arg, self._current_func):
                return False
        return True

    def _zero_cost_builtin_raise_supported_before_catch_cleanup(
        self,
        stmt: HirRaise,
        *,
        current_func: HirFunction | None = None,
    ) -> bool:
        expr = stmt.expr
        if isinstance(expr, HirNameRef):
            return expr.name in BUILTIN_EXCEPTIONS
        if not isinstance(expr, HirCall) or not isinstance(expr.callee, HirNameRef):
            return False
        if expr.callee.name not in BUILTIN_EXCEPTIONS or expr.kwargs:
            return False
        if not expr.args:
            return True
        if len(expr.args) != 1:
            return False
        message_expr = expr.args[0]
        if self._expr_uses_dynamic_exception_abi_call(message_expr):
            return False
        current_func = current_func or self._current_func
        if current_func is not None and self._expr_calls_explicit_exception_abi_function(message_expr, current_func):
            return False
        for node in self._walk_expressions(message_expr):
            if not isinstance(node, HirCall):
                continue
            target = self._call_target_function(node)
            if not isinstance(target, HirFunction):
                return False
            if not self._function_supports_zero_cost_fast_path(target):
                return False
        return True

    def _build_zero_cost_builtin_cold_throw_helper_function(
        self,
        helper_name: str,
        exception_name: str,
        message_key: tuple[str, str | None],
    ) -> MirFunction:
        previous_func = self._current_func
        previous_block = self._current_block
        previous_var_map = self._var_map
        previous_cleanup_vars = self._cleanup_vars

        mf = MirFunction(name=helper_name, return_type=None)
        mf.exception_lowering_mode = ExceptionLoweringMode.ZERO_COST
        mf.attributes.update({"cold", "noreturn"})
        entry = mf.new_block("entry")
        mf.entry_block = entry
        self._current_func = mf
        self._current_block = entry
        self._var_map = {}
        self._cleanup_vars = []

        obj = MirVar(name="%throw_exc_obj", type=exception_object_value_type())
        mf.locals.append(obj)
        entry.instructions.append(MirInstr(opcode=Opcode.ALLOCA, dest=obj))
        slots = exception_object_slots(obj)
        self._bind_exception_object_field_slots(obj, slots)
        self._store_active_exception_object(
            slots,
            exception_state_values(
                type_id=self._exception_type_id(exception_name),
                message=self._zero_cost_builtin_throw_helper_message(message_key),
                payload=None,
                payload_class_name=None,
            ),
        )
        entry.terminator = MirInstr(
            opcode=Opcode.THROW,
            lhs=MirOperand(kind="var", value=obj),
        )

        self._current_func = previous_func
        self._current_block = previous_block
        self._var_map = previous_var_map
        self._cleanup_vars = previous_cleanup_vars
        return mf

    def _zero_cost_builtin_throw_helper_message(self, message_key: tuple[str, str | None]) -> MirVar | None:
        kind, value = message_key
        if kind == "none":
            return None
        if kind != "literal" or value is None:
            raise NotImplementedError("cold builtin throw helper currently supports only literal messages")
        literal = HirLiteral(value=value, kind="str")
        literal.resolved_type = HirPrimitiveType(kind=PrimitiveKind.STR)
        message, _ = self._lower_expr(literal)
        return message

    def _build_zero_cost_raise_object(
        self,
        stmt: HirRaise,
        *,
        prelowered_user_exception_args: list[MirVar] | None = None,
        prelowered_builtin_message: MirVar | None = None,
    ) -> ExceptionObjectSlots | None:
        if self._is_user_exception_object_raise(stmt):
            return self._build_zero_cost_user_exception_object_raise_object(stmt)
        if self._is_user_exception_raise(stmt):
            return self._build_zero_cost_user_exception_object(
                stmt,
                prelowered_args=prelowered_user_exception_args,
            )
        return self._build_zero_cost_builtin_exception_object(
            stmt,
            prelowered_message=prelowered_builtin_message,
        )

    def _build_zero_cost_user_exception_object_raise_object(self, stmt: HirRaise) -> ExceptionObjectSlots:
        class_name, payload = self._lower_zero_cost_user_exception_object_payload(stmt)
        return self._build_zero_cost_exception_object_from_values(
            exception_state_values(
                type_id=self._type_id(HirUnresolvedType(name=class_name)),
                message=None,
                payload=payload,
                payload_class_name=class_name,
            ),
            "throw_user_obj_exc",
        )

    def _lower_zero_cost_user_exception_object_payload(self, stmt: HirRaise) -> tuple[str, MirVar]:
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
        payload = self._current_func.new_var("exception_payload")
        payload.type = HirUrefType()
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.BITCAST,
            dest=payload,
            lhs=MirOperand(kind="var", value=obj),
            rhs=MirOperand(kind="type", value=HirUrefType()),
        ))
        return class_name, payload

    def _build_zero_cost_user_exception_object(
        self,
        stmt: HirRaise,
        *,
        prelowered_args: list[MirVar] | None = None,
    ) -> ExceptionObjectSlots:
        class_name, ctor, ctor_call = self._zero_cost_user_exception_raise_parts(stmt)
        args = prelowered_args
        if args is None:
            args = self._lower_constructor_arg_exprs(ctor, ctor_call)
        obj_ref = self._current_func.new_var("exception_obj")
        obj_ref.type = HirRefType(inner=HirUnresolvedType(name=class_name))
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.NEW_OBJECT,
            dest=obj_ref,
            rhs=MirOperand(kind="const", value={
                "class_name": class_name,
                "skip_ctor": True,
            }),
        ))
        needs_ctor_cleanup = (
            ctor is not None
            and (
                self._active_zero_cost_unwind_label() is not None
                or self._function_may_unwind_in_zero_cost_context(ctor, set())
            )
        )
        cleanup_landing = self._build_zero_cost_payload_ctor_cleanup_landing(
            obj_ref,
            class_name,
            initialized_fields=[],
        ) if needs_ctor_cleanup else None
        self._emit_constructor_call(
            class_name=class_name,
            self_var=obj_ref,
            ctor=ctor,
            args=args,
            unwind_label=cleanup_landing.label if cleanup_landing is not None else None,
        )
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

    def _build_zero_cost_payload_ctor_cleanup_landing(
        self,
        obj_ref: MirVar,
        class_name: str,
        initialized_fields: list[str] | None = None,
    ):
        if initialized_fields is None:
            initialized_fields = []
        original_unwind_label = self._active_zero_cost_unwind_label()
        cleanup_block = self._current_func.new_block("payload_ctor_cleanup_landing")
        landing_pad = MirLandingPad(
            label=cleanup_block.label,
            cleanup=True,
            catches=[] if original_unwind_label is None else [
                MirCatchClause(type_name=None, type_id=None, target_label=cleanup_block.label)
            ],
        )
        landing_pad.result = MirVar(name=f"%{cleanup_block.label}_lp")
        self._current_func.locals.append(landing_pad.result)
        self._current_func.landing_blocks[cleanup_block.label] = landing_pad
        if self._current_func.personality is None:
            self._current_func.personality = DEFAULT_EH_PERSONALITY

        previous_block = self._current_block
        self._current_block = cleanup_block
        if original_unwind_label is None:
            self._emit_class_fields_cleanup_for_addr(obj_ref, class_name, initialized_fields)
            cleanup_block.instructions.append(MirInstr(
                opcode=Opcode.RAW_DEALLOC,
                lhs=MirOperand(kind="var", value=obj_ref),
            ))
            cleanup_block.terminator = MirResumeTerminator(landing_pad=landing_pad.result)
            self._current_block = previous_block
            return cleanup_block

        caught_exception = MirVar(name=f"%{cleanup_block.label}_exception", type=HirUrefType())
        type_id = MirVar(name=f"%{cleanup_block.label}_type", type=HirPrimitiveType(kind=PrimitiveKind.INT64))
        message_ptr = MirVar(name=f"%{cleanup_block.label}_message_ptr", type=HirUrefType())
        message_len = MirVar(name=f"%{cleanup_block.label}_message_len", type=HirPrimitiveType(kind=PrimitiveKind.INT64))
        payload = MirVar(name=f"%{cleanup_block.label}_payload", type=HirUrefType())
        self._current_func.locals.extend([caught_exception, type_id, message_ptr, message_len, payload])
        cleanup_block.instructions.extend([
            MirBeginCatchInstr(landing_pad=landing_pad.result, dest=caught_exception),
            MirCaughtExceptionFieldInstr(
                caught_exception=caught_exception,
                field=MirCaughtExceptionField.TYPE_ID,
                dest=type_id,
            ),
            MirCaughtExceptionFieldInstr(
                caught_exception=caught_exception,
                field=MirCaughtExceptionField.MESSAGE_PTR,
                dest=message_ptr,
            ),
            MirCaughtExceptionFieldInstr(
                caught_exception=caught_exception,
                field=MirCaughtExceptionField.MESSAGE_LEN,
                dest=message_len,
            ),
            MirCaughtExceptionFieldInstr(
                caught_exception=caught_exception,
                field=MirCaughtExceptionField.PAYLOAD,
                dest=payload,
            ),
        ])
        self._emit_class_fields_cleanup_for_addr(obj_ref, class_name, initialized_fields)
        cleanup_block.instructions.extend([
            MirInstr(
                opcode=Opcode.RAW_DEALLOC,
                lhs=MirOperand(kind="var", value=obj_ref),
            ),
        ])
        message = self._current_func.new_var(f"{cleanup_block.label}_message")
        message.type = HirPrimitiveType(kind=PrimitiveKind.STR)
        cleanup_block.instructions.append(MirBuildStrValueInstr(
            ptr=message_ptr,
            length=message_len,
            dest=message,
        ))
        thrown_object = self._build_zero_cost_exception_object_from_values(
            exception_state_values(
                type_id=type_id,
                message=message,
                payload=payload,
                payload_class_name=None,
            ),
            f"{cleanup_block.label}_rethrow",
        )
        cleanup_block.instructions.append(MirEndCatchInstr())
        cleanup_block.terminator = MirThrowTerminator(
            exception_object=thrown_object.object,
            unwind_label=original_unwind_label,
        )
        self._current_block = previous_block
        return cleanup_block

    def _emit_class_fields_cleanup_for_addr(
        self,
        obj_ref: MirVar,
        class_name: str,
        initialized_fields: list[str] | None = None,
    ) -> None:
        cls = getattr(self, "_classes", {}).get(class_name)
        field_types = getattr(cls, "_field_types", {}) if cls is not None else {}
        field_indexes = getattr(self, "_class_fields", {}).get(class_name, {})
        field_names = list(field_indexes)
        if initialized_fields is not None:
            initialized = set(initialized_fields)
            field_names = [field_name for field_name in field_names if field_name in initialized]
        for field_name in reversed(field_names):
            field_type = field_types.get(field_name)
            if field_type is None:
                continue
            field_addr = self._current_func.new_var(f"{field_name}_cleanup_addr")
            field_addr.type = field_type
            field_addr.type_hint = self._class_name_from_type(field_type)
            if self._class_field_uses_clean_callable_storage(class_name, field_name, field_type):
                field_addr.callable_abi = "clean"
            self._current_block.instructions.append(MirInstr(
                opcode=Opcode.GEP,
                dest=field_addr,
                lhs=MirOperand(kind="var", value=obj_ref),
                rhs=MirOperand(kind="const", value=field_indexes[field_name]),
            ))
            self._emit_destructor_for_address(field_addr, field_type)

    def _constructor_cleanup_context(self) -> dict | None:
        stack = getattr(self, "_constructor_cleanup_context_stack", None)
        if not stack:
            return None
        return stack[-1]

    def _constructor_cleanup_has_initialized_fields(self) -> bool:
        context = self._constructor_cleanup_context()
        return bool(context and context.get("initialized_fields"))

    def _emit_constructor_initialized_fields_cleanup(self) -> None:
        context = self._constructor_cleanup_context()
        if not context or not context.get("initialized_fields"):
            return
        obj_ref = context.get("self_var")
        class_name = context.get("class_name")
        if obj_ref is None or class_name is None:
            return
        field_flags = context.get("field_flags", {})
        initialized_fields = set(context.get("initialized_fields", set()))
        field_indexes = getattr(self, "_class_fields", {}).get(class_name, {})
        for field_name in reversed(list(field_indexes)):
            if field_name not in initialized_fields:
                continue
            flag = field_flags.get(field_name)
            if flag is None:
                continue
            flag_value = self._current_func.new_var(f"{field_name}_initialized_value")
            flag_value.type = HirPrimitiveType(kind=PrimitiveKind.BOOL)
            self._current_block.instructions.append(MirInstr(
                opcode=Opcode.LOAD,
                dest=flag_value,
                lhs=MirOperand(kind="var", value=flag),
            ))
            cleanup_block = self._current_func.new_block(f"{field_name}_field_cleanup")
            next_block = self._current_func.new_block("constructor_field_cleanup_next")
            self._current_block.terminator = MirInstr(
                opcode=Opcode.BR_COND,
                lhs=MirOperand(kind="var", value=flag_value),
                rhs=MirOperand(kind="const", value=(cleanup_block.label, next_block.label)),
            )
            self._current_block = cleanup_block
            self._emit_class_fields_cleanup_for_addr(obj_ref, class_name, [field_name])
            cleanup_block.terminator = MirInstr(
                opcode=Opcode.BR,
                lhs=MirOperand(kind="const", value=next_block.label),
            )
            self._current_block = next_block

    def _zero_cost_ctor_initialized_fields_before_unwind(self, ctor: HirFunction | None) -> list[str]:
        if ctor is None:
            return []
        visiting: set[int] = set()
        initialized, _ = self._zero_cost_ctor_initialized_fields_after_body(
            getattr(ctor, "body", []),
            ctor,
            visiting,
            [],
        )
        return initialized

    def _zero_cost_ctor_initialized_fields_after_body(
        self,
        body,
        ctor: HirFunction | None,
        visiting: set[int],
        initial_fields: list[str],
    ) -> tuple[list[str], bool]:
        initialized = list(initial_fields)
        for stmt in body:
            if isinstance(stmt, HirAssign) and self._is_self_field_assign(stmt):
                if self._expr_may_unwind_before_assignment_completes(stmt.value, visiting):
                    return initialized, False
                field_name = stmt.target.name
                if field_name not in initialized:
                    initialized.append(field_name)
                continue
            if isinstance(stmt, HirIf):
                merged = self._zero_cost_ctor_initialized_fields_after_if(stmt, ctor, visiting, initialized)
                if merged is None:
                    return initialized, False
                initialized = merged
                continue
            if isinstance(stmt, HirMatch):
                merged = self._zero_cost_ctor_initialized_fields_after_match(stmt, ctor, visiting, initialized)
                if merged is None:
                    return initialized, False
                initialized = merged
                continue
            if self._stmt_can_throw_in_zero_cost_ctor(stmt, ctor, visiting):
                return initialized, False
        return initialized, True

    def _zero_cost_ctor_initialized_fields_after_if(
        self,
        stmt: HirIf,
        ctor: HirFunction | None,
        visiting: set[int],
        initial_fields: list[str],
    ) -> list[str] | None:
        conditions = [stmt.cond, *(cond for cond, _ in stmt.elif_clauses)]
        if any(self._expr_may_unwind_before_assignment_completes(cond, visiting) for cond in conditions):
            return None

        branch_bodies = [stmt.then_body, *(body for _, body in stmt.elif_clauses)]
        if stmt.else_body is not None:
            branch_bodies.append(stmt.else_body)
        else:
            branch_bodies.append([])

        completed_branches: list[list[str]] = []
        for branch_body in branch_bodies:
            branch_fields, completed = self._zero_cost_ctor_initialized_fields_after_body(
                branch_body,
                ctor,
                visiting,
                initial_fields,
            )
            if not completed:
                return None
            completed_branches.append(branch_fields)

        return self._merge_zero_cost_ctor_definite_branch_fields(initial_fields, completed_branches)

    def _zero_cost_ctor_initialized_fields_after_match(
        self,
        stmt: HirMatch,
        ctor: HirFunction | None,
        visiting: set[int],
        initial_fields: list[str],
    ) -> list[str] | None:
        if self._expr_may_unwind_before_assignment_completes(stmt.subject, visiting):
            return None
        if any(case.guard is not None for case in stmt.cases):
            return None

        branch_bodies = [case.body for case in stmt.cases]
        has_wildcard = any(case.kind == "wildcard" for case in stmt.cases)
        has_exhaustive_bool_literals = self._zero_cost_match_has_exhaustive_bool_literal_cases(stmt)
        if not has_wildcard and not has_exhaustive_bool_literals:
            branch_bodies.append([])

        completed_branches: list[list[str]] = []
        for branch_body in branch_bodies:
            branch_fields, completed = self._zero_cost_ctor_initialized_fields_after_body(
                branch_body,
                ctor,
                visiting,
                initial_fields,
            )
            if not completed:
                return None
            completed_branches.append(branch_fields)

        return self._merge_zero_cost_ctor_definite_branch_fields(initial_fields, completed_branches)

    def _zero_cost_match_has_exhaustive_bool_literal_cases(self, stmt: HirMatch) -> bool:
        subject_type = getattr(stmt.subject, "resolved_type", None)
        if not isinstance(subject_type, HirPrimitiveType) or subject_type.kind != PrimitiveKind.BOOL:
            return False

        seen: set[bool] = set()
        for case in stmt.cases:
            if case.kind != "literal" or not isinstance(case.pattern_expr, HirLiteral):
                continue
            if case.pattern_expr.kind == "bool":
                seen.add(bool(case.pattern_expr.value))
        return seen == {False, True}

    def _merge_zero_cost_ctor_definite_branch_fields(
        self,
        initial_fields: list[str],
        completed_branches: list[list[str]],
    ) -> list[str]:
        if not completed_branches:
            return list(initial_fields)
        definitely_initialized = set(completed_branches[0])
        for branch_fields in completed_branches[1:]:
            definitely_initialized.intersection_update(branch_fields)

        merged = list(initial_fields)
        for field_name in completed_branches[0]:
            if field_name in definitely_initialized and field_name not in merged:
                merged.append(field_name)
        return merged

    def _is_self_field_assign(self, stmt: HirAssign) -> bool:
        target = stmt.target
        return (
            isinstance(target, HirAttr)
            and isinstance(target.obj, HirNameRef)
            and target.obj.name == "self"
        )

    def _stmt_can_throw_in_zero_cost_ctor(
        self,
        stmt,
        ctor: HirFunction | None,
        visiting: set[int],
    ) -> bool:
        if isinstance(stmt, HirRaise):
            return True
        if (
            self._stmt_contains_call_expr(stmt)
            and not self._stmt_calls_only_zero_cost_no_unwind_functions(stmt, visiting)
        ):
            return True
        if isinstance(stmt, HirTry):
            return not self._try_finally_supports_zero_cost_normal_only(
                stmt,
                current_func=ctor,
                visiting=visiting,
            )
        if isinstance(stmt, (HirIf, HirWhile, HirFor)):
            return True
        return False

    def _expr_may_unwind_before_assignment_completes(self, expr, visiting: set[int]) -> bool:
        for node in self._walk_expressions(expr):
            if not isinstance(node, HirCall):
                continue
            target = self._call_target_function(node)
            if not isinstance(target, HirFunction):
                if self._call_is_known_no_unwind_runtime_method(node):
                    continue
                return True
            if self._function_may_unwind_in_zero_cost_context(target, visiting):
                return True
        return False

    def _function_may_unwind_in_zero_cost_context(self, func: HirFunction, visiting: set[int] | None = None) -> bool:
        if visiting is None:
            visiting = set()
        if id(func) in visiting:
            return False
        visiting.add(id(func))
        if function_uses_exception_abi(func) and not self._function_supports_zero_cost_fast_path(func):
            return True
        try:
            return self._body_may_unwind_in_zero_cost_context(getattr(func, "body", []), func, visiting)
        finally:
            visiting.remove(id(func))

    def _body_may_unwind_in_zero_cost_context(
        self,
        body,
        current_func: HirFunction,
        visiting: set[int],
    ) -> bool:
        for stmt in body:
            if self._stmt_may_unwind_in_zero_cost_context(stmt, current_func, visiting):
                return True
        return False

    def _stmt_may_unwind_in_zero_cost_context(
        self,
        stmt,
        current_func: HirFunction,
        visiting: set[int],
    ) -> bool:
        if isinstance(stmt, HirRaise):
            return True
        if isinstance(stmt, HirTry):
            if self._try_finally_supports_zero_cost_normal_only(stmt, current_func=current_func, visiting=visiting):
                return False
            if self._try_finally_supports_zero_cost_no_unwind_control_flow(stmt, current_func, visiting):
                return False
            return self._try_except_may_unwind_in_zero_cost_context(stmt, current_func, visiting)
        if self._stmt_uses_dynamic_exception_abi_call(stmt, allow_clean_vref_dispatch=True):
            return True
        if self._stmt_calls_explicit_exception_abi_function(stmt, current_func):
            return True
        for expr in self._stmt_expressions(stmt):
            for node in self._walk_expressions(expr):
                if not isinstance(node, HirCall):
                    continue
                target = self._call_target_function(node)
                if not isinstance(target, HirFunction):
                    if self._call_is_known_no_unwind_runtime_method(node):
                        continue
                    return True
                if self._function_may_unwind_in_zero_cost_context(target, visiting):
                    return True
        if isinstance(stmt, HirIf):
            if self._body_may_unwind_in_zero_cost_context(stmt.then_body, current_func, visiting):
                return True
            for _, elif_body in stmt.elif_clauses:
                if self._body_may_unwind_in_zero_cost_context(elif_body, current_func, visiting):
                    return True
            return bool(stmt.else_body) and self._body_may_unwind_in_zero_cost_context(
                stmt.else_body,
                current_func,
                visiting,
            )
        if isinstance(stmt, HirMatch):
            return any(
                self._body_may_unwind_in_zero_cost_context(case.body, current_func, visiting)
                for case in stmt.cases
            )
        if isinstance(stmt, HirWhile):
            return self._body_may_unwind_in_zero_cost_context(stmt.body, current_func, visiting)
        if isinstance(stmt, HirFor):
            return self._body_may_unwind_in_zero_cost_context(stmt.body, current_func, visiting)
        return False

    def _call_is_known_no_unwind_runtime_method(self, call: HirCall) -> bool:
        callee = getattr(call, "callee", None)
        if not isinstance(callee, HirAttr):
            return False
        receiver_type = self._canonical_type(getattr(callee.obj, "resolved_type", None))
        if isinstance(receiver_type, HirListType) and callee.name == "append":
            return True
        if isinstance(receiver_type, HirDictType) and callee.name in {"values", "items"}:
            return True
        return False

    def _call_is_known_no_unwind_clean_callable_iter(
        self,
        call: HirCall,
        *,
        clean_callable_dict_names: set[str] | None = None,
        clean_callable_list_names: set[str] | None = None,
        clean_callable_tuple_names: set[str] | None = None,
        clean_callable_list_iterator_names: set[str] | None = None,
        clean_callable_tuple_iterator_names: set[str] | None = None,
        clean_callable_dict_view_iterator_names: set[str] | None = None,
    ) -> bool:
        callee = getattr(call, "callee", None)
        if not (
            isinstance(callee, HirNameRef)
            and callee.name == "iter"
            and len(call.args) == 1
            and not call.kwargs
        ):
            return False
        source = call.args[0]
        if isinstance(source, HirNameRef):
            return (
                source.name in (clean_callable_list_names or set())
                or source.name in (clean_callable_list_iterator_names or set())
                or source.name in (clean_callable_tuple_names or set())
                or source.name in (clean_callable_tuple_iterator_names or set())
                or source.name in (clean_callable_dict_view_iterator_names or set())
            )
        return (
            isinstance(source, HirCall)
            and isinstance(source.callee, HirAttr)
            and source.callee.name in {"values", "items"}
            and not source.args
            and not source.kwargs
            and isinstance(source.callee.obj, HirNameRef)
            and source.callee.obj.name in (clean_callable_dict_names or set())
        )

    def _try_finally_supports_zero_cost_no_unwind_control_flow(
        self,
        stmt: HirTry,
        current_func: HirFunction,
        visiting: set[int],
    ) -> bool:
        if not (
            self._try_finally_supports_zero_cost_return_cleanup(
                stmt,
                current_func=current_func,
                visiting=visiting,
            )
            or self._try_finally_supports_zero_cost_loop_exit_cleanup(
                stmt,
                current_func=current_func,
                visiting=visiting,
            )
        ):
            return False
        for nested in self._walk_statements_skipping_supported_nested_try(
            [*stmt.body, *stmt.finally_body],
            current_func=current_func,
            visiting=visiting,
        ):
            if nested is stmt:
                continue
            if isinstance(nested, HirRaise):
                return False
            if isinstance(nested, HirTry):
                if self._nested_try_can_be_skipped_in_zero_cost_finally_scan(
                    nested,
                    current_func,
                    visiting,
                ):
                    continue
                if not self._try_finally_supports_zero_cost_normal_only(
                    nested,
                    current_func=current_func,
                    visiting=visiting,
                ):
                    return False
                continue
            if isinstance(nested, (HirFor, HirWhile, HirFunction)):
                return False
            if self._stmt_uses_dynamic_exception_abi_call(nested, allow_clean_vref_dispatch=True):
                return False
            if self._stmt_calls_explicit_exception_abi_function(nested, current_func):
                return False
            for expr in self._stmt_expressions(nested):
                for node in self._walk_expressions(expr):
                    if not isinstance(node, HirCall):
                        continue
                    target = self._call_target_function(node)
                    if not isinstance(target, HirFunction):
                        return False
                    if self._function_may_unwind_in_zero_cost_context(target, visiting):
                        return False
        return True

    def _try_except_may_unwind_in_zero_cost_context(
        self,
        stmt: HirTry,
        current_func: HirFunction,
        visiting: set[int],
    ) -> bool:
        if getattr(stmt, "finally_body", None):
            return True
        if not stmt.except_clauses or not self._try_supports_zero_cost_fast_path(
            stmt,
            current_func=current_func,
            visiting=visiting,
        ):
            return True
        for nested in self._walk_try_body_statements_skipping_caught_nested_try(
            stmt.body,
            stmt.except_clauses,
            current_func,
            visiting,
        ):
            if nested is stmt:
                continue
            if isinstance(nested, HirRaise):
                if (
                    not self._raise_supports_zero_cost_fast_path(nested, visiting=visiting)
                    or not self._raise_is_caught_by_except_clauses(nested, stmt.except_clauses)
                ):
                    return True
                continue
            if isinstance(nested, HirReturn):
                continue
            if isinstance(nested, HirTry):
                if not self._nested_try_unwinds_are_caught_by_except_clauses(
                    nested,
                    stmt.except_clauses,
                    current_func,
                    visiting,
                ):
                    return True
                continue
            if isinstance(nested, (HirBreak, HirContinue)):
                continue
            if isinstance(nested, (HirFor, HirWhile, HirFunction)):
                return True
            if isinstance(nested, HirVarDecl) and not self._type_supports_zero_cost_fast_path(
                nested.type_annotation or nested.resolved_type
            ):
                return True
            if self._stmt_uses_dynamic_exception_abi_call(
                nested,
                clean_callable_names=self._clean_callable_param_names(current_func),
                allow_clean_vref_dispatch=True,
            ):
                return True
            if self._stmt_calls_explicit_exception_abi_function(nested, current_func):
                return True
            if (
                self._stmt_contains_call_expr(nested)
                and not self._stmt_calls_only_zero_cost_no_unwind_functions(nested, visiting)
                and not self._stmt_call_unwinds_are_caught_by_except_clauses(
                    nested,
                    stmt.except_clauses,
                    visiting,
                    current_func=current_func,
                )
            ):
                return True
        for _, _, except_body in stmt.except_clauses:
            clean_callable_names = set(self._clean_callable_param_names(current_func))
            for nested in self._walk_statements_skipping_supported_nested_try(
                except_body,
                current_func=current_func,
                visiting=visiting,
            ):
                if isinstance(nested, HirReturn):
                    continue
                if isinstance(nested, HirRaise):
                    return True
                if isinstance(nested, HirTry):
                    if not self._nested_try_does_not_unwind_in_zero_cost_context(
                        nested,
                        current_func,
                        visiting,
                    ):
                        return True
                    continue
                if isinstance(nested, (HirBreak, HirContinue, HirFor, HirWhile, HirFunction)):
                    return True
                if isinstance(nested, HirVarDecl) and not self._type_supports_zero_cost_fast_path(
                    nested.type_annotation or nested.resolved_type
                ):
                    return True
                if self._stmt_uses_dynamic_exception_abi_call(
                    nested,
                    clean_callable_names=clean_callable_names,
                    allow_clean_vref_dispatch=True,
                ):
                    return True
                if self._stmt_calls_explicit_exception_abi_function(nested, current_func):
                    return True
                if self._stmt_contains_call_expr(nested) and not self._stmt_calls_only_zero_cost_no_unwind_functions(nested, visiting):
                    return True
                self._update_clean_callable_names_from_stmt(nested, clean_callable_names)
        return False

    def _walk_try_body_statements_skipping_caught_nested_try(
        self,
        body,
        except_clauses,
        current_func: HirFunction,
        visiting: set[int],
    ):
        for stmt in body:
            yield stmt
            if isinstance(stmt, HirTry):
                if self._nested_try_unwinds_are_caught_by_except_clauses(
                    stmt,
                    except_clauses,
                    current_func,
                    visiting,
                ):
                    continue
                yield from self._walk_statements(stmt.body)
                for _, _, except_body in stmt.except_clauses:
                    yield from self._walk_statements(except_body)
                yield from self._walk_statements(stmt.finally_body)
            elif isinstance(stmt, HirIf):
                yield from self._walk_try_body_statements_skipping_caught_nested_try(
                    stmt.then_body,
                    except_clauses,
                    current_func,
                    visiting,
                )
                for _, elif_body in stmt.elif_clauses:
                    yield from self._walk_try_body_statements_skipping_caught_nested_try(
                        elif_body,
                        except_clauses,
                        current_func,
                        visiting,
                    )
                if stmt.else_body:
                    yield from self._walk_try_body_statements_skipping_caught_nested_try(
                        stmt.else_body,
                        except_clauses,
                        current_func,
                        visiting,
                    )
            elif isinstance(stmt, HirMatch):
                for case in stmt.cases:
                    yield from self._walk_try_body_statements_skipping_caught_nested_try(
                        case.body,
                        except_clauses,
                        current_func,
                        visiting,
                    )

    def _walk_try_body_statements_skipping_zero_cost_nested_try(
        self,
        body,
        current_func: HirFunction,
        visiting: set[int],
    ):
        for stmt in body:
            yield stmt
            if isinstance(stmt, HirTry):
                if self._nested_try_can_be_lowered_in_zero_cost_try_body(
                    stmt,
                    current_func,
                    visiting,
                ):
                    continue
                yield from self._walk_statements(stmt.body)
                for _, _, except_body in stmt.except_clauses:
                    yield from self._walk_statements(except_body)
                yield from self._walk_statements(stmt.finally_body)
            elif isinstance(stmt, HirIf):
                yield from self._walk_try_body_statements_skipping_zero_cost_nested_try(
                    stmt.then_body,
                    current_func,
                    visiting,
                )
                for _, elif_body in stmt.elif_clauses:
                    yield from self._walk_try_body_statements_skipping_zero_cost_nested_try(
                        elif_body,
                        current_func,
                        visiting,
                    )
                if stmt.else_body:
                    yield from self._walk_try_body_statements_skipping_zero_cost_nested_try(
                        stmt.else_body,
                        current_func,
                        visiting,
                    )
            elif isinstance(stmt, HirMatch):
                for case in stmt.cases:
                    yield from self._walk_try_body_statements_skipping_zero_cost_nested_try(
                        case.body,
                        current_func,
                        visiting,
                    )

    def _nested_try_can_be_lowered_in_zero_cost_try_body(
        self,
        stmt: HirTry,
        current_func: HirFunction,
        visiting: set[int],
    ) -> bool:
        return self._try_unwind_exception_names_in_zero_cost_context(
            stmt,
            current_func,
            visiting,
        ) is not None

    def _nested_try_unwinds_are_caught_by_except_clauses(
        self,
        stmt: HirTry,
        except_clauses,
        current_func: HirFunction,
        visiting: set[int],
    ) -> bool:
        thrown_names = self._try_unwind_exception_names_in_zero_cost_context(
            stmt,
            current_func,
            visiting,
        )
        if thrown_names is None:
            return False
        return all(
            self._exception_type_name_matches_any_catch(exact_name, except_clauses)
            for exact_name in thrown_names
        )

    def _nested_try_does_not_unwind_in_zero_cost_context(
        self,
        stmt: HirTry,
        current_func: HirFunction,
        visiting: set[int],
    ) -> bool:
        thrown_names = self._try_unwind_exception_names_in_zero_cost_context(
            stmt,
            current_func,
            visiting,
        )
        return thrown_names == set()

    def _nested_try_unwind_can_leave_zero_cost_catch_body(
        self,
        stmt: HirTry,
        current_func: HirFunction,
        visiting: set[int],
    ) -> bool:
        # Payload cleanup is deferred to the active catch-cleanup layout when
        # the nested try's unmatched exception leaves the catch body.
        if getattr(stmt, "finally_body", None):
            return False
        if not getattr(stmt, "except_clauses", None):
            return False
        thrown_names = self._try_unwind_exception_names_in_zero_cost_context(
            stmt,
            current_func,
            visiting,
        )
        return thrown_names is not None and bool(thrown_names)

    def _stmt_call_unwinds_are_caught_by_except_clauses(
        self,
        stmt,
        except_clauses,
        visiting: set[int],
        *,
        current_func: HirFunction | None = None,
        clean_callable_names: set[str] | None = None,
        clean_callable_list_names: set[str] | None = None,
        clean_callable_dict_names: set[str] | None = None,
        clean_callable_tuple_names: set[str] | None = None,
        clean_callable_tuple_iterator_names: set[str] | None = None,
        clean_callable_dict_view_iterator_names: set[str] | None = None,
    ) -> bool:
        saw_call = False
        for expr in self._stmt_expressions(stmt):
            for node in self._walk_expressions(expr):
                if not isinstance(node, HirCall):
                    continue
                saw_call = True
                target = self._call_target_function(node)
                if isinstance(target, HirFunction):
                    thrown_names = self._function_unwind_exception_names_in_zero_cost_context(target, visiting)
                else:
                    thrown_names = self._clean_callable_call_unwind_exception_names(
                        node,
                        current_func=current_func,
                        visiting=visiting,
                        clean_callable_names=clean_callable_names,
                        clean_callable_list_names=clean_callable_list_names,
                        clean_callable_dict_names=clean_callable_dict_names,
                        clean_callable_tuple_names=clean_callable_tuple_names,
                    )
                if thrown_names is None:
                    return False
                if not all(
                    self._exception_type_name_matches_any_catch(exact_name, except_clauses)
                    for exact_name in thrown_names
                ):
                    return False
        return saw_call

    def _function_unwind_exception_names_in_zero_cost_context(
        self,
        func: HirFunction,
        visiting: set[int],
    ) -> set[str] | None:
        if id(func) in visiting:
            return None
        if function_uses_exception_abi(func) and not self._function_supports_zero_cost_fast_path(func):
            return None
        visiting.add(id(func))
        try:
            return self._body_unwind_exception_names_in_zero_cost_context(getattr(func, "body", []), func, visiting)
        finally:
            visiting.remove(id(func))

    def _body_unwind_exception_names_in_zero_cost_context(
        self,
        body,
        current_func: HirFunction,
        visiting: set[int],
        clean_callable_names: set[str] | None = None,
        clean_callable_list_names: set[str] | None = None,
        clean_callable_dict_names: set[str] | None = None,
        clean_callable_tuple_names: set[str] | None = None,
        clean_callable_tuple_iterator_names: set[str] | None = None,
        clean_callable_dict_view_iterator_names: set[str] | None = None,
    ) -> set[str] | None:
        names: set[str] = set()
        clean_callable_names = set(clean_callable_names or self._clean_callable_param_names(current_func))
        clean_callable_list_names = set(clean_callable_list_names or self._clean_callable_list_param_names(current_func))
        clean_callable_dict_names = set(clean_callable_dict_names or self._clean_callable_dict_param_names(current_func))
        clean_callable_tuple_names = set(clean_callable_tuple_names or self._clean_callable_tuple_param_names(current_func))
        clean_callable_tuple_iterator_names = set(clean_callable_tuple_iterator_names or set())
        clean_callable_dict_view_iterator_names = set(clean_callable_dict_view_iterator_names or set())
        for stmt in body:
            if isinstance(stmt, HirFor):
                clean_callable_names.update(
                    self._clean_callable_targets_from_dict_view_loop(stmt, clean_callable_dict_names)
                )
                clean_callable_tuple_names.update(
                    self._clean_callable_tuple_targets_from_dict_items_loop(stmt, clean_callable_dict_names)
                )
                clean_callable_names.update(
                    self._clean_callable_targets_from_tuple_loop(stmt, clean_callable_tuple_names)
                )
                clean_callable_names.update(
                    self._clean_callable_targets_from_tuple_iterator_loop(stmt, clean_callable_tuple_iterator_names)
                )
                clean_callable_names.update(
                    self._clean_callable_targets_from_dict_view_iterator_loop(stmt, clean_callable_dict_view_iterator_names)
                )
                clean_callable_tuple_names.update(
                    self._clean_callable_tuple_targets_from_dict_items_iterator_loop(
                        stmt,
                        clean_callable_dict_view_iterator_names,
                    )
                )
            stmt_names = self._stmt_unwind_exception_names_in_zero_cost_context(
                stmt,
                current_func,
                visiting,
                clean_callable_names=clean_callable_names,
                clean_callable_list_names=clean_callable_list_names,
                clean_callable_dict_names=clean_callable_dict_names,
                clean_callable_tuple_names=clean_callable_tuple_names,
                clean_callable_tuple_iterator_names=clean_callable_tuple_iterator_names,
                clean_callable_dict_view_iterator_names=clean_callable_dict_view_iterator_names,
            )
            if stmt_names is None:
                return None
            names.update(stmt_names)
            self._update_clean_callable_context_from_stmt(
                stmt,
                clean_callable_names,
                clean_callable_list_names=clean_callable_list_names,
                clean_callable_dict_names=clean_callable_dict_names,
                clean_callable_tuple_names=clean_callable_tuple_names,
                clean_callable_tuple_iterator_names=clean_callable_tuple_iterator_names,
                clean_callable_dict_view_iterator_names=clean_callable_dict_view_iterator_names,
            )
        return names

    def _zero_cost_try_body_thrown_names(
        self,
        stmt: HirTry,
        current_func: HirFunction | None,
        visiting: set[int] | None = None,
    ) -> set[str] | None:
        return self._body_unwind_exception_names_in_zero_cost_context(
            stmt.body,
            current_func,
            visiting or set(),
        )

    def _stmt_unwind_exception_names_in_zero_cost_context(
        self,
        stmt,
        current_func: HirFunction,
        visiting: set[int],
        *,
        clean_callable_names: set[str] | None = None,
        clean_callable_list_names: set[str] | None = None,
        clean_callable_dict_names: set[str] | None = None,
        clean_callable_tuple_names: set[str] | None = None,
        clean_callable_tuple_iterator_names: set[str] | None = None,
        clean_callable_dict_view_iterator_names: set[str] | None = None,
    ) -> set[str] | None:
        clean_callable_names = clean_callable_names or self._clean_callable_param_names(current_func)
        clean_callable_list_names = clean_callable_list_names or self._clean_callable_list_param_names(current_func)
        clean_callable_dict_names = clean_callable_dict_names or self._clean_callable_dict_param_names(current_func)
        clean_callable_tuple_names = clean_callable_tuple_names or self._clean_callable_tuple_param_names(current_func)
        clean_callable_tuple_iterator_names = clean_callable_tuple_iterator_names or set()
        clean_callable_dict_view_iterator_names = clean_callable_dict_view_iterator_names or set()
        if isinstance(stmt, HirRaise):
            if not self._raise_supports_zero_cost_fast_path(stmt, visiting=visiting):
                return None
            exact_name = self._zero_cost_raise_exact_exception_name(stmt)
            if exact_name is None:
                return None
            expr_names = self._raise_expr_unwind_exception_names(stmt, visiting)
            if expr_names is None:
                return None
            return {exact_name} | expr_names
        if isinstance(stmt, HirTry):
            if self._try_finally_supports_zero_cost_normal_only(stmt, current_func=current_func, visiting=visiting):
                return set()
            if self._try_finally_supports_zero_cost_no_unwind_control_flow(stmt, current_func, visiting):
                return set()
            return self._try_unwind_exception_names_in_zero_cost_context(stmt, current_func, visiting)
        if self._stmt_uses_dynamic_exception_abi_call(
            stmt,
            clean_callable_names=clean_callable_names,
            clean_callable_list_names=clean_callable_list_names,
            clean_callable_dict_names=clean_callable_dict_names,
            clean_callable_tuple_names=clean_callable_tuple_names,
            allow_clean_vref_dispatch=True,
        ):
            return None
        if self._stmt_calls_explicit_exception_abi_function(stmt, current_func):
            return None
        expr_names = self._stmt_call_unwind_exception_names(
            stmt,
            visiting,
            current_func=current_func,
            clean_callable_names=clean_callable_names,
            clean_callable_list_names=clean_callable_list_names,
            clean_callable_dict_names=clean_callable_dict_names,
            clean_callable_tuple_names=clean_callable_tuple_names,
            clean_callable_tuple_iterator_names=clean_callable_tuple_iterator_names,
            clean_callable_dict_view_iterator_names=clean_callable_dict_view_iterator_names,
        )
        if expr_names is None:
            return None
        names = set(expr_names)
        if isinstance(stmt, HirIf):
            incoming_clean_callable_names = set(clean_callable_names)
            incoming_clean_callable_list_names = set(clean_callable_list_names)
            incoming_clean_callable_dict_names = set(clean_callable_dict_names)
            incoming_clean_callable_tuple_names = set(clean_callable_tuple_names)
            branch_clean_callable_names: list[set[str]] = []
            branch_clean_callable_list_names: list[set[str]] = []
            branch_clean_callable_dict_names: list[set[str]] = []
            branch_clean_callable_tuple_names: list[set[str]] = []
            then_clean_callable_names = set(incoming_clean_callable_names)
            then_clean_callable_list_names = set(incoming_clean_callable_list_names)
            then_clean_callable_dict_names = set(incoming_clean_callable_dict_names)
            then_clean_callable_tuple_names = set(incoming_clean_callable_tuple_names)
            branch_names = self._body_unwind_exception_names_in_zero_cost_context(
                stmt.then_body,
                current_func,
                visiting,
                then_clean_callable_names,
                then_clean_callable_list_names,
                then_clean_callable_dict_names,
                then_clean_callable_tuple_names,
                set(clean_callable_tuple_iterator_names),
                set(clean_callable_dict_view_iterator_names),
            )
            if branch_names is None:
                return None
            names.update(branch_names)
            branch_clean_callable_names.append(then_clean_callable_names)
            branch_clean_callable_list_names.append(then_clean_callable_list_names)
            branch_clean_callable_dict_names.append(then_clean_callable_dict_names)
            branch_clean_callable_tuple_names.append(then_clean_callable_tuple_names)
            for _, elif_body in stmt.elif_clauses:
                elif_clean_callable_names = set(incoming_clean_callable_names)
                elif_clean_callable_list_names = set(incoming_clean_callable_list_names)
                elif_clean_callable_dict_names = set(incoming_clean_callable_dict_names)
                elif_clean_callable_tuple_names = set(incoming_clean_callable_tuple_names)
                branch_names = self._body_unwind_exception_names_in_zero_cost_context(
                    elif_body,
                    current_func,
                    visiting,
                    elif_clean_callable_names,
                    elif_clean_callable_list_names,
                    elif_clean_callable_dict_names,
                    elif_clean_callable_tuple_names,
                    set(clean_callable_tuple_iterator_names),
                    set(clean_callable_dict_view_iterator_names),
                )
                if branch_names is None:
                    return None
                names.update(branch_names)
                branch_clean_callable_names.append(elif_clean_callable_names)
                branch_clean_callable_list_names.append(elif_clean_callable_list_names)
                branch_clean_callable_dict_names.append(elif_clean_callable_dict_names)
                branch_clean_callable_tuple_names.append(elif_clean_callable_tuple_names)
            if stmt.else_body:
                else_clean_callable_names = set(incoming_clean_callable_names)
                else_clean_callable_list_names = set(incoming_clean_callable_list_names)
                else_clean_callable_dict_names = set(incoming_clean_callable_dict_names)
                else_clean_callable_tuple_names = set(incoming_clean_callable_tuple_names)
                branch_names = self._body_unwind_exception_names_in_zero_cost_context(
                    stmt.else_body,
                    current_func,
                    visiting,
                    else_clean_callable_names,
                    else_clean_callable_list_names,
                    else_clean_callable_dict_names,
                    else_clean_callable_tuple_names,
                    set(clean_callable_tuple_iterator_names),
                    set(clean_callable_dict_view_iterator_names),
                )
                if branch_names is None:
                    return None
                names.update(branch_names)
                branch_clean_callable_names.append(else_clean_callable_names)
                branch_clean_callable_list_names.append(else_clean_callable_list_names)
                branch_clean_callable_dict_names.append(else_clean_callable_dict_names)
                branch_clean_callable_tuple_names.append(else_clean_callable_tuple_names)
            else:
                branch_clean_callable_names.append(set(incoming_clean_callable_names))
                branch_clean_callable_list_names.append(set(incoming_clean_callable_list_names))
                branch_clean_callable_dict_names.append(set(incoming_clean_callable_dict_names))
                branch_clean_callable_tuple_names.append(set(incoming_clean_callable_tuple_names))
            if branch_clean_callable_names:
                clean_callable_names.clear()
                clean_callable_names.update(set.intersection(*branch_clean_callable_names))
                clean_callable_list_names.clear()
                clean_callable_list_names.update(set.intersection(*branch_clean_callable_list_names))
                clean_callable_dict_names.clear()
                clean_callable_dict_names.update(set.intersection(*branch_clean_callable_dict_names))
                clean_callable_tuple_names.clear()
                clean_callable_tuple_names.update(set.intersection(*branch_clean_callable_tuple_names))
        elif isinstance(stmt, HirMatch):
            for case in stmt.cases:
                case_clean_callable_list_names = set(clean_callable_list_names)
                case_clean_callable_dict_names = set(clean_callable_dict_names)
                case_clean_callable_tuple_names = set(clean_callable_tuple_names)
                branch_names = self._body_unwind_exception_names_in_zero_cost_context(
                    case.body,
                    current_func,
                    visiting,
                    set(clean_callable_names),
                    case_clean_callable_list_names,
                    case_clean_callable_dict_names,
                    case_clean_callable_tuple_names,
                    set(clean_callable_tuple_iterator_names),
                    set(clean_callable_dict_view_iterator_names),
                )
                if branch_names is None:
                    return None
                names.update(branch_names)
        elif isinstance(stmt, HirWhile):
            body_names = self._body_unwind_exception_names_in_zero_cost_context(
                stmt.body,
                current_func,
                visiting,
                set(clean_callable_names),
                set(clean_callable_list_names),
                set(clean_callable_dict_names),
                set(clean_callable_tuple_names),
                set(clean_callable_tuple_iterator_names),
                set(clean_callable_dict_view_iterator_names),
            )
            if body_names is None:
                return None
            names.update(body_names)
        elif isinstance(stmt, HirFor):
            body_names = self._body_unwind_exception_names_in_zero_cost_context(
                stmt.body,
                current_func,
                visiting,
                set(clean_callable_names),
                set(clean_callable_list_names),
                set(clean_callable_dict_names),
                set(clean_callable_tuple_names),
                set(clean_callable_tuple_iterator_names),
                set(clean_callable_dict_view_iterator_names),
            )
            if body_names is None:
                return None
            names.update(body_names)
        return names

    def _try_unwind_exception_names_in_zero_cost_context(
        self,
        stmt: HirTry,
        current_func: HirFunction,
        visiting: set[int],
    ) -> set[str] | None:
        if getattr(stmt, "finally_body", None):
            return self._try_finally_unwind_exception_names_in_zero_cost_context(
                stmt,
                current_func,
                visiting,
            )
        if not stmt.except_clauses or not self._try_supports_zero_cost_fast_path(
            stmt,
            current_func=current_func,
            visiting=visiting,
        ):
            return None
        body_names = self._body_unwind_exception_names_in_zero_cost_context(stmt.body, current_func, visiting)
        if body_names is None:
            return None
        uncaught = {
            exact_name
            for exact_name in body_names
            if not self._exception_type_name_matches_any_catch(exact_name, stmt.except_clauses)
        }
        except_names: set[str] = set()
        for _, _, except_body in stmt.except_clauses:
            body_names = self._body_unwind_exception_names_in_zero_cost_context(except_body, current_func, visiting)
            if body_names is None:
                return None
            except_names.update(body_names)
        return uncaught | except_names

    def _try_finally_unwind_exception_names_in_zero_cost_context(
        self,
        stmt: HirTry,
        current_func: HirFunction,
        visiting: set[int],
    ) -> set[str] | None:
        if not self._try_finally_supports_zero_cost_unwind_cleanup(
            stmt,
            current_func=current_func,
            visiting=visiting,
        ):
            return None
        finally_names = self._body_unwind_exception_names_in_zero_cost_context(
            stmt.finally_body,
            current_func,
            visiting,
        )
        if finally_names is None:
            return None
        if self._finally_body_always_exits(stmt.finally_body):
            return finally_names
        body_names = self._body_unwind_exception_names_in_zero_cost_context(stmt.body, current_func, visiting)
        if body_names is None:
            return None
        return body_names | finally_names

    def _stmt_call_unwind_exception_names(
        self,
        stmt,
        visiting: set[int],
        *,
        current_func: HirFunction | None = None,
        clean_callable_names: set[str] | None = None,
        clean_callable_list_names: set[str] | None = None,
        clean_callable_dict_names: set[str] | None = None,
        clean_callable_tuple_names: set[str] | None = None,
        clean_callable_tuple_iterator_names: set[str] | None = None,
        clean_callable_dict_view_iterator_names: set[str] | None = None,
    ) -> set[str] | None:
        names: set[str] = set()
        for expr in self._stmt_expressions(stmt):
            for node in self._walk_expressions(expr):
                if not isinstance(node, HirCall):
                    continue
                if self._call_is_known_no_unwind_runtime_method(node):
                    continue
                if self._call_is_known_no_unwind_clean_callable_iter(
                    node,
                    clean_callable_dict_names=clean_callable_dict_names,
                    clean_callable_tuple_names=clean_callable_tuple_names,
                    clean_callable_tuple_iterator_names=clean_callable_tuple_iterator_names,
                    clean_callable_dict_view_iterator_names=clean_callable_dict_view_iterator_names,
                ):
                    continue
                vref_names = self._vref_call_unwind_exception_names(node, visiting)
                if vref_names is not None:
                    names.update(vref_names)
                    continue
                target = self._call_target_function(node)
                if isinstance(target, HirFunction):
                    thrown_names = self._function_unwind_exception_names_in_zero_cost_context(target, visiting)
                else:
                    thrown_names = self._clean_callable_call_unwind_exception_names(
                        node,
                        current_func=current_func,
                        visiting=visiting,
                        clean_callable_names=clean_callable_names,
                        clean_callable_list_names=clean_callable_list_names,
                        clean_callable_dict_names=clean_callable_dict_names,
                        clean_callable_tuple_names=clean_callable_tuple_names,
                        clean_callable_tuple_iterator_names=clean_callable_tuple_iterator_names,
                        clean_callable_dict_view_iterator_names=clean_callable_dict_view_iterator_names,
                    )
                if thrown_names is None:
                    return None
                names.update(thrown_names)
        return names

    def _clean_callable_call_unwind_exception_names(
        self,
        call: HirCall,
        *,
        current_func: HirFunction | None,
        visiting: set[int],
        clean_callable_names: set[str] | None = None,
        clean_callable_list_names: set[str] | None = None,
        clean_callable_dict_names: set[str] | None = None,
        clean_callable_tuple_names: set[str] | None = None,
        clean_callable_tuple_iterator_names: set[str] | None = None,
        clean_callable_dict_view_iterator_names: set[str] | None = None,
    ) -> set[str] | None:
        if current_func is None:
            return None
        callee = getattr(call, "callee", None)
        callee_type = self._canonical_type(getattr(callee, "resolved_type", None))
        if not isinstance(callee_type, HirFuncType):
            return None
        if not self._expr_is_clean_callable_value_or_storage_element(
            callee,
            clean_callable_names=clean_callable_names or self._clean_callable_param_names(current_func),
            clean_callable_list_names=clean_callable_list_names or self._clean_callable_list_param_names(current_func),
            clean_callable_dict_names=clean_callable_dict_names or self._clean_callable_dict_param_names(current_func),
            clean_callable_tuple_names=clean_callable_tuple_names or self._clean_callable_tuple_param_names(current_func),
        ):
            return None
        target = self._clean_callable_static_target(callee)
        if isinstance(target, HirFunction):
            return self._function_unwind_exception_names_in_zero_cost_context(target, visiting)
        # Callable values do not carry a throws set today. Treat a clean
        # callable dynamic call as potentially throwing any Cy exception; this
        # keeps BaseException/catch-all paths clean without pretending that a
        # narrower catch is statically proven.
        return {"BaseException"}

    def _clean_callable_static_target(self, expr: HirExpression | None) -> HirFunction | None:
        if not isinstance(expr, HirNameRef):
            return None
        if isinstance(expr.resolved_def, HirFunction):
            return expr.resolved_def
        target = getattr(expr, "_function_value_target", None)
        if isinstance(target, HirFunction):
            return target
        if isinstance(expr.resolved_def, HirVarDecl):
            target = getattr(expr.resolved_def, "_function_alias", None)
            if isinstance(target, HirFunction):
                return target
        return None

    def _update_clean_callable_names_from_stmt(
        self,
        stmt,
        clean_callable_names: set[str],
        *,
        clean_callable_list_names: set[str] | None = None,
        clean_callable_dict_names: set[str] | None = None,
        clean_callable_tuple_names: set[str] | None = None,
        clean_callable_tuple_iterator_names: set[str] | None = None,
        clean_callable_dict_view_iterator_names: set[str] | None = None,
    ) -> None:
        target_name = None
        value = None
        if isinstance(stmt, HirVarDecl):
            target_name = stmt.name
            value = stmt.initializer
            target_type = stmt.type_annotation or getattr(stmt, "resolved_type", None)
        elif isinstance(stmt, HirAssign) and isinstance(stmt.target, HirNameRef):
            target_name = stmt.target.name
            value = stmt.value
            target_type = getattr(stmt.target, "resolved_type", None)
        else:
            return
        if target_name is None:
            return
        if not isinstance(self._canonical_type(target_type), HirFuncType):
            clean_callable_names.discard(target_name)
            return
        if self._expr_is_clean_callable_value_or_storage_element(
            value,
            clean_callable_names=clean_callable_names,
            clean_callable_list_names=clean_callable_list_names,
            clean_callable_dict_names=clean_callable_dict_names,
            clean_callable_tuple_names=clean_callable_tuple_names,
        ):
            clean_callable_names.add(target_name)
        else:
            clean_callable_names.discard(target_name)

    def _update_clean_callable_context_from_stmt(
        self,
        stmt,
        clean_callable_names: set[str],
        *,
        clean_callable_list_names: set[str] | None = None,
        clean_callable_dict_names: set[str] | None = None,
        clean_callable_tuple_names: set[str] | None = None,
        clean_callable_tuple_iterator_names: set[str] | None = None,
        clean_callable_dict_view_iterator_names: set[str] | None = None,
    ) -> None:
        if clean_callable_list_names is not None and isinstance(stmt, HirVarDecl):
            if self._list_decl_uses_clean_callable_storage(
                stmt,
                clean_callable_names,
                clean_callable_list_names,
                clean_callable_tuple_names,
            ):
                clean_callable_list_names.add(stmt.name)
            else:
                clean_callable_list_names.discard(stmt.name)
        if clean_callable_dict_names is not None and isinstance(stmt, HirVarDecl):
            if self._dict_decl_uses_clean_callable_storage(
                stmt,
                clean_callable_names,
                clean_callable_dict_names,
                clean_callable_tuple_names,
            ):
                clean_callable_dict_names.add(stmt.name)
            else:
                clean_callable_dict_names.discard(stmt.name)
        if clean_callable_tuple_names is not None and isinstance(stmt, HirVarDecl):
            if self._tuple_decl_uses_clean_callable_storage(
                stmt,
                clean_callable_names,
                clean_callable_tuple_names,
            ):
                clean_callable_tuple_names.add(stmt.name)
            else:
                clean_callable_tuple_names.discard(stmt.name)
        if clean_callable_tuple_iterator_names is not None and isinstance(stmt, HirVarDecl):
            if self._tuple_iterator_decl_uses_clean_callable_storage(
                stmt,
                clean_callable_tuple_names,
                clean_callable_tuple_iterator_names,
            ):
                clean_callable_tuple_iterator_names.add(stmt.name)
            else:
                clean_callable_tuple_iterator_names.discard(stmt.name)
        if clean_callable_dict_view_iterator_names is not None and isinstance(stmt, HirVarDecl):
            if self._dict_view_iterator_decl_uses_clean_callable_storage(
                stmt,
                clean_callable_dict_names,
                clean_callable_dict_view_iterator_names,
            ):
                clean_callable_dict_view_iterator_names.add(stmt.name)
            else:
                clean_callable_dict_view_iterator_names.discard(stmt.name)
        if isinstance(stmt, HirAssign) and isinstance(stmt.target, HirNameRef):
            target_name = stmt.target.name
            target_type = self._canonical_type(getattr(stmt.target, "resolved_type", None))
            if clean_callable_list_names is not None and isinstance(target_type, HirListType):
                if self._expr_is_clean_callable_list_value(
                    stmt.value,
                    clean_callable_names,
                    clean_callable_list_names,
                    clean_callable_tuple_names,
                ):
                    clean_callable_list_names.add(target_name)
                else:
                    clean_callable_list_names.discard(target_name)
            if clean_callable_dict_names is not None and isinstance(target_type, HirDictType):
                if self._expr_is_clean_callable_dict_value(
                    stmt.value,
                    clean_callable_names,
                    clean_callable_dict_names,
                    clean_callable_tuple_names,
                ):
                    clean_callable_dict_names.add(target_name)
                else:
                    clean_callable_dict_names.discard(target_name)
            if clean_callable_tuple_names is not None and isinstance(target_type, HirTupleType):
                if self._expr_is_clean_callable_tuple_value(
                    stmt.value,
                    clean_callable_names,
                    clean_callable_tuple_names,
                ):
                    clean_callable_tuple_names.add(target_name)
                else:
                    clean_callable_tuple_names.discard(target_name)
            if clean_callable_tuple_iterator_names is not None and self._is_tuple_iterator_type(target_type):
                if self._expr_is_clean_callable_tuple_iterator_value(
                    stmt.value,
                    clean_callable_tuple_names,
                    clean_callable_tuple_iterator_names,
                ):
                    clean_callable_tuple_iterator_names.add(target_name)
                else:
                    clean_callable_tuple_iterator_names.discard(target_name)
            if clean_callable_dict_view_iterator_names is not None and self._is_dict_view_iterator_type(target_type):
                if self._expr_is_clean_callable_dict_view_iterator_value(
                    stmt.value,
                    clean_callable_dict_names,
                    clean_callable_dict_view_iterator_names,
                ):
                    clean_callable_dict_view_iterator_names.add(target_name)
                else:
                    clean_callable_dict_view_iterator_names.discard(target_name)
        self._update_clean_callable_names_from_stmt(
            stmt,
            clean_callable_names,
            clean_callable_list_names=clean_callable_list_names,
            clean_callable_dict_names=clean_callable_dict_names,
            clean_callable_tuple_names=clean_callable_tuple_names,
            clean_callable_tuple_iterator_names=clean_callable_tuple_iterator_names,
            clean_callable_dict_view_iterator_names=clean_callable_dict_view_iterator_names,
        )

    def _vref_call_unwind_exception_names(self, call: HirCall, visiting: set[int]) -> set[str] | None:
        if not self._vref_dynamic_call_can_use_clean_abi(call):
            return None
        callee = getattr(call, "callee", None)
        if not isinstance(callee, HirAttr):
            return None
        interface_method = getattr(call, "resolved_func", None)
        if not isinstance(interface_method, HirFunction):
            return None
        receiver_type = self._canonical_type(getattr(callee.obj, "resolved_type", None))
        if not isinstance(receiver_type, HirVrefType):
            return None
        target_names: set[str] = set()
        self._collect_runtime_vref_target_names_from_type(receiver_type, target_names)
        if not target_names:
            return None
        names: set[str] = set()
        saw_actual = False
        for target_name in target_names:
            target_cls = self._vref_class_for_target_name(target_name)
            if target_cls is None:
                return None
            for actual_cls in self._vref_runtime_classes_for_target(target_cls.name):
                actual_method = self._find_vref_clean_actual_method(actual_cls, interface_method)
                if not isinstance(actual_method, HirFunction):
                    return None
                saw_actual = True
                thrown_names = self._function_unwind_exception_names_in_zero_cost_context(
                    actual_method,
                    visiting,
                )
                if thrown_names is None:
                    thrown_names = self._legacy_vref_actual_unwind_exception_names(actual_method, visiting)
                if thrown_names is None:
                    return None
                names.update(thrown_names)
        return names if saw_actual else None

    def _legacy_vref_actual_unwind_exception_names(
        self,
        actual_method: HirFunction,
        visiting: set[int],
    ) -> set[str] | None:
        if self._function_supports_zero_cost_fast_path(actual_method):
            return None
        if id(actual_method) in visiting:
            return None
        visiting.add(id(actual_method))
        try:
            return self._body_unwind_exception_names_in_zero_cost_context(
                getattr(actual_method, "body", []),
                actual_method,
                visiting,
            )
        finally:
            visiting.remove(id(actual_method))

    def _raise_expr_unwind_exception_names(self, stmt: HirRaise, visiting: set[int]) -> set[str] | None:
        expr = stmt.expr
        if not isinstance(expr, HirCall):
            return set()
        names: set[str] = set()
        arg_exprs = list(expr.args)
        arg_exprs.extend((expr.kwargs or {}).values())
        for arg in arg_exprs:
            arg_names = self._expr_call_unwind_exception_names(arg, visiting)
            if arg_names is None:
                return None
            names.update(arg_names)
        ctor = getattr(expr, "resolved_ctor", None)
        if isinstance(ctor, HirFunction):
            ctor_names = self._function_unwind_exception_names_in_zero_cost_context(ctor, visiting)
            if ctor_names is None:
                return None
            names.update(ctor_names)
        return names

    def _expr_call_unwind_exception_names(self, expr, visiting: set[int]) -> set[str] | None:
        names: set[str] = set()
        for node in self._walk_expressions(expr):
            if not isinstance(node, HirCall):
                continue
            target = self._call_target_function(node)
            if not isinstance(target, HirFunction):
                return None
            thrown_names = self._function_unwind_exception_names_in_zero_cost_context(target, visiting)
            if thrown_names is None:
                return None
            names.update(thrown_names)
        return names

    def _raise_is_caught_by_except_clauses(self, stmt: HirRaise, except_clauses) -> bool:
        exact_name = self._zero_cost_raise_exact_exception_name(stmt)
        if exact_name is None:
            return False
        return self._exception_type_name_matches_any_catch(exact_name, except_clauses)

    def _exception_type_name_matches_any_catch(self, exact_name: str, except_clauses) -> bool:
        return any(self._exception_type_name_matches_catch(exact_name, caught_name) for caught_name, _, _ in except_clauses)

    def _zero_cost_raise_exact_exception_name(self, stmt: HirRaise) -> str | None:
        expr = stmt.expr
        if isinstance(expr, HirNameRef):
            return expr.name
        if isinstance(expr, HirCall) and isinstance(expr.callee, HirNameRef):
            return expr.callee.name
        return None

    def _exception_type_name_matches_catch(self, exact_name: str, caught_name: str | None) -> bool:
        if caught_name == "BaseException":
            return True
        if caught_name is None:
            return False
        if exact_name in BUILTIN_EXCEPTIONS:
            return exception_matches(exact_name, caught_name)
        if exact_name in getattr(self, "_class_fields", {}):
            return self._exception_class_matches(exact_name, caught_name)
        return False

    def _expr_calls_only_zero_cost_functions(self, expr) -> bool:
        for node in self._walk_expressions(expr):
            if not isinstance(node, HirCall):
                continue
            resolved = self._call_target_function(node)
            if not isinstance(resolved, HirFunction):
                return False
            if function_uses_exception_abi(resolved) and not self._function_supports_zero_cost_fast_path(resolved):
                return False
        return True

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
        current_func = getattr(self, "_current_hir_func", None) or getattr(self, "_current_func", None)
        clean_context = self._clean_callable_context_before_try(stmt, current_func)
        if self._try_except_finally_supports_zero_cost_fast_path(stmt):
            self._lower_try(self._desugar_try_except_finally(stmt))
            return
        if self._try_finally_supports_zero_cost_normal_only(stmt):
            self._lower_zero_cost_finally_normal_only(stmt)
            return
        if self._try_finally_supports_zero_cost_return_cleanup(stmt):
            self._lower_zero_cost_finally_return_cleanup(stmt)
            return
        if self._try_finally_supports_zero_cost_loop_exit_cleanup(stmt):
            if self._try_body_contains_call(stmt):
                self._lower_zero_cost_finally_control_flow_cleanup_with_unwind_region(
                    stmt,
                    region_name="zero_finally_loop_exit",
                )
            else:
                self._lower_zero_cost_finally_control_flow_cleanup(stmt)
            return
        if self._try_finally_supports_zero_cost_unwind_cleanup(stmt):
            self._lower_zero_cost_finally_unwind_cleanup(stmt)
            return
        if self._try_supports_zero_cost_fast_path(stmt, current_func=current_func, **clean_context):
            self._lower_zero_cost_try(stmt)
            return
        self._lower_explicit_state_try(stmt)

    def _clean_callable_context_before_try(
        self,
        target: HirTry,
        current_func: HirFunction | None,
    ) -> dict[str, set[str]]:
        def make_context() -> dict[str, set[str]]:
            return {
                "clean_callable_names": self._clean_callable_param_names(current_func),
                "clean_callable_list_names": self._clean_callable_list_param_names(current_func),
                "clean_callable_dict_names": self._clean_callable_dict_param_names(current_func),
                "clean_callable_set_names": self._clean_callable_set_param_names(current_func),
                "clean_callable_tuple_names": self._clean_callable_tuple_param_names(current_func),
                "clean_callable_tuple_iterator_names": set(),
                "clean_callable_dict_view_iterator_names": set(),
            }

        def copy_context(context: dict[str, set[str]]) -> dict[str, set[str]]:
            return {key: set(value) for key, value in context.items()}

        def support_context(context: dict[str, set[str]]) -> dict[str, set[str]]:
            return {
                "clean_callable_names": set(context["clean_callable_names"]),
                "clean_callable_list_names": set(context["clean_callable_list_names"]),
                "clean_callable_dict_names": set(context["clean_callable_dict_names"]),
                "clean_callable_set_names": set(context["clean_callable_set_names"]),
                "clean_callable_tuple_names": set(context["clean_callable_tuple_names"]),
            }

        def update_context_for_stmt(stmt, context: dict[str, set[str]]) -> None:
            clean_callable_names = context["clean_callable_names"]
            clean_callable_list_names = context["clean_callable_list_names"]
            clean_callable_dict_names = context["clean_callable_dict_names"]
            clean_callable_set_names = context["clean_callable_set_names"]
            clean_callable_tuple_names = context["clean_callable_tuple_names"]
            clean_callable_tuple_iterator_names = context["clean_callable_tuple_iterator_names"]
            clean_callable_dict_view_iterator_names = context["clean_callable_dict_view_iterator_names"]
            if isinstance(stmt, HirFor):
                clean_callable_names.update(
                    self._clean_callable_targets_from_dict_view_loop(stmt, clean_callable_dict_names)
                )
                clean_callable_tuple_names.update(
                    self._clean_callable_tuple_targets_from_dict_items_loop(stmt, clean_callable_dict_names)
                )
                clean_callable_names.update(
                    self._clean_callable_targets_from_set_loop(stmt, clean_callable_set_names)
                )
                clean_callable_names.update(
                    self._clean_callable_targets_from_tuple_loop(stmt, clean_callable_tuple_names)
                )
                clean_callable_names.update(
                    self._clean_callable_targets_from_tuple_iterator_loop(stmt, clean_callable_tuple_iterator_names)
                )
                clean_callable_names.update(
                    self._clean_callable_targets_from_dict_view_iterator_loop(stmt, clean_callable_dict_view_iterator_names)
                )
                clean_callable_tuple_names.update(
                    self._clean_callable_tuple_targets_from_dict_items_iterator_loop(
                        stmt,
                        clean_callable_dict_view_iterator_names,
                    )
                )
                return
            if isinstance(stmt, HirVarDecl):
                decl_type = stmt.type_annotation or getattr(stmt, "resolved_type", None)
                if self._list_decl_uses_clean_callable_storage(
                    stmt,
                    clean_callable_names,
                    clean_callable_list_names,
                    clean_callable_tuple_names,
                ):
                    clean_callable_list_names.add(stmt.name)
                else:
                    clean_callable_list_names.discard(stmt.name)
                if self._dict_decl_uses_clean_callable_storage(
                    stmt,
                    clean_callable_names,
                    clean_callable_dict_names,
                    clean_callable_tuple_names,
                ):
                    clean_callable_dict_names.add(stmt.name)
                else:
                    clean_callable_dict_names.discard(stmt.name)
                if self._set_decl_uses_clean_callable_storage(
                    stmt,
                    clean_callable_names,
                    clean_callable_set_names,
                ):
                    clean_callable_set_names.add(stmt.name)
                else:
                    clean_callable_set_names.discard(stmt.name)
                if self._tuple_decl_uses_clean_callable_storage(
                    stmt,
                    clean_callable_names,
                    clean_callable_tuple_names,
                ):
                    clean_callable_tuple_names.add(stmt.name)
                else:
                    clean_callable_tuple_names.discard(stmt.name)
                if isinstance(self._canonical_type(decl_type), HirFuncType):
                    if self._expr_is_clean_callable_value_or_storage_element(
                        stmt.initializer,
                        clean_callable_names=clean_callable_names,
                        clean_callable_list_names=clean_callable_list_names,
                        clean_callable_dict_names=clean_callable_dict_names,
                        clean_callable_tuple_names=clean_callable_tuple_names,
                    ):
                        clean_callable_names.add(stmt.name)
                    else:
                        clean_callable_names.discard(stmt.name)
                if self._tuple_iterator_decl_uses_clean_callable_storage(
                    stmt,
                    clean_callable_tuple_names,
                    clean_callable_tuple_iterator_names,
                ):
                    clean_callable_tuple_iterator_names.add(stmt.name)
                else:
                    clean_callable_tuple_iterator_names.discard(stmt.name)
                if self._dict_view_iterator_decl_uses_clean_callable_storage(
                    stmt,
                    clean_callable_dict_names,
                    clean_callable_dict_view_iterator_names,
                ):
                    clean_callable_dict_view_iterator_names.add(stmt.name)
                else:
                    clean_callable_dict_view_iterator_names.discard(stmt.name)
                return
            if isinstance(stmt, HirAssign):
                target_name = stmt.target.name if isinstance(stmt.target, HirNameRef) else None
                if target_name in clean_callable_names and not self._expr_is_clean_callable_value_or_storage_element(
                    stmt.value,
                    clean_callable_names=clean_callable_names,
                    clean_callable_list_names=clean_callable_list_names,
                    clean_callable_dict_names=clean_callable_dict_names,
                    clean_callable_tuple_names=clean_callable_tuple_names,
                    clean_callable_tuple_iterator_names=clean_callable_tuple_iterator_names,
                    clean_callable_dict_view_iterator_names=clean_callable_dict_view_iterator_names,
                ):
                    clean_callable_names.discard(target_name)
                if target_name in clean_callable_list_names and not self._expr_is_clean_callable_list_value(
                    stmt.value,
                    clean_callable_names,
                    clean_callable_list_names,
                    clean_callable_tuple_names,
                ):
                    clean_callable_list_names.discard(target_name)
                if target_name in clean_callable_dict_names and not self._expr_is_clean_callable_dict_value(
                    stmt.value,
                    clean_callable_names,
                    clean_callable_dict_names,
                    clean_callable_tuple_names,
                ):
                    clean_callable_dict_names.discard(target_name)
                if target_name in clean_callable_set_names and not self._expr_is_clean_callable_set_value(
                    stmt.value,
                    clean_callable_names,
                    clean_callable_set_names,
                ):
                    clean_callable_set_names.discard(target_name)
                if target_name in clean_callable_tuple_names and not self._expr_is_clean_callable_tuple_value(
                    stmt.value,
                    clean_callable_names,
                    clean_callable_tuple_names,
                ):
                    clean_callable_tuple_names.discard(target_name)

        def visit_body(body, context: dict[str, set[str]]) -> dict[str, set[str]] | None:
            for stmt in body:
                if stmt is target:
                    return support_context(context)
                if isinstance(stmt, HirIf):
                    found = visit_body(stmt.then_body, copy_context(context))
                    if found is not None:
                        return found
                    for _, elif_body in stmt.elif_clauses:
                        found = visit_body(elif_body, copy_context(context))
                        if found is not None:
                            return found
                    if stmt.else_body:
                        found = visit_body(stmt.else_body, copy_context(context))
                        if found is not None:
                            return found
                    update_context_for_stmt(stmt, context)
                    continue
                if isinstance(stmt, HirMatch):
                    for case in stmt.cases:
                        found = visit_body(case.body, copy_context(context))
                        if found is not None:
                            return found
                    update_context_for_stmt(stmt, context)
                    continue
                if isinstance(stmt, HirFor):
                    loop_context = copy_context(context)
                    update_context_for_stmt(stmt, loop_context)
                    found = visit_body(stmt.body, loop_context)
                    if found is not None:
                        return found
                    update_context_for_stmt(stmt, context)
                    continue
                if isinstance(stmt, HirWhile):
                    found = visit_body(stmt.body, copy_context(context))
                    if found is not None:
                        return found
                    update_context_for_stmt(stmt, context)
                    continue
                if isinstance(stmt, HirTry):
                    found = visit_body(stmt.body, copy_context(context))
                    if found is not None:
                        return found
                    for _, _, except_body in stmt.except_clauses:
                        found = visit_body(except_body, copy_context(context))
                        if found is not None:
                            return found
                    found = visit_body(stmt.finally_body, copy_context(context))
                    if found is not None:
                        return found
                    update_context_for_stmt(stmt, context)
                    continue
                update_context_for_stmt(stmt, context)
            return None

        context = make_context()
        if current_func is None:
            return support_context(context)
        return visit_body(getattr(current_func, "body", []), context) or support_context(context)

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

    def _try_supports_zero_cost_fast_path(
        self,
        stmt: HirTry,
        current_func: HirFunction | None = None,
        visiting: set[int] | None = None,
        clean_callable_names: set[str] | None = None,
        clean_callable_list_names: set[str] | None = None,
        clean_callable_dict_names: set[str] | None = None,
        clean_callable_set_names: set[str] | None = None,
        clean_callable_tuple_names: set[str] | None = None,
    ) -> bool:
        current_func = current_func or getattr(self, "_current_hir_func", None) or getattr(self, "_current_func", None)
        if visiting is None:
            visiting = set()
        if self._try_except_finally_supports_zero_cost_fast_path(
            stmt,
            current_func=current_func,
            visiting=visiting,
        ):
            return True
        if self._try_finally_supports_zero_cost_normal_only(stmt, current_func=current_func, visiting=visiting):
            return True
        if self._try_finally_supports_zero_cost_return_cleanup(
            stmt,
            current_func=current_func,
            visiting=visiting,
        ):
            return True
        if self._try_finally_supports_zero_cost_loop_exit_cleanup(
            stmt,
            current_func=current_func,
            visiting=visiting,
        ):
            return True
        if self._try_finally_supports_zero_cost_unwind_cleanup(
            stmt,
            current_func=current_func,
            visiting=visiting,
        ):
            return True
        if current_func is not None and not self._uses_zero_cost_exceptions(current_func):
            return False
        if not stmt.except_clauses:
            return False
        if getattr(stmt, "finally_body", None):
            return False
        thrown_names = self._zero_cost_try_body_thrown_names(stmt, current_func, visiting)
        clean_callable_names = set(clean_callable_names or self._clean_callable_param_names(current_func))
        for nested in self._walk_try_body_statements_skipping_zero_cost_nested_try(
            stmt.body,
            current_func,
            visiting,
        ):
            if nested is stmt:
                continue
            if isinstance(nested, HirRaise):
                if not self._raise_supports_zero_cost_fast_path(nested, visiting=visiting):
                    return False
                continue
            if isinstance(nested, HirReturn):
                if self._stmt_uses_dynamic_exception_abi_call(
                    nested,
                    clean_callable_names=clean_callable_names,
                    clean_callable_list_names=clean_callable_list_names,
                    clean_callable_dict_names=clean_callable_dict_names,
                    clean_callable_set_names=clean_callable_set_names,
                    clean_callable_tuple_names=clean_callable_tuple_names,
                    allow_clean_vref_dispatch=True,
                ):
                    return False
                continue
            if isinstance(nested, HirTry):
                if not self._nested_try_can_be_lowered_in_zero_cost_try_body(
                    nested,
                    current_func,
                    visiting,
                ):
                    return False
                continue
            if isinstance(nested, (HirBreak, HirContinue)):
                continue
            if self._stmt_has_unwind_call_with_cleanup_temporary(nested, current_func, visiting):
                return False
            if self._stmt_uses_dynamic_exception_abi_call(
                nested,
                clean_callable_names=clean_callable_names,
                clean_callable_list_names=clean_callable_list_names,
                clean_callable_dict_names=clean_callable_dict_names,
                clean_callable_set_names=clean_callable_set_names,
                clean_callable_tuple_names=clean_callable_tuple_names,
                allow_clean_vref_dispatch=True,
            ):
                return False
            self._update_clean_callable_names_from_stmt(
                nested,
                clean_callable_names,
                clean_callable_list_names=clean_callable_list_names,
                clean_callable_dict_names=clean_callable_dict_names,
                clean_callable_tuple_names=clean_callable_tuple_names,
            )
        for caught_name, as_name, body in stmt.except_clauses:
            if caught_name not in BUILTIN_EXCEPTIONS and caught_name not in getattr(self, "_class_fields", {}):
                return False
            if self._zero_cost_catch_binding_needs_dynamic_payload(caught_name, as_name, body, thrown_names):
                return False
            record_view_aliases = (
                self._except_binding_record_view_alias_info(
                    as_name,
                    body,
                    payload_field_allowed=self._zero_cost_payload_field_has_unique_user_exception(
                        caught_name,
                        thrown_names,
                    ),
                )[0]
                if as_name
                else set()
            )
            clean_callable_names = set(self._clean_callable_param_names(current_func))
            clean_callable_list_names = set(self._clean_callable_list_param_names(current_func))
            clean_callable_dict_names = set(self._clean_callable_dict_param_names(current_func))
            clean_callable_tuple_names = set(self._clean_callable_tuple_param_names(current_func))
            clean_callable_tuple_iterator_names: set[str] = set()
            clean_callable_dict_view_iterator_names: set[str] = set()
            if not self._zero_cost_catch_body_supports_fast_path(
                body,
                caught_name=caught_name,
                as_name=as_name,
                thrown_names=thrown_names,
                record_view_aliases=record_view_aliases,
                current_func=current_func,
                visiting=visiting,
                clean_callable_names=clean_callable_names,
                clean_callable_list_names=clean_callable_list_names,
                clean_callable_dict_names=clean_callable_dict_names,
                clean_callable_tuple_names=clean_callable_tuple_names,
                clean_callable_tuple_iterator_names=clean_callable_tuple_iterator_names,
                clean_callable_dict_view_iterator_names=clean_callable_dict_view_iterator_names,
            ):
                return False
        return True

    def _zero_cost_catch_body_supports_fast_path(
        self,
        body,
        *,
        caught_name: str | None,
        as_name: str | None,
        thrown_names: set[str] | None,
        record_view_aliases: set[str],
        current_func: HirFunction | None,
        visiting: set[int],
        clean_callable_names: set[str],
        clean_callable_list_names: set[str],
        clean_callable_dict_names: set[str],
        clean_callable_tuple_names: set[str],
        clean_callable_tuple_iterator_names: set[str],
        clean_callable_dict_view_iterator_names: set[str],
    ) -> bool:
        for nested in body:
            if isinstance(nested, HirFor):
                clean_callable_names.update(
                    self._clean_callable_targets_from_dict_view_loop(nested, clean_callable_dict_names)
                )
                clean_callable_tuple_names.update(
                    self._clean_callable_tuple_targets_from_dict_items_loop(nested, clean_callable_dict_names)
                )
                clean_callable_names.update(
                    self._clean_callable_targets_from_tuple_loop(nested, clean_callable_tuple_names)
                )
                clean_callable_names.update(
                    self._clean_callable_targets_from_tuple_iterator_loop(nested, clean_callable_tuple_iterator_names)
                )
                clean_callable_names.update(
                    self._clean_callable_targets_from_dict_view_iterator_loop(
                        nested,
                        clean_callable_dict_view_iterator_names,
                    )
                )
                clean_callable_tuple_names.update(
                    self._clean_callable_tuple_targets_from_dict_items_iterator_loop(
                        nested,
                        clean_callable_dict_view_iterator_names,
                    )
                )
            if isinstance(nested, HirIf):
                if not self._zero_cost_catch_stmt_supports_fast_path(
                    nested,
                    caught_name=caught_name,
                    as_name=as_name,
                    body=body,
                    thrown_names=thrown_names,
                    record_view_aliases=record_view_aliases,
                    current_func=current_func,
                    visiting=visiting,
                    clean_callable_names=clean_callable_names,
                    clean_callable_list_names=clean_callable_list_names,
                    clean_callable_dict_names=clean_callable_dict_names,
                    clean_callable_tuple_names=clean_callable_tuple_names,
                    clean_callable_tuple_iterator_names=clean_callable_tuple_iterator_names,
                    clean_callable_dict_view_iterator_names=clean_callable_dict_view_iterator_names,
                ):
                    return False
                incoming = {
                    "names": set(clean_callable_names),
                    "lists": set(clean_callable_list_names),
                    "dicts": set(clean_callable_dict_names),
                    "tuples": set(clean_callable_tuple_names),
                    "tuple_iterators": set(clean_callable_tuple_iterator_names),
                    "dict_view_iterators": set(clean_callable_dict_view_iterator_names),
                }
                branch_sets: list[dict[str, set[str]]] = []
                then_context = {key: set(value) for key, value in incoming.items()}
                if not self._zero_cost_catch_body_supports_fast_path(
                    nested.then_body,
                    caught_name=caught_name,
                    as_name=as_name,
                    thrown_names=thrown_names,
                    record_view_aliases=record_view_aliases,
                    current_func=current_func,
                    visiting=visiting,
                    clean_callable_names=then_context["names"],
                        clean_callable_list_names=then_context["lists"],
                        clean_callable_dict_names=then_context["dicts"],
                        clean_callable_tuple_names=then_context["tuples"],
                        clean_callable_tuple_iterator_names=then_context["tuple_iterators"],
                        clean_callable_dict_view_iterator_names=then_context["dict_view_iterators"],
                    ):
                        return False
                branch_sets.append(then_context)
                for _, elif_body in nested.elif_clauses:
                    elif_context = {key: set(value) for key, value in incoming.items()}
                    if not self._zero_cost_catch_body_supports_fast_path(
                        elif_body,
                        caught_name=caught_name,
                        as_name=as_name,
                        thrown_names=thrown_names,
                        record_view_aliases=record_view_aliases,
                        current_func=current_func,
                        visiting=visiting,
                        clean_callable_names=elif_context["names"],
                            clean_callable_list_names=elif_context["lists"],
                            clean_callable_dict_names=elif_context["dicts"],
                            clean_callable_tuple_names=elif_context["tuples"],
                            clean_callable_tuple_iterator_names=elif_context["tuple_iterators"],
                            clean_callable_dict_view_iterator_names=elif_context["dict_view_iterators"],
                        ):
                            return False
                    branch_sets.append(elif_context)
                if nested.else_body:
                    else_context = {key: set(value) for key, value in incoming.items()}
                    if not self._zero_cost_catch_body_supports_fast_path(
                        nested.else_body,
                        caught_name=caught_name,
                        as_name=as_name,
                        thrown_names=thrown_names,
                        record_view_aliases=record_view_aliases,
                        current_func=current_func,
                        visiting=visiting,
                        clean_callable_names=else_context["names"],
                        clean_callable_list_names=else_context["lists"],
                        clean_callable_dict_names=else_context["dicts"],
                        clean_callable_tuple_names=else_context["tuples"],
                        clean_callable_tuple_iterator_names=else_context["tuple_iterators"],
                        clean_callable_dict_view_iterator_names=else_context["dict_view_iterators"],
                    ):
                        return False
                    branch_sets.append(else_context)
                else:
                    branch_sets.append({key: set(value) for key, value in incoming.items()})
                clean_callable_names.clear()
                clean_callable_names.update(set.intersection(*(branch["names"] for branch in branch_sets)))
                clean_callable_list_names.clear()
                clean_callable_list_names.update(set.intersection(*(branch["lists"] for branch in branch_sets)))
                clean_callable_dict_names.clear()
                clean_callable_dict_names.update(set.intersection(*(branch["dicts"] for branch in branch_sets)))
                clean_callable_tuple_names.clear()
                clean_callable_tuple_names.update(set.intersection(*(branch["tuples"] for branch in branch_sets)))
                clean_callable_tuple_iterator_names.clear()
                clean_callable_tuple_iterator_names.update(
                    set.intersection(*(branch["tuple_iterators"] for branch in branch_sets))
                )
                clean_callable_dict_view_iterator_names.clear()
                clean_callable_dict_view_iterator_names.update(
                    set.intersection(*(branch["dict_view_iterators"] for branch in branch_sets))
                )
                continue
            if isinstance(nested, HirMatch):
                if not self._zero_cost_catch_stmt_supports_fast_path(
                    nested,
                    caught_name=caught_name,
                    as_name=as_name,
                    body=body,
                    thrown_names=thrown_names,
                    record_view_aliases=record_view_aliases,
                    current_func=current_func,
                    visiting=visiting,
                    clean_callable_names=clean_callable_names,
                    clean_callable_list_names=clean_callable_list_names,
                    clean_callable_dict_names=clean_callable_dict_names,
                    clean_callable_tuple_names=clean_callable_tuple_names,
                    clean_callable_tuple_iterator_names=clean_callable_tuple_iterator_names,
                    clean_callable_dict_view_iterator_names=clean_callable_dict_view_iterator_names,
                ):
                    return False
                for case in nested.cases:
                    case_names = set(clean_callable_names)
                    case_list_names = set(clean_callable_list_names)
                    case_dict_names = set(clean_callable_dict_names)
                    case_tuple_names = set(clean_callable_tuple_names)
                    case_tuple_iterator_names = set(clean_callable_tuple_iterator_names)
                    case_dict_view_iterator_names = set(clean_callable_dict_view_iterator_names)
                    if not self._zero_cost_catch_body_supports_fast_path(
                        case.body,
                        caught_name=caught_name,
                        as_name=as_name,
                        thrown_names=thrown_names,
                        record_view_aliases=record_view_aliases,
                        current_func=current_func,
                        visiting=visiting,
                        clean_callable_names=case_names,
                        clean_callable_list_names=case_list_names,
                        clean_callable_dict_names=case_dict_names,
                        clean_callable_tuple_names=case_tuple_names,
                        clean_callable_tuple_iterator_names=case_tuple_iterator_names,
                        clean_callable_dict_view_iterator_names=case_dict_view_iterator_names,
                    ):
                        return False
                continue
            if not self._zero_cost_catch_stmt_supports_fast_path(
                nested,
                caught_name=caught_name,
                as_name=as_name,
                body=body,
                thrown_names=thrown_names,
                record_view_aliases=record_view_aliases,
                current_func=current_func,
                visiting=visiting,
                clean_callable_names=clean_callable_names,
                clean_callable_list_names=clean_callable_list_names,
                clean_callable_dict_names=clean_callable_dict_names,
                clean_callable_tuple_names=clean_callable_tuple_names,
                clean_callable_tuple_iterator_names=clean_callable_tuple_iterator_names,
                clean_callable_dict_view_iterator_names=clean_callable_dict_view_iterator_names,
            ):
                return False
            self._update_clean_callable_context_from_stmt(
                nested,
                clean_callable_names,
                clean_callable_list_names=clean_callable_list_names,
                clean_callable_dict_names=clean_callable_dict_names,
                clean_callable_tuple_names=clean_callable_tuple_names,
                clean_callable_tuple_iterator_names=clean_callable_tuple_iterator_names,
                clean_callable_dict_view_iterator_names=clean_callable_dict_view_iterator_names,
            )
        return True

    def _zero_cost_catch_stmt_supports_fast_path(
        self,
        nested,
        *,
        caught_name: str | None,
        as_name: str | None,
        body,
        thrown_names: set[str] | None,
        record_view_aliases: set[str],
        current_func: HirFunction | None,
        visiting: set[int],
        clean_callable_names: set[str],
        clean_callable_list_names: set[str],
        clean_callable_dict_names: set[str],
        clean_callable_tuple_names: set[str],
        clean_callable_tuple_iterator_names: set[str],
        clean_callable_dict_view_iterator_names: set[str],
    ) -> bool:
        if isinstance(nested, HirRaise):
            if nested.expr is None:
                return True
            if self._is_exception_record_raise(nested):
                return True
            if as_name and isinstance(nested.expr, HirNameRef) and nested.expr.name == as_name:
                return True
            if isinstance(nested.expr, HirNameRef) and nested.expr.name in record_view_aliases:
                return True
            if self._is_user_exception_object_raise(nested):
                return True
            return self._zero_cost_catch_new_exception_raise_supported(
                nested,
                current_func=current_func,
                visiting=visiting,
            )
        if isinstance(nested, HirReturn):
            if self._stmt_uses_dynamic_exception_abi_call(
                nested,
                clean_callable_names=clean_callable_names,
                clean_callable_list_names=clean_callable_list_names,
                clean_callable_dict_names=clean_callable_dict_names,
                clean_callable_tuple_names=clean_callable_tuple_names,
                allow_clean_vref_dispatch=True,
            ):
                return False
            if current_func is not None and self._stmt_calls_explicit_exception_abi_function(nested, current_func):
                return False
            return self._zero_cost_catch_return_is_supported(caught_name, as_name, body, thrown_names)
        if isinstance(nested, HirTry):
            return self._nested_try_does_not_unwind_in_zero_cost_context(
                nested,
                current_func,
                visiting,
            ) or self._nested_try_unwind_can_leave_zero_cost_catch_body(
                nested,
                current_func,
                visiting,
            )
        if isinstance(nested, (HirBreak, HirContinue)):
            return False
        if isinstance(nested, HirVarDecl) and not self._zero_cost_catch_var_decl_supports_fast_path(
            nested,
            clean_callable_names=clean_callable_names,
            clean_callable_list_names=clean_callable_list_names,
            clean_callable_dict_names=clean_callable_dict_names,
            clean_callable_tuple_names=clean_callable_tuple_names,
            clean_callable_tuple_iterator_names=clean_callable_tuple_iterator_names,
            clean_callable_dict_view_iterator_names=clean_callable_dict_view_iterator_names,
        ):
            return False
        if self._stmt_has_unwind_call_with_cleanup_temporary(nested, current_func, visiting):
            return False
        if self._stmt_uses_dynamic_exception_abi_call(
            nested,
            clean_callable_names=clean_callable_names,
            clean_callable_list_names=clean_callable_list_names,
            clean_callable_dict_names=clean_callable_dict_names,
            clean_callable_tuple_names=clean_callable_tuple_names,
            allow_clean_vref_dispatch=True,
        ):
            return False
        if self._stmt_calls_explicit_exception_abi_function(nested, current_func):
            return False
        return True

    def _zero_cost_catch_var_decl_supports_fast_path(
        self,
        stmt: HirVarDecl,
        *,
        clean_callable_names: set[str],
        clean_callable_list_names: set[str],
        clean_callable_dict_names: set[str],
        clean_callable_tuple_names: set[str],
        clean_callable_tuple_iterator_names: set[str],
        clean_callable_dict_view_iterator_names: set[str],
    ) -> bool:
        typ = stmt.type_annotation or stmt.resolved_type
        if self._type_supports_zero_cost_fast_path(typ):
            return True
        if self._type_is_top_level_vref_tuple(typ) and not self._expr_creates_cleanup_temporary(stmt.initializer):
            return True
        if self._type_is_top_level_vref_list(typ) or self._type_is_top_level_vref_dict_value(typ):
            return True
        return (
            self._list_decl_uses_clean_callable_storage(
                stmt,
                clean_callable_names,
                clean_callable_list_names,
                clean_callable_tuple_names,
            )
            or self._dict_decl_uses_clean_callable_storage(
                stmt,
                clean_callable_names,
                clean_callable_dict_names,
                clean_callable_tuple_names,
            )
            or self._tuple_decl_uses_clean_callable_storage(
                stmt,
                clean_callable_names,
                clean_callable_tuple_names,
            )
            or self._tuple_iterator_decl_uses_clean_callable_storage(
                stmt,
                clean_callable_tuple_names,
                clean_callable_tuple_iterator_names,
            )
            or self._dict_view_iterator_decl_uses_clean_callable_storage(
                stmt,
                clean_callable_dict_names,
                clean_callable_dict_view_iterator_names,
            )
        )

    def _try_except_finally_supports_zero_cost_fast_path(
        self,
        stmt: HirTry,
        current_func: HirFunction | None = None,
        visiting: set[int] | None = None,
    ) -> bool:
        if not stmt.except_clauses or not getattr(stmt, "finally_body", None):
            return False
        current_func = current_func or getattr(self, "_current_hir_func", None) or getattr(self, "_current_func", None)
        if current_func is not None and not self._uses_zero_cost_exceptions(current_func):
            return False
        return self._try_supports_zero_cost_fast_path(
            self._desugar_try_except_finally(stmt),
            current_func=current_func,
            visiting=visiting,
        )

    def _desugar_try_except_finally(self, stmt: HirTry) -> HirTry:
        inner = HirTry(
            body=stmt.body,
            except_clauses=stmt.except_clauses,
            finally_body=[],
        )
        if hasattr(stmt, "_except_decls"):
            inner._except_decls = getattr(stmt, "_except_decls")
        return HirTry(
            body=[inner],
            except_clauses=[],
            finally_body=stmt.finally_body,
        )

    def _stmt_has_unwind_call_with_cleanup_temporary(
        self,
        stmt,
        current_func: HirFunction | None,
        visiting: set[int],
    ) -> bool:
        for expr in self._stmt_expressions(stmt):
            for node in self._walk_expressions(expr):
                if not isinstance(node, HirCall):
                    continue
                resolved = self._call_target_function(node)
                if not isinstance(resolved, HirFunction):
                    continue
                if current_func is not None and resolved is current_func:
                    return True
                if not self._function_may_unwind_in_zero_cost_context(resolved, visiting):
                    continue
                args = list(getattr(node, "args", []) or [])
                kwargs = getattr(node, "kwargs", None) or {}
                args.extend(kwargs.values())
                if any(self._expr_creates_cleanup_temporary(arg) for arg in args):
                    return True
        return False

    def _expr_creates_cleanup_temporary(self, expr: HirExpression) -> bool:
        for node in self._walk_expressions(expr):
            if isinstance(node, HirNewExpr):
                return True
            if isinstance(node, HirCall) and self._type_needs_cleanup(getattr(node, "resolved_type", None)):
                return True
        return False

    def _zero_cost_catch_binding_needs_dynamic_payload(
        self,
        caught_name: str | None,
        as_name: str | None,
        body,
        thrown_names: set[str] | None = None,
    ) -> bool:
        if not as_name:
            return False
        use_kind = self._except_binding_use_kind(as_name, body, caught_name, thrown_names)
        if use_kind is _ExceptBindingUseKind.UNUSED:
            return False
        if self._zero_cost_catch_payload_class_name(caught_name) is not None:
            return False
        if thrown_names is not None and not any(
            self._exception_class_matches(exact_name, caught_name)
            for exact_name in thrown_names
            if exact_name in getattr(self, "_class_fields", {})
        ):
            return False
        if use_kind is _ExceptBindingUseKind.ZERO_COST_RECORD_VIEW:
            return False
        if (
            use_kind is _ExceptBindingUseKind.PAYLOAD_FIELD
            and self._zero_cost_payload_field_has_unique_user_exception(caught_name, thrown_names)
        ):
            return False
        return any(
            self._exception_class_matches(class_name, caught_name)
            for class_name in getattr(self, "_class_fields", {})
        )

    def _zero_cost_payload_field_has_unique_user_exception(
        self,
        caught_name: str | None,
        thrown_names: set[str] | None,
    ) -> bool:
        if thrown_names is None:
            return False
        matching_user_exceptions = [
            exact_name
            for exact_name in thrown_names
            if exact_name in getattr(self, "_class_fields", {})
            and self._exception_class_matches(exact_name, caught_name)
        ]
        return len(matching_user_exceptions) <= 1

    def _except_binding_use_kind(
        self,
        name: str,
        body,
        caught_name: str | None = None,
        thrown_names: set[str] | None = None,
    ) -> _ExceptBindingUseKind:
        record_view_aliases, ignored_invalid_aliases = self._except_binding_record_view_alias_info(
            name,
            body,
            payload_field_allowed=self._zero_cost_payload_field_has_unique_user_exception(
                caught_name,
                thrown_names,
            ),
        )
        use_kind = _ExceptBindingUseKind.UNUSED
        for stmt in self._walk_statements(body):
            if self._stmt_is_except_binding_current_reraise(stmt, name, record_view_aliases):
                use_kind = self._merge_except_binding_use_kinds(
                    use_kind,
                    _ExceptBindingUseKind.ZERO_COST_RECORD_VIEW,
                )
                continue
            if self._stmt_is_except_binding_record_view_alias_binding(stmt, name, record_view_aliases):
                use_kind = self._merge_except_binding_use_kinds(
                    use_kind,
                    _ExceptBindingUseKind.ZERO_COST_RECORD_VIEW,
                )
                continue
            if self._stmt_is_ignored_invalid_record_view_alias_binding(
                stmt,
                {name, *record_view_aliases},
                ignored_invalid_aliases,
            ):
                continue
            for expr in self._stmt_expressions(stmt):
                if self._expr_references_names(expr, ignored_invalid_aliases):
                    return _ExceptBindingUseKind.DYNAMIC_PAYLOAD
                expr_use_kind = self._expr_except_binding_use_kind(name, expr, record_view_aliases)
                if expr_use_kind is _ExceptBindingUseKind.DYNAMIC_PAYLOAD:
                    return _ExceptBindingUseKind.DYNAMIC_PAYLOAD
                use_kind = self._merge_except_binding_use_kinds(use_kind, expr_use_kind)
        return use_kind

    def _except_binding_record_view_alias_info(
        self,
        name: str,
        body,
        *,
        payload_field_allowed: bool = False,
    ) -> tuple[set[str], set[str]]:
        alias_sources, invalid_aliases = self._except_binding_record_view_alias_sources(name, body)
        aliases: set[str] = set()
        while True:
            changed = False
            for alias, source in alias_sources.items():
                if alias == name or alias in aliases:
                    continue
                if source != name and source not in aliases:
                    continue
                aliases.add(alias)
                changed = True
            if not changed:
                return (
                    (aliases, invalid_aliases)
                    if self._except_binding_aliases_are_record_view_only(
                        name,
                        aliases,
                        invalid_aliases,
                        body,
                        payload_field_allowed=payload_field_allowed,
                    )
                    else (set(), aliases | invalid_aliases)
                )

    def _except_binding_record_view_alias_sources(self, name: str, body) -> tuple[dict[str, str], set[str]]:
        sources: dict[str, str] = {}
        invalid: set[str] = set()
        known_names = {name}
        for stmt in self._walk_statements(body):
            alias_name, source_name = self._except_binding_alias_pair(stmt)
            if alias_name is None or source_name is None:
                continue
            if source_name not in known_names:
                continue
            if alias_name in sources:
                sources[alias_name] = source_name
                known_names.add(alias_name)
                continue
            sources[alias_name] = source_name
            known_names.add(alias_name)
        for alias_name in invalid:
            sources.pop(alias_name, None)
        return sources, invalid

    def _except_binding_aliases_are_record_view_only(
        self,
        name: str,
        aliases: set[str],
        invalid_aliases: set[str],
        body,
        *,
        payload_field_allowed: bool = False,
    ) -> bool:
        record_view_names = {name, *aliases}
        allowed_use_kinds = {
            _ExceptBindingUseKind.UNUSED,
            _ExceptBindingUseKind.ZERO_COST_RECORD_VIEW,
        }
        if payload_field_allowed:
            allowed_use_kinds.add(_ExceptBindingUseKind.PAYLOAD_FIELD)
        for stmt in self._walk_statements(body):
            if self._stmt_is_except_binding_current_reraise(stmt, name, aliases):
                continue
            if self._stmt_is_record_view_alias_binding(stmt, record_view_names):
                continue
            if self._stmt_is_ignored_invalid_record_view_alias_binding(stmt, record_view_names, invalid_aliases):
                continue
            for alias in aliases:
                if self._stmt_redefines_name(stmt, alias):
                    return False
            for expr in self._stmt_expressions(stmt):
                if self._expr_references_names(expr, invalid_aliases):
                    return False
                use_kind = self._expr_except_binding_use_kind(name, expr, aliases)
                if use_kind not in allowed_use_kinds:
                    return False
        return True

    def _stmt_is_except_binding_record_view_alias_binding(
        self,
        stmt,
        name: str,
        aliases: set[str],
    ) -> bool:
        alias_name = self._except_binding_alias_name_from(stmt, {name, *aliases})
        return alias_name in aliases

    def _except_binding_alias_name_from(self, stmt, names: set[str]) -> str | None:
        alias_name, source_name = self._except_binding_alias_pair(stmt)
        if source_name in names:
            return alias_name
        return None

    def _stmt_is_record_view_alias_binding(self, stmt, names: set[str]) -> bool:
        alias_name, source_name = self._except_binding_alias_pair(stmt)
        return alias_name in names and source_name in names

    def _stmt_is_ignored_invalid_record_view_alias_binding(
        self,
        stmt,
        record_view_names: set[str],
        invalid_aliases: set[str],
    ) -> bool:
        alias_name, source_name = self._except_binding_alias_pair(stmt)
        return alias_name in invalid_aliases and source_name in record_view_names

    def _except_binding_alias_pair(self, stmt) -> tuple[str | None, str | None]:
        if (
            isinstance(stmt, HirVarDecl)
            and not stmt.is_global
            and not stmt.is_nonlocal
            and isinstance(stmt.initializer, HirNameRef)
        ):
            return stmt.name, stmt.initializer.name
        if (
            isinstance(stmt, HirAssign)
            and isinstance(stmt.target, HirNameRef)
            and isinstance(stmt.value, HirNameRef)
        ):
            return stmt.target.name, stmt.value.name
        return None, None

    def _stmt_redefines_name(self, stmt, name: str) -> bool:
        if isinstance(stmt, HirVarDecl) and stmt.name == name:
            return True
        if isinstance(stmt, HirAssign):
            target = stmt.target
            if isinstance(target, HirNameRef) and target.name == name:
                return True
            if self._expr_except_binding_use_kind(name, target) is not _ExceptBindingUseKind.UNUSED:
                return True
        return False

    def _expr_references_names(self, expr, names: set[str]) -> bool:
        if not names or not isinstance(expr, HirExpression):
            return False
        return any(
            isinstance(node, HirNameRef) and node.name in names
            for node in self._walk_expressions(expr)
        )

    def _merge_except_binding_use_kinds(
        self,
        lhs: _ExceptBindingUseKind,
        rhs: _ExceptBindingUseKind,
    ) -> _ExceptBindingUseKind:
        precedence = {
            _ExceptBindingUseKind.UNUSED: 0,
            _ExceptBindingUseKind.ZERO_COST_RECORD_VIEW: 1,
            _ExceptBindingUseKind.PAYLOAD_FIELD: 2,
            _ExceptBindingUseKind.DYNAMIC_PAYLOAD: 3,
        }
        return lhs if precedence[lhs] >= precedence[rhs] else rhs

    def _stmt_is_except_binding_current_reraise(
        self,
        stmt,
        name: str,
        aliases: set[str] | None = None,
    ) -> bool:
        if not isinstance(stmt, HirRaise):
            return False
        expr = stmt.expr
        names = {name}
        if aliases:
            names.update(aliases)
        return (
            isinstance(expr, HirNameRef)
            and expr.name in names
            and (expr.name != name or self._is_except_binding_reraise(stmt))
        )

    def _expr_except_binding_use_kind(
        self,
        name: str,
        expr,
        record_view_aliases: set[str] | None = None,
    ) -> _ExceptBindingUseKind:
        if not isinstance(expr, HirExpression):
            return _ExceptBindingUseKind.UNUSED
        record_view_names = {name}
        if record_view_aliases:
            record_view_names.update(record_view_aliases)
        if self._expr_is_record_payload_none_check(record_view_names, expr):
            return _ExceptBindingUseKind.ZERO_COST_RECORD_VIEW
        if self._expr_is_except_binding_type_id_view(record_view_names, expr):
            return _ExceptBindingUseKind.ZERO_COST_RECORD_VIEW
        if (
            isinstance(expr, HirAttr)
            and isinstance(expr.obj, HirNameRef)
            and expr.obj.name == name
            and expr.name == "payload"
        ):
            return _ExceptBindingUseKind.PAYLOAD_FIELD
        if (
            isinstance(expr, HirAttr)
            and isinstance(expr.obj, HirNameRef)
            and record_view_aliases
            and expr.obj.name in record_view_aliases
            and expr.name == "payload"
        ):
            return _ExceptBindingUseKind.PAYLOAD_FIELD
        if (
            isinstance(expr, HirAttr)
            and isinstance(expr.obj, HirNameRef)
            and expr.obj.name in record_view_names
            and expr.name in _ZERO_COST_RECORD_ONLY_BINDING_FIELDS
        ):
            return _ExceptBindingUseKind.ZERO_COST_RECORD_VIEW
        call_use_kind = self._expr_exception_record_view_call_use_kind(record_view_names, expr)
        if call_use_kind is not _ExceptBindingUseKind.UNUSED:
            return call_use_kind
        if isinstance(expr, HirNameRef) and expr.name in record_view_names:
            return _ExceptBindingUseKind.DYNAMIC_PAYLOAD

        use_kind = _ExceptBindingUseKind.UNUSED
        for child in direct_hir_children(expr):
            child_use_kind = self._expr_except_binding_use_kind(name, child, record_view_aliases)
            if child_use_kind is _ExceptBindingUseKind.DYNAMIC_PAYLOAD:
                return _ExceptBindingUseKind.DYNAMIC_PAYLOAD
            use_kind = self._merge_except_binding_use_kinds(use_kind, child_use_kind)
        return use_kind

    def _expr_exception_record_view_call_use_kind(
        self,
        record_view_names: set[str],
        expr,
        visiting: set[tuple[int, str]] | None = None,
    ) -> _ExceptBindingUseKind:
        if not isinstance(expr, HirCall):
            return _ExceptBindingUseKind.UNUSED
        if visiting is None:
            visiting = set()
        resolved = self._call_target_function(expr)
        if not isinstance(resolved, HirFunction):
            return _ExceptBindingUseKind.UNUSED
        params = [
            param for param in getattr(resolved, "params", [])
            if not getattr(param, "is_args", False) and not getattr(param, "is_kwargs", False)
        ]
        receiver_offset = (
            1
            if params and getattr(params[0], "name", None) == "self" and len(params) == len(expr.args) + 1
            else 0
        )
        use_kind = _ExceptBindingUseKind.UNUSED
        for index, arg in enumerate(expr.args):
            param_index = index + receiver_offset
            if not self._expr_references_names(arg, record_view_names):
                continue
            if not isinstance(arg, HirNameRef) or arg.name not in record_view_names:
                return _ExceptBindingUseKind.DYNAMIC_PAYLOAD
            if param_index >= len(params):
                return _ExceptBindingUseKind.DYNAMIC_PAYLOAD
            param_use_kind = self._exception_record_param_use_kind(resolved, params[param_index], visiting=visiting)
            if param_use_kind is _ExceptBindingUseKind.DYNAMIC_PAYLOAD:
                return _ExceptBindingUseKind.DYNAMIC_PAYLOAD
            use_kind = self._merge_except_binding_use_kinds(use_kind, param_use_kind)
        kwargs = expr.kwargs or {}
        for name, arg in kwargs.items():
            if not self._expr_references_names(arg, record_view_names):
                continue
            if not isinstance(arg, HirNameRef) or arg.name not in record_view_names:
                return _ExceptBindingUseKind.DYNAMIC_PAYLOAD
            param = next((param for param in params if param.name == name), None)
            if param is None:
                return _ExceptBindingUseKind.DYNAMIC_PAYLOAD
            param_use_kind = self._exception_record_param_use_kind(resolved, param, visiting=visiting)
            if param_use_kind is _ExceptBindingUseKind.DYNAMIC_PAYLOAD:
                return _ExceptBindingUseKind.DYNAMIC_PAYLOAD
            use_kind = self._merge_except_binding_use_kinds(use_kind, param_use_kind)
        return use_kind

    def _exception_record_param_use_kind(
        self,
        func: HirFunction,
        param,
        visiting: set[tuple[int, str]] | None = None,
    ) -> _ExceptBindingUseKind:
        if not self._is_exception_record_type(param.type_annotation or getattr(param, "resolved_type", None)):
            return _ExceptBindingUseKind.DYNAMIC_PAYLOAD
        if visiting is None:
            visiting = set()
        key = (id(func), param.name)
        if key in visiting:
            return _ExceptBindingUseKind.DYNAMIC_PAYLOAD
        visiting.add(key)
        record_names = {param.name}
        use_kind = _ExceptBindingUseKind.ZERO_COST_RECORD_VIEW
        try:
            for stmt in self._walk_statements(func.body):
                alias_name, source_name = self._except_binding_alias_pair(stmt)
                if alias_name is not None and source_name in record_names:
                    record_names.add(alias_name)
                    continue
                if isinstance(stmt, HirAssign):
                    target = stmt.target
                    if isinstance(target, HirNameRef) and target.name in record_names:
                        return _ExceptBindingUseKind.DYNAMIC_PAYLOAD
                if isinstance(stmt, HirVarDecl) and stmt.name in record_names:
                    return _ExceptBindingUseKind.DYNAMIC_PAYLOAD
                if isinstance(stmt, HirRaise) and self._expr_references_names(stmt.expr, record_names):
                    return _ExceptBindingUseKind.DYNAMIC_PAYLOAD
                for stmt_expr in self._stmt_expressions(stmt):
                    expr_use_kind = self._expr_exception_record_param_use_kind(
                        record_names,
                        stmt_expr,
                        visiting=visiting,
                    )
                    if expr_use_kind is _ExceptBindingUseKind.DYNAMIC_PAYLOAD:
                        return _ExceptBindingUseKind.DYNAMIC_PAYLOAD
                    use_kind = self._merge_except_binding_use_kinds(use_kind, expr_use_kind)
            return use_kind
        finally:
            visiting.remove(key)

    def _expr_exception_record_param_use_kind(
        self,
        record_names: set[str],
        expr,
        visiting: set[tuple[int, str]] | None = None,
    ) -> _ExceptBindingUseKind:
        if expr is None or not isinstance(expr, HirExpression):
            return _ExceptBindingUseKind.UNUSED
        if self._expr_is_record_payload_none_check(record_names, expr):
            return _ExceptBindingUseKind.ZERO_COST_RECORD_VIEW
        if self._expr_is_except_binding_type_id_view(record_names, expr):
            return _ExceptBindingUseKind.ZERO_COST_RECORD_VIEW
        call_use_kind = self._expr_exception_record_view_call_use_kind(record_names, expr, visiting=visiting)
        if call_use_kind is not _ExceptBindingUseKind.UNUSED:
            return call_use_kind
        if isinstance(expr, HirAttr) and isinstance(expr.obj, HirNameRef) and expr.obj.name in record_names:
            if expr.name == "payload":
                return _ExceptBindingUseKind.PAYLOAD_FIELD
            if expr.name in _ZERO_COST_RECORD_ONLY_BINDING_FIELDS:
                return _ExceptBindingUseKind.ZERO_COST_RECORD_VIEW
            return _ExceptBindingUseKind.DYNAMIC_PAYLOAD
        if isinstance(expr, HirNameRef) and expr.name in record_names:
            return _ExceptBindingUseKind.DYNAMIC_PAYLOAD
        use_kind = _ExceptBindingUseKind.UNUSED
        for child in direct_hir_children(expr):
            child_use_kind = self._expr_exception_record_param_use_kind(
                record_names,
                child,
                visiting=visiting,
            )
            if child_use_kind is _ExceptBindingUseKind.DYNAMIC_PAYLOAD:
                return _ExceptBindingUseKind.DYNAMIC_PAYLOAD
            use_kind = self._merge_except_binding_use_kinds(use_kind, child_use_kind)
        return use_kind

    def _is_exception_record_type(self, typ) -> bool:
        typ = self._canonical_type(typ)
        return isinstance(typ, HirUnresolvedType) and typ.name == "ExceptionRecord"

    def _expr_is_record_payload_none_check(self, names: set[str], expr) -> bool:
        if not isinstance(expr, HirBinOp) or expr.op not in {"==", "!="}:
            return False
        return (
            self._expr_is_record_payload_attr(names, expr.left)
            and self._expr_is_none_literal(expr.right)
        ) or (
            self._expr_is_none_literal(expr.left)
            and self._expr_is_record_payload_attr(names, expr.right)
        )

    def _expr_is_record_payload_attr(self, names: set[str], expr) -> bool:
        return (
            isinstance(expr, HirAttr)
            and isinstance(expr.obj, HirNameRef)
            and expr.obj.name in names
            and expr.name == "payload"
        )

    def _expr_is_none_literal(self, expr) -> bool:
        return isinstance(expr, HirLiteral) and expr.value is None

    def _expr_is_except_binding_type_id_view(self, names: set[str], expr) -> bool:
        if isinstance(expr, HirTypeExpr):
            return isinstance(expr.expr, HirNameRef) and expr.expr.name in names
        if isinstance(expr, HirIsinstance):
            return isinstance(expr.expr, HirNameRef) and expr.expr.name in names
        return False

    def _zero_cost_catch_return_is_supported(
        self,
        caught_name: str | None,
        as_name: str | None,
        body=None,
        thrown_names: set[str] | None = None,
    ) -> bool:
        if self._zero_cost_catch_payload_class_name(caught_name) is not None:
            return True
        if caught_name not in BUILTIN_EXCEPTIONS:
            return False
        if not as_name:
            return True
        return body is not None and not self._zero_cost_catch_binding_needs_dynamic_payload(
            caught_name,
            as_name,
            body,
            thrown_names,
        )

    def _zero_cost_catch_payload_class_name(self, caught_name: str | None) -> str | None:
        if caught_name in getattr(self, "_class_fields", {}):
            return caught_name
        return None

    def _zero_cost_catch_cleanup_class_name(
        self,
        caught_name: str | None,
        thrown_names: set[str] | None,
    ) -> str | None:
        payload_class_name = self._zero_cost_catch_payload_class_name(caught_name)
        if payload_class_name is not None:
            return payload_class_name
        if thrown_names is None:
            return _ZERO_COST_DYNAMIC_PAYLOAD_CLEANUP
        if any(
            self._exception_class_matches(exact_name, caught_name)
            for exact_name in thrown_names
            if exact_name in getattr(self, "_class_fields", {})
        ):
            return _ZERO_COST_DYNAMIC_PAYLOAD_CLEANUP
        return None

    def _raise_supports_zero_cost_fast_path(
        self,
        stmt: HirRaise,
        visiting: set[int] | None = None,
    ) -> bool:
        if self._is_exception_record_raise(stmt):
            return True
        if self._is_except_binding_reraise(stmt):
            return True
        if visiting is None:
            visiting = set()
        if stmt.expr is None:
            return False
        expr = stmt.expr
        if isinstance(expr, HirNameRef):
            return expr.name in BUILTIN_EXCEPTIONS or self._is_zero_cost_user_exception_name_raise(expr, visiting)
        if isinstance(expr, HirCall) and isinstance(expr.callee, HirNameRef):
            return expr.callee.name in BUILTIN_EXCEPTIONS or self._is_zero_cost_user_exception_constructor_raise(expr, visiting)
        return False

    def _is_zero_cost_user_exception_name_raise(self, expr: HirNameRef, visiting: set[int]) -> bool:
        if expr.name not in getattr(self, "_class_fields", {}):
            return False
        ctor = getattr(expr, "_resolved_exception_ctor", None)
        return self._zero_cost_user_exception_ctor_is_trivial(ctor, visiting)

    def _is_zero_cost_user_exception_constructor_raise(self, expr: HirCall, visiting: set[int]) -> bool:
        if not isinstance(expr.callee, HirNameRef):
            return False
        if expr.callee.name not in getattr(self, "_class_fields", {}):
            return False
        if not self._zero_cost_user_exception_ctor_is_trivial(getattr(expr, "resolved_ctor", None), visiting):
            return False
        return True

    def _zero_cost_user_exception_ctor_is_trivial(self, ctor, visiting: set[int] | None = None) -> bool:
        if ctor is None:
            return True
        if visiting is None:
            visiting = set()
        if id(ctor) in visiting:
            return False
        visiting.add(id(ctor))
        try:
            for stmt in self._walk_statements(getattr(ctor, "body", [])):
                if isinstance(stmt, HirTry):
                    if self._try_finally_supports_zero_cost_normal_only(
                        stmt,
                        current_func=ctor,
                        visiting=visiting,
                    ):
                        continue
                    return False
                if isinstance(stmt, HirRaise):
                    if self._zero_cost_raise_supported_in_user_exception_ctor(
                        stmt,
                        ctor,
                        visiting,
                    ):
                        continue
                    return False
                if isinstance(stmt, (HirReturn, HirBreak, HirContinue)):
                    return False
                if self._stmt_calls_explicit_exception_abi_function(stmt, ctor):
                    return False
            return True
        finally:
            visiting.remove(id(ctor))

    def _zero_cost_builtin_raise_has_cleanup_safe_message(self, stmt: HirRaise) -> bool:
        expr = stmt.expr
        if isinstance(expr, HirNameRef):
            return expr.name in BUILTIN_EXCEPTIONS
        if not isinstance(expr, HirCall) or not isinstance(expr.callee, HirNameRef):
            return False
        if expr.callee.name not in BUILTIN_EXCEPTIONS or expr.kwargs:
            return False
        if not expr.args:
            return True
        if len(expr.args) != 1:
            return False
        message_expr = expr.args[0]
        for node in self._walk_expressions(message_expr):
            if isinstance(node, HirCall):
                return False
        return True

    def _zero_cost_builtin_raise_supported_in_user_exception_ctor(
        self,
        stmt: HirRaise,
        ctor: HirFunction | None,
        visiting: set[int],
    ) -> bool:
        expr = stmt.expr
        if isinstance(expr, HirNameRef):
            return expr.name in BUILTIN_EXCEPTIONS
        if not isinstance(expr, HirCall) or not isinstance(expr.callee, HirNameRef):
            return False
        if expr.callee.name not in BUILTIN_EXCEPTIONS or expr.kwargs:
            return False
        if not expr.args:
            return True
        if len(expr.args) != 1:
            return False
        message_expr = expr.args[0]
        if self._expr_uses_dynamic_exception_abi_call(message_expr):
            return False
        if ctor is not None and self._expr_calls_explicit_exception_abi_function(message_expr, ctor):
            return False
        for node in self._walk_expressions(message_expr):
            if not isinstance(node, HirCall):
                continue
            target = self._call_target_function(node)
            if not isinstance(target, HirFunction):
                return False
            if not self._function_supports_zero_cost_fast_path(target):
                return False
        return True

    def _zero_cost_raise_supported_in_user_exception_ctor(
        self,
        stmt: HirRaise,
        ctor: HirFunction | None,
        visiting: set[int],
    ) -> bool:
        if self._zero_cost_builtin_raise_supported_in_user_exception_ctor(stmt, ctor, visiting):
            return True
        if not self._is_user_exception_raise(stmt):
            return False
        expr = stmt.expr
        if isinstance(expr, HirCall) and (
            getattr(expr, "_runtime_kwarg_sources", None) or getattr(expr, "kw_unpack_args", None)
        ):
            return False
        if isinstance(expr, HirCall):
            for arg in [*expr.args, *(expr.kwargs or {}).values()]:
                if self._expr_uses_dynamic_exception_abi_call(arg):
                    return False
                if ctor is not None and self._expr_calls_explicit_exception_abi_function(arg, ctor):
                    return False
        return self._raise_supports_zero_cost_fast_path(stmt, visiting=visiting)

    def _zero_cost_expr_is_call_free(self, expr) -> bool:
        return not any(isinstance(node, HirCall) for node in self._walk_expressions(expr))

    def _var_decl_supports_zero_cost_fast_path(
        self,
        stmt: HirVarDecl,
        current_func: HirFunction | None,
    ) -> bool:
        typ = stmt.type_annotation or stmt.resolved_type
        if self._type_supports_zero_cost_fast_path(typ):
            return True
        if not isinstance(current_func, HirFunction):
            return False
        typ = self._canonical_type(typ)
        if not isinstance(typ, (HirListType, HirDictType, HirSetType)):
            return False
        if self._type_contains_explicit_dynamic_exception_abi(typ):
            return False
        return self._function_signature_supports_no_unwind_container_fast_path(current_func)

    def _try_finally_supports_zero_cost_normal_only(
        self,
        stmt: HirTry,
        current_func: HirFunction | None = None,
        visiting: set[int] | None = None,
    ) -> bool:
        current_func = current_func or getattr(self, "_current_hir_func", None) or getattr(self, "_current_func", None)
        if current_func is not None and not self._uses_zero_cost_exceptions(current_func):
            return False
        if stmt.except_clauses or not getattr(stmt, "finally_body", None):
            return False
        if not self._finally_body_supports_zero_cost_cleanup(
            stmt.finally_body,
            allow_calls=True,
            visiting=visiting,
            current_func=current_func,
            allow_nested_non_unwinding_try=True,
        ):
            return False
        return self._try_finally_normal_only_try_body_supports_zero_cost(
            stmt.body,
            current_func,
            visiting,
        )

    def _try_finally_normal_only_try_body_supports_zero_cost(
        self,
        body,
        current_func: HirFunction | None,
        visiting: set[int] | None,
    ) -> bool:
        for nested in self._walk_statements_skipping_supported_nested_try(
            body,
            current_func=current_func,
            visiting=visiting,
        ):
            if isinstance(nested, HirTry):
                if self._nested_try_can_be_skipped_in_zero_cost_finally_scan(
                    nested,
                    current_func,
                    visiting,
                ):
                    continue
                if self._nested_try_has_supported_return_control_flow(
                    nested,
                    current_func,
                    visiting,
                ):
                    saw_return = True
                    continue
                return False
            if isinstance(nested, (HirRaise, HirReturn, HirBreak, HirContinue, HirFor, HirWhile, HirFunction)):
                return False
            if isinstance(nested, HirVarDecl) and not self._var_decl_supports_zero_cost_fast_path(
                nested,
                current_func,
            ):
                return False
            if (
                self._stmt_contains_call_expr(nested)
                and not self._stmt_calls_only_zero_cost_no_unwind_functions(nested, visiting)
            ):
                return False
        return True

    def _try_finally_supports_zero_cost_unwind_cleanup(
        self,
        stmt: HirTry,
        current_func: HirFunction | None = None,
        visiting: set[int] | None = None,
    ) -> bool:
        current_func = current_func or getattr(self, "_current_hir_func", None) or getattr(self, "_current_func", None)
        if current_func is not None and not self._uses_zero_cost_exceptions(current_func):
            return False
        if stmt.except_clauses or not getattr(stmt, "finally_body", None):
            return False
        finally_body_raises = any(isinstance(nested, HirRaise) for nested in self._walk_statements(stmt.finally_body))
        finally_body_returns = any(isinstance(nested, HirReturn) for nested in self._walk_statements(stmt.finally_body))
        finally_body_loop_exits = any(
            isinstance(nested, (HirBreak, HirContinue))
            for nested in self._walk_statements(stmt.finally_body)
        )
        if not self._finally_body_supports_zero_cost_cleanup(
            stmt.finally_body,
            allow_return=finally_body_returns,
            allow_raise=finally_body_raises,
            allow_loop_exit=finally_body_loop_exits,
            allow_calls=True,
            visiting=visiting,
            current_func=current_func,
        ):
            return False
        if (
            self._finally_body_contains_call(stmt.finally_body)
            and not self._finally_body_calls_are_in_zero_cost_exit_statements(stmt.finally_body)
            and self._try_finally_body_can_throw_user_exception(stmt, current_func, visiting)
            and self._finally_body_always_exits(stmt.finally_body)
            and not self._finally_body_calls_only_zero_cost_no_unwind_functions(stmt.finally_body, visiting)
        ):
            return False
        saw_unwind_source = False
        for nested in self._walk_statements(stmt.body):
            if nested is stmt:
                continue
            if isinstance(nested, HirRaise):
                if not self._raise_supports_zero_cost_fast_path(nested, visiting=visiting):
                    return False
                saw_unwind_source = True
                continue
            if isinstance(nested, HirReturn):
                return False
            if isinstance(nested, HirTry):
                if self._try_finally_supports_zero_cost_normal_only(
                    nested,
                    current_func=current_func,
                    visiting=visiting,
                ):
                    continue
                if self._nested_try_can_be_skipped_in_zero_cost_finally_scan(
                    nested,
                    current_func,
                    visiting,
                ):
                    continue
                if self._nested_try_can_unwind_through_zero_cost_finally_scan(
                    nested,
                    current_func,
                    visiting,
                ):
                    saw_unwind_source = True
                    continue
                return False
            if isinstance(nested, (HirBreak, HirContinue, HirFor, HirWhile, HirFunction)):
                return False
            if isinstance(nested, HirVarDecl) and not self._var_decl_supports_zero_cost_fast_path(
                nested,
                current_func,
            ):
                return False
            if self._stmt_calls_explicit_exception_abi_function(nested, current_func):
                return False
            if self._stmt_contains_call_expr(nested):
                saw_unwind_source = True
        return saw_unwind_source

    def _try_finally_body_can_throw_user_exception(
        self,
        stmt: HirTry,
        current_func: HirFunction | None,
        visiting: set[int] | None,
    ) -> bool:
        if visiting is None:
            visiting = set()
        thrown_names = self._body_unwind_exception_names_in_zero_cost_context(
            stmt.body,
            current_func,
            visiting,
        )
        if thrown_names is None:
            return True
        if any(exact_name in getattr(self, "_class_fields", {}) for exact_name in thrown_names):
            return True
        for nested in self._walk_statements(stmt.body):
            if isinstance(nested, HirRaise):
                exact_name = self._zero_cost_raise_exact_exception_name(nested)
                if exact_name in getattr(self, "_class_fields", {}):
                    return True
        return False

    def _try_finally_supports_zero_cost_return_cleanup(
        self,
        stmt: HirTry,
        current_func: HirFunction | None = None,
        visiting: set[int] | None = None,
    ) -> bool:
        current_func = current_func or getattr(self, "_current_hir_func", None) or getattr(self, "_current_func", None)
        if current_func is not None and not self._uses_zero_cost_exceptions(current_func):
            return False
        if stmt.except_clauses or not getattr(stmt, "finally_body", None):
            return False
        if not self._finally_body_supports_zero_cost_cleanup(
            stmt.finally_body,
            allow_return=True,
            allow_raise=True,
            allow_calls=True,
            visiting=visiting,
            current_func=current_func,
            allow_nested_non_unwinding_try=True,
        ):
            return False
        supported, saw_return = self._try_finally_return_body_supports_zero_cost(
            stmt.body,
            current_func,
            visiting,
        )
        return supported and saw_return

    def _try_finally_supports_zero_cost_loop_exit_cleanup(
        self,
        stmt: HirTry,
        current_func: HirFunction | None = None,
        visiting: set[int] | None = None,
    ) -> bool:
        current_func = current_func or getattr(self, "_current_hir_func", None) or getattr(self, "_current_func", None)
        if current_func is not None and not self._uses_zero_cost_exceptions(current_func):
            return False
        if stmt.except_clauses or not getattr(stmt, "finally_body", None):
            return False
        if not self._finally_body_supports_zero_cost_cleanup(
            stmt.finally_body,
            allow_calls=True,
            visiting=visiting,
            current_func=current_func,
            allow_nested_non_unwinding_try=True,
        ):
            return False
        supported, saw_loop_exit = self._try_finally_loop_exit_body_supports_zero_cost(
            stmt.body,
            current_func,
            visiting,
        )
        return supported and saw_loop_exit

    def _try_finally_return_body_supports_zero_cost(
        self,
        body,
        current_func: HirFunction | None,
        visiting: set[int] | None,
    ) -> tuple[bool, bool]:
        saw_return = False
        clean_callable_names = self._clean_callable_param_names(current_func)
        for nested in body:
            if isinstance(nested, HirReturn):
                if self._stmt_contains_call_expr(nested) and not self._stmt_calls_only_zero_cost_direct_or_clean_callable_functions(
                    nested,
                    current_func=current_func,
                    clean_callable_names=clean_callable_names,
                ):
                    return False, saw_return
                saw_return = True
                continue
            if isinstance(nested, HirTry):
                if self._nested_try_can_be_skipped_in_zero_cost_finally_scan(nested, current_func, visiting):
                    continue
                if self._nested_try_has_supported_return_control_flow(nested, current_func, visiting):
                    saw_return = True
                    continue
                return False, saw_return
            if isinstance(nested, HirIf):
                supported, branch_saw = self._try_finally_return_body_supports_zero_cost(
                    nested.then_body,
                    current_func,
                    visiting,
                )
                if not supported:
                    return False, saw_return
                saw_return = saw_return or branch_saw
                for _, elif_body in nested.elif_clauses:
                    supported, branch_saw = self._try_finally_return_body_supports_zero_cost(
                        elif_body,
                        current_func,
                        visiting,
                    )
                    if not supported:
                        return False, saw_return
                    saw_return = saw_return or branch_saw
                if nested.else_body:
                    supported, branch_saw = self._try_finally_return_body_supports_zero_cost(
                        nested.else_body,
                        current_func,
                        visiting,
                    )
                    if not supported:
                        return False, saw_return
                    saw_return = saw_return or branch_saw
                continue
            if isinstance(nested, HirMatch):
                for case in nested.cases:
                    supported, branch_saw = self._try_finally_return_body_supports_zero_cost(
                        case.body,
                        current_func,
                        visiting,
                    )
                    if not supported:
                        return False, saw_return
                    saw_return = saw_return or branch_saw
                continue
            if isinstance(nested, (HirRaise, HirBreak, HirContinue, HirFor, HirWhile, HirFunction)):
                return False, saw_return
            if isinstance(nested, HirVarDecl) and not self._var_decl_supports_zero_cost_fast_path(
                nested,
                current_func,
            ):
                return False, saw_return
            if self._stmt_contains_call_expr(nested):
                return False, saw_return
        return True, saw_return

    def _try_finally_loop_exit_body_supports_zero_cost(
        self,
        body,
        current_func: HirFunction | None,
        visiting: set[int] | None,
    ) -> tuple[bool, bool]:
        saw_loop_exit = False
        for nested in body:
            if isinstance(nested, (HirBreak, HirContinue)):
                saw_loop_exit = True
                continue
            if isinstance(nested, HirTry):
                if self._nested_try_can_be_skipped_in_zero_cost_finally_scan(nested, current_func, visiting):
                    continue
                if self._nested_try_has_supported_loop_exit_control_flow(nested, current_func, visiting):
                    saw_loop_exit = True
                    continue
                return False, saw_loop_exit
            if isinstance(nested, HirIf):
                supported, branch_saw = self._try_finally_loop_exit_body_supports_zero_cost(
                    nested.then_body,
                    current_func,
                    visiting,
                )
                if not supported:
                    return False, saw_loop_exit
                saw_loop_exit = saw_loop_exit or branch_saw
                for _, elif_body in nested.elif_clauses:
                    supported, branch_saw = self._try_finally_loop_exit_body_supports_zero_cost(
                        elif_body,
                        current_func,
                        visiting,
                    )
                    if not supported:
                        return False, saw_loop_exit
                    saw_loop_exit = saw_loop_exit or branch_saw
                if nested.else_body:
                    supported, branch_saw = self._try_finally_loop_exit_body_supports_zero_cost(
                        nested.else_body,
                        current_func,
                        visiting,
                    )
                    if not supported:
                        return False, saw_loop_exit
                    saw_loop_exit = saw_loop_exit or branch_saw
                continue
            if isinstance(nested, HirMatch):
                for case in nested.cases:
                    supported, branch_saw = self._try_finally_loop_exit_body_supports_zero_cost(
                        case.body,
                        current_func,
                        visiting,
                    )
                    if not supported:
                        return False, saw_loop_exit
                    saw_loop_exit = saw_loop_exit or branch_saw
                continue
            if isinstance(nested, (HirRaise, HirReturn, HirFor, HirWhile, HirFunction)):
                return False, saw_loop_exit
            if isinstance(nested, HirVarDecl) and not self._var_decl_supports_zero_cost_fast_path(
                nested,
                current_func,
            ):
                return False, saw_loop_exit
            if self._stmt_contains_call_expr(nested):
                if self._stmt_calls_only_zero_cost_direct_functions(nested):
                    continue
                return False, saw_loop_exit
        return True, saw_loop_exit

    def _finally_body_supports_zero_cost_cleanup(
        self,
        body,
        *,
        allow_return: bool = False,
        allow_raise: bool = False,
        allow_loop_exit: bool = False,
        allow_calls: bool = False,
        visiting: set[int] | None = None,
        current_func: HirFunction | None = None,
        allow_nested_non_unwinding_try: bool = False,
    ) -> bool:
        if visiting is None:
            visiting = set()
        current_func = current_func or getattr(self, "_current_hir_func", None) or getattr(self, "_current_func", None)
        clean_callable_names = self._clean_callable_param_names(current_func)
        walker = (
            self._walk_statements_skipping_supported_nested_try(
                body,
                current_func=current_func,
                visiting=visiting,
            )
            if allow_nested_non_unwinding_try
            else self._walk_statements(body)
        )
        for nested in walker:
            if isinstance(nested, HirReturn):
                if not allow_return:
                    return False
                if self._stmt_contains_call_expr(nested) and not (
                    allow_calls and self._stmt_calls_only_zero_cost_direct_or_clean_callable_functions(
                        nested,
                        current_func=current_func,
                        clean_callable_names=clean_callable_names,
                    )
                ):
                    return False
                continue
            if isinstance(nested, (HirBreak, HirContinue)):
                if not allow_loop_exit:
                    return False
                continue
            if isinstance(nested, HirRaise):
                if not allow_raise or not self._raise_supports_zero_cost_fast_path(nested, visiting=visiting):
                    return False
                continue
            if isinstance(nested, HirTry):
                if (
                    allow_nested_non_unwinding_try
                    and self._nested_try_can_be_skipped_in_zero_cost_finally_scan(
                        nested,
                        current_func,
                        visiting,
                    )
                ):
                    continue
                return False
            if isinstance(nested, (HirFor, HirWhile, HirFunction)):
                return False
            if isinstance(nested, HirVarDecl) and not self._var_decl_supports_zero_cost_fast_path(
                nested,
                current_func,
            ):
                return False
            if self._stmt_contains_call_expr(nested):
                if allow_calls and self._stmt_calls_only_zero_cost_direct_or_clean_callable_functions(
                    nested,
                    current_func=current_func,
                    clean_callable_names=clean_callable_names,
                ):
                    continue
                return False
        return True

    def _walk_statements_skipping_supported_nested_try(
        self,
        body,
        *,
        current_func: HirFunction | None,
        visiting: set[int] | None,
        skip_zero_cost_try_except: bool = False,
    ):
        for stmt in body:
            yield stmt
            if isinstance(stmt, HirTry):
                if self._nested_try_can_be_skipped_in_zero_cost_finally_scan(
                    stmt,
                    current_func,
                    visiting,
                ):
                    continue
                if (
                    skip_zero_cost_try_except
                    and not getattr(stmt, "finally_body", None)
                    and getattr(stmt, "except_clauses", None)
                    and self._try_supports_zero_cost_fast_path(
                        stmt,
                        current_func=current_func,
                        visiting=visiting,
                    )
                ):
                    continue
                yield from self._walk_statements(stmt.body)
                for _, _, except_body in stmt.except_clauses:
                    yield from self._walk_statements(except_body)
                yield from self._walk_statements(stmt.finally_body)
            elif isinstance(stmt, HirIf):
                yield from self._walk_statements_skipping_supported_nested_try(
                    stmt.then_body,
                    current_func=current_func,
                    visiting=visiting,
                    skip_zero_cost_try_except=skip_zero_cost_try_except,
                )
                for _, elif_body in stmt.elif_clauses:
                    yield from self._walk_statements_skipping_supported_nested_try(
                        elif_body,
                        current_func=current_func,
                        visiting=visiting,
                        skip_zero_cost_try_except=skip_zero_cost_try_except,
                    )
                if stmt.else_body:
                    yield from self._walk_statements_skipping_supported_nested_try(
                        stmt.else_body,
                        current_func=current_func,
                        visiting=visiting,
                        skip_zero_cost_try_except=skip_zero_cost_try_except,
                    )
            elif isinstance(stmt, HirMatch):
                for case in stmt.cases:
                    yield from self._walk_statements_skipping_supported_nested_try(
                        case.body,
                        current_func=current_func,
                        visiting=visiting,
                        skip_zero_cost_try_except=skip_zero_cost_try_except,
                    )
            elif isinstance(stmt, HirWhile):
                yield from self._walk_statements(stmt.body)
            elif isinstance(stmt, HirFor):
                yield from self._walk_statements(stmt.body)

    def _nested_try_can_be_skipped_in_zero_cost_finally_scan(
        self,
        stmt: HirTry,
        current_func: HirFunction | None,
        visiting: set[int] | None,
    ) -> bool:
        if any(
            isinstance(nested, (HirReturn, HirBreak, HirContinue))
            for nested in self._walk_statements([stmt])
            if nested is not stmt
        ):
            return False
        return self._nested_try_does_not_unwind_in_zero_cost_context(
            stmt,
            current_func,
            visiting or set(),
        )

    def _nested_try_can_unwind_through_zero_cost_finally_scan(
        self,
        stmt: HirTry,
        current_func: HirFunction | None,
        visiting: set[int] | None,
    ) -> bool:
        if current_func is None:
            return False
        if any(
            isinstance(nested, (HirReturn, HirBreak, HirContinue))
            for nested in self._walk_statements([stmt])
            if nested is not stmt
        ):
            return False
        thrown_names = self._try_unwind_exception_names_in_zero_cost_context(
            stmt,
            current_func,
            visiting or set(),
        )
        return thrown_names is not None and bool(thrown_names)

    def _nested_try_has_supported_return_control_flow(
        self,
        stmt: HirTry,
        current_func: HirFunction | None,
        visiting: set[int] | None,
    ) -> bool:
        if not self._nested_try_does_not_unwind_in_zero_cost_context(
            stmt,
            current_func,
            visiting or set(),
        ):
            return False
        saw_return = False
        for nested in self._walk_statements([stmt]):
            if nested is stmt:
                continue
            if isinstance(nested, HirReturn):
                if self._stmt_contains_call_expr(nested) and not self._stmt_calls_only_zero_cost_direct_functions(nested):
                    return False
                saw_return = True
                continue
            if isinstance(nested, (HirBreak, HirContinue)):
                return False
        return saw_return

    def _nested_try_has_supported_loop_exit_control_flow(
        self,
        stmt: HirTry,
        current_func: HirFunction | None,
        visiting: set[int] | None,
    ) -> bool:
        if not self._nested_try_does_not_unwind_in_zero_cost_context(
            stmt,
            current_func,
            visiting or set(),
        ):
            return False
        saw_loop_exit = False
        for nested in self._walk_statements([stmt]):
            if nested is stmt:
                continue
            if isinstance(nested, (HirBreak, HirContinue)):
                saw_loop_exit = True
                continue
            if isinstance(nested, HirReturn):
                return False
        return saw_loop_exit

    def _finally_body_contains_call(self, body) -> bool:
        return any(
            self._stmt_contains_call_expr(nested)
            for nested in self._walk_statements(body)
        )

    def _finally_body_calls_are_in_zero_cost_exit_statements(self, body) -> bool:
        saw_call = False
        for nested in self._walk_statements(body):
            contains_call = self._stmt_contains_call_expr(nested)
            if not contains_call:
                continue
            saw_call = True
            if not isinstance(nested, (HirReturn, HirRaise)):
                return False
            if not self._stmt_calls_only_zero_cost_direct_functions(nested):
                return False
        return saw_call

    def _finally_body_calls_only_zero_cost_no_unwind_functions(self, body, visiting: set[int] | None = None) -> bool:
        saw_call = False
        for nested in self._walk_statements(body):
            if not self._stmt_contains_call_expr(nested):
                continue
            saw_call = True
            if not self._stmt_calls_only_zero_cost_no_unwind_functions(nested, visiting):
                return False
        return saw_call

    def _stmt_calls_only_zero_cost_direct_functions(self, stmt) -> bool:
        saw_call = False
        for expr in self._stmt_expressions(stmt):
            for node in self._walk_expressions(expr):
                if not isinstance(node, HirCall):
                    continue
                saw_call = True
                if self._expr_uses_dynamic_exception_abi_call(node):
                    return False
                resolved = self._call_target_function(node)
                if not isinstance(resolved, HirFunction):
                    return False
                if function_uses_exception_abi(resolved) and not self._function_supports_zero_cost_fast_path(resolved):
                    return False
        return saw_call

    def _stmt_calls_only_zero_cost_direct_or_clean_callable_functions(
        self,
        stmt,
        *,
        current_func: HirFunction | None,
        clean_callable_names: set[str],
    ) -> bool:
        saw_call = False
        for expr in self._stmt_expressions(stmt):
            for node in self._walk_expressions(expr):
                if not isinstance(node, HirCall):
                    continue
                saw_call = True
                if self._expr_uses_vref_dynamic_method_call(node, allow_clean_dispatch=True):
                    return False
                resolved = self._call_target_function(node)
                if isinstance(resolved, HirFunction):
                    if function_uses_exception_abi(resolved) and not self._function_supports_zero_cost_fast_path(resolved):
                        return False
                    continue
                callee = getattr(node, "callee", None)
                callee_type = self._canonical_type(getattr(callee, "resolved_type", None))
                if isinstance(callee_type, HirFuncType) and self._expr_is_clean_callable_value(callee, clean_callable_names):
                    continue
                return False
        return saw_call

    def _stmt_calls_only_zero_cost_no_unwind_functions(self, stmt, visiting: set[int] | None = None) -> bool:
        saw_call = False
        if visiting is None:
            visiting = set()
        for expr in self._stmt_expressions(stmt):
            for node in self._walk_expressions(expr):
                if not isinstance(node, HirCall):
                    continue
                saw_call = True
                if self._expr_uses_dynamic_exception_abi_call(node):
                    return False
                resolved = self._call_target_function(node)
                if not isinstance(resolved, HirFunction):
                    return False
                if function_uses_exception_abi(resolved) and not self._function_supports_zero_cost_fast_path(resolved):
                    return False
                if self._function_may_unwind_in_zero_cost_context(resolved, visiting):
                    return False
        return saw_call

    def _finally_body_needs_active_eh_region_after_pending_exception(self, body) -> bool:
        if any(isinstance(nested, HirRaise) for nested in self._walk_statements(body)):
            return True
        if self._finally_body_contains_call(body):
            return not self._finally_body_calls_only_zero_cost_no_unwind_functions(body)
        current_func = getattr(self, "_current_func", None)
        if not isinstance(current_func, HirFunction):
            return True
        return self._body_may_unwind_in_zero_cost_context(body, current_func, set())

    def _stmt_contains_call_expr(self, stmt) -> bool:
        return any(
            isinstance(node, HirCall)
            for expr in self._stmt_expressions(stmt)
            for node in self._walk_expressions(expr)
        )

    def _lower_zero_cost_finally_normal_only(self, stmt: HirTry) -> None:
        self._enter_scope()
        try:
            for s in stmt.body:
                if self._current_block.terminator is not None:
                    break
                self._lower_stmt(s)
        finally:
            self._leave_scope()
        if self._current_block.terminator is None:
            self._emit_finally_body(stmt.finally_body)

    def _lower_zero_cost_finally_return_cleanup(self, stmt: HirTry) -> None:
        if self._try_body_return_expr_contains_call(stmt):
            self._lower_zero_cost_finally_control_flow_cleanup_with_unwind_region(
                stmt,
                region_name="zero_finally_return",
            )
            return
        self._lower_zero_cost_finally_control_flow_cleanup(stmt)

    def _try_body_contains_call(self, stmt: HirTry) -> bool:
        for nested in self._walk_statements(stmt.body):
            if nested is stmt:
                continue
            if self._stmt_contains_call_expr(nested):
                return True
        return False

    def _try_body_return_expr_contains_call(self, stmt: HirTry) -> bool:
        for nested in self._walk_statements(stmt.body):
            if nested is stmt:
                continue
            if isinstance(nested, HirReturn) and self._stmt_contains_call_expr(nested):
                return True
        return False

    def _lower_zero_cost_finally_control_flow_cleanup_with_unwind_region(
        self,
        stmt: HirTry,
        *,
        region_name: str,
    ) -> None:
        after_block, cleanup_block, landing_pad, region, handles_override, parent_unwind_label = (
            self._build_zero_cost_finally_cleanup_region(stmt.finally_body, region_name=region_name)
        )
        initial_cleanup_vars = list(self._cleanup_vars)
        outgoing_cleanup_vars = initial_cleanup_vars

        frame = {"body": stmt.finally_body}
        self._finally_stack.append(frame)
        with self._zero_cost_eh_region(region):
            self._enter_scope()
            try:
                for s in stmt.body:
                    if self._current_block.terminator is not None:
                        break
                    self._lower_stmt(s)
            finally:
                current_cleanup_vars = list(self._cleanup_vars)
                outgoing_cleanup_vars = (
                    current_cleanup_vars
                    if len(current_cleanup_vars) >= len(initial_cleanup_vars)
                    else initial_cleanup_vars
                )
                self._leave_scope()
                popped = self._finally_stack.pop()
                if popped is not frame:
                    raise RuntimeError("finally stack was unbalanced while lowering zero-cost return cleanup")

        if self._current_block.terminator is None:
            self._emit_finally_body(stmt.finally_body)
            if self._current_block.terminator is None:
                self._current_block.terminator = MirInstr(
                    opcode=Opcode.BR,
                    lhs=MirOperand(kind="const", value=after_block.label),
                )

        self._current_block = cleanup_block
        pending_exception = (
            self._emit_zero_cost_finally_pending_exception_sequence(landing_pad)
            if handles_override or parent_unwind_label is not None
            else None
        )
        self._zero_cost_finally_pending_exception_stack.append(pending_exception)
        if (
            isinstance(pending_exception, MirCatchLandingSequence)
            and self._finally_body_needs_active_eh_region_after_pending_exception(stmt.finally_body)
        ):
            with self._zero_cost_eh_region(region):
                self._emit_finally_body(stmt.finally_body)
        else:
            self._emit_finally_body(stmt.finally_body)
        popped_pending = self._zero_cost_finally_pending_exception_stack.pop()
        if popped_pending is not pending_exception:
            raise RuntimeError("zero-cost finally pending exception stack was unbalanced")
        if self._current_block.terminator is None:
            self._emit_zero_cost_finally_outgoing_function_cleanup(
                parent_unwind_label,
                outgoing_cleanup_vars,
            )
            if isinstance(pending_exception, MirCatchLandingSequence):
                self._current_block.terminator = MirRethrowTerminator(
                    caught_exception=pending_exception.caught_exception,
                    unwind_label=parent_unwind_label,
                )
            else:
                self._current_block.terminator = MirResumeTerminator(landing_pad=landing_pad.result)
        self._current_block = after_block

    def _lower_zero_cost_finally_control_flow_cleanup(self, stmt: HirTry) -> None:
        frame = {"body": stmt.finally_body}
        self._finally_stack.append(frame)
        self._enter_scope()
        try:
            for s in stmt.body:
                if self._current_block.terminator is not None:
                    break
                self._lower_stmt(s)
        finally:
            self._leave_scope()
            popped = self._finally_stack.pop()
            if popped is not frame:
                raise RuntimeError("finally stack was unbalanced while lowering zero-cost return cleanup")
        if self._current_block.terminator is None:
            self._emit_finally_body(stmt.finally_body)

    def _lower_zero_cost_finally_unwind_cleanup(self, stmt: HirTry) -> None:
        after_block, cleanup_block, landing_pad, region, handles_override, parent_unwind_label = (
            self._build_zero_cost_finally_cleanup_region(stmt.finally_body, region_name="zero_finally")
        )
        initial_cleanup_vars = list(self._cleanup_vars)
        outgoing_cleanup_vars = initial_cleanup_vars

        with self._zero_cost_eh_region(region):
            self._enter_scope()
            try:
                for s in stmt.body:
                    if self._current_block.terminator is not None:
                        break
                    self._lower_stmt(s)
            finally:
                current_cleanup_vars = list(self._cleanup_vars)
                outgoing_cleanup_vars = (
                    current_cleanup_vars
                    if len(current_cleanup_vars) >= len(initial_cleanup_vars)
                    else initial_cleanup_vars
                )
                self._leave_scope()

        if self._current_block.terminator is None:
            self._emit_finally_body(stmt.finally_body)
            if self._current_block.terminator is None:
                self._current_block.terminator = MirInstr(
                    opcode=Opcode.BR,
                    lhs=MirOperand(kind="const", value=after_block.label),
                )

        self._current_block = cleanup_block
        pending_exception = (
            self._emit_zero_cost_finally_pending_exception_sequence(landing_pad)
            if handles_override or parent_unwind_label is not None
            else None
        )
        call_override_region = (
            self._build_zero_cost_finally_call_override_region(
                landing_pad,
                region_name="zero_finally_call",
                parent_unwind_label=parent_unwind_label,
                old_exception=(
                    pending_exception
                    if isinstance(pending_exception, MirCatchLandingSequence)
                    else None
                ),
            )
            if (
                self._finally_body_contains_call(stmt.finally_body)
                and not self._finally_body_calls_only_zero_cost_no_unwind_functions(stmt.finally_body)
            )
            else None
        )
        self._zero_cost_finally_pending_exception_stack.append(pending_exception)
        if call_override_region is not None:
            with self._zero_cost_eh_region(call_override_region):
                self._emit_finally_body(stmt.finally_body)
        elif (
            isinstance(pending_exception, MirCatchLandingSequence)
            and self._finally_body_needs_active_eh_region_after_pending_exception(stmt.finally_body)
        ):
            with self._zero_cost_eh_region(region):
                self._emit_finally_body(stmt.finally_body)
        else:
            self._emit_finally_body(stmt.finally_body)
        popped_pending = self._zero_cost_finally_pending_exception_stack.pop()
        if popped_pending is not pending_exception:
            raise RuntimeError("zero-cost finally pending exception stack was unbalanced")
        if self._current_block.terminator is None:
            self._emit_zero_cost_finally_outgoing_function_cleanup(
                parent_unwind_label,
                outgoing_cleanup_vars,
            )
            if isinstance(pending_exception, MirCatchLandingSequence):
                self._current_block.terminator = MirRethrowTerminator(
                    caught_exception=pending_exception.caught_exception,
                    unwind_label=parent_unwind_label,
                )
            else:
                self._current_block.terminator = MirResumeTerminator(landing_pad=landing_pad.result)
        self._current_block = after_block

    def _emit_zero_cost_finally_outgoing_function_cleanup(
        self,
        parent_unwind_label: str | None,
        cleanup_vars,
    ) -> None:
        if parent_unwind_label is not None:
            return
        saved_cleanup_vars = self._cleanup_vars
        self._cleanup_vars = cleanup_vars
        try:
            self._emit_cleanup_range(0, len(self._cleanup_vars))
        finally:
            self._cleanup_vars = saved_cleanup_vars
        self._emit_constructor_initialized_fields_cleanup()

    def _build_zero_cost_finally_call_override_region(
        self,
        old_landing_pad: MirLandingPad,
        *,
        region_name: str,
        parent_unwind_label: str | None = None,
        old_exception: MirCatchLandingSequence | None = None,
    ) -> MirEHRegion:
        mf = self._current_func
        saved_block = self._current_block
        landing_block = mf.new_block(f"{region_name}_cleanup_landing")
        landing_pad = MirLandingPad(
            label=landing_block.label,
            cleanup=True,
            catches=[
                MirCatchClause(type_name=None, type_id=None, target_label=landing_block.label),
            ] if parent_unwind_label is not None else [],
        )
        landing_pad.result = MirVar(name=f"%{landing_block.label}_lp")
        mf.locals.append(landing_pad.result)
        mf.landing_blocks[landing_block.label] = landing_pad
        if mf.personality is None:
            mf.personality = DEFAULT_EH_PERSONALITY

        self._current_block = landing_block
        if old_exception is None:
            old_exception = self._emit_zero_cost_finally_pending_exception_sequence(old_landing_pad)
        self._emit_exception_payload_dynamic_value_cleanup(
            old_exception.payload,
            old_exception.type_id,
        )
        self._current_block.instructions.append(MirEndCatchInstr())
        if parent_unwind_label is None:
            self._current_block.terminator = MirResumeTerminator(landing_pad=landing_pad.result)
        else:
            new_exception = self._emit_zero_cost_finally_pending_exception_sequence(landing_pad)
            self._current_block.terminator = MirRethrowTerminator(
                caught_exception=new_exception.caught_exception,
                unwind_label=parent_unwind_label,
            )
        self._current_block = saved_block

        region = MirEHRegion(name=region_name, landing_pad=landing_pad)
        mf.eh_regions.append(region)
        return region

    def _build_zero_cost_finally_cleanup_region(
        self,
        finally_body,
        *,
        region_name: str,
    ):
        mf = self._current_func
        parent_unwind_label = self._active_zero_cost_unwind_label()
        after_block = mf.new_block("zero_finally_after")
        cleanup_block = mf.new_block("zero_finally_cleanup")
        handles_override = self._finally_body_always_exits(finally_body) or self._finally_body_may_override(finally_body)
        landing_pad = MirLandingPad(
            label=cleanup_block.label,
            cleanup=True,
            catches=[
                MirCatchClause(type_name=None, type_id=None, target_label=cleanup_block.label),
            ] if handles_override or parent_unwind_label is not None else [],
        )
        landing_pad.result = MirVar(name=f"%{cleanup_block.label}_lp")
        mf.locals.append(landing_pad.result)
        mf.landing_blocks[cleanup_block.label] = landing_pad
        if mf.personality is None:
            mf.personality = DEFAULT_EH_PERSONALITY
        region = MirEHRegion(name=region_name, landing_pad=landing_pad)
        mf.eh_regions.append(region)
        return after_block, cleanup_block, landing_pad, region, handles_override, parent_unwind_label

    def _finally_body_may_override(self, body) -> bool:
        return any(
            isinstance(nested, (HirRaise, HirReturn, HirBreak, HirContinue))
            for nested in self._walk_statements(body)
        )

    def _finally_body_always_raises(self, body) -> bool:
        if not body:
            return False
        last = body[-1]
        if isinstance(last, HirRaise):
            return True
        if isinstance(last, HirIf):
            return (
                self._finally_body_always_raises(last.then_body)
                and all(
                    self._finally_body_always_raises(elif_body)
                    for _, elif_body in last.elif_clauses
                )
                and last.else_body is not None
                and self._finally_body_always_raises(last.else_body)
            )
        return False

    def _finally_body_always_exits(self, body) -> bool:
        if not body:
            return False
        last = body[-1]
        if isinstance(last, (HirRaise, HirReturn, HirBreak, HirContinue)):
            return True
        if isinstance(last, HirIf):
            return (
                self._finally_body_always_exits(last.then_body)
                and all(
                    self._finally_body_always_exits(elif_body)
                    for _, elif_body in last.elif_clauses
                )
                and last.else_body is not None
                and self._finally_body_always_exits(last.else_body)
            )
        return False

    def _emit_zero_cost_finally_pending_exception_sequence(
        self,
        landing_pad: MirLandingPad,
    ) -> MirCatchLandingSequence:
        mf = self._current_func
        caught_exception = mf.new_var("zero_finally_exception")
        caught_exception.type = HirUrefType()
        type_id = mf.new_var("zero_finally_type")
        type_id.type = HirPrimitiveType(kind=PrimitiveKind.INT64)
        message_ptr = mf.new_var("zero_finally_message_ptr")
        message_ptr.type = HirUrefType()
        message_len = mf.new_var("zero_finally_message_len")
        message_len.type = HirPrimitiveType(kind=PrimitiveKind.INT64)
        payload = mf.new_var("zero_finally_payload")
        payload.type = HirUrefType()
        self._current_block.instructions.extend([
            MirBeginCatchInstr(landing_pad=landing_pad.result, dest=caught_exception),
            MirCaughtExceptionFieldInstr(
                caught_exception=caught_exception,
                field=MirCaughtExceptionField.TYPE_ID,
                dest=type_id,
            ),
            MirCaughtExceptionFieldInstr(
                caught_exception=caught_exception,
                field=MirCaughtExceptionField.MESSAGE_PTR,
                dest=message_ptr,
            ),
            MirCaughtExceptionFieldInstr(
                caught_exception=caught_exception,
                field=MirCaughtExceptionField.MESSAGE_LEN,
                dest=message_len,
            ),
            MirCaughtExceptionFieldInstr(
                caught_exception=caught_exception,
                field=MirCaughtExceptionField.PAYLOAD,
                dest=payload,
            ),
        ])
        return MirCatchLandingSequence(
            landing_pad=landing_pad,
            caught_exception=caught_exception,
            type_id=type_id,
            message_ptr=message_ptr,
            message_len=message_len,
            payload=payload,
        )

    def _build_zero_cost_catch_cleanup_layout(
        self,
        cleanup_class_name: str | None,
        landing_sequence: MirCatchLandingSequence,
        *,
        name_prefix: str,
    ) -> MirCatchCleanupLayout:
        """Create the unwind cleanup for calls emitted inside a catch body."""

        mf = self._current_func
        outer_unwind_label = self._active_zero_cost_unwind_label()
        cleanup_block = mf.new_block(f"{name_prefix}_catch_cleanup_landing")
        landing_pad = MirLandingPad(
            label=cleanup_block.label,
            cleanup=True,
            catches=[] if outer_unwind_label is None else [
                MirCatchClause(type_name=None, type_id=None, target_label=cleanup_block.label)
            ],
        )
        landing_pad.result = MirVar(name=f"%{cleanup_block.label}_lp")
        mf.locals.append(landing_pad.result)
        if mf.personality is None:
            mf.personality = DEFAULT_EH_PERSONALITY
        mf.landing_blocks[cleanup_block.label] = landing_pad
        region = MirEHRegion(name=f"{name_prefix}_catch_cleanup", landing_pad=landing_pad)
        mf.eh_regions.append(region)

        previous_block = self._current_block
        self._current_block = cleanup_block
        if outer_unwind_label is None:
            self._emit_zero_cost_catch_consumed_cleanup(cleanup_class_name, landing_sequence)
            self._current_block.terminator = MirResumeTerminator(landing_pad=landing_pad.result)
            self._current_block = previous_block
            return MirCatchCleanupLayout(
                region=region,
                landing_block=cleanup_block,
                landing_pad=landing_pad,
            )

        caught_exception = mf.new_var(f"{cleanup_block.label}_exception")
        caught_exception.type = HirUrefType()
        type_id = mf.new_var(f"{cleanup_block.label}_type")
        type_id.type = HirPrimitiveType(kind=PrimitiveKind.INT64)
        message_ptr = mf.new_var(f"{cleanup_block.label}_message_ptr")
        message_ptr.type = HirUrefType()
        message_len = mf.new_var(f"{cleanup_block.label}_message_len")
        message_len.type = HirPrimitiveType(kind=PrimitiveKind.INT64)
        payload = mf.new_var(f"{cleanup_block.label}_payload")
        payload.type = HirUrefType()
        cleanup_block.instructions.extend([
            MirBeginCatchInstr(landing_pad=landing_pad.result, dest=caught_exception),
            MirCaughtExceptionFieldInstr(
                caught_exception=caught_exception,
                field=MirCaughtExceptionField.TYPE_ID,
                dest=type_id,
            ),
            MirCaughtExceptionFieldInstr(
                caught_exception=caught_exception,
                field=MirCaughtExceptionField.MESSAGE_PTR,
                dest=message_ptr,
            ),
            MirCaughtExceptionFieldInstr(
                caught_exception=caught_exception,
                field=MirCaughtExceptionField.MESSAGE_LEN,
                dest=message_len,
            ),
            MirCaughtExceptionFieldInstr(
                caught_exception=caught_exception,
                field=MirCaughtExceptionField.PAYLOAD,
                dest=payload,
            ),
        ])
        message = mf.new_var(f"{cleanup_block.label}_message")
        message.type = HirPrimitiveType(kind=PrimitiveKind.STR)
        cleanup_block.instructions.append(MirBuildStrValueInstr(
            ptr=message_ptr,
            length=message_len,
            dest=message,
        ))
        thrown_object = self._build_zero_cost_exception_object_from_values(
            exception_state_values(
                type_id=type_id,
                message=message,
                payload=payload,
                payload_class_name=None,
            ),
            f"{cleanup_block.label}_rethrow",
        )
        self._current_block.instructions.append(MirEndCatchInstr())
        self._emit_zero_cost_catch_consumed_cleanup(cleanup_class_name, landing_sequence)
        self._current_block.terminator = MirThrowTerminator(
            exception_object=thrown_object.object,
            unwind_label=outer_unwind_label,
        )
        self._current_block = previous_block
        return MirCatchCleanupLayout(
            region=region,
            landing_block=cleanup_block,
            landing_pad=landing_pad,
        )

    def _lower_zero_cost_try(self, stmt: HirTry) -> None:
        mf = self._current_func
        catch_names = tuple(f"{index}_{caught_name or 'all'}" for index, (caught_name, _, _) in enumerate(stmt.except_clauses))
        name_prefix = self._zero_cost_try_layout_name_prefix(mf, catch_names)
        catch_labels = tuple(f"{name_prefix}_catch_{name}" for name in catch_names)
        catches = self._zero_cost_catch_clauses(stmt.except_clauses, list(catch_labels))
        thrown_names = self._zero_cost_try_body_thrown_names(stmt, self._current_func)
        layout = build_try_catch_layout(
            mf,
            name_prefix=name_prefix,
            catch_names=catch_names,
            catches=catches,
        )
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

        with self._zero_cost_eh_region(layout.region):
            if self._zero_cost_catch_cleanup_stack:
                with self._without_zero_cost_catch_body_consumption():
                    lower_try_body()
            else:
                lower_try_body()

        if self._current_block.terminator is None:
            self._current_block.terminator = MirInstr(
                opcode=Opcode.BR,
                lhs=MirOperand(kind="const", value=layout.after_block.label),
            )

        except_decls = getattr(stmt, "_except_decls", [])
        old_bindings: list[tuple[str, MirVar | None]] = []
        for index, (catch_block, (caught_name, as_name, body)) in enumerate(zip(layout.catch_blocks, stmt.except_clauses)):
            self._current_block = catch_block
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
                    payload_field_allowed=self._zero_cost_payload_field_has_unique_user_exception(
                        caught_name,
                        thrown_names,
                    ),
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

        self._current_block = layout.after_block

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

    def _is_current_except_record_view_alias_reraise(self, stmt: HirRaise) -> bool:
        if not self._uses_zero_cost_exceptions() or not self._zero_cost_catch_sequence_stack:
            return False
        if not self._except_record_view_alias_stack:
            return False
        expr = stmt.expr
        return isinstance(expr, HirNameRef) and expr.name in self._except_record_view_alias_stack[-1]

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
        unwind_label = self._active_zero_cost_unwind_label()
        sequence = self._zero_cost_catch_sequence_stack[-1]
        if unwind_label is not None and unwind_label != "main_uncaught_landing":
            message = self._current_func.new_var("current_rethrow_message")
            message.type = HirPrimitiveType(kind=PrimitiveKind.STR)
            self._current_block.instructions.append(MirBuildStrValueInstr(
                ptr=sequence.message_ptr,
                length=sequence.message_len,
                dest=message,
            ))
            thrown_object = self._build_zero_cost_exception_object_from_values(
                exception_state_values(
                    type_id=sequence.type_id,
                    message=message,
                    payload=sequence.payload,
                    payload_class_name=None,
                ),
                "current_rethrow",
            )
            self._current_block.instructions.append(MirEndCatchInstr())
            self._current_block.terminator = MirThrowTerminator(
                exception_object=thrown_object.object,
                unwind_label=unwind_label,
            )
            return
        caught = sequence.caught_exception
        self._current_block.terminator = MirRethrowTerminator(
            caught_exception=caught,
            unwind_label=unwind_label,
        )

    def _lower_zero_cost_user_exception_object_reraise(self, stmt: HirRaise) -> None:
        class_name, payload = self._lower_zero_cost_user_exception_object_payload(stmt)
        current_payload = self._zero_cost_catch_sequence_stack[-1].payload
        same_payload = self._current_func.new_var("user_obj_raise_same_payload")
        same_payload.type = HirPrimitiveType(kind=PrimitiveKind.BOOL)
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.CMP_EQ,
            dest=same_payload,
            lhs=MirOperand(kind="var", value=payload),
            rhs=MirOperand(kind="var", value=current_payload),
        ))

        rethrow_block = self._current_func.new_block("user_obj_raise_rethrow_current")
        throw_block = self._current_func.new_block("user_obj_raise_throw_object")
        self._current_block.terminator = MirInstr(
            opcode=Opcode.BR_COND,
            lhs=MirOperand(kind="var", value=same_payload),
            rhs=MirOperand(kind="const", value=(rethrow_block.label, throw_block.label)),
        )

        self._current_block = rethrow_block
        self._emit_zero_cost_current_exception_rethrow()

        self._current_block = throw_block
        current_class_name = (
            self._except_exception_payload_class_stack[-1]
            if self._except_exception_payload_class_stack
            else None
        )
        self._emit_zero_cost_catch_consumed_cleanup(
            current_class_name,
            self._zero_cost_catch_sequence_stack[-1],
        )
        thrown_object = self._build_zero_cost_exception_object_from_values(
            exception_state_values(
                type_id=self._type_id(HirUnresolvedType(name=class_name)),
                message=None,
                payload=payload,
                payload_class_name=class_name,
            ),
            "throw_user_obj_exc",
        )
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
        self._emit_finally_override_exception_cleanup()
        self._emit_current_scope_cleanups_for_exception()
        self._emit_module_global_init_rollback()
        if self._current_block.terminator is None:
            self._emit_exception_transfer(self._exc_state)

        self._current_block = normal_block

    def _emit_current_scope_cleanups_for_exception(self) -> None:
        start = self._scope_stack[-1] if self._scope_stack else 0
        self._emit_cleanup_range(start, len(self._cleanup_vars))
        previous = getattr(self._current_block, "_cleanup_emitted_start", None)
        self._current_block._cleanup_emitted_start = start if previous is None else min(previous, start)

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
        class_name = (
            self._except_exception_payload_class_stack[-1]
            if self._except_exception_payload_class_stack
            else None
        )
        self._emit_zero_cost_catch_consumed_cleanup(
            class_name,
            self._zero_cost_catch_sequence_stack[-1],
        )

    def _emit_zero_cost_catch_consumed_cleanup(
        self,
        class_name: str | None,
        landing_sequence,
    ) -> None:
        if class_name == _ZERO_COST_DYNAMIC_PAYLOAD_CLEANUP:
            self._emit_exception_payload_dynamic_value_cleanup(
                landing_sequence.payload,
                landing_sequence.type_id,
            )
        elif class_name is not None:
            self._emit_exception_payload_value_cleanup(landing_sequence.payload, class_name)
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
        payload_value = self._load_payload(payload_slot, "caught_exc_payload")
        self._emit_exception_payload_dynamic_value_cleanup(payload_value, exc_type_value)

    def _emit_exception_payload_dynamic_value_cleanup(self, payload_value: MirVar, type_value: MirVar) -> None:
        class_names = self._exception_payload_class_names()
        if not class_names:
            return

        merge_block = self._current_func.new_block("payload_cleanup_done")
        for index, class_name in enumerate(class_names):
            cleanup_block = self._current_func.new_block(f"payload_cleanup_{class_name}")
            next_block = (
                self._current_func.new_block(f"payload_cleanup_next_{index}")
                if index + 1 < len(class_names)
                else merge_block
            )
            is_match = self._compare_exception_type(
                type_value,
                self._type_id(HirUnresolvedType(name=class_name)),
            )
            self._current_block.terminator = MirInstr(
                opcode=Opcode.BR_COND,
                lhs=MirOperand(kind="var", value=is_match),
                rhs=MirOperand(kind="const", value=(cleanup_block.label, next_block.label)),
            )

            self._current_block = cleanup_block
            self._emit_exception_payload_value_cleanup(payload_value, class_name)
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
        self._emit_exception_payload_value_cleanup(payload, class_name)

    def _emit_exception_payload_value_cleanup(self, payload: MirVar, class_name: str | None) -> None:
        if class_name is None:
            return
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

    def _emit_zero_cost_finally_override_exception_cleanup(self) -> None:
        if (
            not self._uses_zero_cost_exceptions()
            or not self._zero_cost_finally_pending_exception_stack
            or self._current_block.terminator is not None
        ):
            return
        pending_exception = self._zero_cost_finally_pending_exception_stack[-1]
        if pending_exception is None:
            return
        self._emit_exception_payload_dynamic_value_cleanup(
            pending_exception.payload,
            pending_exception.type_id,
        )
        self._current_block.instructions.append(MirEndCatchInstr())
        self._current_block.zero_cost_finally_exception_consumed = True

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

    def _is_builtin_exception_raise(self, stmt: HirRaise) -> bool:
        expr = stmt.expr
        if isinstance(expr, HirNameRef):
            return expr.name in BUILTIN_EXCEPTIONS
        return (
            isinstance(expr, HirCall)
            and isinstance(expr.callee, HirNameRef)
            and expr.callee.name in BUILTIN_EXCEPTIONS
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
