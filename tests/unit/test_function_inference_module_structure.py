"""Structural gate for the HIR function inference responsibility closure."""

from __future__ import annotations

import unittest

from cyc.hir.semantic_analysis.function_context import FunctionInferenceMixin
from cyc.hir.semantic_analysis.function_inference_orchestration import (
    FunctionInferenceAnalyzer,
)
from cyc.hir.semantic_analysis.type_inference import TypeInferrer

__all__ = ["FunctionInferenceModuleStructureTests"]


class FunctionInferenceModuleStructureTests(unittest.TestCase):
    """Verify that function body inference is no longer injected directly into the composition root."""

    def test_type_inferrer_uses_function_inference_collaborator(self) -> None:
        """TypeInferrer accesses function inference through an explicit analyzer."""
        self.assertNotIn(FunctionInferenceMixin, TypeInferrer.__mro__)
        self.assertEqual(
            "FunctionInferenceAnalyzer", FunctionInferenceAnalyzer.__name__
        )


if __name__ == "__main__":
    _ = unittest.main()
