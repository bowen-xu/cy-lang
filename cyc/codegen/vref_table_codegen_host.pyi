"""声明 vref table codegen 职责模块消费的静态宿主能力。"""

from collections.abc import Iterable, Sequence
from typing import Protocol, TypeGuard, override

from cyc.codegen.vref_table_codegen_contracts import (
    VrefTableIRFunctionLike,
    VrefTableIRValueLike,
)
from cyc.codegen.vref_wrapper_codegen_host import VrefWrapperCodegenHost
from cyc.hir.nodes import HirClass, HirFunction, HirProtocol, HirType
from cyc.mir.callable_storage_abi import CallableStorageAbi
from cyc.mir.ir import (
    MirInstr,
    MirModule,
    MirOperand,
    MirTypeObjectConstructorEntry,
    MirTypeObjectConstructorTable,
    MirTypeObjectStaticWitnessTable,
    MirVar,
)
from cyc.mir.module_abi import MirCallableAbiMetadata

__all__: list[str] = ["VrefTableCodegenHost"]

class VrefTableCodegenHost(VrefWrapperCodegenHost, Protocol):
    """声明 vref table fragments 从 composite codegen 消费的能力。"""

    @property
    def _block_cache(self) -> dict[str, object]: ...
    _builder: object
    _callable_abi_metadata: MirCallableAbiMetadata
    @property
    def _class_types(self) -> dict[str, object]: ...
    @property
    @override
    def _func_cache(self) -> dict[str, object]: ...
    @property
    @override
    def _hir_class_map(self) -> dict[str, HirClass]: ...
    @property
    @override
    def _hir_protocol_map(self) -> dict[str, HirProtocol]: ...
    _int8: object
    _int64: object
    _module_name: str
    _type_object_constructor_entry_type: object
    @property
    def _type_object_constructor_table_descriptors(self) -> dict[str, VrefTableIRValueLike]: ...
    _type_object_dispatch_table_descriptor_type: object
    _type_object_owned_result_type: object
    _type_object_result_layout_descriptor_type: object
    @property
    def _type_object_result_layout_descriptors(self) -> dict[str, VrefTableIRValueLike]: ...
    _type_object_static_witness_entry_type: object
    @property
    def _type_object_static_witness_table_descriptors(self) -> dict[str, VrefTableIRValueLike]: ...
    _interface_abi_module_manifest_type: object
    _vfn_ptr_type: object
    _void: object
    _vref_witness_descriptor_type: object
    @property
    def _vref_witness_descriptors(self) -> dict[str, VrefTableIRValueLike]: ...
    @property
    def _vref_witness_lookup_entries(self) -> dict[tuple[int, int], object]: ...
    _vref_witness_lookup_entry_type: object
    _vtable_type: object

    def _add(
        self, left: object, right: object, *, name: str = ...
    ) -> VrefTableIRValueLike: ...
    def _abi_sizeof(self, typ: object) -> int: ...
    @override
    def _alloca(self, typ: object, *, name: str = ...) -> VrefTableIRValueLike: ...
    @override
    def _append_basic_block(self, function: object, name: str) -> object: ...
    def _array_type(self, elem_type: object, count: int) -> object: ...
    def _bind_mir_var(self, variable: MirVar, value: object) -> object: ...
    @override
    def _bitcast(
        self, value: object, target_type: object, *, name: str = ...
    ) -> VrefTableIRValueLike: ...
    @override
    def _bitcast_value(
        self, value: object, target_type: object
    ) -> VrefTableIRValueLike: ...
    def _block_name(self, block: object) -> str: ...
    def _branch(self, block: object) -> object: ...
    @override
    def _call(
        self,
        function: object,
        args: Iterable[object],
        *,
        name: str = ...,
    ) -> VrefTableIRValueLike: ...
    def _cbranch(
        self, condition: object, true_block: object, false_block: object
    ) -> object: ...
    def _class_destructor_function(
        self, class_name: str
    ) -> VrefTableIRFunctionLike | None: ...
    @override
    def _coerce_value_to_type(
        self,
        value: object,
        target_type: object,
        *,
        target_unsigned: bool = ...,
    ) -> VrefTableIRValueLike: ...
    @override
    def _const(self, typ: object, value: object) -> VrefTableIRValueLike: ...
    def _const_i32(self, value: int) -> VrefTableIRValueLike: ...
    def _const_i64(self, value: int) -> VrefTableIRValueLike: ...
    @override
    def _create_function_from_type(
        self, name: str, function_type: object
    ) -> VrefTableIRFunctionLike: ...
    def _current_block(self) -> object: ...
    def _current_function(self) -> VrefTableIRFunctionLike: ...
    def _erased_function_global(self, function_name: str) -> VrefTableIRValueLike: ...
    @override
    def _extract_value(
        self, aggregate: object, index: int, *, name: str = ...
    ) -> VrefTableIRValueLike: ...
    def _find_global(self, name: str) -> VrefTableIRValueLike | None: ...
    @override
    def _fn_type(
        self, return_type: object, argument_types: Iterable[object] = ()
    ) -> object: ...
    @override
    def _function_args(self, function: object) -> tuple[VrefTableIRValueLike, ...]: ...
    @override
    def _function_arg_types(self, function: object) -> tuple[object, ...]: ...
    def _function_type_arg_types(self, function_type: object) -> tuple[object, ...]: ...
    @override
    def _function_type_return_type(self, function_type: object) -> object: ...
    def _gep(
        self,
        pointer: object,
        indices: Sequence[object],
        *,
        name: str = ...,
    ) -> VrefTableIRValueLike: ...
    def _gep_value(
        self, pointer: object, indices: Sequence[object]
    ) -> VrefTableIRValueLike: ...
    @override
    def _get_global(self, name: str) -> VrefTableIRFunctionLike: ...
    def _get_operand(self, operand: MirOperand | None) -> VrefTableIRValueLike: ...
    def _emit_type_object_dispatch_tables(self, mir: MirModule) -> None: ...
    def _emit_vref_witness_lookup_index(self) -> None: ...
    def _emit_vref_witness_descriptor_index(self) -> None: ...
    def _emit_interface_abi_module_manifest(self) -> None: ...
    def _emit_vtable_handle(
        self,
        *,
        target_key_hash: int,
        actual_type_id: int,
        slot_count: int,
        slots_ptr: VrefTableIRValueLike,
        clean_slots_ptr: VrefTableIRValueLike,
    ) -> VrefTableIRValueLike: ...
    def _emit_vtable_descriptor(
        self,
        *,
        vtable_name: str,
        target_name: str,
        actual_name: str,
        slot_count: int,
        slots_ptr: VrefTableIRValueLike,
        clean_slots_ptr: VrefTableIRValueLike,
        vtable_handle: VrefTableIRValueLike,
    ) -> VrefTableIRValueLike: ...
    def _ensure_vref_witness_lookup_globals(
        self,
    ) -> tuple[VrefTableIRValueLike, VrefTableIRValueLike]: ...
    def _emit_interface_abi_manifest_index(
        self, manifest: VrefTableIRValueLike
    ) -> None: ...
    def _global_as_i8_ptr(self, symbol: str) -> VrefTableIRValueLike: ...
    def _emit_type_object_table_dispatch(self, instr: MirInstr) -> None: ...
    def _emit_type_object_static_call(self, instr: MirInstr) -> None: ...
    def _emit_type_object_constructor_call(self, instr: MirInstr) -> None: ...
    def _emit_type_object_result_layout_lookup(self, instr: MirInstr) -> None: ...
    def _emit_type_object_owned_result_field(self, instr: MirInstr) -> None: ...
    def _emit_type_object_owned_result_vref(self, instr: MirInstr) -> None: ...
    def _emit_type_object_owned_result_destroy(self, instr: MirInstr) -> None: ...
    def _global_variable(self, name: str, typ: object) -> VrefTableIRValueLike: ...
    def _icmp_unsigned(
        self,
        operator: str,
        left: object,
        right: object,
        *,
        name: str = ...,
    ) -> VrefTableIRValueLike: ...
    def _invoke(
        self,
        function: object,
        arguments: Iterable[object],
        normal_block: object,
        unwind_block: object,
        *,
        name: str = ...,
    ) -> VrefTableIRValueLike: ...
    @override
    def _ir_builder_at(self, block: object) -> object: ...
    def _is_function_value(
        self, value: object
    ) -> TypeGuard[VrefTableIRFunctionLike]: ...
    def _is_global_variable_value(
        self, value: object
    ) -> TypeGuard[VrefTableIRValueLike]: ...
    @override
    def _is_pointer_type(self, typ: object) -> bool: ...
    @override
    def _is_void_type(self, typ: object) -> bool: ...
    def _llvm_param_type(self, hir_type: HirType | None) -> object: ...
    @override
    def _llvm_type_for_callable_storage_abi(
        self,
        hir_type: HirType | None,
        callable_storage_abi: CallableStorageAbi | None,
    ) -> object: ...
    def _load(self, pointer: object, *, name: str = ...) -> VrefTableIRValueLike: ...
    @override
    def _null(self, typ: object) -> VrefTableIRValueLike: ...
    def _position_at_end(self, block: object) -> None: ...
    @override
    def _ptr_to(self, typ: object) -> object: ...
    @override
    def _ret_void(self) -> object: ...
    def _set_global_constant(self, global_value: object, is_constant: bool) -> None: ...
    def _set_initializer(
        self, global_value: object, initializer: object
    ) -> None: ...
    @override
    def _set_linkage(self, value: object, linkage: str) -> None: ...
    @override
    def _static_class_type_id(self, class_name: str) -> int: ...
    @override
    def _store(self, value: object, pointer: object) -> object: ...
    @override
    def _unreachable(self) -> object: ...
    def _emit_descriptor_index_globals(
        self,
        *,
        descriptors: Sequence[VrefTableIRValueLike],
        descriptor_ptr_type: object,
        index_symbol: str,
        count_symbol: str,
        linkage: str,
    ) -> None: ...
    def _emit_type_object_constructor_helper(
        self, entry: MirTypeObjectConstructorEntry
    ) -> VrefTableIRFunctionLike | None: ...
    def _emit_type_object_constructor_table(
        self, table: MirTypeObjectConstructorTable
    ) -> None: ...
    def _emit_type_object_result_layout(
        self, class_name: str
    ) -> VrefTableIRValueLike | None: ...
    def _emit_type_object_result_drop_helper(
        self, *, module_name: str, class_name: str
    ) -> VrefTableIRFunctionLike: ...
    def _emit_type_object_dispatch_table_globals(
        self,
        *,
        symbol: str,
        abi_version: int,
        target_key: str,
        member_key: str | None,
        entry_type: object,
        entries: Sequence[VrefTableIRValueLike],
    ) -> VrefTableIRValueLike: ...
    def _emit_type_object_dispatch_table_index(
        self,
        *,
        descriptors: dict[str, VrefTableIRValueLike],
        index_symbol: str,
        count_symbol: str,
        linkage: str,
    ) -> None: ...
    def _emit_type_object_result_layout_index(
        self,
        *,
        descriptors: dict[str, VrefTableIRValueLike],
        index_symbol: str,
        count_symbol: str,
        linkage: str,
    ) -> None: ...
    def _emit_type_object_result_layout_lookup_value(
        self, type_id: VrefTableIRValueLike, *, name: str
    ) -> VrefTableIRValueLike: ...
    def _type_object_owned_result_field_value(
        self,
        value: VrefTableIRValueLike,
        field: str,
        *,
        name: str,
    ) -> VrefTableIRValueLike: ...
    def _emit_type_object_static_witness_table(
        self, table: MirTypeObjectStaticWitnessTable
    ) -> None: ...
    def _llvm_type_object_constructor_result_type(
        self, hir_type: HirType | None
    ) -> object: ...
    def _llvm_type_object_static_param_type(
        self,
        hir_type: HirType | None,
        callable_abi: str | None,
        callable_storage_abi: CallableStorageAbi | None = ...,
    ) -> object: ...
    def _llvm_type_object_static_return_type(
        self,
        hir_type: HirType | None,
        callable_storage_abi: CallableStorageAbi | None,
    ) -> object: ...
    @override
    def _protocol_for_vref_key(self, key: str) -> HirProtocol | None: ...
    @override
    def _class_for_vref_key(self, key: str) -> HirClass | None: ...
    def _retain_value_for_container_boundary(
        self,
        value: VrefTableIRValueLike,
        hir_type: HirType,
        source_var: MirVar,
        *,
        callable_storage_abi: CallableStorageAbi | None,
        clean_callable: bool,
    ) -> VrefTableIRValueLike: ...
    def _type_object_dispatch_arg_value(
        self,
        argument: MirOperand | MirVar,
        *,
        expected_param_type: HirType | None,
        callable_storage_abi: CallableStorageAbi | None,
        clean_callable: bool,
    ) -> VrefTableIRValueLike: ...
    @override
    def _vref_clean_wrapper(
        self, actual_name: str, interface_method: HirFunction
    ) -> VrefTableIRValueLike: ...
    @override
    def _vref_protocol_interface_methods(
        self, protocol_name: str
    ) -> list[HirFunction]: ...
    @override
    def _vtable_pointer(
        self, target_name: str, actual_name: str
    ) -> VrefTableIRValueLike: ...
