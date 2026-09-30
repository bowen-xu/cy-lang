"""声明 function codegen fragments 消费的静态宿主能力。"""

from collections.abc import Iterable
from typing import Protocol

from cyc.codegen.function_codegen_contracts import (
    FunctionIRFunctionLike,
    FunctionIRValueLike,
)
from cyc.hir.nodes import HirCrefType, HirFuncType, HirRefType, HirTupleType, HirType
from cyc.mir.callable_storage_abi import CallableStorageAbi
from cyc.mir.eh import MirLandingPad, MirResumeTerminator
from cyc.mir.ir import (
    MirBasicBlock,
    MirFunction,
    MirInstr,
    MirOperand,
    MirTerminator,
    MirVar,
)

__all__: list[str] = ["FunctionCodegenHost"]

type _NestedCallableAbis = tuple[tuple[str | None, ...] | None, ...]

class FunctionCodegenHost(Protocol):
    """声明 fragments 从 composite codegen 消费的 provider、EH 与 value 能力。"""

    _block_cache: dict[str, object]
    _builder: object | None
    _class_types: dict[str, object]
    _current_landing_blocks: dict[str, MirLandingPad]
    _current_mir_function: MirFunction | None
    _func_cache: dict[str, object]
    _int64: object
    _int8: object
    _mir_var_cache: dict[int, object]
    _unsigned_values: set[str]
    _var_cache: dict[str, object]
    _void: object

    def _llvm_return_type_for_function(self, function: MirFunction) -> object: ...
    def _declare_function(self, function: MirFunction) -> None: ...
    def _generate_function(self, function: MirFunction) -> None: ...
    def _translate_block(
        self,
        llvm_function: FunctionIRFunctionLike,
        block: MirBasicBlock,
    ) -> None: ...
    def _translate_terminator(
        self,
        terminator: MirInstr | MirTerminator,
    ) -> None: ...
    def _translate_return(self, terminator: MirInstr) -> None: ...
    def _translate_noreturn_call(self, terminator: MirInstr) -> None: ...
    def _translate_conditional_branch(self, terminator: MirInstr) -> None: ...
    def _return_storage_type(
        self,
        function: MirFunction,
        return_hir_type: HirType,
    ) -> object: ...
    def _reference_return_storage_type(
        self,
        function: MirFunction,
        return_hir_type: HirRefType | HirCrefType,
    ) -> object | None: ...
    def _method_receiver_type(self, function: MirFunction) -> object | None: ...
    def _parameter_type(
        self,
        function: MirFunction,
        parameter: MirVar,
        index: int,
        receiver_type: object | None,
    ) -> object: ...
    def _hir_parameter_type(
        self,
        parameter: MirVar,
        parameter_type: HirType,
    ) -> object: ...
    def _reference_parameter_type(
        self,
        parameter: MirVar,
        parameter_type: HirRefType | HirCrefType,
    ) -> object | None: ...
    def _llvm_clean_callable_type(self, hir_type: HirFuncType) -> object: ...
    def _llvm_type_for_callable_storage_abi(
        self,
        hir_type: HirType | None,
        callable_storage_abi: CallableStorageAbi | None,
    ) -> object: ...
    def _llvm_tuple_type_for_abi(
        self,
        hir_type: HirTupleType,
        *,
        callable_storage_abi: CallableStorageAbi | None = None,
        elem_callable_abis: tuple[str | None, ...] | None = None,
        elem_tuple_elem_callable_abis: _NestedCallableAbis | None = None,
        elem_ref_inner_callable_abis: tuple[str | None, ...] | None = None,
    ) -> object: ...
    def _llvm_type(self, hir_type: HirType | None) -> object: ...
    def _llvm_param_type(self, hir_type: HirType) -> object: ...
    def _ptr_to(self, typ: object) -> object: ...
    def _is_void_type(self, typ: object) -> bool: ...
    def _is_llvm_type(self, value: object) -> bool: ...
    def _callable_value_uses_clean_abi(self, value: MirVar | None) -> bool: ...
    def _fn_type(
        self,
        return_type: object,
        argument_types: Iterable[object] = (),
    ) -> object: ...
    def _create_function_from_type(
        self,
        name: str,
        function_type: object,
    ) -> FunctionIRFunctionLike: ...
    def _function_add_attribute(
        self,
        function: object,
        attribute: str,
    ) -> None: ...
    def _append_basic_block(self, function: object, name: str) -> object: ...
    def _ir_builder_at(self, block: object) -> object: ...
    def _function_args(
        self,
        function: object,
    ) -> tuple[FunctionIRValueLike, ...]: ...
    def _bind_mir_var(self, variable: MirVar, value: object) -> object: ...
    def _mark_unsigned(self, value: object, hir_type: HirType | None) -> None: ...
    def _seed_function_globals(self) -> None: ...
    def _block_is_terminated(self, block: object | None = None) -> bool: ...
    def _block_is_empty(self, block: object) -> bool: ...
    def _emit_landing_pad(self, landing_pad: MirLandingPad) -> object: ...
    def _translate_eh_instr(self, instruction: object) -> bool: ...
    def _translate_instr(self, instr: MirInstr) -> None: ...
    def _translate_eh_terminator(self, terminator: object) -> bool: ...
    def _translate_eh_resume(self, terminator: MirResumeTerminator) -> bool: ...
    def _get_operand(self, operand: MirOperand) -> FunctionIRValueLike: ...
    def _function_return_type(self, function: object) -> object: ...
    def _current_function(self) -> FunctionIRFunctionLike: ...
    def _coerce_value_to_type(
        self,
        value: object,
        target_type: object,
        *,
        target_unsigned: bool = False,
    ) -> FunctionIRValueLike: ...
    def _is_unsigned_type(self, hir_type: HirType | None) -> bool: ...
    def _ret(
        self,
        value: object,
        *,
        builder: object | None = None,
    ) -> object: ...
    def _ret_void(self, *, builder: object | None = None) -> object: ...
    def _get_global(self, name: str) -> FunctionIRFunctionLike: ...
    def _call(
        self,
        function: object,
        args: Iterable[object],
        *,
        name: str = "",
        builder: object | None = None,
    ) -> FunctionIRValueLike: ...
    def _unreachable(self, *, builder: object | None = None) -> object: ...
    def _find_global(self, name: str) -> object | None: ...
    def _is_function_value(self, value: object | None) -> bool: ...
    def _emit_throw(
        self,
        exception_object: FunctionIRValueLike | None = None,
    ) -> None: ...
    def _branch(
        self,
        block: object,
        *,
        builder: object | None = None,
    ) -> object: ...
    def _cbranch(
        self,
        condition: object,
        true_block: object,
        false_block: object,
        *,
        builder: object | None = None,
    ) -> object: ...
