"""提供 expression helper fragment 的运行时空宿主边界。"""

from __future__ import annotations

__all__: list[str] = ["ExpressionHelperHost"]


class ExpressionHelperHost:
    """承载仅供静态检查使用的 lowerer 能力声明。"""
