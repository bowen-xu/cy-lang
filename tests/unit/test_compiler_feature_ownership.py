"""编译器 feature ownership/import-policy 门禁测试。"""

from __future__ import annotations

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from tools.audit_compiler_feature_ownership import audit_compiler_feature_ownership

__all__: list[str] = ["CompilerFeatureOwnershipTests"]


class CompilerFeatureOwnershipTests(unittest.TestCase):
    """验证 ownership 审计能捕获 composition-root 与具体实现穿透。"""

    def test_current_tree_has_no_composition_root_imports(self) -> None:
        """当前代码不应由 feature implementation 反向导入 composition root。"""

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
        """临时 fixture 中的 fragment 反向导入必须被报告。"""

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
