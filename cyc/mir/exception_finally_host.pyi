"""Declare external lowerer capabilities consumed by try/finally fast-path analysis."""

from typing import Protocol

from cyc.hir.nodes import (
    HirCall,
    HirDel,
    HirExpression,
    HirFor,
    HirFunction,
    HirNameRef,
    HirRaise,
    HirReturn,
    HirStatement,
    HirTry,
    HirType,
    HirVarDecl,
)
from cyc.mir.exception_contract import (
    CleanCallableAnalysisContext,
    TryCallableContext,
)
from cyc.mir.exception_flow_contract import ExceptionUnwindAnalysisState
from cyc.mir.exception_unwind_host import ExceptionUnwindHost
from cyc.mir.ir import MirFunction

__all__: list[str] = ["ExceptionFinallyHost"]

class ExceptionFinallyHost(
    ExceptionUnwindHost,
    Protocol,
):
    """Summarize non-recursive host capabilities required by try/finally analysis."""

    _class_fields: dict[str, dict[str, int]]
    _current_func: MirFunction
    _current_hir_func: HirFunction | None

    def _try_finally_return_nested_branches(
        self, *args: object, **kwargs: object
    ) -> tuple[bool, bool]: ...
    def _try_finally_return_loop_supports_zero_cost(
        self, *args: object, **kwargs: object
    ) -> tuple[bool, bool]: ...
    def _try_finally_loop_exit_branch_supports_zero_cost(
        self, *args: object, **kwargs: object
    ) -> tuple[bool, bool]: ...
    def _try_finally_loop_exit_leaf_supports_zero_cost(
        self, *args: object, **kwargs: object
    ) -> bool: ...
    def _catch_stmt_payload_is_safe(
        self, *args: object, **kwargs: object
    ) -> bool: ...
    def _zero_cost_catch_return_supports_fast_path(
        self, *args: object, **kwargs: object
    ) -> bool: ...
    def _zero_cost_catch_generic_stmt_supports_fast_path(
        self, *args: object, **kwargs: object
    ) -> bool: ...
    @staticmethod
    def _new_catch_callable_context(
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
        legacy_callable_boundary_names: set[str] | None,
    ) -> TryCallableContext: ...
    def _uses_zero_cost_exceptions(
        self,
        function: HirFunction | None = None,
    ) -> bool: ...
    def _clean_callable_context_for_function(
        self,
        function: HirFunction | None,
    ) -> CleanCallableAnalysisContext: ...
    def _type_needs_cleanup(self, value_type: HirType | None) -> bool: ...
    def _local_exact_class_value_decl_supports_zero_cost_fast_path(
        self,
        statement: HirVarDecl,
        value_type: HirType | None,
    ) -> bool: ...
    def _try_body_contains_call(self, statement: HirTry) -> bool: ...
    def _catch_clauses_support_zero_cost_fast_path(
        self,
        statement: HirTry,
        *,
        base_context: TryCallableContext,
        thrown_names: set[str] | None,
        current_func: HirFunction,
        visiting: set[int],
    ) -> bool: ...
    def _try_body_thrown_names(
        self,
        statement: HirTry,
        *,
        current_func: HirFunction,
        visiting: set[int],
        context: TryCallableContext,
    ) -> set[str] | None: ...
    def _try_body_supports_zero_cost_fast_path(
        self,
        statement: HirTry,
        *,
        current_func: HirFunction,
        visiting: set[int],
        context: TryCallableContext,
    ) -> bool: ...
    def _try_body_statement_supports_zero_cost_fast_path(
        self,
        statement: HirStatement,
        *,
        current_func: HirFunction,
        visiting: set[int],
        context: TryCallableContext,
    ) -> bool: ...
    def _preallocate_variant_union_locals(self, statement: HirTry) -> None: ...
    def _lower_zero_cost_try(
        self,
        statement: HirTry,
    ) -> None: ...
    def _lower_zero_cost_finally_normal_only(self, statement: HirTry) -> None: ...
    def _lower_zero_cost_finally_return_cleanup(self, statement: HirTry) -> None: ...
    def _lower_zero_cost_finally_control_flow_cleanup_with_unwind_region(
        self,
        statement: HirTry,
        *,
        region_name: str,
    ) -> None: ...
    def _lower_zero_cost_finally_control_flow_cleanup(
        self,
        statement: HirTry,
    ) -> None: ...
    def _lower_zero_cost_finally_unwind_cleanup(self, statement: HirTry) -> None: ...
    def _array_decl_uses_clean_callable_storage(
        self,
        statement: HirVarDecl,
        clean_locals: set[str] | None = None,
        clean_array_names: set[str] | None = None,
    ) -> bool: ...
    def _array_iterator_decl_uses_clean_callable_storage(
        self,
        statement: HirVarDecl,
        clean_array_names: set[str] | None = None,
        clean_array_iterator_names: set[str] | None = None,
    ) -> bool: ...
    def _del_stmt_supports_zero_cost_fast_path(self, statement: HirDel) -> bool: ...
    def _dict_decl_uses_clean_callable_storage(
        self,
        statement: HirVarDecl,
        clean_locals: set[str] | None = None,
        *,
        clean_list_names: set[str] | None = None,
        clean_dict_names: set[str] | None = None,
        clean_tuple_names: set[str] | None = None,
    ) -> bool: ...
    def _dict_view_iterator_decl_uses_clean_callable_storage(
        self,
        statement: HirVarDecl,
        clean_dict_names: set[str] | None = None,
        clean_dict_view_iterator_names: set[str] | None = None,
    ) -> bool: ...
    def _expr_calls_explicit_exception_abi_function(
        self,
        expression: HirExpression,
        current_function: HirFunction,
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
    ) -> bool: ...
    def _expr_creates_cleanup_temporary(self, expression: HirExpression) -> bool: ...
    def _expr_uses_dynamic_exception_abi_call(
        self,
        expression: HirExpression,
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
    ) -> bool: ...
    def _expr_uses_vref_dynamic_method_call(
        self,
        expression: HirExpression,
        *,
        allow_clean_dispatch: bool = False,
    ) -> bool: ...
    def _function_signature_supports_no_unwind_container_fast_path(
        self,
        function: HirFunction,
    ) -> bool: ...
    def _list_decl_uses_clean_callable_storage(
        self,
        statement: HirVarDecl,
        clean_locals: set[str] | None = None,
        clean_list_names: set[str] | None = None,
        clean_tuple_names: set[str] | None = None,
        clean_dict_names: set[str] | None = None,
    ) -> bool: ...
    def _list_iterator_decl_uses_clean_callable_storage(
        self,
        statement: HirVarDecl,
        clean_list_names: set[str] | None = None,
        clean_list_iterator_names: set[str] | None = None,
        clean_dict_names: set[str] | None = None,
        clean_tuple_names: set[str] | None = None,
    ) -> bool: ...
    def _set_decl_uses_clean_callable_storage(
        self,
        statement: HirVarDecl,
        clean_locals: set[str] | None = None,
        clean_set_names: set[str] | None = None,
    ) -> bool: ...
    def _set_iterator_decl_uses_clean_callable_storage(
        self,
        statement: HirVarDecl,
        clean_set_names: set[str] | None = None,
        clean_set_iterator_names: set[str] | None = None,
    ) -> bool: ...
    def _static_function_uses_unbridgeable_explicit_exception_abi(
        self,
        function: HirFunction | None,
    ) -> bool: ...
    def _tuple_decl_uses_clean_callable_storage(
        self,
        statement: HirVarDecl,
        clean_locals: set[str] | None = None,
        clean_tuple_names: set[str] | None = None,
        *,
        clean_list_names: set[str] | None = None,
        clean_dict_names: set[str] | None = None,
    ) -> bool: ...
    def _tuple_iterator_decl_uses_clean_callable_storage(
        self,
        statement: HirVarDecl,
        clean_tuple_names: set[str] | None = None,
        clean_tuple_iterator_names: set[str] | None = None,
    ) -> bool: ...
    def _type_contains_explicit_dynamic_exception_abi(
        self,
        value_type: HirType | None,
    ) -> bool: ...
    def _type_is_top_level_vref_dict_value(
        self,
        value_type: HirType | None,
    ) -> bool: ...
    def _type_is_top_level_vref_list(self, value_type: HirType | None) -> bool: ...
    def _type_is_top_level_vref_tuple(self, value_type: HirType | None) -> bool: ...
    def _type_supports_zero_cost_fast_path(
        self,
        value_type: HirType | None,
        *,
        allow_top_level_dynamic_data: bool = True,
    ) -> bool: ...
    def _call_is_known_no_unwind_default_class_construction(
        self, call: HirCall
    ) -> bool: ...
    def _clean_callable_set_param_names(self, func: HirFunction | None) -> set[str]: ...
    def _clean_callable_targets_from_array_iterator_loop(
        self,
        stmt: HirFor,
        clean_callable_array_names: set[str] | None,
        clean_callable_array_iterator_names: set[str] | None,
    ) -> set[str]: ...
    def _clean_callable_targets_from_array_loop(
        self, stmt: HirFor, clean_callable_array_names: set[str] | None
    ) -> set[str]: ...
    def _clean_callable_targets_from_set_loop(
        self, stmt: HirFor, clean_callable_set_names: set[str] | None
    ) -> set[str]: ...
    def _desugar_try_except_finally(self, stmt: HirTry) -> HirTry: ...
    def _finally_body_calls_are_in_zero_cost_exit_statements(
        self, body: list[HirStatement], *, current_func: HirFunction | None = None
    ) -> bool: ...
    def _finally_body_calls_only_zero_cost_no_unwind_functions(
        self, body: list[HirStatement], visiting: set[int] | None = None
    ) -> bool: ...
    def _finally_body_contains_call(self, body: list[HirStatement]) -> bool: ...
    def _finally_body_supports_zero_cost_cleanup(
        self,
        body: list[HirStatement],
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
    ) -> bool: ...
    def _finally_return_statement_supports_zero_cost(
        self,
        statement: HirReturn,
        *,
        allow_calls: bool,
        current_func: HirFunction | None,
        context: CleanCallableAnalysisContext,
    ) -> bool: ...
    def _update_finally_loop_clean_callable_context(
        self,
        stmt: HirFor,
        context: CleanCallableAnalysisContext,
    ) -> None: ...
    def _is_exception_record_raise(self, stmt: HirRaise) -> bool: ...
    def _is_user_exception_raise(self, stmt: HirRaise) -> bool: ...
    def _is_zero_cost_user_exception_constructor_raise(
        self, expr: HirCall, visiting: set[int]
    ) -> bool: ...
    def _is_zero_cost_user_exception_name_raise(
        self, expr: HirNameRef, visiting: set[int]
    ) -> bool: ...
    def _legacy_callable_boundary_param_names(
        self, func: HirFunction | None
    ) -> set[str]: ...
    def _local_exact_class_value_decl_initializer_may_unwind(
        self, stmt: HirVarDecl, visiting: set[int] | None
    ) -> bool: ...
    def _lower_try(self, stmt: HirTry) -> None: ...
    def _metadata_targets_are_zero_cost(self, targets: list[HirFunction]) -> bool: ...
    def _metadata_targets_are_zero_cost_no_unwind(
        self, targets: list[HirFunction], visiting: set[int]
    ) -> bool: ...
    def _metadata_targets_are_zero_cost_or_bridgeable(
        self, targets: list[HirFunction]
    ) -> bool: ...
    def _nested_try_can_unwind_through_zero_cost_finally_scan(
        self, stmt: HirTry, current_func: HirFunction | None, visiting: set[int] | None
    ) -> bool: ...
    def _nested_try_has_supported_loop_exit_control_flow(
        self, stmt: HirTry, current_func: HirFunction | None, visiting: set[int] | None
    ) -> bool: ...
    def _nested_try_has_supported_return_control_flow(
        self, stmt: HirTry, current_func: HirFunction | None, visiting: set[int] | None
    ) -> bool: ...
    def _nested_try_unwind_can_leave_zero_cost_catch_body(
        self,
        stmt: HirTry,
        current_func: HirFunction,
        visiting: ExceptionUnwindAnalysisState | set[int],
    ) -> bool: ...
    def _stmt_calls_only_zero_cost_direct_or_clean_callable_functions(
        self,
        stmt: HirStatement,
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
    ) -> bool: ...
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
    ) -> bool: ...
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
    ) -> bool: ...
    def _try_supports_zero_cost_special_form(
        self,
        stmt: HirTry,
        *,
        current_func: HirFunction | None,
        visiting: set[int],
        requested_context: dict[str, set[str] | None],
    ) -> bool: ...
    def _new_try_callable_context(
        self,
        current_func: HirFunction,
        requested_clean_context: dict[str, set[str] | None],
        legacy_callable_boundary_names: set[str] | None,
    ) -> TryCallableContext: ...
    def _try_finally_body_can_throw_user_exception(
        self, stmt: HirTry, current_func: HirFunction | None, visiting: set[int] | None
    ) -> bool: ...
    def _try_finally_loop_exit_body_supports_zero_cost(
        self,
        body: list[HirStatement],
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
    ) -> tuple[bool, bool]: ...
    def _try_finally_normal_only_try_body_supports_zero_cost(
        self,
        body: list[HirStatement],
        current_func: HirFunction | None,
        visiting: set[int] | None,
        clean_context: CleanCallableAnalysisContext | None = None,
    ) -> bool: ...
    def _try_finally_return_body_supports_zero_cost(
        self,
        body: list[HirStatement],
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
    ) -> tuple[bool, bool]: ...
    def _unwind_call_with_cleanup_temporary_is_supported(
        self, _call: HirCall, resolved: HirFunction, current_func: HirFunction | None
    ) -> bool: ...
    def _update_finally_return_loop_context(
        self, stmt: HirFor, context: TryCallableContext
    ) -> None: ...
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
    ) -> bool: ...
    def _zero_cost_catch_body_supports_fast_path(
        self,
        body: list[HirStatement],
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
    ) -> bool: ...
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
    ) -> bool: ...
    def _zero_cost_catch_return_is_supported(
        self,
        caught_name: str | None,
        as_name: str | None,
        body: list[HirStatement],
        thrown_names: set[str] | None = None,
    ) -> bool: ...
    def _zero_cost_catch_stmt_supports_fast_path(
        self,
        nested: HirStatement,
        *,
        caught_name: str | None,
        as_name: str | None,
        body: list[HirStatement],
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
    ) -> bool: ...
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
    ) -> bool: ...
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
    ) -> bool: ...
    def _zero_cost_user_exception_ctor_is_trivial(
        self, ctor: HirFunction | None, visiting: set[int] | None = None
    ) -> bool: ...
