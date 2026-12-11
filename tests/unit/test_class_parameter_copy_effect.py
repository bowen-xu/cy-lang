"""Verify the exception summary and caching contract for class parameter copying."""

from __future__ import annotations

import unittest
from typing import cast

from cyc.hir.nodes import HirCall, HirExprStmt, HirFunction, HirNameRef, HirParam
from cyc.mir.exception_analysis_host import ExceptionAnalysisHost
from cyc.mir.lower import MirLowerer


class ClassParameterCopyEffectTests(unittest.TestCase):
    """Unknown copy targets must propagate conservatively and be cached stably."""

    def test_unknown_hook_call_preserves_unknown_effect_and_cache(self) -> None:
        hook = HirFunction(
            "copy", body=[HirExprStmt(HirCall(HirNameRef("foreign"), []))]
        )
        param = HirParam("value")
        param.class_assign_function = hook
        function = HirFunction("consume", params=[param])
        host = cast(ExceptionAnalysisHost, cast(object, MirLowerer()))

        # Test the stable internal exception analysis contract.
        summarize = host._function_exception_effect_summary
        effect = summarize(function)

        self.assertTrue(effect.may_unwind)
        self.assertTrue(effect.thrown_types.includes_unknown)
        self.assertIs(effect, summarize(function))
        self.assertFalse(summarize(HirFunction("plain")).may_unwind)

    def test_declaration_only_hook_and_dependency_are_unknown(self) -> None:
        external = HirFunction("foreign", is_ellipsis_body=True)
        local_hook = HirFunction(
            "copy",
            body=[HirExprStmt(HirCall(HirNameRef("foreign"), [], resolved_func=external))],
        )
        for hook in (external, local_hook):
            with self.subTest(hook=hook.name):
                param = HirParam("value")
                param.class_assign_function = hook
                function = HirFunction("consume", params=[param])
                host = cast(ExceptionAnalysisHost, cast(object, MirLowerer()))
                effect = host._function_exception_effect_summary(function)
                self.assertTrue(effect.may_unwind)
                self.assertTrue(effect.thrown_types.includes_unknown)
