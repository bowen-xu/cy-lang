"""Bind dict callable metadata and select the dict value LLVM layout."""

from __future__ import annotations

from cyc.codegen.dict_container_contracts import (
    DictContainerMetadata,
    DictValueTypeMetadata,
    bind_dict_value_variable_metadata,
    bind_dict_variable_metadata,
    dict_value_storage_abi,
    required_value_type,
)
from cyc.codegen.dict_container_host import DictContainerHost
from cyc.hir.nodes import HirType
from cyc.mir.callable_storage_abi import CallableStorageAbi
from cyc.mir.ir import MirVar

__all__: list[str] = ["DictContainerMetadataAndTypesMixin"]

type _NestedCallableAbis = tuple[tuple[str | None, ...] | None, ...]


class DictContainerMetadataAndTypesMixin:
    """Maintain dict MIR metadata and value backend type selection."""

    def _bind_dict_value_metadata_from_meta(
        self: DictContainerHost,
        var: MirVar,
        metadata: DictContainerMetadata,
    ) -> None:
        """Bind dict value callable ABI metadata to a MIR value."""

        bind_dict_value_variable_metadata(var, metadata)

    def _bind_dict_metadata_from_meta(
        self: DictContainerHost,
        var: MirVar,
        metadata: DictContainerMetadata,
    ) -> None:
        """Bind dict-level callable ABI metadata to a MIR value."""

        bind_dict_variable_metadata(var, metadata)

    def _llvm_dict_value_type(
        self: DictContainerHost,
        hir_type: HirType,
        *,
        callable_storage_abi: CallableStorageAbi | None = None,
        clean_callable: bool = False,
        ref_inner_callable_abi: str | None = None,
        tuple_elem_callable_abis: tuple[str | None, ...] | None = None,
        tuple_elem_tuple_elem_callable_abis: _NestedCallableAbis | None = None,
    ) -> object:
        """Return the dict value LLVM type from the HIR type and recursive callable ABI."""

        return self._llvm_container_storage_type(
            hir_type,
            callable_storage_abi=callable_storage_abi,
            clean_callable=clean_callable,
            ref_inner_callable_abi=ref_inner_callable_abi,
            tuple_elem_callable_abis=tuple_elem_callable_abis,
            tuple_elem_tuple_elem_callable_abis=tuple_elem_tuple_elem_callable_abis,
        )

    def _dict_value_type_metadata(
        self: DictContainerHost,
        metadata: DictContainerMetadata,
    ) -> DictValueTypeMetadata:
        """Return the fixed metadata required for the dict value layout."""

        return DictValueTypeMetadata(
            callable_storage_abi=dict_value_storage_abi(metadata),
            clean_callable=metadata.get("value_callable_abi") == "clean",
            ref_inner_callable_abi=metadata.get("value_ref_inner_callable_abi"),
            tuple_elem_callable_abis=metadata.get("value_tuple_elem_callable_abis"),
            tuple_elem_tuple_elem_callable_abis=metadata.get(
                "value_tuple_elem_tuple_elem_callable_abis"
            ),
        )

    def _llvm_dict_value_type_from_meta(
        self: DictContainerHost,
        metadata: DictContainerMetadata,
    ) -> object:
        """Generate the value LLVM type from dict MIR metadata."""

        return self._llvm_dict_value_type(
            required_value_type(metadata),
            **self._dict_value_type_metadata(metadata),
        )
