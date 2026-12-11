"""Declare static host capabilities consumed by variant codegen fragments."""

from collections.abc import Iterable
from typing import Protocol

from cyc.codegen.container_runtime_contracts import (
    ContainerIRFunctionLike,
    ContainerIRValueLike,
)
from cyc.codegen.variant_codegen_contracts import (
    VariantCleanupMetadata,
    VariantInstructionMetadata,
)
from cyc.hir.nodes import HirDictType, HirFuncType, HirTupleType, HirType
from cyc.mir.callable_storage_abi import CallableStorageAbi
from cyc.mir.cleanup_contract import CleanupContainerKind
from cyc.mir.ir import MirInstr, MirOperand, MirVar

__all__: list[str] = ["VariantCodegenHost"]

class VariantCodegenHost(Protocol):
    """Declare provider and lifecycle capabilities consumed by fragments from composite codegen."""

    @property
    def _class_types(self) -> dict[str, object]: ...
    @property
    def _external_dependency_value_type_origins(self) -> dict[str, str]: ...
    _int64: object
    _int8: object

    def _get_operand(self, operand: MirOperand | None) -> ContainerIRValueLike: ...
    def _bind_mir_var(self, variable: MirVar, value: object) -> object: ...
    def _alloca(self, typ: object, *, name: str = "") -> ContainerIRValueLike: ...
    def _load(self, pointer: object, *, name: str = "") -> ContainerIRValueLike: ...
    def _store(self, value: object, pointer: object) -> object: ...
    def _bitcast(
        self,
        value: object,
        target_type: object,
        *,
        name: str = "",
    ) -> ContainerIRValueLike: ...
    def _gep(
        self,
        pointer: object,
        indices: Iterable[object],
        *,
        name: str = "",
    ) -> ContainerIRValueLike: ...
    def _call(
        self,
        function: object,
        args: Iterable[object],
        *,
        name: str = "",
    ) -> ContainerIRValueLike: ...
    def _const_i1(self, value: bool) -> ContainerIRValueLike: ...
    def _const_i32(self, value: int) -> ContainerIRValueLike: ...
    def _const_i64(self, value: int) -> ContainerIRValueLike: ...
    def _extract_value(
        self,
        aggregate: object,
        index: int,
        *,
        name: str = "",
    ) -> ContainerIRValueLike: ...
    def _icmp_signed(
        self,
        operator: str,
        left: object,
        right: object,
        *,
        name: str = "",
    ) -> ContainerIRValueLike: ...
    def _select(
        self,
        condition: object,
        true_value: object,
        false_value: object,
        *,
        name: str = "",
    ) -> ContainerIRValueLike: ...
    def _ptr_to(self, typ: object) -> object: ...
    def _array_type(self, elem_type: object, count: int) -> object: ...
    def _struct_type(self, elements: Iterable[object]) -> object: ...
    def _abi_sizeof(self, typ: object) -> int: ...
    def _is_pointer_type(self, typ: object) -> bool: ...
    def _is_void_type(self, typ: object) -> bool: ...
    def _coerce_value_to_type(
        self,
        value: object,
        target_type: object,
        *,
        target_unsigned: bool = False,
    ) -> ContainerIRValueLike: ...
    def _current_function(self) -> ContainerIRFunctionLike: ...
    def _current_block(self) -> object: ...
    def _append_basic_block(self, function: object, name: str) -> object: ...
    def _position_at_end(self, block: object) -> None: ...
    def _branch(self, block: object) -> object: ...
    def _cbranch(
        self,
        condition: object,
        true_block: object,
        false_block: object,
    ) -> object: ...
    def _block_is_terminated(self) -> bool: ...
    def _llvm_type(self, hir_type: HirType | None) -> object: ...
    def _llvm_type_for_callable_storage_abi(
        self,
        hir_type: HirType,
        callable_storage_abi: CallableStorageAbi,
    ) -> object: ...
    def _llvm_clean_callable_type(self, hir_type: HirFuncType) -> object: ...
    def _llvm_tuple_type_for_abi(
        self,
        hir_type: HirTupleType,
        *,
        callable_storage_abi: CallableStorageAbi | None = None,
        elem_callable_abis: tuple[str | None, ...] | None = None,
        elem_tuple_elem_callable_abis: tuple[
            tuple[str | None, ...] | None,
            ...,
        ]
        | None = None,
        elem_ref_inner_callable_abis: tuple[str | None, ...] | None = None,
    ) -> object: ...
    def _callable_metadata_uses_clean_abi(
        self,
        *,
        callable_abi: str | None = None,
        callable_storage_abi: CallableStorageAbi | None = None,
    ) -> bool: ...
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
        tuple_elem_tuple_elem_callable_abis: tuple[
            tuple[str | None, ...] | None,
            ...,
        ]
        | None = None,
        tuple_elem_dict_value_callable_abis: tuple[str | None, ...] | None = None,
        dict_value_callable_abi: str | None = None,
        dict_value_list_elem_callable_abi: str | None = None,
        dict_value_tuple_elem_callable_abis: tuple[str | None, ...] | None = None,
        dict_value_tuple_elem_list_elem_callable_abis: tuple[str | None, ...]
        | None = None,
        dict_value_tuple_elem_tuple_elem_callable_abis: tuple[
            tuple[str | None, ...] | None, ...
        ]
        | None = None,
        dict_value_tuple_elem_dict_value_callable_abis: tuple[str | None, ...]
        | None = None,
    ) -> ContainerIRValueLike: ...
    def _emit_tuple_copy_value(
        self,
        tuple_value: ContainerIRValueLike,
        tuple_type: HirTupleType,
        *,
        callable_storage_abi: CallableStorageAbi | None = None,
        tuple_elem_callable_abis: tuple[str | None, ...] | None = None,
        tuple_elem_list_elem_callable_abis: tuple[str | None, ...] | None = None,
        tuple_elem_tuple_elem_callable_abis: tuple[
            tuple[str | None, ...] | None,
            ...,
        ]
        | None = None,
        tuple_elem_dict_value_callable_abis: tuple[str | None, ...] | None = None,
    ) -> ContainerIRValueLike: ...
    def _class_destructor_function(self, class_name: str) -> object | None: ...
    def _external_dependency_class_destructor_function(
        self,
        class_name: str,
        hir_type: HirType,
    ) -> object | None: ...
    def _function_arg_types(self, function: object) -> tuple[object, ...]: ...
    def _emit_container_free_value(
        self,
        ptr: object,
        kind: CleanupContainerKind,
        container_type: HirType,
        *,
        elem_callable_abi: str | None = None,
        elem_tuple_elem_callable_abis: tuple[str | None, ...] | None = None,
        elem_tuple_elem_list_elem_callable_abis: tuple[str | None, ...] | None = None,
        elem_tuple_elem_tuple_elem_callable_abis: tuple[
            tuple[str | None, ...] | None, ...
        ]
        | None = None,
        elem_tuple_elem_dict_value_callable_abis: tuple[str | None, ...] | None = None,
        elem_list_elem_callable_abi: str | None = None,
        elem_dict_value_callable_abi: str | None = None,
        elem_dict_value_list_elem_callable_abi: str | None = None,
        elem_dict_value_tuple_elem_callable_abis: tuple[str | None, ...] | None = None,
        elem_dict_value_tuple_elem_list_elem_callable_abis: tuple[str | None, ...]
        | None = None,
        elem_dict_value_tuple_elem_tuple_elem_callable_abis: tuple[
            tuple[str | None, ...] | None, ...
        ]
        | None = None,
        elem_dict_value_tuple_elem_dict_value_callable_abis: tuple[str | None, ...]
        | None = None,
        value_callable_abi: str | None = None,
        value_list_elem_callable_abi: str | None = None,
        value_tuple_elem_callable_abis: tuple[str | None, ...] | None = None,
        value_tuple_elem_list_elem_callable_abis: tuple[str | None, ...] | None = None,
        value_tuple_elem_tuple_elem_callable_abis: tuple[
            tuple[str | None, ...] | None, ...
        ]
        | None = None,
        value_tuple_elem_dict_value_callable_abis: tuple[str | None, ...] | None = None,
        callable_storage_abi: CallableStorageAbi | None = None,
    ) -> None: ...
    def _emit_dict_cleanup(
        self,
        value: ContainerIRValueLike,
        member_type: HirDictType,
        *,
        callable_storage_abi: CallableStorageAbi | None,
        dict_value_callable_abi: str | None,
    ) -> None: ...
    def _emit_callable_free_value(
        self,
        callable_value: ContainerIRValueLike,
        callable_type: HirFuncType | None = None,
        *,
        clean: bool,
    ) -> None: ...
    def _dict_value_tuple_callable_abis_for_clean_signature(
        self,
        dict_type: HirType | None,
    ) -> tuple[str | None, ...] | None: ...
    def _dict_value_tuple_list_elem_callable_abis_for_clean_signature(
        self,
        dict_type: HirType | None,
    ) -> tuple[str | None, ...] | None: ...
    def _dict_value_tuple_tuple_elem_callable_abis_for_clean_signature(
        self,
        dict_type: HirType | None,
    ) -> tuple[tuple[str | None, ...] | None, ...] | None: ...
    def _dict_value_tuple_dict_value_callable_abis_for_clean_signature(
        self,
        dict_type: HirType | None,
    ) -> tuple[str | None, ...] | None: ...
    def _array_static_size(self, hir_type: HirType) -> int: ...
    def _emit_array_element_dtors_prefix(
        self,
        array_ptr: ContainerIRValueLike,
        array_type: HirType,
        count: int,
        metadata: VariantInstructionMetadata | None = None,
    ) -> None: ...
    def _emit_variant_new(self, instr: MirInstr) -> None: ...
    def _llvm_variant_member_value_type(
        self,
        value_type: HirType,
        *,
        callable_storage_abi: CallableStorageAbi | None = None,
        callable_abi: str | None = None,
        tuple_elem_callable_abis: tuple[str | None, ...] | None = None,
        tuple_elem_tuple_elem_callable_abis: tuple[
            tuple[str | None, ...] | None,
            ...,
        ]
        | None = None,
    ) -> object: ...
    def _llvm_variant_member_value_type_from_meta(
        self,
        value_type: HirType,
        metadata: VariantInstructionMetadata,
    ) -> object: ...
    def _llvm_variant_member_value_type_from_storage_abi(
        self,
        value_type: HirType,
        callable_storage_abi: CallableStorageAbi | None,
    ) -> object: ...
    def _emit_variant_tag(self, instr: MirInstr) -> None: ...
    def _emit_variant_type_id(self, instr: MirInstr) -> None: ...
    def _emit_variant_hasattr(self, instr: MirInstr) -> None: ...
    def _emit_variant_integer_projection(
        self,
        instr: MirInstr,
        values: list[int],
        *,
        boolean_result: bool = False,
    ) -> None: ...
    def _emit_variant_unwrap(self, instr: MirInstr) -> None: ...
    def _emit_variant_member_addr(self, instr: MirInstr) -> None: ...
    def _emit_variant_destroy(self, instr: MirInstr) -> None: ...
    def _emit_variant_copy(self, instr: MirInstr) -> None: ...
    def _retain_variant_for_value_boundary(
        self,
        variant_value: ContainerIRValueLike,
        variant_type: HirType,
        source_var: MirVar | None = None,
        *,
        callable_storage_abi: CallableStorageAbi | None = None,
        **metadata: object,
    ) -> ContainerIRValueLike: ...
    def _variant_member_callable_storage_abis(
        self,
        variant_type: HirType,
        *,
        callable_storage_abi: CallableStorageAbi | None = None,
    ) -> tuple[CallableStorageAbi | None, ...] | None: ...
    def _variant_member_callable_storage_abis_for_selected_member(
        self,
        variant_type: HirType,
        selected_index: int,
        member_storage_abi: CallableStorageAbi | None,
    ) -> tuple[CallableStorageAbi | None, ...] | None: ...
    def _variant_contains_runtime_callable_storage(
        self,
        variant_type: HirType,
    ) -> bool: ...
    def _emit_variant_copy_value(
        self,
        variant_value: ContainerIRValueLike,
        variant_type: HirType,
        *,
        member_callable_storage_abis: tuple[CallableStorageAbi | None, ...]
        | None = None,
    ) -> ContainerIRValueLike: ...
    def _emit_tuple_copy(self, instr: MirInstr) -> None: ...
    def _emit_tuple_destroy(self, instr: MirInstr) -> None: ...
    def _emit_tuple_destroy_for_ptr(
        self,
        tuple_ptr: ContainerIRValueLike,
        tuple_type: HirTupleType,
        *,
        callable_only: bool = False,
        callable_storage_abi: CallableStorageAbi | None = None,
        tuple_elem_callable_abis: tuple[str | None, ...] | None = None,
        tuple_elem_list_elem_callable_abis: tuple[str | None, ...] | None = None,
        tuple_elem_tuple_elem_callable_abis: tuple[
            tuple[str | None, ...] | None,
            ...,
        ]
        | None = None,
        tuple_elem_dict_value_callable_abis: tuple[str | None, ...] | None = None,
    ) -> None: ...
    def _tuple_member_needs_callable_cleanup(self, member_type: HirType) -> bool: ...
    def _tuple_member_needs_owned_cleanup(self, member_type: HirType) -> bool: ...
    def _emit_variant_destroy_for_ptr(
        self,
        variant_ptr: ContainerIRValueLike,
        variant_type: HirType,
        *,
        member_callable_storage_abis: tuple[CallableStorageAbi | None, ...]
        | None = None,
    ) -> None: ...
    def _emit_variant_member_destructor(
        self,
        variant_ptr: ContainerIRValueLike,
        class_name: str,
    ) -> None: ...
    def _emit_variant_owned_member_cleanup(
        self,
        variant_ptr: ContainerIRValueLike,
        member_type: HirType,
        *,
        callable_storage_abi: CallableStorageAbi | None = None,
    ) -> None: ...
    def _variant_member_type_needs_cleanup(self, member_type: HirType) -> bool: ...
    def _emit_owned_value_cleanup_from_ptr(
        self,
        typed_ptr: ContainerIRValueLike,
        member_type: HirType,
        *,
        callable_only: bool = False,
        callable_storage_abi: CallableStorageAbi | None = None,
        callable_abi: str | None = None,
        list_elem_callable_abi: str | None = None,
        tuple_elem_callable_abis: tuple[str | None, ...] | None = None,
        dict_value_callable_abi: str | None = None,
    ) -> None: ...
    def _owned_value_cleanup_metadata(
        self,
        metadata: VariantInstructionMetadata,
    ) -> VariantCleanupMetadata: ...
    def _emit_owned_value_cleanup_from_ptr_with_meta(
        self,
        typed_ptr: ContainerIRValueLike,
        member_type: HirType,
        metadata: VariantInstructionMetadata,
        *,
        callable_only: bool = False,
    ) -> None: ...
    def _llvm_variant_type(
        self,
        hir_type: HirType,
        *,
        callable_storage_abi: CallableStorageAbi | None = None,
        member_callable_storage_abis: tuple[CallableStorageAbi | None, ...]
        | None = None,
    ) -> object: ...
