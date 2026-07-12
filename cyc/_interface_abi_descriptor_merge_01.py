"""Interface ABI 的 descriptor_merge_01 阶段。"""

from __future__ import annotations

__all__: list[str] = []

from cyc.interface_abi import (
    MergedTypeObjectConstructorEntry,
    MergedTypeObjectConstructorTable,
    MergedTypeObjectResultLayout,
    MergedTypeObjectStaticWitnessTable,
    MergedVrefWitnessDescriptor,
    TypeObjectConstructorEntry,
    TypeObjectDispatchTableDescriptor,
    TypeObjectResultLayoutDescriptor,
    TypeObjectStaticWitnessEntry,
    VrefWitnessDescriptor,
)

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
