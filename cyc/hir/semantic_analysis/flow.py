"""Compose HIR control-flow state, reachability, loop, and exception-branch inference."""

from __future__ import annotations

from abc import ABC

from cyc.hir.semantic_analysis.flow_for_and_try import ForTryFlowInferenceMixin
from cyc.hir.semantic_analysis.flow_loop_break_states import (
    LoopBreakStateInferenceMixin,
)
from cyc.hir.semantic_analysis.flow_reachability import FlowReachabilityInferenceMixin
from cyc.hir.semantic_analysis.flow_state_and_if import FlowStateAndIfInferenceMixin

__all__: list[str] = ["FlowInferenceMixin"]


class FlowInferenceMixin(
    FlowStateAndIfInferenceMixin,
    LoopBreakStateInferenceMixin,
    FlowReachabilityInferenceMixin,
    ForTryFlowInferenceMixin,
    ABC,
):
    """Compose flow state, branching, loop, reachability, and try inference responsibilities."""
