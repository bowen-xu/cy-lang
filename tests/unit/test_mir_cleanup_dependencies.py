"""Module boundary and strongly-typed state gates for the MIR cleanup family."""

from __future__ import annotations

import ast
import unittest
from pathlib import Path
from typing import Final, cast

from cyc.mir.cleanup_contract import CleanupLoweringContext
from cyc.mir.lower import MirLowerer
from tools.compiler_dependency_audit import audit_compiler_dependencies
from tools.python_coding_standard_audit import audit_python_coding_standard

__all__: list[str] = ["MirCleanupDependencyTests"]


_ROOT: Final[Path] = Path(__file__).resolve().parents[2]
_FACADE: Final[str] = "cyc.mir.cleanup"
_CONTRACT: Final[str] = "cyc.mir.cleanup_contract"
_HOST: Final[str] = "cyc.mir.cleanup_host"
_FRAGMENTS: Final[tuple[str, ...]] = (
    "cyc.mir.cleanup_scope_stack",
    "cyc.mir.cleanup_class_destructors",
    "cyc.mir.cleanup_owned_value_destructors",
    "cyc.mir.cleanup_ownership_registration",
    "cyc.mir.cleanup_guarded_class",
)
_PUBLIC_MIXINS: Final[tuple[str, ...]] = (
    "CleanupScopeStackLoweringMixin",
    "CleanupClassDestructorLoweringMixin",
    "CleanupOwnedValueDestructorLoweringMixin",
    "CleanupOwnershipRegistrationLoweringMixin",
    "CleanupGuardedClassLoweringMixin",
)
_PUBLIC_EXPORTS: Final[tuple[tuple[str, ...], ...]] = (
    ("CleanupScopeLoweringOrchestrator", "CleanupScopeStackLoweringMixin"),
    ("CleanupClassDestructorLoweringMixin",),
    ("CleanupOwnedValueDestructorLoweringMixin",),
    ("CleanupOwnershipRegistrationLoweringMixin",),
    ("CleanupGuardedClassLoweringMixin",),
)
_LEGACY_PREFIX: Final[str] = "_" + "cleanup_lowering_"


def _module_path(module: str) -> Path:
    """Convert a module name into a repository-relative Python file path."""

    return _ROOT.joinpath(*module.split(".")).with_suffix(".py")


def _tree(module: str) -> ast.Module:
    """Parse the abstract syntax tree of the target module."""

    path = _module_path(module)
    return ast.parse(path.read_text(encoding="utf-8"), filename=str(path))


def _exported_names(tree: ast.Module) -> tuple[str, ...]:
    """Read the statically declared ``__all__`` of a module."""

    for statement in tree.body:
        if not isinstance(statement, ast.AnnAssign):
            continue
        if not isinstance(statement.target, ast.Name):
            continue
        if statement.target.id != "__all__" or statement.value is None:
            continue
        value = cast(ast.List, statement.value)
        return tuple(cast(str, cast(ast.Constant, item).value) for item in value.elts)
    return ()


class MirCleanupDependencyTests(unittest.TestCase):
    """Verify that the cleanup facade, responsibility modules, and host contract maintain unidirectional dependencies."""

    def test_cleanup_family_has_no_import_scc(self) -> None:
        """No module in the cleanup family may belong to a non-trivial SCC."""

        result = audit_compiler_dependencies(_ROOT)
        family = {_FACADE, _CONTRACT, _HOST, *_FRAGMENTS}
        offenders = [
            scc.members for scc in result.sccs if family.intersection(scc.members)
        ]

        self.assertEqual([], offenders)

    def test_facade_composes_exactly_five_public_responsibilities(self) -> None:
        """The facade composes only the five public cleanup responsibilities."""

        imports = {
            (node.module, alias.name)
            for node in ast.walk(_tree(_FACADE))
            if isinstance(node, ast.ImportFrom)
            and node.module is not None
            and node.module.startswith("cyc.mir.cleanup_")
            for alias in node.names
        }
        expected = set(zip(_FRAGMENTS, _PUBLIC_MIXINS, strict=True))

        self.assertEqual(expected, imports)
        self.assertFalse(
            any(
                module.rsplit(".", maxsplit=1)[-1].startswith("_")
                or name.startswith("_")
                for module, name in imports
            )
        )

    def test_fragments_export_public_mixins_without_facade_back_edges(self) -> None:
        """Responsibility modules export public mixins and must not reverse-import the facade."""

        for module, class_name, expected_exports in zip(
            _FRAGMENTS, _PUBLIC_MIXINS, _PUBLIC_EXPORTS, strict=True
        ):
            with self.subTest(module=module):
                tree = _tree(module)
                imported_modules = {
                    node.module
                    for node in ast.walk(tree)
                    if isinstance(node, ast.ImportFrom) and node.module is not None
                }
                private_names = {
                    alias.name
                    for node in ast.walk(tree)
                    if isinstance(node, ast.ImportFrom)
                    for alias in node.names
                    if alias.name.startswith("_")
                }

                self.assertEqual(expected_exports, _exported_names(tree))
                self.assertNotIn(_FACADE, imported_modules)
                self.assertEqual(set(), private_names)

    def test_runtime_context_cannot_shadow_lowerer_capabilities(self) -> None:
        """Runtime context must stay empty and not shadow other lowerer mixins."""

        self.assertNotIn("_canonical_type", CleanupLoweringContext.__dict__)
        canonical_owner = next(
            base for base in MirLowerer.__mro__ if "_canonical_type" in vars(base)
        )
        cleanup_owner = next(
            base for base in MirLowerer.__mro__ if "_emit_cleanup_range" in vars(base)
        )
        self.assertEqual("cyc.mir.type_helpers", canonical_owner.__module__)
        self.assertEqual(
            "cyc.mir.cleanup_scope_stack",
            cleanup_owner.__module__,
        )

    def test_cleanup_family_has_no_dynamic_probes_or_any(self) -> None:
        """Cleanup responsibility modules must not reintroduce dynamic field probing or broad ``Any``."""

        forbidden_names = {"Any", "getattr", "hasattr", "setattr"}
        for module in (_CONTRACT, _HOST, *_FRAGMENTS):
            with self.subTest(module=module):
                names = {
                    node.id
                    for node in ast.walk(_tree(module))
                    if isinstance(node, ast.Name)
                }
                self.assertTrue(forbidden_names.isdisjoint(names))

    def test_cleanup_family_has_no_python_standard_findings(self) -> None:
        """The cleanup family must pass the current Python coding standard scan."""

        result = audit_python_coding_standard(_ROOT)
        family = {_FACADE, _CONTRACT, _HOST, *_FRAGMENTS}
        findings = {
            finding: count
            for finding, count in result.findings.items()
            if finding.module in family
        }

        self.assertEqual({}, findings)

    def test_legacy_private_fragment_paths_are_removed(self) -> None:
        """Legacy private cleanup fragment files must all be removed."""

        legacy_paths = tuple((_ROOT / "cyc" / "mir").glob(f"{_LEGACY_PREFIX}*.py"))
        self.assertEqual((), legacy_paths)


if __name__ == "__main__":
    _ = unittest.main()
