"""Helpers for collecting generated closed interface ABI manifests."""

from __future__ import annotations

from dataclasses import dataclass

import re

from cyc.vref_abi import (
    INTERFACE_ABI_MODULE_MANIFEST_VERSION,
    TYPE_OBJECT_CONSTRUCTOR_TABLE_ABI_VERSION,
    TYPE_OBJECT_RESULT_LAYOUT_ABI_VERSION,
    TYPE_OBJECT_RESULT_LAYOUT_COUNT_SYMBOL,
    TYPE_OBJECT_RESULT_LAYOUT_INDEX_SYMBOL,
    TYPE_OBJECT_STATIC_WITNESS_TABLE_ABI_VERSION,
    VREF_WITNESS_DESCRIPTOR_ABI_VERSION,
    VREF_WITNESS_LOOKUP_COUNT_SYMBOL,
    VREF_WITNESS_LOOKUP_INDEX_SYMBOL,
    module_interface_abi_manifest_symbol,
    module_type_object_result_layout_count_symbol,
    module_type_object_result_layout_index_symbol,
)

_MODULE_MANIFEST_RE = re.compile(
    r'@(?:"(?P<symbol_quoted>__cy_module_(?P<module_quoted>[^"]+)_interface_abi_manifest)"'
    r'|(?P<symbol_bare>__cy_module_(?P<module_bare>[-A-Za-z0-9_$\.]+)_interface_abi_manifest))\s*=\s*'
    r'(?:[^=]*?\s)?constant\s+\{[^{}]*\}\s*',
    re.DOTALL,
)

_SYMBOL_REF_RE = re.compile(
    r'@(?:"(?P<quoted>(?:\\.|[^"\\])*)"|(?P<bare>[-A-Za-z_$\.][-A-Za-z0-9_$\.]*))'
)

@dataclass(frozen=True)
class InterfaceAbiModuleManifest:
    symbol: str
    module_component: str
    abi_version: int
    module_hash: int
    vref_count: int
    vref_index_symbol: str | None
    static_count: int
    static_index_symbol: str | None
    constructor_count: int
    constructor_index_symbol: str | None

@dataclass(frozen=True)
class VrefWitnessDescriptor:
    symbol: str
    abi_version: int
    target_key_hash: int | None
    slot_count: int
    actual_type_id: int
    legacy_slots_symbol: str | None
    clean_slots_symbol: str | None
    legacy_slots_pointer_ir: str | None = None
    clean_slots_pointer_ir: str | None = None
    legacy_slots_external_pointer_ir: str | None = None
    clean_slots_external_pointer_ir: str | None = None
    vtable_handle_symbol: str | None = None
    vtable_handle_pointer_ir: str | None = None
    vtable_handle_external_pointer_ir: str | None = None

@dataclass(frozen=True)
class TypeObjectDispatchTableDescriptor:
    symbol: str
    abi_version: int
    target_key_hash: int
    member_key_hash: int
    entry_count: int
    entries_symbol: str | None

@dataclass(frozen=True)
class TypeObjectStaticWitnessEntry:
    table_symbol: str
    actual_type_id: int
    function_symbol: str | None
    function_pointer_ir: str | None = None

@dataclass(frozen=True)
class TypeObjectConstructorEntry:
    table_symbol: str
    actual_type_id: int
    result_index: int
    boxed_constructor_helper_symbol: str | None
    boxed_constructor_helper_pointer_ir: str | None = None

@dataclass(frozen=True)
class TypeObjectResultLayoutDescriptor:
    symbol: str
    abi_version: int
    actual_type_id: int
    size: int
    align: int
    drop_helper_symbol: str | None

@dataclass(frozen=True)
class MergedTypeObjectResultLayout:
    actual_type_id: int
    size: int
    align: int
    drop_helper_symbol: str | None
    symbols: tuple[str, ...]

@dataclass(frozen=True)
class MergedVrefWitnessDescriptor:
    target_key_hash: int
    actual_type_id: int
    slot_count: int
    legacy_slots_symbol: str | None
    clean_slots_symbol: str | None
    legacy_slots_pointer_ir: str | None
    clean_slots_pointer_ir: str | None
    legacy_slots_external_pointer_ir: str | None
    clean_slots_external_pointer_ir: str | None
    vtable_handle_symbol: str | None
    vtable_handle_pointer_ir: str | None
    vtable_handle_external_pointer_ir: str | None
    symbols: tuple[str, ...]

@dataclass(frozen=True)
class MergedTypeObjectConstructorEntry:
    actual_type_id: int
    boxed_constructor_helper_symbol: str | None
    result_indices: tuple[int, ...]

@dataclass(frozen=True)
class MergedTypeObjectStaticWitnessTable:
    target_key_hash: int
    member_key_hash: int
    table_symbols: tuple[str, ...]
    entries: tuple[TypeObjectStaticWitnessEntry, ...]

@dataclass(frozen=True)
class MergedTypeObjectConstructorTable:
    target_key_hash: int
    table_symbols: tuple[str, ...]
    entries: tuple[MergedTypeObjectConstructorEntry, ...]

@dataclass(frozen=True)
class SkippedTypeObjectConstructorEntry:
    target_key_hash: int
    actual_type_id: int
    boxed_constructor_helper_symbol: str | None
    result_indices: tuple[int, ...]
    table_symbols: tuple[str, ...]
    result_layout_size: int | None = None
    result_layout_align: int | None = None
    result_layout_drop_helper_symbol: str | None = None
    result_layout_symbols: tuple[str, ...] = ()
    reason: str = "missing_main_result_index"

@dataclass(frozen=True)
class InterfaceAbiManifestCollection:
    manifests: tuple[InterfaceAbiModuleManifest, ...]
    vref_descriptors: tuple[str, ...] = ()
    static_tables: tuple[str, ...] = ()
    constructor_tables: tuple[str, ...] = ()
    vref_descriptor_headers: tuple[VrefWitnessDescriptor, ...] = ()
    static_table_headers: tuple[TypeObjectDispatchTableDescriptor, ...] = ()
    constructor_table_headers: tuple[TypeObjectDispatchTableDescriptor, ...] = ()
    static_entries: tuple[TypeObjectStaticWitnessEntry, ...] = ()
    constructor_entries: tuple[TypeObjectConstructorEntry, ...] = ()
    result_layouts: tuple[str, ...] = ()
    result_layout_headers: tuple[TypeObjectResultLayoutDescriptor, ...] = ()
    merged_vref_descriptors: tuple[MergedVrefWitnessDescriptor, ...] = ()
    merged_result_layouts: tuple[MergedTypeObjectResultLayout, ...] = ()
    merged_static_tables: tuple[MergedTypeObjectStaticWitnessTable, ...] = ()
    merged_constructor_tables: tuple[MergedTypeObjectConstructorTable, ...] = ()

    @property
    def vref_count(self) -> int:
        return len(self.vref_descriptors) if self.vref_descriptors else sum(manifest.vref_count for manifest in self.manifests)

    @property
    def static_count(self) -> int:
        return len(self.static_tables) if self.static_tables else sum(manifest.static_count for manifest in self.manifests)

    @property
    def constructor_count(self) -> int:
        return (
            len(self.constructor_tables)
            if self.constructor_tables
            else sum(manifest.constructor_count for manifest in self.manifests)
        )

from ._interface_abi_ir_syntax_01 import (
    _find_matching_brace,
    _global_struct_initializer_fields,
    _entry_initializer_fields,
    _global_array_initializer_body,
    _split_initializer_fields,
    _find_matching_delimiter,
    _parse_i64,
    _parse_global_i64_constant,
    _parse_i8_ptr_symbol,
    _parse_erased_pointer_symbol,
    _symbol_refs,
    _pointer_ir_is_externally_resolvable,
    _first_symbol_ref,
    _global_definition_match,
    _symbol_ref_pattern,
    _normalize_erased_function_pointer_ir,
    _function_signature_from_ir,
    _function_argument_type,
    _static_entry_identity,
    _constructor_entry_identity,
    _constructor_result_indices_by_target,
    _constructor_helper_pointer_ir_by_target,
)
from ._interface_abi_manifest_parsing_01 import (
    parse_interface_abi_manifests,
    _iter_module_manifest_bodies,
    _module_manifest_symbol,
    _module_manifest_module_component,
    _validate_manifest,
    _manifest_index_symbols,
    _module_result_layout_symbols,
    _parse_global_pointer_index,
    _parse_vref_witness_descriptor,
    _parse_type_object_dispatch_table_descriptor,
    _parse_type_object_result_layout_descriptor,
    _parse_type_object_static_entries,
    _parse_type_object_constructor_entries,
)
from ._interface_abi_descriptor_merge_01 import (
    _merge_static_dispatch_entries,
    _merge_constructor_dispatch_entries,
    _merge_result_layout_descriptor,
    _merge_vref_witness_descriptor,
    _single_symbol_or_none,
    _single_pointer_ir_or_none,
    _merged_vref_descriptors_tuple,
    _merged_result_layouts_tuple,
    _merged_static_tables_tuple,
    _merged_constructor_tables_tuple,
)
from ._interface_abi_ir_emission_01 import (
    _materialized_static_entries_global,
    _materialized_constructor_entries_global,
    _materialized_result_layout_symbol,
    _materialized_vref_witness_lookup_data_symbol,
    _materialized_vref_witness_vtable_symbol,
    _vref_witness_vtable_type,
    _vref_witness_lookup_entry_type,
    _materialized_vref_witness_vtable_global,
    _external_vref_witness_vtable_declaration,
    _materialized_vref_witness_lookup_data_global,
    _materialized_vref_witness_lookup_pointer_global,
    _materialized_vref_witness_lookup_count_global,
    _materialized_result_layout_descriptor_global,
    _materialized_result_layout_index_global,
    _materialized_result_layout_count_global,
    _materialized_type_object_descriptor_global,
    _global_line_span,
    _function_declaration_from_erased_pointer,
    _has_function_declaration_or_definition,
    _insert_function_declarations,
    _insert_global_definitions,
)
from ._interface_abi_materialization_01 import (
    materialize_linked_type_object_static_tables,
    materialize_linked_vref_witness_lookup_index,
    materialize_linked_type_object_constructor_tables,
)
from ._interface_abi_materialization_02 import (
    materialize_linked_type_object_result_layout_index,
    skipped_linked_type_object_constructor_entries,
)
from ._interface_abi_collection_01 import (
    collect_interface_abi_manifests,
)

__all__: list[str] = [
    "InterfaceAbiModuleManifest",
    "VrefWitnessDescriptor",
    "TypeObjectDispatchTableDescriptor",
    "TypeObjectStaticWitnessEntry",
    "TypeObjectConstructorEntry",
    "TypeObjectResultLayoutDescriptor",
    "MergedTypeObjectResultLayout",
    "MergedVrefWitnessDescriptor",
    "MergedTypeObjectConstructorEntry",
    "MergedTypeObjectStaticWitnessTable",
    "MergedTypeObjectConstructorTable",
    "SkippedTypeObjectConstructorEntry",
    "InterfaceAbiManifestCollection",
    "collect_interface_abi_manifests",
    "materialize_linked_type_object_static_tables",
    "materialize_linked_vref_witness_lookup_index",
    "materialize_linked_type_object_constructor_tables",
    "materialize_linked_type_object_result_layout_index",
    "skipped_linked_type_object_constructor_entries",
    "parse_interface_abi_manifests",
]

# 保持函数限定名兼容诊断、反射与序列化。
for _function_name in ['collect_interface_abi_manifests', 'materialize_linked_type_object_static_tables', 'materialize_linked_vref_witness_lookup_index', 'materialize_linked_type_object_constructor_tables', 'materialize_linked_type_object_result_layout_index', 'skipped_linked_type_object_constructor_entries', 'parse_interface_abi_manifests', '_iter_module_manifest_bodies', '_module_manifest_symbol', '_module_manifest_module_component', '_find_matching_brace', '_validate_manifest', '_manifest_index_symbols', '_module_result_layout_symbols', '_parse_global_pointer_index', '_parse_vref_witness_descriptor', '_parse_type_object_dispatch_table_descriptor', '_parse_type_object_result_layout_descriptor', '_parse_type_object_static_entries', '_parse_type_object_constructor_entries', '_merge_static_dispatch_entries', '_merge_constructor_dispatch_entries', '_merge_result_layout_descriptor', '_merge_vref_witness_descriptor', '_single_symbol_or_none', '_single_pointer_ir_or_none', '_merged_vref_descriptors_tuple', '_merged_result_layouts_tuple', '_merged_static_tables_tuple', '_merged_constructor_tables_tuple', '_global_struct_initializer_fields', '_entry_initializer_fields', '_global_array_initializer_body', '_split_initializer_fields', '_find_matching_delimiter', '_parse_i64', '_parse_global_i64_constant', '_parse_i8_ptr_symbol', '_parse_erased_pointer_symbol', '_symbol_refs', '_pointer_ir_is_externally_resolvable', '_first_symbol_ref', '_global_definition_match', '_symbol_ref_pattern', '_normalize_erased_function_pointer_ir', '_function_signature_from_ir', '_function_argument_type', '_static_entry_identity', '_constructor_entry_identity', '_constructor_result_indices_by_target', '_constructor_helper_pointer_ir_by_target', '_materialized_static_entries_global', '_materialized_constructor_entries_global', '_materialized_result_layout_symbol', '_materialized_vref_witness_lookup_data_symbol', '_materialized_vref_witness_vtable_symbol', '_vref_witness_vtable_type', '_vref_witness_lookup_entry_type', '_materialized_vref_witness_vtable_global', '_external_vref_witness_vtable_declaration', '_materialized_vref_witness_lookup_data_global', '_materialized_vref_witness_lookup_pointer_global', '_materialized_vref_witness_lookup_count_global', '_materialized_result_layout_descriptor_global', '_materialized_result_layout_index_global', '_materialized_result_layout_count_global', '_materialized_type_object_descriptor_global', '_global_line_span', '_function_declaration_from_erased_pointer', '_has_function_declaration_or_definition', '_insert_function_declarations', '_insert_global_definitions']:
    globals()[_function_name].__module__ = __name__
