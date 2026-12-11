"""Declare static host capabilities consumed by list container fragments."""

from collections.abc import Iterable
from typing import ClassVar, Protocol

from cyc.codegen.container_runtime_contracts import (
    ContainerIRFunctionLike,
    ContainerIRValueLike,
)
from cyc.codegen.list_container_contracts import (
    ListContainerElementTypeMetadata,
    ListContainerMetadata,
)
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
from cyc.mir.eh import MirListSliceInvokeTerminator
from cyc.mir.ir import MirInstr, MirOperand, MirVar, Opcode

__all__: list[str] = ["ListContainerHost"]

class ListContainerHost(Protocol):
    """Declare provider and lifecycle capabilities consumed by fragments from composite codegen."""

    _LIST_CONTAINER_OPS: ClassVar[set[Opcode]]
    _int1: object
    _int64: object
    _int8: object
    _void: object

    @property
    def _builder(self) -> object: ...
    @property
    def _func_cache(self) -> dict[str, object]: ...
    @property
    def _block_cache(self) -> dict[str, object]: ...
    def _emit_list_slice_invoke(
        self, terminator: MirListSliceInvokeTerminator
    ) -> None: ...
    def _create_function(
        self, name: str, return_type: object, argument_types: Iterable[object] = ()
    ) -> ContainerIRFunctionLike: ...
    def _set_linkage(self, value: object, linkage: str) -> None: ...
    def _set_codegen_builder(self, builder: object) -> None: ...
    def _ir_builder_at(self, block: object) -> object: ...
    def _function_args(self, function: object) -> list[ContainerIRValueLike]: ...
    def _ret_void(self) -> object: ...
    def _invoke(
        self, function: object, args: Iterable[object], normal_block: object,
        unwind_block: object, *, name: str = ""
    ) -> ContainerIRValueLike: ...

    def _get_operand(self, operand: MirOperand) -> ContainerIRValueLike: ...
    def _get_global(
        self,
        name: str,
        module: object | None = None,
    ) -> ContainerIRFunctionLike: ...
    def _bind_mir_var(self, variable: MirVar, value: object) -> object: ...
    def _current_function(
        self,
        builder: object | None = None,
    ) -> ContainerIRFunctionLike: ...
    def _append_basic_block(self, function: object, name: str) -> object: ...
    def _position_at_end(self, block: object) -> None: ...
    def _branch(self, block: object) -> object: ...
    def _cbranch(
        self,
        condition: object,
        true_block: object,
        false_block: object,
    ) -> object: ...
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
    def _call(
        self,
        function: object,
        args: Iterable[object],
        *,
        name: str = "",
    ) -> ContainerIRValueLike: ...
    def _const(self, typ: object, value: int) -> ContainerIRValueLike: ...
    def _const_i1(self, value: bool) -> ContainerIRValueLike: ...
    def _const_i64(self, value: int) -> ContainerIRValueLike: ...
    def _icmp_unsigned(
        self,
        operator: str,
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
    def _add(
        self,
        left: object,
        right: object,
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
    def _insert_value(
        self,
        aggregate: object,
        value: object,
        index: int,
        *,
        name: str = "",
    ) -> ContainerIRValueLike: ...
    def _null(self, typ: object) -> ContainerIRValueLike: ...
    def _ptr_to(self, typ: object) -> object: ...
    def _ptrtoint(
        self, value: object, target_type: object, *, name: str = ""
    ) -> ContainerIRValueLike: ...
    def _gep(
        self, pointer: object, indices: Iterable[object], *, name: str = ""
    ) -> ContainerIRValueLike: ...
    def _abi_sizeof(self, typ: object) -> int: ...
    def _is_pointer_type(self, typ: object) -> bool: ...
    def _coerce_index_to_i64(
        self,
        value: ContainerIRValueLike,
    ) -> ContainerIRValueLike: ...
    def _coerce_value_to_type(
        self,
        value: object,
        target_type: object,
        *,
        target_unsigned: bool = False,
    ) -> ContainerIRValueLike: ...
    def _emit_temp_ptr(
        self,
        value: ContainerIRValueLike,
        target_type: object,
        name: str,
    ) -> ContainerIRValueLike: ...
    def _llvm_type(self, hir_type: HirType | None) -> object: ...
    def _llvm_type_for_callable_storage_abi(
        self,
        hir_type: HirType | None,
        callable_storage_abi: CallableStorageAbi | None,
    ) -> object: ...
    def _llvm_container_storage_type(
        self,
        hir_type: HirType,
        *,
        callable_storage_abi: CallableStorageAbi | None = None,
        clean_callable: bool = False,
        ref_inner_callable_abi: str | None = None,
        tuple_elem_callable_abis: tuple[str | None, ...] | None = None,
        tuple_elem_tuple_elem_callable_abis: tuple[tuple[str | None, ...] | None, ...]
        | None = None,
    ) -> object: ...
    def _callable_metadata_uses_clean_abi(
        self,
        *,
        callable_abi: str | None = None,
        callable_storage_abi: CallableStorageAbi | None = None,
    ) -> bool: ...
    def _emit_callable_copy_value(
        self,
        callable_value: ContainerIRValueLike,
        callable_type: HirFuncType | None = None,
        *,
        clean: bool,
    ) -> ContainerIRValueLike: ...
    def _tuple_member_needs_owned_cleanup(self, member_type: HirType) -> bool: ...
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
        value_tuple_elem_tuple_elem_callable_abis: tuple[
            tuple[str | None, ...] | None, ...
        ]
        | None = None,
        value_tuple_elem_dict_value_callable_abis: tuple[str | None, ...]
        | None = None,
    ) -> ContainerIRValueLike: ...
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
        elem_tuple_elem_tuple_elem_callable_abis: tuple[
            tuple[str | None, ...] | None, ...
        ]
        | None = None,
        elem_tuple_elem_dict_value_callable_abis: tuple[str | None, ...] | None = None,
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
    ) -> ContainerIRValueLike: ...
    def _retain_tuple_for_value_boundary(
        self,
        tuple_value: ContainerIRValueLike,
        tuple_type: HirTupleType,
        source_var: MirVar | None = None,
        *,
        callable_storage_abi: CallableStorageAbi | None = None,
        tuple_elem_callable_abis: tuple[str | None, ...] | None = None,
        tuple_elem_list_elem_callable_abis: tuple[str | None, ...] | None = None,
        tuple_elem_tuple_elem_callable_abis: tuple[
            tuple[str | None, ...] | None, ...
        ]
        | None = None,
        tuple_elem_dict_value_callable_abis: tuple[str | None, ...] | None = None,
    ) -> ContainerIRValueLike: ...
    def _retain_variant_for_value_boundary(
        self,
        variant_value: ContainerIRValueLike,
        variant_type: HirType,
        source_var: MirVar | None = None,
        *,
        callable_storage_abi: CallableStorageAbi | None = None,
        **metadata: object,
    ) -> ContainerIRValueLike: ...
    def _emit_list_slice_replaced_dtors(
        self,
        list_ptr: object,
        start: object,
        stop: object,
        step: object,
        has_start: object,
        has_stop: object,
        elem_hir_type: HirType,
        *,
        elem_callable_abi: str | None = None,
        elem_list_elem_callable_abi: str | None = None,
        elem_tuple_elem_callable_abis: tuple[str | None, ...] | None = None,
        elem_tuple_elem_list_elem_callable_abis: tuple[str | None, ...] | None = None,
        elem_tuple_elem_tuple_elem_callable_abis: tuple[
            tuple[str | None, ...] | None, ...
        ]
        | None = None,
        elem_tuple_elem_dict_value_callable_abis: tuple[str | None, ...] | None = None,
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
        callable_storage_abi: CallableStorageAbi | None = None,
    ) -> None: ...
    def _emit_list_container_instr(
        self,
        instr: MirInstr,
        meta: ListContainerMetadata,
    ) -> bool: ...
    def _emit_array_copy(self, instr: MirInstr) -> None: ...
    def _bind_list_metadata_from_meta(
        self,
        var: MirVar,
        meta: ListContainerMetadata,
    ) -> None: ...
    def _bind_list_element_metadata_from_meta(
        self,
        var: MirVar,
        meta: ListContainerMetadata,
    ) -> None: ...
    def _slice_flag_i1(
        self,
        value: bool | MirVar | None,
        name: str,
    ) -> ContainerIRValueLike: ...
    def _slice_flag_i64(
        self,
        value: bool | MirVar | None,
        name: str,
    ) -> ContainerIRValueLike: ...
    def _emit_list_append(
        self,
        list_ptr: ContainerIRValueLike,
        value: ContainerIRValueLike,
        elem_type: object,
    ) -> None: ...
    def _llvm_list_elem_type(
        self,
        hir_type: HirType,
        *,
        callable_storage_abi: CallableStorageAbi | None = None,
        clean_callable: bool = False,
        ref_inner_callable_abi: str | None = None,
        tuple_elem_callable_abis: tuple[str | None, ...] | None = None,
        tuple_elem_tuple_elem_callable_abis: tuple[tuple[str | None, ...] | None, ...]
        | None = None,
    ) -> object: ...
    def _list_element_type_metadata(
        self,
        meta: ListContainerMetadata,
    ) -> ListContainerElementTypeMetadata: ...
    def _llvm_list_elem_type_from_meta(
        self,
        meta: ListContainerMetadata,
    ) -> object: ...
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
        tuple_elem_tuple_elem_callable_abis: tuple[tuple[str | None, ...] | None, ...]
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
    def _retain_array_for_value_boundary(
        self,
        value: ContainerIRValueLike,
        array_type: HirArrayType,
        source_var: MirVar | None = None,
        *,
        callable_storage_abi: CallableStorageAbi | None = None,
    ) -> ContainerIRValueLike: ...
    def _list_element_needs_value_retain(self, hir_type: HirType) -> bool: ...
    def _retain_list_for_value_boundary(
        self,
        list_ptr: ContainerIRValueLike,
        list_type: HirListType,
        source_var: MirVar | None = None,
        *,
        callable_storage_abi: CallableStorageAbi | None = None,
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
    ) -> ContainerIRValueLike: ...
    def _emit_list_copy_value(
        self,
        list_ptr: ContainerIRValueLike,
        list_type: HirListType,
        name: str,
        *,
        callable_storage_abi: CallableStorageAbi | None = None,
        elem_callable_abi: str | None = None,
        elem_list_elem_callable_abi: str | None = None,
        elem_tuple_elem_callable_abis: tuple[str | None, ...] | None = None,
        elem_tuple_elem_list_elem_callable_abis: tuple[str | None, ...] | None = None,
        elem_tuple_elem_tuple_elem_callable_abis: tuple[
            tuple[str | None, ...] | None, ...
        ]
        | None = None,
        elem_tuple_elem_dict_value_callable_abis: tuple[str | None, ...] | None = None,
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
    ) -> ContainerIRValueLike: ...
    def _retain_list_elements_in_place(
        self,
        list_ptr: ContainerIRValueLike,
        elem_hir_type: HirType,
        name: str,
        *,
        callable_storage_abi: CallableStorageAbi | None = None,
        elem_callable_abi: str | None = None,
        elem_list_elem_callable_abi: str | None = None,
        elem_tuple_elem_callable_abis: tuple[str | None, ...] | None = None,
        elem_tuple_elem_list_elem_callable_abis: tuple[str | None, ...] | None = None,
        elem_tuple_elem_tuple_elem_callable_abis: tuple[
            tuple[str | None, ...] | None, ...
        ]
        | None = None,
        elem_tuple_elem_dict_value_callable_abis: tuple[str | None, ...] | None = None,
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
    ) -> None: ...
    def _clone_list_with_retained_values(
        self,
        list_ptr: ContainerIRValueLike,
        elem_hir_type: HirType,
        name: str,
        *,
        callable_storage_abi: CallableStorageAbi | None = None,
        elem_callable_abi: str | None = None,
        elem_list_elem_callable_abi: str | None = None,
        elem_tuple_elem_callable_abis: tuple[str | None, ...] | None = None,
        elem_tuple_elem_list_elem_callable_abis: tuple[str | None, ...] | None = None,
        elem_tuple_elem_tuple_elem_callable_abis: tuple[
            tuple[str | None, ...] | None, ...
        ]
        | None = None,
        elem_tuple_elem_dict_value_callable_abis: tuple[str | None, ...] | None = None,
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
    ) -> ContainerIRValueLike: ...
    def _emit_list_retain_loop(
        self,
        list_ptr: ContainerIRValueLike,
        length: ContainerIRValueLike,
        get_fn: ContainerIRFunctionLike,
        elem_hir_type: HirType,
        elem_type: object,
        name: str,
        *,
        callable_storage_abi: CallableStorageAbi | None = None,
        clean_callable: bool = False,
        list_elem_callable_abi: str | None = None,
        tuple_elem_callable_abis: tuple[str | None, ...] | None = None,
        tuple_elem_list_elem_callable_abis: tuple[str | None, ...] | None = None,
        tuple_elem_tuple_elem_callable_abis: tuple[tuple[str | None, ...] | None, ...]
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
    ) -> None: ...
    def _emit_list_clone_loop(
        self,
        clone: ContainerIRValueLike,
        source: ContainerIRValueLike,
        length: ContainerIRValueLike,
        get_fn: ContainerIRFunctionLike,
        elem_hir_type: HirType,
        elem_type: object,
        name: str,
        *,
        callable_storage_abi: CallableStorageAbi | None = None,
        clean_callable: bool = False,
        list_elem_callable_abi: str | None = None,
        tuple_elem_callable_abis: tuple[str | None, ...] | None = None,
        tuple_elem_list_elem_callable_abis: tuple[str | None, ...] | None = None,
        tuple_elem_tuple_elem_callable_abis: tuple[tuple[str | None, ...] | None, ...]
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
    ) -> None: ...
