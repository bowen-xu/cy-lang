"""Verify disambiguation between nested subscripting and generic type expressions."""

from __future__ import annotations

import unittest
from typing import override

from cyc.support import jit_execute, link_support_into_module, reset_jit_state
from tests.integration.ref_model_helpers import compile_source


class NestedSubscriptDisambiguationIntegrationTests(unittest.TestCase):
    """Verify that nested value subscripts preserve expression semantics in both assignment targets and initializers."""

    @override
    def setUp(self) -> None:
        reset_jit_state()

    def test_nested_index_read_and_write_use_value_bindings(self) -> None:
        _, ir = compile_source(
            """
            def main() -> int64:
                data: list[int64] = [10, 20, 30]
                indices: list[int64] = [2, 0]
                positions: list[int64] = [1]
                index = 0
                value = data[indices[index]]
                data[indices[positions[index]]] = value + 1
                return data[0] * 10 + value
            """
        )
        self.assertEqual(
            jit_execute(link_support_into_module(ir), "nested_subscripts"), 340
        )

    def test_attribute_index_and_generic_alias_remain_distinct(self) -> None:
        _, ir = compile_source(
            """
            class Box[T]:
                value: T
                def __init__(self, value: T):
                    self.value = value

            class Index:
                value: int64
                def __init__(self, value: int64):
                    self.value = value

            def main() -> int64:
                values: list[int64] = [4, 9]
                index = Index(1)
                selected = values[index.value]
                LocalBox = Box[int64]
                box: LocalBox(3)
                return selected * 10 + box.value
            """
        )
        self.assertEqual(
            jit_execute(link_support_into_module(ir), "subscript_or_alias"), 93
        )
