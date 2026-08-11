"""Function codegen family 的依赖、MRO 与编码规范回归测试。"""

from __future__ import annotations

import ast
import unittest
from pathlib import Path
from typing import Final

from cyc.codegen.function_codegen_host import FunctionCodegenHost
from cyc.codegen.functions import FunctionCodegenMixin
from tools.compiler_dependency_audit import audit_compiler_dependencies
from tools.python_coding_standard_audit import audit_python_coding_standard

_ROOT: Final[Path] = Path(__file__).resolve().parents[2]
_CODEGEN_ROOT: Final[Path] = _ROOT / "cyc" / "codegen"
_FACADE_MODULE: Final[str] = "cyc.codegen.functions"
_HOST_MODULE: Final[str] = "cyc.codegen.function_codegen_host"
_FRAGMENT_EXPORTS: Final[dict[str, str]] = {
    "function_codegen_declarations.py": "FunctionCodegenDeclarationsMixin",
    "function_codegen_body.py": "FunctionCodegenBodyMixin",
    "function_codegen_terminators.py": "FunctionCodegenTerminatorsMixin",
}
_FAMILY_MODULES: Final[frozenset[str]] = frozenset(
    {
        _FACADE_MODULE,
        "cyc.codegen.function_codegen_contracts",
        _HOST_MODULE,
        "cyc.codegen.function_codegen_declarations",
        "cyc.codegen.function_codegen_body",
        "cyc.codegen.function_codegen_terminators",
    }
)
_EXPECTED_FRAGMENT_ORDER: Final[tuple[str, ...]] = (
    "FunctionCodegenDeclarationsMixin",
    "FunctionCodegenBodyMixin",
    "FunctionCodegenTerminatorsMixin",
)
_FORBIDDEN_DYNAMIC_CALLS: Final[frozenset[str]] = frozenset(
    {"getattr", "setattr", "hasattr"}
)


def _syntax_tree(path: Path) -> ast.Module:
    """解析指定 Python 模块。"""

    return ast.parse(path.read_text(encoding="utf-8"), filename=str(path))


def _imported_modules(tree: ast.Module) -> frozenset[str]:
    """返回模块中的绝对 import 集合。"""

    modules: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            modules.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module is not None:
            modules.add(node.module)
    return frozenset(modules)


def _literal_all(tree: ast.Module) -> tuple[str, ...]:
    """返回模块字面量 ``__all__`` 声明。"""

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


class FunctionCodegenStructureTests(unittest.TestCase):
    """验证 function codegen facade 与职责模块保持单向、显式组合。"""

    def test_family_is_absent_from_import_sccs(self) -> None:
        """验证 function codegen family 不属于 import SCC。"""

        result = audit_compiler_dependencies(_ROOT)
        family_sccs = tuple(
            scc for scc in result.sccs if _FAMILY_MODULES.intersection(scc.members)
        )
        self.assertEqual((), family_sccs)

    def test_fragments_import_public_host_but_not_facade(self) -> None:
        """验证职责模块仅依赖公开 host，不反向导入 facade。"""

        for filename, export_name in _FRAGMENT_EXPORTS.items():
            tree = _syntax_tree(_CODEGEN_ROOT / filename)
            imported_modules = _imported_modules(tree)
            with self.subTest(filename=filename):
                self.assertNotIn(_FACADE_MODULE, imported_modules)
                self.assertIn(_HOST_MODULE, imported_modules)
                self.assertEqual((export_name,), _literal_all(tree))

    def test_family_uses_no_dynamic_field_helpers(self) -> None:
        """验证职责模块与 contracts 不依赖动态字段探测。"""

        filenames = (*_FRAGMENT_EXPORTS, "function_codegen_contracts.py")
        for filename in filenames:
            calls = {
                node.func.id
                for node in ast.walk(_syntax_tree(_CODEGEN_ROOT / filename))
                if isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
            }
            with self.subTest(filename=filename):
                self.assertTrue(_FORBIDDEN_DYNAMIC_CALLS.isdisjoint(calls))

    def test_runtime_host_does_not_shadow_composite_methods(self) -> None:
        """验证 runtime-empty host 不遮蔽 composite function 方法。"""

        runtime_capabilities = {
            name
            for name in FunctionCodegenHost.__dict__
            if not (name.startswith("__") and name.endswith("__"))
        }
        self.assertEqual(set(), runtime_capabilities)
        self.assertEqual(
            _EXPECTED_FRAGMENT_ORDER,
            tuple(base.__name__ for base in FunctionCodegenMixin.__mro__[1:4]),
        )
        self.assertIs(FunctionCodegenHost, FunctionCodegenMixin.__mro__[4])

    def test_host_stub_declares_static_capabilities_only(self) -> None:
        """验证静态 capability 只存在于公开 host stub。"""

        runtime_source = (_CODEGEN_ROOT / "function_codegen_host.py").read_text(
            encoding="utf-8"
        )
        stub_source = (_CODEGEN_ROOT / "function_codegen_host.pyi").read_text(
            encoding="utf-8"
        )
        self.assertNotIn("def _translate_terminator(", runtime_source)
        self.assertIn("def _translate_terminator(", stub_source)
        self.assertNotIn("TYPE_CHECKING", runtime_source + stub_source)
        self.assertNotIn("# pyright:", runtime_source + stub_source)

    def test_family_has_no_python_standard_findings(self) -> None:
        """验证 function codegen family 满足项目 Python 编码规范扫描。"""

        result = audit_python_coding_standard(_ROOT)
        findings = {
            finding: count
            for finding, count in result.findings.items()
            if finding.module in _FAMILY_MODULES
        }
        self.assertEqual({}, findings)


if __name__ == "__main__":
    _ = unittest.main()
