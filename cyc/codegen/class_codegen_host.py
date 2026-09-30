"""提供 class layout codegen fragments 的运行时空宿主。"""

from __future__ import annotations

__all__: list[str] = ["ClassCodegenHost"]


class ClassCodegenHost:
    """承载 class layout 的静态 capability；运行时由 LLVMCodeGen 组合。"""
