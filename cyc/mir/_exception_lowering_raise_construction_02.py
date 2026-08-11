"""Exception lowering 的 raise_construction 职责分片 2。"""

from __future__ import annotations

__all__: list[str] = []

from cyc.mir.exceptions import (
    BUILTIN_EXCEPTIONS,
    ExceptionObjectSlots,
    HirCall,
    HirFunction,
    HirNameRef,
    HirRaise,
    Iterator,
    MirEHRegion,
    MirInstr,
    MirVar,
    Opcode,
    contextmanager,
    exception_object_slots,
    exception_object_value_type,
    exception_object_values,
)
from cyc.mir.exception_contract import CleanCallableAnalysisContext

class _ExceptionLoweringRaiseConstruction02:
    """封装 raise_construction 相关的 zero-cost EH 行为。"""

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
            return expr.resolved_exception_constructor is None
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
                expr.runtime_kwarg_sources or expr.kw_unpack_args
            ):
                return False
            _, ctor, ctor_call = self._zero_cost_user_exception_raise_parts(stmt)
            if isinstance(ctor, HirFunction):
                if self._function_exception_effect_summary(
                    ctor,
                    set(),
                ).may_unwind:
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
            ctor = expr.resolved_exception_constructor
            if ctor is not None and not isinstance(ctor, HirFunction):
                raise TypeError("resolved exception constructor must be a function")
            return self._zero_cost_user_exception_ctor_is_trivial(ctor, visiting)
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
        if expr.runtime_kwarg_sources or expr.kw_unpack_args:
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

    def _clean_callable_context_for_function(
        self,
        func: HirFunction | None,
    ) -> CleanCallableAnalysisContext:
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
