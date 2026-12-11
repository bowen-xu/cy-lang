"""Gate tests for leaky dependencies on HIR semantic implementation."""

from __future__ import annotations

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from tools.audit_feature_dependencies import audit_forbidden_feature_imports


class FeatureDependencyAuditTests(unittest.TestCase):
    """Verify that the lower stage does not directly depend on HIR semantic-analysis implementations."""

    def test_current_tree_has_no_forbidden_feature_imports(self) -> None:
        root = Path(__file__).resolve().parents[2]
        self.assertEqual((), audit_forbidden_feature_imports(root))

    def test_detects_mir_and_codegen_imports(self) -> None:
        with TemporaryDirectory() as directory:
            root = Path(directory)
            for relative in (
                "cyc/mir/lower.py",
                "cyc/codegen/emitter.py",
            ):
                path = root / relative
                _ = path.parent.mkdir(parents=True, exist_ok=True)
                _ = path.write_text(
                    "from cyc.hir.semantic_analysis.example import value\n",
                    encoding="utf-8",
                )
            findings = audit_forbidden_feature_imports(root)

        self.assertEqual(2, len(findings))
        self.assertEqual("cyc.hir.semantic_analysis.example", findings[0].target)


if __name__ == "__main__":
    _ = unittest.main()
