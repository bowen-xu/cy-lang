"""Module boundary and host contract gates for the MIR expression family."""

from __future__ import annotations

import ast
import unittest
from pathlib import Path
from typing import Final, cast

from cyc.mir.expression_host import ExpressionLoweringContext
from cyc.mir.lower import MirLowerer
from tools.compiler_dependency_audit import audit_compiler_dependencies
from tools.python_coding_standard_audit import audit_python_coding_standard

__all__: list[str] = ["MirExpressionDependencyTests"]


_ROOT: Final[Path] = Path(__file__).resolve().parents[2]
_FACADE: Final[str] = "cyc.mir.expressions"
_CONTRACT: Final[str] = "cyc.mir.expression_contract"
_HOST: Final[str] = "cyc.mir.expression_host"
_FRAGMENTS: Final[tuple[str, ...]] = (
    "cyc.mir.expression_dispatch_values",
    "cyc.mir.expression_binary_operators",
    "cyc.mir.expression_unary_attributes",
    "cyc.mir.expression_ternary_subscript",
)
_PUBLIC_MIXINS: Final[tuple[str, ...]] = (
    "ExpressionDispatchAndValueLoweringMixin",
    "ExpressionBinaryAndOperatorCallLoweringMixin",
    "ExpressionUnaryAndAttributeLoweringMixin",
    "ExpressionTernaryAndSubscriptLoweringMixin",
)
_LEGACY_MODULES: Final[tuple[str, ...]] = (
    "_expression_lowering_dispatch_and_values.py",
    "_expression_lowering_binary_and_operator_calls.py",
    "_expression_lowering_unary_and_attributes.py",
    "_expression_lowering_ternary_and_subscript.py",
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


def _method_owner(method_name: str) -> type[object]:
    """Return the first class in the full lowerer MRO that defines the specified method."""

    return next(base for base in MirLowerer.__mro__ if method_name in vars(base))


class MirExpressionDependencyTests(unittest.TestCase):
    """Verify that the expression facade, role modules, and host maintain one-way dependencies."""

    def test_expression_family_has_no_import_scc(self) -> None:
        """No module in the expression family may belong to a nontrivial SCC."""

        result = audit_compiler_dependencies(_ROOT)
        family = {_FACADE, _CONTRACT, _HOST, *_FRAGMENTS}
        offenders = [
            scc.members for scc in result.sccs if family.intersection(scc.members)
        ]

        self.assertEqual([], offenders)

    def test_facade_composes_exactly_four_public_responsibilities(self) -> None:
        """The facade composes only the four public expression roles."""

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
        self.assertFalse(
            any(
                module.rsplit(".", maxsplit=1)[-1].startswith("_")
                or name.startswith("_")
                for module, name in imports
            )
        )

    def test_fragments_export_public_mixins_without_facade_back_edges(self) -> None:
        """Role modules export public mixins and must not back-import the facade."""

        for module, class_name in zip(_FRAGMENTS, _PUBLIC_MIXINS, strict=True):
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

                self.assertEqual((class_name,), _exported_names(tree))
                self.assertNotIn(_FACADE, imported_modules)
                self.assertEqual(set(), private_names)

    def test_runtime_host_cannot_shadow_lowerer_capabilities(self) -> None:
        """The runtime host remains empty and must not shadow other lowerer mixins."""

        self.assertNotIn("_canonical_type", ExpressionLoweringContext.__dict__)
        self.assertNotIn(ExpressionLoweringContext, MirLowerer.__mro__)
        self.assertEqual(
            "cyc.mir.type_helpers", _method_owner("_canonical_type").__module__
        )
        self.assertEqual(
            "cyc.mir.expression_dispatch_values",
            _method_owner("_lower_expr").__module__,
        )

    def test_family_has_no_dynamic_probes_or_any(self) -> None:
        """Expression role modules must not reintroduce dynamic field probing or broad ``Any``."""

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
        """The expression family must pass the current Python coding standard scan."""

        result = audit_python_coding_standard(_ROOT)
        family = {_FACADE, _CONTRACT, _HOST, *_FRAGMENTS}
        findings = {
            finding: count
            for finding, count in result.findings.items()
            if finding.module in family
        }

        self.assertEqual({}, findings)

    def test_legacy_private_fragment_paths_are_removed(self) -> None:
        """All legacy private expression fragment files must be removed."""

        mir_root = _ROOT / "cyc" / "mir"
        legacy_paths = tuple(
            path for path in _LEGACY_MODULES if (mir_root / path).exists()
        )
        self.assertEqual((), legacy_paths)


if __name__ == "__main__":
    _ = unittest.main()
