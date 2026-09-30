"""Build HIR constructor and runtime type-query expressions."""

from __future__ import annotations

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

__all__: list[str] = ["ConstructorExpressionBuilderMixin"]


class ConstructorExpressionBuilderMixin:
    """构造 new、泛型/数组/variant 以及运行时类型查询表达式。"""

    def visitNewExpr(self, ctx: CyParser.NewExprContext) -> HirNewExpr:
        """构造普通或 placement ``new`` 表达式。"""

        arglist = self._visit_arglist(ctx.arglist())
        args, kwargs = arglist
        placement = self.visit(ctx.expr()) if ctx.expr() else None
        return HirNewExpr(
            target_type=self._visit_type(ctx.type_expr()),
            args=args,
            kwargs=kwargs,
            kw_unpack_args=arglist.kw_unpack_args,
            placement=placement,
        )

    def visitArrayConsExpr(
        self,
        ctx: CyParser.ArrayConsExprContext,
    ) -> HirArrayConsExpr:
        """构造固定长度数组值。"""

        arglist = self._visit_arglist(ctx.arglist())
        args, kwargs = arglist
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
            size = self.visit(ctx.expr())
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
        """构造显式类型实参的泛型类调用。"""

        arglist = self._visit_arglist(ctx.arglist())
        args, kwargs = arglist
        type_exprs = ctx.type_expr()
        if not isinstance(type_exprs, list):
            type_exprs = [type_exprs]
        return HirGenericClassConsExpr(
            class_name=ctx.NAME().getText(),
            type_args=[self._visit_type(type_expr) for type_expr in type_exprs],
            args=args,
            kwargs=kwargs,
            kw_unpack_args=arglist.kw_unpack_args,
        )

    def visitGenericClassTypeObjectExpr(
        self,
        ctx: CyParser.GenericClassTypeObjectExprContext,
    ) -> HirGenericClassTypeObjectExpr:
        """构造泛型类类型对象表达式。"""

        type_exprs = ctx.type_expr()
        if not isinstance(type_exprs, list):
            type_exprs = [type_exprs]
        return HirGenericClassTypeObjectExpr(
            class_name=ctx.NAME().getText(),
            type_args=[self._visit_type(type_expr) for type_expr in type_exprs],
        )

    def visitVariantConsExpr(
        self,
        ctx: CyParser.VariantConsExprContext,
    ) -> HirVariantConsExpr:
        """构造显式 variant 值。"""

        type_exprs = ctx.type_expr()
        if not isinstance(type_exprs, list):
            type_exprs = [type_exprs]
        return HirVariantConsExpr(
            variant_type=HirVariantType(
                members=[self._visit_type(type_expr) for type_expr in type_exprs]
            ),
            value=self.visit(ctx.expr()),
        )

    def visitIsinstanceExpr(
        self,
        ctx: CyParser.IsinstanceExprContext,
    ) -> HirIsinstance:
        """构造运行时类型检查表达式。"""

        return HirIsinstance(
            expr=self.visit(ctx.expr()),
            type=self._visit_type(ctx.type_expr()),
        )

    def visitTypeExpr(self, ctx: CyParser.TypeExprContext) -> HirTypeExpr:
        """构造运行时类型标识查询。"""

        return HirTypeExpr(expr=self.visit(ctx.expr()))

    def visitHasattrExpr(self, ctx: CyParser.HasattrExprContext) -> HirHasattr:
        """构造运行时字段存在性查询。"""

        text = ctx.STRING().getText()
        if text.startswith(('"', "'")):
            text = text[1:-1]
        return HirHasattr(obj=self.visit(ctx.expr()), name=text)
