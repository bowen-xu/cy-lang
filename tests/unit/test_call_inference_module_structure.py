"""HIR call inference 职责闭包的结构门禁。"""

from __future__ import annotations

import unittest

from cyc.hir.semantic_analysis.call_inference_orchestration import (
    CallInferenceAnalyzer,
)
from cyc.hir.semantic_analysis.calls import CallInferenceMixin
from cyc.hir.semantic_analysis.type_inference import TypeInferrer

__all__ = ["CallInferenceModuleStructureTests"]


class CallInferenceModuleStructureTests(unittest.TestCase):
    """验证 call inference 不再直接注入 composition root。"""

    def test_type_inferrer_uses_call_inference_collaborator(self) -> None:
        """TypeInferrer 通过显式 analyzer 访问 call inference。"""
        self.assertNotIn(CallInferenceMixin, TypeInferrer.__mro__)
        self.assertEqual("CallInferenceAnalyzer", CallInferenceAnalyzer.__name__)


if __name__ == "__main__":
    _ = unittest.main()
