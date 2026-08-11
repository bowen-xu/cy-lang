"""提供 body 名称解析职责共用且不遮蔽 MRO 的运行时基类。"""

from __future__ import annotations

__all__: list[str] = ["BodyNameResolutionMixinBase"]


class BodyNameResolutionMixinBase:
    """承载静态宿主契约；运行时不声明任何名称解析方法。"""
