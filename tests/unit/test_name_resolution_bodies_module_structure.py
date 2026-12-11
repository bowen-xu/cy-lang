"""Structural gate for declaration-body name resolution module boundaries."""

from __future__ import annotations

import ast
import unittest
from pathlib import Path
from typing import Final, cast

from cyc.hir.semantic_analysis.name_resolution_bodies import (
    BodyNameResolutionMixin,
)
from cyc.hir.semantic_analysis.name_resolution_body_host import (
    BodyNameResolutionMixinBase,
)
from tools.compiler_dependency_audit import audit_compiler_dependencies
from tools.python_coding_standard_audit import audit_python_coding_standard

__all__: list[str] = ["NameResolutionBodiesModuleStructureTests"]


_PACKAGE: Final[str] = "cyc.hir.semantic_analysis"
_ROOT: Final[Path] = Path(__file__).resolve().parents[2]
_FACADE: Final[str] = f"{_PACKAGE}.name_resolution_bodies"
_HOST: Final[str] = f"{_PACKAGE}.name_resolution_body_host"
_FRAGMENTS: Final[tuple[str, ...]] = (
    f"{_PACKAGE}.name_resolution_declaration_bodies",
    f"{_PACKAGE}.name_resolution_interface_overloads",
    f"{_PACKAGE}.name_resolution_class_initializers",
    f"{_PACKAGE}.name_resolution_interface_signatures",
    f"{_PACKAGE}.name_resolution_variable_aliases",
)
_PUBLIC_CLASSES: Final[tuple[str, ...]] = (
    "DeclarationBodyNameResolutionMixin",
    "InterfaceOverloadNameResolutionMixin",
    "ClassInitializerNameResolutionMixin",
    "InterfaceSignatureNameResolutionMixin",
    "VariableAliasNameResolutionMixin",
)
_LEGACY_FRAGMENTS: Final[tuple[str, ...]] = (
    "_body_name_resolution_declaration_bodies",
    "_body_name_resolution_interface_overloads",
    "_body_name_resolution_class_initializers_and_validation",
    "_body_name_resolution_interface_signatures",
    "_body_name_resolution_variable_aliases",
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


class NameResolutionBodiesModuleStructureTests(unittest.TestCase):
    """Verify that the facade, public responsibility modules, and static host maintain unidirectional dependencies."""

    def test_family_has_no_import_scc(self) -> None:
        """Target modules must not belong to a non-trivial import strongly connected component."""
        result = audit_compiler_dependencies(_ROOT)
        offenders = [
            scc.members for scc in result.sccs if _FAMILY.intersection(scc.members)
        ]
        self.assertEqual([], offenders)

    def test_facade_composes_exactly_five_public_responsibilities(self) -> None:
        """Facade only composes the five public responsibilities in the established order."""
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
        self.assertEqual(
            _PUBLIC_CLASSES,
            base_names,
        )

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
        for module, class_name in zip(
            _FRAGMENTS,
            _PUBLIC_CLASSES,
            strict=True,
        ):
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
        """Static host declares capabilities only in ``.pyi`` without providing runtime stubs."""
        shadowing_names = {
            name
            for name in BodyNameResolutionMixinBase.__dict__
            if name.startswith(("_resolve", "_validate", "_prepare"))
        }
        self.assertEqual(set(), shadowing_names)
        self.assertEqual(
            _PUBLIC_CLASSES,
            tuple(base.__name__ for base in BodyNameResolutionMixin.__mro__[1:6]),
        )
        self.assertEqual(
            ("BodyNameResolutionMixinBase",),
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
        """Legacy private responsibility module files and production-code imports must be eliminated."""
        self.assertFalse(
            any(
                (_ROOT / "cyc" / "hir" / "semantic_analysis" / f"{name}.py").exists()
                for name in _LEGACY_FRAGMENTS
            )
        )

    def test_family_has_no_python_standard_findings(self) -> None:
        """Updated target modules must pass the project Python coding standard check."""
        result = audit_python_coding_standard(_ROOT)
        findings = {
            finding: count
            for finding, count in result.findings.items()
            if finding.module in _FAMILY
        }
        self.assertEqual({}, findings)


if __name__ == "__main__":
    _ = unittest.main()
