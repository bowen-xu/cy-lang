"""Declare lowerer capabilities consumed by the exception unwind analysis role."""

from collections.abc import Iterator, Sequence
from typing import Protocol, Unpack, override

from cyc.hir.exception_effects import ExceptionEffectSummary
from cyc.hir.nodes import (
    HirCall,
    HirClass,
    HirExpression,
    HirFor,
    HirFunction,
    HirMatchCase,
    HirRaise,
    HirStatement,
    HirSubscript,
    HirTry,
    HirType,
    HirVarDecl,
    HirVrefType,
)
from cyc.mir.exception_analysis_host import ExceptionAnalysisHost
from cyc.mir.exception_contract import (
    CleanCallableAnalysisContext,
    ZeroCostSupportContext,
)
from cyc.mir.exception_flow_contract import (
    BodyUnwindAnalysisOptions,
    CleanCallableAnalysisOptions,
    ExceptionClause,
    ExceptionUnwindAnalysisState,
)
from cyc.mir.ir import MirFunction
from cyc.mir.variant_contract import (
    ConstructorTableArguments,
    TypeObjectConstructorCase,
)

__all__: list[str] = ["ExceptionUnwindHost"]

class ExceptionUnwindHost(ExceptionAnalysisHost, Protocol):
    """Provide host capabilities required by exception unwind analysis for static checking."""

    _classes: dict[str, HirClass]
    _class_fields: dict[str, dict[str, int]]
    _current_hir_func: HirFunction | None

    def _update_clean_callable_context_from_for_stmt(
        self, *args: object, **kwargs: object
    ) -> None: ...
    def _update_body_unwind_context_from_stmt(
        self, *args: object, **kwargs: object
    ) -> bool: ...
    def _raise_stmt_unwind_exception_names(
        self, *args: object, **kwargs: object
    ) -> set[str] | None: ...
    def _nested_stmt_unwind_exception_names(
        self, *args: object, **kwargs: object
    ) -> set[str] | None: ...

    def _assignment_targets_with_resolved_setitem(
        self,
        target: HirExpression | None,
    ) -> Iterator[HirSubscript]: ...
    def _constructor_class_for_call(self, call: HirCall) -> HirClass | None: ...
    def _resolved_constructor_for_call(
        self,
        call: HirCall,
    ) -> HirFunction | None: ...
    def _class_value_storage_supports_zero_cost_fast_path(
        self,
        class_definition: HirClass,
    ) -> bool: ...
    def _expr_is_clean_callable_list_value(
        self,
        expression: HirExpression | None,
        clean_locals: set[str] | None = None,
        clean_list_names: set[str] | None = None,
        clean_tuple_names: set[str] | None = None,
        clean_dict_names: set[str] | None = None,
    ) -> bool: ...
    def _expr_is_clean_callable_tuple_value(
        self,
        expression: HirExpression | None,
        clean_locals: set[str] | None = None,
        clean_tuple_names: set[str] | None = None,
        *,
        clean_list_names: set[str] | None = None,
        clean_dict_names: set[str] | None = None,
    ) -> bool: ...
    def _expr_is_clean_callable_set_value(
        self,
        expression: HirExpression | None,
        clean_locals: set[str] | None = None,
        clean_set_names: set[str] | None = None,
    ) -> bool: ...
    def _expr_is_clean_callable_dict_value(
        self,
        expression: HirExpression | None,
        clean_locals: set[str] | None = None,
        clean_dict_names: set[str] | None = None,
        clean_tuple_names: set[str] | None = None,
        clean_list_names: set[str] | None = None,
    ) -> bool: ...
    def _expr_is_clean_callable_list_iterator_value(
        self,
        expression: HirExpression | None,
        clean_list_names: set[str] | None = None,
        clean_list_iterator_names: set[str] | None = None,
        clean_dict_names: set[str] | None = None,
        clean_tuple_names: set[str] | None = None,
    ) -> bool: ...
    def _expr_is_clean_callable_set_iterator_value(
        self,
        expression: HirExpression | None,
        clean_set_names: set[str] | None = None,
        clean_set_iterator_names: set[str] | None = None,
    ) -> bool: ...
    def _expr_is_clean_callable_tuple_iterator_value(
        self,
        expression: HirExpression | None,
        clean_tuple_names: set[str] | None = None,
        clean_tuple_iterator_names: set[str] | None = None,
    ) -> bool: ...
    def _expr_is_clean_callable_dict_view_iterator_value(
        self,
        expression: HirExpression | None,
        clean_dict_names: set[str] | None = None,
        clean_dict_view_iterator_names: set[str] | None = None,
    ) -> bool: ...
    def _try_finally_supports_zero_cost_return_cleanup(
        self,
        statement: HirTry,
        current_func: HirFunction | None = None,
        visiting: ExceptionUnwindAnalysisState | set[int] | None = None,
        **options: Unpack[CleanCallableAnalysisOptions],
    ) -> bool: ...
    def _try_finally_supports_zero_cost_loop_exit_cleanup(
        self,
        statement: HirTry,
        current_func: HirFunction | None = None,
        visiting: ExceptionUnwindAnalysisState | set[int] | None = None,
        **options: Unpack[CleanCallableAnalysisOptions],
    ) -> bool: ...
    def _walk_statements_skipping_supported_nested_try(
        self,
        body: list[HirStatement],
        *,
        current_func: HirFunction | None,
        visiting: ExceptionUnwindAnalysisState | set[int] | None,
        skip_zero_cost_try_except: bool = False,
    ) -> Iterator[HirStatement]: ...
    def _nested_try_can_be_skipped_in_zero_cost_finally_scan(
        self,
        statement: HirTry,
        current_func: HirFunction | None,
        visiting: ExceptionUnwindAnalysisState | set[int] | None,
    ) -> bool: ...
    def _statement_dynamic_call_effect_summary(
        self,
        statement: HirStatement,
        *,
        current_func: HirFunction | None = None,
        allow_clean_vref_dispatch: bool = False,
        **options: Unpack[CleanCallableAnalysisOptions],
    ) -> ExceptionEffectSummary: ...
    def _stmt_calls_explicit_exception_abi_function(
        self,
        statement: HirStatement,
        current_func: HirFunction,
        **options: Unpack[CleanCallableAnalysisOptions],
    ) -> bool: ...
    def _call_target_uses_unbridgeable_explicit_exception_abi(
        self,
        call: HirCall,
        target: HirFunction | None,
    ) -> bool: ...
    def _function_supports_zero_cost_fast_path(
        self,
        function: HirFunction,
    ) -> bool: ...
    def _call_has_runtime_kwargs_unpack(self, call: HirCall) -> bool: ...
    @override
    def _complete_call_args(
        self,
        func: HirFunction,
        args: list[HirExpression],
        kwargs: dict[str, HirExpression] | None = None,
        *,
        skip_self: bool = False,
    ) -> list[HirExpression]: ...
    def _callable_target_can_use_clean_abi(
        self,
        target: HirFunction | None,
    ) -> bool: ...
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
    def _clean_callable_tuple_param_names(
        self,
        function: HirFunction | None,
    ) -> set[str]: ...
    def _clean_callable_array_param_names(
        self,
        function: HirFunction | None,
    ) -> set[str]: ...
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
    def _expr_is_top_level_legacy_callable_boundary_value(
        self,
        expression: HirExpression | None,
        legacy_callable_boundary_names: set[str] | None = None,
    ) -> bool: ...
    def _expr_is_legacy_callable_storage_element(
        self,
        expression: HirExpression | None,
    ) -> bool: ...
    def _callable_decl_has_later_legacy_redefinition(
        self,
        declaration: HirVarDecl,
        current_func: HirFunction | None = None,
    ) -> bool: ...
    def _effective_vref_receiver_expr(
        self,
        expression: HirExpression,
    ) -> HirExpression: ...
    def _vref_dynamic_call_can_use_clean_abi(self, call: HirCall) -> bool: ...
    def _vref_receiver_is_type_object_owned_result_view(
        self,
        expression: HirExpression,
    ) -> bool: ...
    def _find_vref_clean_actual_method(
        self,
        actual_class: HirClass | None,
        interface_method: HirFunction,
    ) -> HirFunction | None: ...
    def _collect_runtime_vref_target_names_from_type(
        self,
        value_type: HirType | None,
        names: set[str],
    ) -> None: ...
    def _vref_class_for_target_name(
        self,
        target_name: str,
    ) -> HirClass | None: ...
    def _vref_runtime_classes_for_target(
        self,
        target_name: str,
    ) -> list[HirClass]: ...
    def _interface_type_object_constructor_table_args(
        self,
        call: HirCall,
        cases: Sequence[TypeObjectConstructorCase],
    ) -> ConstructorTableArguments | None: ...
    @override
    def _exception_class_matches(
        self,
        raised_class: str,
        caught_name: str | None,
    ) -> bool: ...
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
    ) -> bool: ...
    def _metadata_stmt_unwind_exception_names(
        self,
        statement: HirStatement,
        visiting: ExceptionUnwindAnalysisState | set[int],
        *,
        current_func: HirFunction | None = None,
    ) -> set[str] | None: ...
    def _metadata_expr_unwind_exception_names(
        self,
        expression: HirExpression,
        visiting: ExceptionUnwindAnalysisState | set[int],
        *,
        current_func: HirFunction | None = None,
    ) -> set[str] | None: ...
    def _function_body_and_parameter_unwind_exception_names(
        self,
        func: HirFunction,
        visiting: ExceptionUnwindAnalysisState | set[int],
    ) -> set[str] | None: ...
    def _metadata_targets_unwind_exception_names(
        self,
        targets: list[HirFunction],
        visiting: ExceptionUnwindAnalysisState | set[int],
        *,
        current_func: HirFunction | None = None,
    ) -> set[str] | None: ...
    def _call_unwind_exception_names_in_zero_cost_context(
        self,
        call: HirCall,
        visiting: ExceptionUnwindAnalysisState | set[int],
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
    ) -> set[str] | None: ...
    def _call_target_unwind_exception_names_in_zero_cost_context(
        self,
        target: HirFunction,
        visiting: ExceptionUnwindAnalysisState | set[int],
        *,
        call: HirCall | None,
        current_func: HirFunction | None,
    ) -> set[str] | None: ...
    def _type_object_constructor_call_unwind_exception_names(
        self,
        call: HirCall,
        visiting: ExceptionUnwindAnalysisState | set[int],
        *,
        current_func: HirFunction | None,
    ) -> set[str] | None: ...
    def _class_value_constructor_call_unwind_exception_names(
        self,
        call: HirCall,
        visiting: ExceptionUnwindAnalysisState | set[int],
        *,
        current_func: HirFunction | None,
    ) -> set[str] | None: ...
    def _call_target_body_unwind_exception_names_in_zero_cost_context(
        self,
        target: HirFunction,
        visiting: ExceptionUnwindAnalysisState | set[int],
        *,
        call: HirCall | None,
        current_func: HirFunction | None,
    ) -> set[str] | None: ...
    def _call_target_clean_callable_static_arg_targets(
        self,
        call: HirCall | None,
        target: HirFunction,
        *,
        current_func: HirFunction | None,
        visiting: ExceptionUnwindAnalysisState | set[int] | None = None,
    ) -> dict[str, HirFunction]: ...
    def _clean_callable_static_target(
        self,
        expression: HirExpression | None,
        visiting: ExceptionUnwindAnalysisState | set[int],
    ) -> HirFunction | None: ...
    def _legacy_clean_callable_target_unwind_exception_names(
        self,
        target: HirFunction,
        visiting: ExceptionUnwindAnalysisState | set[int],
    ) -> set[str] | None: ...
    def _clean_callable_call_unwind_exception_names(
        self,
        call: HirCall,
        *,
        current_func: HirFunction | None,
        visiting: ExceptionUnwindAnalysisState | set[int],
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
    ) -> set[str] | None: ...
    def _expr_call_unwind_exception_names(
        self,
        expression: HirExpression,
        visiting: ExceptionUnwindAnalysisState | set[int],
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
    ) -> set[str] | None: ...
    def _vref_call_unwind_exception_names(
        self,
        call: HirCall,
        visiting: ExceptionUnwindAnalysisState | set[int],
    ) -> set[str] | None: ...
    def _vref_call_actual_classes_for_receiver(
        self,
        receiver_expression: HirExpression,
        receiver_type: HirVrefType,
    ) -> list[HirClass]: ...
    def _legacy_vref_actual_unwind_exception_names(
        self,
        actual_method: HirFunction,
        visiting: ExceptionUnwindAnalysisState | set[int],
    ) -> set[str] | None: ...
    def _exception_type_name_matches_any_catch(
        self,
        exact_name: str,
        except_clauses: list[ExceptionClause],
    ) -> bool: ...
    def _exception_type_name_matches_catch(
        self,
        exact_name: str,
        caught_name: str | None,
    ) -> bool: ...
    def _zero_cost_raise_exact_exception_name(
        self,
        statement: HirRaise,
    ) -> str | None: ...
    def _normalized_clean_callable_context(
        self,
        current_function: HirFunction | None,
        **options: Unpack[CleanCallableAnalysisOptions],
    ) -> CleanCallableAnalysisContext: ...
    def _clean_callable_context_before_try(
        self,
        target: HirTry,
        current_function: HirFunction | None,
    ) -> CleanCallableAnalysisContext: ...
    def _clean_callable_targets_from_list_loop(
        self,
        statement: HirFor,
        list_names: set[str] | None,
        tuple_names: set[str] | None = None,
        dict_names: set[str] | None = None,
    ) -> set[str]: ...
    def _clean_callable_list_targets_from_list_loop(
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
    def _clean_callable_targets_from_tuple_loop(
        self,
        statement: HirFor,
        tuple_names: set[str] | None,
    ) -> set[str]: ...
    def _clean_callable_targets_from_list_iterator_loop(
        self,
        statement: HirFor,
        iterator_names: set[str] | None,
    ) -> set[str]: ...
    def _clean_callable_targets_from_set_iterator_loop(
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
    def _expr_is_legacy_callable_boundary_source(
        self,
        expression: HirExpression | None,
    ) -> bool: ...
    def _update_legacy_callable_boundary_context_from_stmt(
        self,
        statement: HirStatement,
        legacy_callable_boundary_names: set[str],
    ) -> None: ...
    def _try_supports_zero_cost_fast_path(
        self,
        statement: HirTry,
        current_func: HirFunction | None = None,
        visiting: ExceptionUnwindAnalysisState | set[int] | None = None,
        **options: Unpack[CleanCallableAnalysisOptions],
    ) -> bool: ...
    def _raise_supports_zero_cost_fast_path(
        self,
        statement: HirRaise,
        visiting: ExceptionUnwindAnalysisState | set[int] | None = None,
        current_func: HirFunction | None = None,
        **options: Unpack[CleanCallableAnalysisOptions],
    ) -> bool: ...
    def _raise_expr_unwind_exception_names(
        self,
        statement: HirRaise,
        visiting: ExceptionUnwindAnalysisState | set[int],
        *,
        current_func: HirFunction | None = None,
        **options: Unpack[CleanCallableAnalysisOptions],
    ) -> set[str] | None: ...
    def _raise_is_caught_by_except_clauses(
        self,
        statement: HirRaise,
        except_clauses: list[ExceptionClause],
    ) -> bool: ...
    def _local_var_decl_supports_zero_cost_fast_path(
        self,
        statement: HirVarDecl,
        current_function: HirFunction | None,
        **options: Unpack[CleanCallableAnalysisOptions],
    ) -> bool: ...
    def _var_decl_supports_zero_cost_fast_path(
        self,
        statement: HirVarDecl,
        current_function: HirFunction | None,
        **options: Unpack[CleanCallableAnalysisOptions],
    ) -> bool: ...
    def _update_clean_callable_context_from_stmt(
        self,
        statement: HirStatement,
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
    ) -> None: ...
    def _walk_try_body_statements_skipping_caught_nested_try(
        self,
        body: list[HirStatement],
        except_clauses: list[ExceptionClause],
        current_function: HirFunction,
        visiting: ExceptionUnwindAnalysisState | set[int],
    ) -> Iterator[HirStatement]: ...
    def _walk_try_body_statements_skipping_zero_cost_nested_try(
        self,
        body: list[HirStatement],
        current_function: HirFunction,
        visiting: ExceptionUnwindAnalysisState | set[int],
        **options: Unpack[CleanCallableAnalysisOptions],
    ) -> Iterator[HirStatement]: ...
    def _nested_try_can_be_lowered_in_zero_cost_try_body(
        self,
        statement: HirTry,
        current_function: HirFunction,
        visiting: ExceptionUnwindAnalysisState | set[int],
        **options: Unpack[CleanCallableAnalysisOptions],
    ) -> bool: ...
    def _nested_try_unwinds_are_caught_by_except_clauses(
        self,
        statement: HirTry,
        except_clauses: list[ExceptionClause],
        current_function: HirFunction,
        visiting: ExceptionUnwindAnalysisState | set[int],
    ) -> bool: ...
    def _nested_try_does_not_unwind_in_zero_cost_context(
        self,
        statement: HirTry,
        current_function: HirFunction,
        visiting: ExceptionUnwindAnalysisState | set[int],
    ) -> bool: ...
    def _stmt_call_unwinds_are_caught_by_except_clauses(
        self,
        statement: HirStatement,
        except_clauses: list[ExceptionClause],
        visiting: ExceptionUnwindAnalysisState | set[int],
        *,
        current_func: HirFunction | None = None,
        **options: Unpack[CleanCallableAnalysisOptions],
    ) -> bool: ...
    def _stmt_call_unwind_exception_names(
        self,
        statement: HirStatement,
        visiting: ExceptionUnwindAnalysisState | set[int],
        *,
        current_func: HirFunction | None = None,
        **options: Unpack[CleanCallableAnalysisOptions],
    ) -> set[str] | None: ...
    def _except_clauses_have_catch_all(
        self,
        except_clauses: list[ExceptionClause],
    ) -> bool: ...
    @override
    def _body_unwind_exception_names_in_zero_cost_context(
        self,
        body: list[HirStatement],
        current_function: HirFunction,
        visiting: ExceptionUnwindAnalysisState | set[int],
        **options: Unpack[BodyUnwindAnalysisOptions],
    ) -> set[str] | None: ...
    def _stmt_unwind_exception_names_in_zero_cost_context(
        self,
        statement: HirStatement,
        current_function: HirFunction,
        visiting: ExceptionUnwindAnalysisState | set[int],
        **options: Unpack[BodyUnwindAnalysisOptions],
    ) -> set[str] | None: ...
    @override
    def _try_unwind_exception_names_in_zero_cost_context(
        self,
        statement: HirTry,
        current_function: HirFunction,
        visiting: ExceptionUnwindAnalysisState | set[int],
        **options: Unpack[CleanCallableAnalysisOptions],
    ) -> set[str] | None: ...
    def _try_finally_unwind_exception_names_in_zero_cost_context(
        self,
        statement: HirTry,
        current_function: HirFunction,
        visiting: ExceptionUnwindAnalysisState | set[int],
        **options: Unpack[CleanCallableAnalysisOptions],
    ) -> set[str] | None: ...
    def _try_finally_supports_zero_cost_unwind_cleanup(
        self,
        statement: HirTry,
        current_func: HirFunction | None = None,
        visiting: ExceptionUnwindAnalysisState | set[int] | None = None,
    ) -> bool: ...
    def _try_finally_supports_zero_cost_no_unwind_control_flow(
        self,
        statement: HirTry,
        current_func: HirFunction,
        visiting: ExceptionUnwindAnalysisState | set[int],
    ) -> bool: ...
    @override
    def _try_finally_supports_zero_cost_normal_only(
        self,
        statement: HirTry,
        current_func: HirFunction | None = None,
        visiting: ExceptionUnwindAnalysisState | set[int] | None = None,
    ) -> bool: ...
    def _finally_body_always_exits(self, body: list[HirStatement]) -> bool: ...
    @override
    def _zero_cost_payload_field_allowed_for_catch_binding(
        self,
        caught_name: str | None,
        as_name: str | None,
        body: list[HirStatement],
        thrown_names: set[str] | None,
    ) -> bool: ...
    @override
    def _except_binding_alias_pair(
        self,
        stmt: HirStatement,
    ) -> tuple[str | None, str | None]: ...
    @override
    def _stmt_redefines_name(
        self,
        stmt: HirStatement,
        name: str,
    ) -> bool: ...
    @override
    def _expr_is_exception_record_container_aggregate_literal(
        self,
        expr: HirExpression | None,
        record_names: set[str],
    ) -> bool: ...
    @override
    def _stmt_is_exception_record_view_reraise(
        self,
        stmt: HirStatement,
        record_names: set[str],
        container_names: set[str] | None = None,
    ) -> bool: ...
    def _is_user_exception_object_raise(self, statement: HirRaise) -> bool: ...
    def _function_support_stmt_can_fallthrough(
        self,
        statement: HirStatement,
    ) -> bool: ...
    def _update_zero_cost_support_context_from_match_case(
        self,
        case: HirMatchCase,
        context: ZeroCostSupportContext,
    ) -> None: ...
    def _update_zero_cost_support_context_from_for_targets(
        self,
        statement: HirFor,
        context: ZeroCostSupportContext,
    ) -> None: ...
    def _zero_cost_try_body_effect_summary(
        self,
        statement: HirTry,
        current_function: HirFunction | MirFunction | None,
        visiting: ExceptionUnwindAnalysisState | set[int] | None = None,
        **options: Unpack[BodyUnwindAnalysisOptions],
    ) -> ExceptionEffectSummary: ...
