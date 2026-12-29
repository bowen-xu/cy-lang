"""Heap-allocated work-stack frames for precedence, trailer, container, and lambda expressions."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal, Protocol, cast

from antlr4 import ParserRuleContext

from cyc.grammar.antlr.CyParser import CyParser
from cyc.hir.builder_expression_unwrap import (
    IncrementalArglistState,
    attach_expression_spans,
    expr_contexts,
    make_hir_call,
    node_text,
    required_context,
)
from cyc.hir.nodes import (
    HirAttr,
    HirBinOp,
    HirCall,
    HirDictLiteral,
    HirExpression,
    HirListLiteral,
    HirLiteral,
    HirNameRef,
    HirNode,
    HirParam,
    HirSetLiteral,
    HirSlice,
    HirSubscript,
    HirTernary,
    HirTupleLiteral,
    HirType,
    HirUnaryOp,
)
from cyc.hir.source_location import (
    SourceSpan,
    attach_name_span_from_terminal,
    span_between,
    span_from_antlr_context,
)

__all__: list[str] = [
    "BinOpChainFrame",
    "ContainerLiteralFrame",
    "ExponentFrame",
    "ExpressionFrameHost",
    "ExpressionWorkFrame",
    "LambdaExprFrame",
    "PassthroughSpanFrame",
    "PrimaryTrailersFrame",
    "TernaryExprFrame",
    "UnaryOpFrame",
    "collect_slice_part_contexts",
]


class ExpressionFrameHost(Protocol):
    """Declare public builder operations required by expression work-stack frames."""

    def build_type(self, ctx: object) -> HirType:
        """Convert a type-expression CST into an HIR type."""

        ...

    def build_param_type(
        self,
        ctx: CyParser.Type_exprContext | None,
    ) -> tuple[HirType, bool]:
        """Convert a callable parameter type CST into an HIR type and ilist flag."""

        ...

    def visitLiteral(self, ctx: CyParser.LiteralContext) -> HirLiteral:
        """Build a primitive literal HIR node."""

        ...

    def visitChildren(self, node: ParserRuleContext) -> HirNode | None:
        """Fallback visitor traversal for partial or recovery CST nodes."""

        ...

    def register_lambda_function(
        self,
        params: list[HirParam],
        body_expr: HirExpression,
        lambda_ctx: CyParser.Lambda_exprContext,
    ) -> HirNameRef:
        """Register a synthesized lambda function and return its HirNameRef."""

        ...


class ExpressionWorkFrame(Protocol):
    """Protocol implemented by every frame on the iterative expression work stack."""

    def accept_child(
        self,
        host: ExpressionFrameHost,
        value: HirExpression,
        /,
    ) -> ParserRuleContext | HirExpression:
        """Consume an evaluated child expression and return next child CST or final HIR."""

        ...


@dataclass(slots=True)
class PassthroughSpanFrame:
    """Attach fallback outer span after evaluating a degenerate single-branch rule."""

    source_ctx: ParserRuleContext
    fallback_ctx: ParserRuleContext | None

    def accept_child(
        self,
        _host: ExpressionFrameHost,
        value: HirExpression,
    ) -> ParserRuleContext | HirExpression:
        """Attach source and fallback spans without altering the expression node."""

        return attach_expression_spans(value, self.source_ctx, self.fallback_ctx)


@dataclass(slots=True)
class TernaryExprFrame:
    """Evaluate `true_val if cond else false_val` in source order."""

    source_ctx: ParserRuleContext
    fallback_ctx: ParserRuleContext | None
    cond_ctx: ParserRuleContext
    false_ctx: ParserRuleContext
    true_val: HirExpression | None = None
    cond_val: HirExpression | None = None

    def accept_child(
        self,
        _host: ExpressionFrameHost,
        value: HirExpression,
    ) -> ParserRuleContext | HirExpression:
        """Step through true branch, condition, and false branch."""

        if self.true_val is None:
            self.true_val = value
            return self.cond_ctx
        if self.cond_val is None:
            self.cond_val = value
            return self.false_ctx
        node = HirTernary(
            cond=self.cond_val,
            true_val=self.true_val,
            false_val=value,
        )
        return attach_expression_spans(node, self.source_ctx, self.fallback_ctx)


@dataclass(slots=True)
class BinOpChainFrame:
    """Fold left-associative binary operator chains in source order."""

    source_ctx: ParserRuleContext
    fallback_ctx: ParserRuleContext | None
    ops: tuple[str, ...]
    right_contexts: tuple[ParserRuleContext, ...]
    index: int = 0
    accum: HirExpression | None = None

    def accept_child(
        self,
        _host: ExpressionFrameHost,
        value: HirExpression,
    ) -> ParserRuleContext | HirExpression:
        """Fold each right operand into `HirBinOp` and attach outer span at completion."""

        if self.accum is None:
            self.accum = value
        else:
            op = self.ops[self.index]
            self.index += 1
            self.accum = HirBinOp(op=op, left=self.accum, right=value)
        if self.index < len(self.ops):
            return self.right_contexts[self.index]
        return attach_expression_spans(self.accum, self.source_ctx, self.fallback_ctx)


@dataclass(slots=True)
class UnaryOpFrame:
    """Construct unary prefix operations and fold signed numeric literals."""

    source_ctx: ParserRuleContext
    fallback_ctx: ParserRuleContext | None
    op: str
    fold_signed_literal: bool

    def accept_child(
        self,
        _host: ExpressionFrameHost,
        value: HirExpression,
    ) -> ParserRuleContext | HirExpression:
        """Build `HirUnaryOp` or folded signed `HirLiteral`."""

        if (
            self.fold_signed_literal
            and self.op in ("+", "-")
            and isinstance(value, HirLiteral)
            and value.kind in ("int", "float")
        ):
            numeric_value = cast(int | float, value.value)
            folded = HirLiteral(
                value=numeric_value if self.op == "+" else -numeric_value,
                kind=value.kind,
            )
            return attach_expression_spans(folded, self.source_ctx, self.fallback_ctx)
        node = HirUnaryOp(op=self.op, operand=value)
        return attach_expression_spans(node, self.source_ctx, self.fallback_ctx)


@dataclass(slots=True)
class ExponentFrame:
    """Evaluate right-associative `base ** exp`."""

    source_ctx: ParserRuleContext
    fallback_ctx: ParserRuleContext | None
    exp_ctx: ParserRuleContext
    base_val: HirExpression | None = None

    def accept_child(
        self,
        _host: ExpressionFrameHost,
        value: HirExpression,
    ) -> ParserRuleContext | HirExpression:
        """Capture base operand first, then exponent operand."""

        if self.base_val is None:
            self.base_val = value
            return self.exp_ctx
        node = HirBinOp(op="**", left=self.base_val, right=value)
        return attach_expression_spans(node, self.source_ctx, self.fallback_ctx)


def collect_slice_part_contexts(
    sl: CyParser.Subscript_listContext,
) -> list[tuple[int, ParserRuleContext]]:
    """Return `(part_index, expr_ctx)` pairs for explicit slice bounds in `a:b:c`."""

    slot_contexts: list[tuple[int, ParserRuleContext]] = []
    part_idx = 0
    for child in sl.getChildren():
        if node_text(child) == ":":
            part_idx += 1
            continue
        if part_idx < 3:
            slot_contexts.append((part_idx, cast(ParserRuleContext, child)))
    return slot_contexts


@dataclass(slots=True)
class PrimaryTrailersFrame:
    """Apply postfix call, deref, subscript, slice, and attribute trailers iteratively."""

    source_ctx: ParserRuleContext
    fallback_ctx: ParserRuleContext | None
    trailers: tuple[CyParser.TrailerContext, ...]
    trailer_index: int = 0
    current_obj: HirExpression | None = None
    active_call: tuple[SourceSpan | None, IncrementalArglistState] | None = None
    active_slice: (
        tuple[
            SourceSpan | None,
            list[HirExpression | None],
            list[tuple[int, ParserRuleContext]],
            int,
        ]
        | None
    ) = None
    active_index_span: tuple[bool, SourceSpan | None] | None = None

    def accept_child(
        self,
        _host: ExpressionFrameHost,
        value: HirExpression,
    ) -> ParserRuleContext | HirExpression:
        """Consume atom or trailer sub-expression and advance remaining trailers."""

        if self.current_obj is None:
            self.current_obj = value
            return self.advance_trailers()
        if self.active_call is not None:
            combined_span, arglist_state = self.active_call
            arglist_state.accept_evaluated_argument(value)
            next_arg = arglist_state.next_argument_context()
            if next_arg is not None:
                return next_arg
            call_node = make_hir_call(self.current_obj, arglist_state.result)
            call_node.provenance.span = combined_span
            self.current_obj = call_node
            self.active_call = None
            self.trailer_index += 1
            return self.advance_trailers()
        if self.active_slice is not None:
            combined_span, parts, slot_contexts, cursor = self.active_slice
            parts[slot_contexts[cursor][0]] = value
            next_cursor = cursor + 1
            if next_cursor < len(slot_contexts):
                self.active_slice = (combined_span, parts, slot_contexts, next_cursor)
                return slot_contexts[next_cursor][1]
            slice_sub = HirSubscript(
                obj=self.current_obj,
                index=HirSlice(start=parts[0], stop=parts[1], step=parts[2]),
            )
            slice_sub.provenance.span = combined_span
            self.current_obj = slice_sub
            self.active_slice = None
            self.trailer_index += 1
            return self.advance_trailers()
        if self.active_index_span is not None:
            _, combined_span = self.active_index_span
            sub_node = HirSubscript(obj=self.current_obj, index=value)
            sub_node.provenance.span = combined_span
            self.current_obj = sub_node
            self.active_index_span = None
            self.trailer_index += 1
            return self.advance_trailers()
        return attach_expression_spans(self.current_obj, self.source_ctx, self.fallback_ctx)

    def advance_trailers(self) -> ParserRuleContext | HirExpression:
        """Process synchronous trailers and pause only when a trailer needs an expression."""

        obj = required_context(self.current_obj, "primary atom")
        while self.trailer_index < len(self.trailers):
            trailer = self.trailers[self.trailer_index]
            combined_span = span_between(
                obj.provenance.span,
                span_from_antlr_context(trailer),
            )
            if isinstance(trailer, CyParser.AttrTrailerContext):
                attr_node = HirAttr(obj=obj, name=node_text(trailer.NAME()))
                _ = attach_name_span_from_terminal(attr_node, trailer.NAME())
                attr_node.provenance.span = combined_span
                obj = attr_node
            elif isinstance(trailer, CyParser.DerefTrailerContext):
                deref_node = HirCall(callee=obj, args=[])
                deref_node.provenance.span = combined_span
                obj = deref_node
            elif isinstance(trailer, CyParser.CallTrailerContext):
                arglist_state = IncrementalArglistState(trailer.arglist())
                first_arg = arglist_state.next_argument_context()
                if first_arg is not None:
                    self.active_call = (combined_span, arglist_state)
                    return first_arg
                call_node = make_hir_call(obj, arglist_state.result)
                call_node.provenance.span = combined_span
                obj = call_node
            elif isinstance(trailer, CyParser.SubscriptTrailerContext):
                sl = trailer.subscript_list()
                if sl is not None and ":" in sl.getText():
                    slot_contexts = collect_slice_part_contexts(sl)
                    if slot_contexts:
                        self.active_slice = (
                            combined_span,
                            [None, None, None],
                            slot_contexts,
                            0,
                        )
                        return slot_contexts[0][1]
                    slice_sub = HirSubscript(obj=obj, index=HirSlice())
                    slice_sub.provenance.span = combined_span
                    obj = slice_sub
                elif sl is not None:
                    expr_nodes = expr_contexts(sl)
                    if expr_nodes:
                        self.active_index_span = (True, combined_span)
                        return expr_nodes[0]
                    sub_node = HirSubscript(obj=obj, index=HirLiteral(value=0, kind="int"))
                    sub_node.provenance.span = combined_span
                    obj = sub_node
            self.current_obj = obj
            self.trailer_index += 1
        return attach_expression_spans(obj, self.source_ctx, self.fallback_ctx)


@dataclass(slots=True)
class ContainerLiteralFrame:
    """Evaluate elements of list, tuple, set, or dict literals sequentially."""

    kind: Literal["list", "tuple", "set", "dict"]
    source_ctx: ParserRuleContext
    fallback_ctx: ParserRuleContext | None
    element_contexts: tuple[ParserRuleContext, ...]
    values: list[HirExpression] = field(default_factory=list)

    def accept_child(
        self,
        _host: ExpressionFrameHost,
        value: HirExpression,
    ) -> ParserRuleContext | HirExpression:
        """Append evaluated element and finalize container once all elements complete."""

        self.values.append(value)
        if len(self.values) < len(self.element_contexts):
            return self.element_contexts[len(self.values)]
        if self.kind == "list":
            node: HirExpression = HirListLiteral(elements=self.values)
        elif self.kind == "tuple":
            node = HirTupleLiteral(elements=self.values)
        elif self.kind == "set":
            node = HirSetLiteral(elements=self.values)
        else:
            entries = [
                (self.values[i], self.values[i + 1])
                for i in range(0, len(self.values), 2)
            ]
            node = HirDictLiteral(entries=entries)
        return attach_expression_spans(node, self.source_ctx, self.fallback_ctx)


@dataclass(slots=True)
class LambdaExprFrame:
    """Finalize a lambda helper function after its body expression is evaluated."""

    lambda_ctx: CyParser.Lambda_exprContext
    fallback_ctx: ParserRuleContext | None
    params: list[HirParam]

    def accept_child(
        self,
        host: ExpressionFrameHost,
        value: HirExpression,
        /,
    ) -> ParserRuleContext | HirExpression:
        """Register the lambda helper in post-order so nested lambdas number identically."""

        ref = host.register_lambda_function(self.params, value, self.lambda_ctx)
        return attach_expression_spans(ref, self.lambda_ctx, self.fallback_ctx)
