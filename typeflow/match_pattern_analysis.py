"""提供 TypeFlow 匹配模式的无状态结构查询。"""

from __future__ import annotations

from collections.abc import Iterable

from typeflow.model import Expr, MatchPattern

__all__: list[str] = ["match_pattern_has_binding", "match_pattern_literal_expressions"]


def match_pattern_has_binding(pattern: MatchPattern) -> bool:
    """判断模式树是否包含至少一个名称绑定。"""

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
    """按模式树遍历顺序返回全部 literal 表达式。"""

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
