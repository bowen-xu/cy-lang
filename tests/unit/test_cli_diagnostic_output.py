"""Unit tests for located CLI compile-failure reporting and ``--diagnostics-json`` payloads."""

from __future__ import annotations

import io
import json
import os
import tempfile
import unittest
from contextlib import redirect_stderr
from pathlib import Path

from cyc._main_diagnostics import (
    LocatedDiagnostic,
    diagnostics_json_payload,
    format_diagnostic_lines,
    located_diagnostics,
    recover_syntax_diagnostics,
    report_compile_failure,
)
from cyc.compiler import CompileError, compile_file
from cyc.hir.diagnostics import (
    CompilerDiagnostic,
    DiagnosticSink,
    exception_source_location,
    strip_stage_prefix,
)
from cyc.hir.module_load_errors import ModuleLoadError
from cyc.hir.source_location import (
    SYNTHETIC_SOURCE_SPAN,
    SourcePosition,
    SourceSpan,
)
from cyc.lljit_loader import load_lljit

_UNDEFINED_NAME_SOURCE = "def main() -> int64:\n    return unknown_var\n"
_UNCLOSED_PAREN_SOURCE = "def main() -> int64:\n    x = (1\n    return x\n"
_CLEAN_SOURCE = "def main() -> int64:\n    return 0\n"


def _span(line: int, column: int, end_column: int) -> SourceSpan:
    """Build a single-line half-open span from a 1-based line and 0-based columns."""

    return SourceSpan(
        start=SourcePosition(line=line, column=column),
        end=SourcePosition(line=line, column=end_column),
    )


def _diagnostic(
    message: str, *, path: str, span: SourceSpan | None
) -> CompilerDiagnostic:
    """Build an error-level type-inference diagnostic for formatting tests."""

    return CompilerDiagnostic(
        message=message, stage="type_inference", source_path=path, span=span
    )


def _write_source(directory: str, name: str, source: str) -> Path:
    """Write a Cy source file into a temporary directory and return its path."""

    path = Path(directory) / name
    _ = path.write_text(source, encoding="utf-8")
    return path


class ExceptionSourceLocationTests(unittest.TestCase):
    def test_spanned_exceptions_expose_their_location(self) -> None:
        error = ModuleLoadError("boom", span=_span(2, 4, 9), source_path="/tmp/main.cy")

        location = exception_source_location(error)

        self.assertEqual(location.source_path, "/tmp/main.cy")
        self.assertEqual(location.span, _span(2, 4, 9))

    def test_unlocated_exceptions_report_no_location(self) -> None:
        location = exception_source_location(RuntimeError("boom"))

        self.assertIsNone(location.span)
        self.assertIsNone(location.source_path)

    def test_stage_prefixes_are_stripped_once(self) -> None:
        self.assertEqual(strip_stage_prefix("Type error: bad"), "bad")
        self.assertEqual(strip_stage_prefix("Name resolution error: bad"), "bad")
        self.assertEqual(strip_stage_prefix("already clean"), "already clean")


class LocatedDiagnosticsTests(unittest.TestCase):
    def test_sink_items_win_over_the_exception_text(self) -> None:
        items = (
            _diagnostic("Undefined name: a", path="/tmp/main.cy", span=_span(2, 4, 5)),
            _diagnostic("Undefined name: b", path="/tmp/main.cy", span=_span(3, 4, 5)),
        )

        located = located_diagnostics(
            items, CompileError("Type error in /tmp/main.cy: ...")
        )

        self.assertEqual(
            located,
            [
                LocatedDiagnostic(
                    path="/tmp/main.cy", line=2, column=5, message="Undefined name: a"
                ),
                LocatedDiagnostic(
                    path="/tmp/main.cy", line=3, column=5, message="Undefined name: b"
                ),
            ],
        )

    def test_located_exception_replaces_its_file_wrapper(self) -> None:
        error = CompileError(
            "Type error in /tmp/main.cy: Type error: Cannot assign str to int64",
            span=_span(2, 4, 10),
            source_path="/tmp/main.cy",
        )

        self.assertEqual(
            located_diagnostics((), error),
            [
                LocatedDiagnostic(
                    path="/tmp/main.cy",
                    line=2,
                    column=5,
                    message="Cannot assign str to int64",
                )
            ],
        )

    def test_unlocated_exception_keeps_its_plain_text(self) -> None:
        self.assertEqual(
            located_diagnostics((), RuntimeError("lld linking failed")),
            [
                LocatedDiagnostic(
                    path=None, line=None, column=None, message="lld linking failed"
                )
            ],
        )

    def test_synthetic_spans_only_name_the_file(self) -> None:
        item = _diagnostic(
            "Const eval error: bad", path="/tmp/main.cy", span=SYNTHETIC_SOURCE_SPAN
        )

        located = located_diagnostics((item,), CompileError("unused"))

        self.assertEqual(len(located), 1)
        self.assertEqual(located[0].path, "/tmp/main.cy")
        self.assertIsNone(located[0].line)
        self.assertIsNone(located[0].column)

    def test_import_stage_messages_keep_naming_the_failing_module(self) -> None:
        item = _diagnostic(
            "Type error in /tmp/helper.cy: Type error: Undefined name: missing",
            path="/tmp/entry.cy",
            span=_span(1, 0, 4),
        )

        located = located_diagnostics((item,), CompileError("unused"))

        self.assertEqual(
            located[0].message, "Type error in /tmp/helper.cy: Undefined name: missing"
        )

    def test_stage_prefixes_are_removed_from_sink_messages(self) -> None:
        item = _diagnostic("Type error: bad", path="/tmp/main.cy", span=None)

        located = located_diagnostics((item,), CompileError("unused"))

        self.assertEqual(located[0].message, "bad")


class DiagnosticFormattingTests(unittest.TestCase):
    def test_lines_use_path_line_and_one_based_column(self) -> None:
        lines = format_diagnostic_lines(
            [LocatedDiagnostic(path="/tmp/main.cy", line=2, column=5, message="bad")]
        )

        self.assertEqual(lines, ["/tmp/main.cy:2:5: error: bad"])

    def test_file_only_and_unlocated_lines(self) -> None:
        lines = format_diagnostic_lines(
            [
                LocatedDiagnostic(
                    path="/tmp/main.cy", line=None, column=None, message="bad"
                ),
                LocatedDiagnostic(
                    path=None, line=None, column=None, message="plain text"
                ),
            ]
        )

        self.assertEqual(lines, ["/tmp/main.cy: error: bad", "plain text"])

    def test_json_payload_round_trips(self) -> None:
        payload = diagnostics_json_payload(
            CompileError("summary"),
            [LocatedDiagnostic(path="/tmp/main.cy", line=2, column=5, message="bad")],
        )

        decoded = json.loads(json.dumps(payload))

        self.assertEqual(decoded["error"], "summary")
        self.assertEqual(
            decoded["diagnostics"],
            [{"path": "/tmp/main.cy", "line": 2, "column": 5, "message": "bad"}],
        )


class RecoverSyntaxDiagnosticsTests(unittest.TestCase):
    def test_every_syntax_error_is_collected_with_its_location(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = _write_source(tmp, "broken.cy", _UNCLOSED_PAREN_SOURCE)

            recovered = recover_syntax_diagnostics(str(path))

        self.assertTrue(recovered)
        self.assertEqual(
            {item.source_path for item in recovered}, {os.path.abspath(path)}
        )
        for item in recovered:
            self.assertIsNotNone(item.span)
            assert item.span is not None
            self.assertGreaterEqual(item.span.start.line, 2)

    def test_valid_source_recovers_nothing(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = _write_source(tmp, "good.cy", _CLEAN_SOURCE)

            self.assertEqual(recover_syntax_diagnostics(str(path)), ())

    def test_missing_source_recovers_nothing(self) -> None:
        self.assertEqual(recover_syntax_diagnostics("/nonexistent/main.cy"), ())


class ReportCompileFailureTests(unittest.TestCase):
    def test_prints_located_lines_and_writes_json(self) -> None:
        stream = io.StringIO()
        items = (
            _diagnostic("Undefined name: a", path="/tmp/main.cy", span=_span(2, 4, 5)),
        )
        with tempfile.TemporaryDirectory() as tmp:
            json_path = Path(tmp) / "nested" / "diagnostics.json"

            with redirect_stderr(stream):
                report_compile_failure(
                    CompileError("summary"),
                    diagnostics=items,
                    diagnostics_json_path=str(json_path),
                )
            payload = json.loads(json_path.read_text(encoding="utf-8"))

        self.assertEqual(
            stream.getvalue(), "/tmp/main.cy:2:5: error: Undefined name: a\n"
        )
        self.assertEqual(payload["diagnostics"][0]["line"], 2)

    def test_recoverable_syntax_errors_replace_a_bare_runtime_error(self) -> None:
        stream = io.StringIO()
        with tempfile.TemporaryDirectory() as tmp:
            path = _write_source(tmp, "broken.cy", _UNCLOSED_PAREN_SOURCE)

            with redirect_stderr(stream):
                report_compile_failure(
                    RuntimeError("Parse error in broken.cy: ..."),
                    entry_path=str(path),
                )

        self.assertIn(f"{os.path.abspath(path)}:", stream.getvalue())
        self.assertNotIn("Parse error in broken.cy", stream.getvalue())

    def test_unrecoverable_failure_keeps_its_plain_text(self) -> None:
        stream = io.StringIO()
        with tempfile.TemporaryDirectory() as tmp:
            path = _write_source(tmp, "good.cy", _CLEAN_SOURCE)

            with redirect_stderr(stream):
                report_compile_failure(
                    RuntimeError("lld linking failed"), entry_path=str(path)
                )

        self.assertEqual(stream.getvalue(), "lld linking failed\n")

    def test_json_write_failure_does_not_hide_the_compile_error(self) -> None:
        stream = io.StringIO()
        with tempfile.TemporaryDirectory() as tmp, redirect_stderr(stream):
            # A directory cannot be opened as the diagnostics file.
            report_compile_failure(CompileError("summary"), diagnostics_json_path=tmp)

        lines = stream.getvalue().splitlines()
        self.assertEqual(lines[0], "summary")
        self.assertTrue(lines[1].startswith("warning: cannot write --diagnostics-json"))


class CompileFileSinkTests(unittest.TestCase):
    def test_sink_mode_fails_with_a_located_compile_error(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = _write_source(tmp, "broken.cy", _UNDEFINED_NAME_SOURCE)
            sink = DiagnosticSink()

            with self.assertRaises(CompileError) as raised:
                compile_file(str(path), diagnostic_sink=sink)

            first = sink.diagnostics[0]

        self.assertTrue(str(raised.exception).startswith("Type error in "))
        self.assertIn("Undefined name: unknown_var", str(raised.exception))
        self.assertEqual(raised.exception.source_path, first.source_path)
        self.assertEqual(raised.exception.span, first.span)
        self.assertIsNotNone(first.span)
        assert first.span is not None
        self.assertEqual(first.span.start.line, 2)

    def test_fail_fast_mode_keeps_its_legacy_message(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = _write_source(tmp, "broken.cy", _UNDEFINED_NAME_SOURCE)

            with self.assertRaises(CompileError) as raised:
                compile_file(str(path))

        self.assertIn("Type error in", str(raised.exception))
        self.assertIn("Undefined name: unknown_var", str(raised.exception))

    def test_clean_source_compiles_in_sink_mode(self) -> None:
        try:
            load_lljit()
        except Exception as exc:  # noqa: BLE001 - mirrors the project's lljit skip guard
            self.skipTest(f"lljit native backend is unavailable: {exc}")
        with tempfile.TemporaryDirectory() as tmp:
            path = _write_source(tmp, "good.cy", _CLEAN_SOURCE)
            sink = DiagnosticSink()

            ir_text = compile_file(str(path), diagnostic_sink=sink)

        self.assertEqual(sink.diagnostics, ())
        self.assertIn("main", ir_text)


if __name__ == "__main__":
    unittest.main()
