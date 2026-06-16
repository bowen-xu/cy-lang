import unittest
from contextlib import contextmanager

from cyc.interface_abi import (
    collect_interface_abi_manifests,
    materialize_linked_vref_witness_lookup_index,
    materialize_linked_type_object_constructor_tables,
    materialize_linked_type_object_result_layout_index,
    materialize_linked_type_object_static_tables,
    parse_interface_abi_manifests,
    skipped_linked_type_object_constructor_entries,
)
from cyc.support import link_support_into_module


class RecordingProfiler:
    def __init__(self):
        self.events = []

    @contextmanager
    def stage(self, name, **meta):
        yield

    def event(self, name, **meta):
        self.events.append((name, meta))

    def snapshot(self, name, obj, *, kind, meta=None):
        return None


class InterfaceAbiManifestTests(unittest.TestCase):
    def test_parse_module_manifest_with_all_indexes(self):
        ir = '''
@"__cy_module_case_interface_abi_manifest" = constant {i64, i64, i64, i8*, i64, i8*, i64, i8*} {i64 1, i64 123, i64 2, i8* bitcast ([2 x {i64, i64, i64, i8**, i8**}*]* @"__cy_module_case_vref_witness_descriptors" to i8*), i64 1, i8* bitcast ([1 x {i64, i64, i64, i64, i8*}*]* @"__cy_module_case_type_object_static_witness_tables" to i8*), i64 1, i8* bitcast ([1 x {i64, i64, i64, i64, i8*}*]* @"__cy_module_case_type_object_constructor_tables" to i8*)}
'''
        manifests = parse_interface_abi_manifests(ir)

        self.assertEqual(len(manifests), 1)
        manifest = manifests[0]
        self.assertEqual(manifest.symbol, "__cy_module_case_interface_abi_manifest")
        self.assertEqual(manifest.module_component, "case")
        self.assertEqual(manifest.abi_version, 1)
        self.assertEqual(manifest.module_hash, 123)
        self.assertEqual(manifest.vref_count, 2)
        self.assertEqual(manifest.vref_index_symbol, "__cy_module_case_vref_witness_descriptors")
        self.assertEqual(manifest.static_count, 1)
        self.assertEqual(manifest.static_index_symbol, "__cy_module_case_type_object_static_witness_tables")
        self.assertEqual(manifest.constructor_count, 1)
        self.assertEqual(manifest.constructor_index_symbol, "__cy_module_case_type_object_constructor_tables")

    def test_parse_module_manifest_with_null_indexes(self):
        ir = '''
@"__cy_module_empty_interface_abi_manifest" = constant {i64, i64, i64, i8*, i64, i8*, i64, i8*} {i64 1, i64 99, i64 0, i8* null, i64 0, i8* null, i64 0, i8* null}
'''
        manifest = parse_interface_abi_manifests(ir)[0]

        self.assertEqual(manifest.module_component, "empty")
        self.assertIsNone(manifest.vref_index_symbol)
        self.assertIsNone(manifest.static_index_symbol)
        self.assertIsNone(manifest.constructor_index_symbol)

    def test_collect_manifests_sorts_and_sums_descriptor_counts(self):
        first = '''
@"__cy_module_b_interface_abi_manifest" = constant {i64, i64, i64, i8*, i64, i8*, i64, i8*} {i64 1, i64 2, i64 0, i8* null, i64 1, i8* bitcast ([1 x {i64, i64, i64, i64, i8*}*]* @"__cy_module_b_type_object_static_witness_tables" to i8*), i64 0, i8* null}
@"__cy_module_b_type_object_static_witness_tables" = constant [1 x {i64, i64, i64, i64, i8*}*] [{i64, i64, i64, i64, i8*}* @"__cy_type_object_static_witness_B_version_0"]
@"__cy_type_object_static_witness_B_version_0" = internal constant {i64, i64, i64, i64, i8*} {i64 1, i64 11, i64 12, i64 1, i8* bitcast ([1 x {i64, i8*}]* @"__cy_type_object_static_witness_B_version_0_entries" to i8*)}
@"__cy_type_object_static_witness_B_version_0_entries" = internal constant [1 x {i64, i8*}] [{i64, i8*} {i64 201, i8* bitcast (i64 ()* @"B__version" to i8*)}]
'''
        second = '''
@"__cy_module_a_interface_abi_manifest" = constant {i64, i64, i64, i8*, i64, i8*, i64, i8*} {i64 1, i64 1, i64 3, i8* bitcast ([3 x {i64, i64, i64, i8**, i8**}*]* @"__cy_module_a_vref_witness_descriptors" to i8*), i64 0, i8* null, i64 2, i8* bitcast ([2 x {i64, i64, i64, i64, i8*}*]* @"__cy_module_a_type_object_constructor_tables" to i8*)}
@"__cy_module_a_vref_witness_descriptors" = constant [3 x {i64, i64, i64, i8**, i8**}*] [{i64, i64, i64, i8**, i8**}* @"__cy_vtable_A_as_I_descriptor", {i64, i64, i64, i8**, i8**}* @"__cy_vtable_B_as_I_descriptor", {i64, i64, i64, i8**, i8**}* @"__cy_vtable_C_as_I_descriptor"]
@"__cy_module_a_type_object_constructor_tables" = constant [2 x {i64, i64, i64, i64, i8*}*] [{i64, i64, i64, i64, i8*}* @"__cy_type_object_constructor_witness_A_0", {i64, i64, i64, i64, i8*}* @"__cy_type_object_constructor_witness_B_0"]
@"__cy_vtable_A_as_I_descriptor" = internal constant {i64, i64, i64, i8**, i8**} {i64 1, i64 1, i64 101, i8** getelementptr ([1 x i8*], [1 x i8*]* @"__cy_vtable_A_as_I_slots", i32 0, i32 0), i8** getelementptr ([1 x i8*], [1 x i8*]* @"__cy_vtable_A_as_I_clean_slots", i32 0, i32 0)}
@"__cy_vtable_B_as_I_descriptor" = internal constant {i64, i64, i64, i8**, i8**} {i64 1, i64 2, i64 102, i8** getelementptr ([2 x i8*], [2 x i8*]* @"__cy_vtable_B_as_I_slots", i32 0, i32 0), i8** getelementptr ([2 x i8*], [2 x i8*]* @"__cy_vtable_B_as_I_clean_slots", i32 0, i32 0)}
@"__cy_vtable_C_as_I_descriptor" = internal constant {i64, i64, i64, i8**, i8**} {i64 1, i64 3, i64 103, i8** getelementptr ([3 x i8*], [3 x i8*]* @"__cy_vtable_C_as_I_slots", i32 0, i32 0), i8** getelementptr ([3 x i8*], [3 x i8*]* @"__cy_vtable_C_as_I_clean_slots", i32 0, i32 0)}
@"__cy_type_object_constructor_witness_A_0" = internal constant {i64, i64, i64, i64, i8*} {i64 1, i64 21, i64 0, i64 1, i8* bitcast ([1 x {i64, i64, i8*}]* @"__cy_type_object_constructor_witness_A_0_entries" to i8*)}
@"__cy_type_object_constructor_witness_B_0" = internal constant {i64, i64, i64, i64, i8*} {i64 1, i64 22, i64 0, i64 2, i8* bitcast ([2 x {i64, i64, i8*}]* @"__cy_type_object_constructor_witness_B_0_entries" to i8*)}
@"__cy_type_object_constructor_witness_A_0_entries" = internal constant [1 x {i64, i64, i8*}] [{i64, i64, i8*} {i64 301, i64 0, i8* bitcast (void (i64*, i8*, i64)* @"__cy_type_object_constructor_box_A_0" to i8*)}]
@"__cy_type_object_constructor_witness_B_0_entries" = internal constant [2 x {i64, i64, i8*}] [{i64, i64, i8*} {i64 302, i64 0, i8* bitcast (void (i64*, i8*, i64)* @"__cy_type_object_constructor_box_B_0" to i8*)}, {i64, i64, i8*} {i64 303, i64 1, i8* bitcast (void (i64*, i8*, i64)* @"__cy_type_object_constructor_box_C_1" to i8*)}]
'''
        collection = collect_interface_abi_manifests([first, second])

        self.assertEqual([manifest.module_component for manifest in collection.manifests], ["a", "b"])
        self.assertEqual(collection.vref_count, 3)
        self.assertEqual(collection.static_count, 1)
        self.assertEqual(collection.constructor_count, 2)
        self.assertEqual(collection.vref_descriptors, (
            "__cy_vtable_A_as_I_descriptor",
            "__cy_vtable_B_as_I_descriptor",
            "__cy_vtable_C_as_I_descriptor",
        ))
        self.assertEqual(collection.static_tables, ("__cy_type_object_static_witness_B_version_0",))
        self.assertEqual(collection.constructor_tables, (
            "__cy_type_object_constructor_witness_A_0",
            "__cy_type_object_constructor_witness_B_0",
        ))
        self.assertEqual([descriptor.slot_count for descriptor in collection.vref_descriptor_headers], [1, 2, 3])
        self.assertEqual([descriptor.entry_count for descriptor in collection.static_table_headers], [1])
        self.assertEqual([descriptor.entry_count for descriptor in collection.constructor_table_headers], [1, 2])
        self.assertEqual(
            [(entry.actual_type_id, entry.function_symbol) for entry in collection.static_entries],
            [(201, "B__version")],
        )
        self.assertEqual(
            [
                (entry.actual_type_id, entry.result_index, entry.boxed_constructor_helper_symbol)
                for entry in collection.constructor_entries
            ],
            [
                (301, 0, "__cy_type_object_constructor_box_A_0"),
                (302, 0, "__cy_type_object_constructor_box_B_0"),
                (303, 1, "__cy_type_object_constructor_box_C_1"),
            ],
        )

    def test_collect_merges_legacy_v2_vref_descriptors_by_target_and_actual(self):
        ir = '''
@"__cy_module_a_interface_abi_manifest" = constant {i64, i64, i64, i8*, i64, i8*, i64, i8*} {i64 1, i64 1, i64 2, i8* bitcast ([2 x {i64, i64, i64, i64, i8**, i8**}*]* @"__cy_module_a_vref_witness_descriptors" to i8*), i64 0, i8* null, i64 0, i8* null}
@"__cy_module_a_vref_witness_descriptors" = constant [2 x {i64, i64, i64, i64, i8**, i8**}*] [{i64, i64, i64, i64, i8**, i8**}* @"__cy_vtable_A_as_I_descriptor", {i64, i64, i64, i64, i8**, i8**}* @"__cy_vtable_B_as_I_descriptor"]
@"__cy_vtable_A_as_I_descriptor" = internal constant {i64, i64, i64, i64, i8**, i8**} {i64 2, i64 11, i64 1, i64 101, i8** getelementptr ([1 x i8*], [1 x i8*]* @"__cy_vtable_A_as_I_slots", i32 0, i32 0), i8** getelementptr ([1 x i8*], [1 x i8*]* @"__cy_vtable_A_as_I_clean_slots", i32 0, i32 0)}
@"__cy_vtable_B_as_I_descriptor" = internal constant {i64, i64, i64, i64, i8**, i8**} {i64 2, i64 11, i64 1, i64 102, i8** getelementptr ([1 x i8*], [1 x i8*]* @"__cy_vtable_B_as_I_slots", i32 0, i32 0), i8** getelementptr ([1 x i8*], [1 x i8*]* @"__cy_vtable_B_as_I_clean_slots", i32 0, i32 0)}
'''
        collection = collect_interface_abi_manifests([ir])

        self.assertEqual(
            [
                (descriptor.target_key_hash, descriptor.slot_count, descriptor.actual_type_id)
                for descriptor in collection.vref_descriptor_headers
            ],
            [(11, 1, 101), (11, 1, 102)],
        )
        self.assertEqual(
            [
                (descriptor.target_key_hash, descriptor.actual_type_id, descriptor.slot_count, descriptor.symbols)
                for descriptor in collection.merged_vref_descriptors
            ],
            [
                (11, 101, 1, ("__cy_vtable_A_as_I_descriptor",)),
                (11, 102, 1, ("__cy_vtable_B_as_I_descriptor",)),
            ],
        )

    def test_collect_rejects_conflicting_legacy_v2_vref_slot_count(self):
        first = '''
@"__cy_module_a_interface_abi_manifest" = constant {i64, i64, i64, i8*, i64, i8*, i64, i8*} {i64 1, i64 1, i64 1, i8* bitcast ([1 x {i64, i64, i64, i64, i8**, i8**}*]* @"__cy_module_a_vref_witness_descriptors" to i8*), i64 0, i8* null, i64 0, i8* null}
@"__cy_module_a_vref_witness_descriptors" = constant [1 x {i64, i64, i64, i64, i8**, i8**}*] [{i64, i64, i64, i64, i8**, i8**}* @"__cy_vtable_A_as_I_descriptor"]
@"__cy_vtable_A_as_I_descriptor" = internal constant {i64, i64, i64, i64, i8**, i8**} {i64 2, i64 11, i64 1, i64 101, i8** getelementptr ([1 x i8*], [1 x i8*]* @"__cy_vtable_A_as_I_slots", i32 0, i32 0), i8** getelementptr ([1 x i8*], [1 x i8*]* @"__cy_vtable_A_as_I_clean_slots", i32 0, i32 0)}
'''
        second = '''
@"__cy_module_b_interface_abi_manifest" = constant {i64, i64, i64, i8*, i64, i8*, i64, i8*} {i64 1, i64 2, i64 1, i8* bitcast ([1 x {i64, i64, i64, i64, i8**, i8**}*]* @"__cy_module_b_vref_witness_descriptors" to i8*), i64 0, i8* null, i64 0, i8* null}
@"__cy_module_b_vref_witness_descriptors" = constant [1 x {i64, i64, i64, i64, i8**, i8**}*] [{i64, i64, i64, i64, i8**, i8**}* @"__cy_vtable_A_as_I_descriptor"]
@"__cy_vtable_A_as_I_descriptor" = internal constant {i64, i64, i64, i64, i8**, i8**} {i64 2, i64 11, i64 2, i64 101, i8** getelementptr ([2 x i8*], [2 x i8*]* @"__cy_vtable_A_as_I_slots", i32 0, i32 0), i8** getelementptr ([2 x i8*], [2 x i8*]* @"__cy_vtable_A_as_I_clean_slots", i32 0, i32 0)}
'''

        with self.assertRaisesRegex(ValueError, "conflicting vref witness descriptor slot count"):
            collect_interface_abi_manifests([first, second])

    def test_materialize_vref_witness_lookup_index_clones_linked_entries(self):
        main_ir = '''
@"__cy_module_main_interface_abi_manifest" = constant {i64, i64, i64, i8*, i64, i8*, i64, i8*} {i64 1, i64 1, i64 0, i8* null, i64 0, i8* null, i64 0, i8* null}
'''
        dependency_ir = '''
@"dep_slots" = external constant [1 x i8*]
@"dep_clean_slots" = external constant [1 x i8*]
@"__cy_module_dep_interface_abi_manifest" = constant {i64, i64, i64, i8*, i64, i8*, i64, i8*} {i64 1, i64 2, i64 1, i8* bitcast ([1 x {i64, i64, i64, i64, i8**, i8**}*]* @"__cy_module_dep_vref_witness_descriptors" to i8*), i64 0, i8* null, i64 0, i8* null}
@"__cy_module_dep_vref_witness_descriptors" = constant [1 x {i64, i64, i64, i64, i8**, i8**}*] [{i64, i64, i64, i64, i8**, i8**}* @"__cy_vtable_Dep_as_I_descriptor"]
@"__cy_vtable_Dep_as_I_descriptor" = internal constant {i64, i64, i64, i64, i8**, i8**} {i64 2, i64 11, i64 1, i64 101, i8** getelementptr ([1 x i8*], [1 x i8*]* @"dep_slots", i32 0, i32 0), i8** getelementptr ([1 x i8*], [1 x i8*]* @"dep_clean_slots", i32 0, i32 0)}
'''
        main_collection = collect_interface_abi_manifests([main_ir])
        linkable_collection = collect_interface_abi_manifests([main_ir, dependency_ir])

        rewritten = materialize_linked_vref_witness_lookup_index(
            main_ir,
            main_collection=main_collection,
            linkable_collection=linkable_collection,
        )

        self.assertIn('@"__cy_linked_vref_witness_11_101" = internal constant {i8**, i8**, i64, i64}', rewritten)
        self.assertIn('@"__cy_vref_witness_lookup_entries_data" = internal constant [1 x {i64, i64, {i8**, i8**, i64, i64}*}]', rewritten)
        self.assertIn('{i64, i64, {i8**, i8**, i64, i64}*} {i64 11, i64 101, {i8**, i8**, i64, i64}* @"__cy_linked_vref_witness_11_101"}', rewritten)
        self.assertIn('@"__cy_vref_witness_lookup_entry_count" = internal constant i64 1', rewritten)

    def test_materialize_vref_witness_lookup_index_skips_internal_linked_slots(self):
        main_ir = '''
@"__cy_module_main_interface_abi_manifest" = constant {i64, i64, i64, i8*, i64, i8*, i64, i8*} {i64 1, i64 1, i64 0, i8* null, i64 0, i8* null, i64 0, i8* null}
'''
        dependency_ir = '''
@"dep_slots" = internal constant [1 x i8*] [i8* null]
@"dep_clean_slots" = internal constant [1 x i8*] [i8* null]
@"__cy_module_dep_interface_abi_manifest" = constant {i64, i64, i64, i8*, i64, i8*, i64, i8*} {i64 1, i64 2, i64 1, i8* bitcast ([1 x {i64, i64, i64, i64, i8**, i8**}*]* @"__cy_module_dep_vref_witness_descriptors" to i8*), i64 0, i8* null, i64 0, i8* null}
@"__cy_module_dep_vref_witness_descriptors" = constant [1 x {i64, i64, i64, i64, i8**, i8**}*] [{i64, i64, i64, i64, i8**, i8**}* @"__cy_vtable_Dep_as_I_descriptor"]
@"__cy_vtable_Dep_as_I_descriptor" = internal constant {i64, i64, i64, i64, i8**, i8**} {i64 2, i64 11, i64 1, i64 101, i8** getelementptr ([1 x i8*], [1 x i8*]* @"dep_slots", i32 0, i32 0), i8** getelementptr ([1 x i8*], [1 x i8*]* @"dep_clean_slots", i32 0, i32 0)}
'''
        main_collection = collect_interface_abi_manifests([main_ir])
        linkable_collection = collect_interface_abi_manifests([main_ir, dependency_ir])

        self.assertEqual(len(linkable_collection.merged_vref_descriptors), 1)
        self.assertIsNone(linkable_collection.merged_vref_descriptors[0].legacy_slots_external_pointer_ir)
        self.assertIsNone(linkable_collection.merged_vref_descriptors[0].clean_slots_external_pointer_ir)
        rewritten = materialize_linked_vref_witness_lookup_index(
            main_ir,
            main_collection=main_collection,
            linkable_collection=linkable_collection,
        )

        self.assertEqual(rewritten, main_ir)
        self.assertNotIn("__cy_linked_vref_witness_11_101", rewritten)

    def test_materialize_vref_witness_lookup_index_uses_external_v3_handle(self):
        main_ir = '''
@"__cy_module_main_interface_abi_manifest" = constant {i64, i64, i64, i8*, i64, i8*, i64, i8*} {i64 1, i64 1, i64 0, i8* null, i64 0, i8* null, i64 0, i8* null}
'''
        dependency_ir = '''
@"dep_slots" = internal constant [1 x i8*] [i8* null]
@"dep_clean_slots" = internal constant [1 x i8*] [i8* null]
@"__cy_vref_witness_vtable_dep_11_101" = constant {i8**, i8**, i64, i64} {i8** getelementptr ([1 x i8*], [1 x i8*]* @"dep_slots", i32 0, i32 0), i8** getelementptr ([1 x i8*], [1 x i8*]* @"dep_clean_slots", i32 0, i32 0), i64 1, i64 101}
@"__cy_module_dep_interface_abi_manifest" = constant {i64, i64, i64, i8*, i64, i8*, i64, i8*} {i64 1, i64 2, i64 1, i8* bitcast ([1 x {i64, i64, i64, i64, i8**, i8**, {i8**, i8**, i64, i64}*}*]* @"__cy_module_dep_vref_witness_descriptors" to i8*), i64 0, i8* null, i64 0, i8* null}
@"__cy_module_dep_vref_witness_descriptors" = constant [1 x {i64, i64, i64, i64, i8**, i8**, {i8**, i8**, i64, i64}*}*] [{i64, i64, i64, i64, i8**, i8**, {i8**, i8**, i64, i64}*}* @"__cy_vtable_Dep_as_I_descriptor"]
@"__cy_vtable_Dep_as_I_descriptor" = internal constant {i64, i64, i64, i64, i8**, i8**, {i8**, i8**, i64, i64}*} {i64 3, i64 11, i64 1, i64 101, i8** getelementptr ([1 x i8*], [1 x i8*]* @"dep_slots", i32 0, i32 0), i8** getelementptr ([1 x i8*], [1 x i8*]* @"dep_clean_slots", i32 0, i32 0), {i8**, i8**, i64, i64}* @"__cy_vref_witness_vtable_dep_11_101"}
'''
        main_collection = collect_interface_abi_manifests([main_ir])
        linkable_collection = collect_interface_abi_manifests([main_ir, dependency_ir])

        self.assertEqual(len(linkable_collection.merged_vref_descriptors), 1)
        descriptor = linkable_collection.merged_vref_descriptors[0]
        self.assertIsNone(descriptor.legacy_slots_external_pointer_ir)
        self.assertIsNone(descriptor.clean_slots_external_pointer_ir)
        self.assertEqual(descriptor.vtable_handle_symbol, "__cy_vref_witness_vtable_dep_11_101")
        self.assertIsNotNone(descriptor.vtable_handle_external_pointer_ir)

        rewritten = materialize_linked_vref_witness_lookup_index(
            main_ir,
            main_collection=main_collection,
            linkable_collection=linkable_collection,
        )

        self.assertNotIn("__cy_linked_vref_witness_11_101", rewritten)
        self.assertIn(
            '@"__cy_vref_witness_vtable_dep_11_101" = external constant {i8**, i8**, i64, i64}',
            rewritten,
        )
        self.assertIn(
            '{i64, i64, {i8**, i8**, i64, i64}*} {i64 11, i64 101, '
            '{i8**, i8**, i64, i64}* @"__cy_vref_witness_vtable_dep_11_101"}',
            rewritten,
        )

    def test_collect_manifests_rejects_conflicting_duplicate_symbol(self):
        first = '''
@"__cy_module_case_interface_abi_manifest" = constant {i64, i64, i64, i8*, i64, i8*, i64, i8*} {i64 1, i64 1, i64 0, i8* null, i64 0, i8* null, i64 0, i8* null}
'''
        second = '''
@"__cy_module_case_interface_abi_manifest" = constant {i64, i64, i64, i8*, i64, i8*, i64, i8*} {i64 1, i64 2, i64 0, i8* null, i64 0, i8* null, i64 0, i8* null}
'''
        with self.assertRaisesRegex(ValueError, "conflicting interface ABI manifest"):
            collect_interface_abi_manifests([first, second])

    def test_collect_preserves_same_descriptor_symbol_from_distinct_manifests(self):
        first = '''
@"__cy_module_a_interface_abi_manifest" = constant {i64, i64, i64, i8*, i64, i8*, i64, i8*} {i64 1, i64 1, i64 1, i8* bitcast ([1 x {i64, i64, i64, i8**, i8**}*]* @"__cy_module_a_vref_witness_descriptors" to i8*), i64 0, i8* null, i64 0, i8* null}
@"__cy_module_a_vref_witness_descriptors" = constant [1 x {i64, i64, i64, i8**, i8**}*] [{i64, i64, i64, i8**, i8**}* @"__cy_vtable_Impl_as_I_descriptor"]
@"__cy_vtable_Impl_as_I_descriptor" = internal constant {i64, i64, i64, i8**, i8**} {i64 1, i64 1, i64 1, i8** getelementptr ([1 x i8*], [1 x i8*]* @"__cy_vtable_Impl_as_I_slots", i32 0, i32 0), i8** getelementptr ([1 x i8*], [1 x i8*]* @"__cy_vtable_Impl_as_I_clean_slots", i32 0, i32 0)}
'''
        second = '''
@"__cy_module_b_interface_abi_manifest" = constant {i64, i64, i64, i8*, i64, i8*, i64, i8*} {i64 1, i64 2, i64 1, i8* bitcast ([1 x {i64, i64, i64, i8**, i8**}*]* @"__cy_module_b_vref_witness_descriptors" to i8*), i64 0, i8* null, i64 0, i8* null}
@"__cy_module_b_vref_witness_descriptors" = constant [1 x {i64, i64, i64, i8**, i8**}*] [{i64, i64, i64, i8**, i8**}* @"__cy_vtable_Impl_as_I_descriptor"]
@"__cy_vtable_Impl_as_I_descriptor" = internal constant {i64, i64, i64, i8**, i8**} {i64 1, i64 1, i64 2, i8** getelementptr ([1 x i8*], [1 x i8*]* @"__cy_vtable_Impl_as_I_slots", i32 0, i32 0), i8** getelementptr ([1 x i8*], [1 x i8*]* @"__cy_vtable_Impl_as_I_clean_slots", i32 0, i32 0)}
'''
        collection = collect_interface_abi_manifests([first, second])

        self.assertEqual(collection.vref_descriptors, (
            "__cy_vtable_Impl_as_I_descriptor",
            "__cy_vtable_Impl_as_I_descriptor",
        ))

    def test_collect_discovers_quoted_module_result_layout_index(self):
        ir = '''
declare void @"__cy_type_object_result_drop_case_Dog"(i8*)
@"__cy_module_case_interface_abi_manifest" = constant {i64, i64, i64, i8*, i64, i8*, i64, i8*} {i64 1, i64 123, i64 0, i8* null, i64 0, i8* null, i64 0, i8* null}
@"__cy_module_case_type_object_result_layout_count" = constant i64 1
@"__cy_module_case_type_object_result_layouts" = constant [1 x {i64, i64, i64, i64, i8*}*] [{i64, i64, i64, i64, i8*}* @"__cy_type_object_result_layout_case_Dog"]
@"__cy_type_object_result_layout_case_Dog" = internal constant {i64, i64, i64, i64, i8*} {i64 1, i64 301, i64 16, i64 8, i8* bitcast (void (i8*)* @"__cy_type_object_result_drop_case_Dog" to i8*)}
'''
        collection = collect_interface_abi_manifests([ir])

        self.assertEqual(collection.result_layouts, ("__cy_type_object_result_layout_case_Dog",))
        self.assertEqual(len(collection.result_layout_headers), 1)
        layout = collection.result_layout_headers[0]
        self.assertEqual(layout.symbol, "__cy_type_object_result_layout_case_Dog")
        self.assertEqual(layout.abi_version, 1)
        self.assertEqual(layout.actual_type_id, 301)
        self.assertEqual(layout.size, 16)
        self.assertEqual(layout.align, 8)
        self.assertEqual(layout.drop_helper_symbol, "__cy_type_object_result_drop_case_Dog")
        self.assertEqual(
            [
                (layout.actual_type_id, layout.size, layout.align, layout.drop_helper_symbol, layout.symbols)
                for layout in collection.merged_result_layouts
            ],
            [
                (
                    301,
                    16,
                    8,
                    "__cy_type_object_result_drop_case_Dog",
                    ("__cy_type_object_result_layout_case_Dog",),
                ),
            ],
        )

    def test_collect_merges_matching_result_layouts_by_actual_type_id(self):
        first = '''
@"__cy_module_a_interface_abi_manifest" = constant {i64, i64, i64, i8*, i64, i8*, i64, i8*} {i64 1, i64 1, i64 0, i8* null, i64 0, i8* null, i64 0, i8* null}
@"__cy_module_a_type_object_result_layout_count" = constant i64 1
@"__cy_module_a_type_object_result_layouts" = constant [1 x {i64, i64, i64, i64, i8*}*] [{i64, i64, i64, i64, i8*}* @"__cy_type_object_result_layout_a_Dog"]
@"__cy_type_object_result_layout_a_Dog" = internal constant {i64, i64, i64, i64, i8*} {i64 1, i64 301, i64 24, i64 8, i8* bitcast (void (i8*)* @"__cy_type_object_result_drop_shared_Dog" to i8*)}
'''
        second = '''
@"__cy_module_b_interface_abi_manifest" = constant {i64, i64, i64, i8*, i64, i8*, i64, i8*} {i64 1, i64 2, i64 0, i8* null, i64 0, i8* null, i64 0, i8* null}
@"__cy_module_b_type_object_result_layout_count" = constant i64 1
@"__cy_module_b_type_object_result_layouts" = constant [1 x {i64, i64, i64, i64, i8*}*] [{i64, i64, i64, i64, i8*}* @"__cy_type_object_result_layout_b_Dog"]
@"__cy_type_object_result_layout_b_Dog" = internal constant {i64, i64, i64, i64, i8*} {i64 1, i64 301, i64 24, i64 8, i8* bitcast (void (i8*)* @"__cy_type_object_result_drop_shared_Dog" to i8*)}
'''
        collection = collect_interface_abi_manifests([first, second])

        self.assertEqual(collection.result_layouts, (
            "__cy_type_object_result_layout_a_Dog",
            "__cy_type_object_result_layout_b_Dog",
        ))
        self.assertEqual(
            [
                (layout.actual_type_id, layout.size, layout.align, layout.drop_helper_symbol, layout.symbols)
                for layout in collection.merged_result_layouts
            ],
            [
                (
                    301,
                    24,
                    8,
                    "__cy_type_object_result_drop_shared_Dog",
                    (
                        "__cy_type_object_result_layout_a_Dog",
                        "__cy_type_object_result_layout_b_Dog",
                    ),
                ),
            ],
        )

    def test_materialize_result_layout_index_clones_linked_unknown_layout(self):
        main_ir = '''
declare void @"__cy_type_object_result_drop_a_A"(i8*)
@"__cy_module_a_interface_abi_manifest" = constant {i64, i64, i64, i8*, i64, i8*, i64, i8*} {i64 1, i64 1, i64 0, i8* null, i64 0, i8* null, i64 0, i8* null}
@"__cy_type_object_result_layout_count" = internal constant i64 1
@"__cy_type_object_result_layouts" = internal constant [1 x {i64, i64, i64, i64, i8*}*] [{i64, i64, i64, i64, i8*}* @"__cy_type_object_result_layout_a_A"]
@"__cy_module_a_type_object_result_layout_count" = constant i64 1
@"__cy_module_a_type_object_result_layouts" = constant [1 x {i64, i64, i64, i64, i8*}*] [{i64, i64, i64, i64, i8*}* @"__cy_type_object_result_layout_a_A"]
@"__cy_type_object_result_layout_a_A" = internal constant {i64, i64, i64, i64, i8*} {i64 1, i64 301, i64 16, i64 8, i8* bitcast (void (i8*)* @"__cy_type_object_result_drop_a_A" to i8*)}
'''
        dependency_ir = '''
@"__cy_module_b_interface_abi_manifest" = constant {i64, i64, i64, i8*, i64, i8*, i64, i8*} {i64 1, i64 2, i64 0, i8* null, i64 0, i8* null, i64 0, i8* null}
@"__cy_module_b_type_object_result_layout_count" = constant i64 1
@"__cy_module_b_type_object_result_layouts" = constant [1 x {i64, i64, i64, i64, i8*}*] [{i64, i64, i64, i64, i8*}* @"__cy_type_object_result_layout_b_B"]
@"__cy_type_object_result_layout_b_B" = internal constant {i64, i64, i64, i64, i8*} {i64 1, i64 302, i64 32, i64 8, i8* bitcast (void (i8*)* @"__cy_type_object_result_drop_b_B" to i8*)}
'''
        rewritten = materialize_linked_type_object_result_layout_index(
            main_ir,
            main_collection=collect_interface_abi_manifests([main_ir]),
            linkable_collection=collect_interface_abi_manifests([main_ir, dependency_ir]),
        )

        self.assertIn('declare void @"__cy_type_object_result_drop_b_B"(i8*)', rewritten)
        self.assertIn('@"__cy_type_object_result_layout_count" = internal constant i64 2', rewritten)
        self.assertIn(
            '{i64, i64, i64, i64, i8*}* @"__cy_type_object_result_layout_a_A", '
            '{i64, i64, i64, i64, i8*}* @"__cy_linked_type_object_result_layout_302"',
            rewritten,
        )
        self.assertIn(
            '@"__cy_linked_type_object_result_layout_302" = internal constant '
            '{i64, i64, i64, i64, i8*} {i64 1, i64 302, i64 32, i64 8, '
            'i8* bitcast (void (i8*)* @"__cy_type_object_result_drop_b_B" to i8*)}',
            rewritten,
        )
        self.assertNotIn(
            '{i64, i64, i64, i64, i8*}* @"__cy_type_object_result_layout_b_B"',
            rewritten,
        )

    def test_materialize_result_layout_index_clones_opaque_pointer_layout(self):
        main_ir = '''
@__cy_module_a_interface_abi_manifest = constant { i64, i64, i64, ptr, i64, ptr, i64, ptr } { i64 1, i64 1, i64 0, ptr null, i64 0, ptr null, i64 0, ptr null }
'''
        dependency_ir = '''
define void @__cy_type_object_result_drop_b_B(ptr %.1) {
entry:
  ret void
}
@__cy_module_b_interface_abi_manifest = constant { i64, i64, i64, ptr, i64, ptr, i64, ptr } { i64 1, i64 2, i64 0, ptr null, i64 0, ptr null, i64 0, ptr null }
@__cy_module_b_type_object_result_layout_count = constant i64 1
@__cy_module_b_type_object_result_layouts = constant [1 x ptr] [ptr @__cy_type_object_result_layout_b_B]
@__cy_type_object_result_layout_b_B = internal constant { i64, i64, i64, i64, ptr } { i64 1, i64 302, i64 32, i64 8, ptr @__cy_type_object_result_drop_b_B }
'''
        rewritten = materialize_linked_type_object_result_layout_index(
            main_ir,
            main_collection=collect_interface_abi_manifests([main_ir]),
            linkable_collection=collect_interface_abi_manifests([main_ir, dependency_ir]),
        )

        self.assertIn('declare void @"__cy_type_object_result_drop_b_B"(i8*)', rewritten)
        self.assertIn('@"__cy_type_object_result_layout_count" = internal constant i64 1', rewritten)
        self.assertIn(
            '@"__cy_type_object_result_layouts" = internal constant '
            '[1 x {i64, i64, i64, i64, i8*}*]',
            rewritten,
        )
        self.assertIn('@"__cy_linked_type_object_result_layout_302" = internal constant', rewritten)
        self.assertNotIn('@__cy_type_object_result_layout_b_B = internal constant', rewritten)

    def test_collect_rejects_conflicting_result_layout_for_same_actual_type_id(self):
        first = '''
@"__cy_module_a_interface_abi_manifest" = constant {i64, i64, i64, i8*, i64, i8*, i64, i8*} {i64 1, i64 1, i64 0, i8* null, i64 0, i8* null, i64 0, i8* null}
@"__cy_module_a_type_object_result_layout_count" = constant i64 1
@"__cy_module_a_type_object_result_layouts" = constant [1 x {i64, i64, i64, i64, i8*}*] [{i64, i64, i64, i64, i8*}* @"__cy_type_object_result_layout_a_Dog"]
@"__cy_type_object_result_layout_a_Dog" = internal constant {i64, i64, i64, i64, i8*} {i64 1, i64 301, i64 24, i64 8, i8* bitcast (void (i8*)* @"__cy_type_object_result_drop_shared_Dog" to i8*)}
'''
        second = '''
@"__cy_module_b_interface_abi_manifest" = constant {i64, i64, i64, i8*, i64, i8*, i64, i8*} {i64 1, i64 2, i64 0, i8* null, i64 0, i8* null, i64 0, i8* null}
@"__cy_module_b_type_object_result_layout_count" = constant i64 1
@"__cy_module_b_type_object_result_layouts" = constant [1 x {i64, i64, i64, i64, i8*}*] [{i64, i64, i64, i64, i8*}* @"__cy_type_object_result_layout_b_Dog"]
@"__cy_type_object_result_layout_b_Dog" = internal constant {i64, i64, i64, i64, i8*} {i64 1, i64 301, i64 32, i64 8, i8* bitcast (void (i8*)* @"__cy_type_object_result_drop_shared_Dog" to i8*)}
'''
        with self.assertRaisesRegex(ValueError, "conflicting type-object result layout"):
            collect_interface_abi_manifests([first, second])

    def test_collect_merges_type_object_tables_by_abi_identity(self):
        first = '''
@"__cy_module_a_interface_abi_manifest" = constant {i64, i64, i64, i8*, i64, i8*, i64, i8*} {i64 1, i64 1, i64 0, i8* null, i64 1, i8* bitcast ([1 x {i64, i64, i64, i64, i8*}*]* @"__cy_module_a_type_object_static_witness_tables" to i8*), i64 1, i8* bitcast ([1 x {i64, i64, i64, i64, i8*}*]* @"__cy_module_a_type_object_constructor_tables" to i8*)}
@"__cy_module_a_type_object_static_witness_tables" = constant [1 x {i64, i64, i64, i64, i8*}*] [{i64, i64, i64, i64, i8*}* @"__cy_type_object_static_witness_A_version_0"]
@"__cy_module_a_type_object_constructor_tables" = constant [1 x {i64, i64, i64, i64, i8*}*] [{i64, i64, i64, i64, i8*}* @"__cy_type_object_constructor_witness_A_0"]
@"__cy_type_object_static_witness_A_version_0" = internal constant {i64, i64, i64, i64, i8*} {i64 1, i64 11, i64 12, i64 1, i8* bitcast ([1 x {i64, i8*}]* @"__cy_type_object_static_witness_A_version_0_entries" to i8*)}
@"__cy_type_object_constructor_witness_A_0" = internal constant {i64, i64, i64, i64, i8*} {i64 1, i64 21, i64 0, i64 1, i8* bitcast ([1 x {i64, i64, i8*}]* @"__cy_type_object_constructor_witness_A_0_entries" to i8*)}
@"__cy_type_object_static_witness_A_version_0_entries" = internal constant [1 x {i64, i8*}] [{i64, i8*} {i64 201, i8* bitcast (i64 ()* @"A__version" to i8*)}]
@"__cy_type_object_constructor_witness_A_0_entries" = internal constant [1 x {i64, i64, i8*}] [{i64, i64, i8*} {i64 301, i64 0, i8* bitcast (void (i64*, i8*, i64)* @"__cy_type_object_constructor_box_A_0" to i8*)}]
'''
        second = '''
@"__cy_module_b_interface_abi_manifest" = constant {i64, i64, i64, i8*, i64, i8*, i64, i8*} {i64 1, i64 2, i64 0, i8* null, i64 1, i8* bitcast ([1 x {i64, i64, i64, i64, i8*}*]* @"__cy_module_b_type_object_static_witness_tables" to i8*), i64 1, i8* bitcast ([1 x {i64, i64, i64, i64, i8*}*]* @"__cy_module_b_type_object_constructor_tables" to i8*)}
@"__cy_module_b_type_object_static_witness_tables" = constant [1 x {i64, i64, i64, i64, i8*}*] [{i64, i64, i64, i64, i8*}* @"__cy_type_object_static_witness_B_version_0"]
@"__cy_module_b_type_object_constructor_tables" = constant [1 x {i64, i64, i64, i64, i8*}*] [{i64, i64, i64, i64, i8*}* @"__cy_type_object_constructor_witness_B_0"]
@"__cy_type_object_static_witness_B_version_0" = internal constant {i64, i64, i64, i64, i8*} {i64 1, i64 11, i64 12, i64 1, i8* bitcast ([1 x {i64, i8*}]* @"__cy_type_object_static_witness_B_version_0_entries" to i8*)}
@"__cy_type_object_constructor_witness_B_0" = internal constant {i64, i64, i64, i64, i8*} {i64 1, i64 21, i64 0, i64 1, i8* bitcast ([1 x {i64, i64, i8*}]* @"__cy_type_object_constructor_witness_B_0_entries" to i8*)}
@"__cy_type_object_static_witness_B_version_0_entries" = internal constant [1 x {i64, i8*}] [{i64, i8*} {i64 202, i8* bitcast (i64 ()* @"B__version" to i8*)}]
@"__cy_type_object_constructor_witness_B_0_entries" = internal constant [1 x {i64, i64, i8*}] [{i64, i64, i8*} {i64 302, i64 1, i8* bitcast (void (i64*, i8*, i64)* @"__cy_type_object_constructor_box_B_1" to i8*)}]
'''
        collection = collect_interface_abi_manifests([first, second])

        self.assertEqual(len(collection.merged_static_tables), 1)
        static_group = collection.merged_static_tables[0]
        self.assertEqual((static_group.target_key_hash, static_group.member_key_hash), (11, 12))
        self.assertEqual(static_group.table_symbols, (
            "__cy_type_object_static_witness_A_version_0",
            "__cy_type_object_static_witness_B_version_0",
        ))
        self.assertEqual(
            [(entry.actual_type_id, entry.function_symbol) for entry in static_group.entries],
            [(201, "A__version"), (202, "B__version")],
        )
        self.assertEqual(len(collection.merged_constructor_tables), 1)
        constructor_group = collection.merged_constructor_tables[0]
        self.assertEqual(constructor_group.target_key_hash, 21)
        self.assertEqual(constructor_group.table_symbols, (
            "__cy_type_object_constructor_witness_A_0",
            "__cy_type_object_constructor_witness_B_0",
        ))
        self.assertEqual(
            [
                (entry.actual_type_id, entry.result_indices, entry.boxed_constructor_helper_symbol)
                for entry in constructor_group.entries
            ],
            [
                (301, (0,), "__cy_type_object_constructor_box_A_0"),
                (302, (1,), "__cy_type_object_constructor_box_B_1"),
            ],
        )

    def test_collect_rejects_conflicting_merged_static_entry(self):
        first = '''
@"__cy_module_a_interface_abi_manifest" = constant {i64, i64, i64, i8*, i64, i8*, i64, i8*} {i64 1, i64 1, i64 0, i8* null, i64 1, i8* bitcast ([1 x {i64, i64, i64, i64, i8*}*]* @"__cy_module_a_type_object_static_witness_tables" to i8*), i64 0, i8* null}
@"__cy_module_a_type_object_static_witness_tables" = constant [1 x {i64, i64, i64, i64, i8*}*] [{i64, i64, i64, i64, i8*}* @"__cy_type_object_static_witness_A_version_0"]
@"__cy_type_object_static_witness_A_version_0" = internal constant {i64, i64, i64, i64, i8*} {i64 1, i64 11, i64 12, i64 1, i8* bitcast ([1 x {i64, i8*}]* @"__cy_type_object_static_witness_A_version_0_entries" to i8*)}
@"__cy_type_object_static_witness_A_version_0_entries" = internal constant [1 x {i64, i8*}] [{i64, i8*} {i64 201, i8* bitcast (i64 ()* @"A__version" to i8*)}]
'''
        second = '''
@"__cy_module_b_interface_abi_manifest" = constant {i64, i64, i64, i8*, i64, i8*, i64, i8*} {i64 1, i64 2, i64 0, i8* null, i64 1, i8* bitcast ([1 x {i64, i64, i64, i64, i8*}*]* @"__cy_module_b_type_object_static_witness_tables" to i8*), i64 0, i8* null}
@"__cy_module_b_type_object_static_witness_tables" = constant [1 x {i64, i64, i64, i64, i8*}*] [{i64, i64, i64, i64, i8*}* @"__cy_type_object_static_witness_B_version_0"]
@"__cy_type_object_static_witness_B_version_0" = internal constant {i64, i64, i64, i64, i8*} {i64 1, i64 11, i64 12, i64 1, i8* bitcast ([1 x {i64, i8*}]* @"__cy_type_object_static_witness_B_version_0_entries" to i8*)}
@"__cy_type_object_static_witness_B_version_0_entries" = internal constant [1 x {i64, i8*}] [{i64, i8*} {i64 201, i8* bitcast (i64 ()* @"B__version" to i8*)}]
'''
        with self.assertRaisesRegex(ValueError, "conflicting type-object static witness entry"):
            collect_interface_abi_manifests([first, second])

    def test_collect_rejects_conflicting_merged_constructor_entry(self):
        first = '''
@"__cy_module_a_interface_abi_manifest" = constant {i64, i64, i64, i8*, i64, i8*, i64, i8*} {i64 1, i64 1, i64 0, i8* null, i64 0, i8* null, i64 1, i8* bitcast ([1 x {i64, i64, i64, i64, i8*}*]* @"__cy_module_a_type_object_constructor_tables" to i8*)}
@"__cy_module_a_type_object_constructor_tables" = constant [1 x {i64, i64, i64, i64, i8*}*] [{i64, i64, i64, i64, i8*}* @"__cy_type_object_constructor_witness_A_0"]
@"__cy_type_object_constructor_witness_A_0" = internal constant {i64, i64, i64, i64, i8*} {i64 1, i64 21, i64 0, i64 1, i8* bitcast ([1 x {i64, i64, i8*}]* @"__cy_type_object_constructor_witness_A_0_entries" to i8*)}
@"__cy_type_object_constructor_witness_A_0_entries" = internal constant [1 x {i64, i64, i8*}] [{i64, i64, i8*} {i64 301, i64 0, i8* bitcast (void (i64*, i8*, i64)* @"__cy_type_object_constructor_box_A_0" to i8*)}]
'''
        second = '''
@"__cy_module_b_interface_abi_manifest" = constant {i64, i64, i64, i8*, i64, i8*, i64, i8*} {i64 1, i64 2, i64 0, i8* null, i64 0, i8* null, i64 1, i8* bitcast ([1 x {i64, i64, i64, i64, i8*}*]* @"__cy_module_b_type_object_constructor_tables" to i8*)}
@"__cy_module_b_type_object_constructor_tables" = constant [1 x {i64, i64, i64, i64, i8*}*] [{i64, i64, i64, i64, i8*}* @"__cy_type_object_constructor_witness_B_0"]
@"__cy_type_object_constructor_witness_B_0" = internal constant {i64, i64, i64, i64, i8*} {i64 1, i64 21, i64 0, i64 1, i8* bitcast ([1 x {i64, i64, i8*}]* @"__cy_type_object_constructor_witness_B_0_entries" to i8*)}
@"__cy_type_object_constructor_witness_B_0_entries" = internal constant [1 x {i64, i64, i8*}] [{i64, i64, i8*} {i64 301, i64 1, i8* bitcast (void (i64*, i8*, i64)* @"__cy_type_object_constructor_box_B_1" to i8*)}]
'''
        with self.assertRaisesRegex(ValueError, "conflicting type-object constructor witness entry"):
            collect_interface_abi_manifests([first, second])

    def test_collect_allows_constructor_result_index_to_vary_for_same_boxed_helper(self):
        first = '''
@"__cy_module_a_interface_abi_manifest" = constant {i64, i64, i64, i8*, i64, i8*, i64, i8*} {i64 1, i64 1, i64 0, i8* null, i64 0, i8* null, i64 1, i8* bitcast ([1 x {i64, i64, i64, i64, i8*}*]* @"__cy_module_a_type_object_constructor_tables" to i8*)}
@"__cy_module_a_type_object_constructor_tables" = constant [1 x {i64, i64, i64, i64, i8*}*] [{i64, i64, i64, i64, i8*}* @"__cy_type_object_constructor_witness_A_0"]
@"__cy_type_object_constructor_witness_A_0" = internal constant {i64, i64, i64, i64, i8*} {i64 1, i64 21, i64 0, i64 1, i8* bitcast ([1 x {i64, i64, i8*}]* @"__cy_type_object_constructor_witness_A_0_entries" to i8*)}
@"__cy_type_object_constructor_witness_A_0_entries" = internal constant [1 x {i64, i64, i8*}] [{i64, i64, i8*} {i64 301, i64 0, i8* bitcast (void (i64*, i8*, i64)* @"__cy_type_object_constructor_box_A" to i8*)}]
'''
        second = '''
@"__cy_module_b_interface_abi_manifest" = constant {i64, i64, i64, i8*, i64, i8*, i64, i8*} {i64 1, i64 2, i64 0, i8* null, i64 0, i8* null, i64 1, i8* bitcast ([1 x {i64, i64, i64, i64, i8*}*]* @"__cy_module_b_type_object_constructor_tables" to i8*)}
@"__cy_module_b_type_object_constructor_tables" = constant [1 x {i64, i64, i64, i64, i8*}*] [{i64, i64, i64, i64, i8*}* @"__cy_type_object_constructor_witness_B_0"]
@"__cy_type_object_constructor_witness_B_0" = internal constant {i64, i64, i64, i64, i8*} {i64 1, i64 21, i64 0, i64 1, i8* bitcast ([1 x {i64, i64, i8*}]* @"__cy_type_object_constructor_witness_B_0_entries" to i8*)}
@"__cy_type_object_constructor_witness_B_0_entries" = internal constant [1 x {i64, i64, i8*}] [{i64, i64, i8*} {i64 301, i64 4, i8* bitcast (void (i64*, i8*, i64)* @"__cy_type_object_constructor_box_A" to i8*)}]
'''
        collection = collect_interface_abi_manifests([first, second])

        self.assertEqual(len(collection.merged_constructor_tables), 1)
        self.assertEqual(
            [
                (entry.actual_type_id, entry.result_indices, entry.boxed_constructor_helper_symbol)
                for entry in collection.merged_constructor_tables[0].entries
            ],
            [(301, (0, 4), "__cy_type_object_constructor_box_A")],
        )

    def test_materialize_static_tables_inserts_declarations_after_source_header(self):
        main_ir = '''
; ModuleID = "main"
source_filename = "main.cy"
target triple = "arm64-apple-darwin25.3.0"
@"__cy_module_a_interface_abi_manifest" = constant {i64, i64, i64, i8*, i64, i8*, i64, i8*} {i64 1, i64 1, i64 0, i8* null, i64 1, i8* bitcast ([1 x {i64, i64, i64, i64, i8*}*]* @"__cy_module_a_type_object_static_witness_tables" to i8*), i64 0, i8* null}
@"__cy_module_a_type_object_static_witness_tables" = constant [1 x {i64, i64, i64, i64, i8*}*] [{i64, i64, i64, i64, i8*}* @"__cy_type_object_static_witness_A_version_0"]
@"__cy_type_object_static_witness_A_version_0" = internal constant {i64, i64, i64, i64, i8*} {i64 1, i64 11, i64 12, i64 1, i8* bitcast ([1 x {i64, i8*}]* @"__cy_type_object_static_witness_A_version_0_entries" to i8*)}
@"__cy_type_object_static_witness_A_version_0_entries" = internal constant [1 x {i64, i8*}] [{i64, i8*} {i64 201, i8* bitcast (i64 (i64)* @"A__version" to i8*)}]
'''
        dependency_ir = '''
@"__cy_module_b_interface_abi_manifest" = constant {i64, i64, i64, i8*, i64, i8*, i64, i8*} {i64 1, i64 2, i64 0, i8* null, i64 1, i8* bitcast ([1 x {i64, i64, i64, i64, i8*}*]* @"__cy_module_b_type_object_static_witness_tables" to i8*), i64 0, i8* null}
@"__cy_module_b_type_object_static_witness_tables" = constant [1 x {i64, i64, i64, i64, i8*}*] [{i64, i64, i64, i64, i8*}* @"__cy_type_object_static_witness_B_version_0"]
@"__cy_type_object_static_witness_B_version_0" = internal constant {i64, i64, i64, i64, i8*} {i64 1, i64 11, i64 12, i64 1, i8* bitcast ([1 x {i64, i8*}]* @"__cy_type_object_static_witness_B_version_0_entries" to i8*)}
@"__cy_type_object_static_witness_B_version_0_entries" = internal constant [1 x {i64, i8*}] [{i64, i8*} {i64 202, i8* bitcast (i64 (i64)* @"B__version" to i8*)}]
'''
        rewritten = materialize_linked_type_object_static_tables(
            main_ir,
            main_collection=collect_interface_abi_manifests([main_ir]),
            linkable_collection=collect_interface_abi_manifests([main_ir, dependency_ir]),
        )

        self.assertLess(rewritten.index('source_filename = "main.cy"'), rewritten.index('declare i64 @"B__version"(i64)'))
        self.assertLess(rewritten.index('target triple = "arm64-apple-darwin25.3.0"'), rewritten.index('declare i64 @"B__version"(i64)'))
        self.assertLess(
            rewritten.index('declare i64 @"B__version"(i64)'),
            rewritten.index('@"__cy_module_a_interface_abi_manifest"'),
        )
        self.assertIn('i64 2, i8* bitcast ([2 x {i64, i8*}]*', rewritten)
        self.assertIn('i8* bitcast (i64 (i64)* @"B__version" to i8*)', rewritten)

    def test_materialize_static_tables_accepts_opaque_pointer_dependency_ir(self):
        main_ir = '''
@"__cy_module_a_interface_abi_manifest" = constant {i64, i64, i64, i8*, i64, i8*, i64, i8*} {i64 1, i64 1, i64 0, i8* null, i64 1, i8* bitcast ([1 x {i64, i64, i64, i64, i8*}*]* @"__cy_module_a_type_object_static_witness_tables" to i8*), i64 0, i8* null}
@"__cy_module_a_type_object_static_witness_tables" = constant [1 x {i64, i64, i64, i64, i8*}*] [{i64, i64, i64, i64, i8*}* @"__cy_type_object_static_witness_A_version_0"]
@"__cy_type_object_static_witness_A_version_0" = internal constant {i64, i64, i64, i64, i8*} {i64 1, i64 11, i64 12, i64 1, i8* bitcast ([1 x {i64, i8*}]* @"__cy_type_object_static_witness_A_version_0_entries" to i8*)}
@"__cy_type_object_static_witness_A_version_0_entries" = internal constant [1 x {i64, i8*}] [{i64, i8*} {i64 201, i8* bitcast (i64 (i64)* @"A__version" to i8*)}]
'''
        dependency_ir = '''
define i64 @"B__version"(i64 %".1") {
entry:
  %"result" = add i64 %".1", 7
  ret i64 %"result"
}
@"__cy_module_b_interface_abi_manifest" = constant { i64, i64, i64, ptr, i64, ptr, i64, ptr } { i64 1, i64 2, i64 0, ptr null, i64 1, ptr @"__cy_module_b_type_object_static_witness_tables", i64 0, ptr null }
@"__cy_module_b_type_object_static_witness_tables" = constant [1 x ptr] [ptr @"__cy_type_object_static_witness_B_version_0"]
@"__cy_type_object_static_witness_B_version_0" = internal constant { i64, i64, i64, i64, ptr } { i64 1, i64 11, i64 12, i64 1, ptr @"__cy_type_object_static_witness_B_version_0_entries" }
@"__cy_type_object_static_witness_B_version_0_entries" = internal constant [1 x { i64, ptr }] [{ i64, ptr } { i64 202, ptr @"B__version" }]
'''
        rewritten = materialize_linked_type_object_static_tables(
            main_ir,
            main_collection=collect_interface_abi_manifests([main_ir]),
            linkable_collection=collect_interface_abi_manifests([main_ir, dependency_ir]),
        )

        self.assertIn('declare i64 @"B__version"(i64)', rewritten)
        self.assertIn('i8* bitcast (i64 (i64)* @"B__version" to i8*)', rewritten)

    def test_collect_accepts_unquoted_opaque_pointer_ir(self):
        ir = '''
define i64 @B__version(i64 %.1) {
entry:
  ret i64 %.1
}
define void @__cy_type_object_constructor_box_B(ptr %.1, ptr %.2, i64 %.3) {
entry:
  ret void
}
define void @__cy_type_object_result_drop_case_A(ptr %.1) {
entry:
  ret void
}
@__cy_module_case_interface_abi_manifest = constant { i64, i64, i64, ptr, i64, ptr, i64, ptr } { i64 1, i64 123, i64 1, ptr @__cy_module_case_vref_witness_descriptors, i64 1, ptr @__cy_module_case_type_object_static_witness_tables, i64 1, ptr @__cy_module_case_type_object_constructor_tables }
@__cy_module_case_vref_witness_descriptors = constant [1 x ptr] [ptr @__cy_vtable_A_as_I_descriptor]
@__cy_module_case_type_object_static_witness_tables = constant [1 x ptr] [ptr @__cy_type_object_static_witness_A_version_0]
@__cy_module_case_type_object_constructor_tables = constant [1 x ptr] [ptr @__cy_type_object_constructor_witness_A_0]
@__cy_module_case_type_object_result_layout_count = constant i64 1
@__cy_module_case_type_object_result_layouts = constant [1 x ptr] [ptr @__cy_type_object_result_layout_case_A]
@__cy_vtable_A_as_I_descriptor = internal constant { i64, i64, i64, ptr, ptr } { i64 1, i64 2, i64 101, ptr @__cy_vtable_A_as_I_slots, ptr @__cy_vtable_A_as_I_clean_slots }
@__cy_type_object_static_witness_A_version_0 = internal constant { i64, i64, i64, i64, ptr } { i64 1, i64 11, i64 12, i64 1, ptr @__cy_type_object_static_witness_A_version_0_entries }
@__cy_type_object_constructor_witness_A_0 = internal constant { i64, i64, i64, i64, ptr } { i64 1, i64 21, i64 0, i64 1, ptr @__cy_type_object_constructor_witness_A_0_entries }
@__cy_type_object_result_layout_case_A = internal constant { i64, i64, i64, i64, ptr } { i64 1, i64 301, i64 16, i64 8, ptr @__cy_type_object_result_drop_case_A }
@__cy_type_object_static_witness_A_version_0_entries = internal constant [1 x { i64, ptr }] [{ i64, ptr } { i64 201, ptr @B__version }]
@__cy_type_object_constructor_witness_A_0_entries = internal constant [1 x { i64, i64, ptr }] [{ i64, i64, ptr } { i64 301, i64 0, ptr @__cy_type_object_constructor_box_B }]
'''
        collection = collect_interface_abi_manifests([ir])

        self.assertEqual(collection.manifests[0].module_component, "case")
        self.assertEqual(collection.vref_descriptors, ("__cy_vtable_A_as_I_descriptor",))
        self.assertEqual(collection.static_tables, ("__cy_type_object_static_witness_A_version_0",))
        self.assertEqual(collection.constructor_tables, ("__cy_type_object_constructor_witness_A_0",))
        self.assertEqual(collection.vref_descriptor_headers[0].clean_slots_symbol, "__cy_vtable_A_as_I_clean_slots")
        self.assertEqual(collection.static_entries[0].function_symbol, "B__version")
        self.assertEqual(collection.static_entries[0].function_pointer_ir, 'i8* bitcast (i64 (i64)* @"B__version" to i8*)')
        self.assertEqual(collection.constructor_entries[0].boxed_constructor_helper_symbol, "__cy_type_object_constructor_box_B")
        self.assertEqual(collection.result_layouts, ("__cy_type_object_result_layout_case_A",))
        self.assertEqual(collection.result_layout_headers[0].actual_type_id, 301)
        self.assertEqual(collection.result_layout_headers[0].size, 16)
        self.assertEqual(collection.result_layout_headers[0].align, 8)
        self.assertEqual(collection.result_layout_headers[0].drop_helper_symbol, "__cy_type_object_result_drop_case_A")
        self.assertEqual(
            collection.constructor_entries[0].boxed_constructor_helper_pointer_ir,
            'i8* bitcast (void (ptr, ptr, i64)* @"__cy_type_object_constructor_box_B" to i8*)',
        )

    def test_parse_rejects_nonzero_count_with_null_index(self):
        ir = '''
@"__cy_module_bad_interface_abi_manifest" = constant {i64, i64, i64, i8*, i64, i8*, i64, i8*} {i64 1, i64 77, i64 1, i8* null, i64 0, i8* null, i64 0, i8* null}
'''
        with self.assertRaisesRegex(ValueError, "vref index pointer is null"):
            parse_interface_abi_manifests(ir)

    def test_collect_rejects_manifest_count_that_disagrees_with_index_length(self):
        ir = '''
@"__cy_module_bad_interface_abi_manifest" = constant {i64, i64, i64, i8*, i64, i8*, i64, i8*} {i64 1, i64 77, i64 2, i8* bitcast ([1 x {i64, i64, i64, i8**, i8**}*]* @"__cy_module_bad_vref_witness_descriptors" to i8*), i64 0, i8* null, i64 0, i8* null}
@"__cy_module_bad_vref_witness_descriptors" = constant [1 x {i64, i64, i64, i8**, i8**}*] [{i64, i64, i64, i8**, i8**}* @"__cy_vtable_A_as_I_descriptor"]
'''
        with self.assertRaisesRegex(ValueError, "has 1 entries.*declares 2"):
            collect_interface_abi_manifests([ir])

    def test_collect_rejects_unsupported_descriptor_version(self):
        ir = '''
@"__cy_module_bad_interface_abi_manifest" = constant {i64, i64, i64, i8*, i64, i8*, i64, i8*} {i64 1, i64 77, i64 1, i8* bitcast ([1 x {i64, i64, i64, i8**, i8**}*]* @"__cy_module_bad_vref_witness_descriptors" to i8*), i64 0, i8* null, i64 0, i8* null}
@"__cy_module_bad_vref_witness_descriptors" = constant [1 x {i64, i64, i64, i8**, i8**}*] [{i64, i64, i64, i8**, i8**}* @"__cy_vtable_A_as_I_descriptor"]
@"__cy_vtable_A_as_I_descriptor" = internal constant {i64, i64, i64, i8**, i8**} {i64 99, i64 1, i64 1, i8** getelementptr ([1 x i8*], [1 x i8*]* @"__cy_vtable_A_as_I_slots", i32 0, i32 0), i8** getelementptr ([1 x i8*], [1 x i8*]* @"__cy_vtable_A_as_I_clean_slots", i32 0, i32 0)}
'''
        with self.assertRaisesRegex(ValueError, "unsupported vref witness descriptor version"):
            collect_interface_abi_manifests([ir])

    def test_collect_rejects_type_object_entry_count_mismatch(self):
        ir = '''
@"__cy_module_bad_interface_abi_manifest" = constant {i64, i64, i64, i8*, i64, i8*, i64, i8*} {i64 1, i64 77, i64 0, i8* null, i64 1, i8* bitcast ([1 x {i64, i64, i64, i64, i8*}*]* @"__cy_module_bad_type_object_static_witness_tables" to i8*), i64 0, i8* null}
@"__cy_module_bad_type_object_static_witness_tables" = constant [1 x {i64, i64, i64, i64, i8*}*] [{i64, i64, i64, i64, i8*}* @"__cy_type_object_static_witness_B_version_0"]
@"__cy_type_object_static_witness_B_version_0" = internal constant {i64, i64, i64, i64, i8*} {i64 1, i64 11, i64 12, i64 2, i8* bitcast ([1 x {i64, i8*}]* @"__cy_type_object_static_witness_B_version_0_entries" to i8*)}
@"__cy_type_object_static_witness_B_version_0_entries" = internal constant [1 x {i64, i8*}] [{i64, i8*} {i64 201, i8* bitcast (i64 ()* @"B__version" to i8*)}]
'''
        with self.assertRaisesRegex(ValueError, "has 1 entries.*declares 2"):
            collect_interface_abi_manifests([ir])

    def test_support_link_validates_interface_abi_before_llvm_link(self):
        ir = '''
@"__cy_module_bad_interface_abi_manifest" = constant {i64, i64, i64, i8*, i64, i8*, i64, i8*} {i64 1, i64 77, i64 2, i8* bitcast ([1 x {i64, i64, i64, i8**, i8**}*]* @"__cy_module_bad_vref_witness_descriptors" to i8*), i64 0, i8* null, i64 0, i8* null}
@"__cy_module_bad_vref_witness_descriptors" = constant [1 x {i64, i64, i64, i8**, i8**}*] [{i64, i64, i64, i8**, i8**}* @"__cy_vtable_A_as_I_descriptor"]
'''
        with self.assertRaisesRegex(ValueError, "has 1 entries.*declares 2"):
            link_support_into_module(ir)

    def test_support_link_validates_additional_interface_abi_modules(self):
        main_ir = '''
@"__cy_module_a_interface_abi_manifest" = constant {i64, i64, i64, i8*, i64, i8*, i64, i8*} {i64 1, i64 1, i64 0, i8* null, i64 1, i8* bitcast ([1 x {i64, i64, i64, i64, i8*}*]* @"__cy_module_a_type_object_static_witness_tables" to i8*), i64 0, i8* null}
@"__cy_module_a_type_object_static_witness_tables" = constant [1 x {i64, i64, i64, i64, i8*}*] [{i64, i64, i64, i64, i8*}* @"__cy_type_object_static_witness_A_version_0"]
@"__cy_type_object_static_witness_A_version_0" = internal constant {i64, i64, i64, i64, i8*} {i64 1, i64 11, i64 12, i64 1, i8* bitcast ([1 x {i64, i8*}]* @"__cy_type_object_static_witness_A_version_0_entries" to i8*)}
@"__cy_type_object_static_witness_A_version_0_entries" = internal constant [1 x {i64, i8*}] [{i64, i8*} {i64 201, i8* bitcast (i64 ()* @"A__version" to i8*)}]
'''
        dependency_ir = '''
@"__cy_module_b_interface_abi_manifest" = constant {i64, i64, i64, i8*, i64, i8*, i64, i8*} {i64 1, i64 2, i64 0, i8* null, i64 1, i8* bitcast ([1 x {i64, i64, i64, i64, i8*}*]* @"__cy_module_b_type_object_static_witness_tables" to i8*), i64 0, i8* null}
@"__cy_module_b_type_object_static_witness_tables" = constant [1 x {i64, i64, i64, i64, i8*}*] [{i64, i64, i64, i64, i8*}* @"__cy_type_object_static_witness_B_version_0"]
@"__cy_type_object_static_witness_B_version_0" = internal constant {i64, i64, i64, i64, i8*} {i64 1, i64 11, i64 12, i64 1, i8* bitcast ([1 x {i64, i8*}]* @"__cy_type_object_static_witness_B_version_0_entries" to i8*)}
@"__cy_type_object_static_witness_B_version_0_entries" = internal constant [1 x {i64, i8*}] [{i64, i8*} {i64 201, i8* bitcast (i64 ()* @"B__version" to i8*)}]
'''
        with self.assertRaisesRegex(ValueError, "conflicting type-object static witness entry"):
            link_support_into_module(main_ir, interface_abi_ir_modules=[dependency_ir])

    def test_support_link_validates_dependency_interface_abi_modules(self):
        main_ir = '''
@"__cy_module_a_interface_abi_manifest" = constant {i64, i64, i64, i8*, i64, i8*, i64, i8*} {i64 1, i64 1, i64 0, i8* null, i64 1, i8* bitcast ([1 x {i64, i64, i64, i64, i8*}*]* @"__cy_module_a_type_object_static_witness_tables" to i8*), i64 0, i8* null}
@"__cy_module_a_type_object_static_witness_tables" = constant [1 x {i64, i64, i64, i64, i8*}*] [{i64, i64, i64, i64, i8*}* @"__cy_type_object_static_witness_A_version_0"]
@"__cy_type_object_static_witness_A_version_0" = internal constant {i64, i64, i64, i64, i8*} {i64 1, i64 11, i64 12, i64 1, i8* bitcast ([1 x {i64, i8*}]* @"__cy_type_object_static_witness_A_version_0_entries" to i8*)}
@"__cy_type_object_static_witness_A_version_0_entries" = internal constant [1 x {i64, i8*}] [{i64, i8*} {i64 201, i8* bitcast (i64 ()* @"A__version" to i8*)}]
'''
        dependency_ir = '''
@"__cy_module_b_interface_abi_manifest" = constant {i64, i64, i64, i8*, i64, i8*, i64, i8*} {i64 1, i64 2, i64 0, i8* null, i64 1, i8* bitcast ([1 x {i64, i64, i64, i64, i8*}*]* @"__cy_module_b_type_object_static_witness_tables" to i8*), i64 0, i8* null}
@"__cy_module_b_type_object_static_witness_tables" = constant [1 x {i64, i64, i64, i64, i8*}*] [{i64, i64, i64, i64, i8*}* @"__cy_type_object_static_witness_B_version_0"]
@"__cy_type_object_static_witness_B_version_0" = internal constant {i64, i64, i64, i64, i8*} {i64 1, i64 11, i64 12, i64 1, i8* bitcast ([1 x {i64, i8*}]* @"__cy_type_object_static_witness_B_version_0_entries" to i8*)}
@"__cy_type_object_static_witness_B_version_0_entries" = internal constant [1 x {i64, i8*}] [{i64, i8*} {i64 201, i8* bitcast (i64 ()* @"B__version" to i8*)}]
'''
        with self.assertRaisesRegex(ValueError, "conflicting type-object static witness entry"):
            link_support_into_module(main_ir, dependency_ir_modules=[dependency_ir])

    def test_support_link_ignores_unrepresentable_dependency_constructor_actual(self):
        main_ir = '''
declare void @"__cy_type_object_constructor_box_A"(i64*, i8*, i64)
@"__cy_module_a_interface_abi_manifest" = constant {i64, i64, i64, i8*, i64, i8*, i64, i8*} {i64 1, i64 1, i64 0, i8* null, i64 0, i8* null, i64 1, i8* bitcast ([1 x {i64, i64, i64, i64, i8*}*]* @"__cy_module_a_type_object_constructor_tables" to i8*)}
@"__cy_module_a_type_object_constructor_tables" = constant [1 x {i64, i64, i64, i64, i8*}*] [{i64, i64, i64, i64, i8*}* @"__cy_type_object_constructor_witness_A_0"]
@"__cy_type_object_constructor_witness_A_0" = internal constant {i64, i64, i64, i64, i8*} {i64 1, i64 21, i64 0, i64 1, i8* bitcast ([1 x {i64, i64, i8*}]* @"__cy_type_object_constructor_witness_A_0_entries" to i8*)}
@"__cy_type_object_constructor_witness_A_0_entries" = internal constant [1 x {i64, i64, i8*}] [{i64, i64, i8*} {i64 301, i64 0, i8* bitcast (void (i64*, i8*, i64)* @"__cy_type_object_constructor_box_A" to i8*)}]
'''
        dependency_ir = '''
@"__cy_module_b_interface_abi_manifest" = constant {i64, i64, i64, i8*, i64, i8*, i64, i8*} {i64 1, i64 2, i64 0, i8* null, i64 0, i8* null, i64 1, i8* bitcast ([1 x {i64, i64, i64, i64, i8*}*]* @"__cy_module_b_type_object_constructor_tables" to i8*)}
@"__cy_module_b_type_object_constructor_tables" = constant [1 x {i64, i64, i64, i64, i8*}*] [{i64, i64, i64, i64, i8*}* @"__cy_type_object_constructor_witness_B_0"]
@"__cy_type_object_constructor_witness_B_0" = internal constant {i64, i64, i64, i64, i8*} {i64 1, i64 21, i64 0, i64 1, i8* bitcast ([1 x {i64, i64, i8*}]* @"__cy_type_object_constructor_witness_B_0_entries" to i8*)}
@"__cy_type_object_constructor_witness_B_0_entries" = internal constant [1 x {i64, i64, i8*}] [{i64, i64, i8*} {i64 302, i64 1, i8* bitcast (void (i64*, i8*, i64)* @"__cy_type_object_constructor_box_B" to i8*)}]
declare void @"__cy_type_object_constructor_box_B"(i64*, i8*, i64)
'''

        linked = link_support_into_module(main_ir, dependency_ir_modules=[dependency_ir])

        main_entries = next(
            line
            for line in linked.splitlines()
            if "@__cy_type_object_constructor_witness_A_0_entries =" in line
        )
        self.assertIn("i64 301, i64 0", main_entries)
        self.assertNotIn("i64 302, i64", main_entries)

    def test_materialize_constructor_tables_uses_main_result_index_for_known_actual(self):
        main_ir = '''
@"__cy_module_a_interface_abi_manifest" = constant {i64, i64, i64, i8*, i64, i8*, i64, i8*} {i64 1, i64 1, i64 0, i8* null, i64 0, i8* null, i64 1, i8* bitcast ([1 x {i64, i64, i64, i64, i8*}*]* @"__cy_module_a_type_object_constructor_tables" to i8*)}
@"__cy_module_a_type_object_constructor_tables" = constant [1 x {i64, i64, i64, i64, i8*}*] [{i64, i64, i64, i64, i8*}* @"__cy_type_object_constructor_witness_A_0"]
@"__cy_type_object_constructor_witness_A_0" = internal constant {i64, i64, i64, i64, i8*} {i64 1, i64 21, i64 0, i64 1, i8* bitcast ([1 x {i64, i64, i8*}]* @"__cy_type_object_constructor_witness_A_0_entries" to i8*)}
@"__cy_type_object_constructor_witness_A_0_entries" = internal constant [1 x {i64, i64, i8*}] [{i64, i64, i8*} {i64 301, i64 0, i8* bitcast (void (i64*, i8*, i64)* @"__cy_type_object_constructor_box_A" to i8*)}]
'''
        dependency_ir = '''
@"__cy_module_b_interface_abi_manifest" = constant {i64, i64, i64, i8*, i64, i8*, i64, i8*} {i64 1, i64 2, i64 0, i8* null, i64 0, i8* null, i64 1, i8* bitcast ([1 x {i64, i64, i64, i64, i8*}*]* @"__cy_module_b_type_object_constructor_tables" to i8*)}
@"__cy_module_b_type_object_constructor_tables" = constant [1 x {i64, i64, i64, i64, i8*}*] [{i64, i64, i64, i64, i8*}* @"__cy_type_object_constructor_witness_B_0"]
@"__cy_type_object_constructor_witness_B_0" = internal constant {i64, i64, i64, i64, i8*} {i64 1, i64 21, i64 0, i64 1, i8* bitcast ([1 x {i64, i64, i8*}]* @"__cy_type_object_constructor_witness_B_0_entries" to i8*)}
@"__cy_type_object_constructor_witness_B_0_entries" = internal constant [1 x {i64, i64, i8*}] [{i64, i64, i8*} {i64 301, i64 4, i8* bitcast (void (i64*, i8*, i64)* @"__cy_type_object_constructor_box_A" to i8*)}]
'''
        rewritten = materialize_linked_type_object_constructor_tables(
            main_ir,
            main_collection=collect_interface_abi_manifests([main_ir]),
            linkable_collection=collect_interface_abi_manifests([main_ir, dependency_ir]),
        )

        self.assertIn('{i64, i64, i8*} {i64 301, i64 0,', rewritten)
        self.assertNotIn('{i64, i64, i8*} {i64 301, i64 4,', rewritten)

    def test_materialize_constructor_tables_accepts_opaque_pointer_dependency_helper(self):
        main_ir = '''
@"__cy_module_a_interface_abi_manifest" = constant {i64, i64, i64, i8*, i64, i8*, i64, i8*} {i64 1, i64 1, i64 0, i8* null, i64 0, i8* null, i64 2, i8* bitcast ([2 x {i64, i64, i64, i64, i8*}*]* @"__cy_module_a_type_object_constructor_tables" to i8*)}
@"__cy_module_a_type_object_constructor_tables" = constant [2 x {i64, i64, i64, i64, i8*}*] [{i64, i64, i64, i64, i8*}* @"__cy_type_object_constructor_witness_A_0", {i64, i64, i64, i64, i8*}* @"__cy_type_object_constructor_witness_A_1"]
@"__cy_type_object_constructor_witness_A_0" = internal constant {i64, i64, i64, i64, i8*} {i64 1, i64 21, i64 0, i64 1, i8* bitcast ([1 x {i64, i64, i8*}]* @"__cy_type_object_constructor_witness_A_0_entries" to i8*)}
@"__cy_type_object_constructor_witness_A_1" = internal constant {i64, i64, i64, i64, i8*} {i64 1, i64 21, i64 0, i64 2, i8* bitcast ([2 x {i64, i64, i8*}]* @"__cy_type_object_constructor_witness_A_1_entries" to i8*)}
@"__cy_type_object_constructor_witness_A_0_entries" = internal constant [1 x {i64, i64, i8*}] [{i64, i64, i8*} {i64 301, i64 0, i8* bitcast (void (i64*, i8*, i64)* @"__cy_type_object_constructor_box_A" to i8*)}]
@"__cy_type_object_constructor_witness_A_1_entries" = internal constant [2 x {i64, i64, i8*}] [{i64, i64, i8*} {i64 301, i64 0, i8* bitcast (void (i64*, i8*, i64)* @"__cy_type_object_constructor_box_A" to i8*)}, {i64, i64, i8*} {i64 302, i64 1, i8* bitcast (void (i64*, i8*, i64)* @"__cy_type_object_constructor_box_B" to i8*)}]
'''
        dependency_ir = '''
define void @"__cy_type_object_constructor_box_B"(i64* %".1", i8* %".2", i64 %".3") {
entry:
  ret void
}
@"__cy_module_b_interface_abi_manifest" = constant { i64, i64, i64, ptr, i64, ptr, i64, ptr } { i64 1, i64 2, i64 0, ptr null, i64 0, ptr null, i64 1, ptr @"__cy_module_b_type_object_constructor_tables" }
@"__cy_module_b_type_object_constructor_tables" = constant [1 x ptr] [ptr @"__cy_type_object_constructor_witness_B_0"]
@"__cy_type_object_constructor_witness_B_0" = internal constant { i64, i64, i64, i64, ptr } { i64 1, i64 21, i64 0, i64 1, ptr @"__cy_type_object_constructor_witness_B_0_entries" }
@"__cy_type_object_constructor_witness_B_0_entries" = internal constant [1 x { i64, i64, ptr }] [{ i64, i64, ptr } { i64 302, i64 4, ptr @"__cy_type_object_constructor_box_B" }]
'''
        rewritten = materialize_linked_type_object_constructor_tables(
            main_ir,
            main_collection=collect_interface_abi_manifests([main_ir]),
            linkable_collection=collect_interface_abi_manifests([main_ir, dependency_ir]),
        )

        self.assertIn('i64 2, i8* bitcast ([2 x {i64, i64, i8*}]* @"__cy_type_object_constructor_witness_A_0_entries" to i8*)', rewritten)
        self.assertIn('{i64, i64, i8*} {i64 302, i64 1, i8* bitcast (void (i64*, i8*, i64)* @"__cy_type_object_constructor_box_B" to i8*)}', rewritten)
        self.assertNotIn('ptr @"__cy_type_object_constructor_box_B"', rewritten)

    def test_support_link_allows_abi_only_constructor_actual_summary(self):
        main_ir = '''
declare void @"__cy_type_object_constructor_box_A"(i64*, i8*, i64)
@"__cy_module_a_interface_abi_manifest" = constant {i64, i64, i64, i8*, i64, i8*, i64, i8*} {i64 1, i64 1, i64 0, i8* null, i64 0, i8* null, i64 1, i8* bitcast ([1 x {i64, i64, i64, i64, i8*}*]* @"__cy_module_a_type_object_constructor_tables" to i8*)}
@"__cy_module_a_type_object_constructor_tables" = constant [1 x {i64, i64, i64, i64, i8*}*] [{i64, i64, i64, i64, i8*}* @"__cy_type_object_constructor_witness_A_0"]
@"__cy_type_object_constructor_witness_A_0" = internal constant {i64, i64, i64, i64, i8*} {i64 1, i64 21, i64 0, i64 1, i8* bitcast ([1 x {i64, i64, i8*}]* @"__cy_type_object_constructor_witness_A_0_entries" to i8*)}
@"__cy_type_object_constructor_witness_A_0_entries" = internal constant [1 x {i64, i64, i8*}] [{i64, i64, i8*} {i64 301, i64 0, i8* bitcast (void (i64*, i8*, i64)* @"__cy_type_object_constructor_box_A" to i8*)}]
'''
        abi_only_ir = '''
@"__cy_module_b_interface_abi_manifest" = constant {i64, i64, i64, i8*, i64, i8*, i64, i8*} {i64 1, i64 2, i64 0, i8* null, i64 0, i8* null, i64 1, i8* bitcast ([1 x {i64, i64, i64, i64, i8*}*]* @"__cy_module_b_type_object_constructor_tables" to i8*)}
@"__cy_module_b_type_object_constructor_tables" = constant [1 x {i64, i64, i64, i64, i8*}*] [{i64, i64, i64, i64, i8*}* @"__cy_type_object_constructor_witness_B_0"]
@"__cy_module_b_type_object_result_layout_count" = constant i64 1
@"__cy_module_b_type_object_result_layouts" = constant [1 x {i64, i64, i64, i64, i8*}*] [{i64, i64, i64, i64, i8*}* @"__cy_type_object_result_layout_b_B"]
@"__cy_type_object_constructor_witness_B_0" = internal constant {i64, i64, i64, i64, i8*} {i64 1, i64 21, i64 0, i64 1, i8* bitcast ([1 x {i64, i64, i8*}]* @"__cy_type_object_constructor_witness_B_0_entries" to i8*)}
@"__cy_type_object_constructor_witness_B_0_entries" = internal constant [1 x {i64, i64, i8*}] [{i64, i64, i8*} {i64 302, i64 1, i8* bitcast (void (i64*, i8*, i64)* @"__cy_type_object_constructor_box_B" to i8*)}]
@"__cy_type_object_result_layout_b_B" = internal constant {i64, i64, i64, i64, i8*} {i64 1, i64 302, i64 32, i64 8, i8* bitcast (void (i8*)* @"__cy_type_object_result_drop_b_B" to i8*)}
'''

        collection = collect_interface_abi_manifests([main_ir, abi_only_ir])
        self.assertEqual(len(collection.merged_constructor_tables[0].entries), 2)
        skipped = skipped_linked_type_object_constructor_entries(
            main_collection=collect_interface_abi_manifests([main_ir]),
            linkable_collection=collection,
        )
        self.assertEqual(len(skipped), 1)
        self.assertEqual(skipped[0].target_key_hash, 21)
        self.assertEqual(skipped[0].actual_type_id, 302)
        self.assertEqual(skipped[0].boxed_constructor_helper_symbol, "__cy_type_object_constructor_box_B")
        self.assertEqual(skipped[0].result_indices, (1,))
        self.assertEqual(
            skipped[0].table_symbols,
            ("__cy_type_object_constructor_witness_A_0", "__cy_type_object_constructor_witness_B_0"),
        )
        self.assertEqual(skipped[0].result_layout_size, 32)
        self.assertEqual(skipped[0].result_layout_align, 8)
        self.assertEqual(skipped[0].result_layout_drop_helper_symbol, "__cy_type_object_result_drop_b_B")
        self.assertEqual(skipped[0].result_layout_symbols, ("__cy_type_object_result_layout_b_B",))
        self.assertEqual(skipped[0].reason, "missing_main_result_index")
        profiler = RecordingProfiler()
        linked = link_support_into_module(main_ir, interface_abi_ir_modules=[abi_only_ir], profiler=profiler)
        self.assertIsInstance(linked, str)
        skipped_events = [
            meta
            for name, meta in profiler.events
            if name == "support.interface_abi.skipped_constructor_entries"
        ]
        manifest_events = [
            meta
            for name, meta in profiler.events
            if name == "support.interface_abi.manifests"
        ]
        self.assertEqual(len(manifest_events), 1)
        self.assertEqual(manifest_events[0]["result_layout_count"], 1)
        self.assertEqual(manifest_events[0]["merged_result_layout_count"], 1)
        self.assertEqual(len(skipped_events), 1)
        self.assertEqual(skipped_events[0]["skipped_count"], 1)
        self.assertEqual(skipped_events[0]["entries"][0].actual_type_id, 302)
        self.assertEqual(
            skipped_events[0]["entries"][0].boxed_constructor_helper_symbol,
            "__cy_type_object_constructor_box_B",
        )
        self.assertEqual(skipped_events[0]["entries"][0].result_layout_size, 32)
        self.assertEqual(
            skipped_events[0]["entries"][0].result_layout_drop_helper_symbol,
            "__cy_type_object_result_drop_b_B",
        )


if __name__ == "__main__":
    unittest.main()
