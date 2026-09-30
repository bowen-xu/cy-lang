"""声明 zero-cost EH codegen fragments 消费的静态宿主能力。"""

from collections.abc import Iterable
from typing import Protocol, TypeGuard

from cyc.codegen.eh_codegen_contracts import (
    EHIRLandingPadLike,
    EHIRSwitchLike,
    EHIRValueLike,
)
from cyc.hir.nodes import HirFuncType, HirType
from cyc.mir.eh import (
    MirCatchDispatchTerminator,
    MirCaughtExceptionField,
    MirInvokeTerminator,
    MirRethrowTerminator,
    MirThrowTerminator,
)
from cyc.mir.ir import MirOperand, MirVar

__all__: list[str] = ["EHCodegenHost"]

class EHCodegenHost(Protocol):
    """声明 EH fragments 从 composite codegen 消费的 provider 与 ABI 能力。"""

    _block_cache: dict[str, object]
    _extra_personality_functions: dict[str, str]
    _int32: object
    _int8: object
    _int64: object
    _native_personality_functions: set[str]
    _str_type: object

    def _append_basic_block(self, function: object, name: str) -> object: ...
    def _attach_clean_callable_function_type(
        self,
        code_pointer: object,
        hir_type: HirFuncType,
        *,
        name: str,
    ) -> tuple[EHIRValueLike, object]: ...
    def _bind_mir_var(self, variable: MirVar, value: object) -> object: ...
    def _block_is_terminated(self, block: object | None = ...) -> bool: ...
    def _call(
        self,
        function: object,
        args: Iterable[object],
        *,
        name: str = ...,
    ) -> EHIRValueLike: ...
    def _catch_clause(self, value: object) -> object: ...
    def _coerce_value_to_type(
        self,
        value: object,
        target_type: object,
        *,
        target_unsigned: bool = ...,
    ) -> EHIRValueLike: ...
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
    def _emit_rethrow_invoke(self, terminator: MirRethrowTerminator) -> None: ...
    def _emit_throw_invoke(self, terminator: MirThrowTerminator) -> None: ...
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
    def _function_return_type(self, function: object) -> object: ...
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
    def _get_operand(self, operand: MirOperand) -> EHIRValueLike: ...
    def _global_variable(self, name: str, typ: object) -> EHIRValueLike: ...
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
    def _lookup_mir_var(self, variable: MirVar) -> EHIRValueLike: ...
    def _mark_unsigned(self, value: object, hir_type: HirType | None) -> None: ...
    def _module_ir(self) -> str: ...
    def _null(self, typ: object) -> EHIRValueLike: ...
    def _ptr_to(self, typ: object) -> object: ...
    def _resolve_invoke_callee(
        self,
        terminator: MirInvokeTerminator,
    ) -> tuple[EHIRValueLike, object, list[EHIRValueLike]]: ...
    def _resume(
        self,
        value: object,
        *,
        builder: object | None = ...,
    ) -> object: ...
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
