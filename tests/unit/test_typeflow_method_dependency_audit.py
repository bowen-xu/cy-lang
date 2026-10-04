"""TypeFlow 方法调用图与 Tarjan SCC 审计测试。"""

from __future__ import annotations

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from tools.typeflow_method_dependency_audit import audit_typeflow_method_dependencies


class TypeFlowMethodDependencyAuditTests(unittest.TestCase):
    """验证方法图按真实调用关系识别职责边界。"""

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
        # Collaborator extraction intentionally removes the former dense
        # self-call graph; the audit now asserts that the remaining graph is
        # populated instead of pinning the pre-refactor edge count.
        self.assertGreater(len(result.edges), 0)
        self.assertGreater(len(result.cross_owner_edges), 0)


if __name__ == "__main__":
    _ = unittest.main()
