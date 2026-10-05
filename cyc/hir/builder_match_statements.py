"""Build HIR ``match`` statements and nested case patterns."""

from __future__ import annotations

from typing import Protocol, TypeVar, cast

from cyc.grammar.antlr.CyParser import CyParser
from cyc.hir.nodes import (
    HirExpression,
    HirLiteral,
    HirMatch,
    HirMatchCase,
    HirNode,
    HirStatement,
    HirType,
    HirUnresolvedType,
)

__all__: list[str] = [
    "MatchStatementBuilderHost",
    "build_match_case",
    "build_match_statement",
]

_T = TypeVar("_T")


class _GetTextNode(Protocol):
    def getText(self) -> str:
        """返回 parser 节点源码文本。"""

        ...


class _TextAttributeNode(Protocol):
    @property
    def text(self) -> str:
        """返回 token 文本。"""

        ...


def _required(value: _T | None) -> _T:
    """返回 grammar 保证存在的 accessor 结果。"""

    if value is None:
        raise RuntimeError("required match-pattern parser node is missing")
    return value


def _many(value: _T | list[_T] | None) -> tuple[_T, ...]:
    """统一 ANTLR 的单项/多项 accessor 返回形态。"""

    if value is None:
        return ()
    if isinstance(value, list):
        return tuple(cast(list[_T], value))
    return (value,)


def _get_text(value: object) -> str:
    """通过窄协议读取 parser 节点源码文本。"""

    return cast(_GetTextNode, value).getText()


def _optional_get_text(value: object | None) -> str | None:
    """读取可选 parser 节点源码文本。"""

    return None if value is None else _get_text(value)


def _text_attribute(value: object) -> str:
    """通过窄协议读取 token 的 ``text`` 属性。"""

    return cast(_TextAttributeNode, value).text


def _optional_text_attribute(value: object | None) -> str | None:
    """读取可选 token 的 ``text`` 属性。"""

    return None if value is None else _text_attribute(value)


class MatchStatementBuilderHost(Protocol):
    """声明 match 语法构造需要的 visitor 能力。"""

    def visit(self, tree: object) -> HirNode | list[HirNode] | None:
        """访问一个 parser 节点。"""

        ...

    def build_block(
        self, ctx: CyParser.BlockContext | None
    ) -> list[HirStatement]:
        """构造一个语句 block。"""

        ...

    def visitLiteral(self, ctx: CyParser.LiteralContext) -> HirLiteral:
        """构造 literal pattern。"""

        ...

    def build_type(self, ctx: object) -> HirType:
        """构造类型模式。"""

        ...


def build_match_statement(
    host: MatchStatementBuilderHost,
    ctx: CyParser.Match_stmtContext,
) -> HirMatch:
    """构造 match 主体及按源码顺序排列的 case。"""

    cases = [
        build_match_case(host, case_ctx) for case_ctx in _many(ctx.case_clause())
    ]
    subject = cast(HirExpression, host.visit(ctx.expr()))
    return HirMatch(subject=subject, cases=cases)


def build_match_case(
    host: MatchStatementBuilderHost,
    ctx: CyParser.Case_clauseContext,
) -> HirMatchCase:
    """构造一条 match case 及其嵌套模式。"""

    pattern = _required(ctx.match_pattern())
    body = host.build_block(ctx.block())
    guard = cast(HirExpression, host.visit(ctx.expr())) if ctx.expr() else None
    bind_name = _optional_get_text(ctx.NAME())
    if _get_text(pattern) == "_":
        return HirMatchCase(
            kind="wildcard", body=body, guard=guard, bind_name=bind_name
        )
    tuple_pattern = pattern.tuple_match_pattern()
    if tuple_pattern is not None:
        return HirMatchCase(
            kind="tuple",
            pattern_elements=_build_tuple_pattern_elements(
                host, tuple_pattern
            ),
            body=body,
            guard=guard,
            bind_name=bind_name,
        )
    class_pattern = pattern.class_match_pattern()
    if class_pattern is not None:
        return HirMatchCase(
            kind="class",
            pattern_type=HirUnresolvedType(
                name=_text_attribute(_required(class_pattern.type_name))
            ),
            pattern_fields=[
                _build_class_pattern_field(host, field_ctx)
                for field_ctx in _many(class_pattern.class_match_pattern_field())
            ],
            pattern_elements=[
                _build_class_pattern_element(host, element_ctx)
                for element_ctx in _many(class_pattern.class_match_pattern_element())
            ],
            body=body,
            guard=guard,
            bind_name=bind_name,
        )
    literal = pattern.literal()
    if literal is not None:
        return HirMatchCase(
            kind="literal",
            pattern_expr=host.visitLiteral(literal),
            body=body,
            guard=guard,
            bind_name=bind_name,
        )
    return HirMatchCase(
        kind="type",
        pattern_type=host.build_type(_required(pattern.type_expr())),
        body=body,
        guard=guard,
        bind_name=bind_name,
    )


def _build_tuple_pattern_element(
    host: MatchStatementBuilderHost,
    ctx: CyParser.Tuple_match_pattern_elementContext,
) -> HirMatchCase:
    text = _get_text(ctx)
    if text.startswith("*"):
        bind_name = None if text == "*_" else text[1:]
        return HirMatchCase(
            kind="wildcard", body=[], bind_name=bind_name, is_rest=True
        )
    bind_name = _optional_get_text(ctx.NAME())
    if text.startswith("_"):
        return HirMatchCase(kind="wildcard", body=[], bind_name=bind_name)
    tuple_pattern = ctx.tuple_match_pattern()
    if tuple_pattern is not None:
        return HirMatchCase(
            kind="tuple",
            pattern_elements=_build_tuple_pattern_elements(
                host, tuple_pattern
            ),
            body=[],
            bind_name=bind_name,
        )
    class_pattern = ctx.class_match_pattern()
    if class_pattern is not None:
        return _build_class_pattern_case(
            host, class_pattern, bind_name=bind_name
        )
    literal = ctx.literal()
    if literal is not None:
        return HirMatchCase(
            kind="literal",
            pattern_expr=host.visitLiteral(literal),
            body=[],
            bind_name=bind_name,
        )
    return HirMatchCase(
        kind="type",
        pattern_type=host.build_type(_required(ctx.type_expr())),
        body=[],
        bind_name=bind_name,
    )


def _build_tuple_pattern_elements(
    host: MatchStatementBuilderHost,
    ctx: CyParser.Tuple_match_patternContext,
) -> list[HirMatchCase]:
    elements = [
        _build_tuple_pattern_element(host, element)
        for element in _many(ctx.tuple_match_pattern_element())
    ]
    if sum(1 for element in elements if element.is_rest) > 1:
        raise SyntaxError("tuple match pattern can contain only one rest element")
    return elements


def _build_class_pattern_case(
    host: MatchStatementBuilderHost,
    class_pattern: CyParser.Class_match_patternContext,
    *,
    bind_name: str | None = None,
    field_name: str | None = None,
) -> HirMatchCase:
    return HirMatchCase(
        kind="class",
        pattern_type=HirUnresolvedType(
            name=_text_attribute(_required(class_pattern.type_name))
        ),
        pattern_fields=[
            _build_class_pattern_field(host, field_ctx)
            for field_ctx in _many(class_pattern.class_match_pattern_field())
        ],
        pattern_elements=[
            _build_class_pattern_element(host, element_ctx)
            for element_ctx in _many(class_pattern.class_match_pattern_element())
        ],
        body=[],
        bind_name=bind_name,
        field_name=field_name,
    )


def _build_class_pattern_field(
    host: MatchStatementBuilderHost,
    ctx: CyParser.Class_match_pattern_fieldContext,
) -> HirMatchCase:
    field_name = _text_attribute(_required(ctx.field_name))
    bind_name = _optional_text_attribute(ctx.bind_name)
    tuple_pattern = ctx.tuple_match_pattern()
    if tuple_pattern is not None:
        return HirMatchCase(
            kind="tuple",
            pattern_elements=_build_tuple_pattern_elements(
                host, tuple_pattern
            ),
            body=[],
            bind_name=bind_name,
            field_name=field_name,
        )
    class_pattern = ctx.class_match_pattern()
    if class_pattern is not None:
        return _build_class_pattern_case(
            host,
            class_pattern,
            bind_name=bind_name,
            field_name=field_name,
        )
    literal = ctx.literal()
    if literal is not None:
        return HirMatchCase(
            kind="literal",
            pattern_expr=host.visitLiteral(literal),
            body=[],
            bind_name=bind_name,
            field_name=field_name,
        )
    type_expr = ctx.type_expr()
    if type_expr is not None:
        return HirMatchCase(
            kind="type",
            pattern_type=host.build_type(type_expr),
            body=[],
            bind_name=bind_name,
            field_name=field_name,
        )
    return HirMatchCase(
        kind="wildcard", body=[], bind_name=bind_name, field_name=field_name
    )


def _build_class_pattern_element(
    host: MatchStatementBuilderHost,
    ctx: CyParser.Class_match_pattern_elementContext,
) -> HirMatchCase:
    bind_name = _optional_text_attribute(ctx.bind_name)
    if _get_text(ctx).startswith("_"):
        return HirMatchCase(kind="wildcard", body=[], bind_name=bind_name)
    tuple_pattern = ctx.tuple_match_pattern()
    if tuple_pattern is not None:
        return HirMatchCase(
            kind="tuple",
            pattern_elements=_build_tuple_pattern_elements(
                host, tuple_pattern
            ),
            body=[],
            bind_name=bind_name,
        )
    class_pattern = ctx.class_match_pattern()
    if class_pattern is not None:
        return _build_class_pattern_case(
            host, class_pattern, bind_name=bind_name
        )
    literal = ctx.literal()
    if literal is not None:
        return HirMatchCase(
            kind="literal",
            pattern_expr=host.visitLiteral(literal),
            body=[],
            bind_name=bind_name,
        )
    return HirMatchCase(
        kind="type",
        pattern_type=host.build_type(_required(ctx.type_expr())),
        body=[],
        bind_name=bind_name,
    )
