"""Structural gate for HIR control-flow inference module boundaries and state model."""

from __future__ import annotations

import ast
import unittest
from pathlib import Path
from typing import Final, cast

from cyc.hir.semantic_analysis.flow import FlowInferenceMixin
from cyc.hir.semantic_analysis.flow_contract import FlowInferenceContext, FlowState
from cyc.hir.semantic_analysis.flow_inference_orchestration import (
    FlowInferenceAnalyzer,
)
from cyc.hir.semantic_analysis.type_inference import TypeInferrer
from tools.compiler_dependency_audit import audit_compiler_dependencies

__all__: list[str] = ["FlowInferenceModuleStructureTests", "FlowStateTests"]


_PACKAGE: Final[str] = "cyc.hir.semantic_analysis"
_ROOT: Final[Path] = Path(__file__).resolve().parents[2]
_FACADE: Final[str] = f"{_PACKAGE}.flow"
_CONTRACT: Final[str] = f"{_PACKAGE}.flow_contract"
_FRAGMENTS: Final[tuple[str, ...]] = (
    f"{_PACKAGE}.flow_state_and_if",
    f"{_PACKAGE}.flow_loop_break_states",
    f"{_PACKAGE}.flow_reachability",
    f"{_PACKAGE}.flow_for_and_try",
)
_PUBLIC_CLASSES: Final[tuple[str, ...]] = (
    "FlowStateAndIfInferenceMixin",
    "LoopBreakStateInferenceMixin",
    "FlowReachabilityInferenceMixin",
    "ForTryFlowInferenceMixin",
)
_LEGACY_PREFIX: Final[str] = "_" + "flow_inference_"
_LEGACY_FRAGMENTS: Final[tuple[str, ...]] = (
    f"{_PACKAGE}.{_LEGACY_PREFIX}state_and_if",
    f"{_PACKAGE}.{_LEGACY_PREFIX}loop_break_states",
    f"{_PACKAGE}.{_LEGACY_PREFIX}reachability",
    f"{_PACKAGE}.{_LEGACY_PREFIX}for_and_try",
)


def _module_path(root: Path, module: str) -> Path:
    """Convert a module name to its Python file path within the repository."""
    return root.joinpath(*module.split(".")).with_suffix(".py")


def _tree(root: Path, module: str) -> ast.Module:
    """Parse the AST of the target module."""
    path = _module_path(root, module)
    return ast.parse(path.read_text(encoding="utf-8"), filename=str(path))


def _exported_names(tree: ast.Module) -> tuple[str, ...]:
    """Read the module's statically declared ``__all__``."""
    for statement in tree.body:
        if not isinstance(statement, ast.AnnAssign):
            continue
        if (
            not isinstance(statement.target, ast.Name)
            or statement.target.id != "__all__"
        ):
            continue
        value = cast(ast.List, statement.value)
        return tuple(cast(str, cast(ast.Constant, item).value) for item in value.elts)
    return ()


class FlowInferenceModuleStructureTests(unittest.TestCase):
    """Verify that the flow facade, responsibility modules, and host contracts maintain unidirectional dependencies."""

    def test_flow_family_has_no_import_scc(
        self: FlowInferenceModuleStructureTests,
    ) -> None:
        """The flow facade and responsibility modules must not belong to an import strongly connected component."""
        result = audit_compiler_dependencies(_ROOT)
        family = {_FACADE, *_FRAGMENTS}
        offenders = [
            scc.members for scc in result.sccs if family.intersection(scc.members)
        ]
        self.assertEqual([], offenders)

    def test_facade_composes_exactly_four_public_responsibilities(
        self: FlowInferenceModuleStructureTests,
    ) -> None:
        """The facade composes only the four public flow responsibility modules."""
        imports = {
            node.module
            for node in ast.walk(_tree(_ROOT, _FACADE))
            if isinstance(node, ast.ImportFrom)
            and node.module is not None
            and node.module.startswith(f"{_PACKAGE}.flow_")
        }
        self.assertEqual(set(_FRAGMENTS), imports)
        self.assertNotIn(f"{_PACKAGE}.match_flow", imports)
        self.assertFalse(
            any(module.rsplit(".", 1)[-1].startswith("_") for module in imports)
        )

    def test_fragments_do_not_import_facade_or_private_cross_module_names(
        self: FlowInferenceModuleStructureTests,
    ) -> None:
        """Responsibility modules must not reverse-import the facade or cross-module private symbols."""
        for module in _FRAGMENTS:
            with self.subTest(module=module):
                imports = [
                    node
                    for node in ast.walk(_tree(_ROOT, module))
                    if isinstance(node, ast.ImportFrom)
                ]
                self.assertNotIn(_FACADE, {node.module for node in imports})
                private_names = [
                    alias.name
                    for node in imports
                    for alias in node.names
                    if alias.name.startswith("_")
                ]
                self.assertEqual([], private_names)

    def test_fragment_classes_are_public_and_exported(
        self: FlowInferenceModuleStructureTests,
    ) -> None:
        """Responsibility classes composed across modules must be public and exported via ``__all__``."""
        for module, class_name in zip(_FRAGMENTS, _PUBLIC_CLASSES, strict=True):
            with self.subTest(module=module):
                tree = _tree(_ROOT, module)
                classes = {
                    statement.name
                    for statement in tree.body
                    if isinstance(statement, ast.ClassDef)
                }
                self.assertIn(class_name, classes)
                self.assertEqual((class_name,), _exported_names(tree))

    def test_legacy_private_fragment_paths_are_removed(
        self: FlowInferenceModuleStructureTests,
    ) -> None:
        """Legacy private responsibility module paths must be removed from production code."""
        legacy_paths = tuple(
            _module_path(_ROOT, module) for module in _LEGACY_FRAGMENTS
        )
        self.assertFalse(any(path.exists() for path in legacy_paths))

    def test_runtime_mro_does_not_include_context_protocol(
        self: FlowInferenceModuleStructureTests,
    ) -> None:
        """Type contracts must not enter the runtime MRO or shadow host capabilities."""
        self.assertNotIn(FlowInferenceContext, FlowInferenceMixin.__mro__)

    def test_fragment_methods_use_typed_host_context(
        self: FlowInferenceModuleStructureTests,
    ) -> None:
        """Responsibility methods must explicitly declare strongly typed host capability contracts."""
        for module in _FRAGMENTS:
            with self.subTest(module=module):
                methods = [
                    node
                    for node in ast.walk(_tree(_ROOT, module))
                    if isinstance(node, ast.FunctionDef)
                ]
                for method in methods:
                    self_arg = method.args.args[0]
                    self.assertIsInstance(self_arg.annotation, ast.Name)
                    annotation = cast(ast.Name, self_arg.annotation)
                    self.assertEqual("FlowInferenceContext", annotation.id)

    def test_contract_is_public_and_fragments_have_no_dynamic_probes(
        self: FlowInferenceModuleStructureTests,
    ) -> None:
        """Contracts must be public, and responsibility modules must not revert to dynamic probing or ``Any``."""
        self.assertEqual(
            ("FlowInferenceContext", "FlowState"),
            _exported_names(_tree(_ROOT, _CONTRACT)),
        )
        forbidden_calls = {"getattr", "setattr", "hasattr"}
        for module in _FRAGMENTS:
            with self.subTest(module=module):
                names = {
                    node.id
                    for node in ast.walk(_tree(_ROOT, module))
                    if isinstance(node, ast.Name)
                }
                self.assertTrue(forbidden_calls.isdisjoint(names))
                self.assertNotIn("Any", names)

    def test_type_inferrer_uses_flow_inference_collaborator(
        self: FlowInferenceModuleStructureTests,
    ) -> None:
        """TypeInferrer accesses flow inference through an explicit analyzer."""
        self.assertNotIn(FlowInferenceMixin, TypeInferrer.__mro__)
        self.assertEqual("FlowInferenceAnalyzer", FlowInferenceAnalyzer.__name__)


class FlowStateTests(unittest.TestCase):
    """Verify copy and intersection semantics of control-flow state value objects."""

    def test_clone_does_not_share_mutable_sets(self: FlowStateTests) -> None:
        """A cloned state must not share collections with the original state."""
        original = FlowState({"a"}, {"b"}, {"c"}, {"d"})
        clone = original.clone()

        clone.assigned.add("new")

        self.assertEqual({"a"}, original.assigned)
        self.assertEqual({"a", "new"}, clone.assigned)

    def test_intersection_keeps_only_common_facts(self: FlowStateTests) -> None:
        """Branch intersection retains only facts that hold across all reachable branches."""
        left = FlowState({"a", "b"}, {"x"}, {"local"}, {"self", "other"})
        right = FlowState({"b", "c"}, {"x", "y"}, {"local"}, {"self"})

        result = FlowState.intersection((left, right))

        self.assertEqual(FlowState({"b"}, {"x"}, {"local"}, {"self"}), result)

    def test_empty_intersection_returns_empty_state(self: FlowStateTests) -> None:
        """Return an empty state when there are no reachable branches."""
        self.assertEqual(FlowState.empty(), FlowState.intersection(()))


if __name__ == "__main__":
    _ = unittest.main()
