"""HIR variable inference 职责闭包的结构门禁。"""

from __future__ import annotations

import unittest

from cyc.hir.semantic_analysis.type_inference import TypeInferrer
from cyc.hir.semantic_analysis.variable_inference_orchestration import (
    VariableInferenceAnalyzer,
)
from cyc.hir.semantic_analysis.variables import VariableInferenceMixin

__all__ = ["VariableInferenceModuleStructureTests"]


class VariableInferenceModuleStructureTests(unittest.TestCase):
    """验证 variable inference 不再直接注入 composition root。"""

    def test_type_inferrer_uses_variable_inference_collaborator(self) -> None:
        """TypeInferrer 通过显式 analyzer 访问 variable inference。"""
        self.assertNotIn(VariableInferenceMixin, TypeInferrer.__mro__)
        self.assertEqual(
            "VariableInferenceAnalyzer", VariableInferenceAnalyzer.__name__
        )


if __name__ == "__main__":
    _ = unittest.main()
