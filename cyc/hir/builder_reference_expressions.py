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
    """Construct mutable references, read-only references, interface references, and unsafe reference casts."""

    @staticmethod
    def _required_expr(ctx: CyParser.ExprContext | None) -> CyParser.ExprContext:
        if ctx is None:
            raise ValueError("reference expression is missing its operand")
        return ctx

    def visitRefExpr(self, ctx: CyParser.RefExprContext) -> HirRefExpr:
        """Construct a mutable reference expression."""

        return HirRefExpr(
            target=cast(HirExpression, self.visit(self._required_expr(ctx.expr())))
        )

    def visitCrefExpr(self, ctx: CyParser.CrefExprContext) -> HirCrefExpr:
        """Construct a read-only reference expression."""

        return HirCrefExpr(
            target=cast(HirExpression, self.visit(self._required_expr(ctx.expr())))
        )

    def visitVrefExpr(self, ctx: CyParser.VrefExprContext) -> HirVrefExpr:
        """Construct an interface-value reference expression."""

        return HirVrefExpr(
            target_type=self._visit_type(ctx.type_expr()),
            target=cast(HirExpression, self.visit(self._required_expr(ctx.expr()))),
        )

    def visitUnsafeCastExpr(
        self,
        ctx: CyParser.UnsafeCastExprContext,
    ) -> HirUnsafeCastExpr:
        """Construct an explicit unsafe reference cast."""

        return HirUnsafeCastExpr(
            target_type=HirRefType(inner=self._visit_type(ctx.type_expr())),
            value=cast(HirExpression, self.visit(self._required_expr(ctx.expr()))),
        )
