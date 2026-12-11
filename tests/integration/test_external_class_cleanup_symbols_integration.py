"""Verify that cleanup symbols for external classes come from actual declarations."""

from __future__ import annotations

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from cyc.build_backend import check_in_process_linker_capabilities
from cyc.compiler import compile_file

_ROOT = Path(__file__).resolve().parents[2]


class ExternalClassCleanupSymbolTests(unittest.TestCase):
    """External aggregate values may only call destructors actually provided by the dependency module."""

    def test_class_without_destructor_in_external_aggregates(self) -> None:
        if not check_in_process_linker_capabilities().available:
            self.skipTest("需要进程内链接器构建原生可执行文件")
        cases = (
            ("list[Box]", "[Box(42)]"),
            ("dict[int64, Box]", "{1: Box(42)}"),
            ("array[list[Box], 1]", "array[list[Box], 1]([[Box(42)]])"),
            ("list[tuple[Box, int64]]", "[(Box(42), 1)]"),
            ("list[variant[Box, int64]]", "[variant[Box, int64](Box(42))]"),
        )
        for return_type, expression in cases:
            with (
                self.subTest(return_type=return_type),
                tempfile.TemporaryDirectory() as tmp,
            ):
                directory = Path(tmp)
                dependency = directory / "dep.cy"
                entry = directory / "main.cy"
                executable = directory / "program"
                dependency.write_text(
                    "class Box:\n"
                    "    value: int64\n"
                    "    def __init__(self, value: int64):\n"
                    "        self.value = value\n\n"
                    f"def make() -> {return_type}:\n"
                    f"    return {expression}\n",
                    encoding="utf-8",
                )
                # Even when only a factory function is imported, the return type must retain the full class declaration.
                entry.write_text(
                    "from dep import make\n\n"
                    "def main() -> int64:\n"
                    "    value = make()\n"
                    "    return 42\n",
                    encoding="utf-8",
                )
                ir = compile_file(
                    str(entry),
                    search_paths=[str(directory), str(_ROOT)],
                    externalize_imported_dependencies=True,
                )
                self.assertNotIn("dep__Box____del__", ir)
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
