"""MIR raise 与 zero-cost cleanup lowering 的模块边界门禁。"""

from __future__ import annotations

import ast
import unittest
from pathlib import Path
from typing import Final, cast

from cyc.mir.exception_lowering_host import ExceptionLoweringHost
from cyc.mir.exception_lowering_state import ExceptionLoweringStateMixin
from cyc.mir.exceptions import ExceptionLoweringMixin
from tools.compiler_dependency_audit import audit_compiler_dependencies
from tools.python_coding_standard_audit import audit_python_coding_standard

__all__: list[str] = ["MirExceptionLoweringDependencyTests"]


_ROOT: Final[Path] = Path(__file__).resolve().parents[2]
_FACADE: Final[str] = "cyc.mir.exceptions"
_CONTRACT: Final[str] = "cyc.mir.exception_lowering_contract"
_STATE: Final[str] = "cyc.mir.exception_lowering_state"
_HOST: Final[str] = "cyc.mir.exception_lowering_host"
_FINALLY_ANALYZER: Final[str] = "cyc.mir.exception_try_finally_fast_path"
_RESPONSIBILITIES: Final[tuple[str, ...]] = (
    "cyc.mir.exception_raise_dispatch",
    "cyc.mir.exception_raise_zero_cost_support",
    "cyc.mir.exception_raise_callable_context",
    "cyc.mir.exception_raise_object_construction",
    "cyc.mir.exception_raise_constructor_cleanup",
    "cyc.mir.exception_try_catch_lowering",
    "cyc.mir.exception_reraise_transfer",
    "cyc.mir.exception_catch_payload_cleanup",
    "cyc.mir.exception_payload_cleanup",
)
_PUBLIC_MIXINS: Final[tuple[str, ...]] = (
    "ExceptionRaiseDispatchMixin",
    "ExceptionRaiseZeroCostSupportMixin",
    "ExceptionRaiseCallableContextMixin",
    "ExceptionRaiseObjectConstructionMixin",
    "ExceptionRaiseConstructorCleanupMixin",
    "ExceptionTryCatchLoweringMixin",
    "ExceptionReraiseTransferMixin",
    "ExceptionCatchPayloadCleanupMixin",
    "ExceptionPayloadCleanupMixin",
)
_REMOVED_FRAGMENTS: Final[tuple[str, ...]] = (
    *(
        f"_exception_lowering_raise_construction_{index:02d}.py"
        for index in range(1, 6)
    ),
    *(
        f"_exception_lowering_zero_cost_lowering_{index:02d}.py"
        for index in range(1, 7)
    ),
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


class MirExceptionLoweringDependencyTests(unittest.TestCase):
    """验证 raise/cleanup 职责、状态与 facade 保持单向边界。"""

    def test_exception_lowering_family_has_no_import_scc(self) -> None:
        """迁出的 contract、state、host 与职责模块不得属于非平凡 SCC。"""

        result = audit_compiler_dependencies(_ROOT)
        family = {_CONTRACT, _STATE, _HOST, *_RESPONSIBILITIES}
        offenders = [
            scc.members for scc in result.sccs if family.intersection(scc.members)
        ]
        self.assertEqual([], offenders)

    def test_facade_composes_public_responsibilities_and_state_owner(self) -> None:
        """facade 应直接组合公开职责和单一运行时状态 owner。"""

        tree = _tree(_FACADE)
        imports = {
            (node.module, alias.name)
            for node in ast.walk(tree)
            if isinstance(node, ast.ImportFrom)
            and node.module in {*_RESPONSIBILITIES, _STATE}
            for alias in node.names
        }
        expected = {
            *zip(_RESPONSIBILITIES, _PUBLIC_MIXINS, strict=True),
            (_STATE, "ExceptionLoweringStateMixin"),
        }
        self.assertEqual(expected, imports)

    def test_finally_analyzer_composes_cleanup_responsibilities(self) -> None:
        """finally analyzer 应拥有 cleanup lowering 的组合根。"""

        tree = _tree(_FINALLY_ANALYZER)
        imported = {
            alias.name
            for node in ast.walk(tree)
            if isinstance(node, ast.ImportFrom)
            and node.module
            in {
                "cyc.mir.exception_finally_cleanup_lowering",
                "cyc.mir.exception_finally_cleanup_regions",
            }
            for alias in node.names
        }
        self.assertEqual(
            {
                "ExceptionFinallyCleanupLoweringMixin",
                "ExceptionFinallyCleanupRegionsMixin",
            },
            imported,
        )

    def test_responsibilities_export_public_mixins_without_back_edges(self) -> None:
        """职责模块导出公开 mixin，且不反向导入 facade 或私有符号。"""

        for module, class_name in zip(_RESPONSIBILITIES, _PUBLIC_MIXINS, strict=True):
            with self.subTest(module=module):
                tree = _tree(module)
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
                self.assertEqual((class_name,), _exported_names(tree))
                self.assertNotIn(_FACADE, imports)
                self.assertEqual(set(), private_names)

    def test_runtime_host_is_empty_and_does_not_change_mro(self) -> None:
        """运行时 host 不得提供能力或进入 facade MRO。"""

        capabilities = {
            name for name in ExceptionLoweringHost.__dict__ if not name.startswith("__")
        }
        self.assertEqual(set(), capabilities)
        self.assertNotIn(ExceptionLoweringHost, ExceptionLoweringMixin.__mro__)
        self.assertIn(ExceptionLoweringStateMixin, ExceptionLoweringMixin.__mro__)

    def test_target_modules_have_no_dynamic_probes_any_or_suppression(self) -> None:
        """目标模块不得使用动态探测、Any 或文件级类型抑制。"""

        forbidden_names = {"Any", "getattr", "hasattr", "setattr"}
        for module in (_CONTRACT, _STATE, _HOST, *_RESPONSIBILITIES):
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
        target = {_CONTRACT, _STATE, _HOST, *_RESPONSIBILITIES}
        findings = {
            finding: count
            for finding, count in result.findings.items()
            if finding.module in target
        }
        self.assertEqual({}, findings)

    def test_private_numbered_fragments_are_removed(self) -> None:
        """公开职责模块应完整替代 11 个私有编号 fragment。"""

        remaining = {path.name for path in (_ROOT / "cyc" / "mir").iterdir()}
        self.assertTrue(set(_REMOVED_FRAGMENTS).isdisjoint(remaining))


if __name__ == "__main__":
    _ = unittest.main()
