"""Gate tests for compiler feature ownership and import policy."""

from __future__ import annotations

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from tools.audit_compiler_feature_ownership import audit_compiler_feature_ownership

__all__: list[str] = ["CompilerFeatureOwnershipTests"]


class CompilerFeatureOwnershipTests(unittest.TestCase):
    """Verifies that ownership auditing catches composition-root and concrete implementation leaks."""

    def test_current_tree_has_no_composition_root_imports(self) -> None:
        """Current code must not reverse-import the composition root from a feature implementation."""

        root = Path(__file__).resolve().parents[2]
        findings = audit_compiler_feature_ownership(root)
        self.assertEqual(
            (),
            tuple(
                finding
                for finding in findings
                if finding.code == "composition-root-import"
            ),
        )

    def test_detects_composition_root_import(self) -> None:
        """Reverse imports from fragments in temporary fixtures must be reported."""

        with TemporaryDirectory() as directory:
            root = Path(directory)
            tools = root / "tools"
            _ = tools.mkdir(parents=True)
            _ = (tools / "compiler_feature_ownership.json").write_text(
                (Path(__file__).resolve().parents[2] / "tools" / "compiler_feature_ownership.json").read_text(),
                encoding="utf-8",
            )
            path = root / "cyc" / "mir" / "fixture.py"
            _ = path.parent.mkdir(parents=True)
            _ = path.write_text(
                "from cyc.mir.lower import MirLowerer\n",
                encoding="utf-8",
            )
            findings = audit_compiler_feature_ownership(root)

        self.assertTrue(any(finding.code == "composition-root-import" for finding in findings))


if __name__ == "__main__":
    _ = unittest.main()
