"""Explicit MIR lowering dispatch for exception syntax constructs."""

from __future__ import annotations

from dataclasses import dataclass
from typing import cast

from cyc.hir.nodes import HirRaise, HirTry
from cyc.mir.exception_finally_host import ExceptionFinallyHost
from cyc.mir.exception_lowering_host import ExceptionLoweringHost
from cyc.mir.exception_raise_dispatch import ExceptionRaiseDispatchMixin
from cyc.mir.exception_try_orchestration import ExceptionTryOrchestrationMixin

__all__: list[str] = ["ExceptionLoweringOrchestrator"]


@dataclass(slots=True)
class ExceptionLoweringOrchestrator:
    """Own try/raise entry points and isolate exception lowering host contracts."""

    host: ExceptionLoweringHost

    def lower_try(self, stmt: HirTry) -> None:
        """Lower try/except/finally while preserving zero-cost EH fast-path selection."""

        ExceptionTryOrchestrationMixin._lower_try(  # pyright: ignore[reportAttributeAccessIssue, reportUnknownMemberType, reportPrivateUsage]  # Narrow host contract compatible with exception mixins
            cast(ExceptionFinallyHost, cast(object, self.host)), stmt
        )

    def lower_raise(self, stmt: HirRaise) -> None:
        """Lower raise while preserving payload, unwind, and cleanup semantics."""

        ExceptionRaiseDispatchMixin._lower_raise(  # pyright: ignore[reportAttributeAccessIssue, reportUnknownMemberType, reportPrivateUsage]  # Narrow host contract compatible with exception mixins
            self.host, stmt
        )
