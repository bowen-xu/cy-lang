"""Variant lowering fragments 的运行时空宿主标记。"""

from __future__ import annotations

__all__: list[str] = ["VariantLoweringHost"]


class VariantLoweringHost:
    """仅供静态类型声明配对；运行时不提供 lowering 能力。"""
