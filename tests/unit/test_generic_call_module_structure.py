"""泛型调用推断模块边界的结构门禁。"""

from __future__ import annotations

import ast
import unittest
from pathlib import Path
from typing import ClassVar, Final, cast, override

from cyc.hir.semantic_analysis.generic_call_host import GenericCallInferenceMixinBase
from cyc.hir.semantic_analysis.generic_calls import GenericCallInferenceMixin
from tools.compiler_dependency_audit import audit_compiler_dependencies
from tools.python_coding_standard_audit import audit_python_coding_standard

__all__: list[str] = ["GenericCallModuleStructureTests"]


_PACKAGE: Final[str] = "cyc.hir.semantic_analysis"
_FACADE: Final[str] = f"{_PACKAGE}.generic_calls"
_HOST: Final[str] = f"{_PACKAGE}.generic_call_host"
_FRAGMENTS: Final[tuple[str, ...]] = (
    f"{_PACKAGE}.generic_substitution",
    f"{_PACKAGE}.generic_type_substitution",
    f"{_PACKAGE}.generic_parameter_specialization",
    f"{_PACKAGE}.generic_variadic_specialization",
    f"{_PACKAGE}.generic_keyword_argument_rewrite",
    f"{_PACKAGE}.generic_variadic_body_rewrite",
    f"{_PACKAGE}.generic_union_parameter_specialization",
)
_PRIVATE_FRAGMENT_NAMES: Final[tuple[str, ...]] = (
    "_generic_call_inference_generic_substitution_01",
    "_generic_call_inference_generic_substitution_02",
    "_generic_call_inference_parameter_specialization_01",
    "_generic_call_inference_variadic_rewrite_01",
    "_generic_call_inference_variadic_rewrite_02",
    "_generic_call_inference_variadic_rewrite_03",
    "_generic_call_inference_variadic_rewrite_04",
)
_PUBLIC_CLASSES: Final[tuple[str, ...]] = (
    "GenericSubstitutionMixin",
    "GenericTypeSubstitutionMixin",
    "ParameterSpecializationMixin",
    "VariadicSpecializationMixin",
    "KeywordArgumentRewriteMixin",
    "VariadicBodyRewriteMixin",
    "UnionParameterSpecializationMixin",
)
_MRO_CLASSES: Final[tuple[str, ...]] = (
    "ParameterSpecializationMixin",
    "VariadicSpecializationMixin",
    "KeywordArgumentRewriteMixin",
    "VariadicBodyRewriteMixin",
    "UnionParameterSpecializationMixin",
    "GenericSubstitutionMixin",
    "GenericTypeSubstitutionMixin",
)


def _module_path(root: Path, module: str) -> Path:
    """把仓库内模块名转换成 Python 源文件路径。"""
    return root.joinpath(*module.split(".")).with_suffix(".py")


def _tree(root: Path, module: str) -> ast.Module:
    """解析指定模块的语法树。"""
    source = _module_path(root, module).read_text(encoding="utf-8")
    return ast.parse(source)


def _exported_names(tree: ast.Module) -> tuple[str, ...]:
    """读取模块静态声明的 ``__all__`` 名称。"""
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


class GenericCallModuleStructureTests(unittest.TestCase):
    """验证 facade、分片和宿主契约保持单向依赖。"""

    root: ClassVar[Path]

    @classmethod
    @override
    def setUpClass(cls) -> None:
        """定位仓库根目录。"""
        cls.root = Path(__file__).resolve().parents[2]

    def test_generic_call_family_has_no_import_scc(self) -> None:
        """目标模块族不得属于任何 import 强连通分量。"""
        result = audit_compiler_dependencies(self.root)
        family = {_FACADE, _HOST, *_FRAGMENTS}
        offenders = [
            scc.members for scc in result.sccs if family.intersection(scc.members)
        ]
        self.assertEqual([], offenders)

    def test_fragments_do_not_import_facade_or_private_cross_module_names(self) -> None:
        """分片不得反向依赖 facade，也不得跨模块导入私有符号。"""
        for module in _FRAGMENTS:
            with self.subTest(module=module):
                imports = [
                    node
                    for node in ast.walk(_tree(self.root, module))
                    if isinstance(node, ast.ImportFrom)
                ]
                self.assertNotIn(_FACADE, {node.module for node in imports})
                private_names = [
                    alias.name
                    for node in imports
                    for alias in node.names
                    if alias.name.startswith("_")
                ]
                self.assertEqual([], private_names)

    def test_fragment_classes_are_public_and_exported(self) -> None:
        """跨分片组合的类名必须公开并由 ``__all__`` 导出。"""
        for module, class_name in zip(_FRAGMENTS, _PUBLIC_CLASSES, strict=True):
            with self.subTest(module=module):
                tree = _tree(self.root, module)
                classes = {
                    statement.name
                    for statement in tree.body
                    if isinstance(statement, ast.ClassDef)
                }
                self.assertIn(class_name, classes)
                self.assertEqual((class_name,), _exported_names(tree))

    def test_legacy_private_fragment_paths_are_removed(self) -> None:
        """旧编号私有分片路径不得继续存在或被 facade 导入。"""
        facade_source = _module_path(self.root, _FACADE).read_text(encoding="utf-8")
        for module_name in _PRIVATE_FRAGMENT_NAMES:
            with self.subTest(module=module_name):
                self.assertFalse(
                    (
                        self.root
                        / "cyc"
                        / "hir"
                        / "semantic_analysis"
                        / f"{module_name}.py"
                    ).exists()
                )
                self.assertNotIn(module_name, facade_source)

    def test_fragments_inherit_runtime_empty_typed_host(self) -> None:
        """职责模块必须共享不遮蔽组合方法的公开静态宿主。"""
        for module, class_name in zip(_FRAGMENTS, _PUBLIC_CLASSES, strict=True):
            with self.subTest(module=module):
                tree = _tree(self.root, module)
                class_node = next(
                    statement
                    for statement in tree.body
                    if isinstance(statement, ast.ClassDef)
                    and statement.name == class_name
                )
                bases = {
                    base.id for base in class_node.bases if isinstance(base, ast.Name)
                }
                self.assertEqual({"GenericCallInferenceMixinBase"}, bases)

    def test_runtime_host_is_empty_and_static_stub_declares_capabilities(self) -> None:
        """运行时宿主不得遮蔽 MRO，静态能力只由同名 stub 声明。"""
        runtime_capabilities = {
            name
            for name in GenericCallInferenceMixinBase.__dict__
            if not (name.startswith("__") and name.endswith("__"))
        }
        self.assertEqual(set(), runtime_capabilities)
        self.assertIs(
            GenericCallInferenceMixinBase, GenericCallInferenceMixin.__mro__[-3]
        )
        host_source = _module_path(self.root, _HOST).read_text(encoding="utf-8")
        stub_source = (
            _module_path(self.root, _HOST)
            .with_suffix(".pyi")
            .read_text(encoding="utf-8")
        )
        self.assertNotIn("def _resolve_type(", host_source)
        self.assertNotIn("def _resolve_type(", stub_source)
        semantic_stub_source = (
            _module_path(self.root, f"{_PACKAGE}.semantic_inference_host")
            .with_suffix(".pyi")
            .read_text(encoding="utf-8")
        )
        self.assertIn("def _resolve_type(", semantic_stub_source)
        self.assertNotIn("TYPE_CHECKING", host_source + stub_source)
        self.assertNotIn("# pyright:", host_source + stub_source)

    def test_facade_composes_exact_public_responsibilities(self) -> None:
        """Facade 只按稳定次序组合七个公开职责。"""
        actual_order = tuple(
            base.__name__ for base in GenericCallInferenceMixin.__mro__[1:8]
        )
        self.assertEqual(_MRO_CLASSES, actual_order)

    def test_fragments_have_no_dynamic_probes(self) -> None:
        """职责模块内不得恢复动态字段探测或 ``Any``。"""
        forbidden_calls = {"getattr", "setattr", "hasattr"}
        for module in _FRAGMENTS:
            with self.subTest(module=module):
                names = {
                    node.id
                    for node in ast.walk(_tree(self.root, module))
                    if isinstance(node, ast.Name)
                }
                self.assertTrue(forbidden_calls.isdisjoint(names))
                self.assertNotIn("Any", names)

    def test_transitional_public_paths_are_removed(self) -> None:
        """过渡 contract 与错位的 variadic name 模块必须退出。"""
        package_root = self.root / "cyc" / "hir" / "semantic_analysis"
        for filename in (
            "generic_call_contract.py",
            "generic_variadic_name_rewrite.py",
        ):
            with self.subTest(filename=filename):
                self.assertFalse((package_root / filename).exists())

    def test_family_has_no_python_standard_findings(self) -> None:
        """更新后的 generic-call family 必须满足项目 Python 规范扫描。"""
        result = audit_python_coding_standard(self.root)
        family = {_FACADE, _HOST, *_FRAGMENTS}
        findings = {
            finding: count
            for finding, count in result.findings.items()
            if finding.module in family
        }
        self.assertEqual({}, findings)


if __name__ == "__main__":
    _ = unittest.main()
