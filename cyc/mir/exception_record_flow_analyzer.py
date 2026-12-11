"""Solve recursive flow for exception record identity, container views, and use-kind."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import override

from cyc.hir.nodes import HirCall, HirExpression, HirFunction, HirParam, HirStatement
from cyc.mir.exception_analysis_host import ExceptionAnalysisHost
from cyc.mir.exception_catch_binding_contract import (
    RecordIdentityVisitKey,
)
from cyc.mir.exception_contract import ExceptBindingUseKind
from cyc.mir.exception_record_base_queries import ExceptionRecordBaseQueries
from cyc.mir.exception_record_container_flow import (
    ExceptionRecordContainerFlowAnalyzer,
)
from cyc.mir.exception_record_identity_calls import ExceptionRecordIdentityCallsMixin
from cyc.mir.exception_record_identity_flow import ExceptionRecordIdentityFlowMixin
from cyc.mir.exception_record_use_kind import ExceptionRecordUseKindMixin

__all__: list[str] = ["ExceptionRecordFlowAnalyzer"]


@dataclass(slots=True)
class ExceptionRecordFlowAnalyzer(
    ExceptionRecordUseKindMixin,
    ExceptionRecordIdentityFlowMixin,
    ExceptionRecordIdentityCallsMixin,
):
    """Encapsulate exception record flow closures that must share recursive state."""

    host: ExceptionAnalysisHost
    queries: ExceptionRecordBaseQueries
    container_flow: ExceptionRecordContainerFlowAnalyzer = field(init=False)

    def __post_init__(self) -> None:
        """Install the container flow collaborator and main record-use closures."""

        self.container_flow = ExceptionRecordContainerFlowAnalyzer(
            self.host,
            self.queries,
            record_param_use_kind=self.exception_record_param_use_kind,
            record_expr_use_kind=self.expr_exception_record_param_use_kind,
            stmt_redefines_name=self.stmt_redefines_name,
        )

    def expr_exception_record_container_view_call_use_kind(
        self,
        container_names: set[str],
        expr: HirExpression | None,
        visiting: set[RecordIdentityVisitKey] | None = None,
    ) -> ExceptBindingUseKind:
        """Delegate call use-kind analysis for exception record container views."""

        return self.container_flow.expr_exception_record_container_view_call_use_kind(
            container_names, expr, visiting=visiting
        )

    def expr_exception_record_container_view_call_target_use_kind(
        self,
        container_names: set[str],
        expr: HirCall,
        resolved: HirFunction,
        visiting: set[tuple[int, str]],
    ) -> ExceptBindingUseKind:
        """Delegate recursive use-kind analysis for container view call targets."""

        return self.container_flow.expr_exception_record_container_view_call_target_use_kind(
            container_names, expr, resolved, visiting
        )

    @override
    def stmt_is_safe_exception_record_container_view_literal(
        self,
        stmt: HirStatement,
        record_names: set[str],
        remaining_statements: list[HirStatement],
        *,
        payload_field_allowed: bool = False,
        direct_container_payload_field_allowed: bool = False,
    ) -> bool:
        """Delegate safe-view determination for container literals."""

        return self.container_flow.stmt_is_safe_exception_record_container_view_literal(
            stmt,
            record_names,
            remaining_statements,
            payload_field_allowed=payload_field_allowed,
            direct_container_payload_field_allowed=direct_container_payload_field_allowed,
        )

    def expr_references_exception_record_container_only_as_safe_view(
        self,
        expr: HirExpression | None,
        local_name: str,
        *,
        payload_field_allowed: bool = False,
        direct_container_payload_field_allowed: bool = False,
    ) -> bool:
        """Delegate recursive safe-view determination for container expressions."""

        return self.container_flow.expr_references_exception_record_container_only_as_safe_view(
            expr,
            local_name,
            payload_field_allowed=payload_field_allowed,
            direct_container_payload_field_allowed=direct_container_payload_field_allowed,
        )

    def expr_is_safe_exception_record_container_view(
        self,
        expr: HirExpression | None,
        local_name: str,
        *,
        payload_field_allowed: bool = False,
        direct_container_payload_field_allowed: bool = False,
    ) -> bool:
        """Delegate safe-view determination for a single container expression."""

        return self.container_flow.expr_is_safe_exception_record_container_view(
            expr,
            local_name,
            payload_field_allowed=payload_field_allowed,
            direct_container_payload_field_allowed=direct_container_payload_field_allowed,
        )

    def expr_is_safe_exception_record_container_view_call(
        self, expr: HirCall, local_name: str, *, payload_field_allowed: bool = False
    ) -> bool:
        """Delegate safety determination for container view helper calls."""

        return self.container_flow.expr_is_safe_exception_record_container_view_call(
            expr, local_name, payload_field_allowed=payload_field_allowed
        )

    def exception_record_container_view_call_target_is_safe(
        self,
        expr: HirCall,
        resolved: HirFunction,
        local_name: str,
        *,
        payload_field_allowed: bool = False,
    ) -> bool:
        """Delegate safety determination for container view helper call targets."""

        return self.container_flow.exception_record_container_view_call_target_is_safe(
            expr,
            resolved,
            local_name,
            payload_field_allowed=payload_field_allowed,
        )

    def exception_record_container_view_param_is_safe(
        self,
        func: HirFunction,
        param: HirParam,
        *,
        payload_field_allowed: bool = False,
    ) -> bool:
        """Delegate safety determination for container view arguments."""

        return self.container_flow.exception_record_container_view_param_is_safe(
            func, param, payload_field_allowed=payload_field_allowed
        )

    def exception_record_container_param_is_safe(
        self,
        func: HirFunction,
        param: HirParam,
        *,
        payload_field_allowed: bool = False,
        visiting: set[tuple[int, str, str]] | None = None,
    ) -> bool:
        """Delegate recursive safety determination for container arguments."""

        return self.container_flow.exception_record_container_param_is_safe(
            func,
            param,
            payload_field_allowed=payload_field_allowed,
            visiting=visiting,
        )
