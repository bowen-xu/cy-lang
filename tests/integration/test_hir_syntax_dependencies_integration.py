"""Verify cross-module dependencies in runtime syntax child nodes."""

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

_CASES: dict[str, tuple[dict[str, str], str, int]] = {
    "bare_ref": (
        {
            "dep": """value: int64 = 42
"""
        },
        """from dep import value
def main() -> int64:
    p: ref[int64] = ref(value)
    return p()
""",
        42,
    ),
    "bare_cref": (
        {
            "dep": """value: int64 = 42
"""
        },
        """from dep import value
def main() -> int64:
    p: cref[int64] = cref(value)
    return p + 0
""",
        42,
    ),
    "namespace_same_name": (
        {
            "alpha": """value: int64 = 4
""",
            "beta": """value: int64 = 2
""",
        },
        """from alpha import value as firstvalue
from beta import value as secondvalue
value: int64 = 7
def main() -> int64:
    first: ref[int64] = ref(firstvalue)
    second: cref[int64] = cref(secondvalue)
    return first() * 10 + second + value - 7
""",
        42,
    ),
    "attribute": (
        {
            "dep": """class Box:
    value: int64
    def __init__(self):
        self.value = 42
box = Box()
"""
        },
        """from dep import box
def main() -> int64:
    value: ref[int64] = ref(box.value)
    return value()
""",
        42,
    ),
    "subscript": (
        {
            "dep": """values: list[int64] = [1, 42]
"""
        },
        """from dep import values
def main() -> int64:
    value: cref[int64] = cref(values[1])
    return value + 0
""",
        42,
    ),
    "slice_bounds": (
        {
            "dep": """start: int64 = 1
stop: int64 = 2
"""
        },
        """from dep import start, stop
def main() -> int64:
    values: list[int64] = [3, 42, 5]
    result = values[start:stop]
    return result[0]
""",
        42,
    ),
    "array_element": (
        {
            "dep": """value: int64 = 42
"""
        },
        """from dep import value
def main() -> int64:
    values: array[int64, 1] = array[int64, 1]([value])
    return values[0]
""",
        42,
    ),
    "delete_target": (
        {
            "dep": """class Box:
    value: int64
    def __init__(self):
        self.value = 42
pointer: ref[Box] = new Box()
"""
        },
        """from dep import pointer, Box
def main() -> int64:
    del pointer
    return 42
""",
        42,
    ),
    "call_target": (
        {
            "dep": """class Box:
    value: int64
    def __init__(self):
        self.value = 42
box = Box()
def get() -> ref[Box]:
    return ref(box)
"""
        },
        """from dep import get, Box
def main() -> int64:
    value: ref[int64] = ref(get().value)
    return value()
""",
        42,
    ),
}


_UNUSED_DEFAULT: tuple[dict[str, str], str, int] = (
    {
        "dep": """class Box:
    values: list[int64]
    def __init__(self):
        self.values = [1]
def bad() -> int64:
    box = Box()
    return box.values[0]
"""
    },
    """from dep import bad
def main() -> int64:
    def unused(value: int64 = bad()) -> int64:
        return value
    return 42
""",
    42,
)


class HirSyntaxDependencyIntegrationTests(unittest.TestCase):
    """External dependencies must be discovered along actually evaluated expressions without scanning uncalled default values."""

    def test_imported_runtime_expression_dependencies(self) -> None:
        for name, (modules, source, expected) in _CASES.items():
            with self.subTest(case=name), tempfile.TemporaryDirectory() as tmp:
                directory = Path(tmp)
                for module, content in modules.items():
                    _ = (directory / f"{module}.cy").write_text(
                        textwrap.dedent(content).lstrip(), encoding="utf-8"
                    )
                entry = directory / "main.cy"
                _ = entry.write_text(textwrap.dedent(source).lstrip(), encoding="utf-8")
                ir = compile_file(str(entry), search_paths=[str(directory), str(_ROOT)])
                jit = run_linked_main_result_isolated(
                    ir, module_name=f"syntax_dependency_{name}"
                )
                self.assertFalse(jit.stderr, jit.stderr)
                self.assertEqual(jit.returncode, expected)
                if not check_in_process_linker_capabilities().available:
                    continue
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
                self.assertEqual(native.returncode, expected, native.stderr)

    def test_uncalled_nested_default_does_not_add_jit_dependency(self) -> None:
        modules, source, expected = _UNUSED_DEFAULT
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            for module, content in modules.items():
                _ = (directory / f"{module}.cy").write_text(
                    textwrap.dedent(content).lstrip(), encoding="utf-8"
                )
            entry = directory / "main.cy"
            _ = entry.write_text(textwrap.dedent(source).lstrip(), encoding="utf-8")
            ir = compile_file(str(entry), search_paths=[str(directory), str(_ROOT)])
            result = run_linked_main_result_isolated(ir, module_name="unused_default")
            self.assertFalse(result.stderr, result.stderr)
            self.assertEqual(result.returncode, expected)
