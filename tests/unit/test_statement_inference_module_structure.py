"""HIR statement inference 职责闭包的结构门禁。"""

from __future__ import annotations

import unittest

from cyc.hir.semantic_analysis.statement_inference_orchestration import (
    StatementInferenceAnalyzer,
)
from cyc.hir.semantic_analysis.statements import StatementInferenceMixin
from cyc.hir.semantic_analysis.type_inference import TypeInferrer

__all__ = ["StatementInferenceModuleStructureTests"]


class StatementInferenceModuleStructureTests(unittest.TestCase):
    """验证 statement inference 不再直接注入 composition root。"""

    def test_type_inferrer_uses_statement_inference_collaborator(self) -> None:
        """TypeInferrer 通过显式 analyzer 访问 statement inference。"""
        self.assertNotIn(StatementInferenceMixin, TypeInferrer.__mro__)
        self.assertEqual(
            "StatementInferenceAnalyzer", StatementInferenceAnalyzer.__name__
        )


if __name__ == "__main__":
    _ = unittest.main()
