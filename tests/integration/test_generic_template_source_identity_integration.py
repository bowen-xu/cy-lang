"""Verify that imported generic templates preserve their origin identity after semantic cloning."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from cyc.compiler import CompileError, compile_file
from tests.integration.lljit_execution_helpers import run_linked_main_result_isolated

_ROOT = Path(__file__).resolve().parents[2]
_CLASS = (
    "class Box[T]:\n"
    + "    value: T\n"
    + "    def __init__(self, value: T):\n        self.value = value\n"
)


class GenericTemplateSourceIdentityTests(unittest.TestCase):
    """Origin identity allows comparing templates, but different origins or concrete instantiations must not be treated as equal."""

    def test_imported_template_survives_generic_caller_copy(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            _ = (directory / "dep.cy").write_text(_CLASS, encoding="utf-8")
            entry = directory / "main.cy"
            _ = entry.write_text(
                "from dep import Box\n"
                + "def use[T](unused: T) -> int64:\n"
                + "    t: type[Box[int64]] = Box\n"
                + "    result = t(42)\n"
                + "    return result.value\n"
                + "def main() -> int64:\n    return use(1)\n",
                encoding="utf-8",
            )
            for gate in ("off", "audit"):
                with self.subTest(gate=gate):
                    ir = compile_file(
                        str(entry),
                        search_paths=[tmp, str(_ROOT)],
                        compiled={},
                        typeflow_return_gate=gate,
                    )
                    result = run_linked_main_result_isolated(
                        ir, module_name="template_source"
                    )
                    self.assertEqual(result.returncode, 42, result.stderr)
                    self.assertFalse(result.stderr)

    def test_different_source_templates_are_not_interchangeable(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            for name in ("left", "right"):
                _ = (directory / f"{name}.cy").write_text(_CLASS, encoding="utf-8")
            entry = directory / "main.cy"
            _ = entry.write_text(
                "from left import Box as First\n"
                + "from right import Box as Second\n"
                + "def use[T](unused: T) -> int64:\n"
                + "    t: type[First[int64]] = Second\n"
                + "    return 42\n"
                + "def main() -> int64:\n    return use(1)\n",
                encoding="utf-8",
            )
            with self.assertRaises(CompileError):
                _ = compile_file(
                    str(entry), search_paths=[tmp, str(_ROOT)], compiled={}
                )

    def test_different_concrete_type_arguments_are_not_interchangeable(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            _ = (directory / "dep.cy").write_text(_CLASS, encoding="utf-8")
            entry = directory / "main.cy"
            _ = entry.write_text(
                "from dep import Box\n"
                + "def use[T](unused: T) -> int64:\n"
                + "    t: type[Box[int64]] = Box[bool]\n"
                + "    return 42\n"
                + "def main() -> int64:\n    return use(1)\n",
                encoding="utf-8",
            )
            with self.assertRaises(CompileError):
                _ = compile_file(
                    str(entry), search_paths=[tmp, str(_ROOT)], compiled={}
                )
