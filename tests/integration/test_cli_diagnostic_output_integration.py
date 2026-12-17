"""Integration tests for located compile failures and stage progress reported by the ``cy`` CLI."""

from __future__ import annotations

import json
import os
import re
import subprocess
import tempfile
import unittest
from collections.abc import Mapping
from pathlib import Path

from cyc.lljit_loader import load_lljit
from cyc.profiler import PROGRESS_LINE_PREFIX

ROOT = Path(__file__).resolve().parents[2]
CY = str(ROOT / "cy")

_CLEAN_SOURCE = "def main() -> int64:\n    return 42\n"
_UNDEFINED_NAME_SOURCE = "def main() -> int64:\n    return unknown_var\n"
_TYPE_MISMATCH_SOURCE = 'def main() -> int64:\n    x: int64 = "text"\n    return x\n'
_TWO_UNDEFINED_NAMES_SOURCE = (
    "def main() -> int64:\n"
    "    a = first_undefined\n"
    "    b = second_undefined\n"
    "    return 0\n"
)
_UNCLOSED_PAREN_SOURCE = "def main() -> int64:\n    x = (1\n    return x\n"
_IMPORTING_ENTRY_SOURCE = (
    "from helper import sub\ndef main() -> int64:\n    return sub(5, 2)\n"
)
_BROKEN_HELPER_SOURCE = (
    "def sub(a: int64, b: int64) -> int64:\n    return a - missing\n"
)


def _write_source(directory: str, name: str, source: str) -> Path:
    """Write a Cy source file into a temporary directory and return its path."""

    path = Path(directory) / name
    _ = path.write_text(source, encoding="utf-8")
    return path


def _escape(path: Path) -> str:
    """Escape a path for use as a literal inside a regular expression."""

    return re.escape(str(path))


class CliDiagnosticOutputIntegrationTests(unittest.TestCase):
    def _require_lljit(self) -> None:
        try:
            load_lljit()
        except Exception as exc:  # noqa: BLE001 - mirrors the project's lljit skip guard
            self.skipTest(f"lljit native backend is unavailable: {exc}")

    def _run_cli(
        self, *args: str, extra_env: Mapping[str, str] | None = None
    ) -> subprocess.CompletedProcess[str]:
        """Run the ``cy`` wrapper like other CLI tests, without inheriting ``PYTHONPATH``."""

        env = os.environ.copy()
        env.pop("PYTHONPATH", None)
        for key, value in (extra_env or {}).items():
            if value:
                env[key] = value
            else:
                env.pop(key, None)
        return subprocess.run(
            [CY, *args],
            cwd=str(ROOT),
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )

    def test_build_reports_located_semantic_error_and_json(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            source = _write_source(tmp, "broken.cy", _UNDEFINED_NAME_SOURCE)
            json_path = Path(tmp) / "diagnostics.json"

            result = self._run_cli(
                "build",
                "-g",
                str(source),
                "-o",
                str(Path(tmp) / "broken"),
                "--diagnostics-json",
                str(json_path),
            )
            payload = json.loads(json_path.read_text(encoding="utf-8"))

        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertEqual(
            result.stderr.splitlines(),
            [f"{source}:2:5: error: Undefined name: unknown_var"],
        )
        self.assertEqual(
            payload["diagnostics"],
            [
                {
                    "path": str(source),
                    "line": 2,
                    "column": 5,
                    "message": "Undefined name: unknown_var",
                }
            ],
        )

    def test_build_reports_errors_inside_imported_modules_at_the_import_site(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            entry = _write_source(tmp, "entry.cy", _IMPORTING_ENTRY_SOURCE)
            helper = _write_source(tmp, "helper.cy", _BROKEN_HELPER_SOURCE)

            result = self._run_cli(
                "build", "-g", str(entry), "-o", str(Path(tmp) / "entry")
            )

        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertRegex(
            result.stderr.splitlines()[0],
            rf"^{_escape(entry)}:1:1: error: Type error in {_escape(helper)}: "
            r"Undefined name: missing$",
        )

    def test_run_reports_every_error_of_the_entry(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            source = _write_source(tmp, "two.cy", _TWO_UNDEFINED_NAMES_SOURCE)

            result = self._run_cli("run", str(source))

        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn(
            f"{source}:2:5: error: Undefined name: first_undefined", result.stderr
        )
        self.assertIn(
            f"{source}:3:5: error: Undefined name: second_undefined", result.stderr
        )

    def test_ir_reports_a_located_type_error(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            source = _write_source(tmp, "typeerr.cy", _TYPE_MISMATCH_SOURCE)

            result = self._run_cli("ir", str(source))

        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertEqual(
            result.stderr.splitlines(),
            [f"{source}:2:5: error: Cannot assign str to int64"],
        )

    def test_build_reports_located_syntax_errors(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            source = _write_source(tmp, "parse.cy", _UNCLOSED_PAREN_SOURCE)

            result = self._run_cli("build", str(source), "-o", str(Path(tmp) / "parse"))

        lines = result.stderr.splitlines()
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertTrue(lines, "a syntax error must be reported")
        located = rf"^{_escape(source)}:\d+:\d+: error: "
        self.assertTrue(all(re.match(located, line) for line in lines), lines)

    def test_progress_stream_lists_top_level_stages_only_when_enabled(self) -> None:
        self._require_lljit()
        with tempfile.TemporaryDirectory() as tmp:
            source = _write_source(tmp, "good.cy", _CLEAN_SOURCE)

            streamed = self._run_cli(
                "build",
                str(source),
                "-o",
                str(Path(tmp) / "good"),
                extra_env={"CY_PROGRESS": "1"},
            )
            # A different output keeps this a real compile: rebuilding the first output would
            # be a build-cache hit and report ``Up to date:`` on stderr.
            silent = self._run_cli(
                "build",
                str(source),
                "-o",
                str(Path(tmp) / "good-silent"),
                extra_env={"CY_PROGRESS": ""},
            )

        self.assertEqual(streamed.returncode, 0, streamed.stderr)
        marker_lines = [
            line
            for line in streamed.stderr.splitlines()
            if line.startswith(PROGRESS_LINE_PREFIX)
        ]
        self.assertEqual(marker_lines, streamed.stderr.splitlines())
        stages = [
            json.loads(line[len(PROGRESS_LINE_PREFIX) :])["stage"]
            for line in marker_lines
        ]
        for stage in (
            "hir.load_semantic",
            "mir.lower",
            "llvm.codegen",
            "build.link_exe",
        ):
            self.assertIn(stage, stages)
        for nested in ("parse.cst", "source.read", "hir.build"):
            self.assertNotIn(nested, stages)
        self.assertEqual(silent.returncode, 0, silent.stderr)
        self.assertEqual(silent.stderr, "")

    def test_successful_build_writes_no_diagnostics_json(self) -> None:
        self._require_lljit()
        with tempfile.TemporaryDirectory() as tmp:
            source = _write_source(tmp, "good.cy", _CLEAN_SOURCE)
            json_path = Path(tmp) / "diagnostics.json"

            result = self._run_cli(
                "build",
                str(source),
                "-o",
                str(Path(tmp) / "good"),
                "--diagnostics-json",
                str(json_path),
            )
            json_written = json_path.exists()

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stderr, "")
        self.assertIn("Built:", result.stdout)
        self.assertFalse(json_written)


if __name__ == "__main__":
    unittest.main()
