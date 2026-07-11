import unittest

from tests.unit import codegen_ir_helpers as ll

from tests.unit.codegen_ir_helpers import LLVMCodeGen
from cyc.hir.nodes import HirFunction, HirPrimitiveType, PrimitiveKind
from cyc.vref_abi import (
    INTERFACE_ABI_MANIFEST_COUNT_SYMBOL,
    INTERFACE_ABI_MANIFEST_INDEX_SYMBOL,
    INTERFACE_ABI_MODULE_MANIFEST_VERSION,
    TYPE_OBJECT_CONSTRUCTOR_TABLE_COUNT_SYMBOL,
    TYPE_OBJECT_CONSTRUCTOR_TABLE_ABI_VERSION,
    TYPE_OBJECT_CONSTRUCTOR_TABLE_INDEX_SYMBOL,
    TYPE_OBJECT_OWNED_RESULT_ALLOC_SYMBOL,
    TYPE_OBJECT_OWNED_RESULT_ABI_VERSION,
    TYPE_OBJECT_OWNED_RESULT_DESTROY_SYMBOL,
    TYPE_OBJECT_RESULT_LAYOUT_COUNT_SYMBOL,
    TYPE_OBJECT_RESULT_LAYOUT_ABI_VERSION,
    TYPE_OBJECT_RESULT_LAYOUT_INDEX_SYMBOL,
    TYPE_OBJECT_STATIC_WITNESS_TABLE_COUNT_SYMBOL,
    TYPE_OBJECT_STATIC_WITNESS_TABLE_ABI_VERSION,
    TYPE_OBJECT_STATIC_WITNESS_TABLE_INDEX_SYMBOL,
    VREF_WITNESS_DESCRIPTOR_COUNT_SYMBOL,
    VREF_WITNESS_DESCRIPTOR_ABI_VERSION,
    VREF_WITNESS_DESCRIPTOR_INDEX_SYMBOL,
    VREF_WITNESS_LOOKUP_COUNT_SYMBOL,
    VREF_WITNESS_LOOKUP_INDEX_SYMBOL,
    abi_identity_hash,
    module_interface_abi_manifest_count_symbol,
    module_interface_abi_manifest_index_symbol,
    module_interface_abi_manifest_symbol,
    module_type_object_constructor_table_count_symbol,
    module_type_object_constructor_table_index_symbol,
    module_type_object_result_layout_count_symbol,
    module_type_object_result_layout_index_symbol,
    module_type_object_static_witness_table_count_symbol,
    module_type_object_static_witness_table_index_symbol,
    module_vref_witness_descriptor_count_symbol,
    module_vref_witness_descriptor_index_symbol,
    type_object_constructor_argument_key,
    type_object_constructor_helper_symbol,
    type_object_constructor_table_symbol,
    type_object_result_drop_symbol,
    type_object_result_layout_symbol,
    type_object_static_witness_table_symbol,
    vref_symbol_component,
    vref_unimplemented_symbol,
    vref_wrapper_symbol,
    vtable_handle_symbol,
    vtable_clean_slots_symbol,
    vtable_descriptor_symbol,
    vtable_slots_symbol,
    vtable_symbol,
)


class VrefAbiSymbolTests(unittest.TestCase):
    def test_vtable_symbols_use_stable_actual_target_schema(self):
        name = vtable_symbol("Impl", "Parser__Error_str__Item_int64")
        self.assertEqual(name, "__cy_vtable_Impl_as_Parser__Error_str__Item_int64")
        self.assertEqual(vtable_slots_symbol(name), "__cy_vtable_Impl_as_Parser__Error_str__Item_int64_slots")
        self.assertEqual(vtable_clean_slots_symbol(name), "__cy_vtable_Impl_as_Parser__Error_str__Item_int64_clean_slots")
        self.assertEqual(vtable_descriptor_symbol(name), "__cy_vtable_Impl_as_Parser__Error_str__Item_int64_descriptor")

    def test_witness_descriptor_schema_has_explicit_version(self):
        self.assertEqual(VREF_WITNESS_DESCRIPTOR_ABI_VERSION, 3)
        self.assertEqual(VREF_WITNESS_DESCRIPTOR_INDEX_SYMBOL, "__cy_vref_witness_descriptors")
        self.assertEqual(VREF_WITNESS_DESCRIPTOR_COUNT_SYMBOL, "__cy_vref_witness_descriptor_count")
        self.assertEqual(VREF_WITNESS_LOOKUP_INDEX_SYMBOL, "__cy_vref_witness_lookup_entries")
        self.assertEqual(VREF_WITNESS_LOOKUP_COUNT_SYMBOL, "__cy_vref_witness_lookup_entry_count")
        self.assertEqual(
            vtable_handle_symbol(module_name="my.mod", target_key_hash=11, actual_type_id=101),
            "__cy_vref_witness_vtable_my_mod_11_101",
        )

    def test_type_object_witness_table_symbols_have_explicit_versions(self):
        self.assertEqual(TYPE_OBJECT_STATIC_WITNESS_TABLE_ABI_VERSION, 1)
        self.assertEqual(TYPE_OBJECT_CONSTRUCTOR_TABLE_ABI_VERSION, 1)
        self.assertEqual(TYPE_OBJECT_RESULT_LAYOUT_ABI_VERSION, 1)
        self.assertEqual(TYPE_OBJECT_OWNED_RESULT_ABI_VERSION, 1)
        self.assertEqual(TYPE_OBJECT_STATIC_WITNESS_TABLE_INDEX_SYMBOL, "__cy_type_object_static_witness_tables")
        self.assertEqual(TYPE_OBJECT_STATIC_WITNESS_TABLE_COUNT_SYMBOL, "__cy_type_object_static_witness_table_count")
        self.assertEqual(TYPE_OBJECT_CONSTRUCTOR_TABLE_INDEX_SYMBOL, "__cy_type_object_constructor_tables")
        self.assertEqual(TYPE_OBJECT_CONSTRUCTOR_TABLE_COUNT_SYMBOL, "__cy_type_object_constructor_table_count")
        self.assertEqual(TYPE_OBJECT_RESULT_LAYOUT_INDEX_SYMBOL, "__cy_type_object_result_layouts")
        self.assertEqual(TYPE_OBJECT_RESULT_LAYOUT_COUNT_SYMBOL, "__cy_type_object_result_layout_count")
        self.assertEqual(TYPE_OBJECT_OWNED_RESULT_ALLOC_SYMBOL, "cy_type_object_owned_result_alloc")
        self.assertEqual(TYPE_OBJECT_OWNED_RESULT_DESTROY_SYMBOL, "cy_type_object_owned_result_destroy")
        self.assertEqual(
            type_object_static_witness_table_symbol(target_name="Readable[Item = int64]", method_name="make", ordinal=2),
            "__cy_type_object_static_witness_Readable_Item___int64__make_2",
        )
        self.assertEqual(
            type_object_constructor_table_symbol(target_name="Readable[Item = int64]", ordinal=3),
            "__cy_type_object_constructor_witness_Readable_Item___int64__3",
        )
        self.assertEqual(
            type_object_constructor_argument_key(("str", "int64")),
            f"args_{abi_identity_hash(repr('str') + '|' + repr('int64')):016x}",
        )
        self.assertEqual(
            type_object_constructor_helper_symbol(
                module_name="my.mod",
                actual_name="Box[Item = int64]",
                arg_key=type_object_constructor_argument_key(("str", "int64")),
            ),
            f"__cy_type_object_constructor_box_my_mod_Box_Item___int64__args_{abi_identity_hash(repr('str') + '|' + repr('int64')):016x}",
        )
        self.assertEqual(
            type_object_result_layout_symbol(module_name="my.mod", actual_name="Box[Item = int64]"),
            "__cy_type_object_result_layout_my_mod_Box_Item___int64_",
        )
        self.assertEqual(
            type_object_result_drop_symbol(module_name="my.mod", actual_name="Box[Item = int64]"),
            "__cy_type_object_result_drop_my_mod_Box_Item___int64_",
        )

    def test_module_qualified_descriptor_index_symbols_are_exportable(self):
        self.assertEqual(INTERFACE_ABI_MODULE_MANIFEST_VERSION, 1)
        self.assertEqual(INTERFACE_ABI_MANIFEST_INDEX_SYMBOL, "__cy_interface_abi_manifests")
        self.assertEqual(INTERFACE_ABI_MANIFEST_COUNT_SYMBOL, "__cy_interface_abi_manifest_count")
        self.assertEqual(
            module_interface_abi_manifest_symbol("my.mod"),
            "__cy_module_my_mod_interface_abi_manifest",
        )
        self.assertEqual(
            module_interface_abi_manifest_index_symbol("my.mod"),
            "__cy_module_my_mod_interface_abi_manifests",
        )
        self.assertEqual(
            module_interface_abi_manifest_count_symbol("my.mod"),
            "__cy_module_my_mod_interface_abi_manifest_count",
        )
        self.assertEqual(
            module_vref_witness_descriptor_index_symbol("my.mod"),
            "__cy_module_my_mod_vref_witness_descriptors",
        )
        self.assertEqual(
            module_vref_witness_descriptor_count_symbol("my.mod"),
            "__cy_module_my_mod_vref_witness_descriptor_count",
        )
        self.assertEqual(
            module_type_object_static_witness_table_index_symbol("my.mod"),
            "__cy_module_my_mod_type_object_static_witness_tables",
        )
        self.assertEqual(
            module_type_object_static_witness_table_count_symbol("my.mod"),
            "__cy_module_my_mod_type_object_static_witness_table_count",
        )
        self.assertEqual(
            module_type_object_constructor_table_index_symbol("my.mod"),
            "__cy_module_my_mod_type_object_constructor_tables",
        )
        self.assertEqual(
            module_type_object_constructor_table_count_symbol("my.mod"),
            "__cy_module_my_mod_type_object_constructor_table_count",
        )
        self.assertEqual(
            module_type_object_result_layout_index_symbol("my.mod"),
            "__cy_module_my_mod_type_object_result_layouts",
        )
        self.assertEqual(
            module_type_object_result_layout_count_symbol("my.mod"),
            "__cy_module_my_mod_type_object_result_layout_count",
        )

    def test_abi_identity_hash_is_stable_positive_i64(self):
        self.assertEqual(abi_identity_hash("Readable[Item = int64]"), abi_identity_hash("Readable[Item = int64]"))
        self.assertNotEqual(abi_identity_hash("Readable[Item = int64]"), abi_identity_hash("Readable[Item = str]"))
        self.assertGreaterEqual(abi_identity_hash("Readable[Item = int64]"), 0)
        self.assertLess(abi_identity_hash("Readable[Item = int64]"), 2 ** 63)

    def test_wrapper_symbols_use_same_component_escape_policy(self):
        self.assertEqual(
            vref_wrapper_symbol(
                actual_name="Impl",
                owner_name="Parser__Error_str__Item_int64",
                method_name="Parser__Error_str__Item_int64__parse__ov1",
                clean=True,
            ),
            "__cy_vref_clean_wrap_Impl_as_Parser__Error_str__Item_int64_Parser__Error_str__Item_int64__parse__ov1",
        )
        first_slot = ("value", "ref", ("int64",), "int64")
        second_slot = ("value", "ref", ("bool",), "int64")
        first_wrapper = vref_wrapper_symbol(
            actual_name="Impl",
            owner_name="Formatter",
            method_name="value",
            clean=True,
            slot_key=first_slot,
        )
        second_wrapper = vref_wrapper_symbol(
            actual_name="Impl",
            owner_name="Formatter",
            method_name="value",
            clean=True,
            slot_key=second_slot,
        )
        self.assertRegex(first_wrapper, r"^__cy_vref_clean_wrap_Impl_as_Formatter_value_slot_[0-9a-f]{16}$")
        self.assertNotEqual(first_wrapper, second_wrapper)
        with self.assertRaisesRegex(ValueError, "legacy vref wrapper symbols have been retired"):
            vref_wrapper_symbol(
                actual_name="Impl",
                owner_name="Formatter",
                method_name="value",
                clean=False,
            )
        self.assertEqual(
            vref_unimplemented_symbol(
                actual_name="Impl",
                owner_name="Formatter",
                source_name="value",
                method_name="value",
                clean=True,
            ),
            "__cy_clean_unimplemented_Impl_as_Formatter_value_value",
        )
        first_stub = vref_unimplemented_symbol(
            actual_name="Impl",
            owner_name="Formatter",
            source_name="value",
            method_name="value",
            clean=True,
            slot_key=first_slot,
        )
        second_stub = vref_unimplemented_symbol(
            actual_name="Impl",
            owner_name="Formatter",
            source_name="value",
            method_name="value",
            clean=True,
            slot_key=second_slot,
        )
        self.assertRegex(first_stub, r"^__cy_clean_unimplemented_Impl_as_Formatter_value_value_slot_[0-9a-f]{16}$")
        self.assertNotEqual(first_stub, second_stub)
        with self.assertRaisesRegex(ValueError, "legacy vref unimplemented symbols have been retired"):
            vref_unimplemented_symbol(
                actual_name="Impl",
                owner_name="Formatter",
                source_name="value",
                method_name="value",
                clean=False,
            )

    def test_symbol_components_escape_non_identifier_characters(self):
        self.assertEqual(vref_symbol_component("Readable[Item = int64]"), "Readable_Item___int64_")

    def test_codegen_rejects_legacy_vref_dynamic_call_metadata(self):
        codegen = LLVMCodeGen("legacy_vref_dynamic_call_rejected")
        method = HirFunction(
            name="Runner__run",
            params=[],
            return_type=HirPrimitiveType(kind=PrimitiveKind.INT64),
        )
        vref_value = ll.create_constant(codegen._vref_type, None)

        with self.assertRaisesRegex(TypeError, "legacy vref dynamic call is not supported"):
            codegen._emit_vref_dynamic_call(
                instr=object(),
                vref_value=vref_value,
                meta={
                    "method": method,
                    "args": [],
                },
            )

    def test_codegen_rejects_legacy_vref_method_pointer_metadata(self):
        codegen = LLVMCodeGen("legacy_vref_method_pointer_rejected")
        method = HirFunction(
            name="Runner__run",
            params=[],
            return_type=HirPrimitiveType(kind=PrimitiveKind.INT64),
        )
        vref_value = ll.create_constant(codegen._vref_type, None)

        with self.assertRaisesRegex(TypeError, "legacy vref method pointer extraction is not supported"):
            codegen._emit_vref_method_ptr(
                instr=object(),
                vref_value=vref_value,
                meta={"method": method},
            )


if __name__ == "__main__":
    unittest.main()
