"""MIR exception catch 与 payload 分析切片的模块边界门禁。"""

from __future__ import annotations

import ast
import unittest
from pathlib import Path
from typing import Final, cast

from cyc.mir.exception_analysis_host import ExceptionAnalysisHost
from cyc.mir.exception_catch_binding_contract import (
    ExceptionRecordAliasState,
    ExceptionRecordIdentityState,
)
from cyc.mir.exception_payload_borrow_contract import PayloadAliasState
from cyc.mir.exception_payload_borrow_host import (
    PayloadAliasQueryHost,
    PayloadBorrowHost,
)
from cyc.mir.exceptions import ExceptionLoweringMixin
from tools.compiler_dependency_audit import audit_compiler_dependencies
from tools.python_coding_standard_audit import audit_python_coding_standard

__all__: list[str] = ["MirExceptionAnalysisDependencyTests"]


_ROOT: Final[Path] = Path(__file__).resolve().parents[2]
_FACADE: Final[str] = "cyc.mir.exceptions"
_CONTRACT: Final[str] = "cyc.mir.exception_contract"
_CATCH_BINDING_CONTRACT: Final[str] = "cyc.mir.exception_catch_binding_contract"
_HOST: Final[str] = "cyc.mir.exception_analysis_host"
_PAYLOAD_CONTRACT: Final[str] = "cyc.mir.exception_payload_borrow_contract"
_PAYLOAD_HOST: Final[str] = "cyc.mir.exception_payload_borrow_host"
_PAYLOAD_IMPLEMENTATIONS: Final[tuple[str, ...]] = (
    "cyc.mir.exception_payload_alias_queries",
    "cyc.mir.exception_payload_borrow_solver",
)
_RESPONSIBILITIES: Final[tuple[str, ...]] = (
    "cyc.mir.exception_constructor_cleanup",
    "cyc.mir.exception_effect_summary",
    "cyc.mir.exception_record_queries",
    "cyc.mir.exception_catch_binding_policy",
    "cyc.mir.exception_record_alias_analysis",
    "cyc.mir.exception_record_identity_analysis",
    "cyc.mir.exception_record_container_analysis",
    "cyc.mir.exception_catch_payload_fields",
    "cyc.mir.exception_payload_borrow_analysis",
    "cyc.mir.exception_payload_type_analysis",
    "cyc.mir.exception_payload_escape_analysis",
)
_PUBLIC_MIXINS: Final[tuple[str, ...]] = (
    "ExceptionConstructorCleanupMixin",
    "ExceptionEffectSummaryMixin",
    "ExceptionRecordQueryMixin",
    "ExceptionCatchBindingPolicyMixin",
    "ExceptionRecordAliasAnalysisMixin",
    "ExceptionRecordIdentityAnalysisMixin",
    "ExceptionRecordContainerAnalysisMixin",
    "ExceptionCatchPayloadFieldAnalysisMixin",
    "ExceptionPayloadBorrowAnalysisMixin",
    "ExceptionPayloadTypeAnalysisMixin",
    "ExceptionPayloadEscapeAnalysisMixin",
)
_ADDITIONAL_PUBLIC_EXPORTS: Final[dict[str, tuple[str, ...]]] = {
    "cyc.mir.exception_record_queries": ("expression_references_names",),
    "cyc.mir.exception_payload_borrow_analysis": ("PayloadBorrowAnalyzer",),
}
_LEGACY_PATHS: Final[tuple[str, ...]] = (
    "_exception_lowering_constructor_cleanup_01.py",
    "_exception_lowering_effect_summary_01.py",
    "_exception_lowering_catch_binding_analysis_09.py",
    "_exception_lowering_payload_borrow_safety_05.py",
    "_exception_lowering_payload_borrow_safety_01.py",
    "_exception_lowering_payload_borrow_safety_02.py",
    "_exception_lowering_payload_borrow_safety_03.py",
    "_exception_lowering_payload_borrow_safety_04.py",
    "_exception_lowering_catch_binding_analysis_01.py",
    "_exception_lowering_catch_binding_analysis_02.py",
    "_exception_lowering_catch_binding_analysis_03.py",
    "_exception_lowering_catch_binding_analysis_04.py",
    "_exception_lowering_catch_binding_analysis_05.py",
    "_exception_lowering_catch_binding_analysis_06.py",
    "_exception_lowering_catch_binding_analysis_07.py",
    "_exception_lowering_catch_binding_analysis_08.py",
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


class MirExceptionAnalysisDependencyTests(unittest.TestCase):
    """验证首批 exception analysis 职责与残余 facade 保持单向边界。"""

    def test_extracted_analysis_modules_have_no_import_scc(self) -> None:
        """迁出的 contract、host 与职责模块不得属于非平凡 SCC。"""

        result = audit_compiler_dependencies(_ROOT)
        extracted = {
            _CONTRACT,
            _CATCH_BINDING_CONTRACT,
            _HOST,
            _PAYLOAD_CONTRACT,
            _PAYLOAD_HOST,
            *_PAYLOAD_IMPLEMENTATIONS,
            *_RESPONSIBILITIES,
        }
        offenders = [
            scc.members for scc in result.sccs if extracted.intersection(scc.members)
        ]
        self.assertEqual([], offenders)

    def test_facade_composes_public_analysis_responsibilities(self) -> None:
        """facade 应直接组合已迁出的公开 exception 分析与清理职责。"""

        imports = {
            (node.module, alias.name)
            for node in ast.walk(_tree(_FACADE))
            if isinstance(node, ast.ImportFrom) and node.module in _RESPONSIBILITIES
            for alias in node.names
        }
        expected = set(zip(_RESPONSIBILITIES, _PUBLIC_MIXINS, strict=True))
        self.assertEqual(expected, imports)

    def test_responsibilities_export_public_mixins_without_back_edges(self) -> None:
        """职责模块导出公开 mixin，且不反向导入 facade 或私有符号。"""

        for module, class_name in zip(
            _RESPONSIBILITIES,
            _PUBLIC_MIXINS,
            strict=True,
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
                expected_exports = (
                    class_name,
                    *_ADDITIONAL_PUBLIC_EXPORTS.get(module, ()),
                )
                self.assertEqual(expected_exports, _exported_names(tree))
                self.assertNotIn(_FACADE, imports)
                self.assertEqual(set(), private_names)

    def test_catch_binding_contract_exports_typed_states(self) -> None:
        """catch binding contract 应公开导出递归状态和访问键。"""

        self.assertEqual(
            (
                "ExceptionRecordAliasState",
                "ExceptionRecordIdentityState",
                "RecordIdentityVisitKey",
            ),
            _exported_names(_tree(_CATCH_BINDING_CONTRACT)),
        )

    def test_payload_borrow_modules_have_public_one_way_boundaries(self) -> None:
        """payload coordinator 单向组合公开 query、solver 与 typed contract。"""

        analysis_tree = _tree("cyc.mir.exception_payload_borrow_analysis")
        analysis_imports = {
            node.module
            for node in ast.walk(analysis_tree)
            if isinstance(node, ast.ImportFrom) and node.module is not None
        }
        expected_imports = {
            _PAYLOAD_CONTRACT,
            _PAYLOAD_HOST,
            *_PAYLOAD_IMPLEMENTATIONS,
        }
        self.assertTrue(expected_imports.issubset(analysis_imports))
        self.assertEqual(
            ("PayloadAliasState", "PayloadVisitKey"),
            _exported_names(_tree(_PAYLOAD_CONTRACT)),
        )
        self.assertEqual(
            ("PayloadAliasQueryHost", "PayloadBorrowHost"),
            _exported_names(_tree(_PAYLOAD_HOST)),
        )
        self.assertEqual(
            ("PayloadAliasQueries",),
            _exported_names(_tree(_PAYLOAD_IMPLEMENTATIONS[0])),
        )
        self.assertEqual(
            ("PayloadBorrowSolver",),
            _exported_names(_tree(_PAYLOAD_IMPLEMENTATIONS[1])),
        )
        for module in _PAYLOAD_IMPLEMENTATIONS:
            with self.subTest(module=module):
                imports = {
                    node.module
                    for node in ast.walk(_tree(module))
                    if isinstance(node, ast.ImportFrom) and node.module is not None
                }
                self.assertTrue(set(_PAYLOAD_IMPLEMENTATIONS).isdisjoint(imports))

    def test_payload_alias_query_host_exposes_only_solver_capabilities(self) -> None:
        """alias query host 不应公开仅由 concrete query 内部使用的方法。"""

        host_stub = (_ROOT / "cyc/mir/exception_payload_borrow_host.pyi").read_text(
            encoding="utf-8"
        )
        self.assertNotIn("def complete_call_args(", host_stub)
        self.assertNotIn("def expression_targets_global_storage(", host_stub)

    def test_runtime_host_is_empty_and_does_not_change_mro(self) -> None:
        """运行时 host 不提供能力，也不得进入 facade MRO。"""

        capabilities = {
            name for name in ExceptionAnalysisHost.__dict__ if not name.startswith("__")
        }
        payload_capabilities = {
            name
            for host_type in (PayloadAliasQueryHost, PayloadBorrowHost)
            for name in host_type.__dict__
            if not name.startswith("__")
        }
        responsibility_modules = tuple(
            base.__module__
            for base in ExceptionLoweringMixin.__mro__
            if base.__module__ in _RESPONSIBILITIES
        )
        self.assertEqual(set(), capabilities)
        self.assertEqual(set(), payload_capabilities)
        self.assertNotIn(ExceptionAnalysisHost, ExceptionLoweringMixin.__mro__)
        self.assertNotIn(PayloadAliasQueryHost, ExceptionLoweringMixin.__mro__)
        self.assertNotIn(PayloadBorrowHost, ExceptionLoweringMixin.__mro__)
        self.assertEqual(_RESPONSIBILITIES, responsibility_modules)

    def test_payload_alias_state_is_explicit_and_slotted(self) -> None:
        """payload 别名与递归访问状态必须由 slots 数据模型显式承载。"""

        state = PayloadAliasState(reference_names={"caught"})
        state.container_names.add("values")
        state.visiting.add((1, "caught", "SampleError"))

        with self.assertRaises(TypeError):
            _ = vars(state)
        self.assertEqual({"caught"}, state.reference_names)
        self.assertEqual({"values"}, state.container_names)
        self.assertEqual({(1, "caught", "SampleError")}, state.visiting)

    def test_catch_binding_states_are_explicit_and_slotted(self) -> None:
        """record alias 与 identity 递归状态必须显式且不可动态扩展。"""

        alias_state = ExceptionRecordAliasState(record_names={"caught"})
        alias_state.container_names.add("records")
        identity_state = ExceptionRecordIdentityState(record_names={"caught"})
        identity_state.visiting.add((1, "caught"))

        with self.assertRaises(TypeError):
            _ = vars(alias_state)
        with self.assertRaises(TypeError):
            _ = vars(identity_state)
        self.assertEqual({"records"}, alias_state.container_names)
        self.assertEqual({(1, "caught")}, identity_state.visiting)

    def test_target_modules_have_no_dynamic_probes_any_or_suppression(self) -> None:
        """目标模块不得使用动态探测、Any 或文件级类型抑制。"""

        forbidden_names = {"Any", "getattr", "hasattr", "setattr"}
        for module in (
            _CONTRACT,
            _CATCH_BINDING_CONTRACT,
            _HOST,
            _PAYLOAD_CONTRACT,
            _PAYLOAD_HOST,
            *_PAYLOAD_IMPLEMENTATIONS,
            *_RESPONSIBILITIES,
        ):
            with self.subTest(module=module):
                source = _module_path(module).read_text(encoding="utf-8")
                names = {
                    node.id
                    for node in ast.walk(_tree(module))
                    if isinstance(node, ast.Name)
                }
                self.assertTrue(forbidden_names.isdisjoint(names))
                self.assertNotIn("pyright:", source)

    def test_target_modules_have_no_python_standard_findings(self) -> None:
        """目标模块必须满足当前 Python 编码规范扫描。"""

        result = audit_python_coding_standard(_ROOT)
        target = {
            _CONTRACT,
            _CATCH_BINDING_CONTRACT,
            _HOST,
            _PAYLOAD_CONTRACT,
            _PAYLOAD_HOST,
            *_PAYLOAD_IMPLEMENTATIONS,
            *_RESPONSIBILITIES,
        }
        findings = {
            finding: count
            for finding, count in result.findings.items()
            if finding.module in target
        }
        self.assertEqual({}, findings)

    def test_legacy_private_fragments_are_removed(self) -> None:
        """已迁出的私有编号 fragment 不得残留。"""

        mir_root = _ROOT / "cyc" / "mir"
        remaining = tuple(path.name for path in mir_root.iterdir())
        self.assertTrue(set(_LEGACY_PATHS).isdisjoint(remaining))


if __name__ == "__main__":
    _ = unittest.main()
