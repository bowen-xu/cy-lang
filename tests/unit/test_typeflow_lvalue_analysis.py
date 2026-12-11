"""Tests for TypeFlow lvalue structure analysis."""

from __future__ import annotations

import ast
import unittest
from pathlib import Path

from typeflow.lvalue_analysis import (
    is_potential_lvalue_expression,
    lvalue_expression_root_name,
    lvalue_owner_expression_from_target,
)
from typeflow.model import Call, FieldAccess, IndexAccess, Literal, Name


class LvalueAnalysisTests(unittest.TestCase):
    """Verify recovery of lvalue syntactic shapes and target encodings."""

    def test_recognizes_rooted_lvalue_expression(self) -> None:
        expr = IndexAccess(FieldAccess(Name("items"), "values"), Literal(0))

        self.assertTrue(is_potential_lvalue_expression(expr))
        self.assertEqual("items", lvalue_expression_root_name(expr))
        self.assertFalse(is_potential_lvalue_expression(Call("make")))

    def test_recovers_static_and_dynamic_owner_targets(self) -> None:
        dynamic_index = Name("position")

        self.assertEqual(
            IndexAccess(FieldAccess(Name("items"), "values"), Literal(2)),
            lvalue_owner_expression_from_target(("index", ("field", "items", "values"), 2)),
        )
        self.assertEqual(
            IndexAccess(Name("items"), dynamic_index),
            lvalue_owner_expression_from_target(("index_dynamic", "items", dynamic_index)),
        )
        self.assertIsNone(lvalue_owner_expression_from_target(("object", ("id",), "Box")))

    def test_queries_are_not_engine_capabilities(self) -> None:
        root = Path(__file__).resolve().parents[2]
        forbidden_methods = {
            "_is_potential_lvalue_expr",
            "_lvalue_expr_root_name",
            "_lvalue_owner_expr_from_target",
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
