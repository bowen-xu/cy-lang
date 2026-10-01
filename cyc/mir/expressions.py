"""组合 MIR expression lowering 的公开 facade。"""

from __future__ import annotations

from abc import ABC

from cyc.mir.expression_binary_operators import (
    ExpressionBinaryAndOperatorCallLoweringMixin,
)
from cyc.mir.expression_dispatch_values import ExpressionDispatchAndValueLoweringMixin
from cyc.mir.expression_ternary_subscript import (
    ExpressionTernaryAndSubscriptLoweringMixin,
)
from cyc.mir.expression_unary_attributes import (
    ExpressionUnaryAndAttributeLoweringMixin,
)

__all__: list[str] = ["ExpressionLoweringMixin"]


class ExpressionLoweringMixin(
    ExpressionDispatchAndValueLoweringMixin,
    ExpressionBinaryAndOperatorCallLoweringMixin,
    ExpressionUnaryAndAttributeLoweringMixin,
    ExpressionTernaryAndSubscriptLoweringMixin,
    ABC,
):
    """组合表达式分派、运算符、属性与条件表达式 lowering。"""
