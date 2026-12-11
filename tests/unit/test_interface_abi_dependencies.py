"""Structural gates for the interface ABI facade, responsibility modules, and strongly typed state."""

from __future__ import annotations

import ast
import unittest
from graphlib import CycleError, TopologicalSorter
from pathlib import Path
from typing import Final, final

from cyc import interface_abi

_ROOT: Final[Path] = Path(__file__).resolve().parents[2]
_FACADE: Final[str] = "cyc.interface_abi"
_FAMILY_MODULES: Final[tuple[str, ...]] = (
    _FACADE,
    "cyc.interface_abi_collection",
    "cyc.interface_abi_contract",
    "cyc.interface_abi_descriptor_merge",
    "cyc.interface_abi_dispatch_materialization",
    "cyc.interface_abi_ir_emission",
    "cyc.interface_abi_ir_syntax",
    "cyc.interface_abi_manifest_parsing",
    "cyc.interface_abi_result_layout_materialization",
)
_OLD_PATHS: Final[tuple[str, ...]] = (
    "cyc/_interface_abi_collection_01.py",
    "cyc/_interface_abi_descriptor_merge_01.py",
    "cyc/_interface_abi_ir_emission_01.py",
    "cyc/_interface_abi_ir_syntax_01.py",
    "cyc/_interface_abi_manifest_parsing_01.py",
    "cyc/_interface_abi_materialization_01.py",
    "cyc/_interface_abi_materialization_02.py",
)
_FACADE_EXPORTS: Final[tuple[str, ...]] = (
    "InterfaceAbiManifestCollection",
    "InterfaceAbiModuleManifest",
    "MergedTypeObjectConstructorEntry",
    "MergedTypeObjectConstructorTable",
    "MergedTypeObjectResultLayout",
    "MergedTypeObjectStaticWitnessTable",
    "MergedVrefWitnessDescriptor",
    "SkippedTypeObjectConstructorEntry",
    "TypeObjectConstructorEntry",
    "TypeObjectDispatchTableDescriptor",
    "TypeObjectResultLayoutDescriptor",
    "TypeObjectStaticWitnessEntry",
    "VrefWitnessDescriptor",
    "collect_interface_abi_manifests",
    "materialize_linked_type_object_constructor_tables",
    "materialize_linked_type_object_result_layout_index",
    "materialize_linked_type_object_static_tables",
    "materialize_linked_vref_witness_lookup_index",
    "parse_interface_abi_manifests",
    "skipped_linked_type_object_constructor_entries",
)
_MERGE_STATE_FIELDS: Final[frozenset[str]] = frozenset(
    {
        "constructor_groups",
        "result_layout_groups",
        "static_groups",
        "vref_groups",
    }
)


def _module_path(module: str) -> Path:
    return _ROOT.joinpath(*module.split(".")).with_suffix(".py")


def _module_tree(module: str) -> ast.Module:
    path = _module_path(module)
    return ast.parse(path.read_text(encoding="utf-8"), filename=str(path))


def _family_imports(module: str) -> set[str]:
    imports: set[str] = set()
    for node in ast.walk(_module_tree(module)):
        if isinstance(node, ast.ImportFrom) and node.module in _FAMILY_MODULES:
            imports.add(node.module)
        elif isinstance(node, ast.Import):
            imports.update(
                alias.name for alias in node.names if alias.name in _FAMILY_MODULES
            )
    return imports


def _explicit_exports(module: str) -> tuple[str, ...]:
    for node in _module_tree(module).body:
        if not isinstance(node, ast.AnnAssign):
            continue
        if not isinstance(node.target, ast.Name) or node.target.id != "__all__":
            continue
        if not isinstance(node.value, (ast.List, ast.Tuple)):
            return ()
        exports: list[str] = []
        for element in node.value.elts:
            if not isinstance(element, ast.Constant) or not isinstance(
                element.value, str
            ):
                return ()
            exports.append(element.value)
        return tuple(exports)
    return ()


@final
class InterfaceAbiDependencyTests(unittest.TestCase):
    """Verify that the interface ABI family remains public, unidirectional, and strongly typed."""

    def test_family_import_graph_is_acyclic(self) -> None:
        graph = {module: _family_imports(module) for module in _FAMILY_MODULES}

        try:
            _ = tuple(TopologicalSorter(graph).static_order())
        except CycleError as error:
            self.fail(f"interface ABI family contains an import cycle: {error}")

    def test_facade_preserves_api_and_only_imports_public_modules(self) -> None:
        self.assertEqual(_FACADE_EXPORTS, tuple(interface_abi.__all__))
        self.assertEqual(_FACADE, interface_abi.InterfaceAbiModuleManifest.__module__)
        self.assertEqual(
            _FACADE, interface_abi.InterfaceAbiManifestCollection.__module__
        )
        self.assertEqual(
            _FACADE, interface_abi.collect_interface_abi_manifests.__module__
        )
        self.assertEqual(
            _FACADE, interface_abi.parse_interface_abi_manifests.__module__
        )
        tree = _module_tree(_FACADE)
        imported_modules = {
            node.module
            for node in ast.walk(tree)
            if isinstance(node, ast.ImportFrom)
            and node.module is not None
            and node.module.startswith("cyc.interface_abi")
        }

        self.assertTrue(imported_modules)
        self.assertTrue(imported_modules.issubset(set(_FAMILY_MODULES) - {_FACADE}))
        self.assertFalse(
            {
                module
                for module in imported_modules
                if module.split(".")[-1].startswith("_")
            }
        )

    def test_responsibility_modules_export_explicit_public_names(self) -> None:
        for module in _FAMILY_MODULES:
            with self.subTest(module=module):
                exports = _explicit_exports(module)
                self.assertTrue(exports)
                self.assertFalse({name for name in exports if name.startswith("_")})
                if module != _FACADE:
                    self.assertNotIn(_FACADE, _family_imports(module))

    def test_numbered_private_fragment_paths_are_removed(self) -> None:
        self.assertFalse(
            {relative for relative in _OLD_PATHS if (_ROOT / relative).exists()}
        )
        source = "\n".join(
            path.read_text(encoding="utf-8") for path in (_ROOT / "cyc").rglob("*.py")
        )
        self.assertFalse(
            {
                relative[:-3].replace("/", ".")
                for relative in _OLD_PATHS
                if relative[:-3].replace("/", ".") in source
            }
        )

    def test_merge_state_is_a_slots_dataclass_with_typed_fields(self) -> None:
        tree = _module_tree("cyc.interface_abi_contract")
        merge_state = next(
            node
            for node in tree.body
            if isinstance(node, ast.ClassDef) and node.name == "InterfaceAbiMergeState"
        )
        fields = {
            node.target.id
            for node in merge_state.body
            if isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name)
        }
        decorator = next(
            node
            for node in merge_state.decorator_list
            if isinstance(node, ast.Call)
            and isinstance(node.func, ast.Name)
            and node.func.id == "dataclass"
        )
        slots_values = {
            keyword.arg: keyword.value.value
            for keyword in decorator.keywords
            if keyword.arg == "slots" and isinstance(keyword.value, ast.Constant)
        }

        self.assertEqual(_MERGE_STATE_FIELDS, fields)
        self.assertEqual({"slots": True}, slots_values)

    def test_family_has_no_dynamic_or_weak_typing_constructs(self) -> None:
        forbidden_calls = {"getattr", "hasattr", "setattr", "vars"}
        findings: list[str] = []
        for module in _FAMILY_MODULES:
            path = _module_path(module)
            source = path.read_text(encoding="utf-8")
            tree = ast.parse(source, filename=str(path))
            for line_number, line in enumerate(source.splitlines(), start=1):
                if len(line) > 100:
                    findings.append(f"{module}:{line_number}: line-too-long")
            if "pyright:" in source or "# noqa" in source:
                findings.append(f"{module}: suppression")
            for node in ast.walk(tree):
                if isinstance(node, ast.Name) and node.id == "Any":
                    findings.append(f"{module}:{node.lineno}: Any")
                elif (
                    isinstance(node, ast.Call)
                    and isinstance(node.func, ast.Name)
                    and node.func.id in forbidden_calls
                ):
                    findings.append(f"{module}:{node.lineno}: {node.func.id}")
                elif isinstance(node, ast.ImportFrom):
                    for imported in node.names:
                        if imported.name.startswith("_"):
                            findings.append(
                                f"{module}:{node.lineno}: private import {imported.name}"
                            )

        self.assertEqual([], findings)

    def test_family_functions_have_complete_annotations(self) -> None:
        findings: list[str] = []
        for module in _FAMILY_MODULES:
            for node in ast.walk(_module_tree(module)):
                if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    continue
                if node.returns is None:
                    findings.append(
                        f"{module}:{node.lineno}: missing return annotation"
                    )
                parameters = (
                    list(node.args.posonlyargs)
                    + list(node.args.args)
                    + list(node.args.kwonlyargs)
                )
                for parameter in parameters:
                    if (
                        parameter.arg not in {"self", "cls"}
                        and parameter.annotation is None
                    ):
                        findings.append(
                            f"{module}:{node.lineno}: untyped parameter {parameter.arg}"
                        )
                if node.args.vararg is not None and node.args.vararg.annotation is None:
                    findings.append(f"{module}:{node.lineno}: untyped vararg")
                if node.args.kwarg is not None and node.args.kwarg.annotation is None:
                    findings.append(f"{module}:{node.lineno}: untyped kwarg")

        self.assertEqual([], findings)


if __name__ == "__main__":
    _ = unittest.main()
