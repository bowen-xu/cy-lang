"""Declare static composite host capabilities for memory fragments."""

from collections.abc import Iterable
from typing import Protocol

from cyc.codegen.memory_contracts import IRValueLike
from cyc.hir.nodes import (
    HirArrayType,
    HirDictType,
    HirFuncType,
    HirListType,
    HirSetType,
    HirTupleType,
    HirType,
)
from cyc.mir.callable_storage_abi import CallableStorageAbi
from cyc.mir.ir import MirInstr, MirOperand, MirVar

__all__: list[str] = ["MemoryCodegenMixinBase"]

class MemoryCodegenMixinBase(Protocol):
    """Declare host capabilities required by memory fragments without participating in runtime MRO."""

    _int64: object
    _int32: object
    _int8: object
    _vref_type: object
    @property
    def _class_types(self) -> dict[str, object]: ...

    def _emit_memory_instr(self, instruction: MirInstr) -> bool: ...

    def _get_operand(self, operand: MirOperand) -> IRValueLike: ...
    def _bind_mir_var(self, variable: MirVar, value: object) -> object: ...
    def _llvm_type(self, hir_type: HirType | None) -> object: ...
    def _llvm_type_for_mir_var(self, variable: MirVar) -> object: ...
    def _llvm_param_type(self, hir_type: HirType | None) -> object: ...
    def _ptr_to(self, typ: object) -> object: ...
    def _abi_sizeof(self, typ: object) -> int: ...
    def _is_void_type(self, typ: object) -> bool: ...
    def _is_int_type(self, typ: object) -> bool: ...
    def _is_pointer_type(self, typ: object) -> bool: ...
    def _is_array_type(self, typ: object) -> bool: ...
    def _is_literal_struct_type(self, typ: object) -> bool: ...
    def _is_llvm_value(self, value: object) -> bool: ...
    def _is_alloca_value(self, value: object) -> bool: ...
    def _is_nullable_ref_value(self, value: object) -> bool: ...
    def _llvm_types_equivalent(self, left: object, right: object) -> bool: ...
    def _is_unsigned_type(self, hir_type: HirType | None) -> bool: ...
    def _alloca(self, typ: object, *, name: str = "") -> IRValueLike: ...
    def _load(self, pointer: object, *, name: str = "") -> IRValueLike: ...
    def _store(self, value: object, pointer: object) -> object: ...
    def _bitcast(
        self,
        value: object,
        target_type: object,
        *,
        name: str = "",
    ) -> IRValueLike: ...
    def _ptrtoint(
        self,
        value: object,
        target_type: object,
        *,
        name: str = "",
    ) -> IRValueLike: ...
    def _inttoptr(
        self,
        value: object,
        target_type: object,
        *,
        name: str = "",
    ) -> IRValueLike: ...
    def _coerce_value_to_type(
        self,
        value: object,
        target_type: object,
        *,
        target_unsigned: bool = False,
    ) -> IRValueLike: ...
    def _null(self, typ: object) -> IRValueLike: ...
    def _const_i64(self, value: int) -> IRValueLike: ...
    def _const_i32(self, value: int) -> IRValueLike: ...
    def _const_i1(self, value: bool) -> IRValueLike: ...
    def _insert_value(
        self,
        aggregate: object,
        value: object,
        index: int,
        *,
        name: str = "",
    ) -> IRValueLike: ...
    def _extract_value(
        self,
        aggregate: object,
        index: int,
        *,
        name: str = "",
    ) -> IRValueLike: ...
    def _gep(
        self,
        pointer: object,
        indices: Iterable[object],
        *,
        name: str = "",
    ) -> IRValueLike: ...
    def _sub(
        self,
        left: object,
        right: object,
        *,
        name: str = "",
    ) -> IRValueLike: ...
    def _sdiv(
        self,
        left: object,
        right: object,
        *,
        name: str = "",
    ) -> IRValueLike: ...
    def _call(
        self,
        function: object,
        args: Iterable[object],
        *,
        name: str = "",
    ) -> IRValueLike: ...
    def _get_global(self, name: str) -> IRValueLike: ...
    def _trap_if_null(self, value: object, label: str) -> None: ...
    def _mark_unsigned(self, value: object, hir_type: HirType | None) -> None: ...
    def _emit_alloca(self, instruction: MirInstr) -> None: ...
    def _emit_store(self, instruction: MirInstr) -> None: ...
    def _emit_load(self, instruction: MirInstr) -> None: ...
    def _emit_ptr_add(self, instruction: MirInstr) -> None: ...
    def _emit_ptr_diff(self, instruction: MirInstr) -> None: ...
    def _emit_raw_alloc(self, instruction: MirInstr) -> None: ...
    def _emit_raw_dealloc(self, instruction: MirInstr) -> None: ...
    def _emit_gep(self, instruction: MirInstr) -> None: ...
    def _emit_slice_new(self, instruction: MirInstr) -> None: ...
    def _emit_class_base_addr(self, instruction: MirInstr) -> None: ...
    def _coerce_store_value(
        self,
        source: IRValueLike,
        destination_pointee: object,
        destination_hir_type: HirType | None = None,
    ) -> IRValueLike: ...
    def _retain_store_source(
        self,
        source: IRValueLike,
        destination: IRValueLike,
        source_variable: MirVar,
        destination_variable: MirVar | None,
        destination_hir_type: HirType | None,
    ) -> IRValueLike: ...
    def _store_is_pointer_value(
        self,
        source: IRValueLike,
        destination: IRValueLike,
    ) -> bool: ...
    def _retain_tuple_for_value_boundary(
        self,
        tuple_value: IRValueLike,
        tuple_type: HirTupleType,
        source_var: MirVar | None = None,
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
    ) -> IRValueLike: ...
    def _annotate_pointer_from_hir_type(
        self,
        value: IRValueLike,
        variable: MirVar | None,
    ) -> IRValueLike: ...
    def _type_name(self, hir_type: HirType | None) -> str | None: ...
    def _adjust_class_pointer(
        self,
        pointer: object,
        actual_name: str | None,
        target_name: str | None,
    ) -> IRValueLike: ...
    def _callable_value_uses_clean_abi(self, value: MirVar | None) -> bool: ...
    def _callable_metadata_uses_clean_abi(
        self,
        *,
        callable_abi: str | None = None,
        callable_storage_abi: CallableStorageAbi | None = None,
    ) -> bool: ...
    def _emit_callable_copy_value(
        self,
        callable_value: IRValueLike,
        callable_type: HirFuncType | None = None,
        *,
        clean: bool,
    ) -> IRValueLike: ...
    def _retain_list_for_value_boundary(
        self,
        list_ptr: IRValueLike,
        list_type: HirListType,
        source_var: MirVar | None = None,
        *,
        callable_storage_abi: CallableStorageAbi | None = None,
    ) -> IRValueLike: ...
    def _retain_dict_for_value_boundary(
        self,
        dict_pointer: IRValueLike,
        dict_type: HirDictType,
        source_var: MirVar | None = None,
        *,
        callable_storage_abi: CallableStorageAbi | None = None,
    ) -> IRValueLike: ...
    def _retain_set_for_value_boundary(
        self,
        set_pointer: IRValueLike,
        set_type: HirSetType,
        source_var: MirVar | None = None,
        *,
        callable_storage_abi: CallableStorageAbi | None = None,
    ) -> IRValueLike: ...
    def _retain_array_for_value_boundary(
        self,
        value: IRValueLike,
        array_type: HirArrayType,
        source_var: MirVar | None = None,
        *,
        callable_storage_abi: CallableStorageAbi | None = None,
    ) -> IRValueLike: ...
    def _retain_variant_for_value_boundary(
        self,
        variant_value: IRValueLike,
        variant_type: HirType,
        source_var: MirVar | None = None,
        *,
        callable_storage_abi: CallableStorageAbi | None = None,
    ) -> IRValueLike: ...
    def _emit_list_copy_value(
        self,
        value: object,
        list_type: HirListType,
        name: str,
        *,
        callable_storage_abi: CallableStorageAbi | None = None,
        elem_callable_abi: str | None = None,
    ) -> IRValueLike: ...
    def _emit_dict_copy_value(
        self,
        value: object,
        dict_type: HirDictType,
        name: str,
        *,
        callable_storage_abi: CallableStorageAbi | None = None,
        value_callable_abi: str | None = None,
        value_list_elem_callable_abi: str | None = None,
        value_tuple_elem_callable_abis: tuple[str | None, ...] | None = None,
        value_tuple_elem_list_elem_callable_abis: tuple[str | None, ...] | None = None,
        value_tuple_elem_tuple_elem_callable_abis: tuple[
            tuple[str | None, ...] | None,
            ...,
        ]
        | None = None,
        value_tuple_elem_dict_value_callable_abis: tuple[str | None, ...] | None = None,
    ) -> IRValueLike: ...
    def _emit_set_copy_value(
        self,
        value: object,
        set_type: HirSetType,
        name: str,
        *,
        callable_storage_abi: CallableStorageAbi | None = None,
    ) -> IRValueLike: ...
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
    def _emit_tuple_copy_value(
        self,
        tuple_value: IRValueLike,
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
    ) -> IRValueLike: ...
    def _emit_tuple_element_copy(
        self,
        tuple_value: IRValueLike,
        index: int,
        element_type: HirType,
        *,
        callable_storage_abi: CallableStorageAbi | None = None,
        callable_abi: str | None = None,
        list_elem_callable_abi: str | None = None,
        tuple_elem_callable_abis: tuple[str | None, ...] | None = None,
        dict_value_callable_abi: str | None = None,
    ) -> IRValueLike: ...
    def _copy_dict_element(
        self,
        element: IRValueLike,
        dict_type: HirDictType,
        *,
        callable_storage_abi: CallableStorageAbi | None,
        dict_value_callable_abi: str | None,
    ) -> IRValueLike: ...
