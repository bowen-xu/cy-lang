"""Command-line reporting of compile failures as located diagnostics and optional JSON.

The ``run``, ``ir``, and ``build`` subcommands funnel every caught failure through
:func:`report_compile_failure`, so terminals (including the VS Code integrated terminal)
receive clickable ``path:line:column`` locations, while structured consumers such as the
DAP adapter read the same failure from ``--diagnostics-json``.

Frontend exceptions rarely carry a source span; the locations come from the
:class:`~cyc.hir.diagnostics.DiagnosticSink` that the CLI threads through
:func:`cyc.compiler.compile_file`. The exception is only the fallback for stages that do not
report through the sink, such as MIR lowering and native linking.
"""

from __future__ import annotations

import json
import os
import re
import sys
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Final

from cyc.hir.diagnostics import (
    CompilerDiagnostic,
    DiagnosticSink,
    exception_source_location,
    strip_stage_prefix,
)
from cyc.hir.source_location import SourceSpan

__all__: list[str] = [
    "LocatedDiagnostic",
    "diagnostics_json_payload",
    "format_diagnostic_lines",
    "located_diagnostics",
    "recover_syntax_diagnostics",
    "report_compile_failure",
]

# The fail-fast frontend wraps a failure as "<stage> in <file>: <detail>". The location is
# rendered separately, so the wrapper is reduced to "<stage> in <file>" plus the bare detail.
# The lazy path match stops at the first ": " so the message keeps naming the failing file.
_LOCATION_WRAPPER_PATTERN: Final[re.Pattern[str]] = re.compile(
    r"^(?P<stage>Parse error|Name resolution error|Type error|Const eval error) "
    r"in (?P<path>.+?): (?P<detail>.*)$",
    re.DOTALL,
)
_STAGE_NAMES: Final[tuple[str, ...]] = (
    "Parse error",
    "Name resolution error",
    "Type error",
    "Const eval error",
)


@dataclass(frozen=True, slots=True)
class LocatedDiagnostic:
    """A compile failure reduced to an optional source position and a message.

    Attributes:
        path: File the diagnostic points to, when known.
        line: 1-based line of the position, when known.
        column: 1-based column of the position, when known.
        message: User-readable text without file or stage wrappers.
    """

    path: str | None
    line: int | None
    column: int | None
    message: str


def located_diagnostics(
    diagnostics: Sequence[CompilerDiagnostic],
    error: Exception,
) -> list[LocatedDiagnostic]:
    """Reduce a caught compile failure to located diagnostics.

    Args:
        diagnostics: Errors collected by the frontend diagnostic sink, which carry the source
            locations that fail-fast exceptions usually lack.
        error: Exception that failed the compilation.

    Returns:
        One entry per collected diagnostic, or a single entry derived from the exception when
        the frontend collected nothing (for example MIR, codegen, or linker failures).
    """

    if diagnostics:
        return [_from_compiler_diagnostic(item) for item in diagnostics]
    return [_from_exception(error)]


def format_diagnostic_lines(diagnostics: Sequence[LocatedDiagnostic]) -> list[str]:
    """Render located diagnostics in the ``path:line:column: error: message`` convention.

    Args:
        diagnostics: Located diagnostics to render.

    Returns:
        One line per diagnostic. Diagnostics without any location keep their plain text so
        late-stage failures read exactly as they did before locations were introduced.
    """

    return [_format_diagnostic(item) for item in diagnostics]


def diagnostics_json_payload(
    error: Exception,
    diagnostics: Sequence[LocatedDiagnostic],
) -> dict[str, object]:
    """Describe a caught compile failure as the JSON object written for ``--diagnostics-json``.

    Args:
        error: Exception that failed the compilation.
        diagnostics: Located diagnostics to serialize.

    Returns:
        Mapping with the raw ``error`` text and a ``diagnostics`` list whose entries carry
        ``path``, ``line``, ``column`` (1-based), and ``message``; position fields are
        ``None`` when unknown.
    """

    return {
        "error": str(error),
        "diagnostics": [
            {
                "path": item.path,
                "line": item.line,
                "column": item.column,
                "message": item.message,
            }
            for item in diagnostics
        ],
    }


def recover_syntax_diagnostics(source_path: str) -> tuple[CompilerDiagnostic, ...]:
    """Collect the lexical and syntax errors of a source file without aborting at the first one.

    Import discovery runs before the sink-based compile and still fails fast, so a syntax
    error can surface as a plain :class:`RuntimeError` without a location. Re-parsing the
    entry with the error-tolerant listener recovers the token-accurate locations that ANTLR
    reported. This only runs after a failure, which keeps the success path free of extra work.

    Args:
        source_path: Entry source file to parse.

    Returns:
        The collected error diagnostics; empty when the file has no syntax errors or cannot
        be re-parsed.
    """

    # Local import keeps the ANTLR runtime off the CLI startup path; it is only needed here.
    from cyc.grammar.lexer import LexerError, ParseError, parse_collecting_errors

    absolute_path = os.path.abspath(source_path)
    sink = DiagnosticSink(default_source_path=absolute_path)
    try:
        with open(source_path, encoding="utf-8") as handle:
            source = handle.read()
        _ = parse_collecting_errors(
            source, diagnostic_sink=sink, source_path=absolute_path
        )
    except (OSError, LexerError, ParseError):
        return ()
    return tuple(item for item in sink.diagnostics if item.severity == "error")


def report_compile_failure(
    error: Exception,
    *,
    diagnostics: Sequence[CompilerDiagnostic] = (),
    entry_path: str | None = None,
    diagnostics_json_path: str | None = None,
) -> None:
    """Print a caught compile failure to stderr and optionally write its JSON description.

    Args:
        error: Exception caught by a CLI subcommand.
        diagnostics: Errors collected by the frontend diagnostic sink before the failure.
        entry_path: Entry source file; when the sink collected nothing, it is re-parsed to
            recover located syntax errors from stages that still fail fast.
        diagnostics_json_path: File that receives :func:`diagnostics_json_payload` output.

    A failing JSON write must not hide the compile error, so it is reported as an extra
    stderr line instead of being raised.
    """

    collected = diagnostics
    if not collected and entry_path is not None:
        collected = recover_syntax_diagnostics(entry_path)
    located = located_diagnostics(collected, error)
    for line in format_diagnostic_lines(located):
        print(line, file=sys.stderr)
    if diagnostics_json_path is None:
        return
    try:
        _write_diagnostics_json(
            diagnostics_json_path, diagnostics_json_payload(error, located)
        )
    except OSError as write_error:
        print(
            f"warning: cannot write --diagnostics-json {diagnostics_json_path}: {write_error}",
            file=sys.stderr,
        )


def _from_compiler_diagnostic(item: CompilerDiagnostic) -> LocatedDiagnostic:
    position = _span_position(item.span)
    return LocatedDiagnostic(
        path=item.source_path,
        line=position[0] if position is not None else None,
        column=position[1] if position is not None else None,
        message=_tidy_message(item.message),
    )


def _from_exception(error: Exception) -> LocatedDiagnostic:
    location = exception_source_location(error)
    position = _span_position(location.span)
    if position is None or location.source_path is None:
        return LocatedDiagnostic(path=None, line=None, column=None, message=str(error))
    return LocatedDiagnostic(
        path=location.source_path,
        line=position[0],
        column=position[1],
        message=_strip_exception_wrapper(str(error), location.source_path),
    )


def _span_position(span: SourceSpan | None) -> tuple[int, int] | None:
    if span is None or span.is_synthetic or span.start.line <= 0:
        return None
    # Source positions use 0-based code-point columns; compiler-style output is 1-based.
    return span.start.line, span.start.column + 1


def _format_diagnostic(item: LocatedDiagnostic) -> str:
    if item.path is None:
        return item.message
    prefix = (
        f"{item.path}:{item.line}:{item.column}"
        if item.line is not None and item.column is not None
        else item.path
    )
    return f"{prefix}: error: {item.message}"


def _tidy_message(message: str) -> str:
    wrapper = _LOCATION_WRAPPER_PATTERN.match(message)
    if wrapper is None:
        return strip_stage_prefix(message)
    detail = strip_stage_prefix(wrapper.group("detail"))
    return f"{wrapper.group('stage')} in {wrapper.group('path')}: {detail}"


def _strip_exception_wrapper(text: str, path: str) -> str:
    for stage in _STAGE_NAMES:
        wrapper = f"{stage} in {path}: "
        if text.startswith(wrapper):
            return strip_stage_prefix(text[len(wrapper) :])
    return strip_stage_prefix(text)


def _write_diagnostics_json(path: str, payload: dict[str, object]) -> None:
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(payload, handle, ensure_ascii=False)
        handle.write("\n")
