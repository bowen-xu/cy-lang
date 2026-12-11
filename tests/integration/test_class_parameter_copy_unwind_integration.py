"""Verify cross-function resource cleanup when a value-parameter copy hook throws."""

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
_LOCAL_SOURCE = """
live: int64 = 0
class Guard:
    def __init__(self):
        global live
        live = live + 1
    def __assign__(self, other: cref[Guard]):
        global live
        live = live + 1
    def __del__(self):
        global live
        live = live - 1
class Box:
    def __init__(self):
        pass
    def __assign__(self, other: cref[Box]):
        raise ValueError("failed")
def take(guard: Guard, box: Box):
    pass
def work():
    guard = Guard()
    box = Box()
    take(guard, box)
def main() -> int64:
    try:
        work()
    except ValueError:
        if live == 0:
            return 42
        return live
    return 0
"""
_MODULE_SOURCE = """
from dep import Box
live: int64 = 0
class Guard:
    def __init__(self):
        global live
        live = live + 1
    def __del__(self):
        global live
        live = live - 1
def take(value: Box) -> int64:
    return value.value
def work() -> int64:
    item = Box(40)
    guard = Guard()
    return take(item)
def main() -> int64:
    try:
        return work()
    except ValueError:
        if live == 0:
            return 42
        return 0
"""
_DEPENDENCY_SOURCE = """
class Box:
    value: int64
    def __init__(self, value: int64):
        self.value = value
    def __assign__(self, other: cref[Box]):
        raise ValueError("failed")
"""


class ClassParameterCopyUnwindTests(unittest.TestCase):
    """Implicit copies participate in caller exception effects and cleanup of completed parameters."""

    def test_throwing_copy_cleans_completed_parameters_and_caller(self) -> None:
        self._check_program(_LOCAL_SOURCE)

    def test_imported_copy_cleans_caller(self) -> None:
        self._check_program(_MODULE_SOURCE, dependency=_DEPENDENCY_SOURCE)

    def test_recursive_copy_failure_cleans_completed_parameters(self) -> None:
        recursive = """\
def explode(depth: int64):
    if depth == 0:
        raise ValueError("failed")
    explode(depth - 1)
"""
        source = recursive + _LOCAL_SOURCE.replace(
            'raise ValueError("failed")', "explode(2)"
        )
        self._check_program(source)

    def test_body_catch_does_not_consume_parameter_copy_exception(self) -> None:
        source = _LOCAL_SOURCE.replace(
            "def take(guard: Guard, box: Box):\n    pass\n",
            "def take(guard: Guard, box: Box):\n    try:\n        pass\n"
            + "    except ValueError:\n        pass\n",
        )
        self._check_program(source)

    def test_copy_failure_unwinds_through_caller_finally(self) -> None:
        source = "finalized: int64 = 0\n" + _LOCAL_SOURCE.replace(
            "    take(guard, box)\n",
            "    try:\n        take(guard, box)\n    finally:\n"
            + "        global finalized\n        finalized = finalized + 1\n",
        ).replace("if live == 0:", "if live == 0 and finalized == 1:")
        self._check_program(source)

    def test_copy_failure_propagates_through_multiple_callers(self) -> None:
        source = _LOCAL_SOURCE.replace(
            "def main() -> int64:\n",
            "def middle():\n    guard = Guard()\n    work()\ndef main() -> int64:\n",
        ).replace(
            "        work()\n    except ValueError:",
            "        middle()\n    except ValueError:",
        )
        self._check_program(source)

    def test_failed_parameter_copy_does_not_destroy_uninitialized_target(self) -> None:
        source = _LOCAL_SOURCE.replace(
            "live: int64 = 0\n", "live: int64 = 0\ndestroyed: int64 = 0\n", 1
        ).replace(
            "class Box:\n    def __init__(self):\n        pass\n",
            "class Box:\n    def __init__(self):\n        pass\n"
            + "    def __del__(self):\n        global destroyed\n"
            + "        destroyed = destroyed + 1\n",
        ).replace("if live == 0:", "if live == 0 and destroyed == 1:")
        self._check_program(source)

    def _check_program(self, source: str, *, dependency: str | None = None) -> None:
        with tempfile.TemporaryDirectory() as directory_name:
            directory = Path(directory_name)
            main_path = directory / "main.cy"
            _ = main_path.write_text(source, encoding="utf-8")
            if dependency is not None:
                _ = (directory / "dep.cy").write_text(dependency, encoding="utf-8")
            for level in (0, 2):
                with self.subTest(backend="lljit", level=level):
                    ir = compile_file(
                        str(main_path),
                        search_paths=[directory_name, str(_ROOT)],
                        compiled={},
                        opt_level=level,
                    )
                    result = run_linked_main_result_isolated(
                        ir,
                        module_name=f"class_parameter_unwind_{level}",
                        opt_level=level,
                    )
                    self.assertEqual(result.returncode, 42, result.stderr)
                if not check_in_process_linker_capabilities().available:
                    continue
                with self.subTest(backend="native", level=level):
                    executable = directory / f"program_{level}"
                    command = [sys.executable, "-m", "cyc.main", "build", f"-O{level}"]
                    if dependency is not None:
                        command.append("--dependency-source-imports")
                    command.extend([str(main_path), "-o", str(executable)])
                    result = subprocess.run(
                        command, cwd=_ROOT, capture_output=True, text=True, check=False
                    )
                    self.assertEqual(result.returncode, 0, result.stderr)
                    result = subprocess.run(
                        [str(executable)], capture_output=True, text=True, check=False
                    )
                    self.assertEqual(result.returncode, 42, result.stderr)
