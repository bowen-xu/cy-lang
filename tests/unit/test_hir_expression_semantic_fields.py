"""HIR 表达式显式语义字段测试。"""

from __future__ import annotations

import unittest

from cyc.hir._nodes_expressions import HirAttr, HirLiteral, HirNameRef, HirSubscript
from cyc.hir._nodes_types import HirUnresolvedType

__all__: list[str] = ["HirExpressionSemanticFieldsTests"]


class HirExpressionSemanticFieldsTests(unittest.TestCase):
    """验证 typed assignment 的所有目标共享声明类型字段。"""

    def test_name_attr_and_subscript_targets_store_declared_type(self) -> None:
        """名称、属性和下标目标均可显式保存声明类型。"""
        owner = HirNameRef(name="owner")
        targets = (
            HirNameRef(name="value"),
            HirAttr(obj=owner, name="value"),
            HirSubscript(obj=owner, index=HirLiteral(value=0)),
        )

        for target in targets:
            with self.subTest(target=type(target).__name__):
                self.assertIsNone(target.declared_target_type)
                target.declared_target_type = HirUnresolvedType(name="int64")
                self.assertEqual("int64", target.declared_target_type.name)


if __name__ == "__main__":
    _ = unittest.main()
