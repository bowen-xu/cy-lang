"""提供 interface ABI 收集与链接期物化的稳定 facade。"""

from __future__ import annotations

from cyc.interface_abi_collection import (
    collect_interface_abi_manifests as _collect_interface_abi_manifests,
)
from cyc.interface_abi_contract import (
    InterfaceAbiManifestCollection,
    InterfaceAbiModuleManifest,
    MergedTypeObjectConstructorEntry,
    MergedTypeObjectConstructorTable,
    MergedTypeObjectResultLayout,
    MergedTypeObjectStaticWitnessTable,
    MergedVrefWitnessDescriptor,
    SkippedTypeObjectConstructorEntry,
    TypeObjectConstructorEntry,
    TypeObjectDispatchTableDescriptor,
    TypeObjectResultLayoutDescriptor,
    TypeObjectStaticWitnessEntry,
    VrefWitnessDescriptor,
)
from cyc.interface_abi_dispatch_materialization import (
    materialize_linked_type_object_constructor_tables as _materialize_constructor_tables,
)
from cyc.interface_abi_dispatch_materialization import (
    materialize_linked_type_object_static_tables as _materialize_linked_type_object_static_tables,
)
from cyc.interface_abi_dispatch_materialization import (
    materialize_linked_vref_witness_lookup_index as _materialize_linked_vref_witness_lookup_index,
)
from cyc.interface_abi_manifest_parsing import (
    parse_interface_abi_manifests as _parse_interface_abi_manifests,
)
from cyc.interface_abi_result_layout_materialization import (
    materialize_linked_type_object_result_layout_index as _materialize_result_layout_index,
)
from cyc.interface_abi_result_layout_materialization import (
    skipped_linked_type_object_constructor_entries as _skipped_constructor_entries,
)

__all__: list[str] = [
    "InterfaceAbiManifestCollection",
    "InterfaceAbiModuleManifest",
    "MergedTypeObjectConstructorEntry",
    "MergedTypeObjectConstructorTable",
    "MergedTypeObjectResultLayout",
    "MergedTypeObjectStaticWitnessTable",
    "MergedVrefWitnessDescriptor",
    "SkippedTypeObjectConstructorEntry",
    "TypeObjectConstructorEntry",
    "TypeObjectDispatchTableDescriptor",
    "TypeObjectResultLayoutDescriptor",
    "TypeObjectStaticWitnessEntry",
    "VrefWitnessDescriptor",
    "collect_interface_abi_manifests",
    "materialize_linked_type_object_constructor_tables",
    "materialize_linked_type_object_result_layout_index",
    "materialize_linked_type_object_static_tables",
    "materialize_linked_vref_witness_lookup_index",
    "parse_interface_abi_manifests",
    "skipped_linked_type_object_constructor_entries",
]


def collect_interface_abi_manifests(
    ir_modules: list[str] | tuple[str, ...],
) -> InterfaceAbiManifestCollection:
    """收集并合并一个或多个 LLVM IR 模块中的 interface ABI。

    Args:
        ir_modules: 按链接输入顺序提供的 LLVM IR 文本。

    Returns:
        已解析、验证并合并的 interface ABI 视图。
    """

    return _collect_interface_abi_manifests(ir_modules)


def materialize_linked_type_object_static_tables(
    main_ir: str,
    *,
    main_collection: InterfaceAbiManifestCollection,
    linkable_collection: InterfaceAbiManifestCollection,
) -> str:
    """在主模块中物化链接后的 static witness table。

    Args:
        main_ir: 待改写的主模块 LLVM IR。
        main_collection: 主模块自身的 interface ABI 视图。
        linkable_collection: 可链接模块的合并 interface ABI 视图。

    Returns:
        已改写 static witness table 的 LLVM IR。
    """

    return _materialize_linked_type_object_static_tables(
        main_ir,
        main_collection=main_collection,
        linkable_collection=linkable_collection,
    )


def materialize_linked_vref_witness_lookup_index(
    main_ir: str,
    *,
    main_collection: InterfaceAbiManifestCollection,
    linkable_collection: InterfaceAbiManifestCollection,
) -> str:
    """在主模块中物化链接后的 vref witness lookup index。

    Args:
        main_ir: 待改写的主模块 LLVM IR。
        main_collection: 主模块自身的 interface ABI 视图。
        linkable_collection: 可链接模块的合并 interface ABI 视图。

    Returns:
        已改写 vref witness lookup index 的 LLVM IR。
    """

    return _materialize_linked_vref_witness_lookup_index(
        main_ir,
        main_collection=main_collection,
        linkable_collection=linkable_collection,
    )


def materialize_linked_type_object_constructor_tables(
    main_ir: str,
    *,
    main_collection: InterfaceAbiManifestCollection,
    linkable_collection: InterfaceAbiManifestCollection,
) -> str:
    """在主模块中物化链接后的 constructor witness table。

    Args:
        main_ir: 待改写的主模块 LLVM IR。
        main_collection: 主模块自身的 interface ABI 视图。
        linkable_collection: 可链接模块的合并 interface ABI 视图。

    Returns:
        已改写 constructor witness table 的 LLVM IR。
    """

    return _materialize_constructor_tables(
        main_ir,
        main_collection=main_collection,
        linkable_collection=linkable_collection,
    )


def materialize_linked_type_object_result_layout_index(
    main_ir: str,
    *,
    main_collection: InterfaceAbiManifestCollection,
    linkable_collection: InterfaceAbiManifestCollection,
    dependency_drop_exports: dict[tuple[int, str], tuple[str, ...]] | None = None,
) -> str:
    """在主模块中物化链接后的 result layout index。

    Args:
        main_ir: 待改写的主模块 LLVM IR。
        main_collection: 主模块自身的 interface ABI 视图。
        linkable_collection: 可链接模块的合并 interface ABI 视图。
        dependency_drop_exports: 按 actual type 和原始符号索引的 provider 符号。

    Returns:
        已改写 result layout index 的 LLVM IR。
    """

    return _materialize_result_layout_index(
        main_ir,
        main_collection=main_collection,
        linkable_collection=linkable_collection,
        dependency_drop_exports=dependency_drop_exports,
    )


def skipped_linked_type_object_constructor_entries(
    *,
    main_collection: InterfaceAbiManifestCollection,
    linkable_collection: InterfaceAbiManifestCollection,
) -> tuple[SkippedTypeObjectConstructorEntry, ...]:
    """查询因 UR-004 固定结果 variant 而不能物化的 constructor entry。

    Args:
        main_collection: 主模块自身的 interface ABI 视图。
        linkable_collection: 可链接模块的合并 interface ABI 视图。

    Returns:
        稳定排序的受控跳过记录。
    """

    return _skipped_constructor_entries(
        main_collection=main_collection,
        linkable_collection=linkable_collection,
    )


def parse_interface_abi_manifests(
    ir: str,
) -> tuple[InterfaceAbiModuleManifest, ...]:
    """解析 LLVM IR 中的模块 interface ABI manifest。

    Args:
        ir: LLVM IR 文本。

    Returns:
        按出现顺序解析得到的 manifest。
    """

    return _parse_interface_abi_manifests(ir)
