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


def materialize_linked_type_object_static_tables(
    main_ir: str,
    *,
    main_collection: InterfaceAbiManifestCollection,
    linkable_collection: InterfaceAbiManifestCollection,
) -> str:
    """Expand main-module static witness tables with entries from linked dependency IR.

    The codegen callsite reads the descriptor entry count at runtime, so support
    linking can safely rewrite the main descriptor to point at a larger entry
    array before LLVM parses the module. ABI-only manifests are intentionally not
    passed here: entries materialized into executable tables must reference code
    that will be linked into the module.
    """

    static_groups = {
        (group.target_key_hash, group.member_key_hash): group
        for group in linkable_collection.merged_static_tables
    }
    current_entries = {
        header.symbol: tuple(
            entry
            for entry in main_collection.static_entries
            if entry.table_symbol == header.symbol
        )
        for header in main_collection.static_table_headers
    }
    rewritten = main_ir
    declarations: dict[str, str] = {}
    replacements: list[tuple[int, int, str]] = []
    for header in main_collection.static_table_headers:
        group = static_groups.get((header.target_key_hash, header.member_key_hash))
        if group is None or header.entries_symbol is None:
            continue
        merged_entries = group.entries
        existing_entries = current_entries.get(header.symbol, ())
        if _static_entry_identity(existing_entries) == _static_entry_identity(merged_entries):
            continue
        entries_line = _materialized_static_entries_global(header.entries_symbol, merged_entries)
        descriptor_line = _materialized_type_object_descriptor_global(
            symbol=header.symbol,
            abi_version=header.abi_version,
            target_key_hash=header.target_key_hash,
            member_key_hash=header.member_key_hash,
            entry_count=len(merged_entries),
            entries_symbol=header.entries_symbol,
            entry_type="{i64, i8*}",
        )
        replacements.append((*_global_line_span(rewritten, header.entries_symbol), entries_line))
        replacements.append((*_global_line_span(rewritten, header.symbol), descriptor_line))
        for entry in merged_entries:
            declaration = _function_declaration_from_erased_pointer(
                entry.function_symbol,
                entry.function_pointer_ir,
            )
            if declaration is not None and not _has_function_declaration_or_definition(rewritten, entry.function_symbol):
                declarations[entry.function_symbol] = declaration
    for start, end, replacement in sorted(replacements, key=lambda item: item[0], reverse=True):
        rewritten = rewritten[:start] + replacement + rewritten[end:]
    if declarations:
        rewritten = _insert_function_declarations(rewritten, declarations.values())
    return rewritten


def materialize_linked_vref_witness_lookup_index(
    main_ir: str,
    *,
    main_collection: InterfaceAbiManifestCollection,
    linkable_collection: InterfaceAbiManifestCollection,
) -> str:
    """Expand the main owned-result vref lookup index with linked witnesses."""

    if not linkable_collection.merged_vref_descriptors:
        return main_ir

    main_keys = {
        (descriptor.target_key_hash, descriptor.actual_type_id)
        for descriptor in main_collection.merged_vref_descriptors
    }
    descriptors = [
        descriptor
        for descriptor in linkable_collection.merged_vref_descriptors
        if (
            descriptor.vtable_handle_external_pointer_ir is not None
            or
            (
                (descriptor.target_key_hash, descriptor.actual_type_id) in main_keys
                and descriptor.legacy_slots_pointer_ir is not None
                and descriptor.clean_slots_pointer_ir is not None
            )
            or (
                descriptor.legacy_slots_external_pointer_ir is not None
                and descriptor.clean_slots_external_pointer_ir is not None
            )
            or descriptor.vtable_handle_external_pointer_ir is not None
        )
    ]
    if not descriptors:
        return main_ir

    rewritten = main_ir
    replacements: list[tuple[int, int, str]] = []
    vtable_lines: list[str] = []
    declarations: dict[str, str] = {}
    lookup_symbols: list[tuple[MergedVrefWitnessDescriptor, str]] = []
    for descriptor in descriptors:
        symbol = descriptor.vtable_handle_symbol or _materialized_vref_witness_vtable_symbol(
            descriptor.target_key_hash,
            descriptor.actual_type_id,
        )
        lookup_symbols.append((descriptor, symbol))
        if descriptor.vtable_handle_external_pointer_ir is not None:
            if _global_definition_match(rewritten, symbol) is None:
                declarations[symbol] = _external_vref_witness_vtable_declaration(symbol)
            continue
        if _global_definition_match(rewritten, symbol) is None:
            use_raw_pointer = (descriptor.target_key_hash, descriptor.actual_type_id) in main_keys
            vtable_lines.append(_materialized_vref_witness_vtable_global(
                descriptor,
                legacy_slots_pointer_ir=(
                    descriptor.legacy_slots_pointer_ir
                    if use_raw_pointer
                    else descriptor.legacy_slots_external_pointer_ir
                ),
                clean_slots_pointer_ir=(
                    descriptor.clean_slots_pointer_ir
                    if use_raw_pointer
                    else descriptor.clean_slots_external_pointer_ir
                ),
            ))

    data_line = _materialized_vref_witness_lookup_data_global(lookup_symbols)
    pointer_line = _materialized_vref_witness_lookup_pointer_global(len(lookup_symbols))
    count_line = _materialized_vref_witness_lookup_count_global(len(lookup_symbols))
    data_symbol = _materialized_vref_witness_lookup_data_symbol()
    if _global_definition_match(rewritten, data_symbol) is not None:
        replacements.append((*_global_line_span(rewritten, data_symbol), data_line))
    if _global_definition_match(rewritten, VREF_WITNESS_LOOKUP_INDEX_SYMBOL) is not None:
        replacements.append((*_global_line_span(rewritten, VREF_WITNESS_LOOKUP_INDEX_SYMBOL), pointer_line))
    if _global_definition_match(rewritten, VREF_WITNESS_LOOKUP_COUNT_SYMBOL) is not None:
        replacements.append((*_global_line_span(rewritten, VREF_WITNESS_LOOKUP_COUNT_SYMBOL), count_line))

    for start, end, replacement in sorted(replacements, key=lambda item: item[0], reverse=True):
        rewritten = rewritten[:start] + replacement + rewritten[end:]

    new_globals = vtable_lines
    if declarations:
        new_globals.extend(declarations.values())
    if _global_definition_match(rewritten, data_symbol) is None:
        new_globals.append(data_line)
    if _global_definition_match(rewritten, VREF_WITNESS_LOOKUP_INDEX_SYMBOL) is None:
        new_globals.append(pointer_line)
    if _global_definition_match(rewritten, VREF_WITNESS_LOOKUP_COUNT_SYMBOL) is None:
        new_globals.append(count_line)
    if new_globals:
        rewritten = _insert_global_definitions(rewritten, new_globals)
    return rewritten


def materialize_linked_type_object_constructor_tables(
    main_ir: str,
    *,
    main_collection: InterfaceAbiManifestCollection,
    linkable_collection: InterfaceAbiManifestCollection,
) -> str:
    """Expand main-module constructor witness tables for already-known result layouts.

    Constructor dispatch returns a by-value variant owned by the main module.
    Support linking can only materialize linked entries whose actual type id is
    already present in the main table, because those entries have a result index
    and storage layout in the main result variant. Unknown actual layouts remain
    part of the collected ABI summary, but are not callable from this main
    module's constructor table until the source result variant admits them.
    """

    constructor_groups = {
        group.target_key_hash: group
        for group in linkable_collection.merged_constructor_tables
    }
    current_entries = {
        header.symbol: tuple(
            entry
            for entry in main_collection.constructor_entries
            if entry.table_symbol == header.symbol
        )
        for header in main_collection.constructor_table_headers
    }
    main_result_indices = _constructor_result_indices_by_target(main_collection)
    helper_pointer_ir = _constructor_helper_pointer_ir_by_target(linkable_collection)
    rewritten = main_ir
    declarations: dict[str, str] = {}
    replacements: list[tuple[int, int, str]] = []
    for header in main_collection.constructor_table_headers:
        group = constructor_groups.get(header.target_key_hash)
        if group is None or header.entries_symbol is None:
            continue
        result_indices = main_result_indices.get(header.target_key_hash, {})
        merged_entries: list[TypeObjectConstructorEntry] = []
        for entry in group.entries:
            result_index = result_indices.get(entry.actual_type_id)
            if result_index is None:
                continue
            pointer_ir = helper_pointer_ir.get((
                header.target_key_hash,
                entry.actual_type_id,
                entry.boxed_constructor_helper_symbol,
            ))
            merged_entries.append(TypeObjectConstructorEntry(
                table_symbol=header.symbol,
                actual_type_id=entry.actual_type_id,
                result_index=result_index,
                boxed_constructor_helper_symbol=entry.boxed_constructor_helper_symbol,
                boxed_constructor_helper_pointer_ir=pointer_ir,
            ))
        if not merged_entries:
            continue
        merged_entries_tuple = tuple(sorted(merged_entries, key=lambda entry: entry.actual_type_id))
        existing_entries = current_entries.get(header.symbol, ())
        if _constructor_entry_identity(existing_entries) == _constructor_entry_identity(merged_entries_tuple):
            continue
        entries_line = _materialized_constructor_entries_global(header.entries_symbol, merged_entries_tuple)
        descriptor_line = _materialized_type_object_descriptor_global(
            symbol=header.symbol,
            abi_version=header.abi_version,
            target_key_hash=header.target_key_hash,
            member_key_hash=header.member_key_hash,
            entry_count=len(merged_entries_tuple),
            entries_symbol=header.entries_symbol,
            entry_type="{i64, i64, i8*}",
        )
        replacements.append((*_global_line_span(rewritten, header.entries_symbol), entries_line))
        replacements.append((*_global_line_span(rewritten, header.symbol), descriptor_line))
        for entry in merged_entries_tuple:
            declaration = _function_declaration_from_erased_pointer(
                entry.boxed_constructor_helper_symbol,
                entry.boxed_constructor_helper_pointer_ir,
            )
            if declaration is not None and not _has_function_declaration_or_definition(
                rewritten,
                entry.boxed_constructor_helper_symbol,
            ):
                declarations[entry.boxed_constructor_helper_symbol] = declaration
    for start, end, replacement in sorted(replacements, key=lambda item: item[0], reverse=True):
        rewritten = rewritten[:start] + replacement + rewritten[end:]
    if declarations:
        rewritten = _insert_function_declarations(rewritten, declarations.values())
    return rewritten


def materialize_linked_type_object_result_layout_index(
    main_ir: str,
    *,
    main_collection: InterfaceAbiManifestCollection,
    linkable_collection: InterfaceAbiManifestCollection,
) -> str:
    """Expand the main owned-result layout lookup index with linked layouts.

    Owned-erased type-object constructor calls look up result layout descriptors
    through the main executable's `__cy_type_object_result_layouts` index. A
    linked dependency may expose additional actual result layouts through its
    module-qualified manifest index, but those dependency descriptors are
    internal to their original module. Clone their ABI metadata into the main IR
    under deterministic materialized names so the final linked executable has a
    single lookup index that covers all collected actual type ids.
    """

    main_by_actual = {
        layout.actual_type_id: layout
        for layout in main_collection.merged_result_layouts
    }
    if not linkable_collection.merged_result_layouts:
        return main_ir

    layout_symbols: list[str] = []
    cloned_layouts: list[MergedTypeObjectResultLayout] = []
    for layout in linkable_collection.merged_result_layouts:
        existing = main_by_actual.get(layout.actual_type_id)
        if existing is not None and existing.symbols:
            layout_symbols.append(existing.symbols[0])
            continue
        materialized_symbol = _materialized_result_layout_symbol(layout.actual_type_id)
        layout_symbols.append(materialized_symbol)
        if _global_definition_match(main_ir, materialized_symbol) is None:
            cloned_layouts.append(layout)

    if not layout_symbols:
        return main_ir

    rewritten = main_ir
    replacements: list[tuple[int, int, str]] = []
    count_line = _materialized_result_layout_count_global(len(layout_symbols))
    index_line = _materialized_result_layout_index_global(layout_symbols)
    if _global_definition_match(rewritten, TYPE_OBJECT_RESULT_LAYOUT_COUNT_SYMBOL) is not None:
        replacements.append((*_global_line_span(rewritten, TYPE_OBJECT_RESULT_LAYOUT_COUNT_SYMBOL), count_line))
    if _global_definition_match(rewritten, TYPE_OBJECT_RESULT_LAYOUT_INDEX_SYMBOL) is not None:
        replacements.append((*_global_line_span(rewritten, TYPE_OBJECT_RESULT_LAYOUT_INDEX_SYMBOL), index_line))
    for start, end, replacement in sorted(replacements, key=lambda item: item[0], reverse=True):
        rewritten = rewritten[:start] + replacement + rewritten[end:]

    new_globals = []
    for layout in cloned_layouts:
        new_globals.append(_materialized_result_layout_descriptor_global(layout))
    if _global_definition_match(rewritten, TYPE_OBJECT_RESULT_LAYOUT_COUNT_SYMBOL) is None:
        new_globals.append(count_line)
    if _global_definition_match(rewritten, TYPE_OBJECT_RESULT_LAYOUT_INDEX_SYMBOL) is None:
        new_globals.append(index_line)
    if new_globals:
        rewritten = _insert_global_definitions(rewritten, new_globals)

    declarations = []
    for layout in cloned_layouts:
        drop = layout.drop_helper_symbol
        if drop is not None and not _has_function_declaration_or_definition(rewritten, drop):
            declarations.append(f'declare void @"{drop}"(i8*)')
    if declarations:
        rewritten = _insert_function_declarations(rewritten, declarations)
    return rewritten


def skipped_linked_type_object_constructor_entries(
    *,
    main_collection: InterfaceAbiManifestCollection,
    linkable_collection: InterfaceAbiManifestCollection,
) -> tuple[SkippedTypeObjectConstructorEntry, ...]:
    """Return linked constructor entries that cannot fit the main result layout.

    These entries are valid ABI summaries, but the current executable cannot
    materialize them because `type[Interface]()` returns a by-value
    `variant[...]` whose storage is fixed by the main module.
    """

    main_result_indices = _constructor_result_indices_by_target(main_collection)
    result_layouts_by_actual = {
        layout.actual_type_id: layout
        for layout in linkable_collection.merged_result_layouts
    }
    skipped: list[SkippedTypeObjectConstructorEntry] = []
    for group in linkable_collection.merged_constructor_tables:
        result_indices = main_result_indices.get(group.target_key_hash)
        if result_indices is None:
            continue
        for entry in group.entries:
            if entry.actual_type_id in result_indices:
                continue
            result_layout = result_layouts_by_actual.get(entry.actual_type_id)
            skipped.append(SkippedTypeObjectConstructorEntry(
                target_key_hash=group.target_key_hash,
                actual_type_id=entry.actual_type_id,
                boxed_constructor_helper_symbol=entry.boxed_constructor_helper_symbol,
                result_indices=entry.result_indices,
                table_symbols=group.table_symbols,
                result_layout_size=result_layout.size if result_layout is not None else None,
                result_layout_align=result_layout.align if result_layout is not None else None,
                result_layout_drop_helper_symbol=(
                    result_layout.drop_helper_symbol if result_layout is not None else None
                ),
                result_layout_symbols=result_layout.symbols if result_layout is not None else (),
            ))
    return tuple(sorted(
        skipped,
        key=lambda entry: (
            entry.target_key_hash,
            entry.actual_type_id,
            entry.boxed_constructor_helper_symbol or "",
            entry.result_indices,
        ),
    ))


def parse_interface_abi_manifests(ir: str) -> tuple[InterfaceAbiModuleManifest, ...]:
    """Parse module interface ABI manifests emitted by LLVM codegen."""

    manifests: list[InterfaceAbiModuleManifest] = []
    for match, body in _iter_module_manifest_bodies(ir):
        fields = _split_initializer_fields(body)
        if len(fields) != 8:
            raise ValueError(f"malformed interface ABI manifest {_module_manifest_symbol(match)}: expected 8 fields")
        manifest = InterfaceAbiModuleManifest(
            symbol=_module_manifest_symbol(match),
            module_component=_module_manifest_module_component(match),
            abi_version=_parse_i64(fields[0]),
            module_hash=_parse_i64(fields[1]),
            vref_count=_parse_i64(fields[2]),
            vref_index_symbol=_parse_i8_ptr_symbol(fields[3]),
            static_count=_parse_i64(fields[4]),
            static_index_symbol=_parse_i8_ptr_symbol(fields[5]),
            constructor_count=_parse_i64(fields[6]),
            constructor_index_symbol=_parse_i8_ptr_symbol(fields[7]),
        )
        _validate_manifest(manifest)
        manifests.append(manifest)
    manifests.sort(key=lambda manifest: manifest.symbol)
    return tuple(manifests)


def _iter_module_manifest_bodies(ir: str):
    for match in _MODULE_MANIFEST_RE.finditer(ir):
        initializer_start = ir.find("{", match.end())
        if initializer_start < 0:
            raise ValueError(f"malformed interface ABI manifest {_module_manifest_symbol(match)}: missing initializer")
        initializer_end = _find_matching_brace(ir, initializer_start)
        yield match, ir[initializer_start + 1:initializer_end]


def _module_manifest_symbol(match: re.Match) -> str:
    return match.group("symbol_quoted") or match.group("symbol_bare")


def _module_manifest_module_component(match: re.Match) -> str:
    return match.group("module_quoted") or match.group("module_bare")


def _find_matching_brace(text: str, start: int) -> int:
    depth = 0
    in_string = False
    escape = False
    for index in range(start, len(text)):
        char = text[index]
        if in_string:
            if escape:
                escape = False
            elif char == "\\":
                escape = True
            elif char == '"':
                in_string = False
            continue
        if char == '"':
            in_string = True
            continue
        if char == "{":
            depth += 1
            continue
        if char == "}":
            depth -= 1
            if depth == 0:
                return index
    raise ValueError("unterminated interface ABI manifest initializer")


def _validate_manifest(manifest: InterfaceAbiModuleManifest) -> None:
    if manifest.abi_version != INTERFACE_ABI_MODULE_MANIFEST_VERSION:
        raise ValueError(
            f"unsupported interface ABI manifest version {manifest.abi_version} in {manifest.symbol}"
        )
    if manifest.symbol != module_interface_abi_manifest_symbol(manifest.module_component):
        raise ValueError(f"interface ABI manifest symbol does not match module component: {manifest.symbol}")
    for count, symbol, label in (
        (manifest.vref_count, manifest.vref_index_symbol, "vref"),
        (manifest.static_count, manifest.static_index_symbol, "static"),
        (manifest.constructor_count, manifest.constructor_index_symbol, "constructor"),
    ):
        if count < 0:
            raise ValueError(f"negative {label} descriptor count in {manifest.symbol}")
        if count == 0 and symbol is not None:
            raise ValueError(f"{label} index pointer must be null when count is zero in {manifest.symbol}")
        if count > 0 and symbol is None:
            raise ValueError(f"{label} index pointer is null when count is nonzero in {manifest.symbol}")


def _manifest_index_symbols(
    ir: str,
    manifest: InterfaceAbiModuleManifest,
    label: str,
    expected_count: int,
    index_symbol: str | None,
) -> tuple[str, ...]:
    if expected_count == 0:
        return ()
    if index_symbol is None:
        raise ValueError(f"{label} index pointer is null when count is nonzero in {manifest.symbol}")
    symbols = _parse_global_pointer_index(ir, index_symbol)
    if len(symbols) != expected_count:
        raise ValueError(
            f"{label} index {index_symbol} has {len(symbols)} entries but manifest {manifest.symbol} declares {expected_count}"
    )
    return symbols


def _module_result_layout_symbols(ir: str, module_component: str) -> tuple[str, ...]:
    count_symbol = module_type_object_result_layout_count_symbol(module_component)
    index_symbol = module_type_object_result_layout_index_symbol(module_component)
    has_count = _global_definition_match(ir, count_symbol) is not None
    has_index = _global_definition_match(ir, index_symbol) is not None
    if not has_count and not has_index:
        return ()
    if not has_count:
        raise ValueError(f"type-object result layout index {index_symbol} exists without count {count_symbol}")
    count = _parse_global_i64_constant(ir, count_symbol)
    if count < 0:
        raise ValueError(f"negative type-object result layout count in {count_symbol}")
    if count == 0:
        if has_index:
            raise ValueError(f"type-object result layout index pointer must be absent when count is zero in {count_symbol}")
        return ()
    if not has_index:
        raise ValueError(f"type-object result layout index {index_symbol} is missing when count is nonzero in {count_symbol}")
    symbols = _parse_global_pointer_index(ir, index_symbol)
    if len(symbols) != count:
        raise ValueError(
            f"type-object result layout index {index_symbol} has {len(symbols)} entries but count {count_symbol} declares {count}"
        )
    return symbols


def _parse_global_pointer_index(ir: str, symbol: str) -> tuple[str, ...]:
    body = _global_array_initializer_body(ir, symbol)
    return tuple(_symbol_refs(body))


def _parse_vref_witness_descriptor(ir: str, symbol: str) -> VrefWitnessDescriptor:
    fields = _global_struct_initializer_fields(ir, symbol)
    if len(fields) not in (5, 6, 7):
        raise ValueError(f"malformed vref witness descriptor {symbol}: expected 5, 6 or 7 fields")
    abi_version = _parse_i64(fields[0])
    vtable_handle_symbol = None
    vtable_handle_pointer_ir = None
    if len(fields) == 5:
        if abi_version != 1:
            raise ValueError(f"unsupported vref witness descriptor version {abi_version} in {symbol}")
        target_key_hash = None
        slot_count = _parse_i64(fields[1])
        actual_type_id = _parse_i64(fields[2])
        legacy_slots_symbol = _parse_erased_pointer_symbol(fields[3])
        clean_slots_symbol = _parse_erased_pointer_symbol(fields[4])
        legacy_slots_pointer_ir = fields[3].strip()
        clean_slots_pointer_ir = fields[4].strip()
    elif len(fields) == 6:
        if abi_version != 2:
            raise ValueError(f"unsupported vref witness descriptor version {abi_version} in {symbol}")
        target_key_hash = _parse_i64(fields[1])
        slot_count = _parse_i64(fields[2])
        actual_type_id = _parse_i64(fields[3])
        legacy_slots_symbol = _parse_erased_pointer_symbol(fields[4])
        clean_slots_symbol = _parse_erased_pointer_symbol(fields[5])
        legacy_slots_pointer_ir = fields[4].strip()
        clean_slots_pointer_ir = fields[5].strip()
    else:
        if abi_version != VREF_WITNESS_DESCRIPTOR_ABI_VERSION:
            raise ValueError(f"unsupported vref witness descriptor version {abi_version} in {symbol}")
        target_key_hash = _parse_i64(fields[1])
        slot_count = _parse_i64(fields[2])
        actual_type_id = _parse_i64(fields[3])
        legacy_slots_symbol = _parse_erased_pointer_symbol(fields[4])
        clean_slots_symbol = _parse_erased_pointer_symbol(fields[5])
        legacy_slots_pointer_ir = fields[4].strip()
        clean_slots_pointer_ir = fields[5].strip()
        vtable_handle_symbol = _parse_erased_pointer_symbol(fields[6])
        vtable_handle_pointer_ir = fields[6].strip()
    descriptor = VrefWitnessDescriptor(
        symbol=symbol,
        abi_version=abi_version,
        target_key_hash=target_key_hash,
        slot_count=slot_count,
        actual_type_id=actual_type_id,
        legacy_slots_symbol=legacy_slots_symbol,
        clean_slots_symbol=clean_slots_symbol,
        legacy_slots_pointer_ir=legacy_slots_pointer_ir,
        clean_slots_pointer_ir=clean_slots_pointer_ir,
        legacy_slots_external_pointer_ir=(
            legacy_slots_pointer_ir
            if _pointer_ir_is_externally_resolvable(ir, legacy_slots_pointer_ir)
            else None
        ),
        clean_slots_external_pointer_ir=(
            clean_slots_pointer_ir
            if _pointer_ir_is_externally_resolvable(ir, clean_slots_pointer_ir)
            else None
        ),
        vtable_handle_symbol=vtable_handle_symbol,
        vtable_handle_pointer_ir=vtable_handle_pointer_ir,
        vtable_handle_external_pointer_ir=(
            vtable_handle_pointer_ir
            if _pointer_ir_is_externally_resolvable(ir, vtable_handle_pointer_ir)
            else None
        ),
    )
    if descriptor.slot_count < 0:
        raise ValueError(f"negative vref slot count in {symbol}")
    return descriptor


def _parse_type_object_dispatch_table_descriptor(
    ir: str,
    symbol: str,
    *,
    label: str,
) -> TypeObjectDispatchTableDescriptor:
    fields = _global_struct_initializer_fields(ir, symbol)
    if len(fields) != 5:
        raise ValueError(f"malformed type-object {label} descriptor {symbol}: expected 5 fields")
    descriptor = TypeObjectDispatchTableDescriptor(
        symbol=symbol,
        abi_version=_parse_i64(fields[0]),
        target_key_hash=_parse_i64(fields[1]),
        member_key_hash=_parse_i64(fields[2]),
        entry_count=_parse_i64(fields[3]),
        entries_symbol=_parse_erased_pointer_symbol(fields[4]),
    )
    expected_version = (
        TYPE_OBJECT_CONSTRUCTOR_TABLE_ABI_VERSION
        if label == "constructor"
        else TYPE_OBJECT_STATIC_WITNESS_TABLE_ABI_VERSION
    )
    if descriptor.abi_version != expected_version:
        raise ValueError(f"unsupported type-object {label} descriptor version {descriptor.abi_version} in {symbol}")
    if descriptor.entry_count < 0:
        raise ValueError(f"negative type-object {label} entry count in {symbol}")
    if descriptor.entry_count > 0 and descriptor.entries_symbol is None:
        raise ValueError(f"type-object {label} descriptor entries pointer is null in {symbol}")
    return descriptor


def _parse_type_object_result_layout_descriptor(ir: str, symbol: str) -> TypeObjectResultLayoutDescriptor:
    fields = _global_struct_initializer_fields(ir, symbol)
    if len(fields) != 5:
        raise ValueError(f"malformed type-object result layout descriptor {symbol}: expected 5 fields")
    descriptor = TypeObjectResultLayoutDescriptor(
        symbol=symbol,
        abi_version=_parse_i64(fields[0]),
        actual_type_id=_parse_i64(fields[1]),
        size=_parse_i64(fields[2]),
        align=_parse_i64(fields[3]),
        drop_helper_symbol=_parse_erased_pointer_symbol(fields[4]),
    )
    if descriptor.abi_version != TYPE_OBJECT_RESULT_LAYOUT_ABI_VERSION:
        raise ValueError(f"unsupported type-object result layout descriptor version {descriptor.abi_version} in {symbol}")
    if descriptor.size < 0:
        raise ValueError(f"negative type-object result layout size in {symbol}")
    if descriptor.align <= 0:
        raise ValueError(f"nonpositive type-object result layout alignment in {symbol}")
    return descriptor


def _parse_type_object_static_entries(
    ir: str,
    header: TypeObjectDispatchTableDescriptor,
) -> tuple[TypeObjectStaticWitnessEntry, ...]:
    if header.entry_count == 0:
        return ()
    if header.entries_symbol is None:
        raise ValueError(f"type-object static descriptor entries pointer is null in {header.symbol}")
    body = _global_array_initializer_body(ir, header.entries_symbol)
    entries = []
    for entry_text in _split_initializer_fields(body):
        fields = _entry_initializer_fields(entry_text)
        if len(fields) != 2:
            raise ValueError(f"malformed type-object static entry in {header.entries_symbol}: expected 2 fields")
        entries.append(TypeObjectStaticWitnessEntry(
            table_symbol=header.symbol,
            actual_type_id=_parse_i64(fields[0]),
            function_symbol=_parse_erased_pointer_symbol(fields[1]),
            function_pointer_ir=_normalize_erased_function_pointer_ir(
                ir,
                fields[1],
                _parse_erased_pointer_symbol(fields[1]),
            ),
        ))
    if len(entries) != header.entry_count:
        raise ValueError(
            f"type-object static entries {header.entries_symbol} has {len(entries)} entries but descriptor {header.symbol} declares {header.entry_count}"
        )
    return tuple(entries)


def _parse_type_object_constructor_entries(
    ir: str,
    header: TypeObjectDispatchTableDescriptor,
) -> tuple[TypeObjectConstructorEntry, ...]:
    if header.entry_count == 0:
        return ()
    if header.entries_symbol is None:
        raise ValueError(f"type-object constructor descriptor entries pointer is null in {header.symbol}")
    body = _global_array_initializer_body(ir, header.entries_symbol)
    entries = []
    for entry_text in _split_initializer_fields(body):
        fields = _entry_initializer_fields(entry_text)
        if len(fields) != 3:
            raise ValueError(f"malformed type-object constructor entry in {header.entries_symbol}: expected 3 fields")
        entries.append(TypeObjectConstructorEntry(
            table_symbol=header.symbol,
            actual_type_id=_parse_i64(fields[0]),
            result_index=_parse_i64(fields[1]),
            boxed_constructor_helper_symbol=_parse_erased_pointer_symbol(fields[2]),
            boxed_constructor_helper_pointer_ir=_normalize_erased_function_pointer_ir(
                ir,
                fields[2],
                _parse_erased_pointer_symbol(fields[2]),
            ),
        ))
    if len(entries) != header.entry_count:
        raise ValueError(
            f"type-object constructor entries {header.entries_symbol} has {len(entries)} entries but descriptor {header.symbol} declares {header.entry_count}"
        )
    return tuple(entries)


def _merge_static_dispatch_entries(
    groups: dict[tuple[int, int], dict],
    header: TypeObjectDispatchTableDescriptor,
    entries: tuple[TypeObjectStaticWitnessEntry, ...],
) -> None:
    key = (header.target_key_hash, header.member_key_hash)
    group = groups.setdefault(key, {"tables": [], "entries": {}})
    group["tables"].append(header.symbol)
    by_actual = group["entries"]
    for entry in entries:
        existing = by_actual.get(entry.actual_type_id)
        if existing is not None:
            if existing.function_symbol != entry.function_symbol:
                raise ValueError(
                    "conflicting type-object static witness entry "
                    f"for actual type id {entry.actual_type_id} in target/member ABI group {key}: "
                    f"{existing.function_symbol!r} vs {entry.function_symbol!r}"
                )
            continue
        by_actual[entry.actual_type_id] = entry


def _merge_constructor_dispatch_entries(
    groups: dict[int, dict],
    header: TypeObjectDispatchTableDescriptor,
    entries: tuple[TypeObjectConstructorEntry, ...],
) -> None:
    key = header.target_key_hash
    group = groups.setdefault(key, {"tables": [], "entries": {}})
    group["tables"].append(header.symbol)
    by_actual = group["entries"]
    for entry in entries:
        existing = by_actual.get(entry.actual_type_id)
        if existing is not None:
            if existing["helper"] != entry.boxed_constructor_helper_symbol:
                raise ValueError(
                    "conflicting type-object constructor witness entry "
                    f"for actual type id {entry.actual_type_id} in target ABI group {key}: "
                    f"{existing['helper']!r} vs {entry.boxed_constructor_helper_symbol!r}"
                )
            existing["result_indices"].add(entry.result_index)
            continue
        by_actual[entry.actual_type_id] = {
            "actual_type_id": entry.actual_type_id,
            "helper": entry.boxed_constructor_helper_symbol,
            "result_indices": {entry.result_index},
        }


def _merge_result_layout_descriptor(
    groups: dict[int, dict],
    descriptor: TypeObjectResultLayoutDescriptor,
) -> None:
    existing = groups.get(descriptor.actual_type_id)
    if existing is not None:
        if (
            existing["size"] != descriptor.size
            or existing["align"] != descriptor.align
            or existing["drop_helper"] != descriptor.drop_helper_symbol
        ):
            raise ValueError(
                "conflicting type-object result layout "
                f"for actual type id {descriptor.actual_type_id}: "
                f"({existing['size']}, {existing['align']}, {existing['drop_helper']!r}) vs "
                f"({descriptor.size}, {descriptor.align}, {descriptor.drop_helper_symbol!r})"
            )
        existing["symbols"].add(descriptor.symbol)
        return
    groups[descriptor.actual_type_id] = {
        "actual_type_id": descriptor.actual_type_id,
        "size": descriptor.size,
        "align": descriptor.align,
        "drop_helper": descriptor.drop_helper_symbol,
        "symbols": {descriptor.symbol},
    }


def _merge_vref_witness_descriptor(
    groups: dict[tuple[int, int], dict],
    descriptor: VrefWitnessDescriptor,
) -> None:
    if descriptor.target_key_hash is None:
        return
    key = (descriptor.target_key_hash, descriptor.actual_type_id)
    existing = groups.get(key)
    if existing is not None:
        if existing["slot_count"] != descriptor.slot_count:
            raise ValueError(
                "conflicting vref witness descriptor slot count "
                f"for target/actual ABI group {key}: "
                f"{existing['slot_count']} vs {descriptor.slot_count}"
            )
        existing["legacy_slots"].add(descriptor.legacy_slots_symbol)
        existing["clean_slots"].add(descriptor.clean_slots_symbol)
        existing["legacy_slots_ir"].add(descriptor.legacy_slots_pointer_ir)
        existing["clean_slots_ir"].add(descriptor.clean_slots_pointer_ir)
        existing["legacy_external_slots_ir"].add(descriptor.legacy_slots_external_pointer_ir)
        existing["clean_external_slots_ir"].add(descriptor.clean_slots_external_pointer_ir)
        existing["vtable_handles"].add(descriptor.vtable_handle_symbol)
        existing["vtable_handle_ir"].add(descriptor.vtable_handle_pointer_ir)
        existing["vtable_external_handle_ir"].add(descriptor.vtable_handle_external_pointer_ir)
        existing["symbols"].add(descriptor.symbol)
        return
    groups[key] = {
        "target_key_hash": descriptor.target_key_hash,
        "actual_type_id": descriptor.actual_type_id,
        "slot_count": descriptor.slot_count,
        "legacy_slots": {descriptor.legacy_slots_symbol},
        "clean_slots": {descriptor.clean_slots_symbol},
        "legacy_slots_ir": {descriptor.legacy_slots_pointer_ir},
        "clean_slots_ir": {descriptor.clean_slots_pointer_ir},
        "legacy_external_slots_ir": {descriptor.legacy_slots_external_pointer_ir},
        "clean_external_slots_ir": {descriptor.clean_slots_external_pointer_ir},
        "vtable_handles": {descriptor.vtable_handle_symbol},
        "vtable_handle_ir": {descriptor.vtable_handle_pointer_ir},
        "vtable_external_handle_ir": {descriptor.vtable_handle_external_pointer_ir},
        "symbols": {descriptor.symbol},
    }


def _single_symbol_or_none(symbols: set[str | None]) -> str | None:
    non_null = sorted(symbol for symbol in symbols if symbol is not None)
    if not non_null:
        return None
    return non_null[0]


def _single_pointer_ir_or_none(values: set[str | None]) -> str | None:
    non_null = sorted(value for value in values if value is not None and value != "null")
    if not non_null:
        return None
    return non_null[0]


def _merged_vref_descriptors_tuple(
    groups: dict[tuple[int, int], dict],
) -> tuple[MergedVrefWitnessDescriptor, ...]:
    merged = []
    for entry in groups.values():
        merged.append(MergedVrefWitnessDescriptor(
            target_key_hash=entry["target_key_hash"],
            actual_type_id=entry["actual_type_id"],
            slot_count=entry["slot_count"],
            legacy_slots_symbol=_single_symbol_or_none(entry["legacy_slots"]),
            clean_slots_symbol=_single_symbol_or_none(entry["clean_slots"]),
            legacy_slots_pointer_ir=_single_pointer_ir_or_none(entry["legacy_slots_ir"]),
            clean_slots_pointer_ir=_single_pointer_ir_or_none(entry["clean_slots_ir"]),
            legacy_slots_external_pointer_ir=_single_pointer_ir_or_none(entry["legacy_external_slots_ir"]),
            clean_slots_external_pointer_ir=_single_pointer_ir_or_none(entry["clean_external_slots_ir"]),
            vtable_handle_symbol=_single_symbol_or_none(entry["vtable_handles"]),
            vtable_handle_pointer_ir=_single_pointer_ir_or_none(entry["vtable_handle_ir"]),
            vtable_handle_external_pointer_ir=_single_pointer_ir_or_none(entry["vtable_external_handle_ir"]),
            symbols=tuple(sorted(entry["symbols"])),
        ))
    return tuple(sorted(merged, key=lambda entry: (entry.target_key_hash, entry.actual_type_id)))


def _merged_result_layouts_tuple(groups: dict[int, dict]) -> tuple[MergedTypeObjectResultLayout, ...]:
    merged = []
    for entry in groups.values():
        merged.append(MergedTypeObjectResultLayout(
            actual_type_id=entry["actual_type_id"],
            size=entry["size"],
            align=entry["align"],
            drop_helper_symbol=entry["drop_helper"],
            symbols=tuple(sorted(entry["symbols"])),
        ))
    return tuple(sorted(merged, key=lambda entry: entry.actual_type_id))


def _merged_static_tables_tuple(groups: dict[tuple[int, int], dict]) -> tuple[MergedTypeObjectStaticWitnessTable, ...]:
    merged = []
    for (target_hash, member_hash), group in groups.items():
        merged.append(MergedTypeObjectStaticWitnessTable(
            target_key_hash=target_hash,
            member_key_hash=member_hash,
            table_symbols=tuple(sorted(group["tables"])),
            entries=tuple(sorted(group["entries"].values(), key=lambda entry: entry.actual_type_id)),
        ))
    return tuple(sorted(merged, key=lambda group: (group.target_key_hash, group.member_key_hash)))


def _merged_constructor_tables_tuple(groups: dict[int, dict]) -> tuple[MergedTypeObjectConstructorTable, ...]:
    merged = []
    for target_hash, group in groups.items():
        entries = [
            MergedTypeObjectConstructorEntry(
                actual_type_id=entry["actual_type_id"],
                boxed_constructor_helper_symbol=entry["helper"],
                result_indices=tuple(sorted(entry["result_indices"])),
            )
            for entry in group["entries"].values()
        ]
        merged.append(MergedTypeObjectConstructorTable(
            target_key_hash=target_hash,
            table_symbols=tuple(sorted(group["tables"])),
            entries=tuple(sorted(entries, key=lambda entry: entry.actual_type_id)),
        ))
    return tuple(sorted(merged, key=lambda group: group.target_key_hash))


def _global_struct_initializer_fields(ir: str, symbol: str) -> list[str]:
    match = _global_definition_match(ir, symbol)
    if match is None:
        raise ValueError(f"missing interface ABI descriptor global {symbol}")
    constant_pos = ir.find("constant", match.end())
    if constant_pos < 0:
        raise ValueError(f"malformed interface ABI descriptor global {symbol}: missing constant initializer")
    initializer_start = ir.find("{", constant_pos + len("constant"))
    if initializer_start < 0:
        raise ValueError(f"malformed interface ABI descriptor global {symbol}: missing struct initializer")
    initializer_start = ir.find("{", _find_matching_brace(ir, initializer_start) + 1)
    if initializer_start < 0:
        raise ValueError(f"malformed interface ABI descriptor global {symbol}: missing struct initializer")
    initializer_end = _find_matching_brace(ir, initializer_start)
    return _split_initializer_fields(ir[initializer_start + 1:initializer_end])


def _entry_initializer_fields(entry_text: str) -> list[str]:
    type_start = entry_text.find("{")
    if type_start < 0:
        raise ValueError(f"malformed entry initializer {entry_text!r}: missing entry type")
    type_end = _find_matching_brace(entry_text, type_start)
    initializer_start = entry_text.find("{", type_end + 1)
    if initializer_start < 0:
        raise ValueError(f"malformed entry initializer {entry_text!r}: missing entry value")
    initializer_end = _find_matching_brace(entry_text, initializer_start)
    return _split_initializer_fields(entry_text[initializer_start + 1:initializer_end])


def _global_array_initializer_body(ir: str, symbol: str) -> str:
    match = _global_definition_match(ir, symbol)
    if match is None:
        raise ValueError(f"missing interface ABI index global {symbol}")
    constant_pos = ir.find("constant", match.end())
    if constant_pos < 0:
        raise ValueError(f"malformed interface ABI index global {symbol}: missing constant initializer")
    array_type_start = ir.find("[", constant_pos)
    if array_type_start < 0:
        raise ValueError(f"malformed interface ABI index global {symbol}: missing array type")
    array_type_end = _find_matching_delimiter(ir, array_type_start, "[", "]")
    initializer_start = ir.find("[", array_type_end + 1)
    if initializer_start < 0:
        raise ValueError(f"malformed interface ABI index global {symbol}: missing array initializer")
    initializer_end = _find_matching_delimiter(ir, initializer_start, "[", "]")
    return ir[initializer_start + 1:initializer_end]


def _split_initializer_fields(body: str) -> list[str]:
    fields: list[str] = []
    start = 0
    depth = 0
    in_string = False
    escape = False
    for index, char in enumerate(body):
        if in_string:
            if escape:
                escape = False
            elif char == "\\":
                escape = True
            elif char == '"':
                in_string = False
            continue
        if char == '"':
            in_string = True
            continue
        if char in "([{":
            depth += 1
            continue
        if char in ")]}":
            depth -= 1
            continue
        if char == "," and depth == 0:
            fields.append(body[start:index].strip())
            start = index + 1
    fields.append(body[start:].strip())
    return fields


def _find_matching_delimiter(text: str, start: int, open_char: str, close_char: str) -> int:
    depth = 0
    in_string = False
    escape = False
    for index in range(start, len(text)):
        char = text[index]
        if in_string:
            if escape:
                escape = False
            elif char == "\\":
                escape = True
            elif char == '"':
                in_string = False
            continue
        if char == '"':
            in_string = True
            continue
        if char == open_char:
            depth += 1
            continue
        if char == close_char:
            depth -= 1
            if depth == 0:
                return index
    raise ValueError(f"unterminated delimiter {open_char}{close_char}")


def _parse_i64(field: str) -> int:
    prefix = "i64 "
    if not field.startswith(prefix):
        raise ValueError(f"expected i64 field, got {field!r}")
    return int(field[len(prefix):].strip())


def _parse_global_i64_constant(ir: str, symbol: str) -> int:
    match = re.search(
        rf'{_symbol_ref_pattern(symbol)}\s*=\s*(?:[^=]*?\s)?constant\s+i64\s+(?P<value>-?\d+)',
        ir,
    )
    if match is None:
        raise ValueError(f"missing i64 constant global {symbol}")
    return int(match.group("value"))


def _parse_i8_ptr_symbol(field: str) -> str | None:
    if re.fullmatch(r"(?:i8\*|ptr)\s+null", field):
        return None
    symbol = _first_symbol_ref(field)
    if symbol is None:
        raise ValueError(f"expected i8* symbol pointer, got {field!r}")
    return symbol


def _parse_erased_pointer_symbol(field: str) -> str | None:
    if field.endswith(" null"):
        return None
    symbol = _first_symbol_ref(field)
    if symbol is None:
        raise ValueError(f"expected pointer symbol, got {field!r}")
    return symbol


def _symbol_refs(text: str) -> list[str]:
    return [match.group("quoted") or match.group("bare") for match in _SYMBOL_REF_RE.finditer(text)]


def _pointer_ir_is_externally_resolvable(ir: str, pointer_ir: str | None) -> bool:
    if pointer_ir is None or pointer_ir.endswith(" null"):
        return False
    for symbol in _symbol_refs(pointer_ir):
        match = _global_definition_match(ir, symbol)
        if match is None:
            continue
        line_start = ir.rfind("\n", 0, match.start()) + 1
        line_end = ir.find("\n", match.end())
        if line_end < 0:
            line_end = len(ir)
        line = ir[line_start:line_end]
        if re.search(r"\b(?:internal|private)\b", line):
            return False
    return True


def _first_symbol_ref(text: str) -> str | None:
    match = _SYMBOL_REF_RE.search(text)
    if match is None:
        return None
    return match.group("quoted") or match.group("bare")


def _global_definition_match(ir: str, symbol: str):
    return re.search(rf'{_symbol_ref_pattern(symbol)}\s*=', ir)


def _symbol_ref_pattern(symbol: str) -> str:
    escaped = re.escape(symbol)
    return rf'@(?:"{escaped}"|{escaped})'


def _normalize_erased_function_pointer_ir(ir: str, field: str, symbol: str | None) -> str:
    if symbol is None or field.endswith(" null"):
        return field
    if "i8*" in field:
        return field
    signature = _function_signature_from_ir(ir, symbol)
    if signature is None:
        return field
    ret_type, arg_types = signature
    return f'i8* bitcast ({ret_type} ({arg_types})* @"{symbol}" to i8*)'


def _function_signature_from_ir(ir: str, symbol: str) -> tuple[str, str] | None:
    match = re.search(
        rf'\b(?:declare|define)\s+(?P<ret>.+?)\s+{_symbol_ref_pattern(symbol)}\s*\((?P<args>[^)]*)\)',
        ir,
    )
    if match is None:
        return None
    ret_type = match.group("ret").strip()
    args = match.group("args").strip()
    if not args:
        return ret_type, ""
    arg_types = ", ".join(_function_argument_type(arg) for arg in args.split(","))
    return ret_type, arg_types


def _function_argument_type(arg: str) -> str:
    tokens = arg.strip().split()
    while tokens and tokens[-1].startswith("%"):
        tokens.pop()
    return " ".join(tokens)


def _static_entry_identity(entries) -> tuple[tuple[int, str | None], ...]:
    return tuple((entry.actual_type_id, entry.function_symbol) for entry in entries)


def _constructor_entry_identity(entries) -> tuple[tuple[int, int, str | None], ...]:
    return tuple((
        entry.actual_type_id,
        entry.result_index,
        entry.boxed_constructor_helper_symbol,
    ) for entry in entries)


def _constructor_result_indices_by_target(
    collection: InterfaceAbiManifestCollection,
) -> dict[int, dict[int, int]]:
    headers = {header.symbol: header for header in collection.constructor_table_headers}
    result: dict[int, dict[int, int]] = {}
    for entry in collection.constructor_entries:
        header = headers.get(entry.table_symbol)
        if header is None:
            continue
        by_actual = result.setdefault(header.target_key_hash, {})
        by_actual.setdefault(entry.actual_type_id, entry.result_index)
    return result


def _constructor_helper_pointer_ir_by_target(
    collection: InterfaceAbiManifestCollection,
) -> dict[tuple[int, int, str | None], str | None]:
    headers = {header.symbol: header for header in collection.constructor_table_headers}
    result: dict[tuple[int, int, str | None], str | None] = {}
    for entry in collection.constructor_entries:
        header = headers.get(entry.table_symbol)
        if header is None:
            continue
        result.setdefault(
            (header.target_key_hash, entry.actual_type_id, entry.boxed_constructor_helper_symbol),
            entry.boxed_constructor_helper_pointer_ir,
        )
    return result


def _materialized_static_entries_global(symbol: str, entries) -> str:
    entry_type = "{i64, i8*}"
    values = []
    for entry in entries:
        function_pointer = entry.function_pointer_ir or "i8* null"
        values.append(f"{entry_type} {{i64 {entry.actual_type_id}, {function_pointer}}}")
    return (
        f'@"{symbol}" = internal constant '
        f'[{len(values)} x {entry_type}] [{", ".join(values)}]'
    )


def _materialized_constructor_entries_global(symbol: str, entries) -> str:
    entry_type = "{i64, i64, i8*}"
    values = []
    for entry in entries:
        helper_pointer = entry.boxed_constructor_helper_pointer_ir or "i8* null"
        values.append(
            f"{entry_type} {{i64 {entry.actual_type_id}, i64 {entry.result_index}, {helper_pointer}}}"
        )
    return (
        f'@"{symbol}" = internal constant '
        f'[{len(values)} x {entry_type}] [{", ".join(values)}]'
    )


def _materialized_result_layout_symbol(actual_type_id: int) -> str:
    return f"__cy_linked_type_object_result_layout_{actual_type_id}"


def _materialized_vref_witness_lookup_data_symbol() -> str:
    return f"{VREF_WITNESS_LOOKUP_INDEX_SYMBOL}_data"


def _materialized_vref_witness_vtable_symbol(target_key_hash: int, actual_type_id: int) -> str:
    return f"__cy_linked_vref_witness_{target_key_hash}_{actual_type_id}"


def _vref_witness_vtable_type() -> str:
    return "{i8**, i8**, i64, i64}"


def _vref_witness_lookup_entry_type() -> str:
    return "{i64, i64, {i8**, i8**, i64, i64}*}"


def _materialized_vref_witness_vtable_global(
    descriptor: MergedVrefWitnessDescriptor,
    *,
    legacy_slots_pointer_ir: str | None,
    clean_slots_pointer_ir: str | None,
) -> str:
    if legacy_slots_pointer_ir is None or clean_slots_pointer_ir is None:
        raise ValueError("vref witness descriptor requires slot pointer IR for materialization")
    symbol = _materialized_vref_witness_vtable_symbol(
        descriptor.target_key_hash,
        descriptor.actual_type_id,
    )
    return (
        f'@"{symbol}" = internal constant {_vref_witness_vtable_type()} '
        f'{{{legacy_slots_pointer_ir}, {clean_slots_pointer_ir}, '
        f'i64 {descriptor.slot_count}, i64 {descriptor.actual_type_id}}}'
    )


def _external_vref_witness_vtable_declaration(symbol: str) -> str:
    return f'@"{symbol}" = external constant {_vref_witness_vtable_type()}'


def _materialized_vref_witness_lookup_data_global(
    entries: list[tuple[MergedVrefWitnessDescriptor, str]],
) -> str:
    entry_type = _vref_witness_lookup_entry_type()
    values = ", ".join(
        f'{entry_type} {{i64 {descriptor.target_key_hash}, i64 {descriptor.actual_type_id}, '
        f'{_vref_witness_vtable_type()}* @"{symbol}"}}'
        for descriptor, symbol in entries
    )
    return (
        f'@"{_materialized_vref_witness_lookup_data_symbol()}" = internal constant '
        f'[{len(entries)} x {entry_type}] [{values}]'
    )


def _materialized_vref_witness_lookup_pointer_global(count: int) -> str:
    entry_type = _vref_witness_lookup_entry_type()
    data_symbol = _materialized_vref_witness_lookup_data_symbol()
    return (
        f'@"{VREF_WITNESS_LOOKUP_INDEX_SYMBOL}" = internal constant {entry_type}* '
        f'getelementptr ([{count} x {entry_type}], [{count} x {entry_type}]* @"{data_symbol}", i32 0, i32 0)'
    )


def _materialized_vref_witness_lookup_count_global(count: int) -> str:
    return f'@"{VREF_WITNESS_LOOKUP_COUNT_SYMBOL}" = internal constant i64 {count}'


def _materialized_result_layout_descriptor_global(layout: MergedTypeObjectResultLayout) -> str:
    descriptor_type = "{i64, i64, i64, i64, i8*}"
    if layout.drop_helper_symbol is None:
        drop_pointer = "i8* null"
    else:
        drop_pointer = f'i8* bitcast (void (i8*)* @"{layout.drop_helper_symbol}" to i8*)'
    return (
        f'@"{_materialized_result_layout_symbol(layout.actual_type_id)}" = internal constant {descriptor_type} '
        f'{{i64 {TYPE_OBJECT_RESULT_LAYOUT_ABI_VERSION}, i64 {layout.actual_type_id}, '
        f'i64 {layout.size}, i64 {layout.align}, {drop_pointer}}}'
    )


def _materialized_result_layout_index_global(symbols: list[str]) -> str:
    descriptor_type = "{i64, i64, i64, i64, i8*}"
    values = [f'{descriptor_type}* @"{symbol}"' for symbol in symbols]
    return (
        f'@"{TYPE_OBJECT_RESULT_LAYOUT_INDEX_SYMBOL}" = internal constant '
        f'[{len(values)} x {descriptor_type}*] [{", ".join(values)}]'
    )


def _materialized_result_layout_count_global(count: int) -> str:
    return f'@"{TYPE_OBJECT_RESULT_LAYOUT_COUNT_SYMBOL}" = internal constant i64 {count}'


def _materialized_type_object_descriptor_global(
    *,
    symbol: str,
    abi_version: int,
    target_key_hash: int,
    member_key_hash: int,
    entry_count: int,
    entries_symbol: str,
    entry_type: str,
) -> str:
    descriptor_type = "{i64, i64, i64, i64, i8*}"
    return (
        f'@"{symbol}" = internal constant {descriptor_type} '
        f'{{i64 {abi_version}, i64 {target_key_hash}, i64 {member_key_hash}, '
        f'i64 {entry_count}, i8* bitcast ([{entry_count} x {entry_type}]* @"{entries_symbol}" to i8*)}}'
    )


def _global_line_span(ir: str, symbol: str) -> tuple[int, int]:
    match = _global_definition_match(ir, symbol)
    if match is None:
        raise ValueError(f"missing global {symbol}")
    start = ir.rfind("\n", 0, match.start()) + 1
    end = ir.find("\n", match.end())
    if end < 0:
        end = len(ir)
    return start, end


def _function_declaration_from_erased_pointer(symbol: str | None, pointer_ir: str | None) -> str | None:
    if symbol is None or pointer_ir is None or pointer_ir.endswith(" null"):
        return None
    match = re.search(
        rf'bitcast\s*\((?P<fn_type>.*?)\*\s+{_symbol_ref_pattern(symbol)}\s+to\s+i8\*\)',
        pointer_ir,
    )
    if match is None:
        return None
    fn_type = match.group("fn_type").strip()
    signature = re.match(r"(?P<ret>.+?)\s*\((?P<args>.*)\)$", fn_type)
    if signature is None:
        return None
    ret_type = signature.group("ret").strip()
    args = signature.group("args").strip()
    return f'declare {ret_type} @"{symbol}"({args})'


def _has_function_declaration_or_definition(ir: str, symbol: str | None) -> bool:
    if symbol is None:
        return False
    return re.search(rf'\b(?:declare|define)\b[^\n@]*{_symbol_ref_pattern(symbol)}\s*\(', ir) is not None


def _insert_function_declarations(ir: str, declarations) -> str:
    lines = ir.splitlines()
    insert_at = 0
    while insert_at < len(lines):
        stripped = lines[insert_at].strip()
        if (
            not stripped
            or stripped.startswith(";")
            or stripped.startswith("source_filename ")
            or stripped.startswith("target ")
        ):
            insert_at += 1
            continue
        break
    declaration_lines = sorted(set(declarations))
    return "\n".join([
        *lines[:insert_at],
        *declaration_lines,
        *lines[insert_at:],
    ]) + ("\n" if ir.endswith("\n") else "")


def _insert_global_definitions(ir: str, definitions) -> str:
    lines = ir.splitlines()
    insert_at = 0
    while insert_at < len(lines):
        stripped = lines[insert_at].strip()
        if (
            not stripped
            or stripped.startswith(";")
            or stripped.startswith("source_filename ")
            or stripped.startswith("target ")
            or stripped.startswith("declare ")
        ):
            insert_at += 1
            continue
        break
    definition_lines = sorted(set(definitions))
    return "\n".join([
        *lines[:insert_at],
        *definition_lines,
        *lines[insert_at:],
    ]) + ("\n" if ir.endswith("\n") else "")
