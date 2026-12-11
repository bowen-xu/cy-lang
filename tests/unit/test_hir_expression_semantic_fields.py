"""Tests for explicit semantic fields on HIR expressions."""

from __future__ import annotations

import unittest

from cyc.hir.expression_nodes import (
    HirAttr,
    HirIsinstance,
    HirLiteral,
    HirNameRef,
    HirSubscript,
    HirTypeExpr,
)
from cyc.hir.type_nodes import HirUnresolvedType

__all__: list[str] = ["HirExpressionSemanticFieldsTests"]


class HirExpressionSemanticFieldsTests(unittest.TestCase):
    """Verify that all targets of a typed assignment share the declared type field."""

    def test_name_attr_and_subscript_targets_store_declared_type(self) -> None:
        """Name, attribute, and subscript targets can all explicitly store declared types."""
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

    def test_exception_reflection_kind_is_explicit(self) -> None:
        """Exception isinstance/type nodes explicitly carry runtime reflection sources."""

        binding = HirNameRef(name="error")
        checks = (
            HirIsinstance(expr=binding, type=HirUnresolvedType(name="ValueError")),
            HirTypeExpr(expr=binding),
        )

        for expression in checks:
            with self.subTest(expression=type(expression).__name__):
                self.assertIsNone(expression.exception_reflection_kind)
                expression.exception_reflection_kind = "exception_record"
                self.assertEqual(
                    "exception_record",
                    expression.exception_reflection_kind,
                )


if __name__ == "__main__":
    _ = unittest.main()
