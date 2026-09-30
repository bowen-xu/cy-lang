"""LLVM IR backend zero-cost exception handling contract."""

from __future__ import annotations

from typing import Protocol, runtime_checkable

__all__: list[str] = ["IRBackendEHProvider"]


@runtime_checkable
class IRBackendEHProvider(Protocol):
    """声明 zero-cost EH 专用 IR 构造能力。"""

    def catch_clause(self, value: object) -> object:
        """创建 landingpad catch clause。"""

        ...
