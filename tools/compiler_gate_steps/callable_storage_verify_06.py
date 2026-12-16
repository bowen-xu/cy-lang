"""Implementation of a compiler gate stage."""

from __future__ import annotations

from typing import Protocol

from cyc.hir.declaration_nodes import HirFunction, HirParam
from cyc.hir.nodes import HirType
from cyc.mir.callable_storage_abi import CallableStorageAbi
from cyc.mir.ir import MirInstr, MirVar, Opcode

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


class _Ll(Protocol):
    def create_function_type(self, return_type: object, arg_types: list[object]) -> object:
        """Build a backend function type."""

        ...

    def create_function(self, module: object, function_type: object, name: str) -> _Function:
        """Create a backend function."""

        ...

    def create_ir_builder_at(self, block: _Block) -> _Builder:
        """Create a builder at a basic block."""

        ...

    def create_constant(self, value_type: object, value: object) -> object:
        """Create a backend constant."""

        ...

    def create_pointer_type(self, value_type: object) -> object:
        """Create a pointer type."""

        ...


class _CodeGen(Protocol):
    _llvm_module: object
    _void: object
    _int8: object
    _vref_type: object
    _builder: _Builder

    def set_codegen_builder(self, builder: _Builder) -> None:
        """Install a temporary builder."""

        ...

    def _bind_mir_var(self, var: MirVar, value: object) -> None:
        """Bind a MIR variable."""

        ...

    def _llvm_variant_type(
        self,
        hir_type: HirType,
        *,
        callable_storage_abi: CallableStorageAbi | None,
    ) -> object:
        """Resolve a variant LLVM type."""

        ...

    def _llvm_type_for_callable_storage_abi(
        self, hir_type: HirType, callable_storage_abi: CallableStorageAbi | None
    ) -> object:
        """Resolve an LLVM type from callable-storage metadata."""

        ...

    def _emit_llvm_function_call(
        self, instruction: MirInstr, callee: object, args: list[MirVar]
    ) -> object:
        """Emit a direct callable-storage call."""

        ...

    def _get_invoke_arg(self, var: MirVar, *, target_type: object) -> object:
        """Materialize an invoke argument."""

        ...

    def _emit_vref_dynamic_call(
        self, instruction: MirInstr, receiver: object, payload: dict[str, object]
    ) -> object:
        """Emit a vref dynamic call."""

        ...

    def _type_object_dispatch_arg_value(self, var: MirVar) -> object:
        """Materialize a type-object dispatch argument."""

        ...

    def _object_lifecycle_arg_value(self, var: MirVar) -> object:
        """Materialize an object-lifecycle argument."""

        ...


class _CallableStorageVerifyState(Protocol):
    """State contract for callable-storage ABI probe construction."""

    abis: dict[str, CallableStorageAbi | None]
    ll: _Ll
    layout_codegen: _CodeGen
    MirVar: type[MirVar]
    MirInstr: type[MirInstr]
    Opcode: type[Opcode]
    HirFunction: type[HirFunction]
    HirParam: type[HirParam]
    variant_type: HirType
    list_tuple_type: HirType
    dict_tuple_type: HirType
    set_tuple_type: HirType
    array_tuple_type: HirType
    int64_type: HirType
    container_ptr: object
    seen_variant_copy_member_abis: list[str]
    seen_container_retain_abis: list[str]
    seen_array_retain_abis: list[str]
    seen_layout_variant_abis: list[str]
    seen_vref_dynamic_return_bindings: list[object]
    call_arg_variant_seen_offset: int
    call_arg_container_seen_offset: int
    call_arg_array_seen_offset: int
    invoke_arg_variant_seen_offset: int
    invoke_arg_container_seen_offset: int
    invoke_arg_array_seen_offset: int
    vref_call_arg_variant_seen_offset: int
    vref_call_arg_container_seen_offset: int
    vref_call_arg_array_seen_offset: int
    vref_dynamic_return_seen_offset: int
    vref_dynamic_return_binding_seen_offset: int
    type_object_arg_variant_seen_offset: int
    type_object_arg_container_seen_offset: int
    type_object_arg_array_seen_offset: int
    object_lifecycle_arg_variant_seen_offset: int
    object_lifecycle_arg_container_seen_offset: int
    object_lifecycle_arg_array_seen_offset: int
    array_initializer_variant_seen_offset: int
    array_initializer_container_seen_offset: int
    caller: _Function
    callee: _Function
    invoke_fn: _Function
    vref_fn: _Function
    vref_return_fn: _Function
    dispatch_fn: _Function
    object_fn: _Function
    block: _Block
    variant_arg: MirVar
    list_arg: MirVar
    dict_arg: MirVar
    set_arg: MirVar
    array_arg: MirVar
    result: MirVar
    method: HirFunction
    call_arg_variant_member_abis: list[str]
    call_arg_container_abis: list[str]
    call_arg_array_abis: list[str]
    invoke_arg_variant_member_abis: list[str]
    invoke_arg_container_abis: list[str]
    invoke_arg_array_abis: list[str]
    vref_call_arg_variant_member_abis: list[str]
    vref_call_arg_container_abis: list[str]
    vref_call_arg_array_abis: list[str]
    vref_dynamic_return_variant_abis: list[str]
    vref_dynamic_return_bindings: list[object]
    type_object_arg_variant_member_abis: list[str]
    type_object_arg_container_abis: list[str]
    type_object_arg_array_abis: list[str]
    object_lifecycle_arg_variant_member_abis: list[str]
    object_lifecycle_arg_container_abis: list[str]
    object_lifecycle_arg_array_abis: list[str]


def run(state: _CallableStorageVerifyState) -> object:
    """Execute the current gate stage.

    Args:
        state: Shared state for the gate stage.

    Returns:
        Updated gate state.
    """
    if state.abis["variant"] is not None:
        state.caller = state.ll.create_function(
            # Gate cross-object contract
            state.layout_codegen._llvm_module,  # pyright: ignore[reportPrivateUsage]
            # Gate cross-object contract
            state.ll.create_function_type(state.layout_codegen._void, []),  # pyright: ignore[reportPrivateUsage]
            "callable_storage_abi_gate_call_args",
        )
        state.block = state.caller.append_basic_block("entry")
        state.layout_codegen.set_codegen_builder(state.ll.create_ir_builder_at(state.block))
        state.variant_arg = state.MirVar(name="%call_variant", type=state.variant_type)
        state.variant_arg.callable_storage_abi = state.abis["variant"]
        # gate cross-object contract
        state.layout_codegen._bind_mir_var(  # pyright: ignore[reportPrivateUsage]
            state.variant_arg,
            state.ll.create_constant(
                # gate cross-object contract
                state.layout_codegen._llvm_variant_type(  # pyright: ignore[reportPrivateUsage]
                    state.variant_type, callable_storage_abi=state.abis["variant"]
                ),
                None,
            ),
        )
        state.list_arg = state.MirVar(name="%call_list", type=state.list_tuple_type)
        state.list_arg.callable_storage_abi = state.abis["list_tuple"]
        state.dict_arg = state.MirVar(name="%call_dict", type=state.dict_tuple_type)
        state.dict_arg.callable_storage_abi = state.abis["dict_tuple"]
        state.set_arg = state.MirVar(name="%call_set", type=state.set_tuple_type)
        state.set_arg.callable_storage_abi = state.abis["set_tuple"]
        state.array_arg = state.MirVar(name="%call_array", type=state.array_tuple_type)
        state.array_arg.callable_storage_abi = state.abis["array_tuple"]
        for arg, arg_type, arg_abi in (
            (state.list_arg, state.list_tuple_type, state.abis["list_tuple"]),
            (state.dict_arg, state.dict_tuple_type, state.abis["dict_tuple"]),
            (state.set_arg, state.set_tuple_type, state.abis["set_tuple"]),
        ):
            # gate cross-object contract
            state.layout_codegen._bind_mir_var(  # pyright: ignore[reportPrivateUsage]
                arg,
                state.ll.create_constant(
                    # gate cross-object contract
                    state.layout_codegen._llvm_type_for_callable_storage_abi(  # pyright: ignore[reportPrivateUsage]
                        arg_type, arg_abi
                    ),
                    None,
                ),
            )
        # gate cross-object contract
        state.layout_codegen._bind_mir_var(  # pyright: ignore[reportPrivateUsage]
            state.array_arg,
            state.ll.create_constant(
                # gate cross-object contract
                state.layout_codegen._llvm_type_for_callable_storage_abi(  # pyright: ignore[reportPrivateUsage]
                    state.array_tuple_type, state.abis["array_tuple"]
                ),
                None,
            ),
        )
        state.callee = state.ll.create_function(
            # gate cross-object contract
            state.layout_codegen._llvm_module,  # pyright: ignore[reportPrivateUsage]
            state.ll.create_function_type(
                # gate cross-object contract
                state.layout_codegen._void,  # pyright: ignore[reportPrivateUsage]
                [
                    # gate cross-object contract
                    state.layout_codegen._llvm_type_for_callable_storage_abi(  # pyright: ignore[reportPrivateUsage]
                        state.variant_type, state.abis["variant"]
                    ),
                    # gate cross-object contract
                    state.layout_codegen._llvm_type_for_callable_storage_abi(  # pyright: ignore[reportPrivateUsage]
                        state.list_tuple_type, state.abis["list_tuple"]
                    ),
                    # gate cross-object contract
                    state.layout_codegen._llvm_type_for_callable_storage_abi(  # pyright: ignore[reportPrivateUsage]
                        state.dict_tuple_type, state.abis["dict_tuple"]
                    ),
                    # gate cross-object contract
                    state.layout_codegen._llvm_type_for_callable_storage_abi(  # pyright: ignore[reportPrivateUsage]
                        state.set_tuple_type, state.abis["set_tuple"]
                    ),
                    # gate cross-object contract
                    state.layout_codegen._llvm_type_for_callable_storage_abi(  # pyright: ignore[reportPrivateUsage]
                        state.array_tuple_type, state.abis["array_tuple"]
                    ),
                ],
            ),
            "callable_storage_abi_gate_call_target",
        )
        # gate cross-object contract
        state.layout_codegen._emit_llvm_function_call(  # pyright: ignore[reportPrivateUsage, reportUnusedCallResult]
            state.MirInstr(opcode=state.Opcode.CALL),
            state.callee,
            [
                state.variant_arg,
                state.list_arg,
                state.dict_arg,
                state.set_arg,
                state.array_arg,
            ],
        )
        # gate cross-object contract
        state.layout_codegen._builder.ret_void()  # pyright: ignore[reportPrivateUsage, reportUnusedCallResult]
    state.call_arg_variant_member_abis = state.seen_variant_copy_member_abis[
        state.call_arg_variant_seen_offset :
    ]
    state.call_arg_container_abis = state.seen_container_retain_abis[
        state.call_arg_container_seen_offset :
    ]
    state.call_arg_array_abis = state.seen_array_retain_abis[state.call_arg_array_seen_offset :]
    state.invoke_arg_variant_seen_offset = len(state.seen_variant_copy_member_abis)
    state.invoke_arg_container_seen_offset = len(state.seen_container_retain_abis)
    state.invoke_arg_array_seen_offset = len(state.seen_array_retain_abis)
    if state.abis["variant"] is not None:
        state.invoke_fn = state.ll.create_function(
            # gate cross-object contract
            state.layout_codegen._llvm_module,  # pyright: ignore[reportPrivateUsage]
            # gate cross-object contract
            state.ll.create_function_type(state.layout_codegen._void, []),  # pyright: ignore[reportPrivateUsage]
            "callable_storage_abi_gate_invoke_args",
        )
        state.block = state.invoke_fn.append_basic_block("entry")
        state.layout_codegen.set_codegen_builder(state.ll.create_ir_builder_at(state.block))
        state.variant_arg = state.MirVar(name="%invoke_variant", type=state.variant_type)
        state.variant_arg.callable_storage_abi = state.abis["variant"]
        # gate cross-object contract
        state.layout_codegen._bind_mir_var(  # pyright: ignore[reportPrivateUsage]
            state.variant_arg,
            state.ll.create_constant(
                # gate cross-object contract
                state.layout_codegen._llvm_variant_type(  # pyright: ignore[reportPrivateUsage]
                    state.variant_type, callable_storage_abi=state.abis["variant"]
                ),
                None,
            ),
        )
        state.list_arg = state.MirVar(name="%invoke_list", type=state.list_tuple_type)
        state.list_arg.callable_storage_abi = state.abis["list_tuple"]
        state.dict_arg = state.MirVar(name="%invoke_dict", type=state.dict_tuple_type)
        state.dict_arg.callable_storage_abi = state.abis["dict_tuple"]
        state.set_arg = state.MirVar(name="%invoke_set", type=state.set_tuple_type)
        state.set_arg.callable_storage_abi = state.abis["set_tuple"]
        state.array_arg = state.MirVar(name="%invoke_array", type=state.array_tuple_type)
        state.array_arg.callable_storage_abi = state.abis["array_tuple"]
        for arg, arg_type, arg_abi in (
            (state.list_arg, state.list_tuple_type, state.abis["list_tuple"]),
            (state.dict_arg, state.dict_tuple_type, state.abis["dict_tuple"]),
            (state.set_arg, state.set_tuple_type, state.abis["set_tuple"]),
        ):
            # gate cross-object contract
            state.layout_codegen._bind_mir_var(  # pyright: ignore[reportPrivateUsage]
                arg,
                state.ll.create_constant(
                    # gate cross-object contract
                    state.layout_codegen._llvm_type_for_callable_storage_abi(  # pyright: ignore[reportPrivateUsage]
                        arg_type, arg_abi
                    ),
                    None,
                ),
            )
        # gate cross-object contract
        state.layout_codegen._bind_mir_var(  # pyright: ignore[reportPrivateUsage]
            state.array_arg,
            state.ll.create_constant(
                # gate cross-object contract
                state.layout_codegen._llvm_type_for_callable_storage_abi(  # pyright: ignore[reportPrivateUsage]
                    state.array_tuple_type, state.abis["array_tuple"]
                ),
                None,
            ),
        )
        # gate cross-object contract
        state.layout_codegen._get_invoke_arg(  # pyright: ignore[reportPrivateUsage, reportUnusedCallResult]
            state.variant_arg,
            # gate cross-object contract
            target_type=state.layout_codegen._llvm_type_for_callable_storage_abi(  # pyright: ignore[reportPrivateUsage]
                state.variant_type, state.abis["variant"]
            ),
        )
        for arg, arg_type, arg_abi in (
            (state.list_arg, state.list_tuple_type, state.abis["list_tuple"]),
            (state.dict_arg, state.dict_tuple_type, state.abis["dict_tuple"]),
            (state.set_arg, state.set_tuple_type, state.abis["set_tuple"]),
        ):
            # gate cross-object contract
            state.layout_codegen._get_invoke_arg(  # pyright: ignore[reportPrivateUsage, reportUnusedCallResult]
                arg,
                # gate cross-object contract
                target_type=state.layout_codegen._llvm_type_for_callable_storage_abi(  # pyright: ignore[reportPrivateUsage]
                    arg_type, arg_abi
                ),
            )
        # gate cross-object contract
        state.layout_codegen._get_invoke_arg(  # pyright: ignore[reportPrivateUsage, reportUnusedCallResult]
            state.array_arg,
            # gate cross-object contract
            target_type=state.layout_codegen._llvm_type_for_callable_storage_abi(  # pyright: ignore[reportPrivateUsage]
                state.array_tuple_type, state.abis["array_tuple"]
            ),
        )
        # gate cross-object contract
        state.layout_codegen._builder.ret_void()  # pyright: ignore[reportPrivateUsage, reportUnusedCallResult]
    state.invoke_arg_variant_member_abis = state.seen_variant_copy_member_abis[
        state.invoke_arg_variant_seen_offset :
    ]
    state.invoke_arg_container_abis = state.seen_container_retain_abis[
        state.invoke_arg_container_seen_offset :
    ]
    state.invoke_arg_array_abis = state.seen_array_retain_abis[state.invoke_arg_array_seen_offset :]
    state.vref_call_arg_variant_seen_offset = len(state.seen_variant_copy_member_abis)
    state.vref_call_arg_container_seen_offset = len(state.seen_container_retain_abis)
    state.vref_call_arg_array_seen_offset = len(state.seen_array_retain_abis)
    if state.abis["variant"] is not None:
        state.vref_fn = state.ll.create_function(
            # gate cross-object contract
            state.layout_codegen._llvm_module,  # pyright: ignore[reportPrivateUsage]
            # gate cross-object contract
            state.ll.create_function_type(state.layout_codegen._void, []),  # pyright: ignore[reportPrivateUsage]
            "callable_storage_abi_gate_vref_call_args",
        )
        state.block = state.vref_fn.append_basic_block("entry")
        state.layout_codegen.set_codegen_builder(state.ll.create_ir_builder_at(state.block))
        state.variant_arg = state.MirVar(name="%vref_call_variant", type=state.variant_type)
        state.variant_arg.callable_storage_abi = state.abis["variant"]
        # gate cross-object contract
        state.layout_codegen._bind_mir_var(  # pyright: ignore[reportPrivateUsage]
            state.variant_arg,
            state.ll.create_constant(
                # gate cross-object contract
                state.layout_codegen._llvm_variant_type(  # pyright: ignore[reportPrivateUsage]
                    state.variant_type, callable_storage_abi=state.abis["variant"]
                ),
                None,
            ),
        )
        state.list_arg = state.MirVar(name="%vref_call_list", type=state.list_tuple_type)
        state.list_arg.callable_storage_abi = state.abis["list_tuple"]
        state.dict_arg = state.MirVar(name="%vref_call_dict", type=state.dict_tuple_type)
        state.dict_arg.callable_storage_abi = state.abis["dict_tuple"]
        state.set_arg = state.MirVar(name="%vref_call_set", type=state.set_tuple_type)
        state.set_arg.callable_storage_abi = state.abis["set_tuple"]
        state.array_arg = state.MirVar(name="%vref_call_array", type=state.array_tuple_type)
        state.array_arg.callable_storage_abi = state.abis["array_tuple"]
        for arg, arg_type, arg_abi in (
            (state.list_arg, state.list_tuple_type, state.abis["list_tuple"]),
            (state.dict_arg, state.dict_tuple_type, state.abis["dict_tuple"]),
            (state.set_arg, state.set_tuple_type, state.abis["set_tuple"]),
        ):
            # gate cross-object contract
            state.layout_codegen._bind_mir_var(  # pyright: ignore[reportPrivateUsage]
                arg,
                state.ll.create_constant(
                    # gate cross-object contract
                    state.layout_codegen._llvm_type_for_callable_storage_abi(  # pyright: ignore[reportPrivateUsage]
                        arg_type, arg_abi
                    ),
                    None,
                ),
            )
        # gate cross-object contract
        state.layout_codegen._bind_mir_var(  # pyright: ignore[reportPrivateUsage]
            state.array_arg,
            state.ll.create_constant(
                # gate cross-object contract
                state.layout_codegen._llvm_type_for_callable_storage_abi(  # pyright: ignore[reportPrivateUsage]
                    state.array_tuple_type, state.abis["array_tuple"]
                ),
                None,
            ),
        )
        state.method = state.HirFunction(
            name="callable_storage_abi_gate_vref_call",
            params=[
                state.HirParam(name="self", type_annotation=state.int64_type),
                state.HirParam(name="payload", type_annotation=state.variant_type),
                state.HirParam(name="items", type_annotation=state.list_tuple_type),
                state.HirParam(name="mapping", type_annotation=state.dict_tuple_type),
                state.HirParam(name="seen", type_annotation=state.set_tuple_type),
                state.HirParam(name="array_items", type_annotation=state.array_tuple_type),
            ],
            return_type=None,
            body=[],
        )
        # gate cross-object contract
        state.layout_codegen._emit_vref_dynamic_call(  # pyright: ignore[reportPrivateUsage, reportUnusedCallResult]
            state.MirInstr(opcode=state.Opcode.VREF_CALL),
            # gate cross-object contract
            state.ll.create_constant(state.layout_codegen._vref_type, None),  # pyright: ignore[reportPrivateUsage]
            {
                "method": state.method,
                "args": [
                    state.variant_arg,
                    state.list_arg,
                    state.dict_arg,
                    state.set_arg,
                    state.array_arg,
                ],
                "vref_abi": "clean",
            },
        )
        # gate cross-object contract
        if not state.layout_codegen._builder.block.is_terminated:  # pyright: ignore[reportPrivateUsage]
            # gate cross-object contract
            state.layout_codegen._builder.ret_void()  # pyright: ignore[reportPrivateUsage, reportUnusedCallResult]
    state.vref_call_arg_variant_member_abis = state.seen_variant_copy_member_abis[
        state.vref_call_arg_variant_seen_offset :
    ]
    state.vref_call_arg_container_abis = state.seen_container_retain_abis[
        state.vref_call_arg_container_seen_offset :
    ]
    state.vref_call_arg_array_abis = state.seen_array_retain_abis[
        state.vref_call_arg_array_seen_offset :
    ]
    state.vref_dynamic_return_seen_offset = len(state.seen_layout_variant_abis)
    state.vref_dynamic_return_binding_seen_offset = len(state.seen_vref_dynamic_return_bindings)
    if state.abis["variant"] is not None:
        state.vref_return_fn = state.ll.create_function(
            # gate cross-object contract
            state.layout_codegen._llvm_module,  # pyright: ignore[reportPrivateUsage]
            # Gate cross-object contract
            state.ll.create_function_type(state.layout_codegen._void, []),  # pyright: ignore[reportPrivateUsage]
            "callable_storage_abi_gate_vref_return",
        )
        state.block = state.vref_return_fn.append_basic_block("entry")
        state.layout_codegen.set_codegen_builder(state.ll.create_ir_builder_at(state.block))
        state.result = state.MirVar(name="%vref_dynamic_return_result", type=state.variant_type)
        state.result.callable_storage_abi = state.abis["variant"]
        state.method = state.HirFunction(
            name="callable_storage_abi_gate_vref_return",
            params=[state.HirParam(name="self", type_annotation=state.int64_type)],
            return_type=state.variant_type,
            body=[],
        )
        # Gate cross-object contract
        state.layout_codegen._emit_vref_dynamic_call(  # pyright: ignore[reportPrivateUsage, reportUnusedCallResult]
            state.MirInstr(opcode=state.Opcode.VREF_CALL, dest=state.result),
            # Gate cross-object contract
            state.ll.create_constant(state.layout_codegen._vref_type, None),  # pyright: ignore[reportPrivateUsage]
            {"method": state.method, "args": [], "vref_abi": "clean"},
        )
        # Gate cross-object contract
        if not state.layout_codegen._builder.block.is_terminated:  # pyright: ignore[reportPrivateUsage]
            # Gate cross-object contract
            state.layout_codegen._builder.ret_void()  # pyright: ignore[reportPrivateUsage, reportUnusedCallResult]
    state.vref_dynamic_return_variant_abis = state.seen_layout_variant_abis[
        state.vref_dynamic_return_seen_offset :
    ]
    state.vref_dynamic_return_bindings = state.seen_vref_dynamic_return_bindings[
        state.vref_dynamic_return_binding_seen_offset :
    ]
    state.type_object_arg_variant_seen_offset = len(state.seen_variant_copy_member_abis)
    state.type_object_arg_container_seen_offset = len(state.seen_container_retain_abis)
    state.type_object_arg_array_seen_offset = len(state.seen_array_retain_abis)
    if state.abis["variant"] is not None:
        state.dispatch_fn = state.ll.create_function(
            # Gate cross-object contract
            state.layout_codegen._llvm_module,  # pyright: ignore[reportPrivateUsage]
            # Gate cross-object contract
            state.ll.create_function_type(state.layout_codegen._void, []),  # pyright: ignore[reportPrivateUsage]
            "callable_storage_abi_gate_type_object_args",
        )
        state.block = state.dispatch_fn.append_basic_block("entry")
        state.layout_codegen.set_codegen_builder(state.ll.create_ir_builder_at(state.block))
        state.variant_arg = state.MirVar(name="%type_object_variant", type=state.variant_type)
        state.variant_arg.callable_storage_abi = state.abis["variant"]
        # Gate cross-object contract
        state.layout_codegen._bind_mir_var(  # pyright: ignore[reportPrivateUsage]
            state.variant_arg,
            state.ll.create_constant(
                # Gate cross-object contract
                state.layout_codegen._llvm_variant_type(  # pyright: ignore[reportPrivateUsage]
                    state.variant_type, callable_storage_abi=state.abis["variant"]
                ),
                None,
            ),
        )
        state.list_arg = state.MirVar(name="%type_object_list", type=state.list_tuple_type)
        state.list_arg.callable_storage_abi = state.abis["list_tuple"]
        state.dict_arg = state.MirVar(name="%type_object_dict", type=state.dict_tuple_type)
        state.dict_arg.callable_storage_abi = state.abis["dict_tuple"]
        state.set_arg = state.MirVar(name="%type_object_set", type=state.set_tuple_type)
        state.set_arg.callable_storage_abi = state.abis["set_tuple"]
        state.array_arg = state.MirVar(name="%type_object_array", type=state.array_tuple_type)
        state.array_arg.callable_storage_abi = state.abis["array_tuple"]
        for arg in (state.list_arg, state.dict_arg, state.set_arg):
            # Gate cross-object contract
            state.layout_codegen._bind_mir_var(arg, state.container_ptr)  # pyright: ignore[reportPrivateUsage]
        # Gate cross-object contract
        state.layout_codegen._bind_mir_var(  # pyright: ignore[reportPrivateUsage]
            state.array_arg,
            state.ll.create_constant(
                # Gate cross-object contract
                state.layout_codegen._llvm_type_for_callable_storage_abi(  # pyright: ignore[reportPrivateUsage]
                    state.array_tuple_type, state.abis["array_tuple"]
                ),
                None,
            ),
        )
        for arg in (
            state.variant_arg,
            state.list_arg,
            state.dict_arg,
            state.set_arg,
            state.array_arg,
        ):
            # Gate cross-object contract
            state.layout_codegen._type_object_dispatch_arg_value(arg)  # pyright: ignore[reportPrivateUsage, reportUnusedCallResult]
        # Gate cross-object contract
        state.layout_codegen._builder.ret_void()  # pyright: ignore[reportPrivateUsage, reportUnusedCallResult]
    state.type_object_arg_variant_member_abis = state.seen_variant_copy_member_abis[
        state.type_object_arg_variant_seen_offset :
    ]
    state.type_object_arg_container_abis = state.seen_container_retain_abis[
        state.type_object_arg_container_seen_offset :
    ]
    state.type_object_arg_array_abis = state.seen_array_retain_abis[
        state.type_object_arg_array_seen_offset :
    ]
    state.object_lifecycle_arg_variant_seen_offset = len(state.seen_variant_copy_member_abis)
    state.object_lifecycle_arg_container_seen_offset = len(state.seen_container_retain_abis)
    state.object_lifecycle_arg_array_seen_offset = len(state.seen_array_retain_abis)
    if state.abis["variant"] is not None:
        state.object_fn = state.ll.create_function(
            # Gate cross-object contract
            state.layout_codegen._llvm_module,  # pyright: ignore[reportPrivateUsage]
            # Gate cross-object contract
            state.ll.create_function_type(state.layout_codegen._void, []),  # pyright: ignore[reportPrivateUsage]
            "callable_storage_abi_gate_object_lifecycle_args",
        )
        state.block = state.object_fn.append_basic_block("entry")
        state.layout_codegen.set_codegen_builder(state.ll.create_ir_builder_at(state.block))
        state.variant_arg = state.MirVar(name="%object_variant", type=state.variant_type)
        state.variant_arg.callable_storage_abi = state.abis["variant"]
        # Gate cross-object contract
        state.layout_codegen._bind_mir_var(  # pyright: ignore[reportPrivateUsage]
            state.variant_arg,
            state.ll.create_constant(
                # Gate cross-object contract
                state.layout_codegen._llvm_variant_type(  # pyright: ignore[reportPrivateUsage]
                    state.variant_type, callable_storage_abi=state.abis["variant"]
                ),
                None,
            ),
        )
        state.list_arg = state.MirVar(name="%object_list", type=state.list_tuple_type)
        state.list_arg.callable_storage_abi = state.abis["list_tuple"]
        state.dict_arg = state.MirVar(name="%object_dict", type=state.dict_tuple_type)
        state.dict_arg.callable_storage_abi = state.abis["dict_tuple"]
        state.set_arg = state.MirVar(name="%object_set", type=state.set_tuple_type)
        state.set_arg.callable_storage_abi = state.abis["set_tuple"]
        state.array_arg = state.MirVar(name="%object_array", type=state.array_tuple_type)
        state.array_arg.callable_storage_abi = state.abis["array_tuple"]
        for arg in (state.list_arg, state.dict_arg, state.set_arg):
            # Gate cross-object contract
            state.layout_codegen._bind_mir_var(arg, state.container_ptr)  # pyright: ignore[reportPrivateUsage]
        # Gate cross-object contract
        state.layout_codegen._bind_mir_var(  # pyright: ignore[reportPrivateUsage]
            state.array_arg,
            state.ll.create_constant(
                # Gate cross-object contract
                state.layout_codegen._llvm_type_for_callable_storage_abi(  # pyright: ignore[reportPrivateUsage]
                    state.array_tuple_type, state.abis["array_tuple"]
                ),
                None,
            ),
        )
        for arg in (
            state.variant_arg,
            state.list_arg,
            state.dict_arg,
            state.set_arg,
            state.array_arg,
        ):
            # Gate cross-object contract
            state.layout_codegen._object_lifecycle_arg_value(arg)  # pyright: ignore[reportPrivateUsage, reportUnusedCallResult]
        # Gate cross-object contract
        state.layout_codegen._builder.ret_void()  # pyright: ignore[reportPrivateUsage, reportUnusedCallResult]
    state.object_lifecycle_arg_variant_member_abis = state.seen_variant_copy_member_abis[
        state.object_lifecycle_arg_variant_seen_offset :
    ]
    state.object_lifecycle_arg_container_abis = state.seen_container_retain_abis[
        state.object_lifecycle_arg_container_seen_offset :
    ]
    state.object_lifecycle_arg_array_abis = state.seen_array_retain_abis[
        state.object_lifecycle_arg_array_seen_offset :
    ]
    state.array_initializer_variant_seen_offset = len(state.seen_variant_copy_member_abis)
    state.array_initializer_container_seen_offset = len(state.seen_container_retain_abis)
