"""Build HIR constructor and runtime type-query expressions."""

from __future__ import annotations

from typing import TYPE_CHECKING, Protocol, cast

from cyc.grammar.antlr.CyParser import CyParser
from cyc.hir.nodes import (
    HirArrayConsExpr,
    HirExpression,
    HirGenericClassConsExpr,
    HirGenericClassTypeObjectExpr,
    HirHasattr,
    HirIsinstance,
    HirListLiteral,
    HirNewExpr,
    HirTypeExpr,
    HirVariantConsExpr,
    HirVariantType,
)

if TYPE_CHECKING:
    from cyc.hir.builder_visitor_host import BuilderVisitorHost

    _ConstructorExpressionBuilderHostBase = BuilderVisitorHost
else:

    class _ConstructorExpressionBuilderHostBase:
        pass


class _TextToken(Protocol):
    def getText(self) -> str:
        """Return the source text of a token."""

        ...


class _NameProvider(Protocol):
    def NAME(self) -> _TextToken | None:
        """Return the declaration name token."""

        ...

__all__: list[str] = ["ConstructorExpressionBuilderMixin"]


class ConstructorExpressionBuilderMixin(_ConstructorExpressionBuilderHostBase):
    """Construct new, generic/array/variant, and runtime type-query expressions."""

    @staticmethod
    def _required_expr(ctx: CyParser.ExprContext | None) -> CyParser.ExprContext:
        if ctx is None:
            raise ValueError("constructor expression is missing its operand")
        return ctx

    @staticmethod
    def _required_name(ctx: object) -> str:
        token = cast(_NameProvider, ctx).NAME()
        if token is None:
            raise ValueError("constructor expression is missing its name")
        return token.getText()

    def visitNewExpr(self, ctx: CyParser.NewExprContext) -> HirNewExpr:
        """Construct a regular or placement ``new`` expression."""

        arglist = self._visit_arglist(ctx.arglist())
        args, kwargs = arglist.args, arglist.kwargs
        placement_ctx = ctx.expr()
        placement = (
            cast(HirExpression, self.visit(self._required_expr(placement_ctx)))
            if placement_ctx is not None
            else None
        )
        return HirNewExpr(
            target_type=self._visit_type(ctx.type_expr()),
            args=args,
            kwargs=kwargs,
            kw_unpack_args=cast(list[HirExpression], arglist.kw_unpack_args),
            placement=placement,
        )

    def visitArrayConsExpr(
        self,
        ctx: CyParser.ArrayConsExprContext,
    ) -> HirArrayConsExpr:
        """Construct a fixed-length array value."""

        arglist = self._visit_arglist(ctx.arglist())
        args, kwargs = arglist.args, arglist.kwargs
        self._reject_kw_unpack(arglist, "array constructor")
        if kwargs:
            raise NotImplementedError(
                "array constructor keyword arguments are not supported"
            )
        elements = []
        if len(args) == 1 and isinstance(args[0], HirListLiteral):
            elements = args[0].elements
        elif len(args) != 0:
            raise NotImplementedError(
                "array constructors currently require a single list literal argument"
            )
        size: HirExpression | str = "..."
        if ctx.expr():
            size = cast(HirExpression, self.visit(self._required_expr(ctx.expr())))
        return HirArrayConsExpr(
            element_type=self._visit_type(ctx.type_expr()),
            size=size,
            elements=elements,
            default_initialized=len(args) == 0,
        )

    def visitGenericClassConsExpr(
        self,
        ctx: CyParser.GenericClassConsExprContext,
    ) -> HirGenericClassConsExpr:
        """Construct a generic class call with explicit type arguments."""

        arglist = self._visit_arglist(ctx.arglist())
        args, kwargs = arglist.args, arglist.kwargs
        type_exprs = cast(
            CyParser.Type_exprContext | list[CyParser.Type_exprContext],
            ctx.type_expr(),
        )
        if not isinstance(type_exprs, list):
            type_exprs = [type_exprs]
        return HirGenericClassConsExpr(
            class_name=self._required_name(ctx),
            type_args=[self._visit_type(type_expr) for type_expr in type_exprs],
            args=args,
            kwargs=kwargs,
            kw_unpack_args=arglist.kw_unpack_args,
        )

    def visitGenericClassTypeObjectExpr(
        self,
        ctx: CyParser.GenericClassTypeObjectExprContext,
    ) -> HirGenericClassTypeObjectExpr:
        """Construct a generic class type-object expression."""

        type_exprs = cast(
            CyParser.Type_exprContext | list[CyParser.Type_exprContext],
            ctx.type_expr(),
        )
        if not isinstance(type_exprs, list):
            type_exprs = [type_exprs]
        return HirGenericClassTypeObjectExpr(
            class_name=self._required_name(ctx),
            type_args=[self._visit_type(type_expr) for type_expr in type_exprs],
        )

    def visitVariantConsExpr(
        self,
        ctx: CyParser.VariantConsExprContext,
    ) -> HirVariantConsExpr:
        """Construct an explicit variant value."""

        type_exprs = cast(
            CyParser.Type_exprContext | list[CyParser.Type_exprContext],
            ctx.type_expr(),
        )
        if not isinstance(type_exprs, list):
            type_exprs = [type_exprs]
        return HirVariantConsExpr(
            variant_type=HirVariantType(
                members=[self._visit_type(type_expr) for type_expr in type_exprs]
            ),
            value=cast(HirExpression, self.visit(self._required_expr(ctx.expr()))),
        )

    def visitIsinstanceExpr(
        self,
        ctx: CyParser.IsinstanceExprContext,
    ) -> HirIsinstance:
        """Construct a runtime type-check expression."""

        return HirIsinstance(
            expr=cast(HirExpression, self.visit(self._required_expr(ctx.expr()))),
            type=self._visit_type(ctx.type_expr()),
        )

    def visitTypeExpr(self, ctx: CyParser.TypeExprContext) -> HirTypeExpr:
        """Construct a runtime type-identity query."""

        return HirTypeExpr(
            expr=cast(HirExpression, self.visit(self._required_expr(ctx.expr())))
        )

    def visitHasattrExpr(self, ctx: CyParser.HasattrExprContext) -> HirHasattr:
        """Construct a runtime field-existence query."""

        token = ctx.STRING()
        if token is None:
            raise ValueError("hasattr expression is missing its string name")
        text = cast(_TextToken, cast(object, token)).getText()
        if text.startswith(('"', "'")):
            text = text[1:-1]
        return HirHasattr(
            obj=cast(HirExpression, self.visit(self._required_expr(ctx.expr()))),
            name=text,
        )
