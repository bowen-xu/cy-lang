"""Verify that the destructor policy gate checks cleanup along actual unwind control flow."""

from __future__ import annotations

import unittest

# Verify internal gate control-flow analysis directly to avoid depending on full gate execution time.
from tools.compiler_gate_steps.destructor_policy_workspace_08 import (
    _unwind_cleanup_ir,  # pyright: ignore[reportPrivateUsage]
)


class DestructorCleanupGateTests(unittest.TestCase):
    """Normal-path destruction cannot substitute for exception-path checks."""

    def test_unwind_reaches_guarded_cleanup_but_not_normal_path(self) -> None:
        function_ir = """
entry:
  invoke void @"fail"()
      to label %"normal" unwind label %"cleanup"
normal:
  invoke void @"Box____del__"(ptr %box)
      to label %"end" unwind label %"outer"
cleanup:                                  ; preds = %entry
  %lp = landingpad {ptr, i32} cleanup
  br i1 %initialized, label %"destroy", label %"rethrow"
destroy:                                  ; preds = %cleanup
  call void @"Box____del__"(ptr %box)
  br label %"rethrow"
rethrow:
  invoke void @"cy_rethrow"(ptr %exception)
      to label %"end" unwind label %"outer"
outer:
  ret void
end:
  ret void
"""
        cleanup_ir = _unwind_cleanup_ir(function_ir)
        self.assertIn("landingpad", cleanup_ir)
        self.assertIn('call void @"Box____del__"', cleanup_ir)
        self.assertNotIn('invoke void @"Box____del__"', cleanup_ir)
        self.assertNotIn("ret void", cleanup_ir)

    def test_missing_exception_edge_does_not_pass(self) -> None:
        self.assertEqual(_unwind_cleanup_ir('call void @"fail"()'), "")
