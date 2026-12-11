"""Module boundary gate for the MIR exception catch and payload analysis slice."""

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
_CATCH_SERVICES: Final[tuple[str, ...]] = (
    "cyc.mir.exception_record_base_queries",
    "cyc.mir.exception_record_flow_analyzer",
    "cyc.mir.exception_record_alias_queries",
    "cyc.mir.exception_payload_guard_analyzer",
)
_GUARD_CALLS: Final[str] = "cyc.mir.exception_payload_guard_calls"
_RECORD_IDENTITY_CALLS: Final[str] = "cyc.mir.exception_record_identity_calls"
_RECORD_IDENTITY_FLOW: Final[str] = "cyc.mir.exception_record_identity_flow"
_RECORD_USE_KIND: Final[str] = "cyc.mir.exception_record_use_kind"
_CATCH_COORDINATOR: Final[str] = "cyc.mir.exception_catch_binding_analysis"
_RESPONSIBILITIES: Final[tuple[str, ...]] = (
    "cyc.mir.exception_constructor_cleanup",
    "cyc.mir.exception_effect_summary",
    "cyc.mir.exception_record_queries",
    _CATCH_COORDINATOR,
    "cyc.mir.exception_catch_payload_fields",
    "cyc.mir.exception_payload_borrow_analysis",
    "cyc.mir.exception_payload_type_analysis",
    "cyc.mir.exception_payload_escape_analysis",
)
_PUBLIC_MIXINS: Final[tuple[str, ...]] = (
    "ExceptionConstructorCleanupMixin",
    "ExceptionEffectSummaryMixin",
    "ExceptionRecordQueryMixin",
    "ExceptionCatchBindingAnalysisMixin",
    "ExceptionCatchPayloadFieldAnalysisMixin",
    "ExceptionPayloadBorrowAnalysisMixin",
    "ExceptionPayloadTypeAnalysisMixin",
    "ExceptionPayloadEscapeAnalysisMixin",
)
_ADDITIONAL_PUBLIC_EXPORTS: Final[dict[str, tuple[str, ...]]] = {
    _CATCH_COORDINATOR: ("ExceptionCatchBindingAnalyzer",),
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
    "exception_catch_binding_policy.py",
    "exception_record_alias_analysis.py",
    "exception_record_identity_analysis.py",
    "exception_record_container_analysis.py",
)

_FLOW_CLOSURE_METHODS: Final[frozenset[str]] = frozenset(
    {
        "exception_record_container_param_is_safe",
        "exception_record_container_view_call_target_is_safe",
        "exception_record_container_view_param_is_safe",
        "expr_is_safe_exception_record_container_view",
        "expr_is_safe_exception_record_container_view_call",
        "expr_references_exception_record_container_only_as_safe_view",
        "stmt_is_safe_exception_record_container_view_literal",
    }
)
_USE_KIND_CLOSURE_METHODS: Final[frozenset[str]] = frozenset(
    {
        "exception_record_param_use_kind",
        "expr_except_binding_use_kind",
        "expr_exception_record_param_use_kind",
        "expr_exception_record_view_call_target_use_kind",
        "expr_exception_record_view_call_use_kind",
    }
)
_IDENTITY_CALL_CLOSURE_METHODS: Final[frozenset[str]] = frozenset(
    {
        "except_binding_alias_pair",
        "exception_record_identity_arg_source_name",
        "exception_record_identity_call_source_name",
        "exception_record_identity_call_target_source_name",
        "function_is_exception_record_identity_return",
    }
)
_IDENTITY_FLOW_CLOSURE_METHODS: Final[frozenset[str]] = frozenset(
    {
        "expr_is_exception_record_identity_view_condition",
        "expr_is_exception_record_view_expr",
        "if_exception_record_identity_flow",
        "match_exception_record_identity_flow",
        "return_value_is_exception_record_identity",
        "statements_exception_record_identity_flow",
        "statements_return_exception_record_identity",
        "stmt_exception_record_identity_flow",
        "stmt_is_exception_record_identity_view_only",
        "stmt_is_exception_record_view_reraise",
        "stmt_redefines_name",
    }
)
_GUARD_CLOSURE_METHODS: Final[frozenset[str]] = frozenset(
    {
        "exception_record_call_payload_uses_match_type_guard",
        "exception_record_call_target_payload_uses_match_type_guard",
        "exception_record_param_payload_uses_match_type_guard",
        "expr_payload_field_uses_match_type_guard",
        "if_payload_field_uses_are_type_guarded",
        "match_payload_field_uses_are_type_guarded",
        "statements_payload_field_uses_are_type_guarded",
        "stmt_payload_field_uses_are_type_guarded",
    }
)


def _module_path(module: str) -> Path:
    """Convert a module name into a Python file path inside the repository."""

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


def _class_method_names(tree: ast.Module, class_name: str) -> set[str]:
    """Read method names directly defined on the specified class."""

    class_node = next(
        node
        for node in tree.body
        if isinstance(node, ast.ClassDef) and node.name == class_name
    )
    return {
        node.name for node in class_node.body if isinstance(node, ast.FunctionDef)
    }


class MirExceptionAnalysisDependencyTests(unittest.TestCase):
    """Verify that the initial exception analysis responsibilities and residual facade maintain a unidirectional boundary."""

    def test_extracted_analysis_modules_have_no_import_scc(self) -> None:
        """Migrated contracts, hosts, and responsibility modules must not belong to a non-trivial SCC."""

        result = audit_compiler_dependencies(_ROOT)
        extracted = {
            _CONTRACT,
            _CATCH_BINDING_CONTRACT,
            _HOST,
            _PAYLOAD_CONTRACT,
            _PAYLOAD_HOST,
            *_PAYLOAD_IMPLEMENTATIONS,
            *_CATCH_SERVICES,
            _GUARD_CALLS,
            *_RESPONSIBILITIES,
        }
        offenders = [
            scc.members for scc in result.sccs if extracted.intersection(scc.members)
        ]
        self.assertEqual([], offenders)

    def test_facade_composes_public_analysis_responsibilities(self) -> None:
        """The facade should directly compose the migrated public exception analysis and cleanup responsibilities."""

        imports = {
            (node.module, alias.name)
            for node in ast.walk(_tree(_FACADE))
            if isinstance(node, ast.ImportFrom) and node.module in _RESPONSIBILITIES
            for alias in node.names
        }
        expected = set(zip(_RESPONSIBILITIES, _PUBLIC_MIXINS, strict=True))
        self.assertEqual(expected, imports)

    def test_responsibilities_export_public_mixins_without_back_edges(self) -> None:
        """Responsibility modules export public mixins without reverse-importing the facade or private symbols."""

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
        """The catch binding contract should publicly export recursion state and visit keys."""

        self.assertEqual(
            (
                "ExceptionRecordAliasState",
                "ExceptionRecordIdentityState",
                "RecordIdentityVisitKey",
            ),
            _exported_names(_tree(_CATCH_BINDING_CONTRACT)),
        )

    def test_catch_binding_services_have_one_way_dependencies(self) -> None:
        """The catch coordinator should compose services in the direction of base, flow, alias, and guard."""

        expected_dependencies: dict[str, set[str]] = {
            _CATCH_SERVICES[0]: set(),
            _CATCH_SERVICES[1]: {_CATCH_SERVICES[0]},
            _CATCH_SERVICES[2]: {_CATCH_SERVICES[0], _CATCH_SERVICES[1]},
            _CATCH_SERVICES[3]: set(_CATCH_SERVICES[:3]),
            _CATCH_COORDINATOR: set(_CATCH_SERVICES),
        }
        catch_modules = {*_CATCH_SERVICES, _CATCH_COORDINATOR}
        for module, expected in expected_dependencies.items():
            with self.subTest(module=module):
                imports = {
                    node.module
                    for node in ast.walk(_tree(module))
                    if isinstance(node, ast.ImportFrom)
                    and node.module in catch_modules
                }
                self.assertEqual(expected, imports)

    def test_recursive_method_closures_live_in_explicit_analyzers(self) -> None:
        """True recursive closures must no longer cross-call between responsibility mixins via the stage host."""

        flow_tree = _tree(_CATCH_SERVICES[1])
        identity_tree = _tree(_RECORD_IDENTITY_CALLS)
        identity_flow_tree = _tree(_RECORD_IDENTITY_FLOW)
        use_kind_tree = _tree(_RECORD_USE_KIND)
        guard_tree = _tree(_CATCH_SERVICES[3])
        self.assertTrue(
            _FLOW_CLOSURE_METHODS.issubset(
                _class_method_names(flow_tree, "ExceptionRecordFlowAnalyzer")
            )
        )
        self.assertTrue(
            _IDENTITY_CALL_CLOSURE_METHODS.issubset(
                _class_method_names(identity_tree, "ExceptionRecordIdentityCallsMixin")
            )
        )
        self.assertTrue(
            _IDENTITY_FLOW_CLOSURE_METHODS.issubset(
                _class_method_names(identity_flow_tree, "ExceptionRecordIdentityFlowMixin")
            )
        )
        self.assertTrue(
            _USE_KIND_CLOSURE_METHODS.issubset(
                _class_method_names(use_kind_tree, "ExceptionRecordUseKindMixin")
            )
        )
        self.assertTrue(
            _GUARD_CLOSURE_METHODS.issubset(
                _class_method_names(guard_tree, "ExceptionPayloadGuardAnalyzer")
            )
        )
        owned_methods = _FLOW_CLOSURE_METHODS | _GUARD_CLOSURE_METHODS
        for module, tree in (
            (_CATCH_SERVICES[1], flow_tree),
            (_CATCH_SERVICES[3], guard_tree),
        ):
            with self.subTest(module=module):
                host_calls = {
                    node.attr
                    for node in ast.walk(tree)
                    if isinstance(node, ast.Attribute)
                    and isinstance(node.value, ast.Attribute)
                    and isinstance(node.value.value, ast.Name)
                    and node.value.value.id == "self"
                    and node.value.attr == "host"
                }
                self.assertTrue(owned_methods.isdisjoint(host_calls))

    def test_payload_borrow_modules_have_public_one_way_boundaries(self) -> None:
        """The payload coordinator unidirectionally composes public queries, solvers, and typed contracts."""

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

    def test_payload_guard_call_closure_has_explicit_collaborator(self) -> None:
        """Cross-function recursion in the payload guard should be owned by an independent collaborator."""

        analyzer_imports = {
            node.module
            for node in ast.walk(_tree(_CATCH_SERVICES[3]))
            if isinstance(node, ast.ImportFrom) and node.module is not None
        }
        self.assertIn(_GUARD_CALLS, analyzer_imports)
        self.assertEqual(
            ("ExceptionPayloadGuardCallAnalyzer",),
            _exported_names(_tree(_GUARD_CALLS)),
        )
        helper_methods = _class_method_names(
            _tree(_GUARD_CALLS),
            "ExceptionPayloadGuardCallAnalyzer",
        )
        self.assertTrue(
            (
                _GUARD_CLOSURE_METHODS
                - {
                    "if_payload_field_uses_are_type_guarded",
                    "match_payload_field_uses_are_type_guarded",
                    "statements_payload_field_uses_are_type_guarded",
                    "stmt_payload_field_uses_are_type_guarded",
                }
            ).issubset(helper_methods)
        )
        helper_imports = {
            node.module
            for node in ast.walk(_tree(_GUARD_CALLS))
            if isinstance(node, ast.ImportFrom) and node.module is not None
        }
        self.assertNotIn(_FACADE, helper_imports)

    def test_payload_alias_query_host_exposes_only_solver_capabilities(self) -> None:
        """The alias query host should not expose methods used only internally by concrete queries."""

        host_stub = (_ROOT / "cyc/mir/exception_payload_borrow_host.pyi").read_text(
            encoding="utf-8"
        )
        self.assertNotIn("def complete_call_args(", host_stub)
        self.assertNotIn("def expression_targets_global_storage(", host_stub)

    def test_runtime_host_is_empty_and_does_not_change_mro(self) -> None:
        """The runtime host provides no capabilities and must not enter the facade MRO."""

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
        """Payload alias and recursive visit state must be explicitly carried by slots data models."""

        state = PayloadAliasState(reference_names={"caught"})
        state.container_names.add("values")
        state.visiting.add((1, "caught", "SampleError"))

        with self.assertRaises(TypeError):
            _ = vars(state)
        self.assertEqual({"caught"}, state.reference_names)
        self.assertEqual({"values"}, state.container_names)
        self.assertEqual({(1, "caught", "SampleError")}, state.visiting)

    def test_catch_binding_states_are_explicit_and_slotted(self) -> None:
        """Record alias and identity recursion state must be explicit and not dynamically extensible."""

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
        """Target modules must not use dynamic probing, Any, or file-level type suppressions."""

        forbidden_names = {"Any", "getattr", "hasattr", "setattr"}
        for module in (
            _CONTRACT,
            _CATCH_BINDING_CONTRACT,
            _HOST,
            _PAYLOAD_CONTRACT,
            _PAYLOAD_HOST,
            *_PAYLOAD_IMPLEMENTATIONS,
            *_CATCH_SERVICES,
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
        """Target modules must pass the current Python coding standard scan."""

        result = audit_python_coding_standard(_ROOT)
        target = {
            _CONTRACT,
            _CATCH_BINDING_CONTRACT,
            _HOST,
            _PAYLOAD_CONTRACT,
            _PAYLOAD_HOST,
            *_PAYLOAD_IMPLEMENTATIONS,
            *_CATCH_SERVICES,
            *_RESPONSIBILITIES,
        }
        findings = {
            finding: count
            for finding, count in result.findings.items()
            if finding.module in target
        }
        self.assertEqual({}, findings)

    def test_legacy_private_fragments_are_removed(self) -> None:
        """Migrated private numbered fragments must not remain."""

        mir_root = _ROOT / "cyc" / "mir"
        remaining = tuple(path.name for path in mir_root.iterdir())
        self.assertTrue(set(_LEGACY_PATHS).isdisjoint(remaining))


if __name__ == "__main__":
    _ = unittest.main()
