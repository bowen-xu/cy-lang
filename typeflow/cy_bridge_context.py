"""Stable contracts shared by the Cy/TypeFlow bridge implementation fragments."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import cast, final

from cyc.typeflow_return_gate import (
    CY_TYPEFLOW_RETURN_GATE_ENV,
    CY_TYPEFLOW_RETURN_GATE_MODES,
    CyTypeFlowBridgeError,
)
from typeflow.reporting import (
    SemanticHIRBatchFailure,
    SemanticHIRBatchReport,
    SemanticHIREnforcementPlan,
)

# The bridge keeps the name under which diagnostics and serialization record its error, although
# the compiler defines the class so that a compile can read its gate mode without the engine.
CyTypeFlowBridgeError.__module__ = __name__

CY_TYPEFLOW_RETURN_GATE_APPLY_MAX_ITERATIONS = 8

try:
    from cyc import exceptions as _cy_exceptions
except ImportError:  # pragma: no cover - keeps the bridge importable outside Cy.
    _builtin_exceptions: frozenset[str] = frozenset()

    def _unavailable_exception_matches(name: str, base: str) -> bool:
        """Return false when the optional Cy exception registry is unavailable."""

        del name, base
        return False

    _exception_matches: Callable[[str, str], bool] = _unavailable_exception_matches
else:
    _builtin_exceptions = _cy_exceptions.BUILTIN_EXCEPTIONS
    _exception_matches = cast(
        Callable[[str, str], bool], _cy_exceptions.exception_matches
    )

BUILTIN_EXCEPTIONS: frozenset[str] = _builtin_exceptions
exception_matches: Callable[[str, str], bool] = _exception_matches


@dataclass(frozen=True)
class CyTypeFlowReturnGateResult:
    """Store the report and enforcement decisions for one Cy return gate run."""

    mode: str
    report: SemanticHIRBatchReport
    enforcement_plan: SemanticHIREnforcementPlan
    applied_write_count: int = 0

    @property
    def failure_count(self) -> int:
        """Return the number of analysis failures."""

        return self.report.failure_count

    @property
    def violation_count(self) -> int:
        """Return the number of enforcement violations."""

        return self.enforcement_plan.violation_count

    @property
    def has_blocking_issue(self) -> bool:
        """Return whether analysis or enforcement blocks the gate."""

        return self.failure_count > 0 or self.violation_count > 0

    @property
    def apply_blocking_count(self) -> int:
        """Return violations that cannot be fixed by an apply write."""

        return sum(
            1
            for decision in self.enforcement_plan.decisions
            if decision.is_violation and not decision.can_apply
        )

    @property
    def has_apply_blocking_issue(self) -> bool:
        """Return whether apply mode still has a blocking issue."""

        return self.failure_count > 0 or self.apply_blocking_count > 0

    def counts(self) -> dict[str, int]:
        """Return counts grouped by enforcement status."""

        counts = dict(self.enforcement_plan.counts())
        if self.failure_count:
            counts["analysis_failure"] = self.failure_count
        if self.applied_write_count:
            counts["applied_write"] = self.applied_write_count
        return counts

    def format_failure_message(self) -> str:
        """Format a concise diagnostic for a blocking gate result."""

        parts = [
            "TypeFlow return enforcement failed",
            f"failures={self.failure_count}",
            f"violations={self.violation_count}",
            f"applied_writes={self.applied_write_count}",
        ]
        details: list[str] = []
        for failure in self.report.failures[:3]:
            details.append(format_failure(failure))
        for decision in self.enforcement_plan.decisions:
            if not decision.is_violation:
                continue
            status = f"{decision.label}: {decision.enforcement_status}"
            details.append(
                f"{status} current={decision.current_type} typeflow={decision.typeflow_type}"
            )
            if len(details) >= 6:
                break
        if details:
            parts.append("; ".join(details))
        return ": ".join(parts)


@final
class CyTypeFlowEnforcementError(CyTypeFlowBridgeError):
    """Report a blocking return-type enforcement result."""

    def __init__(self, result: CyTypeFlowReturnGateResult) -> None:
        self.result = result
        super().__init__(result.format_failure_message())


@dataclass(frozen=True)
class CyTypeFlowReturnBootstrapDecision:
    """Describe one missing-return-type bootstrap decision."""

    label: str
    function: object
    typeflow_type: str
    status: str
    reason: str = ""
    target_node: object | None = None
    target_attribute: str = "return_type"

    @property
    def applied(self) -> bool:
        """Return whether this bootstrap decision wrote a type."""

        return self.status == "applied"


@dataclass(frozen=True)
class CyTypeFlowReturnBootstrapResult:
    """Aggregate bootstrap decisions applied to one semantic HIR module."""

    decisions: tuple[CyTypeFlowReturnBootstrapDecision, ...]

    @property
    def applied_count(self) -> int:
        """Return the number of applied bootstrap decisions."""

        return sum(1 for decision in self.decisions if decision.applied)

    @property
    def skipped_count(self) -> int:
        """Return the number of skipped bootstrap decisions."""

        return sum(1 for decision in self.decisions if decision.status == "skipped")

    @property
    def failed_count(self) -> int:
        """Return the number of failed bootstrap decisions."""

        return sum(1 for decision in self.decisions if decision.status == "failed")

    def counts(self) -> dict[str, int]:
        """Return counts grouped by bootstrap status."""

        result: dict[str, int] = {}
        for decision in self.decisions:
            result[decision.status] = result.get(decision.status, 0) + 1
        return result


def format_failure(failure: SemanticHIRBatchFailure) -> str:
    """Format one semantic HIR batch failure."""

    return f"{failure.label}: {failure.error_type}: {failure.message}"


__all__: list[str] = [
    "BUILTIN_EXCEPTIONS",
    "CY_TYPEFLOW_RETURN_GATE_APPLY_MAX_ITERATIONS",
    "CY_TYPEFLOW_RETURN_GATE_ENV",
    "CY_TYPEFLOW_RETURN_GATE_MODES",
    "CyTypeFlowBridgeError",
    "CyTypeFlowEnforcementError",
    "CyTypeFlowReturnBootstrapDecision",
    "CyTypeFlowReturnBootstrapResult",
    "CyTypeFlowReturnGateResult",
    "exception_matches",
    "format_failure",
]
