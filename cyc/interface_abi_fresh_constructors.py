"""Materialize optional fresh-storage constructor capabilities while keeping the legacy boxed ABI unchanged."""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass

from cyc.interface_abi_ir_emission import (
    global_line_span,
    has_function_declaration_or_definition,
    insert_global_definitions,
)
from cyc.interface_abi_ir_syntax import (
    entry_initializer_fields,
    find_matching_delimiter,
    global_array_initializer_body,
    global_definition_match,
    global_struct_initializer_fields,
    parse_erased_pointer_symbol,
    parse_global_i64_constant,
    parse_i64,
    split_initializer_fields,
)
from cyc.interface_abi_manifest_parsing import (
    parse_interface_abi_manifests,
)
from cyc.vref_abi import TYPE_OBJECT_RESULT_LAYOUT_ABI_VERSION

__all__: list[str] = [
    "bind_fresh_constructor_aliases",
    "materialize_fresh_constructor_index",
]


@dataclass(frozen=True, slots=True)
class _Pair:
    old: str
    table: str
    index: int
    count: int


def _constructor_signature(ir: str, symbol: str) -> tuple[str, ...]:
    escaped = re.escape(symbol)
    match = re.search(
        rf'(?m)^(?:declare|define)\s+(?P<prefix>[^@\n]*?)void\s+@(?:"{escaped}"|{escaped})\s*\(',
        ir,
    )
    if match is None:
        raise ValueError(f"missing fresh constructor signature {symbol}")
    if re.search(r"\b(?:fastcc|coldcc|tailcc|swiftcc|cc)\b", match.group("prefix")):
        raise ValueError(f"unsupported fresh constructor calling convention {symbol}")
    start = match.end() - 1
    end = find_matching_delimiter(ir, start, "(", ")")
    raw = ir[start + 1 : end].strip()
    if not raw:
        return ()
    types: list[str] = []
    for arg in split_initializer_fields(raw):
        atom = arg.strip()
        if atom.startswith("{"):
            finish = find_matching_delimiter(atom, 0, "{", "}")
            typ = atom[: finish + 1]
            suffix = re.match(r"\s*(?:addrspace\([0-9]+\)\s*)?\*+", atom[finish + 1 :])
            if suffix is not None:
                typ += suffix.group(0)
        elif atom.startswith("["):
            finish = find_matching_delimiter(atom, 0, "[", "]")
            typ = atom[: finish + 1]
            suffix = re.match(r"\s*(?:addrspace\([0-9]+\)\s*)?\*+", atom[finish + 1 :])
            if suffix is not None:
                typ += suffix.group(0)
        else:
            found = re.match(
                r"^(?:ptr(?:\s+addrspace\([0-9]+\))?|i[0-9]+|half|float|double|"
                + r"fp128|%[-A-Za-z0-9_.$]+)(?:\s+addrspace\([0-9]+\))?\s*\**",
                atom,
            )
            if found is None:
                raise ValueError(f"unsupported fresh constructor parameter {atom!r}")
            typ = found.group(0).rstrip()
        if re.search(
            r"\b(?:sret|byval|inalloca|inreg|signext|zeroext|preallocated|nest)\b", atom
        ):
            raise ValueError(
                f"unsupported ABI-affecting fresh constructor parameter {atom!r}"
            )
        types.append(typ)
    return tuple(types)


def _pairs_in_module(ir: str, component: str) -> tuple[_Pair, ...]:
    name = f"__cy_module_{component}_owned_fresh_ctor_v1"
    count_name = f"{name}_count"
    has_data = global_definition_match(ir, name) is not None
    has_count = global_definition_match(ir, count_name) is not None
    if not has_data and not has_count:
        return ()
    if not has_data or not has_count:
        raise ValueError(f"incomplete fresh constructor index {name}")
    start, end = global_line_span(ir, name)
    if not re.search(r"=\s*[^=\n]*\bconstant\s+\[", ir[start:end]):
        raise ValueError(f"fresh constructor index must be constant {name}")
    count = parse_global_i64_constant(ir, count_name)
    if count < 0:
        raise ValueError(f"negative fresh constructor count {name}")
    if count == 0:
        return ()
    body = global_array_initializer_body(ir, name)
    from cyc.interface_abi import collect_interface_abi_manifests

    collection = collect_interface_abi_manifests([ir])
    constructors = collection.constructor_entries
    layouts = {item.actual_type_id: item for item in collection.merged_result_layouts}
    pairs: list[_Pair] = []
    for index, item in enumerate(split_initializer_fields(body)):
        fields = entry_initializer_fields(item)
        if len(fields) != 4:
            raise ValueError(f"malformed fresh constructor entry {name}")
        old = parse_erased_pointer_symbol(fields[0])
        local_old = parse_erased_pointer_symbol(fields[1])
        fresh = parse_erased_pointer_symbol(fields[2])
        layout = parse_erased_pointer_symbol(fields[3])
        if old is None or local_old is None or fresh is None or layout is None:
            raise ValueError(f"null fresh constructor entry {name}")
        alias_pattern = (
            rf'(?m)^@(?:"{re.escape(local_old)}"|{re.escape(local_old)})\s*=\s*internal\s+alias\b'
            + rf'[^\n]*@(?:"{re.escape(old)}"|{re.escape(old)})\s*$'
        )
        if re.search(alias_pattern, ir) is None:
            raise ValueError(f"fresh constructor local identity missing {old}")
        fresh_definition = re.search(
            rf'(?m)^define\s+(?P<attrs>[^@\n]*)@(?:"{re.escape(fresh)}"|{re.escape(fresh)})\s*\(',
            ir,
        )
        layout_definition = re.search(
            rf'(?m)^@(?:"{re.escape(layout)}"|{re.escape(layout)})\s*=\s*(?P<attrs>[^\n]*)',
            ir,
        )
        if any(
            match is None
            or not re.search(r"\b(?:internal|private)\b", match.group("attrs"))
            for match in (fresh_definition, layout_definition)
        ):
            raise ValueError(
                f"fresh constructor and layout must be provider-local {old}"
            )
        if layout_definition is None or not re.search(
            r"\bconstant\b", layout_definition.group("attrs")
        ):
            raise ValueError(f"fresh constructor layout must be constant {old}")
        descriptor = global_struct_initializer_fields(ir, layout)
        if (
            len(descriptor) != 5
            or parse_i64(descriptor[0]) != TYPE_OBJECT_RESULT_LAYOUT_ABI_VERSION
        ):
            raise ValueError(f"invalid fresh constructor/layout descriptor {layout}")
        actual_id = parse_i64(descriptor[1])
        expected_ids = {
            entry.actual_type_id
            for entry in constructors
            if entry.boxed_constructor_helper_symbol == old
        }
        canonical = layouts.get(actual_id)
        if expected_ids != {actual_id} or canonical is None:
            raise ValueError(f"fresh constructor/layout identity mismatch {old}")
        size = descriptor[2]
        if not re.fullmatch(r"i64 [0-9]+", size) and not re.fullmatch(
            r"i64 ptrtoint \(.+ getelementptr \(.+, .+ null, i64 1\) to i64\)", size
        ):
            raise ValueError(f"invalid fresh constructor/layout size {old}")
        align = descriptor[3]
        if not re.fullmatch(r"i64 [1-9][0-9]*", align) and not re.fullmatch(
            r"i64 ptrtoint \(.+ getelementptr \(.+, .+ null, i32 0, i32 1\) to i64\)",
            align,
        ):
            raise ValueError(f"invalid fresh constructor/layout alignment {old}")
        if re.fullmatch(r"i64 [0-9]+", align):
            alignment = parse_i64(align)
            if alignment == 0 or alignment & (alignment - 1):
                raise ValueError(f"invalid fresh constructor/layout alignment {old}")
        if parse_erased_pointer_symbol(descriptor[4]) is None:
            raise ValueError(f"fresh constructor has no drop {old}")
        old_signature = _constructor_signature(ir, old)
        fresh_signature = _constructor_signature(ir, fresh)
        if (
            len(old_signature) < 3
            or old_signature[0] not in ("ptr", "i64*")
            or old_signature[1] not in ("ptr", "i8*")
            or old_signature[2] != "i64"
        ):
            raise ValueError(f"invalid fresh constructor signature {old}")
        if old_signature != fresh_signature:
            raise ValueError(
                f"fresh constructor signature mismatch {old}: "
                + f"{old_signature!r} != {fresh_signature!r}"
            )
        pairs.append(_Pair(old=old, table=name, index=index, count=count))
    if len(pairs) != count:
        raise ValueError(f"fresh constructor count mismatch {name}")
    return tuple(pairs)


def bind_fresh_constructor_aliases(ir: str) -> str:
    """Bind legacy helper addresses in capability entries to non-preemptible provider-local aliases.

    Args:
        ir: Optimized LLVM IR of the current module.

    Returns:
        LLVM IR bound to provider-local aliases.
    """
    aliases: dict[str, str] = {}
    replacements: list[tuple[int, int, str]] = []
    for manifest in parse_interface_abi_manifests(ir):
        name = f"__cy_module_{manifest.module_component}_owned_fresh_ctor_v1"
        count_name = f"{name}_count"
        if global_definition_match(ir, name) is None:
            continue
        count = parse_global_i64_constant(ir, count_name)
        if count == 0:
            continue
        body = global_array_initializer_body(ir, name)
        items = split_initializer_fields(body)
        if len(items) != count:
            raise ValueError(f"fresh constructor count mismatch {name}")
        rewritten_items: list[str] = []
        for item in items:
            fields = entry_initializer_fields(item)
            if len(fields) != 4:
                raise ValueError(f"malformed fresh constructor entry {name}")
            old = parse_erased_pointer_symbol(fields[0])
            local = parse_erased_pointer_symbol(fields[1])
            if old is None or local is None:
                raise ValueError(f"null fresh constructor identity {name}")
            if local != old:
                rewritten_items.append(item)
                continue
            if not _foreign_symbol_is_public(
                ir, old, function=True, require_definition=True
            ):
                raise ValueError(
                    f"fresh constructor identity requires own strong definition {old}"
                )
            args = ", ".join(_constructor_signature(ir, old))
            digest = hashlib.sha256(
                (manifest.module_component + "\0" + old).encode()
            ).hexdigest()
            alias = f"__cy_fresh_local_ctor_{digest}"
            if global_definition_match(ir, alias) is not None:
                raise ValueError(f"fresh constructor alias already defined {alias}")
            aliases[alias] = f'@"{alias}" = internal alias void ({args}), ptr @"{old}"'
            first = item.find(fields[0])
            second = item.find(fields[1], first + len(fields[0]))
            if second < 0:
                raise ValueError(f"malformed fresh constructor identity {name}")
            local_field = re.sub(
                rf'@(?:"{re.escape(old)}"|{re.escape(old)})', f'@"{alias}"', fields[1]
            )
            rewritten_items.append(
                item[:second] + local_field + item[second + len(fields[1]) :]
            )
        start, end = global_line_span(ir, name)
        line = ir[start:end]
        if body not in line:
            raise ValueError(f"multiline fresh constructor index {name}")
        replacements.append(
            (start, end, line.replace(body, ", ".join(rewritten_items), 1))
        )
    out = ir
    for start, end, line in sorted(replacements, reverse=True):
        out = out[:start] + line + out[end:]
    if aliases:
        out = insert_global_definitions(out, aliases.values())
    return out


def _foreign_symbol_is_public(
    ir: str, symbol: str, *, function: bool, require_definition: bool = False
) -> bool:
    escaped = re.escape(symbol)
    if function:
        kind = "define" if require_definition else "(?:declare|define)"
        pattern = rf'(?m)^{kind}\s+(?P<attrs>[^@\n]*)@(?:"{escaped}"|{escaped})\s*\('
    else:
        pattern = rf'(?m)^@(?:"{escaped}"|{escaped})\s*=\s*(?P<attrs>[^\n]*)'
    match = re.search(pattern, ir)
    if match is None:
        return False
    forbidden = r"\b(?:internal|private|available_externally|weak|weak_odr|linkonce|linkonce_odr)\b"
    if re.search(forbidden, match.group("attrs")):
        return False
    return not (
        not function
        and require_definition
        and re.search(r"\bexternal\b", match.group("attrs")) is not None
    )


def _conflicts_with_local_symbol(ir: str, pair: _Pair) -> bool:
    return has_function_declaration_or_definition(
        ir, pair.old
    ) and not _foreign_symbol_is_public(ir, pair.old, function=True)


def materialize_fresh_constructor_index(main_ir: str, linkable_irs: list[str]) -> str:
    """Merge fresh helpers provided in linkable sidecars, falling back to legacy helpers when capability is absent.

    Args:
        main_ir: Generated LLVM IR of the main module.
        linkable_irs: Dependency IRs or sidecars actually participating in linking, excluding ABI-only inputs.

    Returns:
        Main module IR with lookups updated using merged helper pointer pairs.
    """
    manifests = parse_interface_abi_manifests(main_ir)
    components = [
        manifest.module_component
        for manifest in manifests
        if global_definition_match(
            main_ir, f"__cy_module_{manifest.module_component}_owned_fresh_lookup_data"
        )
        is not None
    ]
    if not components:
        return main_ir
    if len(components) != 1:
        raise ValueError("ambiguous main fresh constructor lookup")
    mapping: dict[str, _Pair] = {}
    local_definitions: set[str] = set()
    for index, ir in enumerate([main_ir, *linkable_irs]):
        is_main = index == 0
        for manifest in parse_interface_abi_manifests(ir):
            for pair in _pairs_in_module(ir, manifest.module_component):
                if not is_main and not (
                    _foreign_symbol_is_public(
                        ir, pair.old, function=True, require_definition=True
                    )
                    and _foreign_symbol_is_public(
                        ir, pair.table, function=False, require_definition=True
                    )
                ):
                    continue
                # Identical module table names do not prove they belong to the same object.
                if (
                    not is_main
                    and global_definition_match(main_ir, pair.table) is not None
                ):
                    continue
                # An internal main symbol and an external foreign symbol with the same name do not share the same address.
                if not is_main and _conflicts_with_local_symbol(main_ir, pair):
                    continue
                previous = mapping.get(pair.old)
                escaped_old = re.escape(pair.old)
                own_definition = (
                    r"(?m)^define\s+[^@\n]*@"
                    + rf'(?:"{escaped_old}"|{escaped_old})\s*\('
                )
                if is_main and re.search(own_definition, main_ir):
                    local_definitions.add(pair.old)
                if previous is not None and (
                    previous.table != pair.table or previous.index != pair.index
                ):
                    if not is_main and pair.old in local_definitions:
                        continue
                    raise ValueError(
                        f"conflicting fresh constructor capability {pair.old}"
                    )
                _ = mapping.setdefault(pair.old, pair)
    if not mapping:
        return main_ir
    entries = [mapping[name] for name in sorted(mapping)]
    record_type = "{ptr, ptr, ptr, ptr}"
    items = ", ".join(
        f'ptr getelementptr ([{pair.count} x {record_type}], ptr @"{pair.table}", '
        + f"i32 0, i32 {pair.index})"
        for pair in entries
    )
    prefix = f"__cy_module_{components[0]}_owned_fresh"
    name = f"{prefix}_lookup_data"
    count_name = f"{prefix}_count"
    lookup_name = f"{prefix}_lookup"
    size = len(entries)
    data = f'@"{name}" = global [{size} x ptr] [{items}]'
    lookup = (
        f'@"{lookup_name}" = global ptr getelementptr '
        + f'([{size} x ptr], ptr @"{name}", i32 0, i32 0)'
    )
    count = f'@"{count_name}" = global i64 {size}'
    replacements = [
        (global_line_span(main_ir, n), v)
        for n, v in ((name, data), (lookup_name, lookup), (count_name, count))
    ]
    out = main_ir
    for (start, end), value in sorted(
        replacements, key=lambda item: item[0][0], reverse=True
    ):
        out = out[:start] + value + out[end:]
    global_declarations = [
        f'@"{pair.table}" = external constant [{pair.count} x {record_type}]'
        for pair in entries
        if global_definition_match(out, pair.table) is None
    ]
    if global_declarations:
        out = insert_global_definitions(out, list(dict.fromkeys(global_declarations)))
    return out
