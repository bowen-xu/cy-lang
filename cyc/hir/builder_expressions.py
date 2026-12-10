"""Expression parsing helpers for the HIR builder."""

from __future__ import annotations

from collections.abc import Iterator, Sequence
from dataclasses import dataclass, field
from typing import Protocol, TypeVar, cast, override

from antlr4 import ParserRuleContext

from cyc.grammar.antlr.CyParser import CyParser
from cyc.hir.builder_constructor_expressions import ConstructorExpressionBuilderMixin
from cyc.hir.builder_errors import DuplicateKeywordArgumentError
from cyc.hir.builder_reference_expressions import ReferenceExpressionBuilderMixin
from cyc.hir.nodes import (
    HirAssign,
    HirAttr,
    HirBinOp,
    HirCall,
    HirCallSourceEntry,
    HirDictLiteral,
    HirExpression,
    HirFunction,
    HirKwStarArg,
    HirListLiteral,
    HirLiteral,
    HirNameRef,
    HirParam,
    HirReturn,
    HirSetLiteral,
    HirSetType,
    HirSlice,
    HirStarArg,
    HirStatement,
    HirSubscript,
    HirTernary,
    HirTupleLiteral,
    HirUnaryOp,
)
from cyc.hir.source_location import (
    attach_name_span_from_terminal,
    attach_span_from_context,
    span_between,
    span_from_antlr_context,
)

__all__: list[str] = ["ExpressionBuilderMixin", "HirArgList"]

_T = TypeVar("_T")


def _many(value: _T | list[_T] | None) -> tuple[_T, ...]:
    """Normalize ANTLR single-or-list accessors to a read-only sequence."""

    if value is None:
        return ()
    if isinstance(value, list):
        return tuple(cast(list[_T], value))
    return (value,)


@dataclass
class HirArgList:
    """保存调用的三类参数并支持旧的二元解包接口。"""

    args: list[HirExpression] = field(default_factory=list)
    kwargs: dict[str, HirExpression] = field(default_factory=dict)
    kw_unpack_args: list[HirKwStarArg] = field(default_factory=list)
    source_entries: list[HirCallSourceEntry] = field(default_factory=list)

    def __iter__(
        self,
    ) -> Iterator[list[HirExpression] | dict[str, HirExpression]]:
        yield self.args
        yield self.kwargs


class _TextNode(Protocol):
    def getText(self) -> str:
        """Return parser-node source text."""

        ...


class _ArgumentNode(Protocol):
    def expr(self) -> ParserRuleContext | None:
        """Return an argument expression context."""

        ...


class _SubscriptExprProvider(Protocol):
    def expr(self) -> ParserRuleContext | list[ParserRuleContext] | None:
        """Return subscript expression contexts."""

        ...


def _text(node: object | None) -> str:
    """Read parser text through a narrow generated-node boundary."""

    if node is None:
        raise ValueError("required parser token is missing")
    return cast(_TextNode, node).getText()


class ExpressionBuilderMixin(
    ConstructorExpressionBuilderMixin,
    ReferenceExpressionBuilderMixin,
):
    """Build HIR expression nodes from ANTLR expression contexts."""

    _lambda_counter: int

    @staticmethod
    def _required_context(ctx: _T | None, context: str) -> _T:
        """Return a grammar-required context through a typed boundary."""

        if ctx is None:
            raise ValueError(f"{context} is missing")
        return ctx

    def _visit_expression(self, ctx: object | None, context: str) -> HirExpression:
        """Visit a grammar expression and narrow the visitor result."""

        node = self.visit(
            cast(ParserRuleContext, self._required_context(ctx, context))
        )
        return cast(HirExpression, node)

    def visitExpr(self, ctx: CyParser.ExprContext) -> HirExpression | None:
        """构造表达式规则的 HIR 根节点。"""

        t = ctx.ternary()
        return self._visit_expression(t, "expression") if t else None

    def visitTernary(self, ctx: CyParser.TernaryContext) -> HirExpression:
        """构造条件表达式或其非条件子表达式。"""

        or_exprs = cast(
            CyParser.Or_exprContext | list[CyParser.Or_exprContext],
            ctx.or_expr(),
        )
        if not isinstance(or_exprs, list):
            or_exprs = [or_exprs]
        else_tern = ctx.ternary()
        if len(or_exprs) >= 2 and else_tern is not None:
            true_val = self._visit_expression(or_exprs[0], "true branch")
            cond = self._visit_expression(or_exprs[1], "condition")
            false_val = self._visit_expression(else_tern, "false branch")
            return HirTernary(cond=cond, true_val=true_val, false_val=false_val)
        if or_exprs:
            return self._visit_expression(or_exprs[0], "or expression")
        return cast(HirExpression, self.visitChildren(ctx))

    def visitOr_expr(self, ctx: CyParser.Or_exprContext) -> HirExpression:
        """按源码顺序构造逻辑或表达式。"""

        return self._fold_left_binops(_many(ctx.and_expr()), "or")

    def visitAnd_expr(self, ctx: CyParser.And_exprContext) -> HirExpression:
        """按源码顺序构造逻辑与表达式。"""

        return self._fold_left_binops(_many(ctx.not_expr()), "and")

    def visitNot_expr(self, ctx: CyParser.Not_exprContext) -> HirExpression:
        """构造逻辑非或下一级比较表达式。"""

        if ctx.NOT() is not None:
            return HirUnaryOp(
                op="not",
                operand=self._visit_expression(ctx.not_expr(), "not operand"),
            )
        return self._visit_expression(ctx.comparison(), "comparison")

    def visitComparison(self, ctx: CyParser.ComparisonContext) -> HirExpression:
        """按运算符顺序折叠比较表达式。"""

        return self._fold_context_ops(_many(ctx.bitwise()), _many(ctx.comp_op()))

    def visitBitwise(self, ctx: CyParser.BitwiseContext) -> HirExpression:
        """按运算符顺序折叠位运算表达式。"""

        return self._fold_context_ops(_many(ctx.arith()), _many(ctx.bit_op()))

    def visitArith(self, ctx: CyParser.ArithContext) -> HirExpression:
        """按运算符顺序折叠加减表达式。"""

        return self._fold_context_ops(_many(ctx.term()), _many(ctx.add_op()))

    def visitTerm(self, ctx: CyParser.TermContext) -> HirExpression:
        """按运算符顺序折叠乘除表达式。"""

        return self._fold_context_ops(_many(ctx.unary()), _many(ctx.mul_op()))

    def _fold_left_binops(
        self,
        exprs: Sequence[object],
        op: str,
    ) -> HirExpression:
        result = self._visit_expression(exprs[0], "binary expression")
        for i in range(1, len(exprs)):
            result = HirBinOp(
                op=op,
                left=result,
                right=self._visit_expression(exprs[i], "binary expression"),
            )
        return result

    def _fold_context_ops(
        self,
        exprs: Sequence[object],
        ops: Sequence[object],
    ) -> HirExpression:
        result = self._visit_expression(exprs[0], "binary expression")
        for i, op_ctx in enumerate(ops):
            result = HirBinOp(
                op=_text(op_ctx),
                left=result,
                right=self._visit_expression(exprs[i + 1], "binary expression"),
            )
        return result

    def visitUnary(self, ctx: CyParser.UnaryContext) -> HirExpression:
        """构造一元表达式并折叠带符号数值字面量。"""

        if ctx.unary_op():
            op = _text(ctx.unary_op())
            operand = self._visit_expression(ctx.unary(), "unary operand")
            if (
                op in ("+", "-")
                and isinstance(operand, HirLiteral)
                and operand.kind in ("int", "float")
            ):
                numeric_value = cast(int | float, operand.value)
                return HirLiteral(
                    value=numeric_value if op == "+" else -numeric_value,
                    kind=operand.kind,
                )
            return HirUnaryOp(op=op, operand=operand)
        return self._visit_expression(ctx.exponent(), "exponent")

    def visitExponent(self, ctx: CyParser.ExponentContext) -> HirExpression:
        """构造右结合的幂表达式。"""

        base = self._visit_expression(ctx.primary(), "exponent base")
        if ctx.exponent():
            exp = self._visit_expression(ctx.exponent(), "exponent operand")
            return HirBinOp(op="**", left=base, right=exp)
        return base

    def visitPrimary(self, ctx: CyParser.PrimaryContext) -> HirExpression:
        """依次把调用、下标和属性 trailer 应用到原子表达式。"""

        atom = self._visit_expression(ctx.atom(), "atom")
        trailers = cast(
            CyParser.TrailerContext | list[CyParser.TrailerContext],
            ctx.trailer(),
        )
        if isinstance(trailers, list):
            for trailer in trailers:
                atom = self._apply_trailer(atom, trailer)
        return atom

    def visitAtom(self, ctx: CyParser.AtomContext) -> HirExpression:
        """分派原子表达式的具体语法形态。"""

        return cast(HirExpression, self.visitChildren(ctx))

    def visitNameExpr(self, ctx: CyParser.NameExprContext) -> HirNameRef:
        """构造名称引用表达式。"""

        ref = HirNameRef(name=_text(ctx.NAME()))
        _ = attach_name_span_from_terminal(ref, ctx.NAME())
        return attach_span_from_context(ref, ctx)

    def visitLitExpr(self, ctx: CyParser.LitExprContext) -> HirLiteral:
        """构造字面量表达式。"""

        return self.visitLiteral(
            self._required_context(ctx.literal(), "literal expression")
        )

    def visitParenExpr(self, ctx: CyParser.ParenExprContext) -> HirExpression:
        """返回括号包裹的内部表达式。"""

        return self._visit_expression(ctx.expr(), "parenthesized expression")

    def visitSelfExpr(self, ctx: CyParser.SelfExprContext) -> HirNameRef:
        """构造 ``self`` 名称引用。"""

        ref = HirNameRef(name="self")
        _ = attach_name_span_from_terminal(ref, ctx.SELF())
        return attach_span_from_context(ref, ctx)

    def visitListLitExpr(self, ctx: CyParser.ListLitExprContext) -> HirListLiteral:
        """构造列表字面量表达式。"""

        return cast(
            HirListLiteral,
            self.visitList_literal(
                self._required_context(ctx.list_literal(), "list literal")
            ),
        )

    def visitTupleLitExpr(
        self,
        ctx: CyParser.TupleLitExprContext,
    ) -> HirTupleLiteral:
        """构造元组字面量表达式。"""

        return cast(
            HirTupleLiteral,
            self.visitTuple_literal(
                self._required_context(ctx.tuple_literal(), "tuple literal")
            ),
        )

    def visitDictLitExpr(self, ctx: CyParser.DictLitExprContext) -> HirDictLiteral:
        """构造字典字面量表达式。"""

        if ctx.dict_literal():
            exprs = self._expr_list(
                self._required_context(ctx.dict_literal(), "dict literal")
            )
            entries: list[tuple[HirExpression, HirExpression]] = []
            for i in range(0, len(exprs), 2):
                if i + 1 < len(exprs):
                    entries.append(
                        (
                            self._visit_expression(exprs[i], "dictionary key"),
                            self._visit_expression(exprs[i + 1], "dictionary value"),
                        )
                    )
            return HirDictLiteral(entries=entries)
        return HirDictLiteral(entries=[])

    def visitSetLitExpr(self, ctx: CyParser.SetLitExprContext) -> HirSetLiteral:
        """构造集合字面量表达式。"""

        if ctx.set_literal():
            elements = [
                self._visit_expression(e, "set element")
                for e in self._expr_list(
                    self._required_context(ctx.set_literal(), "set literal")
                )
            ]
            return HirSetLiteral(elements=elements)
        return HirSetLiteral(elements=[])

    def visitEmptySetConsExpr(
        self,
        ctx: CyParser.EmptySetConsExprContext,
    ) -> HirSetLiteral:
        """构造具有显式元素类型的空集合。"""

        expr = HirSetLiteral(elements=[])
        expr.resolved_type = HirSetType(inner=self._visit_type(ctx.type_expr()))
        return expr

    def visitLambdaExpr(self, ctx: CyParser.LambdaExprContext) -> HirNameRef:
        """构造 lambda 并返回其合成函数名称引用。"""

        return self._visit_lambda(
            self._required_context(ctx.lambda_expr(), "lambda expression")
        )

    def _visit_lambda(self, ctx: CyParser.Lambda_exprContext) -> HirNameRef:
        params: list[HirParam] = []
        if ctx.lambda_params():
            params_ctx = ctx.lambda_params()
            param_nodes = _many(params_ctx.lambda_param()) if params_ctx else ()
            for pc in param_nodes:
                name = _text(pc.NAME()) if pc.NAME() else "x"
                type_ann = None
                if pc.type_expr():
                    type_ann = self._visit_type(pc.type_expr())
                param = HirParam(name=name, type_annotation=type_ann)
                _ = attach_name_span_from_terminal(param, pc.NAME())
                params.append(attach_span_from_context(param, pc))

        body_expr = (
            self._visit_expression(ctx.expr(), "lambda body")
            if ctx.expr()
            else HirLiteral(value=0, kind="int")
        )
        func_name = f"{self._lambda_prefix}_{self._lambda_counter}"
        self._lambda_counter += 1
        ret_stmt = attach_span_from_context(HirReturn(value=body_expr), ctx.expr() or ctx)
        func = HirFunction(
            name=func_name,
            params=params,
            return_type=None,
            body=[cast(HirStatement, ret_stmt)],
            is_template=False,
        )
        func.is_lambda_function = True
        _ = attach_span_from_context(func, ctx)

        self._lambdas.append(func)
        return attach_span_from_context(HirNameRef(name=func_name), ctx)

    def visitLambda_expr(self, ctx: CyParser.Lambda_exprContext) -> HirNameRef:
        """处理 grammar 中的 lambda 子规则。"""

        return self._visit_lambda(ctx)

    def visitSliceConsExpr(self, ctx: CyParser.SliceConsExprContext) -> HirSlice:
        """构造显式 ``slice(...)`` 值。"""

        arglist = self._visit_arglist(ctx.arglist())
        args, kwargs = arglist.args, arglist.kwargs
        self._reject_kw_unpack(arglist, "slice()")
        if kwargs:
            raise ValueError("slice() does not accept keyword arguments")
        if len(args) > 3:
            raise ValueError("slice() expects at most 3 positional arguments")

        args = [self._slice_arg_or_none(arg) for arg in args]
        if len(args) == 0:
            return HirSlice()
        if len(args) == 1:
            return HirSlice(stop=args[0])
        if len(args) == 2:
            return HirSlice(start=args[0], stop=args[1])
        return HirSlice(start=args[0], stop=args[1], step=args[2])

    def _slice_arg_or_none(
        self,
        expr: HirExpression,
    ) -> HirExpression | None:
        if isinstance(expr, HirLiteral) and expr.kind == "none":
            return None
        return expr

    def _apply_trailer(
        self,
        obj: HirExpression,
        trailer: CyParser.TrailerContext,
    ) -> HirExpression:
        ttype = type(trailer).__name__
        trailer_span = span_from_antlr_context(trailer)
        combined_span = span_between(obj.provenance.span, trailer_span)
        if ttype == "CallTrailerContext":
            call_trailer = cast(CyParser.CallTrailerContext, trailer)
            call_node = self._make_call(obj, self._visit_arglist(call_trailer.arglist()))
            call_node.provenance.span = combined_span
            return call_node
        if ttype == "DerefTrailerContext":
            deref_node = HirCall(callee=obj, args=[])
            deref_node.provenance.span = combined_span
            return deref_node
        if ttype == "SubscriptTrailerContext":
            subscript_trailer = cast(CyParser.SubscriptTrailerContext, trailer)
            sl = subscript_trailer.subscript_list()
            if sl and self._is_slice_subscript(sl):
                slice_sub = self._build_slice(obj, sl)
                slice_sub.provenance.span = combined_span
                return slice_sub
            if sl:
                sub_node = HirSubscript(obj=obj, index=self._first_subscript_expr(sl))
                sub_node.provenance.span = combined_span
                return sub_node
        if ttype == "AttrTrailerContext":
            attr_trailer = cast(CyParser.AttrTrailerContext, trailer)
            attr_node = HirAttr(obj=obj, name=_text(attr_trailer.NAME()))
            _ = attach_name_span_from_terminal(attr_node, attr_trailer.NAME())
            attr_node.provenance.span = combined_span
            return attr_node
        return obj

    @override
    def _visit_arglist(
        self,
        ctx: CyParser.ArglistContext | None,
    ) -> HirArgList:
        if not ctx:
            return HirArgList()
        args: list[HirExpression] = []
        kwargs: dict[str, HirExpression] = {}
        kw_unpack_args: list[HirKwStarArg] = []
        source_entries: list[HirCallSourceEntry] = []
        arguments = _many(ctx.argument())
        for arg in arguments:
            if type(arg).__name__ == "KeywordArgumentContext":
                keyword_arg = cast(CyParser.KeywordArgumentContext, arg)
                name = _text(keyword_arg.NAME())
                if name in kwargs:
                    raise DuplicateKeywordArgumentError(
                        f"Keyword argument {name} passed multiple times"
                    )
                val_expr = self._visit_expression(
                    keyword_arg.expr(), "keyword argument"
                )
                kwargs[name] = val_expr
                source_entries.append(
                    HirCallSourceEntry(kind="kw", expr=val_expr, keyword=name)
                )
            elif type(arg).__name__ == "KwStarArgumentContext":
                kw_arg = cast(CyParser.KwStarArgumentContext, arg)
                kw_val = self._visit_expression(kw_arg.expr(), "keyword unpack")
                kw_unpack_args.append(HirKwStarArg(value=kw_val))
                source_entries.append(
                    HirCallSourceEntry(kind="kwstar", expr=kw_val)
                )
            elif type(arg).__name__ == "StarArgumentContext":
                star_arg = cast(CyParser.StarArgumentContext, arg)
                star_val = self._visit_expression(star_arg.expr(), "star argument")
                args.append(HirStarArg(value=star_val))
                source_entries.append(
                    HirCallSourceEntry(kind="star", expr=star_val)
                )
            else:
                plain_arg = cast(_ArgumentNode, cast(object, arg))
                pos_val = self._visit_expression(plain_arg.expr(), "argument")
                args.append(pos_val)
                source_entries.append(
                    HirCallSourceEntry(kind="pos", expr=pos_val)
                )
        return HirArgList(
            args=args,
            kwargs=kwargs,
            kw_unpack_args=kw_unpack_args,
            source_entries=source_entries,
        )

    def _make_call(
        self,
        callee: HirExpression,
        arglist: HirArgList,
    ) -> HirCall:
        return HirCall(
            callee=callee,
            args=arglist.args,
            kwargs=arglist.kwargs,
            kw_unpack_args=arglist.kw_unpack_args,
            source_entries=list(arglist.source_entries),
        )

    @override
    def _reject_kw_unpack(self, arglist: HirArgList, context: str) -> None:
        if arglist.kw_unpack_args:
            raise ValueError(f"{context} does not accept ** keyword unpacking")

    def _is_slice_subscript(self, sl: CyParser.Subscript_listContext) -> bool:
        return ":" in sl.getText()

    def _build_slice(
        self,
        obj: HirExpression,
        sl: CyParser.Subscript_listContext,
    ) -> HirSubscript:
        parts: list[HirExpression | None] = [None, None, None]
        part_idx = 0
        for child in sl.getChildren():
            text = _text(child)
            if text == ":":
                part_idx += 1
                continue
            if part_idx < len(parts):
                parts[part_idx] = self._visit_expression(child, "slice expression")
        start, stop, step = parts
        return HirSubscript(obj=obj, index=HirSlice(start=start, stop=stop, step=step))

    @override
    def visitAssignment(self, ctx: CyParser.AssignmentContext) -> HirAssign:
        """构造普通或解构赋值。"""

        value = self._visit_expression(ctx.expr(), "assignment value")
        target_list = self._required_context(ctx.target_list(), "assignment target list")
        target_nodes = _many(target_list.target())
        targets = [self._target_to_expr(t) for t in target_nodes]
        if len(targets) > 1:
            return HirAssign(target=HirTupleLiteral(elements=targets), value=value)
        return HirAssign(target=targets[0], value=value)

    @override
    def visitTyped_assignment(
        self,
        ctx: CyParser.Typed_assignmentContext,
    ) -> HirAssign:
        """构造携带显式目标类型的赋值。"""

        target = self._target_to_expr(
            cast(CyParser.Typed_targetContext, ctx.typed_target())
        )
        value = self._visit_expression(ctx.expr(), "typed assignment value")
        target.declared_target_type = self._visit_type(ctx.type_expr())
        assign = HirAssign(target=target, value=value)
        return assign

    def _target_to_expr(
        self, target: CyParser.TargetContext | CyParser.Typed_targetContext
    ) -> HirExpression:
        if target.primary():
            return self._visit_expression(target.primary(), "assignment primary")
        sub = target.subscript()
        if sub is not None:
            obj = self._visit_expression(
                self._required_context(sub.primary(), "subscript primary"),
                "subscript object",
            )
            sl = sub.subscript_list()
            if sl and self._is_slice_subscript(sl):
                return attach_span_from_context(self._build_slice(obj, sl), sub)
            return attach_span_from_context(
                HirSubscript(
                    obj=obj,
                    index=self._first_subscript_expr(
                        self._required_context(sl, "subscript list")
                    ),
                ),
                sub,
            )
        if target.attr_access():
            return self._target_attr_to_expr(
                self._required_context(target.attr_access(), "attribute target")
            )
        if target.deref_expr():
            deref_ctx = self._required_context(
                target.deref_expr(), "dereference expression"
            )
            deref_target = self._visit_expression(
                deref_ctx.primary(),
                "dereference target",
            )
            return attach_span_from_context(HirCall(callee=deref_target, args=[]), deref_ctx)
        if isinstance(target, CyParser.TargetContext) and target.NAME():
            ref = HirNameRef(name=_text(target.NAME()))
            _ = attach_name_span_from_terminal(ref, target.NAME())
            return attach_span_from_context(ref, target)
        raise NotImplementedError(f"unsupported assignment target: {_text(target)}")

    def _target_attr_to_expr(
        self,
        attr: CyParser.Attr_accessContext,
    ) -> HirAttr:
        raw_names = cast(object, attr.NAME())
        name_items: list[object] = (
            cast(list[object], raw_names)
            if isinstance(raw_names, list)
            else ([raw_names] if raw_names is not None else [])
        )
        obj_terminal: object | None = None
        field_terminal: object | None = None
        if attr.SELF():
            obj_name = "self"
            obj_terminal = cast(object, attr.SELF())
            field_terminal = name_items[-1] if name_items else None
        else:
            obj_terminal = name_items[0] if name_items else None
            field_terminal = name_items[-1] if name_items else None
            obj_name = _text(obj_terminal) if obj_terminal is not None else "?"
        field_name = _text(field_terminal) if field_terminal is not None else "?"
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
        exprs = cast(_SubscriptExprProvider, cast(object, sl)).expr()
        expr_nodes = _many(exprs)
        if expr_nodes:
            return self._visit_expression(expr_nodes[0], "subscript expression")
        return HirLiteral(value=0, kind="int")
