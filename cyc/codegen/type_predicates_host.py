"""提供 LLVM 类型判定职责的运行时空宿主。"""

from __future__ import annotations

__all__: list[str] = ["LLVMTypePredicateHost"]


class LLVMTypePredicateHost:
    """作为类型判定 mixin 的静态能力锚点，不提供运行时实现。"""
