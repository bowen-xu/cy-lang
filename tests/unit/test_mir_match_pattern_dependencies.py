"""MIR match pattern feature 的静态依赖边界测试。"""

from __future__ import annotations

import ast
import unittest
from pathlib import Path
from typing import Final

from tools._compiler_dependency_audit import audit_compiler_dependencies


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


class MirMatchPatternDependencyTests(unittest.TestCase):
    """验证 match pattern facade 与实现分片保持单向依赖。"""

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
            imported.name
            for node in ast.walk(tree)
            if isinstance(node, ast.ImportFrom)
            and node.module is not None
            and node.module.startswith("_match_pattern_")
            for imported in node.names
        )

        self.assertEqual(_FRAGMENT_CONTRACTS, frozenset(fragment_imports))
        self.assertFalse(
            tuple(name for name in fragment_imports if name.startswith("_"))
        )


if __name__ == "__main__":
    _ = unittest.main()
