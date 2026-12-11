"""Tests for TypeFlow TypeKey structure analysis."""

from __future__ import annotations

import ast
import unittest
from pathlib import Path

from typeflow.type_key_analysis import (
    type_key_contains,
    type_key_contains_in_invariant_position,
    type_key_contains_named_generic,
    type_key_contains_named_generic_in_invariant_position,
    type_key_contains_storage_sum,
)
from typeflow.types import TypeKey, TypeKind


class TypeKeyAnalysisTests(unittest.TestCase):
    """Verify type-tree queries and invariant path propagation."""

    def test_finds_nested_node_with_owner_predicate(self) -> None:
        generic = TypeKey.class_type("T")
        typ = TypeKey(TypeKind.CALLABLE, args=(TypeKey(TypeKind.LIST, args=(generic,)), TypeKey.primitive("bool")))

        self.assertTrue(type_key_contains(typ, lambda item: item == generic))
        self.assertTrue(type_key_contains_named_generic(typ, {"T"}))

    def test_tracks_invariant_container_context(self) -> None:
        generic = TypeKey.class_type("T")
        direct = TypeKey(TypeKind.CALLABLE, args=(generic, TypeKey.primitive("bool")))
        nested = TypeKey(TypeKind.LIST, args=(generic,))

        def is_generic(item: TypeKey) -> bool:
            return item == generic

        self.assertFalse(
            type_key_contains_in_invariant_position(direct, is_generic, {TypeKind.LIST, TypeKind.REF})
        )
        self.assertTrue(
            type_key_contains_in_invariant_position(nested, is_generic, {TypeKind.LIST, TypeKind.REF})
        )
        self.assertTrue(
            type_key_contains_named_generic_in_invariant_position(
                nested,
                {"T"},
                {TypeKind.LIST, TypeKind.REF},
            )
        )

    def test_finds_nested_storage_sum(self) -> None:
        typ = TypeKey(
            TypeKind.DICT,
            args=(TypeKey.primitive("str"), TypeKey.variant(("int64", "bool"))),
        )

        self.assertTrue(type_key_contains_storage_sum(typ))

    def test_queries_are_not_engine_capabilities(self) -> None:
        root = Path(__file__).resolve().parents[2]
        forbidden_methods = {
            "_callable_type_contains_generic",
            "_type_contains_generic",
            "_type_contains_generic_in_invariant_position",
            "_type_contains_storage_sum",
        }
        discovered_methods: set[str] = set()
        for path in (root / "typeflow").glob("_engine_*_part_*.py"):
            tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
            discovered_methods.update(
                node.name
                for node in ast.walk(tree)
                if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef)
            )

        self.assertTrue(forbidden_methods.isdisjoint(discovered_methods))


if __name__ == "__main__":
    _ = unittest.main()
