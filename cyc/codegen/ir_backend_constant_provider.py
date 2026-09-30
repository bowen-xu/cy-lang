"""LLVM IR backend constant construction contract."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Protocol, runtime_checkable

__all__: list[str] = ["IRBackendConstantProvider"]


@runtime_checkable
class IRBackendConstantProvider(Protocol):
    """声明 constant 与 constant-expression 构造能力。"""

    def bitcast_value(self, value: object, target_type: object) -> object:
        """创建 constant bitcast。"""

        ...

    def gep_value(self, value: object, indices: Sequence[object]) -> object:
        """创建 constant GEP。"""

        ...

    def constant(self, typ: object, value: object) -> object:
        """创建 backend constant。"""

        ...
