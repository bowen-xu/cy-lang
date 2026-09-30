"""LLVM IR backend cache identity contract."""

from __future__ import annotations

from typing import Protocol, runtime_checkable

__all__: list[str] = ["IRBackendCacheKeyProvider"]


@runtime_checkable
class IRBackendCacheKeyProvider(Protocol):
    """声明 provider 用于编译缓存隔离的稳定身份能力。"""

    def cache_key(self) -> str:
        """返回影响编译缓存身份的稳定 provider 标识。"""

        ...
