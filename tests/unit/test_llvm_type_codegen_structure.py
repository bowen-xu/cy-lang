"""LLVM type codegen family 的依赖与静态模型回归测试。"""

from __future__ import annotations

import ast
import unittest
from pathlib import Path

from cyc.codegen.types import LLVMTypeCodegenMixin


_CODEGEN_ROOT = Path(__file__).resolve().parents[2] / "cyc" / "codegen"
_FACADE_MODULE = "cyc.codegen.types"
_FRAGMENT_FILES = (
    "_llvm_type_codegen_callable_and_aggregate_abi.py",
    "_llvm_type_codegen_general_type_mapping.py",
    "_llvm_type_codegen_mir_value_types.py",
    "_llvm_type_codegen_recursive_callable_metadata.py",
)
_FRAGMENT_EXPORTS = {
    "_llvm_type_codegen_callable_and_aggregate_abi.py": (
        "LLVMTypeCodegenCallableAndAggregateAbiMixin"
    ),
    "_llvm_type_codegen_general_type_mapping.py": (
        "LLVMTypeCodegenGeneralTypeMappingMixin"
    ),
    "_llvm_type_codegen_mir_value_types.py": "LLVMTypeCodegenMirValueTypesMixin",
    "_llvm_type_codegen_recursive_callable_metadata.py": (
        "LLVMTypeCodegenRecursiveCallableMetadataMixin"
    ),
}
_EXPECTED_RUNTIME_FRAGMENT_ORDER = (
    "LLVMTypeCodegenCallableAndAggregateAbiMixin",
    "LLVMTypeCodegenRecursiveCallableMetadataMixin",
    "LLVMTypeCodegenMirValueTypesMixin",
    "LLVMTypeCodegenGeneralTypeMappingMixin",
)
_FORBIDDEN_DYNAMIC_CALLS = {"getattr", "setattr", "hasattr"}


def _syntax_tree(filename: str) -> ast.Module:
    """解析指定 type codegen 模块。"""

    path = _CODEGEN_ROOT / filename
    return ast.parse(path.read_text(encoding="utf-8"), filename=str(path))


def _imported_modules(tree: ast.Module) -> frozenset[str]:
    """返回语法树中的绝对导入名称集合。"""

    modules: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            modules.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module is not None:
            modules.add(node.module)
    return frozenset(modules)


def _literal_all(tree: ast.Module) -> tuple[str, ...]:
    """返回模块显式声明的 ``__all__`` 字面量。"""

    for node in tree.body:
        if not isinstance(node, ast.AnnAssign):
            continue
        if not isinstance(node.target, ast.Name) or node.target.id != "__all__":
            continue
        if not isinstance(node.value, (ast.List, ast.Tuple)):
            break
        return tuple(
            element.value
            for element in node.value.elts
            if isinstance(element, ast.Constant) and isinstance(element.value, str)
        )
    raise AssertionError("模块缺少字面量 __all__ 声明")


class LLVMTypeCodegenStructureTests(unittest.TestCase):
    """验证 facade、fragment 和 typing contract 保持单向依赖。"""

    def test_fragments_do_not_import_facade(self) -> None:
        for filename in _FRAGMENT_FILES:
            with self.subTest(filename=filename):
                self.assertNotIn(
                    _FACADE_MODULE,
                    _imported_modules(_syntax_tree(filename)),
                )

    def test_fragments_export_public_mixins(self) -> None:
        for filename, class_name in _FRAGMENT_EXPORTS.items():
            with self.subTest(filename=filename):
                self.assertEqual(_literal_all(_syntax_tree(filename)), (class_name,))

    def test_fragments_do_not_use_dynamic_field_helpers(self) -> None:
        for filename in _FRAGMENT_FILES:
            calls = {
                node.func.id
                for node in ast.walk(_syntax_tree(filename))
                if isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
            }
            with self.subTest(filename=filename):
                self.assertTrue(_FORBIDDEN_DYNAMIC_CALLS.isdisjoint(calls))

    def test_typing_contract_does_not_enter_runtime_mro(self) -> None:
        self.assertNotIn(
            "LLVMTypeCodegenContext",
            {base.__name__ for base in LLVMTypeCodegenMixin.__mro__},
        )

    def test_fragment_order_preserves_runtime_dispatch(self) -> None:
        self.assertEqual(
            tuple(base.__name__ for base in LLVMTypeCodegenMixin.__mro__[1:5]),
            _EXPECTED_RUNTIME_FRAGMENT_ORDER,
        )


if __name__ == "__main__":
    unittest.main()
