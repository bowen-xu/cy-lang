"""Cy semantic-HIR bridge for TypeFlow compiler-entry auditing."""

from __future__ import annotations

from dataclasses import dataclass

from typeflow.reporting import (
    SemanticHIRBatchReport,
    SemanticHIREnforcementPlan,
    semantic_hir_typeflow_incremental_session,
)

try:
    from cyc.exceptions import BUILTIN_EXCEPTIONS, exception_matches
except ImportError:  # pragma: no cover - keeps the bridge importable outside Cy.
    BUILTIN_EXCEPTIONS = frozenset()

    def exception_matches(name: str, base: str) -> bool:
        """Return false when the optional Cy exception registry is unavailable."""

        return False


CY_TYPEFLOW_RETURN_GATE_MODES = ("off", "audit", "enforce", "apply")

CY_TYPEFLOW_RETURN_GATE_ENV = "CY_TYPEFLOW_RETURN_GATE"

CY_TYPEFLOW_RETURN_GATE_APPLY_MAX_ITERATIONS = 8


class CyTypeFlowBridgeError(Exception):
    """Base error for Cy-to-TypeFlow bridge failures."""


class CyTypeFlowEnforcementError(CyTypeFlowBridgeError):
    """Report a blocking return-type enforcement result."""

    def __init__(self, result: CyTypeFlowReturnGateResult) -> None:
        self.result = result
        super().__init__(result.format_failure_message())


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
        details = []
        for failure in self.report.failures[:3]:
            details.append(_format_failure(failure))
        for decision in self.enforcement_plan.decisions:
            if not decision.is_violation:
                continue
            details.append(
                f"{decision.label}: {decision.enforcement_status} "
                f"current={decision.current_type} typeflow={decision.typeflow_type}"
            )
            if len(details) >= 6:
                break
        if details:
            parts.append("; ".join(details))
        return ": ".join(parts)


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


from ._cy_bridge_part_01 import (
    _cy_typeflow_bootstrap_functions,
    _cy_typeflow_bootstrap_local_storage_type,
    _cy_typeflow_has_value_return,
    _cy_typeflow_local_var_decls,
    _cy_typeflow_local_var_decls_from_statements,
    _cy_typeflow_result_binding,
    _split_type_args,
    audit_cy_semantic_hir_returns,
    cy_typeflow_builtin_exception_classes,
    cy_typeflow_runtime_intrinsic_functions,
    normalize_cy_typeflow_return_gate_mode,
)
from ._cy_bridge_part_02 import (
    _apply_cy_typeflow_local_variant_bootstrap,
    _cy_hir_class_type_from_type_key,
    _cy_hir_type_from_type_key,
    _single_inner,
    apply_cy_typeflow_missing_return_type_bootstrap,
    cy_hir_type_from_typeflow_type,
)
from ._cy_bridge_part_03 import (
    _format_failure,
    apply_cy_typeflow_return_gate_writes,
    run_cy_typeflow_return_gate,
)

__all__: list[str] = [
    "CyTypeFlowBridgeError",
    "CyTypeFlowEnforcementError",
    "CyTypeFlowReturnBootstrapDecision",
    "CyTypeFlowReturnBootstrapResult",
    "CyTypeFlowReturnGateResult",
    "apply_cy_typeflow_missing_return_type_bootstrap",
    "apply_cy_typeflow_return_gate_writes",
    "audit_cy_semantic_hir_returns",
    "cy_hir_type_from_typeflow_type",
    "cy_typeflow_builtin_exception_classes",
    "cy_typeflow_runtime_intrinsic_functions",
    "normalize_cy_typeflow_return_gate_mode",
    "run_cy_typeflow_return_gate",
]

_PRIVATE_FRAGMENT_FUNCTIONS = (
    _cy_typeflow_bootstrap_functions,
    _cy_typeflow_bootstrap_local_storage_type,
    _cy_typeflow_has_value_return,
    _cy_typeflow_local_var_decls,
    _cy_typeflow_local_var_decls_from_statements,
    _cy_typeflow_result_binding,
    _split_type_args,
    _apply_cy_typeflow_local_variant_bootstrap,
    _cy_hir_class_type_from_type_key,
    _cy_hir_type_from_type_key,
    _single_inner,
)
_PATCH_POINTS = (semantic_hir_typeflow_incremental_session,)

# 保持公开函数的模块身份，兼容基于限定名的诊断与序列化。
for _function_name in [
    "normalize_cy_typeflow_return_gate_mode",
    "audit_cy_semantic_hir_returns",
    "apply_cy_typeflow_missing_return_type_bootstrap",
    "run_cy_typeflow_return_gate",
    "_cy_typeflow_bootstrap_functions",
    "_cy_typeflow_has_value_return",
    "_apply_cy_typeflow_local_variant_bootstrap",
    "_cy_typeflow_local_var_decls",
    "_cy_typeflow_local_var_decls_from_statements",
    "_cy_typeflow_result_binding",
    "_cy_typeflow_bootstrap_local_storage_type",
    "apply_cy_typeflow_return_gate_writes",
    "cy_hir_type_from_typeflow_type",
    "cy_typeflow_builtin_exception_classes",
    "cy_typeflow_runtime_intrinsic_functions",
    "_format_failure",
    "_cy_hir_type_from_type_key",
    "_single_inner",
    "_cy_hir_class_type_from_type_key",
    "_split_type_args",
]:
    globals()[_function_name].__module__ = __name__
