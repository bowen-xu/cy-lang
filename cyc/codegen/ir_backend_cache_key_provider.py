"""LLVM IR backend cache identity contract."""

from __future__ import annotations

from typing import Protocol, runtime_checkable

__all__: list[str] = ["IRBackendCacheKeyProvider"]


@runtime_checkable
class IRBackendCacheKeyProvider(Protocol):
    """Declare stable provider identity capability for compilation cache isolation."""

    def cache_key(self) -> str:
        """Return a stable provider identifier affecting compilation cache identity."""

        ...
