"""Generate and edit materialized interface ABI LLVM IR."""

from __future__ import annotations

import re
from collections.abc import Iterable, Sequence

from cyc.interface_abi_contract import (
    MergedTypeObjectResultLayout,
    MergedVrefWitnessDescriptor,
    TypeObjectConstructorEntry,
    TypeObjectStaticWitnessEntry,
)
from cyc.interface_abi_ir_syntax import (
    global_definition_match as _global_definition_match,
)
from cyc.interface_abi_ir_syntax import (
    symbol_ref_pattern as _symbol_pattern,
)
from cyc.vref_abi import (
    TYPE_OBJECT_RESULT_LAYOUT_ABI_VERSION,
    TYPE_OBJECT_RESULT_LAYOUT_COUNT_SYMBOL,
    TYPE_OBJECT_RESULT_LAYOUT_INDEX_SYMBOL,
    VREF_WITNESS_LOOKUP_COUNT_SYMBOL,
    VREF_WITNESS_LOOKUP_INDEX_SYMBOL,
)

__all__: list[str] = [
    "external_vref_witness_vtable_declaration",
    "function_declaration_from_erased_pointer",
    "global_line_span",
    "has_function_declaration_or_definition",
    "insert_function_declarations",
    "insert_global_definitions",
    "materialized_constructor_entries_global",
    "materialized_result_layout_count_global",
    "materialized_result_layout_descriptor_global",
    "materialized_result_layout_index_global",
    "materialized_result_layout_symbol",
    "materialized_static_entries_global",
    "materialized_type_object_descriptor_global",
    "materialized_vref_witness_lookup_count_global",
    "materialized_vref_witness_lookup_data_global",
    "materialized_vref_witness_lookup_data_symbol",
    "materialized_vref_witness_lookup_pointer_global",
    "materialized_vref_witness_vtable_global",
    "materialized_vref_witness_vtable_symbol",
]


def _materialized_static_entries_global(
    symbol: str,
    entries: Sequence[TypeObjectStaticWitnessEntry],
) -> str:
    entry_type = "{i64, i8*}"
    values: list[str] = []
    for entry in entries:
        function_pointer = entry.function_pointer_ir or "i8* null"
        values.append(
            f"{entry_type} {{i64 {entry.actual_type_id}, {function_pointer}}}"
        )
    return (
        f'@"{symbol}" = internal constant '
        f"[{len(values)} x {entry_type}] [{', '.join(values)}]"
    )


def _materialized_constructor_entries_global(
    symbol: str,
    entries: Sequence[TypeObjectConstructorEntry],
) -> str:
    entry_type = "{i64, i64, i8*}"
    values: list[str] = []
    for entry in entries:
        helper_pointer = entry.boxed_constructor_helper_pointer_ir or "i8* null"
        values.append(
            f"{entry_type} {{i64 {entry.actual_type_id}, "
            + f"i64 {entry.result_index}, {helper_pointer}}}"
        )
    return (
        f'@"{symbol}" = internal constant '
        f"[{len(values)} x {entry_type}] [{', '.join(values)}]"
    )


def _materialized_result_layout_symbol(actual_type_id: int) -> str:
    return f"__cy_linked_type_object_result_layout_{actual_type_id}"


def _materialized_vref_witness_lookup_data_symbol() -> str:
    return f"{VREF_WITNESS_LOOKUP_INDEX_SYMBOL}_data"


def _materialized_vref_witness_vtable_symbol(
    target_key_hash: int, actual_type_id: int
) -> str:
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
        raise ValueError(
            "vref witness descriptor requires slot pointer IR for materialization"
        )
    symbol = _materialized_vref_witness_vtable_symbol(
        descriptor.target_key_hash,
        descriptor.actual_type_id,
    )
    return (
        f'@"{symbol}" = internal constant {_vref_witness_vtable_type()} '
        f"{{{legacy_slots_pointer_ir}, {clean_slots_pointer_ir}, "
        f"i64 {descriptor.slot_count}, i64 {descriptor.actual_type_id}}}"
    )


def _external_vref_witness_vtable_declaration(symbol: str) -> str:
    return f'@"{symbol}" = external constant {_vref_witness_vtable_type()}'


def _materialized_vref_witness_lookup_data_global(
    entries: list[tuple[MergedVrefWitnessDescriptor, str]],
) -> str:
    entry_type = _vref_witness_lookup_entry_type()
    values = ", ".join(
        f"{entry_type} {{i64 {descriptor.target_key_hash}, "
        + f"i64 {descriptor.actual_type_id}, "
        + f'{_vref_witness_vtable_type()}* @"{symbol}"}}'
        for descriptor, symbol in entries
    )
    return (
        f'@"{_materialized_vref_witness_lookup_data_symbol()}" = internal constant '
        f"[{len(entries)} x {entry_type}] [{values}]"
    )


def _materialized_vref_witness_lookup_pointer_global(count: int) -> str:
    entry_type = _vref_witness_lookup_entry_type()
    data_symbol = _materialized_vref_witness_lookup_data_symbol()
    return (
        f'@"{VREF_WITNESS_LOOKUP_INDEX_SYMBOL}" = internal constant {entry_type}* '
        + f"getelementptr ([{count} x {entry_type}], "
        + f'[{count} x {entry_type}]* @"{data_symbol}", i32 0, i32 0)'
    )


def _materialized_vref_witness_lookup_count_global(count: int) -> str:
    return f'@"{VREF_WITNESS_LOOKUP_COUNT_SYMBOL}" = internal constant i64 {count}'


def _materialized_result_layout_descriptor_global(
    layout: MergedTypeObjectResultLayout,
) -> str:
    descriptor_type = "{i64, i64, i64, i64, i8*}"
    if layout.drop_helper_symbol is None:
        drop_pointer = "i8* null"
    else:
        drop_pointer = (
            f'i8* bitcast (void (i8*)* @"{layout.drop_helper_symbol}" to i8*)'
        )
    return (
        f'@"{_materialized_result_layout_symbol(layout.actual_type_id)}" '
        + f"= internal constant {descriptor_type} "
        + f"{{i64 {TYPE_OBJECT_RESULT_LAYOUT_ABI_VERSION}, "
        + f"i64 {layout.actual_type_id}, i64 {layout.size}, "
        + f"i64 {layout.align}, {drop_pointer}}}"
    )


def _materialized_result_layout_index_global(symbols: list[str]) -> str:
    descriptor_type = "{i64, i64, i64, i64, i8*}"
    values = [f'{descriptor_type}* @"{symbol}"' for symbol in symbols]
    return (
        f'@"{TYPE_OBJECT_RESULT_LAYOUT_INDEX_SYMBOL}" = internal constant '
        f"[{len(values)} x {descriptor_type}*] [{', '.join(values)}]"
    )


def _materialized_result_layout_count_global(count: int) -> str:
    return (
        f'@"{TYPE_OBJECT_RESULT_LAYOUT_COUNT_SYMBOL}" = internal constant i64 {count}'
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
        + f"{{i64 {abi_version}, i64 {target_key_hash}, i64 {member_key_hash}, "
        + f"i64 {entry_count}, i8* bitcast "
        + f'([{entry_count} x {entry_type}]* @"{entries_symbol}" to i8*)}}'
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


def _function_declaration_from_erased_pointer(
    symbol: str | None, pointer_ir: str | None
) -> str | None:
    if symbol is None or pointer_ir is None or pointer_ir.endswith(" null"):
        return None
    match = re.search(
        rf"bitcast\s*\((?P<fn_type>.*?)\*\s+{_symbol_pattern(symbol)}\s+to\s+i8\*\)",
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
    return (
        re.search(rf"\b(?:declare|define)\b[^\n@]*{_symbol_pattern(symbol)}\s*\(", ir)
        is not None
    )


def _insert_function_declarations(ir: str, declarations: Iterable[str]) -> str:
    lines = ir.splitlines()
    insert_at = 0
    while insert_at < len(lines):
        stripped = lines[insert_at].strip()
        if not stripped or stripped.startswith((";", "source_filename ", "target ")):
            insert_at += 1
            continue
        break
    declaration_lines = sorted(set(declarations))
    return "\n".join(
        [
            *lines[:insert_at],
            *declaration_lines,
            *lines[insert_at:],
        ]
    ) + ("\n" if ir.endswith("\n") else "")


def _insert_global_definitions(ir: str, definitions: Iterable[str]) -> str:
    lines = ir.splitlines()
    insert_at = 0
    while insert_at < len(lines):
        stripped = lines[insert_at].strip()
        if not stripped or stripped.startswith(
            (";", "source_filename ", "target ", "declare ")
        ):
            insert_at += 1
            continue
        break
    definition_lines = sorted(set(definitions))
    return "\n".join(
        [
            *lines[:insert_at],
            *definition_lines,
            *lines[insert_at:],
        ]
    ) + ("\n" if ir.endswith("\n") else "")


external_vref_witness_vtable_declaration = _external_vref_witness_vtable_declaration
function_declaration_from_erased_pointer = _function_declaration_from_erased_pointer
global_line_span = _global_line_span
has_function_declaration_or_definition = _has_function_declaration_or_definition
insert_function_declarations = _insert_function_declarations
insert_global_definitions = _insert_global_definitions
materialized_constructor_entries_global = _materialized_constructor_entries_global
materialized_result_layout_count_global = _materialized_result_layout_count_global
materialized_result_layout_descriptor_global = (
    _materialized_result_layout_descriptor_global
)
materialized_result_layout_index_global = _materialized_result_layout_index_global
materialized_result_layout_symbol = _materialized_result_layout_symbol
materialized_static_entries_global = _materialized_static_entries_global
materialized_type_object_descriptor_global = _materialized_type_object_descriptor_global
materialized_vref_witness_lookup_count_global = (
    _materialized_vref_witness_lookup_count_global
)
materialized_vref_witness_lookup_data_global = (
    _materialized_vref_witness_lookup_data_global
)
materialized_vref_witness_lookup_data_symbol = (
    _materialized_vref_witness_lookup_data_symbol
)
materialized_vref_witness_lookup_pointer_global = (
    _materialized_vref_witness_lookup_pointer_global
)
materialized_vref_witness_vtable_global = _materialized_vref_witness_vtable_global
materialized_vref_witness_vtable_symbol = _materialized_vref_witness_vtable_symbol
