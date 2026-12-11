"""Module boundary gates for the MIR function lowering family."""

from __future__ import annotations

import ast
import unittest
from pathlib import Path
from typing import Final, cast

from cyc.mir.function_host import FunctionLoweringHost
from cyc.mir.functions import FunctionLoweringMixin
from tools.compiler_dependency_audit import audit_compiler_dependencies
from tools.python_coding_standard_audit import audit_python_coding_standard

__all__: list[str] = ["MirFunctionDependencyTests"]


_ROOT: Final[Path] = Path(__file__).resolve().parents[2]
_FACADE: Final[str] = "cyc.mir.functions"
_CONTRACT: Final[str] = "cyc.mir.function_contract"
_HOST: Final[str] = "cyc.mir.function_host"
_PARAM_FRAGMENT: Final[str] = "cyc.mir.function_params"
_FRAGMENTS: Final[tuple[str, ...]] = (
    "cyc.mir.function_module_orchestration",
    "cyc.mir.function_module_tables",
    "cyc.mir.function_vref_surface",
    "cyc.mir.function_vref_requirements",
    "cyc.mir.function_callable_scan_core",
    "cyc.mir.function_callable_scan_expressions",
    "cyc.mir.function_callable_return_analysis",
    "cyc.mir.function_callable_storage_returns",
    "cyc.mir.function_callable_reference_analysis",
    "cyc.mir.function_callable_list_analysis",
    "cyc.mir.function_callable_mapping_analysis",
    "cyc.mir.function_callable_tuple_analysis",
    "cyc.mir.function_callable_container_analysis",
    "cyc.mir.function_callable_type_queries",
    "cyc.mir.function_declaration_lowering",
    "cyc.mir.function_zero_cost_eligibility",
    "cyc.mir.function_zero_cost_cache",
    "cyc.mir.function_zero_cost_control_flow",
    "cyc.mir.function_zero_cost_statements",
    "cyc.mir.function_zero_cost_flow",
    "cyc.mir.function_field_callable_metadata",
    "cyc.mir.function_protocol_zero_cost_analysis",
    "cyc.mir.function_owned_container_analysis",
    "cyc.mir.function_dynamic_call_effects",
    "cyc.mir.function_iterator_dict_list_analysis",
    "cyc.mir.function_iterator_sequence_analysis",
    "cyc.mir.function_iterator_storage_flow",
    "cyc.mir.function_iterator_projection_analysis",
    "cyc.mir.function_vref_call_analysis",
    "cyc.mir.function_vref_receiver_analysis",
    "cyc.mir.function_vref_callable_analysis",
    "cyc.mir.function_dynamic_abi_calls",
    "cyc.mir.function_dynamic_abi_types",
    "cyc.mir.function_module_global_abi",
    "cyc.mir.function_module_lifecycle",
)
_PUBLIC_MIXINS: Final[tuple[str, ...]] = (
    "FunctionModuleOrchestrationMixin",
    "FunctionModuleTableMixin",
    "FunctionVrefSurfaceMixin",
    "FunctionVrefRequirementMixin",
    "FunctionCallableScanCoreMixin",
    "FunctionCallableExpressionScanMixin",
    "FunctionCallableReturnAnalysisMixin",
    "FunctionCallableStorageReturnMixin",
    "FunctionCallableReferenceAnalysisMixin",
    "FunctionCallableListAnalysisMixin",
    "FunctionCallableMappingAnalysisMixin",
    "FunctionCallableTupleAnalysisMixin",
    "FunctionCallableContainerAnalysisMixin",
    "FunctionCallableTypeQueryMixin",
    "FunctionDeclarationLoweringMixin",
    "FunctionZeroCostEligibilityMixin",
    "FunctionZeroCostCacheMixin",
    "FunctionZeroCostControlFlowMixin",
    "FunctionZeroCostStatementMixin",
    "FunctionZeroCostFlowMixin",
    "FunctionFieldCallableMetadataMixin",
    "FunctionProtocolZeroCostAnalysisMixin",
    "FunctionOwnedContainerAnalysisMixin",
    "FunctionDynamicCallEffectMixin",
    "FunctionIteratorDictListAnalysisMixin",
    "FunctionIteratorSequenceAnalysisMixin",
    "FunctionIteratorStorageFlowMixin",
    "FunctionIteratorProjectionAnalysisMixin",
    "FunctionVrefCallAnalysisMixin",
    "FunctionVrefReceiverAnalysisMixin",
    "FunctionVrefCallableAnalysisMixin",
    "FunctionDynamicAbiCallAnalysisMixin",
    "FunctionDynamicAbiTypeAnalysisMixin",
    "FunctionModuleGlobalAbiMixin",
    "FunctionModuleLifecycleMixin",
)
_EXPECTED_EXPORTS: Final[tuple[tuple[str, ...], ...]] = (
    ("FunctionModuleOrchestrationMixin", "MirModuleLoweringOrchestrator"),
    *((mixin,) for mixin in _PUBLIC_MIXINS[1:16]),
    ("FunctionZeroCostCacheMixin", "FunctionZeroCostCacheOrchestrator"),
    *((mixin,) for mixin in _PUBLIC_MIXINS[17:18]),
    ("FunctionZeroCostStatementMixin", "FunctionZeroCostStatementOrchestrator"),
    *((mixin,) for mixin in _PUBLIC_MIXINS[19:33]),
    ("FunctionModuleGlobalAbiMixin", "FunctionModuleGlobalAbiOrchestrator"),
    ("FunctionModuleLifecycleMixin", "FunctionModuleLifecycleOrchestrator"),
)


def _module_path(module: str) -> Path:
    """Convert a module name to its repository Python file path."""

    return _ROOT.joinpath(*module.split(".")).with_suffix(".py")


def _tree(module: str) -> ast.Module:
    """Parse the AST of the target module."""

    path = _module_path(module)
    return ast.parse(path.read_text(encoding="utf-8"), filename=str(path))


def _exported_names(tree: ast.Module) -> tuple[str, ...]:
    """Read the statically declared ``__all__`` of the module."""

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


class MirFunctionDependencyTests(unittest.TestCase):
    """Verify that the function facade, responsibility modules, and host maintain unidirectional dependencies."""

    def test_function_family_has_no_import_scc(self) -> None:
        """No module in the function family may belong to a nontrivial SCC."""

        result = audit_compiler_dependencies(_ROOT)
        family = {_FACADE, _CONTRACT, _HOST, _PARAM_FRAGMENT, *_FRAGMENTS}
        offenders = [
            scc.members for scc in result.sccs if family.intersection(scc.members)
        ]
        self.assertEqual([], offenders)

    def test_facade_composes_exactly_public_responsibilities(self) -> None:
        """The facade composes only the 35 public function lowering responsibilities."""

        imports = {
            (node.module, alias.name)
            for node in ast.walk(_tree(_FACADE))
            if isinstance(node, ast.ImportFrom) and node.module in _FRAGMENTS
            for alias in node.names
        }
        self.assertEqual(set(zip(_FRAGMENTS, _PUBLIC_MIXINS, strict=True)), imports)

    def test_fragments_export_mixins_without_facade_back_edges(self) -> None:
        """Responsibility modules export public mixins without importing the facade or private symbols."""

        for module, expected_exports in zip(
            _FRAGMENTS, _EXPECTED_EXPORTS, strict=True
        ):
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
                self.assertEqual(expected_exports, _exported_names(tree))
                self.assertNotIn(_FACADE, imports)
                self.assertEqual(set(), private_names)

        with self.subTest(module=_PARAM_FRAGMENT):
            tree = _tree(_PARAM_FRAGMENT)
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
            self.assertEqual(
                ("FunctionParamLoweringMixin", "FunctionParamLoweringOrchestrator"),
                _exported_names(tree),
            )
            self.assertNotIn(_FACADE, imports)
            self.assertEqual(set(), private_names)

    def test_runtime_host_is_empty_and_does_not_change_mro(self) -> None:
        """The runtime host is empty and does not enter the facade MRO."""

        capabilities = {
            name for name in FunctionLoweringHost.__dict__ if not name.startswith("__")
        }
        self.assertEqual(set(), capabilities)
        self.assertNotIn(FunctionLoweringHost, FunctionLoweringMixin.__mro__)
        self.assertEqual(
            _FRAGMENTS,
            tuple(base.__module__ for base in FunctionLoweringMixin.__mro__[1:36]),
        )

    def test_family_has_no_dynamic_probes_any_or_suppression(self) -> None:
        """The family must not use dynamic field probing, broad Any annotations, or file-level suppressions."""

        forbidden_names = {"Any", "getattr", "hasattr", "setattr"}
        for module in (_FACADE, _CONTRACT, _HOST, _PARAM_FRAGMENT, *_FRAGMENTS):
            with self.subTest(module=module):
                source = _module_path(module).read_text(encoding="utf-8")
                names = {
                    node.id
                    for node in ast.walk(_tree(module))
                    if isinstance(node, ast.Name)
                }
                self.assertTrue(forbidden_names.isdisjoint(names))
                self.assertNotIn("pyright:", source)

    def test_family_has_no_python_standard_findings(self) -> None:
        """The function family must pass the current Python coding standard scan."""

        result = audit_python_coding_standard(_ROOT)
        family = {_FACADE, _CONTRACT, _HOST, _PARAM_FRAGMENT, *_FRAGMENTS}
        findings = {
            finding: count
            for finding, count in result.findings.items()
            if finding.module in family
        }
        self.assertEqual({}, findings)

    def test_legacy_private_fragment_paths_are_removed(self) -> None:
        """All legacy privately numbered fragment files must be removed."""

        remaining = tuple((_ROOT / "cyc" / "mir").glob("_function_lowering_*.py"))
        self.assertEqual((), remaining)


if __name__ == "__main__":
    _ = unittest.main()
