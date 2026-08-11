"""提供 LLVM type fragments 共用且不遮蔽 composite MRO 的运行时宿主。"""

from __future__ import annotations

__all__: list[str] = ["LLVMTypeCodegenHost"]


class LLVMTypeCodegenHost:
    """承载静态 host contract；运行时不声明任何 LLVM type 方法。"""
