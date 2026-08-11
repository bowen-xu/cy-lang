"""提供 lvalue lowering 的运行时空宿主基类。"""

from __future__ import annotations

from cyc.mir.expression_host import ExpressionLoweringContext

__all__: list[str] = ["LvalueLoweringHost"]


class LvalueLoweringHost(ExpressionLoweringContext):
    """仅组合宿主能力，不在运行时遮蔽完整 lowerer 的实现。"""
