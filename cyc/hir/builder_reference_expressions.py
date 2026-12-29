"""Build HIR reference and explicit cast expressions."""

from __future__ import annotations

from typing import TYPE_CHECKING, cast

from cyc.grammar.antlr.CyParser import CyParser
from cyc.hir.nodes import (
    HirCrefExpr,
    HirRefExpr,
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
    """Construct mutable, read-only, interface, and unsafe-cast reference expressions."""

    def visitRefExpr(self, ctx: CyParser.RefExprContext) -> HirRefExpr:
        """Construct a mutable reference expression via the iterative expression stack."""

        return cast(HirRefExpr, self.eval_expression(ctx, "ref expression"))

    def visitCrefExpr(self, ctx: CyParser.CrefExprContext) -> HirCrefExpr:
        """Construct a read-only reference expression via the iterative expression stack."""

        return cast(HirCrefExpr, self.eval_expression(ctx, "cref expression"))

    def visitVrefExpr(self, ctx: CyParser.VrefExprContext) -> HirVrefExpr:
        """Construct an interface-value reference expression via the expression stack."""

        return cast(HirVrefExpr, self.eval_expression(ctx, "vref expression"))

    def visitUnsafeCastExpr(
        self,
        ctx: CyParser.UnsafeCastExprContext,
    ) -> HirUnsafeCastExpr:
        """Construct an explicit unsafe reference cast via the expression stack."""

        return cast(
            HirUnsafeCastExpr,
            self.eval_expression(ctx, "unsafe_cast expression"),
        )
