"""List container family 的依赖、MRO 与 source-reader 回归测试。"""

from __future__ import annotations

import ast
import unittest
from pathlib import Path
from typing import Final

from cyc.codegen.container_list import ListContainerCodegenMixin
from cyc.codegen.list_container_host import ListContainerHost
from tools._compiler_gate_sources import read_gate_source
from tools.compiler_dependency_audit import audit_compiler_dependencies
from tools.python_coding_standard_audit import audit_python_coding_standard

_ROOT: Final[Path] = Path(__file__).resolve().parents[2]
_CODEGEN_ROOT: Final[Path] = _ROOT / "cyc" / "codegen"
_FACADE_MODULE: Final[str] = "cyc.codegen.container_list"
_HOST_MODULE: Final[str] = "cyc.codegen.list_container_host"
_FRAGMENT_EXPORTS: Final[dict[str, str]] = {
    "list_container_clone_loop.py": "ListContainerCloneLoopMixin",
    "list_container_copy_loops.py": "ListContainerCopyLoopsMixin",
    "list_container_instruction_dispatch.py": ("ListContainerInstructionDispatchMixin"),
    "list_container_list_retain.py": "ListContainerListRetainMixin",
    "list_container_metadata_and_types.py": "ListContainerMetadataAndTypesMixin",
    "list_container_value_retain.py": "ListContainerValueRetainMixin",
}
_FAMILY_MODULES: Final[frozenset[str]] = frozenset(
    {
        _FACADE_MODULE,
        "cyc.codegen.list_container_clone_loop",
        "cyc.codegen.list_container_contracts",
        "cyc.codegen.list_container_copy_loops",
        "cyc.codegen.list_container_instruction_dispatch",
        _HOST_MODULE,
        "cyc.codegen.list_container_list_retain",
        "cyc.codegen.list_container_metadata_and_types",
        "cyc.codegen.list_container_value_retain",
    }
)
_EXPECTED_FRAGMENT_ORDER: Final[tuple[str, ...]] = (
    "ListContainerInstructionDispatchMixin",
    "ListContainerMetadataAndTypesMixin",
    "ListContainerValueRetainMixin",
    "ListContainerListRetainMixin",
    "ListContainerCopyLoopsMixin",
    "ListContainerCloneLoopMixin",
)
_OLD_FRAGMENT_FILES: Final[tuple[str, ...]] = (
    "_list_container_codegen_copy_and_loops_01.py",
    "_list_container_codegen_copy_and_loops_02.py",
    "_list_container_codegen_instruction_dispatch_01.py",
    "_list_container_codegen_metadata_and_types_01.py",
    "_list_container_codegen_value_boundary_retain_01.py",
    "_list_container_codegen_value_boundary_retain_02.py",
)
_FORBIDDEN_DYNAMIC_CALLS: Final[frozenset[str]] = frozenset({"getattr", "setattr", "hasattr"})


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


class ListContainerStructureTests(unittest.TestCase):
    """验证 list container facade 与职责模块保持单向、显式组合。"""

    def test_family_is_absent_from_import_sccs(self) -> None:
        """验证 list container family 不再属于 import SCC。"""

        result = audit_compiler_dependencies(_ROOT)
        family_sccs = tuple(scc for scc in result.sccs if _FAMILY_MODULES.intersection(scc.members))
        self.assertEqual((), family_sccs)

    def test_fragments_import_public_host_but_not_facade(self) -> None:
        """验证职责模块仅依赖公开 host，不反向导入 facade。"""

        for filename, export_name in _FRAGMENT_EXPORTS.items():
            imported_modules = _imported_modules(_syntax_tree(_CODEGEN_ROOT / filename))
            with self.subTest(filename=filename):
                self.assertNotIn(_FACADE_MODULE, imported_modules)
                self.assertIn(_HOST_MODULE, imported_modules)
                self.assertEqual(
                    (export_name,),
                    _literal_all(_syntax_tree(_CODEGEN_ROOT / filename)),
                )

    def test_fragments_use_no_dynamic_field_helpers(self) -> None:
        """验证职责模块不依赖动态 capability 或字段探测。"""

        for filename in _FRAGMENT_EXPORTS:
            calls = {
                node.func.id
                for node in ast.walk(_syntax_tree(_CODEGEN_ROOT / filename))
                if isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
            }
            with self.subTest(filename=filename):
                self.assertTrue(_FORBIDDEN_DYNAMIC_CALLS.isdisjoint(calls))

    def test_runtime_host_does_not_shadow_composite_methods(self) -> None:
        """验证 runtime-empty host 不遮蔽 composite list 方法。"""

        runtime_capabilities = {
            name
            for name in ListContainerHost.__dict__
            if not (name.startswith("__") and name.endswith("__"))
        }
        self.assertEqual(set(), runtime_capabilities)
        self.assertEqual(
            _EXPECTED_FRAGMENT_ORDER,
            tuple(base.__name__ for base in ListContainerCodegenMixin.__mro__[1:7]),
        )
        self.assertIs(ListContainerHost, ListContainerCodegenMixin.__mro__[7])

    def test_host_stub_declares_static_capabilities_only(self) -> None:
        """验证静态 capability 只存在于公开 host stub。"""

        runtime_source = (_CODEGEN_ROOT / "list_container_host.py").read_text(encoding="utf-8")
        stub_source = (_CODEGEN_ROOT / "list_container_host.pyi").read_text(encoding="utf-8")
        self.assertNotIn("def _emit_list_copy_value(", runtime_source)
        self.assertIn("def _emit_list_copy_value(", stub_source)
        self.assertNotIn("TYPE_CHECKING", runtime_source + stub_source)
        self.assertNotIn("# pyright:", runtime_source + stub_source)

    def test_old_private_fragment_paths_are_absent(self) -> None:
        """验证旧私有模块路径与 import 已完全退出生产代码。"""

        for filename in _OLD_FRAGMENT_FILES:
            with self.subTest(filename=filename):
                self.assertFalse((_CODEGEN_ROOT / filename).exists())
        production_source = "\n".join(
            path.read_text(encoding="utf-8") for path in sorted(_CODEGEN_ROOT.glob("*.py"))
        )
        self.assertNotIn("_list_container_codegen_", production_source)

    def test_compiler_gates_scan_public_implementation_fragments(self) -> None:
        """验证 gate 命中新职责实现，并排除 contracts、host 与 stub。"""

        source = read_gate_source(_ROOT, "cyc/codegen/container_list.py")
        gate_sources = (_ROOT / "tools" / "_compiler_gate_sources.py").read_text(encoding="utf-8")
        runtime_gate = (_ROOT / "tools" / "compiler_runtime_optimization_gate.py").read_text(
            encoding="utf-8"
        )
        self.assertIn("def _emit_list_copy_value(", source)
        self.assertIn("def _emit_list_clone_loop(", source)
        self.assertNotIn("class ListElementCallableProjection", source)
        self.assertNotIn("class ListContainerHost", source)
        self.assertNotIn("list_container_host.pyi", source)
        self.assertIn(
            '"cyc/codegen/container_list.py": "list_container_*.py"',
            gate_sources,
        )
        self.assertIn('glob("list_container_*.py")', runtime_gate)
        self.assertNotIn("_list_container_codegen_*.py", gate_sources + runtime_gate)

    def test_family_has_no_python_standard_findings(self) -> None:
        """验证 list container family 满足项目 Python 编码规范扫描。"""

        result = audit_python_coding_standard(_ROOT)
        findings = {
            finding: count
            for finding, count in result.findings.items()
            if finding.module in _FAMILY_MODULES
        }
        self.assertEqual({}, findings)


if __name__ == "__main__":
    _ = unittest.main()
