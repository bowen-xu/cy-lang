"""Lexer and parser wrappers for Cy language.

Reading guide: this is the narrow bridge from source text to ANTLR CST. After
``parse()``, jump to ``cyc.hir.builder.HirBuilder`` to see CST nodes become HIR.
The grammar itself is ``cyc/grammar/definition/Cy.g4``.
"""

import os
import sys

# Add gen directory to path for ANTLR generated files
_gen_dir = os.path.join(os.path.dirname(__file__), 'gen')
if _gen_dir not in sys.path:
    sys.path.insert(0, _gen_dir)
_grammar_dir = os.path.join(os.path.dirname(os.path.dirname(__file__)), 'antlr')
if _grammar_dir not in sys.path:
    sys.path.insert(0, _grammar_dir)

from antlr4 import CommonTokenStream, InputStream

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
    def __init__(self, msg: str, line: int, col: int):
        self.line = line
        self.col = col
        super().__init__(f"Lexer error at line {line}:{col}: {msg}")


class ParseError(Exception):
    def __init__(self, msg: str, line: int, col: int):
        self.line = line
        self.col = col
        super().__init__(f"Parse error at line {line}:{col}: {msg}")


class ErrorListener:
    """Custom error listener that raises exceptions instead of printing."""
    
    def syntaxError(self, recognizer, offendingSymbol, line, col, msg, e):
        raise ParseError(msg, line, col)
    
    def reportAmbiguity(self, *args):
        pass
    
    def reportAttemptingFullContext(self, *args):
        pass
    
    def reportContextSensitivity(self, *args):
        pass


def lex(source: str) -> CommonTokenStream:
    """Tokenize Cy source code."""
    input_stream = InputStream(source)
    lexer = AntlrCyLexer(input_stream)
    lexer.removeErrorListeners()
    lexer.addErrorListener(ErrorListener())
    token_stream = CommonTokenStream(lexer)
    token_stream.fill()
    return token_stream


def parse(source: str):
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
