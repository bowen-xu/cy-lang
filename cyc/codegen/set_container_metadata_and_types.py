"""Bind set callable metadata and select the set element LLVM layout."""

from __future__ import annotations

from typing import Protocol

from cyc.codegen.container_runtime_contracts import ContainerIRValueLike
from cyc.codegen.set_container_contracts import (
    SetContainerElementTypeMetadata,
    SetContainerMetadata,
    bind_set_element_variable_metadata,
    bind_set_variable_metadata,
    required_element_type,
    set_element_storage_abi,
)
from cyc.codegen.set_container_host import SetContainerHost
from cyc.hir.nodes import HirArrayType, HirFuncType, HirTupleType, HirType
from cyc.mir.callable_storage_abi import CallableStorageAbi
from cyc.mir.ir import MirVar

__all__: list[str] = ["SetContainerMetadataAndTypesMixin"]


class _SetElementTypeHost(Protocol):
    """Declare type-mapping capabilities required for set element layout selection."""

    def _callable_metadata_uses_clean_abi(
        self,
        *,
        callable_abi: str | None = None,
        callable_storage_abi: CallableStorageAbi | None = None,
    ) -> bool: ...
    def _llvm_clean_callable_type(self, hir_type: HirFuncType) -> object: ...
    def _llvm_tuple_type_for_abi(
        self,
        hir_type: HirTupleType,
        *,
        callable_storage_abi: CallableStorageAbi | None = None,
        elem_callable_abis: tuple[str | None, ...] | None = None,
        elem_tuple_elem_callable_abis: tuple[
            tuple[str | None, ...] | None, ...
        ]
        | None = None,
    ) -> object: ...
    def _llvm_type_for_callable_storage_abi(
        self,
        hir_type: HirType,
        callable_storage_abi: CallableStorageAbi | None,
    ) -> object: ...
    def _llvm_type(self, hir_type: HirType | None) -> object: ...


class SetContainerMetadataAndTypesMixin:
    """Maintain set MIR metadata and element backend type selection."""

    def _bind_set_element_metadata_from_meta(
        self: _SetElementTypeHost,
        var: MirVar,
        metadata: SetContainerMetadata,
        element_storage_abi: CallableStorageAbi | None,
    ) -> None:
        """Bind set element callable ABI metadata to a MIR value."""

        bind_set_element_variable_metadata(var, metadata, element_storage_abi)

    def _bind_set_metadata_from_meta(
        self: SetContainerHost,
        var: MirVar,
        metadata: SetContainerMetadata,
    ) -> None:
        """Bind set-level callable ABI metadata to an MIR value."""

        bind_set_variable_metadata(var, metadata)

    def _llvm_set_elem_type(
        self: SetContainerHost,
        hir_type: HirType,
        *,
        callable_storage_abi: CallableStorageAbi | None = None,
        clean_callable: bool = False,
        tuple_elem_callable_abis: tuple[str | None, ...] | None = None,
        tuple_elem_tuple_elem_callable_abis: tuple[tuple[str | None, ...] | None, ...]
        | None = None,
    ) -> object:
        """Return the set element LLVM type from the HIR type and recursive callable ABI."""

        if isinstance(hir_type, HirFuncType) and (
            clean_callable
            or self._callable_metadata_uses_clean_abi(
                callable_storage_abi=callable_storage_abi
            )
        ):
            return self._llvm_clean_callable_type(hir_type)
        if isinstance(hir_type, HirTupleType) and (
            tuple_elem_callable_abis is not None
            or tuple_elem_tuple_elem_callable_abis is not None
            or (
                callable_storage_abi is not None
                and callable_storage_abi.kind == "tuple"
            )
        ):
            tuple_storage_abi = (
                callable_storage_abi
                if callable_storage_abi is not None
                and callable_storage_abi.kind == "tuple"
                else None
            )
            return self._llvm_tuple_type_for_abi(
                hir_type,
                callable_storage_abi=tuple_storage_abi,
                elem_callable_abis=tuple_elem_callable_abis,
                elem_tuple_elem_callable_abis=tuple_elem_tuple_elem_callable_abis,
            )
        if (
            isinstance(hir_type, HirArrayType)
            and callable_storage_abi is not None
            and callable_storage_abi.kind == "array"
        ):
            return self._llvm_type_for_callable_storage_abi(
                hir_type,
                callable_storage_abi,
            )
        return self._llvm_type(hir_type)

    def _set_element_type_metadata(
        self: SetContainerHost,
        metadata: SetContainerMetadata,
    ) -> SetContainerElementTypeMetadata:
        """Return the fixed metadata required for set element layout."""

        return SetContainerElementTypeMetadata(
            callable_storage_abi=set_element_storage_abi(metadata),
            clean_callable=metadata.get("elem_callable_abi") == "clean",
            tuple_elem_callable_abis=metadata.get("elem_tuple_elem_callable_abis"),
            tuple_elem_tuple_elem_callable_abis=metadata.get(
                "elem_tuple_elem_tuple_elem_callable_abis"
            ),
        )

    def _llvm_set_elem_type_from_meta(
        self: SetContainerHost,
        metadata: SetContainerMetadata,
    ) -> object:
        """Generate the element LLVM type from set MIR metadata."""

        return self._llvm_set_elem_type(
            required_element_type(metadata),
            **self._set_element_type_metadata(metadata),
        )

    def _emit_set_add(
        self: SetContainerHost,
        set_pointer: ContainerIRValueLike,
        value: ContainerIRValueLike,
        element_type: object,
    ) -> None:
        """Insert an element that has undergone boundary retain into the set."""

        value_pointer = self._emit_temp_ptr(value, element_type, "set_add_value")
        function = self._get_global("cy_set_add")
        _ = self._call(function, [set_pointer, value_pointer])
