"""HIR/TypeFlow reporting 的共享结果模型。"""

from __future__ import annotations

__all__: list[str] = [
    "SemanticHIRAnnotationSuggestion",
    "SemanticHIRBatchFailure",
    "SemanticHIRBatchReport",
    "SemanticHIREnforcementDecision",
    "SemanticHIREnforcementPlan",
    "SemanticHIRFunctionReport",
]

from dataclasses import dataclass

from typeflow.differential import (
    DifferentialCategory,
    DifferentialEntry,
    DifferentialReport,
)
from typeflow.engine_model import TypeFlowResult


@dataclass(frozen=True)
class SemanticHIRFunctionReport:
    """保存一个语义 HIR 函数与 TypeFlow 结果的差异报告。"""

    label: str
    current_node: object
    typeflow_result: TypeFlowResult
    entry: DifferentialEntry


@dataclass(frozen=True)
class SemanticHIRAnnotationSuggestion:
    """描述一个可选的语义 HIR 返回类型注解建议。"""

    label: str
    target_node: object
    target_attribute: str
    current_type: str
    typeflow_type: str
    category: DifferentialCategory
    action: str
    reason: str

    @property
    def should_apply(self) -> bool:
        """判断建议是否允许写回 TypeFlow 推导类型。"""

        return self.action == "write_typeflow_type"


@dataclass(frozen=True)
class SemanticHIREnforcementDecision:
    """记录一条返回类型建议的门禁决策。"""

    label: str
    target_node: object
    target_attribute: str
    current_type: str
    typeflow_type: str
    category: DifferentialCategory
    suggestion_action: str
    enforcement_status: str
    reason: str

    @property
    def is_violation(self) -> bool:
        """判断当前决策是否仍违反返回类型门禁。"""

        return self.enforcement_status != "accepted"

    @property
    def can_apply(self) -> bool:
        """判断当前决策是否可通过受控写回修复。"""

        return self.enforcement_status == "pending_write"


@dataclass(frozen=True)
class SemanticHIREnforcementPlan:
    """汇总一批返回类型建议的门禁决策。"""

    decisions: tuple[SemanticHIREnforcementDecision, ...]

    @property
    def violation_count(self) -> int:
        """返回未接受决策的数量。"""

        return sum(1 for decision in self.decisions if decision.is_violation)

    @property
    def pending_write_count(self) -> int:
        """返回等待受控写回的决策数量。"""

        return sum(
            1
            for decision in self.decisions
            if decision.enforcement_status == "pending_write"
        )

    @property
    def accepted_count(self) -> int:
        """返回已接受决策的数量。"""

        return sum(
            1
            for decision in self.decisions
            if decision.enforcement_status == "accepted"
        )

    def counts(self) -> dict[str, int]:
        """按门禁状态统计决策数量。"""

        result: dict[str, int] = {}
        for decision in self.decisions:
            result[decision.enforcement_status] = (
                result.get(decision.enforcement_status, 0) + 1
            )
        return result


@dataclass(frozen=True)
class SemanticHIRBatchFailure:
    """记录一条 TypeFlow 批量分析失败。"""

    label: str
    error_type: str
    message: str


@dataclass(frozen=True)
class SemanticHIRBatchReport:
    """汇总一批语义 HIR 函数的差异结果和失败项。"""

    reports: tuple[SemanticHIRFunctionReport, ...]
    failures: tuple[SemanticHIRBatchFailure, ...] = ()

    @property
    def differential_report(self) -> DifferentialReport:
        """返回由批量结果组成的差异报告。"""

        return DifferentialReport(tuple(report.entry for report in self.reports))

    def counts(self) -> dict[DifferentialCategory, int]:
        """按差异类别统计报告结果。"""

        return self.differential_report.counts()

    def by_category(
        self, category: DifferentialCategory
    ) -> tuple[SemanticHIRFunctionReport, ...]:
        """返回指定差异类别的函数报告。"""

        return tuple(
            report
            for report in self.reports
            if report.entry.result.category == category
        )

    @property
    def ok_count(self) -> int:
        """返回成功生成报告的函数数量。"""

        return len(self.reports)

    @property
    def failure_count(self) -> int:
        """返回批量分析失败数量。"""

        return len(self.failures)
