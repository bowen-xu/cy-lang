"""名称解析控制流模块边界的结构门禁。"""

from __future__ import annotations

import ast
import unittest
from pathlib import Path
from typing import Final, cast

from cyc.hir.nodes import HirScope, HirVarDecl
from cyc.hir.semantic_analysis.name_resolution_flow import FlowNameResolutionMixin
from cyc.hir.semantic_analysis.name_resolution_flow_contract import (
    FlowNameResolutionContext,
)
from tools._compiler_dependency_audit import audit_compiler_dependencies

__all__: list[str] = ["NameResolutionFlowModuleStructureTests"]


_PACKAGE: Final[str] = "cyc.hir.semantic_analysis"
_ROOT: Final[Path] = Path(__file__).resolve().parents[2]
_FACADE: Final[str] = f"{_PACKAGE}.name_resolution_flow"
_CONTRACT: Final[str] = f"{_PACKAGE}.name_resolution_flow_contract"
_FRAGMENTS: Final[tuple[str, ...]] = (
    f"{_PACKAGE}.name_resolution_scope_markers",
    f"{_PACKAGE}.name_resolution_static_conditions",
    f"{_PACKAGE}.name_resolution_static_types",
    f"{_PACKAGE}.name_resolution_branch_ambiguity",
    f"{_PACKAGE}.name_resolution_read_write",
)
_PUBLIC_CLASSES: Final[tuple[str, ...]] = (
    "ScopeMarkerNameResolutionMixin",
    "StaticConditionNameResolutionMixin",
    "StaticTypeNameResolutionMixin",
    "BranchAmbiguityNameResolutionMixin",
    "ReadWriteNameResolutionMixin",
)
_LEGACY_PREFIX: Final[str] = "_" + "flow_name_resolution_"
_LEGACY_FRAGMENTS: Final[tuple[str, ...]] = (
    f"{_PACKAGE}.{_LEGACY_PREFIX}scope_markers",
    f"{_PACKAGE}.{_LEGACY_PREFIX}static_conditions",
    f"{_PACKAGE}.{_LEGACY_PREFIX}static_types",
    f"{_PACKAGE}.{_LEGACY_PREFIX}branch_ambiguity",
    f"{_PACKAGE}.{_LEGACY_PREFIX}read_write_collection",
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
        if (
            not isinstance(statement.target, ast.Name)
            or statement.target.id != "__all__"
        ):
            continue
        value = cast(ast.List, statement.value)
        return tuple(cast(str, cast(ast.Constant, item).value) for item in value.elts)
    return ()


class NameResolutionFlowModuleStructureTests(unittest.TestCase):
    """验证 facade、职责模块、宿主契约与显式 metadata 边界。"""

    def test_family_has_no_import_scc(
        self: NameResolutionFlowModuleStructureTests,
    ) -> None:
        """facade 与五个职责模块不得属于 import 强连通分量。"""
        result = audit_compiler_dependencies(_ROOT)
        family = {_FACADE, *_FRAGMENTS}
        offenders = [
            scc.members for scc in result.sccs if family.intersection(scc.members)
        ]
        self.assertEqual([], offenders)

    def test_facade_composes_exactly_five_public_responsibilities(
        self: NameResolutionFlowModuleStructureTests,
    ) -> None:
        """facade 只组合五个公开的名称解析控制流职责。"""
        imports = {
            node.module
            for node in ast.walk(_tree(_FACADE))
            if isinstance(node, ast.ImportFrom)
            and node.module is not None
            and node.module.startswith(f"{_PACKAGE}.name_resolution_")
        }
        self.assertEqual(set(_FRAGMENTS), imports)
        self.assertFalse(
            any(module.rsplit(".", 1)[-1].startswith("_") for module in imports)
        )

    def test_fragments_depend_only_on_public_modules_and_contract(
        self: NameResolutionFlowModuleStructureTests,
    ) -> None:
        """职责模块不得反向导入 facade、私有模块或私有符号。"""
        for module in _FRAGMENTS:
            with self.subTest(module=module):
                imports = [
                    node
                    for node in ast.walk(_tree(module))
                    if isinstance(node, ast.ImportFrom)
                ]
                self.assertNotIn(_FACADE, {node.module for node in imports})
                private_modules = [
                    node.module
                    for node in imports
                    if node.module is not None
                    and node.module.startswith("cyc.")
                    and any(part.startswith("_") for part in node.module.split("."))
                ]
                private_names = [
                    alias.name
                    for node in imports
                    for alias in node.names
                    if alias.name.startswith("_")
                ]
                self.assertEqual([], private_modules)
                self.assertEqual([], private_names)

    def test_fragment_classes_are_public_and_exported(
        self: NameResolutionFlowModuleStructureTests,
    ) -> None:
        """跨模块组合的职责类必须公开并由 ``__all__`` 导出。"""
        for module, class_name in zip(_FRAGMENTS, _PUBLIC_CLASSES, strict=True):
            with self.subTest(module=module):
                tree = _tree(module)
                classes = {
                    statement.name
                    for statement in tree.body
                    if isinstance(statement, ast.ClassDef)
                }
                self.assertIn(class_name, classes)
                self.assertEqual((class_name,), _exported_names(tree))

    def test_fragment_methods_use_typed_host_context(
        self: NameResolutionFlowModuleStructureTests,
    ) -> None:
        """职责方法必须显式声明强类型宿主能力契约。"""
        for module in _FRAGMENTS:
            with self.subTest(module=module):
                methods = [
                    node
                    for node in ast.walk(_tree(module))
                    if isinstance(node, ast.FunctionDef)
                ]
                for method in methods:
                    self_arg = method.args.args[0]
                    self.assertIsInstance(self_arg.annotation, ast.Name)
                    annotation = cast(ast.Name, self_arg.annotation)
                    self.assertEqual("FlowNameResolutionContext", annotation.id)

    def test_contract_is_public_and_runtime_mro_does_not_include_it(
        self: NameResolutionFlowModuleStructureTests,
    ) -> None:
        """宿主契约必须公开，且不得进入运行时 MRO 遮蔽宿主实现。"""
        self.assertEqual(
            ("FlowNameResolutionContext",),
            _exported_names(_tree(_CONTRACT)),
        )
        self.assertNotIn(FlowNameResolutionContext, FlowNameResolutionMixin.__mro__)

    def test_fragments_have_no_dynamic_probes_or_any(
        self: NameResolutionFlowModuleStructureTests,
    ) -> None:
        """职责模块不得恢复动态字段探测或 ``Any``。"""
        forbidden_calls = {"getattr", "setattr", "hasattr"}
        for module in _FRAGMENTS:
            with self.subTest(module=module):
                names = {
                    node.id
                    for node in ast.walk(_tree(module))
                    if isinstance(node, ast.Name)
                }
                self.assertTrue(forbidden_calls.isdisjoint(names))
                self.assertNotIn("Any", names)

    def test_legacy_private_fragment_paths_are_removed(
        self: NameResolutionFlowModuleStructureTests,
    ) -> None:
        """旧私有职责模块路径必须从生产代码中移除。"""
        self.assertFalse(
            any(_module_path(module).exists() for module in _LEGACY_FRAGMENTS)
        )

    def test_flow_metadata_has_declared_defaults(
        self: NameResolutionFlowModuleStructureTests,
    ) -> None:
        """作用域读取标记和静态声明信息必须由节点显式声明。"""
        scope = HirScope(parent=None)
        declaration = HirVarDecl(name="value")

        self.assertEqual(set(), scope.outer_reads_before_local_write)
        self.assertIsNone(declaration.static_name_resolution_type)
        self.assertIsNone(declaration.class_alias_target)

    def test_legacy_class_alias_marker_is_removed(self) -> None:
        """生产代码与测试不得再依赖私有 class-alias marker。"""

        marker = "_" + "class_alias"
        offenders = [
            path.relative_to(_ROOT)
            for package in ("cyc", "typeflow", "tests")
            for path in (_ROOT / package).rglob("*.py")
            if path != Path(__file__).resolve()
            and any(
                isinstance(node, ast.Attribute) and node.attr == marker
                for node in ast.walk(
                    ast.parse(
                        path.read_text(encoding="utf-8"),
                        filename=str(path),
                    )
                )
            )
        ]

        self.assertEqual([], offenders)


if __name__ == "__main__":
    _ = unittest.main()
