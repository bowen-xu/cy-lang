import unittest

from cyc.hir.nodes import (
    HirClass,
    HirCrefType,
    HirBinOp,
    HirVariantType,
    HirLiteral,
    HirPrimitiveType,
    HirRefType,
    HirUrefType,
    HirUnresolvedType,
    HirVrefType,
    PrimitiveKind,
)
from cyc.hir.semantic_analysis.type_inference import TypeInferError, TypeInferrer


I64 = HirPrimitiveType(PrimitiveKind.INT64)
NONE = HirPrimitiveType(PrimitiveKind.NONETYPE)


class RefTypeTests(unittest.TestCase):
    def setUp(self):
        self.types = TypeInferrer()

    def assert_assignable(self, declared, inferred):
        self.types._check_assignable(declared, inferred)

    def assert_not_assignable(self, declared, inferred):
        with self.assertRaises(TypeInferError):
            self.types._check_assignable(declared, inferred)

    def test_nullable_reference_types(self):
        self.assert_assignable(HirRefType(I64), NONE)
        self.assert_assignable(HirUrefType(), NONE)
        self.assert_assignable(HirVrefType(HirUnresolvedType("Animal")), NONE)
        self.assert_not_assignable(HirCrefType(I64), NONE)

    def test_uref_erases_ref_but_not_plain_values(self):
        self.assert_assignable(HirUrefType(), HirRefType(I64))
        self.assert_assignable(HirUrefType(), HirUrefType())
        self.assert_not_assignable(HirUrefType(), I64)
        self.assert_not_assignable(HirRefType(I64), HirUrefType())

    def test_cref_auto_binds_plain_value_but_is_not_nullable(self):
        self.assert_assignable(HirCrefType(I64), I64)
        self.assert_assignable(HirCrefType(I64), HirCrefType(I64))
        self.assert_not_assignable(HirCrefType(I64), NONE)

    def test_vref_requires_explicit_vref_value(self):
        animal = HirUnresolvedType("Animal")
        dog = HirUnresolvedType("Dog")
        self.types._classes = {
            "Animal": HirClass(name="Animal"),
            "Dog": HirClass(name="Dog", base_type=animal),
        }

        self.assert_assignable(HirVrefType(animal), HirVrefType(dog))
        self.assert_not_assignable(HirVrefType(animal), dog)

    def test_ref_pointer_arithmetic_type_rules(self):
        expr = HirBinOp(left=HirLiteral(), op="+", right=HirLiteral())
        expr.left.resolved_type = HirRefType(I64)
        expr.right.resolved_type = I64
        self.assertEqual(self.types._binop_type(expr), HirRefType(I64))

    def test_ref_pointer_difference_requires_same_element_type(self):
        expr = HirBinOp(left=HirLiteral(), op="-", right=HirLiteral())
        expr.left.resolved_type = HirRefType(I64)
        expr.right.resolved_type = HirRefType(HirPrimitiveType(PrimitiveKind.INT32))
        with self.assertRaises(TypeInferError):
            self.types._binop_type(expr)

    def test_cref_and_vref_do_not_allow_pointer_arithmetic(self):
        for left_type in (HirCrefType(I64), HirVrefType(HirUnresolvedType("Animal"))):
            expr = HirBinOp(left=HirLiteral(), op="+", right=HirLiteral())
            expr.left.resolved_type = left_type
            expr.right.resolved_type = I64
            with self.assertRaises(TypeInferError):
                self.types._binop_type(expr)

    def test_variant_accepts_member_type_assignment(self):
        variant_type = HirVariantType([I64, HirPrimitiveType(PrimitiveKind.FLOAT64)])
        self.assert_assignable(variant_type, I64)

    def test_variant_rejects_non_member_type_assignment(self):
        variant_type = HirVariantType([I64, HirPrimitiveType(PrimitiveKind.FLOAT64)])
        self.assert_not_assignable(variant_type, HirPrimitiveType(PrimitiveKind.STR))


if __name__ == "__main__":
    unittest.main()
