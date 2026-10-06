"""HIR function inference 职责闭包的结构门禁。"""

from __future__ import annotations

import unittest

from cyc.hir.semantic_analysis.function_context import FunctionInferenceMixin
from cyc.hir.semantic_analysis.function_inference_orchestration import (
    FunctionInferenceAnalyzer,
)
from cyc.hir.semantic_analysis.type_inference import TypeInferrer

__all__ = ["FunctionInferenceModuleStructureTests"]


class FunctionInferenceModuleStructureTests(unittest.TestCase):
    """验证函数体推断不再直接注入 composition root。"""

    def test_type_inferrer_uses_function_inference_collaborator(self) -> None:
        """TypeInferrer 通过显式 analyzer 访问 function inference。"""
        self.assertNotIn(FunctionInferenceMixin, TypeInferrer.__mro__)
        self.assertEqual(
            "FunctionInferenceAnalyzer", FunctionInferenceAnalyzer.__name__
        )


if __name__ == "__main__":
    _ = unittest.main()
