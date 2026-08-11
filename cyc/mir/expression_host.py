"""提供 expression lowering fragments 的运行时空宿主基类。"""

from __future__ import annotations

__all__: list[str] = ["ExpressionLoweringContext"]


class ExpressionLoweringContext:
    """仅参与 runtime mixin 组合，不声明会遮蔽 lowerer 的方法。"""
