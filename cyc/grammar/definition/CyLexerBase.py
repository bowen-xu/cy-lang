"""ANTLR 生成 lexer 使用的手写缩进与括号状态基类。"""

import re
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

    def LA(self, offset: int) -> int:
        """读取相对当前位置的 token。"""

        ...


class _LexerAdapterHost(Protocol):
    """声明生成 lexer 注入的缩进/括号状态与运行时能力。"""

    tokens: list[Token]
    indents: list[int]
    opened: int
    _input: _TokenInput
    _token: Token
    _tokenFactorySourcePair: tuple[TokenSource | None, InputStream | None]
    text: str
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


def reset(self: _LexerAdapterHost) -> None:
    """重置 token、缩进和括号状态。"""

    self.tokens = []
    self.indents = []
    self.opened = 0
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
    self.emitToken(self.commonToken(self.NEWLINE, new_line))
    indent = self.getIndentationCount(spaces)
    previous = 0 if not self.indents else self.indents[-1]
    if indent == previous:
        self.skip()
    elif indent > previous:
        self.indents.append(indent)
        self.emitToken(self.commonToken(self.INDENT, spaces))
    else:
        while self.indents and self.indents[-1] > indent:
            self.emitToken(self.createDedent())
            _ = self.indents.pop()
