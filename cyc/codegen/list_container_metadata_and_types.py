"""Bind list callable metadata and select the list/array LLVM layout."""

from __future__ import annotations

from typing import Protocol, cast

from cyc.codegen.container_runtime_contracts import ContainerIRValueLike
from cyc.codegen.list_container_contracts import (
    ListContainerElementTypeMetadata,
    ListContainerMetadata,
    bind_list_element_variable_metadata,
    bind_list_variable_metadata,
    list_container_instruction_metadata,
    list_element_storage_abi,
    mir_var_operand_value,
    required_destination,
    required_element_type,
    required_lhs,
)
from cyc.codegen.list_container_host import ListContainerHost
from cyc.hir.nodes import HirArrayType, HirType
from cyc.mir.callable_storage_abi import CallableStorageAbi
from cyc.mir.ir import MirInstr, MirOperand, MirVar

__all__: list[str] = ["ListContainerMetadataAndTypesMixin"]


class _ListElementTypeHost(Protocol):
    """Declare the shared container mapper required for list element layout selection."""

    def _llvm_container_storage_type(
        self,
        hir_type: HirType,
        *,
        callable_storage_abi: CallableStorageAbi | None = None,
        clean_callable: bool = False,
        ref_inner_callable_abi: str | None = None,
        tuple_elem_callable_abis: tuple[str | None, ...] | None = None,
        tuple_elem_tuple_elem_callable_abis: tuple[
            tuple[str | None, ...] | None, ...
        ]
        | None = None,
    ) -> object: ...


class ListContainerMetadataAndTypesMixin:
    """Maintain list MIR metadata and list/array backend type selection."""

    def _emit_array_copy(self: ListContainerHost, instr: MirInstr) -> None:
        """Copy an owned array value according to MIR metadata."""

        meta = list_container_instruction_metadata(instr)
        lhs = required_lhs(instr)
        dest = required_destination(instr)
        source = self._get_operand(lhs)
        array_type = meta.get("type") or cast(object, dest.type)
        if not isinstance(array_type, HirArrayType):
            _ = self._bind_mir_var(dest, source)
            return
        copied = self._retain_array_for_value_boundary(
            source,
            array_type,
            mir_var_operand_value(lhs),
            callable_storage_abi=meta.get("callable_storage_abi"),
        )
        _ = self._bind_mir_var(dest, copied)

    def _bind_list_metadata_from_meta(
        self: _ListElementTypeHost,
        var: MirVar,
        meta: ListContainerMetadata,
    ) -> None:
        """Bind list-level callable ABI metadata to a MIR value."""

        bind_list_variable_metadata(var, meta)

    def _bind_list_element_metadata_from_meta(
        self: ListContainerHost,
        var: MirVar,
        meta: ListContainerMetadata,
    ) -> None:
        """Bind list element callable ABI metadata to a MIR value."""

        bind_list_element_variable_metadata(var, meta)

    def _slice_flag_i1(
        self: ListContainerHost,
        value: bool | MirVar | None,
        name: str,
    ) -> ContainerIRValueLike:
        """Normalize a slice flag to i1."""

        if isinstance(value, bool):
            return self._const_i1(value)
        flag = self._get_operand(MirOperand(kind="var", value=value))
        if flag.type == self._int1:
            return flag
        return self._icmp_unsigned("!=", flag, self._const(flag.type, 0), name=name)

    def _slice_flag_i64(
        self: ListContainerHost,
        value: bool | MirVar | None,
        name: str,
    ) -> ContainerIRValueLike:
        """Normalize a slice flag to i64 for runtime use."""

        flag = self._slice_flag_i1(value, name)
        return self._zext(flag, self._int64, name=f"{name}_i64")

    def _emit_list_append(
        self: ListContainerHost,
        list_ptr: ContainerIRValueLike,
        value: ContainerIRValueLike,
        elem_type: object,
    ) -> None:
        """Invoke runtime append with the element pointer erased by its LLVM type."""

        erased = self._emit_temp_ptr(value, elem_type, "list_append_elem")
        fn = self._get_global("cy_list_append")
        _ = self._call(fn, [list_ptr, erased])

    def _llvm_list_elem_type(
        self: ListContainerHost,
        hir_type: HirType,
        *,
        callable_storage_abi: CallableStorageAbi | None = None,
        clean_callable: bool = False,
        ref_inner_callable_abi: str | None = None,
        tuple_elem_callable_abis: tuple[str | None, ...] | None = None,
        tuple_elem_tuple_elem_callable_abis: tuple[tuple[str | None, ...] | None, ...]
        | None = None,
    ) -> object:
        return self._llvm_container_storage_type(
            hir_type,
            callable_storage_abi=callable_storage_abi,
            clean_callable=clean_callable,
            ref_inner_callable_abi=ref_inner_callable_abi,
            tuple_elem_callable_abis=tuple_elem_callable_abis,
            tuple_elem_tuple_elem_callable_abis=tuple_elem_tuple_elem_callable_abis,
        )

    def _list_element_type_metadata(
        self: ListContainerHost,
        meta: ListContainerMetadata,
    ) -> ListContainerElementTypeMetadata:
        """Return the fixed metadata required for list element layout."""

        return ListContainerElementTypeMetadata(
            callable_storage_abi=list_element_storage_abi(
                meta.get("callable_storage_abi")
            ),
            clean_callable=meta.get("elem_callable_abi") == "clean",
            ref_inner_callable_abi=meta.get("elem_ref_inner_callable_abi"),
            tuple_elem_callable_abis=meta.get("elem_tuple_elem_callable_abis"),
            tuple_elem_tuple_elem_callable_abis=meta.get(
                "elem_tuple_elem_tuple_elem_callable_abis"
            ),
        )

    def _llvm_list_elem_type_from_meta(
        self: ListContainerHost,
        meta: ListContainerMetadata,
    ) -> object:
        """Generate the element LLVM type from list MIR metadata."""

        return self._llvm_list_elem_type(
            required_element_type(meta),
            **self._list_element_type_metadata(meta),
        )
