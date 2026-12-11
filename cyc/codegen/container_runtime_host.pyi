"""Declare static host capabilities consumed by container runtime fragments."""

from collections.abc import Iterable
from typing import Protocol

from cyc.codegen.container_runtime_contracts import (
    ContainerIRFunctionLike,
    ContainerIRPhiLike,
    ContainerIRValueLike,
)
from cyc.hir.nodes import (
    HirClass,
    HirFunction,
    HirFuncType,
    HirTupleType,
    HirType,
    HirUnionType,
    HirVariantType,
)
from cyc.mir.callable_storage_abi import CallableStorageAbi

__all__: list[str] = ["ContainerRuntimeHost"]

class ContainerRuntimeHost(Protocol):
    """Declare provider and feature capabilities consumed by fragments from composite codegen."""

    _builder: object
    @property
    def _class_types(self) -> dict[str, object]: ...
    @property
    def _func_cache(self) -> dict[str, object]: ...
    @property
    def _hir_class_map(self) -> dict[str, HirClass]: ...
    _int64: object
    _int32: object
    _int8: object
    _module_name: str
    _str_type: object
    _void: object

    def _set_codegen_builder(self, builder: object) -> None: ...
    def _current_function(self) -> ContainerIRFunctionLike: ...
    def _current_block(self) -> object: ...
    def _append_basic_block(
        self,
        function: object,
        name: str,
    ) -> object: ...
    def _branch(self, block: object) -> object: ...
    def _position_at_end(self, block: object) -> None: ...
    def _cbranch(
        self,
        condition: object,
        true_block: object,
        false_block: object,
    ) -> object: ...
    def _phi(self, typ: object, *, name: str = "") -> ContainerIRPhiLike: ...
    def _const_i64(self, value: int) -> ContainerIRValueLike: ...
    def _const_i32(self, value: int) -> ContainerIRValueLike: ...
    def _icmp_signed(
        self,
        operator: str,
        left: object,
        right: object,
        *,
        name: str = "",
    ) -> ContainerIRValueLike: ...
    def _icmp_unsigned(
        self,
        operator: str,
        left: object,
        right: object,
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
    def _load(self, pointer: object, *, name: str = "") -> ContainerIRValueLike: ...
    def _store(self, value: object, pointer: object) -> object: ...
    def _alloca(self, typ: object, *, name: str = "") -> ContainerIRValueLike: ...
    def _bitcast(
        self,
        value: object,
        target_type: object,
        *,
        name: str = "",
    ) -> ContainerIRValueLike: ...
    def _coerce_value_to_type(
        self,
        value: object,
        target_type: object,
        *,
        target_unsigned: bool = False,
    ) -> ContainerIRValueLike: ...
    def _coerce_store_value(
        self,
        source: ContainerIRValueLike,
        destination_pointee: object,
        destination_hir_type: HirType | None = None,
    ) -> ContainerIRValueLike: ...
    def _add(
        self,
        left: object,
        right: object,
        *,
        name: str = "",
    ) -> ContainerIRValueLike: ...
    def _mul(
        self,
        left: object,
        right: object,
        *,
        name: str = "",
    ) -> ContainerIRValueLike: ...
    def _xor(
        self,
        left: object,
        right: object,
        *,
        name: str = "",
    ) -> ContainerIRValueLike: ...
    def _zext(
        self,
        value: object,
        target_type: object,
        *,
        name: str = "",
    ) -> ContainerIRValueLike: ...
    def _extract_value(
        self,
        aggregate: object,
        index: int,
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
    def _ret(self, value: object) -> object: ...
    def _ret_void(self) -> object: ...
    def _ptr_to(self, typ: object) -> object: ...
    def _ptrtoint(
        self, value: object, target_type: object, *, name: str = ""
    ) -> ContainerIRValueLike: ...
    def _fn_type(
        self,
        return_type: object,
        argument_types: Iterable[object] = (),
    ) -> object: ...
    def _create_function_from_type(
        self,
        name: str,
        function_type: object,
    ) -> ContainerIRFunctionLike: ...
    def _set_linkage(self, value: object, linkage: str) -> None: ...
    def _ir_builder_at(self, block: object) -> object: ...
    def _function_args(
        self,
        function: object,
    ) -> tuple[ContainerIRValueLike, ...]: ...
    def _function_arg_types(self, function: object) -> tuple[object, ...]: ...
    def _null(self, typ: object) -> ContainerIRValueLike: ...
    def _is_null_constant(self, value: object) -> bool: ...
    def _is_int_type(self, typ: object) -> bool: ...
    def _is_pointer_type(self, typ: object) -> bool: ...
    def _is_array_type(self, typ: object) -> bool: ...
    def _is_literal_struct_type(self, typ: object) -> bool: ...
    def _llvm_types_equivalent(self, left: object, right: object) -> bool: ...
    def _block_is_terminated(self, block: object | None = None) -> bool: ...
    def _abi_sizeof(self, typ: object) -> int: ...
    def _llvm_type(self, hir_type: HirType | None) -> object: ...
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
    def _llvm_variant_type(
        self,
        hir_type: HirVariantType | HirUnionType,
        *,
        callable_storage_abi: CallableStorageAbi | None = None,
        member_callable_storage_abis: tuple[CallableStorageAbi | None, ...]
        | None = None,
    ) -> object: ...
    def _llvm_type_for_callable_storage_abi(
        self,
        hir_type: HirType | None,
        callable_storage_abi: CallableStorageAbi | None,
    ) -> object: ...
    def _callable_metadata_uses_clean_abi(
        self,
        *,
        callable_abi: str | None = None,
        callable_storage_abi: CallableStorageAbi | None = None,
    ) -> bool: ...
    def _cleanup_fn_for_type(
        self,
        hir_type: HirType,
        *,
        callable_abi: str | None = None,
        tuple_elem_callable_abis: tuple[str | None, ...] | None = None,
        tuple_elem_list_elem_callable_abis: tuple[str | None, ...] | None = None,
        tuple_elem_tuple_elem_callable_abis: tuple[
            tuple[str | None, ...] | None,
            ...,
        ]
        | None = None,
        tuple_elem_dict_value_callable_abis: tuple[str | None, ...] | None = None,
        callable_storage_abi: CallableStorageAbi | None = None,
    ) -> ContainerIRFunctionLike | None: ...
    def _tuple_owned_dtor_for_type(
        self,
        hir_type: HirTupleType,
        *,
        tuple_elem_callable_abis: tuple[str | None, ...] | None = None,
        tuple_elem_list_elem_callable_abis: tuple[str | None, ...] | None = None,
        tuple_elem_tuple_elem_callable_abis: tuple[
            tuple[str | None, ...] | None,
            ...,
        ]
        | None = None,
        tuple_elem_dict_value_callable_abis: tuple[str | None, ...] | None = None,
        callable_storage_abi: CallableStorageAbi | None = None,
    ) -> ContainerIRFunctionLike | None: ...
    def _callable_dtor_for_type(
        self,
        hir_type: HirFuncType,
        *,
        clean: bool,
    ) -> ContainerIRFunctionLike: ...
    def _variant_member_type_needs_cleanup(self, member_type: HirType) -> bool: ...
    def _emit_variant_destroy_for_ptr(
        self,
        variant_ptr: object,
        variant_type: HirVariantType | HirUnionType,
        *,
        member_callable_storage_abis: tuple[CallableStorageAbi | None, ...]
        | None = None,
    ) -> None: ...
    def _emit_str_equal(
        self,
        left: object,
        right: object,
        name: str,
    ) -> ContainerIRValueLike: ...
    def _llvm_container_storage_type(
        self,
        hir_type: HirType,
        *,
        callable_storage_abi: CallableStorageAbi | None = None,
        clean_callable: bool = False,
        ref_inner_callable_abi: str | None = None,
        tuple_elem_callable_abis: tuple[str | None, ...] | None = None,
        tuple_elem_tuple_elem_callable_abis: tuple[
            tuple[str | None, ...] | None,
            ...,
        ]
        | None = None,
    ) -> object: ...
    def _emit_temp_ptr(
        self,
        value: ContainerIRValueLike,
        target_type: object,
        name: str,
    ) -> ContainerIRValueLike: ...
    def _coerce_index_to_i64(
        self,
        value: ContainerIRValueLike,
    ) -> ContainerIRValueLike: ...
    def _bool_from_i64(
        self,
        value: ContainerIRValueLike,
        name: str,
    ) -> ContainerIRValueLike: ...
    def _hash_key_kind(self, hir_type: HirType) -> int: ...
    def _hash_callbacks_for_type(
        self,
        hir_type: HirType,
        *,
        callable_storage_abi: CallableStorageAbi | None = None,
    ) -> tuple[ContainerIRFunctionLike, ContainerIRFunctionLike]: ...
    def _hash_lifecycle_callbacks_for_type(
        self,
        hir_type: HirType,
        *,
        callable_storage_abi: CallableStorageAbi | None = None,
        callable_abi: str | None = None,
        tuple_elem_callable_abis: tuple[str | None, ...] | None = None,
        tuple_elem_list_elem_callable_abis: tuple[str | None, ...] | None = None,
        tuple_elem_tuple_elem_callable_abis: tuple[
            tuple[str | None, ...] | None,
            ...,
        ]
        | None = None,
        tuple_elem_dict_value_callable_abis: tuple[str | None, ...] | None = None,
    ) -> tuple[
        ContainerIRFunctionLike,
        ContainerIRFunctionLike,
        ContainerIRFunctionLike,
    ]: ...
    def _hashable_class_name(self, hir_type: HirType) -> str | None: ...
    def _hash_type_key(self, hir_type: HirType) -> str: ...
    def _variant_member_abi_suffix(
        self,
        member_callable_storage_abis: tuple[CallableStorageAbi | None, ...] | None,
    ) -> str: ...
    def _hash_wrapper_for_variant(
        self,
        variant_type: HirVariantType | HirUnionType,
        *,
        callable_storage_abi: CallableStorageAbi | None = None,
    ) -> ContainerIRFunctionLike: ...
    def _eq_wrapper_for_variant(
        self,
        variant_type: HirVariantType | HirUnionType,
        *,
        callable_storage_abi: CallableStorageAbi | None = None,
    ) -> ContainerIRFunctionLike: ...
    def _dtor_wrapper_for_variant(
        self,
        variant_type: HirVariantType | HirUnionType,
        *,
        member_callable_storage_abis: tuple[CallableStorageAbi | None, ...]
        | None = None,
    ) -> ContainerIRFunctionLike: ...
    def _load_variant_tag(
        self,
        variant_ptr: object,
        name: str,
    ) -> ContainerIRValueLike: ...
    def _variant_member_i8_ptr(
        self,
        variant_ptr: object,
        member_type: HirType,
        name: str,
        *,
        callable_storage_abi: CallableStorageAbi | None = None,
    ) -> ContainerIRValueLike: ...
    def _emit_hash_from_i8_ptr(
        self,
        raw_ptr: object,
        hir_type: HirType,
        name: str,
        *,
        callable_storage_abi: CallableStorageAbi | None = None,
    ) -> ContainerIRValueLike: ...
    def _emit_eq_from_i8_ptr(
        self,
        left_raw: object,
        right_raw: object,
        hir_type: HirType,
        name: str,
        *,
        callable_storage_abi: CallableStorageAbi | None = None,
    ) -> ContainerIRValueLike: ...
    def _emit_fnv_hash_bytes(
        self,
        data: object,
        length: object,
        name: str,
    ) -> ContainerIRValueLike: ...
    def _emit_bytes_equal(
        self,
        left: object,
        right: object,
        length: object,
        name: str,
    ) -> ContainerIRValueLike: ...
    def _hash_wrapper_for_class(self, cls_name: str) -> ContainerIRFunctionLike: ...
    def _eq_wrapper_for_class(self, cls_name: str) -> ContainerIRFunctionLike: ...
    def _dtor_wrapper_for_class(
        self,
        cls_name: str,
        dtor: ContainerIRFunctionLike,
    ) -> ContainerIRFunctionLike: ...
    def _hash_callback_args(
        self,
        real_fn: ContainerIRFunctionLike,
        value_args: Iterable[ContainerIRValueLike],
    ) -> list[ContainerIRValueLike]: ...
    def _hash_method_for_class(self, cls_name: str) -> HirFunction: ...
    def _eq_method_for_class(self, cls_name: str) -> HirFunction: ...
    def _codegen_types_equal(self, declared: HirType, inferred: HirType) -> None: ...
    def _class_method_symbol(
        self,
        cls_name: str,
        method: HirFunction,
    ) -> str: ...
    def _class_destructor_symbol(self, cls_name: str) -> str | None: ...
    def _class_destructor_function(
        self,
        cls_name: str,
    ) -> ContainerIRFunctionLike | None: ...
