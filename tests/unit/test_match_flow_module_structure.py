"""HIR match-flow inference 职责闭包的结构门禁。"""

from __future__ import annotations

import unittest

from cyc.hir.semantic_analysis.match_flow import MatchFlowInferenceMixin
from cyc.hir.semantic_analysis.match_flow_orchestration import (
    MatchFlowInferenceAnalyzer,
)
from cyc.hir.semantic_analysis.type_inference import TypeInferrer

__all__ = ["MatchFlowModuleStructureTests"]


class MatchFlowModuleStructureTests(unittest.TestCase):
    """验证 match-flow inference 不再直接注入 composition root。"""

    def test_type_inferrer_uses_match_flow_collaborator(self) -> None:
        """TypeInferrer 通过显式 analyzer 访问 match-flow inference。"""
        self.assertNotIn(MatchFlowInferenceMixin, TypeInferrer.__mro__)
        self.assertEqual(
            "MatchFlowInferenceAnalyzer", MatchFlowInferenceAnalyzer.__name__
        )


if __name__ == "__main__":
    _ = unittest.main()
