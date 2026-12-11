"""Declare static host capabilities consumed by zero-cost EH codegen fragments."""

from collections.abc import Iterable
from typing import Protocol, TypeGuard

from cyc.codegen.eh_codegen_contracts import (
    EHIRLandingPadLike,
    EHIRSwitchLike,
    EHIRValueLike,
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
from cyc.mir.eh import (
    MirCatchDispatchTerminator,
    MirCaughtExceptionField,
    MirHashQueryInvokeTerminator,
    MirInvokeTerminator,
    MirReportUnraisableInstr,
    MirRethrowTerminator,
    MirThrowTerminator,
)
from cyc.mir.ir import MirFunction, MirOperand, MirVar

__all__: list[str] = ["EHCodegenHost"]

class EHCodegenHost(Protocol):
    """Declare provider and ABI capabilities consumed by EH fragments from composite codegen."""

    @property
    def _block_cache(self) -> dict[str, object]: ...
    _builder: object
    _extra_personality_functions: dict[str, str]
    @property
    def _func_cache(self) -> dict[str, object]: ...
    _int32: object
    _int8: object
    _int64: object
    _mir_function_cache: dict[str, MirFunction]
    _native_personality_functions: set[str]
    _str_type: object
    _void: object

    def _alloca(
        self,
        typ: object,
        *,
        name: str = ...,
        builder: object | None = ...,
    ) -> EHIRValueLike: ...
    def _append_basic_block(self, function: object, name: str) -> object: ...
    def _array_type(self, element_type: object, count: int) -> object: ...
    def _attach_clean_callable_function_type(
        self,
        code_pointer: object,
        hir_type: HirFuncType,
        *,
        name: str,
    ) -> tuple[EHIRValueLike, object]: ...
    def _bind_mir_var(self, variable: MirVar, value: object) -> object: ...
    def _bitcast(
        self,
        value: object,
        target_type: object,
        *,
        name: str = ...,
    ) -> EHIRValueLike: ...
    def _block_is_terminated(self, block: object | None = ...) -> bool: ...
    def _branch(self, block: object) -> object: ...
    def _call(
        self,
        function: object,
        args: Iterable[object],
        *,
        name: str = ...,
    ) -> EHIRValueLike: ...
    def _catch_clause(self, value: object) -> object: ...
    def _cbranch(
        self,
        condition: object,
        true_block: object,
        false_block: object,
    ) -> object: ...
    def _coerce_value_to_type(
        self,
        value: object,
        target_type: object,
        *,
        target_unsigned: bool = ...,
    ) -> EHIRValueLike: ...
    def _const(self, typ: object, value: object) -> EHIRValueLike: ...
    def _const_i32(self, value: int) -> EHIRValueLike: ...
    def _const_i64(self, value: int) -> EHIRValueLike: ...
    def _create_function(
        self,
        name: str,
        return_type: object,
        argument_types: Iterable[object] = (),
    ) -> EHIRValueLike: ...
    def _current_function(self) -> EHIRValueLike: ...
    def _eh_typeinfo_pointer(self, type_name: str) -> object: ...
    def _eh_landingpad_type(self) -> object: ...
    def _eh_typeinfo_symbol(self, type_name: str) -> str: ...
    def _declare_eh_personality(self, name: str) -> EHIRValueLike: ...
    def _declare_eh_personalities(self, functions: list[MirFunction]) -> None: ...
    def _llvm_ir_with_personalities(self, functions: list[MirFunction]) -> str: ...
    def _emit_begin_catch(
        self,
        landing_pad_value: EHIRValueLike,
        name: str = ...,
    ) -> EHIRValueLike: ...
    def _emit_caught_exception_field(
        self,
        caught_exception: EHIRValueLike,
        field: MirCaughtExceptionField,
        name: str,
    ) -> EHIRValueLike: ...
    def _emit_caught_exception_message_len(
        self,
        caught_exception: EHIRValueLike,
        name: str = ...,
    ) -> EHIRValueLike: ...
    def _emit_caught_exception_message_ptr(
        self,
        caught_exception: EHIRValueLike,
        name: str = ...,
    ) -> EHIRValueLike: ...
    def _emit_caught_exception_payload(
        self,
        caught_exception: EHIRValueLike,
        name: str = ...,
    ) -> EHIRValueLike: ...
    def _emit_caught_exception_type_id(
        self,
        caught_exception: EHIRValueLike,
        name: str = ...,
    ) -> EHIRValueLike: ...
    def _emit_caught_message_value(
        self,
        instruction: object,
    ) -> None: ...
    def _emit_end_catch(self) -> None: ...
    def _emit_report_unraisable(
        self,
        instruction: MirReportUnraisableInstr,
    ) -> None: ...
    def _unraisable_report_helper(
        self,
        exception_type_names: tuple[tuple[int, str], ...],
    ) -> EHIRValueLike: ...
    def _declare_posix_write(self) -> EHIRValueLike: ...
    def _unraisable_const_string(self, text: str) -> tuple[EHIRValueLike, int]: ...
    def _emit_callable_copy_value(
        self,
        callable_value: EHIRValueLike,
        callable_type: HirFuncType | None = None,
        *,
        clean: bool,
    ) -> EHIRValueLike: ...
    def _emit_catch_dispatch(
        self,
        terminator: MirCatchDispatchTerminator,
    ) -> None: ...
    def _emit_hash_query_invoke(
        self, terminator: MirHashQueryInvokeTerminator
    ) -> None: ...
    def _emit_rethrow_invoke(self, terminator: MirRethrowTerminator) -> None: ...
    def _emit_throw_invoke(self, terminator: MirThrowTerminator) -> None: ...
    def _emit_throw(self, exception_object: EHIRValueLike | None = None) -> None: ...
    def _emit_eh_terminate(self, landing_pad_value: EHIRValueLike) -> None: ...
    def _extract_value(
        self,
        aggregate: object,
        index: int,
        *,
        name: str = ...,
    ) -> EHIRValueLike: ...
    def _find_global(self, name: str) -> object | None: ...
    def _fn_type(
        self, return_type: object, argument_types: Iterable[object] = ()
    ) -> object: ...
    def _function_arg_types(self, function: object) -> tuple[object, ...]: ...
    def _function_args(self, function: object) -> tuple[EHIRValueLike, ...]: ...
    def _function_return_type(self, function: object) -> object: ...
    def _function_value_type(self, callee: EHIRValueLike) -> object: ...
    def _function_set_personality(
        self,
        function: object,
        personality: object,
    ) -> bool: ...
    def _function_type_arg_types(self, function_type: object) -> tuple[object, ...]: ...
    def _gep(
        self,
        pointer: object,
        indices: Iterable[object],
        *,
        name: str = ...,
    ) -> EHIRValueLike: ...
    def _get_global(self, name: str) -> EHIRValueLike: ...
    def _get_invoke_arg(
        self,
        argument: object,
        *,
        target_type: object | None = ...,
    ) -> EHIRValueLike: ...
    def _call_arg_mixes_legacy_callable_value_with_clean_param(
        self,
        arg: MirVar,
        target_type: object | None,
    ) -> bool: ...
    def _callable_value_uses_clean_abi(self, value: MirVar | None) -> bool: ...
    def _get_operand(self, operand: MirOperand) -> EHIRValueLike: ...
    def _global_variable(self, name: str, typ: object) -> EHIRValueLike: ...
    def _icmp_signed(
        self,
        predicate: str,
        lhs: object,
        rhs: object,
        *,
        name: str = ...,
    ) -> EHIRValueLike: ...
    def _icmp_unsigned(
        self,
        predicate: str,
        lhs: object,
        rhs: object,
        *,
        name: str = ...,
    ) -> EHIRValueLike: ...
    def _insert_value(
        self,
        aggregate: object,
        value: object,
        index: int,
        *,
        name: str = ...,
    ) -> EHIRValueLike: ...
    def _invoke(
        self,
        function: object,
        arguments: Iterable[object],
        normal_block: object,
        unwind_block: object,
        *,
        name: str = ...,
    ) -> EHIRValueLike: ...
    def _ir_builder_at(self, block: object) -> object: ...
    def _is_function_type(self, typ: object) -> bool: ...
    def _is_function_value(self, value: object | None) -> TypeGuard[EHIRValueLike]: ...
    def _is_llvm_value(self, value: object) -> TypeGuard[EHIRValueLike]: ...
    def _is_unsigned_type(self, hir_type: HirType | None) -> bool: ...
    def _landingpad(
        self,
        typ: object,
        *,
        name: str = ...,
        cleanup: bool = ...,
        builder: object | None = ...,
    ) -> EHIRLandingPadLike: ...
    def _load(
        self,
        pointer: object,
        *,
        name: str = ...,
        builder: object | None = ...,
    ) -> EHIRValueLike: ...
    def _lookup_mir_var(self, variable: MirVar) -> EHIRValueLike: ...
    def _mark_unsigned(self, value: object, hir_type: HirType | None) -> None: ...
    def _module_ir(self) -> str: ...
    def _null(self, typ: object) -> EHIRValueLike: ...
    def _position_at_end(self, block: object) -> None: ...
    def _ptr_to(self, typ: object) -> object: ...
    def _register_extra_personality_function(
        self,
        function_name: str,
        personality: str,
    ) -> None: ...
    def _resolve_invoke_callee(
        self,
        terminator: MirInvokeTerminator,
    ) -> tuple[EHIRValueLike, object, list[EHIRValueLike]]: ...
    def _retain_list_for_value_boundary(
        self,
        list_ptr: EHIRValueLike,
        list_type: HirListType,
        source_var: MirVar | None = None,
    ) -> EHIRValueLike: ...
    def _retain_dict_for_value_boundary(
        self,
        dict_pointer: EHIRValueLike,
        dict_type: HirDictType,
        source_var: MirVar | None = None,
    ) -> EHIRValueLike: ...
    def _retain_set_for_value_boundary(
        self,
        set_pointer: EHIRValueLike,
        set_type: HirSetType,
        source_var: MirVar | None = None,
    ) -> EHIRValueLike: ...
    def _retain_array_for_value_boundary(
        self,
        value: EHIRValueLike,
        array_type: HirArrayType,
        source_var: MirVar | None = None,
        *,
        callable_storage_abi: CallableStorageAbi | None = None,
    ) -> EHIRValueLike: ...
    def _retain_tuple_for_value_boundary(
        self,
        tuple_value: EHIRValueLike,
        tuple_type: HirTupleType,
        source_var: MirVar | None = None,
    ) -> EHIRValueLike: ...
    def _retain_variant_for_value_boundary(
        self,
        variant_value: EHIRValueLike,
        variant_type: HirType,
        source_var: MirVar | None = None,
    ) -> EHIRValueLike: ...
    def _emit_invoke_terminator(self, terminator: MirInvokeTerminator) -> None: ...
    def _invoke_callable_type(
        self, terminator: MirInvokeTerminator
    ) -> HirFuncType | None: ...
    def _invoke_mir_function(
        self, terminator: MirInvokeTerminator
    ) -> MirFunction | None: ...
    def _invoke_argument_hir_type(
        self,
        index: int,
        *,
        leading_count: int,
        callable_type: HirFuncType | None,
        callee_mir_function: MirFunction | None,
    ) -> HirType | None: ...
    def _erased_exception_pointer(
        self, exception_object: EHIRValueLike | None
    ) -> EHIRValueLike: ...
    def _resume(
        self,
        value: object,
        *,
        builder: object | None = ...,
    ) -> object: ...
    def _ret_void(self) -> object: ...
    def _set_codegen_builder(self, builder: object) -> None: ...
    def _set_global_constant(self, global_value: object, is_constant: bool) -> None: ...
    def _set_initializer(self, global_value: object, initializer: object) -> None: ...
    def _set_linkage(self, value: object, linkage: str) -> None: ...
    def _store(self, value: object, pointer: object) -> object: ...
    def _struct_type(self, elements: Iterable[object]) -> object: ...
    def _switch(
        self,
        value: object,
        default_block: object,
        *,
        builder: object | None = ...,
    ) -> EHIRSwitchLike: ...
    def _unreachable(self) -> object: ...
