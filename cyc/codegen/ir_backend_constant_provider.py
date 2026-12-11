"""LLVM IR backend constant construction contract."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Protocol, runtime_checkable

__all__: list[str] = ["IRBackendConstantProvider"]


@runtime_checkable
class IRBackendConstantProvider(Protocol):
    """Declare constant and constant-expression construction capability."""

    def bitcast_value(self, value: object, target_type: object) -> object:
        """Create a constant bitcast."""

        ...

    def gep_value(self, value: object, indices: Sequence[object]) -> object:
        """Create a constant GEP."""

        ...

    def constant(self, typ: object, value: object) -> object:
        """Create a backend constant."""

        ...
