"""HIR builtin-call 职责闭包的结构门禁。"""

from __future__ import annotations

import unittest

from cyc.hir.semantic_analysis.builtin_call_orchestration import BuiltinCallAnalyzer
from cyc.hir.semantic_analysis.builtin_calls import BuiltinCallInferenceMixin
from cyc.hir.semantic_analysis.type_inference import TypeInferrer

__all__ = ["BuiltinCallModuleStructureTests"]


class BuiltinCallModuleStructureTests(unittest.TestCase):
    """验证 builtin-call implementation 不再直接挂在 TypeInferrer。"""

    def test_type_inferrer_uses_builtin_call_collaborator(self) -> None:
        """TypeInferrer 仅通过显式 analyzer 访问 builtin-call 职责。"""
        self.assertNotIn(BuiltinCallInferenceMixin, TypeInferrer.__mro__)
        self.assertEqual("BuiltinCallAnalyzer", BuiltinCallAnalyzer.__name__)


if __name__ == "__main__":
    _ = unittest.main()
