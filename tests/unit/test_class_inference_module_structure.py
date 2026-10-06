"""HIR class inference 职责闭包的结构门禁。"""

from __future__ import annotations

import unittest

from cyc.hir.semantic_analysis.class_inference_orchestration import (
    ClassInferenceAnalyzer,
)
from cyc.hir.semantic_analysis.classes import ClassInferenceMixin
from cyc.hir.semantic_analysis.type_inference import TypeInferrer

__all__ = ["ClassInferenceModuleStructureTests"]


class ClassInferenceModuleStructureTests(unittest.TestCase):
    """验证 class inference 不再直接注入 composition root。"""

    def test_type_inferrer_uses_class_inference_collaborator(self) -> None:
        """TypeInferrer 通过显式 analyzer 访问 class inference。"""
        self.assertNotIn(ClassInferenceMixin, TypeInferrer.__mro__)
        self.assertEqual("ClassInferenceAnalyzer", ClassInferenceAnalyzer.__name__)


if __name__ == "__main__":
    _ = unittest.main()
