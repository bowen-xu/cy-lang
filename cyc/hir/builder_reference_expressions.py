"""Build HIR reference and explicit cast expressions."""

from __future__ import annotations

from cyc.grammar.antlr.CyParser import CyParser
from cyc.hir.nodes import (
    HirCrefExpr,
    HirRefExpr,
    HirRefType,
    HirUnsafeCastExpr,
    HirVrefExpr,
)

__all__: list[str] = ["ReferenceExpressionBuilderMixin"]


class ReferenceExpressionBuilderMixin:
    """构造可变引用、只读引用、接口引用和 unsafe 引用转换。"""

    def visitRefExpr(self, ctx: CyParser.RefExprContext) -> HirRefExpr:
        """构造可变引用表达式。"""

        return HirRefExpr(target=self.visit(ctx.expr()))

    def visitCrefExpr(self, ctx: CyParser.CrefExprContext) -> HirCrefExpr:
        """构造只读引用表达式。"""

        return HirCrefExpr(target=self.visit(ctx.expr()))

    def visitVrefExpr(self, ctx: CyParser.VrefExprContext) -> HirVrefExpr:
        """构造接口值引用表达式。"""

        return HirVrefExpr(
            target_type=self._visit_type(ctx.type_expr()),
            target=self.visit(ctx.expr()),
        )

    def visitUnsafeCastExpr(
        self,
        ctx: CyParser.UnsafeCastExprContext,
    ) -> HirUnsafeCastExpr:
        """构造显式 unsafe 引用转换。"""

        return HirUnsafeCastExpr(
            target_type=HirRefType(inner=self._visit_type(ctx.type_expr())),
            value=self.visit(ctx.expr()),
        )
