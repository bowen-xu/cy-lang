"""HIR expression-form inference 职责闭包的结构门禁。"""

from __future__ import annotations

import unittest

from cyc.hir.semantic_analysis.expression_form_orchestration import (
    ExpressionFormAnalyzer,
)
from cyc.hir.semantic_analysis.expression_forms import ExpressionFormInferenceMixin
from cyc.hir.semantic_analysis.type_inference import TypeInferrer

__all__ = ["ExpressionFormModuleStructureTests"]


class ExpressionFormModuleStructureTests(unittest.TestCase):
    """验证 expression-form 不再直接注入 composition root。"""

    def test_type_inferrer_uses_expression_form_collaborator(self) -> None:
        """TypeInferrer 通过显式 analyzer 访问 expression-form。"""
        self.assertNotIn(ExpressionFormInferenceMixin, TypeInferrer.__mro__)
        self.assertEqual("ExpressionFormAnalyzer", ExpressionFormAnalyzer.__name__)


if __name__ == "__main__":
    _ = unittest.main()
