"""结构化 HIR exception effect 组合规则测试。"""

from __future__ import annotations

import unittest

from cyc.hir.exception_effects import (
    CatchExitEffect,
    ExceptionEffectReason,
    ExceptionEffectSummary,
)
from cyc.hir.nodes import HirPass


class ExceptionEffectSummaryTests(unittest.TestCase):
    """验证 effect 组合的 fail-closed 与控制流语义。"""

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


if __name__ == "__main__":
    unittest.main()
