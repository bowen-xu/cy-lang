"""Defines canonical data models shared across interface ABI collection and materialization."""

from __future__ import annotations

from dataclasses import dataclass, field

__all__: list[str] = [
    "ConstructorDispatchMergeEntry",
    "ConstructorDispatchMergeGroup",
    "InterfaceAbiManifestCollection",
    "InterfaceAbiMergeState",
    "InterfaceAbiModuleManifest",
    "MergedTypeObjectConstructorEntry",
    "MergedTypeObjectConstructorTable",
    "MergedTypeObjectResultLayout",
    "MergedTypeObjectStaticWitnessTable",
    "MergedVrefWitnessDescriptor",
    "ResultLayoutMergeGroup",
    "SkippedTypeObjectConstructorEntry",
    "StaticDispatchMergeGroup",
    "TypeObjectConstructorEntry",
    "TypeObjectDispatchTableDescriptor",
    "TypeObjectResultLayoutDescriptor",
    "TypeObjectStaticWitnessEntry",
    "VrefWitnessDescriptor",
    "VrefWitnessMergeGroup",
]


@dataclass(frozen=True, slots=True)
class InterfaceAbiModuleManifest:
    """Describes the interface ABI index exposed by a single module."""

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


@dataclass(frozen=True, slots=True)
class VrefWitnessDescriptor:
    """Describes the ABI header and pointer source of a vref witness table."""

    symbol: str
    abi_version: int
    target_key_hash: int | None
    slot_count: int
    actual_type_id: int
    legacy_slots_symbol: str | None
    clean_slots_symbol: str | None
    legacy_slots_pointer_ir: str | None = None
    clean_slots_pointer_ir: str | None = None
    legacy_slots_external_pointer_ir: str | None = None
    clean_slots_external_pointer_ir: str | None = None
    vtable_handle_symbol: str | None = None
    vtable_handle_pointer_ir: str | None = None
    vtable_handle_external_pointer_ir: str | None = None


@dataclass(frozen=True, slots=True)
class TypeObjectDispatchTableDescriptor:
    """Describes the stable ABI header of a type-object dispatch table."""

    symbol: str
    abi_version: int
    target_key_hash: int
    member_key_hash: int
    entry_count: int
    entries_symbol: str | None


@dataclass(frozen=True, slots=True)
class TypeObjectStaticWitnessEntry:
    """Describes a static witness dispatch entry."""

    table_symbol: str
    actual_type_id: int
    function_symbol: str | None
    function_pointer_ir: str | None = None


@dataclass(frozen=True, slots=True)
class TypeObjectConstructorEntry:
    """Describes a type-object constructor dispatch entry."""

    table_symbol: str
    actual_type_id: int
    result_index: int
    boxed_constructor_helper_symbol: str | None
    boxed_constructor_helper_pointer_ir: str | None = None


@dataclass(frozen=True, slots=True)
class TypeObjectResultLayoutDescriptor:
    """Describes the storage ABI of a type-object constructor result."""

    symbol: str
    abi_version: int
    actual_type_id: int
    size: int
    align: int
    drop_helper_symbol: str | None


@dataclass(frozen=True, slots=True)
class MergedTypeObjectResultLayout:
    """Represents a result layout merged by actual type."""

    actual_type_id: int
    size: int
    align: int
    drop_helper_symbol: str | None
    symbols: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class MergedVrefWitnessDescriptor:
    """Represents a vref witness merged by target/actual type."""

    target_key_hash: int
    actual_type_id: int
    slot_count: int
    legacy_slots_symbol: str | None
    clean_slots_symbol: str | None
    legacy_slots_pointer_ir: str | None
    clean_slots_pointer_ir: str | None
    legacy_slots_external_pointer_ir: str | None
    clean_slots_external_pointer_ir: str | None
    vtable_handle_symbol: str | None
    vtable_handle_pointer_ir: str | None
    vtable_handle_external_pointer_ir: str | None
    symbols: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class MergedTypeObjectConstructorEntry:
    """Represents a merged constructor entry and all compatible result indices."""

    actual_type_id: int
    boxed_constructor_helper_symbol: str | None
    result_indices: tuple[int, ...]


@dataclass(frozen=True, slots=True)
class MergedTypeObjectStaticWitnessTable:
    """Represents a merged static witness table."""

    target_key_hash: int
    member_key_hash: int
    table_symbols: tuple[str, ...]
    entries: tuple[TypeObjectStaticWitnessEntry, ...]


@dataclass(frozen=True, slots=True)
class MergedTypeObjectConstructorTable:
    """Represents a merged constructor dispatch table."""

    target_key_hash: int
    table_symbols: tuple[str, ...]
    entries: tuple[MergedTypeObjectConstructorEntry, ...]


@dataclass(frozen=True, slots=True)
class SkippedTypeObjectConstructorEntry:
    """Record a constructor entry that cannot be materialized due to the UR-004 fixed result variant."""

    target_key_hash: int
    actual_type_id: int
    boxed_constructor_helper_symbol: str | None
    result_indices: tuple[int, ...]
    table_symbols: tuple[str, ...]
    result_layout_size: int | None = None
    result_layout_align: int | None = None
    result_layout_drop_helper_symbol: str | None = None
    result_layout_symbols: tuple[str, ...] = ()
    reason: str = "missing_main_result_index"


@dataclass(frozen=True, slots=True)
class InterfaceAbiManifestCollection:
    """Store the complete interface ABI view collected, resolved, and merged across modules."""

    manifests: tuple[InterfaceAbiModuleManifest, ...]
    vref_descriptors: tuple[str, ...] = ()
    static_tables: tuple[str, ...] = ()
    constructor_tables: tuple[str, ...] = ()
    vref_descriptor_headers: tuple[VrefWitnessDescriptor, ...] = ()
    static_table_headers: tuple[TypeObjectDispatchTableDescriptor, ...] = ()
    constructor_table_headers: tuple[TypeObjectDispatchTableDescriptor, ...] = ()
    static_entries: tuple[TypeObjectStaticWitnessEntry, ...] = ()
    constructor_entries: tuple[TypeObjectConstructorEntry, ...] = ()
    result_layouts: tuple[str, ...] = ()
    result_layout_headers: tuple[TypeObjectResultLayoutDescriptor, ...] = ()
    merged_vref_descriptors: tuple[MergedVrefWitnessDescriptor, ...] = ()
    merged_result_layouts: tuple[MergedTypeObjectResultLayout, ...] = ()
    merged_static_tables: tuple[MergedTypeObjectStaticWitnessTable, ...] = ()
    merged_constructor_tables: tuple[MergedTypeObjectConstructorTable, ...] = ()

    @property
    def vref_count(self) -> int:
        """Return the number of vref descriptors in the collected view."""

        return (
            len(self.vref_descriptors)
            if self.vref_descriptors
            else sum(manifest.vref_count for manifest in self.manifests)
        )

    @property
    def static_count(self) -> int:
        """Return the number of static tables in the collected view."""

        return (
            len(self.static_tables)
            if self.static_tables
            else sum(manifest.static_count for manifest in self.manifests)
        )

    @property
    def constructor_count(self) -> int:
        """Return the number of constructor tables in the collected view."""

        return (
            len(self.constructor_tables)
            if self.constructor_tables
            else sum(manifest.constructor_count for manifest in self.manifests)
        )


@dataclass(slots=True)
class StaticDispatchMergeGroup:
    """Maintain the merge state for a static dispatch ABI key."""

    table_symbols: list[str] = field(default_factory=list)
    entries_by_actual_type: dict[int, TypeObjectStaticWitnessEntry] = field(
        default_factory=dict
    )


@dataclass(slots=True)
class ConstructorDispatchMergeEntry:
    """Maintain the mutable merge state for a single actual type constructor entry."""

    actual_type_id: int
    helper_symbol: str | None
    result_indices: set[int] = field(default_factory=set)


@dataclass(slots=True)
class ConstructorDispatchMergeGroup:
    """Maintain the merge state for a constructor target ABI key."""

    table_symbols: list[str] = field(default_factory=list)
    entries_by_actual_type: dict[int, ConstructorDispatchMergeEntry] = field(
        default_factory=dict
    )


@dataclass(slots=True)
class ResultLayoutMergeGroup:
    """Maintain the merge state for a single actual type result layout."""

    actual_type_id: int
    size: int
    align: int
    drop_helper_symbol: str | None
    symbols: set[str] = field(default_factory=set)


@dataclass(slots=True)
class VrefWitnessMergeGroup:
    """Maintain the merge state for a vref target/actual ABI key."""

    target_key_hash: int
    actual_type_id: int
    slot_count: int
    legacy_slots_symbols: set[str | None] = field(default_factory=set)
    clean_slots_symbols: set[str | None] = field(default_factory=set)
    legacy_slots_pointer_ir: set[str | None] = field(default_factory=set)
    clean_slots_pointer_ir: set[str | None] = field(default_factory=set)
    legacy_external_pointer_ir: set[str | None] = field(default_factory=set)
    clean_external_pointer_ir: set[str | None] = field(default_factory=set)
    vtable_handle_symbols: set[str | None] = field(default_factory=set)
    vtable_handle_pointer_ir: set[str | None] = field(default_factory=set)
    vtable_external_pointer_ir: set[str | None] = field(default_factory=set)
    descriptor_symbols: set[str] = field(default_factory=set)


@dataclass(slots=True)
class InterfaceAbiMergeState:
    """Centrally own the descriptor merge state for a manifest collection."""

    vref_groups: dict[tuple[int, int], VrefWitnessMergeGroup] = field(
        default_factory=dict
    )
    result_layout_groups: dict[int, ResultLayoutMergeGroup] = field(
        default_factory=dict
    )
    static_groups: dict[tuple[int, int], StaticDispatchMergeGroup] = field(
        default_factory=dict
    )
    constructor_groups: dict[int, ConstructorDispatchMergeGroup] = field(
        default_factory=dict
    )


# These facade data models were previously defined directly in cyc.interface_abi.
# Preserving qualified names keeps legacy pickles readable.
# contract remains the single authoritative type source across implementation modules.
InterfaceAbiModuleManifest.__module__ = "cyc.interface_abi"
VrefWitnessDescriptor.__module__ = "cyc.interface_abi"
TypeObjectDispatchTableDescriptor.__module__ = "cyc.interface_abi"
TypeObjectStaticWitnessEntry.__module__ = "cyc.interface_abi"
TypeObjectConstructorEntry.__module__ = "cyc.interface_abi"
TypeObjectResultLayoutDescriptor.__module__ = "cyc.interface_abi"
MergedTypeObjectResultLayout.__module__ = "cyc.interface_abi"
MergedVrefWitnessDescriptor.__module__ = "cyc.interface_abi"
MergedTypeObjectConstructorEntry.__module__ = "cyc.interface_abi"
MergedTypeObjectStaticWitnessTable.__module__ = "cyc.interface_abi"
MergedTypeObjectConstructorTable.__module__ = "cyc.interface_abi"
SkippedTypeObjectConstructorEntry.__module__ = "cyc.interface_abi"
InterfaceAbiManifestCollection.__module__ = "cyc.interface_abi"
