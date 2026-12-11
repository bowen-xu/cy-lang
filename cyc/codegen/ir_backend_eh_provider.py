"""LLVM IR backend zero-cost exception handling contract."""

from __future__ import annotations

from typing import Protocol, runtime_checkable

__all__: list[str] = ["IRBackendEHProvider"]


@runtime_checkable
class IRBackendEHProvider(Protocol):
    """Declare zero-cost EH-specific IR construction capability."""

    def catch_clause(self, value: object) -> object:
        """Create a landingpad catch clause."""

        ...
