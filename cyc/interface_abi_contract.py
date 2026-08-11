"""定义 interface ABI 收集与物化阶段共享的权威数据模型。"""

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
    """描述单个模块公开的 interface ABI 索引。"""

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
    """描述一个 vref witness table 的 ABI header 与指针来源。"""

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
    """描述 type-object dispatch table 的稳定 ABI header。"""

    symbol: str
    abi_version: int
    target_key_hash: int
    member_key_hash: int
    entry_count: int
    entries_symbol: str | None


@dataclass(frozen=True, slots=True)
class TypeObjectStaticWitnessEntry:
    """描述静态 witness dispatch entry。"""

    table_symbol: str
    actual_type_id: int
    function_symbol: str | None
    function_pointer_ir: str | None = None


@dataclass(frozen=True, slots=True)
class TypeObjectConstructorEntry:
    """描述 type-object constructor dispatch entry。"""

    table_symbol: str
    actual_type_id: int
    result_index: int
    boxed_constructor_helper_symbol: str | None
    boxed_constructor_helper_pointer_ir: str | None = None


@dataclass(frozen=True, slots=True)
class TypeObjectResultLayoutDescriptor:
    """描述 type-object constructor 结果的存储 ABI。"""

    symbol: str
    abi_version: int
    actual_type_id: int
    size: int
    align: int
    drop_helper_symbol: str | None


@dataclass(frozen=True, slots=True)
class MergedTypeObjectResultLayout:
    """表示按 actual type 合并后的 result layout。"""

    actual_type_id: int
    size: int
    align: int
    drop_helper_symbol: str | None
    symbols: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class MergedVrefWitnessDescriptor:
    """表示按 target/actual type 合并后的 vref witness。"""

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
    """表示合并后的 constructor entry 与全部兼容 result index。"""

    actual_type_id: int
    boxed_constructor_helper_symbol: str | None
    result_indices: tuple[int, ...]


@dataclass(frozen=True, slots=True)
class MergedTypeObjectStaticWitnessTable:
    """表示一个合并后的 static witness table。"""

    target_key_hash: int
    member_key_hash: int
    table_symbols: tuple[str, ...]
    entries: tuple[TypeObjectStaticWitnessEntry, ...]


@dataclass(frozen=True, slots=True)
class MergedTypeObjectConstructorTable:
    """表示一个合并后的 constructor dispatch table。"""

    target_key_hash: int
    table_symbols: tuple[str, ...]
    entries: tuple[MergedTypeObjectConstructorEntry, ...]


@dataclass(frozen=True, slots=True)
class SkippedTypeObjectConstructorEntry:
    """记录因 UR-004 固定结果 variant 而无法物化的 constructor entry。"""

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
    """保存跨模块收集、解析和合并后的完整 interface ABI 视图。"""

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
        """返回收集视图中的 vref descriptor 数量。"""

        return (
            len(self.vref_descriptors)
            if self.vref_descriptors
            else sum(manifest.vref_count for manifest in self.manifests)
        )

    @property
    def static_count(self) -> int:
        """返回收集视图中的 static table 数量。"""

        return (
            len(self.static_tables)
            if self.static_tables
            else sum(manifest.static_count for manifest in self.manifests)
        )

    @property
    def constructor_count(self) -> int:
        """返回收集视图中的 constructor table 数量。"""

        return (
            len(self.constructor_tables)
            if self.constructor_tables
            else sum(manifest.constructor_count for manifest in self.manifests)
        )


@dataclass(slots=True)
class StaticDispatchMergeGroup:
    """维护一个 static dispatch ABI key 的合并状态。"""

    table_symbols: list[str] = field(default_factory=list)
    entries_by_actual_type: dict[int, TypeObjectStaticWitnessEntry] = field(
        default_factory=dict
    )


@dataclass(slots=True)
class ConstructorDispatchMergeEntry:
    """维护单个 actual type constructor entry 的可变合并状态。"""

    actual_type_id: int
    helper_symbol: str | None
    result_indices: set[int] = field(default_factory=set)


@dataclass(slots=True)
class ConstructorDispatchMergeGroup:
    """维护一个 constructor target ABI key 的合并状态。"""

    table_symbols: list[str] = field(default_factory=list)
    entries_by_actual_type: dict[int, ConstructorDispatchMergeEntry] = field(
        default_factory=dict
    )


@dataclass(slots=True)
class ResultLayoutMergeGroup:
    """维护单个 actual type result layout 的合并状态。"""

    actual_type_id: int
    size: int
    align: int
    drop_helper_symbol: str | None
    symbols: set[str] = field(default_factory=set)


@dataclass(slots=True)
class VrefWitnessMergeGroup:
    """维护一个 vref target/actual ABI key 的合并状态。"""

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
    """集中拥有一次 manifest collection 的 descriptor merge 状态。"""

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


# 这些 facade 数据模型原先直接定义在 cyc.interface_abi。
# 保留限定名可继续读取旧 pickle。
# contract 仍是实现模块间唯一的权威类型来源。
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
