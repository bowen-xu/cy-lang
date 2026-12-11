"""Structural gate for name-resolution control-flow module boundaries."""

from __future__ import annotations

import ast
import unittest
from pathlib import Path
from typing import Final, cast

from cyc.hir.nodes import HirScope, HirVarDecl
from cyc.hir.semantic_analysis.name_resolution_flow import FlowNameResolutionMixin
from cyc.hir.semantic_analysis.name_resolution_flow_contract import (
    FlowNameResolutionContext,
)
from tools.compiler_dependency_audit import audit_compiler_dependencies

__all__: list[str] = ["NameResolutionFlowModuleStructureTests"]


_PACKAGE: Final[str] = "cyc.hir.semantic_analysis"
_ROOT: Final[Path] = Path(__file__).resolve().parents[2]
_FACADE: Final[str] = f"{_PACKAGE}.name_resolution_flow"
_CONTRACT: Final[str] = f"{_PACKAGE}.name_resolution_flow_contract"
_FRAGMENTS: Final[tuple[str, ...]] = (
    f"{_PACKAGE}.name_resolution_scope_markers",
    f"{_PACKAGE}.name_resolution_static_conditions",
    f"{_PACKAGE}.name_resolution_static_types",
    f"{_PACKAGE}.name_resolution_branch_ambiguity",
    f"{_PACKAGE}.name_resolution_read_write",
)
_PUBLIC_CLASSES: Final[tuple[str, ...]] = (
    "ScopeMarkerNameResolutionMixin",
    "StaticConditionNameResolutionMixin",
    "StaticTypeNameResolutionMixin",
    "BranchAmbiguityNameResolutionMixin",
    "ReadWriteNameResolutionMixin",
)
_LEGACY_PREFIX: Final[str] = "_" + "flow_name_resolution_"
_LEGACY_FRAGMENTS: Final[tuple[str, ...]] = (
    f"{_PACKAGE}.{_LEGACY_PREFIX}scope_markers",
    f"{_PACKAGE}.{_LEGACY_PREFIX}static_conditions",
    f"{_PACKAGE}.{_LEGACY_PREFIX}static_types",
    f"{_PACKAGE}.{_LEGACY_PREFIX}branch_ambiguity",
    f"{_PACKAGE}.{_LEGACY_PREFIX}read_write_collection",
)


def _module_path(module: str) -> Path:
    """Convert a module name to its Python file path within the repository."""
    return _ROOT.joinpath(*module.split(".")).with_suffix(".py")


def _tree(module: str) -> ast.Module:
    """Parse the abstract syntax tree of the target module."""
    path = _module_path(module)
    return ast.parse(path.read_text(encoding="utf-8"), filename=str(path))


def _exported_names(tree: ast.Module) -> tuple[str, ...]:
    """Read the module's statically declared ``__all__``."""
    for statement in tree.body:
        if not isinstance(statement, ast.AnnAssign):
            continue
        if (
            not isinstance(statement.target, ast.Name)
            or statement.target.id != "__all__"
        ):
            continue
        value = cast(ast.List, statement.value)
        return tuple(cast(str, cast(ast.Constant, item).value) for item in value.elts)
    return ()


class NameResolutionFlowModuleStructureTests(unittest.TestCase):
    """Verify boundaries across the facade, responsibility modules, host contracts, and explicit metadata."""

    def test_family_has_no_import_scc(
        self: NameResolutionFlowModuleStructureTests,
    ) -> None:
        """The facade and five responsibility modules must not belong to an import strongly connected component."""
        result = audit_compiler_dependencies(_ROOT)
        family = {_FACADE, *_FRAGMENTS}
        offenders = [
            scc.members for scc in result.sccs if family.intersection(scc.members)
        ]
        self.assertEqual([], offenders)

    def test_facade_composes_exactly_five_public_responsibilities(
        self: NameResolutionFlowModuleStructureTests,
    ) -> None:
        """Facade only composes the five public name-resolution control-flow responsibilities."""
        imports = {
            node.module
            for node in ast.walk(_tree(_FACADE))
            if isinstance(node, ast.ImportFrom)
            and node.module is not None
            and node.module.startswith(f"{_PACKAGE}.name_resolution_")
        }
        self.assertEqual(set(_FRAGMENTS), imports)
        self.assertFalse(
            any(module.rsplit(".", 1)[-1].startswith("_") for module in imports)
        )

    def test_fragments_depend_only_on_public_modules_and_contract(
        self: NameResolutionFlowModuleStructureTests,
    ) -> None:
        """Responsibility modules must not import back from the facade, private modules, or private symbols."""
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

    def test_fragment_classes_are_public_and_exported(
        self: NameResolutionFlowModuleStructureTests,
    ) -> None:
        """Responsibility classes composed across modules must be public and exported via ``__all__``."""
        for module, class_name in zip(_FRAGMENTS, _PUBLIC_CLASSES, strict=True):
            with self.subTest(module=module):
                tree = _tree(module)
                classes = {
                    statement.name
                    for statement in tree.body
                    if isinstance(statement, ast.ClassDef)
                }
                self.assertIn(class_name, classes)
                self.assertEqual((class_name,), _exported_names(tree))

    def test_fragment_methods_use_typed_host_context(
        self: NameResolutionFlowModuleStructureTests,
    ) -> None:
        """Responsibility methods must explicitly declare strongly typed host capability contracts."""
        for module in _FRAGMENTS:
            with self.subTest(module=module):
                methods = [
                    node
                    for node in ast.walk(_tree(module))
                    if isinstance(node, ast.FunctionDef)
                ]
                for method in methods:
                    self_arg = method.args.args[0]
                    self.assertIsInstance(self_arg.annotation, ast.Name)
                    annotation = cast(ast.Name, self_arg.annotation)
                    self.assertEqual("FlowNameResolutionContext", annotation.id)

    def test_contract_is_public_and_runtime_mro_does_not_include_it(
        self: NameResolutionFlowModuleStructureTests,
    ) -> None:
        """Host contracts must be public and must not enter the runtime MRO to shadow host implementations."""
        self.assertEqual(
            ("FlowNameResolutionContext",),
            _exported_names(_tree(_CONTRACT)),
        )
        self.assertNotIn(FlowNameResolutionContext, FlowNameResolutionMixin.__mro__)

    def test_fragments_have_no_dynamic_probes_or_any(
        self: NameResolutionFlowModuleStructureTests,
    ) -> None:
        """Responsibility modules must not reintroduce dynamic field probing or ``Any``."""
        forbidden_calls = {"getattr", "setattr", "hasattr"}
        for module in _FRAGMENTS:
            with self.subTest(module=module):
                names = {
                    node.id
                    for node in ast.walk(_tree(module))
                    if isinstance(node, ast.Name)
                }
                self.assertTrue(forbidden_calls.isdisjoint(names))
                self.assertNotIn("Any", names)

    def test_legacy_private_fragment_paths_are_removed(
        self: NameResolutionFlowModuleStructureTests,
    ) -> None:
        """Legacy private responsibility module paths must be removed from production code."""
        self.assertFalse(
            any(_module_path(module).exists() for module in _LEGACY_FRAGMENTS)
        )

    def test_flow_metadata_has_declared_defaults(
        self: NameResolutionFlowModuleStructureTests,
    ) -> None:
        """Scope-reading markers and static declaration information must be explicitly declared on nodes."""
        scope = HirScope(parent=None)
        declaration = HirVarDecl(name="value")

        self.assertEqual(set(), scope.outer_reads_before_local_write)
        self.assertIsNone(declaration.static_name_resolution_type)
        self.assertIsNone(declaration.class_alias_target)

    def test_legacy_class_alias_marker_is_removed(self) -> None:
        """Production code and tests must no longer depend on private class-alias markers."""

        marker = "_" + "class_alias"
        offenders = [
            path.relative_to(_ROOT)
            for package in ("cyc", "typeflow", "tests")
            for path in (_ROOT / package).rglob("*.py")
            if path != Path(__file__).resolve()
            and any(
                isinstance(node, ast.Attribute) and node.attr == marker
                for node in ast.walk(
                    ast.parse(
                        path.read_text(encoding="utf-8"),
                        filename=str(path),
                    )
                )
            )
        ]

        self.assertEqual([], offenders)


if __name__ == "__main__":
    _ = unittest.main()
