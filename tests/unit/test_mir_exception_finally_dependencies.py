"""MIR try/finally 快路径分析的模块边界门禁。"""

from __future__ import annotations

import ast
import unittest
from pathlib import Path
from typing import Final, cast

from cyc.mir.exception_finally_host import ExceptionFinallyHost
from cyc.mir.exception_try_finally_fast_path import (
    ExceptionTryFinallyFastPathAnalyzer,
)
from cyc.mir.exceptions import ExceptionLoweringMixin
from tools.compiler_dependency_audit import audit_compiler_dependencies

__all__: list[str] = ["MirExceptionFinallyDependencyTests"]


_ROOT: Final[Path] = Path(__file__).resolve().parents[2]
_FACADE: Final[str] = "cyc.mir.exceptions"
_ANALYZER: Final[str] = "cyc.mir.exception_try_finally_fast_path"
_HOST: Final[str] = "cyc.mir.exception_finally_host"
_CONTRACT: Final[str] = "cyc.mir.exception_finally_contract"
_OLD_FRAGMENTS: Final[tuple[str, ...]] = tuple(
    [f"_exception_lowering_finally_fast_path_{index:02d}.py" for index in range(1, 10)]
    + [f"_exception_lowering_try_fast_path_{index:02d}.py" for index in (1, 4, 5, 6, 7)]
)


def _module_path(module: str) -> Path:
    """把模块名转换为仓库内 Python 文件路径。"""

    return _ROOT.joinpath(*module.split(".")).with_suffix(".py")


def _tree(module: str) -> ast.Module:
    """解析目标模块的抽象语法树。"""

    path = _module_path(module)
    return ast.parse(path.read_text(encoding="utf-8"), filename=str(path))


def _exported_names(tree: ast.Module) -> tuple[str, ...]:
    """读取模块静态声明的 ``__all__``。"""

    for statement in tree.body:
        if not isinstance(statement, ast.AnnAssign):
            continue
        if not isinstance(statement.target, ast.Name):
            continue
        if statement.target.id != "__all__" or statement.value is None:
            continue
        value = cast(ast.List, statement.value)
        return tuple(cast(str, cast(ast.Constant, item).value) for item in value.elts)
    return ()


class MirExceptionFinallyDependencyTests(unittest.TestCase):
    """验证 try/finally 分析只有一个显式递归组合根。"""

    def test_public_finally_modules_have_no_import_scc(self) -> None:
        """analyzer、host 与 contract 不得属于非平凡 SCC。"""

        result = audit_compiler_dependencies(_ROOT)
        target = {_ANALYZER, _HOST, _CONTRACT}
        offenders = [
            scc.members for scc in result.sccs if target.intersection(scc.members)
        ]
        self.assertEqual([], offenders)

    def test_facade_composes_only_explicit_analyzer_root(self) -> None:
        """facade 应组合显式 analyzer，不直接组合 finally 实现分片。"""

        tree = _tree(_FACADE)
        imported = {
            alias.name
            for node in ast.walk(tree)
            if isinstance(node, ast.ImportFrom)
            for alias in node.names
            if node.module == _ANALYZER
        }
        self.assertEqual(
            {"ExceptionTryFinallyFastPathAnalyzer"},
            imported,
        )
        direct_fragments = {
            node.module
            for node in ast.walk(tree)
            if isinstance(node, ast.ImportFrom)
            and node.module is not None
            and node.module.startswith("cyc.mir.exception_finally_")
            and node.module != "cyc.mir.exception_try_finally_unwind_analysis"
        }
        self.assertEqual(set(), direct_fragments)

    def test_analyzer_exports_public_composition_root_without_back_edge(self) -> None:
        """analyzer 显式导出组合根，且不得反向导入 facade。"""

        tree = _tree(_ANALYZER)
        imports = {
            node.module
            for node in ast.walk(tree)
            if isinstance(node, ast.ImportFrom) and node.module is not None
        }
        self.assertEqual(
            ("ExceptionTryFinallyFastPathAnalyzer",),
            _exported_names(tree),
        )
        self.assertNotIn(_FACADE, imports)

    def test_runtime_host_is_empty_and_does_not_change_mro(self) -> None:
        """运行时 host 不提供能力，也不得进入 facade MRO。"""

        capabilities = {
            name for name in ExceptionFinallyHost.__dict__ if not name.startswith("__")
        }
        self.assertEqual(set(), capabilities)
        self.assertNotIn(ExceptionFinallyHost, ExceptionLoweringMixin.__mro__)
        self.assertIn(
            ExceptionTryFinallyFastPathAnalyzer, ExceptionLoweringMixin.__mro__
        )

    def test_old_numbered_fragments_are_removed(self) -> None:
        """本批14个旧编号 fragment 必须全部删除。"""

        remaining = {path.name for path in (_ROOT / "cyc" / "mir").iterdir()}
        self.assertTrue(set(_OLD_FRAGMENTS).isdisjoint(remaining))

    def test_public_modules_do_not_import_private_or_facade_symbols(self) -> None:
        """公开 finally 边界不得导入私有符号或 exception facade。"""

        for module in (_ANALYZER, _HOST, _CONTRACT):
            with self.subTest(module=module):
                tree = _tree(module)
                modules = {
                    node.module
                    for node in ast.walk(tree)
                    if isinstance(node, ast.ImportFrom) and node.module is not None
                }
                private_names = {
                    alias.name
                    for node in ast.walk(tree)
                    if isinstance(node, ast.ImportFrom)
                    for alias in node.names
                    if alias.name.startswith("_")
                }
                self.assertNotIn(_FACADE, modules)
                self.assertEqual(set(), private_names)

    def test_contract_and_host_export_only_public_names(self) -> None:
        """contract 与 runtime host 必须显式声明窄小公共表面。"""

        self.assertEqual(
            ("ExceptionFinallyAnalysisState",),
            _exported_names(_tree(_CONTRACT)),
        )
        self.assertEqual(
            ("ExceptionFinallyHost",),
            _exported_names(_tree(_HOST)),
        )


if __name__ == "__main__":
    _ = unittest.main()
