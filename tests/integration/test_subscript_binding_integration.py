"""Verify subscript and generic type alias disambiguation in nested control flow."""

from __future__ import annotations

import unittest
from typing import override

from cyc.support import jit_execute, link_support_into_module, reset_jit_state
from tests.integration.ref_model_helpers import compile_source


def _run(source: str, module_name: str) -> int:
    _, ir = compile_source(source)
    return jit_execute(link_support_into_module(ir), module_name)


class SubscriptBindingIntegrationTests(unittest.TestCase):
    """Verify disambiguated statements are preserved across control flow blocks."""

    @override
    def setUp(self) -> None:
        reset_jit_state()

    def test_while_body_uses_value_subscript_after_disambiguation(self) -> None:
        result = _run(
            """
            def main() -> int64:
                values: list[int64] = [7, 8]
                index = 0
                total = 0
                while index < 2:
                    element = values[index]
                    total = total + element
                    index = index + 1
                return total
            """,
            "while_subscript_binding",
        )
        self.assertEqual(result, 15)

    def test_match_case_uses_value_subscript_after_disambiguation(self) -> None:
        result = _run(
            """
            def main() -> int64:
                values: list[int64] = [7, 8]
                index = 1
                match index:
                    case 1:
                        element = values[index]
                        return element
                    case _:
                        return 0
            """,
            "match_subscript_binding",
        )
        self.assertEqual(result, 8)

    def test_generic_type_alias_inside_while_remains_a_type(self) -> None:
        result = _run(
            """
            class Box[T]:
                value: T

                def __init__(self, value: T):
                    self.value = value

            def main() -> int64:
                index = 0
                total = 0
                while index < 1:
                    LocalBox = Box[int64]
                    box: LocalBox(9)
                    total = box.value
                    index = index + 1
                return total
            """,
            "while_generic_type_alias",
        )
        self.assertEqual(result, 9)
