"""MIR exception try callable-context 切片的模块边界门禁。"""

from __future__ import annotations

import ast
import unittest
from pathlib import Path
from typing import Final, cast

from cyc.mir.exception_flow_host import ExceptionFlowHost
from cyc.mir.exceptions import ExceptionLoweringMixin
from tools.compiler_dependency_audit import audit_compiler_dependencies
from tools.python_coding_standard_audit import audit_python_coding_standard

__all__: list[str] = ["MirExceptionFlowDependencyTests"]


_ROOT: Final[Path] = Path(__file__).resolve().parents[2]
_FACADE: Final[str] = "cyc.mir.exceptions"
_HOST: Final[str] = "cyc.mir.exception_flow_host"
_RESPONSIBILITY: Final[str] = "cyc.mir.exception_try_callable_context"
_PUBLIC_MIXIN: Final[str] = "ExceptionTryCallableContextMixin"
_RETAINED_FRAGMENT: Final[str] = "cyc.mir.exception_try_orchestration"
_REMOVED_FRAGMENTS: Final[tuple[str, ...]] = (
    "_exception_lowering_try_fast_path_01.py",
    "_exception_lowering_try_fast_path_02.py",
    "_exception_lowering_try_fast_path_03.py",
)
_MOVED_METHODS: Final[frozenset[str]] = frozenset(
    {
        "_update_try_callable_context_for_stmt",
        "_update_try_callable_loop_context",
    }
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


class MirExceptionFlowDependencyTests(unittest.TestCase):
    """验证 try callable-context 分析与残余 facade 保持单向边界。"""

    def test_extracted_flow_modules_have_no_import_scc(self) -> None:
        """迁出的 host 与职责模块不得属于非平凡 SCC。"""

        result = audit_compiler_dependencies(_ROOT)
        extracted = {_HOST, _RESPONSIBILITY}
        offenders = [
            scc.members for scc in result.sccs if extracted.intersection(scc.members)
        ]
        self.assertEqual([], offenders)

    def test_facade_composes_public_flow_responsibility(self) -> None:
        """facade 应直接组合公开的 try callable-context 职责。"""

        imports = {
            (node.module, alias.name)
            for node in ast.walk(_tree(_FACADE))
            if isinstance(node, ast.ImportFrom) and node.module == _RESPONSIBILITY
            for alias in node.names
        }
        self.assertEqual({(_RESPONSIBILITY, _PUBLIC_MIXIN)}, imports)

    def test_responsibility_exports_public_mixin_without_back_edge(self) -> None:
        """职责模块导出公开 mixin，且不反向导入 facade 或私有符号。"""

        tree = _tree(_RESPONSIBILITY)
        imports = {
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
        self.assertEqual((_PUBLIC_MIXIN,), _exported_names(tree))
        self.assertNotIn(_FACADE, imports)
        self.assertEqual(set(), private_names)

    def test_runtime_host_is_empty_and_does_not_change_mro(self) -> None:
        """运行时 host 不提供能力，也不得进入 facade MRO。"""

        capabilities = {
            name for name in ExceptionFlowHost.__dict__ if not name.startswith("__")
        }
        responsibility_modules = tuple(
            base.__module__
            for base in ExceptionLoweringMixin.__mro__
            if base.__module__ == _RESPONSIBILITY
        )
        self.assertEqual(set(), capabilities)
        self.assertNotIn(ExceptionFlowHost, ExceptionLoweringMixin.__mro__)
        self.assertEqual((_RESPONSIBILITY,), responsibility_modules)

    def test_target_modules_have_no_dynamic_probes_any_or_suppression(self) -> None:
        """目标模块不得使用动态探测、Any 或文件级类型抑制。"""

        forbidden_names = {"Any", "getattr", "hasattr", "setattr"}
        for module in (_HOST, _RESPONSIBILITY):
            with self.subTest(module=module):
                source = _module_path(module).read_text(encoding="utf-8")
                names = {
                    node.id
                    for node in ast.walk(_tree(module))
                    if isinstance(node, ast.Name)
                }
                self.assertTrue(forbidden_names.isdisjoint(names))
                self.assertNotIn("pyright:", source)

    def test_target_modules_have_no_python_standard_findings(self) -> None:
        """目标模块必须满足当前 Python 编码规范扫描。"""

        result = audit_python_coding_standard(_ROOT)
        target = {_HOST, _RESPONSIBILITY}
        findings = {
            finding: count
            for finding, count in result.findings.items()
            if finding.module in target
        }
        self.assertEqual({}, findings)

    def test_only_requested_try_fragments_and_methods_are_extracted(self) -> None:
        """删除旧 try01/02/03，同时让公开模块仅保留 lowering 编排职责。"""

        mir_root = _ROOT / "cyc" / "mir"
        remaining = tuple(path.name for path in mir_root.iterdir())
        retained_methods = {
            node.name
            for node in ast.walk(_tree(_RETAINED_FRAGMENT))
            if isinstance(node, ast.FunctionDef)
        }
        self.assertTrue(set(_REMOVED_FRAGMENTS).isdisjoint(remaining))
        self.assertIn("_lower_try", retained_methods)
        self.assertTrue(_MOVED_METHODS.isdisjoint(retained_methods))


if __name__ == "__main__":
    _ = unittest.main()
