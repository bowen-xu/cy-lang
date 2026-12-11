"""Tests for TypeFlow method call graph and Tarjan SCC auditing."""

from __future__ import annotations

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from tools.typeflow_method_dependency_audit import audit_typeflow_method_dependencies


class TypeFlowMethodDependencyAuditTests(unittest.TestCase):
    """Verify that the method graph identifies responsibility boundaries by actual call relationships."""

    def test_detects_recursive_and_cross_owner_edges(self) -> None:
        with TemporaryDirectory() as directory:
            root = Path(directory)
            typeflow_root = root / "typeflow"
            _ = typeflow_root.mkdir()
            _ = (typeflow_root / "_engine_alpha_part_01.py").write_text(
                """class Alpha:
    def first(self):
        self.second()
    def local(self):
        self.missing()
""",
                encoding="utf-8",
            )
            _ = (typeflow_root / "_engine_beta_part_01.py").write_text(
                """class Beta:
    def second(self):
        self.first()
""",
                encoding="utf-8",
            )

            result = audit_typeflow_method_dependencies(root)

        self.assertEqual((('alpha.first', 'beta.second'),), result.recursive_sccs)
        self.assertEqual(2, len(result.cross_owner_edges))
        self.assertEqual((('alpha.local', 'missing'),), result.unresolved_calls)

    def test_current_tree_produces_nonempty_inventory(self) -> None:
        root = Path(__file__).resolve().parents[2]

        result = audit_typeflow_method_dependencies(root)

        self.assertGreater(len(result.nodes), 500)
        # Collaborator extraction removes the former dense self-call graph；
        # Remaining same-owner edges still prove the audit covers real method calls, while cross-owner edges must be zero.
        self.assertGreater(len(result.edges), 0)
        self.assertEqual((), result.cross_owner_edges)


if __name__ == "__main__":
    _ = unittest.main()
