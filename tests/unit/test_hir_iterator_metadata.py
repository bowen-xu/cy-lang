"""Tests for first-class HIR array and tuple iterator types."""

from __future__ import annotations

import copy
import unittest

from cyc.codegen.llvm_type_contracts import (
    array_iterator_layout,
    tuple_iterator_layout,
)
from cyc.hir.nodes import (
    HirArrayIteratorType,
    HirPrimitiveType,
    HirTupleIteratorType,
    HirVariantType,
    PrimitiveKind,
)


class HirIteratorTypeTests(unittest.TestCase):
    """Verify that built-in array and tuple iterator shapes are carried by first-class HIR types."""

    def test_array_iterator_type_tracks_element_size_and_storage_flag(self) -> None:
        int_type = HirPrimitiveType(kind=PrimitiveKind.INT64)
        logical = HirArrayIteratorType(inner=int_type, array_size=4)
        storage = HirArrayIteratorType(inner=int_type, array_size=4, is_storage=True)

        self.assertIs(int_type, logical.inner)
        self.assertEqual(4, logical.array_size)
        self.assertFalse(logical.is_storage)
        self.assertTrue(storage.is_storage)
        self.assertNotEqual(logical, storage)

        cloned = copy.deepcopy(logical)
        self.assertEqual(logical, cloned)
        self.assertIsNot(logical.inner, cloned.inner)

    def test_array_layout_reads_concrete_type(self) -> None:
        int_type = HirPrimitiveType(kind=PrimitiveKind.INT64)
        iterator_type = HirArrayIteratorType(inner=int_type, array_size=4)

        layout = array_iterator_layout(iterator_type)

        self.assertIs(int_type, layout.element_type)
        self.assertEqual(4, layout.size)

    def test_tuple_layout_preserves_element_order(self) -> None:
        int_type = HirPrimitiveType(kind=PrimitiveKind.INT64)
        bool_type = HirPrimitiveType(kind=PrimitiveKind.BOOL)
        iterator_type = HirTupleIteratorType(
            elements=(int_type, bool_type),
            value_type=HirVariantType(members=[int_type, bool_type]),
        )

        layout = tuple_iterator_layout(iterator_type)

        self.assertEqual((int_type, bool_type), layout.element_types)

    def test_tuple_layout_supports_empty_tuple(self) -> None:
        none_type = HirPrimitiveType(kind=PrimitiveKind.NONETYPE)
        iterator_type = HirTupleIteratorType(elements=(), value_type=none_type)

        self.assertEqual((), tuple_iterator_layout(iterator_type).element_types)
        self.assertFalse(iterator_type.is_storage)


if __name__ == "__main__":
    _ = unittest.main()
