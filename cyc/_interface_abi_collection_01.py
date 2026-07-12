"""Interface ABI 的 collection_01 阶段。"""

from __future__ import annotations

__all__: list[str] = []

from cyc.interface_abi import (
    InterfaceAbiManifestCollection,
    InterfaceAbiModuleManifest,
    TypeObjectConstructorEntry,
    TypeObjectDispatchTableDescriptor,
    TypeObjectResultLayoutDescriptor,
    TypeObjectStaticWitnessEntry,
    VrefWitnessDescriptor,
)
from ._interface_abi_descriptor_merge_01 import (
    _merge_constructor_dispatch_entries,
    _merge_result_layout_descriptor,
    _merge_static_dispatch_entries,
    _merge_vref_witness_descriptor,
    _merged_constructor_tables_tuple,
    _merged_result_layouts_tuple,
    _merged_static_tables_tuple,
    _merged_vref_descriptors_tuple,
)
from ._interface_abi_manifest_parsing_01 import (
    _manifest_index_symbols,
    _module_result_layout_symbols,
    _parse_type_object_constructor_entries,
    _parse_type_object_dispatch_table_descriptor,
    _parse_type_object_result_layout_descriptor,
    _parse_type_object_static_entries,
    _parse_vref_witness_descriptor,
    parse_interface_abi_manifests,
)

def collect_interface_abi_manifests(ir_modules: list[str] | tuple[str, ...]) -> InterfaceAbiManifestCollection:
    """Collect and merge interface ABI manifests from one or more LLVM IR modules."""

    manifests: list[InterfaceAbiModuleManifest] = []
    by_symbol: dict[str, InterfaceAbiModuleManifest] = {}
    vref_descriptors: list[str] = []
    static_tables: list[str] = []
    constructor_tables: list[str] = []
    vref_headers: list[VrefWitnessDescriptor] = []
    static_headers: list[TypeObjectDispatchTableDescriptor] = []
    constructor_headers: list[TypeObjectDispatchTableDescriptor] = []
    static_entries: list[TypeObjectStaticWitnessEntry] = []
    constructor_entries: list[TypeObjectConstructorEntry] = []
    result_layouts: list[str] = []
    result_layout_headers: list[TypeObjectResultLayoutDescriptor] = []
    merged_vref: dict[tuple[int, int], dict] = {}
    merged_result_layouts: dict[int, dict] = {}
    merged_static: dict[tuple[int, int], dict] = {}
    merged_constructor: dict[int, dict] = {}
    for ir in ir_modules:
        for manifest in parse_interface_abi_manifests(ir):
            existing = by_symbol.get(manifest.symbol)
            if existing is not None:
                if existing != manifest:
                    raise ValueError(f"conflicting interface ABI manifest for {manifest.symbol}")
                continue
            by_symbol[manifest.symbol] = manifest
            manifests.append(manifest)
            manifest_vref_descriptors = _manifest_index_symbols(
                ir,
                manifest,
                "vref",
                manifest.vref_count,
                manifest.vref_index_symbol,
            )
            manifest_static_tables = _manifest_index_symbols(
                ir,
                manifest,
                "static",
                manifest.static_count,
                manifest.static_index_symbol,
            )
            manifest_constructor_tables = _manifest_index_symbols(
                ir,
                manifest,
                "constructor",
                manifest.constructor_count,
                manifest.constructor_index_symbol,
            )
            manifest_result_layouts = _module_result_layout_symbols(ir, manifest.module_component)
            vref_descriptors.extend(manifest_vref_descriptors)
            static_tables.extend(manifest_static_tables)
            constructor_tables.extend(manifest_constructor_tables)
            result_layouts.extend(manifest_result_layouts)
            for symbol in manifest_vref_descriptors:
                descriptor = _parse_vref_witness_descriptor(ir, symbol)
                vref_headers.append(descriptor)
                _merge_vref_witness_descriptor(merged_vref, descriptor)
            for symbol in manifest_result_layouts:
                layout = _parse_type_object_result_layout_descriptor(ir, symbol)
                result_layout_headers.append(layout)
                _merge_result_layout_descriptor(merged_result_layouts, layout)
            for symbol in manifest_static_tables:
                header = _parse_type_object_dispatch_table_descriptor(ir, symbol, label="static")
                static_headers.append(header)
                entries = _parse_type_object_static_entries(ir, header)
                static_entries.extend(entries)
                _merge_static_dispatch_entries(merged_static, header, entries)
            for symbol in manifest_constructor_tables:
                header = _parse_type_object_dispatch_table_descriptor(ir, symbol, label="constructor")
                constructor_headers.append(header)
                entries = _parse_type_object_constructor_entries(ir, header)
                constructor_entries.extend(entries)
                _merge_constructor_dispatch_entries(merged_constructor, header, entries)
    manifests.sort(key=lambda manifest: manifest.symbol)
    return InterfaceAbiManifestCollection(
        tuple(manifests),
        tuple(sorted(vref_descriptors)),
        tuple(sorted(static_tables)),
        tuple(sorted(constructor_tables)),
        tuple(sorted(vref_headers, key=lambda descriptor: descriptor.symbol)),
        tuple(sorted(static_headers, key=lambda descriptor: descriptor.symbol)),
        tuple(sorted(constructor_headers, key=lambda descriptor: descriptor.symbol)),
        tuple(sorted(static_entries, key=lambda entry: (entry.table_symbol, entry.actual_type_id, entry.function_symbol or ""))),
        tuple(sorted(
            constructor_entries,
            key=lambda entry: (
                entry.table_symbol,
                entry.actual_type_id,
                entry.result_index,
                entry.boxed_constructor_helper_symbol or "",
            ),
        )),
        tuple(sorted(result_layouts)),
        tuple(sorted(result_layout_headers, key=lambda descriptor: descriptor.symbol)),
        _merged_vref_descriptors_tuple(merged_vref),
        _merged_result_layouts_tuple(merged_result_layouts),
        _merged_static_tables_tuple(merged_static),
        _merged_constructor_tables_tuple(merged_constructor),
    )
