"""Expression parsing helpers for the HIR builder."""

from __future__ import annotations

from typing import cast, override

from antlr4 import ParserRuleContext

from cyc.grammar.antlr.CyParser import CyParser
from cyc.hir.builder_constructor_expressions import ConstructorExpressionBuilderMixin
from cyc.hir.builder_expression_frames import (
    ExpressionFrameHost,
    collect_slice_part_contexts,
)
from cyc.hir.builder_expression_stack import evaluate_arglist, evaluate_expression
from cyc.hir.builder_expression_unwrap import (
    HirArgList,
    expr_contexts,
    many_contexts,
    node_text,
    reject_kw_unpack,
    required_context,
)
from cyc.hir.builder_reference_expressions import ReferenceExpressionBuilderMixin
from cyc.hir.nodes import (
    HirAssign,
    HirAttr,
    HirCall,
    HirDictLiteral,
    HirExpression,
    HirFunction,
    HirListLiteral,
    HirLiteral,
    HirNameRef,
    HirParam,
    HirReturn,
    HirSetLiteral,
    HirSlice,
    HirStatement,
    HirSubscript,
    HirTupleLiteral,
)
from cyc.hir.source_location import (
    attach_name_span_from_terminal,
    attach_span_from_context,
)

__all__: list[str] = ["ExpressionBuilderMixin", "HirArgList"]


class ExpressionBuilderMixin(
    ConstructorExpressionBuilderMixin,
    ReferenceExpressionBuilderMixin,
):
    """Build HIR expression nodes from ANTLR expression contexts in O(1) stack depth."""

    _lambda_counter: int

    def _frame_host(self) -> ExpressionFrameHost:
        return cast(ExpressionFrameHost, cast(object, self))

    @override
    def eval_expression(self, ctx: object | None, context_label: str) -> HirExpression:
        """Evaluate an expression CST iteratively using the heap work stack."""

        rule_ctx = cast(ParserRuleContext, required_context(ctx, context_label))
        return evaluate_expression(self._frame_host(), rule_ctx)

    def _visit_expression(self, ctx: object | None, context: str) -> HirExpression:
        return self.eval_expression(ctx, context)

    @override
    def register_lambda_function(
        self,
        params: list[HirParam],
        body_expr: HirExpression,
        lambda_ctx: CyParser.Lambda_exprContext,
    ) -> HirNameRef:
        """Create and record a synthesized lambda helper function in post-order."""

        func_name = f"{self._lambda_prefix}_{self._lambda_counter}"
        self._lambda_counter += 1
        ret_stmt = attach_span_from_context(
            HirReturn(value=body_expr),
            lambda_ctx.expr() or lambda_ctx,
        )
        func = HirFunction(
            name=func_name,
            params=params,
            return_type=None,
            body=[cast(HirStatement, ret_stmt)],
            is_template=False,
        )
        func.is_lambda_function = True
        _ = attach_span_from_context(func, lambda_ctx)
        self._lambdas.append(func)
        return attach_span_from_context(HirNameRef(name=func_name), lambda_ctx)

    def visitExpr(self, ctx: CyParser.ExprContext) -> HirExpression | None:
        """Construct the HIR root node for an expression rule iteratively."""

        if ctx.ternary() is None:
            return None
        return self.eval_expression(ctx, "expression")

    def visitTernary(self, ctx: CyParser.TernaryContext) -> HirExpression:
        """Construct a conditional expression or its non-conditional subexpression."""

        return self.eval_expression(ctx, "ternary expression")

    def visitOr_expr(self, ctx: CyParser.Or_exprContext) -> HirExpression:
        """Construct a logical-OR expression in source order."""

        return self.eval_expression(ctx, "or expression")

    def visitAnd_expr(self, ctx: CyParser.And_exprContext) -> HirExpression:
        """Construct a logical-AND expression in source order."""

        return self.eval_expression(ctx, "and expression")

    def visitNot_expr(self, ctx: CyParser.Not_exprContext) -> HirExpression:
        """Construct a logical-NOT or next-precedence comparison expression."""

        return self.eval_expression(ctx, "not expression")

    def visitComparison(self, ctx: CyParser.ComparisonContext) -> HirExpression:
        """Fold comparison expressions in operator order."""

        return self.eval_expression(ctx, "comparison expression")

    def visitBitwise(self, ctx: CyParser.BitwiseContext) -> HirExpression:
        """Fold bitwise expressions in operator order."""

        return self.eval_expression(ctx, "bitwise expression")

    def visitArith(self, ctx: CyParser.ArithContext) -> HirExpression:
        """Fold additive expressions in operator order."""

        return self.eval_expression(ctx, "arithmetic expression")

    def visitTerm(self, ctx: CyParser.TermContext) -> HirExpression:
        """Fold multiplicative expressions in operator order."""

        return self.eval_expression(ctx, "term expression")

    def visitUnary(self, ctx: CyParser.UnaryContext) -> HirExpression:
        """Construct a unary expression and fold signed numeric literals."""

        return self.eval_expression(ctx, "unary expression")

    def visitExponent(self, ctx: CyParser.ExponentContext) -> HirExpression:
        """Construct a right-associative power expression."""

        return self.eval_expression(ctx, "exponent expression")

    def visitPrimary(self, ctx: CyParser.PrimaryContext) -> HirExpression:
        """Apply call, subscript, and attribute trailers sequentially to an atom."""

        return self.eval_expression(ctx, "primary expression")

    def visitAtom(self, ctx: CyParser.AtomContext) -> HirExpression:
        """Dispatch on the concrete syntactic form of an atom expression."""

        return self.eval_expression(ctx, "atom expression")

    def visitNameExpr(self, ctx: CyParser.NameExprContext) -> HirNameRef:
        """Construct a name-reference expression."""

        return cast(HirNameRef, self.eval_expression(ctx, "name expression"))

    def visitLitExpr(self, ctx: CyParser.LitExprContext) -> HirLiteral:
        """Construct a literal expression."""

        return cast(HirLiteral, self.eval_expression(ctx, "literal expression"))

    def visitParenExpr(self, ctx: CyParser.ParenExprContext) -> HirExpression:
        """Return the inner expression wrapped in parentheses."""

        return self.eval_expression(ctx, "parenthesized expression")

    def visitSelfExpr(self, ctx: CyParser.SelfExprContext) -> HirNameRef:
        """Construct a `self` name reference."""

        return cast(HirNameRef, self.eval_expression(ctx, "self expression"))

    def visitListLitExpr(self, ctx: CyParser.ListLitExprContext) -> HirListLiteral:
        """Construct a list literal expression."""

        return cast(HirListLiteral, self.eval_expression(ctx, "list literal"))

    def visitTupleLitExpr(self, ctx: CyParser.TupleLitExprContext) -> HirTupleLiteral:
        """Construct a tuple literal expression."""

        return cast(HirTupleLiteral, self.eval_expression(ctx, "tuple literal"))

    def visitDictLitExpr(self, ctx: CyParser.DictLitExprContext) -> HirDictLiteral:
        """Construct a dict literal expression."""

        return cast(HirDictLiteral, self.eval_expression(ctx, "dict literal"))

    def visitSetLitExpr(self, ctx: CyParser.SetLitExprContext) -> HirSetLiteral:
        """Construct a set literal expression."""

        return cast(HirSetLiteral, self.eval_expression(ctx, "set literal"))

    def visitLambdaExpr(self, ctx: CyParser.LambdaExprContext) -> HirNameRef:
        """Construct a lambda and return its synthetic function name reference."""

        return cast(HirNameRef, self.eval_expression(ctx, "lambda expression"))

    def visitLambda_expr(self, ctx: CyParser.Lambda_exprContext) -> HirNameRef:
        """Handle the lambda subrule in the grammar."""

        return cast(HirNameRef, self.eval_expression(ctx, "lambda expression"))

    @override
    def _visit_arglist(
        self,
        ctx: CyParser.ArglistContext | None,
    ) -> HirArgList:
        return evaluate_arglist(self._frame_host(), ctx)

    @override
    def _reject_kw_unpack(self, arglist: HirArgList, context: str) -> None:
        reject_kw_unpack(arglist, context)

    @override
    def visitAssignment(self, ctx: CyParser.AssignmentContext) -> HirAssign:
        """Construct a regular or destructuring assignment."""

        value = self.eval_expression(ctx.expr(), "assignment value")
        target_list = required_context(ctx.target_list(), "assignment target list")
        targets = [self._target_to_expr(t) for t in many_contexts(target_list.target())]
        if len(targets) > 1:
            assign = HirAssign(target=HirTupleLiteral(elements=targets), value=value)
        else:
            assign = HirAssign(target=targets[0], value=value)
        return attach_span_from_context(assign, ctx)

    @override
    def visitTyped_assignment(
        self,
        ctx: CyParser.Typed_assignmentContext,
    ) -> HirAssign:
        """Construct an assignment with an explicit target type."""

        target = self._target_to_expr(
            cast(CyParser.Typed_targetContext, ctx.typed_target())
        )
        value = self.eval_expression(ctx.expr(), "typed assignment value")
        target.declared_target_type = self._visit_type(ctx.type_expr())
        return attach_span_from_context(HirAssign(target=target, value=value), ctx)

    def _target_to_expr(
        self,
        target: CyParser.TargetContext | CyParser.Typed_targetContext,
    ) -> HirExpression:
        if target.primary() is not None:
            return self.eval_expression(target.primary(), "assignment primary")
        sub = target.subscript()
        if sub is not None:
            obj = self.eval_expression(
                required_context(sub.primary(), "subscript primary"),
                "subscript object",
            )
            sl = sub.subscript_list()
            if sl is not None and ":" in sl.getText():
                return attach_span_from_context(self._build_target_slice(obj, sl), sub)
            return attach_span_from_context(
                HirSubscript(
                    obj=obj,
                    index=self._first_subscript_expr(
                        required_context(sl, "subscript list")
                    ),
                ),
                sub,
            )
        if target.attr_access() is not None:
            return self._target_attr_to_expr(
                required_context(target.attr_access(), "attribute target")
            )
        if target.deref_expr() is not None:
            deref_ctx = required_context(target.deref_expr(), "dereference expression")
            deref_target = self.eval_expression(
                deref_ctx.primary(),
                "dereference target",
            )
            return attach_span_from_context(
                HirCall(callee=deref_target, args=[]),
                deref_ctx,
            )
        if isinstance(target, CyParser.TargetContext) and target.NAME() is not None:
            ref = HirNameRef(name=node_text(target.NAME()))
            _ = attach_name_span_from_terminal(ref, target.NAME())
            return attach_span_from_context(ref, target)
        raise NotImplementedError(f"unsupported assignment target: {node_text(target)}")

    def _build_target_slice(
        self,
        obj: HirExpression,
        sl: CyParser.Subscript_listContext,
    ) -> HirSubscript:
        parts: list[HirExpression | None] = [None, None, None]
        for slot_idx, child_ctx in collect_slice_part_contexts(sl):
            parts[slot_idx] = self.eval_expression(child_ctx, "slice expression")
        return HirSubscript(
            obj=obj,
            index=HirSlice(start=parts[0], stop=parts[1], step=parts[2]),
        )

    def _target_attr_to_expr(self, attr: CyParser.Attr_accessContext) -> HirAttr:
        raw_names = cast(object, attr.NAME())
        name_items: list[object] = (
            cast(list[object], raw_names)
            if isinstance(raw_names, list)
            else ([raw_names] if raw_names is not None else [])
        )
        if attr.SELF() is not None:
            obj_name = "self"
            obj_terminal: object | None = cast(object, attr.SELF())
            field_terminal = name_items[-1] if name_items else None
        else:
            obj_terminal = name_items[0] if name_items else None
            field_terminal = name_items[-1] if name_items else None
            obj_name = node_text(obj_terminal) if obj_terminal is not None else "?"
        field_name = node_text(field_terminal) if field_terminal is not None else "?"
        obj_ref = HirNameRef(name=obj_name)
        _ = attach_name_span_from_terminal(obj_ref, obj_terminal)
        obj_ref.provenance.span = obj_ref.provenance.name_span
        attr_node = HirAttr(obj=obj_ref, name=field_name)
        _ = attach_name_span_from_terminal(attr_node, field_terminal)
        return attach_span_from_context(attr_node, attr, overwrite=True)

    def _first_subscript_expr(
        self,
        sl: CyParser.Subscript_listContext,
    ) -> HirExpression:
        expr_nodes = expr_contexts(sl)
        if expr_nodes:
            return self.eval_expression(expr_nodes[0], "subscript expression")
        return HirLiteral(value=0, kind="int")
