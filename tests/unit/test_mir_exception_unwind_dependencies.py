"""Module boundary gate for the MIR exception unwind target/call analysis slice."""

from __future__ import annotations

import ast
import unittest
from pathlib import Path
from typing import Final, cast

from cyc.mir.exception_flow_contract import ExceptionUnwindAnalysisState
from cyc.mir.exception_unwind_host import ExceptionUnwindHost
from cyc.mir.exceptions import ExceptionLoweringMixin
from tools.compiler_dependency_audit import audit_compiler_dependencies
from tools.python_coding_standard_audit import audit_python_coding_standard

__all__: list[str] = ["MirExceptionUnwindDependencyTests"]


_ROOT: Final[Path] = Path(__file__).resolve().parents[2]
_FACADE: Final[str] = "cyc.mir.exceptions"
_CONTRACT: Final[str] = "cyc.mir.exception_flow_contract"
_HOST: Final[str] = "cyc.mir.exception_unwind_host"
_RESPONSIBILITIES: Final[tuple[str, ...]] = (
    "cyc.mir.exception_unwind_target_analysis",
    "cyc.mir.exception_try_except_unwind_analysis",
    "cyc.mir.exception_unwind_traversal",
    "cyc.mir.exception_nested_try_unwind_analysis",
    "cyc.mir.exception_body_unwind_analysis",
    "cyc.mir.exception_statement_unwind_analysis",
    "cyc.mir.exception_try_finally_unwind_analysis",
    "cyc.mir.exception_unwind_call_analysis",
    "cyc.mir.exception_unwind_callable_dispatch",
    "cyc.mir.exception_raise_unwind_analysis",
)
_PUBLIC_MIXINS: Final[tuple[str, ...]] = (
    "ExceptionUnwindTargetAnalysisMixin",
    "ExceptionTryExceptUnwindAnalysisMixin",
    "ExceptionUnwindTraversalMixin",
    "ExceptionNestedTryUnwindAnalysisMixin",
    "ExceptionBodyUnwindAnalysisMixin",
    "ExceptionStatementUnwindAnalysisMixin",
    "ExceptionTryFinallyUnwindAnalysisMixin",
    "ExceptionUnwindCallAnalysisMixin",
    "ExceptionUnwindCallableDispatchMixin",
    "ExceptionRaiseUnwindAnalysisMixin",
)
_REMOVED_FRAGMENTS: Final[tuple[str, ...]] = tuple(
    f"_exception_lowering_unwind_analysis_{index:02d}.py" for index in range(2, 12)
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


class MirExceptionUnwindDependencyTests(unittest.TestCase):
    """Verify that unwind analysis roles maintain a one-way boundary with the residual exception facade."""

    def test_extracted_unwind_modules_have_no_import_scc(self) -> None:
        """Extracted contract, host, and role modules must not belong to a nontrivial SCC."""

        result = audit_compiler_dependencies(_ROOT)
        extracted = {_CONTRACT, _HOST, *_RESPONSIBILITIES}
        offenders = [
            scc.members for scc in result.sccs if extracted.intersection(scc.members)
        ]
        self.assertEqual([], offenders)

    def test_facade_composes_public_unwind_responsibilities(self) -> None:
        """The facade should directly compose all public unwind analysis roles."""

        imports = {
            (node.module, alias.name)
            for node in ast.walk(_tree(_FACADE))
            if isinstance(node, ast.ImportFrom) and node.module in _RESPONSIBILITIES
            for alias in node.names
        }
        expected = set(zip(_RESPONSIBILITIES, _PUBLIC_MIXINS, strict=True))
        self.assertEqual(expected, imports)

    def test_responsibilities_export_public_mixins_without_back_edges(self) -> None:
        """Role modules export public mixins and must not back-import the facade or private symbols."""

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
                self.assertEqual((class_name,), _exported_names(tree))
                self.assertNotIn(_FACADE, imports)
                self.assertEqual(set(), private_names)

    def test_runtime_host_is_empty_and_does_not_change_mro(self) -> None:
        """The runtime host provides no capabilities and must not enter the facade MRO."""

        capabilities = {
            name for name in ExceptionUnwindHost.__dict__ if not name.startswith("__")
        }
        responsibility_modules = tuple(
            base.__module__
            for base in ExceptionLoweringMixin.__mro__
            if base.__module__ in _RESPONSIBILITIES
        )
        self.assertEqual(set(), capabilities)
        self.assertNotIn(ExceptionUnwindHost, ExceptionLoweringMixin.__mro__)
        self.assertEqual(_RESPONSIBILITIES, responsibility_modules)

    def test_query_state_owns_static_target_stack(self) -> None:
        """A single query should explicitly hold visiting IDs and the temporary callable target stack."""

        state = ExceptionUnwindAnalysisState({1})
        self.assertEqual({1}, state.visiting_ids)
        with state.bind_clean_static_targets({}):
            self.assertEqual([{}], state.clean_static_target_stack)
        self.assertEqual([], state.clean_static_target_stack)

    def test_concrete_call_always_scopes_callable_target_bindings(self) -> None:
        """Concrete calls without callable parameters must also shadow outer static bindings."""

        source = _module_path("cyc.mir.exception_unwind_callable_dispatch").read_text(
            encoding="utf-8"
        )
        self.assertIn("with state.bind_clean_static_targets(bindings):", source)
        self.assertNotIn("if call is None or not has_callable_parameter:", source)

    def test_raise_analysis_keeps_legacy_array_context_boundary(self) -> None:
        """Raise argument analysis must not incidentally propagate array context omitted by the legacy implementation."""

        tree = _tree("cyc.mir.exception_raise_unwind_analysis")
        forbidden_keywords = {
            "clean_callable_array_names",
            "clean_callable_array_iterator_names",
        }
        forwarded_keywords = {
            keyword.arg
            for node in ast.walk(tree)
            if isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and node.func.attr
            in {
                "_expr_call_unwind_exception_names",
                "_call_unwind_exception_names_in_zero_cost_context",
            }
            for keyword in node.keywords
        }
        self.assertTrue(forbidden_keywords.isdisjoint(forwarded_keywords))

    def test_empty_query_state_is_not_replaced_by_plain_set(self) -> None:
        """An empty query state may still carry a callable frame and must not be replaced by truthiness."""

        source = _module_path("cyc.mir.exception_body_unwind_analysis").read_text(
            encoding="utf-8"
        )
        self.assertIn("visiting if visiting is not None else set()", source)
        self.assertNotIn("visiting or set()", source)

    def test_target_modules_have_no_dynamic_probes_any_or_suppression(self) -> None:
        """Target modules must not use dynamic probing, Any, or file-level type suppression."""

        forbidden_names = {"Any", "getattr", "hasattr", "setattr"}
        for module in (_CONTRACT, _HOST, *_RESPONSIBILITIES):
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
        target = {_CONTRACT, _HOST, *_RESPONSIBILITIES}
        findings = {
            finding: count
            for finding, count in result.findings.items()
            if finding.module in target
        }
        self.assertEqual({}, findings)

    def test_all_unwind_analysis_fragments_are_removed(self) -> None:
        """Public role modules should completely replace the private numbered unwind02-11 fragments."""

        mir_root = _ROOT / "cyc" / "mir"
        remaining = {path.name for path in mir_root.iterdir()}
        self.assertTrue(set(_REMOVED_FRAGMENTS).isdisjoint(remaining))


if __name__ == "__main__":
    _ = unittest.main()
