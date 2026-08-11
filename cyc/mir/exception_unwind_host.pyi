"""声明 exception unwind 分析职责消费的 lowerer 能力。"""

from collections.abc import Iterator, Sequence
from typing import Protocol

from cyc.hir.exception_effects import ExceptionEffectSummary
from cyc.hir.nodes import (
    HirCall,
    HirClass,
    HirExpression,
    HirFunction,
    HirRaise,
    HirStatement,
    HirSubscript,
    HirTry,
    HirType,
    HirVarDecl,
    HirVrefType,
)
from cyc.mir.exception_analysis_host import ExceptionAnalysisHost
from cyc.mir.exception_flow_contract import (
    ExceptionClause,
    ExceptionUnwindAnalysisState,
)
from cyc.mir.variant_contract import (
    ConstructorTableArguments,
    TypeObjectConstructorCase,
)

__all__: list[str] = ["ExceptionUnwindHost"]

class ExceptionUnwindHost(ExceptionAnalysisHost, Protocol):
    """为静态检查提供 exception unwind 分析所需的宿主能力。"""

    _class_fields: dict[str, dict[str, int]]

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
    ) -> bool: ...
    def _try_finally_supports_zero_cost_loop_exit_cleanup(
        self,
        statement: HirTry,
        current_func: HirFunction | None = None,
        visiting: ExceptionUnwindAnalysisState | set[int] | None = None,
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
    ) -> ExceptionEffectSummary: ...
    def _stmt_calls_explicit_exception_abi_function(
        self,
        statement: HirStatement,
        current_func: HirFunction,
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
    def _complete_call_args(
        self,
        function: HirFunction,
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
    def _exception_class_matches(
        self,
        raised_class: str,
        caught_name: str,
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
