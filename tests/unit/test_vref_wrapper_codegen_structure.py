"""Vref wrapper codegen family 的依赖、MRO 与 source-reader 回归测试。"""

from __future__ import annotations

import ast
import unittest
from pathlib import Path
from typing import Final

from cyc.codegen.vref_wrapper_codegen_host import VrefWrapperCodegenHost
from cyc.codegen.vref_wrappers import VrefWrapperCodegenMixin
from tools._compiler_gate_sources import read_gate_source
from tools.compiler_dependency_audit import audit_compiler_dependencies
from tools.python_coding_standard_audit import audit_python_coding_standard

_ROOT: Final[Path] = Path(__file__).resolve().parents[2]
_CODEGEN_ROOT: Final[Path] = _ROOT / "cyc" / "codegen"
_FACADE_MODULE: Final[str] = "cyc.codegen.vref_wrappers"
_HOST_MODULE: Final[str] = "cyc.codegen.vref_wrapper_codegen_host"
_FRAGMENT_EXPORTS: Final[dict[str, str]] = {
    "vref_wrapper_codegen_actual_method_resolution.py": (
        "VrefWrapperCodegenActualMethodResolutionMixin"
    ),
    "vref_wrapper_codegen_defaults_and_signatures.py": (
        "VrefWrapperCodegenDefaultsAndSignaturesMixin"
    ),
    "vref_wrapper_codegen_interface_identity.py": (
        "VrefWrapperCodegenInterfaceIdentityMixin"
    ),
    "vref_wrapper_codegen_type_keys_and_constants.py": (
        "VrefWrapperCodegenTypeKeysAndConstantsMixin"
    ),
    "vref_wrapper_codegen_wrapper_emission.py": (
        "VrefWrapperCodegenWrapperEmissionMixin"
    ),
}
_FAMILY_MODULES: Final[frozenset[str]] = frozenset(
    {
        _FACADE_MODULE,
        _HOST_MODULE,
        "cyc.codegen.vref_wrapper_codegen_contracts",
        *(f"cyc.codegen.{Path(filename).stem}" for filename in _FRAGMENT_EXPORTS),
    }
)
_EXPECTED_FRAGMENT_ORDER: Final[tuple[str, ...]] = (
    "VrefWrapperCodegenInterfaceIdentityMixin",
    "VrefWrapperCodegenWrapperEmissionMixin",
    "VrefWrapperCodegenDefaultsAndSignaturesMixin",
    "VrefWrapperCodegenActualMethodResolutionMixin",
    "VrefWrapperCodegenTypeKeysAndConstantsMixin",
)
_OLD_FRAGMENT_FILES: Final[tuple[str, ...]] = (
    "_vref_wrapper_codegen_actual_method_resolution.py",
    "_vref_wrapper_codegen_defaults_and_signatures.py",
    "_vref_wrapper_codegen_interface_identity.py",
    "_vref_wrapper_codegen_type_keys_and_constants.py",
    "_vref_wrapper_codegen_wrapper_emission.py",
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


class VrefWrapperCodegenStructureTests(unittest.TestCase):
    """验证 vref wrapper facade 与职责模块保持单向、显式组合。"""

    def test_family_is_absent_from_import_sccs(self) -> None:
        """验证 vref wrapper family 不再属于 import SCC。"""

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
        """验证职责模块不依赖动态 capability 或 semantic field 探测。"""

        family_files = (*_FRAGMENT_EXPORTS, "vref_wrapper_codegen_contracts.py")
        for filename in family_files:
            calls = {
                node.func.id
                for node in ast.walk(_syntax_tree(_CODEGEN_ROOT / filename))
                if isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
            }
            with self.subTest(filename=filename):
                self.assertTrue(_FORBIDDEN_DYNAMIC_CALLS.isdisjoint(calls))

    def test_runtime_host_does_not_shadow_composite_methods(self) -> None:
        """验证 runtime-empty host 不遮蔽 composite wrapper 方法。"""

        runtime_capabilities = {
            name
            for name in VrefWrapperCodegenHost.__dict__
            if not (name.startswith("__") and name.endswith("__"))
        }
        self.assertEqual(set(), runtime_capabilities)
        self.assertEqual(
            _EXPECTED_FRAGMENT_ORDER,
            tuple(base.__name__ for base in VrefWrapperCodegenMixin.__mro__[1:6]),
        )
        self.assertIs(VrefWrapperCodegenHost, VrefWrapperCodegenMixin.__mro__[6])

    def test_host_stub_declares_static_capabilities_only(self) -> None:
        """验证静态 capability 只存在于公开 host stub。"""

        runtime_source = (
            _CODEGEN_ROOT / "vref_wrapper_codegen_host.py"
        ).read_text(encoding="utf-8")
        stub_source = (_CODEGEN_ROOT / "vref_wrapper_codegen_host.pyi").read_text(
            encoding="utf-8"
        )
        self.assertNotIn("def _vref_wrapper_for_abi(", runtime_source)
        self.assertIn("def _vref_wrapper_for_abi(", stub_source)
        self.assertNotIn("TYPE_CHECKING", runtime_source + stub_source)
        self.assertNotIn("# pyright:", runtime_source + stub_source)

    def test_old_private_fragment_paths_are_absent(self) -> None:
        """验证旧私有模块路径与 import 已完全退出生产代码。"""

        for filename in _OLD_FRAGMENT_FILES:
            with self.subTest(filename=filename):
                self.assertFalse((_CODEGEN_ROOT / filename).exists())
        production_source = "\n".join(
            path.read_text(encoding="utf-8")
            for path in sorted(_CODEGEN_ROOT.glob("*.py"))
        )
        self.assertNotIn("_vref_wrapper_codegen_", production_source)

    def test_compiler_gates_scan_public_implementation_fragments(self) -> None:
        """验证 gate 命中新职责实现，并排除 contracts、host 与 stub。"""

        source = read_gate_source(_ROOT, "cyc/codegen/vref_wrappers.py")
        readers = (_ROOT / "tools" / "_compiler_gate_sources.py").read_text(
            encoding="utf-8"
        )
        runtime_gate = (
            _ROOT / "tools" / "compiler_runtime_optimization_gate.py"
        ).read_text(encoding="utf-8")
        self.assertIn("def _vref_wrapper_for_abi(", source)
        self.assertIn("def _vref_interface_slot_key(", source)
        self.assertNotIn("class VrefIRValueLike", source)
        self.assertNotIn("class VrefWrapperCodegenHost", source)
        self.assertNotIn("vref_wrapper_codegen_host.pyi", source)
        self.assertIn(
            '"cyc/codegen/vref_wrappers.py": "vref_wrapper_codegen_*.py"',
            readers,
        )
        self.assertIn('glob("vref_wrapper_codegen_*.py")', runtime_gate)
        self.assertNotIn("_vref_wrapper_codegen_*.py", readers + runtime_gate)

    def test_family_has_no_python_standard_findings(self) -> None:
        """验证 vref wrapper family 满足项目 Python 编码规范扫描。"""

        result = audit_python_coding_standard(_ROOT)
        findings = {
            finding: count
            for finding, count in result.findings.items()
            if finding.module in _FAMILY_MODULES
        }
        self.assertEqual({}, findings)


if __name__ == "__main__":
    _ = unittest.main()
