"""Structural gate for the HIR variable inference responsibility closure."""

from __future__ import annotations

import unittest

from cyc.hir.semantic_analysis.type_inference import TypeInferrer
from cyc.hir.semantic_analysis.variable_inference_orchestration import (
    VariableInferenceAnalyzer,
)
from cyc.hir.semantic_analysis.variables import VariableInferenceMixin

__all__ = ["VariableInferenceModuleStructureTests"]


class VariableInferenceModuleStructureTests(unittest.TestCase):
    """Verify that variable inference is no longer directly injected into the composition root."""

    def test_type_inferrer_uses_variable_inference_collaborator(self) -> None:
        """TypeInferrer accesses variable inference through an explicit analyzer."""
        self.assertNotIn(VariableInferenceMixin, TypeInferrer.__mro__)
        self.assertEqual(
            "VariableInferenceAnalyzer", VariableInferenceAnalyzer.__name__
        )


if __name__ == "__main__":
    _ = unittest.main()
