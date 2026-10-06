"""编排 Cy semantic HIR 的 TypeFlow 返回值 gate 与写回。"""

from __future__ import annotations

from collections.abc import Iterable
from typing import Protocol, cast

__all__: list[str] = [
    "apply_cy_typeflow_return_gate_writes",
    "format_failure",
    "run_cy_typeflow_return_gate",
]

from typeflow.cy_bridge_context import (
    CY_TYPEFLOW_RETURN_GATE_APPLY_MAX_ITERATIONS,
    CyTypeFlowEnforcementError,
    CyTypeFlowReturnGateResult,
)
from typeflow.reporting import SemanticHIRBatchFailure, SemanticHIREnforcementPlan

from .cy_bridge_return_analysis import (
    audit_cy_semantic_hir_returns,
    normalize_cy_typeflow_return_gate_mode,
)
from .cy_bridge_type_mapping import (
    cy_hir_type_from_typeflow_type,
)


class _HIRTypeWriteTarget(Protocol):
    """声明 return gate 允许写入的 HIR annotation 字段。"""

    resolved_type: object
    return_type: object
    type_annotation: object


def run_cy_typeflow_return_gate(
    module: object,
    *,
    mode: str | None = "off",
    function_names: Iterable[str] | None = None,
    include_imported: bool = True,
    continue_on_error: bool = True,
) -> CyTypeFlowReturnGateResult | None:
    """提供 TypeFlow 的 run_cy_typeflow_return_gate 操作。"""
    normalized = normalize_cy_typeflow_return_gate_mode(mode)
    if normalized == "off":
        return None
    result = audit_cy_semantic_hir_returns(
        module,
        function_names=function_names,
        include_imported=include_imported,
        continue_on_error=continue_on_error,
    )
    result = CyTypeFlowReturnGateResult(
        normalized, result.report, result.enforcement_plan
    )
    if normalized == "enforce" and result.has_blocking_issue:
        raise CyTypeFlowEnforcementError(result)
    if normalized == "apply":
        applied_total = 0
        for _ in range(CY_TYPEFLOW_RETURN_GATE_APPLY_MAX_ITERATIONS):
            if result.has_apply_blocking_issue:
                raise CyTypeFlowEnforcementError(
                    CyTypeFlowReturnGateResult(
                        normalized,
                        result.report,
                        result.enforcement_plan,
                        applied_write_count=applied_total,
                    )
                )
            applied = apply_cy_typeflow_return_gate_writes(result)
            applied_total += applied
            if applied == 0:
                result = CyTypeFlowReturnGateResult(
                    normalized,
                    result.report,
                    result.enforcement_plan,
                    applied_write_count=applied_total,
                )
                break
            refreshed = audit_cy_semantic_hir_returns(
                module,
                function_names=function_names,
                include_imported=include_imported,
                continue_on_error=continue_on_error,
            )
            result = CyTypeFlowReturnGateResult(
                normalized,
                refreshed.report,
                refreshed.enforcement_plan,
                applied_write_count=applied_total,
            )
        else:
            raise CyTypeFlowEnforcementError(result)
    return result


def apply_cy_typeflow_return_gate_writes(
    plan_or_result: SemanticHIREnforcementPlan | CyTypeFlowReturnGateResult,
) -> int:
    """提供 TypeFlow 的 apply_cy_typeflow_return_gate_writes 操作。"""
    plan = (
        plan_or_result.enforcement_plan
        if isinstance(plan_or_result, CyTypeFlowReturnGateResult)
        else plan_or_result
    )
    pending = tuple(decision for decision in plan.decisions if decision.can_apply)
    converted = tuple(
        (decision, cy_hir_type_from_typeflow_type(decision.typeflow_type))
        for decision in pending
    )
    for decision, hir_type in converted:
        target = cast(_HIRTypeWriteTarget, decision.target_node)
        if decision.target_attribute == "return_type":
            target.return_type = hir_type
        elif decision.target_attribute == "type_annotation":
            target.type_annotation = hir_type
        elif decision.target_attribute == "resolved_type":
            target.resolved_type = hir_type
        else:
            raise ValueError(
                f"unsupported TypeFlow HIR write target: {decision.target_attribute}"
            )
    return len(converted)


def format_failure(failure: SemanticHIRBatchFailure) -> str:
    """提供 Cy TypeFlow bridge 的 format_failure 操作。"""
    return f"{failure.label}: {failure.error_type}: {failure.message}"
