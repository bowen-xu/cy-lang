"""物化 type-object result layout 并报告 UR-004 受控跳过项。"""

from __future__ import annotations

from dataclasses import replace

from cyc.interface_abi_contract import (
    InterfaceAbiManifestCollection,
    MergedTypeObjectResultLayout,
    SkippedTypeObjectConstructorEntry,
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
    materialized_result_layout_count_global as _materialized_result_layout_count_global,
)
from cyc.interface_abi_ir_emission import (
    materialized_result_layout_descriptor_global as _materialized_result_layout_descriptor_global,
)
from cyc.interface_abi_ir_emission import (
    materialized_result_layout_index_global as _materialized_result_layout_index_global,
)
from cyc.interface_abi_ir_emission import (
    materialized_result_layout_symbol as _materialized_result_layout_symbol,
)
from cyc.interface_abi_ir_syntax import (
    constructor_result_indices_by_target as _constructor_result_indices_by_target,
)
from cyc.interface_abi_ir_syntax import (
    global_definition_match as _global_definition_match,
)
from cyc.vref_abi import (
    TYPE_OBJECT_RESULT_LAYOUT_COUNT_SYMBOL,
    TYPE_OBJECT_RESULT_LAYOUT_INDEX_SYMBOL,
)

__all__: list[str] = [
    "materialize_linked_type_object_result_layout_index",
    "skipped_linked_type_object_constructor_entries",
]


def materialize_linked_type_object_result_layout_index(
    main_ir: str,
    *,
    main_collection: InterfaceAbiManifestCollection,
    linkable_collection: InterfaceAbiManifestCollection,
    dependency_drop_exports: dict[tuple[int, str], tuple[str, ...]] | None = None,
) -> str:
    """把依赖模块的 result layout 合并到主模块 lookup index。

    owned-erased type-object constructor 通过主程序的 result layout index 查询
    descriptor。依赖模块中的 descriptor 对其原模块是 internal，因此这里用稳定
    符号克隆 ABI metadata，使最终程序只有一个覆盖所有 actual type 的索引。

    Args:
        main_ir: 待改写的主模块 LLVM IR。
        main_collection: 主模块已有的 interface ABI 视图。
        linkable_collection: 将参与最终链接的模块 interface ABI 视图。
        dependency_drop_exports: 按 actual type 和原始符号索引的 provider 符号。

    Returns:
        已扩展 result layout lookup index 的 LLVM IR。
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
            drop = layout.drop_helper_symbol
            aliases = (
                (dependency_drop_exports or {}).get((layout.actual_type_id, drop), ())
                if drop
                else ()
            )
            if len(aliases) > 1:
                raise ValueError(
                    "ambiguous dependency result-drop providers for actual type id "
                    + str(layout.actual_type_id)
                )
            cloned_layouts.append(
                replace(layout, drop_helper_symbol=aliases[0]) if aliases else layout
            )

    if not layout_symbols:
        return main_ir

    rewritten = main_ir
    replacements: list[tuple[int, int, str]] = []
    count_line = _materialized_result_layout_count_global(len(layout_symbols))
    index_line = _materialized_result_layout_index_global(layout_symbols)
    if (
        _global_definition_match(rewritten, TYPE_OBJECT_RESULT_LAYOUT_COUNT_SYMBOL)
        is not None
    ):
        replacements.append(
            (
                *_global_line_span(rewritten, TYPE_OBJECT_RESULT_LAYOUT_COUNT_SYMBOL),
                count_line,
            )
        )
    if (
        _global_definition_match(rewritten, TYPE_OBJECT_RESULT_LAYOUT_INDEX_SYMBOL)
        is not None
    ):
        replacements.append(
            (
                *_global_line_span(rewritten, TYPE_OBJECT_RESULT_LAYOUT_INDEX_SYMBOL),
                index_line,
            )
        )
    for start, end, replacement in sorted(
        replacements, key=lambda item: item[0], reverse=True
    ):
        rewritten = rewritten[:start] + replacement + rewritten[end:]

    new_globals: list[str] = []
    for layout in cloned_layouts:
        new_globals.append(_materialized_result_layout_descriptor_global(layout))
    if (
        _global_definition_match(rewritten, TYPE_OBJECT_RESULT_LAYOUT_COUNT_SYMBOL)
        is None
    ):
        new_globals.append(count_line)
    if (
        _global_definition_match(rewritten, TYPE_OBJECT_RESULT_LAYOUT_INDEX_SYMBOL)
        is None
    ):
        new_globals.append(index_line)
    if new_globals:
        rewritten = _insert_global_definitions(rewritten, new_globals)

    declarations: list[str] = []
    for layout in cloned_layouts:
        drop = layout.drop_helper_symbol
        if drop is not None and not _has_function_declaration_or_definition(
            rewritten, drop
        ):
            declarations.append(f'declare void @"{drop}"(i8*)')
    if declarations:
        rewritten = _insert_function_declarations(rewritten, declarations)
    return rewritten


def skipped_linked_type_object_constructor_entries(
    *,
    main_collection: InterfaceAbiManifestCollection,
    linkable_collection: InterfaceAbiManifestCollection,
) -> tuple[SkippedTypeObjectConstructorEntry, ...]:
    """返回因 UR-004 而不能装入主 result layout 的 constructor entry。

    这些 entry 是有效 ABI 摘要，但当前程序无法物化：`type[Interface]()` 返回
    按值 `variant[...]`，其 storage 在主模块编译时已固定。

    Args:
        main_collection: 主模块已有的 interface ABI 视图。
        linkable_collection: 包含待判断 constructor entry 的链接视图。

    Returns:
        按 target 和 actual type 排序的受控跳过记录。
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
            skipped.append(
                SkippedTypeObjectConstructorEntry(
                    target_key_hash=group.target_key_hash,
                    actual_type_id=entry.actual_type_id,
                    boxed_constructor_helper_symbol=entry.boxed_constructor_helper_symbol,
                    result_indices=entry.result_indices,
                    table_symbols=group.table_symbols,
                    result_layout_size=result_layout.size
                    if result_layout is not None
                    else None,
                    result_layout_align=result_layout.align
                    if result_layout is not None
                    else None,
                    result_layout_drop_helper_symbol=(
                        result_layout.drop_helper_symbol
                        if result_layout is not None
                        else None
                    ),
                    result_layout_symbols=result_layout.symbols
                    if result_layout is not None
                    else (),
                )
            )
    return tuple(
        sorted(
            skipped,
            key=lambda entry: (
                entry.target_key_hash,
                entry.actual_type_id,
                entry.boxed_constructor_helper_symbol or "",
                entry.result_indices,
            ),
        )
    )
