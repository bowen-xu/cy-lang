"""LLVM type codegen family 的依赖与静态模型回归测试。"""

from __future__ import annotations

import ast
import unittest
from pathlib import Path
from typing import Final

from cyc.codegen.llvm_type_host import LLVMTypeCodegenHost
from cyc.codegen.types import LLVMTypeCodegenMixin
from tools.compiler_dependency_audit import audit_compiler_dependencies
from tools.python_coding_standard_audit import audit_python_coding_standard

_ROOT: Final[Path] = Path(__file__).resolve().parents[2]
_CODEGEN_ROOT: Final[Path] = _ROOT / "cyc" / "codegen"
_FACADE_MODULE: Final[str] = "cyc.codegen.types"
_HOST_MODULE: Final[str] = "cyc.codegen.llvm_type_host"
_FRAGMENT_FILES: Final[tuple[str, ...]] = (
    "llvm_type_callable_and_aggregate_abi.py",
    "llvm_type_general_mapping.py",
    "llvm_type_mir_values.py",
    "llvm_type_recursive_callable_metadata.py",
)
_FRAGMENT_EXPORTS: Final[dict[str, str]] = {
    "llvm_type_callable_and_aggregate_abi.py": (
        "LLVMTypeCodegenCallableAndAggregateAbiMixin"
    ),
    "llvm_type_general_mapping.py": ("LLVMTypeCodegenGeneralTypeMappingMixin"),
    "llvm_type_mir_values.py": "LLVMTypeCodegenMirValueTypesMixin",
    "llvm_type_recursive_callable_metadata.py": (
        "LLVMTypeCodegenRecursiveCallableMetadataMixin"
    ),
}
_FAMILY_MODULES: Final[frozenset[str]] = frozenset(
    {
        _FACADE_MODULE,
        "cyc.codegen.llvm_type_callable_and_aggregate_abi",
        "cyc.codegen.llvm_type_contracts",
        "cyc.codegen.llvm_type_general_mapping",
        _HOST_MODULE,
        "cyc.codegen.llvm_type_mir_values",
        "cyc.codegen.llvm_type_recursive_callable_metadata",
    }
)
_EXPECTED_RUNTIME_FRAGMENT_ORDER: Final[tuple[str, ...]] = (
    "LLVMTypeCodegenCallableAndAggregateAbiMixin",
    "LLVMTypeCodegenRecursiveCallableMetadataMixin",
    "LLVMTypeCodegenMirValueTypesMixin",
    "LLVMTypeCodegenGeneralTypeMappingMixin",
)
_FORBIDDEN_DYNAMIC_CALLS: Final[frozenset[str]] = frozenset(
    {"getattr", "setattr", "hasattr"}
)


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

    def test_facade_is_not_in_an_import_scc(self) -> None:
        """验证 LLVM type facade 不属于 import SCC。"""

        result = audit_compiler_dependencies(_ROOT)
        facade_sccs = tuple(scc for scc in result.sccs if _FACADE_MODULE in scc.members)

        self.assertEqual((), facade_sccs)

    def test_fragments_do_not_import_facade(self) -> None:
        """验证 fragments 单向依赖公开 host，不反向导入 facade。"""

        for filename in _FRAGMENT_FILES:
            imported_modules = _imported_modules(_syntax_tree(filename))
            with self.subTest(filename=filename):
                self.assertNotIn(_FACADE_MODULE, imported_modules)
                self.assertIn(_HOST_MODULE, imported_modules)

    def test_fragments_export_public_mixins(self) -> None:
        """验证每个职责模块显式导出公共 mixin。"""

        for filename, class_name in _FRAGMENT_EXPORTS.items():
            with self.subTest(filename=filename):
                self.assertEqual(_literal_all(_syntax_tree(filename)), (class_name,))

    def test_fragments_do_not_use_dynamic_field_helpers(self) -> None:
        """验证 LLVM type family 不依赖动态字段探测。"""

        for filename in _FRAGMENT_FILES:
            calls = {
                node.func.id
                for node in ast.walk(_syntax_tree(filename))
                if isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
            }
            with self.subTest(filename=filename):
                self.assertTrue(_FORBIDDEN_DYNAMIC_CALLS.isdisjoint(calls))

    def test_runtime_host_does_not_shadow_composite_methods(self) -> None:
        """验证运行时 host 不声明会遮蔽 composite codegen 的方法。"""

        runtime_capabilities = {
            name
            for name in LLVMTypeCodegenHost.__dict__
            if not (name.startswith("__") and name.endswith("__"))
        }

        self.assertEqual(set(), runtime_capabilities)
        self.assertIs(
            LLVMTypeCodegenHost,
            LLVMTypeCodegenMixin.__mro__[5],
        )

    def test_host_stub_declares_static_capabilities_only(self) -> None:
        """验证静态能力仅存在于公开 host stub。"""

        runtime_source = (_CODEGEN_ROOT / "llvm_type_host.py").read_text(
            encoding="utf-8"
        )
        stub_source = (_CODEGEN_ROOT / "llvm_type_host.pyi").read_text(encoding="utf-8")

        self.assertNotIn("def _llvm_type(", runtime_source)
        self.assertIn("def _llvm_type(", stub_source)
        self.assertIn("def _llvm_variant_type(", stub_source)
        self.assertIn("def _abi_sizeof(", stub_source)
        self.assertNotIn("TYPE_CHECKING", runtime_source + stub_source)
        self.assertNotIn("# pyright:", runtime_source + stub_source)

    def test_fragment_order_preserves_runtime_dispatch(self) -> None:
        """验证 facade 的职责 mixin 顺序保持不变。"""

        self.assertEqual(
            tuple(base.__name__ for base in LLVMTypeCodegenMixin.__mro__[1:5]),
            _EXPECTED_RUNTIME_FRAGMENT_ORDER,
        )

    def test_family_has_no_python_standard_findings(self) -> None:
        """验证 LLVM type family 满足项目 Python 编码规范扫描。"""

        result = audit_python_coding_standard(_ROOT)
        findings = {
            finding: count
            for finding, count in result.findings.items()
            if finding.module in _FAMILY_MODULES
        }

        self.assertEqual({}, findings)


if __name__ == "__main__":
    _ = unittest.main()
