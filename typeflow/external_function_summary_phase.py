"""外部函数摘要的声明式物化阶段。"""

from __future__ import annotations

from typeflow.domain import AbstractValue
from typeflow.external_summary_materialization import (
    ExternalFunctionSummaryHost,
    materialize_external_function_summary,
)
from typeflow.functions import FunctionDef, FunctionSummary

__all__: list[str] = [
    "ExternalFunctionSummaryHost",
    "ExternalFunctionSummaryPhase",
]


class ExternalFunctionSummaryPhase:
    """把外部声明中的 ABI effect 复制到可消费摘要。"""

    def _solve_external_function_summary(
        self: ExternalFunctionSummaryHost,
        function: FunctionDef,
        summary: FunctionSummary,
    ) -> AbstractValue:
        """将外部函数声明交给独立的 summary materialization 职责。"""

        return materialize_external_function_summary(self, function, summary)
