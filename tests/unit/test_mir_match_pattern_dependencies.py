"""Static dependency boundary tests for the MIR match pattern feature."""

from __future__ import annotations

import ast
import unittest
from pathlib import Path
from typing import Final

from tools.compiler_dependency_audit import audit_compiler_dependencies

_ROOT: Final[Path] = Path(__file__).resolve().parents[2]
_MATCH_PATTERN_FACADE: Final[str] = "cyc.mir.match_pattern_lowering"
_MATCH_PATTERN_FACADE_PATH: Final[Path] = (
    _ROOT / "cyc" / "mir" / "match_pattern_lowering.py"
)
_FRAGMENT_CONTRACTS: Final[frozenset[str]] = frozenset(
    {
        "MatchPatternClassConditionsMixin",
        "MatchPatternLiteralAndTupleConditionsMixin",
        "MatchPatternPatternBindingsMixin",
        "MatchPatternSubpatternConditionsMixin",
    }
)
_FRAGMENT_MODULES: Final[frozenset[str]] = frozenset(
    {
        "cyc.mir.match_pattern_class_conditions",
        "cyc.mir.match_pattern_literal_and_tuple_conditions",
        "cyc.mir.match_pattern_pattern_bindings",
        "cyc.mir.match_pattern_subpattern_conditions",
    }
)


class MirMatchPatternDependencyTests(unittest.TestCase):
    """Verify that the match pattern facade and implementation slices maintain unidirectional dependencies."""

    def test_match_pattern_facade_is_not_in_an_import_scc(self) -> None:
        result = audit_compiler_dependencies(_ROOT)

        facade_sccs = tuple(
            scc for scc in result.sccs if _MATCH_PATTERN_FACADE in scc.members
        )

        self.assertEqual((), facade_sccs)

    def test_facade_imports_only_public_fragment_contracts(self) -> None:
        tree = ast.parse(
            _MATCH_PATTERN_FACADE_PATH.read_text(encoding="utf-8"),
            filename=str(_MATCH_PATTERN_FACADE_PATH),
        )

        fragment_imports = tuple(
            (node.module, imported.name)
            for node in ast.walk(tree)
            if isinstance(node, ast.ImportFrom) and node.module in _FRAGMENT_MODULES
            for imported in node.names
        )

        self.assertEqual(_FRAGMENT_MODULES, {module for module, _ in fragment_imports})
        imported_names = frozenset(name for _, name in fragment_imports)
        self.assertEqual(_FRAGMENT_CONTRACTS, imported_names)
        self.assertFalse(tuple(name for name in imported_names if name.startswith("_")))


if __name__ == "__main__":
    _ = unittest.main()
