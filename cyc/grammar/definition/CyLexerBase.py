"""Hand-written base class for indentation and bracket tracking used by the ANTLR-generated lexer."""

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
    """Declare the minimal interface for ANTLR token input at the hand-written lexer adapter boundary."""

    size: int

    def LA(self, offset: int) -> int:
        """Read a token relative to the current position."""

        ...

    def getText(self, start: int, stop: int) -> str:
        """Read source characters within the inclusive interval."""

        ...


class _LexerErrorDispatch(Protocol):
    """Declare the parameter contract for ANTLR lexer error dispatch callbacks."""

    def syntaxError(
        self,
        recognizer: object,
        offendingSymbol: object,
        line: int,
        column: int,
        msg: str,
        error: object,
    ) -> None:
        """Report a lexical error to registered listeners."""

        ...


class _LexerAdapterHost(Protocol):
    """Declare the indentation/bracket state and runtime capabilities injected by the generated lexer."""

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
        """Create a token from the lexer source pair."""

        ...

    def createDedent(self) -> CommonToken:
        """Create a DEDENT token."""

        ...

    def emitToken(self, token: Token) -> None:
        """Enqueue a token into the lexer token queue."""

        ...

    def getErrorListenerDispatch(self) -> _LexerErrorDispatch:
        """Get the ANTLR error listener dispatcher."""

        ...

    def getCharIndex(self) -> int:
        """Return the current character index."""

        ...

    def getIndentationCount(self, whitespace: str) -> int:
        """Compute the indentation column count of a whitespace prefix."""

        ...

    def skip(self) -> None:
        """Skip the current lexer token."""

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
    """Reset token, indentation, and bracket states."""

    self.tokens = []
    self.indents = []
    self.opened = 0
    self._source_line_starts = None  # pyright: ignore[reportPrivateUsage]  # ANTLR adapter state
    cast(Lexer, cast(object, super(type(self), self))).reset()


def emitToken(self: _LexerAdapterHost, token: Token) -> None:
    """Enqueue a token into the pending queue."""

    self._token = token  # pyright: ignore[reportPrivateUsage]  # ANTLR lexer adapter state
    self.tokens.append(token)


def _ensure_lexer_state(self: _LexerAdapterHost) -> None:
    """Ensure the generated lexer instance has the state fields required for indentation handling."""

    try:
        _ = self.tokens
    except AttributeError:
        self.tokens = []
        self.indents = []
        self.opened = 0
        self._source_line_starts = None  # pyright: ignore[reportPrivateUsage]  # ANTLR adapter state


def nextToken(self: _LexerAdapterHost) -> Token:
    """Return the next token in indentation queue order."""

    _ensure_lexer_state(self)
    token_input = self._input  # pyright: ignore[reportPrivateUsage]  # ANTLR lexer adapter state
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
    """Create an empty-text DEDENT token."""

    return self.commonToken(self.DEDENT, "")


def commonToken(self: _LexerAdapterHost, token_type: int, text: str) -> CommonToken:
    """Create a token using the current lexer's source pair."""

    stop = self.getCharIndex() - 1
    start = stop if text == "" else stop - len(text) + 1
    source_pair = self._tokenFactorySourcePair  # pyright: ignore[reportPrivateUsage]  # ANTLR lexer adapter state
    return CommonToken(
        source_pair,
        token_type,
        Lexer.DEFAULT_TOKEN_CHANNEL,
        start,
        stop,
    )


def getIndentationCount(self: _LexerAdapterHost, whitespace: str) -> int:
    """Compute the indentation column count of a whitespace prefix, expanding tabs to 8-column stops."""

    _ = self
    count = 0
    for char in whitespace:
        if char == "\t":
            count += 8 - count % 8
        else:
            count += 1
    return count


def atStartOfInput(self: _LexerAdapterHost) -> bool:
    """Report whether the token being scanned starts at the first character of the input.

    The ``NEWLINE`` rule tests this after consuming one blank character, and ANTLR may
    evaluate a predicate one character ahead of the current position; the gap between the
    character index and the text matched so far is the token start in both cases.
    """

    return self.getCharIndex() == len(self.text)


def openBrace(self: _LexerAdapterHost) -> None:
    """Record an opening bracket nesting level."""

    _ensure_lexer_state(self)
    self.opened += 1


def closeBrace(self: _LexerAdapterHost) -> None:
    """Record a closing bracket nesting level."""

    _ensure_lexer_state(self)
    self.opened -= 1


def _source_position(self: _LexerAdapterHost, end: int) -> tuple[int, int]:
    """Compute positions using grammar-supported newlines; the index is built lazily on the first error."""

    starts = self._source_line_starts  # pyright: ignore[reportPrivateUsage]  # ANTLR adapter state
    if starts is None:
        token_input = self._input  # pyright: ignore[reportPrivateUsage]  # ANTLR adapter state
        source = token_input.getText(0, token_input.size - 1)
        starts = [
            0,
            *(match.end() for match in _SOURCE_NEWLINE_PATTERN.finditer(source)),
        ]
        self._source_line_starts = starts  # pyright: ignore[reportPrivateUsage]  # ANTLR adapter state
    index = bisect_right(starts, end) - 1
    return index + 1, end - starts[index]


def onNewLine(self: _LexerAdapterHost) -> None:
    """Handle newlines, indentation, and DEDENT token generation."""

    _ensure_lexer_state(self)
    new_line = self.NEW_LINE_PATTERN.sub("", self.text)
    spaces = self.SPACES_PATTERN.sub("", self.text)
    token_input = self._input  # pyright: ignore[reportPrivateUsage]  # ANTLR lexer adapter state
    next_char = token_input.LA(1)
    next_next = token_input.LA(2)
    if self.opened > 0 or (next_next != Token.EOF and next_char in (10, 13, 35)):
        self.skip()
        return
    indent = self.getIndentationCount(spaces)
    previous = 0 if not self.indents else self.indents[-1]
    # Blank lines, comment lines, and EOF have no following statement and do not form a new indentation level.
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
        # Preserve the previous valid level when a collecting listener continues parsing to avoid spurious INDENT tokens.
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
