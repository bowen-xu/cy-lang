"""Expression parsing helpers for the HIR builder."""

from __future__ import annotations

from cyc.grammar.antlr.CyParser import CyParser
from cyc.hir.nodes import (
    HirArrayConsExpr,
    HirAssign,
    HirAttr,
    HirBinOp,
    HirCall,
    HirCrefExpr,
    HirDictLiteral,
    HirFunction,
    HirGenericClassConsExpr,
    HirHasattr,
    HirIsinstance,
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


class ExpressionBuilderMixin:
    """Build HIR expression nodes from ANTLR expression contexts."""

    def visitExpr(self, ctx: CyParser.ExprContext):
        t = ctx.ternary()
        return self.visit(t) if t else None

    def visitTernary(self, ctx: CyParser.TernaryContext):
        or_exprs = ctx.or_expr() if hasattr(ctx, "or_expr") else []
        if not isinstance(or_exprs, list):
            or_exprs = [or_exprs]
        else_tern = ctx.ternary() if hasattr(ctx, "ternary") else None
        if len(or_exprs) >= 2 and else_tern is not None:
            true_val = self.visit(or_exprs[0])
            cond = self.visit(or_exprs[1])
            false_val = self.visit(else_tern)
            return HirTernary(cond=cond, true_val=true_val, false_val=false_val)
        if or_exprs:
            return self.visit(or_exprs[0])
        return self.visitChildren(ctx)

    def visitOr_expr(self, ctx: CyParser.Or_exprContext):
        return self._fold_left_binops(ctx.and_expr(), "or")

    def visitAnd_expr(self, ctx: CyParser.And_exprContext):
        return self._fold_left_binops(ctx.not_expr(), "and")

    def visitNot_expr(self, ctx: CyParser.Not_exprContext):
        if ctx.NOT() is not None:
            return HirUnaryOp(op="not", operand=self.visit(ctx.not_expr()))
        return self.visit(ctx.comparison())

    def visitComparison(self, ctx: CyParser.ComparisonContext):
        return self._fold_context_ops(ctx.bitwise(), ctx.comp_op())

    def visitBitwise(self, ctx: CyParser.BitwiseContext):
        return self._fold_context_ops(ctx.arith(), ctx.bit_op())

    def visitArith(self, ctx: CyParser.ArithContext):
        return self._fold_context_ops(ctx.term(), ctx.add_op())

    def visitTerm(self, ctx: CyParser.TermContext):
        return self._fold_context_ops(ctx.unary(), ctx.mul_op())

    def _fold_left_binops(self, exprs, op: str):
        result = self.visit(exprs[0])
        for i in range(1, len(exprs)):
            result = HirBinOp(op=op, left=result, right=self.visit(exprs[i]))
        return result

    def _fold_context_ops(self, exprs, ops):
        result = self.visit(exprs[0])
        if isinstance(ops, list):
            for i, op_ctx in enumerate(ops):
                result = HirBinOp(
                    op=op_ctx.getText(),
                    left=result,
                    right=self.visit(exprs[i + 1]),
                )
        return result

    def visitUnary(self, ctx: CyParser.UnaryContext):
        if ctx.unary_op():
            op = ctx.unary_op().getText()
            operand = self.visit(ctx.unary())
            if op in ("+", "-") and isinstance(operand, HirLiteral) and operand.kind in ("int", "float"):
                return HirLiteral(
                    value=operand.value if op == "+" else -operand.value,
                    kind=operand.kind,
                )
            return HirUnaryOp(op=op, operand=operand)
        return self.visit(ctx.exponent())

    def visitExponent(self, ctx: CyParser.ExponentContext):
        base = self.visit(ctx.primary())
        if ctx.exponent():
            exp = self.visit(ctx.exponent())
            return HirBinOp(op="**", left=base, right=exp)
        return base

    def visitPrimary(self, ctx: CyParser.PrimaryContext):
        atom = self.visit(ctx.atom())
        trailers = ctx.trailer()
        if isinstance(trailers, list):
            for trailer in trailers:
                atom = self._apply_trailer(atom, trailer)
        return atom

    def visitAtom(self, ctx: CyParser.AtomContext):
        return self.visitChildren(ctx)

    def visitNameExpr(self, ctx):
        return HirNameRef(name=ctx.NAME().getText())

    def visitLitExpr(self, ctx):
        return self.visitLiteral(ctx.literal())

    def visitParenExpr(self, ctx):
        return self.visit(ctx.expr())

    def visitSelfExpr(self, ctx):
        return HirNameRef(name="self")

    def visitListLitExpr(self, ctx):
        return self.visitList_literal(ctx.list_literal())

    def visitTupleLitExpr(self, ctx):
        return self.visitTuple_literal(ctx.tuple_literal())

    def visitDictLitExpr(self, ctx):
        if ctx.dict_literal():
            exprs = self._expr_list(ctx.dict_literal())
            entries = []
            for i in range(0, len(exprs), 2):
                if i + 1 < len(exprs):
                    entries.append((self.visit(exprs[i]), self.visit(exprs[i + 1])))
            return HirDictLiteral(entries=entries)
        return HirDictLiteral(entries=[])

    def visitSetLitExpr(self, ctx):
        if ctx.set_literal():
            elements = [self.visit(e) for e in self._expr_list(ctx.set_literal())]
            return HirSetLiteral(elements=elements)
        return HirSetLiteral(elements=[])

    def visitEmptySetConsExpr(self, ctx):
        expr = HirSetLiteral(elements=[])
        expr.resolved_type = HirSetType(inner=self._visit_type(ctx.type_expr()))
        return expr

    def visitRefExpr(self, ctx):
        return HirRefExpr(target=self.visit(ctx.expr()))

    def visitCrefExpr(self, ctx):
        return HirCrefExpr(target=self.visit(ctx.expr()))

    def visitVrefExpr(self, ctx):
        return HirVrefExpr(
            target_type=self._visit_type(ctx.type_expr()),
            target=self.visit(ctx.expr()),
        )

    def visitUnsafeCastExpr(self, ctx):
        return HirUnsafeCastExpr(
            target_type=HirRefType(inner=self._visit_type(ctx.type_expr())),
            value=self.visit(ctx.expr()),
        )

    def visitLambdaExpr(self, ctx):
        return self._visit_lambda(ctx.lambda_expr())

    def _visit_lambda(self, ctx):
        params = []
        if ctx.lambda_params():
            for pc in ctx.lambda_params().lambda_param():
                name = pc.NAME().getText() if hasattr(pc, "NAME") and pc.NAME() else "x"
                type_ann = None
                if hasattr(pc, "type_expr") and pc.type_expr():
                    type_ann = self._visit_type(pc.type_expr())
                params.append(HirParam(name=name, type_annotation=type_ann))

        body_expr = self.visit(ctx.expr()) if ctx.expr() else HirLiteral(value=0, kind="int")
        func_name = f"{self._lambda_prefix}_{self._lambda_counter}"
        self._lambda_counter += 1
        func = HirFunction(
            name=func_name,
            params=params,
            return_type=None,
            body=[HirReturn(value=body_expr)],
            is_template=False,
        )
        func._lambda_function = True

        if not hasattr(self, "_lambdas"):
            self._lambdas = []
        self._lambdas.append(func)
        return HirNameRef(name=func_name)

    def visitLambda_expr(self, ctx):
        return self._visit_lambda(ctx)

    def visitNewExpr(self, ctx):
        args, kwargs = self._visit_arglist(ctx.arglist())
        placement = self.visit(ctx.expr()) if ctx.expr() else None
        return HirNewExpr(
            target_type=self._visit_type(ctx.type_expr()),
            args=args,
            kwargs=kwargs,
            placement=placement,
        )

    def visitArrayConsExpr(self, ctx):
        args, kwargs = self._visit_arglist(ctx.arglist())
        if kwargs:
            raise NotImplementedError("array constructor keyword arguments are not supported")
        elements = []
        if len(args) == 1 and isinstance(args[0], HirListLiteral):
            elements = args[0].elements
        elif len(args) != 0:
            raise NotImplementedError("array constructors currently require a single list literal argument")
        size = "..."
        if ctx.expr():
            size = self.visit(ctx.expr())
        return HirArrayConsExpr(
            element_type=self._visit_type(ctx.type_expr()),
            size=size,
            elements=elements,
            default_initialized=len(args) == 0,
        )

    def visitGenericClassConsExpr(self, ctx):
        args, kwargs = self._visit_arglist(ctx.arglist())
        type_exprs = ctx.type_expr()
        if not isinstance(type_exprs, list):
            type_exprs = [type_exprs]
        return HirGenericClassConsExpr(
            class_name=ctx.NAME().getText(),
            type_args=[self._visit_type(t) for t in type_exprs],
            args=args,
            kwargs=kwargs,
        )

    def visitVariantConsExpr(self, ctx):
        type_exprs = ctx.type_expr()
        if not isinstance(type_exprs, list):
            type_exprs = [type_exprs]
        return HirVariantConsExpr(
            variant_type=HirVariantType(members=[self._visit_type(t) for t in type_exprs]),
            value=self.visit(ctx.expr()),
        )

    def visitIsinstanceExpr(self, ctx):
        return HirIsinstance(
            expr=self.visit(ctx.expr()),
            type=self._visit_type(ctx.type_expr()),
        )

    def visitTypeExpr(self, ctx):
        return HirTypeExpr(expr=self.visit(ctx.expr()))

    def visitHasattrExpr(self, ctx):
        s = ctx.STRING().getText()
        if s.startswith('"') or s.startswith("'"):
            s = s[1:-1]
        return HirHasattr(obj=self.visit(ctx.expr()), name=s)

    def _apply_trailer(self, obj, trailer):
        ttype = type(trailer).__name__
        if ttype == "CallTrailerContext":
            args, kwargs = self._visit_arglist(trailer.arglist())
            return HirCall(callee=obj, args=args, kwargs=kwargs)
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

    def _visit_arglist(self, ctx):
        if not ctx:
            return [], {}
        args = []
        kwargs = {}
        arguments = ctx.argument() if hasattr(ctx, "argument") else []
        if not isinstance(arguments, list):
            arguments = [arguments]
        for arg in arguments:
            if type(arg).__name__ == "KeywordArgumentContext":
                kwargs[arg.NAME().getText()] = self.visit(arg.expr())
            else:
                args.append(self.visit(arg.expr()))
        return args, kwargs

    def _is_slice_subscript(self, sl) -> bool:
        text = sl.getText() if hasattr(sl, "getText") else ""
        return ":" in text

    def _build_slice(self, obj, sl):
        parts = [None, None, None]
        part_idx = 0
        for child in sl.getChildren():
            text = child.getText() if hasattr(child, "getText") else ""
            if text == ":":
                part_idx += 1
                continue
            if part_idx < len(parts):
                parts[part_idx] = self.visit(child)
        start, stop, step = parts
        return HirSubscript(obj=obj, index=HirSlice(start=start, stop=stop, step=step))

    def visitAssignment(self, ctx: CyParser.AssignmentContext):
        value = self.visit(ctx.expr())
        targets = [self._target_to_expr(t) for t in ctx.target_list().target()]
        if len(targets) > 1:
            return HirAssign(target=HirTupleLiteral(elements=targets), value=value)
        return HirAssign(target=targets[0], value=value)

    def _target_to_expr(self, target):
        if hasattr(target, "subscript") and target.subscript():
            sub = target.subscript()
            obj = self.visit(sub.primary())
            sl = sub.subscript_list()
            if sl and self._is_slice_subscript(sl):
                return self._build_slice(obj, sl)
            return HirSubscript(obj=obj, index=self._first_subscript_expr(sl))
        if hasattr(target, "attr_access") and target.attr_access():
            return self._target_attr_to_expr(target.attr_access())
        if hasattr(target, "deref_expr") and target.deref_expr():
            deref_target = self.visit(target.deref_expr().primary())
            return HirCall(callee=deref_target, args=[])
        if hasattr(target, "NAME") and target.NAME():
            return HirNameRef(name=target.NAME().getText())
        raise NotImplementedError(f"unsupported assignment target: {target.getText()}")

    def _target_attr_to_expr(self, attr):
        if attr.SELF():
            obj_name = "self"
        else:
            names = attr.NAME()
            obj_name = names.getText() if hasattr(names, "getText") else (names[0].getText() if isinstance(names, list) else "?")
        field_token = attr.NAME()
        if isinstance(field_token, list):
            field_name = field_token[-1].getText() if len(field_token) > 0 else "?"
        else:
            field_name = field_token.getText() if field_token else "?"
        return HirAttr(obj=HirNameRef(name=obj_name), name=field_name)

    def _first_subscript_expr(self, sl):
        exprs = sl.expr() if hasattr(sl, "expr") else []
        if isinstance(exprs, list) and exprs:
            return self.visit(exprs[0])
        if exprs:
            return self.visit(exprs)
        return HirLiteral(value=0, kind="int")
