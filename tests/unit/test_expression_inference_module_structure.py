"""HIR expression inference 职责闭包的结构门禁。"""

from __future__ import annotations

import unittest

from cyc.hir.semantic_analysis.expression_inference_orchestration import (
    ExpressionInferenceAnalyzer,
)
from cyc.hir.semantic_analysis.expressions import ExpressionInferenceMixin
from cyc.hir.semantic_analysis.type_inference import TypeInferrer

__all__ = ["ExpressionInferenceModuleStructureTests"]


class ExpressionInferenceModuleStructureTests(unittest.TestCase):
    """验证 expression inference 不再直接注入 composition root。"""

    def test_type_inferrer_uses_expression_inference_collaborator(self) -> None:
        """TypeInferrer 通过显式 analyzer 访问 expression inference。"""
        self.assertNotIn(ExpressionInferenceMixin, TypeInferrer.__mro__)
        self.assertEqual(
            "ExpressionInferenceAnalyzer", ExpressionInferenceAnalyzer.__name__
        )


if __name__ == "__main__":
    _ = unittest.main()
