"""Dependency, MRO, and coding standard regression tests for the set container family."""

from __future__ import annotations

import ast
import unittest
from pathlib import Path
from typing import Final

from cyc.codegen.container_set import SetContainerCodegenMixin
from cyc.codegen.set_container_host import SetContainerHost
from tools.compiler_dependency_audit import audit_compiler_dependencies
from tools.python_coding_standard_audit import audit_python_coding_standard

_ROOT: Final[Path] = Path(__file__).resolve().parents[2]
_CODEGEN_ROOT: Final[Path] = _ROOT / "cyc" / "codegen"
_FACADE_MODULE: Final[str] = "cyc.codegen.container_set"
_HOST_MODULE: Final[str] = "cyc.codegen.set_container_host"
_FRAGMENT_EXPORTS: Final[dict[str, str]] = {
    "set_container_instruction_dispatch.py": "SetContainerInstructionDispatchMixin",
    "set_container_metadata_and_types.py": "SetContainerMetadataAndTypesMixin",
    "set_container_retain_and_copy.py": "SetContainerRetainAndCopyMixin",
}
_FAMILY_MODULES: Final[frozenset[str]] = frozenset(
    {
        _FACADE_MODULE,
        "cyc.codegen.set_container_contracts",
        _HOST_MODULE,
        "cyc.codegen.set_container_instruction_dispatch",
        "cyc.codegen.set_container_metadata_and_types",
        "cyc.codegen.set_container_retain_and_copy",
    }
)
_EXPECTED_FRAGMENT_ORDER: Final[tuple[str, ...]] = (
    "SetContainerInstructionDispatchMixin",
    "SetContainerMetadataAndTypesMixin",
    "SetContainerRetainAndCopyMixin",
)
_FORBIDDEN_DYNAMIC_CALLS: Final[frozenset[str]] = frozenset(
    {"getattr", "setattr", "hasattr"}
)


def _syntax_tree(path: Path) -> ast.Module:
    """Parse the specified Python module."""

    return ast.parse(path.read_text(encoding="utf-8"), filename=str(path))


def _imported_modules(tree: ast.Module) -> frozenset[str]:
    """Return the set of absolute imports in a module."""

    modules: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            modules.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module is not None:
            modules.add(node.module)
    return frozenset(modules)


def _literal_all(tree: ast.Module) -> tuple[str, ...]:
    """Return the literal ``__all__`` declaration of a module."""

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


class SetContainerStructureTests(unittest.TestCase):
    """Verify that the set container facade maintains unidirectional, explicit composition with responsibility modules."""

    def test_family_is_absent_from_import_sccs(self) -> None:
        """Verify that the set container family is not part of an import SCC."""

        result = audit_compiler_dependencies(_ROOT)
        family_sccs = tuple(
            scc for scc in result.sccs if _FAMILY_MODULES.intersection(scc.members)
        )
        self.assertEqual((), family_sccs)

    def test_fragments_import_public_host_but_not_facade(self) -> None:
        """Verify that responsibility modules depend only on public hosts and never back-import the facade."""

        for filename, export_name in _FRAGMENT_EXPORTS.items():
            tree = _syntax_tree(_CODEGEN_ROOT / filename)
            imported_modules = _imported_modules(tree)
            with self.subTest(filename=filename):
                self.assertNotIn(_FACADE_MODULE, imported_modules)
                self.assertIn(_HOST_MODULE, imported_modules)
                self.assertEqual((export_name,), _literal_all(tree))

    def test_fragments_use_no_dynamic_field_helpers(self) -> None:
        """Verify that responsibility modules do not rely on dynamic capabilities or field probing."""

        for filename in _FRAGMENT_EXPORTS:
            calls = {
                node.func.id
                for node in ast.walk(_syntax_tree(_CODEGEN_ROOT / filename))
                if isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
            }
            with self.subTest(filename=filename):
                self.assertTrue(_FORBIDDEN_DYNAMIC_CALLS.isdisjoint(calls))

    def test_runtime_host_does_not_shadow_composite_methods(self) -> None:
        """Verify that runtime-empty hosts do not shadow composite set methods."""

        runtime_capabilities = {
            name
            for name in SetContainerHost.__dict__
            if not (name.startswith("__") and name.endswith("__"))
        }
        self.assertEqual(set(), runtime_capabilities)
        self.assertEqual(
            _EXPECTED_FRAGMENT_ORDER,
            tuple(base.__name__ for base in SetContainerCodegenMixin.__mro__[1:4]),
        )
        self.assertIs(SetContainerHost, SetContainerCodegenMixin.__mro__[4])

    def test_host_stub_declares_static_capabilities_only(self) -> None:
        """Verify that static capabilities exist only in public host stubs."""

        runtime_source = (_CODEGEN_ROOT / "set_container_host.py").read_text(
            encoding="utf-8"
        )
        stub_source = (_CODEGEN_ROOT / "set_container_host.pyi").read_text(
            encoding="utf-8"
        )
        self.assertNotIn("def _emit_set_copy_value(", runtime_source)
        self.assertIn("def _emit_set_copy_value(", stub_source)
        self.assertNotIn("TYPE_CHECKING", runtime_source + stub_source)
        self.assertNotIn("# pyright:", runtime_source + stub_source)

    def test_family_has_no_python_standard_findings(self) -> None:
        """Verify that the set container family passes the project Python coding standard scan."""

        result = audit_python_coding_standard(_ROOT)
        findings = {
            finding: count
            for finding, count in result.findings.items()
            if finding.module in _FAMILY_MODULES
        }
        self.assertEqual({}, findings)


if __name__ == "__main__":
    _ = unittest.main()
