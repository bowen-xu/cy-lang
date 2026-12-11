"""Declarative materialization pass for external function summaries."""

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
    """Copy ABI effects from external declarations into consumable summaries."""

    def _solve_external_function_summary(
        self: ExternalFunctionSummaryHost,
        function: FunctionDef,
        summary: FunctionSummary,
    ) -> AbstractValue:
        """Delegate external function declarations to a dedicated summary materialization responsibility."""

        return materialize_external_function_summary(self, function, summary)
