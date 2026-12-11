"""Declare static host capabilities consumed by set container fragments."""

from typing import ClassVar, Protocol

from cyc.codegen.container_runtime_contracts import (
    ContainerIRFunctionLike,
    ContainerIRValueLike,
)
from cyc.codegen.container_runtime_host import ContainerRuntimeHost
from cyc.codegen.set_container_contracts import (
    SetContainerElementTypeMetadata,
    SetContainerMetadata,
)
from cyc.hir.nodes import HirSetType, HirType
from cyc.mir.callable_storage_abi import CallableStorageAbi
from cyc.mir.ir import MirInstr, MirOperand, MirVar, Opcode

__all__: list[str] = ["SetContainerHost"]

type _NestedCallableAbis = tuple[tuple[str | None, ...] | None, ...]

class SetContainerHost(ContainerRuntimeHost, Protocol):
    """Declare provider and lifecycle capabilities consumed by fragments from composite codegen."""

    _SET_CONTAINER_OPS: ClassVar[set[Opcode]]
    _int64: object

    def _get_operand(self, operand: MirOperand) -> ContainerIRValueLike: ...
    def _get_global(
        self,
        name: str,
        module: object | None = None,
    ) -> ContainerIRFunctionLike: ...
    def _bind_mir_var(self, variable: MirVar, value: object) -> object: ...
    def _bind_set_metadata_from_meta(
        self,
        var: MirVar,
        metadata: SetContainerMetadata,
    ) -> None: ...
    def _bind_set_element_metadata_from_meta(
        self,
        var: MirVar,
        metadata: SetContainerMetadata,
        element_storage_abi: CallableStorageAbi | None,
    ) -> None: ...
    def _llvm_set_elem_type(
        self,
        hir_type: HirType,
        *,
        callable_storage_abi: CallableStorageAbi | None = None,
        clean_callable: bool = False,
        tuple_elem_callable_abis: tuple[str | None, ...] | None = None,
        tuple_elem_tuple_elem_callable_abis: _NestedCallableAbis | None = None,
    ) -> object: ...
    def _set_element_type_metadata(
        self,
        metadata: SetContainerMetadata,
    ) -> SetContainerElementTypeMetadata: ...
    def _llvm_set_elem_type_from_meta(
        self,
        metadata: SetContainerMetadata,
    ) -> object: ...
    def _emit_set_add(
        self,
        set_pointer: ContainerIRValueLike,
        value: ContainerIRValueLike,
        element_type: object,
    ) -> None: ...
    def _emit_set_container_instr(
        self,
        instr: MirInstr,
        metadata: SetContainerMetadata,
    ) -> bool: ...
    def _emit_set_new(
        self, instr: MirInstr, metadata: SetContainerMetadata
    ) -> None: ...
    def _emit_set_copy(
        self, instr: MirInstr, metadata: SetContainerMetadata
    ) -> None: ...
    def _emit_set_add_instruction(
        self, instr: MirInstr, metadata: SetContainerMetadata
    ) -> None: ...
    def _emit_set_element_address(
        self, instr: MirInstr, metadata: SetContainerMetadata
    ) -> None: ...
    def _emit_set_membership_mutation(
        self, instr: MirInstr, metadata: SetContainerMetadata
    ) -> None: ...
    def _retain_set_for_value_boundary(
        self,
        set_pointer: ContainerIRValueLike,
        set_type: HirSetType,
        source_var: MirVar | None = None,
        *,
        callable_storage_abi: CallableStorageAbi | None = None,
        elem_callable_abi: str | None = None,
        elem_list_elem_callable_abi: str | None = None,
        elem_tuple_elem_callable_abis: tuple[str | None, ...] | None = None,
        elem_tuple_elem_list_elem_callable_abis: tuple[str | None, ...] | None = None,
        elem_tuple_elem_tuple_elem_callable_abis: _NestedCallableAbis | None = None,
        elem_tuple_elem_dict_value_callable_abis: tuple[str | None, ...] | None = None,
        elem_dict_value_callable_abi: str | None = None,
        elem_dict_value_list_elem_callable_abi: str | None = None,
        elem_dict_value_tuple_elem_callable_abis: tuple[str | None, ...] | None = None,
        elem_dict_value_tuple_elem_list_elem_callable_abis: tuple[str | None, ...]
        | None = None,
        elem_dict_value_tuple_elem_tuple_elem_callable_abis: _NestedCallableAbis
        | None = None,
        elem_dict_value_tuple_elem_dict_value_callable_abis: tuple[str | None, ...]
        | None = None,
    ) -> ContainerIRValueLike: ...
    def _retain_element_for_set(
        self,
        value: ContainerIRValueLike,
        value_var: MirVar | None,
        metadata: SetContainerMetadata,
    ) -> ContainerIRValueLike: ...
    def _emit_set_copy_value(
        self,
        set_pointer: ContainerIRValueLike,
        set_type: HirSetType,
        name: str,
        *,
        callable_storage_abi: CallableStorageAbi | None = None,
        elem_callable_abi: str | None = None,
        elem_list_elem_callable_abi: str | None = None,
        elem_tuple_elem_callable_abis: tuple[str | None, ...] | None = None,
        elem_tuple_elem_list_elem_callable_abis: tuple[str | None, ...] | None = None,
        elem_tuple_elem_tuple_elem_callable_abis: _NestedCallableAbis | None = None,
        elem_tuple_elem_dict_value_callable_abis: tuple[str | None, ...] | None = None,
        elem_dict_value_callable_abi: str | None = None,
        elem_dict_value_list_elem_callable_abi: str | None = None,
        elem_dict_value_tuple_elem_callable_abis: tuple[str | None, ...] | None = None,
        elem_dict_value_tuple_elem_list_elem_callable_abis: tuple[str | None, ...]
        | None = None,
        elem_dict_value_tuple_elem_tuple_elem_callable_abis: _NestedCallableAbis
        | None = None,
        elem_dict_value_tuple_elem_dict_value_callable_abis: tuple[str | None, ...]
        | None = None,
    ) -> ContainerIRValueLike: ...
    def _retain_value_for_container_boundary(
        self,
        value: ContainerIRValueLike,
        hir_type: HirType,
        source_var: MirVar | None = None,
        *,
        callable_storage_abi: CallableStorageAbi | None = None,
        clean_callable: bool = False,
        list_elem_callable_abi: str | None = None,
        tuple_elem_callable_abis: tuple[str | None, ...] | None = None,
        tuple_elem_list_elem_callable_abis: tuple[str | None, ...] | None = None,
        tuple_elem_tuple_elem_callable_abis: _NestedCallableAbis | None = None,
        tuple_elem_dict_value_callable_abis: tuple[str | None, ...] | None = None,
        dict_value_callable_abi: str | None = None,
        dict_value_list_elem_callable_abi: str | None = None,
        dict_value_tuple_elem_callable_abis: tuple[str | None, ...] | None = None,
        dict_value_tuple_elem_list_elem_callable_abis: tuple[str | None, ...]
        | None = None,
        dict_value_tuple_elem_tuple_elem_callable_abis: _NestedCallableAbis
        | None = None,
        dict_value_tuple_elem_dict_value_callable_abis: tuple[str | None, ...]
        | None = None,
    ) -> ContainerIRValueLike: ...
