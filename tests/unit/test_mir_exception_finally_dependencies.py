"""Module boundary gate for MIR try/finally fast-path analysis."""

from __future__ import annotations

import ast
import unittest
from pathlib import Path
from typing import Final, cast

from cyc.mir.exception_finally_host import ExceptionFinallyHost
from cyc.mir.exception_try_finally_fast_path import (
    ExceptionTryFinallyFastPathAnalyzer,
)
from cyc.mir.exceptions import ExceptionLoweringMixin
from tools.compiler_dependency_audit import audit_compiler_dependencies

__all__: list[str] = ["MirExceptionFinallyDependencyTests"]


_ROOT: Final[Path] = Path(__file__).resolve().parents[2]
_FACADE: Final[str] = "cyc.mir.exceptions"
_ANALYZER: Final[str] = "cyc.mir.exception_try_finally_fast_path"
_HOST: Final[str] = "cyc.mir.exception_finally_host"
_CONTRACT: Final[str] = "cyc.mir.exception_finally_contract"
_OLD_FRAGMENTS: Final[tuple[str, ...]] = tuple(
    [f"_exception_lowering_finally_fast_path_{index:02d}.py" for index in range(1, 10)]
    + [f"_exception_lowering_try_fast_path_{index:02d}.py" for index in (1, 4, 5, 6, 7)]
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


class MirExceptionFinallyDependencyTests(unittest.TestCase):
    """Verify that try/finally analysis has a single explicit recursive composition root."""

    def test_public_finally_modules_have_no_import_scc(self) -> None:
        """analyzer, host, and contract must not belong to any nontrivial SCC."""

        result = audit_compiler_dependencies(_ROOT)
        target = {_ANALYZER, _HOST, _CONTRACT}
        offenders = [
            scc.members for scc in result.sccs if target.intersection(scc.members)
        ]
        self.assertEqual([], offenders)

    def test_facade_composes_only_explicit_analyzer_root(self) -> None:
        """facade should compose the explicit analyzer without directly composing finally implementation fragments."""

        tree = _tree(_FACADE)
        imported = {
            alias.name
            for node in ast.walk(tree)
            if isinstance(node, ast.ImportFrom)
            for alias in node.names
            if node.module == _ANALYZER
        }
        self.assertEqual(
            {"ExceptionTryFinallyFastPathAnalyzer"},
            imported,
        )
        direct_fragments = {
            node.module
            for node in ast.walk(tree)
            if isinstance(node, ast.ImportFrom)
            and node.module is not None
            and node.module.startswith("cyc.mir.exception_finally_")
            and node.module != "cyc.mir.exception_try_finally_unwind_analysis"
        }
        self.assertEqual(set(), direct_fragments)

    def test_analyzer_exports_public_composition_root_without_back_edge(self) -> None:
        """analyzer explicitly exports the composition root and must not reverse-import facade."""

        tree = _tree(_ANALYZER)
        imports = {
            node.module
            for node in ast.walk(tree)
            if isinstance(node, ast.ImportFrom) and node.module is not None
        }
        self.assertEqual(
            ("ExceptionTryFinallyFastPathAnalyzer",),
            _exported_names(tree),
        )
        self.assertNotIn(_FACADE, imports)

    def test_runtime_host_is_empty_and_does_not_change_mro(self) -> None:
        """Runtime host provides no capabilities and must not appear in the facade MRO."""

        capabilities = {
            name for name in ExceptionFinallyHost.__dict__ if not name.startswith("__")
        }
        self.assertEqual(set(), capabilities)
        self.assertNotIn(ExceptionFinallyHost, ExceptionLoweringMixin.__mro__)
        self.assertIn(
            ExceptionTryFinallyFastPathAnalyzer, ExceptionLoweringMixin.__mro__
        )

    def test_old_numbered_fragments_are_removed(self) -> None:
        """All 14 legacy numbered fragments in this batch must be deleted."""

        remaining = {path.name for path in (_ROOT / "cyc" / "mir").iterdir()}
        self.assertTrue(set(_OLD_FRAGMENTS).isdisjoint(remaining))

    def test_public_modules_do_not_import_private_or_facade_symbols(self) -> None:
        """Public finally boundary must not import private symbols or the exception facade."""

        for module in (_ANALYZER, _HOST, _CONTRACT):
            with self.subTest(module=module):
                tree = _tree(module)
                modules = {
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
                self.assertNotIn(_FACADE, modules)
                self.assertEqual(set(), private_names)

    def test_contract_and_host_export_only_public_names(self) -> None:
        """contract and runtime host must explicitly declare narrow public surfaces."""

        self.assertEqual(
            ("ExceptionFinallyAnalysisState",),
            _exported_names(_tree(_CONTRACT)),
        )
        self.assertEqual(
            ("ExceptionFinallyHost",),
            _exported_names(_tree(_HOST)),
        )


if __name__ == "__main__":
    _ = unittest.main()
