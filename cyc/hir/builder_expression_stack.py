"""Explicit heap-allocated work-stack trampoline for HIR expression construction."""

from __future__ import annotations

from typing import cast

from antlr4 import ParserRuleContext

from cyc.grammar.antlr.CyParser import CyParser
from cyc.hir.builder_atom_frames import (
    ArrayConsExprFrame,
    GenericClassConsFrame,
    IsinstanceExprFrame,
    NewExprFrame,
    SingleOperandAtomFrame,
)
from cyc.hir.builder_expression_frames import (
    BinOpChainFrame,
    ContainerLiteralFrame,
    ExponentFrame,
    ExpressionFrameHost,
    ExpressionWorkFrame,
    LambdaExprFrame,
    PassthroughSpanFrame,
    PrimaryTrailersFrame,
    TernaryExprFrame,
    UnaryOpFrame,
)
from cyc.hir.builder_expression_unwrap import (
    HirArgList,
    IncrementalArglistState,
    attach_expression_spans,
    expr_contexts,
    many_contexts,
    node_text,
    required_context,
    unwrap_passthrough_expression,
)
from cyc.hir.nodes import (
    HirDictLiteral,
    HirExpression,
    HirGenericClassTypeObjectExpr,
    HirListLiteral,
    HirLiteral,
    HirNameRef,
    HirParam,
    HirRefType,
    HirSetLiteral,
    HirTupleLiteral,
    HirVariantType,
)
from cyc.hir.source_location import (
    attach_name_span_from_terminal,
    attach_span_from_context,
)

__all__: list[str] = [
    "evaluate_arglist",
    "evaluate_expression",
]


def evaluate_arglist(
    host: ExpressionFrameHost,
    ctx: CyParser.ArglistContext | None,
) -> HirArgList:
    """Evaluate a call or decorator argument list in O(1) Python stack depth."""

    if ctx is None:
        return HirArgList()
    state = IncrementalArglistState(ctx)
    while True:
        next_ctx = state.next_argument_context()
        if next_ctx is None:
            return state.result
        state.accept_evaluated_argument(evaluate_expression(host, next_ctx))


def evaluate_expression(
    host: ExpressionFrameHost,
    root_ctx: ParserRuleContext,
) -> HirExpression:
    """Build an HIR expression tree iteratively using an explicit heap work stack.

    Args:
        host: Builder host providing type parsing, literal parsing, and lambda registration.
        root_ctx: Root ANTLR expression or sub-expression rule context.

    Returns:
        Constructed `HirExpression` with identical node shapes and `SourceSpan`s to
        recursive visitor traversal.
    """

    # Step 1: Maintain an explicit heap stack of suspended parent expression frames.
    stack: list[ExpressionWorkFrame] = []
    current_ctx: ParserRuleContext | None = root_ctx
    completed_value: HirExpression | None = None

    while True:
        # Step 2: Descend into the active CST node, unwrapping single-child precedence
        # wrappers iteratively until hitting a leaf or pushing a compound work frame.
        if current_ctx is not None:
            started = _start_expression_node(host, current_ctx)
            if isinstance(started, HirExpression):
                completed_value = started
                current_ctx = None
            else:
                frame, first_child_ctx = started
                stack.append(frame)
                current_ctx = first_child_ctx
                continue

        # Step 3: Deliver the completed child expression to the top waiting frame;
        # either continue with its next sibling CST or pop and propagate upward.
        value = required_context(completed_value, "evaluated expression")
        if not stack:
            return value
        top_frame = stack[-1]
        step = top_frame.accept_child(host, value)
        if isinstance(step, HirExpression):
            _ = stack.pop()
            completed_value = step
            current_ctx = None
        else:
            completed_value = None
            current_ctx = step


def _try_evaluate_leaf_atom(
    host: ExpressionFrameHost,
    ctx: ParserRuleContext,
    fallback_ctx: ParserRuleContext | None,
) -> HirExpression | None:
    if isinstance(ctx, CyParser.NameExprContext):
        ref = HirNameRef(name=node_text(ctx.NAME()))
        _ = attach_name_span_from_terminal(ref, ctx.NAME())
        return attach_expression_spans(ref, ctx, fallback_ctx)
    if isinstance(ctx, CyParser.SelfExprContext):
        ref = HirNameRef(name="self")
        _ = attach_name_span_from_terminal(ref, ctx.SELF())
        return attach_expression_spans(ref, ctx, fallback_ctx)
    if isinstance(ctx, CyParser.LitExprContext):
        lit_ctx = required_context(ctx.literal(), "literal expression")
        return attach_expression_spans(host.visitLiteral(lit_ctx), ctx, fallback_ctx)
    if isinstance(ctx, CyParser.LiteralContext):
        return attach_expression_spans(host.visitLiteral(ctx), ctx, fallback_ctx)
    if isinstance(ctx, CyParser.GenericClassTypeObjectExprContext):
        type_exprs = many_contexts(ctx.type_expr())
        node = HirGenericClassTypeObjectExpr(
            class_name=node_text(required_context(ctx.NAME(), "constructor name")),
            type_args=[host.build_type(type_expr) for type_expr in type_exprs],
        )
        return attach_expression_spans(node, ctx, fallback_ctx)
    return None


def _start_expression_node(
    host: ExpressionFrameHost,
    raw_ctx: ParserRuleContext,
) -> tuple[ExpressionWorkFrame, ParserRuleContext] | HirExpression:
    unwrapped = unwrap_passthrough_expression(raw_ctx)
    ctx = unwrapped.context
    fb = unwrapped.fallback_span_context

    leaf = _try_evaluate_leaf_atom(host, ctx, fb)
    if leaf is not None:
        return leaf

    if isinstance(ctx, CyParser.PrimaryContext):
        return _start_primary_context(host, ctx, fb)

    precedence = _try_start_precedence_context(host, ctx, fb)
    if precedence is not None:
        return precedence

    container = _try_start_container_or_lambda(host, ctx, fb)
    if container is not None:
        return container

    special_atom = _try_start_special_atom(host, ctx, fb)
    if special_atom is not None:
        return special_atom

    fallback_node = host.visitChildren(ctx)
    if isinstance(fallback_node, HirExpression):
        return attach_expression_spans(fallback_node, ctx, fb)
    raise ValueError(f"unsupported expression context: {type(ctx).__name__}")


def _start_primary_context(
    host: ExpressionFrameHost,
    ctx: CyParser.PrimaryContext,
    fb: ParserRuleContext | None,
) -> tuple[ExpressionWorkFrame, ParserRuleContext] | HirExpression:
    atom_ctx = required_context(ctx.atom(), "atom")
    trailers = many_contexts(ctx.trailer())
    if not trailers:
        return PassthroughSpanFrame(ctx, fb), atom_ctx
    frame = PrimaryTrailersFrame(ctx, fb, trailers)
    atom_unwrapped = unwrap_passthrough_expression(atom_ctx)
    fast_atom = _try_evaluate_leaf_atom(
        host,
        atom_unwrapped.context,
        atom_unwrapped.fallback_span_context,
    )
    if fast_atom is not None:
        frame.current_obj = fast_atom
        step = frame.advance_trailers()
        if isinstance(step, HirExpression):
            return step
        return frame, step
    return frame, atom_ctx


def _try_start_precedence_context(
    host: ExpressionFrameHost,
    ctx: ParserRuleContext,
    fb: ParserRuleContext | None,
) -> tuple[ExpressionWorkFrame, ParserRuleContext] | HirExpression | None:
    if isinstance(ctx, CyParser.TernaryContext):
        or_exprs = many_contexts(ctx.or_expr())
        else_tern = ctx.ternary()
        if len(or_exprs) >= 2 and else_tern is not None:
            return TernaryExprFrame(ctx, fb, or_exprs[1], else_tern), or_exprs[0]
        if or_exprs:
            return PassthroughSpanFrame(ctx, fb), or_exprs[0]
        return attach_expression_spans(
            cast(HirExpression, host.visitChildren(ctx)),
            ctx,
            fb,
        )
    if isinstance(ctx, CyParser.Or_exprContext):
        return _start_binop_chain(
            ctx,
            fb,
            many_contexts(ctx.and_expr()),
            ("or",) * max(0, len(many_contexts(ctx.and_expr())) - 1),
        )
    if isinstance(ctx, CyParser.And_exprContext):
        return _start_binop_chain(
            ctx,
            fb,
            many_contexts(ctx.not_expr()),
            ("and",) * max(0, len(many_contexts(ctx.not_expr())) - 1),
        )
    if isinstance(ctx, CyParser.ComparisonContext):
        return _start_binop_chain(
            ctx,
            fb,
            many_contexts(ctx.bitwise()),
            tuple(node_text(op) for op in many_contexts(ctx.comp_op())),
        )
    if isinstance(ctx, CyParser.BitwiseContext):
        return _start_binop_chain(
            ctx,
            fb,
            many_contexts(ctx.arith()),
            tuple(node_text(op) for op in many_contexts(ctx.bit_op())),
        )
    if isinstance(ctx, CyParser.ArithContext):
        return _start_binop_chain(
            ctx,
            fb,
            many_contexts(ctx.term()),
            tuple(node_text(op) for op in many_contexts(ctx.add_op())),
        )
    if isinstance(ctx, CyParser.TermContext):
        return _start_binop_chain(
            ctx,
            fb,
            many_contexts(ctx.unary()),
            tuple(node_text(op) for op in many_contexts(ctx.mul_op())),
        )
    if isinstance(ctx, CyParser.Not_exprContext):
        if ctx.NOT() is not None:
            operand = required_context(ctx.not_expr(), "not operand")
            return UnaryOpFrame(ctx, fb, "not", fold_signed_literal=False), operand
        return PassthroughSpanFrame(ctx, fb), required_context(
            ctx.comparison(),
            "comparison",
        )
    if isinstance(ctx, CyParser.UnaryContext):
        if ctx.unary_op() is not None:
            op = node_text(ctx.unary_op())
            operand = required_context(ctx.unary(), "unary operand")
            return UnaryOpFrame(ctx, fb, op, fold_signed_literal=True), operand
        return PassthroughSpanFrame(ctx, fb), required_context(
            ctx.exponent(),
            "exponent",
        )
    if isinstance(ctx, CyParser.ExponentContext):
        base_ctx = required_context(ctx.primary(), "exponent base")
        exp_ctx = ctx.exponent()
        if exp_ctx is not None:
            return ExponentFrame(ctx, fb, exp_ctx), base_ctx
        return PassthroughSpanFrame(ctx, fb), base_ctx
    return None


def _start_binop_chain(
    ctx: ParserRuleContext,
    fb: ParserRuleContext | None,
    operands: tuple[ParserRuleContext, ...],
    ops: tuple[str, ...],
) -> tuple[ExpressionWorkFrame, ParserRuleContext]:
    first = required_context(operands[0] if operands else None, "binary expression")
    if not ops:
        return PassthroughSpanFrame(ctx, fb), first
    return BinOpChainFrame(ctx, fb, ops, operands[1 : len(ops) + 1]), first


def _try_start_container_or_lambda(
    host: ExpressionFrameHost,
    ctx: ParserRuleContext,
    fb: ParserRuleContext | None,
) -> tuple[ExpressionWorkFrame, ParserRuleContext] | HirExpression | None:
    if isinstance(ctx, (CyParser.ListLitExprContext, CyParser.List_literalContext)):
        list_ctx = (
            required_context(ctx.list_literal(), "list literal")
            if isinstance(ctx, CyParser.ListLitExprContext)
            else ctx
        )
        elems = tuple(expr_contexts(list_ctx))
        if not elems:
            return attach_expression_spans(HirListLiteral(elements=[]), list_ctx, fb)
        return ContainerLiteralFrame("list", list_ctx, fb, elems), elems[0]
    if isinstance(ctx, (CyParser.TupleLitExprContext, CyParser.Tuple_literalContext)):
        tuple_ctx = (
            required_context(ctx.tuple_literal(), "tuple literal")
            if isinstance(ctx, CyParser.TupleLitExprContext)
            else ctx
        )
        elems = tuple(expr_contexts(tuple_ctx))
        if not elems:
            return attach_expression_spans(HirTupleLiteral(elements=[]), tuple_ctx, fb)
        return ContainerLiteralFrame("tuple", tuple_ctx, fb, elems), elems[0]
    if isinstance(ctx, CyParser.DictLitExprContext):
        dict_ctx = ctx.dict_literal()
        raw_elems = expr_contexts(dict_ctx) if dict_ctx is not None else []
        elems = tuple(raw_elems[: (len(raw_elems) // 2) * 2])
        if not elems:
            return attach_expression_spans(HirDictLiteral(entries=[]), ctx, fb)
        return ContainerLiteralFrame("dict", ctx, fb, elems), elems[0]
    if isinstance(ctx, CyParser.SetLitExprContext):
        set_ctx = ctx.set_literal()
        elems = tuple(expr_contexts(set_ctx)) if set_ctx is not None else ()
        if not elems:
            return attach_expression_spans(HirSetLiteral(elements=[]), ctx, fb)
        return ContainerLiteralFrame("set", ctx, fb, elems), elems[0]
    if isinstance(ctx, (CyParser.LambdaExprContext, CyParser.Lambda_exprContext)):
        lambda_ctx = (
            required_context(ctx.lambda_expr(), "lambda expression")
            if isinstance(ctx, CyParser.LambdaExprContext)
            else ctx
        )
        params = _build_lambda_params(host, lambda_ctx)
        body_ctx = lambda_ctx.expr()
        if body_ctx is None:
            ref = host.register_lambda_function(
                params,
                HirLiteral(value=0, kind="int"),
                lambda_ctx,
            )
            return attach_expression_spans(ref, lambda_ctx, fb)
        return LambdaExprFrame(lambda_ctx, fb, params), body_ctx
    return None


def _build_lambda_params(
    host: ExpressionFrameHost,
    ctx: CyParser.Lambda_exprContext,
) -> list[HirParam]:
    params: list[HirParam] = []
    params_ctx = ctx.lambda_params()
    if params_ctx is None:
        return params
    for pc in many_contexts(params_ctx.lambda_param()):
        name = node_text(pc.NAME()) if pc.NAME() is not None else "x"
        type_ann = None
        literal_list_only = False
        if pc.type_expr() is not None:
            type_ann, literal_list_only = host.build_param_type(pc.type_expr())
        param = HirParam(
            name=name,
            type_annotation=type_ann,
            literal_list_only=literal_list_only,
        )
        _ = attach_name_span_from_terminal(param, pc.NAME())
        params.append(attach_span_from_context(param, pc))
    return params


def _try_start_special_atom(
    host: ExpressionFrameHost,
    ctx: ParserRuleContext,
    fb: ParserRuleContext | None,
) -> tuple[ExpressionWorkFrame, ParserRuleContext] | HirExpression | None:
    if isinstance(ctx, CyParser.RefExprContext):
        return SingleOperandAtomFrame("ref", ctx, fb), required_context(
            ctx.expr(),
            "reference expression operand",
        )
    if isinstance(ctx, CyParser.CrefExprContext):
        return SingleOperandAtomFrame("cref", ctx, fb), required_context(
            ctx.expr(),
            "reference expression operand",
        )
    if isinstance(ctx, CyParser.VrefExprContext):
        target_type = host.build_type(ctx.type_expr())
        return SingleOperandAtomFrame(
            "vref",
            ctx,
            fb,
            target_type=target_type,
        ), required_context(ctx.expr(), "reference expression operand")
    if isinstance(ctx, CyParser.UnsafeCastExprContext):
        target_type = HirRefType(inner=host.build_type(ctx.type_expr()))
        return SingleOperandAtomFrame(
            "unsafe_cast",
            ctx,
            fb,
            target_type=target_type,
        ), required_context(ctx.expr(), "reference expression operand")
    if isinstance(ctx, CyParser.VariantConsExprContext):
        variant_type = HirVariantType(
            members=[host.build_type(t) for t in many_contexts(ctx.type_expr())],
        )
        return SingleOperandAtomFrame(
            "variant",
            ctx,
            fb,
            target_type=variant_type,
        ), required_context(ctx.expr(), "constructor expression operand")
    if isinstance(ctx, CyParser.IsinstanceExprContext):
        return IsinstanceExprFrame(ctx, fb), required_context(
            ctx.expr(),
            "constructor expression operand",
        )
    if isinstance(ctx, CyParser.TypeExprContext):
        return SingleOperandAtomFrame("type_query", ctx, fb), required_context(
            ctx.expr(),
            "constructor expression operand",
        )
    if isinstance(ctx, CyParser.HasattrExprContext):
        token = ctx.STRING()
        if token is None:
            raise ValueError("hasattr expression is missing its string name")
        text = node_text(token)
        if text.startswith(('"', "'")):
            text = text[1:-1]
        return SingleOperandAtomFrame(
            "hasattr",
            ctx,
            fb,
            attr_name=text,
        ), required_context(ctx.expr(), "constructor expression operand")
    if isinstance(ctx, CyParser.NewExprContext):
        arglist_state = IncrementalArglistState(ctx.arglist())
        new_frame = NewExprFrame(ctx, fb, arglist_state)
        first_arg = arglist_state.next_argument_context()
        if first_arg is not None:
            return new_frame, first_arg
        placement_ctx = ctx.expr()
        if placement_ctx is not None:
            new_frame.awaiting_placement = True
            return new_frame, placement_ctx
        return new_frame.finalize(host, placement=None)
    if isinstance(ctx, CyParser.ArrayConsExprContext):
        arglist_state = IncrementalArglistState(ctx.arglist())
        array_frame = ArrayConsExprFrame(ctx, fb, arglist_state)
        first_arg = arglist_state.next_argument_context()
        if first_arg is not None:
            return array_frame, first_arg
        after = array_frame.after_arglist(host)
        if isinstance(after, HirExpression):
            return after
        return array_frame, after
    if isinstance(ctx, CyParser.GenericClassConsExprContext):
        class_name = node_text(required_context(ctx.NAME(), "constructor name"))
        arglist_state = IncrementalArglistState(ctx.arglist())
        cons_frame = GenericClassConsFrame(ctx, fb, class_name, arglist_state)
        first_arg = arglist_state.next_argument_context()
        if first_arg is not None:
            return cons_frame, first_arg
        return cons_frame.finalize(host)
    return None
