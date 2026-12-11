"""Declare static host capabilities consumed by dict container fragments."""

from typing import ClassVar, Protocol

from cyc.codegen.container_runtime_contracts import (
    ContainerIRFunctionLike,
    ContainerIRValueLike,
)
from cyc.codegen.container_runtime_host import ContainerRuntimeHost
from cyc.codegen.dict_container_contracts import (
    DictContainerMetadata,
    DictValueTypeMetadata,
)
from cyc.hir.nodes import HirDictType, HirType
from cyc.mir.callable_storage_abi import CallableStorageAbi
from cyc.mir.ir import MirInstr, MirOperand, MirVar, Opcode

__all__: list[str] = ["DictContainerHost"]

type _NestedCallableAbis = tuple[tuple[str | None, ...] | None, ...]

class DictContainerHost(ContainerRuntimeHost, Protocol):
    """Declare provider and lifecycle capabilities consumed by fragments from composite codegen."""

    _DICT_CONTAINER_OPS: ClassVar[set[Opcode]]
    _int64: object

    def _get_operand(self, operand: MirOperand) -> ContainerIRValueLike: ...
    def _get_global(
        self,
        name: str,
        module: object | None = None,
    ) -> ContainerIRFunctionLike: ...
    def _bind_mir_var(self, variable: MirVar, value: object) -> object: ...
    def _bind_dict_metadata_from_meta(
        self,
        var: MirVar,
        metadata: DictContainerMetadata,
    ) -> None: ...
    def _bind_dict_value_metadata_from_meta(
        self,
        var: MirVar,
        metadata: DictContainerMetadata,
    ) -> None: ...
    def _llvm_dict_value_type(
        self,
        hir_type: HirType,
        *,
        callable_storage_abi: CallableStorageAbi | None = None,
        clean_callable: bool = False,
        ref_inner_callable_abi: str | None = None,
        tuple_elem_callable_abis: tuple[str | None, ...] | None = None,
        tuple_elem_tuple_elem_callable_abis: _NestedCallableAbis | None = None,
    ) -> object: ...
    def _dict_value_type_metadata(
        self,
        metadata: DictContainerMetadata,
    ) -> DictValueTypeMetadata: ...
    def _llvm_dict_value_type_from_meta(
        self,
        metadata: DictContainerMetadata,
    ) -> object: ...
    def _emit_dict_set(
        self,
        dict_pointer: ContainerIRValueLike,
        key: ContainerIRValueLike,
        value: ContainerIRValueLike,
        key_type: object,
        value_type: object,
    ) -> None: ...
    def _emit_dict_set_with_key_ptr(
        self,
        dict_pointer: ContainerIRValueLike,
        key_pointer: ContainerIRValueLike,
        value: ContainerIRValueLike,
        value_type: object,
    ) -> None: ...
    def _emit_dict_container_instr(
        self,
        instr: MirInstr,
        metadata: DictContainerMetadata,
    ) -> bool: ...
    def _emit_dict_new(
        self,
        instr: MirInstr,
        metadata: DictContainerMetadata,
    ) -> None: ...
    def _emit_dict_copy_instruction(
        self,
        instr: MirInstr,
        metadata: DictContainerMetadata,
    ) -> None: ...
    def _emit_dict_set_instruction(
        self,
        instr: MirInstr,
        metadata: DictContainerMetadata,
    ) -> None: ...
    def _emit_dict_lookup_address(
        self,
        instr: MirInstr,
        metadata: DictContainerMetadata,
    ) -> None: ...
    def _emit_dict_index_address(
        self,
        instr: MirInstr,
        metadata: DictContainerMetadata,
        *,
        is_key: bool,
    ) -> None: ...
    def _emit_dict_membership_mutation(
        self,
        instr: MirInstr,
        metadata: DictContainerMetadata,
    ) -> None: ...
    def _retain_dict_value(
        self,
        value: ContainerIRValueLike,
        value_type: HirType,
        value_var: MirVar | None,
        metadata: DictContainerMetadata,
    ) -> ContainerIRValueLike: ...
    def _emit_dict_value_destructor(
        self,
        dict_pointer: ContainerIRValueLike,
        key_pointer: ContainerIRValueLike,
        value_type: HirType,
        name: str,
        metadata: DictContainerMetadata,
    ) -> None: ...
    def _retain_dict_for_value_boundary(
        self,
        dict_pointer: ContainerIRValueLike,
        dict_type: HirDictType,
        source_var: MirVar | None = None,
        *,
        callable_storage_abi: CallableStorageAbi | None = None,
        value_callable_abi: str | None = None,
        value_list_elem_callable_abi: str | None = None,
        value_tuple_elem_callable_abis: tuple[str | None, ...] | None = None,
        value_tuple_elem_list_elem_callable_abis: tuple[str | None, ...] | None = None,
        value_tuple_elem_tuple_elem_callable_abis: _NestedCallableAbis | None = None,
        value_tuple_elem_dict_value_callable_abis: tuple[str | None, ...] | None = None,
    ) -> ContainerIRValueLike: ...
    def _emit_dict_copy_value(
        self,
        dict_pointer: ContainerIRValueLike,
        dict_type: HirDictType,
        name: str,
        *,
        callable_storage_abi: CallableStorageAbi | None = None,
        value_callable_abi: str | None = None,
        value_list_elem_callable_abi: str | None = None,
        value_tuple_elem_callable_abis: tuple[str | None, ...] | None = None,
        value_tuple_elem_list_elem_callable_abis: tuple[str | None, ...] | None = None,
        value_tuple_elem_tuple_elem_callable_abis: _NestedCallableAbis | None = None,
        value_tuple_elem_dict_value_callable_abis: tuple[str | None, ...] | None = None,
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
    def _emit_dict_value_dtor_if_present(
        self,
        dict_pointer: ContainerIRValueLike,
        key_pointer: ContainerIRValueLike,
        value_type: HirType,
        name: str,
        *,
        value_callable_abi: str | None = None,
        value_list_elem_callable_abi: str | None = None,
        value_tuple_elem_callable_abis: tuple[str | None, ...] | None = None,
        value_tuple_elem_list_elem_callable_abis: tuple[str | None, ...] | None = None,
        value_tuple_elem_tuple_elem_callable_abis: _NestedCallableAbis | None = None,
        value_tuple_elem_dict_value_callable_abis: tuple[str | None, ...] | None = None,
        callable_storage_abi: CallableStorageAbi | None = None,
    ) -> None: ...
