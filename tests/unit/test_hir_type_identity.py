"""Tests for HIR canonical type identity."""

from __future__ import annotations

import subprocess
import sys
import unittest
from unittest import mock

from cyc.hir.interface_keys import interface_param_signature_key
from cyc.hir.nodes import (
    HirArrayIteratorType,
    HirArrayType,
    HirAssociatedTypeRef,
    HirConstrainedProtocolType,
    HirConstType,
    HirCrefType,
    HirFuncType,
    HirGenericClassType,
    HirParam,
    HirPrimitiveType,
    HirRefType,
    HirTupleIteratorType,
    HirTupleType,
    HirTypeObjectType,
    HirUnionType,
    HirUnresolvedType,
    HirUrefType,
    HirVariantType,
    HirVrefType,
    PrimitiveKind,
)
from cyc.hir.type_identity import (
    CanonicalTypeKey,
    semantic_type_key,
    semantic_type_spelling,
    semantic_types_equal,
    storage_abi_type_key,
    storage_abi_types_equal,
)

I64 = HirPrimitiveType(PrimitiveKind.INT64)
BOOL = HirPrimitiveType(PrimitiveKind.BOOL)


class HirTypeIdentityTests(unittest.TestCase):
    """Verify semantic/storage rules and cross-process stability."""

    def test_semantic_identity_does_not_depend_on_repr(self) -> None:
        list_type = HirGenericClassType("list", [I64])
        before = semantic_type_key(list_type)
        spelling_before = semantic_type_spelling(list_type)
        with mock.patch.object(HirPrimitiveType, "__repr__", return_value="changed-display"):
            after = semantic_type_key(list_type)
            spelling_after = semantic_type_spelling(list_type)

        self.assertEqual(before, after)
        self.assertEqual(spelling_before, spelling_after)

    def test_union_is_order_independent_but_variant_preserves_tag_order(self) -> None:
        self.assertEqual(
            semantic_type_key(HirUnionType([I64, BOOL, I64])),
            semantic_type_key(HirUnionType([BOOL, I64])),
        )
        self.assertNotEqual(
            semantic_type_key(HirVariantType([I64, BOOL])),
            semantic_type_key(HirVariantType([BOOL, I64])),
        )

    def test_storage_key_folds_only_confirmed_layout_equivalences(self) -> None:
        self.assertNotEqual(
            semantic_type_key(HirConstType(I64)),
            semantic_type_key(I64),
        )
        self.assertEqual(storage_abi_type_key(HirConstType(I64)), storage_abi_type_key(I64))
        ilist_param = HirParam(
            "items",
            HirGenericClassType("list", [I64]),
            literal_list_only=True,
        )
        list_param = HirParam("items", HirGenericClassType("list", [I64]))
        self.assertNotEqual(
            interface_param_signature_key(ilist_param),
            interface_param_signature_key(list_param),
        )
        self.assertFalse(semantic_types_equal(HirConstType(I64), I64))
        self.assertTrue(storage_abi_types_equal(HirConstType(I64), I64))

    def test_protocol_bindings_are_order_independent(self) -> None:
        left = HirConstrainedProtocolType("Iterator", {"Item": I64, "Flag": BOOL})
        right = HirConstrainedProtocolType("Iterator", {"Flag": BOOL, "Item": I64})
        self.assertEqual(semantic_type_key(left), semantic_type_key(right))

    def test_all_type_families_have_explicit_identity_rules(self) -> None:
        samples = (
            HirUnresolvedType("Widget"),
            HirRefType(I64),
            HirCrefType(I64),
            HirUrefType(),
            HirVrefType(I64),
            HirTypeObjectType(I64),
            HirGenericClassType("dict", [I64, BOOL]),
            HirGenericClassType("set", [I64]),
            HirTupleType([I64, BOOL]),
            HirArrayType(I64, 4),
            HirArrayIteratorType(I64, 4),
            HirTupleIteratorType((I64, BOOL), HirVariantType([I64, BOOL])),
            HirAssociatedTypeRef("Iterator", "Item"),
            HirGenericClassType("Box", [I64]),
        )

        keys = tuple(semantic_type_key(sample) for sample in samples)

        self.assertEqual(len(samples), len(set(keys)))
        self.assertTrue(all(key.stable_digest() for key in keys))

    def test_callable_return_position_is_unambiguous(self) -> None:
        key = semantic_type_key(HirFuncType(params=[I64], return_type=BOOL))
        self.assertEqual("callable", key.kind)
        return_part = key.parts[-1]
        assert isinstance(return_part, CanonicalTypeKey)
        self.assertEqual("returns", return_part.kind)

    def test_stable_text_matches_across_python_processes(self) -> None:
        script = (
            "from cyc.hir.nodes import HirPrimitiveType, HirUnionType, PrimitiveKind; "
            "from cyc.hir.type_identity import semantic_type_key; "
            "i=HirPrimitiveType(PrimitiveKind.INT64); "
            "b=HirPrimitiveType(PrimitiveKind.BOOL); "
            "print(semantic_type_key(HirUnionType([i,b])).stable_text())"
        )
        expected = semantic_type_key(HirUnionType([I64, BOOL])).stable_text()

        completed = subprocess.run(
            [sys.executable, "-c", script],
            check=True,
            capture_output=True,
            text=True,
        )

        self.assertEqual(expected, completed.stdout.strip())


if __name__ == "__main__":
    unittest.main()
