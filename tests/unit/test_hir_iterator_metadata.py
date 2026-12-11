"""Tests for HIR iterator type metadata."""

from __future__ import annotations

import unittest

from cyc.codegen.container_cleanup_contracts import iterator_type_layout
from cyc.codegen.llvm_type_contracts import (
    array_iterator_layout,
    tuple_iterator_layout,
)
from cyc.hir.nodes import (
    HirDictViewTypeMetadata,
    HirIteratorTypeMetadata,
    HirPrimitiveType,
    HirUnresolvedType,
    PrimitiveKind,
)


class HirIteratorMetadataTests(unittest.TestCase):
    """Verify that iterator type shapes are carried by explicit strongly typed metadata."""

    def test_metadata_defaults_are_isolated_per_type(self) -> None:
        first = HirUnresolvedType(name="list.iterator")
        second = HirUnresolvedType(name="list.iterator")
        int_type = HirPrimitiveType(kind=PrimitiveKind.INT64)

        first.iterator_metadata.inner = int_type

        self.assertIs(int_type, first.iterator_metadata.inner)
        self.assertIsNone(second.iterator_metadata.inner)
        self.assertIsInstance(first.iterator_metadata, HirIteratorTypeMetadata)

    def test_dict_view_metadata_is_independent_from_iterator_metadata(self) -> None:
        view_type = HirUnresolvedType(name="dict.values")
        int_type = HirPrimitiveType(kind=PrimitiveKind.INT64)
        view_type.dict_view_metadata.key = int_type
        view_type.dict_view_metadata.value = int_type

        self.assertIsInstance(view_type.dict_view_metadata, HirDictViewTypeMetadata)
        self.assertIs(int_type, view_type.dict_view_metadata.key)
        self.assertIs(int_type, view_type.dict_view_metadata.value)
        self.assertIsNone(view_type.iterator_metadata.key)
        self.assertIsNone(view_type.iterator_metadata.value)

        layout = iterator_type_layout(view_type)
        self.assertIs(int_type, layout.key)
        self.assertIs(int_type, layout.value)

    def test_array_layout_reads_concrete_metadata(self) -> None:
        iterator_type = HirUnresolvedType(name="array.iterator")
        int_type = HirPrimitiveType(kind=PrimitiveKind.INT64)
        iterator_type.iterator_metadata.inner = int_type
        iterator_type.iterator_metadata.array_size = 4

        layout = array_iterator_layout(iterator_type)

        self.assertIs(int_type, layout.element_type)
        self.assertEqual(4, layout.size)

    def test_array_layout_rejects_incomplete_metadata(self) -> None:
        iterator_type = HirUnresolvedType(name="array.iterator")

        with self.assertRaisesRegex(TypeError, "missing its array iterator layout"):
            _ = array_iterator_layout(iterator_type)

    def test_tuple_layout_preserves_element_order(self) -> None:
        iterator_type = HirUnresolvedType(name="tuple.iterator")
        int_type = HirPrimitiveType(kind=PrimitiveKind.INT64)
        bool_type = HirPrimitiveType(kind=PrimitiveKind.BOOL)
        iterator_type.iterator_metadata.elements = (int_type, bool_type)

        layout = tuple_iterator_layout(iterator_type)

        self.assertEqual((int_type, bool_type), layout.element_types)

    def test_tuple_layout_distinguishes_empty_tuple_from_missing_metadata(self) -> None:
        iterator_type = HirUnresolvedType(name="tuple.iterator")

        with self.assertRaisesRegex(TypeError, "missing its tuple iterator layout"):
            _ = tuple_iterator_layout(iterator_type)

        iterator_type.iterator_metadata.elements = ()

        self.assertEqual((), tuple_iterator_layout(iterator_type).element_types)


if __name__ == "__main__":
    _ = unittest.main()
