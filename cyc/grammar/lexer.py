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
    """表示 lexer 阶段发现的源码错误及其位置。"""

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
    """表示 parser 阶段发现的源码错误及其位置。"""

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


@final
class CollectingSyntaxErrorListener(AntlrErrorListener):
    """非中断收集 ANTLR 词法/语法错误并写入 DiagnosticSink。"""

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
        """记录语法错误并允许 ANTLR 执行自动错误恢复。"""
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
    """以非中断容错模式解析 Cy 源码，将所有词法/语法错误收集至 sink。

    Args:
        source: 待解析的 Cy 源码文本。
        diagnostic_sink: 接收词法与语法错误的结构化诊断收集器。
        source_path: 关联的源文件路径。

    Returns:
        经 ANTLR 自动错误恢复后构建的 ``ModuleContext`` CST。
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
