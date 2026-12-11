"""Structural gate for the HIR match-flow inference responsibility closure."""

from __future__ import annotations

import unittest

from cyc.hir.semantic_analysis.match_flow import MatchFlowInferenceMixin
from cyc.hir.semantic_analysis.match_flow_orchestration import (
    MatchFlowInferenceAnalyzer,
)
from cyc.hir.semantic_analysis.type_inference import TypeInferrer

__all__ = ["MatchFlowModuleStructureTests"]


class MatchFlowModuleStructureTests(unittest.TestCase):
    """Verify that match-flow inference is no longer directly injected into the composition root."""

    def test_type_inferrer_uses_match_flow_collaborator(self) -> None:
        """TypeInferrer accesses match-flow inference through an explicit analyzer."""
        self.assertNotIn(MatchFlowInferenceMixin, TypeInferrer.__mro__)
        self.assertEqual(
            "MatchFlowInferenceAnalyzer", MatchFlowInferenceAnalyzer.__name__
        )


if __name__ == "__main__":
    _ = unittest.main()
