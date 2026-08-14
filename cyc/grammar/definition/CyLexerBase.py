import re
from pathlib import Path

from antlr4 import Lexer, Token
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


def _generated_token(name: str, fallback: int) -> int:
    tokens_path = Path(__file__).resolve().parents[1] / "antlr" / "Cy.tokens"
    try:
        for line in tokens_path.read_text().splitlines():
            key, sep, value = line.partition("=")
            if sep and key == name:
                return int(value)
    except OSError:
        pass
    return fallback


INDENT = _generated_token("INDENT", 105)
DEDENT = _generated_token("DEDENT", 106)
NEW_LINE_PATTERN = re.compile(r'[^\r\n\f]+')
SPACES_PATTERN = re.compile(r'[\r\n\f]+')


def reset(self):
    self.tokens = []
    self.indents = []
    self.opened = 0
    super(type(self), self).reset()


def emitToken(self, token):
    self._token = token
    self.tokens.append(token)


def nextToken(self):
    if not hasattr(self, 'tokens'):
        self.tokens = []
        self.indents = []
        self.opened = 0
    if self._input.LA(1) == Token.EOF and self.indents:
        self.tokens = [token for token in self.tokens if token.type != Token.EOF]
        self.emitToken(self.commonToken(self.NEWLINE, '\n'))
        while self.indents:
            self.emitToken(self.createDedent())
            self.indents.pop()
        self.emitToken(self.commonToken(Token.EOF, '<EOF>'))
    next_token = super(type(self), self).nextToken()
    return next_token if not self.tokens else self.tokens.pop(0)


def createDedent(self):
    return self.commonToken(self.DEDENT, '')


def commonToken(self, token_type: int, text: str):
    stop = self.getCharIndex() - 1
    start = stop if text == '' else stop - len(text) + 1
    return CommonToken(self._tokenFactorySourcePair, token_type, Lexer.DEFAULT_TOKEN_CHANNEL, start, stop)


def getIndentationCount(self, whitespace: str):
    count = 0
    for char in whitespace:
        if char == '\t':
            count += 8 - count % 8
        else:
            count += 1
    return count


def atStartOfInput(self):
    return self.getCharIndex() == 0


def openBrace(self):
    if not hasattr(self, 'opened'):
        self.opened = 0
    self.opened += 1


def closeBrace(self):
    if not hasattr(self, 'opened'):
        self.opened = 0
    self.opened -= 1


def onNewLine(self):
    if not hasattr(self, 'tokens'):
        self.tokens = []
        self.indents = []
        self.opened = 0
    new_line = self.NEW_LINE_PATTERN.sub('', self.text)
    spaces = self.SPACES_PATTERN.sub('', self.text)
    next_char = self._input.LA(1)
    next_next = self._input.LA(2)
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
            self.indents.pop()
