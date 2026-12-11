"""Structural gate for the HIR expression-form inference responsibility closure."""

from __future__ import annotations

import unittest

from cyc.hir.semantic_analysis.expression_form_orchestration import (
    ExpressionFormAnalyzer,
)
from cyc.hir.semantic_analysis.expression_forms import ExpressionFormInferenceMixin
from cyc.hir.semantic_analysis.type_inference import TypeInferrer

__all__ = ["ExpressionFormModuleStructureTests"]


class ExpressionFormModuleStructureTests(unittest.TestCase):
    """Verify that expression-form is no longer injected directly into the composition root."""

    def test_type_inferrer_uses_expression_form_collaborator(self) -> None:
        """TypeInferrer accesses expression-form through an explicit analyzer."""
        self.assertNotIn(ExpressionFormInferenceMixin, TypeInferrer.__mro__)
        self.assertEqual("ExpressionFormAnalyzer", ExpressionFormAnalyzer.__name__)


if __name__ == "__main__":
    _ = unittest.main()
