"""Module boundary gate for the MIR exception try callable-context slice."""

from __future__ import annotations

import ast
import unittest
from pathlib import Path
from typing import Final, cast

from cyc.mir.exception_flow_host import ExceptionFlowHost
from cyc.mir.exceptions import ExceptionLoweringMixin
from tools.compiler_dependency_audit import audit_compiler_dependencies
from tools.python_coding_standard_audit import audit_python_coding_standard

__all__: list[str] = ["MirExceptionFlowDependencyTests"]


_ROOT: Final[Path] = Path(__file__).resolve().parents[2]
_FACADE: Final[str] = "cyc.mir.exceptions"
_HOST: Final[str] = "cyc.mir.exception_flow_host"
_RESPONSIBILITY: Final[str] = "cyc.mir.exception_try_callable_context"
_PUBLIC_MIXIN: Final[str] = "ExceptionTryCallableContextMixin"
_RETAINED_FRAGMENT: Final[str] = "cyc.mir.exception_try_orchestration"
_REMOVED_FRAGMENTS: Final[tuple[str, ...]] = (
    "_exception_lowering_try_fast_path_01.py",
    "_exception_lowering_try_fast_path_02.py",
    "_exception_lowering_try_fast_path_03.py",
)
_MOVED_METHODS: Final[frozenset[str]] = frozenset(
    {
        "_update_try_callable_context_for_stmt",
        "_update_try_callable_loop_context",
    }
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


class MirExceptionFlowDependencyTests(unittest.TestCase):
    """Verify that try callable-context analysis maintains a one-way boundary with the remaining facade."""

    def test_extracted_flow_modules_have_no_import_scc(self) -> None:
        """Extracted host and responsibility modules must not belong to any nontrivial SCC."""

        result = audit_compiler_dependencies(_ROOT)
        extracted = {_HOST, _RESPONSIBILITY}
        offenders = [
            scc.members for scc in result.sccs if extracted.intersection(scc.members)
        ]
        self.assertEqual([], offenders)

    def test_facade_composes_public_flow_responsibility(self) -> None:
        """facade should directly compose the public try callable-context responsibilities."""

        imports = {
            (node.module, alias.name)
            for node in ast.walk(_tree(_FACADE))
            if isinstance(node, ast.ImportFrom) and node.module == _RESPONSIBILITY
            for alias in node.names
        }
        self.assertEqual({(_RESPONSIBILITY, _PUBLIC_MIXIN)}, imports)

    def test_responsibility_exports_public_mixin_without_back_edge(self) -> None:
        """Responsibility modules export public mixins without reverse-importing facade or private symbols."""

        tree = _tree(_RESPONSIBILITY)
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
        self.assertEqual((_PUBLIC_MIXIN,), _exported_names(tree))
        self.assertNotIn(_FACADE, imports)
        self.assertEqual(set(), private_names)

    def test_runtime_host_is_empty_and_does_not_change_mro(self) -> None:
        """Runtime host provides no capabilities and must not appear in the facade MRO."""

        capabilities = {
            name for name in ExceptionFlowHost.__dict__ if not name.startswith("__")
        }
        responsibility_modules = tuple(
            base.__module__
            for base in ExceptionLoweringMixin.__mro__
            if base.__module__ == _RESPONSIBILITY
        )
        self.assertEqual(set(), capabilities)
        self.assertNotIn(ExceptionFlowHost, ExceptionLoweringMixin.__mro__)
        self.assertEqual((_RESPONSIBILITY,), responsibility_modules)

    def test_target_modules_have_no_dynamic_probes_any_or_suppression(self) -> None:
        """Target modules must not use dynamic probing, Any, or file-level type suppressions."""

        forbidden_names = {"Any", "getattr", "hasattr", "setattr"}
        for module in (_HOST, _RESPONSIBILITY):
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
        target = {_HOST, _RESPONSIBILITY}
        findings = {
            finding: count
            for finding, count in result.findings.items()
            if finding.module in target
        }
        self.assertEqual({}, findings)

    def test_only_requested_try_fragments_and_methods_are_extracted(self) -> None:
        """Remove legacy try01/02/03 while keeping only lowering orchestration responsibilities in the public module."""

        mir_root = _ROOT / "cyc" / "mir"
        remaining = tuple(path.name for path in mir_root.iterdir())
        retained_methods = {
            node.name
            for node in ast.walk(_tree(_RETAINED_FRAGMENT))
            if isinstance(node, ast.FunctionDef)
        }
        self.assertTrue(set(_REMOVED_FRAGMENTS).isdisjoint(remaining))
        self.assertIn("_lower_try", retained_methods)
        self.assertTrue(_MOVED_METHODS.isdisjoint(retained_methods))


if __name__ == "__main__":
    _ = unittest.main()
