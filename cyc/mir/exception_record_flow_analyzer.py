"""求解 exception record identity、容器 view 与 use-kind 的递归 flow。"""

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
    """封装必须共享递归状态的 exception record flow 闭包。"""

    host: ExceptionAnalysisHost
    queries: ExceptionRecordBaseQueries
    container_flow: ExceptionRecordContainerFlowAnalyzer = field(init=False)

    def __post_init__(self) -> None:
        """安装 container flow collaborator 与主 record-use 闭包。"""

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
        """委派 exception record 容器 view 的调用 use-kind 分析。"""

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
        """委派容器 view 调用目标的递归 use-kind 分析。"""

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
        """委派容器 literal 的安全 view 判定。"""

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
        """委派容器表达式的 safe-view 递归判定。"""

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
        """委派单个容器表达式的 safe-view 判定。"""

        return self.container_flow.expr_is_safe_exception_record_container_view(
            expr,
            local_name,
            payload_field_allowed=payload_field_allowed,
            direct_container_payload_field_allowed=direct_container_payload_field_allowed,
        )

    def expr_is_safe_exception_record_container_view_call(
        self, expr: HirCall, local_name: str, *, payload_field_allowed: bool = False
    ) -> bool:
        """委派容器 view helper call 的安全判定。"""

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
        """委派容器 view helper 调用目标的安全判定。"""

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
        """委派容器 view 参数的安全判定。"""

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
        """委派容器参数的递归安全判定。"""

        return self.container_flow.exception_record_container_param_is_safe(
            func,
            param,
            payload_field_allowed=payload_field_allowed,
            visiting=visiting,
        )
