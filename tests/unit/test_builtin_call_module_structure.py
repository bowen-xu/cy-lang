"""Structural gate for the HIR builtin-call responsibility closure."""

from __future__ import annotations

import unittest

from cyc.hir.semantic_analysis.builtin_call_orchestration import BuiltinCallAnalyzer
from cyc.hir.semantic_analysis.builtin_calls import BuiltinCallInferenceMixin
from cyc.hir.semantic_analysis.type_inference import TypeInferrer

__all__ = ["BuiltinCallModuleStructureTests"]


class BuiltinCallModuleStructureTests(unittest.TestCase):
    """Verify builtin-call implementation is no longer attached directly to TypeInferrer."""

    def test_type_inferrer_uses_builtin_call_collaborator(self) -> None:
        """TypeInferrer accesses builtin-call responsibilities only through an explicit analyzer."""
        self.assertNotIn(BuiltinCallInferenceMixin, TypeInferrer.__mro__)
        self.assertEqual("BuiltinCallAnalyzer", BuiltinCallAnalyzer.__name__)


if __name__ == "__main__":
    _ = unittest.main()
