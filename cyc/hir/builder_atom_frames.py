"""Heap-allocated work-stack frames for atom, reference, cast, and constructor expressions."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal, cast, override

from antlr4 import ParserRuleContext

from cyc.grammar.antlr.CyParser import CyParser
from cyc.hir.builder_expression_frames import ExpressionFrameHost
from cyc.hir.builder_expression_unwrap import (
    IncrementalArglistState,
    attach_expression_spans,
    many_contexts,
    reject_kw_unpack,
    required_context,
)
from cyc.hir.nodes import (
    HirArrayConsExpr,
    HirCrefExpr,
    HirExpression,
    HirGenericClassConsExpr,
    HirHasattr,
    HirIsinstance,
    HirListLiteral,
    HirNewExpr,
    HirRefExpr,
    HirType,
    HirTypeExpr,
    HirUnsafeCastExpr,
    HirVariantConsExpr,
    HirVariantType,
    HirVrefExpr,
)

__all__: list[str] = [
    "ArrayConsExprFrame",
    "GenericClassConsFrame",
    "IsinstanceExprFrame",
    "NewExprFrame",
    "SingleOperandAtomFrame",
]


@dataclass(slots=True)
class SingleOperandAtomFrame:
    """Build single-operand reference, cast, variant, or runtime query expressions."""

    kind: Literal["ref", "cref", "vref", "unsafe_cast", "variant", "type_query", "hasattr"]
    source_ctx: ParserRuleContext
    fallback_ctx: ParserRuleContext | None
    target_type: HirType | None = None
    attr_name: str = ""

    def accept_child(
        self,
        _host: ExpressionFrameHost,
        value: HirExpression,
    ) -> ParserRuleContext | HirExpression:
        """Construct the target HIR node around the evaluated operand."""

        if self.kind == "ref":
            node: HirExpression = HirRefExpr(target=value)
        elif self.kind == "cref":
            node = HirCrefExpr(target=value)
        elif self.kind == "vref":
            node = HirVrefExpr(
                target_type=required_context(self.target_type, "vref type"),
                target=value,
            )
        elif self.kind == "unsafe_cast":
            node = HirUnsafeCastExpr(
                target_type=required_context(self.target_type, "unsafe_cast type"),
                value=value,
            )
        elif self.kind == "variant":
            variant_type = cast(
                HirVariantType,
                required_context(self.target_type, "variant type"),
            )
            node = HirVariantConsExpr(variant_type=variant_type, value=value)
        elif self.kind == "type_query":
            node = HirTypeExpr(expr=value)
        else:
            node = HirHasattr(obj=value, name=self.attr_name)
        return attach_expression_spans(node, self.source_ctx, self.fallback_ctx)


@dataclass(slots=True)
class IsinstanceExprFrame:
    """Build `HirIsinstance`, visiting `type_expr` after `expr` to match evaluation order."""

    source_ctx: CyParser.IsinstanceExprContext
    fallback_ctx: ParserRuleContext | None

    def accept_child(
        self,
        host: ExpressionFrameHost,
        value: HirExpression,
    ) -> ParserRuleContext | HirExpression:
        """Resolve target type annotation and construct `HirIsinstance`."""

        node = HirIsinstance(expr=value, type=host.build_type(self.source_ctx.type_expr()))
        return attach_expression_spans(node, self.source_ctx, self.fallback_ctx)


@dataclass(slots=True)
class NewExprFrame:
    """Evaluate `new (placement)? Type(args...)` arguments and optional placement."""

    source_ctx: CyParser.NewExprContext
    fallback_ctx: ParserRuleContext | None
    arglist_state: IncrementalArglistState
    awaiting_placement: bool = False

    def accept_child(
        self,
        host: ExpressionFrameHost,
        value: HirExpression,
    ) -> ParserRuleContext | HirExpression:
        """Consume argument expressions first, then optional placement expression."""

        if not self.awaiting_placement:
            self.arglist_state.accept_evaluated_argument(value)
            next_arg = self.arglist_state.next_argument_context()
            if next_arg is not None:
                return next_arg
            placement_ctx = self.source_ctx.expr()
            if placement_ctx is not None:
                self.awaiting_placement = True
                return placement_ctx
            return self.finalize(host, placement=None)
        return self.finalize(host, placement=value)

    def finalize(
        self,
        host: ExpressionFrameHost,
        *,
        placement: HirExpression | None,
    ) -> HirExpression:
        """Build `HirNewExpr` once arguments and placement are ready."""

        arglist = self.arglist_state.result
        node = HirNewExpr(
            target_type=host.build_type(self.source_ctx.type_expr()),
            args=arglist.args,
            kwargs=arglist.kwargs,
            kw_unpack_args=cast(list[HirExpression], arglist.kw_unpack_args),
            placement=placement,
        )
        return attach_expression_spans(node, self.source_ctx, self.fallback_ctx)


@dataclass(slots=True)
class ArrayConsExprFrame:
    """Evaluate `array[T, size?](args?)` arguments and optional size expression."""

    source_ctx: CyParser.ArrayConsExprContext
    fallback_ctx: ParserRuleContext | None
    arglist_state: IncrementalArglistState
    awaiting_size: bool = False
    elements: list[HirExpression] = field(default_factory=list)

    def accept_child(
        self,
        host: ExpressionFrameHost,
        value: HirExpression,
    ) -> ParserRuleContext | HirExpression:
        """Consume argument list first, validate literal list shape, then optional size."""

        if not self.awaiting_size:
            self.arglist_state.accept_evaluated_argument(value)
            next_arg = self.arglist_state.next_argument_context()
            if next_arg is not None:
                return next_arg
            return self.after_arglist(host)
        return self.finalize(host, size=value)

    def after_arglist(
        self,
        host: ExpressionFrameHost,
    ) -> ParserRuleContext | HirExpression:
        """Validate evaluated array constructor arguments and check for size expression."""

        arglist = self.arglist_state.result
        reject_kw_unpack(arglist, "array constructor")
        if arglist.kwargs:
            raise NotImplementedError(
                "array constructor keyword arguments are not supported"
            )
        if len(arglist.args) == 1 and isinstance(arglist.args[0], HirListLiteral):
            self.elements = arglist.args[0].elements
        elif len(arglist.args) != 0:
            raise NotImplementedError(
                "array constructors currently require a single list literal argument"
            )
        size_ctx = self.source_ctx.expr()
        if size_ctx is not None:
            self.awaiting_size = True
            return size_ctx
        return self.finalize(host, size="...")

    def finalize(
        self,
        host: ExpressionFrameHost,
        *,
        size: HirExpression | str,
    ) -> HirExpression:
        """Build `HirArrayConsExpr` with validated elements and size."""

        node = HirArrayConsExpr(
            element_type=host.build_type(self.source_ctx.type_expr()),
            size=size,
            elements=self.elements,
            default_initialized=len(self.arglist_state.result.args) == 0,
        )
        return attach_expression_spans(node, self.source_ctx, self.fallback_ctx)


@dataclass(slots=True)
class GenericClassConsFrame:
    """Evaluate `ClassName[T, ...](args...)` arguments on the work stack."""

    source_ctx: CyParser.GenericClassConsExprContext
    fallback_ctx: ParserRuleContext | None
    class_name: str
    arglist_state: IncrementalArglistState

    @override
    def __repr__(self) -> str:
        return f"GenericClassConsFrame({self.class_name})"

    def accept_child(
        self,
        host: ExpressionFrameHost,
        value: HirExpression,
    ) -> ParserRuleContext | HirExpression:
        """Consume arguments in source order and finalize `HirGenericClassConsExpr`."""

        self.arglist_state.accept_evaluated_argument(value)
        next_arg = self.arglist_state.next_argument_context()
        if next_arg is not None:
            return next_arg
        return self.finalize(host)

    def finalize(self, host: ExpressionFrameHost) -> HirExpression:
        """Build `HirGenericClassConsExpr` after all arguments are evaluated."""

        arglist = self.arglist_state.result
        type_exprs = many_contexts(self.source_ctx.type_expr())
        node = HirGenericClassConsExpr(
            class_name=self.class_name,
            type_args=[host.build_type(type_expr) for type_expr in type_exprs],
            args=arglist.args,
            kwargs=arglist.kwargs,
            kw_unpack_args=arglist.kw_unpack_args,
        )
        return attach_expression_spans(node, self.source_ctx, self.fallback_ctx)
