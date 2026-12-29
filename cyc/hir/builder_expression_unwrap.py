"""Iterative precedence-chain unwrapping and shared CST helpers for HIR expressions."""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass, field
from typing import Final, Literal, Protocol, TypeVar, cast

from antlr4 import ParserRuleContext

from cyc.grammar.antlr.CyParser import CyParser
from cyc.hir.builder_errors import DuplicateKeywordArgumentError
from cyc.hir.nodes import (
    HirCall,
    HirCallSourceEntry,
    HirExpression,
    HirKwStarArg,
    HirStarArg,
)
from cyc.hir.source_location import attach_span_from_context

__all__: list[str] = [
    "HirArgList",
    "IncrementalArglistState",
    "UnwrappedExpression",
    "attach_expression_spans",
    "expr_contexts",
    "make_hir_call",
    "many_contexts",
    "node_text",
    "optional_node_text",
    "reject_kw_unpack",
    "required_context",
    "unwrap_passthrough_expression",
]

_T = TypeVar("_T")


class _TextNode(Protocol):
    def getText(self) -> str:
        """Return parser-node source text."""

        ...


class _ExpressionListContext(Protocol):
    def expr(self) -> ParserRuleContext | list[ParserRuleContext] | None:
        """Return child expression contexts of a grammar rule."""

        ...


class _ArgumentNode(Protocol):
    def expr(self) -> ParserRuleContext | None:
        """Return an argument expression context."""

        ...


@dataclass
class HirArgList:
    """Store evaluated call arguments across positional, keyword, and unpack forms."""

    args: list[HirExpression] = field(default_factory=list)
    kwargs: dict[str, HirExpression] = field(default_factory=dict)
    kw_unpack_args: list[HirKwStarArg] = field(default_factory=list)
    source_entries: list[HirCallSourceEntry] = field(default_factory=list)

    def __iter__(
        self,
    ) -> Iterator[list[HirExpression] | dict[str, HirExpression]]:
        """Yield positional args and keyword dict for two-element unpacking."""

        yield self.args
        yield self.kwargs


@dataclass(frozen=True, slots=True)
class UnwrappedExpression:
    """Hold the non-passthrough CST node and an optional outer fallback span context."""

    context: ParserRuleContext
    fallback_span_context: ParserRuleContext | None = None


# Map each precedence rule to the sole child rule type present when the rule has no
# operator or prefix/postfix token at that precedence level. Checking both
# `getChildCount() == 1` and the exact child context class guarantees that unary
# prefix operators (`not x`, `-x`, `+x`, `~x`), postfix trailers, binary/ternary
# operators, and partial error-recovery nodes are never misclassified as pass-throughs.
_EXPECTED_SINGLE_CHILD_TYPE: Final[
    dict[type[ParserRuleContext], type[ParserRuleContext]]
] = {
    CyParser.ExprContext: CyParser.TernaryContext,
    CyParser.TernaryContext: CyParser.Or_exprContext,
    CyParser.Or_exprContext: CyParser.And_exprContext,
    CyParser.And_exprContext: CyParser.Not_exprContext,
    CyParser.Not_exprContext: CyParser.ComparisonContext,
    CyParser.ComparisonContext: CyParser.BitwiseContext,
    CyParser.BitwiseContext: CyParser.ArithContext,
    CyParser.ArithContext: CyParser.TermContext,
    CyParser.TermContext: CyParser.UnaryContext,
    CyParser.UnaryContext: CyParser.ExponentContext,
    CyParser.ExponentContext: CyParser.PrimaryContext,
    CyParser.PrimaryContext: CyParser.AtomContext,
}


def many_contexts(value: _T | list[_T] | None) -> tuple[_T, ...]:
    """Normalize ANTLR single-or-list accessors to an immutable tuple."""

    if value is None:
        return ()
    if isinstance(value, list):
        return tuple(cast(list[_T], value))
    return (value,)


def required_context(ctx: _T | None, context_label: str) -> _T:
    """Return a grammar-required context or raise a descriptive ValueError."""

    if ctx is None:
        raise ValueError(f"{context_label} is missing")
    return ctx


def node_text(node: object | None) -> str:
    """Read parser text through a narrow generated-node protocol boundary."""

    if node is None:
        raise ValueError("required parser token is missing")
    return cast(_TextNode, node).getText()


def optional_node_text(node: object | None) -> str | None:
    """Read parser text when a node is present, or return None."""

    return None if node is None else cast(_TextNode, node).getText()


def expr_contexts(ctx: ParserRuleContext) -> list[ParserRuleContext]:
    """Return the list of child `expr()` contexts on an ANTLR rule context."""

    try:
        raw = cast(_ExpressionListContext, cast(object, ctx)).expr()
    except AttributeError:
        return []
    if raw is None:
        return []
    return raw if isinstance(raw, list) else [raw]


def attach_expression_spans(
    node: HirExpression,
    primary_ctx: ParserRuleContext,
    fallback_ctx: ParserRuleContext | None = None,
) -> HirExpression:
    """Attach primary and optional outer-parenthesis fallback source spans."""

    _ = attach_span_from_context(node, primary_ctx)
    if fallback_ctx is not None:
        _ = attach_span_from_context(node, fallback_ctx)
    return node


def make_hir_call(callee: HirExpression, arglist: HirArgList) -> HirCall:
    """Build a HirCall from an evaluated callee and argument list."""

    return HirCall(
        callee=callee,
        args=arglist.args,
        kwargs=arglist.kwargs,
        kw_unpack_args=arglist.kw_unpack_args,
        source_entries=list(arglist.source_entries),
    )


def reject_kw_unpack(arglist: HirArgList, context: str) -> None:
    """Raise ValueError if `**kwargs` unpacking is present where disallowed."""

    if arglist.kw_unpack_args:
        raise ValueError(f"{context} does not accept ** keyword unpacking")


class IncrementalArglistState:
    """Incrementally request argument CSTs and assemble a HirArgList in source order."""

    def __init__(self, ctx: CyParser.ArglistContext | None) -> None:
        self._arguments: tuple[CyParser.ArgumentContext, ...] = (
            many_contexts(ctx.argument()) if ctx is not None else ()
        )
        self._index: int = 0
        self._pending_kind: Literal["pos", "star", "kw", "kwstar"] = "pos"
        self._pending_keyword: str | None = None
        self.result: HirArgList = HirArgList()

    def next_argument_context(self) -> ParserRuleContext | None:
        """Advance to the next argument and return its expression CST, or None if complete."""

        if self._index >= len(self._arguments):
            return None
        arg = self._arguments[self._index]
        self._index += 1
        if isinstance(arg, CyParser.KeywordArgumentContext):
            name = node_text(arg.NAME())
            if name in self.result.kwargs:
                raise DuplicateKeywordArgumentError(
                    f"Keyword argument {name} passed multiple times"
                )
            self._pending_kind = "kw"
            self._pending_keyword = name
            return required_context(arg.expr(), "keyword argument")
        if isinstance(arg, CyParser.KwStarArgumentContext):
            self._pending_kind = "kwstar"
            self._pending_keyword = None
            return required_context(arg.expr(), "keyword unpack")
        if isinstance(arg, CyParser.StarArgumentContext):
            self._pending_kind = "star"
            self._pending_keyword = None
            return required_context(arg.expr(), "star argument")
        self._pending_kind = "pos"
        self._pending_keyword = None
        plain_arg = cast(_ArgumentNode, cast(object, arg))
        return required_context(plain_arg.expr(), "argument")

    def accept_evaluated_argument(self, value: HirExpression) -> None:
        """Record the evaluated HIR expression for the most recently requested argument."""

        if self._pending_kind == "kw":
            keyword = required_context(self._pending_keyword, "keyword name")
            self.result.kwargs[keyword] = value
            self.result.source_entries.append(
                HirCallSourceEntry(kind="kw", expr=value, keyword=keyword)
            )
            return
        if self._pending_kind == "kwstar":
            self.result.kw_unpack_args.append(HirKwStarArg(value=value))
            self.result.source_entries.append(
                HirCallSourceEntry(kind="kwstar", expr=value)
            )
            return
        if self._pending_kind == "star":
            self.result.args.append(HirStarArg(value=value))
            self.result.source_entries.append(
                HirCallSourceEntry(kind="star", expr=value)
            )
            return
        self.result.args.append(value)
        self.result.source_entries.append(
            HirCallSourceEntry(kind="pos", expr=value)
        )


def unwrap_passthrough_expression(root: ParserRuleContext) -> UnwrappedExpression:
    """Unwind single-child precedence and parenthesized pass-through wrappers iteratively.

    In `Cy.g4`, every leaf atom traverses 12 grammar wrapper rules (`expr` through
    `primary` -> `atom`). Unwinding single-child wrappers in a tight loop avoids all
    Python visitor dispatch frames while preserving the exact innermost syntax span
    (inner expressions attach their own span before any enclosing `ParenExprContext`,
    while `fallback_span_context` preserves outer fallback behavior if a synthetic
    inner context carries no tokens).

    Args:
        root: Starting expression or sub-expression CST context.

    Returns:
        The first non-passthrough CST context and an optional fallback span context.
    """

    current = root
    fallback_span_ctx: ParserRuleContext | None = None
    while True:
        expected_child_type = _EXPECTED_SINGLE_CHILD_TYPE.get(type(current))
        if expected_child_type is not None and current.getChildCount() == 1:
            child = cast(object, current.getChild(0))
            if isinstance(child, expected_child_type):
                current = child
                continue
        if isinstance(current, CyParser.ParenExprContext):
            inner_expr = current.expr()
            if inner_expr is not None:
                fallback_span_ctx = current
                current = inner_expr
                continue
        return UnwrappedExpression(
            context=current,
            fallback_span_context=fallback_span_ctx,
        )
