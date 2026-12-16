"""Tests for MIR callable storage metadata derivation from recursive CallableStorageAbi."""

import unittest

from cyc.hir.nodes import (
    HirClass,
    HirFuncType,
    HirPrimitiveType,
    HirPtrType,
    HirTupleType,
    HirUnresolvedType,
    HirVarDecl,
    PrimitiveKind,
)
from cyc.mir.callable_storage_abi import (
    CallableStorageAbi,
    clean_callable_storage_abi_for_type,
)
from cyc.mir.expression_helper_contract import callable_storage_metadata_for_abi


class ExpressionConstructorMetadataTests(unittest.TestCase):
    def test_none_abi_produces_empty_metadata(self) -> None:
        self.assertEqual(callable_storage_metadata_for_abi(None), {})

    def test_direct_callable_abi_sets_clean_callable_and_storage_abi(self) -> None:
        abi = CallableStorageAbi.callable()
        metadata = callable_storage_metadata_for_abi(abi)

        self.assertIs(metadata.get("callable_storage_abi"), abi)
        self.assertEqual(metadata.get("callable_abi"), "clean")

    def test_ref_callable_abi_sets_ref_inner_metadata(self) -> None:
        abi = CallableStorageAbi.ref(CallableStorageAbi.callable())
        metadata = callable_storage_metadata_for_abi(abi)

        self.assertIs(metadata.get("callable_storage_abi"), abi)
        self.assertEqual(metadata.get("ref_inner_callable_abi"), "clean")
        self.assertEqual(
            metadata.get("ref_inner_callable_storage_abi"),
            CallableStorageAbi.callable(),
        )

    def test_ref_aggregate_abi_sets_recursive_ref_inner_storage_abi(self) -> None:
        inner = CallableStorageAbi.tuple((CallableStorageAbi.callable(), None))
        abi = CallableStorageAbi.ref(inner)
        metadata = callable_storage_metadata_for_abi(abi)

        self.assertIs(metadata.get("callable_storage_abi"), abi)
        self.assertNotIn("ref_inner_callable_abi", metadata)
        self.assertEqual(metadata.get("ref_inner_callable_storage_abi"), inner)

    def test_fields_abi_handles_generic_class_and_self_referential_cycle(self) -> None:
        int64 = HirPrimitiveType(kind=PrimitiveKind.INT64)
        fn_type = HirFuncType(params=[int64], return_type=int64)
        node_ref = HirUnresolvedType(name="Node")
        next_field = HirVarDecl(name="next", type_annotation=HirPtrType(inner=node_ref))
        next_field.resolved_type = HirPtrType(inner=node_ref)
        cb_field = HirVarDecl(name="cb", type_annotation=fn_type)
        cb_field.resolved_type = fn_type
        node_cls = HirClass(name="Node", members=[next_field, cb_field])
        node_cls.direct_field_types = {"next": next_field.resolved_type, "cb": fn_type}
        node_cls.field_types = dict(node_cls.direct_field_types)

        abi = clean_callable_storage_abi_for_type(
            HirTupleType(elements=[node_ref, int64]),
            classes={"Node": node_cls},
        )
        self.assertIsNotNone(abi)
        assert abi is not None
        self.assertEqual(abi.describe(), "tuple(fields(cb=callable(clean)), none)")
        metadata = callable_storage_metadata_for_abi(abi)
        self.assertIs(metadata.get("callable_storage_abi"), abi)


if __name__ == "__main__":
    _ = unittest.main()
