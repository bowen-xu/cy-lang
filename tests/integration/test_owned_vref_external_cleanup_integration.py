"""Cross-module field cleanup for dynamic owned results."""

from __future__ import annotations

import subprocess
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path

from cyc.build_backend import check_in_process_linker_capabilities
from cyc.compiler import compile_file
from tests.integration.lljit_execution_helpers import run_linked_main_result_isolated

_ROOT = Path(__file__).resolve().parents[2]
_DEPENDENCY = """
destroyed: int64 = 0
class Child:
    def __init__(self):
        pass
    def __del__(self):
        global destroyed
        destroyed = destroyed + 1
class Dog:
    child: Child
    def __init__(self):
        self.child = Child()
    def speak(self) -> int64:
        return 42
def count() -> int64:
    return destroyed
"""
_ENTRY = """
from dep import Dog, count
class Speaker:
    @interface
    def speak(self) -> int64: ...
def exercise() -> int64:
    t: type[Speaker] = Dog
    item = vref[Speaker](t())
    return item.speak()
def main() -> int64:
    value = exercise()
    return count() * 10 + (value == 42)
"""

_THROW_DEPENDENCY = """
trace: int64 = 0
class Child:
    id: int64
    def __init__(self, value: int64):
        self.id = value
    def __del__(self):
        global trace
        trace = trace * 10 + self.id
        if self.id == 2:
            raise ValueError("child")
class Dog:
    first: Child
    second: Child
    def __init__(self):
        self.first = Child(1)
        self.second = Child(2)
    def __del__(self):
        global trace
        trace = trace * 10 + 9
    def speak(self) -> int64:
        return 42
def clear():
    global trace
    trace = 0
def value() -> int64:
    return trace
"""
_THROW_ENTRY = """
from dep import Dog, clear, value
class Speaker:
    @interface
    def speak(self) -> int64: ...
def exercise() -> int64:
    t: type[Speaker] = Dog
    item = vref[Speaker](t())
    clear()
    return item.speak()
def main() -> int64:
    try:
        code = exercise()
        if code == 42 and value() == 921:
            return 42
        return value()
    except ValueError:
        return 99
"""


class OwnedVrefExternalCleanupTests(unittest.TestCase):
    """Field destruction for imported classes is also described by the defining module's descriptor."""

    def test_external_class_field_cleanup(self) -> None:
        cases = (
            ("normal", _DEPENDENCY, _ENTRY, 11, ""),
            (
                "throw",
                _THROW_DEPENDENCY,
                _THROW_ENTRY,
                42,
                "Exception ignored in: Child.__del__\nValueError: child\n",
            ),
        )
        for name, dependency, source, expected, expected_stderr in cases:
            with self.subTest(case=name):
                self._check_case(
                    dependency,
                    source,
                    expected,
                    expected_stderr=expected_stderr,
                )

    def _check_case(
        self,
        dependency: str,
        source: str,
        expected: int,
        *,
        expected_stderr: str = "",
    ) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            _ = (directory / "dep.cy").write_text(
                textwrap.dedent(dependency).lstrip(), encoding="utf-8"
            )
            entry = directory / "main.cy"
            _ = entry.write_text(textwrap.dedent(source).lstrip(), encoding="utf-8")
            ir = compile_file(str(entry), search_paths=[str(directory), str(_ROOT)])
            result = run_linked_main_result_isolated(
                ir, module_name="external_vref_drop"
            )
            self.assertEqual(result.stderr, expected_stderr)
            self.assertEqual(result.returncode, expected)
            if not check_in_process_linker_capabilities().available:
                self.skipTest("本环境不支持 native object linker")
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
            native = subprocess.run(
                [str(executable)], capture_output=True, text=True, check=False
            )
            self.assertEqual(native.stderr, expected_stderr)
            self.assertEqual(native.returncode, expected, native.stderr)
