"""MIR lowering helpers for the current built-in exception model."""

from __future__ import annotations

from contextlib import contextmanager
from collections.abc import Iterator
from enum import Enum

from cyc.exceptions import BUILTIN_EXCEPTIONS, exception_matches
from cyc.hir.class_layout import direct_nominal_base_names
from cyc.hir.decorators import decorators_mark_const_method
from cyc.hir.nodes import (
    HirAssign,
    HirAttr,
    HirArrayConsExpr,
    HirArrayType,
    HirBinOp,
    HirBreak,
    HirCall,
    HirClass,
    HirContinue,
    HirCrefExpr,
    HirCrefLoadExpr,
    HirCrefType,
    HirDel,
    HirExpression,
    HirExprStmt,
    HirFor,
    HirFuncType,
    HirFunction,
    HirIf,
    HirIListType,
    HirIsinstance,
    HirLiteral,
    HirDictLiteral,
    HirDictType,
    HirListLiteral,
    HirListType,
    HirMatch,
    HirNameRef,
    HirNewExpr,
    HirNonlocal,
    HirPass,
    HirGlobal,
    HirPrimitiveType,
    HirRaise,
    HirRefExpr,
    HirReturn,
    HirRefType,
    HirSetLiteral,
    HirSetType,
    HirSubscript,
    HirTry,
    HirType,
    HirTypeExpr,
    HirTypeAlias,
    HirTupleLiteral,
    HirTupleType,
    HirUnsafeCastExpr,
    HirVarDecl,
    HirVrefType,
    HirWhile,
    HirUnresolvedType,
    HirUrefType,
    PrimitiveKind,
)
from cyc.hir.type_normalization import is_variant_family_type
from cyc.hir.traversal import direct_hir_children
from cyc.mir.exception_abi import (
    ExceptionObjectSlots,
    ExceptionLoweringMode,
    builtin_exception_type_id,
    except_binding_object_slots,
    exception_record_field,
    exception_record_value_type,
    exception_object_slots,
    exception_object_value_type,
    exception_object_value_field,
    exception_object_values,
    set_except_binding_object_slots,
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
from cyc.mir.exception_context import ExceptionAbiContextMixin
from cyc.mir.exception_state_ops import ExplicitExceptionOpsMixin


_ZERO_COST_DYNAMIC_PAYLOAD_CLEANUP = "__cy_dynamic_payload_cleanup__"
_ZERO_COST_RECORD_ONLY_BINDING_FIELDS = frozenset({"message", "type_id"})


class _ExceptBindingUseKind(Enum):
    UNUSED = "unused"
    ZERO_COST_RECORD_VIEW = "zero_cost_record_view"
    PAYLOAD_FIELD = "payload_field"
    DYNAMIC_PAYLOAD = "dynamic_payload"


class ExceptionLoweringMixin(ExceptionAbiContextMixin, ExplicitExceptionOpsMixin, ScalarSlotLoweringMixin):
    """Lower local ``try``/``except`` with built-in exception type matching."""

    def _init_exception_lowering_state(self) -> None:
        self._exc_state = None
        self._try_stack: list[dict] = []
        self._except_exception_type_stack: list[MirVar] = []
        self._except_exception_payload_class_stack: list[str | None] = []
        self._except_exception_decl_stack: list[object | None] = []
        self._except_record_view_alias_stack: list[set[str]] = []
        self._finally_pending_exception_stack: list[object | None] = []
        self._zero_cost_finally_pending_exception_stack: list[MirCatchLandingSequence | None] = []
        self._zero_cost_eh_region_stack: list[MirEHRegion] = []
        self._zero_cost_catch_sequence_stack: list[MirCatchLandingSequence] = []
        self._zero_cost_catch_cleanup_stack: list[MirCatchCleanupLayout] = []
        self._zero_cost_try_transferred_class_cleanup_stack: list[set[str]] = []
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
                **self._clean_callable_context_from_var_map(),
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
            return True
        return current_func is not None and self._mir_function_uses_zero_cost_exception_abi(current_func)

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
        previous_cleanup_landing_state = getattr(self, "_emitting_zero_cost_cleanup_landing", False)
        self._emitting_zero_cost_cleanup_landing = True
        try:
            self._emit_cleanup_range(0, len(self._cleanup_vars))
            self._emit_constructor_initialized_fields_cleanup()
        finally:
            self._emitting_zero_cost_cleanup_landing = previous_cleanup_landing_state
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

    def _zero_cost_remaining_cleanup_unwind_label(self, start: int, end: int) -> str | None:
        if not self._uses_zero_cost_exceptions():
            return None
        if not self._current_func or not self._current_block:
            return None
        if end <= start:
            return None
        range_has_effect = getattr(self, "_cleanup_range_has_effect", None)
        has_cleanup = (
            range_has_effect(start, end)
            if range_has_effect is not None
            else True
        )
        if not has_cleanup:
            return None

        cleanup_block = self._current_func.new_block("remaining_cleanup_landing")
        landing_pad = MirLandingPad(label=cleanup_block.label, cleanup=True)
        landing_pad.result = MirVar(name=f"%{cleanup_block.label}_lp")
        self._current_func.locals.append(landing_pad.result)
        self._current_func.landing_blocks[cleanup_block.label] = landing_pad
        if self._current_func.personality is None:
            self._current_func.personality = DEFAULT_EH_PERSONALITY

        saved_block = self._current_block
        self._current_block = cleanup_block
        previous_cleanup_landing_state = getattr(self, "_emitting_zero_cost_cleanup_landing", False)
        self._emitting_zero_cost_cleanup_landing = True
        try:
            self._emit_cleanup_range(start, end)
        finally:
            self._emitting_zero_cost_cleanup_landing = previous_cleanup_landing_state
        self._current_block.terminator = MirResumeTerminator(landing_pad=landing_pad.result)
        self._current_block = saved_block
        return cleanup_block.label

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
        previous_cleanup_landing_state = getattr(self, "_emitting_zero_cost_cleanup_landing", False)
        self._emitting_zero_cost_cleanup_landing = True
        try:
            self._emit_cleanup_range(start, len(cleanup_vars))
        finally:
            self._emitting_zero_cost_cleanup_landing = previous_cleanup_landing_state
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
            exception_object_values(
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
        clean_callable_names: set[str] | None = None,
        clean_callable_list_names: set[str] | None = None,
        clean_callable_dict_names: set[str] | None = None,
        clean_callable_set_names: set[str] | None = None,
        clean_callable_tuple_names: set[str] | None = None,
        clean_callable_array_names: set[str] | None = None,
        clean_callable_list_iterator_names: set[str] | None = None,
        clean_callable_set_iterator_names: set[str] | None = None,
        clean_callable_tuple_iterator_names: set[str] | None = None,
        clean_callable_array_iterator_names: set[str] | None = None,
        clean_callable_dict_view_iterator_names: set[str] | None = None,
        legacy_callable_boundary_names: set[str] | None = None,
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
                clean_callable_names=clean_callable_names,
                clean_callable_list_names=clean_callable_list_names,
                clean_callable_dict_names=clean_callable_dict_names,
                clean_callable_set_names=clean_callable_set_names,
                clean_callable_tuple_names=clean_callable_tuple_names,
                clean_callable_list_iterator_names=clean_callable_list_iterator_names,
                clean_callable_set_iterator_names=clean_callable_set_iterator_names,
                clean_callable_tuple_iterator_names=clean_callable_tuple_iterator_names,
                clean_callable_dict_view_iterator_names=clean_callable_dict_view_iterator_names,
                legacy_callable_boundary_names=legacy_callable_boundary_names,
            )
        return self._zero_cost_builtin_raise_supported_before_catch_cleanup(
            stmt,
            current_func=current_func,
            clean_callable_names=clean_callable_names,
            clean_callable_list_names=clean_callable_list_names,
            clean_callable_dict_names=clean_callable_dict_names,
            clean_callable_set_names=clean_callable_set_names,
            clean_callable_tuple_names=clean_callable_tuple_names,
            clean_callable_array_names=clean_callable_array_names,
            clean_callable_list_iterator_names=clean_callable_list_iterator_names,
            clean_callable_set_iterator_names=clean_callable_set_iterator_names,
            clean_callable_tuple_iterator_names=clean_callable_tuple_iterator_names,
            clean_callable_array_iterator_names=clean_callable_array_iterator_names,
            clean_callable_dict_view_iterator_names=clean_callable_dict_view_iterator_names,
            legacy_callable_boundary_names=legacy_callable_boundary_names,
        )

    def _zero_cost_catch_user_exception_constructor_raise_supported(
        self,
        expr: HirCall,
        *,
        current_func: HirFunction | None = None,
        visiting: set[int] | None = None,
        clean_callable_names: set[str] | None = None,
        clean_callable_list_names: set[str] | None = None,
        clean_callable_dict_names: set[str] | None = None,
        clean_callable_set_names: set[str] | None = None,
        clean_callable_tuple_names: set[str] | None = None,
        clean_callable_array_names: set[str] | None = None,
        clean_callable_list_iterator_names: set[str] | None = None,
        clean_callable_set_iterator_names: set[str] | None = None,
        clean_callable_tuple_iterator_names: set[str] | None = None,
        clean_callable_array_iterator_names: set[str] | None = None,
        clean_callable_dict_view_iterator_names: set[str] | None = None,
        legacy_callable_boundary_names: set[str] | None = None,
    ) -> bool:
        if not isinstance(expr.callee, HirNameRef):
            return False
        if expr.callee.name not in getattr(self, "_class_fields", {}):
            return False
        if getattr(expr, "_runtime_kwarg_sources", None) or getattr(expr, "kw_unpack_args", None):
            return False
        current_func = current_func or self._current_func
        for arg in [*expr.args, *(expr.kwargs or {}).values()]:
            if self._expr_uses_dynamic_exception_abi_call(
                arg,
                clean_callable_names=clean_callable_names,
                clean_callable_list_names=clean_callable_list_names,
                clean_callable_dict_names=clean_callable_dict_names,
                clean_callable_set_names=clean_callable_set_names,
                clean_callable_tuple_names=clean_callable_tuple_names,
                clean_callable_list_iterator_names=clean_callable_list_iterator_names,
                clean_callable_set_iterator_names=clean_callable_set_iterator_names,
                clean_callable_tuple_iterator_names=clean_callable_tuple_iterator_names,
                clean_callable_dict_view_iterator_names=clean_callable_dict_view_iterator_names,
                legacy_callable_boundary_names=legacy_callable_boundary_names,
            ):
                return False
            if current_func is not None and self._expr_calls_explicit_exception_abi_function(
                arg,
                current_func,
                clean_callable_names=clean_callable_names,
                clean_callable_list_names=clean_callable_list_names,
                clean_callable_dict_names=clean_callable_dict_names,
                clean_callable_set_names=clean_callable_set_names,
                clean_callable_tuple_names=clean_callable_tuple_names,
                clean_callable_list_iterator_names=clean_callable_list_iterator_names,
                clean_callable_set_iterator_names=clean_callable_set_iterator_names,
                clean_callable_tuple_iterator_names=clean_callable_tuple_iterator_names,
                clean_callable_dict_view_iterator_names=clean_callable_dict_view_iterator_names,
                legacy_callable_boundary_names=legacy_callable_boundary_names,
            ):
                return False
        return self._zero_cost_user_exception_ctor_is_trivial(
            getattr(expr, "resolved_ctor", None),
            visiting,
        )

    def _clean_callable_context_for_function(self, func: HirFunction | None) -> dict[str, set[str]]:
        return {
            "clean_callable_names": self._clean_callable_param_names(func),
            "clean_callable_list_names": self._clean_callable_list_param_names(func),
            "clean_callable_dict_names": self._clean_callable_dict_param_names(func),
            "clean_callable_set_names": self._clean_callable_set_param_names(func),
            "clean_callable_tuple_names": self._clean_callable_tuple_param_names(func),
            "clean_callable_array_names": self._clean_callable_array_param_names(func),
            "clean_callable_list_iterator_names": set(),
            "clean_callable_set_iterator_names": set(),
            "clean_callable_tuple_iterator_names": set(),
            "clean_callable_array_iterator_names": set(),
            "clean_callable_dict_view_iterator_names": set(),
            "legacy_callable_boundary_names": self._legacy_callable_boundary_param_names(func),
        }

    def _normalized_clean_callable_context(
        self,
        current_func: HirFunction | None,
        *,
        clean_callable_names: set[str] | None = None,
        clean_callable_list_names: set[str] | None = None,
        clean_callable_dict_names: set[str] | None = None,
        clean_callable_set_names: set[str] | None = None,
        clean_callable_tuple_names: set[str] | None = None,
        clean_callable_array_names: set[str] | None = None,
        clean_callable_list_iterator_names: set[str] | None = None,
        clean_callable_set_iterator_names: set[str] | None = None,
        clean_callable_tuple_iterator_names: set[str] | None = None,
        clean_callable_array_iterator_names: set[str] | None = None,
        clean_callable_dict_view_iterator_names: set[str] | None = None,
        legacy_callable_boundary_names: set[str] | None = None,
    ) -> dict[str, set[str]]:
        base = self._clean_callable_context_for_function(current_func)
        context = {
            "clean_callable_names": set(
                base["clean_callable_names"] if clean_callable_names is None else clean_callable_names
            ),
            "clean_callable_list_names": set(
                base["clean_callable_list_names"]
                if clean_callable_list_names is None
                else clean_callable_list_names
            ),
            "clean_callable_dict_names": set(
                base["clean_callable_dict_names"]
                if clean_callable_dict_names is None
                else clean_callable_dict_names
            ),
            "clean_callable_set_names": set(
                base["clean_callable_set_names"] if clean_callable_set_names is None else clean_callable_set_names
            ),
            "clean_callable_tuple_names": set(
                base["clean_callable_tuple_names"]
                if clean_callable_tuple_names is None
                else clean_callable_tuple_names
            ),
            "clean_callable_array_names": set(
                base["clean_callable_array_names"]
                if clean_callable_array_names is None
                else clean_callable_array_names
            ),
            "clean_callable_list_iterator_names": set(
                base["clean_callable_list_iterator_names"]
                if clean_callable_list_iterator_names is None
                else clean_callable_list_iterator_names
            ),
            "clean_callable_set_iterator_names": set(
                base["clean_callable_set_iterator_names"]
                if clean_callable_set_iterator_names is None
                else clean_callable_set_iterator_names
            ),
            "clean_callable_tuple_iterator_names": set(
                base["clean_callable_tuple_iterator_names"]
                if clean_callable_tuple_iterator_names is None
                else clean_callable_tuple_iterator_names
            ),
            "clean_callable_array_iterator_names": set(
                base["clean_callable_array_iterator_names"]
                if clean_callable_array_iterator_names is None
                else clean_callable_array_iterator_names
            ),
            "clean_callable_dict_view_iterator_names": set(
                base["clean_callable_dict_view_iterator_names"]
                if clean_callable_dict_view_iterator_names is None
                else clean_callable_dict_view_iterator_names
            ),
        }
        context["legacy_callable_boundary_names"] = set(
            base["legacy_callable_boundary_names"]
            if legacy_callable_boundary_names is None
            else legacy_callable_boundary_names
        )
        return context

    def _clean_callable_context_from_var_map(self) -> dict[str, set[str]]:
        context = {
            "clean_callable_names": set(),
            "clean_callable_list_names": set(),
            "clean_callable_dict_names": set(),
            "clean_callable_set_names": set(),
            "clean_callable_tuple_names": set(),
            "clean_callable_array_names": set(),
            "clean_callable_list_iterator_names": set(),
            "clean_callable_set_iterator_names": set(),
            "clean_callable_tuple_iterator_names": set(),
            "clean_callable_array_iterator_names": set(),
            "clean_callable_dict_view_iterator_names": set(),
        }
        for name, var in getattr(self, "_var_map", {}).items():
            typ = self._canonical_type(getattr(var, "type", None))
            if isinstance(typ, HirFuncType) and getattr(var, "callable_abi", None) == "clean":
                context["clean_callable_names"].add(name)
            if isinstance(typ, HirListType) and (
                getattr(var, "list_elem_callable_abi", None) == "clean"
                or getattr(var, "list_elem_tuple_elem_callable_abis", None) is not None
            ):
                context["clean_callable_list_names"].add(name)
            if isinstance(typ, HirDictType) and (
                getattr(var, "dict_value_callable_abi", None) == "clean"
                or getattr(var, "dict_value_list_elem_callable_abi", None) == "clean"
                or getattr(var, "dict_value_tuple_elem_callable_abis", None) is not None
            ):
                context["clean_callable_dict_names"].add(name)
            if isinstance(typ, HirSetType) and getattr(var, "set_elem_callable_abi", None) == "clean":
                context["clean_callable_set_names"].add(name)
            if isinstance(typ, HirTupleType) and getattr(var, "tuple_elem_callable_abis", None) is not None:
                context["clean_callable_tuple_names"].add(name)
            if isinstance(typ, HirArrayType) and getattr(var, "callable_storage_abi", None) is not None:
                context["clean_callable_array_names"].add(name)
            if self._is_list_iterator_type(typ) and (
                getattr(var, "list_elem_callable_abi", None) == "clean"
                or getattr(var, "list_elem_tuple_elem_callable_abis", None) is not None
            ):
                context["clean_callable_list_iterator_names"].add(name)
            if self._is_set_iterator_type(typ) and getattr(var, "set_elem_callable_abi", None) == "clean":
                context["clean_callable_set_iterator_names"].add(name)
            if self._is_tuple_iterator_type(typ) and getattr(var, "tuple_elem_callable_abis", None) is not None:
                context["clean_callable_tuple_iterator_names"].add(name)
            if self._is_array_iterator_type(typ) and getattr(var, "callable_storage_abi", None) is not None:
                context["clean_callable_array_iterator_names"].add(name)
            if self._is_dict_view_iterator_type(typ) and (
                getattr(var, "dict_value_callable_abi", None) == "clean"
                or getattr(var, "dict_value_list_elem_callable_abi", None) == "clean"
                or getattr(var, "dict_value_tuple_elem_callable_abis", None) is not None
                or getattr(var, "tuple_elem_callable_abis", None) is not None
            ):
                context["clean_callable_dict_view_iterator_names"].add(name)
        return context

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
        clean_context = self._clean_callable_context_from_var_map()
        for arg in arg_exprs:
            if self._expr_uses_dynamic_exception_abi_call(
                arg,
                **clean_context,
            ):
                return False
            if self._current_func is not None and self._expr_calls_explicit_exception_abi_function(
                arg,
                self._current_func,
                **clean_context,
            ):
                return False
        return True

    def _zero_cost_builtin_raise_supported_before_catch_cleanup(
        self,
        stmt: HirRaise,
        *,
        current_func: HirFunction | None = None,
        clean_callable_names: set[str] | None = None,
        clean_callable_list_names: set[str] | None = None,
        clean_callable_dict_names: set[str] | None = None,
        clean_callable_set_names: set[str] | None = None,
        clean_callable_tuple_names: set[str] | None = None,
        clean_callable_array_names: set[str] | None = None,
        clean_callable_list_iterator_names: set[str] | None = None,
        clean_callable_set_iterator_names: set[str] | None = None,
        clean_callable_tuple_iterator_names: set[str] | None = None,
        clean_callable_array_iterator_names: set[str] | None = None,
        clean_callable_dict_view_iterator_names: set[str] | None = None,
        legacy_callable_boundary_names: set[str] | None = None,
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
        if self._expr_uses_dynamic_exception_abi_call(
            message_expr,
            clean_callable_names=clean_callable_names,
            clean_callable_list_names=clean_callable_list_names,
            clean_callable_dict_names=clean_callable_dict_names,
            clean_callable_set_names=clean_callable_set_names,
            clean_callable_tuple_names=clean_callable_tuple_names,
            clean_callable_array_names=clean_callable_array_names,
            clean_callable_list_iterator_names=clean_callable_list_iterator_names,
            clean_callable_set_iterator_names=clean_callable_set_iterator_names,
            clean_callable_tuple_iterator_names=clean_callable_tuple_iterator_names,
            clean_callable_array_iterator_names=clean_callable_array_iterator_names,
            clean_callable_dict_view_iterator_names=clean_callable_dict_view_iterator_names,
            legacy_callable_boundary_names=legacy_callable_boundary_names,
        ):
            return False
        current_func = current_func or self._current_func
        if current_func is not None and self._expr_calls_explicit_exception_abi_function(
            message_expr,
            current_func,
            clean_callable_names=clean_callable_names,
            clean_callable_list_names=clean_callable_list_names,
            clean_callable_dict_names=clean_callable_dict_names,
            clean_callable_set_names=clean_callable_set_names,
            clean_callable_tuple_names=clean_callable_tuple_names,
            clean_callable_array_names=clean_callable_array_names,
            clean_callable_list_iterator_names=clean_callable_list_iterator_names,
            clean_callable_set_iterator_names=clean_callable_set_iterator_names,
            clean_callable_tuple_iterator_names=clean_callable_tuple_iterator_names,
            clean_callable_array_iterator_names=clean_callable_array_iterator_names,
            clean_callable_dict_view_iterator_names=clean_callable_dict_view_iterator_names,
            legacy_callable_boundary_names=legacy_callable_boundary_names,
        ):
            return False
        for node in self._walk_expressions(message_expr):
            if not isinstance(node, HirCall):
                continue
            targets = self._call_target_functions(node)
            if not targets:
                return False
            for target in targets:
                if self._call_target_uses_unbridgeable_explicit_exception_abi(node, target):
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
            exception_object_values(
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
            exception_object_values(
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
            exception_object_values(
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
            exception_object_values(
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
            self._apply_class_field_callable_storage_metadata(field_addr, class_name, field_name, field_type)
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
            if self._metadata_expr_may_unwind_in_zero_cost_context(node, visiting):
                return True
            if not isinstance(node, HirCall):
                continue
            targets = self._call_target_functions(node)
            if not targets:
                if self._call_is_known_no_unwind_runtime_method(node):
                    continue
                if self._call_is_known_no_unwind_ref_deref(node):
                    continue
                return True
            for target in targets:
                if self._function_may_unwind_in_zero_cost_context(target, visiting):
                    return True
        return False

    def _function_may_unwind_in_zero_cost_context(self, func: HirFunction, visiting: set[int] | None = None) -> bool:
        if visiting is None:
            visiting = set()
        if id(func) in visiting:
            return False
        visiting.add(id(func))
        try:
            if self._function_is_unsupported_exception_abi_boundary(func):
                return True
            return self._body_may_unwind_in_zero_cost_context(getattr(func, "body", []), func, visiting)
        finally:
            visiting.remove(id(func))

    def _body_may_unwind_in_zero_cost_context(
        self,
        body,
        current_func: HirFunction,
        visiting: set[int],
        clean_callable_names: set[str] | None = None,
        clean_callable_list_names: set[str] | None = None,
        clean_callable_dict_names: set[str] | None = None,
        clean_callable_set_names: set[str] | None = None,
        clean_callable_tuple_names: set[str] | None = None,
        clean_callable_array_names: set[str] | None = None,
        clean_callable_list_iterator_names: set[str] | None = None,
        clean_callable_set_iterator_names: set[str] | None = None,
        clean_callable_tuple_iterator_names: set[str] | None = None,
        clean_callable_array_iterator_names: set[str] | None = None,
        clean_callable_dict_view_iterator_names: set[str] | None = None,
        legacy_callable_boundary_names: set[str] | None = None,
    ) -> bool:
        clean_context = self._normalized_clean_callable_context(
            current_func,
            clean_callable_names=clean_callable_names,
            clean_callable_list_names=clean_callable_list_names,
            clean_callable_dict_names=clean_callable_dict_names,
            clean_callable_set_names=clean_callable_set_names,
            clean_callable_tuple_names=clean_callable_tuple_names,
            clean_callable_array_names=clean_callable_array_names,
            clean_callable_list_iterator_names=clean_callable_list_iterator_names,
            clean_callable_set_iterator_names=clean_callable_set_iterator_names,
            clean_callable_tuple_iterator_names=clean_callable_tuple_iterator_names,
            clean_callable_array_iterator_names=clean_callable_array_iterator_names,
            clean_callable_dict_view_iterator_names=clean_callable_dict_view_iterator_names,
            legacy_callable_boundary_names=legacy_callable_boundary_names,
        )
        clean_callable_names = clean_context["clean_callable_names"]
        clean_callable_list_names = clean_context["clean_callable_list_names"]
        clean_callable_dict_names = clean_context["clean_callable_dict_names"]
        clean_callable_set_names = clean_context["clean_callable_set_names"]
        clean_callable_tuple_names = clean_context["clean_callable_tuple_names"]
        clean_callable_array_names = clean_context["clean_callable_array_names"]
        clean_callable_list_iterator_names = clean_context["clean_callable_list_iterator_names"]
        clean_callable_set_iterator_names = clean_context["clean_callable_set_iterator_names"]
        clean_callable_tuple_iterator_names = clean_context["clean_callable_tuple_iterator_names"]
        clean_callable_array_iterator_names = clean_context["clean_callable_array_iterator_names"]
        clean_callable_dict_view_iterator_names = clean_context["clean_callable_dict_view_iterator_names"]
        legacy_callable_boundary_names = clean_context["legacy_callable_boundary_names"]
        for stmt in body:
            if self._stmt_may_unwind_in_zero_cost_context(
                stmt,
                current_func,
                visiting,
                clean_callable_names=clean_callable_names,
                clean_callable_list_names=clean_callable_list_names,
                clean_callable_dict_names=clean_callable_dict_names,
                clean_callable_set_names=clean_callable_set_names,
                clean_callable_tuple_names=clean_callable_tuple_names,
                clean_callable_array_names=clean_callable_array_names,
                clean_callable_list_iterator_names=clean_callable_list_iterator_names,
                clean_callable_set_iterator_names=clean_callable_set_iterator_names,
                clean_callable_tuple_iterator_names=clean_callable_tuple_iterator_names,
                clean_callable_array_iterator_names=clean_callable_array_iterator_names,
                clean_callable_dict_view_iterator_names=clean_callable_dict_view_iterator_names,
                legacy_callable_boundary_names=legacy_callable_boundary_names,
            ):
                return True
            self._update_clean_callable_context_from_stmt(
                stmt,
                clean_callable_names,
                clean_callable_list_names=clean_callable_list_names,
                clean_callable_dict_names=clean_callable_dict_names,
                clean_callable_set_names=clean_callable_set_names,
                clean_callable_tuple_names=clean_callable_tuple_names,
                clean_callable_array_names=clean_callable_array_names,
                clean_callable_list_iterator_names=clean_callable_list_iterator_names,
                clean_callable_set_iterator_names=clean_callable_set_iterator_names,
                clean_callable_tuple_iterator_names=clean_callable_tuple_iterator_names,
                clean_callable_array_iterator_names=clean_callable_array_iterator_names,
                clean_callable_dict_view_iterator_names=clean_callable_dict_view_iterator_names,
            )
            self._update_legacy_callable_boundary_context_from_stmt(stmt, legacy_callable_boundary_names)
        return False

    def _stmt_may_unwind_in_zero_cost_context(
        self,
        stmt,
        current_func: HirFunction,
        visiting: set[int],
        clean_callable_names: set[str] | None = None,
        clean_callable_list_names: set[str] | None = None,
        clean_callable_dict_names: set[str] | None = None,
        clean_callable_set_names: set[str] | None = None,
        clean_callable_tuple_names: set[str] | None = None,
        clean_callable_array_names: set[str] | None = None,
        clean_callable_list_iterator_names: set[str] | None = None,
        clean_callable_set_iterator_names: set[str] | None = None,
        clean_callable_tuple_iterator_names: set[str] | None = None,
        clean_callable_array_iterator_names: set[str] | None = None,
        clean_callable_dict_view_iterator_names: set[str] | None = None,
        legacy_callable_boundary_names: set[str] | None = None,
    ) -> bool:
        if isinstance(stmt, HirRaise):
            return True
        if isinstance(stmt, HirTry):
            if self._try_finally_supports_zero_cost_normal_only(stmt, current_func=current_func, visiting=visiting):
                return False
            if self._try_finally_supports_zero_cost_no_unwind_control_flow(stmt, current_func, visiting):
                return False
            return self._try_except_may_unwind_in_zero_cost_context(stmt, current_func, visiting)
        clean_context = self._normalized_clean_callable_context(
            current_func,
            clean_callable_names=clean_callable_names,
            clean_callable_list_names=clean_callable_list_names,
            clean_callable_dict_names=clean_callable_dict_names,
            clean_callable_set_names=clean_callable_set_names,
            clean_callable_tuple_names=clean_callable_tuple_names,
            clean_callable_array_names=clean_callable_array_names,
            clean_callable_list_iterator_names=clean_callable_list_iterator_names,
            clean_callable_set_iterator_names=clean_callable_set_iterator_names,
            clean_callable_tuple_iterator_names=clean_callable_tuple_iterator_names,
            clean_callable_array_iterator_names=clean_callable_array_iterator_names,
            clean_callable_dict_view_iterator_names=clean_callable_dict_view_iterator_names,
            legacy_callable_boundary_names=legacy_callable_boundary_names,
        )
        clean_callable_names = clean_context["clean_callable_names"]
        clean_callable_list_names = clean_context["clean_callable_list_names"]
        clean_callable_dict_names = clean_context["clean_callable_dict_names"]
        clean_callable_set_names = clean_context["clean_callable_set_names"]
        clean_callable_tuple_names = clean_context["clean_callable_tuple_names"]
        clean_callable_array_names = clean_context["clean_callable_array_names"]
        clean_callable_list_iterator_names = clean_context["clean_callable_list_iterator_names"]
        clean_callable_set_iterator_names = clean_context["clean_callable_set_iterator_names"]
        clean_callable_tuple_iterator_names = clean_context["clean_callable_tuple_iterator_names"]
        clean_callable_array_iterator_names = clean_context["clean_callable_array_iterator_names"]
        clean_callable_dict_view_iterator_names = clean_context["clean_callable_dict_view_iterator_names"]
        legacy_callable_boundary_names = clean_context["legacy_callable_boundary_names"]
        if self._stmt_uses_dynamic_exception_abi_call(
            stmt,
            current_func=current_func,
            clean_callable_names=clean_callable_names,
            clean_callable_list_names=clean_callable_list_names,
            clean_callable_dict_names=clean_callable_dict_names,
            clean_callable_set_names=clean_callable_set_names,
            clean_callable_tuple_names=clean_callable_tuple_names,
            clean_callable_array_names=clean_callable_array_names,
            clean_callable_list_iterator_names=clean_callable_list_iterator_names,
            clean_callable_set_iterator_names=clean_callable_set_iterator_names,
            clean_callable_tuple_iterator_names=clean_callable_tuple_iterator_names,
            clean_callable_array_iterator_names=clean_callable_array_iterator_names,
            clean_callable_dict_view_iterator_names=clean_callable_dict_view_iterator_names,
            legacy_callable_boundary_names=legacy_callable_boundary_names,
            allow_clean_vref_dispatch=True,
        ):
            return True
        if self._stmt_calls_explicit_exception_abi_function(
            stmt,
            current_func,
            clean_callable_names=clean_callable_names,
            clean_callable_list_names=clean_callable_list_names,
            clean_callable_dict_names=clean_callable_dict_names,
            clean_callable_set_names=clean_callable_set_names,
            clean_callable_tuple_names=clean_callable_tuple_names,
            clean_callable_array_names=clean_callable_array_names,
            clean_callable_list_iterator_names=clean_callable_list_iterator_names,
            clean_callable_set_iterator_names=clean_callable_set_iterator_names,
            clean_callable_tuple_iterator_names=clean_callable_tuple_iterator_names,
            clean_callable_array_iterator_names=clean_callable_array_iterator_names,
            clean_callable_dict_view_iterator_names=clean_callable_dict_view_iterator_names,
            legacy_callable_boundary_names=legacy_callable_boundary_names,
        ):
            return True
        if self._metadata_stmt_may_unwind_in_zero_cost_context(stmt, visiting):
            return True
        for expr in self._stmt_expressions(stmt):
            for node in self._walk_expressions(expr):
                if self._metadata_expr_may_unwind_in_zero_cost_context(node, visiting):
                    return True
                if not isinstance(node, HirCall):
                    continue
                vref_names = self._vref_call_unwind_exception_names(node, visiting)
                if vref_names is not None:
                    if vref_names:
                        return True
                    continue
                if self._vref_dynamic_call_can_use_clean_abi(node):
                    return True
                targets = self._call_target_functions(node)
                if not targets:
                    if self._call_is_known_no_unwind_runtime_method(node):
                        continue
                    if self._call_is_known_no_unwind_ref_deref(node):
                        continue
                    return True
                for target in targets:
                    if self._function_may_unwind_in_zero_cost_context(target, visiting):
                        return True

        def branch_body_may_unwind(branch_body) -> bool:
            return self._body_may_unwind_in_zero_cost_context(
                branch_body,
                current_func,
                visiting,
                clean_callable_names=set(clean_callable_names),
                clean_callable_list_names=set(clean_callable_list_names),
                clean_callable_dict_names=set(clean_callable_dict_names),
                clean_callable_set_names=set(clean_callable_set_names),
                clean_callable_tuple_names=set(clean_callable_tuple_names),
                clean_callable_array_names=set(clean_callable_array_names),
                clean_callable_list_iterator_names=set(clean_callable_list_iterator_names),
                clean_callable_set_iterator_names=set(clean_callable_set_iterator_names),
                clean_callable_tuple_iterator_names=set(clean_callable_tuple_iterator_names),
                clean_callable_array_iterator_names=set(clean_callable_array_iterator_names),
                clean_callable_dict_view_iterator_names=set(clean_callable_dict_view_iterator_names),
                legacy_callable_boundary_names=set(legacy_callable_boundary_names),
            )

        if isinstance(stmt, HirIf):
            if branch_body_may_unwind(stmt.then_body):
                return True
            for _, elif_body in stmt.elif_clauses:
                if branch_body_may_unwind(elif_body):
                    return True
            return bool(stmt.else_body) and branch_body_may_unwind(stmt.else_body)
        if isinstance(stmt, HirMatch):
            return any(branch_body_may_unwind(case.body) for case in stmt.cases)
        if isinstance(stmt, HirWhile):
            return branch_body_may_unwind(stmt.body)
        if isinstance(stmt, HirFor):
            body_context = {
                "callable": set(clean_callable_names),
                "callable_list": set(clean_callable_list_names),
                "callable_dict": set(clean_callable_dict_names),
                "callable_set": set(clean_callable_set_names),
                "callable_tuple": set(clean_callable_tuple_names),
                "callable_array": set(clean_callable_array_names),
                "callable_list_iterator": set(clean_callable_list_iterator_names),
                "callable_set_iterator": set(clean_callable_set_iterator_names),
                "callable_tuple_iterator": set(clean_callable_tuple_iterator_names),
                "callable_array_iterator": set(clean_callable_array_iterator_names),
                "callable_dict_view_iterator": set(clean_callable_dict_view_iterator_names),
                "legacy_callable_boundary": set(),
                "vref_list_iterator": set(),
                "vref_dict_view_iterator": set(),
            }
            self._update_zero_cost_support_context_from_for_targets(stmt, body_context)
            return self._body_may_unwind_in_zero_cost_context(
                stmt.body,
                current_func,
                visiting,
                clean_callable_names=body_context["callable"],
                clean_callable_list_names=body_context["callable_list"],
                clean_callable_dict_names=body_context["callable_dict"],
                clean_callable_set_names=body_context["callable_set"],
                clean_callable_tuple_names=body_context["callable_tuple"],
                clean_callable_array_names=body_context["callable_array"],
                clean_callable_list_iterator_names=body_context["callable_list_iterator"],
                clean_callable_set_iterator_names=body_context["callable_set_iterator"],
                clean_callable_tuple_iterator_names=body_context["callable_tuple_iterator"],
                clean_callable_array_iterator_names=body_context["callable_array_iterator"],
                clean_callable_dict_view_iterator_names=body_context["callable_dict_view_iterator"],
                legacy_callable_boundary_names=body_context["legacy_callable_boundary"],
            )
        return False

    def _metadata_expr_may_unwind_in_zero_cost_context(self, expr, visiting: set[int]) -> bool:
        return any(
            self._function_may_unwind_in_zero_cost_context(target, visiting)
            for target in self._metadata_expr_target_functions(expr)
        )

    def _metadata_stmt_may_unwind_in_zero_cost_context(self, stmt, visiting: set[int]) -> bool:
        return any(
            self._function_may_unwind_in_zero_cost_context(target, visiting)
            for target in self._metadata_stmt_target_functions(stmt)
        )

    def _metadata_expr_target_functions(self, expr) -> list[HirFunction]:
        targets: list[HirFunction] = []
        if isinstance(expr, HirBinOp):
            resolved = getattr(expr, "resolved_func", None)
            if isinstance(resolved, HirFunction):
                targets.append(resolved)
            for attr in ("_sequence_len_func", "_sequence_getitem_func"):
                func = getattr(expr, attr, None)
                if isinstance(func, HirFunction):
                    targets.append(func)
        elif isinstance(expr, HirSubscript):
            resolved = getattr(expr, "resolved_func", None)
            if isinstance(resolved, HirFunction):
                targets.append(resolved)
        return self._unique_metadata_targets(targets)

    def _metadata_stmt_target_functions(self, stmt) -> list[HirFunction]:
        targets: list[HirFunction] = []
        if isinstance(stmt, HirAssign):
            assign_func = getattr(stmt, "_assign_func", None)
            if isinstance(assign_func, HirFunction):
                targets.append(assign_func)
            target_walker = getattr(self, "_assignment_targets_with_resolved_setitem", None)
            if target_walker is not None:
                for target in target_walker(getattr(stmt, "target", None)):
                    setitem = getattr(target, "resolved_setitem", None)
                    if isinstance(setitem, HirFunction):
                        targets.append(setitem)
        elif isinstance(stmt, HirFor):
            for attr in ("_iterator_iter_func", "_sequence_len_func", "_sequence_getitem_func"):
                func = getattr(stmt, attr, None)
                if isinstance(func, HirFunction):
                    targets.append(func)
        return self._unique_metadata_targets(targets)

    def _unique_metadata_targets(self, targets: list[HirFunction]) -> list[HirFunction]:
        seen: set[int] = set()
        unique: list[HirFunction] = []
        for target in targets:
            target_id = id(target)
            if target_id in seen:
                continue
            seen.add(target_id)
            unique.append(target)
        return unique

    def _call_is_known_no_unwind_runtime_method(self, call: HirCall) -> bool:
        callee = getattr(call, "callee", None)
        if not isinstance(callee, HirAttr):
            return False
        receiver_type = self._canonical_type(getattr(callee.obj, "resolved_type", None))
        if isinstance(receiver_type, HirListType) and callee.name == "append":
            return True
        if isinstance(receiver_type, HirSetType) and callee.name in {"add", "remove"}:
            return True
        if isinstance(receiver_type, HirDictType) and callee.name == "remove":
            return True
        if isinstance(receiver_type, HirDictType) and callee.name in {"values", "items"}:
            return True
        return False

    def _call_is_known_no_unwind_builtin_name(self, call: HirCall) -> bool:
        callee = getattr(call, "callee", None)
        if not isinstance(callee, HirNameRef):
            return False
        if callee.name == "len" and getattr(call, "resolved_func", None) is None:
            return True
        if callee.name in {"iter", "enumerate"} and len(getattr(call, "args", []) or []) == 1 and not call.kwargs:
            source_type = self._canonical_type(getattr(call.args[0], "resolved_type", None))
            return isinstance(source_type, (HirListType, HirTupleType))
        return False

    def _call_is_known_no_unwind_ref_deref(self, call: HirCall) -> bool:
        if getattr(call, "args", None) or getattr(call, "kwargs", None) or getattr(call, "kw_unpack_args", None):
            return False
        canonical_type = getattr(self, "_canonical_type", lambda typ: typ)
        callee_type = canonical_type(getattr(call.callee, "resolved_type", None))
        return isinstance(callee_type, (HirRefType, HirCrefType))

    def _call_is_known_no_unwind_default_class_construction(self, call: HirCall) -> bool:
        if getattr(call, "args", None) or getattr(call, "kwargs", None) or getattr(call, "kw_unpack_args", None):
            return False
        if not hasattr(self, "_constructor_class_for_call"):
            return False
        cls = self._constructor_class_for_call(call)
        if not isinstance(cls, HirClass):
            return False
        if self._resolved_constructor_for_call(call) is not None:
            return False
        return self._class_value_storage_supports_zero_cost_fast_path(cls)

    def _call_is_known_no_unwind_clean_callable_iter(
        self,
        call: HirCall,
        *,
        clean_callable_dict_names: set[str] | None = None,
        clean_callable_list_names: set[str] | None = None,
        clean_callable_set_names: set[str] | None = None,
        clean_callable_tuple_names: set[str] | None = None,
        clean_callable_list_iterator_names: set[str] | None = None,
        clean_callable_set_iterator_names: set[str] | None = None,
        clean_callable_tuple_iterator_names: set[str] | None = None,
        clean_callable_dict_view_iterator_names: set[str] | None = None,
        legacy_callable_boundary_names: set[str] | None = None,
    ) -> bool:
        callee = getattr(call, "callee", None)
        if not (
            isinstance(callee, HirNameRef)
            and callee.name in {"iter", "enumerate"}
            and len(call.args) == 1
            and not call.kwargs
        ):
            return False
        source = call.args[0]
        if isinstance(source, HirNameRef):
            if callee.name == "enumerate":
                return (
                    source.name in (clean_callable_list_names or set())
                    or source.name in (clean_callable_set_names or set())
                    or source.name in (clean_callable_list_iterator_names or set())
                    or source.name in (clean_callable_set_iterator_names or set())
                    or source.name in (clean_callable_tuple_names or set())
                    or source.name in (clean_callable_tuple_iterator_names or set())
                    or source.name in (clean_callable_dict_view_iterator_names or set())
                )
            return (
                source.name in (clean_callable_list_names or set())
                or source.name in (clean_callable_set_names or set())
                or source.name in (clean_callable_list_iterator_names or set())
                or source.name in (clean_callable_set_iterator_names or set())
                or source.name in (clean_callable_tuple_names or set())
                or source.name in (clean_callable_tuple_iterator_names or set())
                or source.name in (clean_callable_dict_view_iterator_names or set())
            )
        if self._expr_is_clean_callable_list_value(
            source,
            clean_list_names=clean_callable_list_names,
            clean_tuple_names=clean_callable_tuple_names,
        ):
            return True
        if self._expr_is_clean_callable_tuple_value(
            source,
            clean_tuple_names=clean_callable_tuple_names,
            clean_list_names=clean_callable_list_names,
            clean_dict_names=clean_callable_dict_names,
        ):
            return True
        if self._expr_is_clean_callable_set_value(
            source,
            clean_set_names=clean_callable_set_names,
        ):
            return True
        if self._expr_is_clean_callable_list_iterator_value(
            source,
            clean_callable_list_names,
            clean_callable_list_iterator_names,
        ):
            return True
        if self._expr_is_clean_callable_set_iterator_value(
            source,
            clean_callable_set_names,
            clean_callable_set_iterator_names,
        ):
            return True
        if self._expr_is_clean_callable_tuple_iterator_value(
            source,
            clean_callable_tuple_names,
            clean_callable_tuple_iterator_names,
        ):
            return True
        if self._expr_is_clean_callable_dict_view_iterator_value(
            source,
            clean_callable_dict_names,
            clean_callable_dict_view_iterator_names,
        ):
            return True
        return (
            isinstance(source, HirCall)
            and isinstance(source.callee, HirAttr)
            and source.callee.name in {"values", "items"}
            and not source.args
            and not source.kwargs
            and self._expr_is_clean_callable_dict_value(
                source.callee.obj,
                clean_dict_names=clean_callable_dict_names,
            )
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
                    targets = self._call_target_functions(node)
                    if not targets:
                        return False
                    for target in targets:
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
        clean_context = self._clean_callable_context_before_try(stmt, current_func)
        if not stmt.except_clauses or not self._try_supports_zero_cost_fast_path(
            stmt,
            current_func=current_func,
            visiting=visiting,
            **clean_context,
        ):
            return True
        clean_callable_names = set(clean_context["clean_callable_names"])
        clean_callable_list_names = set(clean_context["clean_callable_list_names"])
        clean_callable_dict_names = set(clean_context["clean_callable_dict_names"])
        clean_callable_set_names = set(clean_context["clean_callable_set_names"])
        clean_callable_tuple_names = set(clean_context["clean_callable_tuple_names"])
        clean_callable_array_names = set(clean_context["clean_callable_array_names"])
        clean_callable_list_iterator_names = set(clean_context["clean_callable_list_iterator_names"])
        clean_callable_set_iterator_names = set(clean_context["clean_callable_set_iterator_names"])
        clean_callable_tuple_iterator_names = set(clean_context["clean_callable_tuple_iterator_names"])
        clean_callable_array_iterator_names = set(clean_context["clean_callable_array_iterator_names"])
        clean_callable_dict_view_iterator_names = set(clean_context["clean_callable_dict_view_iterator_names"])
        legacy_callable_boundary_names = set(clean_context.get("legacy_callable_boundary_names", set()))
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
                    not self._raise_supports_zero_cost_fast_path(
                        nested,
                        visiting=visiting,
                        current_func=current_func,
                        clean_callable_names=clean_callable_names,
                        clean_callable_list_names=clean_callable_list_names,
                        clean_callable_dict_names=clean_callable_dict_names,
                        clean_callable_set_names=clean_callable_set_names,
                        clean_callable_tuple_names=clean_callable_tuple_names,
                        clean_callable_array_names=clean_callable_array_names,
                        clean_callable_list_iterator_names=clean_callable_list_iterator_names,
                        clean_callable_set_iterator_names=clean_callable_set_iterator_names,
                        clean_callable_tuple_iterator_names=clean_callable_tuple_iterator_names,
                        clean_callable_array_iterator_names=clean_callable_array_iterator_names,
                        clean_callable_dict_view_iterator_names=clean_callable_dict_view_iterator_names,
                        legacy_callable_boundary_names=legacy_callable_boundary_names,
                    )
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
            if isinstance(nested, HirVarDecl):
                if not self._local_var_decl_supports_zero_cost_fast_path(
                    nested,
                    current_func,
                    clean_callable_names=clean_callable_names,
                    clean_callable_list_names=clean_callable_list_names,
                    clean_callable_dict_names=clean_callable_dict_names,
                    clean_callable_set_names=clean_callable_set_names,
                    clean_callable_tuple_names=clean_callable_tuple_names,
                    clean_callable_array_names=clean_callable_array_names,
                    clean_callable_list_iterator_names=clean_callable_list_iterator_names,
                    clean_callable_set_iterator_names=clean_callable_set_iterator_names,
                    clean_callable_tuple_iterator_names=clean_callable_tuple_iterator_names,
                    clean_callable_array_iterator_names=clean_callable_array_iterator_names,
                    clean_callable_dict_view_iterator_names=clean_callable_dict_view_iterator_names,
                    legacy_callable_boundary_names=legacy_callable_boundary_names,
                ):
                    return True
            if self._stmt_uses_dynamic_exception_abi_call(
                nested,
                clean_callable_names=clean_callable_names,
                clean_callable_list_names=clean_callable_list_names,
                clean_callable_dict_names=clean_callable_dict_names,
                clean_callable_set_names=clean_callable_set_names,
                clean_callable_tuple_names=clean_callable_tuple_names,
                clean_callable_list_iterator_names=clean_callable_list_iterator_names,
                clean_callable_set_iterator_names=clean_callable_set_iterator_names,
                clean_callable_tuple_iterator_names=clean_callable_tuple_iterator_names,
                clean_callable_dict_view_iterator_names=clean_callable_dict_view_iterator_names,
                legacy_callable_boundary_names=legacy_callable_boundary_names,
                allow_clean_vref_dispatch=True,
            ):
                return True
            if self._stmt_calls_explicit_exception_abi_function(
                nested,
                current_func,
                clean_callable_names=clean_callable_names,
                clean_callable_list_names=clean_callable_list_names,
                clean_callable_dict_names=clean_callable_dict_names,
                clean_callable_set_names=clean_callable_set_names,
                clean_callable_tuple_names=clean_callable_tuple_names,
                clean_callable_list_iterator_names=clean_callable_list_iterator_names,
                clean_callable_set_iterator_names=clean_callable_set_iterator_names,
                clean_callable_tuple_iterator_names=clean_callable_tuple_iterator_names,
                clean_callable_dict_view_iterator_names=clean_callable_dict_view_iterator_names,
                legacy_callable_boundary_names=legacy_callable_boundary_names,
            ) and not self._stmt_call_unwinds_are_caught_by_except_clauses(
                nested,
                stmt.except_clauses,
                visiting,
                current_func=current_func,
                clean_callable_names=clean_callable_names,
                clean_callable_list_names=clean_callable_list_names,
                clean_callable_dict_names=clean_callable_dict_names,
                clean_callable_set_names=clean_callable_set_names,
                clean_callable_tuple_names=clean_callable_tuple_names,
                clean_callable_list_iterator_names=clean_callable_list_iterator_names,
                clean_callable_set_iterator_names=clean_callable_set_iterator_names,
                clean_callable_tuple_iterator_names=clean_callable_tuple_iterator_names,
                clean_callable_dict_view_iterator_names=clean_callable_dict_view_iterator_names,
                legacy_callable_boundary_names=legacy_callable_boundary_names,
            ):
                return True
            if (
                self._stmt_contains_call_expr(nested)
                and not self._stmt_calls_only_zero_cost_no_unwind_functions(nested, visiting)
                and not self._stmt_call_unwinds_are_caught_by_except_clauses(
                    nested,
                    stmt.except_clauses,
                    visiting,
                    current_func=current_func,
                    clean_callable_names=clean_callable_names,
                    clean_callable_list_names=clean_callable_list_names,
                    clean_callable_dict_names=clean_callable_dict_names,
                    clean_callable_set_names=clean_callable_set_names,
                    clean_callable_tuple_names=clean_callable_tuple_names,
                    clean_callable_array_names=clean_callable_array_names,
                    clean_callable_list_iterator_names=clean_callable_list_iterator_names,
                    clean_callable_set_iterator_names=clean_callable_set_iterator_names,
                    clean_callable_tuple_iterator_names=clean_callable_tuple_iterator_names,
                    clean_callable_array_iterator_names=clean_callable_array_iterator_names,
                    clean_callable_dict_view_iterator_names=clean_callable_dict_view_iterator_names,
                )
            ):
                return True
            self._update_clean_callable_context_from_stmt(
                nested,
                clean_callable_names,
                clean_callable_list_names=clean_callable_list_names,
                clean_callable_dict_names=clean_callable_dict_names,
                clean_callable_set_names=clean_callable_set_names,
                clean_callable_tuple_names=clean_callable_tuple_names,
                clean_callable_list_iterator_names=clean_callable_list_iterator_names,
                clean_callable_set_iterator_names=clean_callable_set_iterator_names,
                clean_callable_tuple_iterator_names=clean_callable_tuple_iterator_names,
                clean_callable_dict_view_iterator_names=clean_callable_dict_view_iterator_names,
            )
        for _, _, except_body in stmt.except_clauses:
            catch_clean_callable_names = set(clean_context["clean_callable_names"])
            catch_clean_callable_list_names = set(clean_context["clean_callable_list_names"])
            catch_clean_callable_dict_names = set(clean_context["clean_callable_dict_names"])
            catch_clean_callable_set_names = set(clean_context["clean_callable_set_names"])
            catch_clean_callable_tuple_names = set(clean_context["clean_callable_tuple_names"])
            catch_clean_callable_list_iterator_names = set(clean_context["clean_callable_list_iterator_names"])
            catch_clean_callable_set_iterator_names = set(clean_context["clean_callable_set_iterator_names"])
            catch_clean_callable_tuple_iterator_names = set(clean_context["clean_callable_tuple_iterator_names"])
            catch_clean_callable_dict_view_iterator_names = set(clean_context["clean_callable_dict_view_iterator_names"])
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
                if isinstance(nested, HirVarDecl) and not self._var_decl_supports_zero_cost_fast_path(
                    nested,
                    current_func,
                    clean_callable_names=catch_clean_callable_names,
                    clean_callable_list_names=catch_clean_callable_list_names,
                    clean_callable_dict_names=catch_clean_callable_dict_names,
                    clean_callable_set_names=catch_clean_callable_set_names,
                    clean_callable_tuple_names=catch_clean_callable_tuple_names,
                    clean_callable_list_iterator_names=catch_clean_callable_list_iterator_names,
                    clean_callable_set_iterator_names=catch_clean_callable_set_iterator_names,
                    clean_callable_tuple_iterator_names=catch_clean_callable_tuple_iterator_names,
                    clean_callable_dict_view_iterator_names=catch_clean_callable_dict_view_iterator_names,
                    legacy_callable_boundary_names=clean_context["legacy_callable_boundary_names"],
                ):
                    return True
                if self._stmt_uses_dynamic_exception_abi_call(
                    nested,
                    clean_callable_names=catch_clean_callable_names,
                    clean_callable_list_names=catch_clean_callable_list_names,
                    clean_callable_dict_names=catch_clean_callable_dict_names,
                    clean_callable_set_names=catch_clean_callable_set_names,
                    clean_callable_tuple_names=catch_clean_callable_tuple_names,
                    clean_callable_list_iterator_names=catch_clean_callable_list_iterator_names,
                    clean_callable_set_iterator_names=catch_clean_callable_set_iterator_names,
                    clean_callable_tuple_iterator_names=catch_clean_callable_tuple_iterator_names,
                    clean_callable_dict_view_iterator_names=catch_clean_callable_dict_view_iterator_names,
                    legacy_callable_boundary_names=clean_context["legacy_callable_boundary_names"],
                    allow_clean_vref_dispatch=True,
                ):
                    return True
                if self._stmt_calls_explicit_exception_abi_function(
                    nested,
                    current_func,
                    clean_callable_names=catch_clean_callable_names,
                    clean_callable_list_names=catch_clean_callable_list_names,
                    clean_callable_dict_names=catch_clean_callable_dict_names,
                    clean_callable_set_names=catch_clean_callable_set_names,
                    clean_callable_tuple_names=catch_clean_callable_tuple_names,
                    clean_callable_list_iterator_names=catch_clean_callable_list_iterator_names,
                    clean_callable_set_iterator_names=catch_clean_callable_set_iterator_names,
                    clean_callable_tuple_iterator_names=catch_clean_callable_tuple_iterator_names,
                    clean_callable_dict_view_iterator_names=catch_clean_callable_dict_view_iterator_names,
                    legacy_callable_boundary_names=clean_context["legacy_callable_boundary_names"],
                ):
                    return True
                if self._stmt_contains_call_expr(nested) and not self._stmt_calls_only_zero_cost_no_unwind_functions(nested, visiting):
                    return True
                self._update_clean_callable_context_from_stmt(
                    nested,
                    catch_clean_callable_names,
                    clean_callable_list_names=catch_clean_callable_list_names,
                    clean_callable_dict_names=catch_clean_callable_dict_names,
                    clean_callable_set_names=catch_clean_callable_set_names,
                    clean_callable_tuple_names=catch_clean_callable_tuple_names,
                    clean_callable_list_iterator_names=catch_clean_callable_list_iterator_names,
                    clean_callable_set_iterator_names=catch_clean_callable_set_iterator_names,
                    clean_callable_tuple_iterator_names=catch_clean_callable_tuple_iterator_names,
                    clean_callable_dict_view_iterator_names=catch_clean_callable_dict_view_iterator_names,
                )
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
        *,
        clean_callable_names: set[str] | None = None,
        clean_callable_list_names: set[str] | None = None,
        clean_callable_dict_names: set[str] | None = None,
        clean_callable_set_names: set[str] | None = None,
        clean_callable_tuple_names: set[str] | None = None,
        clean_callable_array_names: set[str] | None = None,
        clean_callable_list_iterator_names: set[str] | None = None,
        clean_callable_set_iterator_names: set[str] | None = None,
        clean_callable_tuple_iterator_names: set[str] | None = None,
        clean_callable_array_iterator_names: set[str] | None = None,
        clean_callable_dict_view_iterator_names: set[str] | None = None,
        legacy_callable_boundary_names: set[str] | None = None,
    ):
        for stmt in body:
            yield stmt
            if isinstance(stmt, HirTry):
                if self._nested_try_can_be_lowered_in_zero_cost_try_body(
                    stmt,
                    current_func,
                    visiting,
                    clean_callable_names=clean_callable_names,
                    clean_callable_list_names=clean_callable_list_names,
                    clean_callable_dict_names=clean_callable_dict_names,
                    clean_callable_set_names=clean_callable_set_names,
                    clean_callable_tuple_names=clean_callable_tuple_names,
                    clean_callable_array_names=clean_callable_array_names,
                    clean_callable_list_iterator_names=clean_callable_list_iterator_names,
                    clean_callable_set_iterator_names=clean_callable_set_iterator_names,
                    clean_callable_tuple_iterator_names=clean_callable_tuple_iterator_names,
                    clean_callable_array_iterator_names=clean_callable_array_iterator_names,
                    clean_callable_dict_view_iterator_names=clean_callable_dict_view_iterator_names,
                    legacy_callable_boundary_names=legacy_callable_boundary_names,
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
                    clean_callable_names=clean_callable_names,
                    clean_callable_list_names=clean_callable_list_names,
                    clean_callable_dict_names=clean_callable_dict_names,
                    clean_callable_set_names=clean_callable_set_names,
                    clean_callable_tuple_names=clean_callable_tuple_names,
                    clean_callable_array_names=clean_callable_array_names,
                    clean_callable_list_iterator_names=clean_callable_list_iterator_names,
                    clean_callable_set_iterator_names=clean_callable_set_iterator_names,
                    clean_callable_tuple_iterator_names=clean_callable_tuple_iterator_names,
                    clean_callable_array_iterator_names=clean_callable_array_iterator_names,
                    clean_callable_dict_view_iterator_names=clean_callable_dict_view_iterator_names,
                    legacy_callable_boundary_names=legacy_callable_boundary_names,
                )
                for _, elif_body in stmt.elif_clauses:
                    yield from self._walk_try_body_statements_skipping_zero_cost_nested_try(
                        elif_body,
                        current_func,
                        visiting,
                        clean_callable_names=clean_callable_names,
                        clean_callable_list_names=clean_callable_list_names,
                        clean_callable_dict_names=clean_callable_dict_names,
                        clean_callable_set_names=clean_callable_set_names,
                        clean_callable_tuple_names=clean_callable_tuple_names,
                        clean_callable_array_names=clean_callable_array_names,
                        clean_callable_list_iterator_names=clean_callable_list_iterator_names,
                        clean_callable_set_iterator_names=clean_callable_set_iterator_names,
                        clean_callable_tuple_iterator_names=clean_callable_tuple_iterator_names,
                        clean_callable_array_iterator_names=clean_callable_array_iterator_names,
                        clean_callable_dict_view_iterator_names=clean_callable_dict_view_iterator_names,
                        legacy_callable_boundary_names=legacy_callable_boundary_names,
                    )
                if stmt.else_body:
                    yield from self._walk_try_body_statements_skipping_zero_cost_nested_try(
                        stmt.else_body,
                        current_func,
                        visiting,
                        clean_callable_names=clean_callable_names,
                        clean_callable_list_names=clean_callable_list_names,
                        clean_callable_dict_names=clean_callable_dict_names,
                        clean_callable_set_names=clean_callable_set_names,
                        clean_callable_tuple_names=clean_callable_tuple_names,
                        clean_callable_array_names=clean_callable_array_names,
                        clean_callable_list_iterator_names=clean_callable_list_iterator_names,
                        clean_callable_set_iterator_names=clean_callable_set_iterator_names,
                        clean_callable_tuple_iterator_names=clean_callable_tuple_iterator_names,
                        clean_callable_array_iterator_names=clean_callable_array_iterator_names,
                        clean_callable_dict_view_iterator_names=clean_callable_dict_view_iterator_names,
                        legacy_callable_boundary_names=legacy_callable_boundary_names,
                    )
            elif isinstance(stmt, HirMatch):
                for case in stmt.cases:
                    yield from self._walk_try_body_statements_skipping_zero_cost_nested_try(
                        case.body,
                        current_func,
                        visiting,
                        clean_callable_names=clean_callable_names,
                        clean_callable_list_names=clean_callable_list_names,
                        clean_callable_dict_names=clean_callable_dict_names,
                        clean_callable_set_names=clean_callable_set_names,
                        clean_callable_tuple_names=clean_callable_tuple_names,
                        clean_callable_array_names=clean_callable_array_names,
                        clean_callable_list_iterator_names=clean_callable_list_iterator_names,
                        clean_callable_set_iterator_names=clean_callable_set_iterator_names,
                        clean_callable_tuple_iterator_names=clean_callable_tuple_iterator_names,
                        clean_callable_array_iterator_names=clean_callable_array_iterator_names,
                        clean_callable_dict_view_iterator_names=clean_callable_dict_view_iterator_names,
                        legacy_callable_boundary_names=legacy_callable_boundary_names,
                    )

    def _nested_try_can_be_lowered_in_zero_cost_try_body(
        self,
        stmt: HirTry,
        current_func: HirFunction,
        visiting: set[int],
        *,
        clean_callable_names: set[str] | None = None,
        clean_callable_list_names: set[str] | None = None,
        clean_callable_dict_names: set[str] | None = None,
        clean_callable_set_names: set[str] | None = None,
        clean_callable_tuple_names: set[str] | None = None,
        clean_callable_array_names: set[str] | None = None,
        clean_callable_list_iterator_names: set[str] | None = None,
        clean_callable_set_iterator_names: set[str] | None = None,
        clean_callable_tuple_iterator_names: set[str] | None = None,
        clean_callable_array_iterator_names: set[str] | None = None,
        clean_callable_dict_view_iterator_names: set[str] | None = None,
        legacy_callable_boundary_names: set[str] | None = None,
    ) -> bool:
        if self._try_unwind_exception_names_in_zero_cost_context(
            stmt,
            current_func,
            visiting,
            clean_callable_names=clean_callable_names,
            clean_callable_list_names=clean_callable_list_names,
            clean_callable_dict_names=clean_callable_dict_names,
            clean_callable_set_names=clean_callable_set_names,
            clean_callable_tuple_names=clean_callable_tuple_names,
            clean_callable_array_names=clean_callable_array_names,
            clean_callable_list_iterator_names=clean_callable_list_iterator_names,
            clean_callable_set_iterator_names=clean_callable_set_iterator_names,
            clean_callable_tuple_iterator_names=clean_callable_tuple_iterator_names,
            clean_callable_array_iterator_names=clean_callable_array_iterator_names,
            clean_callable_dict_view_iterator_names=clean_callable_dict_view_iterator_names,
            legacy_callable_boundary_names=legacy_callable_boundary_names,
        ) is not None:
            return True
        clean_context = self._clean_callable_context_before_try(stmt, current_func)
        normalized_context = self._normalized_clean_callable_context(
            current_func,
            clean_callable_names=clean_context["clean_callable_names"]
            if clean_callable_names is None
            else clean_callable_names,
            clean_callable_list_names=clean_context["clean_callable_list_names"]
            if clean_callable_list_names is None
            else clean_callable_list_names,
            clean_callable_dict_names=clean_context["clean_callable_dict_names"]
            if clean_callable_dict_names is None
            else clean_callable_dict_names,
            clean_callable_set_names=clean_context["clean_callable_set_names"]
            if clean_callable_set_names is None
            else clean_callable_set_names,
            clean_callable_tuple_names=clean_context["clean_callable_tuple_names"]
            if clean_callable_tuple_names is None
            else clean_callable_tuple_names,
            clean_callable_array_names=clean_context["clean_callable_array_names"]
            if clean_callable_array_names is None
            else clean_callable_array_names,
            clean_callable_list_iterator_names=clean_context["clean_callable_list_iterator_names"]
            if clean_callable_list_iterator_names is None
            else clean_callable_list_iterator_names,
            clean_callable_set_iterator_names=clean_context["clean_callable_set_iterator_names"]
            if clean_callable_set_iterator_names is None
            else clean_callable_set_iterator_names,
            clean_callable_tuple_iterator_names=clean_context["clean_callable_tuple_iterator_names"]
            if clean_callable_tuple_iterator_names is None
            else clean_callable_tuple_iterator_names,
            clean_callable_array_iterator_names=clean_context["clean_callable_array_iterator_names"]
            if clean_callable_array_iterator_names is None
            else clean_callable_array_iterator_names,
            clean_callable_dict_view_iterator_names=clean_context["clean_callable_dict_view_iterator_names"]
            if clean_callable_dict_view_iterator_names is None
            else clean_callable_dict_view_iterator_names,
        )
        clean_callable_names = normalized_context["clean_callable_names"]
        clean_callable_list_names = normalized_context["clean_callable_list_names"]
        clean_callable_dict_names = normalized_context["clean_callable_dict_names"]
        clean_callable_set_names = normalized_context["clean_callable_set_names"]
        clean_callable_tuple_names = normalized_context["clean_callable_tuple_names"]
        clean_callable_array_names = normalized_context["clean_callable_array_names"]
        clean_callable_list_iterator_names = normalized_context["clean_callable_list_iterator_names"]
        clean_callable_set_iterator_names = normalized_context["clean_callable_set_iterator_names"]
        clean_callable_tuple_iterator_names = normalized_context["clean_callable_tuple_iterator_names"]
        clean_callable_array_iterator_names = normalized_context["clean_callable_array_iterator_names"]
        clean_callable_dict_view_iterator_names = normalized_context["clean_callable_dict_view_iterator_names"]
        return self._try_supports_zero_cost_fast_path(
            stmt,
            current_func=current_func,
            visiting=visiting,
            clean_callable_names=clean_callable_names,
            clean_callable_list_names=clean_callable_list_names,
            clean_callable_dict_names=clean_callable_dict_names,
            clean_callable_set_names=clean_callable_set_names,
            clean_callable_tuple_names=clean_callable_tuple_names,
            clean_callable_array_names=clean_callable_array_names,
            clean_callable_list_iterator_names=clean_callable_list_iterator_names,
            clean_callable_set_iterator_names=clean_callable_set_iterator_names,
            clean_callable_tuple_iterator_names=clean_callable_tuple_iterator_names,
            clean_callable_array_iterator_names=clean_callable_array_iterator_names,
            clean_callable_dict_view_iterator_names=clean_callable_dict_view_iterator_names,
            legacy_callable_boundary_names=legacy_callable_boundary_names,
        )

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
        clean_callable_set_names: set[str] | None = None,
        clean_callable_tuple_names: set[str] | None = None,
        clean_callable_array_names: set[str] | None = None,
        clean_callable_list_iterator_names: set[str] | None = None,
        clean_callable_set_iterator_names: set[str] | None = None,
        clean_callable_tuple_iterator_names: set[str] | None = None,
        clean_callable_array_iterator_names: set[str] | None = None,
        clean_callable_dict_view_iterator_names: set[str] | None = None,
    ) -> bool:
        saw_call = False
        for expr in self._stmt_expressions(stmt):
            for node in self._walk_expressions(expr):
                if not isinstance(node, HirCall):
                    continue
                saw_call = True
                thrown_names = self._call_unwind_exception_names_in_zero_cost_context(
                    node,
                    visiting,
                    current_func=current_func,
                    clean_callable_names=clean_callable_names,
                    clean_callable_list_names=clean_callable_list_names,
                    clean_callable_dict_names=clean_callable_dict_names,
                    clean_callable_set_names=clean_callable_set_names,
                    clean_callable_tuple_names=clean_callable_tuple_names,
                    clean_callable_array_names=clean_callable_array_names,
                    clean_callable_list_iterator_names=clean_callable_list_iterator_names,
                    clean_callable_set_iterator_names=clean_callable_set_iterator_names,
                    clean_callable_tuple_iterator_names=clean_callable_tuple_iterator_names,
                    clean_callable_array_iterator_names=clean_callable_array_iterator_names,
                    clean_callable_dict_view_iterator_names=clean_callable_dict_view_iterator_names,
                )
                if thrown_names is None:
                    if self._except_clauses_have_catch_all(except_clauses):
                        continue
                    return False
                if not all(
                    self._exception_type_name_matches_any_catch(exact_name, except_clauses)
                    for exact_name in thrown_names
                ):
                    return False
        return saw_call

    def _except_clauses_have_catch_all(self, except_clauses) -> bool:
        return any(caught_name == "BaseException" for caught_name, _, _ in except_clauses)

    def _function_unwind_exception_names_in_zero_cost_context(
        self,
        func: HirFunction,
        visiting: set[int],
    ) -> set[str] | None:
        if id(func) in visiting:
            return None
        if self._function_is_unsupported_exception_abi_boundary(func):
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
        clean_callable_set_names: set[str] | None = None,
        clean_callable_tuple_names: set[str] | None = None,
        clean_callable_array_names: set[str] | None = None,
        clean_callable_list_iterator_names: set[str] | None = None,
        clean_callable_set_iterator_names: set[str] | None = None,
        clean_callable_tuple_iterator_names: set[str] | None = None,
        clean_callable_array_iterator_names: set[str] | None = None,
        clean_callable_dict_view_iterator_names: set[str] | None = None,
        legacy_callable_boundary_names: set[str] | None = None,
        bare_raise_exception_names: set[str] | None = None,
        record_view_reraise_names: set[str] | None = None,
        record_view_container_names: set[str] | None = None,
    ) -> set[str] | None:
        names: set[str] = set()
        clean_context = self._normalized_clean_callable_context(
            current_func,
            clean_callable_names=clean_callable_names,
            clean_callable_list_names=clean_callable_list_names,
            clean_callable_dict_names=clean_callable_dict_names,
            clean_callable_set_names=clean_callable_set_names,
            clean_callable_tuple_names=clean_callable_tuple_names,
            clean_callable_array_names=clean_callable_array_names,
            clean_callable_list_iterator_names=clean_callable_list_iterator_names,
            clean_callable_set_iterator_names=clean_callable_set_iterator_names,
            clean_callable_tuple_iterator_names=clean_callable_tuple_iterator_names,
            clean_callable_array_iterator_names=clean_callable_array_iterator_names,
            clean_callable_dict_view_iterator_names=clean_callable_dict_view_iterator_names,
        )
        clean_callable_names = clean_context["clean_callable_names"]
        clean_callable_list_names = clean_context["clean_callable_list_names"]
        clean_callable_dict_names = clean_context["clean_callable_dict_names"]
        clean_callable_set_names = clean_context["clean_callable_set_names"]
        clean_callable_tuple_names = clean_context["clean_callable_tuple_names"]
        clean_callable_array_names = clean_context["clean_callable_array_names"]
        clean_callable_list_iterator_names = clean_context["clean_callable_list_iterator_names"]
        clean_callable_set_iterator_names = clean_context["clean_callable_set_iterator_names"]
        clean_callable_tuple_iterator_names = clean_context["clean_callable_tuple_iterator_names"]
        clean_callable_array_iterator_names = clean_context["clean_callable_array_iterator_names"]
        clean_callable_dict_view_iterator_names = clean_context["clean_callable_dict_view_iterator_names"]
        legacy_callable_boundary_names = set(set() if legacy_callable_boundary_names is None else legacy_callable_boundary_names)
        record_view_reraise_names = set() if record_view_reraise_names is None else set(record_view_reraise_names)
        record_view_container_names = set() if record_view_container_names is None else set(record_view_container_names)
        for stmt in body:
            for container_name in tuple(record_view_container_names):
                if self._stmt_redefines_name(stmt, container_name):
                    record_view_container_names.discard(container_name)
            if isinstance(stmt, HirFor):
                clean_callable_names.update(
                    self._clean_callable_targets_from_list_loop(
                        stmt,
                        clean_callable_list_names,
                        clean_callable_tuple_names,
                        clean_callable_dict_names,
                    )
                )
                clean_callable_list_names.update(
                    self._clean_callable_list_targets_from_list_loop(
                        stmt,
                        clean_callable_list_names,
                        clean_callable_tuple_names,
                        clean_callable_dict_names,
                    )
                )
                clean_callable_dict_names.update(
                    self._clean_callable_dict_targets_from_list_loop(
                        stmt,
                        clean_callable_list_names,
                        clean_callable_tuple_names,
                        clean_callable_dict_names,
                    )
                )
                clean_callable_names.update(
                    self._clean_callable_targets_from_dict_view_loop(stmt, clean_callable_dict_names)
                )
                clean_callable_list_names.update(
                    self._clean_callable_list_targets_from_dict_view_loop(stmt, clean_callable_dict_names)
                )
                clean_callable_dict_names.update(
                    self._clean_callable_dict_targets_from_dict_view_loop(stmt, clean_callable_dict_names)
                )
                clean_callable_tuple_names.update(
                    self._clean_callable_tuple_targets_from_dict_items_loop(stmt, clean_callable_dict_names)
                )
                clean_callable_names.update(
                    self._clean_callable_targets_from_tuple_loop(stmt, clean_callable_tuple_names)
                )
                clean_callable_names.update(
                    self._clean_callable_targets_from_list_iterator_loop(stmt, clean_callable_list_iterator_names)
                )
                clean_callable_names.update(
                    self._clean_callable_targets_from_set_iterator_loop(stmt, clean_callable_set_iterator_names)
                )
                clean_callable_list_names.update(
                    self._clean_callable_list_targets_from_list_iterator_loop(
                        stmt,
                        clean_callable_list_iterator_names,
                    )
                )
                clean_callable_dict_names.update(
                    self._clean_callable_dict_targets_from_list_iterator_loop(
                        stmt,
                        clean_callable_list_iterator_names,
                    )
                )
                clean_callable_names.update(
                    self._clean_callable_targets_from_tuple_iterator_loop(
                        stmt,
                        clean_callable_tuple_names,
                        clean_callable_tuple_iterator_names,
                    )
                )
                clean_callable_names.update(
                    self._clean_callable_targets_from_dict_view_iterator_loop(
                        stmt,
                        clean_callable_dict_names,
                        clean_callable_dict_view_iterator_names,
                    )
                )
                clean_callable_list_names.update(
                    self._clean_callable_list_targets_from_dict_view_iterator_loop(
                        stmt,
                        clean_callable_dict_names,
                        clean_callable_dict_view_iterator_names,
                    )
                )
                clean_callable_dict_names.update(
                    self._clean_callable_dict_targets_from_dict_view_iterator_loop(
                        stmt,
                        clean_callable_dict_names,
                        clean_callable_dict_view_iterator_names,
                    )
                )
                clean_callable_tuple_names.update(
                    self._clean_callable_tuple_targets_from_dict_items_iterator_loop(
                        stmt,
                        clean_callable_dict_names,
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
                clean_callable_set_names=clean_callable_set_names,
                clean_callable_tuple_names=clean_callable_tuple_names,
                clean_callable_list_iterator_names=clean_callable_list_iterator_names,
                clean_callable_set_iterator_names=clean_callable_set_iterator_names,
                clean_callable_tuple_iterator_names=clean_callable_tuple_iterator_names,
                clean_callable_dict_view_iterator_names=clean_callable_dict_view_iterator_names,
                legacy_callable_boundary_names=legacy_callable_boundary_names,
                bare_raise_exception_names=bare_raise_exception_names,
                record_view_reraise_names=record_view_reraise_names,
                record_view_container_names=record_view_container_names,
            )
            if stmt_names is None:
                return None
            names.update(stmt_names)
            alias_name, source_name = self._except_binding_alias_pair(stmt)
            if alias_name is not None and source_name in record_view_reraise_names:
                record_view_reraise_names.add(alias_name)
            if (
                isinstance(stmt, HirVarDecl)
                and not stmt.is_global
                and not stmt.is_nonlocal
                and stmt.initializer is not None
                and self._expr_is_exception_record_container_aggregate_literal(
                    stmt.initializer,
                    record_view_reraise_names,
                )
            ):
                record_view_container_names.add(stmt.name)
            self._update_clean_callable_context_from_stmt(
                stmt,
                clean_callable_names,
                clean_callable_list_names=clean_callable_list_names,
                clean_callable_dict_names=clean_callable_dict_names,
                clean_callable_set_names=clean_callable_set_names,
                clean_callable_tuple_names=clean_callable_tuple_names,
                clean_callable_list_iterator_names=clean_callable_list_iterator_names,
                clean_callable_set_iterator_names=clean_callable_set_iterator_names,
                clean_callable_tuple_iterator_names=clean_callable_tuple_iterator_names,
                clean_callable_dict_view_iterator_names=clean_callable_dict_view_iterator_names,
            )
            self._update_legacy_callable_boundary_context_from_stmt(stmt, legacy_callable_boundary_names)
            if not self._function_support_stmt_can_fallthrough(stmt):
                return names
        return names

    def _update_legacy_callable_boundary_context_from_stmt(
        self,
        stmt,
        legacy_callable_boundary_names: set[str],
    ) -> None:
        if isinstance(stmt, HirVarDecl):
            decl_type = stmt.type_annotation or getattr(stmt, "resolved_type", None)
            if not isinstance(self._canonical_type(decl_type), HirFuncType):
                return
            force_legacy_callable_storage = self._callable_decl_has_later_legacy_redefinition(stmt)
            initializer_is_clean_callable = (
                self._expr_is_clean_callable_value_or_storage_element(
                    stmt.initializer,
                    clean_callable_names=set(),
                    clean_callable_list_names=set(),
                    clean_callable_dict_names=set(),
                    clean_callable_tuple_names=set(),
                )
                or self._callable_target_can_use_clean_abi(getattr(stmt, "_function_alias", None))
            )
            if (
                self._expr_is_legacy_callable_boundary_source(stmt.initializer)
                or (force_legacy_callable_storage and initializer_is_clean_callable)
            ):
                legacy_callable_boundary_names.add(stmt.name)
            else:
                legacy_callable_boundary_names.discard(stmt.name)
            return
        if isinstance(stmt, HirAssign):
            target_name = stmt.target.name if isinstance(stmt.target, HirNameRef) else None
            if not target_name:
                return
            target_type = self._canonical_type(getattr(stmt.target, "resolved_type", None))
            if not isinstance(target_type, HirFuncType):
                return
            if self._expr_is_legacy_callable_boundary_source(stmt.value):
                legacy_callable_boundary_names.add(target_name)
            else:
                legacy_callable_boundary_names.discard(target_name)

    def _zero_cost_try_body_thrown_names(
        self,
        stmt: HirTry,
        current_func: HirFunction | None,
        visiting: set[int] | None = None,
        clean_callable_names: set[str] | None = None,
        clean_callable_list_names: set[str] | None = None,
        clean_callable_dict_names: set[str] | None = None,
        clean_callable_set_names: set[str] | None = None,
        clean_callable_tuple_names: set[str] | None = None,
        clean_callable_array_names: set[str] | None = None,
        clean_callable_list_iterator_names: set[str] | None = None,
        clean_callable_set_iterator_names: set[str] | None = None,
        clean_callable_tuple_iterator_names: set[str] | None = None,
        clean_callable_array_iterator_names: set[str] | None = None,
        clean_callable_dict_view_iterator_names: set[str] | None = None,
        legacy_callable_boundary_names: set[str] | None = None,
        bare_raise_exception_names: set[str] | None = None,
        record_view_reraise_names: set[str] | None = None,
        record_view_container_names: set[str] | None = None,
    ) -> set[str] | None:
        return self._body_unwind_exception_names_in_zero_cost_context(
            stmt.body,
            current_func,
            visiting or set(),
            clean_callable_names=clean_callable_names,
            clean_callable_list_names=clean_callable_list_names,
            clean_callable_dict_names=clean_callable_dict_names,
            clean_callable_set_names=clean_callable_set_names,
            clean_callable_tuple_names=clean_callable_tuple_names,
            clean_callable_array_names=clean_callable_array_names,
            clean_callable_list_iterator_names=clean_callable_list_iterator_names,
            clean_callable_set_iterator_names=clean_callable_set_iterator_names,
            clean_callable_tuple_iterator_names=clean_callable_tuple_iterator_names,
            clean_callable_array_iterator_names=clean_callable_array_iterator_names,
            clean_callable_dict_view_iterator_names=clean_callable_dict_view_iterator_names,
            legacy_callable_boundary_names=legacy_callable_boundary_names,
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
        clean_callable_set_names: set[str] | None = None,
        clean_callable_tuple_names: set[str] | None = None,
        clean_callable_array_names: set[str] | None = None,
        clean_callable_list_iterator_names: set[str] | None = None,
        clean_callable_set_iterator_names: set[str] | None = None,
        clean_callable_tuple_iterator_names: set[str] | None = None,
        clean_callable_array_iterator_names: set[str] | None = None,
        clean_callable_dict_view_iterator_names: set[str] | None = None,
        legacy_callable_boundary_names: set[str] | None = None,
        bare_raise_exception_names: set[str] | None = None,
        record_view_reraise_names: set[str] | None = None,
        record_view_container_names: set[str] | None = None,
    ) -> set[str] | None:
        clean_context = self._normalized_clean_callable_context(
            current_func,
            clean_callable_names=clean_callable_names,
            clean_callable_list_names=clean_callable_list_names,
            clean_callable_dict_names=clean_callable_dict_names,
            clean_callable_set_names=clean_callable_set_names,
            clean_callable_tuple_names=clean_callable_tuple_names,
            clean_callable_array_names=clean_callable_array_names,
            clean_callable_list_iterator_names=clean_callable_list_iterator_names,
            clean_callable_set_iterator_names=clean_callable_set_iterator_names,
            clean_callable_tuple_iterator_names=clean_callable_tuple_iterator_names,
            clean_callable_array_iterator_names=clean_callable_array_iterator_names,
            clean_callable_dict_view_iterator_names=clean_callable_dict_view_iterator_names,
        )
        clean_callable_names = clean_context["clean_callable_names"]
        clean_callable_list_names = clean_context["clean_callable_list_names"]
        clean_callable_dict_names = clean_context["clean_callable_dict_names"]
        clean_callable_set_names = clean_context["clean_callable_set_names"]
        clean_callable_tuple_names = clean_context["clean_callable_tuple_names"]
        clean_callable_array_names = clean_context["clean_callable_array_names"]
        clean_callable_list_iterator_names = clean_context["clean_callable_list_iterator_names"]
        clean_callable_set_iterator_names = clean_context["clean_callable_set_iterator_names"]
        clean_callable_tuple_iterator_names = clean_context["clean_callable_tuple_iterator_names"]
        clean_callable_array_iterator_names = clean_context["clean_callable_array_iterator_names"]
        clean_callable_dict_view_iterator_names = clean_context["clean_callable_dict_view_iterator_names"]
        legacy_callable_boundary_names = legacy_callable_boundary_names or set()
        record_view_reraise_names = set() if record_view_reraise_names is None else record_view_reraise_names
        record_view_container_names = set() if record_view_container_names is None else record_view_container_names
        if isinstance(stmt, HirRaise):
            if stmt.expr is None:
                return None if bare_raise_exception_names is None else set(bare_raise_exception_names)
            if (
                bare_raise_exception_names is not None
                and self._stmt_is_exception_record_view_reraise(
                    stmt,
                    record_view_reraise_names,
                    record_view_container_names,
                )
            ):
                return set(bare_raise_exception_names)
            if self._is_user_exception_object_raise(stmt):
                class_name = getattr(stmt, "_raise_object_class_name", None)
                expr_names = self._raise_expr_unwind_exception_names(
                    stmt,
                    visiting,
                    current_func=current_func,
                    clean_callable_names=clean_callable_names,
                    clean_callable_list_names=clean_callable_list_names,
                    clean_callable_dict_names=clean_callable_dict_names,
                    clean_callable_set_names=clean_callable_set_names,
                    clean_callable_tuple_names=clean_callable_tuple_names,
                    clean_callable_array_names=clean_callable_array_names,
                    clean_callable_list_iterator_names=clean_callable_list_iterator_names,
                    clean_callable_set_iterator_names=clean_callable_set_iterator_names,
                    clean_callable_tuple_iterator_names=clean_callable_tuple_iterator_names,
                    clean_callable_array_iterator_names=clean_callable_array_iterator_names,
                    clean_callable_dict_view_iterator_names=clean_callable_dict_view_iterator_names,
                    legacy_callable_boundary_names=legacy_callable_boundary_names,
                )
                if class_name is None or expr_names is None:
                    return None
                return {class_name} | expr_names
            if not self._raise_supports_zero_cost_fast_path(
                stmt,
                visiting=visiting,
                current_func=current_func,
                clean_callable_names=clean_callable_names,
                clean_callable_list_names=clean_callable_list_names,
                clean_callable_dict_names=clean_callable_dict_names,
                clean_callable_set_names=clean_callable_set_names,
                clean_callable_tuple_names=clean_callable_tuple_names,
                clean_callable_list_iterator_names=clean_callable_list_iterator_names,
                clean_callable_set_iterator_names=clean_callable_set_iterator_names,
                clean_callable_tuple_iterator_names=clean_callable_tuple_iterator_names,
                clean_callable_dict_view_iterator_names=clean_callable_dict_view_iterator_names,
                legacy_callable_boundary_names=legacy_callable_boundary_names,
            ):
                return None
            exact_name = self._zero_cost_raise_exact_exception_name(stmt)
            if exact_name is None:
                return None
            expr_names = self._raise_expr_unwind_exception_names(
                stmt,
                visiting,
                current_func=current_func,
                clean_callable_names=clean_callable_names,
                clean_callable_list_names=clean_callable_list_names,
                clean_callable_dict_names=clean_callable_dict_names,
                clean_callable_set_names=clean_callable_set_names,
                clean_callable_tuple_names=clean_callable_tuple_names,
                clean_callable_list_iterator_names=clean_callable_list_iterator_names,
                clean_callable_set_iterator_names=clean_callable_set_iterator_names,
                clean_callable_tuple_iterator_names=clean_callable_tuple_iterator_names,
                clean_callable_dict_view_iterator_names=clean_callable_dict_view_iterator_names,
            )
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
            clean_callable_set_names=clean_callable_set_names,
            clean_callable_tuple_names=clean_callable_tuple_names,
            clean_callable_list_iterator_names=clean_callable_list_iterator_names,
            clean_callable_set_iterator_names=clean_callable_set_iterator_names,
            clean_callable_tuple_iterator_names=clean_callable_tuple_iterator_names,
            clean_callable_dict_view_iterator_names=clean_callable_dict_view_iterator_names,
            legacy_callable_boundary_names=legacy_callable_boundary_names,
            allow_clean_vref_dispatch=True,
        ):
            return None
        if self._stmt_calls_explicit_exception_abi_function(
            stmt,
            current_func,
            clean_callable_names=clean_callable_names,
            clean_callable_list_names=clean_callable_list_names,
            clean_callable_dict_names=clean_callable_dict_names,
            clean_callable_set_names=clean_callable_set_names,
            clean_callable_tuple_names=clean_callable_tuple_names,
            clean_callable_array_names=clean_callable_array_names,
            clean_callable_list_iterator_names=clean_callable_list_iterator_names,
            clean_callable_set_iterator_names=clean_callable_set_iterator_names,
            clean_callable_tuple_iterator_names=clean_callable_tuple_iterator_names,
            clean_callable_array_iterator_names=clean_callable_array_iterator_names,
            clean_callable_dict_view_iterator_names=clean_callable_dict_view_iterator_names,
            legacy_callable_boundary_names=legacy_callable_boundary_names,
        ):
            return None
        expr_names = self._stmt_call_unwind_exception_names(
            stmt,
            visiting,
            current_func=current_func,
            clean_callable_names=clean_callable_names,
            clean_callable_list_names=clean_callable_list_names,
            clean_callable_dict_names=clean_callable_dict_names,
            clean_callable_set_names=clean_callable_set_names,
            clean_callable_tuple_names=clean_callable_tuple_names,
            clean_callable_list_iterator_names=clean_callable_list_iterator_names,
            clean_callable_tuple_iterator_names=clean_callable_tuple_iterator_names,
            clean_callable_dict_view_iterator_names=clean_callable_dict_view_iterator_names,
            legacy_callable_boundary_names=legacy_callable_boundary_names,
        )
        if expr_names is None:
            return None
        names = set(expr_names)
        if isinstance(stmt, HirIf):
            incoming_clean_callable_names = set(clean_callable_names)
            incoming_clean_callable_list_names = set(clean_callable_list_names)
            incoming_clean_callable_dict_names = set(clean_callable_dict_names)
            incoming_clean_callable_set_names = set(clean_callable_set_names)
            incoming_clean_callable_tuple_names = set(clean_callable_tuple_names)
            incoming_clean_callable_set_iterator_names = set(clean_callable_set_iterator_names)
            branch_clean_callable_names: list[set[str]] = []
            branch_clean_callable_list_names: list[set[str]] = []
            branch_clean_callable_dict_names: list[set[str]] = []
            branch_clean_callable_set_names: list[set[str]] = []
            branch_clean_callable_tuple_names: list[set[str]] = []
            branch_clean_callable_set_iterator_names: list[set[str]] = []
            then_clean_callable_names = set(incoming_clean_callable_names)
            then_clean_callable_list_names = set(incoming_clean_callable_list_names)
            then_clean_callable_dict_names = set(incoming_clean_callable_dict_names)
            then_clean_callable_set_names = set(incoming_clean_callable_set_names)
            then_clean_callable_tuple_names = set(incoming_clean_callable_tuple_names)
            then_clean_callable_set_iterator_names = set(incoming_clean_callable_set_iterator_names)
            branch_names = self._body_unwind_exception_names_in_zero_cost_context(
                stmt.then_body,
                current_func,
                visiting,
                clean_callable_names=then_clean_callable_names,
                clean_callable_list_names=then_clean_callable_list_names,
                clean_callable_dict_names=then_clean_callable_dict_names,
                clean_callable_set_names=then_clean_callable_set_names,
                clean_callable_tuple_names=then_clean_callable_tuple_names,
                clean_callable_list_iterator_names=set(clean_callable_list_iterator_names),
                clean_callable_set_iterator_names=then_clean_callable_set_iterator_names,
                clean_callable_tuple_iterator_names=set(clean_callable_tuple_iterator_names),
                clean_callable_dict_view_iterator_names=set(clean_callable_dict_view_iterator_names),
                bare_raise_exception_names=bare_raise_exception_names,
            )
            if branch_names is None:
                return None
            names.update(branch_names)
            branch_clean_callable_names.append(then_clean_callable_names)
            branch_clean_callable_list_names.append(then_clean_callable_list_names)
            branch_clean_callable_dict_names.append(then_clean_callable_dict_names)
            branch_clean_callable_set_names.append(then_clean_callable_set_names)
            branch_clean_callable_tuple_names.append(then_clean_callable_tuple_names)
            branch_clean_callable_set_iterator_names.append(then_clean_callable_set_iterator_names)
            for _, elif_body in stmt.elif_clauses:
                elif_clean_callable_names = set(incoming_clean_callable_names)
                elif_clean_callable_list_names = set(incoming_clean_callable_list_names)
                elif_clean_callable_dict_names = set(incoming_clean_callable_dict_names)
                elif_clean_callable_set_names = set(incoming_clean_callable_set_names)
                elif_clean_callable_tuple_names = set(incoming_clean_callable_tuple_names)
                elif_clean_callable_set_iterator_names = set(incoming_clean_callable_set_iterator_names)
                branch_names = self._body_unwind_exception_names_in_zero_cost_context(
                    elif_body,
                    current_func,
                    visiting,
                    clean_callable_names=elif_clean_callable_names,
                    clean_callable_list_names=elif_clean_callable_list_names,
                    clean_callable_dict_names=elif_clean_callable_dict_names,
                    clean_callable_set_names=elif_clean_callable_set_names,
                    clean_callable_tuple_names=elif_clean_callable_tuple_names,
                    clean_callable_list_iterator_names=set(clean_callable_list_iterator_names),
                    clean_callable_set_iterator_names=elif_clean_callable_set_iterator_names,
                    clean_callable_tuple_iterator_names=set(clean_callable_tuple_iterator_names),
                    clean_callable_dict_view_iterator_names=set(clean_callable_dict_view_iterator_names),
                    bare_raise_exception_names=bare_raise_exception_names,
                )
                if branch_names is None:
                    return None
                names.update(branch_names)
                branch_clean_callable_names.append(elif_clean_callable_names)
                branch_clean_callable_list_names.append(elif_clean_callable_list_names)
                branch_clean_callable_dict_names.append(elif_clean_callable_dict_names)
                branch_clean_callable_set_names.append(elif_clean_callable_set_names)
                branch_clean_callable_tuple_names.append(elif_clean_callable_tuple_names)
                branch_clean_callable_set_iterator_names.append(elif_clean_callable_set_iterator_names)
            if stmt.else_body:
                else_clean_callable_names = set(incoming_clean_callable_names)
                else_clean_callable_list_names = set(incoming_clean_callable_list_names)
                else_clean_callable_dict_names = set(incoming_clean_callable_dict_names)
                else_clean_callable_set_names = set(incoming_clean_callable_set_names)
                else_clean_callable_tuple_names = set(incoming_clean_callable_tuple_names)
                else_clean_callable_set_iterator_names = set(incoming_clean_callable_set_iterator_names)
                branch_names = self._body_unwind_exception_names_in_zero_cost_context(
                    stmt.else_body,
                    current_func,
                    visiting,
                    clean_callable_names=else_clean_callable_names,
                    clean_callable_list_names=else_clean_callable_list_names,
                    clean_callable_dict_names=else_clean_callable_dict_names,
                    clean_callable_set_names=else_clean_callable_set_names,
                    clean_callable_tuple_names=else_clean_callable_tuple_names,
                    clean_callable_list_iterator_names=set(clean_callable_list_iterator_names),
                    clean_callable_set_iterator_names=else_clean_callable_set_iterator_names,
                    clean_callable_tuple_iterator_names=set(clean_callable_tuple_iterator_names),
                    clean_callable_dict_view_iterator_names=set(clean_callable_dict_view_iterator_names),
                    bare_raise_exception_names=bare_raise_exception_names,
                )
                if branch_names is None:
                    return None
                names.update(branch_names)
                branch_clean_callable_names.append(else_clean_callable_names)
                branch_clean_callable_list_names.append(else_clean_callable_list_names)
                branch_clean_callable_dict_names.append(else_clean_callable_dict_names)
                branch_clean_callable_set_names.append(else_clean_callable_set_names)
                branch_clean_callable_tuple_names.append(else_clean_callable_tuple_names)
                branch_clean_callable_set_iterator_names.append(else_clean_callable_set_iterator_names)
            else:
                branch_clean_callable_names.append(set(incoming_clean_callable_names))
                branch_clean_callable_list_names.append(set(incoming_clean_callable_list_names))
                branch_clean_callable_dict_names.append(set(incoming_clean_callable_dict_names))
                branch_clean_callable_set_names.append(set(incoming_clean_callable_set_names))
                branch_clean_callable_tuple_names.append(set(incoming_clean_callable_tuple_names))
                branch_clean_callable_set_iterator_names.append(set(incoming_clean_callable_set_iterator_names))
            if branch_clean_callable_names:
                clean_callable_names.clear()
                clean_callable_names.update(set.intersection(*branch_clean_callable_names))
                clean_callable_list_names.clear()
                clean_callable_list_names.update(set.intersection(*branch_clean_callable_list_names))
                clean_callable_dict_names.clear()
                clean_callable_dict_names.update(set.intersection(*branch_clean_callable_dict_names))
                clean_callable_set_names.clear()
                clean_callable_set_names.update(set.intersection(*branch_clean_callable_set_names))
                clean_callable_tuple_names.clear()
                clean_callable_tuple_names.update(set.intersection(*branch_clean_callable_tuple_names))
                clean_callable_set_iterator_names.clear()
                clean_callable_set_iterator_names.update(
                    set.intersection(*branch_clean_callable_set_iterator_names)
                )
        elif isinstance(stmt, HirMatch):
            for case in stmt.cases:
                case_context = {
                    "callable": set(clean_callable_names),
                    "callable_list": set(clean_callable_list_names),
                    "callable_dict": set(clean_callable_dict_names),
                    "callable_set": set(clean_callable_set_names),
                    "callable_tuple": set(clean_callable_tuple_names),
                    "callable_array": set(clean_callable_array_names),
                    "callable_list_iterator": set(clean_callable_list_iterator_names),
                    "callable_set_iterator": set(clean_callable_set_iterator_names),
                    "callable_tuple_iterator": set(clean_callable_tuple_iterator_names),
                    "callable_array_iterator": set(clean_callable_array_iterator_names),
                    "callable_dict_view_iterator": set(clean_callable_dict_view_iterator_names),
                    "legacy_callable_boundary": set(legacy_callable_boundary_names),
                    "vref_list_iterator": set(),
                    "vref_dict_view_iterator": set(),
                }
                self._update_zero_cost_support_context_from_match_case(case, case_context)
                branch_names = self._body_unwind_exception_names_in_zero_cost_context(
                    case.body,
                    current_func,
                    visiting,
                    clean_callable_names=case_context["callable"],
                    clean_callable_list_names=case_context["callable_list"],
                    clean_callable_dict_names=case_context["callable_dict"],
                    clean_callable_set_names=case_context["callable_set"],
                    clean_callable_tuple_names=case_context["callable_tuple"],
                    clean_callable_array_names=case_context["callable_array"],
                    clean_callable_list_iterator_names=case_context["callable_list_iterator"],
                    clean_callable_set_iterator_names=case_context["callable_set_iterator"],
                    clean_callable_tuple_iterator_names=case_context["callable_tuple_iterator"],
                    clean_callable_array_iterator_names=case_context["callable_array_iterator"],
                    clean_callable_dict_view_iterator_names=case_context["callable_dict_view_iterator"],
                    legacy_callable_boundary_names=case_context["legacy_callable_boundary"],
                    bare_raise_exception_names=bare_raise_exception_names,
                )
                if branch_names is None:
                    return None
                names.update(branch_names)
        elif isinstance(stmt, HirWhile):
            body_names = self._body_unwind_exception_names_in_zero_cost_context(
                stmt.body,
                current_func,
                visiting,
                clean_callable_names=set(clean_callable_names),
                clean_callable_list_names=set(clean_callable_list_names),
                clean_callable_dict_names=set(clean_callable_dict_names),
                clean_callable_set_names=set(clean_callable_set_names),
                clean_callable_tuple_names=set(clean_callable_tuple_names),
                clean_callable_array_names=set(clean_callable_array_names),
                clean_callable_list_iterator_names=set(clean_callable_list_iterator_names),
                clean_callable_set_iterator_names=set(clean_callable_set_iterator_names),
                clean_callable_tuple_iterator_names=set(clean_callable_tuple_iterator_names),
                clean_callable_array_iterator_names=set(clean_callable_array_iterator_names),
                clean_callable_dict_view_iterator_names=set(clean_callable_dict_view_iterator_names),
                bare_raise_exception_names=bare_raise_exception_names,
            )
            if body_names is None:
                return None
            names.update(body_names)
        elif isinstance(stmt, HirFor):
            body_context = {
                "callable": set(clean_callable_names),
                "callable_list": set(clean_callable_list_names),
                "callable_dict": set(clean_callable_dict_names),
                "callable_set": set(clean_callable_set_names),
                "callable_tuple": set(clean_callable_tuple_names),
                "callable_array": set(clean_callable_array_names),
                "callable_list_iterator": set(clean_callable_list_iterator_names),
                "callable_set_iterator": set(clean_callable_set_iterator_names),
                "callable_tuple_iterator": set(clean_callable_tuple_iterator_names),
                "callable_array_iterator": set(clean_callable_array_iterator_names),
                "callable_dict_view_iterator": set(clean_callable_dict_view_iterator_names),
                "legacy_callable_boundary": set(legacy_callable_boundary_names),
                "vref_list_iterator": set(),
                "vref_dict_view_iterator": set(),
            }
            self._update_zero_cost_support_context_from_for_targets(stmt, body_context)
            body_names = self._body_unwind_exception_names_in_zero_cost_context(
                stmt.body,
                current_func,
                visiting,
                clean_callable_names=body_context["callable"],
                clean_callable_list_names=body_context["callable_list"],
                clean_callable_dict_names=body_context["callable_dict"],
                clean_callable_set_names=body_context["callable_set"],
                clean_callable_tuple_names=body_context["callable_tuple"],
                clean_callable_array_names=body_context["callable_array"],
                clean_callable_list_iterator_names=body_context["callable_list_iterator"],
                clean_callable_set_iterator_names=body_context["callable_set_iterator"],
                clean_callable_tuple_iterator_names=body_context["callable_tuple_iterator"],
                clean_callable_array_iterator_names=body_context["callable_array_iterator"],
                clean_callable_dict_view_iterator_names=body_context["callable_dict_view_iterator"],
                legacy_callable_boundary_names=body_context["legacy_callable_boundary"],
                bare_raise_exception_names=bare_raise_exception_names,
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
        *,
        clean_callable_names: set[str] | None = None,
        clean_callable_list_names: set[str] | None = None,
        clean_callable_dict_names: set[str] | None = None,
        clean_callable_set_names: set[str] | None = None,
        clean_callable_tuple_names: set[str] | None = None,
        clean_callable_array_names: set[str] | None = None,
        clean_callable_list_iterator_names: set[str] | None = None,
        clean_callable_set_iterator_names: set[str] | None = None,
        clean_callable_tuple_iterator_names: set[str] | None = None,
        clean_callable_array_iterator_names: set[str] | None = None,
        clean_callable_dict_view_iterator_names: set[str] | None = None,
        legacy_callable_boundary_names: set[str] | None = None,
    ) -> set[str] | None:
        base_context = self._clean_callable_context_before_try(stmt, current_func)
        clean_context = {
            "clean_callable_names": (
                set(base_context["clean_callable_names"])
                if clean_callable_names is None
                else set(clean_callable_names)
            ),
            "clean_callable_list_names": (
                set(base_context["clean_callable_list_names"])
                if clean_callable_list_names is None
                else set(clean_callable_list_names)
            ),
            "clean_callable_dict_names": (
                set(base_context["clean_callable_dict_names"])
                if clean_callable_dict_names is None
                else set(clean_callable_dict_names)
            ),
            "clean_callable_set_names": (
                set(base_context["clean_callable_set_names"])
                if clean_callable_set_names is None
                else set(clean_callable_set_names)
            ),
            "clean_callable_tuple_names": (
                set(base_context["clean_callable_tuple_names"])
                if clean_callable_tuple_names is None
                else set(clean_callable_tuple_names)
            ),
            "clean_callable_list_iterator_names": (
                set(base_context["clean_callable_list_iterator_names"])
                if clean_callable_list_iterator_names is None
                else set(clean_callable_list_iterator_names)
            ),
            "clean_callable_tuple_iterator_names": (
                set(base_context["clean_callable_tuple_iterator_names"])
                if clean_callable_tuple_iterator_names is None
                else set(clean_callable_tuple_iterator_names)
            ),
            "clean_callable_dict_view_iterator_names": (
                set(base_context["clean_callable_dict_view_iterator_names"])
                if clean_callable_dict_view_iterator_names is None
                else set(clean_callable_dict_view_iterator_names)
            ),
        }
        legacy_callable_boundary_names = set(
            set() if legacy_callable_boundary_names is None else legacy_callable_boundary_names
        )
        if getattr(stmt, "finally_body", None):
            return self._try_finally_unwind_exception_names_in_zero_cost_context(
                stmt,
                current_func,
                visiting,
                **clean_context,
                legacy_callable_boundary_names=legacy_callable_boundary_names,
            )
        if not stmt.except_clauses or not self._try_supports_zero_cost_fast_path(
            stmt,
            current_func=current_func,
            visiting=visiting,
            **clean_context,
            legacy_callable_boundary_names=legacy_callable_boundary_names,
        ):
            return None
        body_names = self._body_unwind_exception_names_in_zero_cost_context(
            stmt.body,
            current_func,
            visiting,
            clean_callable_names=clean_context["clean_callable_names"],
            clean_callable_list_names=clean_context["clean_callable_list_names"],
            clean_callable_dict_names=clean_context["clean_callable_dict_names"],
            clean_callable_set_names=clean_context["clean_callable_set_names"],
            clean_callable_tuple_names=clean_context["clean_callable_tuple_names"],
            clean_callable_list_iterator_names=clean_context["clean_callable_list_iterator_names"],
            clean_callable_tuple_iterator_names=clean_context["clean_callable_tuple_iterator_names"],
            clean_callable_dict_view_iterator_names=clean_context["clean_callable_dict_view_iterator_names"],
            legacy_callable_boundary_names=legacy_callable_boundary_names,
        )
        if body_names is None:
            return None
        try_body_names = set(body_names)
        uncaught = {
            exact_name
            for exact_name in try_body_names
            if not self._exception_type_name_matches_any_catch(exact_name, stmt.except_clauses)
        }
        except_names: set[str] = set()
        for caught_name, as_name, except_body in stmt.except_clauses:
            if caught_name is None or caught_name == "BaseException":
                bare_raise_names = set(try_body_names)
            else:
                bare_raise_names = {
                    exact_name
                    for exact_name in try_body_names
                    if self._exception_type_name_matches_catch(exact_name, caught_name)
                }
            record_view_reraise_names: set[str] = set()
            if as_name:
                record_view_aliases = self._except_binding_record_view_alias_info(
                    as_name,
                    except_body,
                    payload_field_allowed=self._zero_cost_payload_field_allowed_for_catch_binding(
                        caught_name,
                        as_name,
                        except_body,
                        try_body_names,
                    ),
                    direct_alias_payload_field_allowed=True,
                )[0]
                record_view_reraise_names = {as_name, *record_view_aliases}
            body_names = self._body_unwind_exception_names_in_zero_cost_context(
                except_body,
                current_func,
                visiting,
                clean_callable_names=clean_context["clean_callable_names"],
                clean_callable_list_names=clean_context["clean_callable_list_names"],
                clean_callable_dict_names=clean_context["clean_callable_dict_names"],
                clean_callable_set_names=clean_context["clean_callable_set_names"],
                clean_callable_tuple_names=clean_context["clean_callable_tuple_names"],
                clean_callable_list_iterator_names=clean_context["clean_callable_list_iterator_names"],
                clean_callable_tuple_iterator_names=clean_context["clean_callable_tuple_iterator_names"],
                clean_callable_dict_view_iterator_names=clean_context["clean_callable_dict_view_iterator_names"],
                legacy_callable_boundary_names=legacy_callable_boundary_names,
                bare_raise_exception_names=bare_raise_names,
                record_view_reraise_names=record_view_reraise_names,
                record_view_container_names=set(),
            )
            if body_names is None:
                return None
            except_names.update(body_names)
        return uncaught | except_names

    def _try_finally_unwind_exception_names_in_zero_cost_context(
        self,
        stmt: HirTry,
        current_func: HirFunction,
        visiting: set[int],
        clean_callable_names: set[str] | None = None,
        clean_callable_list_names: set[str] | None = None,
        clean_callable_dict_names: set[str] | None = None,
        clean_callable_set_names: set[str] | None = None,
        clean_callable_tuple_names: set[str] | None = None,
        clean_callable_array_names: set[str] | None = None,
        clean_callable_list_iterator_names: set[str] | None = None,
        clean_callable_set_iterator_names: set[str] | None = None,
        clean_callable_tuple_iterator_names: set[str] | None = None,
        clean_callable_array_iterator_names: set[str] | None = None,
        clean_callable_dict_view_iterator_names: set[str] | None = None,
        legacy_callable_boundary_names: set[str] | None = None,
    ) -> set[str] | None:
        supports_zero_cost_finally = self._try_finally_supports_zero_cost_unwind_cleanup(
            stmt,
            current_func=current_func,
            visiting=visiting,
        )
        if not supports_zero_cost_finally:
            supports_zero_cost_finally = self._try_finally_supports_zero_cost_return_cleanup(
                stmt,
                current_func=current_func,
                visiting=visiting,
                clean_callable_names=clean_callable_names,
                clean_callable_list_names=clean_callable_list_names,
                clean_callable_dict_names=clean_callable_dict_names,
                clean_callable_set_names=clean_callable_set_names,
                clean_callable_tuple_names=clean_callable_tuple_names,
                legacy_callable_boundary_names=legacy_callable_boundary_names,
            )
        if not supports_zero_cost_finally:
            supports_zero_cost_finally = self._try_finally_supports_zero_cost_loop_exit_cleanup(
                stmt,
                current_func=current_func,
                visiting=visiting,
                clean_callable_names=clean_callable_names,
                clean_callable_list_names=clean_callable_list_names,
                clean_callable_dict_names=clean_callable_dict_names,
                clean_callable_set_names=clean_callable_set_names,
                clean_callable_tuple_names=clean_callable_tuple_names,
                legacy_callable_boundary_names=legacy_callable_boundary_names,
            )
        if not supports_zero_cost_finally:
            return None
        finally_names = self._body_unwind_exception_names_in_zero_cost_context(
            stmt.finally_body,
            current_func,
            visiting,
            clean_callable_names=clean_callable_names,
            clean_callable_list_names=clean_callable_list_names,
            clean_callable_dict_names=clean_callable_dict_names,
            clean_callable_set_names=clean_callable_set_names,
            clean_callable_tuple_names=clean_callable_tuple_names,
            clean_callable_list_iterator_names=clean_callable_list_iterator_names,
            clean_callable_tuple_iterator_names=clean_callable_tuple_iterator_names,
            clean_callable_dict_view_iterator_names=clean_callable_dict_view_iterator_names,
            legacy_callable_boundary_names=legacy_callable_boundary_names,
        )
        if finally_names is None:
            return None
        if self._finally_body_always_exits(stmt.finally_body):
            return finally_names
        body_names = self._body_unwind_exception_names_in_zero_cost_context(
            stmt.body,
            current_func,
            visiting,
            clean_callable_names=clean_callable_names,
            clean_callable_list_names=clean_callable_list_names,
            clean_callable_dict_names=clean_callable_dict_names,
            clean_callable_set_names=clean_callable_set_names,
            clean_callable_tuple_names=clean_callable_tuple_names,
            clean_callable_list_iterator_names=clean_callable_list_iterator_names,
            clean_callable_tuple_iterator_names=clean_callable_tuple_iterator_names,
            clean_callable_dict_view_iterator_names=clean_callable_dict_view_iterator_names,
            legacy_callable_boundary_names=legacy_callable_boundary_names,
        )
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
        clean_callable_set_names: set[str] | None = None,
        clean_callable_tuple_names: set[str] | None = None,
        clean_callable_array_names: set[str] | None = None,
        clean_callable_list_iterator_names: set[str] | None = None,
        clean_callable_set_iterator_names: set[str] | None = None,
        clean_callable_tuple_iterator_names: set[str] | None = None,
        clean_callable_array_iterator_names: set[str] | None = None,
        clean_callable_dict_view_iterator_names: set[str] | None = None,
        legacy_callable_boundary_names: set[str] | None = None,
    ) -> set[str] | None:
        names: set[str] = set()
        metadata_names = self._metadata_stmt_unwind_exception_names(
            stmt,
            visiting,
            current_func=current_func,
        )
        if metadata_names is None:
            return None
        names.update(metadata_names)
        for expr in self._stmt_expressions(stmt):
            for node in self._walk_expressions(expr):
                metadata_expr_names = self._metadata_expr_unwind_exception_names(
                    node,
                    visiting,
                    current_func=current_func,
                )
                if metadata_expr_names is None:
                    return None
                names.update(metadata_expr_names)
                if not isinstance(node, HirCall):
                    continue
                if self._call_is_known_no_unwind_builtin_name(node):
                    continue
                if self._call_is_known_no_unwind_runtime_method(node):
                    continue
                if self._call_is_known_no_unwind_ref_deref(node):
                    continue
                if self._call_is_known_no_unwind_clean_callable_iter(
                    node,
                    clean_callable_dict_names=clean_callable_dict_names,
                    clean_callable_list_names=clean_callable_list_names,
                    clean_callable_set_names=clean_callable_set_names,
                    clean_callable_tuple_names=clean_callable_tuple_names,
                    clean_callable_list_iterator_names=clean_callable_list_iterator_names,
                    clean_callable_set_iterator_names=clean_callable_set_iterator_names,
                    clean_callable_tuple_iterator_names=clean_callable_tuple_iterator_names,
                    clean_callable_dict_view_iterator_names=clean_callable_dict_view_iterator_names,
                ):
                    continue
                vref_names = self._vref_call_unwind_exception_names(node, visiting)
                if vref_names is not None:
                    names.update(vref_names)
                    continue
                thrown_names = self._call_unwind_exception_names_in_zero_cost_context(
                    node,
                    visiting,
                    current_func=current_func,
                    clean_callable_names=clean_callable_names,
                    clean_callable_list_names=clean_callable_list_names,
                    clean_callable_dict_names=clean_callable_dict_names,
                    clean_callable_set_names=clean_callable_set_names,
                    clean_callable_tuple_names=clean_callable_tuple_names,
                    clean_callable_array_names=clean_callable_array_names,
                    clean_callable_list_iterator_names=clean_callable_list_iterator_names,
                    clean_callable_set_iterator_names=clean_callable_set_iterator_names,
                    clean_callable_tuple_iterator_names=clean_callable_tuple_iterator_names,
                    clean_callable_array_iterator_names=clean_callable_array_iterator_names,
                    clean_callable_dict_view_iterator_names=clean_callable_dict_view_iterator_names,
                    legacy_callable_boundary_names=legacy_callable_boundary_names,
                )
                if thrown_names is None:
                    return None
                names.update(thrown_names)
        return names

    def _metadata_stmt_unwind_exception_names(
        self,
        stmt,
        visiting: set[int],
        *,
        current_func: HirFunction | None = None,
    ) -> set[str] | None:
        return self._metadata_targets_unwind_exception_names(
            self._metadata_stmt_target_functions(stmt),
            visiting,
            current_func=current_func,
        )

    def _metadata_expr_unwind_exception_names(
        self,
        expr,
        visiting: set[int],
        *,
        current_func: HirFunction | None = None,
    ) -> set[str] | None:
        return self._metadata_targets_unwind_exception_names(
            self._metadata_expr_target_functions(expr),
            visiting,
            current_func=current_func,
        )

    def _metadata_targets_unwind_exception_names(
        self,
        targets: list[HirFunction],
        visiting: set[int],
        *,
        current_func: HirFunction | None = None,
    ) -> set[str] | None:
        names: set[str] = set()
        for target in targets:
            thrown_names = self._call_target_unwind_exception_names_in_zero_cost_context(
                target,
                visiting,
                call=None,
                current_func=current_func,
            )
            if thrown_names is None:
                return None
            names.update(thrown_names)
        return names

    def _call_unwind_exception_names_in_zero_cost_context(
        self,
        call: HirCall,
        visiting: set[int],
        *,
        current_func: HirFunction | None = None,
        clean_callable_names: set[str] | None = None,
        clean_callable_list_names: set[str] | None = None,
        clean_callable_dict_names: set[str] | None = None,
        clean_callable_set_names: set[str] | None = None,
        clean_callable_tuple_names: set[str] | None = None,
        clean_callable_array_names: set[str] | None = None,
        clean_callable_list_iterator_names: set[str] | None = None,
        clean_callable_set_iterator_names: set[str] | None = None,
        clean_callable_tuple_iterator_names: set[str] | None = None,
        clean_callable_array_iterator_names: set[str] | None = None,
        clean_callable_dict_view_iterator_names: set[str] | None = None,
        legacy_callable_boundary_names: set[str] | None = None,
    ) -> set[str] | None:
        type_object_ctor_names = self._type_object_constructor_call_unwind_exception_names(
            call,
            visiting,
            current_func=current_func,
        )
        if type_object_ctor_names is not None:
            return type_object_ctor_names
        class_ctor_names = self._class_value_constructor_call_unwind_exception_names(
            call,
            visiting,
            current_func=current_func,
        )
        if class_ctor_names is not None:
            return class_ctor_names
        targets = self._call_target_functions(call)
        if targets:
            names: set[str] = set()
            for target in targets:
                thrown_names = self._call_target_unwind_exception_names_in_zero_cost_context(
                    target,
                    visiting,
                    call=call,
                    current_func=current_func,
                )
                if thrown_names is None:
                    return None
                names.update(thrown_names)
            return names
        return self._clean_callable_call_unwind_exception_names(
            call,
            current_func=current_func,
            visiting=visiting,
            clean_callable_names=clean_callable_names,
            clean_callable_list_names=clean_callable_list_names,
            clean_callable_dict_names=clean_callable_dict_names,
            clean_callable_set_names=clean_callable_set_names,
            clean_callable_tuple_names=clean_callable_tuple_names,
            clean_callable_array_names=clean_callable_array_names,
            clean_callable_list_iterator_names=clean_callable_list_iterator_names,
            clean_callable_set_iterator_names=clean_callable_set_iterator_names,
            clean_callable_tuple_iterator_names=clean_callable_tuple_iterator_names,
            clean_callable_array_iterator_names=clean_callable_array_iterator_names,
            clean_callable_dict_view_iterator_names=clean_callable_dict_view_iterator_names,
            legacy_callable_boundary_names=legacy_callable_boundary_names,
        )

    def _class_value_constructor_call_unwind_exception_names(
        self,
        call: HirCall,
        visiting: set[int],
        *,
        current_func: HirFunction | None,
    ) -> set[str] | None:
        if not hasattr(self, "_constructor_class_for_call"):
            return None
        cls = self._constructor_class_for_call(call)
        if not isinstance(cls, HirClass):
            return None
        ctor = self._resolved_constructor_for_call(call)
        if isinstance(ctor, HirFunction):
            return self._call_target_body_unwind_exception_names_in_zero_cost_context(
                ctor,
                visiting,
                call=call,
                current_func=current_func,
            )
        if getattr(call, "args", None) or getattr(call, "kwargs", None) or getattr(call, "kw_unpack_args", None):
            return None
        return set()

    def _type_object_constructor_call_unwind_exception_names(
        self,
        call: HirCall,
        visiting: set[int],
        *,
        current_func: HirFunction | None,
    ) -> set[str] | None:
        cases = getattr(call, "_interface_type_object_constructor_cases", None)
        if not cases:
            return None
        names: set[str] = set()
        table_args = self._interface_type_object_constructor_table_args(call, cases)
        if table_args is None:
            return None
        arg_exprs, _ = table_args
        for arg in arg_exprs:
            arg_names = self._expr_call_unwind_exception_names(
                arg,
                visiting,
                current_func=current_func,
            )
            if arg_names is None:
                return None
            names.update(arg_names)
        for case in cases:
            ctor = case.get("ctor") if isinstance(case, dict) else None
            if ctor is None:
                continue
            if not isinstance(ctor, HirFunction):
                return None
            if not self._function_supports_zero_cost_fast_path(ctor):
                return None
            ctor_names = self._call_target_body_unwind_exception_names_in_zero_cost_context(
                ctor,
                visiting,
                call=call,
                current_func=current_func,
            )
            if ctor_names is None:
                return None
            names.update(ctor_names)
        return names

    def _call_target_unwind_exception_names_in_zero_cost_context(
        self,
        target: HirFunction,
        visiting: set[int],
        *,
        call: HirCall | None,
        current_func: HirFunction | None,
    ) -> set[str] | None:
        if self._function_is_unsupported_exception_abi_boundary(target):
            if (
                call is None
                or current_func is None
                or self._call_target_uses_unbridgeable_explicit_exception_abi(call, target)
            ):
                return None
        return self._call_target_body_unwind_exception_names_in_zero_cost_context(
            target,
            visiting,
            call=call,
            current_func=current_func,
        )

    def _call_target_body_unwind_exception_names_in_zero_cost_context(
        self,
        target: HirFunction,
        visiting: set[int],
        *,
        call: HirCall | None,
        current_func: HirFunction | None,
    ) -> set[str] | None:
        if not hasattr(self, "_clean_callable_param_names"):
            return self._function_unwind_exception_names_in_zero_cost_context(target, visiting)
        if id(target) in visiting:
            return None
        bindings = self._call_target_clean_callable_static_arg_targets(
            call,
            target,
            current_func=current_func,
        )
        stack = getattr(self, "_clean_callable_static_target_stack", [])
        self._clean_callable_static_target_stack = [*stack, bindings]
        visiting.add(id(target))
        try:
            return self._body_unwind_exception_names_in_zero_cost_context(
                getattr(target, "body", []),
                target,
                visiting,
            )
        finally:
            visiting.remove(id(target))
            self._clean_callable_static_target_stack = stack

    def _call_target_clean_callable_static_arg_targets(
        self,
        call: HirCall | None,
        target: HirFunction,
        *,
        current_func: HirFunction | None,
    ) -> dict[str, HirFunction]:
        has_runtime_kwargs_unpack = getattr(
            self,
            "_call_has_runtime_kwargs_unpack",
            lambda call: bool(getattr(call, "_runtime_kwarg_sources", None) or getattr(call, "kw_unpack_args", None)),
        )
        if call is None or has_runtime_kwargs_unpack(call):
            return {}
        raw_args = list(getattr(call, "args", []) or [])
        kwargs = getattr(call, "kwargs", None) or {}
        params = list(getattr(target, "params", []) or [])
        skip_self = bool(params) and params[0].name == "self" and len(params) == len(raw_args) + 1
        complete_call_args = getattr(self, "_complete_call_args", None)
        args = (
            complete_call_args(target, raw_args, kwargs, skip_self=skip_self)
            if complete_call_args is not None
            else raw_args
        )
        param_offset = 1 if params and params[0].name == "self" and len(params) == len(args) + 1 else 0
        bindings: dict[str, HirFunction] = {}
        for index, arg in enumerate(args):
            param_index = index + param_offset
            if param_index >= len(params):
                break
            param = params[param_index]
            param_type = getattr(param, "type_annotation", None) or getattr(param, "resolved_type", None)
            if not isinstance(self._canonical_type(param_type), HirFuncType):
                continue
            arg_target = self._clean_callable_static_target(arg)
            if arg_target is not None and self._callable_target_can_use_clean_abi(arg_target):
                bindings[param.name] = arg_target
        return bindings

    def _clean_callable_call_unwind_exception_names(
        self,
        call: HirCall,
        *,
        current_func: HirFunction | None,
        visiting: set[int],
        clean_callable_names: set[str] | None = None,
        clean_callable_list_names: set[str] | None = None,
        clean_callable_dict_names: set[str] | None = None,
        clean_callable_set_names: set[str] | None = None,
        clean_callable_tuple_names: set[str] | None = None,
        clean_callable_array_names: set[str] | None = None,
        clean_callable_list_iterator_names: set[str] | None = None,
        clean_callable_set_iterator_names: set[str] | None = None,
        clean_callable_tuple_iterator_names: set[str] | None = None,
        clean_callable_array_iterator_names: set[str] | None = None,
        clean_callable_dict_view_iterator_names: set[str] | None = None,
        legacy_callable_boundary_names: set[str] | None = None,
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
            clean_callable_array_names=clean_callable_array_names or self._clean_callable_array_param_names(current_func),
        ):
            if not (
                self._expr_is_top_level_legacy_callable_boundary_value(callee, legacy_callable_boundary_names)
                or self._expr_is_legacy_callable_storage_element(callee)
            ):
                return None
            return {"BaseException"}
        target = self._clean_callable_static_target(callee)
        if isinstance(target, HirFunction):
            thrown_names = self._function_unwind_exception_names_in_zero_cost_context(target, visiting)
            if thrown_names is None:
                thrown_names = self._legacy_clean_callable_target_unwind_exception_names(target, visiting)
            return thrown_names
        # Callable values do not carry a throws set today. Treat a clean
        # callable dynamic call as potentially throwing any Cy exception; this
        # keeps BaseException/catch-all paths clean without pretending that a
        # narrower catch is statically proven.
        return {"BaseException"}

    def _legacy_clean_callable_target_unwind_exception_names(
        self,
        target: HirFunction,
        visiting: set[int],
    ) -> set[str] | None:
        if self._function_supports_zero_cost_fast_path(target):
            return None
        if id(target) in visiting:
            return None
        visiting.add(id(target))
        try:
            return self._body_unwind_exception_names_in_zero_cost_context(
                getattr(target, "body", []),
                target,
                visiting,
            )
        finally:
            visiting.remove(id(target))

    def _clean_callable_static_target(self, expr: HirExpression | None) -> HirFunction | None:
        target = getattr(expr, "_function_value_target", None)
        if isinstance(target, HirFunction):
            return target
        if not isinstance(expr, HirNameRef):
            return None
        stack = getattr(self, "_clean_callable_static_target_stack", [])
        if stack and isinstance(stack[-1].get(expr.name), HirFunction):
            return stack[-1][expr.name]
        if isinstance(expr.resolved_def, HirFunction):
            return expr.resolved_def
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
        clean_callable_set_names: set[str] | None = None,
        clean_callable_tuple_names: set[str] | None = None,
        clean_callable_array_names: set[str] | None = None,
        clean_callable_list_iterator_names: set[str] | None = None,
        clean_callable_set_iterator_names: set[str] | None = None,
        clean_callable_tuple_iterator_names: set[str] | None = None,
        clean_callable_array_iterator_names: set[str] | None = None,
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
        if isinstance(stmt, HirVarDecl) and self._callable_decl_has_later_legacy_redefinition(stmt):
            clean_callable_names.discard(target_name)
            return
        if self._expr_is_clean_callable_value_or_storage_element(
            value,
            clean_callable_names=clean_callable_names,
            clean_callable_list_names=clean_callable_list_names,
            clean_callable_dict_names=clean_callable_dict_names,
            clean_callable_tuple_names=clean_callable_tuple_names,
            clean_callable_array_names=clean_callable_array_names,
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
        clean_callable_set_names: set[str] | None = None,
        clean_callable_tuple_names: set[str] | None = None,
        clean_callable_array_names: set[str] | None = None,
        clean_callable_list_iterator_names: set[str] | None = None,
        clean_callable_set_iterator_names: set[str] | None = None,
        clean_callable_tuple_iterator_names: set[str] | None = None,
        clean_callable_array_iterator_names: set[str] | None = None,
        clean_callable_dict_view_iterator_names: set[str] | None = None,
    ) -> None:
        if clean_callable_list_names is not None and isinstance(stmt, HirVarDecl):
            if self._list_decl_uses_clean_callable_storage(
                stmt,
                clean_callable_names,
                clean_list_names=clean_callable_list_names,
                clean_tuple_names=clean_callable_tuple_names,
                clean_dict_names=clean_callable_dict_names,
            ):
                clean_callable_list_names.add(stmt.name)
            else:
                clean_callable_list_names.discard(stmt.name)
        if clean_callable_dict_names is not None and isinstance(stmt, HirVarDecl):
            if self._dict_decl_uses_clean_callable_storage(
                stmt,
                clean_callable_names,
                clean_list_names=clean_callable_list_names,
                clean_dict_names=clean_callable_dict_names,
                clean_tuple_names=clean_callable_tuple_names,
            ):
                clean_callable_dict_names.add(stmt.name)
            else:
                clean_callable_dict_names.discard(stmt.name)
        if clean_callable_set_names is not None and isinstance(stmt, HirVarDecl):
            if self._set_decl_uses_clean_callable_storage(
                stmt,
                clean_callable_names,
                clean_callable_set_names,
            ):
                clean_callable_set_names.add(stmt.name)
            else:
                clean_callable_set_names.discard(stmt.name)
        if clean_callable_tuple_names is not None and isinstance(stmt, HirVarDecl):
            if self._tuple_decl_uses_clean_callable_storage(
                stmt,
                clean_callable_names,
                clean_callable_tuple_names,
                clean_list_names=clean_callable_list_names,
                clean_dict_names=clean_callable_dict_names,
            ):
                clean_callable_tuple_names.add(stmt.name)
            else:
                clean_callable_tuple_names.discard(stmt.name)
        if clean_callable_array_names is not None and isinstance(stmt, HirVarDecl):
            if self._array_decl_uses_clean_callable_storage(
                stmt,
                clean_callable_names,
                clean_callable_array_names,
            ):
                clean_callable_array_names.add(stmt.name)
            else:
                clean_callable_array_names.discard(stmt.name)
        if clean_callable_list_iterator_names is not None and isinstance(stmt, HirVarDecl):
            if self._list_iterator_decl_uses_clean_callable_storage(
                stmt,
                clean_callable_list_names,
                clean_callable_list_iterator_names,
                clean_callable_dict_names,
                clean_callable_tuple_names,
            ):
                clean_callable_list_iterator_names.add(stmt.name)
            else:
                clean_callable_list_iterator_names.discard(stmt.name)
        if clean_callable_set_iterator_names is not None and isinstance(stmt, HirVarDecl):
            if self._set_iterator_decl_uses_clean_callable_storage(
                stmt,
                clean_callable_set_names,
                clean_callable_set_iterator_names,
            ):
                clean_callable_set_iterator_names.add(stmt.name)
            else:
                clean_callable_set_iterator_names.discard(stmt.name)
        if clean_callable_tuple_iterator_names is not None and isinstance(stmt, HirVarDecl):
            if self._tuple_iterator_decl_uses_clean_callable_storage(
                stmt,
                clean_callable_tuple_names,
                clean_callable_tuple_iterator_names,
            ):
                clean_callable_tuple_iterator_names.add(stmt.name)
            else:
                clean_callable_tuple_iterator_names.discard(stmt.name)
        if clean_callable_array_iterator_names is not None and isinstance(stmt, HirVarDecl):
            if self._array_iterator_decl_uses_clean_callable_storage(
                stmt,
                clean_callable_array_names,
                clean_callable_array_iterator_names,
            ):
                clean_callable_array_iterator_names.add(stmt.name)
            else:
                clean_callable_array_iterator_names.discard(stmt.name)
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
            target_type = self._canonical_type(self._runtime_callable_assignment_target_type(stmt.target, None))
            if clean_callable_list_names is not None and isinstance(target_type, HirListType):
                if self._expr_is_clean_callable_list_value(
                    stmt.value,
                    clean_callable_names,
                    clean_callable_list_names,
                    clean_callable_tuple_names,
                    clean_callable_dict_names,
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
                    clean_callable_list_names,
                ):
                    clean_callable_dict_names.add(target_name)
                else:
                    clean_callable_dict_names.discard(target_name)
            if clean_callable_set_names is not None and isinstance(target_type, HirSetType):
                if self._expr_is_clean_callable_set_value(
                    stmt.value,
                    clean_callable_names,
                    clean_callable_set_names,
                ):
                    clean_callable_set_names.add(target_name)
                else:
                    clean_callable_set_names.discard(target_name)
            if clean_callable_tuple_names is not None and isinstance(target_type, HirTupleType):
                if self._expr_is_clean_callable_tuple_value(
                    stmt.value,
                    clean_callable_names,
                    clean_callable_tuple_names,
                    clean_list_names=clean_callable_list_names,
                    clean_dict_names=clean_callable_dict_names,
                ):
                    clean_callable_tuple_names.add(target_name)
                else:
                    clean_callable_tuple_names.discard(target_name)
            if clean_callable_array_names is not None and isinstance(target_type, HirArrayType):
                if self._expr_is_clean_callable_array_value(
                    stmt.value,
                    clean_callable_names,
                    clean_callable_array_names,
                ):
                    clean_callable_array_names.add(target_name)
                else:
                    clean_callable_array_names.discard(target_name)
            if clean_callable_list_iterator_names is not None and self._is_list_iterator_type(target_type):
                if self._expr_is_clean_callable_list_iterator_value(
                    stmt.value,
                    clean_callable_list_names,
                    clean_callable_list_iterator_names,
                    clean_callable_dict_names,
                    clean_callable_tuple_names,
                ):
                    clean_callable_list_iterator_names.add(target_name)
                else:
                    clean_callable_list_iterator_names.discard(target_name)
            if clean_callable_set_iterator_names is not None and self._is_set_iterator_type(target_type):
                if self._expr_is_clean_callable_set_iterator_value(
                    stmt.value,
                    clean_callable_set_names,
                    clean_callable_set_iterator_names,
                ):
                    clean_callable_set_iterator_names.add(target_name)
                else:
                    clean_callable_set_iterator_names.discard(target_name)
            if clean_callable_tuple_iterator_names is not None and self._is_tuple_iterator_type(target_type):
                if self._expr_is_clean_callable_tuple_iterator_value(
                    stmt.value,
                    clean_callable_tuple_names,
                    clean_callable_tuple_iterator_names,
                ):
                    clean_callable_tuple_iterator_names.add(target_name)
                else:
                    clean_callable_tuple_iterator_names.discard(target_name)
            if clean_callable_array_iterator_names is not None and self._is_array_iterator_type(target_type):
                if self._expr_is_clean_callable_array_iterator_value(
                    stmt.value,
                    clean_callable_array_names,
                    clean_callable_array_iterator_names,
                ):
                    clean_callable_array_iterator_names.add(target_name)
                else:
                    clean_callable_array_iterator_names.discard(target_name)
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
            clean_callable_array_names=clean_callable_array_names,
            clean_callable_list_iterator_names=clean_callable_list_iterator_names,
            clean_callable_set_iterator_names=clean_callable_set_iterator_names,
            clean_callable_tuple_iterator_names=clean_callable_tuple_iterator_names,
            clean_callable_array_iterator_names=clean_callable_array_iterator_names,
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
        receiver_expr = self._effective_vref_receiver_expr(callee.obj)
        receiver_type = self._canonical_type(getattr(receiver_expr, "resolved_type", None))
        if not isinstance(receiver_type, HirVrefType):
            return None
        actual_classes = self._vref_call_actual_classes_for_receiver(receiver_expr, receiver_type)
        if not actual_classes:
            return None
        names: set[str] = set()
        saw_actual = False
        for actual_cls in actual_classes:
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

    def _vref_call_actual_classes_for_receiver(self, receiver_expr: HirExpression, receiver_type: HirVrefType) -> list[HirClass]:
        if self._vref_receiver_is_type_object_owned_result_view(receiver_expr):
            target = getattr(receiver_expr, "target", None)
            classes: list[HirClass] = []
            seen: set[str] = set()
            for case in getattr(target, "_interface_type_object_constructor_cases", []) or []:
                if not isinstance(case, dict):
                    continue
                cls = case.get("class")
                if not isinstance(cls, HirClass) or cls.name in seen:
                    continue
                seen.add(cls.name)
                classes.append(cls)
            return classes

        target_names: set[str] = set()
        self._collect_runtime_vref_target_names_from_type(receiver_type, target_names)
        classes: list[HirClass] = []
        seen: set[str] = set()
        for target_name in target_names:
            target_cls = self._vref_class_for_target_name(target_name)
            if target_cls is None:
                return []
            for actual_cls in self._vref_runtime_classes_for_target(target_cls.name):
                if actual_cls.name in seen:
                    continue
                seen.add(actual_cls.name)
                classes.append(actual_cls)
        return classes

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

    def _raise_expr_unwind_exception_names(
        self,
        stmt: HirRaise,
        visiting: set[int],
        *,
        current_func: HirFunction | None = None,
        clean_callable_names: set[str] | None = None,
        clean_callable_list_names: set[str] | None = None,
        clean_callable_dict_names: set[str] | None = None,
        clean_callable_set_names: set[str] | None = None,
        clean_callable_tuple_names: set[str] | None = None,
        clean_callable_array_names: set[str] | None = None,
        clean_callable_list_iterator_names: set[str] | None = None,
        clean_callable_set_iterator_names: set[str] | None = None,
        clean_callable_tuple_iterator_names: set[str] | None = None,
        clean_callable_array_iterator_names: set[str] | None = None,
        clean_callable_dict_view_iterator_names: set[str] | None = None,
        legacy_callable_boundary_names: set[str] | None = None,
    ) -> set[str] | None:
        expr = stmt.expr
        if not isinstance(expr, HirCall):
            return set()
        names: set[str] = set()
        arg_exprs = list(expr.args)
        arg_exprs.extend((expr.kwargs or {}).values())
        for arg in arg_exprs:
            arg_names = self._expr_call_unwind_exception_names(
                arg,
                visiting,
                current_func=current_func,
                allow_clean_callable_calls=True,
                clean_callable_names=clean_callable_names,
                clean_callable_list_names=clean_callable_list_names,
                clean_callable_dict_names=clean_callable_dict_names,
                clean_callable_set_names=clean_callable_set_names,
                clean_callable_tuple_names=clean_callable_tuple_names,
                clean_callable_list_iterator_names=clean_callable_list_iterator_names,
                clean_callable_set_iterator_names=clean_callable_set_iterator_names,
                clean_callable_tuple_iterator_names=clean_callable_tuple_iterator_names,
                clean_callable_dict_view_iterator_names=clean_callable_dict_view_iterator_names,
                legacy_callable_boundary_names=legacy_callable_boundary_names,
            )
            if arg_names is None:
                return None
            names.update(arg_names)
        ctor = getattr(expr, "resolved_ctor", None)
        if isinstance(ctor, HirFunction):
            ctor_names = self._call_target_body_unwind_exception_names_in_zero_cost_context(
                ctor,
                visiting,
                call=expr,
                current_func=current_func,
            )
            if ctor_names is None:
                return None
            names.update(ctor_names)
        return names

    def _expr_call_unwind_exception_names(
        self,
        expr,
        visiting: set[int],
        *,
        current_func: HirFunction | None = None,
        allow_clean_callable_calls: bool = False,
        clean_callable_names: set[str] | None = None,
        clean_callable_list_names: set[str] | None = None,
        clean_callable_dict_names: set[str] | None = None,
        clean_callable_set_names: set[str] | None = None,
        clean_callable_tuple_names: set[str] | None = None,
        clean_callable_array_names: set[str] | None = None,
        clean_callable_list_iterator_names: set[str] | None = None,
        clean_callable_set_iterator_names: set[str] | None = None,
        clean_callable_tuple_iterator_names: set[str] | None = None,
        clean_callable_array_iterator_names: set[str] | None = None,
        clean_callable_dict_view_iterator_names: set[str] | None = None,
        legacy_callable_boundary_names: set[str] | None = None,
    ) -> set[str] | None:
        names: set[str] = set()
        for node in self._walk_expressions(expr):
            metadata_names = self._metadata_expr_unwind_exception_names(
                node,
                visiting,
                current_func=current_func,
            )
            if metadata_names is None:
                return None
            names.update(metadata_names)
            if not isinstance(node, HirCall):
                continue
            if self._call_is_known_no_unwind_builtin_name(node):
                continue
            if self._call_is_known_no_unwind_runtime_method(node):
                continue
            if self._call_is_known_no_unwind_ref_deref(node):
                continue
            if self._call_is_known_no_unwind_clean_callable_iter(
                node,
                clean_callable_dict_names=clean_callable_dict_names,
                clean_callable_list_names=clean_callable_list_names,
                clean_callable_set_names=clean_callable_set_names,
                clean_callable_tuple_names=clean_callable_tuple_names,
                clean_callable_list_iterator_names=clean_callable_list_iterator_names,
                clean_callable_set_iterator_names=clean_callable_set_iterator_names,
                clean_callable_tuple_iterator_names=clean_callable_tuple_iterator_names,
                clean_callable_dict_view_iterator_names=clean_callable_dict_view_iterator_names,
            ):
                continue
            targets = self._call_target_functions(node)
            if not targets:
                if not allow_clean_callable_calls:
                    return None
                thrown_names = self._call_unwind_exception_names_in_zero_cost_context(
                    node,
                    visiting,
                    current_func=current_func,
                    clean_callable_names=clean_callable_names,
                    clean_callable_list_names=clean_callable_list_names,
                    clean_callable_dict_names=clean_callable_dict_names,
                    clean_callable_set_names=clean_callable_set_names,
                    clean_callable_tuple_names=clean_callable_tuple_names,
                    clean_callable_list_iterator_names=clean_callable_list_iterator_names,
                    clean_callable_set_iterator_names=clean_callable_set_iterator_names,
                    clean_callable_tuple_iterator_names=clean_callable_tuple_iterator_names,
                    clean_callable_dict_view_iterator_names=clean_callable_dict_view_iterator_names,
                    legacy_callable_boundary_names=legacy_callable_boundary_names,
                )
                if thrown_names is None:
                    return None
                names.update(thrown_names)
                continue
            for target in targets:
                thrown_names = self._call_target_unwind_exception_names_in_zero_cost_context(
                    target,
                    visiting,
                    call=node,
                    current_func=current_func,
                )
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
            targets = self._call_target_functions(node)
            if not targets:
                return False
            for resolved in targets:
                if self._function_is_unsupported_exception_abi_boundary(resolved):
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
        self._preallocate_variant_union_locals(stmt)
        current_func = getattr(self, "_current_hir_func", None) or getattr(self, "_current_func", None)
        clean_context = self._clean_callable_context_before_try(stmt, current_func)
        if self._try_except_finally_supports_zero_cost_fast_path(
            stmt,
            current_func=current_func,
            clean_callable_names=clean_context["clean_callable_names"],
            clean_callable_list_names=clean_context["clean_callable_list_names"],
            clean_callable_dict_names=clean_context["clean_callable_dict_names"],
            clean_callable_set_names=clean_context["clean_callable_set_names"],
            clean_callable_tuple_names=clean_context["clean_callable_tuple_names"],
            clean_callable_array_names=clean_context["clean_callable_array_names"],
            clean_callable_list_iterator_names=clean_context["clean_callable_list_iterator_names"],
            clean_callable_tuple_iterator_names=clean_context["clean_callable_tuple_iterator_names"],
            clean_callable_array_iterator_names=clean_context["clean_callable_array_iterator_names"],
            clean_callable_dict_view_iterator_names=clean_context["clean_callable_dict_view_iterator_names"],
            legacy_callable_boundary_names=clean_context["legacy_callable_boundary_names"],
        ):
            self._lower_try(self._desugar_try_except_finally(stmt))
            return
        if self._try_finally_supports_zero_cost_normal_only(stmt):
            self._lower_zero_cost_finally_normal_only(stmt)
            return
        if self._try_finally_supports_zero_cost_return_cleanup(
            stmt,
            current_func=current_func,
            clean_callable_names=clean_context["clean_callable_names"],
            clean_callable_list_names=clean_context["clean_callable_list_names"],
            clean_callable_dict_names=clean_context["clean_callable_dict_names"],
            clean_callable_set_names=clean_context["clean_callable_set_names"],
            clean_callable_tuple_names=clean_context["clean_callable_tuple_names"],
            clean_callable_array_names=clean_context["clean_callable_array_names"],
            clean_callable_list_iterator_names=clean_context["clean_callable_list_iterator_names"],
            clean_callable_set_iterator_names=clean_context["clean_callable_set_iterator_names"],
            clean_callable_tuple_iterator_names=clean_context["clean_callable_tuple_iterator_names"],
            clean_callable_array_iterator_names=clean_context["clean_callable_array_iterator_names"],
            clean_callable_dict_view_iterator_names=clean_context["clean_callable_dict_view_iterator_names"],
            legacy_callable_boundary_names=clean_context["legacy_callable_boundary_names"],
        ):
            self._lower_zero_cost_finally_return_cleanup(stmt)
            return
        if self._try_finally_supports_zero_cost_loop_exit_cleanup(
            stmt,
            current_func=current_func,
            clean_callable_names=clean_context["clean_callable_names"],
            clean_callable_list_names=clean_context["clean_callable_list_names"],
            clean_callable_dict_names=clean_context["clean_callable_dict_names"],
            clean_callable_set_names=clean_context["clean_callable_set_names"],
            clean_callable_tuple_names=clean_context["clean_callable_tuple_names"],
            clean_callable_array_names=clean_context["clean_callable_array_names"],
            clean_callable_list_iterator_names=clean_context["clean_callable_list_iterator_names"],
            clean_callable_set_iterator_names=clean_context["clean_callable_set_iterator_names"],
            clean_callable_tuple_iterator_names=clean_context["clean_callable_tuple_iterator_names"],
            clean_callable_array_iterator_names=clean_context["clean_callable_array_iterator_names"],
            clean_callable_dict_view_iterator_names=clean_context["clean_callable_dict_view_iterator_names"],
            legacy_callable_boundary_names=clean_context["legacy_callable_boundary_names"],
        ):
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
        raise NotImplementedError(
            "unsupported zero-cost try/except/finally shape; "
            "legacy explicit-state try lowering is retired"
        )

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
                "clean_callable_array_names": self._clean_callable_array_param_names(current_func),
                "clean_callable_list_iterator_names": set(),
                "clean_callable_set_iterator_names": set(),
                "clean_callable_tuple_iterator_names": set(),
                "clean_callable_array_iterator_names": set(),
                "clean_callable_dict_view_iterator_names": set(),
                "legacy_callable_boundary_names": self._legacy_callable_boundary_param_names(current_func),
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
                "clean_callable_array_names": set(context["clean_callable_array_names"]),
                "clean_callable_list_iterator_names": set(context["clean_callable_list_iterator_names"]),
                "clean_callable_set_iterator_names": set(context["clean_callable_set_iterator_names"]),
                "clean_callable_tuple_iterator_names": set(context["clean_callable_tuple_iterator_names"]),
                "clean_callable_array_iterator_names": set(context["clean_callable_array_iterator_names"]),
                "clean_callable_dict_view_iterator_names": set(context["clean_callable_dict_view_iterator_names"]),
                "legacy_callable_boundary_names": set(context["legacy_callable_boundary_names"]),
            }

        def update_context_for_stmt(stmt, context: dict[str, set[str]]) -> None:
            clean_callable_names = context["clean_callable_names"]
            clean_callable_list_names = context["clean_callable_list_names"]
            clean_callable_dict_names = context["clean_callable_dict_names"]
            clean_callable_set_names = context["clean_callable_set_names"]
            clean_callable_tuple_names = context["clean_callable_tuple_names"]
            clean_callable_array_names = context["clean_callable_array_names"]
            clean_callable_list_iterator_names = context["clean_callable_list_iterator_names"]
            clean_callable_set_iterator_names = context["clean_callable_set_iterator_names"]
            clean_callable_tuple_iterator_names = context["clean_callable_tuple_iterator_names"]
            clean_callable_array_iterator_names = context["clean_callable_array_iterator_names"]
            clean_callable_dict_view_iterator_names = context["clean_callable_dict_view_iterator_names"]
            legacy_callable_boundary_names = context["legacy_callable_boundary_names"]
            if isinstance(stmt, HirFor):
                clean_callable_names.update(
                    self._clean_callable_targets_from_list_loop(
                        stmt,
                        clean_callable_list_names,
                        clean_callable_tuple_names,
                        clean_callable_dict_names,
                    )
                )
                clean_callable_dict_names.update(
                    self._clean_callable_dict_targets_from_list_loop(
                        stmt,
                        clean_callable_list_names,
                        clean_callable_tuple_names,
                        clean_callable_dict_names,
                    )
                )
                clean_callable_names.update(
                    self._clean_callable_targets_from_dict_view_loop(stmt, clean_callable_dict_names)
                )
                clean_callable_list_names.update(
                    self._clean_callable_list_targets_from_dict_view_loop(stmt, clean_callable_dict_names)
                )
                clean_callable_dict_names.update(
                    self._clean_callable_dict_targets_from_dict_view_loop(stmt, clean_callable_dict_names)
                )
                clean_callable_tuple_names.update(
                    self._clean_callable_tuple_targets_from_dict_items_loop(stmt, clean_callable_dict_names)
                )
                clean_callable_names.update(
                    self._clean_callable_targets_from_set_loop(stmt, clean_callable_set_names)
                )
                clean_callable_names.update(
                    self._clean_callable_targets_from_set_iterator_loop(stmt, clean_callable_set_iterator_names)
                )
                clean_callable_names.update(
                    self._clean_callable_targets_from_tuple_loop(stmt, clean_callable_tuple_names)
                )
                clean_callable_names.update(
                    self._clean_callable_targets_from_array_loop(stmt, clean_callable_array_names)
                )
                clean_callable_names.update(
                    self._clean_callable_targets_from_list_iterator_loop(stmt, clean_callable_list_iterator_names)
                )
                clean_callable_list_names.update(
                    self._clean_callable_list_targets_from_list_iterator_loop(
                        stmt,
                        clean_callable_list_iterator_names,
                    )
                )
                clean_callable_dict_names.update(
                    self._clean_callable_dict_targets_from_list_iterator_loop(
                        stmt,
                        clean_callable_list_iterator_names,
                    )
                )
                clean_callable_names.update(
                    self._clean_callable_targets_from_tuple_iterator_loop(
                        stmt,
                        clean_callable_tuple_names,
                        clean_callable_tuple_iterator_names,
                    )
                )
                clean_callable_names.update(
                    self._clean_callable_targets_from_array_iterator_loop(
                        stmt,
                        clean_callable_array_names,
                        clean_callable_array_iterator_names,
                    )
                )
                clean_callable_names.update(
                    self._clean_callable_targets_from_dict_view_iterator_loop(
                        stmt,
                        clean_callable_dict_names,
                        clean_callable_dict_view_iterator_names,
                    )
                )
                clean_callable_list_names.update(
                    self._clean_callable_list_targets_from_dict_view_iterator_loop(
                        stmt,
                        clean_callable_dict_names,
                        clean_callable_dict_view_iterator_names,
                    )
                )
                clean_callable_dict_names.update(
                    self._clean_callable_dict_targets_from_dict_view_iterator_loop(
                        stmt,
                        clean_callable_dict_names,
                        clean_callable_dict_view_iterator_names,
                    )
                )
                clean_callable_tuple_names.update(
                    self._clean_callable_tuple_targets_from_dict_items_iterator_loop(
                        stmt,
                        clean_callable_dict_names,
                        clean_callable_dict_view_iterator_names,
                    )
                )
                return
            if isinstance(stmt, HirVarDecl):
                decl_type = stmt.type_annotation or getattr(stmt, "resolved_type", None)
                if self._list_decl_uses_clean_callable_storage(
                    stmt,
                    clean_callable_names,
                    clean_list_names=clean_callable_list_names,
                    clean_tuple_names=clean_callable_tuple_names,
                    clean_dict_names=clean_callable_dict_names,
                ):
                    clean_callable_list_names.add(stmt.name)
                else:
                    clean_callable_list_names.discard(stmt.name)
                if self._dict_decl_uses_clean_callable_storage(
                    stmt,
                    clean_callable_names,
                    clean_list_names=clean_callable_list_names,
                    clean_dict_names=clean_callable_dict_names,
                    clean_tuple_names=clean_callable_tuple_names,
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
                    clean_list_names=clean_callable_list_names,
                    clean_dict_names=clean_callable_dict_names,
                ):
                    clean_callable_tuple_names.add(stmt.name)
                else:
                    clean_callable_tuple_names.discard(stmt.name)
                if self._array_decl_uses_clean_callable_storage(
                    stmt,
                    clean_callable_names,
                    clean_callable_array_names,
                ):
                    clean_callable_array_names.add(stmt.name)
                else:
                    clean_callable_array_names.discard(stmt.name)
                if isinstance(self._canonical_type(decl_type), HirFuncType):
                    if self._expr_is_clean_callable_value_or_storage_element(
                        stmt.initializer,
                        clean_callable_names=clean_callable_names,
                        clean_callable_list_names=clean_callable_list_names,
                        clean_callable_dict_names=clean_callable_dict_names,
                        clean_callable_tuple_names=clean_callable_tuple_names,
                        clean_callable_array_names=clean_callable_array_names,
                    ):
                        clean_callable_names.add(stmt.name)
                    else:
                        clean_callable_names.discard(stmt.name)
                    if self._expr_is_legacy_callable_boundary_source(stmt.initializer):
                        legacy_callable_boundary_names.add(stmt.name)
                    else:
                        legacy_callable_boundary_names.discard(stmt.name)
                if self._tuple_iterator_decl_uses_clean_callable_storage(
                    stmt,
                    clean_callable_tuple_names,
                    clean_callable_tuple_iterator_names,
                ):
                    clean_callable_tuple_iterator_names.add(stmt.name)
                else:
                    clean_callable_tuple_iterator_names.discard(stmt.name)
                if self._array_iterator_decl_uses_clean_callable_storage(
                    stmt,
                    clean_callable_array_names,
                    clean_callable_array_iterator_names,
                ):
                    clean_callable_array_iterator_names.add(stmt.name)
                else:
                    clean_callable_array_iterator_names.discard(stmt.name)
                if self._list_iterator_decl_uses_clean_callable_storage(
                    stmt,
                    clean_callable_list_names,
                    clean_callable_list_iterator_names,
                    clean_callable_dict_names,
                    clean_callable_tuple_names,
                ):
                    clean_callable_list_iterator_names.add(stmt.name)
                else:
                    clean_callable_list_iterator_names.discard(stmt.name)
                if self._set_iterator_decl_uses_clean_callable_storage(
                    stmt,
                    clean_callable_set_names,
                    clean_callable_set_iterator_names,
                ):
                    clean_callable_set_iterator_names.add(stmt.name)
                else:
                    clean_callable_set_iterator_names.discard(stmt.name)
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
                target_type = (
                    self._canonical_type(self._runtime_callable_assignment_target_type(stmt.target, current_func))
                    if target_name
                    else None
                )
                if target_name and isinstance(target_type, HirFuncType):
                    if self._expr_is_legacy_callable_boundary_source(stmt.value):
                        legacy_callable_boundary_names.add(target_name)
                    else:
                        legacy_callable_boundary_names.discard(target_name)
                if target_name in clean_callable_names and not self._expr_is_clean_callable_value_or_storage_element(
                    stmt.value,
                    clean_callable_names=clean_callable_names,
                    clean_callable_list_names=clean_callable_list_names,
                    clean_callable_dict_names=clean_callable_dict_names,
                    clean_callable_tuple_names=clean_callable_tuple_names,
                    clean_callable_array_names=clean_callable_array_names,
                ):
                    clean_callable_names.discard(target_name)
                if target_name in clean_callable_list_names and not self._expr_is_clean_callable_list_value(
                    stmt.value,
                    clean_callable_names,
                    clean_callable_list_names,
                    clean_callable_tuple_names,
                    clean_callable_dict_names,
                ):
                    clean_callable_list_names.discard(target_name)
                if target_name in clean_callable_dict_names and not self._expr_is_clean_callable_dict_value(
                    stmt.value,
                    clean_callable_names,
                    clean_callable_dict_names,
                    clean_callable_tuple_names,
                    clean_callable_list_names,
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
                    clean_list_names=clean_callable_list_names,
                    clean_dict_names=clean_callable_dict_names,
                ):
                    clean_callable_tuple_names.discard(target_name)
                if target_name in clean_callable_array_names and not self._expr_is_clean_callable_array_value(
                    stmt.value,
                    clean_callable_names,
                    clean_callable_array_names,
                ):
                    clean_callable_array_names.discard(target_name)
                target_type = (
                    self._canonical_type(self._runtime_callable_assignment_target_type(stmt.target, None))
                    if target_name
                    else None
                )
                if target_name and self._is_list_iterator_type(target_type):
                    if self._expr_is_clean_callable_list_iterator_value(
                        stmt.value,
                        clean_callable_list_names,
                        clean_callable_list_iterator_names,
                        clean_callable_dict_names,
                        clean_callable_tuple_names,
                    ):
                        clean_callable_list_iterator_names.add(target_name)
                    else:
                        clean_callable_list_iterator_names.discard(target_name)
                if target_name and self._is_set_iterator_type(target_type):
                    if self._expr_is_clean_callable_set_iterator_value(
                        stmt.value,
                        clean_callable_set_names,
                        clean_callable_set_iterator_names,
                    ):
                        clean_callable_set_iterator_names.add(target_name)
                    else:
                        clean_callable_set_iterator_names.discard(target_name)
                if target_name and self._is_tuple_iterator_type(target_type):
                    if self._expr_is_clean_callable_tuple_iterator_value(
                        stmt.value,
                        clean_callable_tuple_names,
                        clean_callable_tuple_iterator_names,
                    ):
                        clean_callable_tuple_iterator_names.add(target_name)
                    else:
                        clean_callable_tuple_iterator_names.discard(target_name)
                if target_name and self._is_array_iterator_type(target_type):
                    if self._expr_is_clean_callable_array_iterator_value(
                        stmt.value,
                        clean_callable_array_names,
                        clean_callable_array_iterator_names,
                    ):
                        clean_callable_array_iterator_names.add(target_name)
                    else:
                        clean_callable_array_iterator_names.discard(target_name)
                if target_name and self._is_dict_view_iterator_type(target_type):
                    if self._expr_is_clean_callable_dict_view_iterator_value(
                        stmt.value,
                        clean_callable_dict_names,
                        clean_callable_dict_view_iterator_names,
                    ):
                        clean_callable_dict_view_iterator_names.add(target_name)
                    else:
                        clean_callable_dict_view_iterator_names.discard(target_name)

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
        clean_callable_array_names: set[str] | None = None,
        clean_callable_list_iterator_names: set[str] | None = None,
        clean_callable_set_iterator_names: set[str] | None = None,
        clean_callable_tuple_iterator_names: set[str] | None = None,
        clean_callable_array_iterator_names: set[str] | None = None,
        clean_callable_dict_view_iterator_names: set[str] | None = None,
        legacy_callable_boundary_names: set[str] | None = None,
    ) -> bool:
        current_func = current_func or getattr(self, "_current_hir_func", None) or getattr(self, "_current_func", None)
        if visiting is None:
            visiting = set()
        if self._try_except_finally_supports_zero_cost_fast_path(
            stmt,
            current_func=current_func,
            visiting=visiting,
            clean_callable_names=clean_callable_names,
            clean_callable_list_names=clean_callable_list_names,
            clean_callable_dict_names=clean_callable_dict_names,
            clean_callable_set_names=clean_callable_set_names,
            clean_callable_tuple_names=clean_callable_tuple_names,
            clean_callable_array_names=clean_callable_array_names,
            clean_callable_list_iterator_names=clean_callable_list_iterator_names,
            clean_callable_set_iterator_names=clean_callable_set_iterator_names,
            clean_callable_tuple_iterator_names=clean_callable_tuple_iterator_names,
            clean_callable_array_iterator_names=clean_callable_array_iterator_names,
            clean_callable_dict_view_iterator_names=clean_callable_dict_view_iterator_names,
            legacy_callable_boundary_names=legacy_callable_boundary_names,
        ):
            return True
        if self._try_finally_supports_zero_cost_normal_only(stmt, current_func=current_func, visiting=visiting):
            return True
        if self._try_finally_supports_zero_cost_return_cleanup(
            stmt,
            current_func=current_func,
            visiting=visiting,
            clean_callable_names=clean_callable_names,
            clean_callable_list_names=clean_callable_list_names,
            clean_callable_dict_names=clean_callable_dict_names,
            clean_callable_set_names=clean_callable_set_names,
            clean_callable_tuple_names=clean_callable_tuple_names,
            clean_callable_array_names=clean_callable_array_names,
            clean_callable_list_iterator_names=clean_callable_list_iterator_names,
            clean_callable_set_iterator_names=clean_callable_set_iterator_names,
            clean_callable_tuple_iterator_names=clean_callable_tuple_iterator_names,
            clean_callable_array_iterator_names=clean_callable_array_iterator_names,
            clean_callable_dict_view_iterator_names=clean_callable_dict_view_iterator_names,
            legacy_callable_boundary_names=legacy_callable_boundary_names,
        ):
            return True
        if self._try_finally_supports_zero_cost_loop_exit_cleanup(
            stmt,
            current_func=current_func,
            visiting=visiting,
            clean_callable_names=clean_callable_names,
            clean_callable_list_names=clean_callable_list_names,
            clean_callable_dict_names=clean_callable_dict_names,
            clean_callable_set_names=clean_callable_set_names,
            clean_callable_tuple_names=clean_callable_tuple_names,
            clean_callable_array_names=clean_callable_array_names,
            clean_callable_list_iterator_names=clean_callable_list_iterator_names,
            clean_callable_set_iterator_names=clean_callable_set_iterator_names,
            clean_callable_tuple_iterator_names=clean_callable_tuple_iterator_names,
            clean_callable_array_iterator_names=clean_callable_array_iterator_names,
            clean_callable_dict_view_iterator_names=clean_callable_dict_view_iterator_names,
            legacy_callable_boundary_names=legacy_callable_boundary_names,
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
        if self._try_except_return_control_flow_supports_zero_cost(
            stmt,
            current_func=current_func,
            visiting=visiting,
            clean_callable_names=clean_callable_names,
            clean_callable_list_names=clean_callable_list_names,
            clean_callable_dict_names=clean_callable_dict_names,
            clean_callable_set_names=clean_callable_set_names,
            clean_callable_tuple_names=clean_callable_tuple_names,
            clean_callable_array_names=clean_callable_array_names,
            clean_callable_list_iterator_names=clean_callable_list_iterator_names,
            clean_callable_set_iterator_names=clean_callable_set_iterator_names,
            clean_callable_tuple_iterator_names=clean_callable_tuple_iterator_names,
            clean_callable_array_iterator_names=clean_callable_array_iterator_names,
            clean_callable_dict_view_iterator_names=clean_callable_dict_view_iterator_names,
            legacy_callable_boundary_names=legacy_callable_boundary_names,
        ):
            return True
        if not stmt.except_clauses:
            return False
        if getattr(stmt, "finally_body", None):
            return False
        clean_context = self._normalized_clean_callable_context(
            current_func,
            clean_callable_names=clean_callable_names,
            clean_callable_list_names=clean_callable_list_names,
            clean_callable_dict_names=clean_callable_dict_names,
            clean_callable_set_names=clean_callable_set_names,
            clean_callable_tuple_names=clean_callable_tuple_names,
            clean_callable_array_names=clean_callable_array_names,
            clean_callable_list_iterator_names=clean_callable_list_iterator_names,
            clean_callable_set_iterator_names=clean_callable_set_iterator_names,
            clean_callable_tuple_iterator_names=clean_callable_tuple_iterator_names,
            clean_callable_array_iterator_names=clean_callable_array_iterator_names,
            clean_callable_dict_view_iterator_names=clean_callable_dict_view_iterator_names,
        )
        clean_callable_names = clean_context["clean_callable_names"]
        clean_callable_list_names = clean_context["clean_callable_list_names"]
        clean_callable_dict_names = clean_context["clean_callable_dict_names"]
        clean_callable_set_names = clean_context["clean_callable_set_names"]
        clean_callable_tuple_names = clean_context["clean_callable_tuple_names"]
        clean_callable_array_names = clean_context["clean_callable_array_names"]
        clean_callable_list_iterator_names = clean_context["clean_callable_list_iterator_names"]
        clean_callable_set_iterator_names = clean_context["clean_callable_set_iterator_names"]
        clean_callable_tuple_iterator_names = clean_context["clean_callable_tuple_iterator_names"]
        clean_callable_array_iterator_names = clean_context["clean_callable_array_iterator_names"]
        clean_callable_dict_view_iterator_names = clean_context["clean_callable_dict_view_iterator_names"]
        legacy_callable_boundary_names = set(set() if legacy_callable_boundary_names is None else legacy_callable_boundary_names)
        base_clean_callable_names = set(clean_callable_names)
        base_clean_callable_list_names = set(clean_callable_list_names)
        base_clean_callable_dict_names = set(clean_callable_dict_names)
        base_clean_callable_set_names = set(clean_callable_set_names)
        base_clean_callable_tuple_names = set(clean_callable_tuple_names)
        base_clean_callable_array_names = set(clean_callable_array_names)
        base_clean_callable_list_iterator_names = set(clean_callable_list_iterator_names)
        base_clean_callable_set_iterator_names = set(clean_callable_set_iterator_names)
        base_clean_callable_tuple_iterator_names = set(clean_callable_tuple_iterator_names)
        base_clean_callable_array_iterator_names = set(clean_callable_array_iterator_names)
        base_clean_callable_dict_view_iterator_names = set(clean_callable_dict_view_iterator_names)
        base_legacy_callable_boundary_names = set(legacy_callable_boundary_names)
        thrown_names = self._zero_cost_try_body_thrown_names(
            stmt,
            current_func,
            visiting,
            clean_callable_names=clean_callable_names,
            clean_callable_list_names=clean_callable_list_names,
            clean_callable_dict_names=clean_callable_dict_names,
            clean_callable_set_names=clean_callable_set_names,
            clean_callable_tuple_names=clean_callable_tuple_names,
            clean_callable_array_names=clean_callable_array_names,
            clean_callable_list_iterator_names=clean_callable_list_iterator_names,
            clean_callable_set_iterator_names=clean_callable_set_iterator_names,
            clean_callable_tuple_iterator_names=clean_callable_tuple_iterator_names,
            clean_callable_array_iterator_names=clean_callable_array_iterator_names,
            clean_callable_dict_view_iterator_names=clean_callable_dict_view_iterator_names,
            legacy_callable_boundary_names=legacy_callable_boundary_names,
        )
        if thrown_names is None and not self._except_clauses_include_base_exception_catch(stmt.except_clauses):
            return False
        for nested in self._walk_try_body_statements_skipping_zero_cost_nested_try(
            stmt.body,
            current_func,
            visiting,
            clean_callable_names=clean_callable_names,
            clean_callable_list_names=clean_callable_list_names,
            clean_callable_dict_names=clean_callable_dict_names,
            clean_callable_set_names=clean_callable_set_names,
            clean_callable_tuple_names=clean_callable_tuple_names,
            clean_callable_array_names=clean_callable_array_names,
            clean_callable_list_iterator_names=clean_callable_list_iterator_names,
            clean_callable_set_iterator_names=clean_callable_set_iterator_names,
            clean_callable_tuple_iterator_names=clean_callable_tuple_iterator_names,
            clean_callable_array_iterator_names=clean_callable_array_iterator_names,
            clean_callable_dict_view_iterator_names=clean_callable_dict_view_iterator_names,
            legacy_callable_boundary_names=legacy_callable_boundary_names,
        ):
            if nested is stmt:
                continue
            if isinstance(nested, HirRaise):
                if not self._raise_supports_zero_cost_fast_path(
                    nested,
                    visiting=visiting,
                    current_func=current_func,
                    clean_callable_names=clean_callable_names,
                    clean_callable_list_names=clean_callable_list_names,
                    clean_callable_dict_names=clean_callable_dict_names,
                    clean_callable_set_names=clean_callable_set_names,
                    clean_callable_tuple_names=clean_callable_tuple_names,
                    clean_callable_array_names=clean_callable_array_names,
                    clean_callable_list_iterator_names=clean_callable_list_iterator_names,
                    clean_callable_set_iterator_names=clean_callable_set_iterator_names,
                    clean_callable_tuple_iterator_names=clean_callable_tuple_iterator_names,
                    clean_callable_array_iterator_names=clean_callable_array_iterator_names,
                    clean_callable_dict_view_iterator_names=clean_callable_dict_view_iterator_names,
                    legacy_callable_boundary_names=legacy_callable_boundary_names,
                ):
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
                    clean_callable_list_iterator_names=clean_callable_list_iterator_names,
                    clean_callable_set_iterator_names=clean_callable_set_iterator_names,
                    clean_callable_tuple_iterator_names=clean_callable_tuple_iterator_names,
                    clean_callable_dict_view_iterator_names=clean_callable_dict_view_iterator_names,
                    legacy_callable_boundary_names=legacy_callable_boundary_names,
                    allow_clean_vref_dispatch=True,
                ):
                    return False
                continue
            if isinstance(nested, HirTry):
                if not self._nested_try_can_be_lowered_in_zero_cost_try_body(
                    nested,
                    current_func,
                    visiting,
                    clean_callable_names=clean_callable_names,
                    clean_callable_list_names=clean_callable_list_names,
                    clean_callable_dict_names=clean_callable_dict_names,
                    clean_callable_set_names=clean_callable_set_names,
                    clean_callable_tuple_names=clean_callable_tuple_names,
                    clean_callable_array_names=clean_callable_array_names,
                    clean_callable_list_iterator_names=clean_callable_list_iterator_names,
                    clean_callable_set_iterator_names=clean_callable_set_iterator_names,
                    clean_callable_tuple_iterator_names=clean_callable_tuple_iterator_names,
                    clean_callable_array_iterator_names=clean_callable_array_iterator_names,
                    clean_callable_dict_view_iterator_names=clean_callable_dict_view_iterator_names,
                    legacy_callable_boundary_names=legacy_callable_boundary_names,
                ):
                    return False
                continue
            if isinstance(nested, (HirBreak, HirContinue)):
                continue
            if isinstance(nested, HirVarDecl) and not self._var_decl_supports_zero_cost_fast_path(
                nested,
                current_func,
                clean_callable_names=clean_callable_names,
                clean_callable_list_names=clean_callable_list_names,
                clean_callable_dict_names=clean_callable_dict_names,
                clean_callable_set_names=clean_callable_set_names,
                clean_callable_tuple_names=clean_callable_tuple_names,
                clean_callable_array_names=clean_callable_array_names,
                clean_callable_list_iterator_names=clean_callable_list_iterator_names,
                clean_callable_set_iterator_names=clean_callable_set_iterator_names,
                clean_callable_tuple_iterator_names=clean_callable_tuple_iterator_names,
                clean_callable_array_iterator_names=clean_callable_array_iterator_names,
                clean_callable_dict_view_iterator_names=clean_callable_dict_view_iterator_names,
                legacy_callable_boundary_names=legacy_callable_boundary_names,
            ):
                return False
            if isinstance(nested, HirDel) and not self._del_stmt_supports_zero_cost_fast_path(nested):
                return False
            if self._stmt_has_unwind_call_with_cleanup_temporary(nested, current_func, visiting):
                return False
            if self._stmt_uses_dynamic_exception_abi_call(
                nested,
                clean_callable_names=clean_callable_names,
                clean_callable_list_names=clean_callable_list_names,
                clean_callable_dict_names=clean_callable_dict_names,
                clean_callable_set_names=clean_callable_set_names,
                clean_callable_tuple_names=clean_callable_tuple_names,
                clean_callable_list_iterator_names=clean_callable_list_iterator_names,
                clean_callable_set_iterator_names=clean_callable_set_iterator_names,
                clean_callable_tuple_iterator_names=clean_callable_tuple_iterator_names,
                clean_callable_dict_view_iterator_names=clean_callable_dict_view_iterator_names,
                legacy_callable_boundary_names=legacy_callable_boundary_names,
                allow_clean_vref_dispatch=True,
            ):
                return False
            self._update_clean_callable_context_from_stmt(
                nested,
                clean_callable_names,
                clean_callable_list_names=clean_callable_list_names,
                clean_callable_dict_names=clean_callable_dict_names,
                clean_callable_set_names=clean_callable_set_names,
                clean_callable_tuple_names=clean_callable_tuple_names,
                clean_callable_list_iterator_names=clean_callable_list_iterator_names,
                clean_callable_set_iterator_names=clean_callable_set_iterator_names,
                clean_callable_tuple_iterator_names=clean_callable_tuple_iterator_names,
                clean_callable_dict_view_iterator_names=clean_callable_dict_view_iterator_names,
            )
            self._update_legacy_callable_boundary_context_from_stmt(nested, legacy_callable_boundary_names)
        for caught_name, as_name, body in stmt.except_clauses:
            if caught_name not in BUILTIN_EXCEPTIONS and caught_name not in getattr(self, "_class_fields", {}):
                return False
            if self._zero_cost_catch_binding_needs_dynamic_payload(caught_name, as_name, body, thrown_names):
                return False
            record_view_aliases = (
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
            clean_callable_names = set(base_clean_callable_names)
            clean_callable_list_names = set(base_clean_callable_list_names)
            clean_callable_dict_names = set(base_clean_callable_dict_names)
            clean_callable_set_names = set(base_clean_callable_set_names)
            clean_callable_tuple_names = set(base_clean_callable_tuple_names)
            clean_callable_array_names = set(base_clean_callable_array_names)
            clean_callable_list_iterator_names = set(base_clean_callable_list_iterator_names)
            clean_callable_set_iterator_names = set(base_clean_callable_set_iterator_names)
            clean_callable_tuple_iterator_names = set(base_clean_callable_tuple_iterator_names)
            clean_callable_array_iterator_names = set(base_clean_callable_array_iterator_names)
            clean_callable_dict_view_iterator_names = set(base_clean_callable_dict_view_iterator_names)
            legacy_callable_boundary_names = set(base_legacy_callable_boundary_names)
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
                clean_callable_set_names=clean_callable_set_names,
                clean_callable_tuple_names=clean_callable_tuple_names,
                clean_callable_array_names=clean_callable_array_names,
                clean_callable_list_iterator_names=clean_callable_list_iterator_names,
                clean_callable_set_iterator_names=clean_callable_set_iterator_names,
                clean_callable_tuple_iterator_names=clean_callable_tuple_iterator_names,
                clean_callable_array_iterator_names=clean_callable_array_iterator_names,
                clean_callable_dict_view_iterator_names=clean_callable_dict_view_iterator_names,
                legacy_callable_boundary_names=legacy_callable_boundary_names,
            ):
                return False
        return True

    def _except_clauses_include_base_exception_catch(self, except_clauses) -> bool:
        return any(caught_name == "BaseException" for caught_name, _, _ in except_clauses)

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
        clean_callable_set_names: set[str],
        clean_callable_tuple_names: set[str],
        clean_callable_array_names: set[str],
        clean_callable_list_iterator_names: set[str],
        clean_callable_set_iterator_names: set[str],
        clean_callable_tuple_iterator_names: set[str],
        clean_callable_array_iterator_names: set[str],
        clean_callable_dict_view_iterator_names: set[str],
        legacy_callable_boundary_names: set[str] | None = None,
    ) -> bool:
        legacy_callable_boundary_names = legacy_callable_boundary_names or set()
        for nested in body:
            if isinstance(nested, HirFor):
                clean_callable_names.update(
                    self._clean_callable_targets_from_list_loop(
                        nested,
                        clean_callable_list_names,
                        clean_callable_tuple_names,
                        clean_callable_dict_names,
                    )
                )
                clean_callable_list_names.update(
                    self._clean_callable_list_targets_from_list_loop(
                        nested,
                        clean_callable_list_names,
                        clean_callable_tuple_names,
                        clean_callable_dict_names,
                    )
                )
                clean_callable_dict_names.update(
                    self._clean_callable_dict_targets_from_list_loop(
                        nested,
                        clean_callable_list_names,
                        clean_callable_tuple_names,
                        clean_callable_dict_names,
                    )
                )
                clean_callable_names.update(
                    self._clean_callable_targets_from_dict_view_loop(nested, clean_callable_dict_names)
                )
                clean_callable_list_names.update(
                    self._clean_callable_list_targets_from_dict_view_loop(nested, clean_callable_dict_names)
                )
                clean_callable_dict_names.update(
                    self._clean_callable_dict_targets_from_dict_view_loop(nested, clean_callable_dict_names)
                )
                clean_callable_tuple_names.update(
                    self._clean_callable_tuple_targets_from_dict_items_loop(nested, clean_callable_dict_names)
                )
                clean_callable_names.update(
                    self._clean_callable_targets_from_tuple_loop(nested, clean_callable_tuple_names)
                )
                clean_callable_names.update(
                    self._clean_callable_targets_from_array_loop(nested, clean_callable_array_names)
                )
                clean_callable_names.update(
                    self._clean_callable_targets_from_list_iterator_loop(nested, clean_callable_list_iterator_names)
                )
                clean_callable_names.update(
                    self._clean_callable_targets_from_set_iterator_loop(nested, clean_callable_set_iterator_names)
                )
                clean_callable_list_names.update(
                    self._clean_callable_list_targets_from_list_iterator_loop(
                        nested,
                        clean_callable_list_iterator_names,
                    )
                )
                clean_callable_dict_names.update(
                    self._clean_callable_dict_targets_from_list_iterator_loop(
                        nested,
                        clean_callable_list_iterator_names,
                    )
                )
                clean_callable_names.update(
                    self._clean_callable_targets_from_tuple_iterator_loop(
                        nested,
                        clean_callable_tuple_names,
                        clean_callable_tuple_iterator_names,
                    )
                )
                clean_callable_names.update(
                    self._clean_callable_targets_from_array_iterator_loop(
                        nested,
                        clean_callable_array_names,
                        clean_callable_array_iterator_names,
                    )
                )
                clean_callable_names.update(
                    self._clean_callable_targets_from_dict_view_iterator_loop(
                        nested,
                        clean_callable_dict_names,
                        clean_callable_dict_view_iterator_names,
                    )
                )
                clean_callable_list_names.update(
                    self._clean_callable_list_targets_from_dict_view_iterator_loop(
                        nested,
                        clean_callable_dict_names,
                        clean_callable_dict_view_iterator_names,
                    )
                )
                clean_callable_dict_names.update(
                    self._clean_callable_dict_targets_from_dict_view_iterator_loop(
                        nested,
                        clean_callable_dict_names,
                        clean_callable_dict_view_iterator_names,
                    )
                )
                clean_callable_tuple_names.update(
                    self._clean_callable_tuple_targets_from_dict_items_iterator_loop(
                        nested,
                        clean_callable_dict_names,
                        clean_callable_dict_view_iterator_names,
                    )
                )
                if not self._zero_cost_catch_body_supports_fast_path(
                    nested.body,
                    caught_name=caught_name,
                    as_name=as_name,
                    thrown_names=thrown_names,
                    record_view_aliases=record_view_aliases,
                    current_func=current_func,
                    visiting=visiting,
                    clean_callable_names=set(clean_callable_names),
                    clean_callable_list_names=set(clean_callable_list_names),
                    clean_callable_dict_names=set(clean_callable_dict_names),
                    clean_callable_set_names=set(clean_callable_set_names),
                    clean_callable_tuple_names=set(clean_callable_tuple_names),
                    clean_callable_array_names=set(clean_callable_array_names),
                    clean_callable_list_iterator_names=set(clean_callable_list_iterator_names),
                    clean_callable_set_iterator_names=set(clean_callable_set_iterator_names),
                    clean_callable_tuple_iterator_names=set(clean_callable_tuple_iterator_names),
                    clean_callable_array_iterator_names=set(clean_callable_array_iterator_names),
                    clean_callable_dict_view_iterator_names=set(clean_callable_dict_view_iterator_names),
                    legacy_callable_boundary_names=set(legacy_callable_boundary_names),
                ):
                    return False
            if isinstance(nested, HirWhile):
                if not self._zero_cost_catch_body_supports_fast_path(
                    nested.body,
                    caught_name=caught_name,
                    as_name=as_name,
                    thrown_names=thrown_names,
                    record_view_aliases=record_view_aliases,
                    current_func=current_func,
                    visiting=visiting,
                    clean_callable_names=set(clean_callable_names),
                    clean_callable_list_names=set(clean_callable_list_names),
                    clean_callable_dict_names=set(clean_callable_dict_names),
                    clean_callable_set_names=set(clean_callable_set_names),
                    clean_callable_tuple_names=set(clean_callable_tuple_names),
                    clean_callable_array_names=set(clean_callable_array_names),
                    clean_callable_list_iterator_names=set(clean_callable_list_iterator_names),
                    clean_callable_set_iterator_names=set(clean_callable_set_iterator_names),
                    clean_callable_tuple_iterator_names=set(clean_callable_tuple_iterator_names),
                    clean_callable_array_iterator_names=set(clean_callable_array_iterator_names),
                    clean_callable_dict_view_iterator_names=set(clean_callable_dict_view_iterator_names),
                    legacy_callable_boundary_names=set(legacy_callable_boundary_names),
                ):
                    return False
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
                    clean_callable_set_names=clean_callable_set_names,
                    clean_callable_tuple_names=clean_callable_tuple_names,
                    clean_callable_array_names=clean_callable_array_names,
                    clean_callable_list_iterator_names=clean_callable_list_iterator_names,
                    clean_callable_set_iterator_names=clean_callable_set_iterator_names,
                    clean_callable_tuple_iterator_names=clean_callable_tuple_iterator_names,
                    clean_callable_array_iterator_names=clean_callable_array_iterator_names,
                    clean_callable_dict_view_iterator_names=clean_callable_dict_view_iterator_names,
                    legacy_callable_boundary_names=legacy_callable_boundary_names,
                ):
                    return False
                incoming = {
                    "names": set(clean_callable_names),
                    "lists": set(clean_callable_list_names),
                    "dicts": set(clean_callable_dict_names),
                    "sets": set(clean_callable_set_names),
                    "tuples": set(clean_callable_tuple_names),
                    "arrays": set(clean_callable_array_names),
                    "list_iterators": set(clean_callable_list_iterator_names),
                    "set_iterators": set(clean_callable_set_iterator_names),
                    "tuple_iterators": set(clean_callable_tuple_iterator_names),
                    "array_iterators": set(clean_callable_array_iterator_names),
                    "dict_view_iterators": set(clean_callable_dict_view_iterator_names),
                    "legacy_callable_boundary": set(legacy_callable_boundary_names),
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
                    clean_callable_set_names=then_context["sets"],
                    clean_callable_tuple_names=then_context["tuples"],
                    clean_callable_array_names=then_context["arrays"],
                    clean_callable_list_iterator_names=then_context["list_iterators"],
                    clean_callable_set_iterator_names=then_context["set_iterators"],
                    clean_callable_tuple_iterator_names=then_context["tuple_iterators"],
                    clean_callable_array_iterator_names=then_context["array_iterators"],
                    clean_callable_dict_view_iterator_names=then_context["dict_view_iterators"],
                    legacy_callable_boundary_names=then_context["legacy_callable_boundary"],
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
                        clean_callable_set_names=elif_context["sets"],
                        clean_callable_tuple_names=elif_context["tuples"],
                        clean_callable_array_names=elif_context["arrays"],
                        clean_callable_list_iterator_names=elif_context["list_iterators"],
                        clean_callable_set_iterator_names=elif_context["set_iterators"],
                        clean_callable_tuple_iterator_names=elif_context["tuple_iterators"],
                        clean_callable_array_iterator_names=elif_context["array_iterators"],
                        clean_callable_dict_view_iterator_names=elif_context["dict_view_iterators"],
                        legacy_callable_boundary_names=elif_context["legacy_callable_boundary"],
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
                        clean_callable_set_names=else_context["sets"],
                        clean_callable_tuple_names=else_context["tuples"],
                        clean_callable_array_names=else_context["arrays"],
                        clean_callable_list_iterator_names=else_context["list_iterators"],
                        clean_callable_set_iterator_names=else_context["set_iterators"],
                        clean_callable_tuple_iterator_names=else_context["tuple_iterators"],
                        clean_callable_array_iterator_names=else_context["array_iterators"],
                        clean_callable_dict_view_iterator_names=else_context["dict_view_iterators"],
                        legacy_callable_boundary_names=else_context["legacy_callable_boundary"],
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
                clean_callable_set_names.clear()
                clean_callable_set_names.update(set.intersection(*(branch["sets"] for branch in branch_sets)))
                clean_callable_tuple_names.clear()
                clean_callable_tuple_names.update(set.intersection(*(branch["tuples"] for branch in branch_sets)))
                clean_callable_array_names.clear()
                clean_callable_array_names.update(set.intersection(*(branch["arrays"] for branch in branch_sets)))
                clean_callable_list_iterator_names.clear()
                clean_callable_list_iterator_names.update(
                    set.intersection(*(branch["list_iterators"] for branch in branch_sets))
                )
                clean_callable_set_iterator_names.clear()
                clean_callable_set_iterator_names.update(
                    set.intersection(*(branch["set_iterators"] for branch in branch_sets))
                )
                clean_callable_tuple_iterator_names.clear()
                clean_callable_tuple_iterator_names.update(
                    set.intersection(*(branch["tuple_iterators"] for branch in branch_sets))
                )
                clean_callable_array_iterator_names.clear()
                clean_callable_array_iterator_names.update(
                    set.intersection(*(branch["array_iterators"] for branch in branch_sets))
                )
                clean_callable_dict_view_iterator_names.clear()
                clean_callable_dict_view_iterator_names.update(
                    set.intersection(*(branch["dict_view_iterators"] for branch in branch_sets))
                )
                legacy_callable_boundary_names.clear()
                legacy_callable_boundary_names.update(
                    set.intersection(*(branch["legacy_callable_boundary"] for branch in branch_sets))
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
                    clean_callable_set_names=clean_callable_set_names,
                    clean_callable_tuple_names=clean_callable_tuple_names,
                    clean_callable_array_names=clean_callable_array_names,
                    clean_callable_list_iterator_names=clean_callable_list_iterator_names,
                    clean_callable_set_iterator_names=clean_callable_set_iterator_names,
                    clean_callable_tuple_iterator_names=clean_callable_tuple_iterator_names,
                    clean_callable_array_iterator_names=clean_callable_array_iterator_names,
                    clean_callable_dict_view_iterator_names=clean_callable_dict_view_iterator_names,
                    legacy_callable_boundary_names=legacy_callable_boundary_names,
                ):
                    return False
                for case in nested.cases:
                    case_names = set(clean_callable_names)
                    case_list_names = set(clean_callable_list_names)
                    case_dict_names = set(clean_callable_dict_names)
                    case_set_names = set(clean_callable_set_names)
                    case_tuple_names = set(clean_callable_tuple_names)
                    case_array_names = set(clean_callable_array_names)
                    case_list_iterator_names = set(clean_callable_list_iterator_names)
                    case_set_iterator_names = set(clean_callable_set_iterator_names)
                    case_tuple_iterator_names = set(clean_callable_tuple_iterator_names)
                    case_array_iterator_names = set(clean_callable_array_iterator_names)
                    case_dict_view_iterator_names = set(clean_callable_dict_view_iterator_names)
                    case_legacy_callable_boundary_names = set(legacy_callable_boundary_names)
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
                        clean_callable_set_names=case_set_names,
                        clean_callable_tuple_names=case_tuple_names,
                        clean_callable_array_names=case_array_names,
                        clean_callable_list_iterator_names=case_list_iterator_names,
                        clean_callable_set_iterator_names=case_set_iterator_names,
                        clean_callable_tuple_iterator_names=case_tuple_iterator_names,
                        clean_callable_array_iterator_names=case_array_iterator_names,
                        clean_callable_dict_view_iterator_names=case_dict_view_iterator_names,
                        legacy_callable_boundary_names=case_legacy_callable_boundary_names,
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
                clean_callable_set_names=clean_callable_set_names,
                clean_callable_tuple_names=clean_callable_tuple_names,
                clean_callable_array_names=clean_callable_array_names,
                clean_callable_list_iterator_names=clean_callable_list_iterator_names,
                clean_callable_set_iterator_names=clean_callable_set_iterator_names,
                clean_callable_tuple_iterator_names=clean_callable_tuple_iterator_names,
                clean_callable_array_iterator_names=clean_callable_array_iterator_names,
                clean_callable_dict_view_iterator_names=clean_callable_dict_view_iterator_names,
                legacy_callable_boundary_names=legacy_callable_boundary_names,
            ):
                return False
            self._update_clean_callable_context_from_stmt(
                nested,
                clean_callable_names,
                clean_callable_list_names=clean_callable_list_names,
                clean_callable_dict_names=clean_callable_dict_names,
                clean_callable_set_names=clean_callable_set_names,
                clean_callable_tuple_names=clean_callable_tuple_names,
                clean_callable_array_names=clean_callable_array_names,
                clean_callable_list_iterator_names=clean_callable_list_iterator_names,
                clean_callable_set_iterator_names=clean_callable_set_iterator_names,
                clean_callable_tuple_iterator_names=clean_callable_tuple_iterator_names,
                clean_callable_array_iterator_names=clean_callable_array_iterator_names,
                clean_callable_dict_view_iterator_names=clean_callable_dict_view_iterator_names,
            )
            self._update_legacy_callable_boundary_context_from_stmt(nested, legacy_callable_boundary_names)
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
        clean_callable_set_names: set[str],
        clean_callable_tuple_names: set[str],
        clean_callable_array_names: set[str],
        clean_callable_list_iterator_names: set[str],
        clean_callable_set_iterator_names: set[str],
        clean_callable_tuple_iterator_names: set[str],
        clean_callable_array_iterator_names: set[str],
        clean_callable_dict_view_iterator_names: set[str],
        legacy_callable_boundary_names: set[str] | None = None,
    ) -> bool:
        legacy_callable_boundary_names = legacy_callable_boundary_names or set()
        if self._stmt_mutates_user_exception_payload_ref(
            nested,
            caught_name,
            as_name,
            record_view_aliases,
            body,
        ):
            return False
        if self._stmt_stores_user_exception_payload_ref_to_persistent_storage(
            nested,
            caught_name,
            as_name,
            record_view_aliases,
            body,
        ):
            return False
        if self._stmt_passes_user_exception_payload_ref_to_call(
            nested,
            caught_name,
            as_name,
            record_view_aliases,
            body,
        ):
            return False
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
                clean_callable_names=clean_callable_names,
                clean_callable_list_names=clean_callable_list_names,
                clean_callable_dict_names=clean_callable_dict_names,
                clean_callable_set_names=clean_callable_set_names,
                clean_callable_tuple_names=clean_callable_tuple_names,
                clean_callable_array_names=clean_callable_array_names,
                clean_callable_list_iterator_names=clean_callable_list_iterator_names,
                clean_callable_set_iterator_names=clean_callable_set_iterator_names,
                clean_callable_tuple_iterator_names=clean_callable_tuple_iterator_names,
                clean_callable_array_iterator_names=clean_callable_array_iterator_names,
                clean_callable_dict_view_iterator_names=clean_callable_dict_view_iterator_names,
                legacy_callable_boundary_names=legacy_callable_boundary_names,
            )
        if isinstance(nested, HirReturn):
            if self._return_escapes_user_exception_payload_ref(
                nested,
                caught_name,
                as_name,
                record_view_aliases,
                body,
            ):
                return False
            if self._stmt_uses_dynamic_exception_abi_call(
                nested,
                clean_callable_names=clean_callable_names,
                clean_callable_list_names=clean_callable_list_names,
                clean_callable_dict_names=clean_callable_dict_names,
                clean_callable_set_names=clean_callable_set_names,
                clean_callable_tuple_names=clean_callable_tuple_names,
                clean_callable_array_names=clean_callable_array_names,
                clean_callable_list_iterator_names=clean_callable_list_iterator_names,
                clean_callable_set_iterator_names=clean_callable_set_iterator_names,
                clean_callable_tuple_iterator_names=clean_callable_tuple_iterator_names,
                clean_callable_array_iterator_names=clean_callable_array_iterator_names,
                clean_callable_dict_view_iterator_names=clean_callable_dict_view_iterator_names,
                legacy_callable_boundary_names=legacy_callable_boundary_names,
                allow_clean_vref_dispatch=True,
            ):
                return False
            if current_func is not None and self._stmt_calls_explicit_exception_abi_function(
                nested,
                current_func,
                clean_callable_names=clean_callable_names,
                clean_callable_list_names=clean_callable_list_names,
                clean_callable_dict_names=clean_callable_dict_names,
                clean_callable_set_names=clean_callable_set_names,
                clean_callable_tuple_names=clean_callable_tuple_names,
                clean_callable_array_names=clean_callable_array_names,
                clean_callable_list_iterator_names=clean_callable_list_iterator_names,
                clean_callable_set_iterator_names=clean_callable_set_iterator_names,
                clean_callable_tuple_iterator_names=clean_callable_tuple_iterator_names,
                clean_callable_array_iterator_names=clean_callable_array_iterator_names,
                clean_callable_dict_view_iterator_names=clean_callable_dict_view_iterator_names,
                legacy_callable_boundary_names=legacy_callable_boundary_names,
            ):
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
        if isinstance(nested, HirDel) and not self._del_stmt_supports_zero_cost_fast_path(nested):
            return False
        if isinstance(nested, HirVarDecl):
            record_view_names = {as_name, *record_view_aliases} if as_name else set()
            if not (
                record_view_names
                and nested.initializer is not None
                and self._expr_is_exception_record_container_aggregate_literal(
                    nested.initializer,
                    record_view_names,
                )
            ) and not self._zero_cost_catch_var_decl_supports_fast_path(
                nested,
                clean_callable_names=clean_callable_names,
                clean_callable_list_names=clean_callable_list_names,
                clean_callable_dict_names=clean_callable_dict_names,
                clean_callable_set_names=clean_callable_set_names,
                clean_callable_tuple_names=clean_callable_tuple_names,
                clean_callable_array_names=clean_callable_array_names,
                clean_callable_list_iterator_names=clean_callable_list_iterator_names,
                clean_callable_set_iterator_names=clean_callable_set_iterator_names,
                clean_callable_tuple_iterator_names=clean_callable_tuple_iterator_names,
                clean_callable_array_iterator_names=clean_callable_array_iterator_names,
                clean_callable_dict_view_iterator_names=clean_callable_dict_view_iterator_names,
                legacy_callable_boundary_names=legacy_callable_boundary_names,
            ):
                return False
        if self._stmt_has_unwind_call_with_cleanup_temporary(nested, current_func, visiting):
            return False
        if self._stmt_uses_dynamic_exception_abi_call(
            nested,
            clean_callable_names=clean_callable_names,
            clean_callable_list_names=clean_callable_list_names,
            clean_callable_dict_names=clean_callable_dict_names,
            clean_callable_set_names=clean_callable_set_names,
            clean_callable_tuple_names=clean_callable_tuple_names,
            clean_callable_array_names=clean_callable_array_names,
            clean_callable_list_iterator_names=clean_callable_list_iterator_names,
            clean_callable_set_iterator_names=clean_callable_set_iterator_names,
            clean_callable_tuple_iterator_names=clean_callable_tuple_iterator_names,
            clean_callable_array_iterator_names=clean_callable_array_iterator_names,
            clean_callable_dict_view_iterator_names=clean_callable_dict_view_iterator_names,
            legacy_callable_boundary_names=legacy_callable_boundary_names,
            allow_clean_vref_dispatch=True,
        ):
            return False
        if self._stmt_calls_explicit_exception_abi_function(
            nested,
            current_func,
            clean_callable_names=clean_callable_names,
            clean_callable_list_names=clean_callable_list_names,
            clean_callable_dict_names=clean_callable_dict_names,
            clean_callable_set_names=clean_callable_set_names,
            clean_callable_tuple_names=clean_callable_tuple_names,
            clean_callable_array_names=clean_callable_array_names,
            clean_callable_list_iterator_names=clean_callable_list_iterator_names,
            clean_callable_set_iterator_names=clean_callable_set_iterator_names,
            clean_callable_tuple_iterator_names=clean_callable_tuple_iterator_names,
            clean_callable_array_iterator_names=clean_callable_array_iterator_names,
            clean_callable_dict_view_iterator_names=clean_callable_dict_view_iterator_names,
            legacy_callable_boundary_names=legacy_callable_boundary_names,
        ):
            return False
        return True

    def _zero_cost_catch_var_decl_supports_fast_path(
        self,
        stmt: HirVarDecl,
        *,
        clean_callable_names: set[str],
        clean_callable_list_names: set[str],
        clean_callable_dict_names: set[str],
        clean_callable_set_names: set[str],
        clean_callable_tuple_names: set[str],
        clean_callable_array_names: set[str],
        clean_callable_list_iterator_names: set[str],
        clean_callable_set_iterator_names: set[str],
        clean_callable_tuple_iterator_names: set[str],
        clean_callable_array_iterator_names: set[str],
        clean_callable_dict_view_iterator_names: set[str],
        legacy_callable_boundary_names: set[str] | None = None,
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
                clean_list_names=clean_callable_list_names,
                clean_dict_names=clean_callable_dict_names,
                clean_tuple_names=clean_callable_tuple_names,
            )
            or self._set_decl_uses_clean_callable_storage(
                stmt,
                clean_callable_names,
                clean_callable_set_names,
            )
            or self._tuple_decl_uses_clean_callable_storage(
                stmt,
                clean_callable_names,
                clean_callable_tuple_names,
            )
            or self._array_decl_uses_clean_callable_storage(
                stmt,
                clean_callable_names,
                clean_callable_array_names,
            )
            or self._list_iterator_decl_uses_clean_callable_storage(
                stmt,
                clean_callable_list_names,
                clean_callable_list_iterator_names,
                clean_callable_dict_names,
                clean_callable_tuple_names,
            )
            or self._set_iterator_decl_uses_clean_callable_storage(
                stmt,
                clean_callable_set_names,
                clean_callable_set_iterator_names,
            )
            or self._tuple_iterator_decl_uses_clean_callable_storage(
                stmt,
                clean_callable_tuple_names,
                clean_callable_tuple_iterator_names,
            )
            or self._array_iterator_decl_uses_clean_callable_storage(
                stmt,
                clean_callable_array_names,
                clean_callable_array_iterator_names,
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
        clean_callable_names: set[str] | None = None,
        clean_callable_list_names: set[str] | None = None,
        clean_callable_dict_names: set[str] | None = None,
        clean_callable_set_names: set[str] | None = None,
        clean_callable_tuple_names: set[str] | None = None,
        clean_callable_array_names: set[str] | None = None,
        clean_callable_list_iterator_names: set[str] | None = None,
        clean_callable_set_iterator_names: set[str] | None = None,
        clean_callable_tuple_iterator_names: set[str] | None = None,
        clean_callable_array_iterator_names: set[str] | None = None,
        clean_callable_dict_view_iterator_names: set[str] | None = None,
        legacy_callable_boundary_names: set[str] | None = None,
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
            clean_callable_names=clean_callable_names,
            clean_callable_list_names=clean_callable_list_names,
            clean_callable_dict_names=clean_callable_dict_names,
            clean_callable_set_names=clean_callable_set_names,
            clean_callable_tuple_names=clean_callable_tuple_names,
            clean_callable_array_names=clean_callable_array_names,
            clean_callable_list_iterator_names=clean_callable_list_iterator_names,
            clean_callable_set_iterator_names=clean_callable_set_iterator_names,
            clean_callable_tuple_iterator_names=clean_callable_tuple_iterator_names,
            clean_callable_array_iterator_names=clean_callable_array_iterator_names,
            clean_callable_dict_view_iterator_names=clean_callable_dict_view_iterator_names,
            legacy_callable_boundary_names=legacy_callable_boundary_names,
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
                targets = self._call_target_functions(node)
                if not targets:
                    continue
                for resolved in targets:
                    if current_func is not None and resolved is current_func:
                        return True
                    if not self._function_may_unwind_in_zero_cost_context(resolved, visiting):
                        continue
                    args = list(getattr(node, "args", []) or [])
                    kwargs = getattr(node, "kwargs", None) or {}
                    args.extend(kwargs.values())
                    if (
                        any(self._expr_creates_cleanup_temporary(arg) for arg in args)
                        and not self._unwind_call_with_cleanup_temporary_is_supported(node, resolved, current_func)
                    ):
                        return True
        return False

    def _unwind_call_with_cleanup_temporary_is_supported(
        self,
        call: HirCall,
        resolved: HirFunction,
        current_func: HirFunction | None,
    ) -> bool:
        if current_func is not None and resolved is current_func:
            return False
        supports_zero_cost = getattr(self, "_function_supports_zero_cost_fast_path", lambda _: False)
        is_unsupported_boundary = getattr(self, "_function_is_unsupported_exception_abi_boundary", lambda _: False)
        if is_unsupported_boundary(resolved):
            return False
        return supports_zero_cost(resolved)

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
        if not self._thrown_names_may_include_user_payload(caught_name, thrown_names):
            return False
        if use_kind is _ExceptBindingUseKind.ZERO_COST_RECORD_VIEW:
            return False
        if use_kind is _ExceptBindingUseKind.PAYLOAD_FIELD:
            return False
        return self._thrown_names_may_include_user_payload(caught_name, thrown_names)

    def _zero_cost_payload_field_allowed_for_catch_binding(
        self,
        caught_name: str | None,
        as_name: str | None,
        body,
        thrown_names: set[str] | None,
    ) -> bool:
        if self._zero_cost_payload_field_has_unique_user_exception(caught_name, thrown_names):
            return True
        if not as_name:
            return False
        return self._except_binding_payload_field_uses_are_type_guarded(
            as_name,
            body,
            thrown_names,
        )

    def _caught_name_can_match_user_exception(self, caught_name: str | None) -> bool:
        if caught_name is None:
            return True
        if caught_name in getattr(self, "_class_fields", {}):
            return True
        return caught_name in BUILTIN_EXCEPTIONS and exception_matches("Exception", caught_name)

    def _thrown_names_have_unknown_user_payload(
        self,
        caught_name: str | None,
        thrown_names: set[str] | None,
    ) -> bool:
        return (
            thrown_names is None
            or "BaseException" in thrown_names
        ) and self._caught_name_can_match_user_exception(caught_name)

    def _thrown_names_may_include_user_payload(
        self,
        caught_name: str | None,
        thrown_names: set[str] | None,
    ) -> bool:
        if self._thrown_names_have_unknown_user_payload(caught_name, thrown_names):
            return True
        return any(
            self._exception_class_matches(exact_name, caught_name)
            for exact_name in (thrown_names or set())
            if exact_name in getattr(self, "_class_fields", {})
        )

    def _zero_cost_payload_field_has_unique_user_exception(
        self,
        caught_name: str | None,
        thrown_names: set[str] | None,
    ) -> bool:
        if self._thrown_names_have_unknown_user_payload(caught_name, thrown_names):
            return False
        matching_user_exceptions = [
            exact_name
            for exact_name in (thrown_names or set())
            if exact_name in getattr(self, "_class_fields", {})
            and self._exception_class_matches(exact_name, caught_name)
        ]
        return len(matching_user_exceptions) <= 1

    def _except_binding_payload_field_uses_are_type_guarded(
        self,
        name: str,
        body,
        thrown_names: set[str] | None,
    ) -> bool:
        if self._thrown_names_have_unknown_user_payload(None, thrown_names):
            return False
        aliases = self._except_binding_alias_closure(name, body)
        record_names = {name, *aliases}
        ok, _has_payload, _terminates = self._statements_payload_field_uses_are_type_guarded(
            body,
            name,
            aliases,
            record_names,
            container_names=set(),
            guarded_classes=set(),
        )
        return ok

    def _except_binding_alias_closure(self, name: str, body) -> set[str]:
        alias_sources, _invalid_aliases = self._except_binding_record_view_alias_sources(name, body)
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
                return aliases

    def _statements_payload_field_uses_are_type_guarded(
        self,
        statements,
        name: str,
        aliases: set[str],
        record_names: set[str],
        container_names: set[str],
        guarded_classes: set[str],
    ) -> tuple[bool, bool, bool]:
        has_payload = False
        for stmt in statements:
            ok, stmt_has_payload, stmt_terminates = self._stmt_payload_field_uses_are_type_guarded(
                stmt,
                name,
                aliases,
                record_names,
                container_names,
                guarded_classes,
            )
            if not ok:
                return False, has_payload or stmt_has_payload, False
            has_payload = has_payload or stmt_has_payload
            if stmt_terminates:
                return True, has_payload, True
        return True, has_payload, False

    def _stmt_payload_field_uses_are_type_guarded(
        self,
        stmt,
        name: str,
        aliases: set[str],
        record_names: set[str],
        container_names: set[str],
        guarded_classes: set[str],
    ) -> tuple[bool, bool, bool]:
        if self._stmt_is_record_view_alias_binding(stmt, record_names):
            return True, False, False
        if self._stmt_is_record_view_container_alias_binding(stmt, record_names, container_names):
            return True, False, False
        if (
            isinstance(stmt, HirVarDecl)
            and not stmt.is_global
            and not stmt.is_nonlocal
            and stmt.initializer is not None
            and self._expr_is_exception_record_container_aggregate_literal(stmt.initializer, record_names)
        ):
            container_names.add(stmt.name)
            return True, False, False
        for container_name in tuple(container_names):
            if self._stmt_redefines_name(stmt, container_name):
                return False, False, False
        if isinstance(stmt, HirIf):
            return self._if_payload_field_uses_are_type_guarded(
                stmt,
                name,
                aliases,
                record_names,
                container_names,
                guarded_classes,
            )
        if isinstance(stmt, HirMatch):
            return self._match_payload_field_uses_are_type_guarded(
                stmt,
                name,
                aliases,
                record_names,
                container_names,
                guarded_classes,
            )
        if self._stmt_is_exception_record_view_reraise(stmt, record_names, container_names):
            return True, False, True

        has_payload = False
        for expr in self._stmt_expressions(stmt):
            use_kind = self._expr_except_binding_use_kind(name, expr, aliases)
            container_call_use_kind = self._expr_exception_record_container_view_call_use_kind(
                container_names,
                expr,
            )
            if use_kind is _ExceptBindingUseKind.DYNAMIC_PAYLOAD:
                return False, True, False
            if container_call_use_kind is _ExceptBindingUseKind.DYNAMIC_PAYLOAD:
                return False, True, False
            if self._expr_is_record_payload_none_check(
                record_names,
                expr,
                container_names=container_names,
            ):
                continue
            has_payload_field = (
                use_kind is _ExceptBindingUseKind.PAYLOAD_FIELD
                or container_call_use_kind is _ExceptBindingUseKind.PAYLOAD_FIELD
                or self._expr_contains_record_payload_field(
                    expr,
                    record_names,
                    container_names=container_names,
                )
            )
            if has_payload_field:
                if not guarded_classes:
                    return False, True, False
                if not self._expr_payload_field_uses_match_type_guard(
                    expr,
                    record_names,
                    guarded_classes,
                    container_names=container_names,
                ):
                    return False, True, False
                has_payload = True
        terminates = isinstance(stmt, (HirReturn, HirRaise, HirBreak, HirContinue))
        return True, has_payload, terminates

    def _stmt_is_exception_record_view_reraise(
        self,
        stmt,
        record_names: set[str],
        container_names: set[str] | None = None,
    ) -> bool:
        return (
            isinstance(stmt, HirRaise)
            and self._expr_is_exception_record_view_expr(stmt.expr, record_names, container_names)
        )

    def _if_payload_field_uses_are_type_guarded(
        self,
        stmt: HirIf,
        name: str,
        aliases: set[str],
        record_names: set[str],
        container_names: set[str],
        guarded_classes: set[str],
    ) -> tuple[bool, bool, bool]:
        branch_results: list[tuple[bool, bool, bool]] = []
        then_guards = guarded_classes | self._expr_exception_record_type_guard_classes(
            stmt.cond,
            record_names,
            container_names=container_names,
        )
        if self._expr_except_binding_use_kind(name, stmt.cond, aliases) is _ExceptBindingUseKind.DYNAMIC_PAYLOAD:
            return False, False, False
        branch_results.append(
            self._statements_payload_field_uses_are_type_guarded(
                stmt.then_body,
                name,
                aliases,
                record_names,
                set(container_names),
                then_guards,
            )
        )
        for cond, body in stmt.elif_clauses:
            elif_guards = guarded_classes | self._expr_exception_record_type_guard_classes(
                cond,
                record_names,
                container_names=container_names,
            )
            if self._expr_except_binding_use_kind(name, cond, aliases) is _ExceptBindingUseKind.DYNAMIC_PAYLOAD:
                return False, False, False
            branch_results.append(
                self._statements_payload_field_uses_are_type_guarded(
                    body,
                    name,
                    aliases,
                    record_names,
                    set(container_names),
                    elif_guards,
                )
            )
        branch_results.append(
            self._statements_payload_field_uses_are_type_guarded(
                stmt.else_body or [],
                name,
                aliases,
                record_names,
                set(container_names),
                guarded_classes,
            )
        )
        has_payload = any(result[1] for result in branch_results)
        if any(not result[0] for result in branch_results):
            return False, has_payload, False
        for ok, branch_has_payload, branch_terminates in branch_results:
            if ok and branch_has_payload and not branch_terminates:
                return False, has_payload, False
        all_terminate = bool(stmt.else_body) and all(result[2] for result in branch_results)
        return True, has_payload, all_terminate

    def _match_payload_field_uses_are_type_guarded(
        self,
        stmt: HirMatch,
        name: str,
        aliases: set[str],
        record_names: set[str],
        container_names: set[str],
        guarded_classes: set[str],
    ) -> tuple[bool, bool, bool]:
        if self._expr_except_binding_use_kind(name, stmt.subject, aliases) is _ExceptBindingUseKind.DYNAMIC_PAYLOAD:
            return False, False, False

        branch_results: list[tuple[bool, bool, bool]] = []
        has_guard = False
        has_unguarded_wildcard = False
        for case in stmt.cases:
            if case.kind not in {"wildcard", "literal"} or case.bind_name is not None:
                return False, False, False
            if (
                case.pattern_expr is not None
                and self._expr_except_binding_use_kind(name, case.pattern_expr, aliases)
                is _ExceptBindingUseKind.DYNAMIC_PAYLOAD
            ):
                return False, False, False
            case_guards = set(guarded_classes)
            if case.guard is not None:
                has_guard = True
                if self._expr_except_binding_use_kind(name, case.guard, aliases) is _ExceptBindingUseKind.DYNAMIC_PAYLOAD:
                    return False, False, False
                case_guards |= self._expr_exception_record_type_guard_classes(
                    case.guard,
                    record_names,
                    container_names=container_names,
                )
            elif case.kind == "wildcard":
                has_unguarded_wildcard = True
            branch_results.append(
                self._statements_payload_field_uses_are_type_guarded(
                    case.body,
                    name,
                    aliases,
                    record_names,
                    set(container_names),
                    case_guards,
                )
            )

        if not branch_results:
            return True, False, False
        has_payload = any(result[1] for result in branch_results)
        if any(not result[0] for result in branch_results):
            return False, has_payload, False
        for ok, branch_has_payload, branch_terminates in branch_results:
            if ok and branch_has_payload and not branch_terminates:
                return False, has_payload, False
        all_terminate = (
            (has_unguarded_wildcard and not has_guard)
            or self._zero_cost_match_has_exhaustive_bool_literal_cases(stmt)
        ) and all(result[2] for result in branch_results)
        return True, has_payload, all_terminate

    def _expr_exception_record_type_guard_classes(
        self,
        expr,
        record_names: set[str],
        *,
        container_names: set[str] | None = None,
    ) -> set[str]:
        if not isinstance(expr, HirExpression):
            return set()
        if isinstance(expr, HirIsinstance) and self._expr_is_exception_record_view_expr(
            expr.expr,
            record_names,
            container_names,
        ):
            class_name = self._hir_type_user_exception_class_name(expr.type)
            return {class_name} if class_name is not None else set()
        if isinstance(expr, HirBinOp) and expr.op == "==":
            class_name = self._type_expr_equality_record_guard_class(
                expr.left,
                expr.right,
                record_names,
                container_names,
            )
            if class_name is None:
                class_name = self._type_expr_equality_record_guard_class(
                    expr.right,
                    expr.left,
                    record_names,
                    container_names,
                )
            return {class_name} if class_name is not None else set()
        if isinstance(expr, HirBinOp) and expr.op == "and":
            return (
                self._expr_exception_record_type_guard_classes(
                    expr.left,
                    record_names,
                    container_names=container_names,
                )
                | self._expr_exception_record_type_guard_classes(
                    expr.right,
                    record_names,
                    container_names=container_names,
                )
            )
        return set()

    def _type_expr_equality_record_guard_class(
        self,
        lhs,
        rhs,
        record_names: set[str],
        container_names: set[str] | None = None,
    ) -> str | None:
        if not (
            isinstance(lhs, HirTypeExpr)
            and self._expr_is_exception_record_view_expr(lhs.expr, record_names, container_names)
            and isinstance(rhs, HirTypeExpr)
            and isinstance(rhs.expr, HirNameRef)
        ):
            return None
        class_name = rhs.expr.name
        if class_name in getattr(self, "_class_fields", {}):
            return class_name
        return None

    def _expr_payload_field_uses_match_type_guard(
        self,
        expr,
        record_names: set[str],
        guarded_classes: set[str],
        container_names: set[str] | None = None,
        visiting: set[tuple[int, str, tuple[str, ...]]] | None = None,
    ) -> bool:
        if not isinstance(expr, HirExpression):
            return True
        if visiting is None:
            visiting = set()
        if isinstance(expr, HirCall) and (
            self._expr_references_names(expr, record_names)
            or (
                container_names is not None
                and self._expr_references_names(expr, container_names)
            )
        ):
            return self._exception_record_call_payload_uses_match_type_guard(
                expr,
                record_names,
                guarded_classes,
                container_names=container_names,
                visiting=visiting,
            )
        if isinstance(expr, HirUnsafeCastExpr) and self._expr_is_record_payload_attr(
            record_names,
            expr.value,
            container_names=container_names,
        ):
            class_name = self._hir_type_user_exception_class_name(expr.target_type)
            return class_name in guarded_classes
        if self._expr_is_record_payload_attr(record_names, expr, container_names=container_names):
            return False
        return all(
            self._expr_payload_field_uses_match_type_guard(
                child,
                record_names,
                guarded_classes,
                container_names=container_names,
                visiting=visiting,
            )
            for child in direct_hir_children(expr)
            if isinstance(child, HirExpression)
        )

    def _exception_record_call_payload_uses_match_type_guard(
        self,
        expr: HirCall,
        record_names: set[str],
        guarded_classes: set[str],
        container_names: set[str] | None,
        visiting: set[tuple[int, str, tuple[str, ...]]],
    ) -> bool:
        if getattr(expr, "kw_unpack_args", None) or getattr(expr, "_runtime_kwarg_sources", None):
            return False
        targets = self._call_target_functions(expr)
        if not targets:
            return False
        for resolved in targets:
            if not self._exception_record_call_target_payload_uses_match_type_guard(
                expr,
                resolved,
                record_names,
                guarded_classes,
                container_names=container_names,
                visiting=visiting,
            ):
                return False
        return True

    def _exception_record_call_target_payload_uses_match_type_guard(
        self,
        expr: HirCall,
        resolved: HirFunction,
        record_names: set[str],
        guarded_classes: set[str],
        container_names: set[str] | None,
        visiting: set[tuple[int, str, tuple[str, ...]]],
    ) -> bool:
        params = [
            param for param in getattr(resolved, "params", [])
            if not getattr(param, "is_args", False) and not getattr(param, "is_kwargs", False)
        ]
        receiver_offset = (
            1
            if params and getattr(params[0], "name", None) == "self" and len(params) == len(expr.args) + 1
            else 0
        )
        saw_record_arg = False
        for index, arg in enumerate(expr.args):
            if not (
                self._expr_references_names(arg, record_names)
                or (
                    container_names is not None
                    and self._expr_references_names(arg, container_names)
                )
            ):
                continue
            if not self._expr_is_exception_record_view_expr(arg, record_names, container_names):
                return False
            param_index = index + receiver_offset
            if param_index >= len(params):
                return False
            if not self._exception_record_param_payload_uses_match_type_guard(
                resolved,
                params[param_index],
                guarded_classes,
                visiting=visiting,
            ):
                return False
            saw_record_arg = True
        for name, arg in (expr.kwargs or {}).items():
            if not (
                self._expr_references_names(arg, record_names)
                or (
                    container_names is not None
                    and self._expr_references_names(arg, container_names)
                )
            ):
                continue
            if not self._expr_is_exception_record_view_expr(arg, record_names, container_names):
                return False
            param = next((param for param in params if param.name == name), None)
            if param is None:
                return False
            if not self._exception_record_param_payload_uses_match_type_guard(
                resolved,
                param,
                guarded_classes,
                visiting=visiting,
            ):
                return False
            saw_record_arg = True
        return saw_record_arg

    def _exception_record_param_payload_uses_match_type_guard(
        self,
        func: HirFunction,
        param,
        guarded_classes: set[str],
        visiting: set[tuple[int, str, tuple[str, ...]]],
    ) -> bool:
        if not self._is_exception_record_type(param.type_annotation or getattr(param, "resolved_type", None)):
            return False
        key = (id(func), param.name, tuple(sorted(guarded_classes)))
        if key in visiting:
            return True
        visiting.add(key)
        try:
            aliases = self._except_binding_alias_closure(param.name, getattr(func, "body", []) or [])
            record_names = {param.name, *aliases}
            ok, _has_payload, _terminates = self._statements_payload_field_uses_are_type_guarded(
                getattr(func, "body", []) or [],
                param.name,
                aliases,
                record_names,
                container_names=set(),
                guarded_classes=guarded_classes,
            )
            return ok
        finally:
            visiting.remove(key)

    def _expr_is_exception_record_name(self, expr, record_names: set[str]) -> bool:
        return isinstance(expr, HirNameRef) and expr.name in record_names

    def _expr_is_exception_record_view_expr(
        self,
        expr,
        record_names: set[str],
        container_names: set[str] | None = None,
    ) -> bool:
        if self._expr_is_exception_record_name(expr, record_names):
            return True
        source_name = self._exception_record_identity_call_source_name(expr)
        if source_name in record_names:
            return True
        return bool(container_names) and any(
            self._expr_is_exception_record_container_literal_index_path(expr, container_name)
            for container_name in container_names
        )

    def _hir_type_user_exception_class_name(self, typ) -> str | None:
        if isinstance(typ, (HirRefType, HirCrefType)):
            return self._hir_type_user_exception_class_name(typ.inner)
        if isinstance(typ, HirUnresolvedType) and typ.name in getattr(self, "_class_fields", {}):
            return typ.name
        return None

    def _except_binding_use_kind(
        self,
        name: str,
        body,
        caught_name: str | None = None,
        thrown_names: set[str] | None = None,
    ) -> _ExceptBindingUseKind:
        payload_field_allowed = self._zero_cost_payload_field_allowed_for_catch_binding(
            caught_name,
            name,
            body,
            thrown_names,
        )
        record_view_aliases, ignored_invalid_aliases = self._except_binding_record_view_alias_info(
            name,
            body,
            payload_field_allowed=payload_field_allowed,
            direct_alias_payload_field_allowed=True,
        )
        use_kind = _ExceptBindingUseKind.UNUSED
        statements = list(self._walk_statements(body))
        record_view_container_names: set[str] = set()
        for index, stmt in enumerate(statements):
            for container_name in tuple(record_view_container_names):
                if self._stmt_redefines_name(stmt, container_name):
                    record_view_container_names.discard(container_name)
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
            if self._stmt_is_record_view_container_alias_binding(
                stmt,
                record_view_aliases,
                record_view_container_names,
            ):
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
            if self._stmt_is_safe_exception_record_container_view_literal(
                stmt,
                {name, *record_view_aliases},
                statements[index + 1:],
                payload_field_allowed=payload_field_allowed,
                direct_container_payload_field_allowed=True,
            ):
                use_kind = self._merge_except_binding_use_kinds(
                    use_kind,
                    _ExceptBindingUseKind.ZERO_COST_RECORD_VIEW,
                )
                record_view_container_names.add(stmt.name)
                continue
            if self._stmt_is_record_view_alias_safe_control_flow(
                stmt,
                name,
                record_view_aliases,
                ignored_invalid_aliases,
                payload_field_allowed=payload_field_allowed,
                direct_alias_payload_field_allowed=True,
            ):
                use_kind = self._merge_except_binding_use_kinds(
                    use_kind,
                    _ExceptBindingUseKind.ZERO_COST_RECORD_VIEW,
                )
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
        direct_alias_payload_field_allowed: bool = False,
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
                        direct_alias_payload_field_allowed=direct_alias_payload_field_allowed,
                    )
                    else (set(), aliases | invalid_aliases)
                )

    def _except_binding_record_view_alias_sources(self, name: str, body) -> tuple[dict[str, str], set[str]]:
        sources: dict[str, str] = {}
        invalid: set[str] = set()
        known_names = {name}
        container_names: set[str] = set()
        for stmt in self._walk_statements(body):
            for container_name in tuple(container_names):
                if self._stmt_redefines_name(stmt, container_name):
                    container_names.discard(container_name)
            if (
                isinstance(stmt, HirVarDecl)
                and not stmt.is_global
                and not stmt.is_nonlocal
                and stmt.initializer is not None
                and self._expr_is_exception_record_container_aggregate_literal(stmt.initializer, known_names)
            ):
                container_names.add(stmt.name)
                continue
            alias_name, source_name = self._except_binding_alias_pair(stmt)
            if alias_name is None or source_name is None:
                alias_name = self._except_binding_container_literal_alias_name(stmt, container_names)
                source_name = name if alias_name is not None else None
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

    def _except_binding_container_literal_alias_name(self, stmt, container_names: set[str]) -> str | None:
        if not container_names:
            return None
        if (
            isinstance(stmt, HirVarDecl)
            and not stmt.is_global
            and not stmt.is_nonlocal
            and stmt.initializer is not None
            and any(
                self._expr_is_exception_record_container_literal_index_path(stmt.initializer, container_name)
                for container_name in container_names
            )
        ):
            return stmt.name
        if isinstance(stmt, HirAssign) and isinstance(stmt.target, HirNameRef):
            if any(
                self._expr_is_exception_record_container_literal_index_path(stmt.value, container_name)
                for container_name in container_names
            ):
                return stmt.target.name
        return None

    def _except_binding_aliases_are_record_view_only(
        self,
        name: str,
        aliases: set[str],
        invalid_aliases: set[str],
        body,
        *,
        payload_field_allowed: bool = False,
        direct_alias_payload_field_allowed: bool = False,
    ) -> bool:
        record_view_names = {name, *aliases}
        allowed_use_kinds = {
            _ExceptBindingUseKind.UNUSED,
            _ExceptBindingUseKind.ZERO_COST_RECORD_VIEW,
        }
        if payload_field_allowed:
            allowed_use_kinds.add(_ExceptBindingUseKind.PAYLOAD_FIELD)
        statements = list(self._walk_statements(body))
        container_names: set[str] = set()
        for index, stmt in enumerate(statements):
            for container_name in tuple(container_names):
                if self._stmt_redefines_name(stmt, container_name):
                    container_names.discard(container_name)
            if self._stmt_is_except_binding_current_reraise(stmt, name, aliases):
                continue
            if self._stmt_is_record_view_alias_binding(stmt, record_view_names):
                continue
            if self._stmt_is_record_view_container_alias_binding(stmt, aliases, container_names):
                continue
            if self._stmt_is_ignored_invalid_record_view_alias_binding(stmt, record_view_names, invalid_aliases):
                continue
            if self._stmt_is_safe_exception_record_container_view_literal(
                stmt,
                record_view_names,
                statements[index + 1:],
                payload_field_allowed=payload_field_allowed,
                direct_container_payload_field_allowed=True,
            ):
                container_names.add(stmt.name)
                continue
            if self._stmt_is_record_view_alias_safe_control_flow(
                stmt,
                name,
                aliases,
                invalid_aliases,
                payload_field_allowed=payload_field_allowed,
                direct_alias_payload_field_allowed=direct_alias_payload_field_allowed,
            ):
                continue
            for alias in aliases:
                if self._stmt_redefines_name(stmt, alias):
                    return False
            for expr in self._stmt_expressions(stmt):
                if self._expr_references_names(expr, invalid_aliases):
                    return False
                use_kind = self._expr_except_binding_use_kind(name, expr, aliases)
                if (
                    direct_alias_payload_field_allowed
                    and use_kind is _ExceptBindingUseKind.PAYLOAD_FIELD
                    and self._expr_is_direct_exception_record_alias_payload_field(expr, aliases)
                ):
                    continue
                if use_kind not in allowed_use_kinds:
                    return False
        return True

    def _stmt_is_record_view_alias_safe_control_flow(
        self,
        stmt,
        name: str,
        aliases: set[str],
        invalid_aliases: set[str],
        *,
        payload_field_allowed: bool = False,
        direct_alias_payload_field_allowed: bool = False,
    ) -> bool:
        if isinstance(stmt, HirMatch):
            return self._match_is_record_view_alias_safe_control_flow(
                stmt,
                name,
                aliases,
                invalid_aliases,
                payload_field_allowed=payload_field_allowed,
                direct_alias_payload_field_allowed=direct_alias_payload_field_allowed,
            )
        if not isinstance(stmt, HirIf):
            return False
        record_view_names = {name, *aliases}
        if self._expr_except_binding_use_kind(name, stmt.cond, aliases) is _ExceptBindingUseKind.DYNAMIC_PAYLOAD:
            return False
        branch_bodies = [stmt.then_body]
        for cond, body in stmt.elif_clauses:
            if self._expr_except_binding_use_kind(name, cond, aliases) is _ExceptBindingUseKind.DYNAMIC_PAYLOAD:
                return False
            branch_bodies.append(body)
        branch_bodies.append(stmt.else_body or [])
        return all(
            self._except_binding_aliases_are_record_view_only(
                name,
                aliases,
                invalid_aliases,
                body,
                payload_field_allowed=payload_field_allowed,
                direct_alias_payload_field_allowed=direct_alias_payload_field_allowed,
            )
            for body in branch_bodies
        )

    def _match_is_record_view_alias_safe_control_flow(
        self,
        stmt: HirMatch,
        name: str,
        aliases: set[str],
        invalid_aliases: set[str],
        *,
        payload_field_allowed: bool = False,
        direct_alias_payload_field_allowed: bool = False,
    ) -> bool:
        if self._expr_except_binding_use_kind(name, stmt.subject, aliases) is _ExceptBindingUseKind.DYNAMIC_PAYLOAD:
            return False
        branch_bodies = []
        for case in stmt.cases:
            if case.kind not in {"wildcard", "literal"} or case.bind_name is not None:
                return False
            if (
                case.pattern_expr is not None
                and self._expr_except_binding_use_kind(name, case.pattern_expr, aliases)
                is _ExceptBindingUseKind.DYNAMIC_PAYLOAD
            ):
                return False
            if (
                case.guard is not None
                and self._expr_except_binding_use_kind(name, case.guard, aliases)
                is _ExceptBindingUseKind.DYNAMIC_PAYLOAD
            ):
                return False
            branch_bodies.append(case.body)
        if not branch_bodies:
            return False
        return all(
            self._except_binding_aliases_are_record_view_only(
                name,
                aliases,
                invalid_aliases,
                body,
                payload_field_allowed=payload_field_allowed,
                direct_alias_payload_field_allowed=direct_alias_payload_field_allowed,
            )
            for body in branch_bodies
        )

    def _expr_is_direct_exception_record_alias_payload_field(self, expr, aliases: set[str]) -> bool:
        if isinstance(expr, HirUnsafeCastExpr):
            return self._expr_is_direct_exception_record_alias_payload_field(expr.value, aliases)
        return (
            isinstance(expr, HirAttr)
            and isinstance(expr.obj, HirNameRef)
            and expr.obj.name in aliases
            and expr.name == "payload"
        )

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

    def _stmt_is_record_view_container_alias_binding(
        self,
        stmt,
        aliases: set[str],
        container_names: set[str],
    ) -> bool:
        alias_name = self._except_binding_container_literal_alias_name(stmt, container_names)
        return alias_name in aliases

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
        ):
            if isinstance(stmt.initializer, HirNameRef):
                return stmt.name, stmt.initializer.name
            source_name = self._exception_record_identity_call_source_name(stmt.initializer)
            if source_name is not None:
                return stmt.name, source_name
        if (
            isinstance(stmt, HirAssign)
            and isinstance(stmt.target, HirNameRef)
        ):
            if isinstance(stmt.value, HirNameRef):
                return stmt.target.name, stmt.value.name
            source_name = self._exception_record_identity_call_source_name(stmt.value)
            if source_name is not None:
                return stmt.target.name, source_name
        return None, None

    def _exception_record_identity_call_source_name(
        self,
        expr,
        visiting: set[tuple[int, str]] | None = None,
    ) -> str | None:
        if not isinstance(expr, HirCall):
            return None
        if getattr(expr, "kw_unpack_args", None) or getattr(expr, "_runtime_kwarg_sources", None):
            return None
        if len(expr.args) + len(expr.kwargs or {}) != 1:
            return None
        if visiting is None:
            visiting = set()
        targets = self._call_target_functions(expr)
        if not targets:
            return None

        source_name: str | None = None
        for resolved in targets:
            candidate = self._exception_record_identity_call_target_source_name(
                expr,
                resolved,
                visiting=visiting,
            )
            if candidate is None:
                return None
            if source_name is None:
                source_name = candidate
            elif source_name != candidate:
                return None
        return source_name

    def _exception_record_identity_call_target_source_name(
        self,
        expr: HirCall,
        resolved: HirFunction,
        visiting: set[tuple[int, str]],
    ) -> str | None:
        params = [
            param for param in getattr(resolved, "params", [])
            if not getattr(param, "is_args", False) and not getattr(param, "is_kwargs", False)
        ]
        receiver_offset = (
            1
            if params and getattr(params[0], "name", None) == "self" and len(params) == len(expr.args) + 1
            else 0
        )
        if len(expr.args) == 1 and not expr.kwargs:
            param_index = receiver_offset
            if param_index >= len(params):
                return None
            param = params[param_index]
            source_name = self._exception_record_identity_arg_source_name(expr.args[0], visiting)
            if source_name is None:
                return None
        elif not expr.args and len(expr.kwargs or {}) == 1:
            arg_name, arg_expr = next(iter((expr.kwargs or {}).items()))
            param = next((param for param in params if param.name == arg_name), None)
            if param is None:
                return None
            source_name = self._exception_record_identity_arg_source_name(arg_expr, visiting)
            if source_name is None:
                return None
        else:
            return None
        if not self._function_is_exception_record_identity_return(
            resolved,
            param.name,
            visiting=visiting,
        ):
            return None
        return source_name

    def _exception_record_identity_arg_source_name(
        self,
        expr,
        visiting: set[tuple[int, str]],
    ) -> str | None:
        if isinstance(expr, HirNameRef):
            return expr.name
        return self._exception_record_identity_call_source_name(expr, visiting=visiting)

    def _function_is_exception_record_identity_return(
        self,
        func: HirFunction,
        param_name: str,
        visiting: set[tuple[int, str]] | None = None,
    ) -> bool:
        if not self._is_exception_record_type(getattr(func, "return_type", None)):
            return False
        param = next((param for param in getattr(func, "params", []) if param.name == param_name), None)
        if param is None or not self._is_exception_record_type(param.type_annotation or getattr(param, "resolved_type", None)):
            return False
        if visiting is None:
            visiting = set()
        key = (id(func), param_name)
        if key in visiting:
            # Recursive identity edges do not consume or escape the record by
            # themselves. Treat the back edge as the optimistic fixed point;
            # any non-identity branch in the same SCC will still fail below.
            return True
        visiting.add(key)
        try:
            return self._statements_return_exception_record_identity(
                list(getattr(func, "body", []) or []),
                {param_name},
                visiting=visiting,
            )
        finally:
            visiting.remove(key)

    def _statements_return_exception_record_identity(
        self,
        body,
        record_names: set[str],
        visiting: set[tuple[int, str]],
    ) -> bool:
        all_return, _ = self._statements_exception_record_identity_flow(
            body,
            record_names,
            visiting=visiting,
        )
        return all_return

    def _statements_exception_record_identity_flow(
        self,
        body,
        record_names: set[str],
        visiting: set[tuple[int, str]],
    ) -> tuple[bool, set[str] | None]:
        current_names = set(record_names)
        for stmt in body:
            all_return, fallthrough_names = self._stmt_exception_record_identity_flow(
                stmt,
                current_names,
                visiting=visiting,
            )
            if all_return and fallthrough_names is None:
                return True, None
            if fallthrough_names is None:
                return False, None
            current_names = fallthrough_names
        return False, current_names

    def _stmt_exception_record_identity_flow(
        self,
        stmt,
        record_names: set[str],
        visiting: set[tuple[int, str]],
    ) -> tuple[bool, set[str] | None]:
        alias_name, source_name = self._except_binding_alias_pair(stmt)
        if alias_name is not None and source_name in record_names:
            updated_names = set(record_names)
            updated_names.add(alias_name)
            return False, updated_names
        if isinstance(stmt, HirReturn):
            if self._return_value_is_exception_record_identity(
                stmt.value,
                record_names,
                visiting=visiting,
            ):
                return True, None
            return False, None
        if isinstance(stmt, HirIf):
            return self._if_exception_record_identity_flow(
                stmt,
                record_names,
                visiting=visiting,
            )
        if isinstance(stmt, HirMatch):
            return self._match_exception_record_identity_flow(
                stmt,
                record_names,
                visiting=visiting,
            )
        if self._stmt_is_exception_record_identity_view_only(stmt, record_names, visiting):
            return False, set(record_names)
        return False, None

    def _statements_update_exception_record_identity_aliases(
        self,
        body,
        record_names: set[str],
        visiting: set[tuple[int, str]],
    ) -> set[str] | None:
        _, fallthrough_names = self._statements_exception_record_identity_flow(
            body,
            record_names,
            visiting=visiting,
        )
        return fallthrough_names

    def _stmt_is_exception_record_identity_view_only(
        self,
        stmt,
        record_names: set[str],
        visiting: set[tuple[int, str]],
    ) -> bool:
        if isinstance(stmt, (HirTypeAlias, HirFunction, HirPass, HirGlobal, HirNonlocal)):
            return True
        if not isinstance(stmt, (HirVarDecl, HirAssign, HirExprStmt)):
            return False
        for name in record_names:
            if self._stmt_redefines_name(stmt, name):
                return False
        for expr in self._stmt_expressions(stmt):
            use_kind = self._expr_exception_record_param_use_kind(
                record_names,
                expr,
                visiting=visiting,
            )
            if use_kind not in {
                _ExceptBindingUseKind.UNUSED,
                _ExceptBindingUseKind.ZERO_COST_RECORD_VIEW,
            }:
                return False
        return True

    def _return_value_is_exception_record_identity(
        self,
        value,
        record_names: set[str],
        visiting: set[tuple[int, str]],
    ) -> bool:
        if isinstance(value, HirNameRef):
            return value.name in record_names
        source_name = self._exception_record_identity_call_source_name(
            value,
            visiting=visiting,
        )
        return source_name in record_names

    def _if_returns_exception_record_identity(
        self,
        stmt: HirIf,
        record_names: set[str],
        visiting: set[tuple[int, str]],
    ) -> bool:
        all_return, fallthrough_names = self._if_exception_record_identity_flow(
            stmt,
            record_names,
            visiting=visiting,
        )
        return all_return and fallthrough_names is None

    def _if_exception_record_identity_flow(
        self,
        stmt: HirIf,
        record_names: set[str],
        visiting: set[tuple[int, str]],
    ) -> tuple[bool, set[str] | None]:
        if not self._expr_is_exception_record_identity_view_condition(stmt.cond, record_names, visiting):
            return False, None
        branch_flows = [
            self._statements_exception_record_identity_flow(
                stmt.then_body,
                record_names,
                visiting=visiting,
            )
        ]
        for cond, body in stmt.elif_clauses:
            if not self._expr_is_exception_record_identity_view_condition(cond, record_names, visiting):
                return False, None
            branch_flows.append(
                self._statements_exception_record_identity_flow(
                    body,
                    record_names,
                    visiting=visiting,
                )
            )
        branch_flows.append(
            self._statements_exception_record_identity_flow(
                stmt.else_body or [],
                record_names,
                visiting=visiting,
            )
        )
        return self._merge_exception_record_identity_branch_flows(branch_flows)

    def _if_updates_exception_record_identity_aliases(
        self,
        stmt: HirIf,
        record_names: set[str],
        visiting: set[tuple[int, str]],
    ) -> set[str] | None:
        _, fallthrough_names = self._if_exception_record_identity_flow(
            stmt,
            record_names,
            visiting=visiting,
        )
        return fallthrough_names

    def _match_returns_exception_record_identity(
        self,
        stmt: HirMatch,
        record_names: set[str],
        visiting: set[tuple[int, str]],
    ) -> bool:
        all_return, fallthrough_names = self._match_exception_record_identity_flow(
            stmt,
            record_names,
            visiting=visiting,
        )
        return all_return and fallthrough_names is None

    def _match_exception_record_identity_flow(
        self,
        stmt: HirMatch,
        record_names: set[str],
        visiting: set[tuple[int, str]],
    ) -> tuple[bool, set[str] | None]:
        if not self._expr_is_exception_record_identity_view_condition(stmt.subject, record_names, visiting):
            return False, None
        if any(case.bind_name is not None for case in stmt.cases):
            return False, None
        for case in stmt.cases:
            if case.guard is not None and not self._expr_is_exception_record_identity_view_condition(
                case.guard,
                record_names,
                visiting,
            ):
                return False, None
        has_guard = any(case.guard is not None for case in stmt.cases)
        has_wildcard = any(case.kind == "wildcard" for case in stmt.cases)
        has_unguarded_wildcard = any(case.kind == "wildcard" and case.guard is None for case in stmt.cases)
        can_fallthrough_without_case = (
            (has_guard and not has_unguarded_wildcard)
            or (
                not has_guard
                and not has_wildcard
                and not self._zero_cost_match_has_exhaustive_bool_literal_cases(stmt)
            )
        )
        branch_flows: list[tuple[bool, set[str] | None]] = []
        for case in stmt.cases:
            if case.kind not in {"wildcard", "literal"}:
                return False, None
            branch_flows.append(
                self._statements_exception_record_identity_flow(
                    case.body,
                    record_names,
                    visiting=visiting,
                )
            )
        if can_fallthrough_without_case:
            branch_flows.append((False, set(record_names)))
        if not branch_flows:
            return False, None
        return self._merge_exception_record_identity_branch_flows(branch_flows)

    def _match_updates_exception_record_identity_aliases(
        self,
        stmt: HirMatch,
        record_names: set[str],
        visiting: set[tuple[int, str]],
    ) -> set[str] | None:
        _, fallthrough_names = self._match_exception_record_identity_flow(
            stmt,
            record_names,
            visiting=visiting,
        )
        return fallthrough_names

    def _merge_exception_record_identity_branch_flows(
        self,
        branch_flows: list[tuple[bool, set[str] | None]],
    ) -> tuple[bool, set[str] | None]:
        fallthrough_sets: list[set[str]] = []
        for all_return, fallthrough_names in branch_flows:
            if not all_return and fallthrough_names is None:
                return False, None
            if fallthrough_names is not None:
                fallthrough_sets.append(set(fallthrough_names))
        if not fallthrough_sets:
            return True, None
        return False, set.intersection(*fallthrough_sets)

    def _expr_is_exception_record_identity_view_condition(
        self,
        expr,
        record_names: set[str],
        visiting: set[tuple[int, str]],
    ) -> bool:
        use_kind = self._expr_exception_record_param_use_kind(
            record_names,
            expr,
            visiting=visiting,
        )
        return use_kind in {
            _ExceptBindingUseKind.UNUSED,
            _ExceptBindingUseKind.ZERO_COST_RECORD_VIEW,
        }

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
            or isinstance(node, (HirRefExpr, HirCrefExpr))
            and self._expr_references_names(node.target, names)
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
        targets = self._call_target_functions(expr)
        if not targets:
            return _ExceptBindingUseKind.UNUSED
        use_kind = _ExceptBindingUseKind.UNUSED
        for resolved in targets:
            target_use_kind = self._expr_exception_record_view_call_target_use_kind(
                record_view_names,
                expr,
                resolved,
                visiting=visiting,
            )
            if target_use_kind is _ExceptBindingUseKind.DYNAMIC_PAYLOAD:
                return _ExceptBindingUseKind.DYNAMIC_PAYLOAD
            use_kind = self._merge_except_binding_use_kinds(use_kind, target_use_kind)
        return use_kind

    def _expr_exception_record_view_call_target_use_kind(
        self,
        record_view_names: set[str],
        expr: HirCall,
        resolved: HirFunction,
        visiting: set[tuple[int, str]],
    ) -> _ExceptBindingUseKind:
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
            if not self._expr_is_exception_record_view_expr(arg, record_view_names):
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
            if not self._expr_is_exception_record_view_expr(arg, record_view_names):
                return _ExceptBindingUseKind.DYNAMIC_PAYLOAD
            param = next((param for param in params if param.name == name), None)
            if param is None:
                return _ExceptBindingUseKind.DYNAMIC_PAYLOAD
            param_use_kind = self._exception_record_param_use_kind(resolved, param, visiting=visiting)
            if param_use_kind is _ExceptBindingUseKind.DYNAMIC_PAYLOAD:
                return _ExceptBindingUseKind.DYNAMIC_PAYLOAD
            use_kind = self._merge_except_binding_use_kinds(use_kind, param_use_kind)
        return use_kind

    def _expr_exception_record_container_view_call_use_kind(
        self,
        container_names: set[str],
        expr,
        visiting: set[tuple[int, str]] | None = None,
    ) -> _ExceptBindingUseKind:
        if not container_names or not isinstance(expr, HirCall):
            return _ExceptBindingUseKind.UNUSED
        if visiting is None:
            visiting = set()
        targets = self._call_target_functions(expr)
        if not targets:
            return _ExceptBindingUseKind.UNUSED
        use_kind = _ExceptBindingUseKind.UNUSED
        for resolved in targets:
            target_use_kind = self._expr_exception_record_container_view_call_target_use_kind(
                container_names,
                expr,
                resolved,
                visiting=visiting,
            )
            if target_use_kind is _ExceptBindingUseKind.DYNAMIC_PAYLOAD:
                return _ExceptBindingUseKind.DYNAMIC_PAYLOAD
            use_kind = self._merge_except_binding_use_kinds(use_kind, target_use_kind)
        return use_kind

    def _expr_exception_record_container_view_call_target_use_kind(
        self,
        container_names: set[str],
        expr: HirCall,
        resolved: HirFunction,
        visiting: set[tuple[int, str]],
    ) -> _ExceptBindingUseKind:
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
            if not self._expr_references_names(arg, container_names):
                continue
            if not any(
                self._expr_is_exception_record_container_literal_index_path(arg, container_name)
                for container_name in container_names
            ):
                return _ExceptBindingUseKind.DYNAMIC_PAYLOAD
            param_index = index + receiver_offset
            if param_index >= len(params):
                return _ExceptBindingUseKind.DYNAMIC_PAYLOAD
            param_use_kind = self._exception_record_param_use_kind(resolved, params[param_index], visiting=visiting)
            if param_use_kind is _ExceptBindingUseKind.DYNAMIC_PAYLOAD:
                return _ExceptBindingUseKind.DYNAMIC_PAYLOAD
            use_kind = self._merge_except_binding_use_kinds(use_kind, param_use_kind)
        for name, arg in (expr.kwargs or {}).items():
            if not self._expr_references_names(arg, container_names):
                continue
            if not any(
                self._expr_is_exception_record_container_literal_index_path(arg, container_name)
                for container_name in container_names
            ):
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
            # A recursive call that passes the record through the same
            # parameter is view-only unless another path actually inspects or
            # escapes the payload. The rest of the scan still raises the use
            # kind to DYNAMIC_PAYLOAD for such paths.
            return _ExceptBindingUseKind.ZERO_COST_RECORD_VIEW
        visiting.add(key)
        record_names = {param.name}
        use_kind = _ExceptBindingUseKind.ZERO_COST_RECORD_VIEW
        try:
            statements = list(self._walk_statements(func.body))
            for index, stmt in enumerate(statements):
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
                if self._stmt_is_exception_record_view_reraise(stmt, record_names):
                    use_kind = self._merge_except_binding_use_kinds(
                        use_kind,
                        _ExceptBindingUseKind.ZERO_COST_RECORD_VIEW,
                    )
                    continue
                if isinstance(stmt, HirRaise) and self._expr_references_names(stmt.expr, record_names):
                    return _ExceptBindingUseKind.DYNAMIC_PAYLOAD
                if self._stmt_is_safe_exception_record_container_view_literal(
                    stmt,
                    record_names,
                    statements[index + 1:],
                ):
                    use_kind = self._merge_except_binding_use_kinds(
                        use_kind,
                        _ExceptBindingUseKind.ZERO_COST_RECORD_VIEW,
                    )
                    continue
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

    def _stmt_is_safe_exception_record_container_view_literal(
        self,
        stmt,
        record_names: set[str],
        remaining_statements,
        *,
        payload_field_allowed: bool = False,
        direct_container_payload_field_allowed: bool = False,
    ) -> bool:
        if not (
            isinstance(stmt, HirVarDecl)
            and not stmt.is_global
            and not stmt.is_nonlocal
            and stmt.initializer is not None
            and self._expr_is_exception_record_container_aggregate_literal(stmt.initializer, record_names)
        ):
            return False
        local_name = stmt.name
        for later in remaining_statements:
            if self._stmt_redefines_name(later, local_name):
                return False
            if self._except_binding_container_literal_alias_name(later, {local_name}) is not None:
                continue
            for expr in self._stmt_expressions(later):
                if (
                    self._expr_references_names(expr, {local_name})
                    and not self._expr_references_exception_record_container_only_as_safe_view(
                        expr,
                        local_name,
                        payload_field_allowed=payload_field_allowed,
                        direct_container_payload_field_allowed=direct_container_payload_field_allowed,
                    )
                ):
                    return False
        return True

    def _expr_references_exception_record_container_only_as_safe_view(
        self,
        expr,
        local_name: str,
        *,
        payload_field_allowed: bool = False,
        direct_container_payload_field_allowed: bool = False,
    ) -> bool:
        if not isinstance(expr, HirExpression):
            return True
        if not self._expr_references_names(expr, {local_name}):
            return True
        if self._expr_is_safe_exception_record_container_view(
            expr,
            local_name,
            payload_field_allowed=payload_field_allowed,
            direct_container_payload_field_allowed=direct_container_payload_field_allowed,
        ):
            return True

        children = [
            child for child in direct_hir_children(expr)
            if isinstance(child, HirExpression)
        ]
        if not children:
            return False
        return all(
            self._expr_references_exception_record_container_only_as_safe_view(
                child,
                local_name,
                payload_field_allowed=payload_field_allowed,
                direct_container_payload_field_allowed=direct_container_payload_field_allowed,
            )
            for child in children
        )

    def _expr_is_safe_exception_record_container_view(
        self,
        expr,
        local_name: str,
        *,
        payload_field_allowed: bool = False,
        direct_container_payload_field_allowed: bool = False,
    ) -> bool:
        if (
            isinstance(expr, HirCall)
            and isinstance(expr.callee, HirNameRef)
            and expr.callee.name == "len"
            and len(expr.args) == 1
            and not expr.kwargs
            and not getattr(expr, "kw_unpack_args", None)
        ):
            arg = expr.args[0]
            return (
                isinstance(arg, HirNameRef)
                and arg.name == local_name
            ) or self._expr_is_safe_exception_record_container_message_view(arg, local_name)
        if isinstance(expr, HirCall):
            return self._expr_is_safe_exception_record_container_view_call(
                expr,
                local_name,
                payload_field_allowed=payload_field_allowed,
            )
        if payload_field_allowed and self._expr_is_exception_record_container_payload_view(expr, local_name):
            return True
        if (
            direct_container_payload_field_allowed
            and self._expr_is_direct_exception_record_container_payload_field(expr, local_name)
        ):
            return True
        if payload_field_allowed and self._expr_is_exception_record_container_type_guard_view(expr, local_name):
            return True
        return self._expr_is_safe_exception_record_container_field_view(expr, local_name)

    def _expr_is_direct_exception_record_container_payload_field(self, expr, local_name: str) -> bool:
        return (
            isinstance(expr, HirUnsafeCastExpr)
            and self._expr_is_exception_record_container_payload_view(expr.value, local_name)
        )

    def _expr_is_safe_exception_record_container_view_call(
        self,
        expr: HirCall,
        local_name: str,
        *,
        payload_field_allowed: bool = False,
    ) -> bool:
        if getattr(expr, "kw_unpack_args", None) or getattr(expr, "_runtime_kwarg_sources", None):
            return False
        targets = self._call_target_functions(expr)
        if not targets:
            return False
        for resolved in targets:
            if not self._exception_record_container_view_call_target_is_safe(
                expr,
                resolved,
                local_name,
                payload_field_allowed=payload_field_allowed,
            ):
                return False
        return True

    def _exception_record_container_view_call_target_is_safe(
        self,
        expr: HirCall,
        resolved: HirFunction,
        local_name: str,
        *,
        payload_field_allowed: bool = False,
    ) -> bool:
        params = [
            param for param in getattr(resolved, "params", [])
            if not getattr(param, "is_args", False) and not getattr(param, "is_kwargs", False)
        ]
        receiver_offset = (
            1
            if params and getattr(params[0], "name", None) == "self" and len(params) == len(expr.args) + 1
            else 0
        )
        saw_record_arg = False
        for index, arg in enumerate(expr.args):
            if not self._expr_references_names(arg, {local_name}):
                continue
            param_index = index + receiver_offset
            if param_index >= len(params):
                return False
            if isinstance(arg, HirNameRef) and arg.name == local_name:
                if not self._exception_record_container_param_is_safe(
                    resolved,
                    params[param_index],
                    payload_field_allowed=payload_field_allowed,
                ):
                    return False
            else:
                if not self._expr_is_exception_record_container_literal_index_path(arg, local_name):
                    return False
                if not self._exception_record_container_view_param_is_safe(
                    resolved,
                    params[param_index],
                    payload_field_allowed=payload_field_allowed,
                ):
                    return False
            saw_record_arg = True
        for arg_name, arg in (expr.kwargs or {}).items():
            if not self._expr_references_names(arg, {local_name}):
                continue
            param = next((param for param in params if param.name == arg_name), None)
            if param is None:
                return False
            if isinstance(arg, HirNameRef) and arg.name == local_name:
                if not self._exception_record_container_param_is_safe(
                    resolved,
                    param,
                    payload_field_allowed=payload_field_allowed,
                ):
                    return False
            else:
                if not self._expr_is_exception_record_container_literal_index_path(arg, local_name):
                    return False
                if not self._exception_record_container_view_param_is_safe(
                    resolved,
                    param,
                    payload_field_allowed=payload_field_allowed,
                ):
                    return False
            saw_record_arg = True
        return saw_record_arg

    def _exception_record_container_view_param_is_safe(
        self,
        func: HirFunction,
        param,
        *,
        payload_field_allowed: bool = False,
    ) -> bool:
        use_kind = self._exception_record_param_use_kind(func, param)
        allowed = {
            _ExceptBindingUseKind.UNUSED,
            _ExceptBindingUseKind.ZERO_COST_RECORD_VIEW,
        }
        if payload_field_allowed:
            allowed.add(_ExceptBindingUseKind.PAYLOAD_FIELD)
        return use_kind in allowed

    def _exception_record_container_param_is_safe(
        self,
        func: HirFunction,
        param,
        *,
        payload_field_allowed: bool = False,
        visiting: set[tuple[int, str, str]] | None = None,
    ) -> bool:
        if not self._type_contains_exception_record_view(getattr(param, "type_annotation", None) or getattr(param, "resolved_type", None)):
            return False
        if visiting is None:
            visiting = set()
        key = (id(func), param.name, "container")
        if key in visiting:
            return False
        visiting.add(key)
        container_names = {param.name}
        record_names: set[str] = set()
        try:
            for stmt in self._walk_statements(func.body):
                for container_name in tuple(container_names):
                    if self._stmt_redefines_name(stmt, container_name):
                        return False
                alias_name = self._except_binding_container_literal_alias_name(stmt, container_names)
                if alias_name is not None:
                    record_names.add(alias_name)
                    continue
                for expr in self._stmt_expressions(stmt):
                    if self._expr_references_names(expr, container_names):
                        if not self._expr_references_exception_record_container_only_as_safe_view(
                            expr,
                            param.name,
                            payload_field_allowed=payload_field_allowed,
                            direct_container_payload_field_allowed=True,
                        ):
                            return False
                    if self._expr_references_names(expr, record_names):
                        use_kind = self._expr_exception_record_param_use_kind(record_names, expr)
                        allowed = {
                            _ExceptBindingUseKind.UNUSED,
                            _ExceptBindingUseKind.ZERO_COST_RECORD_VIEW,
                        }
                        if payload_field_allowed:
                            allowed.add(_ExceptBindingUseKind.PAYLOAD_FIELD)
                        if use_kind not in allowed:
                            return False
            return True
        finally:
            visiting.remove(key)

    def _expr_is_safe_exception_record_container_message_view(self, expr, local_name: str) -> bool:
        return (
            isinstance(expr, HirAttr)
            and expr.name == "message"
            and self._expr_is_exception_record_container_literal_index_path(expr.obj, local_name)
        )

    def _expr_is_safe_exception_record_container_field_view(self, expr, local_name: str) -> bool:
        return (
            isinstance(expr, HirAttr)
            and expr.name in _ZERO_COST_RECORD_ONLY_BINDING_FIELDS
            and self._expr_is_exception_record_container_literal_index_path(expr.obj, local_name)
        )

    def _expr_is_exception_record_container_payload_view(self, expr, local_name: str) -> bool:
        return (
            isinstance(expr, HirAttr)
            and expr.name == "payload"
            and self._expr_is_exception_record_container_literal_index_path(expr.obj, local_name)
        )

    def _expr_is_exception_record_container_type_guard_view(self, expr, local_name: str) -> bool:
        if isinstance(expr, HirIsinstance):
            return self._expr_is_exception_record_container_literal_index_path(expr.expr, local_name)
        if isinstance(expr, HirTypeExpr):
            return self._expr_is_exception_record_container_literal_index_path(expr.expr, local_name)
        return False

    def _expr_is_exception_record_container_literal_index_path(self, expr, local_name: str) -> bool:
        if not isinstance(expr, HirSubscript) or not isinstance(expr.index, HirLiteral):
            return False
        obj = expr.obj
        if isinstance(obj, HirNameRef):
            return obj.name == local_name
        return self._expr_is_exception_record_container_literal_index_path(obj, local_name)

    def _expr_is_exception_record_container_literal(self, expr, record_names: set[str]) -> bool:
        if isinstance(expr, HirNameRef):
            return expr.name in record_names
        if isinstance(expr, HirArrayConsExpr):
            return (
                not expr.default_initialized
                and any(self._expr_references_names(element, record_names) for element in expr.elements)
                and all(
                    self._expr_is_exception_record_container_literal(element, record_names)
                    for element in expr.elements
                )
            )
        if isinstance(expr, HirListLiteral):
            return any(self._expr_references_names(element, record_names) for element in expr.elements) and all(
                self._expr_is_exception_record_container_literal(element, record_names)
                for element in expr.elements
            )
        if isinstance(expr, HirTupleLiteral):
            return any(self._expr_references_names(element, record_names) for element in expr.elements) and all(
                self._expr_is_exception_record_container_literal(element, record_names)
                for element in expr.elements
            )
        if isinstance(expr, HirSetLiteral):
            return any(self._expr_references_names(element, record_names) for element in expr.elements) and all(
                self._expr_is_exception_record_container_literal(element, record_names)
                for element in expr.elements
            )
        if isinstance(expr, HirDictLiteral):
            return any(self._expr_references_names(value, record_names) for _key, value in expr.entries) and all(
                isinstance(key, HirLiteral)
                and not self._expr_references_names(key, record_names)
                and self._expr_is_exception_record_container_literal(value, record_names)
                for key, value in expr.entries
            )
        return isinstance(expr, HirLiteral) and not self._expr_references_names(expr, record_names)

    def _expr_is_exception_record_container_aggregate_literal(self, expr, record_names: set[str]) -> bool:
        if isinstance(expr, (HirArrayConsExpr, HirListLiteral, HirTupleLiteral, HirSetLiteral, HirDictLiteral)):
            return self._expr_is_exception_record_container_literal(expr, record_names)
        return False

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

    def _type_contains_exception_record_view(self, typ, visiting: set[int] | None = None) -> bool:
        typ = self._canonical_type(typ)
        if typ is None:
            return False
        if self._is_exception_record_type(typ):
            return True
        if visiting is None:
            visiting = set()
        obj_id = id(typ)
        if obj_id in visiting:
            return False
        visiting.add(obj_id)
        try:
            if isinstance(typ, (HirListType, HirIListType, HirSetType, HirArrayType)):
                return self._type_contains_exception_record_view(typ.inner, visiting)
            if isinstance(typ, HirDictType):
                return self._type_contains_exception_record_view(typ.value, visiting)
            if isinstance(typ, HirTupleType):
                return any(
                    self._type_contains_exception_record_view(child, visiting)
                    for child in typ.elements
                )
            return False
        finally:
            visiting.remove(obj_id)

    def _expr_is_record_payload_none_check(
        self,
        names: set[str],
        expr,
        *,
        container_names: set[str] | None = None,
    ) -> bool:
        if not isinstance(expr, HirBinOp) or expr.op not in {"==", "!="}:
            return False
        return (
            self._expr_is_record_payload_attr(names, expr.left, container_names=container_names)
            and self._expr_is_none_literal(expr.right)
        ) or (
            self._expr_is_none_literal(expr.left)
            and self._expr_is_record_payload_attr(names, expr.right, container_names=container_names)
        )

    def _expr_contains_record_payload_field(
        self,
        expr,
        names: set[str],
        *,
        container_names: set[str] | None = None,
    ) -> bool:
        if not isinstance(expr, HirExpression):
            return False
        if self._expr_is_record_payload_attr(names, expr, container_names=container_names):
            return True
        return any(
            self._expr_contains_record_payload_field(
                child,
                names,
                container_names=container_names,
            )
            for child in direct_hir_children(expr)
            if isinstance(child, HirExpression)
        )

    def _expr_is_record_payload_attr(
        self,
        names: set[str],
        expr,
        *,
        container_names: set[str] | None = None,
    ) -> bool:
        return (
            isinstance(expr, HirAttr)
            and self._expr_is_exception_record_view_expr(expr.obj, names, container_names)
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

    def _return_escapes_user_exception_payload_ref(
        self,
        stmt: HirReturn,
        caught_name: str | None,
        as_name: str | None,
        aliases: set[str] | None = None,
        body=None,
    ) -> bool:
        if not caught_name or not as_name or caught_name not in getattr(self, "_class_fields", {}):
            return False
        value = stmt.value
        if value is None:
            return False
        payload_ref_names = {as_name, *(aliases or set())}
        ref_alias_names, payload_ref_container_names = self._payload_ref_escape_alias_info(
            body or [],
            payload_ref_names,
            caught_name,
            until_stmt=stmt,
        )
        if self._return_syntactically_escapes_user_exception_payload_ref(
            value,
            ref_alias_names,
            payload_ref_container_names,
            caught_name,
        ):
            return True
        if not self._type_contains_ref_to_user_exception_class(
            getattr(value, "resolved_type", None),
            caught_name,
        ):
            return False
        if self._expr_references_names(value, ref_alias_names):
            return True
        return self._expr_references_names(value, payload_ref_container_names)

    def _stmt_mutates_user_exception_payload_ref(
        self,
        stmt,
        caught_name: str | None,
        as_name: str | None,
        aliases: set[str] | None = None,
        body=None,
        visiting: set[tuple[int, str, str]] | None = None,
    ) -> bool:
        if not caught_name or not as_name or caught_name not in getattr(self, "_class_fields", {}):
            return False
        if visiting is None:
            visiting = set()
        payload_ref_names = {as_name, *(aliases or set())}
        ref_alias_names, container_alias_names = self._payload_ref_escape_alias_info(
            body or [],
            payload_ref_names,
            caught_name,
            until_stmt=stmt,
        )
        return self._stmt_uses_user_exception_payload_ref_lifetime_unsafely(
            stmt,
            ref_alias_names,
            container_alias_names,
            caught_name,
            visiting=visiting,
        )

    def _stmt_stores_user_exception_payload_ref_to_persistent_storage(
        self,
        stmt,
        caught_name: str | None,
        as_name: str | None,
        aliases: set[str] | None = None,
        body=None,
    ) -> bool:
        if not caught_name or not as_name or caught_name not in getattr(self, "_class_fields", {}):
            return False
        target_is_persistent_storage = False
        value = None
        if isinstance(stmt, HirVarDecl):
            target = getattr(stmt, "_redefined_target", None)
            target_is_persistent_storage = bool(getattr(target, "is_global", False))
            value = stmt.initializer
        elif isinstance(stmt, HirAssign) and isinstance(stmt.target, HirNameRef):
            target = getattr(stmt.target, "resolved_def", None)
            target_is_persistent_storage = bool(getattr(target, "is_global", False))
            value = stmt.value
        elif isinstance(stmt, HirAssign) and isinstance(stmt.target, HirAttr):
            value = stmt.value
            persistent_alias_names = self._persistent_storage_alias_names(body or [], until_stmt=stmt)
            target_is_persistent_storage = self._expr_targets_persistent_storage(
                stmt.target.obj,
                persistent_alias_names,
            )
        if not target_is_persistent_storage or value is None:
            persistent_alias_names = self._persistent_storage_alias_names(body or [], until_stmt=stmt)
            mutation_value = self._global_payload_ref_mutation_value(
                stmt,
                persistent_alias_names=persistent_alias_names,
            )
            if mutation_value is None:
                return False
            value = mutation_value
        payload_ref_names = {as_name, *(aliases or set())}
        ref_alias_names, container_alias_names = self._payload_ref_escape_alias_info(
            body or [],
            payload_ref_names,
            caught_name,
            until_stmt=stmt,
        )
        if self._return_syntactically_escapes_user_exception_payload_ref(
            value,
            ref_alias_names,
            container_alias_names,
            caught_name,
        ):
            return True
        return self._expr_yields_payload_ref_alias(
            value,
            ref_alias_names,
            container_alias_names,
            caught_name,
        )

    def _global_payload_ref_mutation_value(
        self,
        stmt,
        *,
        persistent_alias_names: set[str] | None = None,
    ):
        persistent_alias_names = persistent_alias_names or set()
        if isinstance(stmt, HirAssign) and isinstance(stmt.target, HirSubscript):
            if self._expr_targets_persistent_storage(stmt.target.obj, persistent_alias_names):
                return stmt.value
        if isinstance(stmt, HirExprStmt) and isinstance(stmt.expr, HirCall):
            call = stmt.expr
            callee = call.callee
            if (
                isinstance(callee, HirAttr)
                and callee.name in {"append", "add"}
                and self._expr_targets_persistent_storage(callee.obj, persistent_alias_names)
                and len(call.args) == 1
            ):
                return call.args[0]
        return None

    def _persistent_storage_alias_names(self, body, *, until_stmt=None) -> set[str]:
        aliases: set[str] = set()
        for stmt in self._walk_statements(body):
            if until_stmt is not None and stmt is until_stmt:
                break
            target_name = None
            value = None
            if isinstance(stmt, HirVarDecl):
                target_name = stmt.name
                value = stmt.initializer
            elif isinstance(stmt, HirAssign) and isinstance(stmt.target, HirNameRef):
                target_name = stmt.target.name
                value = stmt.value
            if target_name is None:
                continue
            if self._expr_targets_persistent_storage(value, aliases):
                aliases.add(target_name)
            else:
                aliases.discard(target_name)
        return aliases

    def _stmt_passes_user_exception_payload_ref_to_call(
        self,
        stmt,
        caught_name: str | None,
        as_name: str | None,
        aliases: set[str] | None = None,
        body=None,
        visiting: set[tuple[int, str, str]] | None = None,
    ) -> bool:
        if not caught_name or not as_name or caught_name not in getattr(self, "_class_fields", {}):
            return False
        if visiting is None:
            visiting = set()
        payload_ref_names = {as_name, *(aliases or set())}
        ref_alias_names, container_alias_names = self._payload_ref_escape_alias_info(
            body or [],
            payload_ref_names,
            caught_name,
            until_stmt=stmt,
        )
        for expr in self._stmt_expressions(stmt):
            for node in self._walk_expressions(expr):
                if not isinstance(node, HirCall):
                    continue
                if self._payload_ref_container_mutation(node) is not None:
                    continue
                receiver = self._payload_ref_method_receiver(node)
                if receiver is not None and self._expr_yields_payload_ref_alias(
                    receiver,
                    ref_alias_names,
                    container_alias_names,
                    caught_name,
                ):
                    if not self._payload_ref_method_receiver_is_safe_read_only(
                        node,
                        caught_name,
                        visiting=visiting,
                    ):
                        return True
                for unpack_temp in getattr(node, "_unpack_temps", []) or []:
                    if self._expr_yields_payload_ref_alias(
                        getattr(unpack_temp, "initializer", None),
                        ref_alias_names,
                        container_alias_names,
                        caught_name,
                    ):
                        return True
                call_args = [
                    *node.args,
                    *(node.kwargs or {}).values(),
                    *(kw_arg.value for kw_arg in getattr(node, "kw_unpack_args", []) or []),
                ]
                for arg in call_args:
                    arg_is_payload_ref_or_container = self._expr_yields_payload_ref_alias(
                        arg,
                        ref_alias_names,
                        container_alias_names,
                        caught_name,
                    ) or self._return_syntactically_escapes_user_exception_payload_ref(
                        arg,
                        ref_alias_names,
                        container_alias_names,
                        caught_name,
                    )
                    if not arg_is_payload_ref_or_container:
                        continue
                    if not self._payload_ref_call_arg_is_safe_read_only(
                        node,
                        arg,
                        caught_name,
                        visiting=visiting,
                    ):
                        return True
        return False

    def _payload_ref_call_arg_is_safe_read_only(
        self,
        call: HirCall,
        arg,
        caught_name: str,
        *,
        visiting: set[tuple[int, str, str]],
    ) -> bool:
        if self._payload_ref_call_arg_is_safe_builtin_container_len(call, arg, caught_name):
            return True
        targets = self._call_target_functions(call)
        if not targets:
            return False
        for target in targets:
            param = self._payload_ref_call_param_for_arg(call, target, arg)
            if param is None:
                return False
            if not self._function_uses_user_exception_payload_ref_param_read_only(
                target,
                param.name,
                caught_name,
                visiting=visiting,
                allow_direct_borrowed_return=True,
                allow_direct_borrowed_container_return=True,
            ):
                return False
        return True

    def _payload_ref_method_receiver(self, call: HirCall):
        callee = call.callee
        if not isinstance(callee, HirAttr):
            return None
        receiver = getattr(call, "_cref_method_receiver", None) or callee.obj
        if isinstance(receiver, HirCrefLoadExpr):
            return receiver.source
        return receiver

    def _payload_ref_method_receiver_is_safe_read_only(
        self,
        call: HirCall,
        caught_name: str,
        *,
        visiting: set[tuple[int, str, str]],
    ) -> bool:
        if self._payload_ref_method_receiver(call) is None:
            return False
        targets = self._call_target_functions(call)
        if not targets:
            return False
        for target in targets:
            if getattr(target, "_owner_class_name", None) != caught_name:
                return False
            if not decorators_mark_const_method(getattr(target, "decorator_calls", [])):
                return False
            params = list(getattr(target, "params", []) or [])
            if not params or params[0].name != "self":
                return False
            if not self._function_uses_user_exception_payload_ref_param_read_only(
                target,
                params[0].name,
                caught_name,
                visiting=visiting,
                require_param_ref_type=False,
                allow_direct_borrowed_return=True,
                allow_direct_borrowed_container_return=True,
            ):
                return False
        return True

    def _payload_ref_call_arg_is_safe_builtin_container_len(
        self,
        call: HirCall,
        arg,
        caught_name: str,
    ) -> bool:
        if not isinstance(call.callee, HirNameRef) or call.callee.name != "len":
            return False
        if call.kwargs or getattr(call, "kw_unpack_args", None):
            return False
        raw_args = list(getattr(call, "args", []) or [])
        if len(raw_args) != 1 or raw_args[0] is not arg:
            return False
        typ = self._canonical_type(getattr(arg, "resolved_type", None))
        if not isinstance(typ, (HirListType, HirIListType, HirDictType, HirTupleType, HirSetType, HirArrayType)):
            return False
        return self._type_contains_ref_to_user_exception_class(typ, caught_name)

    def _payload_ref_call_param_for_arg(self, call: HirCall, target: HirFunction, arg):
        raw_args = list(getattr(call, "args", []) or [])
        kwargs = getattr(call, "kwargs", None) or {}
        if getattr(call, "kw_unpack_args", None):
            return None
        params = [
            param for param in getattr(target, "params", [])
            if not getattr(param, "is_args", False) and not getattr(param, "is_kwargs", False)
        ]
        skip_self = bool(params) and params[0].name == "self" and len(params) == len(raw_args) + 1
        complete_call_args = getattr(self, "_complete_call_args", None)
        completed_args = (
            complete_call_args(target, raw_args, kwargs, skip_self=skip_self)
            if complete_call_args is not None
            else raw_args
        )
        if arg in raw_args:
            raw_index = raw_args.index(arg)
            param_index = raw_index + (1 if skip_self else 0)
            if param_index < len(params):
                return params[param_index]
        if arg in kwargs.values():
            for name, value in kwargs.items():
                if value is not arg:
                    continue
                return next((param for param in params if param.name == name), None)
        if arg in completed_args:
            index = completed_args.index(arg)
            if skip_self:
                index += 1
            if index < len(params):
                return params[index]
        return None

    def _function_uses_user_exception_payload_ref_param_read_only(
        self,
        func: HirFunction,
        param_name: str,
        caught_name: str,
        *,
        visiting: set[tuple[int, str, str]],
        require_param_ref_type: bool = True,
        allow_direct_borrowed_return: bool = False,
        allow_direct_borrowed_container_return: bool = False,
    ) -> bool:
        key = (id(func), param_name, caught_name)
        if key in visiting:
            return False
        param = next((param for param in getattr(func, "params", []) if param.name == param_name), None)
        if param is None:
            return False
        if require_param_ref_type:
            if not self._type_contains_ref_to_user_exception_class(
                getattr(param, "type_annotation", None) or getattr(param, "resolved_type", None),
                caught_name,
            ):
                return False
        body = list(getattr(func, "body", []) or [])
        visiting.add(key)
        try:
            for nested in self._walk_statements(body):
                ref_alias_names, container_alias_names = self._payload_ref_escape_alias_info(
                    body,
                    {param_name},
                    caught_name,
                    until_stmt=nested,
                    visiting=visiting,
                )
                if self._stmt_uses_user_exception_payload_ref_mutably(
                    nested,
                    ref_alias_names,
                    container_alias_names,
                    caught_name,
                    visiting=visiting,
                ):
                    return False
                if self._stmt_stores_user_exception_payload_ref_to_persistent_storage(
                    nested,
                    caught_name,
                    param_name,
                    body=body,
                ):
                    return False
                if self._stmt_passes_user_exception_payload_ref_to_call(
                    nested,
                    caught_name,
                    param_name,
                    body=body,
                    visiting=visiting,
                ):
                    return False
                if isinstance(nested, HirReturn):
                    returns_payload_ref = self._return_escapes_user_exception_payload_ref(
                        nested,
                        caught_name,
                        param_name,
                        body=body,
                    )
                    direct_borrowed_ref_return = (
                        allow_direct_borrowed_return
                        and self._expr_is_direct_borrowed_payload_ref_return(
                            nested.value,
                            ref_alias_names,
                            container_alias_names,
                            caught_name,
                            visiting=visiting,
                        )
                    )
                    direct_borrowed_container_return = (
                        allow_direct_borrowed_container_return
                        and self._expr_is_direct_borrowed_payload_ref_container_return(
                            nested.value,
                            ref_alias_names,
                            container_alias_names,
                            caught_name,
                            visiting=visiting,
                        )
                    )
                    if (
                        returns_payload_ref
                        and not direct_borrowed_ref_return
                        and not direct_borrowed_container_return
                    ):
                        return False
                if isinstance(nested, HirRaise):
                    if self._expr_yields_payload_ref_alias(
                        nested.expr,
                        ref_alias_names,
                        container_alias_names,
                        caught_name,
                    ):
                        return False
            return True
        finally:
            visiting.remove(key)

    def _expr_is_direct_borrowed_payload_ref_return(
        self,
        expr,
        ref_alias_names: set[str],
        container_alias_names: set[str],
        caught_name: str,
        *,
        visiting: set[tuple[int, str, str]],
    ) -> bool:
        if isinstance(expr, HirNameRef):
            return expr.name in ref_alias_names
        if isinstance(expr, (HirRefExpr, HirCrefExpr)):
            return self._expr_references_names(expr.target, ref_alias_names)
        if not isinstance(expr, HirCall):
            return False
        if not self._type_contains_ref_to_user_exception_class(
            getattr(expr, "resolved_type", None),
            caught_name,
        ):
            return False
        targets = self._call_target_functions(expr)
        if not targets:
            return False
        raw_args = list(getattr(expr, "args", []) or [])
        kwargs = getattr(expr, "kwargs", None) or {}
        if getattr(expr, "kw_unpack_args", None):
            return False
        receiver = self._payload_ref_method_receiver(expr)
        receiver_is_payload_ref = receiver is not None and (
            self._expr_is_payload_ref_alias(receiver, ref_alias_names)
            or self._expr_yields_payload_ref_alias(
                receiver,
                ref_alias_names,
                container_alias_names,
                caught_name,
            )
        )
        if receiver_is_payload_ref:
            for target in targets:
                if getattr(target, "_owner_class_name", None) != caught_name:
                    return False
                if not decorators_mark_const_method(getattr(target, "decorator_calls", [])):
                    return False
                params = list(getattr(target, "params", []) or [])
                if not params or params[0].name != "self":
                    return False
                if not self._function_uses_user_exception_payload_ref_param_read_only(
                    target,
                    params[0].name,
                    caught_name,
                    visiting=visiting,
                    require_param_ref_type=False,
                    allow_direct_borrowed_return=True,
                    allow_direct_borrowed_container_return=True,
                ):
                    return False
            return True
        candidate_args = [
            arg for arg in [*raw_args, *kwargs.values()]
            if self._expr_yields_payload_ref_alias(
                arg,
                ref_alias_names,
                container_alias_names,
                caught_name,
            )
            and not self._expr_yields_payload_ref_container_alias(
                arg,
                container_alias_names,
            )
        ]
        if not candidate_args:
            return False
        for target in targets:
            target_param = None
            for arg in candidate_args:
                param = self._payload_ref_call_param_for_arg(expr, target, arg)
                if param is not None:
                    target_param = param
                    break
            if target_param is None:
                return False
            if not self._function_uses_user_exception_payload_ref_param_read_only(
                target,
                target_param.name,
                caught_name,
                visiting=visiting,
                allow_direct_borrowed_return=True,
            ):
                return False
        return True

    def _expr_is_direct_borrowed_payload_ref_container_return(
        self,
        expr,
        ref_alias_names: set[str],
        container_alias_names: set[str],
        caught_name: str,
        *,
        visiting: set[tuple[int, str, str]],
    ) -> bool:
        if self._expr_is_payload_ref_container_literal(expr, ref_alias_names | container_alias_names):
            return True
        typ = self._canonical_type(getattr(expr, "resolved_type", None))
        has_payload_ref_container_type = self._type_is_user_exception_payload_ref_container(
            typ,
            caught_name,
        )
        if has_payload_ref_container_type and self._expr_yields_payload_ref_container_alias(expr, container_alias_names):
            return True
        if not isinstance(expr, HirCall):
            return has_payload_ref_container_type
        if getattr(expr, "kw_unpack_args", None):
            return False
        targets = self._call_target_functions(expr)
        if not targets:
            return False
        if not has_payload_ref_container_type and not all(
            self._type_is_user_exception_payload_ref_container(
                getattr(target, "return_type", None),
                caught_name,
            )
            for target in targets
        ):
            return False
        raw_args = list(getattr(expr, "args", []) or [])
        kwargs = getattr(expr, "kwargs", None) or {}
        receiver = self._payload_ref_method_receiver(expr)
        receiver_is_payload_ref = receiver is not None and (
            self._expr_is_payload_ref_alias(receiver, ref_alias_names)
            or self._expr_yields_payload_ref_alias(
                receiver,
                ref_alias_names,
                container_alias_names,
                caught_name,
            )
        )
        if receiver_is_payload_ref:
            for target in targets:
                if getattr(target, "_owner_class_name", None) != caught_name:
                    return False
                if not decorators_mark_const_method(getattr(target, "decorator_calls", [])):
                    return False
                params = list(getattr(target, "params", []) or [])
                if not params or params[0].name != "self":
                    return False
                if not self._function_uses_user_exception_payload_ref_param_read_only(
                    target,
                    params[0].name,
                    caught_name,
                    visiting=visiting,
                    require_param_ref_type=False,
                    allow_direct_borrowed_container_return=True,
                ):
                    return False
            return True
        candidate_args = [
            arg for arg in [*raw_args, *kwargs.values()]
            if self._expr_yields_payload_ref_alias(
                arg,
                ref_alias_names,
                container_alias_names,
                caught_name,
            )
            or self._expr_yields_payload_ref_container_alias(arg, container_alias_names)
        ]
        if not candidate_args:
            return False
        for target in targets:
            target_param = None
            for arg in candidate_args:
                param = self._payload_ref_call_param_for_arg(expr, target, arg)
                if param is not None:
                    target_param = param
                    break
            if target_param is None:
                return False
            if not self._function_uses_user_exception_payload_ref_param_read_only(
                target,
                target_param.name,
                caught_name,
                visiting=visiting,
                allow_direct_borrowed_return=True,
                allow_direct_borrowed_container_return=True,
            ):
                return False
        return True

    def _type_is_user_exception_payload_ref_container(self, typ, caught_name: str) -> bool:
        typ = self._canonical_type(typ)
        return isinstance(
            typ,
            (HirListType, HirIListType, HirDictType, HirTupleType, HirSetType, HirArrayType),
        ) and self._type_contains_ref_to_user_exception_class(typ, caught_name)

    def _return_syntactically_escapes_user_exception_payload_ref(
        self,
        expr,
        ref_alias_names: set[str],
        container_alias_names: set[str],
        caught_name: str,
    ) -> bool:
        if expr is None:
            return False
        if isinstance(expr, HirNameRef):
            return expr.name in ref_alias_names or expr.name in container_alias_names
        if isinstance(expr, HirAttr):
            if self._expr_references_names(expr.obj, container_alias_names):
                return self._expr_yields_payload_ref_alias(
                    expr,
                    ref_alias_names,
                    container_alias_names,
                    caught_name,
                ) or self._expr_yields_payload_ref_container_alias(expr, container_alias_names)
            return False
        if self._expr_yields_payload_ref_container_alias(expr, container_alias_names):
            return True
        if isinstance(expr, (HirRefExpr, HirCrefExpr)):
            return self._expr_references_names(expr.target, ref_alias_names | container_alias_names)
        if self._expr_yields_payload_ref_alias(
            expr,
            ref_alias_names,
            container_alias_names,
            caught_name,
        ):
            return True
        if isinstance(expr, (HirListLiteral, HirTupleLiteral, HirSetLiteral)):
            return any(
                self._return_syntactically_escapes_user_exception_payload_ref(
                    element,
                    ref_alias_names,
                    container_alias_names,
                    caught_name,
                )
                for element in expr.elements
            )
        if isinstance(expr, HirArrayConsExpr):
            return any(
                self._return_syntactically_escapes_user_exception_payload_ref(
                    element,
                    ref_alias_names,
                    container_alias_names,
                    caught_name,
                )
                for element in (expr.elements or [])
            )
        if isinstance(expr, HirDictLiteral):
            return any(
                self._return_syntactically_escapes_user_exception_payload_ref(
                    key,
                    ref_alias_names,
                    container_alias_names,
                    caught_name,
                )
                or self._return_syntactically_escapes_user_exception_payload_ref(
                    value,
                    ref_alias_names,
                    container_alias_names,
                    caught_name,
                )
                for key, value in expr.entries
            )
        return False

    def _stmt_uses_user_exception_payload_ref_mutably(
        self,
        stmt,
        ref_alias_names: set[str],
        container_alias_names: set[str],
        caught_name: str | None = None,
        visiting: set[tuple[int, str, str]] | None = None,
    ) -> bool:
        visiting = visiting or set()
        tracked_names = ref_alias_names | container_alias_names
        if not tracked_names:
            return False
        if isinstance(stmt, HirDel) and self._expr_references_names(stmt.target, tracked_names):
            return True
        if isinstance(stmt, HirAssign) and not isinstance(stmt.target, HirNameRef):
            if self._expr_references_names(stmt.target, tracked_names):
                return True
        for expr in self._stmt_expressions(stmt):
            for node in self._walk_expressions(expr):
                if not isinstance(node, HirCall):
                    continue
                callee = node.callee
                if not isinstance(callee, HirAttr):
                    continue
                receiver = self._payload_ref_method_receiver(node)
                if receiver is None:
                    receiver = callee.obj
                if self._expr_references_names(receiver, tracked_names):
                    if (
                        caught_name is not None
                        and self._payload_ref_method_receiver_is_safe_read_only(
                            node,
                            caught_name,
                            visiting=visiting,
                        )
                    ):
                        continue
                    return True
        return False

    def _stmt_uses_user_exception_payload_ref_lifetime_unsafely(
        self,
        stmt,
        ref_alias_names: set[str],
        container_alias_names: set[str],
        caught_name: str | None = None,
        visiting: set[tuple[int, str, str]] | None = None,
    ) -> bool:
        visiting = visiting or set()
        if not ref_alias_names and not container_alias_names:
            return False
        if isinstance(stmt, HirDel):
            return self._expr_references_names(
                stmt.target,
                ref_alias_names | container_alias_names,
            )
        if isinstance(stmt, HirAssign) and not isinstance(stmt.target, HirNameRef):
            if (
                isinstance(stmt.target, HirAttr)
                and self._payload_ref_mutated_container_name(stmt.target.obj) in container_alias_names
                and (
                    self._expr_yields_payload_ref_alias(
                        stmt.value,
                        ref_alias_names,
                        container_alias_names,
                        caught_name,
                    )
                    or self._expr_yields_payload_ref_container_alias(
                        stmt.value,
                        container_alias_names,
                    )
                )
            ):
                return False
            if self._assign_targets_user_exception_record_field_shadow(
                stmt.target,
                ref_alias_names,
                caught_name,
            ):
                return False
            if self._expr_references_names(stmt.target, ref_alias_names):
                return True
            if (
                not isinstance(stmt.target, HirSubscript)
                and self._expr_references_names(stmt.target, container_alias_names)
            ):
                return True
        for expr in self._stmt_expressions(stmt):
            for node in self._walk_expressions(expr):
                if not isinstance(node, HirCall):
                    continue
                callee = node.callee
                if not isinstance(callee, HirAttr):
                    continue
                receiver = self._payload_ref_method_receiver(node)
                if receiver is None:
                    receiver = callee.obj
                if self._expr_references_names(receiver, ref_alias_names):
                    if (
                        caught_name is not None
                        and self._payload_ref_method_receiver_is_safe_read_only(
                            node,
                            caught_name,
                            visiting=visiting,
                        )
                    ):
                        continue
                    return True
                if self._expr_references_names(receiver, container_alias_names):
                    if isinstance(receiver, HirNameRef) and callee.name in {"append", "add"}:
                        continue
                    return True
        return False

    def _assign_targets_user_exception_record_field_shadow(
        self,
        target,
        ref_alias_names: set[str],
        caught_name: str | None,
    ) -> bool:
        if caught_name is None or not isinstance(target, HirAttr):
            return False
        if target.name not in _ZERO_COST_RECORD_ONLY_BINDING_FIELDS:
            return False
        if target.name not in getattr(self, "_class_fields", {}).get(caught_name, {}):
            return False
        return self._expr_references_names(target.obj, ref_alias_names)

    def _expr_targets_global_storage(self, expr) -> bool:
        if isinstance(expr, HirNameRef):
            return bool(getattr(getattr(expr, "resolved_def", None), "is_global", False))
        if isinstance(expr, HirSubscript):
            return self._expr_targets_global_storage(expr.obj)
        if isinstance(expr, HirAttr):
            return self._expr_targets_global_storage(expr.obj)
        return False

    def _expr_targets_persistent_storage(self, expr, aliases: set[str]) -> bool:
        if self._expr_targets_global_storage(expr):
            return True
        if isinstance(expr, HirNameRef):
            return expr.name in aliases
        if isinstance(expr, HirSubscript):
            return self._expr_targets_persistent_storage(expr.obj, aliases)
        if isinstance(expr, HirAttr):
            return self._expr_targets_persistent_storage(expr.obj, aliases)
        return False

    def _payload_ref_escape_alias_info(
        self,
        body,
        payload_ref_names: set[str],
        caught_name: str,
        *,
        until_stmt=None,
        visiting: set[tuple[int, str, str]] | None = None,
    ) -> tuple[set[str], set[str]]:
        container_names: set[str] = set()
        if not payload_ref_names:
            return set(), set()
        known_ref_names = set(payload_ref_names)
        local_alias_groups: dict[str, set[str]] = {}

        def reset_local_alias(name: str) -> None:
            linked = set(local_alias_groups.get(name, {name}))
            for other in linked:
                if other == name:
                    continue
                other_group = set(local_alias_groups.get(other, {other}))
                other_group.discard(name)
                if len(other_group) > 1:
                    for member in other_group:
                        local_alias_groups[member] = set(other_group)
                else:
                    local_alias_groups.pop(other, None)
            local_alias_groups.pop(name, None)

        def link_local_alias(lhs: str, rhs: str) -> None:
            linked = set(local_alias_groups.get(lhs, {lhs})) | set(local_alias_groups.get(rhs, {rhs}))
            for name in linked:
                local_alias_groups[name] = set(linked)

        def local_alias_group(name: str) -> set[str]:
            return set(local_alias_groups.get(name, {name}))

        for stmt in self._walk_statements(body):
            if until_stmt is not None and stmt is until_stmt:
                break
            target_name = None
            value = None
            target_is_container_mutation = False
            if isinstance(stmt, HirVarDecl):
                target_name = stmt.name
                value = stmt.initializer
            elif isinstance(stmt, HirAssign) and isinstance(stmt.target, HirNameRef):
                target_name = stmt.target.name
                value = stmt.value
            elif isinstance(stmt, HirAssign) and isinstance(stmt.target, HirSubscript):
                target_name = self._payload_ref_mutated_container_name(stmt.target.obj)
                value = stmt.value
                target_is_container_mutation = True
            elif isinstance(stmt, HirAssign) and isinstance(stmt.target, HirAttr):
                target_name = self._payload_ref_mutated_container_name(stmt.target.obj)
                value = stmt.value
                target_is_container_mutation = True
            elif isinstance(stmt, HirExprStmt):
                mutation = self._payload_ref_container_mutation(stmt.expr)
                if mutation is not None:
                    target_name, value = mutation
                    target_is_container_mutation = True
            if target_name is None:
                continue
            value_is_payload_ref = self._expr_is_payload_ref_alias(
                value,
                known_ref_names,
            ) or self._expr_yields_payload_ref_alias(
                value,
                known_ref_names,
                container_names,
                caught_name,
            )
            value_is_payload_container = self._expr_is_payload_ref_container_alias(
                value,
                container_names,
            ) or self._expr_yields_payload_ref_container_alias(
                value,
                container_names,
            ) or self._expr_is_payload_ref_container_literal(
                value,
                known_ref_names | container_names,
            ) or self._expr_is_direct_borrowed_payload_ref_container_return(
                value,
                known_ref_names,
                container_names,
                caught_name,
                visiting=visiting or set(),
            )
            if target_is_container_mutation:
                for name in local_alias_group(target_name):
                    if value_is_payload_ref or value_is_payload_container:
                        container_names.add(name)
                        known_ref_names.discard(name)
                    else:
                        container_names.discard(name)
                        known_ref_names.discard(name)
                continue
            reset_local_alias(target_name)
            if value_is_payload_ref:
                known_ref_names.add(target_name)
                container_names.discard(target_name)
            elif value_is_payload_container:
                container_names.add(target_name)
                known_ref_names.discard(target_name)
            else:
                container_names.discard(target_name)
                known_ref_names.discard(target_name)
                if isinstance(value, HirNameRef):
                    link_local_alias(target_name, value.name)
        return known_ref_names, container_names

    def _payload_ref_mutated_container_name(self, expr) -> str | None:
        if isinstance(expr, HirNameRef):
            return expr.name
        return None

    def _payload_ref_container_mutation(self, expr) -> tuple[str, HirExpression] | None:
        if not isinstance(expr, HirCall):
            return None
        callee = expr.callee
        if (
            isinstance(callee, HirAttr)
            and callee.name in {"append", "add"}
            and len(expr.args) == 1
            and not expr.kwargs
            and not getattr(expr, "kw_unpack_args", None)
        ):
            target_name = self._payload_ref_mutated_container_name(callee.obj)
            if target_name is not None:
                return target_name, expr.args[0]
        return None

    def _expr_is_payload_ref_alias(self, expr, payload_ref_names: set[str]) -> bool:
        return isinstance(expr, HirNameRef) and expr.name in payload_ref_names

    def _expr_is_payload_ref_container_alias(self, expr, container_names: set[str]) -> bool:
        return isinstance(expr, HirNameRef) and expr.name in container_names

    def _expr_yields_payload_ref_container_alias(self, expr, container_names: set[str]) -> bool:
        if not isinstance(expr, HirExpression):
            return False
        if isinstance(expr, HirNameRef):
            return expr.name in container_names
        if isinstance(expr, HirAttr):
            return self._expr_references_names(expr.obj, container_names)
        if isinstance(expr, HirSubscript):
            return self._expr_references_names(expr.obj, container_names)
        return False

    def _expr_yields_payload_ref_alias(
        self,
        expr,
        payload_ref_names: set[str],
        container_names: set[str],
        caught_name: str,
    ) -> bool:
        if not isinstance(expr, HirExpression):
            return False
        if isinstance(expr, (HirRefExpr, HirCrefExpr)):
            return self._expr_references_names(expr.target, payload_ref_names | container_names)
        if not self._expr_references_names(expr, payload_ref_names | container_names):
            return False
        return self._type_contains_ref_to_user_exception_class(
            getattr(expr, "resolved_type", None),
            caught_name,
        )

    def _expr_is_payload_ref_container_literal(self, expr, payload_ref_names: set[str]) -> bool:
        if isinstance(expr, HirNameRef):
            return expr.name in payload_ref_names
        if isinstance(expr, HirListLiteral):
            return any(
                self._expr_references_names(element, payload_ref_names)
                or self._expr_is_payload_ref_container_literal(element, payload_ref_names)
                for element in expr.elements
            )
        if isinstance(expr, HirTupleLiteral):
            return any(
                self._expr_references_names(element, payload_ref_names)
                or self._expr_is_payload_ref_container_literal(element, payload_ref_names)
                for element in expr.elements
            )
        if isinstance(expr, HirSetLiteral):
            return any(
                self._expr_references_names(element, payload_ref_names)
                or self._expr_is_payload_ref_container_literal(element, payload_ref_names)
                for element in expr.elements
            )
        if isinstance(expr, HirArrayConsExpr):
            return any(
                self._expr_references_names(element, payload_ref_names)
                or self._expr_is_payload_ref_container_literal(element, payload_ref_names)
                for element in (expr.elements or [])
            )
        if isinstance(expr, HirDictLiteral):
            return any(
                self._expr_references_names(key, payload_ref_names)
                or self._expr_references_names(value, payload_ref_names)
                or self._expr_is_payload_ref_container_literal(key, payload_ref_names)
                or self._expr_is_payload_ref_container_literal(value, payload_ref_names)
                for key, value in expr.entries
            )
        return False

    def _type_contains_ref_to_user_exception_class(
        self,
        typ,
        class_name: str,
        visiting: set[int] | None = None,
    ) -> bool:
        typ = self._canonical_type(typ)
        if typ is None:
            return False
        if visiting is None:
            visiting = set()
        key = id(typ)
        if key in visiting:
            return False
        visiting.add(key)
        if isinstance(typ, (HirRefType, HirCrefType)):
            inner = self._canonical_type(typ.inner)
            if isinstance(inner, HirUnresolvedType) and inner.name == class_name:
                return True
            return self._type_contains_ref_to_user_exception_class(inner, class_name, visiting)
        child_types: list[HirType] = []
        if isinstance(typ, (HirListType, HirIListType, HirSetType, HirArrayType)):
            child_types.append(typ.inner)
        elif isinstance(typ, HirDictType):
            child_types.extend([typ.key, typ.value])
        elif isinstance(typ, HirTupleType):
            child_types.extend(typ.elements)
        elif is_variant_family_type(typ):
            child_types.extend(typ.members)
        elif isinstance(typ, HirFuncType):
            child_types.extend(typ.params)
            if typ.return_type is not None:
                child_types.append(typ.return_type)
        if child_types:
            return any(
                self._type_contains_ref_to_user_exception_class(child, class_name, visiting)
                for child in child_types
            )
        return any(
            self._type_contains_ref_to_user_exception_class(child, class_name, visiting)
            for child in direct_hir_children(typ)
            if isinstance(child, HirType)
        )

    def _function_has_unsupported_user_exception_payload_ref_escape(self, func: HirFunction) -> bool:
        for stmt in self._walk_statements(getattr(func, "body", []) or []):
            if not isinstance(stmt, HirTry):
                continue
            for caught_name, as_name, body in stmt.except_clauses:
                if not as_name or caught_name not in getattr(self, "_class_fields", {}):
                    continue
                aliases = self._except_binding_record_view_alias_info(as_name, body)[0]
                for nested in self._walk_statements(body):
                    if self._stmt_mutates_user_exception_payload_ref(
                        nested,
                        caught_name,
                        as_name,
                        aliases,
                        body,
                    ):
                        return True
                    if self._stmt_stores_user_exception_payload_ref_to_persistent_storage(
                        nested,
                        caught_name,
                        as_name,
                        aliases,
                        body,
                    ):
                        return True
                    if self._stmt_passes_user_exception_payload_ref_to_call(
                        nested,
                        caught_name,
                        as_name,
                        aliases,
                        body,
                    ):
                        return True
                    if (
                        isinstance(nested, HirReturn)
                        and self._return_escapes_user_exception_payload_ref(
                            nested,
                            caught_name,
                            as_name,
                            aliases,
                            body,
                        )
                    ):
                        return True
        return False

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
        if self._thrown_names_may_include_user_payload(caught_name, thrown_names):
            return _ZERO_COST_DYNAMIC_PAYLOAD_CLEANUP
        return None

    def _raise_supports_zero_cost_fast_path(
        self,
        stmt: HirRaise,
        visiting: set[int] | None = None,
        current_func: HirFunction | None = None,
        clean_callable_names: set[str] | None = None,
        clean_callable_list_names: set[str] | None = None,
        clean_callable_dict_names: set[str] | None = None,
        clean_callable_set_names: set[str] | None = None,
        clean_callable_tuple_names: set[str] | None = None,
        clean_callable_array_names: set[str] | None = None,
        clean_callable_list_iterator_names: set[str] | None = None,
        clean_callable_set_iterator_names: set[str] | None = None,
        clean_callable_tuple_iterator_names: set[str] | None = None,
        clean_callable_array_iterator_names: set[str] | None = None,
        clean_callable_dict_view_iterator_names: set[str] | None = None,
        legacy_callable_boundary_names: set[str] | None = None,
    ) -> bool:
        if self._is_exception_record_raise(stmt):
            return True
        if self._is_except_binding_reraise(stmt):
            return True
        if visiting is None:
            visiting = set()
        if stmt.expr is None:
            return False
        if self._is_user_exception_object_raise(stmt):
            if current_func is None:
                return True
            if self._expr_uses_dynamic_exception_abi_call(
                stmt.expr,
                current_func=current_func,
                clean_callable_names=clean_callable_names,
                clean_callable_list_names=clean_callable_list_names,
                clean_callable_dict_names=clean_callable_dict_names,
                clean_callable_set_names=clean_callable_set_names,
                clean_callable_tuple_names=clean_callable_tuple_names,
                clean_callable_array_names=clean_callable_array_names,
                clean_callable_list_iterator_names=clean_callable_list_iterator_names,
                clean_callable_set_iterator_names=clean_callable_set_iterator_names,
                clean_callable_tuple_iterator_names=clean_callable_tuple_iterator_names,
                clean_callable_array_iterator_names=clean_callable_array_iterator_names,
                clean_callable_dict_view_iterator_names=clean_callable_dict_view_iterator_names,
                legacy_callable_boundary_names=legacy_callable_boundary_names,
            ):
                return False
            return not self._expr_calls_explicit_exception_abi_function(
                stmt.expr,
                current_func,
                clean_callable_names=clean_callable_names,
                clean_callable_list_names=clean_callable_list_names,
                clean_callable_dict_names=clean_callable_dict_names,
                clean_callable_set_names=clean_callable_set_names,
                clean_callable_tuple_names=clean_callable_tuple_names,
                clean_callable_array_names=clean_callable_array_names,
                clean_callable_list_iterator_names=clean_callable_list_iterator_names,
                clean_callable_set_iterator_names=clean_callable_set_iterator_names,
                clean_callable_tuple_iterator_names=clean_callable_tuple_iterator_names,
                clean_callable_array_iterator_names=clean_callable_array_iterator_names,
                clean_callable_dict_view_iterator_names=clean_callable_dict_view_iterator_names,
                legacy_callable_boundary_names=legacy_callable_boundary_names,
            )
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
        clean_context = self._clean_callable_context_for_function(ctor)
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
                        **clean_context,
                    ):
                        continue
                    return False
                if isinstance(stmt, (HirReturn, HirBreak, HirContinue)):
                    return False
                if self._stmt_calls_explicit_exception_abi_function(stmt, ctor, **clean_context):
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
        *,
        clean_callable_names: set[str] | None = None,
        clean_callable_list_names: set[str] | None = None,
        clean_callable_dict_names: set[str] | None = None,
        clean_callable_set_names: set[str] | None = None,
        clean_callable_tuple_names: set[str] | None = None,
        clean_callable_array_names: set[str] | None = None,
        clean_callable_list_iterator_names: set[str] | None = None,
        clean_callable_set_iterator_names: set[str] | None = None,
        clean_callable_tuple_iterator_names: set[str] | None = None,
        clean_callable_array_iterator_names: set[str] | None = None,
        clean_callable_dict_view_iterator_names: set[str] | None = None,
        legacy_callable_boundary_names: set[str] | None = None,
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
        if self._expr_uses_dynamic_exception_abi_call(
            message_expr,
            current_func=ctor,
            clean_callable_names=clean_callable_names,
            clean_callable_list_names=clean_callable_list_names,
            clean_callable_dict_names=clean_callable_dict_names,
            clean_callable_set_names=clean_callable_set_names,
            clean_callable_tuple_names=clean_callable_tuple_names,
            clean_callable_array_names=clean_callable_array_names,
            clean_callable_list_iterator_names=clean_callable_list_iterator_names,
            clean_callable_set_iterator_names=clean_callable_set_iterator_names,
            clean_callable_tuple_iterator_names=clean_callable_tuple_iterator_names,
            clean_callable_array_iterator_names=clean_callable_array_iterator_names,
            clean_callable_dict_view_iterator_names=clean_callable_dict_view_iterator_names,
            legacy_callable_boundary_names=legacy_callable_boundary_names,
        ):
            return False
        for node in self._walk_expressions(message_expr):
            if not isinstance(node, HirCall):
                continue
            targets = self._call_target_functions(node)
            if not targets:
                if self._clean_callable_call_unwind_exception_names(
                    node,
                    current_func=ctor,
                    visiting=visiting,
                    clean_callable_names=clean_callable_names,
                    clean_callable_list_names=clean_callable_list_names,
                    clean_callable_dict_names=clean_callable_dict_names,
                    clean_callable_set_names=clean_callable_set_names,
                    clean_callable_tuple_names=clean_callable_tuple_names,
                    clean_callable_array_names=clean_callable_array_names,
                    clean_callable_list_iterator_names=clean_callable_list_iterator_names,
                    clean_callable_set_iterator_names=clean_callable_set_iterator_names,
                    clean_callable_tuple_iterator_names=clean_callable_tuple_iterator_names,
                    clean_callable_array_iterator_names=clean_callable_array_iterator_names,
                    clean_callable_dict_view_iterator_names=clean_callable_dict_view_iterator_names,
                    legacy_callable_boundary_names=legacy_callable_boundary_names,
                ) is not None:
                    continue
                return False
            for target in targets:
                if self._function_supports_zero_cost_fast_path(target):
                    continue
                if (
                    ctor is not None
                    and not self._call_target_uses_unbridgeable_explicit_exception_abi(node, target)
                ):
                    continue
                return False
        return True

    def _zero_cost_raise_supported_in_user_exception_ctor(
        self,
        stmt: HirRaise,
        ctor: HirFunction | None,
        visiting: set[int],
        *,
        clean_callable_names: set[str] | None = None,
        clean_callable_list_names: set[str] | None = None,
        clean_callable_dict_names: set[str] | None = None,
        clean_callable_set_names: set[str] | None = None,
        clean_callable_tuple_names: set[str] | None = None,
        clean_callable_array_names: set[str] | None = None,
        clean_callable_list_iterator_names: set[str] | None = None,
        clean_callable_set_iterator_names: set[str] | None = None,
        clean_callable_tuple_iterator_names: set[str] | None = None,
        clean_callable_array_iterator_names: set[str] | None = None,
        clean_callable_dict_view_iterator_names: set[str] | None = None,
        legacy_callable_boundary_names: set[str] | None = None,
    ) -> bool:
        if self._zero_cost_builtin_raise_supported_in_user_exception_ctor(
            stmt,
            ctor,
            visiting,
            clean_callable_names=clean_callable_names,
            clean_callable_list_names=clean_callable_list_names,
            clean_callable_dict_names=clean_callable_dict_names,
            clean_callable_set_names=clean_callable_set_names,
            clean_callable_tuple_names=clean_callable_tuple_names,
            clean_callable_array_names=clean_callable_array_names,
            clean_callable_list_iterator_names=clean_callable_list_iterator_names,
            clean_callable_set_iterator_names=clean_callable_set_iterator_names,
            clean_callable_tuple_iterator_names=clean_callable_tuple_iterator_names,
            clean_callable_array_iterator_names=clean_callable_array_iterator_names,
            clean_callable_dict_view_iterator_names=clean_callable_dict_view_iterator_names,
            legacy_callable_boundary_names=legacy_callable_boundary_names,
        ):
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
                if self._expr_uses_dynamic_exception_abi_call(
                    arg,
                    current_func=ctor,
                    clean_callable_names=clean_callable_names,
                    clean_callable_list_names=clean_callable_list_names,
                    clean_callable_dict_names=clean_callable_dict_names,
                    clean_callable_set_names=clean_callable_set_names,
                    clean_callable_tuple_names=clean_callable_tuple_names,
                    clean_callable_array_names=clean_callable_array_names,
                    clean_callable_list_iterator_names=clean_callable_list_iterator_names,
                    clean_callable_set_iterator_names=clean_callable_set_iterator_names,
                    clean_callable_tuple_iterator_names=clean_callable_tuple_iterator_names,
                    clean_callable_array_iterator_names=clean_callable_array_iterator_names,
                    clean_callable_dict_view_iterator_names=clean_callable_dict_view_iterator_names,
                    legacy_callable_boundary_names=legacy_callable_boundary_names,
                ):
                    return False
                if ctor is not None and self._expr_calls_explicit_exception_abi_function(
                    arg,
                    ctor,
                    clean_callable_names=clean_callable_names,
                    clean_callable_list_names=clean_callable_list_names,
                    clean_callable_dict_names=clean_callable_dict_names,
                    clean_callable_set_names=clean_callable_set_names,
                    clean_callable_tuple_names=clean_callable_tuple_names,
                    clean_callable_array_names=clean_callable_array_names,
                    clean_callable_list_iterator_names=clean_callable_list_iterator_names,
                    clean_callable_set_iterator_names=clean_callable_set_iterator_names,
                    clean_callable_tuple_iterator_names=clean_callable_tuple_iterator_names,
                    clean_callable_array_iterator_names=clean_callable_array_iterator_names,
                    clean_callable_dict_view_iterator_names=clean_callable_dict_view_iterator_names,
                    legacy_callable_boundary_names=legacy_callable_boundary_names,
                ):
                    return False
        return self._raise_supports_zero_cost_fast_path(stmt, visiting=visiting)

    def _zero_cost_expr_is_call_free(self, expr) -> bool:
        return not any(isinstance(node, HirCall) for node in self._walk_expressions(expr))

    def _var_decl_supports_zero_cost_fast_path(
        self,
        stmt: HirVarDecl,
        current_func: HirFunction | None,
        *,
        clean_callable_names: set[str] | None = None,
        clean_callable_list_names: set[str] | None = None,
        clean_callable_dict_names: set[str] | None = None,
        clean_callable_set_names: set[str] | None = None,
        clean_callable_tuple_names: set[str] | None = None,
        clean_callable_array_names: set[str] | None = None,
        clean_callable_list_iterator_names: set[str] | None = None,
        clean_callable_set_iterator_names: set[str] | None = None,
        clean_callable_tuple_iterator_names: set[str] | None = None,
        clean_callable_array_iterator_names: set[str] | None = None,
        clean_callable_dict_view_iterator_names: set[str] | None = None,
        legacy_callable_boundary_names: set[str] | None = None,
    ) -> bool:
        typ = stmt.type_annotation or stmt.resolved_type
        if not isinstance(current_func, HirFunction):
            return False
        typ = self._canonical_type(typ)
        clean_callable_names = clean_callable_names or self._clean_callable_param_names(current_func)
        if isinstance(typ, HirFuncType):
            if stmt.initializer is None:
                return True
            if (
                self._callable_decl_has_later_legacy_redefinition(stmt)
                and (
                    self._expr_is_legacy_callable_boundary_source(stmt.initializer)
                    or self._expr_is_clean_callable_value_or_storage_element(
                        stmt.initializer,
                        clean_callable_names=clean_callable_names,
                        clean_callable_list_names=clean_callable_list_names,
                        clean_callable_dict_names=clean_callable_dict_names,
                        clean_callable_tuple_names=clean_callable_tuple_names,
                        clean_callable_array_names=clean_callable_array_names,
                    )
                    or self._callable_target_can_use_clean_abi(getattr(stmt, "_function_alias", None))
                )
            ):
                return True
            if (
                stmt.name not in clean_callable_names
                and self._expr_is_legacy_callable_boundary_source(stmt.initializer)
            ):
                return True
            return self._expr_is_clean_callable_value_or_storage_element(
                stmt.initializer,
                clean_callable_names=clean_callable_names,
                clean_callable_list_names=clean_callable_list_names,
                clean_callable_dict_names=clean_callable_dict_names,
                clean_callable_tuple_names=clean_callable_tuple_names,
                clean_callable_array_names=clean_callable_array_names,
            )
        if self._type_supports_zero_cost_fast_path(typ):
            return True
        if self._local_exact_class_value_decl_supports_zero_cost_fast_path(stmt, typ):
            return True
        if isinstance(typ, HirTupleType) and self._tuple_decl_uses_clean_callable_storage(
            stmt,
            clean_callable_names,
            clean_callable_tuple_names,
        ):
            return True
        if isinstance(typ, HirArrayType) and self._array_decl_uses_clean_callable_storage(
            stmt,
            clean_callable_names,
            clean_callable_array_names,
        ):
            return True
        if self._list_iterator_decl_uses_clean_callable_storage(
            stmt,
            clean_callable_list_names,
            clean_callable_list_iterator_names,
            clean_callable_dict_names,
            clean_callable_tuple_names,
        ):
            return True
        if self._set_iterator_decl_uses_clean_callable_storage(
            stmt,
            clean_callable_set_names,
            clean_callable_set_iterator_names,
        ):
            return True
        if self._tuple_iterator_decl_uses_clean_callable_storage(
            stmt,
            clean_callable_tuple_names,
            clean_callable_tuple_iterator_names,
        ):
            return True
        if self._array_iterator_decl_uses_clean_callable_storage(
            stmt,
            clean_callable_array_names,
            clean_callable_array_iterator_names,
        ):
            return True
        if self._dict_view_iterator_decl_uses_clean_callable_storage(
            stmt,
            clean_callable_dict_names,
            clean_callable_dict_view_iterator_names,
        ):
            return True
        if not isinstance(typ, (HirListType, HirDictType, HirSetType)):
            return False
        if (
            self._list_decl_uses_clean_callable_storage(
                stmt,
                clean_callable_names,
                clean_callable_list_names,
                clean_callable_tuple_names,
            )
            or self._dict_decl_uses_clean_callable_storage(
                stmt,
                clean_callable_names,
                clean_list_names=clean_callable_list_names,
                clean_dict_names=clean_callable_dict_names,
                clean_tuple_names=clean_callable_tuple_names,
            )
            or self._set_decl_uses_clean_callable_storage(
                stmt,
                clean_callable_names,
                clean_callable_set_names,
            )
        ):
            return self._function_signature_supports_no_unwind_container_fast_path(current_func)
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
        clean_context = self._clean_callable_context_before_try(stmt, current_func)
        if stmt.except_clauses or not getattr(stmt, "finally_body", None):
            return False
        if not self._finally_body_supports_zero_cost_cleanup(
            stmt.finally_body,
            allow_calls=True,
            visiting=visiting,
            current_func=current_func,
            allow_nested_non_unwinding_try=True,
            clean_callable_names=clean_context["clean_callable_names"],
            clean_callable_list_names=clean_context["clean_callable_list_names"],
            clean_callable_dict_names=clean_context["clean_callable_dict_names"],
            clean_callable_set_names=clean_context["clean_callable_set_names"],
            clean_callable_tuple_names=clean_context["clean_callable_tuple_names"],
            clean_callable_array_names=clean_context["clean_callable_array_names"],
            clean_callable_list_iterator_names=clean_context["clean_callable_list_iterator_names"],
            clean_callable_set_iterator_names=clean_context["clean_callable_set_iterator_names"],
            clean_callable_tuple_iterator_names=clean_context["clean_callable_tuple_iterator_names"],
            clean_callable_array_iterator_names=clean_context["clean_callable_array_iterator_names"],
            clean_callable_dict_view_iterator_names=clean_context["clean_callable_dict_view_iterator_names"],
            legacy_callable_boundary_names=clean_context["legacy_callable_boundary_names"],
        ):
            return False
        return self._try_finally_normal_only_try_body_supports_zero_cost(
            stmt.body,
            current_func,
            visiting,
            clean_context=clean_context,
        )

    def _try_finally_normal_only_try_body_supports_zero_cost(
        self,
        body,
        current_func: HirFunction | None,
        visiting: set[int] | None,
        clean_context: dict[str, set[str]] | None = None,
    ) -> bool:
        if clean_context is None:
            clean_context = self._clean_callable_context_for_function(current_func)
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
                return False
            if isinstance(nested, (HirRaise, HirReturn, HirBreak, HirContinue, HirFor, HirWhile, HirFunction)):
                return False
            if isinstance(nested, HirVarDecl) and not self._var_decl_supports_zero_cost_fast_path(
                nested,
                current_func,
                clean_callable_names=clean_context["clean_callable_names"],
                clean_callable_list_names=clean_context["clean_callable_list_names"],
                clean_callable_dict_names=clean_context["clean_callable_dict_names"],
                clean_callable_set_names=clean_context["clean_callable_set_names"],
                clean_callable_tuple_names=clean_context["clean_callable_tuple_names"],
                clean_callable_list_iterator_names=clean_context["clean_callable_list_iterator_names"],
                clean_callable_set_iterator_names=clean_context["clean_callable_set_iterator_names"],
                clean_callable_tuple_iterator_names=clean_context["clean_callable_tuple_iterator_names"],
                clean_callable_dict_view_iterator_names=clean_context["clean_callable_dict_view_iterator_names"],
                legacy_callable_boundary_names=clean_context["legacy_callable_boundary_names"],
            ):
                return False
            if isinstance(nested, HirDel) and not self._del_stmt_supports_zero_cost_fast_path(nested):
                return False
            if self._stmt_calls_explicit_exception_abi_function(
                nested,
                current_func,
                clean_callable_names=clean_context["clean_callable_names"],
                clean_callable_list_names=clean_context["clean_callable_list_names"],
                clean_callable_dict_names=clean_context["clean_callable_dict_names"],
                clean_callable_set_names=clean_context["clean_callable_set_names"],
                clean_callable_tuple_names=clean_context["clean_callable_tuple_names"],
                clean_callable_list_iterator_names=clean_context["clean_callable_list_iterator_names"],
                clean_callable_set_iterator_names=clean_context["clean_callable_set_iterator_names"],
                clean_callable_tuple_iterator_names=clean_context["clean_callable_tuple_iterator_names"],
                clean_callable_dict_view_iterator_names=clean_context["clean_callable_dict_view_iterator_names"],
                legacy_callable_boundary_names=clean_context["legacy_callable_boundary_names"],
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
        clean_context = self._clean_callable_context_before_try(stmt, current_func)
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
            clean_callable_names=clean_context["clean_callable_names"],
            clean_callable_list_names=clean_context["clean_callable_list_names"],
            clean_callable_dict_names=clean_context["clean_callable_dict_names"],
            clean_callable_set_names=clean_context["clean_callable_set_names"],
            clean_callable_tuple_names=clean_context["clean_callable_tuple_names"],
            clean_callable_array_names=clean_context["clean_callable_array_names"],
            clean_callable_list_iterator_names=clean_context["clean_callable_list_iterator_names"],
            clean_callable_set_iterator_names=clean_context["clean_callable_set_iterator_names"],
            clean_callable_tuple_iterator_names=clean_context["clean_callable_tuple_iterator_names"],
            clean_callable_array_iterator_names=clean_context["clean_callable_array_iterator_names"],
            clean_callable_dict_view_iterator_names=clean_context["clean_callable_dict_view_iterator_names"],
            legacy_callable_boundary_names=clean_context["legacy_callable_boundary_names"],
        ):
            return False
        if (
            self._finally_body_contains_call(stmt.finally_body)
            and not self._finally_body_calls_are_in_zero_cost_exit_statements(
                stmt.finally_body,
                current_func=current_func,
            )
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
                clean_callable_names=clean_context["clean_callable_names"],
                clean_callable_list_names=clean_context["clean_callable_list_names"],
                clean_callable_dict_names=clean_context["clean_callable_dict_names"],
                clean_callable_set_names=clean_context["clean_callable_set_names"],
                clean_callable_tuple_names=clean_context["clean_callable_tuple_names"],
                clean_callable_list_iterator_names=clean_context["clean_callable_list_iterator_names"],
                clean_callable_set_iterator_names=clean_context["clean_callable_set_iterator_names"],
                clean_callable_tuple_iterator_names=clean_context["clean_callable_tuple_iterator_names"],
                clean_callable_dict_view_iterator_names=clean_context["clean_callable_dict_view_iterator_names"],
                legacy_callable_boundary_names=clean_context["legacy_callable_boundary_names"],
            ):
                return False
            if isinstance(nested, HirDel) and not self._del_stmt_supports_zero_cost_fast_path(nested):
                return False
            if self._stmt_calls_explicit_exception_abi_function(
                nested,
                current_func,
                clean_callable_names=clean_context["clean_callable_names"],
                clean_callable_list_names=clean_context["clean_callable_list_names"],
                clean_callable_dict_names=clean_context["clean_callable_dict_names"],
                clean_callable_set_names=clean_context["clean_callable_set_names"],
                clean_callable_tuple_names=clean_context["clean_callable_tuple_names"],
                clean_callable_list_iterator_names=clean_context["clean_callable_list_iterator_names"],
                clean_callable_set_iterator_names=clean_context["clean_callable_set_iterator_names"],
                clean_callable_tuple_iterator_names=clean_context["clean_callable_tuple_iterator_names"],
                clean_callable_dict_view_iterator_names=clean_context["clean_callable_dict_view_iterator_names"],
                legacy_callable_boundary_names=clean_context["legacy_callable_boundary_names"],
            ):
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
        clean_context = self._clean_callable_context_before_try(stmt, current_func)
        thrown_names = self._body_unwind_exception_names_in_zero_cost_context(
            stmt.body,
            current_func,
            visiting,
            clean_callable_names=clean_context["clean_callable_names"],
            clean_callable_list_names=clean_context["clean_callable_list_names"],
            clean_callable_dict_names=clean_context["clean_callable_dict_names"],
            clean_callable_set_names=clean_context["clean_callable_set_names"],
            clean_callable_tuple_names=clean_context["clean_callable_tuple_names"],
            clean_callable_array_names=clean_context["clean_callable_array_names"],
            clean_callable_list_iterator_names=clean_context["clean_callable_list_iterator_names"],
            clean_callable_set_iterator_names=clean_context["clean_callable_set_iterator_names"],
            clean_callable_tuple_iterator_names=clean_context["clean_callable_tuple_iterator_names"],
            clean_callable_array_iterator_names=clean_context["clean_callable_array_iterator_names"],
            clean_callable_dict_view_iterator_names=clean_context["clean_callable_dict_view_iterator_names"],
            legacy_callable_boundary_names=clean_context["legacy_callable_boundary_names"],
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
        clean_callable_names: set[str] | None = None,
        clean_callable_list_names: set[str] | None = None,
        clean_callable_dict_names: set[str] | None = None,
        clean_callable_set_names: set[str] | None = None,
        clean_callable_tuple_names: set[str] | None = None,
        clean_callable_array_names: set[str] | None = None,
        clean_callable_list_iterator_names: set[str] | None = None,
        clean_callable_set_iterator_names: set[str] | None = None,
        clean_callable_tuple_iterator_names: set[str] | None = None,
        clean_callable_array_iterator_names: set[str] | None = None,
        clean_callable_dict_view_iterator_names: set[str] | None = None,
        legacy_callable_boundary_names: set[str] | None = None,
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
            clean_callable_names=clean_callable_names,
            clean_callable_list_names=clean_callable_list_names,
            clean_callable_dict_names=clean_callable_dict_names,
            clean_callable_set_names=clean_callable_set_names,
            clean_callable_tuple_names=clean_callable_tuple_names,
            clean_callable_array_names=clean_callable_array_names,
            clean_callable_list_iterator_names=clean_callable_list_iterator_names,
            clean_callable_set_iterator_names=clean_callable_set_iterator_names,
            clean_callable_tuple_iterator_names=clean_callable_tuple_iterator_names,
            clean_callable_array_iterator_names=clean_callable_array_iterator_names,
            clean_callable_dict_view_iterator_names=clean_callable_dict_view_iterator_names,
            legacy_callable_boundary_names=legacy_callable_boundary_names,
        ):
            return False
        supported, saw_return = self._try_finally_return_body_supports_zero_cost(
            stmt.body,
            current_func,
            visiting,
            clean_callable_names=clean_callable_names,
            clean_callable_list_names=clean_callable_list_names,
            clean_callable_dict_names=clean_callable_dict_names,
            clean_callable_set_names=clean_callable_set_names,
            clean_callable_tuple_names=clean_callable_tuple_names,
            clean_callable_array_names=clean_callable_array_names,
            clean_callable_list_iterator_names=clean_callable_list_iterator_names,
            clean_callable_set_iterator_names=clean_callable_set_iterator_names,
            clean_callable_tuple_iterator_names=clean_callable_tuple_iterator_names,
            clean_callable_array_iterator_names=clean_callable_array_iterator_names,
            clean_callable_dict_view_iterator_names=clean_callable_dict_view_iterator_names,
            legacy_callable_boundary_names=legacy_callable_boundary_names,
        )
        return supported and saw_return

    def _try_except_return_control_flow_supports_zero_cost(
        self,
        stmt: HirTry,
        current_func: HirFunction | None,
        visiting: set[int] | None,
        *,
        clean_callable_names: set[str] | None = None,
        clean_callable_list_names: set[str] | None = None,
        clean_callable_dict_names: set[str] | None = None,
        clean_callable_set_names: set[str] | None = None,
        clean_callable_tuple_names: set[str] | None = None,
        clean_callable_array_names: set[str] | None = None,
        clean_callable_list_iterator_names: set[str] | None = None,
        clean_callable_set_iterator_names: set[str] | None = None,
        clean_callable_tuple_iterator_names: set[str] | None = None,
        clean_callable_array_iterator_names: set[str] | None = None,
        clean_callable_dict_view_iterator_names: set[str] | None = None,
        legacy_callable_boundary_names: set[str] | None = None,
    ) -> bool:
        if not stmt.except_clauses or getattr(stmt, "finally_body", None):
            return False
        supported, saw_return = self._try_finally_return_body_supports_zero_cost(
            stmt.body,
            current_func,
            visiting,
            clean_callable_names=clean_callable_names,
            clean_callable_list_names=clean_callable_list_names,
            clean_callable_dict_names=clean_callable_dict_names,
            clean_callable_set_names=clean_callable_set_names,
            clean_callable_tuple_names=clean_callable_tuple_names,
            clean_callable_array_names=clean_callable_array_names,
            clean_callable_list_iterator_names=clean_callable_list_iterator_names,
            clean_callable_set_iterator_names=clean_callable_set_iterator_names,
            clean_callable_tuple_iterator_names=clean_callable_tuple_iterator_names,
            clean_callable_array_iterator_names=clean_callable_array_iterator_names,
            clean_callable_dict_view_iterator_names=clean_callable_dict_view_iterator_names,
            legacy_callable_boundary_names=legacy_callable_boundary_names,
        )
        if not supported:
            return False
        for _, _, except_body in stmt.except_clauses:
            supported, branch_saw = self._try_finally_return_body_supports_zero_cost(
                except_body,
                current_func,
                visiting,
                clean_callable_names=clean_callable_names,
                clean_callable_list_names=clean_callable_list_names,
                clean_callable_dict_names=clean_callable_dict_names,
                clean_callable_set_names=clean_callable_set_names,
                clean_callable_tuple_names=clean_callable_tuple_names,
                clean_callable_array_names=clean_callable_array_names,
                clean_callable_list_iterator_names=clean_callable_list_iterator_names,
                clean_callable_set_iterator_names=clean_callable_set_iterator_names,
                clean_callable_tuple_iterator_names=clean_callable_tuple_iterator_names,
                clean_callable_array_iterator_names=clean_callable_array_iterator_names,
                clean_callable_dict_view_iterator_names=clean_callable_dict_view_iterator_names,
                legacy_callable_boundary_names=legacy_callable_boundary_names,
            )
            if not supported:
                return False
            saw_return = saw_return or branch_saw
        return saw_return

    def _try_finally_supports_zero_cost_loop_exit_cleanup(
        self,
        stmt: HirTry,
        current_func: HirFunction | None = None,
        visiting: set[int] | None = None,
        clean_callable_names: set[str] | None = None,
        clean_callable_list_names: set[str] | None = None,
        clean_callable_dict_names: set[str] | None = None,
        clean_callable_set_names: set[str] | None = None,
        clean_callable_tuple_names: set[str] | None = None,
        clean_callable_array_names: set[str] | None = None,
        clean_callable_list_iterator_names: set[str] | None = None,
        clean_callable_set_iterator_names: set[str] | None = None,
        clean_callable_tuple_iterator_names: set[str] | None = None,
        clean_callable_array_iterator_names: set[str] | None = None,
        clean_callable_dict_view_iterator_names: set[str] | None = None,
        legacy_callable_boundary_names: set[str] | None = None,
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
            clean_callable_names=clean_callable_names,
            clean_callable_list_names=clean_callable_list_names,
            clean_callable_dict_names=clean_callable_dict_names,
            clean_callable_set_names=clean_callable_set_names,
            clean_callable_tuple_names=clean_callable_tuple_names,
            clean_callable_array_names=clean_callable_array_names,
            clean_callable_list_iterator_names=clean_callable_list_iterator_names,
            clean_callable_set_iterator_names=clean_callable_set_iterator_names,
            clean_callable_tuple_iterator_names=clean_callable_tuple_iterator_names,
            clean_callable_array_iterator_names=clean_callable_array_iterator_names,
            clean_callable_dict_view_iterator_names=clean_callable_dict_view_iterator_names,
            legacy_callable_boundary_names=legacy_callable_boundary_names,
        ):
            return False
        supported, saw_loop_exit = self._try_finally_loop_exit_body_supports_zero_cost(
            stmt.body,
            current_func,
            visiting,
            clean_callable_names=clean_callable_names,
            clean_callable_list_names=clean_callable_list_names,
            clean_callable_dict_names=clean_callable_dict_names,
            clean_callable_set_names=clean_callable_set_names,
            clean_callable_tuple_names=clean_callable_tuple_names,
            clean_callable_array_names=clean_callable_array_names,
            clean_callable_list_iterator_names=clean_callable_list_iterator_names,
            clean_callable_set_iterator_names=clean_callable_set_iterator_names,
            clean_callable_tuple_iterator_names=clean_callable_tuple_iterator_names,
            clean_callable_array_iterator_names=clean_callable_array_iterator_names,
            clean_callable_dict_view_iterator_names=clean_callable_dict_view_iterator_names,
            legacy_callable_boundary_names=legacy_callable_boundary_names,
        )
        return supported and saw_loop_exit

    def _try_finally_return_body_supports_zero_cost(
        self,
        body,
        current_func: HirFunction | None,
        visiting: set[int] | None,
        clean_callable_names: set[str] | None = None,
        clean_callable_list_names: set[str] | None = None,
        clean_callable_dict_names: set[str] | None = None,
        clean_callable_set_names: set[str] | None = None,
        clean_callable_tuple_names: set[str] | None = None,
        clean_callable_array_names: set[str] | None = None,
        clean_callable_list_iterator_names: set[str] | None = None,
        clean_callable_set_iterator_names: set[str] | None = None,
        clean_callable_tuple_iterator_names: set[str] | None = None,
        clean_callable_array_iterator_names: set[str] | None = None,
        clean_callable_dict_view_iterator_names: set[str] | None = None,
        legacy_callable_boundary_names: set[str] | None = None,
    ) -> tuple[bool, bool]:
        saw_return = False
        clean_context = self._normalized_clean_callable_context(
            current_func,
            clean_callable_names=clean_callable_names,
            clean_callable_list_names=clean_callable_list_names,
            clean_callable_dict_names=clean_callable_dict_names,
            clean_callable_set_names=clean_callable_set_names,
            clean_callable_tuple_names=clean_callable_tuple_names,
            clean_callable_array_names=clean_callable_array_names,
            clean_callable_list_iterator_names=clean_callable_list_iterator_names,
            clean_callable_set_iterator_names=clean_callable_set_iterator_names,
            clean_callable_tuple_iterator_names=clean_callable_tuple_iterator_names,
            clean_callable_array_iterator_names=clean_callable_array_iterator_names,
            clean_callable_dict_view_iterator_names=clean_callable_dict_view_iterator_names,
            legacy_callable_boundary_names=legacy_callable_boundary_names,
        )
        clean_callable_names = clean_context["clean_callable_names"]
        clean_callable_list_names = clean_context["clean_callable_list_names"]
        clean_callable_dict_names = clean_context["clean_callable_dict_names"]
        clean_callable_set_names = clean_context["clean_callable_set_names"]
        clean_callable_tuple_names = clean_context["clean_callable_tuple_names"]
        clean_callable_array_names = clean_context["clean_callable_array_names"]
        clean_callable_list_iterator_names = clean_context["clean_callable_list_iterator_names"]
        clean_callable_set_iterator_names = clean_context["clean_callable_set_iterator_names"]
        clean_callable_tuple_iterator_names = clean_context["clean_callable_tuple_iterator_names"]
        clean_callable_array_iterator_names = clean_context["clean_callable_array_iterator_names"]
        clean_callable_dict_view_iterator_names = clean_context["clean_callable_dict_view_iterator_names"]
        legacy_callable_boundary_names = clean_context["legacy_callable_boundary_names"]
        for nested in body:
            if isinstance(nested, HirReturn):
                if self._stmt_contains_call_expr(nested) and not self._stmt_calls_only_zero_cost_direct_or_clean_callable_functions(
                    nested,
                    current_func=current_func,
                    clean_callable_names=clean_callable_names,
                    clean_callable_list_names=clean_callable_list_names,
                    clean_callable_dict_names=clean_callable_dict_names,
                    clean_callable_set_names=clean_callable_set_names,
                    clean_callable_tuple_names=clean_callable_tuple_names,
                    clean_callable_array_names=clean_callable_array_names,
                    clean_callable_array_iterator_names=clean_callable_array_iterator_names,
                    legacy_callable_boundary_names=legacy_callable_boundary_names,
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
                    set(clean_callable_names),
                    set(clean_callable_list_names),
                    set(clean_callable_dict_names),
                    set(clean_callable_set_names),
                    set(clean_callable_tuple_names),
                    set(clean_callable_array_names),
                    set(clean_callable_list_iterator_names),
                    set(clean_callable_set_iterator_names),
                    set(clean_callable_tuple_iterator_names),
                    set(clean_callable_array_iterator_names),
                    set(clean_callable_dict_view_iterator_names),
                    set(legacy_callable_boundary_names),
                )
                if not supported:
                    return False, saw_return
                saw_return = saw_return or branch_saw
                for _, elif_body in nested.elif_clauses:
                    supported, branch_saw = self._try_finally_return_body_supports_zero_cost(
                        elif_body,
                        current_func,
                        visiting,
                        set(clean_callable_names),
                        set(clean_callable_list_names),
                        set(clean_callable_dict_names),
                        set(clean_callable_set_names),
                        set(clean_callable_tuple_names),
                        set(clean_callable_array_names),
                        set(clean_callable_list_iterator_names),
                        set(clean_callable_set_iterator_names),
                        set(clean_callable_tuple_iterator_names),
                        set(clean_callable_array_iterator_names),
                        set(clean_callable_dict_view_iterator_names),
                        set(legacy_callable_boundary_names),
                    )
                    if not supported:
                        return False, saw_return
                    saw_return = saw_return or branch_saw
                if nested.else_body:
                    supported, branch_saw = self._try_finally_return_body_supports_zero_cost(
                        nested.else_body,
                        current_func,
                        visiting,
                        set(clean_callable_names),
                        set(clean_callable_list_names),
                        set(clean_callable_dict_names),
                        set(clean_callable_set_names),
                        set(clean_callable_tuple_names),
                        set(clean_callable_array_names),
                        set(clean_callable_list_iterator_names),
                        set(clean_callable_set_iterator_names),
                        set(clean_callable_tuple_iterator_names),
                        set(clean_callable_array_iterator_names),
                        set(clean_callable_dict_view_iterator_names),
                        set(legacy_callable_boundary_names),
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
                        set(clean_callable_names),
                        set(clean_callable_list_names),
                        set(clean_callable_dict_names),
                        set(clean_callable_set_names),
                        set(clean_callable_tuple_names),
                        set(clean_callable_array_names),
                        set(clean_callable_list_iterator_names),
                        set(clean_callable_set_iterator_names),
                        set(clean_callable_tuple_iterator_names),
                        set(clean_callable_array_iterator_names),
                        set(clean_callable_dict_view_iterator_names),
                        set(legacy_callable_boundary_names),
                    )
                    if not supported:
                        return False, saw_return
                    saw_return = saw_return or branch_saw
                continue
            if isinstance(nested, HirFor):
                if self._stmt_uses_dynamic_exception_abi_call(
                    nested,
                    current_func=current_func,
                    clean_callable_names=clean_callable_names,
                    clean_callable_list_names=clean_callable_list_names,
                    clean_callable_dict_names=clean_callable_dict_names,
                    clean_callable_set_names=clean_callable_set_names,
                    clean_callable_tuple_names=clean_callable_tuple_names,
                    clean_callable_array_names=clean_callable_array_names,
                    clean_callable_list_iterator_names=clean_callable_list_iterator_names,
                    clean_callable_set_iterator_names=clean_callable_set_iterator_names,
                    clean_callable_tuple_iterator_names=clean_callable_tuple_iterator_names,
                    clean_callable_array_iterator_names=clean_callable_array_iterator_names,
                    clean_callable_dict_view_iterator_names=clean_callable_dict_view_iterator_names,
                    legacy_callable_boundary_names=legacy_callable_boundary_names,
                    allow_clean_vref_dispatch=True,
                ):
                    return False, saw_return
                if self._stmt_calls_explicit_exception_abi_function(
                    nested,
                    current_func,
                    clean_callable_names=clean_callable_names,
                    clean_callable_list_names=clean_callable_list_names,
                    clean_callable_dict_names=clean_callable_dict_names,
                    clean_callable_set_names=clean_callable_set_names,
                    clean_callable_tuple_names=clean_callable_tuple_names,
                    clean_callable_array_names=clean_callable_array_names,
                    clean_callable_list_iterator_names=clean_callable_list_iterator_names,
                    clean_callable_set_iterator_names=clean_callable_set_iterator_names,
                    clean_callable_tuple_iterator_names=clean_callable_tuple_iterator_names,
                    clean_callable_array_iterator_names=clean_callable_array_iterator_names,
                    clean_callable_dict_view_iterator_names=clean_callable_dict_view_iterator_names,
                    legacy_callable_boundary_names=legacy_callable_boundary_names,
                ):
                    return False, saw_return
                loop_clean_callable_names = set(clean_callable_names)
                loop_clean_callable_list_names = set(clean_callable_list_names)
                loop_clean_callable_dict_names = set(clean_callable_dict_names)
                loop_clean_callable_set_names = set(clean_callable_set_names)
                loop_clean_callable_tuple_names = set(clean_callable_tuple_names)
                loop_clean_callable_array_names = set(clean_callable_array_names)
                loop_clean_callable_list_iterator_names = set(clean_callable_list_iterator_names)
                loop_clean_callable_set_iterator_names = set(clean_callable_set_iterator_names)
                loop_clean_callable_tuple_iterator_names = set(clean_callable_tuple_iterator_names)
                loop_clean_callable_array_iterator_names = set(clean_callable_array_iterator_names)
                loop_clean_callable_dict_view_iterator_names = set(clean_callable_dict_view_iterator_names)
                loop_clean_callable_names.update(
                    self._clean_callable_targets_from_list_loop(
                        nested,
                        loop_clean_callable_list_names,
                        loop_clean_callable_tuple_names,
                        loop_clean_callable_dict_names,
                    )
                )
                loop_clean_callable_names.update(
                    self._clean_callable_targets_from_set_loop(nested, loop_clean_callable_set_names)
                )
                loop_clean_callable_names.update(
                    self._clean_callable_targets_from_tuple_loop(nested, loop_clean_callable_tuple_names)
                )
                loop_clean_callable_names.update(
                    self._clean_callable_targets_from_array_loop(nested, loop_clean_callable_array_names)
                )
                loop_clean_callable_names.update(
                    self._clean_callable_targets_from_list_iterator_loop(nested, loop_clean_callable_list_iterator_names)
                )
                loop_clean_callable_names.update(
                    self._clean_callable_targets_from_set_iterator_loop(nested, loop_clean_callable_set_iterator_names)
                )
                loop_clean_callable_names.update(
                    self._clean_callable_targets_from_tuple_iterator_loop(
                        nested,
                        loop_clean_callable_tuple_names,
                        loop_clean_callable_tuple_iterator_names,
                    )
                )
                loop_clean_callable_names.update(
                    self._clean_callable_targets_from_array_iterator_loop(
                        nested,
                        loop_clean_callable_array_names,
                        loop_clean_callable_array_iterator_names,
                    )
                )
                loop_clean_callable_names.update(
                    self._clean_callable_targets_from_dict_view_loop(nested, loop_clean_callable_dict_names)
                )
                loop_clean_callable_names.update(
                    self._clean_callable_targets_from_dict_view_iterator_loop(
                        nested,
                        loop_clean_callable_dict_names,
                        loop_clean_callable_dict_view_iterator_names,
                    )
                )
                supported, branch_saw = self._try_finally_return_body_supports_zero_cost(
                    nested.body,
                    current_func,
                    visiting,
                    loop_clean_callable_names,
                    loop_clean_callable_list_names,
                    loop_clean_callable_dict_names,
                    loop_clean_callable_set_names,
                    loop_clean_callable_tuple_names,
                    loop_clean_callable_array_names,
                    loop_clean_callable_list_iterator_names,
                    loop_clean_callable_set_iterator_names,
                    loop_clean_callable_tuple_iterator_names,
                    loop_clean_callable_array_iterator_names,
                    loop_clean_callable_dict_view_iterator_names,
                    set(legacy_callable_boundary_names),
                )
                if not supported:
                    return False, saw_return
                saw_return = saw_return or branch_saw
                continue
            if isinstance(nested, (HirRaise, HirBreak, HirContinue, HirWhile, HirFunction)):
                return False, saw_return
            if isinstance(nested, HirVarDecl) and not self._var_decl_supports_zero_cost_fast_path(
                nested,
                current_func,
                clean_callable_names=clean_callable_names,
                clean_callable_list_names=clean_callable_list_names,
                clean_callable_dict_names=clean_callable_dict_names,
                clean_callable_set_names=clean_callable_set_names,
                clean_callable_tuple_names=clean_callable_tuple_names,
                clean_callable_array_names=clean_callable_array_names,
                clean_callable_list_iterator_names=clean_callable_list_iterator_names,
                clean_callable_set_iterator_names=clean_callable_set_iterator_names,
                clean_callable_tuple_iterator_names=clean_callable_tuple_iterator_names,
                clean_callable_array_iterator_names=clean_callable_array_iterator_names,
                clean_callable_dict_view_iterator_names=clean_callable_dict_view_iterator_names,
                legacy_callable_boundary_names=legacy_callable_boundary_names,
            ):
                return False, saw_return
            if isinstance(nested, HirDel) and not self._del_stmt_supports_zero_cost_fast_path(nested):
                return False, saw_return
            self._update_clean_callable_context_from_stmt(
                nested,
                clean_callable_names,
                clean_callable_list_names=clean_callable_list_names,
                clean_callable_dict_names=clean_callable_dict_names,
                clean_callable_set_names=clean_callable_set_names,
                clean_callable_tuple_names=clean_callable_tuple_names,
            )
            self._update_legacy_callable_boundary_context_from_stmt(nested, legacy_callable_boundary_names)
            if self._stmt_contains_call_expr(nested):
                if (
                    isinstance(nested, HirVarDecl)
                    and self._local_exact_class_value_decl_supports_zero_cost_fast_path(
                        nested,
                        nested.type_annotation or nested.resolved_type,
                    )
                    and not self._local_exact_class_value_decl_initializer_may_unwind(nested, visiting)
                ):
                    continue
                if self._stmt_calls_only_zero_cost_direct_or_clean_callable_functions(
                    nested,
                    current_func=current_func,
                    clean_callable_names=clean_callable_names,
                    clean_callable_list_names=clean_callable_list_names,
                    clean_callable_dict_names=clean_callable_dict_names,
                    clean_callable_set_names=clean_callable_set_names,
                    clean_callable_tuple_names=clean_callable_tuple_names,
                    legacy_callable_boundary_names=legacy_callable_boundary_names,
                ):
                    continue
                return False, saw_return
        return True, saw_return

    def _local_exact_class_value_decl_initializer_may_unwind(
        self,
        stmt: HirVarDecl,
        visiting: set[int] | None,
    ) -> bool:
        initializer = getattr(stmt, "initializer", None)
        if not isinstance(initializer, HirCall) or not isinstance(initializer.callee, HirNameRef):
            return True
        target = initializer.callee.resolved_def
        if isinstance(target, HirVarDecl):
            target = getattr(target, "_class_alias", None)
        if not isinstance(target, HirClass):
            return True
        for arg in [*getattr(initializer, "args", []), *(getattr(initializer, "kwargs", {}) or {}).values()]:
            if self._expr_may_unwind_before_assignment_completes(arg, visiting or set()):
                return True
        targets = self._call_target_functions(initializer)
        if not targets:
            return False
        active_visiting = set() if visiting is None else visiting
        return any(self._function_may_unwind_in_zero_cost_context(target_func, active_visiting) for target_func in targets)

    def _try_finally_loop_exit_body_supports_zero_cost(
        self,
        body,
        current_func: HirFunction | None,
        visiting: set[int] | None,
        clean_callable_names: set[str] | None = None,
        clean_callable_list_names: set[str] | None = None,
        clean_callable_dict_names: set[str] | None = None,
        clean_callable_set_names: set[str] | None = None,
        clean_callable_tuple_names: set[str] | None = None,
        clean_callable_array_names: set[str] | None = None,
        clean_callable_list_iterator_names: set[str] | None = None,
        clean_callable_set_iterator_names: set[str] | None = None,
        clean_callable_tuple_iterator_names: set[str] | None = None,
        clean_callable_array_iterator_names: set[str] | None = None,
        clean_callable_dict_view_iterator_names: set[str] | None = None,
        legacy_callable_boundary_names: set[str] | None = None,
    ) -> tuple[bool, bool]:
        saw_loop_exit = False
        clean_context = self._normalized_clean_callable_context(
            current_func,
            clean_callable_names=clean_callable_names,
            clean_callable_list_names=clean_callable_list_names,
            clean_callable_dict_names=clean_callable_dict_names,
            clean_callable_set_names=clean_callable_set_names,
            clean_callable_tuple_names=clean_callable_tuple_names,
            clean_callable_array_names=clean_callable_array_names,
            clean_callable_list_iterator_names=clean_callable_list_iterator_names,
            clean_callable_set_iterator_names=clean_callable_set_iterator_names,
            clean_callable_tuple_iterator_names=clean_callable_tuple_iterator_names,
            clean_callable_array_iterator_names=clean_callable_array_iterator_names,
            clean_callable_dict_view_iterator_names=clean_callable_dict_view_iterator_names,
            legacy_callable_boundary_names=legacy_callable_boundary_names,
        )
        clean_callable_names = clean_context["clean_callable_names"]
        clean_callable_list_names = clean_context["clean_callable_list_names"]
        clean_callable_dict_names = clean_context["clean_callable_dict_names"]
        clean_callable_set_names = clean_context["clean_callable_set_names"]
        clean_callable_tuple_names = clean_context["clean_callable_tuple_names"]
        clean_callable_array_names = clean_context["clean_callable_array_names"]
        clean_callable_list_iterator_names = clean_context["clean_callable_list_iterator_names"]
        clean_callable_set_iterator_names = clean_context["clean_callable_set_iterator_names"]
        clean_callable_tuple_iterator_names = clean_context["clean_callable_tuple_iterator_names"]
        clean_callable_array_iterator_names = clean_context["clean_callable_array_iterator_names"]
        clean_callable_dict_view_iterator_names = clean_context["clean_callable_dict_view_iterator_names"]
        legacy_callable_boundary_names = clean_context["legacy_callable_boundary_names"]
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
                    set(clean_callable_names),
                    set(clean_callable_list_names),
                    set(clean_callable_dict_names),
                    set(clean_callable_set_names),
                    set(clean_callable_tuple_names),
                    set(clean_callable_array_names),
                    set(clean_callable_list_iterator_names),
                    set(clean_callable_set_iterator_names),
                    set(clean_callable_tuple_iterator_names),
                    set(clean_callable_array_iterator_names),
                    set(clean_callable_dict_view_iterator_names),
                    set(legacy_callable_boundary_names),
                )
                if not supported:
                    return False, saw_loop_exit
                saw_loop_exit = saw_loop_exit or branch_saw
                for _, elif_body in nested.elif_clauses:
                    supported, branch_saw = self._try_finally_loop_exit_body_supports_zero_cost(
                        elif_body,
                        current_func,
                        visiting,
                        set(clean_callable_names),
                        set(clean_callable_list_names),
                        set(clean_callable_dict_names),
                        set(clean_callable_set_names),
                        set(clean_callable_tuple_names),
                        set(clean_callable_array_names),
                        set(clean_callable_list_iterator_names),
                        set(clean_callable_set_iterator_names),
                        set(clean_callable_tuple_iterator_names),
                        set(clean_callable_array_iterator_names),
                        set(clean_callable_dict_view_iterator_names),
                        set(legacy_callable_boundary_names),
                    )
                    if not supported:
                        return False, saw_loop_exit
                    saw_loop_exit = saw_loop_exit or branch_saw
                if nested.else_body:
                    supported, branch_saw = self._try_finally_loop_exit_body_supports_zero_cost(
                        nested.else_body,
                        current_func,
                        visiting,
                        set(clean_callable_names),
                        set(clean_callable_list_names),
                        set(clean_callable_dict_names),
                        set(clean_callable_set_names),
                        set(clean_callable_tuple_names),
                        set(clean_callable_array_names),
                        set(clean_callable_list_iterator_names),
                        set(clean_callable_set_iterator_names),
                        set(clean_callable_tuple_iterator_names),
                        set(clean_callable_array_iterator_names),
                        set(clean_callable_dict_view_iterator_names),
                        set(legacy_callable_boundary_names),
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
                        set(clean_callable_names),
                        set(clean_callable_list_names),
                        set(clean_callable_dict_names),
                        set(clean_callable_set_names),
                        set(clean_callable_tuple_names),
                        set(clean_callable_array_names),
                        set(clean_callable_list_iterator_names),
                        set(clean_callable_set_iterator_names),
                        set(clean_callable_tuple_iterator_names),
                        set(clean_callable_array_iterator_names),
                        set(clean_callable_dict_view_iterator_names),
                        set(legacy_callable_boundary_names),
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
                clean_callable_names=clean_callable_names,
                clean_callable_list_names=clean_callable_list_names,
                clean_callable_dict_names=clean_callable_dict_names,
                clean_callable_set_names=clean_callable_set_names,
                clean_callable_tuple_names=clean_callable_tuple_names,
                clean_callable_array_names=clean_callable_array_names,
                clean_callable_list_iterator_names=clean_callable_list_iterator_names,
                clean_callable_set_iterator_names=clean_callable_set_iterator_names,
                clean_callable_tuple_iterator_names=clean_callable_tuple_iterator_names,
                clean_callable_array_iterator_names=clean_callable_array_iterator_names,
                clean_callable_dict_view_iterator_names=clean_callable_dict_view_iterator_names,
                legacy_callable_boundary_names=legacy_callable_boundary_names,
            ):
                return False, saw_loop_exit
            if isinstance(nested, HirDel) and not self._del_stmt_supports_zero_cost_fast_path(nested):
                return False, saw_loop_exit
            self._update_clean_callable_context_from_stmt(
                nested,
                clean_callable_names,
                clean_callable_list_names=clean_callable_list_names,
                clean_callable_dict_names=clean_callable_dict_names,
                clean_callable_set_names=clean_callable_set_names,
                clean_callable_tuple_names=clean_callable_tuple_names,
                clean_callable_array_names=clean_callable_array_names,
                clean_callable_list_iterator_names=clean_callable_list_iterator_names,
                clean_callable_set_iterator_names=clean_callable_set_iterator_names,
                clean_callable_tuple_iterator_names=clean_callable_tuple_iterator_names,
                clean_callable_array_iterator_names=clean_callable_array_iterator_names,
                clean_callable_dict_view_iterator_names=clean_callable_dict_view_iterator_names,
            )
            self._update_legacy_callable_boundary_context_from_stmt(nested, legacy_callable_boundary_names)
            if self._stmt_contains_call_expr(nested):
                if (
                    isinstance(nested, HirVarDecl)
                    and self._local_exact_class_value_decl_supports_zero_cost_fast_path(
                        nested,
                        nested.type_annotation or nested.resolved_type,
                    )
                    and not self._local_exact_class_value_decl_initializer_may_unwind(nested, visiting)
                ):
                    continue
                if self._stmt_calls_only_zero_cost_direct_or_clean_callable_functions(
                    nested,
                    current_func=current_func,
                    clean_callable_names=clean_callable_names,
                    clean_callable_list_names=clean_callable_list_names,
                    clean_callable_dict_names=clean_callable_dict_names,
                    clean_callable_set_names=clean_callable_set_names,
                    clean_callable_tuple_names=clean_callable_tuple_names,
                    clean_callable_array_names=clean_callable_array_names,
                    clean_callable_array_iterator_names=clean_callable_array_iterator_names,
                    legacy_callable_boundary_names=legacy_callable_boundary_names,
                ):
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
        clean_callable_names: set[str] | None = None,
        clean_callable_list_names: set[str] | None = None,
        clean_callable_dict_names: set[str] | None = None,
        clean_callable_set_names: set[str] | None = None,
        clean_callable_tuple_names: set[str] | None = None,
        clean_callable_array_names: set[str] | None = None,
        clean_callable_list_iterator_names: set[str] | None = None,
        clean_callable_set_iterator_names: set[str] | None = None,
        clean_callable_tuple_iterator_names: set[str] | None = None,
        clean_callable_array_iterator_names: set[str] | None = None,
        clean_callable_dict_view_iterator_names: set[str] | None = None,
        legacy_callable_boundary_names: set[str] | None = None,
    ) -> bool:
        if visiting is None:
            visiting = set()
        current_func = current_func or getattr(self, "_current_hir_func", None) or getattr(self, "_current_func", None)
        clean_context = self._normalized_clean_callable_context(
            current_func,
            clean_callable_names=clean_callable_names,
            clean_callable_list_names=clean_callable_list_names,
            clean_callable_dict_names=clean_callable_dict_names,
            clean_callable_set_names=clean_callable_set_names,
            clean_callable_tuple_names=clean_callable_tuple_names,
            clean_callable_array_names=clean_callable_array_names,
            clean_callable_list_iterator_names=clean_callable_list_iterator_names,
            clean_callable_set_iterator_names=clean_callable_set_iterator_names,
            clean_callable_tuple_iterator_names=clean_callable_tuple_iterator_names,
            clean_callable_array_iterator_names=clean_callable_array_iterator_names,
            clean_callable_dict_view_iterator_names=clean_callable_dict_view_iterator_names,
        )
        clean_callable_names = clean_context["clean_callable_names"]
        clean_callable_list_names = clean_context["clean_callable_list_names"]
        clean_callable_dict_names = clean_context["clean_callable_dict_names"]
        clean_callable_set_names = clean_context["clean_callable_set_names"]
        clean_callable_tuple_names = clean_context["clean_callable_tuple_names"]
        clean_callable_array_names = clean_context["clean_callable_array_names"]
        clean_callable_list_iterator_names = clean_context["clean_callable_list_iterator_names"]
        clean_callable_set_iterator_names = clean_context["clean_callable_set_iterator_names"]
        clean_callable_tuple_iterator_names = clean_context["clean_callable_tuple_iterator_names"]
        clean_callable_array_iterator_names = clean_context["clean_callable_array_iterator_names"]
        clean_callable_dict_view_iterator_names = clean_context["clean_callable_dict_view_iterator_names"]
        legacy_callable_boundary_names = (
            self._legacy_callable_boundary_param_names(current_func)
            if legacy_callable_boundary_names is None
            else set(legacy_callable_boundary_names)
        )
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
                        clean_callable_list_names=clean_callable_list_names,
                        clean_callable_dict_names=clean_callable_dict_names,
                        clean_callable_set_names=clean_callable_set_names,
                        clean_callable_tuple_names=clean_callable_tuple_names,
                        clean_callable_list_iterator_names=clean_callable_list_iterator_names,
                        clean_callable_set_iterator_names=clean_callable_set_iterator_names,
                        clean_callable_tuple_iterator_names=clean_callable_tuple_iterator_names,
                        clean_callable_dict_view_iterator_names=clean_callable_dict_view_iterator_names,
                        legacy_callable_boundary_names=legacy_callable_boundary_names,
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
            if isinstance(nested, HirFor):
                clean_callable_names.update(
                    self._clean_callable_targets_from_list_loop(
                        nested,
                        clean_callable_list_names,
                        clean_callable_tuple_names,
                        clean_callable_dict_names,
                    )
                )
                clean_callable_names.update(
                    self._clean_callable_targets_from_tuple_loop(nested, clean_callable_tuple_names)
                )
                clean_callable_names.update(
                    self._clean_callable_targets_from_dict_view_loop(nested, clean_callable_dict_names)
                )
                clean_callable_names.update(
                    self._clean_callable_targets_from_array_loop(nested, clean_callable_array_names)
                )
                clean_callable_names.update(
                    self._clean_callable_targets_from_list_iterator_loop(nested, clean_callable_list_iterator_names)
                )
                clean_callable_names.update(
                    self._clean_callable_targets_from_set_iterator_loop(nested, clean_callable_set_iterator_names)
                )
                clean_callable_names.update(
                    self._clean_callable_targets_from_tuple_iterator_loop(
                        nested,
                        clean_callable_tuple_names,
                        clean_callable_tuple_iterator_names,
                    )
                )
                clean_callable_names.update(
                    self._clean_callable_targets_from_array_iterator_loop(
                        nested,
                        clean_callable_array_names,
                        clean_callable_array_iterator_names,
                    )
                )
                clean_callable_names.update(
                    self._clean_callable_targets_from_dict_view_iterator_loop(
                        nested,
                        clean_callable_dict_names,
                        clean_callable_dict_view_iterator_names,
                    )
                )
                continue
            if isinstance(nested, (HirWhile, HirFunction)):
                return False
            if isinstance(nested, HirVarDecl) and not self._var_decl_supports_zero_cost_fast_path(
                nested,
                current_func,
                clean_callable_names=clean_callable_names,
                clean_callable_list_names=clean_callable_list_names,
                clean_callable_dict_names=clean_callable_dict_names,
                clean_callable_set_names=clean_callable_set_names,
                clean_callable_tuple_names=clean_callable_tuple_names,
                clean_callable_array_names=clean_callable_array_names,
                clean_callable_list_iterator_names=clean_callable_list_iterator_names,
                clean_callable_set_iterator_names=clean_callable_set_iterator_names,
                clean_callable_tuple_iterator_names=clean_callable_tuple_iterator_names,
                clean_callable_array_iterator_names=clean_callable_array_iterator_names,
                clean_callable_dict_view_iterator_names=clean_callable_dict_view_iterator_names,
                legacy_callable_boundary_names=legacy_callable_boundary_names,
            ):
                return False
            if isinstance(nested, HirDel) and not self._del_stmt_supports_zero_cost_fast_path(nested):
                return False
            if self._stmt_contains_call_expr(nested):
                if allow_calls and self._stmt_calls_only_zero_cost_direct_or_clean_callable_functions(
                    nested,
                    current_func=current_func,
                    clean_callable_names=clean_callable_names,
                    clean_callable_list_names=clean_callable_list_names,
                    clean_callable_dict_names=clean_callable_dict_names,
                    clean_callable_set_names=clean_callable_set_names,
                    clean_callable_tuple_names=clean_callable_tuple_names,
                    clean_callable_array_names=clean_callable_array_names,
                    clean_callable_list_iterator_names=clean_callable_list_iterator_names,
                    clean_callable_set_iterator_names=clean_callable_set_iterator_names,
                    clean_callable_tuple_iterator_names=clean_callable_tuple_iterator_names,
                    clean_callable_array_iterator_names=clean_callable_array_iterator_names,
                    clean_callable_dict_view_iterator_names=clean_callable_dict_view_iterator_names,
                ):
                    continue
                return False
            self._update_clean_callable_context_from_stmt(
                nested,
                clean_callable_names,
                clean_callable_list_names=clean_callable_list_names,
                clean_callable_dict_names=clean_callable_dict_names,
                clean_callable_set_names=clean_callable_set_names,
                clean_callable_tuple_names=clean_callable_tuple_names,
                clean_callable_array_names=clean_callable_array_names,
                clean_callable_list_iterator_names=clean_callable_list_iterator_names,
                clean_callable_set_iterator_names=clean_callable_set_iterator_names,
                clean_callable_tuple_iterator_names=clean_callable_tuple_iterator_names,
                clean_callable_array_iterator_names=clean_callable_array_iterator_names,
                clean_callable_dict_view_iterator_names=clean_callable_dict_view_iterator_names,
            )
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
                if self._nested_try_has_supported_return_control_flow(
                    stmt,
                    current_func,
                    visiting,
                ):
                    continue
                if self._nested_try_has_supported_loop_exit_control_flow(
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
        clean_context = self._clean_callable_context_before_try(stmt, current_func)
        if self._try_except_finally_supports_zero_cost_fast_path(
            stmt,
            current_func=current_func,
            visiting=visiting,
            clean_callable_names=clean_context["clean_callable_names"],
            clean_callable_list_names=clean_context["clean_callable_list_names"],
            clean_callable_dict_names=clean_context["clean_callable_dict_names"],
            clean_callable_set_names=clean_context["clean_callable_set_names"],
            clean_callable_tuple_names=clean_context["clean_callable_tuple_names"],
            clean_callable_array_names=clean_context["clean_callable_array_names"],
            clean_callable_array_iterator_names=clean_context["clean_callable_array_iterator_names"],
            legacy_callable_boundary_names=clean_context["legacy_callable_boundary_names"],
        ):
            return True
        if self._try_finally_supports_zero_cost_return_cleanup(
            stmt,
            current_func=current_func,
            visiting=visiting,
            clean_callable_names=clean_context["clean_callable_names"],
            clean_callable_list_names=clean_context["clean_callable_list_names"],
            clean_callable_dict_names=clean_context["clean_callable_dict_names"],
            clean_callable_set_names=clean_context["clean_callable_set_names"],
            clean_callable_tuple_names=clean_context["clean_callable_tuple_names"],
            clean_callable_array_names=clean_context["clean_callable_array_names"],
            clean_callable_array_iterator_names=clean_context["clean_callable_array_iterator_names"],
            legacy_callable_boundary_names=clean_context["legacy_callable_boundary_names"],
        ):
            return True
        if not self._nested_try_does_not_unwind_in_zero_cost_context(
            stmt,
            current_func,
            visiting or set(),
        ):
            return False
        saw_return = False
        clean_callable_names = clean_context["clean_callable_names"]
        for nested in self._walk_statements([stmt]):
            if nested is stmt:
                continue
            if isinstance(nested, HirReturn):
                if self._stmt_contains_call_expr(
                    nested
                ) and not self._stmt_calls_only_zero_cost_direct_or_clean_callable_functions(
                    nested,
                    current_func=current_func,
                    clean_callable_names=clean_callable_names,
                    clean_callable_list_names=clean_context["clean_callable_list_names"],
                    clean_callable_dict_names=clean_context["clean_callable_dict_names"],
                    clean_callable_set_names=clean_context["clean_callable_set_names"],
                    clean_callable_tuple_names=clean_context["clean_callable_tuple_names"],
                    clean_callable_array_names=clean_context["clean_callable_array_names"],
                    clean_callable_array_iterator_names=clean_context["clean_callable_array_iterator_names"],
                    legacy_callable_boundary_names=clean_context["legacy_callable_boundary_names"],
                ):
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
        clean_context = self._clean_callable_context_before_try(stmt, current_func)
        if self._try_finally_supports_zero_cost_loop_exit_cleanup(
            stmt,
            current_func=current_func,
            visiting=visiting,
            clean_callable_names=clean_context["clean_callable_names"],
            clean_callable_list_names=clean_context["clean_callable_list_names"],
            clean_callable_dict_names=clean_context["clean_callable_dict_names"],
            clean_callable_set_names=clean_context["clean_callable_set_names"],
            clean_callable_tuple_names=clean_context["clean_callable_tuple_names"],
            clean_callable_array_names=clean_context["clean_callable_array_names"],
            clean_callable_array_iterator_names=clean_context["clean_callable_array_iterator_names"],
            legacy_callable_boundary_names=clean_context["legacy_callable_boundary_names"],
        ):
            return True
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

    def _finally_body_calls_are_in_zero_cost_exit_statements(
        self,
        body,
        *,
        current_func: HirFunction | None = None,
    ) -> bool:
        saw_call = False
        clean_callable_names = self._clean_callable_param_names(current_func)
        clean_callable_list_names = self._clean_callable_list_param_names(current_func)
        clean_callable_dict_names = self._clean_callable_dict_param_names(current_func)
        clean_callable_set_names = self._clean_callable_set_param_names(current_func)
        clean_callable_tuple_names = self._clean_callable_tuple_param_names(current_func)
        for nested in self._walk_statements(body):
            contains_call = self._stmt_contains_call_expr(nested)
            if not contains_call:
                continue
            saw_call = True
            if not isinstance(nested, (HirReturn, HirRaise)):
                return False
            if not self._stmt_calls_only_zero_cost_direct_or_clean_callable_functions(
                nested,
                current_func=current_func,
                clean_callable_names=clean_callable_names,
                clean_callable_list_names=clean_callable_list_names,
                clean_callable_dict_names=clean_callable_dict_names,
                clean_callable_set_names=clean_callable_set_names,
                clean_callable_tuple_names=clean_callable_tuple_names,
            ):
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
        metadata_targets = self._metadata_stmt_target_functions(stmt)
        if metadata_targets:
            saw_call = True
            if not self._metadata_targets_are_zero_cost(metadata_targets):
                return False
        for expr in self._stmt_expressions(stmt):
            for node in self._walk_expressions(expr):
                metadata_targets = self._metadata_expr_target_functions(node)
                if metadata_targets:
                    saw_call = True
                    if not self._metadata_targets_are_zero_cost(metadata_targets):
                        return False
                if not isinstance(node, HirCall):
                    continue
                saw_call = True
                if self._call_is_known_no_unwind_builtin_name(node):
                    continue
                if self._call_is_known_no_unwind_runtime_method(node):
                    continue
                if self._call_is_known_no_unwind_ref_deref(node):
                    continue
                if self._call_is_known_no_unwind_default_class_construction(node):
                    continue
                if self._expr_uses_dynamic_exception_abi_call(node):
                    return False
                targets = self._call_target_functions(node)
                if not targets:
                    return False
                for resolved in targets:
                    if self._function_is_unsupported_exception_abi_boundary(resolved):
                        return False
        return saw_call

    def _stmt_calls_only_zero_cost_direct_or_clean_callable_functions(
        self,
        stmt,
        *,
        current_func: HirFunction | None,
        clean_callable_names: set[str] | None,
        clean_callable_list_names: set[str] | None = None,
        clean_callable_dict_names: set[str] | None = None,
        clean_callable_set_names: set[str] | None = None,
        clean_callable_tuple_names: set[str] | None = None,
        clean_callable_array_names: set[str] | None = None,
        clean_callable_list_iterator_names: set[str] | None = None,
        clean_callable_set_iterator_names: set[str] | None = None,
        clean_callable_tuple_iterator_names: set[str] | None = None,
        clean_callable_array_iterator_names: set[str] | None = None,
        clean_callable_dict_view_iterator_names: set[str] | None = None,
        legacy_callable_boundary_names: set[str] | None = None,
    ) -> bool:
        saw_call = False
        if self._stmt_calls_explicit_exception_abi_function(
            stmt,
            current_func,
            clean_callable_names=clean_callable_names,
            clean_callable_list_names=clean_callable_list_names,
            clean_callable_dict_names=clean_callable_dict_names,
            clean_callable_set_names=clean_callable_set_names,
            clean_callable_tuple_names=clean_callable_tuple_names,
            clean_callable_list_iterator_names=clean_callable_list_iterator_names,
            clean_callable_set_iterator_names=clean_callable_set_iterator_names,
            clean_callable_tuple_iterator_names=clean_callable_tuple_iterator_names,
            clean_callable_dict_view_iterator_names=clean_callable_dict_view_iterator_names,
            legacy_callable_boundary_names=legacy_callable_boundary_names,
        ):
            return False
        metadata_targets = self._metadata_stmt_target_functions(stmt)
        if metadata_targets:
            saw_call = True
            if not self._metadata_targets_are_zero_cost_or_bridgeable(metadata_targets):
                return False
        for expr in self._stmt_expressions(stmt):
            for node in self._walk_expressions(expr):
                metadata_targets = self._metadata_expr_target_functions(node)
                if metadata_targets:
                    saw_call = True
                    if not self._metadata_targets_are_zero_cost_or_bridgeable(metadata_targets):
                        return False
                if not isinstance(node, HirCall):
                    continue
                saw_call = True
                if self._call_is_known_no_unwind_builtin_name(node):
                    continue
                if self._call_is_known_no_unwind_runtime_method(node):
                    continue
                if self._call_is_known_no_unwind_ref_deref(node):
                    continue
                if self._call_is_known_no_unwind_default_class_construction(node):
                    continue
                if self._expr_uses_vref_dynamic_method_call(node, allow_clean_dispatch=True):
                    return False
                callee = getattr(node, "callee", None)
                if isinstance(callee, HirAttr) and self._vref_dynamic_call_can_use_clean_abi(node):
                    continue
                targets = self._call_target_functions(node)
                if targets:
                    all_supported = True
                    for resolved in targets:
                        if self._call_target_uses_unbridgeable_explicit_exception_abi(node, resolved):
                            all_supported = False
                            break
                    if all_supported:
                        continue
                    return False
                else:
                    callee_type = self._canonical_type(getattr(callee, "resolved_type", None))
                    if isinstance(callee_type, HirFuncType):
                        if self._expr_is_clean_callable_value_or_storage_element(
                            callee,
                            clean_callable_names=clean_callable_names,
                            clean_callable_list_names=clean_callable_list_names,
                            clean_callable_dict_names=clean_callable_dict_names,
                            clean_callable_tuple_names=clean_callable_tuple_names,
                            clean_callable_array_names=clean_callable_array_names,
                        ):
                            continue
                        if self._expr_is_top_level_legacy_callable_boundary_value(callee, legacy_callable_boundary_names):
                            continue
                        if self._expr_is_legacy_callable_storage_element(callee):
                            continue
                    return False
        return saw_call

    def _stmt_calls_only_zero_cost_no_unwind_functions(self, stmt, visiting: set[int] | None = None) -> bool:
        saw_call = False
        if visiting is None:
            visiting = set()
        metadata_targets = self._metadata_stmt_target_functions(stmt)
        if metadata_targets:
            saw_call = True
            if not self._metadata_targets_are_zero_cost_no_unwind(metadata_targets, visiting):
                return False
        for expr in self._stmt_expressions(stmt):
            for node in self._walk_expressions(expr):
                metadata_targets = self._metadata_expr_target_functions(node)
                if metadata_targets:
                    saw_call = True
                    if not self._metadata_targets_are_zero_cost_no_unwind(metadata_targets, visiting):
                        return False
                if not isinstance(node, HirCall):
                    continue
                saw_call = True
                if self._call_is_known_no_unwind_builtin_name(node):
                    continue
                if self._call_is_known_no_unwind_runtime_method(node):
                    continue
                if self._call_is_known_no_unwind_ref_deref(node):
                    continue
                if self._call_is_known_no_unwind_default_class_construction(node):
                    continue
                if self._expr_uses_dynamic_exception_abi_call(node):
                    return False
                targets = self._call_target_functions(node)
                if not targets:
                    return False
                for resolved in targets:
                    if self._function_is_unsupported_exception_abi_boundary(resolved):
                        return False
                    if self._function_may_unwind_in_zero_cost_context(resolved, visiting):
                        return False
        return saw_call

    def _metadata_targets_are_zero_cost(self, targets: list[HirFunction]) -> bool:
        return all(
            not self._function_is_unsupported_exception_abi_boundary(target)
            for target in targets
        )

    def _metadata_targets_are_zero_cost_or_bridgeable(self, targets: list[HirFunction]) -> bool:
        for target in targets:
            if self._static_function_uses_unbridgeable_explicit_exception_abi(target):
                return False
        return True

    def _metadata_targets_are_zero_cost_no_unwind(
        self,
        targets: list[HirFunction],
        visiting: set[int],
    ) -> bool:
        for target in targets:
            if self._function_is_unsupported_exception_abi_boundary(target):
                return False
            if self._function_may_unwind_in_zero_cost_context(target, visiting):
                return False
        return True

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
        if self._metadata_stmt_target_functions(stmt):
            return True
        return any(
            isinstance(node, HirCall) or bool(self._metadata_expr_target_functions(node))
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
        if not self._try_body_may_unwind_in_current_zero_cost_context(stmt):
            self._lower_zero_cost_finally_control_flow_cleanup(stmt)
            return
        self._lower_zero_cost_finally_control_flow_cleanup_with_unwind_region(
            stmt,
            region_name="zero_finally_return",
        )

    def _try_body_may_unwind_in_current_zero_cost_context(self, stmt: HirTry) -> bool:
        current_func = getattr(self, "_current_hir_func", None) or getattr(self, "_current_func", None)
        if not isinstance(current_func, HirFunction):
            return True
        return self._body_may_unwind_in_zero_cost_context(stmt.body, current_func, set())

    def _try_body_contains_call(self, stmt: HirTry) -> bool:
        for nested in self._walk_statements(stmt.body):
            if nested is stmt:
                continue
            if self._stmt_contains_call_expr(nested):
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
                    current_cleanup_vars = list(self._cleanup_vars)
                    outgoing_cleanup_vars = (
                        current_cleanup_vars
                        if len(current_cleanup_vars) > len(outgoing_cleanup_vars)
                        else outgoing_cleanup_vars
                    )
                    self._lower_stmt(s)
                    current_cleanup_vars = list(self._cleanup_vars)
                    outgoing_cleanup_vars = (
                        current_cleanup_vars
                        if len(current_cleanup_vars) > len(outgoing_cleanup_vars)
                        else outgoing_cleanup_vars
                    )
            finally:
                current_cleanup_vars = list(self._cleanup_vars)
                outgoing_cleanup_vars = (
                    current_cleanup_vars
                    if len(current_cleanup_vars) > len(outgoing_cleanup_vars)
                    else outgoing_cleanup_vars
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
                cleanup_start=len(initial_cleanup_vars),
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
                    current_cleanup_vars = list(self._cleanup_vars)
                    outgoing_cleanup_vars = (
                        current_cleanup_vars
                        if len(current_cleanup_vars) > len(outgoing_cleanup_vars)
                        else outgoing_cleanup_vars
                    )
                    self._lower_stmt(s)
                    current_cleanup_vars = list(self._cleanup_vars)
                    outgoing_cleanup_vars = (
                        current_cleanup_vars
                        if len(current_cleanup_vars) > len(outgoing_cleanup_vars)
                        else outgoing_cleanup_vars
                    )
            finally:
                current_cleanup_vars = list(self._cleanup_vars)
                outgoing_cleanup_vars = (
                    current_cleanup_vars
                    if len(current_cleanup_vars) > len(outgoing_cleanup_vars)
                    else outgoing_cleanup_vars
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
                cleanup_start=len(initial_cleanup_vars),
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
        *,
        cleanup_start: int = 0,
    ) -> None:
        start = cleanup_start if parent_unwind_label is not None else 0
        if start >= len(cleanup_vars):
            return
        saved_cleanup_vars = self._cleanup_vars
        self._cleanup_vars = cleanup_vars
        try:
            self._emit_cleanup_range(start, len(self._cleanup_vars))
        finally:
            self._cleanup_vars = saved_cleanup_vars
        if parent_unwind_label is None:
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
        needs_caught_exception = outer_unwind_label is not None or cleanup_class_name is not None
        landing_pad = MirLandingPad(
            label=cleanup_block.label,
            cleanup=True,
            catches=[] if not needs_caught_exception else [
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
        if not needs_caught_exception:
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
            exception_object_values(
                type_id=type_id,
                message=message,
                payload=payload,
                payload_class_name=None,
            ),
            f"{cleanup_block.label}_rethrow",
        )
        self._current_block.instructions.append(MirEndCatchInstr())
        self._emit_zero_cost_catch_consumed_cleanup_unless_payload(
            cleanup_class_name,
            landing_sequence,
            payload,
        )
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
        thrown_names = self._zero_cost_try_body_thrown_names(
            stmt,
            self._current_func,
            **self._clean_callable_context_from_var_map(),
        )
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
            set_except_binding_object_slots(except_decl, state_slots, payload_class_name=None)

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
            set_except_binding_object_slots(except_decl, state_slots, payload_class_name=caught_name)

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
                exception_object_values(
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
            exception_object_values(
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
        payload_value = exception_object_value_field(record_values, "payload")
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
        values,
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

    def _load_exception_record_values(self, record_addr: MirVar, name: str):
        return exception_object_values(
            type_id=self._load_exception_record_field(record_addr, "type_id", f"{name}_type"),
            message=self._load_exception_record_field(record_addr, "message", f"{name}_message"),
            payload=self._load_exception_record_field(record_addr, "payload", f"{name}_payload"),
            payload_class_name=None,
        )

    def _active_except_binding_decl(self):
        if not self._except_exception_decl_stack:
            return None
        return self._except_exception_decl_stack[-1]

    def _emit_current_scope_cleanups_for_exception(self) -> None:
        start = self._scope_stack[-1] if self._scope_stack else 0
        self._emit_cleanup_range(start, len(self._cleanup_vars))
        previous = getattr(self._current_block, "_cleanup_emitted_start", None)
        self._current_block._cleanup_emitted_start = start if previous is None else min(previous, start)

    def _emit_try_finally_uncaught_propagation(
        self,
        exc_state,
        outer_exc_state,
    ) -> None:
        if self._current_block.terminator is not None:
            return
        mf = self._current_func
        flag_value = self._load_exception_state_flag(exc_state, "finally_exc_flag")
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
        exc_state,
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
        if self._exception_state_propagates_to_caller(exc_state):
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

    def _store_exception_payload(self, state, stmt: HirRaise) -> None:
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

    def _emit_zero_cost_catch_consumed_cleanup_unless_payload(
        self,
        class_name: str | None,
        landing_sequence,
        replacement_payload: MirVar,
    ) -> None:
        if class_name is None:
            self._current_block.instructions.append(MirEndCatchInstr())
            return

        same_payload = self._current_func.new_var("catch_cleanup_same_payload")
        same_payload.type = HirPrimitiveType(kind=PrimitiveKind.BOOL)
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.CMP_EQ,
            dest=same_payload,
            lhs=MirOperand(kind="var", value=landing_sequence.payload),
            rhs=MirOperand(kind="var", value=replacement_payload),
        ))
        cleanup_block = self._current_func.new_block("catch_cleanup_old_payload")
        keep_block = self._current_func.new_block("catch_cleanup_keep_payload")
        self._current_block.terminator = MirInstr(
            opcode=Opcode.BR_COND,
            lhs=MirOperand(kind="var", value=same_payload),
            rhs=MirOperand(kind="const", value=(keep_block.label, cleanup_block.label)),
        )
        self._current_block = cleanup_block
        if class_name == _ZERO_COST_DYNAMIC_PAYLOAD_CLEANUP:
            self._emit_exception_payload_dynamic_value_cleanup(
                landing_sequence.payload,
                landing_sequence.type_id,
            )
        else:
            self._emit_exception_payload_value_cleanup(landing_sequence.payload, class_name)
        if self._current_block.terminator is None:
            self._current_block.terminator = MirInstr(
                opcode=Opcode.BR,
                lhs=MirOperand(kind="const", value=keep_block.label),
            )
        self._current_block = keep_block
        self._current_block.instructions.append(MirEndCatchInstr())

    def _emit_active_caught_exception_payload_cleanup_unless_payload(self, payload_value: MirVar) -> None:
        if not self._except_exception_type_stack or not self._except_exception_payload_class_stack:
            return
        caught_state = self._except_exception_type_stack[-1]
        active_payload = self._load_exception_state_payload(caught_state, "active_exc_payload")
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
        exc_state,
        class_name: str | None = None,
    ) -> None:
        self._emit_exception_object_payload_cleanup(
            self._exception_state_object_slots(exc_state),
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

    def _emit_exception_payload_cleanup_before_trap(self, exc_state) -> None:
        self._emit_caught_exception_payload_cleanup(exc_state)

    def _emit_finally_override_exception_cleanup(self) -> None:
        if not self._finally_pending_exception_stack or self._current_block.terminator is not None:
            return
        exc_state = self._finally_pending_exception_stack[-1]
        if exc_state is None:
            return

        flag_value = self._load_exception_state_flag(exc_state, "finally_override_exc_flag")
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
                }),
            ))
        obj.type = HirRefType(inner=HirUnresolvedType(name=class_name))
        self._store_user_exception_object_state(self._exc_state, class_name, obj)

    def _raise_value_source(self, stmt: HirRaise) -> MirVar:
        if self._is_lowerable_lvalue_expr(stmt.expr):
            source = self._lower_lvalue_addr(stmt.expr)
            if isinstance(stmt.expr, HirNameRef):
                self._discard_class_cleanup_for_name(stmt.expr.name)
                if self._zero_cost_try_transferred_class_cleanup_stack:
                    self._zero_cost_try_transferred_class_cleanup_stack[-1].add(stmt.expr.name)
            else:
                self._discard_class_cleanup_for_var(source)
                source_name = getattr(source, "name", None)
                if source_name is not None and self._zero_cost_try_transferred_class_cleanup_stack:
                    self._zero_cost_try_transferred_class_cleanup_stack[-1].add(source_name)
            return source
        source, _ = self._lower_expr(stmt.expr)
        self._discard_class_cleanup_for_var(source)
        source_name = getattr(source, "name", None)
        if source_name is not None and self._zero_cost_try_transferred_class_cleanup_stack:
            self._zero_cost_try_transferred_class_cleanup_stack[-1].add(source_name)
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
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.NEW_OBJECT,
            dest=obj,
            rhs=MirOperand(kind="const", value={
                "class_name": class_name,
                "args": args,
                "ctor": ctor,
            }),
        ))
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
