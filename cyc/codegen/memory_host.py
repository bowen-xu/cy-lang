"""提供 memory fragments 共用且不遮蔽 composite MRO 的运行时基类。"""

from __future__ import annotations

__all__: list[str] = ["MemoryCodegenMixinBase"]


class MemoryCodegenMixinBase:
    """承载静态 host contract；运行时不声明任何 lowering 方法。"""
