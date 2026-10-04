"""Target information shared by Cy code generation and backend adapters."""

from __future__ import annotations

from typing import Protocol, cast

from cyc.lljit_loader import load_lljit

__all__: list[str] = ["default_triple"]


class _LLJITTargetModule(Protocol):
    """声明 target discovery 所需的 LLJIT 模块能力。"""

    def default_triple(self) -> str:
        """返回宿主平台默认 LLVM target triple。"""

        ...


def default_triple() -> str:
    """Return the host default LLVM target triple.

    Use the native LLJIT backend so codegen does not import ``llvmlite.binding``
    directly. Target discovery is a backend service now; callers should fail
    early if the native backend cannot be loaded.
    """

    lljit = cast(_LLJITTargetModule, cast(object, load_lljit()))
    return lljit.default_triple()
