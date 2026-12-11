"""Structural gates for HIR statement inference responsibility closure."""

from __future__ import annotations

import unittest

from cyc.hir.semantic_analysis.statement_inference_orchestration import (
    StatementInferenceAnalyzer,
)
from cyc.hir.semantic_analysis.statements import StatementInferenceMixin
from cyc.hir.semantic_analysis.type_inference import TypeInferrer

__all__ = ["StatementInferenceModuleStructureTests"]


class StatementInferenceModuleStructureTests(unittest.TestCase):
    """Verify that statement inference is no longer injected directly into the composition root."""

    def test_type_inferrer_uses_statement_inference_collaborator(self) -> None:
        """TypeInferrer accesses statement inference through an explicit analyzer."""
        self.assertNotIn(StatementInferenceMixin, TypeInferrer.__mro__)
        self.assertEqual(
            "StatementInferenceAnalyzer", StatementInferenceAnalyzer.__name__
        )


if __name__ == "__main__":
    _ = unittest.main()
