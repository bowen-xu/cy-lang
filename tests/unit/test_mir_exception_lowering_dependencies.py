"""Module boundary gate for MIR raise and zero-cost cleanup lowering."""

from __future__ import annotations

import ast
import unittest
from pathlib import Path
from typing import Final, cast

from cyc.mir.exception_lowering_host import ExceptionLoweringHost
from cyc.mir.exception_lowering_state import ExceptionLoweringStateMixin
from cyc.mir.exceptions import ExceptionLoweringMixin
from tools.compiler_dependency_audit import audit_compiler_dependencies
from tools.python_coding_standard_audit import audit_python_coding_standard

__all__: list[str] = ["MirExceptionLoweringDependencyTests"]


_ROOT: Final[Path] = Path(__file__).resolve().parents[2]
_FACADE: Final[str] = "cyc.mir.exceptions"
_CONTRACT: Final[str] = "cyc.mir.exception_lowering_contract"
_STATE: Final[str] = "cyc.mir.exception_lowering_state"
_HOST: Final[str] = "cyc.mir.exception_lowering_host"
_FINALLY_ANALYZER: Final[str] = "cyc.mir.exception_try_finally_fast_path"
_RESPONSIBILITIES: Final[tuple[str, ...]] = (
    "cyc.mir.exception_raise_dispatch",
    "cyc.mir.exception_raise_zero_cost_support",
    "cyc.mir.exception_raise_callable_context",
    "cyc.mir.exception_raise_object_construction",
    "cyc.mir.exception_raise_constructor_cleanup",
    "cyc.mir.exception_try_catch_lowering",
    "cyc.mir.exception_reraise_transfer",
    "cyc.mir.exception_catch_payload_cleanup",
    "cyc.mir.exception_payload_cleanup",
)
_PUBLIC_MIXINS: Final[tuple[str, ...]] = (
    "ExceptionRaiseDispatchMixin",
    "ExceptionRaiseZeroCostSupportMixin",
    "ExceptionRaiseCallableContextMixin",
    "ExceptionRaiseObjectConstructionMixin",
    "ExceptionRaiseConstructorCleanupMixin",
    "ExceptionTryCatchLoweringMixin",
    "ExceptionReraiseTransferMixin",
    "ExceptionCatchPayloadCleanupMixin",
    "ExceptionPayloadCleanupMixin",
)
_REMOVED_FRAGMENTS: Final[tuple[str, ...]] = (
    *(
        f"_exception_lowering_raise_construction_{index:02d}.py"
        for index in range(1, 6)
    ),
    *(
        f"_exception_lowering_zero_cost_lowering_{index:02d}.py"
        for index in range(1, 7)
    ),
)


def _module_path(module: str) -> Path:
    """Convert a module name to its Python file path in the repository."""

    return _ROOT.joinpath(*module.split(".")).with_suffix(".py")


def _tree(module: str) -> ast.Module:
    """Parse the abstract syntax tree of the target module."""

    path = _module_path(module)
    return ast.parse(path.read_text(encoding="utf-8"), filename=str(path))


def _exported_names(tree: ast.Module) -> tuple[str, ...]:
    """Read the module's statically declared ``__all__``."""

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


class MirExceptionLoweringDependencyTests(unittest.TestCase):
    """Verify that raise/cleanup responsibilities and state maintain a one-way boundary with facade."""

    def test_exception_lowering_family_has_no_import_scc(self) -> None:
        """Extracted contract, state, host, and responsibility modules must not belong to any nontrivial SCC."""

        result = audit_compiler_dependencies(_ROOT)
        family = {_CONTRACT, _STATE, _HOST, *_RESPONSIBILITIES}
        offenders = [
            scc.members for scc in result.sccs if family.intersection(scc.members)
        ]
        self.assertEqual([], offenders)

    def test_facade_composes_public_responsibilities_and_state_owner(self) -> None:
        """facade should directly compose public responsibilities and the single runtime state owner."""

        tree = _tree(_FACADE)
        imports = {
            (node.module, alias.name)
            for node in ast.walk(tree)
            if isinstance(node, ast.ImportFrom)
            and node.module in {*_RESPONSIBILITIES, _STATE}
            for alias in node.names
        }
        expected = {
            *zip(_RESPONSIBILITIES, _PUBLIC_MIXINS, strict=True),
            (_STATE, "ExceptionLoweringStateMixin"),
        }
        self.assertEqual(expected, imports)

    def test_finally_analyzer_composes_cleanup_responsibilities(self) -> None:
        """finally analyzer should own the composition root for cleanup lowering."""

        tree = _tree(_FINALLY_ANALYZER)
        imported = {
            alias.name
            for node in ast.walk(tree)
            if isinstance(node, ast.ImportFrom)
            and node.module
            in {
                "cyc.mir.exception_finally_cleanup_lowering",
                "cyc.mir.exception_finally_cleanup_regions",
            }
            for alias in node.names
        }
        self.assertEqual(
            {
                "ExceptionFinallyCleanupLoweringMixin",
                "ExceptionFinallyCleanupRegionsMixin",
            },
            imported,
        )

    def test_responsibilities_export_public_mixins_without_back_edges(self) -> None:
        """Responsibility modules export public mixins without reverse-importing facade or private symbols."""

        for module, class_name in zip(_RESPONSIBILITIES, _PUBLIC_MIXINS, strict=True):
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
        """Runtime host must not provide capabilities or appear in the facade MRO."""

        capabilities = {
            name for name in ExceptionLoweringHost.__dict__ if not name.startswith("__")
        }
        self.assertEqual(set(), capabilities)
        self.assertNotIn(ExceptionLoweringHost, ExceptionLoweringMixin.__mro__)
        self.assertIn(ExceptionLoweringStateMixin, ExceptionLoweringMixin.__mro__)

    def test_target_modules_have_no_dynamic_probes_any_or_suppression(self) -> None:
        """Target modules must not use dynamic probing, Any, or file-level type suppressions."""

        forbidden_names = {"Any", "getattr", "hasattr", "setattr"}
        for module in (_CONTRACT, _STATE, _HOST, *_RESPONSIBILITIES):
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
        target = {_CONTRACT, _STATE, _HOST, *_RESPONSIBILITIES}
        findings = {
            finding: count
            for finding, count in result.findings.items()
            if finding.module in target
        }
        self.assertEqual({}, findings)

    def test_private_numbered_fragments_are_removed(self) -> None:
        """Public responsibility modules should completely replace the 11 private numbered fragments."""

        remaining = {path.name for path in (_ROOT / "cyc" / "mir").iterdir()}
        self.assertTrue(set(_REMOVED_FRAGMENTS).isdisjoint(remaining))


if __name__ == "__main__":
    _ = unittest.main()
