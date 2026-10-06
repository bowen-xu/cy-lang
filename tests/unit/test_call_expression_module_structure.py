"""HIR 调用表达式推导模块边界的结构门禁。"""

from __future__ import annotations

import ast
import unittest
from pathlib import Path
from typing import Final, cast

from cyc.hir.metadata import HirRuntimeDispatchMetadata
from cyc.hir.nodes import HirCall, HirClass, HirNameRef, HirParam
from cyc.hir.semantic_analysis.call_expression_host import (
    CallExpressionInferenceMixinBase,
)
from cyc.hir.semantic_analysis.call_expression_orchestration import (
    CallExpressionAnalyzer,
)
from cyc.hir.semantic_analysis.call_expressions import CallExpressionInferenceMixin
from cyc.hir.semantic_analysis.type_inference import TypeInferrer
from tools.compiler_dependency_audit import audit_compiler_dependencies
from tools.python_coding_standard_audit import audit_python_coding_standard

__all__: list[str] = ["CallExpressionModuleStructureTests"]


_PACKAGE: Final[str] = "cyc.hir.semantic_analysis"
_ROOT: Final[Path] = Path(__file__).resolve().parents[2]
_FACADE: Final[str] = f"{_PACKAGE}.call_expressions"
_HOST: Final[str] = f"{_PACKAGE}.call_expression_host"
_CONTRACT: Final[str] = f"{_PACKAGE}.call_contract"
_FRAGMENTS: Final[tuple[str, ...]] = (
    f"{_PACKAGE}.call_dispatch",
    f"{_PACKAGE}.call_argument_dispatch",
    f"{_PACKAGE}.call_closed_interface",
    f"{_PACKAGE}.call_method_resolution",
    f"{_PACKAGE}.call_interface_dispatch",
    f"{_PACKAGE}.call_target_resolution",
    f"{_PACKAGE}.call_constructors",
    f"{_PACKAGE}.call_generic_classes",
    f"{_PACKAGE}.call_destructor_policy",
    f"{_PACKAGE}.call_destructor_statements",
    f"{_PACKAGE}.call_destructor_raises",
    f"{_PACKAGE}.call_destructor_expressions",
    f"{_PACKAGE}.call_destructor_receivers",
    f"{_PACKAGE}.call_destructor_unwind",
)
_PUBLIC_CLASSES: Final[tuple[str, ...]] = (
    "CallDispatchMixin",
    "CallArgumentDispatchMixin",
    "ClosedInterfaceCallMixin",
    "CallMethodResolutionMixin",
    "CallInterfaceDispatchMixin",
    "CallTargetResolutionMixin",
    "CallConstructorResolutionMixin",
    "CallGenericClassResolutionMixin",
    "CallDestructorPolicyMixin",
    "CallDestructorStatementMixin",
    "CallDestructorRaiseMixin",
    "CallDestructorExpressionMixin",
    "CallDestructorReceiverMixin",
    "CallDestructorUnwindMixin",
)
_LEGACY_FRAGMENTS: Final[tuple[str, ...]] = (
    "_call_expression_inference_dispatch_01",
    "_call_expression_inference_dispatch_02",
    "_call_expression_inference_method_resolution_01",
    "_call_expression_inference_method_resolution_02",
    "_call_expression_inference_constructor_resolution_01",
    "_call_expression_inference_constructor_resolution_02",
    "_call_expression_inference_generic_class_resolution_01",
    "_call_expression_inference_destructor_boundary_01",
    "_call_expression_inference_destructor_boundary_02",
    "_call_expression_inference_destructor_boundary_03",
    "_call_expression_inference_destructor_boundary_04",
    "_call_expression_inference_destructor_boundary_05",
    "_call_expression_inference_destructor_boundary_06",
)
_LEGACY_METADATA: Final[frozenset[str]] = frozenset(
    {
        "_" + "direct_field_types",
        "_" + "field_types",
        "_" + "generic_class_instance",
        "_" + "generic_class_template",
        "_" + "method_defs",
        "_" + "readonly",
        "_" + "synthetic_call_unpack_temp",
        "_" + "type_alias_constructor_class",
        "_" + "type_object_constructor_class",
        "_" + "type_object_static_requirement",
        "_" + "type_object_static_target_name",
        "_" + "type_object_static_witness_table_symbol",
        "_" + "type_object_zero_call",
        "_" + "unpack_temps",
    }
)
_FAMILY: Final[frozenset[str]] = frozenset({_FACADE, _HOST, _CONTRACT, *_FRAGMENTS})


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


class CallExpressionModuleStructureTests(unittest.TestCase):
    """验证 facade、公开职责、typed host 与显式调用 metadata。"""

    def test_type_inferrer_uses_call_expression_collaborator(self) -> None:
        """TypeInferrer 通过显式 analyzer 访问 call-expression 职责。"""

        self.assertNotIn(CallExpressionInferenceMixin, TypeInferrer.__mro__)
        self.assertEqual("CallExpressionAnalyzer", CallExpressionAnalyzer.__name__)

    def test_family_has_no_import_scc(self) -> None:
        """目标模块族不得属于非平凡 import 强连通分量。"""

        result = audit_compiler_dependencies(_ROOT)
        offenders = [
            scc.members for scc in result.sccs if _FAMILY.intersection(scc.members)
        ]
        self.assertEqual([], offenders)

    def test_facade_composes_exactly_fourteen_public_responsibilities(self) -> None:
        """facade 只按既有顺序组合十四个公开职责。"""

        tree = _tree(_FACADE)
        imports = {
            node.module
            for node in ast.walk(tree)
            if isinstance(node, ast.ImportFrom)
            and node.module is not None
            and node.module.startswith(f"{_PACKAGE}.call_")
            and node.module not in {_CONTRACT, _HOST}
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
            for name in CallExpressionInferenceMixinBase.__dict__
            if name.startswith("_")
        } - {
            "__dict__",
            "__doc__",
            "__firstlineno__",
            "__module__",
            "__static_attributes__",
            "__weakref__",
        }
        self.assertEqual(set(), shadowing_names)
        self.assertEqual(
            _PUBLIC_CLASSES,
            tuple(base.__name__ for base in CallExpressionInferenceMixin.__mro__[1:15]),
        )
        self.assertEqual(
            ("CallExpressionInferenceMixinBase",),
            _exported_names(_tree(_HOST, suffix=".pyi")),
        )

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

    def test_call_metadata_has_declared_defaults(self) -> None:
        """调用、构造、参数与运行时 dispatch metadata 必须显式声明。"""

        call = HirCall(callee=HirNameRef(name="subject"), args=[])
        cls = HirClass(name="Subject")
        param = HirParam(name="value")
        dispatch = HirRuntimeDispatchMetadata()

        self.assertIsNone(call.resolved_func)
        self.assertIsNone(call.resolved_ctor)
        self.assertEqual([], call.unpack_temporaries)
        self.assertFalse(call.is_type_object_zero_call)
        self.assertEqual({}, cls.field_types)
        self.assertEqual({}, cls.method_definitions)
        self.assertFalse(cls.is_generic_class_instance)
        self.assertIsNone(param.resolved_type)
        self.assertIsNone(dispatch.type_object_static_requirement)
        self.assertIsNone(dispatch.type_object_static_target_name)
        self.assertIsNone(dispatch.type_object_static_witness_table_symbol)

    def test_legacy_call_metadata_markers_are_removed(self) -> None:
        """生产代码、typeflow 与测试不得再依赖旧私有调用 metadata。"""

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
                        and not (
                            isinstance(node.value, ast.Name) and node.value.id == "self"
                        )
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
