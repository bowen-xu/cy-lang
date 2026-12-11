"""Provide stateless structural queries for TypeFlow match patterns."""

from __future__ import annotations

from collections.abc import Iterable

from typeflow.model import Expr, MatchPattern

__all__: list[str] = ["match_pattern_has_binding", "match_pattern_literal_expressions"]


def match_pattern_has_binding(pattern: MatchPattern) -> bool:
    """Return whether a pattern tree contains at least one name binding."""

    return (
        pattern.bind_name is not None
        or any(match_pattern_has_binding(element) for element in pattern.elements)
        or any(
            match_pattern_has_binding(field_pattern)
            for _, field_pattern in pattern.fields
        )
    )


def match_pattern_literal_expressions(
    patterns: Iterable[MatchPattern],
) -> tuple[Expr, ...]:
    """Return all literal expressions in pattern tree traversal order."""

    expressions: list[Expr] = []
    for pattern in patterns:
        if pattern.kind == "literal" and pattern.literal is not None:
            expressions.append(pattern.literal)
        expressions.extend(match_pattern_literal_expressions(pattern.elements))
        expressions.extend(
            match_pattern_literal_expressions(
                field_pattern for _, field_pattern in pattern.fields
            )
        )
    return tuple(expressions)
