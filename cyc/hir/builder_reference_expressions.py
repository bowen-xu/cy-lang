"""Build HIR reference and explicit cast expressions."""

from __future__ import annotations

from typing import TYPE_CHECKING, cast

from cyc.grammar.antlr.CyParser import CyParser
from cyc.hir.nodes import (
    HirCrefExpr,
    HirExpression,
    HirRefExpr,
    HirRefType,
    HirUnsafeCastExpr,
    HirVrefExpr,
)

if TYPE_CHECKING:
    from cyc.hir.builder_visitor_host import BuilderVisitorHost

    _ReferenceExpressionBuilderHostBase = BuilderVisitorHost
else:

    class _ReferenceExpressionBuilderHostBase:
        pass

__all__: list[str] = ["ReferenceExpressionBuilderMixin"]


class ReferenceExpressionBuilderMixin(_ReferenceExpressionBuilderHostBase):
    """构造可变引用、只读引用、接口引用和 unsafe 引用转换。"""

    @staticmethod
    def _required_expr(ctx: CyParser.ExprContext | None) -> CyParser.ExprContext:
        if ctx is None:
            raise ValueError("reference expression is missing its operand")
        return ctx

    def visitRefExpr(self, ctx: CyParser.RefExprContext) -> HirRefExpr:
        """构造可变引用表达式。"""

        return HirRefExpr(
            target=cast(HirExpression, self.visit(self._required_expr(ctx.expr())))
        )

    def visitCrefExpr(self, ctx: CyParser.CrefExprContext) -> HirCrefExpr:
        """构造只读引用表达式。"""

        return HirCrefExpr(
            target=cast(HirExpression, self.visit(self._required_expr(ctx.expr())))
        )

    def visitVrefExpr(self, ctx: CyParser.VrefExprContext) -> HirVrefExpr:
        """构造接口值引用表达式。"""

        return HirVrefExpr(
            target_type=self._visit_type(ctx.type_expr()),
            target=cast(HirExpression, self.visit(self._required_expr(ctx.expr()))),
        )

    def visitUnsafeCastExpr(
        self,
        ctx: CyParser.UnsafeCastExprContext,
    ) -> HirUnsafeCastExpr:
        """构造显式 unsafe 引用转换。"""

        return HirUnsafeCastExpr(
            target_type=HirRefType(inner=self._visit_type(ctx.type_expr())),
            value=cast(HirExpression, self.visit(self._required_expr(ctx.expr()))),
        )
