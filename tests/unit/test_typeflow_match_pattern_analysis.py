"""Tests for TypeFlow match-pattern structure analysis."""

from __future__ import annotations

import ast
import unittest
from pathlib import Path

from typeflow.match_pattern_analysis import (
    match_pattern_has_binding,
    match_pattern_literal_expressions,
)
from typeflow.model import Literal, MatchPattern


class MatchPatternAnalysisTests(unittest.TestCase):
    """Verify that match-pattern queries cover nested elements and fields."""

    def test_finds_nested_binding(self) -> None:
        pattern = MatchPattern(
            "class",
            fields=(("value", MatchPattern("tuple", elements=(MatchPattern("wildcard", bind_name="item"),))),),
        )

        self.assertTrue(match_pattern_has_binding(pattern))
        self.assertFalse(match_pattern_has_binding(MatchPattern("wildcard")))

    def test_collects_nested_literals_in_traversal_order(self) -> None:
        first = Literal(1)
        second = Literal("field")
        pattern = MatchPattern(
            "tuple",
            elements=(MatchPattern("literal", literal=first),),
            fields=(("value", MatchPattern("literal", literal=second)),),
        )

        self.assertEqual((first, second), match_pattern_literal_expressions((pattern,)))

    def test_queries_are_not_mixin_capabilities(self) -> None:
        root = Path(__file__).resolve().parents[2]
        forbidden_methods = {"_match_pattern_literal_exprs", "_pattern_has_binding"}
        discovered_methods: set[str] = set()
        for path in (root / "typeflow").glob("*_part_*.py"):
            tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
            discovered_methods.update(
                node.name
                for node in ast.walk(tree)
                if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef)
            )

        self.assertTrue(forbidden_methods.isdisjoint(discovered_methods))


if __name__ == "__main__":
    _ = unittest.main()
