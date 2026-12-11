"""Shared result models for HIR/TypeFlow reporting."""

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
    """Hold the diff report between a semantic HIR function and its TypeFlow result."""

    label: str
    current_node: object
    typeflow_result: TypeFlowResult
    entry: DifferentialEntry


@dataclass(frozen=True)
class SemanticHIRAnnotationSuggestion:
    """Describe an optional semantic HIR return type annotation suggestion."""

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
        """Return whether the suggestion permits writing back the TypeFlow-inferred type."""

        return self.action == "write_typeflow_type"


@dataclass(frozen=True)
class SemanticHIREnforcementDecision:
    """Record a gate decision for a return type suggestion."""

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
        """Return whether the current decision still violates the return type gate."""

        return self.enforcement_status != "accepted"

    @property
    def can_apply(self) -> bool:
        """Return whether the current decision can be fixed via controlled writeback."""

        return self.enforcement_status == "pending_write"


@dataclass(frozen=True)
class SemanticHIREnforcementPlan:
    """Summarize gate decisions for a batch of return type suggestions."""

    decisions: tuple[SemanticHIREnforcementDecision, ...]

    @property
    def violation_count(self) -> int:
        """Return the number of unaccepted decisions."""

        return sum(1 for decision in self.decisions if decision.is_violation)

    @property
    def pending_write_count(self) -> int:
        """Return the number of decisions awaiting controlled writeback."""

        return sum(
            1
            for decision in self.decisions
            if decision.enforcement_status == "pending_write"
        )

    @property
    def accepted_count(self) -> int:
        """Return the number of accepted decisions."""

        return sum(
            1
            for decision in self.decisions
            if decision.enforcement_status == "accepted"
        )

    def counts(self) -> dict[str, int]:
        """Count decisions by gate status."""

        result: dict[str, int] = {}
        for decision in self.decisions:
            result[decision.enforcement_status] = (
                result.get(decision.enforcement_status, 0) + 1
            )
        return result


@dataclass(frozen=True)
class SemanticHIRBatchFailure:
    """Record a TypeFlow batch analysis failure."""

    label: str
    error_type: str
    message: str


@dataclass(frozen=True)
class SemanticHIRBatchReport:
    """Summarize diff results and failures for a batch of semantic HIR functions."""

    reports: tuple[SemanticHIRFunctionReport, ...]
    failures: tuple[SemanticHIRBatchFailure, ...] = ()

    @property
    def differential_report(self) -> DifferentialReport:
        """Return the diff reports composed from the batch results."""

        return DifferentialReport(tuple(report.entry for report in self.reports))

    def counts(self) -> dict[DifferentialCategory, int]:
        """Count report results by diff category."""

        return self.differential_report.counts()

    def by_category(
        self, category: DifferentialCategory
    ) -> tuple[SemanticHIRFunctionReport, ...]:
        """Return function reports for the specified diff category."""

        return tuple(
            report
            for report in self.reports
            if report.entry.result.category == category
        )

    @property
    def ok_count(self) -> int:
        """Return the number of functions with successfully generated reports."""

        return len(self.reports)

    @property
    def failure_count(self) -> int:
        """Return the number of batch analysis failures."""

        return len(self.failures)
