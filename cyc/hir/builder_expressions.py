"""Expression parsing helpers for the HIR builder."""

from __future__ import annotations

from collections.abc import Iterator, Sequence
from dataclasses import dataclass, field

from cyc.grammar.antlr.CyParser import CyParser
from cyc.hir.nodes import (
    HirArrayConsExpr,
    HirAssign,
    HirAttr,
    HirBinOp,
    HirCall,
    HirCrefExpr,
    HirDictLiteral,
    HirExpression,
    HirFunction,
    HirGenericClassConsExpr,
    HirGenericClassTypeObjectExpr,
    HirHasattr,
    HirIsinstance,
    HirKwStarArg,
    HirListLiteral,
    HirLiteral,
    HirNameRef,
    HirNewExpr,
    HirParam,
    HirRefExpr,
    HirRefType,
    HirReturn,
    HirSetLiteral,
    HirSetType,
    HirSlice,
    HirStarArg,
    HirSubscript,
    HirTernary,
    HirTupleLiteral,
    HirTypeExpr,
    HirUnaryOp,
    HirUnsafeCastExpr,
    HirVariantConsExpr,
    HirVariantType,
    HirVrefExpr,
)

__all__: list[str] = ["ExpressionBuilderMixin", "HirArgList"]


@dataclass
class HirArgList:
    """保存调用的三类参数并支持旧的二元解包接口。"""

    args: list[HirExpression] = field(default_factory=list)
    kwargs: dict[str, HirExpression] = field(default_factory=dict)
    kw_unpack_args: list[HirKwStarArg] = field(default_factory=list)

    def __iter__(
        self,
    ) -> Iterator[list[HirExpression] | dict[str, HirExpression]]:
        yield self.args
        yield self.kwargs


class ExpressionBuilderMixin:
    """Build HIR expression nodes from ANTLR expression contexts."""

    def visitExpr(self, ctx: CyParser.ExprContext) -> HirExpression | None:
        """构造表达式规则的 HIR 根节点。"""

        t = ctx.ternary()
        return self.visit(t) if t else None

    def visitTernary(self, ctx: CyParser.TernaryContext) -> HirExpression:
        """构造条件表达式或其非条件子表达式。"""

        or_exprs = ctx.or_expr()
        if not isinstance(or_exprs, list):
            or_exprs = [or_exprs]
        else_tern = ctx.ternary()
        if len(or_exprs) >= 2 and else_tern is not None:
            true_val = self.visit(or_exprs[0])
            cond = self.visit(or_exprs[1])
            false_val = self.visit(else_tern)
            return HirTernary(cond=cond, true_val=true_val, false_val=false_val)
        if or_exprs:
            return self.visit(or_exprs[0])
        return self.visitChildren(ctx)

    def visitOr_expr(self, ctx: CyParser.Or_exprContext) -> HirExpression:
        """按源码顺序构造逻辑或表达式。"""

        return self._fold_left_binops(ctx.and_expr(), "or")

    def visitAnd_expr(self, ctx: CyParser.And_exprContext) -> HirExpression:
        """按源码顺序构造逻辑与表达式。"""

        return self._fold_left_binops(ctx.not_expr(), "and")

    def visitNot_expr(self, ctx: CyParser.Not_exprContext) -> HirExpression:
        """构造逻辑非或下一级比较表达式。"""

        if ctx.NOT() is not None:
            return HirUnaryOp(op="not", operand=self.visit(ctx.not_expr()))
        return self.visit(ctx.comparison())

    def visitComparison(self, ctx: CyParser.ComparisonContext) -> HirExpression:
        """按运算符顺序折叠比较表达式。"""

        return self._fold_context_ops(ctx.bitwise(), ctx.comp_op())

    def visitBitwise(self, ctx: CyParser.BitwiseContext) -> HirExpression:
        """按运算符顺序折叠位运算表达式。"""

        return self._fold_context_ops(ctx.arith(), ctx.bit_op())

    def visitArith(self, ctx: CyParser.ArithContext) -> HirExpression:
        """按运算符顺序折叠加减表达式。"""

        return self._fold_context_ops(ctx.term(), ctx.add_op())

    def visitTerm(self, ctx: CyParser.TermContext) -> HirExpression:
        """按运算符顺序折叠乘除表达式。"""

        return self._fold_context_ops(ctx.unary(), ctx.mul_op())

    def _fold_left_binops(
        self,
        exprs: Sequence[object],
        op: str,
    ) -> HirExpression:
        result = self.visit(exprs[0])
        for i in range(1, len(exprs)):
            result = HirBinOp(op=op, left=result, right=self.visit(exprs[i]))
        return result

    def _fold_context_ops(
        self,
        exprs: Sequence[object],
        ops: Sequence[object],
    ) -> HirExpression:
        result = self.visit(exprs[0])
        if isinstance(ops, list):
            for i, op_ctx in enumerate(ops):
                result = HirBinOp(
                    op=op_ctx.getText(),
                    left=result,
                    right=self.visit(exprs[i + 1]),
                )
        return result

    def visitUnary(self, ctx: CyParser.UnaryContext) -> HirExpression:
        """构造一元表达式并折叠带符号数值字面量。"""

        if ctx.unary_op():
            op = ctx.unary_op().getText()
            operand = self.visit(ctx.unary())
            if (
                op in ("+", "-")
                and isinstance(operand, HirLiteral)
                and operand.kind in ("int", "float")
            ):
                return HirLiteral(
                    value=operand.value if op == "+" else -operand.value,
                    kind=operand.kind,
                )
            return HirUnaryOp(op=op, operand=operand)
        return self.visit(ctx.exponent())

    def visitExponent(self, ctx: CyParser.ExponentContext) -> HirExpression:
        """构造右结合的幂表达式。"""

        base = self.visit(ctx.primary())
        if ctx.exponent():
            exp = self.visit(ctx.exponent())
            return HirBinOp(op="**", left=base, right=exp)
        return base

    def visitPrimary(self, ctx: CyParser.PrimaryContext) -> HirExpression:
        """依次把调用、下标和属性 trailer 应用到原子表达式。"""

        atom = self.visit(ctx.atom())
        trailers = ctx.trailer()
        if isinstance(trailers, list):
            for trailer in trailers:
                atom = self._apply_trailer(atom, trailer)
        return atom

    def visitAtom(self, ctx: CyParser.AtomContext) -> HirExpression:
        """分派原子表达式的具体语法形态。"""

        return self.visitChildren(ctx)

    def visitNameExpr(self, ctx: CyParser.NameExprContext) -> HirNameRef:
        """构造名称引用表达式。"""

        return HirNameRef(name=ctx.NAME().getText())

    def visitLitExpr(self, ctx: CyParser.LitExprContext) -> HirLiteral:
        """构造字面量表达式。"""

        return self.visitLiteral(ctx.literal())

    def visitParenExpr(self, ctx: CyParser.ParenExprContext) -> HirExpression:
        """返回括号包裹的内部表达式。"""

        return self.visit(ctx.expr())

    def visitSelfExpr(self, ctx: CyParser.SelfExprContext) -> HirNameRef:
        """构造 ``self`` 名称引用。"""

        del ctx
        return HirNameRef(name="self")

    def visitListLitExpr(self, ctx: CyParser.ListLitExprContext) -> HirListLiteral:
        """构造列表字面量表达式。"""

        return self.visitList_literal(ctx.list_literal())

    def visitTupleLitExpr(
        self,
        ctx: CyParser.TupleLitExprContext,
    ) -> HirTupleLiteral:
        """构造元组字面量表达式。"""

        return self.visitTuple_literal(ctx.tuple_literal())

    def visitDictLitExpr(self, ctx: CyParser.DictLitExprContext) -> HirDictLiteral:
        """构造字典字面量表达式。"""

        if ctx.dict_literal():
            exprs = self._expr_list(ctx.dict_literal())
            entries = []
            for i in range(0, len(exprs), 2):
                if i + 1 < len(exprs):
                    entries.append((self.visit(exprs[i]), self.visit(exprs[i + 1])))
            return HirDictLiteral(entries=entries)
        return HirDictLiteral(entries=[])

    def visitSetLitExpr(self, ctx: CyParser.SetLitExprContext) -> HirSetLiteral:
        """构造集合字面量表达式。"""

        if ctx.set_literal():
            elements = [self.visit(e) for e in self._expr_list(ctx.set_literal())]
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

    def visitLambdaExpr(self, ctx: CyParser.LambdaExprContext) -> HirNameRef:
        """构造 lambda 并返回其合成函数名称引用。"""

        return self._visit_lambda(ctx.lambda_expr())

    def _visit_lambda(self, ctx: CyParser.Lambda_exprContext) -> HirNameRef:
        params = []
        if ctx.lambda_params():
            for pc in ctx.lambda_params().lambda_param():
                name = pc.NAME().getText() if pc.NAME() else "x"
                type_ann = None
                if pc.type_expr():
                    type_ann = self._visit_type(pc.type_expr())
                params.append(HirParam(name=name, type_annotation=type_ann))

        body_expr = (
            self.visit(ctx.expr()) if ctx.expr() else HirLiteral(value=0, kind="int")
        )
        func_name = f"{self._lambda_prefix}_{self._lambda_counter}"
        self._lambda_counter += 1
        func = HirFunction(
            name=func_name,
            params=params,
            return_type=None,
            body=[HirReturn(value=body_expr)],
            is_template=False,
        )
        func.is_lambda_function = True

        self._lambdas.append(func)
        return HirNameRef(name=func_name)

    def visitLambda_expr(self, ctx: CyParser.Lambda_exprContext) -> HirNameRef:
        """处理 grammar 中的 lambda 子规则。"""

        return self._visit_lambda(ctx)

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
        size = "..."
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
        call = HirGenericClassConsExpr(
            class_name=ctx.NAME().getText(),
            type_args=[self._visit_type(t) for t in type_exprs],
            args=args,
            kwargs=kwargs,
            kw_unpack_args=arglist.kw_unpack_args,
        )
        return call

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
            type_args=[self._visit_type(t) for t in type_exprs],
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
                members=[self._visit_type(t) for t in type_exprs]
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

        s = ctx.STRING().getText()
        if s.startswith(('"', "'")):
            s = s[1:-1]
        return HirHasattr(obj=self.visit(ctx.expr()), name=s)

    def visitSliceConsExpr(self, ctx: CyParser.SliceConsExprContext) -> HirSlice:
        """构造显式 ``slice(...)`` 值。"""

        arglist = self._visit_arglist(ctx.arglist())
        args, kwargs = arglist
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
        if ttype == "CallTrailerContext":
            return self._make_call(obj, self._visit_arglist(trailer.arglist()))
        if ttype == "DerefTrailerContext":
            return HirCall(callee=obj, args=[])
        if ttype == "SubscriptTrailerContext":
            sl = trailer.subscript_list()
            if sl and self._is_slice_subscript(sl):
                return self._build_slice(obj, sl)
            if sl:
                return HirSubscript(obj=obj, index=self._first_subscript_expr(sl))
        if ttype == "AttrTrailerContext":
            return HirAttr(obj=obj, name=trailer.NAME().getText())
        return obj

    def _visit_arglist(
        self,
        ctx: CyParser.ArglistContext | None,
    ) -> HirArgList:
        if not ctx:
            return HirArgList()
        args = []
        kwargs = {}
        kw_unpack_args = []
        arguments = ctx.argument()
        if not isinstance(arguments, list):
            arguments = [arguments]
        for arg in arguments:
            if type(arg).__name__ == "KeywordArgumentContext":
                kwargs[arg.NAME().getText()] = self.visit(arg.expr())
            elif type(arg).__name__ == "KwStarArgumentContext":
                kw_unpack_args.append(HirKwStarArg(value=self.visit(arg.expr())))
            elif type(arg).__name__ == "StarArgumentContext":
                args.append(HirStarArg(value=self.visit(arg.expr())))
            else:
                args.append(self.visit(arg.expr()))
        return HirArgList(args=args, kwargs=kwargs, kw_unpack_args=kw_unpack_args)

    def _make_call(
        self,
        callee: HirExpression,
        arglist: HirArgList,
    ) -> HirCall:
        args, kwargs = arglist
        return HirCall(
            callee=callee,
            args=args,
            kwargs=kwargs,
            kw_unpack_args=arglist.kw_unpack_args,
        )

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
        parts = [None, None, None]
        part_idx = 0
        for child in sl.getChildren():
            text = child.getText()
            if text == ":":
                part_idx += 1
                continue
            if part_idx < len(parts):
                parts[part_idx] = self.visit(child)
        start, stop, step = parts
        return HirSubscript(obj=obj, index=HirSlice(start=start, stop=stop, step=step))

    def visitAssignment(self, ctx: CyParser.AssignmentContext) -> HirAssign:
        """构造普通或解构赋值。"""

        value = self.visit(ctx.expr())
        targets = [self._target_to_expr(t) for t in ctx.target_list().target()]
        if len(targets) > 1:
            return HirAssign(target=HirTupleLiteral(elements=targets), value=value)
        return HirAssign(target=targets[0], value=value)

    def visitTyped_assignment(
        self,
        ctx: CyParser.Typed_assignmentContext,
    ) -> HirAssign:
        """构造携带显式目标类型的赋值。"""

        target = self._target_to_expr(ctx.typed_target())
        value = self.visit(ctx.expr())
        target.declared_target_type = self._visit_type(ctx.type_expr())
        assign = HirAssign(target=target, value=value)
        return assign

    def _target_to_expr(self, target: CyParser.TargetContext) -> HirExpression:
        if target.primary():
            return self.visit(target.primary())
        if target.subscript():
            sub = target.subscript()
            obj = self.visit(sub.primary())
            sl = sub.subscript_list()
            if sl and self._is_slice_subscript(sl):
                return self._build_slice(obj, sl)
            return HirSubscript(obj=obj, index=self._first_subscript_expr(sl))
        if target.attr_access():
            return self._target_attr_to_expr(target.attr_access())
        if target.deref_expr():
            deref_target = self.visit(target.deref_expr().primary())
            return HirCall(callee=deref_target, args=[])
        if target.NAME():
            return HirNameRef(name=target.NAME().getText())
        raise NotImplementedError(f"unsupported assignment target: {target.getText()}")

    def _target_attr_to_expr(
        self,
        attr: CyParser.Attr_accessContext,
    ) -> HirAttr:
        if attr.SELF():
            obj_name = "self"
        else:
            names = attr.NAME()
            obj_name = (
                names.getText()
                if not isinstance(names, list)
                else (names[0].getText() if isinstance(names, list) else "?")
            )
        field_token = attr.NAME()
        if isinstance(field_token, list):
            field_name = field_token[-1].getText() if len(field_token) > 0 else "?"
        else:
            field_name = field_token.getText() if field_token else "?"
        return HirAttr(obj=HirNameRef(name=obj_name), name=field_name)

    def _first_subscript_expr(
        self,
        sl: CyParser.Subscript_listContext,
    ) -> HirExpression:
        exprs = sl.expr()
        if isinstance(exprs, list) and exprs:
            return self.visit(exprs[0])
        if exprs:
            return self.visit(exprs)
        return HirLiteral(value=0, kind="int")
