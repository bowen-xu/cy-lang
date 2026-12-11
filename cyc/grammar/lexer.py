"""Lexer and parser wrappers for Cy language.

Reading guide: this is the narrow bridge from source text to ANTLR CST. After
``parse()``, jump to ``cyc.hir.builder.HirBuilder`` to see CST nodes become HIR.
The grammar itself is ``cyc/grammar/definition/Cy.g4``.
"""

import os
import sys
from typing import final, override

# Add gen directory to path for ANTLR generated files
_gen_dir = os.path.join(os.path.dirname(__file__), 'gen')
if _gen_dir not in sys.path:
    sys.path.insert(0, _gen_dir)
_grammar_dir = os.path.join(os.path.dirname(os.path.dirname(__file__)), 'antlr')
if _grammar_dir not in sys.path:
    sys.path.insert(0, _grammar_dir)

from antlr4 import CommonTokenStream, InputStream
from antlr4.error.ErrorListener import ErrorListener as AntlrErrorListener

from cyc.hir.diagnostics import DiagnosticSink
from cyc.hir.source_location import (
    SourcePosition,
    SourceSpan,
    span_from_antlr_tokens,
)

from .antlr.CyLexer import CyLexer as AntlrCyLexer
from .antlr.CyParser import CyParser as AntlrCyParser

__all__: list[str] = [
    "CollectingSyntaxErrorListener",
    "ErrorListener",
    "LexerError",
    "ParseError",
    "lex",
    "parse",
    "parse_collecting_errors",
]


def _default_point_span(line: int, col: int) -> SourceSpan:
    safe_line = max(1, line)
    safe_col = max(0, col)
    return SourceSpan(
        start=SourcePosition(line=safe_line, column=safe_col),
        end=SourcePosition(line=safe_line, column=safe_col + 1),
    )


class LexerError(Exception):
    """Represent a source error and its location detected during the lexer phase."""

    def __init__(
        self,
        msg: str,
        line: int,
        col: int,
        *,
        span: SourceSpan | None = None,
        source_path: str | None = None,
    ) -> None:
        self.line: int = line
        self.col: int = col
        self.span: SourceSpan | None = span or _default_point_span(line, col)
        self.source_path: str | None = source_path
        super().__init__(f"Lexer error at line {line}:{col}: {msg}")


class ParseError(Exception):
    """Represent a source error and its location detected during the parser phase."""

    def __init__(
        self,
        msg: str,
        line: int,
        col: int,
        *,
        span: SourceSpan | None = None,
        source_path: str | None = None,
    ) -> None:
        self.line: int = line
        self.col: int = col
        self.span: SourceSpan | None = span or _default_point_span(line, col)
        self.source_path: str | None = source_path
        super().__init__(f"Parse error at line {line}:{col}: {msg}")


class ErrorListener(AntlrErrorListener):
    """Convert ANTLR error callbacks into Cy exceptions instead of printing them directly."""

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
        """Convert lexer/parser syntax errors into ParseError."""

        token_span = span_from_antlr_tokens(offendingSymbol, offendingSymbol)
        raise ParseError(str(msg), line, column, span=token_span)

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
        """Ignore non-fatal ANTLR ambiguity reports."""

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
        """Ignore ANTLR full-context fallback reports."""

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
        """Ignore ANTLR context-sensitivity reports."""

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


@final
class CollectingSyntaxErrorListener(AntlrErrorListener):
    """Collect ANTLR lexical/syntax errors non-fatally and write them to DiagnosticSink."""

    _sink: DiagnosticSink
    _is_lexer: bool
    _source_path: str | None

    def __init__(
        self,
        sink: DiagnosticSink,
        *,
        stage: str = "parser",
        source_path: str | None = None,
    ) -> None:
        super().__init__()
        self._sink = sink
        self._is_lexer = stage == "lexer"
        self._source_path = source_path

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
        """Record syntax errors and allow ANTLR to perform automatic error recovery."""
        del recognizer, e
        token_span = span_from_antlr_tokens(
            offendingSymbol, offendingSymbol
        ) or _default_point_span(line, column)
        self._sink.add(
            str(msg),
            stage="lexer" if self._is_lexer else "parser",
            severity="error",
            source_path=self._source_path,
            span=token_span,
        )


def parse_collecting_errors(
    source: str,
    *,
    diagnostic_sink: DiagnosticSink,
    source_path: str | None = None,
) -> AntlrCyParser.ModuleContext:
    """Parse Cy source in non-fatal error-tolerant mode, collecting all lexical/syntax errors into the sink.

    Args:
        source: Cy source text to parse.
        diagnostic_sink: Structured diagnostic sink receiving lexical and syntax errors.
        source_path: Associated source file path.

    Returns:
        The ``ModuleContext`` CST built after ANTLR automatic error recovery.
    """
    input_stream = InputStream(source)
    lexer = AntlrCyLexer(input_stream)
    lexer.removeErrorListeners()
    lexer.addErrorListener(
        CollectingSyntaxErrorListener(
            diagnostic_sink, stage="lexer", source_path=source_path
        )
    )
    token_stream = CommonTokenStream(lexer)
    parser = AntlrCyParser(token_stream)
    parser.removeErrorListeners()
    parser.addErrorListener(
        CollectingSyntaxErrorListener(
            diagnostic_sink, stage="parser", source_path=source_path
        )
    )
    return parser.module()
