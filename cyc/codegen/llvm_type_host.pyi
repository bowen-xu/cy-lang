"""Declare static host capabilities consumed by LLVM type fragments."""

from collections.abc import Iterable
from typing import Protocol

from cyc.codegen.variant_codegen_contracts import VariantInstructionMetadata
from cyc.hir.nodes import (
    HirFuncType,
    HirTupleType,
    HirType,
    HirUnionType,
    HirVariantType,
)
from cyc.mir.callable_storage_abi import CallableStorageAbi
from cyc.mir.ir import MirVar

__all__: list[str] = ["LLVMTypeCodegenHost"]

class LLVMTypeCodegenHost(Protocol):
    """Declare capabilities consumed by LLVM type fragments from composite codegen."""

    _int64: object
    _int32: object
    _int16: object
    _int8: object
    _int1: object
    _float: object
    _double: object
    _void: object
    _str_type: object
    _vref_type: object
    _type_object_owned_result_type: object
    @property
    def _class_types(self) -> dict[str, object]: ...

    def _struct_type(self, elements: Iterable[object]) -> object: ...
    def _ptr_to(self, typ: object) -> object: ...
    def _array_type(self, elem_type: object, count: int) -> object: ...
    def _fn_type(
        self,
        return_type: object,
        argument_types: Iterable[object] = (),
    ) -> object: ...
    def _bitcast(
        self,
        value: object,
        target_type: object,
        *,
        name: str = "",
        builder: object | None = None,
    ) -> object: ...
    def _is_void_type(self, typ: object) -> bool: ...
    def _is_int_type(self, typ: object) -> bool: ...
    def _is_float32_type(self, typ: object) -> bool: ...
    def _is_float64_type(self, typ: object) -> bool: ...
    def _is_function_type(self, typ: object) -> bool: ...
    def _is_pointer_type(self, typ: object) -> bool: ...
    def _is_array_type(self, typ: object) -> bool: ...
    def _is_literal_struct_type(self, typ: object) -> bool: ...
    def _llvm_type(self, hir_type: HirType | None) -> object: ...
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
    def _llvm_variant_type(
        self,
        hir_type: HirVariantType | HirUnionType,
        *,
        callable_storage_abi: CallableStorageAbi | None = None,
        member_callable_storage_abis: tuple[CallableStorageAbi | None, ...]
        | None = None,
    ) -> object: ...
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
    def _llvm_slice_type(self) -> object: ...
    def _llvm_clean_callable_type(self, hir_type: HirFuncType) -> object: ...
    def _llvm_legacy_callable_type(self, hir_type: HirFuncType) -> object: ...
    def _llvm_clean_signature_type(self, hir_type: HirType | None) -> object: ...
    def _llvm_legacy_signature_type(self, hir_type: HirType | None) -> object: ...
    def _llvm_legacy_variant_type(
        self,
        hir_type: HirVariantType | HirUnionType,
    ) -> object: ...
    def _llvm_legacy_exception_state_type(self) -> object: ...
    def _llvm_legacy_exception_state_param_type(self) -> object: ...
    def _llvm_legacy_callable_function_type(
        self,
        hir_type: HirFuncType,
    ) -> object: ...
    def _llvm_clean_function_type(self, hir_type: HirFuncType) -> object: ...
    def _llvm_type_for_callable_storage_abi(
        self,
        hir_type: HirType | None,
        callable_storage_abi: CallableStorageAbi | None,
    ) -> object: ...
    def _abi_sizeof(self, typ: object) -> int: ...
    def _callable_metadata_uses_clean_abi(
        self,
        *,
        callable_abi: str | None = None,
        callable_storage_abi: CallableStorageAbi | None = None,
    ) -> bool: ...
    def _callable_value_uses_clean_abi(self, value: MirVar | None) -> bool: ...
    def _zero_constant_for_type(self, hir_type: HirType | None) -> object: ...
    def _dict_value_callable_abi_for_clean_signature(
        self,
        dict_type: HirType | None,
    ) -> str | None: ...
    def _dict_value_list_elem_callable_abi_for_clean_signature(
        self,
        dict_type: HirType | None,
    ) -> str | None: ...
    def _list_elem_list_elem_callable_abi_for_clean_signature(
        self,
        list_type: HirType | None,
    ) -> str | None: ...
    def _list_elem_dict_value_callable_abi_for_clean_signature(
        self,
        list_type: HirType | None,
    ) -> str | None: ...
    def _tuple_type_callable_abis_for_clean_signature(
        self,
        tuple_type: HirType | None,
    ) -> tuple[str | None, ...] | None: ...
    def _tuple_type_list_elem_callable_abis_for_clean_signature(
        self,
        tuple_type: HirType | None,
    ) -> tuple[str | None, ...] | None: ...
    def _tuple_type_dict_value_callable_abis_for_clean_signature(
        self,
        tuple_type: HirType | None,
    ) -> tuple[str | None, ...] | None: ...
    def _tuple_type_tuple_elem_callable_abis_for_clean_signature(
        self,
        tuple_type: HirType | None,
    ) -> tuple[tuple[str | None, ...] | None, ...] | None: ...
    def _list_elem_tuple_callable_abis_for_clean_signature(
        self,
        list_type: HirType | None,
    ) -> tuple[str | None, ...] | None: ...
    def _list_elem_tuple_list_elem_callable_abis_for_clean_signature(
        self,
        list_type: HirType | None,
    ) -> tuple[str | None, ...] | None: ...
    def _list_elem_tuple_tuple_elem_callable_abis_for_clean_signature(
        self,
        list_type: HirType | None,
    ) -> tuple[tuple[str | None, ...] | None, ...] | None: ...
    def _list_elem_tuple_dict_value_callable_abis_for_clean_signature(
        self,
        list_type: HirType | None,
    ) -> tuple[str | None, ...] | None: ...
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
