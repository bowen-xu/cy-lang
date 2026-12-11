"""Collects and aggregates interface ABI manifests exposed by LLVM modules."""

from __future__ import annotations

from cyc.interface_abi_contract import (
    InterfaceAbiManifestCollection,
    InterfaceAbiModuleManifest,
    TypeObjectConstructorEntry,
    TypeObjectDispatchTableDescriptor,
    TypeObjectResultLayoutDescriptor,
    TypeObjectStaticWitnessEntry,
    VrefWitnessDescriptor,
)
from cyc.interface_abi_descriptor_merge import InterfaceAbiDescriptorMerger
from cyc.interface_abi_manifest_parsing import (
    manifest_index_symbols,
    module_result_layout_symbols,
    parse_interface_abi_manifests,
    parse_type_object_constructor_entries,
    parse_type_object_dispatch_table_descriptor,
    parse_type_object_result_layout_descriptor,
    parse_type_object_static_entries,
    parse_vref_witness_descriptor,
)

__all__: list[str] = ["collect_interface_abi_manifests"]


def collect_interface_abi_manifests(
    ir_modules: list[str] | tuple[str, ...],
) -> InterfaceAbiManifestCollection:
    """Collects and merges interface ABI manifests from one or more LLVM IR modules."""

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
    merger = InterfaceAbiDescriptorMerger()
    for ir in ir_modules:
        for manifest in parse_interface_abi_manifests(ir):
            existing = by_symbol.get(manifest.symbol)
            if existing is not None:
                if existing != manifest:
                    raise ValueError(
                        f"conflicting interface ABI manifest for {manifest.symbol}"
                    )
                continue
            by_symbol[manifest.symbol] = manifest
            manifests.append(manifest)
            manifest_vref_descriptors = manifest_index_symbols(
                ir,
                manifest,
                "vref",
                manifest.vref_count,
                manifest.vref_index_symbol,
            )
            manifest_static_tables = manifest_index_symbols(
                ir,
                manifest,
                "static",
                manifest.static_count,
                manifest.static_index_symbol,
            )
            manifest_constructor_tables = manifest_index_symbols(
                ir,
                manifest,
                "constructor",
                manifest.constructor_count,
                manifest.constructor_index_symbol,
            )
            manifest_result_layouts = module_result_layout_symbols(
                ir, manifest.module_component
            )
            vref_descriptors.extend(manifest_vref_descriptors)
            static_tables.extend(manifest_static_tables)
            constructor_tables.extend(manifest_constructor_tables)
            result_layouts.extend(manifest_result_layouts)
            for symbol in manifest_vref_descriptors:
                descriptor = parse_vref_witness_descriptor(ir, symbol)
                vref_headers.append(descriptor)
                merger.add_vref_descriptor(descriptor)
            for symbol in manifest_result_layouts:
                layout = parse_type_object_result_layout_descriptor(ir, symbol)
                result_layout_headers.append(layout)
                merger.add_result_layout(layout)
            for symbol in manifest_static_tables:
                header = parse_type_object_dispatch_table_descriptor(
                    ir, symbol, label="static"
                )
                static_headers.append(header)
                entries = parse_type_object_static_entries(ir, header)
                static_entries.extend(entries)
                merger.add_static_table(header, entries)
            for symbol in manifest_constructor_tables:
                header = parse_type_object_dispatch_table_descriptor(
                    ir, symbol, label="constructor"
                )
                constructor_headers.append(header)
                entries = parse_type_object_constructor_entries(ir, header)
                constructor_entries.extend(entries)
                merger.add_constructor_table(header, entries)
    manifests.sort(key=lambda manifest: manifest.symbol)
    return InterfaceAbiManifestCollection(
        tuple(manifests),
        tuple(sorted(vref_descriptors)),
        tuple(sorted(static_tables)),
        tuple(sorted(constructor_tables)),
        tuple(sorted(vref_headers, key=lambda descriptor: descriptor.symbol)),
        tuple(sorted(static_headers, key=lambda descriptor: descriptor.symbol)),
        tuple(sorted(constructor_headers, key=lambda descriptor: descriptor.symbol)),
        tuple(
            sorted(
                static_entries,
                key=lambda entry: (
                    entry.table_symbol,
                    entry.actual_type_id,
                    entry.function_symbol or "",
                ),
            )
        ),
        tuple(
            sorted(
                constructor_entries,
                key=lambda entry: (
                    entry.table_symbol,
                    entry.actual_type_id,
                    entry.result_index,
                    entry.boxed_constructor_helper_symbol or "",
                ),
            )
        ),
        tuple(sorted(result_layouts)),
        tuple(sorted(result_layout_headers, key=lambda descriptor: descriptor.symbol)),
        merger.merged_vref_descriptors(),
        merger.merged_result_layouts(),
        merger.merged_static_tables(),
        merger.merged_constructor_tables(),
    )
