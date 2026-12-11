"""Tests for structured HIR exception effect composition rules."""

from __future__ import annotations

import unittest

from cyc.hir.exception_effects import (
    CatchExitEffect,
    ExceptionEffectReason,
    ExceptionEffectSummary,
)
from cyc.hir.exception_effect_analysis import HirExceptionEffectAnalyzer
from cyc.hir.nodes import (
    HirBreak,
    HirCall,
    HirExprStmt,
    HirExpression,
    HirLiteral,
    HirNameRef,
    HirPass,
    HirReturn,
    HirTry,
    HirWhile,
)


class ExceptionEffectSummaryTests(unittest.TestCase):
    """Verify fail-closed and control-flow semantics of effect composition."""

    def test_unknown_node_is_never_treated_as_no_unwind(self) -> None:
        summary = ExceptionEffectSummary.unknown_node(HirPass())

        self.assertTrue(summary.may_unwind)
        self.assertTrue(summary.thrown_types.includes_unknown)
        self.assertEqual(frozenset({"HirPass"}), summary.unknown_node_types)
        self.assertIn(ExceptionEffectReason.UNKNOWN_HIR_NODE, summary.reasons)

    def test_loop_consumes_only_local_break_and_continue(self) -> None:
        summary = ExceptionEffectSummary.sequence(
            ExceptionEffectSummary.exit(CatchExitEffect.BREAK),
            ExceptionEffectSummary.exit(CatchExitEffect.CONTINUE),
            ExceptionEffectSummary.exit(CatchExitEffect.RETURN),
        ).within_loop()

        self.assertEqual(
            frozenset({CatchExitEffect.RETURN}),
            summary.catch_exit_effects,
        )

    def test_rethrow_is_an_unknown_unwind_and_control_flow_exit(self) -> None:
        summary = ExceptionEffectSummary.exit(CatchExitEffect.RETHROW)

        self.assertTrue(summary.may_unwind)
        self.assertTrue(summary.thrown_types.includes_unknown)
        self.assertEqual(
            frozenset({CatchExitEffect.RETHROW}),
            summary.catch_exit_effects,
        )

    def test_try_region_removes_caught_types_and_keeps_handler_throws(self) -> None:
        summary = ExceptionEffectSummary.try_region(
            ExceptionEffectSummary.join(
                ExceptionEffectSummary.throwing("ValueError"),
                ExceptionEffectSummary.throwing("TypeError"),
            ),
            [ExceptionEffectSummary.throwing("HandlerError")],
            ExceptionEffectSummary.no_effect(),
            caught_names={"ValueError"},
        )

        self.assertTrue(summary.may_unwind)
        self.assertEqual(
            frozenset({"TypeError", "HandlerError"}),
            summary.thrown_types.known,
        )

    def test_catch_all_consumes_unknown_body_throw(self) -> None:
        summary = ExceptionEffectSummary.try_region(
            ExceptionEffectSummary.dynamic_call(),
            [ExceptionEffectSummary.no_effect()],
            ExceptionEffectSummary.no_effect(),
            catches_all=True,
        )

        self.assertFalse(summary.may_unwind)
        self.assertFalse(summary.thrown_types.includes_unknown)
        self.assertTrue(summary.dynamic_call_boundary)


class HirExceptionEffectAnalyzerTests(unittest.TestCase):
    """Verify that all structural rules use a unified composition entry point."""

    def test_nested_try_catches_dynamic_call_but_keeps_return_exit(self) -> None:
        call = HirCall(HirNameRef("dynamic"), [])
        statement = HirTry(
            body=[HirExprStmt(call)],
            except_clauses=[("Exception", None, [HirReturn(HirLiteral(1))])],
        )

        summary = HirExceptionEffectAnalyzer().analyze_statement(statement)

        self.assertFalse(summary.may_unwind)
        self.assertTrue(summary.dynamic_call_boundary)
        self.assertIn(CatchExitEffect.RETURN, summary.catch_exit_effects)

    def test_loop_consumes_break_from_nested_body(self) -> None:
        loop = HirWhile(HirLiteral(True, "bool"), [HirBreak()])

        summary = HirExceptionEffectAnalyzer().analyze_statement(loop)

        self.assertFalse(summary.may_unwind)
        self.assertFalse(summary.catch_exit_effects)

    def test_unknown_expression_subclass_is_rejected(self) -> None:
        class UnknownExpression(HirExpression):
            pass

        summary = HirExceptionEffectAnalyzer().analyze_expression(
            UnknownExpression()
        )

        self.assertTrue(summary.may_unwind)
        self.assertEqual(
            frozenset({"UnknownExpression"}), summary.unknown_node_types
        )


if __name__ == "__main__":
    unittest.main()
