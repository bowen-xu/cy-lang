"""Verify that class copy hooks rebind to the current type after re-inference."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from cyc.compiler import compile_file, run_post_inference_hir_passes
from cyc.hir.modules import load_semantic_hir
from cyc.hir.nodes import HirFunction, HirLiteral, HirVarDecl
from cyc.hir.semantic_analysis import new_type_inferrer
from tests.integration.lljit_execution_helpers import run_linked_main_result_isolated

_ROOT = Path(__file__).resolve().parents[2]
_SOURCE = """\
class Box:
    def __init__(self, value: int64):
        self.value = value
    def __assign__(self, other: cref[Box]):
        self.value = other().value + 2
def work(value: Box) -> int64:
    copied = value
    return copied.value
def main() -> int64:
    original = Box(38)
    return work(original)
"""


_DEFAULT_SOURCE = """\
class Box:
    def __init__(self, value: int64):
        self.value = value
    def __assign__(self, other: cref[Box], bonus: int64 = 2):
        self.value = other().value + bonus
def work() -> int64:
    original = Box(40)
    copied = original
    return copied.value
def main() -> int64:
    return work()
"""


class ClassAssignReinferenceTests(unittest.TestCase):
    """Verify that parameters and local declarations each restore valid hooks."""

    def test_parameter_and_initializer_hooks_are_rebound_after_reset(self) -> None:
        with tempfile.TemporaryDirectory() as directory_name:
            entry = Path(directory_name) / "main.cy"
            _ = entry.write_text(_SOURCE, encoding="utf-8")
            compiled: dict[str, object] = {}
            module = run_post_inference_hir_passes(
                load_semantic_hir(
                    str(entry),
                    search_paths=[directory_name, str(_ROOT)],
                    compiled=compiled,
                )
            )
            function = next(
                item
                for item in module.declarations
                if isinstance(item, HirFunction)
                and item.name.startswith("work__class_value_")
            )
            copied = next(
                item
                for item in function.body
                if isinstance(item, HirVarDecl) and item.name == "copied"
            )
            self.assertIsNotNone(function.params[0].class_assign_function)
            self.assertIsNotNone(copied.class_assign_function)
            inferrer = new_type_inferrer()
            inferrer.type_check_clear_inferred_function(function)
            self.assertIsNone(function.params[0].class_assign_function)
            self.assertIsNone(copied.class_assign_function)
            _ = inferrer.infer(module)
            self.assertIsNotNone(function.params[0].class_assign_function)
            self.assertIsNotNone(copied.class_assign_function)
            for level in (0, 2):
                with self.subTest(level=level):
                    ir = compile_file(
                        str(entry),
                        search_paths=[directory_name, str(_ROOT)],
                        compiled=compiled,
                        opt_level=level,
                    )
                    result = run_linked_main_result_isolated(
                        ir, module_name=f"class_assign_reinfer_{level}", opt_level=level
                    )
                    self.assertEqual(result.returncode, 42, result.stderr)

    def test_initializer_hook_default_is_rebound_after_reset(self) -> None:
        with tempfile.TemporaryDirectory() as directory_name:
            entry = Path(directory_name) / "main.cy"
            _ = entry.write_text(_DEFAULT_SOURCE, encoding="utf-8")
            compiled: dict[str, object] = {}
            module = run_post_inference_hir_passes(
                load_semantic_hir(
                    str(entry),
                    search_paths=[directory_name, str(_ROOT)],
                    compiled=compiled,
                )
            )
            function = next(
                item
                for item in module.declarations
                if isinstance(item, HirFunction) and item.name == "work"
            )
            copied = next(
                item
                for item in function.body
                if isinstance(item, HirVarDecl) and item.name == "copied"
            )
            self.assertEqual(len(copied.class_assign_arguments), 2)
            inferrer = new_type_inferrer()
            inferrer.type_check_clear_inferred_function(function)
            self.assertIsNone(copied.class_assign_function)
            self.assertEqual(copied.class_assign_arguments, [])
            _ = inferrer.infer(module)
            self.assertIsNotNone(copied.class_assign_function)
            self.assertEqual(len(copied.class_assign_arguments), 2)
            default = copied.class_assign_arguments[1]
            self.assertIsInstance(default, HirLiteral)
            assert isinstance(default, HirLiteral)
            self.assertEqual(default.value, 2)
            for level in (0, 2):
                with self.subTest(level=level):
                    ir = compile_file(
                        str(entry),
                        search_paths=[directory_name, str(_ROOT)],
                        compiled=compiled,
                        opt_level=level,
                    )
                    result = run_linked_main_result_isolated(
                        ir,
                        module_name=f"class_assign_default_reinfer_{level}",
                        opt_level=level,
                    )
                    self.assertEqual(result.returncode, 42, result.stderr)
