"""ANTLR 生成 lexer 使用的手写缩进与括号状态基类。"""

import re
from bisect import bisect_right
from pathlib import Path
from typing import Protocol, cast

from antlr4 import Lexer, Token
from antlr4.InputStream import InputStream
from antlr4.Lexer import TokenSource
from antlr4.Token import CommonToken

__all__: list[str] = [
    "DEDENT",
    "INDENT",
    "NEW_LINE_PATTERN",
    "SPACES_PATTERN",
    "atStartOfInput",
    "closeBrace",
    "commonToken",
    "createDedent",
    "emitToken",
    "getIndentationCount",
    "nextToken",
    "onNewLine",
    "openBrace",
    "reset",
]


class _TokenInput(Protocol):
    """声明 ANTLR token input 在手写 lexer 适配边界上的最小接口。"""

    size: int

    def LA(self, offset: int) -> int:
        """读取相对当前位置的 token。"""

        ...

    def getText(self, start: int, stop: int) -> str:
        """读取闭区间内的源字符。"""

        ...


class _LexerErrorDispatch(Protocol):
    """声明 ANTLR lexer 错误分发回调的参数契约。"""

    def syntaxError(
        self,
        recognizer: object,
        offendingSymbol: object,
        line: int,
        column: int,
        msg: str,
        error: object,
    ) -> None:
        """向已注册监听器报告词法错误。"""

        ...


class _LexerAdapterHost(Protocol):
    """声明生成 lexer 注入的缩进/括号状态与运行时能力。"""

    tokens: list[Token]
    indents: list[int]
    opened: int
    _source_line_starts: list[int] | None
    _input: _TokenInput
    _token: Token
    _tokenFactorySourcePair: tuple[TokenSource | None, InputStream | None]
    text: str
    line: int
    column: int
    NEWLINE: int
    INDENT: int
    DEDENT: int
    NEW_LINE_PATTERN: re.Pattern[str]
    SPACES_PATTERN: re.Pattern[str]

    def commonToken(self, token_type: int, text: str) -> CommonToken:
        """按 lexer source pair 创建 token。"""

        ...

    def createDedent(self) -> CommonToken:
        """创建一个 DEDENT token。"""

        ...

    def emitToken(self, token: Token) -> None:
        """将 token 放入 lexer 队列。"""

        ...

    def getErrorListenerDispatch(self) -> _LexerErrorDispatch:
        """获取 ANTLR 的错误监听器分发器。"""

        ...

    def getCharIndex(self) -> int:
        """返回当前字符索引。"""

        ...

    def getIndentationCount(self, whitespace: str) -> int:
        """计算空白前缀的缩进列数。"""

        ...

    def skip(self) -> None:
        """跳过当前 lexer token。"""

        ...


def _generated_token(name: str, fallback: int) -> int:
    tokens_path = Path(__file__).resolve().parents[1] / "antlr" / "Cy.tokens"
    try:
        for line in tokens_path.read_text().splitlines():
            key, sep, value = line.partition("=")
            if sep and key == name:
                return int(value)
    except OSError:
        return fallback
    return fallback


INDENT = _generated_token("INDENT", 105)
DEDENT = _generated_token("DEDENT", 106)
NEW_LINE_PATTERN = re.compile(r"[^\r\n\f]+")
SPACES_PATTERN = re.compile(r"[\r\n\f]+")
_SOURCE_NEWLINE_PATTERN = re.compile(r"\r\n|[\r\n\f]")


def reset(self: _LexerAdapterHost) -> None:
    """重置 token、缩进和括号状态。"""

    self.tokens = []
    self.indents = []
    self.opened = 0
    self._source_line_starts = None  # pyright: ignore[reportPrivateUsage]  # ANTLR 适配器状态
    cast(Lexer, cast(object, super(type(self), self))).reset()


def emitToken(self: _LexerAdapterHost, token: Token) -> None:
    """把 token 放入待消费队列。"""

    self._token = token  # pyright: ignore[reportPrivateUsage]  # ANTLR lexer 适配器状态
    self.tokens.append(token)


def _ensure_lexer_state(self: _LexerAdapterHost) -> None:
    """确保生成 lexer 实例具备缩进处理所需的状态字段。"""

    try:
        _ = self.tokens
    except AttributeError:
        self.tokens = []
        self.indents = []
        self.opened = 0
        self._source_line_starts = None  # pyright: ignore[reportPrivateUsage]  # ANTLR 适配器状态


def nextToken(self: _LexerAdapterHost) -> Token:
    """按缩进队列顺序返回下一个 token。"""

    _ensure_lexer_state(self)
    token_input = self._input  # pyright: ignore[reportPrivateUsage]  # ANTLR lexer 适配器状态
    if token_input.LA(1) == Token.EOF and self.indents:
        self.tokens = [token for token in self.tokens if token.type != Token.EOF]
        self.emitToken(self.commonToken(self.NEWLINE, "\n"))
        while self.indents:
            self.emitToken(self.createDedent())
            _ = self.indents.pop()
        self.emitToken(self.commonToken(Token.EOF, "<EOF>"))
    next_token = cast(
        Token, cast(Lexer, cast(object, super(type(self), self))).nextToken()
    )
    return next_token if not self.tokens else self.tokens.pop(0)


def createDedent(self: _LexerAdapterHost) -> CommonToken:
    """创建一个空文本的 DEDENT token。"""

    return self.commonToken(self.DEDENT, "")


def commonToken(self: _LexerAdapterHost, token_type: int, text: str) -> CommonToken:
    """按当前 lexer 的 source pair 创建 token。"""

    stop = self.getCharIndex() - 1
    start = stop if text == "" else stop - len(text) + 1
    source_pair = self._tokenFactorySourcePair  # pyright: ignore[reportPrivateUsage]  # ANTLR lexer 适配器状态
    return CommonToken(
        source_pair,
        token_type,
        Lexer.DEFAULT_TOKEN_CHANNEL,
        start,
        stop,
    )


def getIndentationCount(self: _LexerAdapterHost, whitespace: str) -> int:
    """计算空白前缀的缩进列数，tab 按八列制表位展开。"""

    _ = self
    count = 0
    for char in whitespace:
        if char == "\t":
            count += 8 - count % 8
        else:
            count += 1
    return count


def atStartOfInput(self: _LexerAdapterHost) -> bool:
    """报告 lexer 是否仍处于输入开头。"""

    return self.getCharIndex() == 0


def openBrace(self: _LexerAdapterHost) -> None:
    """记录一个开启的括号层级。"""

    _ensure_lexer_state(self)
    self.opened += 1


def closeBrace(self: _LexerAdapterHost) -> None:
    """记录一个关闭的括号层级。"""

    _ensure_lexer_state(self)
    self.opened -= 1


def _source_position(self: _LexerAdapterHost, end: int) -> tuple[int, int]:
    """按语法支持的换行符计算位置；索引只在首次报错时建立。"""

    starts = self._source_line_starts  # pyright: ignore[reportPrivateUsage]  # ANTLR 适配器状态
    if starts is None:
        token_input = self._input  # pyright: ignore[reportPrivateUsage]  # ANTLR 适配器状态
        source = token_input.getText(0, token_input.size - 1)
        starts = [
            0,
            *(match.end() for match in _SOURCE_NEWLINE_PATTERN.finditer(source)),
        ]
        self._source_line_starts = starts  # pyright: ignore[reportPrivateUsage]  # ANTLR 适配器状态
    index = bisect_right(starts, end) - 1
    return index + 1, end - starts[index]


def onNewLine(self: _LexerAdapterHost) -> None:
    """处理换行、缩进和 DEDENT token 的生成。"""

    _ensure_lexer_state(self)
    new_line = self.NEW_LINE_PATTERN.sub("", self.text)
    spaces = self.SPACES_PATTERN.sub("", self.text)
    token_input = self._input  # pyright: ignore[reportPrivateUsage]  # ANTLR lexer 适配器状态
    next_char = token_input.LA(1)
    next_next = token_input.LA(2)
    if self.opened > 0 or (next_next != Token.EOF and next_char in (10, 13, 35)):
        self.skip()
        return
    indent = self.getIndentationCount(spaces)
    previous = 0 if not self.indents else self.indents[-1]
    # 空行、注释行和文件尾没有后续语句，不形成新的缩进层级。
    if (
        indent < previous
        and indent != 0
        and indent not in self.indents
        and next_char not in (Token.EOF, 10, 12, 13, 35)
    ):
        line, column = _source_position(self, self.getCharIndex())
        self.getErrorListenerDispatch().syntaxError(
            self,
            None,
            line,
            column,
            "unindent does not match any outer indentation level",
            None,
        )
        # 收集型监听器继续解析时维持上一合法层级，避免产生伪造的 INDENT。
        self.emitToken(self.commonToken(self.NEWLINE, new_line))
        self.skip()
        return
    self.emitToken(self.commonToken(self.NEWLINE, new_line))
    if indent == previous:
        self.skip()
    elif indent > previous:
        self.indents.append(indent)
        self.emitToken(self.commonToken(self.INDENT, spaces))
    else:
        while self.indents and self.indents[-1] > indent:
            self.emitToken(self.createDedent())
            _ = self.indents.pop()
