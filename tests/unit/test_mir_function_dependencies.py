"""MIR function lowering family 的模块边界门禁。"""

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
    """把模块名转换为仓库内 Python 文件路径。"""

    return _ROOT.joinpath(*module.split(".")).with_suffix(".py")


def _tree(module: str) -> ast.Module:
    """解析目标模块的抽象语法树。"""

    path = _module_path(module)
    return ast.parse(path.read_text(encoding="utf-8"), filename=str(path))


def _exported_names(tree: ast.Module) -> tuple[str, ...]:
    """读取模块静态声明的 ``__all__``。"""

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
    """验证 function facade、职责模块与 host 保持单向依赖。"""

    def test_function_family_has_no_import_scc(self) -> None:
        """function family 的任一模块都不得属于非平凡 SCC。"""

        result = audit_compiler_dependencies(_ROOT)
        family = {_FACADE, _CONTRACT, _HOST, _PARAM_FRAGMENT, *_FRAGMENTS}
        offenders = [
            scc.members for scc in result.sccs if family.intersection(scc.members)
        ]
        self.assertEqual([], offenders)

    def test_facade_composes_exactly_public_responsibilities(self) -> None:
        """facade 只组合三十五个公开 function lowering 职责。"""

        imports = {
            (node.module, alias.name)
            for node in ast.walk(_tree(_FACADE))
            if isinstance(node, ast.ImportFrom) and node.module in _FRAGMENTS
            for alias in node.names
        }
        self.assertEqual(set(zip(_FRAGMENTS, _PUBLIC_MIXINS, strict=True)), imports)

    def test_fragments_export_mixins_without_facade_back_edges(self) -> None:
        """职责模块导出公开 mixin，且不导入 facade 或私有符号。"""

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
        """运行时 host 为空，且不进入 facade MRO。"""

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
        """family 不得使用动态字段探测、宽泛 Any 或文件级抑制。"""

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
        """function family 必须满足当前 Python 编码规范扫描。"""

        result = audit_python_coding_standard(_ROOT)
        family = {_FACADE, _CONTRACT, _HOST, _PARAM_FRAGMENT, *_FRAGMENTS}
        findings = {
            finding: count
            for finding, count in result.findings.items()
            if finding.module in family
        }
        self.assertEqual({}, findings)

    def test_legacy_private_fragment_paths_are_removed(self) -> None:
        """旧私有编号 fragment 文件必须全部移除。"""

        remaining = tuple((_ROOT / "cyc" / "mir").glob("_function_lowering_*.py"))
        self.assertEqual((), remaining)


if __name__ == "__main__":
    _ = unittest.main()
