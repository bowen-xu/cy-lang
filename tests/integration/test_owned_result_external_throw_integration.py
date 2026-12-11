"""Propagate exceptions and clean up enclosing scopes when cross-module dynamic object destruction fails."""

from __future__ import annotations

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from cyc.build_backend import check_in_process_linker_capabilities
from cyc.compiler import compile_file
from tests.integration.lljit_execution_helpers import run_linked_main_result_isolated

_ROOT = Path(__file__).resolve().parents[2]
_DEP = """
count: int64 = 0
class Dog:
    def __init__(self):
        pass
    def __del__(self):
        global count
        count = count + 1
        raise ValueError("drop")
    def speak(self) -> int64:
        return 42
def destroyed() -> int64:
    return count
"""
_ENTRY = """
from dep import Dog, destroyed
guards: int64 = 0
class Speaker:
    @interface
    def speak(self) -> int64: ...
class Guard:
    def __init__(self):
        pass
    def __del__(self):
        global guards
        guards = guards + 1
def exercise() -> int64:
    guard = Guard()
    t: type[Speaker] = Dog
    item = vref[Speaker](t())
    return item.speak()
def main() -> int64:
    try:
        code = exercise()
        if code == 42:
            return destroyed() * 10 + guards
        return code
    except ValueError:
        return 99
"""


class OwnedResultExternalThrowTests(unittest.TestCase):
    """Cross-object destructor exceptions report Python unraisable to stderr, execute once, and clean up enclosing owners."""

    def test_external_destructor_exception(self) -> None:
        expected_stderr = "Exception ignored in: Dog.__del__\nValueError: drop\n"
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            _ = (directory / "dep.cy").write_text(_DEP.lstrip(), encoding="utf-8")
            entry = directory / "main.cy"
            _ = entry.write_text(_ENTRY.lstrip(), encoding="utf-8")
            ir = compile_file(str(entry), search_paths=[str(directory), str(_ROOT)])
            result = run_linked_main_result_isolated(
                ir, module_name="external_owned_throw"
            )
            self.assertEqual(result.stderr, expected_stderr)
            self.assertEqual(result.returncode, 11)
            if not check_in_process_linker_capabilities().available:
                self.skipTest("需要 native object linker")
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
            self.assertEqual(native.returncode, 11, native.stderr)
