"""Immutable source locations, spans, and column-encoding conversion models shared by HIR and the backend."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Final, Protocol, cast, runtime_checkable

__all__: list[str] = [
    "SYNTHETIC_SOURCE_SPAN",
    "SourcePosition",
    "SourceSpan",
    "attach_name_span_from_terminal",
    "attach_span_from_context",
    "span_between",
    "span_from_antlr_context",
    "span_from_antlr_terminal",
    "span_from_antlr_tokens",
    "unicode_column_to_utf8_byte_column_1based",
    "unicode_column_to_utf16_offset",
    "utf16_offset_to_unicode_column",
]


@runtime_checkable
class _AntlrTokenLike(Protocol):
    """Declare the minimal line, column, and text interface for an ANTLR Token."""

    line: int
    column: int
    text: str | None


@runtime_checkable
class _AntlrTerminalLike(Protocol):
    """Declare the minimal symbol access interface for an ANTLR TerminalNode."""

    def getSymbol(self) -> _AntlrTokenLike | None:
        """Return the underlying lexical Token wrapped by the terminal node."""

        ...


@runtime_checkable
class _AntlrContextLike(Protocol):
    """Declare the start and stop Token interface for an ANTLR ParserRuleContext."""

    start: _AntlrTokenLike | None
    stop: _AntlrTokenLike | None


@runtime_checkable
class _ProvenanceCarrier(Protocol):
    """Declare the minimal interface for nodes with provenance.span / name_span fields."""

    @property
    def provenance(self) -> _SpanMutator:
        """Return the node provenance metadata object."""

        ...


class _SpanMutator(Protocol):
    """Declare updatable span fields on provenance."""

    span: SourceSpan | None
    name_span: SourceSpan | None


@dataclass(frozen=True, order=True, slots=True)
class SourcePosition:
    """Represent a single source location (1-based line number, 0-based Unicode code point column)."""

    line: int
    column: int


@dataclass(frozen=True, slots=True)
class SourceSpan:
    """Represent a half-open source span ``[start, end)`` or a compiler-synthesized marker."""

    start: SourcePosition
    end: SourcePosition
    is_synthetic: bool = False

    def contains(self, line: int, column: int) -> bool:
        """Check whether the given location (1-based line, 0-based column) falls within this span.

        Allows an exact match at the start point for zero-width spans (``start == end``).

        Args:
            line: 1-based line number.
            column: 0-based Unicode code point column.

        Returns:
            ``True`` if the location lies within the span.
        """
        if self.is_synthetic:
            return False
        probe = SourcePosition(line=line, column=column)
        if self.start == self.end:
            return probe == self.start
        return self.start <= probe < self.end

    def size_key(self) -> tuple[int, int]:
        """Return the span key used to compare precision of nested spans (line delta, end-line column delta)."""
        line_delta = max(0, self.end.line - self.start.line)
        if line_delta == 0:
            col_delta = max(0, self.end.column - self.start.column)
        else:
            col_delta = max(0, self.end.column)
        return (line_delta, col_delta)


SYNTHETIC_SOURCE_SPAN: Final[SourceSpan] = SourceSpan(
    start=SourcePosition(line=0, column=0),
    end=SourcePosition(line=0, column=0),
    is_synthetic=True,
)


def _token_end_position(token: _AntlrTokenLike) -> SourcePosition:
    """Compute the half-open location immediately after the end of a single ANTLR Token."""
    raw_text = token.text or ""
    if not raw_text or token.line <= 0 or token.column < 0:
        return SourcePosition(line=max(1, token.line), column=max(0, token.column))
    if "\n" not in raw_text:
        return SourcePosition(line=token.line, column=token.column + len(raw_text))
    segments = raw_text.split("\n")
    end_line = token.line + len(segments) - 1
    end_col = len(segments[-1].rstrip("\r"))
    return SourcePosition(line=end_line, column=end_col)


def span_from_antlr_tokens(
    start_token: object | None,
    stop_token: object | None = None,
) -> SourceSpan | None:
    """Build a source span from start and stop ANTLR Tokens.

    Args:
        start_token: Start lexical Token.
        stop_token: Stop lexical Token; falls back to start_token if omitted or earlier than start.

    Returns:
        A valid source span, or ``None`` if start_token is missing or has no valid line number.
    """
    if not isinstance(start_token, _AntlrTokenLike):
        return None
    if start_token.line <= 0 or start_token.column < 0:
        return None
    start_pos = SourcePosition(line=start_token.line, column=start_token.column)
    effective_stop = (
        stop_token if isinstance(stop_token, _AntlrTokenLike) else start_token
    )
    if effective_stop.line <= 0 or effective_stop.column < 0:
        end_pos = _token_end_position(start_token)
    else:
        candidate_end = _token_end_position(effective_stop)
        end_pos = (
            candidate_end if candidate_end >= start_pos else _token_end_position(start_token)
        )
    return SourceSpan(start=start_pos, end=end_pos)


def span_from_antlr_terminal(terminal: object | None) -> SourceSpan | None:
    """Extract a source span from an ANTLR TerminalNode or a direct Token.

    Args:
        terminal: ANTLR ``TerminalNode`` or ``Token``; may be a list, from which the first item is taken.

    Returns:
        The corresponding source span, or ``None`` if unavailable.
    """
    candidate = terminal
    if isinstance(candidate, list):
        items = cast(list[object], candidate)
        if not items:
            return None
        candidate = items[0]
    if isinstance(candidate, _AntlrTerminalLike):
        symbol = candidate.getSymbol()
        return span_from_antlr_tokens(symbol, symbol)
    if isinstance(candidate, _AntlrTokenLike):
        return span_from_antlr_tokens(candidate, candidate)
    return None


def span_from_antlr_context(ctx: object | None) -> SourceSpan | None:
    """Extract a source span covering the start and stop Tokens from an ANTLR ParserRuleContext.

    Args:
        ctx: ANTLR parser rule context.

    Returns:
        The source span for the rule node, or ``None`` if unavailable.
    """
    if not isinstance(ctx, _AntlrContextLike):
        return None
    return span_from_antlr_tokens(ctx.start, ctx.stop)


def span_between(
    start_span: SourceSpan | None,
    end_span: SourceSpan | None,
) -> SourceSpan | None:
    """Merge two endpoint spans for constructing postfix chained expressions.

    Args:
        start_span: Span of the left starting subexpression.
        end_span: Span of the right trailing syntax unit.

    Returns:
        The merged span covering from the left start to the right end.
    """
    if start_span is None:
        return end_span
    if end_span is None:
        return start_span
    if start_span.is_synthetic or end_span.is_synthetic:
        return end_span
    end_pos = end_span.end if end_span.end >= start_span.start else start_span.end
    return SourceSpan(start=start_span.start, end=end_pos)


def attach_span_from_context[NodeT](
    node: NodeT,
    ctx: object | None,
    *,
    overwrite: bool = False,
) -> NodeT:
    """Attach the source span of a syntax context to an HIR node if it does not already have one.

    Args:
        node: Target HIR node.
        ctx: Source ANTLR parser rule context.
        overwrite: Whether to force overwriting an existing span.

    Returns:
        The target node unchanged for chaining.
    """
    if not isinstance(node, _ProvenanceCarrier):
        return node
    if node.provenance.span is not None and not overwrite:
        return node
    span = span_from_antlr_context(ctx)
    if span is not None:
        node.provenance.span = span
    return node


def attach_name_span_from_terminal[NodeT](
    node: NodeT,
    terminal: object | None,
) -> NodeT:
    """Attach the exact span of an identifier Token to the HIR node's ``provenance.name_span``.

    Args:
        node: Target declaration or attribute HIR node.
        terminal: ANTLR TerminalNode or Token for the identifier.

    Returns:
        The target node unchanged for chaining.
    """
    if not isinstance(node, _ProvenanceCarrier):
        return node
    span = span_from_antlr_terminal(terminal)
    if span is not None:
        node.provenance.name_span = span
    return node


def unicode_column_to_utf16_offset(line_text: str, column: int) -> int:
    """Convert a 0-based Unicode code point column within a line to a 0-based UTF-16 offset for LSP/DAP.

    Args:
        line_text: Single-line source string without line breaks.
        column: 0-based Unicode code point column.

    Returns:
        0-based UTF-16 code unit offset.
    """
    clamped = max(0, min(column, len(line_text)))
    prefix = line_text[:clamped]
    return len(prefix.encode("utf-16-le")) // 2


def utf16_offset_to_unicode_column(line_text: str, utf16_offset: int) -> int:
    """Convert an LSP/DAP 0-based UTF-16 offset to a 0-based Unicode code point column within a line.

    Args:
        line_text: Single-line source string without line breaks.
        utf16_offset: 0-based UTF-16 code unit offset.

    Returns:
        The corresponding 0-based Unicode code point column.
    """
    if utf16_offset <= 0:
        return 0
    consumed_units = 0
    for index, ch in enumerate(line_text):
        units = 2 if ord(ch) > 0xFFFF else 1
        if consumed_units + units > utf16_offset:
            return index
        consumed_units += units
        if consumed_units == utf16_offset:
            return index + 1
    return len(line_text)


def unicode_column_to_utf8_byte_column_1based(line_text: str, column: int) -> int:
    """Convert a 0-based Unicode code point column to a 1-based UTF-8 byte column as used by DWARF.

    Args:
        line_text: Single-line source string without line breaks.
        column: 0-based Unicode code point column.

    Returns:
        1-based UTF-8 byte column.
    """
    clamped = max(0, min(column, len(line_text)))
    return len(line_text[:clamped].encode("utf-8")) + 1
