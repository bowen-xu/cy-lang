"""Merge interface ABI descriptors from multiple modules."""

from __future__ import annotations

from typing import final

from cyc.interface_abi_contract import (
    ConstructorDispatchMergeEntry,
    ConstructorDispatchMergeGroup,
    InterfaceAbiMergeState,
    MergedTypeObjectConstructorEntry,
    MergedTypeObjectConstructorTable,
    MergedTypeObjectResultLayout,
    MergedTypeObjectStaticWitnessTable,
    MergedVrefWitnessDescriptor,
    ResultLayoutMergeGroup,
    StaticDispatchMergeGroup,
    TypeObjectConstructorEntry,
    TypeObjectDispatchTableDescriptor,
    TypeObjectResultLayoutDescriptor,
    TypeObjectStaticWitnessEntry,
    VrefWitnessDescriptor,
    VrefWitnessMergeGroup,
)

__all__: list[str] = ["InterfaceAbiDescriptorMerger"]


def _single_symbol_or_none(symbols: set[str | None]) -> str | None:
    non_null = sorted(symbol for symbol in symbols if symbol is not None)
    return non_null[0] if non_null else None


def _single_pointer_ir_or_none(values: set[str | None]) -> str | None:
    non_null = sorted(
        value for value in values if value is not None and value != "null"
    )
    return non_null[0] if non_null else None


@final
class InterfaceAbiDescriptorMerger:
    """Own the descriptor merge state over a collection lifecycle."""

    def __init__(self) -> None:
        self._state = InterfaceAbiMergeState()

    def add_static_table(
        self,
        header: TypeObjectDispatchTableDescriptor,
        entries: tuple[TypeObjectStaticWitnessEntry, ...],
    ) -> None:
        """Merge a static witness table and reject conflicting entries."""

        key = (header.target_key_hash, header.member_key_hash)
        group = self._state.static_groups.setdefault(key, StaticDispatchMergeGroup())
        group.table_symbols.append(header.symbol)
        for entry in entries:
            existing = group.entries_by_actual_type.get(entry.actual_type_id)
            if existing is not None:
                if existing.function_symbol != entry.function_symbol:
                    raise ValueError(
                        "conflicting type-object static witness entry for actual "
                        + f"type id {entry.actual_type_id} in target/member ABI group "
                        + f"{key}: {existing.function_symbol!r} vs "
                        + f"{entry.function_symbol!r}"
                    )
                continue
            group.entries_by_actual_type[entry.actual_type_id] = entry

    def add_constructor_table(
        self,
        header: TypeObjectDispatchTableDescriptor,
        entries: tuple[TypeObjectConstructorEntry, ...],
    ) -> None:
        """Merge a constructor dispatch table and aggregate result indices."""

        key = header.target_key_hash
        group = self._state.constructor_groups.setdefault(
            key, ConstructorDispatchMergeGroup()
        )
        group.table_symbols.append(header.symbol)
        for entry in entries:
            existing = group.entries_by_actual_type.get(entry.actual_type_id)
            if existing is not None:
                if existing.helper_symbol != entry.boxed_constructor_helper_symbol:
                    raise ValueError(
                        "conflicting type-object constructor witness entry for actual "
                        + f"type id {entry.actual_type_id} in target ABI group {key}: "
                        + f"{existing.helper_symbol!r} vs "
                        + f"{entry.boxed_constructor_helper_symbol!r}"
                    )
                existing.result_indices.add(entry.result_index)
                continue
            group.entries_by_actual_type[entry.actual_type_id] = (
                ConstructorDispatchMergeEntry(
                    actual_type_id=entry.actual_type_id,
                    helper_symbol=entry.boxed_constructor_helper_symbol,
                    result_indices={entry.result_index},
                )
            )

    def add_result_layout(self, descriptor: TypeObjectResultLayoutDescriptor) -> None:
        """Merge a result layout and reject ABI conflicts for the same actual type."""

        existing = self._state.result_layout_groups.get(descriptor.actual_type_id)
        if existing is not None:
            if (
                existing.size != descriptor.size
                or existing.align != descriptor.align
                or existing.drop_helper_symbol != descriptor.drop_helper_symbol
            ):
                raise ValueError(
                    "conflicting type-object result layout for actual type id "
                    + f"{descriptor.actual_type_id}: ({existing.size}, "
                    + f"{existing.align}, {existing.drop_helper_symbol!r}) vs "
                    + f"({descriptor.size}, {descriptor.align}, "
                    + f"{descriptor.drop_helper_symbol!r})"
                )
            existing.symbols.add(descriptor.symbol)
            return
        self._state.result_layout_groups[descriptor.actual_type_id] = (
            ResultLayoutMergeGroup(
                actual_type_id=descriptor.actual_type_id,
                size=descriptor.size,
                align=descriptor.align,
                drop_helper_symbol=descriptor.drop_helper_symbol,
                symbols={descriptor.symbol},
            )
        )

    def add_vref_descriptor(self, descriptor: VrefWitnessDescriptor) -> None:
        """Merge a vref witness descriptor; keep collect-only when legacy ABI lacks target."""

        if descriptor.target_key_hash is None:
            return
        key = (descriptor.target_key_hash, descriptor.actual_type_id)
        existing = self._state.vref_groups.get(key)
        if existing is None:
            self._state.vref_groups[key] = VrefWitnessMergeGroup(
                target_key_hash=descriptor.target_key_hash,
                actual_type_id=descriptor.actual_type_id,
                slot_count=descriptor.slot_count,
                legacy_slots_symbols={descriptor.legacy_slots_symbol},
                clean_slots_symbols={descriptor.clean_slots_symbol},
                legacy_slots_pointer_ir={descriptor.legacy_slots_pointer_ir},
                clean_slots_pointer_ir={descriptor.clean_slots_pointer_ir},
                legacy_external_pointer_ir={
                    descriptor.legacy_slots_external_pointer_ir
                },
                clean_external_pointer_ir={descriptor.clean_slots_external_pointer_ir},
                vtable_handle_symbols={descriptor.vtable_handle_symbol},
                vtable_handle_pointer_ir={descriptor.vtable_handle_pointer_ir},
                vtable_external_pointer_ir={
                    descriptor.vtable_handle_external_pointer_ir
                },
                descriptor_symbols={descriptor.symbol},
            )
            return
        if existing.slot_count != descriptor.slot_count:
            raise ValueError(
                "conflicting vref witness descriptor slot count for target/actual "
                + f"ABI group {key}: {existing.slot_count} vs {descriptor.slot_count}"
            )
        existing.legacy_slots_symbols.add(descriptor.legacy_slots_symbol)
        existing.clean_slots_symbols.add(descriptor.clean_slots_symbol)
        existing.legacy_slots_pointer_ir.add(descriptor.legacy_slots_pointer_ir)
        existing.clean_slots_pointer_ir.add(descriptor.clean_slots_pointer_ir)
        existing.legacy_external_pointer_ir.add(
            descriptor.legacy_slots_external_pointer_ir
        )
        existing.clean_external_pointer_ir.add(
            descriptor.clean_slots_external_pointer_ir
        )
        existing.vtable_handle_symbols.add(descriptor.vtable_handle_symbol)
        existing.vtable_handle_pointer_ir.add(descriptor.vtable_handle_pointer_ir)
        existing.vtable_external_pointer_ir.add(
            descriptor.vtable_handle_external_pointer_ir
        )
        existing.descriptor_symbols.add(descriptor.symbol)

    def merged_vref_descriptors(self) -> tuple[MergedVrefWitnessDescriptor, ...]:
        """Return merged vref results sorted by target/actual type."""

        merged = (
            MergedVrefWitnessDescriptor(
                target_key_hash=group.target_key_hash,
                actual_type_id=group.actual_type_id,
                slot_count=group.slot_count,
                legacy_slots_symbol=_single_symbol_or_none(group.legacy_slots_symbols),
                clean_slots_symbol=_single_symbol_or_none(group.clean_slots_symbols),
                legacy_slots_pointer_ir=_single_pointer_ir_or_none(
                    group.legacy_slots_pointer_ir
                ),
                clean_slots_pointer_ir=_single_pointer_ir_or_none(
                    group.clean_slots_pointer_ir
                ),
                legacy_slots_external_pointer_ir=_single_pointer_ir_or_none(
                    group.legacy_external_pointer_ir
                ),
                clean_slots_external_pointer_ir=_single_pointer_ir_or_none(
                    group.clean_external_pointer_ir
                ),
                vtable_handle_symbol=_single_symbol_or_none(
                    group.vtable_handle_symbols
                ),
                vtable_handle_pointer_ir=_single_pointer_ir_or_none(
                    group.vtable_handle_pointer_ir
                ),
                vtable_handle_external_pointer_ir=_single_pointer_ir_or_none(
                    group.vtable_external_pointer_ir
                ),
                symbols=tuple(sorted(group.descriptor_symbols)),
            )
            for group in self._state.vref_groups.values()
        )
        return tuple(
            sorted(
                merged,
                key=lambda entry: (entry.target_key_hash, entry.actual_type_id),
            )
        )

    def merged_result_layouts(self) -> tuple[MergedTypeObjectResultLayout, ...]:
        """Return merged result layouts sorted by actual type."""

        return tuple(
            MergedTypeObjectResultLayout(
                actual_type_id=group.actual_type_id,
                size=group.size,
                align=group.align,
                drop_helper_symbol=group.drop_helper_symbol,
                symbols=tuple(sorted(group.symbols)),
            )
            for group in sorted(
                self._state.result_layout_groups.values(),
                key=lambda entry: entry.actual_type_id,
            )
        )

    def merged_static_tables(self) -> tuple[MergedTypeObjectStaticWitnessTable, ...]:
        """Return merged static tables sorted by target/member key."""

        return tuple(
            MergedTypeObjectStaticWitnessTable(
                target_key_hash=target_hash,
                member_key_hash=member_hash,
                table_symbols=tuple(sorted(group.table_symbols)),
                entries=tuple(
                    sorted(
                        group.entries_by_actual_type.values(),
                        key=lambda entry: entry.actual_type_id,
                    )
                ),
            )
            for (target_hash, member_hash), group in sorted(
                self._state.static_groups.items()
            )
        )

    def merged_constructor_tables(
        self,
    ) -> tuple[MergedTypeObjectConstructorTable, ...]:
        """Return merged constructor tables sorted by target key."""

        return tuple(
            MergedTypeObjectConstructorTable(
                target_key_hash=target_hash,
                table_symbols=tuple(sorted(group.table_symbols)),
                entries=tuple(
                    MergedTypeObjectConstructorEntry(
                        actual_type_id=entry.actual_type_id,
                        boxed_constructor_helper_symbol=entry.helper_symbol,
                        result_indices=tuple(sorted(entry.result_indices)),
                    )
                    for entry in sorted(
                        group.entries_by_actual_type.values(),
                        key=lambda item: item.actual_type_id,
                    )
                ),
            )
            for target_hash, group in sorted(self._state.constructor_groups.items())
        )
