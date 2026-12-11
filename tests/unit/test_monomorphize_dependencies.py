"""Structural gate for the monomorphization facade and call-site scanning responsibilities."""

from __future__ import annotations

import ast
import unittest
from pathlib import Path
from typing import ClassVar, override

from tools.compiler_dependency_audit import audit_compiler_dependencies

__all__: list[str] = ["MonomorphizeDependencyTests"]


class MonomorphizeDependencyTests(unittest.TestCase):
    """Verify that monomorphization construction and call-site scanning maintain unidirectional dependencies."""

    root: ClassVar[Path]

    @classmethod
    @override
    def setUpClass(cls) -> None:
        """Locate the repository root directory."""

        cls.root = Path(__file__).resolve().parents[2]

    def test_family_has_no_import_cycle(self) -> None:
        """Monomorphization responsibility modules must not belong to an import SCC."""

        family = {
            "cyc.hir.semantic_analysis.monomorphize",
            "cyc.hir.semantic_analysis.monomorphize_scanning",
        }
        result = audit_compiler_dependencies(self.root)
        offenders = [
            component.members
            for component in result.sccs
            if family.intersection(component.members)
        ]
        self.assertEqual([], offenders)

    def test_facade_depends_only_on_public_scanner(self) -> None:
        """Facade may only import the public scanner contract."""

        path = self.root / "cyc/hir/semantic_analysis/monomorphize.py"
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        imports = {
            (node.module, alias.name)
            for node in tree.body
            if isinstance(node, ast.ImportFrom)
            for alias in node.names
        }
        self.assertIn(
            ("monomorphize_scanning", "MonomorphizationCallScanner"),
            imports,
        )
        self.assertFalse(
            any(
                module == "_monomorphize_scanning"
                for module, _name in imports
            )
        )

    def test_private_scanner_module_is_removed(self) -> None:
        """Legacy private scanner paths must be removed from the source tree."""

        package = self.root / "cyc/hir/semantic_analysis"
        self.assertFalse((package / "_monomorphize_scanning.py").exists())
        self.assertTrue((package / "monomorphize_scanning.py").is_file())


if __name__ == "__main__":
    _ = unittest.main()
