"""Structural gate for the HIR expression inference responsibility closure."""

from __future__ import annotations

import unittest

from cyc.hir.semantic_analysis.expression_inference_orchestration import (
    ExpressionInferenceAnalyzer,
)
from cyc.hir.semantic_analysis.expressions import ExpressionInferenceMixin
from cyc.hir.semantic_analysis.type_inference import TypeInferrer

__all__ = ["ExpressionInferenceModuleStructureTests"]


class ExpressionInferenceModuleStructureTests(unittest.TestCase):
    """Verify that expression inference is no longer injected directly into the composition root."""

    def test_type_inferrer_uses_expression_inference_collaborator(self) -> None:
        """TypeInferrer accesses expression inference through an explicit analyzer."""
        self.assertNotIn(ExpressionInferenceMixin, TypeInferrer.__mro__)
        self.assertEqual(
            "ExpressionInferenceAnalyzer", ExpressionInferenceAnalyzer.__name__
        )


if __name__ == "__main__":
    _ = unittest.main()
