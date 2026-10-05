"""异常语法单元的显式 MIR lowering dispatch。"""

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
    """拥有 try/raise 入口，并隔离异常 lowering host contract。"""

    host: ExceptionLoweringHost

    def lower_try(self, stmt: HirTry) -> None:
        """降低 try/except/finally 并保留 zero-cost EH 快路径选择。"""

        ExceptionTryOrchestrationMixin._lower_try(  # pyright: ignore[reportAttributeAccessIssue, reportUnknownMemberType, reportPrivateUsage]  # 兼容异常 mixin 的窄 host contract
            cast(ExceptionFinallyHost, cast(object, self.host)), stmt
        )

    def lower_raise(self, stmt: HirRaise) -> None:
        """降低 raise 并保留 payload、unwind 与 cleanup 语义。"""

        ExceptionRaiseDispatchMixin._lower_raise(  # pyright: ignore[reportAttributeAccessIssue, reportUnknownMemberType, reportPrivateUsage]  # 兼容异常 mixin 的窄 host contract
            self.host, stmt
        )
