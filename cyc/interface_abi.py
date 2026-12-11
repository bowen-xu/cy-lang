"""Provides a stable facade for interface ABI collection and link-time materialization."""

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
    """Collects and merges interface ABIs from one or more LLVM IR modules.

    Args:
        ir_modules: LLVM IR text provided in link-input order.

    Returns:
        Parsed, validated, and merged interface ABI view.
    """

    return _collect_interface_abi_manifests(ir_modules)


def materialize_linked_type_object_static_tables(
    main_ir: str,
    *,
    main_collection: InterfaceAbiManifestCollection,
    linkable_collection: InterfaceAbiManifestCollection,
) -> str:
    """Materializes linked static witness tables in the main module.

    Args:
        main_ir: Main module LLVM IR to rewrite.
        main_collection: Interface ABI view of the main module itself.
        linkable_collection: Merged interface ABI view of linkable modules.

    Returns:
        LLVM IR with rewritten static witness tables.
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
    """Materializes the linked vref witness lookup index in the main module.

    Args:
        main_ir: Main module LLVM IR to rewrite.
        main_collection: Interface ABI view of the main module itself.
        linkable_collection: Merged interface ABI view of linkable modules.

    Returns:
        LLVM IR with rewritten vref witness lookup index.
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
    """Materializes linked constructor witness tables in the main module.

    Args:
        main_ir: Main module LLVM IR to rewrite.
        main_collection: Interface ABI view of the main module itself.
        linkable_collection: Merged interface ABI view of linkable modules.

    Returns:
        LLVM IR with rewritten constructor witness tables.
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
    """Materializes the linked result layout index in the main module.

    Args:
        main_ir: Main module LLVM IR to rewrite.
        main_collection: Interface ABI view of the main module itself.
        linkable_collection: Merged interface ABI view of linkable modules.
        dependency_drop_exports: Provider symbols indexed by actual type and original symbol.

    Returns:
        LLVM IR with rewritten result layout index.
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
    """Queries constructor entries that cannot be materialized due to UR-004 fixed result variants.

    Args:
        main_collection: Interface ABI view of the main module itself.
        linkable_collection: Merged interface ABI view of linkable modules.

    Returns:
        Stably sorted controlled-skip records.
    """

    return _skipped_constructor_entries(
        main_collection=main_collection,
        linkable_collection=linkable_collection,
    )


def parse_interface_abi_manifests(
    ir: str,
) -> tuple[InterfaceAbiModuleManifest, ...]:
    """Parses module interface ABI manifests from LLVM IR.

    Args:
        ir: LLVM IR text.

    Returns:
        Parsed manifests in order of appearance.
    """

    return _parse_interface_abi_manifests(ir)
