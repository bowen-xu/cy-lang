"""Structural gate for HIR core node, identity, and overload modules."""

from __future__ import annotations

import ast
import unittest
from pathlib import Path
from typing import Final, cast

from cyc.hir.nodes import HirCall, HirFunction, HirModule, HirNameRef, HirScope
from tools.compiler_dependency_audit import audit_compiler_dependencies
from tools.python_coding_standard_audit import audit_python_coding_standard

_ROOT: Final[Path] = Path(__file__).resolve().parents[2]
_CORE_MODULES: Final[frozenset[str]] = frozenset(
    {
        "cyc.hir.declaration_nodes",
        "cyc.hir.expression_nodes",
        "cyc.hir.metadata",
        "cyc.hir.module_nodes",
        "cyc.hir.nodes",
        "cyc.hir.overload_resolution",
        "cyc.hir.overloader",
        "cyc.hir.statement_nodes",
        "cyc.hir.symbol_identity",
        "cyc.hir.type_identity",
        "cyc.hir.type_nodes",
    }
)
_DATA_MODULES: Final[frozenset[str]] = frozenset(
    {"cyc.hir.decorators", "cyc.hir.provenance"}
)
_LEGACY_MODULES: Final[tuple[str, ...]] = (
    "_nodes_declarations",
    "_nodes_expressions",
    "_nodes_module",
    "_nodes_statements",
    "_nodes_types",
    "_overload_resolution",
)


def _module_path(module: str) -> Path:
    """Convert a module name into a repository Python file path."""

    return _ROOT.joinpath(*module.split(".")).with_suffix(".py")


def _tree(module: str) -> ast.Module:
    """Parse the abstract syntax tree of the target module."""

    path = _module_path(module)
    return ast.parse(path.read_text(encoding="utf-8"), filename=str(path))


def _exported_names(module: str) -> frozenset[str]:
    """Read the module literal ``__all__``."""

    for statement in _tree(module).body:
        if not isinstance(statement, ast.AnnAssign):
            continue
        if not isinstance(statement.target, ast.Name):
            continue
        if statement.target.id != "__all__":
            continue
        value = cast(ast.List, statement.value)
        return frozenset(
            cast(str, cast(ast.Constant, item).value) for item in value.elts
        )
    return frozenset()


class HirCoreModuleStructureTests(unittest.TestCase):
    """Verify node hierarchy, public facade, and neutral metadata boundaries."""

    def test_core_modules_have_no_import_scc(self) -> None:
        """Original core node families must not belong to any nontrivial import SCC."""

        result = audit_compiler_dependencies(_ROOT)
        offenders = [
            scc.members
            for scc in result.sccs
            if _CORE_MODULES.intersection(scc.members)
        ]
        self.assertEqual([], offenders)

    def test_nodes_is_only_a_public_compatibility_facade(self) -> None:
        """The nodes facade should unidirectionally aggregate public responsibility modules."""

        imports = {
            node.module
            for node in ast.walk(_tree("cyc.hir.nodes"))
            if isinstance(node, ast.ImportFrom)
            and node.module is not None
            and node.module.startswith("cyc.hir.")
        }
        self.assertEqual(
            {
                "cyc.hir.declaration_nodes",
                "cyc.hir.expression_nodes",
                "cyc.hir.module_nodes",
                "cyc.hir.statement_nodes",
                "cyc.hir.type_nodes",
            },
            imports,
        )
        self.assertTrue(
            {"HirCall", "HirFunction", "HirModule", "HirScope"}.issubset(
                _exported_names("cyc.hir.nodes")
            )
        )

    def test_core_imports_use_public_module_and_symbol_names(self) -> None:
        """Core modules must not import underscore-prefixed modules or private symbols across modules."""

        for module in _CORE_MODULES | _DATA_MODULES:
            with self.subTest(module=module):
                imports = [
                    node
                    for node in ast.walk(_tree(module))
                    if isinstance(node, ast.ImportFrom)
                ]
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

    def test_legacy_private_core_paths_are_removed(self) -> None:
        """Legacy private node and overload module paths must no longer exist."""

        directory = _ROOT / "cyc" / "hir"
        self.assertFalse(
            any((directory / f"{name}.py").exists() for name in _LEGACY_MODULES)
        )
        old_imports: list[Path] = []
        for package in ("cyc", "typeflow", "tests"):
            for path in (_ROOT / package).rglob("*.py"):
                source = path.read_text(encoding="utf-8")
                if any(f"cyc.hir.{name}" in source for name in _LEGACY_MODULES):
                    old_imports.append(path.relative_to(_ROOT))
        self.assertEqual([], old_imports)

    def test_core_has_no_dynamic_probes_or_suppressions(self) -> None:
        """Core modules must not rely on dynamic field probing or type-check suppressions."""

        forbidden_calls = {"getattr", "hasattr", "setattr"}
        for module in _CORE_MODULES | _DATA_MODULES:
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

    def test_public_construction_and_metadata_defaults_remain_compatible(self) -> None:
        """Public facade constructors and explicit metadata defaults remain unchanged."""

        function = HirFunction("run")
        call = HirCall(HirNameRef("run"), [])
        module = HirModule("main")
        scope = HirScope(parent=None)

        self.assertEqual("run", function.source_name)
        self.assertIsNone(call.call_metadata.fallback)
        self.assertEqual((), call.runtime_dispatch.variant_method_cases)
        self.assertEqual((), module.module_metadata.resolved_import_modules)
        self.assertEqual({}, scope.symbols)

    def test_updated_core_has_no_python_standard_findings(self) -> None:
        """Updated core and neutral data modules must comply with the project Python standard."""

        result = audit_python_coding_standard(_ROOT)
        target_modules = _CORE_MODULES | _DATA_MODULES
        findings = {
            finding: count
            for finding, count in result.findings.items()
            if finding.module in target_modules
        }
        self.assertEqual({}, findings)


if __name__ == "__main__":
    _ = unittest.main()
