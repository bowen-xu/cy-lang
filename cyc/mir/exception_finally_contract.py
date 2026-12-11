"""Define single-query state for try/finally fast-path analysis."""

from __future__ import annotations

from dataclasses import dataclass, field

from cyc.hir.nodes import HirFunction
from cyc.mir.exception_contract import TryCallableContext
from cyc.mir.exception_flow_contract import ExceptionUnwindAnalysisState

__all__: list[str] = ["ExceptionFinallyAnalysisState"]


@dataclass(slots=True)
class ExceptionFinallyAnalysisState:
    """Hold explicit recursion state for a single try/finally fast-path analysis."""

    current_function: HirFunction | None
    callable_context: TryCallableContext
    unwind_state: ExceptionUnwindAnalysisState = field(
        default_factory=ExceptionUnwindAnalysisState
    )
