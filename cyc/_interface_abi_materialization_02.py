"""Interface ABI 的 materialization_02 阶段。"""

from __future__ import annotations

__all__: list[str] = []

from cyc.interface_abi import (
    InterfaceAbiManifestCollection,
    MergedTypeObjectResultLayout,
    SkippedTypeObjectConstructorEntry,
    TYPE_OBJECT_RESULT_LAYOUT_COUNT_SYMBOL,
    TYPE_OBJECT_RESULT_LAYOUT_INDEX_SYMBOL,
)
from ._interface_abi_ir_emission_01 import (
    _global_line_span,
    _has_function_declaration_or_definition,
    _insert_function_declarations,
    _insert_global_definitions,
    _materialized_result_layout_count_global,
    _materialized_result_layout_descriptor_global,
    _materialized_result_layout_index_global,
    _materialized_result_layout_symbol,
)
from ._interface_abi_ir_syntax_01 import (
    _constructor_result_indices_by_target,
    _global_definition_match,
)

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
