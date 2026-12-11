"""Structural gate for statement name-resolution module boundaries."""

from __future__ import annotations

import ast
import unittest
from pathlib import Path
from typing import Final, cast

from cyc.hir.nodes import HirFor, HirFunction, HirLiteral, HirTry, HirVarDecl
from cyc.hir.semantic_analysis.name_resolution_statement_host import (
    StatementNameResolutionMixinBase,
)
from cyc.hir.semantic_analysis.name_resolution_statements import (
    StatementNameResolutionMixin,
)
from tools.compiler_dependency_audit import audit_compiler_dependencies
from tools.python_coding_standard_audit import audit_python_coding_standard

__all__: list[str] = ["NameResolutionStatementsModuleStructureTests"]


_PACKAGE: Final[str] = "cyc.hir.semantic_analysis"
_ROOT: Final[Path] = Path(__file__).resolve().parents[2]
_FACADE: Final[str] = f"{_PACKAGE}.name_resolution_statements"
_HOST: Final[str] = f"{_PACKAGE}.name_resolution_statement_host"
_FRAGMENTS: Final[tuple[str, ...]] = (
    f"{_PACKAGE}.name_resolution_statement_dispatch",
    f"{_PACKAGE}.name_resolution_variant_joins",
    f"{_PACKAGE}.name_resolution_variant_types",
    f"{_PACKAGE}.name_resolution_type_aliases",
    f"{_PACKAGE}.name_resolution_match_bindings",
    f"{_PACKAGE}.name_resolution_statement_scopes",
)
_PUBLIC_CLASSES: Final[tuple[str, ...]] = (
    "StatementDispatchNameResolutionMixin",
    "VariantJoinNameResolutionMixin",
    "VariantTypeNameResolutionMixin",
    "TypeAliasNameResolutionMixin",
    "MatchBindingNameResolutionMixin",
    "StatementScopeNameResolutionMixin",
)
_LEGACY_FRAGMENTS: Final[tuple[str, ...]] = (
    "_statement_name_resolution_dispatch_and_flow_01",
    "_statement_name_resolution_variant_union_01",
    "_statement_name_resolution_variant_union_02",
    "_statement_name_resolution_type_object_and_alias_01",
    "_statement_name_resolution_match_and_join_01",
    "_statement_name_resolution_loop_try_and_scope_01",
)
_LEGACY_METADATA: Final[frozenset[str]] = frozenset(
    {
        "_except_decls",
        "_except_caught_name",
        "_except_exception_type_name",
        "_explicit_variant_union_decl",
        "_local_function",
        "_match_case",
        "_match_subject_decl",
        "_predeclare_explicit_variant_union_decls",
        "_target_decl",
        "_target_decls",
        "_type_alias",
        "_typeflow_joined_local_decl",
        "_variant_union_initial_write",
    }
)
_FAMILY: Final[frozenset[str]] = frozenset({_FACADE, _HOST, *_FRAGMENTS})


def _module_path(module: str, *, suffix: str = ".py") -> Path:
    """Convert a module name to its source file path within the repository."""
    return _ROOT.joinpath(*module.split(".")).with_suffix(suffix)


def _tree(module: str, *, suffix: str = ".py") -> ast.Module:
    """Parse the abstract syntax tree of the target module."""
    path = _module_path(module, suffix=suffix)
    return ast.parse(path.read_text(encoding="utf-8"), filename=str(path))


def _exported_names(tree: ast.Module) -> tuple[str, ...]:
    """Read the module's literal ``__all__`` declaration."""
    for statement in tree.body:
        if not isinstance(statement, ast.AnnAssign):
            continue
        if not isinstance(statement.target, ast.Name):
            continue
        if statement.target.id != "__all__":
            continue
        value = cast(ast.List, statement.value)
        return tuple(cast(str, cast(ast.Constant, item).value) for item in value.elts)
    return ()


class NameResolutionStatementsModuleStructureTests(unittest.TestCase):
    """Verify the facade, public responsibility modules, static host, and explicit metadata."""

    def test_family_has_no_import_scc(self) -> None:
        """Target modules must not belong to a non-trivial import strongly connected component."""
        result = audit_compiler_dependencies(_ROOT)
        offenders = [
            scc.members for scc in result.sccs if _FAMILY.intersection(scc.members)
        ]
        self.assertEqual([], offenders)

    def test_facade_composes_exactly_six_public_responsibilities(self) -> None:
        """Facade only composes the six public responsibilities in the established order."""
        tree = _tree(_FACADE)
        imports = {
            node.module
            for node in ast.walk(tree)
            if isinstance(node, ast.ImportFrom)
            and node.module is not None
            and node.module.startswith(f"{_PACKAGE}.name_resolution_")
        }
        self.assertEqual(set(_FRAGMENTS), imports)
        facade_class = cast(ast.ClassDef, tree.body[-1])
        base_names = tuple(
            base.id for base in facade_class.bases if isinstance(base, ast.Name)
        )
        self.assertEqual(_PUBLIC_CLASSES, base_names)

    def test_fragments_use_only_public_import_boundaries(self) -> None:
        """Responsibility modules must not depend back on the facade or cross-module private names."""
        for module in _FRAGMENTS:
            with self.subTest(module=module):
                imports = [
                    node
                    for node in ast.walk(_tree(module))
                    if isinstance(node, ast.ImportFrom)
                ]
                self.assertNotIn(_FACADE, {node.module for node in imports})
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

    def test_fragment_classes_are_public_and_exported(self) -> None:
        """Responsibility classes composed across modules must be explicitly exported via ``__all__``."""
        for module, class_name in zip(_FRAGMENTS, _PUBLIC_CLASSES, strict=True):
            with self.subTest(module=module):
                tree = _tree(module)
                class_names = {
                    statement.name
                    for statement in tree.body
                    if isinstance(statement, ast.ClassDef)
                }
                self.assertIn(class_name, class_names)
                self.assertEqual((class_name,), _exported_names(tree))

    def test_runtime_host_does_not_shadow_composite_methods(self) -> None:
        """Static hosts declare capabilities only in ``.pyi`` stubs without runtime stubs."""
        shadowing_names = {
            name
            for name in StatementNameResolutionMixinBase.__dict__
            if name.startswith(("_resolve", "_prepare", "_static", "_name"))
        }
        self.assertEqual(set(), shadowing_names)
        self.assertEqual(
            _PUBLIC_CLASSES,
            tuple(base.__name__ for base in StatementNameResolutionMixin.__mro__[1:7]),
        )
        self.assertEqual(
            ("StatementNameResolutionMixinBase",),
            _exported_names(_tree(_HOST, suffix=".pyi")),
        )

    def test_fragments_have_no_dynamic_probes_or_any(self) -> None:
        """Responsibility modules must not reintroduce dynamic field probing or ``Any``."""
        forbidden_calls = {"getattr", "hasattr", "setattr"}
        for module in _FRAGMENTS:
            with self.subTest(module=module):
                names = {
                    node.id
                    for node in ast.walk(_tree(module))
                    if isinstance(node, ast.Name)
                }
                self.assertTrue(forbidden_calls.isdisjoint(names))
                self.assertNotIn("Any", names)

    def test_legacy_private_fragment_paths_are_removed(self) -> None:
        """Legacy private responsibility module files must be removed."""
        directory = _ROOT / "cyc" / "hir" / "semantic_analysis"
        self.assertFalse(
            any((directory / f"{name}.py").exists() for name in _LEGACY_FRAGMENTS)
        )

    def test_statement_metadata_has_declared_defaults(self) -> None:
        """Statement name resolution results must be explicitly declared on nodes."""
        loop = HirFor(target="item", iterable=HirLiteral(), body=[])
        function = HirFunction(name="local")
        declaration = HirVarDecl(name="value")
        try_statement = HirTry(body=[], except_clauses=[])

        self.assertEqual([], loop.target_declarations)
        self.assertIsNone(loop.primary_target_declaration)
        self.assertFalse(function.is_local_function)
        self.assertIsNone(declaration.exception_type_name)
        self.assertIsNone(declaration.type_alias_target)
        self.assertFalse(declaration.is_variant_union_initial_write)
        self.assertEqual([], try_statement.except_decls)

    def test_legacy_statement_metadata_markers_are_removed(self) -> None:
        """Production code, typeflow, and tests must no longer depend on legacy private metadata."""
        offenders: list[tuple[Path, str]] = []
        this_file = Path(__file__).resolve()
        for package in ("cyc", "typeflow", "tests"):
            for path in (_ROOT / package).rglob("*.py"):
                if path == this_file:
                    continue
                tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
                for node in ast.walk(tree):
                    if (
                        isinstance(node, ast.Attribute)
                        and node.attr in _LEGACY_METADATA
                    ):
                        offenders.append((path.relative_to(_ROOT), node.attr))
                    if not isinstance(node, ast.Call):
                        continue
                    if not isinstance(node.func, ast.Name):
                        continue
                    if node.func.id not in {"getattr", "hasattr", "setattr"}:
                        continue
                    if len(node.args) < 2 or not isinstance(node.args[1], ast.Constant):
                        continue
                    if node.args[1].value in _LEGACY_METADATA:
                        offenders.append(
                            (path.relative_to(_ROOT), node.args[1].value)
                        )
        self.assertEqual([], offenders)

    def test_family_has_no_python_standard_findings(self) -> None:
        """The updated target module family must pass the project Python standard scan."""
        result = audit_python_coding_standard(_ROOT)
        findings = {
            finding: count
            for finding, count in result.findings.items()
            if finding.module in _FAMILY
        }
        self.assertEqual({}, findings)


if __name__ == "__main__":
    _ = unittest.main()
