"""Parse the constrained LLVM IR text syntax used by the interface ABI."""

from __future__ import annotations

import re
from collections.abc import Sequence

from cyc.interface_abi_contract import (
    InterfaceAbiManifestCollection,
    TypeObjectConstructorEntry,
    TypeObjectStaticWitnessEntry,
)

__all__: list[str] = [
    "constructor_entry_identity",
    "constructor_helper_pointer_ir_by_target",
    "constructor_result_indices_by_target",
    "entry_initializer_fields",
    "find_matching_brace",
    "find_matching_delimiter",
    "first_symbol_ref",
    "function_argument_type",
    "function_signature_from_ir",
    "global_array_initializer_body",
    "global_definition_match",
    "global_struct_initializer_fields",
    "normalize_erased_function_pointer_ir",
    "parse_erased_pointer_symbol",
    "parse_global_i64_constant",
    "parse_i8_ptr_symbol",
    "parse_i64",
    "pointer_ir_is_externally_resolvable",
    "split_initializer_fields",
    "static_entry_identity",
    "symbol_ref_pattern",
    "symbol_refs",
]

_SYMBOL_REF_RE = re.compile(
    r'@(?:"(?P<quoted>(?:\\.|[^"\\])*)"|(?P<bare>[-A-Za-z_$\.][-A-Za-z0-9_$\.]*))'
)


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


def _global_struct_initializer_fields(ir: str, symbol: str) -> list[str]:
    match = _global_definition_match(ir, symbol)
    if match is None:
        raise ValueError(f"missing interface ABI descriptor global {symbol}")
    constant_pos = ir.find("constant", match.end())
    if constant_pos < 0:
        raise ValueError(
            f"malformed interface ABI descriptor global {symbol}: missing constant initializer"
        )
    initializer_start = ir.find("{", constant_pos + len("constant"))
    if initializer_start < 0:
        raise ValueError(
            f"malformed interface ABI descriptor global {symbol}: missing struct initializer"
        )
    initializer_start = ir.find("{", _find_matching_brace(ir, initializer_start) + 1)
    if initializer_start < 0:
        raise ValueError(
            f"malformed interface ABI descriptor global {symbol}: missing struct initializer"
        )
    initializer_end = _find_matching_brace(ir, initializer_start)
    return _split_initializer_fields(ir[initializer_start + 1 : initializer_end])


def _entry_initializer_fields(entry_text: str) -> list[str]:
    type_start = entry_text.find("{")
    if type_start < 0:
        raise ValueError(
            f"malformed entry initializer {entry_text!r}: missing entry type"
        )
    type_end = _find_matching_brace(entry_text, type_start)
    initializer_start = entry_text.find("{", type_end + 1)
    if initializer_start < 0:
        raise ValueError(
            f"malformed entry initializer {entry_text!r}: missing entry value"
        )
    initializer_end = _find_matching_brace(entry_text, initializer_start)
    return _split_initializer_fields(
        entry_text[initializer_start + 1 : initializer_end]
    )


def _global_array_initializer_body(ir: str, symbol: str) -> str:
    match = _global_definition_match(ir, symbol)
    if match is None:
        raise ValueError(f"missing interface ABI index global {symbol}")
    constant_pos = ir.find("constant", match.end())
    if constant_pos < 0:
        raise ValueError(
            f"malformed interface ABI index global {symbol}: missing constant initializer"
        )
    array_type_start = ir.find("[", constant_pos)
    if array_type_start < 0:
        raise ValueError(
            f"malformed interface ABI index global {symbol}: missing array type"
        )
    array_type_end = _find_matching_delimiter(ir, array_type_start, "[", "]")
    initializer_start = ir.find("[", array_type_end + 1)
    if initializer_start < 0:
        raise ValueError(
            f"malformed interface ABI index global {symbol}: missing array initializer"
        )
    initializer_end = _find_matching_delimiter(ir, initializer_start, "[", "]")
    return ir[initializer_start + 1 : initializer_end]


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


def _find_matching_delimiter(
    text: str, start: int, open_char: str, close_char: str
) -> int:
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
    return int(field[len(prefix) :].strip())


def _parse_global_i64_constant(ir: str, symbol: str) -> int:
    match = re.search(
        rf"{_symbol_ref_pattern(symbol)}\s*=\s*(?:[^=]*?\s)?constant\s+i64\s+(?P<value>-?\d+)",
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
    result: list[str] = []
    for match in _SYMBOL_REF_RE.finditer(text):
        quoted = match.group("quoted")
        result.append(quoted if quoted is not None else match.group("bare"))
    return result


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


def _global_definition_match(ir: str, symbol: str) -> re.Match[str] | None:
    return re.search(rf"{_symbol_ref_pattern(symbol)}\s*=", ir)


def _symbol_ref_pattern(symbol: str) -> str:
    escaped = re.escape(symbol)
    return rf'@(?:"{escaped}"|{escaped})'


def _normalize_erased_function_pointer_ir(
    ir: str, field: str, symbol: str | None
) -> str:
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
    symbol_pattern = _symbol_ref_pattern(symbol)
    match = re.search(
        rf"\b(?:declare|define)\s+(?P<ret>.+?)\s+{symbol_pattern}"
        + r"\s*\((?P<args>[^)]*)\)",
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
        _ = tokens.pop()
    return " ".join(tokens)


def _static_entry_identity(
    entries: Sequence[TypeObjectStaticWitnessEntry],
) -> tuple[tuple[int, str | None], ...]:
    return tuple((entry.actual_type_id, entry.function_symbol) for entry in entries)


def _constructor_entry_identity(
    entries: Sequence[TypeObjectConstructorEntry],
) -> tuple[tuple[int, int, str | None], ...]:
    return tuple(
        (
            entry.actual_type_id,
            entry.result_index,
            entry.boxed_constructor_helper_symbol,
        )
        for entry in entries
    )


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
        _ = by_actual.setdefault(entry.actual_type_id, entry.result_index)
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
        _ = result.setdefault(
            (
                header.target_key_hash,
                entry.actual_type_id,
                entry.boxed_constructor_helper_symbol,
            ),
            entry.boxed_constructor_helper_pointer_ir,
        )
    return result


constructor_entry_identity = _constructor_entry_identity
constructor_helper_pointer_ir_by_target = _constructor_helper_pointer_ir_by_target
constructor_result_indices_by_target = _constructor_result_indices_by_target
entry_initializer_fields = _entry_initializer_fields
find_matching_brace = _find_matching_brace
find_matching_delimiter = _find_matching_delimiter
first_symbol_ref = _first_symbol_ref
function_argument_type = _function_argument_type
function_signature_from_ir = _function_signature_from_ir
global_array_initializer_body = _global_array_initializer_body
global_definition_match = _global_definition_match
global_struct_initializer_fields = _global_struct_initializer_fields
normalize_erased_function_pointer_ir = _normalize_erased_function_pointer_ir
parse_erased_pointer_symbol = _parse_erased_pointer_symbol
parse_global_i64_constant = _parse_global_i64_constant
parse_i64 = _parse_i64
parse_i8_ptr_symbol = _parse_i8_ptr_symbol
pointer_ir_is_externally_resolvable = _pointer_ir_is_externally_resolvable
split_initializer_fields = _split_initializer_fields
static_entry_identity = _static_entry_identity
symbol_ref_pattern = _symbol_ref_pattern
symbol_refs = _symbol_refs
