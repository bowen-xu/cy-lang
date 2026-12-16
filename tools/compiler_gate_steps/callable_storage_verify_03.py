"""Phase implementation for a compiler gate."""

from __future__ import annotations

from collections.abc import Callable
from typing import Protocol, cast

from cyc.hir.declaration_nodes import HirClass, HirFunction, HirParam
from cyc.hir.expression_nodes import (
    HirArrayConsExpr,
    HirLiteral,
    HirNameRef,
    HirTupleLiteral,
)
from cyc.hir.module_nodes import HirModule
from cyc.hir.statement_nodes import HirReturn, HirVarDecl
from cyc.hir.type_nodes import (
    HirArrayType,
    HirFuncType,
    HirTupleType,
    HirType,
    HirUnionType,
    HirUnresolvedType,
    HirVariantType,
)
from cyc.mir.callable_storage_abi import CallableStorageAbi
from cyc.mir.eh import MirAggregateFreeInvokeTerminator
from cyc.mir.ir import MirFunction, MirInstr, MirOperand, MirVar, Opcode
from tools.compiler_gate_probe_contract import compiler_gate_probe_errors

__all__: list[str] = []


class _Block(Protocol):
    is_terminated: bool


class _Builder(Protocol):
    block: _Block

    def ret_void(self) -> object:
        """Emit a void return."""

        ...


class _Function(Protocol):
    def append_basic_block(self, name: str) -> _Block:
        """Create a basic block."""

        ...

    def bitcast(self, value_type: object) -> object:
        """Build a pointer bitcast."""

        ...


class _Ll(Protocol):
    def create_void_type(self) -> object:
        """Create a void type."""

        ...

    def create_pointer_type(self, value_type: object) -> object:
        """Create a pointer type."""

        ...

    def create_function_type(self, return_type: object, arg_types: list[object]) -> object:
        """Create a function type."""

        ...

    def create_function(self, module: object, function_type: object, name: str) -> _Function:
        """Create a backend function."""

        ...

    def create_ir_builder_at(self, block: _Block) -> _Builder:
        """Create a builder."""

        ...

    def create_constant(self, value_type: object, value: object) -> object:
        """Create a backend constant."""

        ...


class _CodeGen(Protocol):
    _llvm_module: object
    _void: object
    _int8: object
    _int64: object
    _type_object_constructor_entry_type: object
    _builder: _Builder

    def set_codegen_builder(self, builder: _Builder) -> None:
        """Replace the LLVM builder used by the gate probe."""

        ...

    def _declare_function(self, function: MirFunction) -> None: ...

    def _llvm_type_object_constructor_result_type(self, hir_type: HirType) -> object: ...

    def _emit_type_object_dispatch_table_globals(self, **kwargs: object) -> None: ...

    def _emit_type_object_constructor_call(self, instruction: MirInstr) -> None: ...

    def _llvm_type_object_static_return_type(
        self, hir_type: HirType, callable_storage_abi: CallableStorageAbi | None
    ) -> object: ...

    def _llvm_variant_member_value_type(
        self, hir_type: HirType, *, callable_storage_abi: CallableStorageAbi | None
    ) -> object: ...

    def _vref_clean_wrapper_function_type(self, method: HirFunction) -> object: ...

    def _llvm_tuple_type_for_abi(
        self, hir_type: HirType, *, callable_storage_abi: CallableStorageAbi | None
    ) -> object: ...

    def _adapt_callable_thunk_return(
        self, value: object, source_func: HirFunction, target_type: HirFuncType
    ) -> object: ...


class _LoweredBlock(Protocol):
    instructions: list[MirInstr]
    terminator: object | None


class _LoweredFunction(Protocol):
    name: str
    blocks: dict[str, _LoweredBlock]


class _LoweredModule(Protocol):
    functions: list[_LoweredFunction]


class _Lowerer(Protocol):
    _classes: dict[str, HirClass]

    def lower_module(self, module: HirModule) -> _LoweredModule:
        """Lower an HIR module to the MIR view required by the gate probe."""

        ...

    def _update_vref_callable_param_abi_metadata(
        self, interface_method: HirFunction, actual_methods: list[HirFunction]
    ) -> None: ...

    def _type_object_static_clean_callable_param_indices(
        self,
        requirement: HirFunction,
        actual_methods: list[tuple[HirType, HirFunction]],
    ) -> set[int]: ...

    def _vref_method_param_uses_clean_callable_abi(
        self, method: HirFunction, index: int
    ) -> bool: ...

    def _type_supports_zero_cost_fast_path(self, hir_type: HirType) -> bool: ...

    def _runtime_container_element_supports_zero_cost_fast_path(
        self, hir_type: HirType
    ) -> bool: ...


class _CallableStorageVerifyState(Protocol):
    abis: dict[str, CallableStorageAbi | None]
    ll: _Ll
    layout_codegen: _CodeGen
    MirLowerer: type[_Lowerer]
    MirFunction: type[MirFunction]
    MirInstr: type[MirInstr]
    MirOperand: type[MirOperand]
    MirVar: type[MirVar]
    Opcode: type[Opcode]
    HirArrayType: type[HirArrayType]
    HirTupleType: type[HirTupleType]
    HirUnionType: type[HirUnionType]
    HirVariantType: type[HirVariantType]
    HirUnresolvedType: type[HirUnresolvedType]
    HirNameRef: type[HirNameRef]
    HirLiteral: type[HirLiteral]
    HirTupleLiteral: type[HirTupleLiteral]
    HirArrayConsExpr: type[HirArrayConsExpr]
    HirVarDecl: type[HirVarDecl]
    HirFunction: type[HirFunction]
    HirParam: type[HirParam]
    HirReturn: type[HirReturn]
    HirModule: type[HirModule]
    HirFuncType: type[HirFuncType]
    classes: dict[str, HirClass]
    clean_callable_storage_abi_for_type: Callable[..., CallableStorageAbi | None]
    errors: list[str]
    int64_type: HirType
    callable_int: HirType
    variant_type: HirVariantType
    ref_nested_variant_type: HirType
    seen_layout_variant_abis: list[str]
    seen_layout_variant_member_abis: list[str]
    seen_variant_member_value_abis: list[str]
    seen_type_object_constructor_result_bindings: list[object]
    support_probe: _Lowerer
    dynamic_lowerer: _Lowerer
    block: _Block
    cleanup_f_ref: HirNameRef
    cleanup_tuple_value: HirTupleLiteral
    cleanup_array_expr: HirArrayConsExpr
    cleanup_decl: HirVarDecl
    zero: HirLiteral
    array_cleanup_elem_type: HirTupleType
    array_cleanup_type: HirArrayType
    cleanup_func: HirFunction
    lowered: _LoweredModule
    lowered_func: _LoweredFunction
    array_cleanup_instrs: list[object]
    array_cleanup_abis: list[CallableStorageAbi | None]
    array_scope_cleanup_lowering_ok: bool
    dispatch_tuple_child: HirTupleType
    dispatch_array_type: HirArrayType
    dispatch_zero: HirLiteral
    interface_method: HirFunction
    actual_method: HirFunction
    type_object_requirement: HirFunction
    type_object_actual: HirFunction
    type_object_indices: set[int]
    dynamic_dispatch_array_param_ok: bool
    constructor_result_seen_offset: int
    constructor_result_variant_abis: list[str]
    constructor_call_result_binding_seen_offset: int
    ctor_helper_type: object
    ctor_helper: _Function
    ctor_helper_block: _Block
    saved_builder: _Builder
    ctor_table_symbol: str
    ctor_call_fn: _Function
    ctor_result: MirVar
    type_object_constructor_result_bindings: list[object]
    type_object_static_return_seen_offset: int
    type_object_static_return_variant_abis: list[str]
    variant_ref_member_seen_offset: int
    variant_ref_member_variant_abis: list[str]
    vref_wrapper_seen_offset: int
    method: HirFunction
    vref_wrapper_variant_abis: list[str]
    callable_thunk_return_layout_seen_offset: int
    callable_thunk_return_member_seen_offset: int
    thunk_return_fn: _Function
    source_return: HirType
    source_abi: CallableStorageAbi | None
    value: object
    source_func: HirFunction
    target_callable_type: HirFuncType
    callable_thunk_return_layout_member_abis: list[str]
    callable_thunk_return_member_value_abis: list[str]
    function_signature_seen_offset: int
    variant_param: MirVar
    variant_func: MirFunction
    function_variant_signature_abis: list[str]
    function_union_signature_seen_offset: int
    union_signature_type: HirUnionType
    union_signature_abi: CallableStorageAbi | None
    union_param: MirVar
    union_func: MirFunction
    function_union_signature_abis: list[str]
    union_support_fast_path_ok: bool
    dict_values_view_type: HirUnresolvedType
    dict_items_view_type: HirUnresolvedType
    dict_iterator_type: HirUnresolvedType
    dict_values_iterator_type: HirUnresolvedType
    dict_items_iterator_type: HirUnresolvedType
    TYPE_OBJECT_CONSTRUCTOR_TABLE_ABI_VERSION: int


def _cleanup_metadata(instruction: object) -> dict[str, object] | None:
    """Read metadata for an array cleanup instruction or exception terminator."""

    if isinstance(instruction, MirAggregateFreeInvokeTerminator):
        if "array_type" not in instruction.payload:
            return None
        return dict(instruction.payload)
    if not isinstance(instruction, MirInstr):
        return None
    if instruction.opcode is not Opcode.ARRAY_CTOR_CLEANUP:
        return None
    operand = instruction.rhs
    if operand is None or not isinstance(operand.value, dict):
        return None
    return cast(dict[str, object], operand.value)


def run(state: _CallableStorageVerifyState) -> object:
    """Execute the current gate phase.

    Args:
        state: Shared state for the gate phase.

    Returns:
        The updated gate state.
    """
    try:
        state.array_cleanup_elem_type = state.HirTupleType(elements=[state.callable_int])
        state.array_cleanup_type = state.HirArrayType(inner=state.array_cleanup_elem_type, size=1)
        state.cleanup_f_ref = state.HirNameRef(name="f")
        state.cleanup_f_ref.resolved_type = state.callable_int
        state.cleanup_tuple_value = state.HirTupleLiteral(elements=[state.cleanup_f_ref])
        state.cleanup_tuple_value.resolved_type = state.array_cleanup_elem_type
        state.cleanup_array_expr = state.HirArrayConsExpr(
            element_type=state.array_cleanup_elem_type,
            size=1,
            elements=[state.cleanup_tuple_value],
        )
        state.cleanup_array_expr.resolved_type = state.array_cleanup_type
        state.cleanup_decl = state.HirVarDecl(
            name="values",
            type_annotation=state.array_cleanup_type,
            initializer=state.cleanup_array_expr,
        )
        state.cleanup_decl.resolved_type = state.array_cleanup_type
        state.zero = state.HirLiteral(value=0, kind="int")
        state.zero.resolved_type = state.int64_type
        state.cleanup_func = state.HirFunction(
            name="callable_storage_abi_gate_array_scope_cleanup",
            params=[
                state.HirParam(name="param_values", type_annotation=state.array_cleanup_type),
                state.HirParam(name="f", type_annotation=state.callable_int),
            ],
            return_type=state.int64_type,
            body=[state.cleanup_decl, state.HirReturn(value=state.zero)],
        )
        state.lowered = state.MirLowerer().lower_module(
            state.HirModule(name="array_scope_cleanup_gate", declarations=[state.cleanup_func])
        )
        state.lowered_func = next(
            item
            for item in state.lowered.functions
            if item.name == "callable_storage_abi_gate_array_scope_cleanup"
        )
        state.array_cleanup_instrs = [
            instr
            for block in state.lowered_func.blocks.values()
            for instr in (*block.instructions, block.terminator)
            if _cleanup_metadata(instr) is not None
        ]
        state.array_cleanup_abis = [
            cast(CallableStorageAbi | None, metadata.get("callable_storage_abi"))
            if isinstance((metadata := _cleanup_metadata(instr)), dict)
            else None
            for instr in state.array_cleanup_instrs
        ]
        state.array_scope_cleanup_lowering_ok = (
            len(state.array_cleanup_instrs) >= 2
            and all(
                (metadata := _cleanup_metadata(instr)) is not None
                and metadata.get("owns_storage") is False
                for instr in state.array_cleanup_instrs
            )
            and all(
                (metadata := _cleanup_metadata(instr)) is not None
                and metadata.get("constructed_count") == 1
                for instr in state.array_cleanup_instrs
            )
            and (
                sum(
                    1
                    for abi in state.array_cleanup_abis
                    if abi is not None and abi.describe() == "array(tuple(callable(clean)))"
                )
                >= 2
            )
        )
    except compiler_gate_probe_errors() as exc:
        state.errors.append(
            "array scope cleanup recursive ABI probe failed: " + f"{type(exc).__name__}: {exc}"
        )
    state.dynamic_dispatch_array_param_ok = False
    try:
        state.dispatch_tuple_child = state.HirTupleType(elements=[state.callable_int])
        state.dispatch_array_type = state.HirArrayType(inner=state.dispatch_tuple_child, size=1)
        state.dispatch_zero = state.HirLiteral(value=0, kind="int")
        state.dispatch_zero.resolved_type = state.int64_type
        state.interface_method = state.HirFunction(
            name="callable_storage_abi_gate_vref_array_param",
            params=[
                state.HirParam(name="self", type_annotation=state.int64_type),
                state.HirParam(name="values", type_annotation=state.dispatch_array_type),
            ],
            return_type=state.int64_type,
            body=[],
        )
        state.actual_method = state.HirFunction(
            name="callable_storage_abi_gate_vref_array_param",
            params=[
                state.HirParam(name="self", type_annotation=state.int64_type),
                state.HirParam(name="values", type_annotation=state.dispatch_array_type),
            ],
            return_type=state.int64_type,
            body=[state.HirReturn(value=state.dispatch_zero)],
        )
        state.dynamic_lowerer = state.MirLowerer()
        # Cross-object gate contract
        state.dynamic_lowerer._update_vref_callable_param_abi_metadata(  # pyright: ignore[reportPrivateUsage]
            state.interface_method, [state.actual_method]
        )
        state.type_object_requirement = state.HirFunction(
            name="callable_storage_abi_gate_type_object_array_param",
            params=[state.HirParam(name="values", type_annotation=state.dispatch_array_type)],
            return_type=state.int64_type,
            body=[],
        )
        state.type_object_actual = state.HirFunction(
            name="callable_storage_abi_gate_type_object_array_param",
            params=[state.HirParam(name="values", type_annotation=state.dispatch_array_type)],
            return_type=state.int64_type,
            body=[state.HirReturn(value=state.dispatch_zero)],
        )
        state.type_object_indices = (
            # Cross-object gate contract
            state.dynamic_lowerer._type_object_static_clean_callable_param_indices(  # pyright: ignore[reportPrivateUsage]
                state.type_object_requirement,
                [
                    (
                        state.HirUnresolvedType(name="CallableStorageAbiGateActual"),
                        state.type_object_actual,
                    )
                ],
            )
        )
        state.dynamic_dispatch_array_param_ok = (
            # Cross-object gate contract
            state.dynamic_lowerer._vref_method_param_uses_clean_callable_abi(  # pyright: ignore[reportPrivateUsage]
                state.interface_method,
                1,
            )
            and state.type_object_indices == {0}
        )
    except compiler_gate_probe_errors() as exc:
        state.errors.append(
            "dynamic dispatch array param recursive ABI probe failed: "
            + f"{type(exc).__name__}: {exc}"
        )
    state.constructor_result_seen_offset = len(state.seen_layout_variant_abis)
    # Cross-object gate contract
    state.layout_codegen._llvm_type_object_constructor_result_type(  # pyright: ignore[reportPrivateUsage, reportUnusedCallResult]
        state.variant_type
    )
    state.constructor_result_variant_abis = state.seen_layout_variant_abis[
        state.constructor_result_seen_offset :
    ]
    state.constructor_call_result_binding_seen_offset = len(
        state.seen_type_object_constructor_result_bindings
    )
    if state.abis["variant"] is not None:
        state.ctor_helper_type = state.ll.create_function_type(
            state.ll.create_void_type(),
            [
                # Cross-object gate contract
                state.ll.create_pointer_type(state.layout_codegen._int64),  # pyright: ignore[reportPrivateUsage]
                # Cross-object gate contract
                state.ll.create_pointer_type(state.layout_codegen._int8),  # pyright: ignore[reportPrivateUsage]
                # Cross-object gate contract
                state.layout_codegen._int64,  # pyright: ignore[reportPrivateUsage]
            ],
        )
        state.ctor_helper = state.ll.create_function(
            # Gate cross-object contract
            state.layout_codegen._llvm_module,  # pyright: ignore[reportPrivateUsage]
            state.ctor_helper_type,
            "callable_storage_abi_gate_type_object_ctor_helper",
        )
        state.ctor_helper_block = state.ctor_helper.append_basic_block("entry")
        # Gate cross-object contract
        state.saved_builder = state.layout_codegen._builder  # pyright: ignore[reportPrivateUsage]
        state.layout_codegen.set_codegen_builder(
            state.ll.create_ir_builder_at(state.ctor_helper_block)
        )
        # Gate cross-object contract
        state.layout_codegen._builder.ret_void()  # pyright: ignore[reportPrivateUsage, reportUnusedCallResult]
        state.layout_codegen.set_codegen_builder(state.saved_builder)
        state.ctor_table_symbol = "callable_storage_abi_gate_type_object_ctor_table"
        # Gate cross-object contract
        state.layout_codegen._emit_type_object_dispatch_table_globals(  # pyright: ignore[reportPrivateUsage]
            symbol=state.ctor_table_symbol,
            abi_version=state.TYPE_OBJECT_CONSTRUCTOR_TABLE_ABI_VERSION,
            target_key="CallableStorageAbiGateConstructed",
            member_key=None,
            # Gate cross-object contract
            entry_type=state.layout_codegen._type_object_constructor_entry_type,  # pyright: ignore[reportPrivateUsage]
            entries=[
                state.ll.create_constant(
                    # Gate cross-object contract
                    state.layout_codegen._type_object_constructor_entry_type,  # pyright: ignore[reportPrivateUsage]
                    [
                        # Gate cross-object contract
                        state.ll.create_constant(state.layout_codegen._int64, 1),  # pyright: ignore[reportPrivateUsage]
                        # Gate cross-object contract
                        state.ll.create_constant(state.layout_codegen._int64, 0),  # pyright: ignore[reportPrivateUsage]
                        state.ctor_helper.bitcast(
                            # Gate cross-object contract
                            state.ll.create_pointer_type(state.layout_codegen._int8)  # pyright: ignore[reportPrivateUsage]
                        ),
                    ],
                )
            ],
        )
        state.ctor_call_fn = state.ll.create_function(
            # Gate cross-object contract
            state.layout_codegen._llvm_module,  # pyright: ignore[reportPrivateUsage]
            # Gate cross-object contract
            state.ll.create_function_type(state.layout_codegen._void, []),  # pyright: ignore[reportPrivateUsage]
            "callable_storage_abi_gate_type_object_ctor_call",
        )
        state.block = state.ctor_call_fn.append_basic_block("entry")
        state.layout_codegen.set_codegen_builder(state.ll.create_ir_builder_at(state.block))
        state.ctor_result = state.MirVar(
            name="%type_object_ctor_recursive_result", type=state.variant_type
        )
        state.ctor_result.callable_storage_abi = state.abis["variant"]
        # Gate cross-object contract
        state.layout_codegen._emit_type_object_constructor_call(  # pyright: ignore[reportPrivateUsage]
            state.MirInstr(
                opcode=state.Opcode.TYPE_OBJECT_CONSTRUCTOR_CALL,
                dest=state.ctor_result,
                lhs=state.MirOperand(kind="const", value=1),
                rhs=state.MirOperand(
                    kind="const",
                    value={
                        "table_symbol": state.ctor_table_symbol,
                        "case_count": 1,
                        "variant_type": state.variant_type,
                        "result_kind": "variant",
                        "result_address": None,
                        "unwind_label": None,
                        "args": [],
                        "arg_types": (),
                        "arg_callable_abis": (),
                        "arg_callable_storage_abis": (),
                    },
                ),
            )
        )
        # Gate cross-object contract
        if not state.layout_codegen._builder.block.is_terminated:  # pyright: ignore[reportPrivateUsage]
            # Gate cross-object contract
            state.layout_codegen._builder.ret_void()  # pyright: ignore[reportPrivateUsage, reportUnusedCallResult]
    state.type_object_constructor_result_bindings = (
        state.seen_type_object_constructor_result_bindings[
            state.constructor_call_result_binding_seen_offset :
        ]
    )
    state.type_object_static_return_seen_offset = len(state.seen_layout_variant_abis)
    if state.abis["variant"] is not None:
        # Gate cross-object contract
        state.layout_codegen._llvm_type_object_static_return_type(  # pyright: ignore[reportPrivateUsage, reportUnusedCallResult]
            state.variant_type, state.abis["variant"]
        )
    state.type_object_static_return_variant_abis = state.seen_layout_variant_abis[
        state.type_object_static_return_seen_offset :
    ]
    state.variant_ref_member_seen_offset = len(state.seen_layout_variant_abis)
    if state.abis["ref_nested_variant"] is not None:
        # Gate cross-object contract
        state.layout_codegen._llvm_variant_member_value_type(  # pyright: ignore[reportPrivateUsage, reportUnusedCallResult]
            state.ref_nested_variant_type,
            callable_storage_abi=state.abis["ref_nested_variant"],
        )
    state.variant_ref_member_variant_abis = state.seen_layout_variant_abis[
        state.variant_ref_member_seen_offset :
    ]
    state.vref_wrapper_seen_offset = len(state.seen_layout_variant_abis)
    state.method = state.HirFunction(
        name="callable_storage_abi_gate_vref_variant_return",
        params=[state.HirParam(name="self", type_annotation=state.int64_type)],
        return_type=state.variant_type,
        body=[],
    )
    # Gate cross-object contract
    state.layout_codegen._vref_clean_wrapper_function_type(  # pyright: ignore[reportPrivateUsage, reportUnusedCallResult]
        state.method
    )
    state.vref_wrapper_variant_abis = state.seen_layout_variant_abis[
        state.vref_wrapper_seen_offset :
    ]
    state.callable_thunk_return_layout_seen_offset = len(state.seen_layout_variant_member_abis)
    state.callable_thunk_return_member_seen_offset = len(state.seen_variant_member_value_abis)
    if state.abis["variant"] is not None:
        state.thunk_return_fn = state.ll.create_function(
            # Gate cross-object contract
            state.layout_codegen._llvm_module,  # pyright: ignore[reportPrivateUsage]
            # Gate cross-object contract
            state.ll.create_function_type(state.layout_codegen._void, []),  # pyright: ignore[reportPrivateUsage]
            "callable_storage_abi_gate_callable_thunk_variant_return",
        )
        state.block = state.thunk_return_fn.append_basic_block("entry")
        state.layout_codegen.set_codegen_builder(state.ll.create_ir_builder_at(state.block))
        state.source_return = state.variant_type.members[0]
        state.source_abi = state.clean_callable_storage_abi_for_type(
            state.source_return, classes=state.classes
        )
        state.value = state.ll.create_constant(
            # Gate cross-object contract
            state.layout_codegen._llvm_tuple_type_for_abi(  # pyright: ignore[reportPrivateUsage]
                state.source_return, callable_storage_abi=state.source_abi
            ),
            None,
        )
        state.source_func = state.HirFunction(
            name="callable_storage_abi_gate_thunk_actual",
            params=[],
            return_type=state.source_return,
            body=[],
        )
        state.target_callable_type = state.HirFuncType(params=[], return_type=state.variant_type)
        # Gate cross-object contract
        state.layout_codegen._adapt_callable_thunk_return(  # pyright: ignore[reportPrivateUsage, reportUnusedCallResult]
            state.value, state.source_func, state.target_callable_type
        )
        # Gate cross-object contract
        state.layout_codegen._builder.ret_void()  # pyright: ignore[reportPrivateUsage, reportUnusedCallResult]
    state.callable_thunk_return_layout_member_abis = state.seen_layout_variant_member_abis[
        state.callable_thunk_return_layout_seen_offset :
    ]
    state.callable_thunk_return_member_value_abis = state.seen_variant_member_value_abis[
        state.callable_thunk_return_member_seen_offset :
    ]
    state.function_signature_seen_offset = len(state.seen_layout_variant_abis)
    if state.abis["variant"] is not None:
        state.variant_param = state.MirVar(name="%value", type=state.variant_type)
        state.variant_param.callable_storage_abi = state.abis["variant"]
        state.variant_func = state.MirFunction(
            name="callable_storage_abi_gate_variant_signature",
            params=[state.variant_param],
            return_type=state.variant_type,
        )
        state.variant_func.return_callable_storage_abi = state.abis["variant"]
        # Gate cross-object contract
        state.layout_codegen._declare_function(state.variant_func)  # pyright: ignore[reportPrivateUsage]
    state.function_variant_signature_abis = state.seen_layout_variant_abis[
        state.function_signature_seen_offset :
    ]
    state.function_union_signature_seen_offset = len(state.seen_layout_variant_abis)
    state.union_signature_type = state.HirUnionType(members=list(state.variant_type.members))
    state.union_signature_abi = state.clean_callable_storage_abi_for_type(
        state.union_signature_type,
        classes=state.classes,
    )
    if state.union_signature_abi is not None:
        state.union_param = state.MirVar(name="%union_value", type=state.union_signature_type)
        state.union_param.callable_storage_abi = state.union_signature_abi
        state.union_func = state.MirFunction(
            name="callable_storage_abi_gate_union_signature",
            params=[state.union_param],
            return_type=state.union_signature_type,
        )
        state.union_func.return_callable_storage_abi = state.union_signature_abi
        # Gate cross-object contract
        state.layout_codegen._declare_function(state.union_func)  # pyright: ignore[reportPrivateUsage]
    state.function_union_signature_abis = state.seen_layout_variant_abis[
        state.function_union_signature_seen_offset :
    ]
    state.support_probe = state.MirLowerer()
    probe_classes = dict(state.classes)
    for synthetic_name in (
        "std_dict_values__i64_i64",
        "std_dict_items__i64_i64",
        "std_dict_key_iterator__i64_i64",
        "std_dict_value_iterator__i64_i64",
        "std_dict_item_iterator__i64_i64",
    ):
        synthetic_field = state.HirVarDecl(name="__index", type_annotation=state.int64_type)
        synthetic_field.resolved_type = state.int64_type
        synthetic_cls = HirClass(name=synthetic_name, members=[synthetic_field])
        synthetic_cls.direct_field_types = {"__index": state.int64_type}
        synthetic_cls.field_types = {"__index": state.int64_type}
        probe_classes[synthetic_name] = synthetic_cls
    state.support_probe._classes = probe_classes  # pyright: ignore[reportPrivateUsage]
    # Gate cross-object contract
    state.union_support_fast_path_ok = state.support_probe._type_supports_zero_cost_fast_path(  # pyright: ignore[reportPrivateUsage]
        state.union_signature_type
    # Gate cross-object contract
    ) and state.support_probe._runtime_container_element_supports_zero_cost_fast_path(  # pyright: ignore[reportPrivateUsage]
        state.union_signature_type
    )
    state.dict_values_view_type = state.HirUnresolvedType(name="std_dict_values__i64_i64")
    state.dict_items_view_type = state.HirUnresolvedType(name="std_dict_items__i64_i64")
    state.dict_iterator_type = state.HirUnresolvedType(name="std_dict_key_iterator__i64_i64")
    state.dict_values_iterator_type = state.HirUnresolvedType(
        name="std_dict_value_iterator__i64_i64"
    )
    state.dict_items_iterator_type = state.HirUnresolvedType(
        name="std_dict_item_iterator__i64_i64"
    )
