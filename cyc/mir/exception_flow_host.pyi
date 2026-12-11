"""Declare lowerer capabilities consumed by the exception control-flow analysis role."""

from typing import Protocol, TypeGuard, overload

from cyc.hir.nodes import (
    HirAssign,
    HirExpression,
    HirFor,
    HirFunction,
    HirStatement,
    HirTry,
    HirType,
    HirUnresolvedType,
    HirVarDecl,
)
from cyc.mir.exception_contract import CleanCallableAnalysisContext, TryCallableContext
from cyc.mir.ir import MirFunction

__all__: list[str] = ["ExceptionFlowHost"]

class ExceptionFlowHost(Protocol):
    """Provide host capabilities required by try callable-context analysis for static checking."""

    def _update_try_callable_context_for_stmt(
        self,
        statement: HirStatement,
        context: TryCallableContext,
        current_function: HirFunction | None,
    ) -> None: ...
    def _update_try_callable_loop_context(
        self,
        statement: HirFor,
        context: TryCallableContext,
    ) -> None: ...
    def _update_try_callable_decl_context(
        self,
        statement: HirVarDecl,
        context: TryCallableContext,
    ) -> None: ...
    def _update_try_callable_assignment_context(
        self,
        statement: HirAssign,
        context: TryCallableContext,
        current_function: HirFunction | None,
    ) -> None: ...
    def _find_try_callable_context_in_body(
        self,
        body: list[HirStatement],
        target: HirTry,
        context: TryCallableContext,
        current_function: HirFunction | None,
    ) -> TryCallableContext | None: ...
    def _clean_callable_context_before_try(
        self,
        target: HirTry,
        current_function: HirFunction | MirFunction | None,
    ) -> CleanCallableAnalysisContext: ...
    @overload
    def _canonical_type(self, value_type: None) -> None: ...
    @overload
    def _canonical_type(self, value_type: HirType) -> HirType: ...
    def _canonical_type(self, value_type: HirType | None) -> HirType | None: ...
    def _clean_callable_param_names(
        self,
        function: HirFunction | None,
    ) -> set[str]: ...
    def _clean_callable_list_param_names(
        self,
        function: HirFunction | None,
    ) -> set[str]: ...
    def _clean_callable_dict_param_names(
        self,
        function: HirFunction | None,
    ) -> set[str]: ...
    def _clean_callable_set_param_names(
        self,
        function: HirFunction | None,
    ) -> set[str]: ...
    def _clean_callable_tuple_param_names(
        self,
        function: HirFunction | None,
    ) -> set[str]: ...
    def _clean_callable_array_param_names(
        self,
        function: HirFunction | None,
    ) -> set[str]: ...
    def _legacy_callable_boundary_param_names(
        self,
        function: HirFunction | None,
    ) -> set[str]: ...
    def _clean_callable_targets_from_list_loop(
        self,
        statement: HirFor,
        list_names: set[str] | None,
        tuple_names: set[str] | None = None,
        dict_names: set[str] | None = None,
    ) -> set[str]: ...
    def _clean_callable_dict_targets_from_list_loop(
        self,
        statement: HirFor,
        list_names: set[str] | None,
        tuple_names: set[str] | None = None,
        dict_names: set[str] | None = None,
    ) -> set[str]: ...
    def _clean_callable_targets_from_dict_view_loop(
        self,
        statement: HirFor,
        dict_names: set[str] | None,
    ) -> set[str]: ...
    def _clean_callable_list_targets_from_dict_view_loop(
        self,
        statement: HirFor,
        dict_names: set[str] | None,
    ) -> set[str]: ...
    def _clean_callable_dict_targets_from_dict_view_loop(
        self,
        statement: HirFor,
        dict_names: set[str] | None,
    ) -> set[str]: ...
    def _clean_callable_tuple_targets_from_dict_items_loop(
        self,
        statement: HirFor,
        dict_names: set[str] | None,
    ) -> set[str]: ...
    def _clean_callable_targets_from_set_loop(
        self,
        statement: HirFor,
        set_names: set[str] | None,
    ) -> set[str]: ...
    def _clean_callable_targets_from_set_iterator_loop(
        self,
        statement: HirFor,
        iterator_names: set[str] | None,
    ) -> set[str]: ...
    def _clean_callable_targets_from_tuple_loop(
        self,
        statement: HirFor,
        tuple_names: set[str] | None,
    ) -> set[str]: ...
    def _clean_callable_targets_from_array_loop(
        self,
        statement: HirFor,
        array_names: set[str] | None,
    ) -> set[str]: ...
    def _clean_callable_targets_from_list_iterator_loop(
        self,
        statement: HirFor,
        iterator_names: set[str] | None,
    ) -> set[str]: ...
    def _clean_callable_list_targets_from_list_iterator_loop(
        self,
        statement: HirFor,
        iterator_names: set[str] | None,
    ) -> set[str]: ...
    def _clean_callable_dict_targets_from_list_iterator_loop(
        self,
        statement: HirFor,
        iterator_names: set[str] | None,
    ) -> set[str]: ...
    def _clean_callable_targets_from_tuple_iterator_loop(
        self,
        statement: HirFor,
        tuple_names: set[str] | None,
        iterator_names: set[str] | None,
    ) -> set[str]: ...
    def _clean_callable_targets_from_array_iterator_loop(
        self,
        statement: HirFor,
        array_names: set[str] | None,
        iterator_names: set[str] | None,
    ) -> set[str]: ...
    def _clean_callable_targets_from_dict_view_iterator_loop(
        self,
        statement: HirFor,
        dict_names: set[str] | None,
        iterator_names: set[str] | None,
    ) -> set[str]: ...
    def _clean_callable_list_targets_from_dict_view_iterator_loop(
        self,
        statement: HirFor,
        dict_names: set[str] | None,
        iterator_names: set[str] | None,
    ) -> set[str]: ...
    def _clean_callable_dict_targets_from_dict_view_iterator_loop(
        self,
        statement: HirFor,
        dict_names: set[str] | None,
        iterator_names: set[str] | None,
    ) -> set[str]: ...
    def _clean_callable_tuple_targets_from_dict_items_iterator_loop(
        self,
        statement: HirFor,
        dict_names: set[str] | None,
        iterator_names: set[str] | None,
    ) -> set[str]: ...
    def _list_decl_uses_clean_callable_storage(
        self,
        statement: HirVarDecl,
        callable_names: set[str] | None = None,
        clean_list_names: set[str] | None = None,
        clean_tuple_names: set[str] | None = None,
        clean_dict_names: set[str] | None = None,
    ) -> bool: ...
    def _dict_decl_uses_clean_callable_storage(
        self,
        statement: HirVarDecl,
        callable_names: set[str] | None = None,
        *,
        clean_list_names: set[str] | None = None,
        clean_dict_names: set[str] | None = None,
        clean_tuple_names: set[str] | None = None,
    ) -> bool: ...
    def _set_decl_uses_clean_callable_storage(
        self,
        statement: HirVarDecl,
        callable_names: set[str] | None = None,
        set_names: set[str] | None = None,
    ) -> bool: ...
    def _tuple_decl_uses_clean_callable_storage(
        self,
        statement: HirVarDecl,
        callable_names: set[str] | None = None,
        tuple_names: set[str] | None = None,
        *,
        clean_list_names: set[str] | None = None,
        clean_dict_names: set[str] | None = None,
    ) -> bool: ...
    def _array_decl_uses_clean_callable_storage(
        self,
        statement: HirVarDecl,
        callable_names: set[str] | None = None,
        array_names: set[str] | None = None,
    ) -> bool: ...
    def _expr_is_clean_callable_value_or_storage_element(
        self,
        expression: HirExpression | None,
        *,
        clean_callable_names: set[str] | None = None,
        clean_callable_list_names: set[str] | None = None,
        clean_callable_dict_names: set[str] | None = None,
        clean_callable_tuple_names: set[str] | None = None,
        clean_callable_array_names: set[str] | None = None,
    ) -> bool: ...
    def _expr_is_legacy_callable_boundary_source(
        self,
        expression: HirExpression | None,
    ) -> bool: ...
    def _tuple_iterator_decl_uses_clean_callable_storage(
        self,
        statement: HirVarDecl,
        tuple_names: set[str] | None = None,
        iterator_names: set[str] | None = None,
    ) -> bool: ...
    def _array_iterator_decl_uses_clean_callable_storage(
        self,
        statement: HirVarDecl,
        array_names: set[str] | None = None,
        iterator_names: set[str] | None = None,
    ) -> bool: ...
    def _list_iterator_decl_uses_clean_callable_storage(
        self,
        statement: HirVarDecl,
        list_names: set[str] | None = None,
        iterator_names: set[str] | None = None,
        dict_names: set[str] | None = None,
        tuple_names: set[str] | None = None,
    ) -> bool: ...
    def _set_iterator_decl_uses_clean_callable_storage(
        self,
        statement: HirVarDecl,
        set_names: set[str] | None = None,
        iterator_names: set[str] | None = None,
    ) -> bool: ...
    def _dict_view_iterator_decl_uses_clean_callable_storage(
        self,
        statement: HirVarDecl,
        dict_names: set[str] | None = None,
        iterator_names: set[str] | None = None,
    ) -> bool: ...
    def _runtime_callable_assignment_target_type(
        self,
        target: HirExpression,
        current_function: HirFunction | None,
    ) -> HirType | None: ...
    def _expr_is_clean_callable_list_value(
        self,
        expression: HirExpression | None,
        callable_names: set[str] | None = None,
        list_names: set[str] | None = None,
        tuple_names: set[str] | None = None,
        dict_names: set[str] | None = None,
    ) -> bool: ...
    def _expr_is_clean_callable_dict_value(
        self,
        expression: HirExpression | None,
        callable_names: set[str] | None = None,
        dict_names: set[str] | None = None,
        tuple_names: set[str] | None = None,
        list_names: set[str] | None = None,
    ) -> bool: ...
    def _expr_is_clean_callable_set_value(
        self,
        expression: HirExpression | None,
        callable_names: set[str] | None = None,
        set_names: set[str] | None = None,
    ) -> bool: ...
    def _expr_is_clean_callable_tuple_value(
        self,
        expression: HirExpression | None,
        callable_names: set[str] | None = None,
        tuple_names: set[str] | None = None,
        *,
        clean_list_names: set[str] | None = None,
        clean_dict_names: set[str] | None = None,
    ) -> bool: ...
    def _expr_is_clean_callable_array_value(
        self,
        expression: HirExpression | None,
        callable_names: set[str] | None = None,
        array_names: set[str] | None = None,
    ) -> bool: ...
    def _is_list_iterator_type(
        self,
        typ: HirType | None,
    ) -> TypeGuard[HirUnresolvedType]: ...
    def _is_set_iterator_type(
        self,
        typ: HirType | None,
    ) -> TypeGuard[HirUnresolvedType]: ...
    def _is_tuple_iterator_type(
        self,
        typ: HirType | None,
    ) -> TypeGuard[HirUnresolvedType]: ...
    def _is_array_iterator_type(
        self,
        value_type: HirType | None,
    ) -> TypeGuard[HirUnresolvedType]: ...
    def _is_dict_view_iterator_type(
        self,
        value_type: HirType | None,
    ) -> TypeGuard[HirUnresolvedType]: ...
    def _expr_is_clean_callable_list_iterator_value(
        self,
        expression: HirExpression | None,
        list_names: set[str] | None = None,
        iterator_names: set[str] | None = None,
        dict_names: set[str] | None = None,
        tuple_names: set[str] | None = None,
    ) -> bool: ...
    def _expr_is_clean_callable_set_iterator_value(
        self,
        expression: HirExpression | None,
        set_names: set[str] | None = None,
        iterator_names: set[str] | None = None,
    ) -> bool: ...
    def _expr_is_clean_callable_tuple_iterator_value(
        self,
        expression: HirExpression | None,
        tuple_names: set[str] | None = None,
        iterator_names: set[str] | None = None,
    ) -> bool: ...
    def _expr_is_clean_callable_array_iterator_value(
        self,
        expression: HirExpression | None,
        array_names: set[str] | None = None,
        iterator_names: set[str] | None = None,
    ) -> bool: ...
    def _expr_is_clean_callable_dict_view_iterator_value(
        self,
        expression: HirExpression | None,
        dict_names: set[str] | None = None,
        iterator_names: set[str] | None = None,
    ) -> bool: ...
