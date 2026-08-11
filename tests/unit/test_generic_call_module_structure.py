"""泛型调用推断模块边界的结构门禁。"""

from __future__ import annotations

import ast
import unittest
from pathlib import Path
from typing import Final, cast

from tools.compiler_dependency_audit import audit_compiler_dependencies

__all__: list[str] = ["GenericCallModuleStructureTests"]


_PACKAGE: Final[str] = "cyc.hir.semantic_analysis"
_FACADE: Final[str] = f"{_PACKAGE}.generic_calls"
_CONTRACT: Final[str] = f"{_PACKAGE}.generic_call_contract"
_FRAGMENTS: Final[tuple[str, ...]] = (
    f"{_PACKAGE}.generic_substitution",
    f"{_PACKAGE}.generic_type_substitution",
    f"{_PACKAGE}.generic_parameter_specialization",
    f"{_PACKAGE}.generic_variadic_specialization",
    f"{_PACKAGE}.generic_keyword_argument_rewrite",
    f"{_PACKAGE}.generic_variadic_name_rewrite",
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
    "VariadicNameRewriteMixin",
    "UnionParameterSpecializationMixin",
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
        if not isinstance(statement.target, ast.Name) or statement.target.id != "__all__":
            continue
        value = cast(ast.List, statement.value)
        return tuple(cast(str, cast(ast.Constant, item).value) for item in value.elts)
    return ()


class GenericCallModuleStructureTests(unittest.TestCase):
    """验证 facade、分片和宿主契约保持单向依赖。"""

    root: Path

    @classmethod
    def setUpClass(cls) -> None:
        """定位仓库根目录。"""
        cls.root = Path(__file__).resolve().parents[2]

    def test_generic_call_family_has_no_import_scc(self) -> None:
        """目标模块族不得属于任何 import 强连通分量。"""
        result = audit_compiler_dependencies(self.root)
        family = {_FACADE, *_FRAGMENTS}
        offenders = [scc.members for scc in result.sccs if family.intersection(scc.members)]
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
                    statement.name for statement in tree.body if isinstance(statement, ast.ClassDef)
                }
                self.assertIn(class_name, classes)
                self.assertEqual((class_name,), _exported_names(tree))

    def test_legacy_private_fragment_paths_are_removed(self) -> None:
        """旧编号私有分片路径不得继续存在或被 facade 导入。"""
        facade_source = _module_path(self.root, _FACADE).read_text(encoding="utf-8")
        for module_name in _PRIVATE_FRAGMENT_NAMES:
            with self.subTest(module=module_name):
                self.assertFalse(
                    (self.root / "cyc" / "hir" / "semantic_analysis" / f"{module_name}.py").exists()
                )
                self.assertNotIn(module_name, facade_source)

    def test_fragment_methods_declare_typed_host_context(self) -> None:
        """分片方法必须显式声明静态宿主能力契约。"""
        for module in _FRAGMENTS:
            with self.subTest(module=module):
                methods = [
                    node
                    for node in ast.walk(_tree(self.root, module))
                    if isinstance(node, ast.FunctionDef)
                ]
                for method in methods:
                    self_arg = method.args.args[0]
                    self.assertIsInstance(self_arg.annotation, ast.Name)
                    annotation = cast(ast.Name, self_arg.annotation)
                    self.assertEqual("GenericCallInferenceContext", annotation.id)

    def test_contract_is_public_and_fragments_have_no_dynamic_probes(self) -> None:
        """宿主契约必须公开，分片内不得恢复动态字段探测。"""
        self.assertEqual(
            ("GenericCallInferenceContext",),
            _exported_names(_tree(self.root, _CONTRACT)),
        )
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


if __name__ == "__main__":
    _ = unittest.main()
