"""HIR 类型检查模块边界的结构门禁。"""

from __future__ import annotations

import ast
import unittest
from pathlib import Path
from typing import Final, cast

from cyc.hir.callable_dispatch import CallableUnionDispatch
from cyc.hir.nodes import HirClass, HirFunction, HirPrimitiveType, PrimitiveKind
from cyc.hir.semantic_analysis.type_check_host import TypeCheckMixinBase
from cyc.hir.semantic_analysis.type_check_orchestration import TypeCheckAnalyzer
from cyc.hir.semantic_analysis.type_checks import TypeCheckSupportMixin
from cyc.hir.semantic_analysis.type_inference import TypeInferrer
from tools.compiler_dependency_audit import audit_compiler_dependencies
from tools.python_coding_standard_audit import audit_python_coding_standard

__all__: list[str] = ["TypeChecksModuleStructureTests"]


_PACKAGE: Final[str] = "cyc.hir.semantic_analysis"
_ROOT: Final[Path] = Path(__file__).resolve().parents[2]
_FACADE: Final[str] = f"{_PACKAGE}.type_checks"
_HOST: Final[str] = f"{_PACKAGE}.type_check_host"
_ORCHESTRATOR: Final[str] = f"{_PACKAGE}.type_check_orchestration"
_CONTRACT: Final[str] = "cyc.hir.callable_dispatch"
_FRAGMENTS: Final[tuple[str, ...]] = (
    f"{_PACKAGE}.type_resolution_support",
    f"{_PACKAGE}.type_assignability",
    f"{_PACKAGE}.type_interface_runtime_abi",
    f"{_PACKAGE}.type_callable_specialization",
    f"{_PACKAGE}.type_runtime_shapes",
)
_PUBLIC_CLASSES: Final[tuple[str, ...]] = (
    "TypeResolutionSupportMixin",
    "TypeAssignabilityMixin",
    "InterfaceRuntimeAbiTypeCheckMixin",
    "CallableSpecializationTypeCheckMixin",
    "RuntimeShapeTypeCheckMixin",
)
_LEGACY_FRAGMENTS: Final[tuple[str, ...]] = (
    "_type_check_support_type_resolution",
    "_type_check_support_assignability",
    "_type_check_support_interface_runtime_abi",
    "_type_check_support_callable_specialization",
    "_type_check_support_runtime_shape_checks",
)
_LEGACY_METADATA: Final[frozenset[str]] = frozenset(
    {
        "_" + "callable_union_dispatches",
        "_" + "is_hard_protocol",
    }
)
_FAMILY: Final[frozenset[str]] = frozenset(
    {_FACADE, _HOST, _ORCHESTRATOR, _CONTRACT, *_FRAGMENTS}
)


def _module_path(module: str, *, suffix: str = ".py") -> Path:
    """把模块名转换为仓库内源文件路径。"""
    return _ROOT.joinpath(*module.split(".")).with_suffix(suffix)


def _tree(module: str, *, suffix: str = ".py") -> ast.Module:
    """解析目标模块的抽象语法树。"""
    path = _module_path(module, suffix=suffix)
    return ast.parse(path.read_text(encoding="utf-8"), filename=str(path))


def _exported_names(tree: ast.Module) -> tuple[str, ...]:
    """读取模块字面量 ``__all__`` 声明。"""
    for statement in tree.body:
        if not isinstance(statement, ast.AnnAssign):
            continue
        if not isinstance(statement.target, ast.Name):
            continue
        if statement.target.id != "__all__":
            continue
        value = cast(ast.List, statement.value)
        return tuple(cast(str, cast(ast.Constant, item).value) for item in value.elts)
    return ()


class TypeChecksModuleStructureTests(unittest.TestCase):
    """验证 facade、公开职责模块、typed host 与显式 metadata。"""

    def test_family_has_no_import_scc(self) -> None:
        """目标模块族不得属于非平凡 import 强连通分量。"""
        result = audit_compiler_dependencies(_ROOT)
        offenders = [
            scc.members for scc in result.sccs if _FAMILY.intersection(scc.members)
        ]
        self.assertEqual([], offenders)

    def test_facade_composes_exactly_five_public_responsibilities(self) -> None:
        """facade 只按既有顺序组合五个公开职责。"""
        tree = _tree(_FACADE)
        imports = {
            node.module
            for node in ast.walk(tree)
            if isinstance(node, ast.ImportFrom)
            and node.module is not None
            and node.module.startswith(f"{_PACKAGE}.type_")
        }
        self.assertEqual(set(_FRAGMENTS), imports)
        facade_class = cast(ast.ClassDef, tree.body[-1])
        base_names = tuple(
            base.id for base in facade_class.bases if isinstance(base, ast.Name)
        )
        self.assertEqual(_PUBLIC_CLASSES, base_names)

    def test_fragments_use_only_public_import_boundaries(self) -> None:
        """职责模块不得反向依赖 facade 或跨模块私有名称。"""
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

    def test_fragment_classes_are_public_and_exported(self) -> None:
        """跨模块组合的职责类必须由 ``__all__`` 单独导出。"""
        for module, class_name in zip(_FRAGMENTS, _PUBLIC_CLASSES, strict=True):
            with self.subTest(module=module):
                tree = _tree(module)
                class_names = {
                    statement.name
                    for statement in tree.body
                    if isinstance(statement, ast.ClassDef)
                }
                self.assertIn(class_name, class_names)
                self.assertEqual((class_name,), _exported_names(tree))

    def test_runtime_host_does_not_shadow_composite_methods(self) -> None:
        """静态 host 只在 ``.pyi`` 声明能力，不提供运行时 stub。"""
        shadowing_names = {
            name
            for name in TypeCheckMixinBase.__dict__
            if name.startswith(("_resolve", "_check", "_is", "_class"))
        }
        self.assertEqual(set(), shadowing_names)
        self.assertEqual(
            _PUBLIC_CLASSES,
            tuple(base.__name__ for base in TypeCheckSupportMixin.__mro__[1:6]),
        )
        self.assertEqual(
            ("TypeCheckMixinBase",),
            _exported_names(_tree(_HOST, suffix=".pyi")),
        )

    def test_type_inferrer_uses_explicit_type_check_collaborator(self) -> None:
        """TypeInferrer 不得再直接承载 type-check mixin MRO。"""
        self.assertNotIn(TypeCheckSupportMixin, TypeInferrer.__mro__)
        self.assertEqual(
            "TypeCheckAnalyzer",
            TypeCheckAnalyzer.__name__,
        )
        root_tree = _tree(f"{_PACKAGE}.type_inference")
        base_names = {
            base.id
            for statement in root_tree.body
            if isinstance(statement, ast.ClassDef) and statement.name == "TypeInferrer"
            for base in statement.bases
            if isinstance(base, ast.Name)
        }
        self.assertNotIn("TypeCheckSupportMixin", base_names)

    def test_fragments_have_no_dynamic_probes_any_or_suppression(self) -> None:
        """职责模块不得恢复动态字段探测、``Any`` 或检查抑制。"""
        forbidden_calls = {"getattr", "hasattr", "setattr"}
        for module in _FRAGMENTS:
            with self.subTest(module=module):
                tree = _tree(module)
                names = {
                    node.id for node in ast.walk(tree) if isinstance(node, ast.Name)
                }
                source = _module_path(module).read_text(encoding="utf-8")
                self.assertTrue(forbidden_calls.isdisjoint(names))
                self.assertNotIn("Any", names)
                self.assertNotIn("type: ignore", source)
                self.assertNotIn("pyright:", source)
                self.assertNotIn("noqa", source)

    def test_legacy_private_fragment_paths_are_removed(self) -> None:
        """旧私有职责模块文件必须消失。"""
        directory = _ROOT / "cyc" / "hir" / "semantic_analysis"
        self.assertFalse(
            any((directory / f"{name}.py").exists() for name in _LEGACY_FRAGMENTS)
        )

    def test_type_check_metadata_has_declared_defaults(self) -> None:
        """callable union 与 hard protocol metadata 必须由节点显式声明。"""
        function = HirFunction(name="subject")
        protocol_class = HirClass(name="SubjectProtocol")

        self.assertEqual({}, function.callable_union_dispatches)
        self.assertFalse(protocol_class.is_hard_protocol)
        dispatch: CallableUnionDispatch[HirFunction, HirPrimitiveType] = {
            "type": HirPrimitiveType(kind=PrimitiveKind.INT64),
            "positions": (0,),
            "cases": [],
        }
        self.assertEqual((0,), dispatch["positions"])

    def test_legacy_type_check_metadata_markers_are_removed(self) -> None:
        """生产代码、typeflow 与测试不得再依赖旧私有 metadata。"""
        offenders: list[tuple[Path, str]] = []
        this_file = Path(__file__).resolve()
        for package in ("cyc", "typeflow", "tests"):
            for path in (_ROOT / package).rglob("*.py"):
                if path == this_file:
                    continue
                tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
                for node in ast.walk(tree):
                    if (
                        isinstance(node, ast.Attribute)
                        and node.attr in _LEGACY_METADATA
                    ):
                        offenders.append((path.relative_to(_ROOT), node.attr))
                    if not isinstance(node, ast.Call):
                        continue
                    if not isinstance(node.func, ast.Name):
                        continue
                    if node.func.id not in {"getattr", "hasattr", "setattr"}:
                        continue
                    if len(node.args) < 2 or not isinstance(node.args[1], ast.Constant):
                        continue
                    if node.args[1].value in _LEGACY_METADATA:
                        offenders.append((path.relative_to(_ROOT), node.args[1].value))
        self.assertEqual([], offenders)

    def test_family_has_no_python_standard_findings(self) -> None:
        """更新后的目标模块族必须满足项目 Python 规范扫描。"""
        result = audit_python_coding_standard(_ROOT)
        findings = {
            finding: count
            for finding, count in result.findings.items()
            if finding.module in _FAMILY
        }
        self.assertEqual({}, findings)


if __name__ == "__main__":
    _ = unittest.main()
