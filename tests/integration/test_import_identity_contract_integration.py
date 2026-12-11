"""Verify existing symbol and caching contracts across multiple import forms from the same source."""

from __future__ import annotations

import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from cyc.build_backend import check_in_process_linker_capabilities
from cyc.compiler import compile_file
from cyc.hir.modules import load_semantic_hir
from tests.integration.lljit_execution_helpers import run_linked_main_result_isolated

_ROOT = Path(__file__).resolve().parents[2]


class ImportIdentityContractIntegrationTests(unittest.TestCase):
    """Document external behaviors that must be preserved when migrating declaration identity and import bindings."""

    def test_same_function_imported_in_two_forms_runs_in_lljit(self) -> None:
        for imports in (
            "import dep\nfrom dep import value\n",
            "from dep import value\nimport dep\n",
        ):
            with self.subTest(imports=imports), tempfile.TemporaryDirectory() as tmp:
                directory = Path(tmp)
                _ = (directory / "dep.cy").write_text(
                    "def value() -> int64:\n    return 21\n", encoding="utf-8"
                )
                entry = directory / "main.cy"
                _ = entry.write_text(
                    imports
                    + "def main() -> int64:\n"
                    + "    return dep.value() + value()\n",
                    encoding="utf-8",
                )
                ir = compile_file(
                    str(entry), search_paths=[tmp, str(_ROOT)], compiled={}
                )
                result = run_linked_main_result_isolated(ir, module_name="dual_import")
                self.assertEqual(result.returncode, 42, result.stderr)
                self.assertFalse(result.stderr)

    def test_two_imported_function_values_run_in_lljit(self) -> None:
        for imports in (
            "import dep\nfrom dep import value\n",
            "from dep import value\nimport dep\n",
        ):
            with self.subTest(imports=imports), tempfile.TemporaryDirectory() as tmp:
                entry = _write_import_program(Path(tmp), imports, function_values=True)
                ir = compile_file(
                    str(entry), search_paths=[tmp, str(_ROOT)], compiled={}
                )
                result = run_linked_main_result_isolated(ir, module_name="dual_values")
                self.assertEqual(result.returncode, 42, result.stderr)
                self.assertFalse(result.stderr)

    def test_two_import_bindings_run_in_separate_objects(self) -> None:
        if not check_in_process_linker_capabilities().available:
            self.skipTest("缺少项目支持的进程内链接能力")
        for function_values in (False, True):
            for imports in (
                "import dep\nfrom dep import value\n",
                "from dep import value\nimport dep\n",
            ):
                with (
                    self.subTest(imports=imports, function_values=function_values),
                    tempfile.TemporaryDirectory() as tmp,
                ):
                    directory = Path(tmp)
                    entry = _write_import_program(
                        directory, imports, function_values=function_values
                    )
                    executable = directory / "program"
                    build = subprocess.run(
                        [
                            sys.executable,
                            "-m",
                            "cyc.main",
                            "build",
                            "--dependency-source-imports",
                            str(entry),
                            "-o",
                            str(executable),
                        ],
                        cwd=_ROOT,
                        capture_output=True,
                        text=True,
                        check=False,
                    )
                    self.assertEqual(build.returncode, 0, build.stderr)
                    result = subprocess.run(
                        [str(executable)], capture_output=True, text=True, check=False
                    )
                    self.assertEqual(result.returncode, 42, result.stderr)
                    nm = shutil.which("nm")
                    if nm is not None:
                        symbols = subprocess.run(
                            [nm, "-g", str(executable)],
                            capture_output=True,
                            text=True,
                            check=True,
                        ).stdout
                        self.assertRegex(symbols, r"(?m)\bT\s+_?dep__value$")

    def test_repeated_semantic_load_returns_the_cached_entry(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            entry = Path(tmp) / "main.cy"
            _ = entry.write_text(
                "def main() -> int64:\n    return 42\n", encoding="utf-8"
            )
            cache: dict[str, object] = {}
            first = load_semantic_hir(
                str(entry), search_paths=[tmp, str(_ROOT)], compiled=cache
            )
            second = load_semantic_hir(
                str(entry), search_paths=[tmp, str(_ROOT)], compiled=cache
            )
            self.assertIs(first, second)
            self.assertTrue(any(value is first for value in cache.values()))


def _write_import_program(
    directory: Path, imports: str, *, function_values: bool
) -> Path:
    _ = (directory / "dep.cy").write_text(
        "def value() -> int64:\n    return 21\n", encoding="utf-8"
    )
    entry = directory / "main.cy"
    body = (
        "    a: callable[[], int64] = dep.value\n"
        + "    b: callable[[], int64] = value\n"
        + "    return a() + b()\n"
        if function_values
        else "    return dep.value() + value()\n"
    )
    _ = entry.write_text(imports + "def main() -> int64:\n" + body, encoding="utf-8")
    return entry
