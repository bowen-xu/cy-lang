"""Parse and validate module-level interface ABI manifests and descriptors."""

from __future__ import annotations

import re
from collections.abc import Iterator

from cyc.interface_abi_contract import (
    InterfaceAbiModuleManifest,
    TypeObjectConstructorEntry,
    TypeObjectDispatchTableDescriptor,
    TypeObjectResultLayoutDescriptor,
    TypeObjectStaticWitnessEntry,
    VrefWitnessDescriptor,
)
from cyc.interface_abi_ir_syntax import (
    entry_initializer_fields as _entry_initializer_fields,
)
from cyc.interface_abi_ir_syntax import (
    find_matching_brace as _find_matching_brace,
)
from cyc.interface_abi_ir_syntax import (
    global_array_initializer_body as _global_array_initializer_body,
)
from cyc.interface_abi_ir_syntax import (
    global_definition_match as _global_definition_match,
)
from cyc.interface_abi_ir_syntax import (
    global_struct_initializer_fields as _global_struct_initializer_fields,
)
from cyc.interface_abi_ir_syntax import (
    normalize_erased_function_pointer_ir as _normalize_erased_function_pointer_ir,
)
from cyc.interface_abi_ir_syntax import (
    parse_erased_pointer_symbol as _parse_erased_pointer_symbol,
)
from cyc.interface_abi_ir_syntax import (
    parse_global_i64_constant as _parse_global_i64_constant,
)
from cyc.interface_abi_ir_syntax import (
    parse_i8_ptr_symbol as _parse_i8_ptr_symbol,
)
from cyc.interface_abi_ir_syntax import (
    parse_i64 as _parse_i64,
)
from cyc.interface_abi_ir_syntax import (
    pointer_ir_is_externally_resolvable as _pointer_ir_is_externally_resolvable,
)
from cyc.interface_abi_ir_syntax import (
    split_initializer_fields as _split_initializer_fields,
)
from cyc.interface_abi_ir_syntax import (
    symbol_refs as _symbol_refs,
)
from cyc.vref_abi import (
    INTERFACE_ABI_MODULE_MANIFEST_VERSION,
    TYPE_OBJECT_CONSTRUCTOR_TABLE_ABI_VERSION,
    TYPE_OBJECT_RESULT_LAYOUT_ABI_VERSION,
    TYPE_OBJECT_STATIC_WITNESS_TABLE_ABI_VERSION,
    VREF_WITNESS_DESCRIPTOR_ABI_VERSION,
    module_interface_abi_manifest_symbol,
    module_type_object_result_layout_count_symbol,
    module_type_object_result_layout_index_symbol,
)

__all__: list[str] = [
    "manifest_index_symbols",
    "module_result_layout_symbols",
    "parse_interface_abi_manifests",
    "parse_type_object_constructor_entries",
    "parse_type_object_dispatch_table_descriptor",
    "parse_type_object_result_layout_descriptor",
    "parse_type_object_static_entries",
    "parse_vref_witness_descriptor",
]

_MODULE_MANIFEST_RE = re.compile(
    r'@(?:"(?P<symbol_quoted>__cy_module_(?P<module_quoted>[^"]+)'
    + r'_interface_abi_manifest)"|(?P<symbol_bare>__cy_module_'
    + r"(?P<module_bare>[-A-Za-z0-9_$\.]+)_interface_abi_manifest))\s*=\s*"
    + r"(?:[^=]*?\s)?constant\s+\{[^{}]*\}\s*",
    re.DOTALL,
)


def parse_interface_abi_manifests(ir: str) -> tuple[InterfaceAbiModuleManifest, ...]:
    """Parse module interface ABI manifests emitted by LLVM codegen.

    Args:
        ir: LLVM IR text containing zero or more module manifests.

    Returns:
        Manifests parsed in the order they appear in the IR.
    """

    manifests: list[InterfaceAbiModuleManifest] = []
    for match, body in _iter_module_manifest_bodies(ir):
        manifest_symbol = _module_manifest_symbol(match)
        fields = _split_initializer_fields(body)
        if len(fields) != 8:
            raise ValueError(
                f"malformed interface ABI manifest {manifest_symbol}: expected 8 fields"
            )
        manifest = InterfaceAbiModuleManifest(
            symbol=manifest_symbol,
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


def _iter_module_manifest_bodies(
    ir: str,
) -> Iterator[tuple[re.Match[str], str]]:
    for match in _MODULE_MANIFEST_RE.finditer(ir):
        initializer_start = ir.find("{", match.end())
        if initializer_start < 0:
            symbol = _module_manifest_symbol(match)
            raise ValueError(
                f"malformed interface ABI manifest {symbol}: missing initializer"
            )
        initializer_end = _find_matching_brace(ir, initializer_start)
        yield match, ir[initializer_start + 1 : initializer_end]


def _module_manifest_symbol(match: re.Match[str]) -> str:
    symbol = match.group("symbol_quoted") or match.group("symbol_bare")
    if symbol is None:
        raise ValueError("interface ABI manifest regex produced no symbol")
    return symbol


def _module_manifest_module_component(match: re.Match[str]) -> str:
    component = match.group("module_quoted") or match.group("module_bare")
    if component is None:
        raise ValueError("interface ABI manifest regex produced no module component")
    return component


def _validate_manifest(manifest: InterfaceAbiModuleManifest) -> None:
    if manifest.abi_version != INTERFACE_ABI_MODULE_MANIFEST_VERSION:
        raise ValueError(
            f"unsupported interface ABI manifest version {manifest.abi_version} "
            + f"in {manifest.symbol}"
        )
    if manifest.symbol != module_interface_abi_manifest_symbol(
        manifest.module_component
    ):
        raise ValueError(
            f"interface ABI manifest symbol does not match module component: {manifest.symbol}"
        )
    for count, symbol, label in (
        (manifest.vref_count, manifest.vref_index_symbol, "vref"),
        (manifest.static_count, manifest.static_index_symbol, "static"),
        (manifest.constructor_count, manifest.constructor_index_symbol, "constructor"),
    ):
        if count < 0:
            raise ValueError(f"negative {label} descriptor count in {manifest.symbol}")
        if count == 0 and symbol is not None:
            raise ValueError(
                f"{label} index pointer must be null when count is zero in {manifest.symbol}"
            )
        if count > 0 and symbol is None:
            raise ValueError(
                f"{label} index pointer is null when count is nonzero in {manifest.symbol}"
            )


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
        raise ValueError(
            f"{label} index pointer is null when count is nonzero in {manifest.symbol}"
        )
    symbols = _parse_global_pointer_index(ir, index_symbol)
    if len(symbols) != expected_count:
        raise ValueError(
            f"{label} index {index_symbol} has {len(symbols)} entries but "
            + f"manifest {manifest.symbol} declares {expected_count}"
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
        raise ValueError(
            f"type-object result layout index {index_symbol} exists without count {count_symbol}"
        )
    count = _parse_global_i64_constant(ir, count_symbol)
    if count < 0:
        raise ValueError(f"negative type-object result layout count in {count_symbol}")
    if count == 0:
        if has_index:
            raise ValueError(
                "type-object result layout index pointer must be absent when "
                + f"count is zero in {count_symbol}"
            )
        return ()
    if not has_index:
        raise ValueError(
            f"type-object result layout index {index_symbol} is missing when "
            + f"count is nonzero in {count_symbol}"
        )
    symbols = _parse_global_pointer_index(ir, index_symbol)
    if len(symbols) != count:
        raise ValueError(
            f"type-object result layout index {index_symbol} has {len(symbols)} "
            + f"entries but count {count_symbol} declares {count}"
        )
    return symbols


def _parse_global_pointer_index(ir: str, symbol: str) -> tuple[str, ...]:
    body = _global_array_initializer_body(ir, symbol)
    return tuple(_symbol_refs(body))


def _parse_vref_witness_descriptor(ir: str, symbol: str) -> VrefWitnessDescriptor:
    fields = _global_struct_initializer_fields(ir, symbol)
    if len(fields) not in (5, 6, 7):
        raise ValueError(
            f"malformed vref witness descriptor {symbol}: expected 5, 6 or 7 fields"
        )
    abi_version = _parse_i64(fields[0])
    vtable_handle_symbol = None
    vtable_handle_pointer_ir = None
    if len(fields) == 5:
        if abi_version != 1:
            raise ValueError(
                f"unsupported vref witness descriptor version {abi_version} in {symbol}"
            )
        target_key_hash = None
        slot_count = _parse_i64(fields[1])
        actual_type_id = _parse_i64(fields[2])
        legacy_slots_symbol = _parse_erased_pointer_symbol(fields[3])
        clean_slots_symbol = _parse_erased_pointer_symbol(fields[4])
        legacy_slots_pointer_ir = fields[3].strip()
        clean_slots_pointer_ir = fields[4].strip()
    elif len(fields) == 6:
        if abi_version != 2:
            raise ValueError(
                f"unsupported vref witness descriptor version {abi_version} in {symbol}"
            )
        target_key_hash = _parse_i64(fields[1])
        slot_count = _parse_i64(fields[2])
        actual_type_id = _parse_i64(fields[3])
        legacy_slots_symbol = _parse_erased_pointer_symbol(fields[4])
        clean_slots_symbol = _parse_erased_pointer_symbol(fields[5])
        legacy_slots_pointer_ir = fields[4].strip()
        clean_slots_pointer_ir = fields[5].strip()
    else:
        if abi_version != VREF_WITNESS_DESCRIPTOR_ABI_VERSION:
            raise ValueError(
                f"unsupported vref witness descriptor version {abi_version} in {symbol}"
            )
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
        raise ValueError(
            f"malformed type-object {label} descriptor {symbol}: expected 5 fields"
        )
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
        raise ValueError(
            f"unsupported type-object {label} descriptor version "
            + f"{descriptor.abi_version} in {symbol}"
        )
    if descriptor.entry_count < 0:
        raise ValueError(f"negative type-object {label} entry count in {symbol}")
    if descriptor.entry_count > 0 and descriptor.entries_symbol is None:
        raise ValueError(
            f"type-object {label} descriptor entries pointer is null in {symbol}"
        )
    return descriptor


def _parse_type_object_result_layout_descriptor(
    ir: str, symbol: str
) -> TypeObjectResultLayoutDescriptor:
    fields = _global_struct_initializer_fields(ir, symbol)
    if len(fields) != 5:
        raise ValueError(
            f"malformed type-object result layout descriptor {symbol}: expected 5 fields"
        )
    descriptor = TypeObjectResultLayoutDescriptor(
        symbol=symbol,
        abi_version=_parse_i64(fields[0]),
        actual_type_id=_parse_i64(fields[1]),
        size=_parse_i64(fields[2]),
        align=_parse_i64(fields[3]),
        drop_helper_symbol=_parse_erased_pointer_symbol(fields[4]),
    )
    if descriptor.abi_version != TYPE_OBJECT_RESULT_LAYOUT_ABI_VERSION:
        raise ValueError(
            "unsupported type-object result layout descriptor version "
            + f"{descriptor.abi_version} in {symbol}"
        )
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
        raise ValueError(
            f"type-object static descriptor entries pointer is null in {header.symbol}"
        )
    body = _global_array_initializer_body(ir, header.entries_symbol)
    entries: list[TypeObjectStaticWitnessEntry] = []
    for entry_text in _split_initializer_fields(body):
        fields = _entry_initializer_fields(entry_text)
        if len(fields) != 2:
            raise ValueError(
                f"malformed type-object static entry in {header.entries_symbol}: expected 2 fields"
            )
        entries.append(
            TypeObjectStaticWitnessEntry(
                table_symbol=header.symbol,
                actual_type_id=_parse_i64(fields[0]),
                function_symbol=_parse_erased_pointer_symbol(fields[1]),
                function_pointer_ir=_normalize_erased_function_pointer_ir(
                    ir,
                    fields[1],
                    _parse_erased_pointer_symbol(fields[1]),
                ),
            )
        )
    if len(entries) != header.entry_count:
        raise ValueError(
            f"type-object static entries {header.entries_symbol} has {len(entries)} "
            + f"entries but descriptor {header.symbol} declares {header.entry_count}"
        )
    return tuple(entries)


def _parse_type_object_constructor_entries(
    ir: str,
    header: TypeObjectDispatchTableDescriptor,
) -> tuple[TypeObjectConstructorEntry, ...]:
    if header.entry_count == 0:
        return ()
    if header.entries_symbol is None:
        raise ValueError(
            f"type-object constructor descriptor entries pointer is null in {header.symbol}"
        )
    body = _global_array_initializer_body(ir, header.entries_symbol)
    entries: list[TypeObjectConstructorEntry] = []
    for entry_text in _split_initializer_fields(body):
        fields = _entry_initializer_fields(entry_text)
        if len(fields) != 3:
            raise ValueError(
                "malformed type-object constructor entry in "
                + f"{header.entries_symbol}: expected 3 fields"
            )
        entries.append(
            TypeObjectConstructorEntry(
                table_symbol=header.symbol,
                actual_type_id=_parse_i64(fields[0]),
                result_index=_parse_i64(fields[1]),
                boxed_constructor_helper_symbol=_parse_erased_pointer_symbol(fields[2]),
                boxed_constructor_helper_pointer_ir=_normalize_erased_function_pointer_ir(
                    ir,
                    fields[2],
                    _parse_erased_pointer_symbol(fields[2]),
                ),
            )
        )
    if len(entries) != header.entry_count:
        raise ValueError(
            f"type-object constructor entries {header.entries_symbol} has "
            + f"{len(entries)} entries but descriptor {header.symbol} "
            + f"declares {header.entry_count}"
        )
    return tuple(entries)


manifest_index_symbols = _manifest_index_symbols
module_result_layout_symbols = _module_result_layout_symbols
parse_type_object_constructor_entries = _parse_type_object_constructor_entries
parse_type_object_dispatch_table_descriptor = (
    _parse_type_object_dispatch_table_descriptor
)
parse_type_object_result_layout_descriptor = _parse_type_object_result_layout_descriptor
parse_type_object_static_entries = _parse_type_object_static_entries
parse_vref_witness_descriptor = _parse_vref_witness_descriptor
