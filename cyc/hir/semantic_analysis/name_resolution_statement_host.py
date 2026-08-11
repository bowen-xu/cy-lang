"""提供 statement 名称解析职责共用且不遮蔽 MRO 的运行时基类。"""

from __future__ import annotations

__all__: list[str] = ["StatementNameResolutionMixinBase"]


class StatementNameResolutionMixinBase:
    """承载静态宿主契约；运行时不声明任何名称解析方法。"""
