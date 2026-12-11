"""Migration adaptation tests for MIR exception effect summary."""

from __future__ import annotations

import unittest

from cyc.hir.exception_effects import (
    CatchExitEffect,
    CleanupEffect,
    ExceptionEffectReason,
    PayloadBorrowEffect,
)
from cyc.hir.nodes import (
    HirBreak,
    HirCall,
    HirExprStmt,
    HirFuncType,
    HirFunction,
    HirNameRef,
    HirReturn,
    HirWhile,
)
from cyc.mir.lower import MirLowerer


class MirExceptionEffectSummaryTests(unittest.TestCase):
    """Verify that MIR no-unwind decisions read only structured summaries."""

    def test_empty_function_has_no_unwind_effect(self) -> None:
        lowerer = MirLowerer()
        function = HirFunction("empty")

        summary = lowerer._function_exception_effect_summary(function)

        self.assertFalse(summary.may_unwind)
        self.assertIs(
            summary,
            lowerer._function_exception_effect_summary(function),
        )

    def test_unsupported_boundary_has_structured_reason(self) -> None:
        lowerer = MirLowerer()
        function = HirFunction("legacy_target")
        lowerer._legacy_callable_storage_target_names = {"legacy_target"}

        summary = lowerer._function_exception_effect_summary(function)

        self.assertTrue(summary.may_unwind)
        self.assertIn(
            ExceptionEffectReason.UNSUPPORTED_EXCEPTION_ABI,
            summary.reasons,
        )

    def test_recursive_leaf_function_is_no_unwind(self) -> None:
        function = HirFunction("recursive")
        call = HirCall(HirNameRef("recursive"), [], resolved_func=function)
        function.body = [HirExprStmt(call)]

        summary = MirLowerer()._function_exception_effect_summary(function)

        self.assertFalse(summary.may_unwind)

    def test_builtin_call_requires_region_without_adding_thrown_type(self) -> None:
        function = HirFunction(
            "uses_len",
            body=[HirReturn(HirCall(HirNameRef("len"), [HirNameRef("items")]))],
        )

        summary = MirLowerer()._function_exception_effect_summary(function)

        self.assertTrue(summary.may_unwind)
        self.assertFalse(summary.thrown_types.may_unwind)
        self.assertIn(
            ExceptionEffectReason.CONSERVATIVE_UNWIND_BOUNDARY,
            summary.reasons,
        )

    def test_thrown_names_are_projected_through_structured_type_set(self) -> None:
        lowerer = MirLowerer()
        summary = lowerer._summary_from_thrown_names(
            {"TypeError", "ValueError"}
        )

        self.assertTrue(summary.may_unwind)
        self.assertEqual(
            {"TypeError", "ValueError"},
            lowerer._legacy_thrown_names_from_summary(summary),
        )

    def test_unknown_thrown_names_remain_explicit(self) -> None:
        lowerer = MirLowerer()
        summary = lowerer._summary_from_thrown_names(None)

        self.assertTrue(summary.thrown_types.includes_unknown)
        self.assertIsNone(lowerer._legacy_thrown_names_from_summary(summary))

    def test_function_summary_uses_structural_control_flow_effects(self) -> None:
        function = HirFunction(
            "control_flow",
            body=[
                HirWhile(HirNameRef("condition"), [HirBreak()]),
                HirReturn(),
            ],
        )

        summary = MirLowerer()._function_exception_effect_summary(function)

        self.assertEqual(
            frozenset({CatchExitEffect.RETURN}),
            summary.catch_exit_effects,
        )

    def test_cleanup_hazard_has_structured_effect_and_reason(self) -> None:
        class HazardLowerer(MirLowerer):
            def _stmt_has_unwind_call_with_cleanup_temporary(
                self,
                statement,
                current_func,
                visiting,
            ) -> bool:
                return True

        summary = HazardLowerer()._statement_cleanup_effect_summary(
            HirReturn(),
            HirFunction("current"),
            set(),
        )

        self.assertIn(CleanupEffect.TEMPORARY, summary.cleanup_effects)
        self.assertIn(
            ExceptionEffectReason.CLEANUP_MAY_UNWIND,
            summary.reasons,
        )
        self.assertIn(CatchExitEffect.RETURN, summary.catch_exit_effects)

    def test_payload_escape_has_structured_effect_and_reason(self) -> None:
        summary = MirLowerer()._payload_borrow_effect_summary(escapes=True)

        self.assertFalse(summary.may_unwind)
        self.assertIn(
            PayloadBorrowEffect.ESCAPE,
            summary.payload_borrow_effects,
        )
        self.assertIn(
            ExceptionEffectReason.PAYLOAD_ESCAPE,
            summary.reasons,
        )

    def test_unresolved_call_has_dynamic_boundary_effect(self) -> None:
        callee = HirNameRef("callback")
        callee.resolved_type = HirFuncType()
        statement = HirExprStmt(HirCall(callee, []))

        summary = MirLowerer()._statement_dynamic_call_effect_summary(
            statement
        )

        self.assertTrue(summary.dynamic_call_boundary)
        self.assertIn(
            ExceptionEffectReason.DYNAMIC_CALL_BOUNDARY,
            summary.reasons,
        )


if __name__ == "__main__":
    unittest.main()
