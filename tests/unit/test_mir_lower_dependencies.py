"""Module boundary gate for the MIR lower composition root."""

from __future__ import annotations

import ast
import unittest
from collections.abc import Callable
from pathlib import Path
from typing import Final, cast
from unittest.mock import patch

from cyc.mir.assignment_lowering_orchestration import AssignmentLoweringOrchestrator
from cyc.mir.assignments import AssignmentLoweringMixin
from cyc.mir.cleanup_models import CleanupEntry
from cyc.mir.control_flow import ControlFlowLoweringMixin
from cyc.mir.dict_view_membership import (
    DictViewMembershipLoweringMixin,
    DictViewMembershipLoweringOrchestrator,
)
from cyc.mir.dict_views import DictViewLoweringMixin, DictViewLoweringOrchestrator
from cyc.mir.function_contract import MirFunctionContextState
from cyc.mir.lifetime_array_allocations import LifetimeArrayAllocationMixin
from cyc.mir.lifetimes import LifetimeLoweringMixin
from cyc.mir.lower import MirLowerer
from cyc.mir.lower_host import LoweringHost
from cyc.mir.lowering_collaborators import MirLoweringCollaborators
from cyc.mir.lowering_module_session import MirLoweringModuleSession
from cyc.mir.lowering_session import MirLoweringSession
from cyc.mir.tuples import TupleLoweringMixin, TupleLoweringOrchestrator
from tools.compiler_dependency_audit import audit_compiler_dependencies
from tools.python_coding_standard_audit import audit_python_coding_standard

__all__: list[str] = ["MirLowerDependencyTests"]


_ROOT: Final[Path] = Path(__file__).resolve().parents[2]
_FACADE: Final[str] = "cyc.mir.lower"
_CONTRACT: Final[str] = "cyc.mir.lower_contract"
_HOST: Final[str] = "cyc.mir.lower_host"
_FRAGMENTS: Final[tuple[str, ...]] = (
    "cyc.mir.lower_statement_finally",
    "cyc.mir.lower_return_dispatch",
    "cyc.mir.lower_container_returns",
    "cyc.mir.lower_aggregate_returns",
)
_PUBLIC_ORCHESTRATORS: Final[tuple[str, ...]] = (
    "StatementFinallyLoweringOrchestrator",
    "ReturnDispatchLoweringOrchestrator",
    "ContainerReturnLoweringOrchestrator",
    "AggregateReturnLoweringOrchestrator",
)
_EXPECTED_EXPORTS: Final[tuple[tuple[str, ...], ...]] = (
    ("StatementFinallyLoweringMixin", "StatementFinallyLoweringOrchestrator"),
    ("ReturnDispatchLoweringMixin", "ReturnDispatchLoweringOrchestrator"),
    ("ContainerReturnLoweringMixin", "ContainerReturnLoweringOrchestrator"),
    ("AggregateReturnLoweringMixin", "AggregateReturnLoweringOrchestrator"),
)
_LEGACY_MODULES: Final[tuple[str, ...]] = (
    "_mir_lowerer_statements_and_finally.py",
    "_mir_lowerer_return_dispatch.py",
    "_mir_lowerer_container_returns.py",
    "_mir_lowerer_aggregate_returns.py",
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


class MirLowerDependencyTests(unittest.TestCase):
    """Verify that the lower facade, responsibility modules, and static host maintain unidirectional dependencies."""

    def test_lower_family_has_no_import_scc(self) -> None:
        """No module in the lower family may belong to a nontrivial SCC."""

        result = audit_compiler_dependencies(_ROOT)
        family = {_FACADE, _CONTRACT, _HOST, *_FRAGMENTS}
        offenders = [
            scc.members for scc in result.sccs if family.intersection(scc.members)
        ]
        self.assertEqual([], offenders)

    def test_facade_composes_exactly_four_public_responsibilities(self) -> None:
        """The composition root composes only the four public lowering responsibilities."""

        imports = {
            (node.module, alias.name)
            for node in ast.walk(_tree(_FACADE))
            if isinstance(node, ast.ImportFrom) and node.module in _FRAGMENTS
            for alias in node.names
        }
        expected = set(zip(_FRAGMENTS, _PUBLIC_ORCHESTRATORS, strict=True))
        self.assertEqual(expected, imports)

    def test_fragments_export_orchestrators_without_facade_back_edges(self) -> None:
        """Responsibility modules export public orchestrators without reverse-importing the facade."""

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
                private_modules = {
                    imported
                    for imported in imports
                    if imported != "__future__"
                    and imported.rsplit(".", maxsplit=1)[-1].startswith("_")
                }
                self.assertEqual(expected_exports, _exported_names(tree))
                self.assertNotIn(_FACADE, imports)
                self.assertEqual(set(), private_names)
                self.assertEqual(set(), private_modules)

    def test_runtime_host_is_empty_and_does_not_change_mro(self) -> None:
        """The runtime host does not enter the MRO and must not shadow full lowerer capabilities."""

        runtime_capabilities = {
            name for name in LoweringHost.__dict__ if not name.startswith("__")
        }
        self.assertEqual(set(), runtime_capabilities)
        self.assertNotIn(LoweringHost, MirLowerer.__mro__)
        for orchestrator_name in _PUBLIC_ORCHESTRATORS:
            self.assertNotIn(
                orchestrator_name,
                {base.__name__ for base in MirLowerer.__mro__},
            )
        self.assertTrue(
            {
                "_lower_stmt",
                "_lower_return",
                "_prepare_callable_return_value",
                "_prepare_tuple_return_value",
            }.issubset(vars(MirLowerer))
        )

    def test_root_does_not_use_self_as_feature_service_locator(self) -> None:
        """Lowering methods on root may only dispatch through explicit collaborators."""

        tree = _tree(_FACADE)
        lowerer_class = next(
            node
            for node in tree.body
            if isinstance(node, ast.ClassDef) and node.name == "MirLowerer"
        )
        direct_calls = {
            call.func.attr
            for method in lowerer_class.body
            if isinstance(method, ast.FunctionDef)
            for call in ast.walk(method)
            if isinstance(call, ast.Call)
            and isinstance(call.func, ast.Attribute)
            and isinstance(call.func.value, ast.Name)
            and call.func.value.id == "self"
        }
        self.assertEqual({"_set_current_block"}, direct_calls)

    def test_membership_scans_are_owned_by_explicit_orchestrators(self) -> None:
        """membership scan mixins should not remain in the root MRO."""

        lowerer = cast(Callable[[], MirLowerer], MirLowerer)()
        self.assertNotIn(DictViewMembershipLoweringMixin, MirLowerer.__mro__)
        self.assertIsInstance(
            lowerer._dict_view_membership_orchestrator,  # pyright: ignore[reportPrivateUsage]  # owner contract
            DictViewMembershipLoweringOrchestrator,
        )

    def test_dict_view_lowering_is_owned_by_explicit_orchestrator(self) -> None:
        """dict-view lowering must be owned by an explicit orchestrator."""

        lowerer = cast(Callable[[], MirLowerer], MirLowerer)()
        self.assertNotIn(DictViewLoweringMixin, MirLowerer.__mro__)
        self.assertIsInstance(
            lowerer._dict_view_orchestrator,  # pyright: ignore[reportPrivateUsage]  # owner contract
            DictViewLoweringOrchestrator,
        )

    def test_tuple_lowering_is_owned_by_explicit_orchestrator(self) -> None:
        """tuple comparison/subscript lowering must no longer enter the root MRO."""

        lowerer = cast(Callable[[], MirLowerer], MirLowerer)()
        self.assertNotIn(TupleLoweringMixin, MirLowerer.__mro__)
        self.assertIsInstance(
            lowerer._tuple_orchestrator,  # pyright: ignore[reportPrivateUsage]  # owner contract
            TupleLoweringOrchestrator,
        )

    def test_global_and_variable_lowering_are_not_root_mixins(self) -> None:
        """module-global and variable kernels must not be re-attached to the composition root MRO."""

        base_names = {base.__name__ for base in MirLowerer.__mro__}
        self.assertNotIn("GlobalVariableLoweringMixin", base_names)
        self.assertNotIn("VariableLoweringMixin", base_names)

    def test_assignment_lowering_is_owned_by_explicit_orchestrator(self) -> None:
        """Assignment, target store, and overwrite destruction must not re-enter the root MRO."""

        lowerer_factory = cast(Callable[[], MirLowerer], MirLowerer)
        lowerer = lowerer_factory()
        self.assertNotIn(AssignmentLoweringMixin, MirLowerer.__mro__)
        self.assertIsInstance(
            lowerer._assignment_orchestrator,  # pyright: ignore[reportPrivateUsage]  # owner contract
            AssignmentLoweringOrchestrator,
        )

    def test_match_control_flow_helpers_are_explicit_root_dispatches(self) -> None:
        """match fragment helpers must be exposed via explicit collaborator wrappers on root."""

        self.assertNotIn(ControlFlowLoweringMixin, MirLowerer.__mro__)
        required_dispatches = {
            "_lower_match_subject_slot",
            "_match_case_is_statically_unreachable",
            "_lower_match_case_body",
            "_match_case_narrowed_subject_name",
            "_match_pattern_bind_names",
            "_push_match_case_narrowing",
            "_lower_match_case_condition",
            "_lower_literal_match_case_condition",
            "_lower_literal_pattern_condition",
            "_lower_tuple_match_case_condition",
            "_lower_class_match_case_condition",
            "_bind_match_case_narrowed_subject",
            "_bind_match_case_value",
            "_bind_tuple_match_case_values",
            "_bind_class_match_case_values",
        }
        self.assertTrue(required_dispatches.issubset(vars(MirLowerer)))

    def test_lifetime_lowering_is_not_a_root_mixin(self) -> None:
        """lifetime syntax-unit entry points must not be re-attached to compatibility mixins."""

        self.assertNotIn(LifetimeLoweringMixin, MirLowerer.__mro__)
        self.assertNotIn(LifetimeArrayAllocationMixin, MirLowerer.__mro__)

    def test_module_declaration_indexes_are_owned_by_session(self) -> None:
        """Module declaration indices should be exposed to feature fragments through an explicit session."""

        lowerer_factory = cast(Callable[[], MirLowerer], MirLowerer)
        lowerer = lowerer_factory()
        self.assertIsInstance(lowerer._module_session, MirLoweringModuleSession)
        self.assertIs(lowerer._module_session.classes, lowerer._classes)
        self.assertIs(lowerer._module_session.protocols, lowerer._protocols)
        self.assertIs(lowerer._module_session.class_fields, lowerer._class_fields)
        self.assertIs(lowerer._module_session.class_methods, lowerer._class_methods)

    def test_lowerer_creates_one_stable_session_owner(self) -> None:
        """Capability validation must not swap out the session owner of the composition root."""

        with patch.object(
            MirLoweringSession,
            "create",
            wraps=MirLoweringSession.create,
        ) as create:
            lowerer_factory = cast(Callable[[], MirLowerer], MirLowerer)
            lowerer = lowerer_factory()
        self.assertEqual(1, create.call_count)
        self.assertIs(lowerer._session.module, lowerer._module_session)
        self.assertIs(lowerer._session.function, lowerer._function_context)

    def test_root_instance_only_owns_unified_session_state(self) -> None:
        """root must not duplicate feature state outside the session."""

        lowerer = MirLowerer()
        self.assertEqual({"_session"}, set(vars(lowerer)))
        session_states = (
            lowerer._session.module,
            lowerer._session.function,
            lowerer._session.analysis,
            lowerer._session.callable_storage,
            lowerer._session.loop,
            lowerer._session.exception,
            lowerer._session.cleanup,
        )
        self.assertEqual(len(session_states), len({id(state) for state in session_states}))
        self.assertIs(lowerer._session.collaborators, lowerer._collaborators)

    def test_collaborators_have_one_explicit_owner(self) -> None:
        """All lowering collaborators should be held by a single explicit bundle."""

        lowerer_factory = cast(Callable[[], MirLowerer], MirLowerer)
        lowerer = lowerer_factory()
        collaborators = lowerer._collaborators  # pyright: ignore[reportPrivateUsage]  # owner contract
        self.assertIsInstance(collaborators, MirLoweringCollaborators)
        self.assertIs(lowerer._session.collaborators, collaborators)
        self.assertIs(
            collaborators.statement_finally,
            lowerer._statement_finally_orchestrator,  # pyright: ignore[reportPrivateUsage]  # compatibility alias
        )
        self.assertIs(
            collaborators.exception,
            lowerer._exception_orchestrator,  # pyright: ignore[reportPrivateUsage]  # compatibility alias
        )
        self.assertIs(
            collaborators.cleanup_scope,
            lowerer._cleanup_scope_orchestrator,  # pyright: ignore[reportPrivateUsage]  # compatibility alias
        )

    def test_cleanup_lifecycle_has_one_session_owner(self) -> None:
        """cleanup entries and scope stack must be uniformly owned by dedicated session state."""

        lowerer = MirLowerer()
        cleanup_state = lowerer._session.cleanup
        self.assertIs(cleanup_state.entries, lowerer._cleanup_vars)
        self.assertIs(cleanup_state.scope_stack, lowerer._scope_stack)

        lowerer._cleanup_vars.append(CleanupEntry("tuple", "value", None))
        lowerer._scope_stack.append(0)
        self.assertEqual(1, len(cleanup_state.entries))
        self.assertEqual([0], cleanup_state.scope_stack)
        self.assertNotIn("cleanup_entries", MirFunctionContextState.__dataclass_fields__)
        self.assertNotIn("scope_stack", MirFunctionContextState.__dataclass_fields__)

    def test_module_lowering_uses_explicit_orchestrator(self) -> None:
        """Module lowering phase ordering should be owned by an independent collaborator."""

        tree = _tree("cyc.mir.function_module_orchestration")
        lower_module = next(
            node
            for node in ast.walk(tree)
            if isinstance(node, ast.FunctionDef) and node.name == "lower_module"
        )
        calls = [
            node
            for node in ast.walk(lower_module)
            if isinstance(node, ast.Call)
        ]
        self.assertTrue(
            any(
                isinstance(call.func, ast.Attribute)
                and call.func.attr == "run"
                and isinstance(call.func.value, ast.Call)
                and isinstance(call.func.value.func, ast.Name)
                and call.func.value.func.id == "MirModuleLoweringOrchestrator"
                for call in calls
            )
        )

    def test_family_has_no_dynamic_probes_any_or_suppression(self) -> None:
        """The target family must not reintroduce dynamic field probing, broad Any annotations, or file-level suppressions."""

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
                if module == _FACADE:
                    self.assertNotIn("\n# pyright:", source)
                    self.assertIn(
                        "class MirLowerer(  # pyright: ignore[reportIncompatibleMethodOverride]",
                        source,
                    )
                else:
                    self.assertNotIn("pyright:", source)

    def test_family_has_no_python_standard_findings(self) -> None:
        """The lower family must pass the current Python coding standard scan."""

        result = audit_python_coding_standard(_ROOT)
        family = {_FACADE, _CONTRACT, _HOST, *_FRAGMENTS}
        findings = {
            finding: count
            for finding, count in result.findings.items()
            if finding.module in family
        }
        self.assertEqual({}, findings)

    def test_legacy_private_fragment_paths_are_removed(self) -> None:
        """All four legacy private lower fragment files must be removed."""

        mir_dir = _ROOT / "cyc" / "mir"
        remaining = [name for name in _LEGACY_MODULES if (mir_dir / name).exists()]
        self.assertEqual([], remaining)


if __name__ == "__main__":
    _ = unittest.main()
