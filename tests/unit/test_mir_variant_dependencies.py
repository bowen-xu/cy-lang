"""Module boundary gate for the MIR variant lowering family."""

from __future__ import annotations

import ast
import unittest
from pathlib import Path
from typing import Final, cast

from cyc.mir.variant_host import VariantLoweringHost
from cyc.mir.variants import VariantLoweringMixin
from tools.compiler_dependency_audit import audit_compiler_dependencies
from tools.python_coding_standard_audit import audit_python_coding_standard

__all__: list[str] = ["MirVariantDependencyTests"]


_ROOT: Final[Path] = Path(__file__).resolve().parents[2]
_FACADE: Final[str] = "cyc.mir.variants"
_CONTRACT: Final[str] = "cyc.mir.variant_contract"
_HOST: Final[str] = "cyc.mir.variant_host"
_FRAGMENTS: Final[tuple[str, ...]] = (
    "cyc.mir.interface_type_object_constructors",
    "cyc.mir.type_object_constructor_dispatch",
    "cyc.mir.variant_type_object_constructors",
    "cyc.mir.variant_method_calls",
    "cyc.mir.type_object_static_calls",
    "cyc.mir.type_object_static_dispatch",
    "cyc.mir.variant_member_calls",
)
_PUBLIC_MIXINS: Final[tuple[str, ...]] = (
    "InterfaceTypeObjectConstructorLoweringMixin",
    "TypeObjectConstructorDispatchLoweringMixin",
    "VariantTypeObjectConstructorLoweringMixin",
    "VariantMethodCallLoweringMixin",
    "TypeObjectStaticCallLoweringMixin",
    "TypeObjectStaticDispatchLoweringMixin",
    "VariantMemberCallLoweringMixin",
)
_LEGACY_MODULES: Final[tuple[str, ...]] = (
    "_variant_lowering_type_object_constructor_01.py",
    "_variant_lowering_type_object_constructor_02.py",
    "_variant_lowering_variant_constructor_01.py",
    "_variant_lowering_variant_method_01.py",
    "_variant_lowering_static_method_01.py",
    "_variant_lowering_static_method_02.py",
    "_variant_lowering_member_dispatch_01.py",
)


def _module_path(module: str) -> Path:
    """Convert a module name into a repository Python file path."""

    return _ROOT.joinpath(*module.split(".")).with_suffix(".py")


def _tree(module: str) -> ast.Module:
    """Parse the abstract syntax tree of the target module."""

    path = _module_path(module)
    return ast.parse(path.read_text(encoding="utf-8"), filename=str(path))


def _exported_names(tree: ast.Module) -> tuple[str, ...]:
    """Read the statically declared ``__all__`` from the module."""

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


class MirVariantDependencyTests(unittest.TestCase):
    """Verify that the variant facade, responsibility modules, and static host maintain unidirectional dependencies."""

    def test_variant_family_has_no_import_scc(self) -> None:
        """No module in the variant family may belong to a nontrivial SCC."""

        result = audit_compiler_dependencies(_ROOT)
        family = {_FACADE, _CONTRACT, _HOST, *_FRAGMENTS}
        offenders = [
            scc.members for scc in result.sccs if family.intersection(scc.members)
        ]
        self.assertEqual([], offenders)

    def test_facade_composes_exactly_seven_public_responsibilities(self) -> None:
        """The facade composes only the seven public variant lowering responsibilities."""

        imports = {
            (node.module, alias.name)
            for node in ast.walk(_tree(_FACADE))
            if isinstance(node, ast.ImportFrom) and node.module in _FRAGMENTS
            for alias in node.names
        }
        expected = set(zip(_FRAGMENTS, _PUBLIC_MIXINS, strict=True))
        self.assertEqual(expected, imports)

    def test_fragments_export_mixins_without_facade_back_edges(self) -> None:
        """Responsibility modules export public mixins without reverse-importing the facade or private names."""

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
                private_modules = {
                    imported
                    for imported in imports
                    if imported != "__future__"
                    and imported.rsplit(".", maxsplit=1)[-1].startswith("_")
                }
                self.assertEqual((class_name,), _exported_names(tree))
                self.assertNotIn(_FACADE, imports)
                self.assertEqual(set(), private_names)
                self.assertEqual(set(), private_modules)

    def test_runtime_host_is_empty_and_does_not_change_mro(self) -> None:
        """The runtime host does not enter the MRO and must not shadow full lowerer capabilities."""

        runtime_capabilities = {
            name for name in VariantLoweringHost.__dict__ if not name.startswith("__")
        }
        self.assertEqual(set(), runtime_capabilities)
        self.assertNotIn(VariantLoweringHost, VariantLoweringMixin.__mro__)
        self.assertEqual(
            _FRAGMENTS,
            tuple(base.__module__ for base in VariantLoweringMixin.__mro__[1:8]),
        )

    def test_family_has_no_dynamic_probes_any_or_suppression(self) -> None:
        """The target family must not reintroduce dynamic field probing, broad Any, or file-level suppressions."""

        forbidden_names = {"Any", "getattr", "hasattr", "setattr"}
        for module in (_FACADE, _CONTRACT, _HOST, *_FRAGMENTS):
            with self.subTest(module=module):
                path = _module_path(module)
                source = path.read_text(encoding="utf-8")
                names = {
                    node.id
                    for node in ast.walk(_tree(module))
                    if isinstance(node, ast.Name)
                }
                self.assertTrue(forbidden_names.isdisjoint(names))
                self.assertNotIn("pyright:", source)

    def test_family_has_no_python_standard_findings(self) -> None:
        """The variant family must pass the current Python coding standard scan."""

        result = audit_python_coding_standard(_ROOT)
        family = {_FACADE, _CONTRACT, _HOST, *_FRAGMENTS}
        findings = {
            finding: count
            for finding, count in result.findings.items()
            if finding.module in family
        }
        self.assertEqual({}, findings)

    def test_legacy_private_fragment_paths_are_removed(self) -> None:
        """All seven legacy private variant fragment files must be removed."""

        mir_dir = _ROOT / "cyc" / "mir"
        remaining = [name for name in _LEGACY_MODULES if (mir_dir / name).exists()]
        self.assertEqual([], remaining)


if __name__ == "__main__":
    _ = unittest.main()
