"""单态化 facade 与调用点扫描职责的结构门禁。"""

from __future__ import annotations

import ast
import unittest
from pathlib import Path
from typing import ClassVar, override

from tools.compiler_dependency_audit import audit_compiler_dependencies

__all__: list[str] = ["MonomorphizeDependencyTests"]


class MonomorphizeDependencyTests(unittest.TestCase):
    """验证单态化构造与调用点扫描保持单向依赖。"""

    root: ClassVar[Path]

    @classmethod
    @override
    def setUpClass(cls) -> None:
        """定位仓库根目录。"""

        cls.root = Path(__file__).resolve().parents[2]

    def test_family_has_no_import_cycle(self) -> None:
        """单态化职责模块不得进入 import SCC。"""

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
        """Facade 只能导入公开 scanner contract。"""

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
        """旧私有 scanner 路径必须退出源码树。"""

        package = self.root / "cyc/hir/semantic_analysis"
        self.assertFalse((package / "_monomorphize_scanning.py").exists())
        self.assertTrue((package / "monomorphize_scanning.py").is_file())


if __name__ == "__main__":
    _ = unittest.main()
