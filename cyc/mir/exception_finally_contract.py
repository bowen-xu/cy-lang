"""定义 try/finally 快路径分析的一次查询状态。"""

from __future__ import annotations

from dataclasses import dataclass, field

from cyc.hir.nodes import HirFunction
from cyc.mir.exception_contract import TryCallableContext
from cyc.mir.exception_flow_contract import ExceptionUnwindAnalysisState

__all__: list[str] = ["ExceptionFinallyAnalysisState"]


@dataclass(slots=True)
class ExceptionFinallyAnalysisState:
    """保存一次 try/finally 快路径分析的显式递归状态。"""

    current_function: HirFunction | None
    callable_context: TryCallableContext
    unwind_state: ExceptionUnwindAnalysisState = field(
        default_factory=ExceptionUnwindAnalysisState
    )
