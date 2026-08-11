"""泛型调用重写职责的窄回归测试。"""

from __future__ import annotations

import unittest
from typing import ClassVar

from cyc.hir.expression_nodes import (
    HirCall,
    HirKwStarArg,
    HirLiteral,
    HirNameRef,
    HirVariantConsExpr,
)
from cyc.hir.semantic_analysis.generic_calls import GenericCallInferenceMixin
from cyc.hir.type_nodes import (
    HirPrimitiveType,
    HirType,
    HirUnresolvedType,
    HirUrefType,
    HirVariantType,
    PrimitiveKind,
)

__all__: list[str] = ["GenericCallRewriteTests"]


class _GenericCallHarness(GenericCallInferenceMixin):
    def substitute_type(self, typ: HirType) -> HirType:
        """替换测试类型中的泛型参数。"""
        return self._substitute_type_args(typ, {})

    def substitute_vararg_names(self, call: HirCall) -> HirCall:
        """执行测试调用的 variadic 名称替换。"""
        rewritten = self._substitute_vararg_names(call, {})
        if not isinstance(rewritten, HirCall):
            raise TypeError("调用重写后必须保持 HirCall")
        return rewritten

    def substitute_kwargs(self, call: HirCall) -> HirCall:
        """执行测试调用的 kwargs 访问替换。"""
        rewritten = self._substitute_kwargs_access(call, "options", {})
        if not isinstance(rewritten, HirCall):
            raise TypeError("调用重写后必须保持 HirCall")
        return rewritten

    def substitute_variant(self, expr: HirVariantConsExpr) -> HirVariantConsExpr:
        """替换 variant 构造中的泛型参数。"""
        rewritten = self._substitute_type_object_exprs(
            expr,
            {"T": HirPrimitiveType(kind=PrimitiveKind.INT64)},
        )
        if not isinstance(rewritten, HirVariantConsExpr):
            raise TypeError("variant 构造重写后必须保持 HirVariantConsExpr")
        return rewritten


class GenericCallRewriteTests(unittest.TestCase):
    """验证 generic-call 重写保持关键 HIR 节点不变量。"""

    harness: ClassVar[_GenericCallHarness] = _GenericCallHarness()

    def test_uref_type_substitution_does_not_require_inner_type(self) -> None:
        """``uref`` 没有 ``inner`` 字段，也必须可安全参与替换。"""
        rewritten = self.harness.substitute_type(HirUrefType())
        self.assertIsInstance(rewritten, HirUrefType)

    def test_call_rewrites_preserve_keyword_unpack_node_kind(self) -> None:
        """两类调用重写都必须保持 ``HirKwStarArg`` 列表不变量。"""
        call = HirCall(
            callee=HirNameRef(name="target"),
            args=[],
            kw_unpack_args=[HirKwStarArg(value=HirNameRef(name="source"))],
        )
        variadic_call = self.harness.substitute_vararg_names(call)
        kwargs_call = self.harness.substitute_kwargs(variadic_call)
        self.assertIsInstance(kwargs_call.kw_unpack_args[0], HirKwStarArg)

    def test_variant_substitution_preserves_variant_type(self) -> None:
        """Variant 构造的 ``variant_type`` 不得退化为一般 ``HirType``。"""
        expr = HirVariantConsExpr(
            variant_type=HirVariantType(members=[HirUnresolvedType(name="T")]),
            value=HirLiteral(value=1, kind="int"),
        )
        rewritten = self.harness.substitute_variant(expr)
        self.assertIsInstance(rewritten, HirVariantConsExpr)
        self.assertIsInstance(rewritten.variant_type, HirVariantType)
        self.assertIsInstance(rewritten.variant_type.members[0], HirPrimitiveType)


if __name__ == "__main__":
    _ = unittest.main()
