"""Tests for TypeFlow closure free-name analysis."""

from __future__ import annotations

import ast
import unittest
from dataclasses import dataclass
from pathlib import Path

from typeflow.capture_ref_analysis import local_ref_targets_created_by_capture
from typeflow.free_name_analysis import (
    bound_names_after_statement,
    free_names_in_statements,
)
from typeflow.functions import FunctionParam
from typeflow.model import (
    Assign,
    Call,
    ExprStmt,
    GlobalDecl,
    LambdaExpr,
    Literal,
    LocalFunctionExpr,
    Name,
    NonlocalDecl,
    RefOf,
    Return,
    VarDecl,
)


@dataclass(frozen=True)
class _CaptureBinding:
    scope: str


@dataclass(frozen=True)
class _CaptureEnvironment:
    bindings: dict[str, _CaptureBinding]

    def lookup(self, name: str) -> _CaptureBinding | None:
        return self.bindings.get(name)


class FreeNameAnalysisTests(unittest.TestCase):
    """Verify that closure captures include only genuine outer dependencies."""

    def test_respects_sequential_bindings_and_declarations(self) -> None:
        statements = (
            GlobalDecl(("module_value",)),
            NonlocalDecl(("outer_slot",)),
            VarDecl("local_value", initializer=Name("initializer_value")),
            Assign("local_value", Name("next_value")),
            Return(
                Call(
                    "combine",
                    args=(Name("local_value"), Name("outer_slot"), Name("module_value")),
                    kwargs=(("extra", Name("keyword_value")),),
                )
            ),
        )

        captures = free_names_in_statements(statements)

        self.assertEqual(
            frozenset({"initializer_value", "keyword_value", "next_value", "outer_slot"}),
            captures,
        )

    def test_nested_closure_parameters_shadow_outer_names(self) -> None:
        parameter = FunctionParam("item")
        nested_lambda = LambdaExpr(
            params=(parameter,),
            body=(Return(Call("consume", args=(Name("item"), Name("outer_value")))),),
        )
        local_function = LocalFunctionExpr(
            name="helper",
            params=(parameter,),
            body=(Return(Call("consume", args=(Name("item"), Name("other_outer")))),),
        )

        captures = free_names_in_statements(
            (
                ExprStmt(nested_lambda),
                ExprStmt(local_function),
                Return(Literal(None)),
            )
        )

        self.assertEqual(frozenset({"other_outer", "outer_value"}), captures)

    def test_reports_names_bound_by_statement(self) -> None:
        statement = VarDecl("local_value", initializer=Literal(1))

        self.assertEqual(frozenset({"local_value"}), bound_names_after_statement(statement))

    def test_analysis_is_not_exposed_as_engine_mixin_capabilities(self) -> None:
        root = Path(__file__).resolve().parents[2]
        forbidden_methods = {
            "_free_names_in_assignment_target",
            "_free_names_in_call_parts",
            "_free_names_in_expr",
            "_free_names_in_for_target",
            "_free_names_in_match_patterns",
            "_free_names_in_stmt",
            "_free_names_in_stmts",
        }
        discovered_methods: set[str] = set()
        for path in (root / "typeflow").glob("_engine_*_part_*.py"):
            tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
            discovered_methods.update(
                node.name
                for node in ast.walk(tree)
                if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef)
            )
        self.assertTrue(forbidden_methods.isdisjoint(discovered_methods))

        analysis_source = (root / "typeflow/free_name_analysis.py").read_text(encoding="utf-8")
        self.assertNotIn("typeflow.engine", analysis_source)
        self.assertNotIn("_engine_", analysis_source)

    def test_capture_ref_analysis_respects_scope_boundaries(self) -> None:
        env = _CaptureEnvironment(
            {
                "outer": _CaptureBinding(scope="local"),
                "module_value": _CaptureBinding(scope="global"),
            }
        )
        nested = LambdaExpr(
            params=(FunctionParam("shadowed"),),
            body=(
                ExprStmt(RefOf(Name("outer"))),
                ExprStmt(RefOf(Name("shadowed"))),
            ),
        )
        statements = (
            GlobalDecl(("module_value",)),
            ExprStmt(RefOf(Name("outer"))),
            ExprStmt(RefOf(Name("module_value"))),
            ExprStmt(nested),
        )

        targets = local_ref_targets_created_by_capture(
            statements,
            frozenset({"module_value", "outer", "shadowed"}),
            env.lookup,
        )

        self.assertEqual(frozenset({"outer"}), targets)

    def test_capture_ref_analysis_is_not_an_engine_part(self) -> None:
        root = Path(__file__).resolve().parents[2]
        self.assertFalse((root / "typeflow/_engine_bindings_part_10.py").exists())
        source = (root / "typeflow/capture_ref_analysis.py").read_text(encoding="utf-8")
        self.assertNotIn("typeflow.engine", source)
        self.assertNotIn("_engine_", source)


if __name__ == "__main__":
    _ = unittest.main()
