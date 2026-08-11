"""组合 HIR 控制流状态、可达性、循环与异常分支推断。"""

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
    """组合 flow 状态、分支、循环、可达性与 try 推断职责。"""
