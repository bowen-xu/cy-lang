"""Declare static host capabilities consumed by container cleanup fragments."""

from collections.abc import Callable, Iterable, Sequence
from contextlib import AbstractContextManager
from typing import Literal, Protocol, TypeVar

from cyc.codegen.container_cleanup_contracts import (
    ContainerCleanupIteratorType,
    ContainerCleanupMetadata,
    ContainerFreeKeywordArguments,
    OwnedArrayDestructorMetadata,
)
from cyc.codegen.container_runtime_contracts import (
    ContainerIRFunctionLike,
    ContainerIRValueLike,
)
from cyc.codegen.variant_codegen_contracts import VariantInstructionMetadata
from cyc.hir.nodes import (
    HirArrayType,
    HirClass,
    HirDictType,
    HirFuncType,
    HirTupleType,
    HirType,
    HirUnionType,
    HirVariantType,
)
from cyc.mir.callable_storage_abi import CallableStorageAbi
from cyc.mir.cleanup_contract import (
    ArrayCleanupPayload,
    CleanupContainerKind,
    TupleCleanupPayload,
    VariantCleanupPayload,
)
from cyc.mir.dynamic_cleanup import DynamicCleanupPushPayload
from cyc.mir.ir import MirInstr, MirOperand, MirVar
from cyc.mir.module_abi import ClassCallableFieldStorageMetadata

__all__: list[str] = ["ContainerCleanupHost"]

_CleanupResult = TypeVar("_CleanupResult")

class ContainerCleanupHost(Protocol):
    """Declare provider and lifecycle capabilities consumed by fragments from composite codegen."""

    @property
    def _builder(self) -> object: ...
    @_builder.setter
    def _builder(self, value: object) -> None: ...
    @property
    def _hir_class_map(self) -> dict[str, HirClass]: ...
    @property
    def _external_dependency_value_type_origins(self) -> dict[str, str]: ...
    @_external_dependency_value_type_origins.setter
    def _external_dependency_value_type_origins(
        self, value: dict[str, str]
    ) -> None: ...
    @property
    def _func_cache(self) -> dict[str, object]: ...
    @_func_cache.setter
    def _func_cache(self, value: dict[str, object]) -> None: ...
    _int1: object
    _int64: object
    _int8: object
    _void: object
    @property
    def _cleanup_active_unwind(self) -> bool: ...
    def _replace_cleanup_active_unwind(self, value: bool) -> bool: ...
    def _release_list_storage(self, list_ptr: object) -> None: ...
    def _release_hash_storage(
        self,
        container_ptr: object,
        kind: Literal["dict", "set"],
        *,
        active: bool,
    ) -> None: ...
    def _aggregate_dtor_for_payload_mode(
        self, payload: TupleCleanupPayload | ArrayCleanupPayload | VariantCleanupPayload
    ) -> ContainerIRFunctionLike: ...
    @property
    def _cleanup_terminate_blocks(self) -> dict[str, object]: ...
    def _cleanup_unwind_mode(self, active: bool) -> AbstractContextManager[None]: ...
    def _cleanup_variant_suffix(self) -> str: ...
    def _active_cleanup_variant(
        self, factory: Callable[[], _CleanupResult]
    ) -> _CleanupResult: ...
    def _cleanup_terminate_block(self) -> object: ...
    def _call_cleanup(self, function: object, args: Iterable[object]) -> None: ...
    def _catch_clause(self, value: object) -> object: ...
    def _extract_value(
        self, aggregate: object, index: int, *, name: str = ""
    ) -> ContainerIRValueLike: ...
    def _unreachable(self) -> object: ...
    def _bind_mir_var(
        self, variable: MirVar, value: ContainerIRValueLike
    ) -> ContainerIRValueLike: ...
    def _class_needs_owned_copy(
        self,
        hir_type: HirType | None,
        visiting: set[str] | None = None,
    ) -> bool: ...
    def _class_copy_fn_for_type(
        self, hir_type: HirType
    ) -> ContainerIRFunctionLike | None: ...
    def _invoke_field_copy_with_rollback(
        self,
        wrapper: ContainerIRFunctionLike,
        copy_fn: ContainerIRFunctionLike,
        args: list[ContainerIRValueLike],
        copied_cleanups: list[tuple[ContainerIRFunctionLike, ContainerIRValueLike]],
        index: int,
    ) -> None: ...
    def _retain_class_for_value_boundary(
        self,
        value: ContainerIRValueLike,
        hir_type: HirType,
        source_var: MirVar | None = None,
    ) -> ContainerIRValueLike: ...
    def _emit_class_copy(self, instr: MirInstr) -> None: ...
    def _emit_iterator_copy(self, instr: MirInstr) -> None: ...
    def _is_heap_iterator_type(self, hir_type: HirType | None) -> bool: ...
    def _emit_iterator_retain_value(
        self,
        iter_ptr: ContainerIRValueLike,
        hir_type: HirType,
    ) -> ContainerIRValueLike: ...
    def _retain_iterator_for_value_boundary(
        self,
        iter_ptr: ContainerIRValueLike,
        hir_type: HirType,
        source_var: MirVar | None = None,
    ) -> ContainerIRValueLike: ...
    def _iterator_dtor_for_type(
        self,
        hir_type: HirType,
        *,
        metadata: ContainerCleanupMetadata | None = None,
        callable_storage_abi: CallableStorageAbi | None = None,
    ) -> ContainerIRFunctionLike: ...
    def _emit_cleanup_stack_init(self, instr: MirInstr) -> None: ...
    def _emit_cleanup_stack_mark(self, instr: MirInstr) -> None: ...
    def _emit_cleanup_stack_push(self, instr: MirInstr) -> None: ...
    def _emit_cleanup_stack_deactivate(self, instr: MirInstr) -> None: ...
    def _emit_heap_alloc_temp(self, instr: MirInstr) -> None: ...
    def _emit_heap_dealloc_temp(self, instr: MirInstr) -> None: ...
    def _iterator_or_view_slot_dtor(
        self, payload: DynamicCleanupPushPayload
    ) -> ContainerIRFunctionLike | None: ...
    def _resolve_dynamic_cleanup_dtor_pair(
        self, payload: DynamicCleanupPushPayload
    ) -> tuple[ContainerIRFunctionLike | None, ContainerIRFunctionLike | None]: ...
    def _array_type(self, elem_type: object, count: int) -> object: ...
    def _struct_type(self, elements: Iterable[object]) -> object: ...
    def _const_i1(self, value: bool | int) -> ContainerIRValueLike: ...
    def _fn_type(
        self, return_type: object, arg_types: Sequence[object]
    ) -> object: ...
    def _ptrtoint(
        self, value: object, target_type: object, *, name: str = ""
    ) -> ContainerIRValueLike: ...

    def _ordered_class_field_names(self, cls: HirClass) -> list[str]: ...
    def _ordered_class_field_types(self, cls: HirClass) -> list[HirType | None]: ...
    def _class_field_callable_storage_metadata(
        self, cls: HirClass, field_name: str
    ) -> ClassCallableFieldStorageMetadata | None: ...
    def _current_block(self) -> object: ...
    def _emit_ordered_aggregate_dtors(
        self, wrapper: ContainerIRFunctionLike,
        actions: list[
            tuple[ContainerIRFunctionLike, ContainerIRFunctionLike, ContainerIRValueLike]
        ],
        *,
        guard_flags: list[ContainerIRValueLike | None] | None = None,
    ) -> None: ...
    def _class_guarded_fields_dtor_for_type(
        self, hir_type: HirType
    ) -> ContainerIRFunctionLike | None: ...
    def _aggregate_cleanup_address(self, operand: MirOperand) -> ContainerIRValueLike: ...
    def _is_pointer_type(self, typ: object) -> bool: ...
    def _aggregate_dtor_from_payload(
        self, payload: TupleCleanupPayload | ArrayCleanupPayload | VariantCleanupPayload
    ) -> ContainerIRFunctionLike: ...
    def _container_free_slot_wrapper(
        self, metadata: ContainerCleanupMetadata
    ) -> ContainerIRFunctionLike: ...
    def _emit_container_free_slot(
        self, operand: MirOperand, metadata: ContainerCleanupMetadata
    ) -> None: ...
    def _null(self, typ: object) -> ContainerIRValueLike: ...
    def _register_extra_personality_function(self, function_name: str, personality: str) -> None: ...
    def _eh_landingpad_type(self) -> object: ...
    def _invoke(self, function: object, args: Iterable[object], normal_block: object, unwind_block: object, *, name: str = "") -> ContainerIRValueLike: ...
    def _landingpad(self, typ: object, *, name: str = "", cleanup: bool = False) -> ContainerIRValueLike: ...
    def _resume(self, value: object) -> object: ...

    def _set_codegen_builder(self, builder: object) -> None: ...
    def _get_operand(self, operand: MirOperand) -> ContainerIRValueLike: ...
    def _current_function(self) -> ContainerIRFunctionLike: ...
    def _append_basic_block(self, function: object, name: str) -> object: ...
    def _position_at_end(self, block: object) -> None: ...
    def _branch(self, block: object) -> object: ...
    def _cbranch(
        self,
        condition: object,
        true_block: object,
        false_block: object,
    ) -> object: ...
    def _block_is_terminated(self, block: object | None = None) -> bool: ...
    def _alloca(self, typ: object, *, name: str = "") -> ContainerIRValueLike: ...
    def _load(self, pointer: object, *, name: str = "") -> ContainerIRValueLike: ...
    def _store(self, value: object, pointer: object) -> object: ...
    def _gep(
        self,
        pointer: object,
        indices: Iterable[object],
        *,
        name: str = "",
    ) -> ContainerIRValueLike: ...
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
    def _call(
        self,
        function: object,
        args: Iterable[object],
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
    def _add(
        self,
        left: object,
        right: object,
        *,
        name: str = "",
    ) -> ContainerIRValueLike: ...
    def _sub(
        self,
        left: object,
        right: object,
        *,
        name: str = "",
    ) -> ContainerIRValueLike: ...
    def _const_i64(self, value: int) -> ContainerIRValueLike: ...
    def _const_i32(self, value: int) -> ContainerIRValueLike: ...
    def _ptr_to(self, typ: object) -> object: ...
    def _llvm_type(self, hir_type: HirType | None) -> object: ...
    def _get_global(self, name: str) -> ContainerIRFunctionLike: ...
    def _create_function(
        self,
        name: str,
        return_type: object,
        argument_types: Iterable[object] = (),
    ) -> ContainerIRFunctionLike: ...
    def _set_linkage(self, value: object, linkage: str) -> None: ...
    def _ir_builder_at(self, block: object) -> object: ...
    def _function_args(
        self,
        function: object,
    ) -> tuple[ContainerIRValueLike, ...]: ...
    def _function_arg_types(self, function: object) -> tuple[object, ...]: ...
    def _ret_void(self) -> object: ...
    def _callable_metadata_uses_clean_abi(
        self,
        *,
        callable_abi: str | None = None,
        callable_storage_abi: CallableStorageAbi | None = None,
    ) -> bool: ...
    def _type_name(self, hir_type: HirType | None) -> str | None: ...
    def _class_destructor_function(
        self,
        class_name: str,
    ) -> ContainerIRFunctionLike | None: ...
    def _array_element_needs_cleanup(self, array_type: HirArrayType) -> bool: ...
    def _tuple_member_needs_owned_cleanup(self, member_type: HirType) -> bool: ...
    def _variant_member_type_needs_cleanup(self, member_type: HirType) -> bool: ...
    def _variant_member_callable_storage_abis(
        self,
        variant_type: HirType,
        *,
        callable_storage_abi: CallableStorageAbi | None = None,
    ) -> tuple[CallableStorageAbi | None, ...] | None: ...
    def _dtor_wrapper_for_variant(
        self,
        variant_type: HirVariantType | HirUnionType,
        *,
        member_callable_storage_abis: tuple[CallableStorageAbi | None, ...]
        | None = None,
    ) -> ContainerIRFunctionLike: ...
    def _llvm_list_elem_type(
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
    def _llvm_dict_value_type(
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
    def _llvm_array_storage_type(
        self,
        hir_type: HirArrayType,
        metadata: OwnedArrayDestructorMetadata,
    ) -> object: ...
    def _array_static_size(self, hir_type: HirArrayType) -> int: ...
    def _emit_array_element_dtors_prefix(
        self,
        array_ptr: object,
        hir_type: HirArrayType,
        constructed_count: int,
        metadata: OwnedArrayDestructorMetadata | VariantInstructionMetadata | None = None,
    ) -> None: ...
    def _emit_callable_free_value(
        self,
        callable_value: ContainerIRValueLike,
        callable_type: HirFuncType | None = None,
        *,
        clean: bool,
    ) -> None: ...
    def _emit_tuple_destroy_for_ptr(
        self,
        tuple_ptr: object,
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
    def _emit_dict_view_free(self, instr: MirInstr) -> None: ...
    def _emit_iterator_free(self, instr: MirInstr) -> None: ...
    def _iterator_cleanup_operand_is_storage_slot(
        self,
        lhs_var: MirVar | None,
        iter_ptr: ContainerIRValueLike,
    ) -> bool: ...
    def _load_iterator_container(
        self,
        iter_ptr: ContainerIRValueLike,
    ) -> ContainerIRValueLike: ...
    def _load_iterator_i64_slot(
        self,
        iter_ptr: ContainerIRValueLike,
        index: int,
        name: str,
    ) -> ContainerIRValueLike: ...
    def _load_iterator_raw_slot(
        self,
        iter_ptr: ContainerIRValueLike,
        index: int,
        name: str,
    ) -> ContainerIRValueLike: ...
    def _iterator_slot(
        self,
        iter_ptr: ContainerIRValueLike,
        index: int,
        name: str,
    ) -> ContainerIRValueLike: ...
    def _iterator_container_cleanup_meta(
        self,
        iterator_type: ContainerCleanupIteratorType,
    ) -> tuple[CleanupContainerKind, HirType]: ...
    def _dict_type_from_iterator(
        self,
        iterator_type: ContainerCleanupIteratorType,
    ) -> HirDictType: ...
    def _is_codegen_iterator_type(
        self,
        iterator_type: HirType,
        name: str,
    ) -> bool: ...
    def _dict_view_storage_type(
        self,
        view_type: ContainerCleanupIteratorType,
    ) -> ContainerCleanupIteratorType: ...
    def _iterator_storage_type(
        self,
        iterator_type: ContainerCleanupIteratorType,
    ) -> ContainerCleanupIteratorType: ...
    def _emit_container_free(
        self,
        operand: MirOperand,
        metadata: ContainerCleanupMetadata,
    ) -> None: ...
    def _container_free_kwargs_from_meta(
        self,
        metadata: ContainerCleanupMetadata,
    ) -> ContainerFreeKeywordArguments: ...
    def _emit_container_free_value(
        self,
        ptr: object,
        kind: CleanupContainerKind,
        container_type: HirType,
        *,
        may_unwind: bool = True,
        elem_callable_abi: str | None = None,
        elem_tuple_elem_callable_abis: tuple[str | None, ...] | None = None,
        elem_tuple_elem_list_elem_callable_abis: tuple[str | None, ...] | None = None,
        elem_tuple_elem_tuple_elem_callable_abis: tuple[
            tuple[str | None, ...] | None,
            ...,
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
            tuple[str | None, ...] | None,
            ...,
        ]
        | None = None,
        elem_dict_value_tuple_elem_dict_value_callable_abis: tuple[str | None, ...]
        | None = None,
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
        callable_storage_abi: CallableStorageAbi | None = None,
    ) -> None: ...
    def _emit_list_element_dtors(
        self,
        list_ptr: object,
        list_type: HirType,
        *,
        may_unwind: bool = True,
        elem_callable_abi: str | None = None,
        elem_tuple_elem_callable_abis: tuple[str | None, ...] | None = None,
        elem_tuple_elem_list_elem_callable_abis: tuple[str | None, ...] | None = None,
        elem_tuple_elem_tuple_elem_callable_abis: tuple[
            tuple[str | None, ...] | None,
            ...,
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
            tuple[str | None, ...] | None,
            ...,
        ]
        | None = None,
        elem_dict_value_tuple_elem_dict_value_callable_abis: tuple[str | None, ...]
        | None = None,
        callable_storage_abi: CallableStorageAbi | None = None,
    ) -> None: ...
    def _emit_dict_value_dtors(
        self,
        dict_ptr: object,
        dict_type: HirType,
        *,
        may_unwind: bool = True,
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
        callable_storage_abi: CallableStorageAbi | None = None,
    ) -> None: ...
    def _emit_indexed_cleanup_loop(
        self,
        length: object,
        get_raw_ptr: Callable[[ContainerIRValueLike], ContainerIRValueLike],
        dtor: ContainerIRFunctionLike,
        elem_type: object,
        name: str,
        release_storage: Callable[[bool], None],
        *,
        active_dtor: ContainerIRFunctionLike,
        may_unwind: bool,
        check_initialized: Callable[[ContainerIRValueLike], ContainerIRValueLike]
        | None = None,
    ) -> None: ...
    def _class_dtor_for_type(
        self,
        hir_type: HirType,
    ) -> ContainerIRFunctionLike | None: ...
    def _external_dependency_class_destructor_function(
        self,
        class_name: str,
        hir_type: HirType,
    ) -> ContainerIRFunctionLike | None: ...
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
        dict_value_callable_abi: str | None = None,
        dict_value_list_elem_callable_abi: str | None = None,
        dict_value_tuple_elem_callable_abis: tuple[str | None, ...] | None = None,
        dict_value_tuple_elem_list_elem_callable_abis: tuple[str | None, ...]
        | None = None,
        dict_value_tuple_elem_tuple_elem_callable_abis: tuple[
            tuple[str | None, ...] | None,
            ...,
        ]
        | None = None,
        dict_value_tuple_elem_dict_value_callable_abis: tuple[str | None, ...]
        | None = None,
        callable_storage_abi: CallableStorageAbi | None = None,
    ) -> ContainerIRFunctionLike | None: ...
    def _container_dtor_for_type(
        self,
        hir_type: HirType,
        *,
        elem_callable_abi: str | None = None,
        tuple_elem_callable_abis: tuple[str | None, ...] | None = None,
        tuple_elem_list_elem_callable_abis: tuple[str | None, ...] | None = None,
        tuple_elem_tuple_elem_callable_abis: tuple[
            tuple[str | None, ...] | None,
            ...,
        ]
        | None = None,
        tuple_elem_dict_value_callable_abis: tuple[str | None, ...] | None = None,
        elem_dict_value_callable_abi: str | None = None,
        elem_dict_value_list_elem_callable_abi: str | None = None,
        elem_dict_value_tuple_elem_callable_abis: tuple[str | None, ...] | None = None,
        elem_dict_value_tuple_elem_list_elem_callable_abis: tuple[str | None, ...]
        | None = None,
        elem_dict_value_tuple_elem_tuple_elem_callable_abis: tuple[
            tuple[str | None, ...] | None,
            ...,
        ]
        | None = None,
        elem_dict_value_tuple_elem_dict_value_callable_abis: tuple[str | None, ...]
        | None = None,
        callable_storage_abi: CallableStorageAbi | None = None,
    ) -> ContainerIRFunctionLike | None: ...
    def _callable_dtor_for_type(
        self,
        hir_type: HirFuncType,
        *,
        clean: bool,
    ) -> ContainerIRFunctionLike: ...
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
    ) -> ContainerIRFunctionLike: ...
    def _array_owned_dtor_for_type(
        self,
        hir_type: HirArrayType,
        *,
        callable_storage_abi: CallableStorageAbi | None = None,
        guarded_elements: bool = False,
    ) -> ContainerIRFunctionLike: ...
    def _emit_dict_value_dtor_if_present(
        self,
        dict_ptr: object,
        key_ptr: object,
        value_hir_type: HirType,
        name: str,
        *,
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
        callable_storage_abi: CallableStorageAbi | None = None,
    ) -> None: ...
