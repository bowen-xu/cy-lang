"""Build HIR constructor and runtime type-query expressions."""

from __future__ import annotations

from typing import TYPE_CHECKING, cast

from cyc.grammar.antlr.CyParser import CyParser
from cyc.hir.nodes import (
    HirArrayConsExpr,
    HirGenericClassConsExpr,
    HirGenericClassTypeObjectExpr,
    HirHasattr,
    HirIsinstance,
    HirNewExpr,
    HirTypeExpr,
    HirVariantConsExpr,
)

if TYPE_CHECKING:
    from cyc.hir.builder_visitor_host import BuilderVisitorHost

    _ConstructorExpressionBuilderHostBase = BuilderVisitorHost
else:

    class _ConstructorExpressionBuilderHostBase:
        pass

__all__: list[str] = ["ConstructorExpressionBuilderMixin"]


class ConstructorExpressionBuilderMixin(_ConstructorExpressionBuilderHostBase):
    """Construct new, generic/array/variant, and runtime type-query expressions."""

    def visitNewExpr(self, ctx: CyParser.NewExprContext) -> HirNewExpr:
        """Construct a regular or placement `new` expression iteratively."""

        return cast(HirNewExpr, self.eval_expression(ctx, "new expression"))

    def visitArrayConsExpr(
        self,
        ctx: CyParser.ArrayConsExprContext,
    ) -> HirArrayConsExpr:
        """Construct a fixed-length array value iteratively."""

        return cast(HirArrayConsExpr, self.eval_expression(ctx, "array constructor"))

    def visitGenericClassConsExpr(
        self,
        ctx: CyParser.GenericClassConsExprContext,
    ) -> HirGenericClassConsExpr:
        """Construct a generic class call with explicit type arguments iteratively."""

        return cast(
            HirGenericClassConsExpr,
            self.eval_expression(ctx, "generic class constructor"),
        )

    def visitGenericClassTypeObjectExpr(
        self,
        ctx: CyParser.GenericClassTypeObjectExprContext,
    ) -> HirGenericClassTypeObjectExpr:
        """Construct a generic class type-object expression iteratively."""

        return cast(
            HirGenericClassTypeObjectExpr,
            self.eval_expression(ctx, "generic class type object"),
        )

    def visitVariantConsExpr(
        self,
        ctx: CyParser.VariantConsExprContext,
    ) -> HirVariantConsExpr:
        """Construct an explicit variant value iteratively."""

        return cast(HirVariantConsExpr, self.eval_expression(ctx, "variant constructor"))

    def visitIsinstanceExpr(
        self,
        ctx: CyParser.IsinstanceExprContext,
    ) -> HirIsinstance:
        """Construct a runtime type-check expression iteratively."""

        return cast(HirIsinstance, self.eval_expression(ctx, "isinstance expression"))

    def visitTypeExpr(self, ctx: CyParser.TypeExprContext) -> HirTypeExpr:
        """Construct a runtime type-identity query iteratively."""

        return cast(HirTypeExpr, self.eval_expression(ctx, "type expression"))

    def visitHasattrExpr(self, ctx: CyParser.HasattrExprContext) -> HirHasattr:
        """Construct a runtime field-existence query iteratively."""

        return cast(HirHasattr, self.eval_expression(ctx, "hasattr expression"))
