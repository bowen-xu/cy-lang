"""Module boundary gates for the MIR expression helper family."""

from __future__ import annotations

import ast
import unittest
from pathlib import Path
from typing import Final, cast

from cyc.mir.expression_helper_host import ExpressionHelperHost
from cyc.mir.lower import MirLowerer
from tools.compiler_dependency_audit import audit_compiler_dependencies
from tools.python_coding_standard_audit import audit_python_coding_standard

__all__: list[str] = ["MirExpressionHelperDependencyTests"]


_ROOT: Final[Path] = Path(__file__).resolve().parents[2]
_FACADE: Final[str] = "cyc.mir.expr_utils"
_CONTRACT: Final[str] = "cyc.mir.expression_helper_contract"
_HOST: Final[str] = "cyc.mir.expression_helper_host"
_FRAGMENTS: Final[tuple[str, ...]] = (
    "cyc.mir.expression_result_storage",
    "cyc.mir.expression_callable_child_projection",
    "cyc.mir.expression_projected_metadata",
    "cyc.mir.expression_signature_metadata",
    "cyc.mir.expression_container_metadata_application",
    "cyc.mir.expression_container_signature_metadata",
    "cyc.mir.expression_value_context",
    "cyc.mir.expression_scalar_operators",
)
_PUBLIC_MIXINS: Final[tuple[str, ...]] = (
    "ExpressionResultStorageMixin",
    "ExpressionCallableChildProjectionMixin",
    "ExpressionProjectedMetadataMixin",
    "ExpressionSignatureMetadataMixin",
    "ExpressionContainerMetadataApplicationMixin",
    "ExpressionContainerSignatureMetadataMixin",
    "ExpressionValueContextMixin",
    "ExpressionScalarOperatorMixin",
)
_LEGACY_MODULES: Final[tuple[str, ...]] = (
    "_expression_helper_result_storage_01.py",
    "_expression_helper_child_projection_01.py",
    "_expression_helper_projected_metadata_01.py",
    "_expression_helper_signature_metadata_01.py",
    "_expression_helper_container_metadata_01.py",
    "_expression_helper_container_metadata_02.py",
    "_expression_helper_lowering_context_01.py",
    "_expression_helper_scalar_and_operator_01.py",
)


def _module_path(module: str) -> Path:
    """Convert a module name to its Python file path in the repository."""

    return _ROOT.joinpath(*module.split(".")).with_suffix(".py")


def _tree(module: str) -> ast.Module:
    """Parse the AST of the target module."""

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


class MirExpressionHelperDependencyTests(unittest.TestCase):
    """Verify that the expression helper facade, role modules, and host maintain one-way dependencies."""

    def test_expression_helper_family_has_no_import_scc(self) -> None:
        """No module in the expression helper family may belong to a nontrivial SCC."""

        result = audit_compiler_dependencies(_ROOT)
        family = {_FACADE, _CONTRACT, _HOST, *_FRAGMENTS}
        offenders = [
            scc.members for scc in result.sccs if family.intersection(scc.members)
        ]
        self.assertEqual([], offenders)

    def test_facade_composes_exactly_eight_public_responsibilities(self) -> None:
        """The facade composes only the eight public expression helper roles."""

        imports = {
            (node.module, alias.name)
            for node in ast.walk(_tree(_FACADE))
            if isinstance(node, ast.ImportFrom)
            and node.module is not None
            and node.module.startswith("cyc.mir.expression_")
            for alias in node.names
        }
        expected = set(zip(_FRAGMENTS, _PUBLIC_MIXINS, strict=True))
        self.assertEqual(expected, imports)

    def test_fragments_export_public_mixins_without_facade_back_edges(self) -> None:
        """Role modules export public mixins and must not back-import the facade."""

        for module, class_name in zip(_FRAGMENTS, _PUBLIC_MIXINS, strict=True):
            with self.subTest(module=module):
                tree = _tree(module)
                imports = {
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
                self.assertEqual((class_name,), _exported_names(tree))
                self.assertNotIn(_FACADE, imports)
                self.assertEqual(set(), private_names)

    def test_runtime_host_cannot_shadow_lowerer_capabilities(self) -> None:
        """The runtime host remains empty and must not shadow capabilities of the full lowerer."""

        runtime_capabilities = {
            name for name in ExpressionHelperHost.__dict__ if not name.startswith("__")
        }
        self.assertEqual(set(), runtime_capabilities)
        self.assertNotIn(ExpressionHelperHost, MirLowerer.__mro__)
        owner = next(
            base for base in MirLowerer.__mro__ if "_canonical_type" in vars(base)
        )
        self.assertEqual("cyc.mir.type_helpers", owner.__module__)

    def test_family_has_no_dynamic_probes_or_any(self) -> None:
        """Role modules must not reintroduce dynamic field probing or broad ``Any``."""

        forbidden_names = {"Any", "getattr", "hasattr", "setattr"}
        for module in (_CONTRACT, _HOST, *_FRAGMENTS):
            with self.subTest(module=module):
                names = {
                    node.id
                    for node in ast.walk(_tree(module))
                    if isinstance(node, ast.Name)
                }
                self.assertTrue(forbidden_names.isdisjoint(names))

    def test_family_has_no_python_standard_findings(self) -> None:
        """The expression helper family must pass the current Python coding standard scan."""

        result = audit_python_coding_standard(_ROOT)
        family = {_FACADE, _CONTRACT, _HOST, *_FRAGMENTS}
        findings = {
            finding: count
            for finding, count in result.findings.items()
            if finding.module in family
        }
        self.assertEqual({}, findings)

    def test_legacy_private_fragment_paths_are_removed(self) -> None:
        """All legacy private expression helper fragment files must be removed."""

        mir_root = _ROOT / "cyc" / "mir"
        remaining = tuple(
            name for name in _LEGACY_MODULES if (mir_root / name).exists()
        )
        self.assertEqual((), remaining)


if __name__ == "__main__":
    _ = unittest.main()
