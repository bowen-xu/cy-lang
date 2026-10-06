"""Lexer and parser wrappers for Cy language.

Reading guide: this is the narrow bridge from source text to ANTLR CST. After
``parse()``, jump to ``cyc.hir.builder.HirBuilder`` to see CST nodes become HIR.
The grammar itself is ``cyc/grammar/definition/Cy.g4``.
"""

import os
import sys
from typing import override

# Add gen directory to path for ANTLR generated files
_gen_dir = os.path.join(os.path.dirname(__file__), 'gen')
if _gen_dir not in sys.path:
    sys.path.insert(0, _gen_dir)
_grammar_dir = os.path.join(os.path.dirname(os.path.dirname(__file__)), 'antlr')
if _grammar_dir not in sys.path:
    sys.path.insert(0, _grammar_dir)

from antlr4 import CommonTokenStream, InputStream
from antlr4.error.ErrorListener import ErrorListener as AntlrErrorListener

from .antlr.CyLexer import CyLexer as AntlrCyLexer
from .antlr.CyParser import CyParser as AntlrCyParser

__all__: list[str] = [
    "ErrorListener",
    "LexerError",
    "ParseError",
    "lex",
    "parse",
]


class LexerError(Exception):
    """表示 lexer 阶段发现的源码错误及其位置。"""

    def __init__(self, msg: str, line: int, col: int) -> None:
        self.line: int = line
        self.col: int = col
        super().__init__(f"Lexer error at line {line}:{col}: {msg}")


class ParseError(Exception):
    """表示 parser 阶段发现的源码错误及其位置。"""

    def __init__(self, msg: str, line: int, col: int) -> None:
        self.line: int = line
        self.col: int = col
        super().__init__(f"Parse error at line {line}:{col}: {msg}")


class ErrorListener(AntlrErrorListener):
    """将 ANTLR 错误回调转换为 Cy 异常而不是直接打印。"""

    @override
    def syntaxError(
        self,
        recognizer: object,
        offendingSymbol: object,
        line: int,
        column: int,
        msg: object,
        e: object,
    ) -> None:
        """将 lexer/parser 的语法错误转换为 ParseError。"""

        raise ParseError(str(msg), line, column)

    @override
    def reportAmbiguity(
        self,
        recognizer: object,
        dfa: object,
        startIndex: int,
        stopIndex: int,
        exact: bool,
        ambigAlts: object,
        configs: object,
    ) -> None:
        """忽略 ANTLR 的非致命 ambiguity 报告。"""

        return

    @override
    def reportAttemptingFullContext(
        self,
        recognizer: object,
        dfa: object,
        startIndex: int,
        stopIndex: int,
        conflictingAlts: object,
        configs: object,
    ) -> None:
        """忽略 ANTLR 的 full-context 回退报告。"""

        return

    @override
    def reportContextSensitivity(
        self,
        recognizer: object,
        dfa: object,
        startIndex: int,
        stopIndex: int,
        prediction: int,
        configs: object,
    ) -> None:
        """忽略 ANTLR 的 context-sensitivity 报告。"""

        return


def lex(source: str) -> CommonTokenStream:
    """Tokenize Cy source code."""
    input_stream = InputStream(source)
    lexer = AntlrCyLexer(input_stream)
    lexer.removeErrorListeners()
    lexer.addErrorListener(ErrorListener())
    token_stream = CommonTokenStream(lexer)
    token_stream.fill()
    return token_stream


def parse(source: str) -> AntlrCyParser.ModuleContext:
    """Parse Cy source code and return the parse tree."""
    input_stream = InputStream(source)
    lexer = AntlrCyLexer(input_stream)
    lexer.removeErrorListeners()
    lexer.addErrorListener(ErrorListener())
    token_stream = CommonTokenStream(lexer)
    parser = AntlrCyParser(token_stream)
    parser.removeErrorListeners()
    parser.addErrorListener(ErrorListener())
    return parser.module()
