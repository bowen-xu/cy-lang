"""HIR 与后端共享的不可变源码坐标、区间及编码列宽转换模型。"""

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
    """声明 ANTLR Token 的最小行列与文本接口。"""

    line: int
    column: int
    text: str | None


@runtime_checkable
class _AntlrTerminalLike(Protocol):
    """声明 ANTLR TerminalNode 的最小符号访问接口。"""

    def getSymbol(self) -> _AntlrTokenLike | None:
        """返回终端节点包装的底层词法 Token。"""

        ...


@runtime_checkable
class _AntlrContextLike(Protocol):
    """声明 ANTLR ParserRuleContext 的起止 Token 接口。"""

    start: _AntlrTokenLike | None
    stop: _AntlrTokenLike | None


@runtime_checkable
class _ProvenanceCarrier(Protocol):
    """声明拥有 provenance.span / name_span 字段的节点最小接口。"""

    @property
    def provenance(self) -> _SpanMutator:
        """返回节点来源元数据对象。"""

        ...


class _SpanMutator(Protocol):
    """声明 provenance 上可更新的区间字段。"""

    span: SourceSpan | None
    name_span: SourceSpan | None


@dataclass(frozen=True, order=True, slots=True)
class SourcePosition:
    """表示源码中的单个坐标点（1-based 行号，0-based Unicode 码点列号）。"""

    line: int
    column: int


@dataclass(frozen=True, slots=True)
class SourceSpan:
    """表示源码中的半开区间 ``[start, end)`` 或编译器合成标记。"""

    start: SourcePosition
    end: SourcePosition
    is_synthetic: bool = False

    def contains(self, line: int, column: int) -> bool:
        """判断指定坐标点（1-based 行，0-based 列）是否落在当前区间内。

        对零宽区间（``start == end``）允许精确命中起始点。

        Args:
            line: 1-based 行号。
            column: 0-based Unicode 码点列号。

        Returns:
            若坐标位于区间内则返回 ``True``。
        """
        if self.is_synthetic:
            return False
        probe = SourcePosition(line=line, column=column)
        if self.start == self.end:
            return probe == self.start
        return self.start <= probe < self.end

    def size_key(self) -> tuple[int, int]:
        """返回用于比较嵌套区间精确度的跨度键（行数差，末行列跨度）。"""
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
    """计算单个 ANTLR Token 末尾之后的半开坐标位置。"""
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
    """从起止 ANTLR Token 构建源码区间。

    Args:
        start_token: 起始词法 Token。
        stop_token: 结束词法 Token；省略或早于起始位置时回退至起始 Token。

    Returns:
        有效源码区间；若起始 Token 缺失或无有效行号则返回 ``None``。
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
    """从 ANTLR TerminalNode 或直接 Token 提取源码区间。

    Args:
        terminal: ANTLR ``TerminalNode`` 或 ``Token``；允许传入列表取首项。

    Returns:
        对应的源码区间，不可用时返回 ``None``。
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
    """从 ANTLR ParserRuleContext 提取覆盖起止 Token 的源码区间。

    Args:
        ctx: ANTLR 语法规则上下文。

    Returns:
        规则节点对应的源码区间，不可用时返回 ``None``。
    """
    if not isinstance(ctx, _AntlrContextLike):
        return None
    return span_from_antlr_tokens(ctx.start, ctx.stop)


def span_between(
    start_span: SourceSpan | None,
    end_span: SourceSpan | None,
) -> SourceSpan | None:
    """合并两个首尾区间的跨度，用于后缀链式表达式构造。

    Args:
        start_span: 左侧起始子表达式区间。
        end_span: 右侧尾部语法单元区间。

    Returns:
        覆盖从左端起点到右端终点的合并区间。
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
    """将语法上下文的源码区间挂载到 HIR 节点（若节点尚未拥有区间）。

    Args:
        node: 目标 HIR 节点。
        ctx: 来源 ANTLR 语法规则上下文。
        overwrite: 是否强制覆盖已存在的区间。

    Returns:
        原样返回目标节点以便链式调用。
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
    """将标识符 Token 的精确区间挂载到 HIR 节点的 ``provenance.name_span``。

    Args:
        node: 目标声明或属性 HIR 节点。
        terminal: 标识符对应的 ANTLR TerminalNode 或 Token。

    Returns:
        原样返回目标节点以便链式调用。
    """
    if not isinstance(node, _ProvenanceCarrier):
        return node
    span = span_from_antlr_terminal(terminal)
    if span is not None:
        node.provenance.name_span = span
    return node


def unicode_column_to_utf16_offset(line_text: str, column: int) -> int:
    """将行内 0-based Unicode 码点列号转换为 LSP/DAP 使用的 0-based UTF-16 偏移。

    Args:
        line_text: 不含换行符的单行源码字符串。
        column: 0-based Unicode 码点列号。

    Returns:
        0-based UTF-16 code unit 偏移量。
    """
    clamped = max(0, min(column, len(line_text)))
    prefix = line_text[:clamped]
    return len(prefix.encode("utf-16-le")) // 2


def utf16_offset_to_unicode_column(line_text: str, utf16_offset: int) -> int:
    """将 LSP/DAP 的 0-based UTF-16 偏移转换为行内 0-based Unicode 码点列号。

    Args:
        line_text: 不含换行符的单行源码字符串。
        utf16_offset: 0-based UTF-16 code unit 偏移量。

    Returns:
        对应的 0-based Unicode 码点列号。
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
    """将 0-based Unicode 码点列号转换为 DWARF 标准使用的 1-based UTF-8 字节列号。

    Args:
        line_text: 不含换行符的单行源码字符串。
        column: 0-based Unicode 码点列号。

    Returns:
        1-based UTF-8 字节列号。
    """
    clamped = max(0, min(column, len(line_text)))
    return len(line_text[:clamped].encode("utf-8")) + 1
