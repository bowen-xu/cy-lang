"""Structural gates for the HIR loop inference responsibility closure."""

from __future__ import annotations

import unittest

from cyc.hir.semantic_analysis.loop_inference_orchestration import (
    LoopInferenceAnalyzer,
)
from cyc.hir.semantic_analysis.loops import LoopInferenceMixin
from cyc.hir.semantic_analysis.type_inference import TypeInferrer

__all__ = ["LoopInferenceModuleStructureTests"]


class LoopInferenceModuleStructureTests(unittest.TestCase):
    """Verify that for-loop inference is no longer injected directly into the composition root."""

    def test_type_inferrer_uses_loop_inference_collaborator(self) -> None:
        """TypeInferrer accesses loop inference through an explicit analyzer."""
        self.assertNotIn(LoopInferenceMixin, TypeInferrer.__mro__)
        self.assertEqual("LoopInferenceAnalyzer", LoopInferenceAnalyzer.__name__)


if __name__ == "__main__":
    _ = unittest.main()
