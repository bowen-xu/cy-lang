"""覆盖泛型类型对象和运行期类型对象变量的适配身份。"""

from __future__ import annotations

import unittest

from cyc.hir import nodes as hir
from typeflow.adapters import CyHIRAdapter
from typeflow.model import Invoke, Name, NewObject, TypeLiteral


class GenericTypeObjectIdentityTests(unittest.TestCase):
    """具体泛型绑定高于同名变量，而普通类型对象变量仍按运行期值调用。"""

    def test_explicit_generic_binding_precedes_shadowed_variable(self) -> None:
        ref = hir.HirNameRef("T", resolved_def=hir.HirVarDecl("T"))
        ref.generic_type_object_type = hir.HirPrimitiveType(hir.PrimitiveKind.INT64)
        call = hir.HirCall(callee=ref, args=[])

        self.assertEqual(CyHIRAdapter().adapt_expr(ref), TypeLiteral("int64"))
        self.assertEqual(CyHIRAdapter().adapt_expr(call), Invoke(TypeLiteral("int64")))

    def test_generic_binding_precedes_local_class_alias_on_call(self) -> None:
        declaration = hir.HirVarDecl("T")
        declaration.class_alias_target = hir.HirClass("Box")
        ref = hir.HirNameRef("T", resolved_def=declaration)
        call = hir.HirCall(callee=ref, args=[])

        self.assertEqual(CyHIRAdapter().adapt_expr(call), NewObject("Box"))
        ref.generic_type_object_type = hir.HirPrimitiveType(hir.PrimitiveKind.INT64)
        self.assertEqual(CyHIRAdapter().adapt_expr(call), Invoke(TypeLiteral("int64")))

    def test_runtime_type_object_variable_remains_dynamic(self) -> None:
        declaration = hir.HirVarDecl(
            "T", type_annotation=hir.HirTypeObjectType(hir.HirUnresolvedType("Box"))
        )
        ref = hir.HirNameRef("T", resolved_def=declaration)
        ref.resolved_type = declaration.type_annotation
        self.assertEqual(CyHIRAdapter().adapt_expr(ref), Name("T"))
