"""MIR 不得修改输入 HIR 语义字段的结构门禁。"""

from __future__ import annotations

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from tools.audit_mir_hir_writes import audit_mir_hir_writes


class MirHIRWriteStructureTests(unittest.TestCase):
    """验证 HIR 语义字段写入只保留精确合成节点白名单。"""

    def test_current_tree_has_only_registered_synthetic_writes(self) -> None:
        root = Path(__file__).resolve().parents[2]
        self.assertEqual((), audit_mir_hir_writes(root))

    def test_detects_unregistered_hir_write(self) -> None:
        with TemporaryDirectory() as directory:
            root = Path(directory)
            path = root / "cyc/mir/lower.py"
            path.parent.mkdir(parents=True)
            path.write_text(
                "def lower(expr):\n    expr.resolved_type = object()\n",
                encoding="utf-8",
            )
            findings = audit_mir_hir_writes(root)
        self.assertEqual(("cyc/mir/lower.py", 2, "lower", "resolved_type"), (
            findings[0].path,
            findings[0].line,
            findings[0].function,
            findings[0].field,
        ))


if __name__ == "__main__":
    unittest.main()
