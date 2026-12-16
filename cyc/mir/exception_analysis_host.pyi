"""Declare lowerer capabilities consumed by the exception purity analysis role."""

from collections.abc import Iterator
from typing import Protocol, overload

from cyc.hir.exception_effects import ExceptionEffectReason, ExceptionEffectSummary
from cyc.hir.nodes import (
    HirCall,
    HirClass,
    HirExpression,
    HirFunction,
    HirIf,
    HirMatch,
    HirParam,
    HirRaise,
    HirReturn,
    HirStatement,
    HirTry,
    HirType,
)
from cyc.mir.constructor_cleanup_state import ConstructorCleanupContext
from cyc.mir.exception_contract import ExceptBindingUseKind
from cyc.mir.ir import MirBasicBlock, MirFunction, MirVar

__all__: list[str] = ["ExceptionAnalysisHost"]

class ExceptionAnalysisHost(Protocol):
    """Provide host capabilities required by exception purity analysis for static checking."""

    _classes: dict[str, HirClass]
    _class_fields: dict[str, dict[str, int]]
    @property
    def _control_flow_effect_summary_cache(self) -> dict[int, ExceptionEffectSummary]: ...
    @_control_flow_effect_summary_cache.setter
    def _control_flow_effect_summary_cache(
        self, value: dict[int, ExceptionEffectSummary]
    ) -> None: ...
    @property
    def _current_block(self) -> MirBasicBlock: ...
    @_current_block.setter
    def _current_block(self, value: MirBasicBlock) -> None: ...
    _current_func: MirFunction
    @property
    def _exception_effect_summary_cache(self) -> dict[int, ExceptionEffectSummary]: ...
    @_exception_effect_summary_cache.setter
    def _exception_effect_summary_cache(
        self, value: dict[int, ExceptionEffectSummary]
    ) -> None: ...

    def activate_mir_block(self, block: MirBasicBlock) -> None: ...
    @overload
    def _canonical_type(self, typ: None) -> None: ...
    @overload
    def _canonical_type(self, typ: HirType) -> HirType: ...
    def _canonical_type(self, typ: HirType | None) -> HirType | None: ...
    def _exception_class_matches(
        self,
        raised_class: str,
        caught_name: str | None,
    ) -> bool: ...
    def _is_except_binding_reraise(self, statement: HirRaise) -> bool: ...
    def _expr_is_exception_record_view_expr(
        self,
        expr: HirExpression | None,
        record_names: set[str],
        container_names: set[str] | None = None,
    ) -> bool: ...
    def _expr_references_names(
        self,
        expr: HirExpression | None,
        names: set[str],
    ) -> bool: ...
    def _expr_contains_record_payload_field(
        self,
        expr: HirExpression,
        names: set[str],
        *,
        container_names: set[str] | None = None,
    ) -> bool: ...
    def _expr_is_record_payload_attr(
        self,
        names: set[str],
        expr: HirExpression,
        *,
        container_names: set[str] | None = None,
    ) -> bool: ...
    def _expr_is_none_literal(self, expr: HirExpression) -> bool: ...
    def _expr_is_except_binding_type_id_view(
        self,
        names: set[str],
        expr: HirExpression,
    ) -> bool: ...
    def _expr_is_payload_ref_container_literal(
        self,
        expr: HirExpression | None,
        payload_ref_names: set[str],
    ) -> bool: ...
    def _type_contains_ref_to_user_exception_class(
        self,
        typ: HirType | None,
        class_name: str,
        visiting: set[int] | None = None,
    ) -> bool: ...
    def _walk_statements(
        self,
        statements: list[HirStatement],
    ) -> Iterator[HirStatement]: ...
    def _except_binding_record_view_alias_info(
        self,
        name: str,
        body: list[HirStatement],
        *,
        payload_field_allowed: bool = False,
        direct_alias_payload_field_allowed: bool = False,
    ) -> tuple[set[str], set[str]]: ...
    def _stmt_mutates_user_exception_payload_ref(
        self,
        stmt: HirStatement,
        caught_name: str | None,
        as_name: str | None,
        aliases: set[str] | None = None,
        body: list[HirStatement] | None = None,
        visiting: set[tuple[int, str, str]] | None = None,
    ) -> bool: ...
    def _stmt_stores_user_exception_payload_ref_to_persistent_storage(
        self,
        stmt: HirStatement,
        caught_name: str | None,
        as_name: str | None,
        aliases: set[str] | None = None,
        body: list[HirStatement] | None = None,
    ) -> bool: ...
    def _stmt_passes_user_exception_payload_ref_to_call(
        self,
        stmt: HirStatement,
        caught_name: str | None,
        as_name: str | None,
        aliases: set[str] | None = None,
        body: list[HirStatement] | None = None,
        visiting: set[tuple[int, str, str]] | None = None,
    ) -> bool: ...
    def _return_escapes_user_exception_payload_ref(
        self,
        stmt: HirReturn,
        caught_name: str | None,
        as_name: str | None,
        aliases: set[str] | None = None,
        body: list[HirStatement] | None = None,
    ) -> bool: ...
    def _thrown_names_may_include_user_payload(
        self,
        caught_name: str | None,
        thrown_names: set[str] | None,
    ) -> bool: ...
    def _function_has_unsupported_user_exception_payload_ref_escape(
        self,
        func: HirFunction,
    ) -> bool: ...
    def _catch_body_has_unsupported_payload_ref_escape(
        self,
        caught_name: str,
        binding_name: str,
        body: list[HirStatement],
        aliases: set[str],
    ) -> bool: ...
    def _zero_cost_catch_payload_class_name(
        self,
        caught_name: str | None,
    ) -> str | None: ...
    def _zero_cost_catch_binding_needs_dynamic_payload(
        self,
        caught_name: str | None,
        as_name: str | None,
        body: list[HirStatement],
        thrown_names: set[str] | None = None,
    ) -> bool: ...
    def _zero_cost_catch_cleanup_class_name(
        self,
        caught_name: str | None,
        thrown_names: set[str] | None,
    ) -> str | None: ...
    def _function_exception_effect_summary(
        self,
        function: HirFunction,
        visiting: set[int] | None = None,
    ) -> ExceptionEffectSummary: ...
    def _body_exception_effect_summary(
        self,
        body: list[HirStatement],
        current_function: HirFunction,
        visiting: set[int],
    ) -> ExceptionEffectSummary: ...
    def _try_exception_effect_summary(
        self,
        statement: HirTry,
        current_function: HirFunction,
        visiting: set[int],
    ) -> ExceptionEffectSummary: ...
    def _summary_from_thrown_names(
        self,
        thrown_names: set[str] | None,
    ) -> ExceptionEffectSummary: ...
    def _body_conservative_unwind_effect_summary(
        self,
        body: list[HirStatement],
        current_function: HirFunction,
        visiting: set[int],
    ) -> ExceptionEffectSummary: ...
    def _conservative_unwind_boundary_summary(self) -> ExceptionEffectSummary: ...
    def _metadata_expr_exception_effect_summary(
        self,
        expression: HirExpression,
        visiting: set[int],
    ) -> ExceptionEffectSummary: ...
    def _metadata_stmt_exception_effect_summary(
        self,
        statement: HirStatement,
        visiting: set[int],
    ) -> ExceptionEffectSummary: ...
    def _legacy_thrown_names_from_summary(
        self,
        summary: ExceptionEffectSummary,
    ) -> set[str] | None: ...
    def _control_flow_exception_effect_summary(
        self,
        body: list[HirStatement],
    ) -> ExceptionEffectSummary: ...
    def _with_control_flow_effects(
        self,
        summary: ExceptionEffectSummary,
        control_flow: ExceptionEffectSummary,
    ) -> ExceptionEffectSummary: ...
    def _statement_cleanup_effect_summary(
        self,
        statement: HirStatement,
        current_function: HirFunction | None,
        visiting: set[int],
    ) -> ExceptionEffectSummary: ...
    def _function_payload_borrow_effect_summary(
        self,
        function: HirFunction,
    ) -> ExceptionEffectSummary: ...
    def _return_payload_borrow_effect_summary(
        self,
        statement: HirReturn,
        caught_name: str,
        binding_name: str,
        aliases: set[str],
        body: list[HirStatement],
    ) -> ExceptionEffectSummary: ...
    def _payload_borrow_effect_summary(
        self,
        *,
        escapes: bool,
    ) -> ExceptionEffectSummary: ...
    def _with_effect_reason(
        self,
        summary: ExceptionEffectSummary,
        reason: ExceptionEffectReason,
    ) -> ExceptionEffectSummary: ...
    def _function_unwind_exception_names_in_zero_cost_context(
        self,
        function: HirFunction,
        visiting: set[int],
    ) -> set[str] | None: ...
    def _body_unwind_exception_names_in_zero_cost_context(
        self,
        body: list[HirStatement],
        current_function: HirFunction,
        visiting: set[int],
    ) -> set[str] | None: ...
    def _try_unwind_exception_names_in_zero_cost_context(
        self,
        statement: HirTry,
        current_function: HirFunction,
        visiting: set[int],
    ) -> set[str] | None: ...
    def _function_is_unsupported_exception_abi_boundary(
        self,
        function: object,
    ) -> bool: ...
    def _stmt_expressions(self, statement: HirStatement) -> list[HirExpression]: ...
    def _walk_expressions(
        self,
        expression: HirExpression,
    ) -> Iterator[HirExpression]: ...
    def _call_is_known_no_unwind_builtin_name(self, call: HirCall) -> bool: ...
    def _call_is_known_no_unwind_runtime_method(self, call: HirCall) -> bool: ...
    def _call_is_known_no_unwind_ref_deref(self, call: HirCall) -> bool: ...
    def _call_target_functions(self, call: HirCall) -> list[HirFunction]: ...
    def _complete_call_args(
        self,
        func: HirFunction,
        args: list[HirExpression],
        kwargs: dict[str, HirExpression] | None = None,
        *,
        skip_self: bool = False,
    ) -> list[HirExpression]: ...
    def _metadata_expr_target_functions(
        self,
        expression: HirExpression,
    ) -> list[HirFunction]: ...
    def _metadata_stmt_target_functions(
        self,
        statement: HirStatement,
    ) -> list[HirFunction]: ...
    def _stmt_has_unwind_call_with_cleanup_temporary(
        self,
        statement: HirStatement,
        current_function: HirFunction | None,
        visiting: set[int],
    ) -> bool: ...
    def _constructor_cleanup_context(self) -> ConstructorCleanupContext | None: ...
    def _constructor_cleanup_has_initialized_fields(self) -> bool: ...
    def _emit_constructor_initialized_fields_cleanup(self) -> None: ...
    def _zero_cost_ctor_initialized_fields_before_unwind(
        self,
        constructor: HirFunction | None,
    ) -> list[str]: ...
    def _zero_cost_ctor_initialized_fields_after_body(
        self,
        body: list[HirStatement],
        constructor: HirFunction | None,
        visiting: set[int],
        initial_fields: list[str],
    ) -> tuple[list[str], bool]: ...
    def _zero_cost_ctor_initialized_fields_after_if(
        self,
        statement: HirIf,
        constructor: HirFunction | None,
        visiting: set[int],
        initial_fields: list[str],
    ) -> list[str] | None: ...
    def _zero_cost_ctor_initialized_fields_after_match(
        self,
        statement: HirMatch,
        constructor: HirFunction | None,
        visiting: set[int],
        initial_fields: list[str],
    ) -> list[str] | None: ...
    def _zero_cost_match_has_exhaustive_bool_literal_cases(
        self,
        statement: HirMatch,
    ) -> bool: ...
    def _merge_zero_cost_ctor_definite_branch_fields(
        self,
        initial_fields: list[str],
        completed_branches: list[list[str]],
    ) -> list[str]: ...
    def _stmt_can_throw_in_zero_cost_ctor(
        self,
        statement: HirStatement,
        constructor: HirFunction | None,
        visiting: set[int],
    ) -> bool: ...
    def _expr_may_unwind_before_assignment_completes(
        self,
        expression: HirExpression,
        visiting: set[int],
    ) -> bool: ...
    def _emit_class_fields_cleanup_for_addr(
        self,
        obj_ref: MirVar,
        class_name: str,
        initialized_fields: list[str] | None = None,
    ) -> None: ...
    def _stmt_contains_call_expr(self, statement: HirStatement) -> bool: ...
    def _stmt_calls_only_zero_cost_no_unwind_functions(
        self,
        statement: HirStatement,
        visiting: set[int] | None = None,
    ) -> bool: ...
    def _try_finally_supports_zero_cost_normal_only(
        self,
        statement: HirTry,
        current_func: HirFunction | None = None,
        visiting: set[int] | None = None,
    ) -> bool: ...
    def _stmt_is_exception_record_view_reraise(
        self,
        stmt: HirStatement,
        record_names: set[str],
        container_names: set[str] | None = None,
    ) -> bool: ...
    def _zero_cost_payload_field_allowed_for_catch_binding(
        self,
        caught_name: str | None,
        as_name: str | None,
        body: list[HirStatement],
        thrown_names: set[str] | None,
    ) -> bool: ...
    def _except_binding_alias_pair(
        self, stmt: HirStatement
    ) -> tuple[str | None, str | None]: ...
    def _function_is_exception_record_identity_return(
        self,
        func: HirFunction,
        parameter_name: str,
        visiting: set[tuple[int, str]] | None = None,
    ) -> bool: ...
    def _stmt_redefines_name(self, stmt: HirStatement, name: str) -> bool: ...
    def _expr_exception_record_view_call_use_kind(
        self,
        record_view_names: set[str],
        expr: HirExpression | None,
        visiting: set[tuple[int, str]] | None = None,
    ) -> ExceptBindingUseKind: ...
    def _exception_record_param_use_kind(
        self,
        func: HirFunction,
        param: HirParam,
        visiting: set[tuple[int, str]] | None = None,
    ) -> ExceptBindingUseKind: ...
    def _expr_is_exception_record_container_aggregate_literal(
        self, expr: HirExpression | None, record_names: set[str]
    ) -> bool: ...
    def _is_exception_record_type(self, value_type: HirType | None) -> bool: ...
