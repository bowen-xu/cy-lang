"""Verify that default arguments of generic instances are substituted with concrete types while templates remain independent."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from cyc.compiler import compile_file
from cyc.hir.modules import load_semantic_hir
from cyc.hir.nodes import HirCall, HirClass, HirFunction, HirNameRef
from tests.integration.lljit_execution_helpers import run_linked_main_result_isolated

_ROOT = Path(__file__).resolve().parents[2]


class GenericDefaultTypeSubstitutionTests(unittest.TestCase):
    """Cover templates across functions, methods, multiple instantiations, call expansion, and caching."""

    def _run_source(self, source: str) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            entry = Path(tmp) / "main.cy"
            _ = entry.write_text(source, encoding="utf-8")
            for gate in ("off", "audit"):
                with self.subTest(gate=gate):
                    ir = compile_file(
                        str(entry),
                        search_paths=[tmp, str(_ROOT)],
                        compiled={},
                        typeflow_return_gate=gate,
                    )
                    result = run_linked_main_result_isolated(
                        ir, module_name="generic_default_type"
                    )
                    self.assertEqual(result.returncode, 42, result.stderr)
                    self.assertFalse(result.stderr)

    def test_function_defaults_substitute_multiple_types_and_nested_expressions(
        self,
    ) -> None:
        self._run_source(
            "@overload\n"
            + "def zero[T](seed: T, value: T = T()) -> T:\n    return value\n"
            + "def is_zero_type[T](seed: T, ok: bool = isinstance(T(), T)) -> bool:\n"
            + "    return ok\n"
            + "def main() -> int64:\n"
            + "    if zero(True):\n        return 1\n"
            + '    if is_zero_type(3):\n        return zero(**{"seed": 3}) + 42\n'
            + "    return 0\n"
        )

    def test_class_constructor_and_overloaded_method_defaults_use_type_arguments(
        self,
    ) -> None:
        self._run_source(
            "class Box[T]:\n"
            + "    value: T\n"
            + "    def __init__(self, value: T = T()):\n        self.value = value\n"
            + "    @overload\n"
            + "    def get(self, values: list[T] = [T()]) -> T:\n"
            + "        return values[0]\n"
            + "def main() -> int64:\n"
            + "    a = Box[bool]()\n"
            + "    b = Box[int64](value=42)\n"
            + "    if a.value or a.get():\n        return 1\n"
            + "    return b.value + b.get()\n"
        )

    def test_interface_slot_specialization_substitutes_the_copied_default(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            entry = Path(tmp) / "main.cy"
            _ = entry.write_text(
                "class Runner:\n"
                + "    @interface\n"
                + "    def run(self, value: int64) -> int64: ...\n"
                + "class Impl:\n"
                + "    def __init__(self):\n        pass\n"
                + "    def run[T](self, value: T, extra: T = T()) -> int64:\n"
                + "        return value + extra\n"
                + "def main() -> int64:\n"
                + "    obj = Impl()\n"
                + "    return vref[Runner](obj).run(42)\n",
                encoding="utf-8",
            )
            module = load_semantic_hir(str(entry), search_paths=[tmp, str(_ROOT)])
            implementation = next(
                item
                for item in module.declarations
                if isinstance(item, HirClass) and item.name == "Impl"
            )
            template = next(
                item
                for item in implementation.members
                if isinstance(item, HirFunction) and item.name == "run"
            )
            instance = next(
                item
                for item in implementation.members
                if isinstance(item, HirFunction)
                and item.specialization.is_generated_instance()
            )
            original = template.params[2].default
            default = instance.params[2].default
            self.assertIsNot(original, default)
            self.assertIsInstance(original, HirCall)
            self.assertIsInstance(default, HirCall)
            assert isinstance(original, HirCall) and isinstance(default, HirCall)
            self.assertIsInstance(original.callee, HirNameRef)
            self.assertIsInstance(default.callee, HirNameRef)
            assert isinstance(original.callee, HirNameRef)
            assert isinstance(default.callee, HirNameRef)
            self.assertIsNone(original.callee.generic_type_object_type)
            self.assertEqual(str(default.callee.generic_type_object_type), "int64")

    def test_shared_cache_preserves_class_and_function_templates_in_both_orders(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            dependency = directory / "dep.cy"
            _ = dependency.write_text(
                "class Box[T]:\n"
                + "    value: T\n"
                + "    def __init__(self, value: T = T()):\n        self.value = value\n"
                + "def zero[T](seed: T, value: T = T()) -> T:\n    return value\n",
                encoding="utf-8",
            )
            _ = (directory / "first.cy").write_text(
                "from dep import Box, zero\n"
                + "def main() -> int64:\n"
                + "    box = Box[int64]()\n"
                + "    return box.value + zero(5) + 42\n",
                encoding="utf-8",
            )
            _ = (directory / "second.cy").write_text(
                "from dep import Box as One\n"
                + "from dep import Box as Two\n"
                + "from dep import zero as alias\n"
                + "def main() -> int64:\n"
                + "    a = One[bool]()\n    b = Two[int64]()\n"
                + "    if a.value or alias(True):\n        return 1\n"
                + "    return b.value + 42\n",
                encoding="utf-8",
            )
            for order in (("first", "second"), ("second", "first")):
                with self.subTest(order=order):
                    cache: dict[str, object] = {}
                    module = load_semantic_hir(
                        str(dependency),
                        search_paths=[tmp, str(_ROOT)],
                        compiled=cache,
                        include_entry_declarations=False,
                    )
                    template = next(
                        item
                        for item in module.declarations
                        if isinstance(item, HirClass) and item.name == "Box"
                    )
                    constructor = next(
                        item
                        for item in template.members
                        if isinstance(item, HirFunction) and item.name == "__init__"
                    )
                    function = next(
                        item
                        for item in module.declarations
                        if isinstance(item, HirFunction) and item.name == "zero"
                    )
                    defaults = (
                        constructor.params[1].default,
                        function.params[1].default,
                    )
                    for name in order:
                        ir = compile_file(
                            str(directory / f"{name}.cy"),
                            search_paths=[tmp, str(_ROOT)],
                            compiled=cache,
                        )
                        result = run_linked_main_result_isolated(
                            ir, module_name="generic_default_cache"
                        )
                        self.assertEqual(result.returncode, 42, result.stderr)
                        for original, current in zip(
                            defaults,
                            (constructor.params[1].default, function.params[1].default),
                        ):
                            self.assertIs(current, original)
                            self.assertIsInstance(current, HirCall)
                            assert isinstance(current, HirCall)
                            self.assertIsInstance(current.callee, HirNameRef)
                            assert isinstance(current.callee, HirNameRef)
                            self.assertEqual(current.callee.name, "T")
                            self.assertIsNone(current.callee.generic_type_object_type)
                            self.assertIsNone(current.callee.resolved_type)
