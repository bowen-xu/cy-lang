"""Materialize linked vref, static, and constructor dispatch ABIs."""

from __future__ import annotations

from cyc.interface_abi_contract import (
    InterfaceAbiManifestCollection,
    MergedVrefWitnessDescriptor,
    TypeObjectConstructorEntry,
)
from cyc.interface_abi_ir_emission import (
    external_vref_witness_vtable_declaration as _external_vref_witness_vtable_declaration,
)
from cyc.interface_abi_ir_emission import (
    function_declaration_from_erased_pointer as _function_declaration_from_erased_pointer,
)
from cyc.interface_abi_ir_emission import (
    global_line_span as _global_line_span,
)
from cyc.interface_abi_ir_emission import (
    has_function_declaration_or_definition as _has_function_declaration_or_definition,
)
from cyc.interface_abi_ir_emission import (
    insert_function_declarations as _insert_function_declarations,
)
from cyc.interface_abi_ir_emission import (
    insert_global_definitions as _insert_global_definitions,
)
from cyc.interface_abi_ir_emission import (
    materialized_constructor_entries_global as _materialized_constructor_entries_global,
)
from cyc.interface_abi_ir_emission import (
    materialized_static_entries_global as _materialized_static_entries_global,
)
from cyc.interface_abi_ir_emission import (
    materialized_type_object_descriptor_global as _materialized_type_object_descriptor_global,
)
from cyc.interface_abi_ir_emission import (
    materialized_vref_witness_lookup_count_global as _materialized_vref_witness_lookup_count_global,
)
from cyc.interface_abi_ir_emission import (
    materialized_vref_witness_lookup_data_global as _materialized_vref_witness_lookup_data_global,
)
from cyc.interface_abi_ir_emission import (
    materialized_vref_witness_lookup_data_symbol as _materialized_vref_witness_lookup_data_symbol,
)
from cyc.interface_abi_ir_emission import (
    materialized_vref_witness_lookup_pointer_global as _lookup_pointer_global,
)
from cyc.interface_abi_ir_emission import (
    materialized_vref_witness_vtable_global as _materialized_vref_witness_vtable_global,
)
from cyc.interface_abi_ir_emission import (
    materialized_vref_witness_vtable_symbol as _materialized_vref_witness_vtable_symbol,
)
from cyc.interface_abi_ir_syntax import (
    constructor_entry_identity as _constructor_entry_identity,
)
from cyc.interface_abi_ir_syntax import (
    constructor_helper_pointer_ir_by_target as _constructor_helper_pointer_ir_by_target,
)
from cyc.interface_abi_ir_syntax import (
    constructor_result_indices_by_target as _constructor_result_indices_by_target,
)
from cyc.interface_abi_ir_syntax import (
    global_definition_match as _global_definition_match,
)
from cyc.interface_abi_ir_syntax import (
    static_entry_identity as _static_entry_identity,
)
from cyc.vref_abi import (
    VREF_WITNESS_LOOKUP_COUNT_SYMBOL,
    VREF_WITNESS_LOOKUP_INDEX_SYMBOL,
)

__all__: list[str] = [
    "materialize_linked_type_object_constructor_tables",
    "materialize_linked_type_object_static_tables",
    "materialize_linked_vref_witness_lookup_index",
]


def materialize_linked_type_object_static_tables(
    main_ir: str,
    *,
    main_collection: InterfaceAbiManifestCollection,
    linkable_collection: InterfaceAbiManifestCollection,
) -> str:
    """Merge dependency module entries into the main module static witness table.

    Because codegen call sites read descriptor entry counts at runtime, the main
    descriptor can be rewritten to a larger entry array before LLVM parsing.
    Only linkable IR is consumed here; function references in executable tables
    must be linked with their modules rather than coming solely from ABI summaries.

    Args:
        main_ir: Main module LLVM IR to rewrite.
        main_collection: Existing interface ABI view of the main module.
        linkable_collection: Interface ABI view of modules participating in final linking.

    Returns:
        LLVM IR with extended static witness tables.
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
        if _static_entry_identity(existing_entries) == _static_entry_identity(
            merged_entries
        ):
            continue
        entries_line = _materialized_static_entries_global(
            header.entries_symbol, merged_entries
        )
        descriptor_line = _materialized_type_object_descriptor_global(
            symbol=header.symbol,
            abi_version=header.abi_version,
            target_key_hash=header.target_key_hash,
            member_key_hash=header.member_key_hash,
            entry_count=len(merged_entries),
            entries_symbol=header.entries_symbol,
            entry_type="{i64, i8*}",
        )
        replacements.append(
            (*_global_line_span(rewritten, header.entries_symbol), entries_line)
        )
        replacements.append(
            (*_global_line_span(rewritten, header.symbol), descriptor_line)
        )
        for entry in merged_entries:
            symbol = entry.function_symbol
            if symbol is None:
                continue
            declaration = _function_declaration_from_erased_pointer(
                symbol,
                entry.function_pointer_ir,
            )
            if declaration is not None and not _has_function_declaration_or_definition(
                rewritten, symbol
            ):
                declarations[symbol] = declaration
    for start, end, replacement in sorted(
        replacements, key=lambda item: item[0], reverse=True
    ):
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
    """Merge dependency module witnesses into the main module vref lookup index.

    Args:
        main_ir: Main module LLVM IR to rewrite.
        main_collection: Existing interface ABI view of the main module.
        linkable_collection: Interface ABI view of modules participating in final linking.

    Returns:
        LLVM IR with an extended vref witness lookup index.
    """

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
            or (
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
        symbol = (
            descriptor.vtable_handle_symbol
            or _materialized_vref_witness_vtable_symbol(
                descriptor.target_key_hash,
                descriptor.actual_type_id,
            )
        )
        lookup_symbols.append((descriptor, symbol))
        if descriptor.vtable_handle_external_pointer_ir is not None:
            if _global_definition_match(rewritten, symbol) is None:
                declarations[symbol] = _external_vref_witness_vtable_declaration(symbol)
            continue
        if _global_definition_match(rewritten, symbol) is None:
            use_raw_pointer = (
                descriptor.target_key_hash,
                descriptor.actual_type_id,
            ) in main_keys
            vtable_lines.append(
                _materialized_vref_witness_vtable_global(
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
                )
            )

    data_line = _materialized_vref_witness_lookup_data_global(lookup_symbols)
    pointer_line = _lookup_pointer_global(len(lookup_symbols))
    count_line = _materialized_vref_witness_lookup_count_global(len(lookup_symbols))
    data_symbol = _materialized_vref_witness_lookup_data_symbol()
    if _global_definition_match(rewritten, data_symbol) is not None:
        replacements.append((*_global_line_span(rewritten, data_symbol), data_line))
    if (
        _global_definition_match(rewritten, VREF_WITNESS_LOOKUP_INDEX_SYMBOL)
        is not None
    ):
        replacements.append(
            (
                *_global_line_span(rewritten, VREF_WITNESS_LOOKUP_INDEX_SYMBOL),
                pointer_line,
            )
        )
    if (
        _global_definition_match(rewritten, VREF_WITNESS_LOOKUP_COUNT_SYMBOL)
        is not None
    ):
        replacements.append(
            (
                *_global_line_span(rewritten, VREF_WITNESS_LOOKUP_COUNT_SYMBOL),
                count_line,
            )
        )

    for start, end, replacement in sorted(
        replacements, key=lambda item: item[0], reverse=True
    ):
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
    """Extend constructor witness tables for result layouts known to the main module.

    Constructor dispatch returns a by-value variant owned by the main module.
    Linking can materialize an entry only when its actual type already has a
    result index and storage layout in the main table. Unknown layouts remain
    in the ABI summary and are not callable until accepted by the main module
    result variant.

    Args:
        main_ir: Main module LLVM IR to rewrite.
        main_collection: Existing interface ABI view of the main module.
        linkable_collection: Interface ABI view of modules participating in final linking.

    Returns:
        LLVM IR with extended constructor witness tables.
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
            pointer_ir = helper_pointer_ir.get(
                (
                    header.target_key_hash,
                    entry.actual_type_id,
                    entry.boxed_constructor_helper_symbol,
                )
            )
            merged_entries.append(
                TypeObjectConstructorEntry(
                    table_symbol=header.symbol,
                    actual_type_id=entry.actual_type_id,
                    result_index=result_index,
                    boxed_constructor_helper_symbol=entry.boxed_constructor_helper_symbol,
                    boxed_constructor_helper_pointer_ir=pointer_ir,
                )
            )
        if not merged_entries:
            continue
        merged_entries_tuple = tuple(
            sorted(merged_entries, key=lambda entry: entry.actual_type_id)
        )
        existing_entries = current_entries.get(header.symbol, ())
        if _constructor_entry_identity(existing_entries) == _constructor_entry_identity(
            merged_entries_tuple
        ):
            continue
        entries_line = _materialized_constructor_entries_global(
            header.entries_symbol, merged_entries_tuple
        )
        descriptor_line = _materialized_type_object_descriptor_global(
            symbol=header.symbol,
            abi_version=header.abi_version,
            target_key_hash=header.target_key_hash,
            member_key_hash=header.member_key_hash,
            entry_count=len(merged_entries_tuple),
            entries_symbol=header.entries_symbol,
            entry_type="{i64, i64, i8*}",
        )
        replacements.append(
            (*_global_line_span(rewritten, header.entries_symbol), entries_line)
        )
        replacements.append(
            (*_global_line_span(rewritten, header.symbol), descriptor_line)
        )
        for entry in merged_entries_tuple:
            symbol = entry.boxed_constructor_helper_symbol
            if symbol is None:
                continue
            declaration = _function_declaration_from_erased_pointer(
                symbol,
                entry.boxed_constructor_helper_pointer_ir,
            )
            if declaration is not None and not _has_function_declaration_or_definition(
                rewritten,
                symbol,
            ):
                declarations[symbol] = declaration
    for start, end, replacement in sorted(
        replacements, key=lambda item: item[0], reverse=True
    ):
        rewritten = rewritten[:start] + replacement + rewritten[end:]
    if declarations:
        rewritten = _insert_function_declarations(rewritten, declarations.values())
    return rewritten
