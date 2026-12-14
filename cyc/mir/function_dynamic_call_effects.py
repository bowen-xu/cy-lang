"""Dynamic call exception effect analysis."""

from __future__ import annotations

from collections.abc import Iterator

__all__: list[str] = ["FunctionDynamicCallEffectMixin"]

from cyc.hir.class_assignment import resolved_class_assign_function
from cyc.hir.exception_effects import ExceptionEffectSummary
from cyc.hir.nodes import (
    HirAssign,
    HirExpression,
    HirFunction,
    HirStatement,
    HirSubscript,
    HirTupleLiteral,
    HirVarDecl,
)
from cyc.mir.function_host import FunctionLoweringHost


class FunctionDynamicCallEffectMixin:
    """Encapsulate MIR lowering behavior for zero_cost_support."""

    def _function_signature_supports_no_unwind_container_fast_path(
        self: FunctionLoweringHost, func: HirFunction
    ) -> bool:
        if func.provenance.builtin_module:
            return True
        if (
            self._lowered_function_name(func)
            in (self).function_runtime_vref_method_names
        ):
            return False
        owner_class_name = func.symbol_identity.owner_name
        if (
            owner_class_name is not None
            and self._method_binds_receiver(func)
            and not self._method_owner_supports_zero_cost_fast_path(
                func, owner_class_name
            )
        ):
            return False
        if (
            self._is_generic_function_template(func)
            or not self._captured_values_support_zero_cost_fast_path(
                func, allow_by_ref=True
            )
            or not self._function_decorators_support_zero_cost_fast_path(func)
        ):
            return False
        if self._is_varargs_template(func) or self._is_kwargs_template(func):
            return False
        for param in func.params:
            param_type = param.type_annotation or (param).resolved_type
            if (
                not self._type_supports_zero_cost_fast_path(param_type)
                and not self._type_can_use_clean_callable_storage_context(param_type)
                and not self._type_is_top_level_callable_list(param_type)
                and not self._type_is_top_level_callable_dict_value(param_type)
                and not self._type_is_top_level_callable_set(param_type)
                and not self._type_is_top_level_callable_tuple(param_type)
                and not self._type_is_top_level_callable_array(param_type)
                and not self._type_is_top_level_vref_list(param_type)
                and not self._type_is_top_level_vref_dict_value(param_type)
                and not self._type_is_top_level_vref_tuple(param_type)
                and not self._type_is_clean_vref_storage_container(param_type)
            ):
                return False
        return (
            self._type_supports_zero_cost_fast_path(func.return_type)
            or self._type_can_use_clean_callable_storage_context(func.return_type)
            or self._function_returns_clean_callable_list_value(func)
            or self._function_returns_clean_callable_dict_value(func)
            or self._function_returns_clean_callable_set_value(func)
            or self._function_returns_clean_callable_tuple_value(func)
            or self._function_returns_clean_callable_array_value(func)
            or self._type_is_top_level_vref_list(func.return_type)
            or self._type_is_top_level_vref_dict_value(func.return_type)
            or self._type_is_top_level_vref_tuple(func.return_type)
            or self._type_is_clean_vref_storage_container(func.return_type)
        )

    def _stmt_calls_explicit_exception_abi_function(
        self: FunctionLoweringHost,
        stmt: HirStatement,
        current_func: HirFunction,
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
        if self._assign_stmt_calls_unbridgeable_explicit_exception_abi_function(stmt):
            return True
        if self._setitem_stmt_calls_unbridgeable_explicit_exception_abi_function(stmt):
            return True
        for expr in self._stmt_expressions(stmt):
            if self._expr_calls_explicit_exception_abi_function(
                expr,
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
        return False

    def _assign_stmt_calls_unbridgeable_explicit_exception_abi_function(
        self: FunctionLoweringHost,
        stmt: HirStatement,
    ) -> bool:
        if not isinstance(stmt, (HirAssign, HirVarDecl)):
            return False
        assign_func = resolved_class_assign_function(stmt)
        return self._static_function_uses_unbridgeable_explicit_exception_abi(
            assign_func
        )

    def _setitem_stmt_calls_unbridgeable_explicit_exception_abi_function(
        self: FunctionLoweringHost,
        stmt: HirStatement,
    ) -> bool:
        if not isinstance(stmt, HirAssign):
            return False
        for target in self._assignment_targets_with_resolved_setitem((stmt).target):
            setitem_candidate = target.resolved_setitem
            setitem = (
                setitem_candidate
                if isinstance(setitem_candidate, HirFunction)
                else None
            )
            if self._static_function_uses_unbridgeable_explicit_exception_abi(setitem):
                return True
        return False

    def _assignment_targets_with_resolved_setitem(
        self: FunctionLoweringHost,
        target: HirExpression | None,
    ) -> Iterator[HirSubscript]:
        if isinstance(target, HirTupleLiteral):
            for element in target.elements:
                yield from self._assignment_targets_with_resolved_setitem(element)
            return
        if isinstance(target, HirSubscript) and target.resolved_setitem is not None:
            yield target

    def _stmt_uses_vref_dynamic_method_call(
        self: FunctionLoweringHost,
        stmt: HirStatement,
    ) -> bool:
        for expr in self._stmt_expressions(stmt):
            if self._expr_uses_vref_dynamic_method_call(expr):
                return True
        return False

    def _statement_dynamic_call_effect_summary(
        self: FunctionLoweringHost,
        stmt: HirStatement,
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
        allow_clean_vref_dispatch: bool = False,
    ) -> ExceptionEffectSummary:
        for expr in self._stmt_expressions(stmt):
            if self._expr_uses_dynamic_exception_abi_call(
                expr,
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
                allow_clean_vref_dispatch=allow_clean_vref_dispatch,
            ):
                return ExceptionEffectSummary.dynamic_call()
        return ExceptionEffectSummary.no_effect()
