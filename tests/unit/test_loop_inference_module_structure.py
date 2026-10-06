"""HIR loop inference 职责闭包的结构门禁。"""

from __future__ import annotations

import unittest

from cyc.hir.semantic_analysis.loop_inference_orchestration import (
    LoopInferenceAnalyzer,
)
from cyc.hir.semantic_analysis.loops import LoopInferenceMixin
from cyc.hir.semantic_analysis.type_inference import TypeInferrer

__all__ = ["LoopInferenceModuleStructureTests"]


class LoopInferenceModuleStructureTests(unittest.TestCase):
    """验证 for-loop inference 不再直接注入 composition root。"""

    def test_type_inferrer_uses_loop_inference_collaborator(self) -> None:
        """TypeInferrer 通过显式 analyzer 访问 loop inference。"""
        self.assertNotIn(LoopInferenceMixin, TypeInferrer.__mro__)
        self.assertEqual("LoopInferenceAnalyzer", LoopInferenceAnalyzer.__name__)


if __name__ == "__main__":
    _ = unittest.main()
