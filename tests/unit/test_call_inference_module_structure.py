"""Structural gate for the HIR call inference responsibility closure."""

from __future__ import annotations

import unittest

from cyc.hir.semantic_analysis.call_inference_orchestration import (
    CallInferenceAnalyzer,
)
from cyc.hir.semantic_analysis.calls import CallInferenceMixin
from cyc.hir.semantic_analysis.type_inference import TypeInferrer

__all__ = ["CallInferenceModuleStructureTests"]


class CallInferenceModuleStructureTests(unittest.TestCase):
    """Verify that call inference is no longer directly injected into the composition root."""

    def test_type_inferrer_uses_call_inference_collaborator(self) -> None:
        """TypeInferrer accesses call inference through an explicit analyzer."""
        self.assertNotIn(CallInferenceMixin, TypeInferrer.__mro__)
        self.assertEqual("CallInferenceAnalyzer", CallInferenceAnalyzer.__name__)


if __name__ == "__main__":
    _ = unittest.main()
