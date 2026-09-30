"""提供 globals codegen fragments 的运行时空宿主。"""

from __future__ import annotations

__all__: list[str] = ["GlobalCodegenHost"]


class GlobalCodegenHost:
    """承载静态 global declaration capability；运行时由 LLVMCodeGen 组合。"""
