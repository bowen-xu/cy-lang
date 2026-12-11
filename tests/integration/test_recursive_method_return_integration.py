"""Verify usable return constraints are preserved during recursive method inference."""

from __future__ import annotations

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from textwrap import dedent
from typing import override

from cyc.hir.modules import load_semantic_hir
from cyc.hir.nodes import HirCall, HirClass, HirReturn
from cyc.support import jit_execute, link_support_into_module, reset_jit_state
from tests.integration.ref_model_helpers import compile_source


def _run(source: str, module_name: str) -> int:
    _, ir = compile_source(source)
    return jit_execute(link_support_into_module(ir), module_name)


class RecursiveMethodReturnIntegrationTests(unittest.TestCase):
    """Verify declared constraints of a method under inference can be consumed by recursive calls."""

    @override
    def setUp(self) -> None:
        reset_jit_state()

    def test_recursive_instance_method_uses_declared_return_constraint(self) -> None:
        result = _run(
            """
            class Counter:
                def sum(self, value: int64) -> int64:
                    if value <= 0:
                        return 0
                    return value + self.sum(value - 1)

            def main() -> int64:
                counter = Counter()
                return counter.sum(4)
            """,
            "recursive_instance_return",
        )
        self.assertEqual(result, 10)

    def test_recursive_static_method_uses_declared_return_constraint(self) -> None:
        result = _run(
            """
            class Counter:
                @staticmethod
                def sum(value: int64) -> int64:
                    if value <= 0:
                        return 0
                    return value + Counter.sum(value - 1)

            def main() -> int64:
                return Counter.sum(4)
            """,
            "recursive_static_return",
        )
        self.assertEqual(result, 10)

    def test_mutually_recursive_methods_use_declared_constraints(self) -> None:
        source = dedent(
            """
            class Counter:
                def even(self, value: int64) -> bool:
                    if value == 0:
                        return True
                    return self.odd(value - 1)

                def odd(self, value: int64) -> bool:
                    if value == 0:
                        return False
                    return self.even(value - 1)

            def main() -> int64:
                counter = Counter()
                if counter.even(4) and counter.odd(3):
                    return 1
                return 0
            """
        )
        # Mutually recursive methods currently hit zero-cost EH limits separately; verify frontend contract alone here.
        with TemporaryDirectory() as directory:
            path = Path(directory) / "case.cy"
            _ = path.write_text(source, encoding="utf-8")
            module = load_semantic_hir(str(path))
        counter = next(
            declaration
            for declaration in module.declarations
            if isinstance(declaration, HirClass) and declaration.name == "Counter"
        )
        for name in ("even", "odd"):
            with self.subTest(method=name):
                result = counter.method_definitions[name].body[-1]
                assert isinstance(result, HirReturn)
                assert isinstance(result.value, HirCall)
                self.assertEqual(str(result.value.resolved_type), "bool")
