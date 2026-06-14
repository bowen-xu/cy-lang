"""Helpers for collecting generated closed interface ABI manifests."""

from __future__ import annotations

from dataclasses import dataclass
import re

from cyc.vref_abi import (
    INTERFACE_ABI_MODULE_MANIFEST_VERSION,
    TYPE_OBJECT_CONSTRUCTOR_TABLE_ABI_VERSION,
    TYPE_OBJECT_STATIC_WITNESS_TABLE_ABI_VERSION,
    VREF_WITNESS_DESCRIPTOR_ABI_VERSION,
    module_interface_abi_manifest_symbol,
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
    slot_count: int
    actual_type_id: int
    legacy_slots_symbol: str | None
    clean_slots_symbol: str | None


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
            vref_descriptors.extend(manifest_vref_descriptors)
            static_tables.extend(manifest_static_tables)
            constructor_tables.extend(manifest_constructor_tables)
            vref_headers.extend(_parse_vref_witness_descriptor(ir, symbol) for symbol in manifest_vref_descriptors)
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


def _parse_global_pointer_index(ir: str, symbol: str) -> tuple[str, ...]:
    body = _global_array_initializer_body(ir, symbol)
    return tuple(_symbol_refs(body))


def _parse_vref_witness_descriptor(ir: str, symbol: str) -> VrefWitnessDescriptor:
    fields = _global_struct_initializer_fields(ir, symbol)
    if len(fields) != 5:
        raise ValueError(f"malformed vref witness descriptor {symbol}: expected 5 fields")
    descriptor = VrefWitnessDescriptor(
        symbol=symbol,
        abi_version=_parse_i64(fields[0]),
        slot_count=_parse_i64(fields[1]),
        actual_type_id=_parse_i64(fields[2]),
        legacy_slots_symbol=_parse_erased_pointer_symbol(fields[3]),
        clean_slots_symbol=_parse_erased_pointer_symbol(fields[4]),
    )
    if descriptor.abi_version != VREF_WITNESS_DESCRIPTOR_ABI_VERSION:
        raise ValueError(f"unsupported vref witness descriptor version {descriptor.abi_version} in {symbol}")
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
