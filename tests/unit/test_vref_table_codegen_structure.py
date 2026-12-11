"""Dependency, MRO, and source-reader regression tests for the vref table codegen family."""

from __future__ import annotations

import ast
import unittest
from pathlib import Path
from typing import Final

from cyc.codegen.vref_table_codegen_host import VrefTableCodegenHost
from cyc.codegen.vref_tables import VrefTableCodegenMixin
from tools.compiler_dependency_audit import audit_compiler_dependencies
from tools.compiler_gate_sources import read_gate_source
from tools.python_coding_standard_audit import audit_python_coding_standard

_ROOT: Final[Path] = Path(__file__).resolve().parents[2]
_CODEGEN_ROOT: Final[Path] = _ROOT / "cyc" / "codegen"
_FACADE_MODULE: Final[str] = "cyc.codegen.vref_tables"
_HOST_MODULE: Final[str] = "cyc.codegen.vref_table_codegen_host"
_FRAGMENT_EXPORTS: Final[dict[str, str]] = {
    "vref_table_codegen_constructor_dispatch.py": (
        "VrefTableCodegenConstructorDispatchMixin"
    ),
    "vref_table_codegen_indexes_and_manifest.py": (
        "VrefTableCodegenIndexesAndManifestMixin"
    ),
    "vref_table_codegen_result_layout.py": "VrefTableCodegenResultLayoutMixin",
    "vref_table_codegen_static_dispatch.py": "VrefTableCodegenStaticDispatchMixin",
    "vref_table_codegen_target_lookup.py": "VrefTableCodegenTargetLookupMixin",
    "vref_table_codegen_type_object_tables.py": (
        "VrefTableCodegenTypeObjectTablesMixin"
    ),
    "vref_table_codegen_vref_witness.py": "VrefTableCodegenVrefWitnessMixin",
}
_FAMILY_MODULES: Final[frozenset[str]] = frozenset(
    {
        _FACADE_MODULE,
        _HOST_MODULE,
        "cyc.codegen.vref_table_codegen_contracts",
        *(f"cyc.codegen.{Path(filename).stem}" for filename in _FRAGMENT_EXPORTS),
    }
)
_EXPECTED_FRAGMENT_ORDER: Final[tuple[str, ...]] = (
    "VrefTableCodegenVrefWitnessMixin",
    "VrefTableCodegenTypeObjectTablesMixin",
    "VrefTableCodegenIndexesAndManifestMixin",
    "VrefTableCodegenStaticDispatchMixin",
    "VrefTableCodegenConstructorDispatchMixin",
    "VrefTableCodegenResultLayoutMixin",
    "VrefTableCodegenTargetLookupMixin",
)
_OLD_FRAGMENT_FILES: Final[tuple[str, ...]] = (
    "_vref_table_codegen_constructor_dispatch_01.py",
    "_vref_table_codegen_result_layout_01.py",
    "_vref_table_codegen_static_dispatch_01.py",
    "_vref_table_codegen_target_lookup_01.py",
    "_vref_table_codegen_type_object_tables_01.py",
    "_vref_table_codegen_type_object_tables_02.py",
    "_vref_table_codegen_vref_witness_01.py",
)
_FORBIDDEN_DYNAMIC_CALLS: Final[frozenset[str]] = frozenset(
    {"getattr", "setattr", "hasattr"}
)


def _syntax_tree(path: Path) -> ast.Module:
    """Parse the specified Python module."""

    return ast.parse(path.read_text(encoding="utf-8"), filename=str(path))


def _imported_modules(tree: ast.Module) -> frozenset[str]:
    """Return the set of absolute imports in the module."""

    modules: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            modules.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module is not None:
            modules.add(node.module)
    return frozenset(modules)


def _literal_all(tree: ast.Module) -> tuple[str, ...]:
    """Return the module's literal ``__all__`` declaration."""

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


class VrefTableCodegenStructureTests(unittest.TestCase):
    """Verify that the vref table facade maintains unidirectional, explicit composition with responsibility modules."""

    def test_family_is_absent_from_import_sccs(self) -> None:
        """Verify that the vref table family no longer belongs to an import SCC."""

        result = audit_compiler_dependencies(_ROOT)
        family_sccs = tuple(
            scc for scc in result.sccs if _FAMILY_MODULES.intersection(scc.members)
        )
        self.assertEqual((), family_sccs)

    def test_fragments_import_public_host_but_not_facade(self) -> None:
        """Verify that responsibility modules depend only on the public host and do not reverse-import the facade."""

        for filename, export_name in _FRAGMENT_EXPORTS.items():
            tree = _syntax_tree(_CODEGEN_ROOT / filename)
            imported_modules = _imported_modules(tree)
            with self.subTest(filename=filename):
                self.assertNotIn(_FACADE_MODULE, imported_modules)
                self.assertIn(_HOST_MODULE, imported_modules)
                self.assertEqual((export_name,), _literal_all(tree))

    def test_family_uses_no_dynamic_field_helpers(self) -> None:
        """Verify that responsibility modules do not depend on dynamic capability or semantic field probing."""

        family_files = (*_FRAGMENT_EXPORTS, "vref_table_codegen_contracts.py")
        for filename in family_files:
            calls = {
                node.func.id
                for node in ast.walk(_syntax_tree(_CODEGEN_ROOT / filename))
                if isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
            }
            with self.subTest(filename=filename):
                self.assertTrue(_FORBIDDEN_DYNAMIC_CALLS.isdisjoint(calls))

    def test_runtime_host_does_not_shadow_composite_methods(self) -> None:
        """Verify that the runtime-empty host does not shadow composite table methods."""

        runtime_capabilities = {
            name
            for name in VrefTableCodegenHost.__dict__
            if not (name.startswith("__") and name.endswith("__"))
        }
        self.assertEqual(set(), runtime_capabilities)
        self.assertEqual(
            _EXPECTED_FRAGMENT_ORDER,
            tuple(base.__name__ for base in VrefTableCodegenMixin.__mro__[1:8]),
        )
        self.assertIs(VrefTableCodegenHost, VrefTableCodegenMixin.__mro__[8])

    def test_host_stub_declares_static_capabilities_only(self) -> None:
        """Verify that static capabilities exist only in public host stubs."""

        runtime_source = (_CODEGEN_ROOT / "vref_table_codegen_host.py").read_text(
            encoding="utf-8"
        )
        stub_source = (_CODEGEN_ROOT / "vref_table_codegen_host.pyi").read_text(
            encoding="utf-8"
        )
        self.assertNotIn("def _emit_descriptor_index_globals(", runtime_source)
        self.assertIn("def _emit_descriptor_index_globals(", stub_source)
        self.assertNotIn("TYPE_CHECKING", runtime_source + stub_source)
        self.assertNotIn("# pyright:", runtime_source + stub_source)

    def test_old_private_fragment_paths_are_absent(self) -> None:
        """Verify that legacy private module paths and imports are completely removed from production code."""

        for filename in _OLD_FRAGMENT_FILES:
            with self.subTest(filename=filename):
                self.assertFalse((_CODEGEN_ROOT / filename).exists())
        production_source = "\n".join(
            path.read_text(encoding="utf-8")
            for path in sorted(_CODEGEN_ROOT.glob("*.py"))
        )
        self.assertNotIn("_vref_table_codegen_", production_source)

    def test_compiler_gates_scan_public_implementation_fragments(self) -> None:
        """Verify that the gate hits the new responsibility implementations and excludes contracts, host, and stubs."""

        source = read_gate_source(_ROOT, "cyc/codegen/vref_tables.py")
        readers = (_ROOT / "tools" / "compiler_gate_sources.py").read_text(
            encoding="utf-8"
        )
        self.assertIn("def _emit_type_object_static_call(", source)
        self.assertIn("def _emit_vref_witness_lookup_index(", source)
        self.assertNotIn("class VrefTableIRValueLike", source)
        self.assertNotIn("class VrefTableCodegenHost", source)
        self.assertNotIn("vref_table_codegen_host.pyi", source)
        self.assertIn(
            '"cyc/codegen/vref_tables.py": "vref_table_codegen_*.py"',
            readers,
        )
        self.assertNotIn("_vref_table_codegen_*.py", readers)

    def test_family_has_no_python_standard_findings(self) -> None:
        """Verify that the vref table family passes the project Python coding standard scan."""

        result = audit_python_coding_standard(_ROOT)
        findings = {
            finding: count
            for finding, count in result.findings.items()
            if finding.module in _FAMILY_MODULES
        }
        self.assertEqual({}, findings)


if __name__ == "__main__":
    _ = unittest.main()
