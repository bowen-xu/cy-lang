"""Tests for HIR variant family type narrowing."""

from __future__ import annotations

import unittest
from typing import assert_type

from cyc.hir.nodes import (
    HirPrimitiveType,
    HirType,
    HirUnionType,
    HirVariantType,
    PrimitiveKind,
)
from cyc.hir.type_normalization import (
    HirVariantFamily,
    is_variant_family_type,
)

type _NarrowableType = HirVariantFamily | HirPrimitiveType | None


def _variant_member_count(typ: HirType | None) -> int | None:
    if not is_variant_family_type(typ):
        return None
    _ = assert_type(typ, HirVariantFamily)
    return len(typ.members)


def _non_variant_kind(typ: _NarrowableType) -> PrimitiveKind | None:
    if is_variant_family_type(typ):
        return None
    _ = assert_type(typ, HirPrimitiveType | None)
    return typ.kind if typ is not None else None


class HirTypeNormalizationTests(unittest.TestCase):
    """Verify runtime checks and static narrowing for the variant family."""

    def test_variant_and_union_are_variant_family_types(self) -> None:
        int_type = HirPrimitiveType(PrimitiveKind.INT64)

        self.assertEqual(1, _variant_member_count(HirVariantType([int_type])))
        self.assertEqual(1, _variant_member_count(HirUnionType([int_type])))

    def test_other_types_and_none_are_not_variant_family_types(self) -> None:
        int_type = HirPrimitiveType(PrimitiveKind.INT64)

        self.assertIsNone(_variant_member_count(int_type))
        self.assertIsNone(_variant_member_count(None))
        self.assertEqual(PrimitiveKind.INT64, _non_variant_kind(int_type))
        self.assertIsNone(_non_variant_kind(None))


if __name__ == "__main__":
    _ = unittest.main()
