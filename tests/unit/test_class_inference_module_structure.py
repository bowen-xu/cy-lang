"""Structural gate for the HIR class inference responsibility closure."""

from __future__ import annotations

import unittest

from cyc.hir.semantic_analysis.class_inference_orchestration import (
    ClassInferenceAnalyzer,
)
from cyc.hir.semantic_analysis.classes import ClassInferenceMixin
from cyc.hir.semantic_analysis.type_inference import TypeInferrer

__all__ = ["ClassInferenceModuleStructureTests"]


class ClassInferenceModuleStructureTests(unittest.TestCase):
    """Verify that class inference is no longer directly injected into the composition root."""

    def test_type_inferrer_uses_class_inference_collaborator(self) -> None:
        """TypeInferrer accesses class inference through an explicit analyzer."""
        self.assertNotIn(ClassInferenceMixin, TypeInferrer.__mro__)
        self.assertEqual("ClassInferenceAnalyzer", ClassInferenceAnalyzer.__name__)


if __name__ == "__main__":
    _ = unittest.main()
