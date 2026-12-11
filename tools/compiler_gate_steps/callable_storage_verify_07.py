"""Stage implementation for the compiler gate."""

from __future__ import annotations

from collections.abc import Callable
from typing import Protocol, cast

from cyc.hir.type_nodes import HirArrayType, HirTupleType, HirType, HirVariantType
from cyc.mir.callable_storage_abi import CallableStorageAbi
from cyc.mir.ir import MirInstr, MirOperand, MirVar, Opcode

__all__: list[str] = []


class _Block(Protocol):
    """Declare the basic-block interface required by the gate probe."""


class _Builder(Protocol):
    """Declare the builder interface required by the gate probe."""

    def alloca(self, value_type: object, *, name: str) -> object:
        """Allocate temporary storage for the store probe."""

        ...

    def ret_void(self) -> object:
        """Emit a void return."""

        ...


class _Function(Protocol):
    """Declare the backend function interface required by the gate probe."""

    def append_basic_block(self, name: str) -> _Block:
        """Create a basic block."""

        ...


class _Ll(Protocol):
    """Declare the minimal LLVM provider interface required by the gate probe."""

    def create_function_type(self, return_type: object, arg_types: list[object]) -> object:
        """Construct a backend function type."""

        ...

    def create_function(self, module: object, function_type: object, name: str) -> _Function:
        """Create a backend function."""

        ...

    def create_ir_builder_at(self, block: _Block) -> _Builder:
        """Create a builder positioned at the basic block."""

        ...

    def create_constant(self, value_type: object, value: object) -> object:
        """Create a backend constant."""

        ...

    def create_pointer_type(self, value_type: object) -> object:
        """Create a backend pointer type."""

        ...


class _CodeGen(Protocol):
    """Declare the codegen capabilities used by this stage rather than the full facade."""

    _llvm_module: object
    _void: object
    _int8: object
    _builder: _Builder

    def set_codegen_builder(self, builder: _Builder) -> None:
        """Install a temporary builder."""

        ...

    def _bind_mir_var(self, variable: MirVar, value: object) -> object:
        """Bind a MIR variable."""

        ...

    def _llvm_variant_type(
        self,
        hir_type: HirType,
        *,
        callable_storage_abi: CallableStorageAbi | None,
    ) -> object:
        """Resolve the variant LLVM type."""

        ...

    def _llvm_clean_callable_type(self, hir_type: HirType) -> object:
        """Resolve the clean callable LLVM type."""

        ...

    def _llvm_type_for_callable_storage_abi(
        self, hir_type: HirType, callable_storage_abi: CallableStorageAbi | None
    ) -> object:
        """Resolve the LLVM type according to the callable storage ABI."""

        ...

    def _emit_new_array(self, instruction: MirInstr) -> None:
        """Emit array construction."""

        ...

    def _emit_variant_new(self, instruction: MirInstr) -> None:
        """Emit variant construction."""

        ...

    def _emit_memory_instr(self, instruction: MirInstr) -> bool:
        """Emit a memory instruction."""

        ...


class _CallableStorageVerifyState(Protocol):
    """Explicit state contract consumed by the current gate stage."""

    abis: dict[str, CallableStorageAbi | None]
    ll: _Ll
    layout_codegen: _CodeGen
    MirVar: type[MirVar]
    MirInstr: type[MirInstr]
    MirOperand: type[MirOperand]
    Opcode: type[Opcode]
    HirArrayType: type[HirArrayType]
    HirTupleType: type[HirTupleType]
    HirVariantType: type[HirVariantType]
    clean_callable_storage_abi_for_type: Callable[[HirType], CallableStorageAbi | None]
    callable_int: HirType
    int64_type: HirType
    variant_type: HirType
    list_tuple_type: HirType
    dict_tuple_type: HirType
    set_tuple_type: HirType
    array_tuple_type: HirType
    container_ptr: object
    block: _Block
    array_fn: _Function
    variant_new_fn: _Function
    variant_selected_fn: _Function
    store_fn: _Function
    store_target_fn: _Function
    variant_arg: MirVar
    list_arg: MirVar
    dict_arg: MirVar
    set_arg: MirVar
    source: MirVar
    dest: MirVar
    variant_source: MirVar
    list_source: MirVar
    dict_source: MirVar
    set_source: MirVar
    variant_target: MirVar
    tuple_source: MirVar
    tuple_target: MirVar
    variant_llvm_type: object
    tuple_llvm_type: object
    seen_variant_copy_member_abis: list[str]
    seen_container_retain_abis: list[str]
    seen_array_retain_abis: list[str]
    seen_variant_member_value_abis: list[str]
    seen_tuple_copy_abis: list[str]
    seen_container_cleanup_abis: list[str]
    array_initializer_variant_seen_offset: int
    array_initializer_container_seen_offset: int
    array_initializer_variant_member_abis: list[str]
    array_initializer_container_abis: list[str]
    variant_new_member_variant_seen_offset: int
    variant_new_member_container_seen_offset: int
    variant_new_member_variant_abis: list[str]
    variant_new_member_container_abis: list[str]
    variant_selected_member_seen_offset: int
    variant_selected_member_value_abis: list[str]
    store_source_variant_seen_offset: int
    store_source_container_seen_offset: int
    store_source_array_seen_offset: int
    store_source_variant_member_abis: list[str]
    store_source_container_abis: list[str]
    store_source_array_abis: list[str]
    store_target_fallback_tuple_seen_offset: int
    store_target_fallback_variant_seen_offset: int
    store_target_fallback_container_seen_offset: int
    store_target_fallback_array_seen_offset: int
    store_target_fallback_tuple_abis: list[str]
    store_target_fallback_variant_member_abis: list[str]
    store_target_fallback_container_abis: list[str]
    store_target_fallback_array_abis: list[str]
    container_cleanup_seen_offset: int


def run(state: _CallableStorageVerifyState) -> object:
    """Execute the current gate stage.

    Args:
        state: Shared state for the gate stage.

    Returns:
        Updated gate state.
    """
    if state.abis["variant"] is not None:
        state.array_fn = state.ll.create_function(
            # Cross-object gate contract
            state.layout_codegen._llvm_module,  # pyright: ignore[reportPrivateUsage]
            state.ll.create_function_type(
                # Cross-object gate contract
                state.layout_codegen._void,  # pyright: ignore[reportPrivateUsage]
                [],
            ),
            "callable_storage_abi_gate_array_initializer_values",
        )
        state.block = state.array_fn.append_basic_block("entry")
        state.layout_codegen.set_codegen_builder(state.ll.create_ir_builder_at(state.block))
        state.variant_arg = state.MirVar(name="%array_variant", type=state.variant_type)
        # Cross-object gate contract
        state.layout_codegen._bind_mir_var(  # pyright: ignore[reportPrivateUsage, reportUnusedCallResult]
            state.variant_arg,
            state.ll.create_constant(
                # Cross-object gate contract
                state.layout_codegen._llvm_variant_type(  # pyright: ignore[reportPrivateUsage]
                    state.variant_type, callable_storage_abi=state.abis["variant"]
                ),
                None,
            ),
        )
        state.list_arg = state.MirVar(name="%array_list", type=state.list_tuple_type)
        state.dict_arg = state.MirVar(name="%array_dict", type=state.dict_tuple_type)
        state.set_arg = state.MirVar(name="%array_set", type=state.set_tuple_type)
        for arg in (state.list_arg, state.dict_arg, state.set_arg):
            # Cross-object gate contract
            state.layout_codegen._bind_mir_var(  # pyright: ignore[reportPrivateUsage, reportUnusedCallResult]
                arg, state.container_ptr
            )
        for index, arg in enumerate(
            (state.variant_arg, state.list_arg, state.dict_arg, state.set_arg)
        ):
            array_type = state.HirArrayType(
                inner=cast(HirType, arg.type),
                size=1,
            )
            array_abi = state.clean_callable_storage_abi_for_type(array_type)
            array_dest = state.MirVar(name=f"%array_initializer_dest_{index}", type=array_type)
            # Cross-object gate contract
            state.layout_codegen._emit_new_array(  # pyright: ignore[reportPrivateUsage]
                state.MirInstr(
                    opcode=state.Opcode.NEW_ARRAY,
                    dest=array_dest,
                    rhs=state.MirOperand(
                        kind="const",
                        value={
                            "array_type": array_type,
                            "callable_storage_abi": array_abi,
                            "values": [arg],
                            "skip_elem_ctor": True,
                        },
                    ),
                )
            )
        # Cross-object gate contract
        state.layout_codegen._builder.ret_void()  # pyright: ignore[reportPrivateUsage, reportUnusedCallResult]
    state.array_initializer_variant_member_abis = state.seen_variant_copy_member_abis[
        state.array_initializer_variant_seen_offset :
    ]
    state.array_initializer_container_abis = state.seen_container_retain_abis[
        state.array_initializer_container_seen_offset :
    ]
    state.variant_new_member_variant_seen_offset = len(state.seen_variant_copy_member_abis)
    state.variant_new_member_container_seen_offset = len(state.seen_container_retain_abis)
    if state.abis["variant"] is not None:
        state.variant_new_fn = state.ll.create_function(
            # Cross-object gate contract
            state.layout_codegen._llvm_module,  # pyright: ignore[reportPrivateUsage]
            state.ll.create_function_type(
                # Cross-object gate contract
                state.layout_codegen._void,  # pyright: ignore[reportPrivateUsage]
                [],
            ),
            "callable_storage_abi_gate_variant_new_member_values",
        )
        state.block = state.variant_new_fn.append_basic_block("entry")
        state.layout_codegen.set_codegen_builder(state.ll.create_ir_builder_at(state.block))
        state.variant_source = state.MirVar(name="%variant_new_variant", type=state.variant_type)
        state.variant_source.callable_storage_abi = state.abis["variant"]
        # Cross-object gate contract
        state.layout_codegen._bind_mir_var(  # pyright: ignore[reportPrivateUsage, reportUnusedCallResult]
            state.variant_source,
            state.ll.create_constant(
                # Cross-object gate contract
                state.layout_codegen._llvm_variant_type(  # pyright: ignore[reportPrivateUsage]
                    state.variant_type, callable_storage_abi=state.abis["variant"]
                ),
                None,
            ),
        )
        state.list_source = state.MirVar(name="%variant_new_list", type=state.list_tuple_type)
        state.list_source.callable_storage_abi = state.abis["list_tuple"]
        state.dict_source = state.MirVar(name="%variant_new_dict", type=state.dict_tuple_type)
        state.dict_source.callable_storage_abi = state.abis["dict_tuple"]
        state.set_source = state.MirVar(name="%variant_new_set", type=state.set_tuple_type)
        state.set_source.callable_storage_abi = state.abis["set_tuple"]
        for source in (state.list_source, state.dict_source, state.set_source):
            # Cross-object gate contract
            state.layout_codegen._bind_mir_var(  # pyright: ignore[reportPrivateUsage, reportUnusedCallResult]
                source, state.container_ptr
            )
        for index, (source, source_abi) in enumerate(
            (
                (state.variant_source, state.abis["variant"]),
                (state.list_source, state.abis["list_tuple"]),
                (state.dict_source, state.abis["dict_tuple"]),
                (state.set_source, state.abis["set_tuple"]),
            )
        ):
            target_variant_type = state.HirVariantType(
                members=[cast(HirType, source.type), state.int64_type]
            )
            dest = state.MirVar(name=f"%variant_new_dest_{index}", type=target_variant_type)
            # Cross-object gate contract
            state.layout_codegen._emit_variant_new(  # pyright: ignore[reportPrivateUsage]
                state.MirInstr(
                    opcode=state.Opcode.VARIANT_NEW,
                    dest=dest,
                    lhs=state.MirOperand(kind="var", value=source),
                    rhs=state.MirOperand(
                        kind="const",
                        value={
                            "variant_type": target_variant_type,
                            "selected_index": 0,
                            "value_type": source.type,
                            "callable_storage_abi": source_abi,
                        },
                    ),
                )
            )
        # Cross-object gate contract
        state.layout_codegen._builder.ret_void()  # pyright: ignore[reportPrivateUsage, reportUnusedCallResult]
    state.variant_new_member_variant_abis = state.seen_variant_copy_member_abis[
        state.variant_new_member_variant_seen_offset :
    ]
    state.variant_new_member_container_abis = state.seen_container_retain_abis[
        state.variant_new_member_container_seen_offset :
    ]
    state.variant_selected_member_seen_offset = len(state.seen_variant_member_value_abis)
    if state.abis["variant"] is not None:
        state.variant_selected_fn = state.ll.create_function(
            # Cross-object gate contract
            state.layout_codegen._llvm_module,  # pyright: ignore[reportPrivateUsage]
            state.ll.create_function_type(
                # Cross-object gate contract
                state.layout_codegen._void,  # pyright: ignore[reportPrivateUsage]
                [],
            ),
            "callable_storage_abi_gate_variant_selected_member_clean",
        )
        state.block = state.variant_selected_fn.append_basic_block("entry")
        state.layout_codegen.set_codegen_builder(state.ll.create_ir_builder_at(state.block))
        state.source = state.MirVar(name="%variant_selected_callable", type=state.callable_int)
        state.source.callable_abi = "clean"
        # Cross-object gate contract
        state.layout_codegen._bind_mir_var(  # pyright: ignore[reportPrivateUsage, reportUnusedCallResult]
            state.source,
            state.ll.create_constant(
                # Cross-object gate contract
                state.layout_codegen._llvm_clean_callable_type(  # pyright: ignore[reportPrivateUsage]
                    state.callable_int
                ),
                None,
            ),
        )
        state.dest = state.MirVar(
            name="%variant_selected_dest",
            type=state.HirVariantType(members=[state.callable_int, state.int64_type]),
        )
        # Cross-object gate contract
        state.layout_codegen._emit_variant_new(  # pyright: ignore[reportPrivateUsage]
            state.MirInstr(
                opcode=state.Opcode.VARIANT_NEW,
                dest=state.dest,
                lhs=state.MirOperand(kind="var", value=state.source),
                rhs=state.MirOperand(
                    kind="const",
                    value={
                        "variant_type": state.dest.type,
                        "selected_index": 0,
                        "value_type": state.callable_int,
                        "callable_abi": "clean",
                    },
                ),
            )
        )
        # Cross-object gate contract
        state.layout_codegen._builder.ret_void()  # pyright: ignore[reportPrivateUsage, reportUnusedCallResult]
    state.variant_selected_member_value_abis = state.seen_variant_member_value_abis[
        state.variant_selected_member_seen_offset :
    ]
    state.store_source_variant_seen_offset = len(state.seen_variant_copy_member_abis)
    state.store_source_container_seen_offset = len(state.seen_container_retain_abis)
    state.store_source_array_seen_offset = len(state.seen_array_retain_abis)
    if state.abis["variant"] is not None:
        state.store_fn = state.ll.create_function(
            # Cross-object gate contract
            state.layout_codegen._llvm_module,  # pyright: ignore[reportPrivateUsage]
            state.ll.create_function_type(
                # Cross-object gate contract
                state.layout_codegen._void,  # pyright: ignore[reportPrivateUsage]
                [],
            ),
            "callable_storage_abi_gate_store_source",
        )
        state.block = state.store_fn.append_basic_block("entry")
        state.layout_codegen.set_codegen_builder(state.ll.create_ir_builder_at(state.block))
        state.variant_source = state.MirVar(name="%store_variant", type=state.variant_type)
        state.variant_source.callable_storage_abi = state.abis["variant"]
        # Cross-object gate contract
        state.variant_llvm_type = state.layout_codegen._llvm_type_for_callable_storage_abi(  # pyright: ignore[reportPrivateUsage]
            state.variant_type, state.abis["variant"]
        )
        # Cross-object gate contract
        state.layout_codegen._bind_mir_var(  # pyright: ignore[reportPrivateUsage, reportUnusedCallResult]
            state.variant_source,
            state.ll.create_constant(state.variant_llvm_type, None),
        )
        state.variant_target = state.MirVar(name="%store_variant_target", type=state.variant_type)
        # Cross-object gate contract
        state.layout_codegen._bind_mir_var(  # pyright: ignore[reportPrivateUsage, reportUnusedCallResult]
            state.variant_target,
            # Cross-object gate contract
            state.layout_codegen._builder.alloca(  # pyright: ignore[reportPrivateUsage]
                state.variant_llvm_type, name="store_variant_target"
            ),
        )
        # Cross-object gate contract
        state.layout_codegen._emit_memory_instr(  # pyright: ignore[reportPrivateUsage, reportUnusedCallResult]
            state.MirInstr(
                opcode=state.Opcode.STORE,
                lhs=state.MirOperand(kind="var", value=state.variant_source),
                rhs=state.MirOperand(kind="var", value=state.variant_target),
            )
        )
        for label, source_type, source_abi in (
            ("list", state.list_tuple_type, state.abis["list_tuple"]),
            ("dict", state.dict_tuple_type, state.abis["dict_tuple"]),
            ("set", state.set_tuple_type, state.abis["set_tuple"]),
            ("array", state.array_tuple_type, state.abis["array_tuple"]),
        ):
            source = state.MirVar(name=f"%store_{label}", type=source_type)
            source.callable_storage_abi = source_abi
            target = state.MirVar(name=f"%store_{label}_target", type=source_type)
            source_value = (
                state.ll.create_constant(
                    # Cross-object gate contract
                    state.layout_codegen._llvm_type_for_callable_storage_abi(  # pyright: ignore[reportPrivateUsage]
                        source_type, source_abi
                    ),
                    None,
                )
                if isinstance(source_type, state.HirArrayType)
                else state.container_ptr
            )
            target_type = (
                # Cross-object gate contract
                state.layout_codegen._llvm_type_for_callable_storage_abi(  # pyright: ignore[reportPrivateUsage]
                    source_type, source_abi
                )
                if isinstance(source_type, state.HirArrayType)
                else state.ll.create_pointer_type(
                    # Cross-object gate contract
                    state.layout_codegen._int8,  # pyright: ignore[reportPrivateUsage]
                )
            )
            # Cross-object gate contract
            state.layout_codegen._bind_mir_var(  # pyright: ignore[reportPrivateUsage, reportUnusedCallResult]
                source, source_value
            )
            # Cross-object gate contract
            state.layout_codegen._bind_mir_var(  # pyright: ignore[reportPrivateUsage, reportUnusedCallResult]
                target,
                # Cross-object gate contract
                state.layout_codegen._builder.alloca(  # pyright: ignore[reportPrivateUsage]
                    target_type, name=f"store_{label}_target"
                ),
            )
            # gate cross-object contract
            state.layout_codegen._emit_memory_instr(  # pyright: ignore[reportPrivateUsage, reportUnusedCallResult]
                state.MirInstr(
                    opcode=state.Opcode.STORE,
                    lhs=state.MirOperand(kind="var", value=source),
                    rhs=state.MirOperand(kind="var", value=target),
                )
            )
        # gate cross-object contract
        state.layout_codegen._builder.ret_void()  # pyright: ignore[reportPrivateUsage, reportUnusedCallResult]
    state.store_source_variant_member_abis = state.seen_variant_copy_member_abis[
        state.store_source_variant_seen_offset :
    ]
    state.store_source_container_abis = state.seen_container_retain_abis[
        state.store_source_container_seen_offset :
    ]
    state.store_source_array_abis = state.seen_array_retain_abis[
        state.store_source_array_seen_offset :
    ]
    state.store_target_fallback_tuple_seen_offset = len(state.seen_tuple_copy_abis)
    state.store_target_fallback_variant_seen_offset = len(state.seen_variant_copy_member_abis)
    state.store_target_fallback_container_seen_offset = len(state.seen_container_retain_abis)
    state.store_target_fallback_array_seen_offset = len(state.seen_array_retain_abis)
    if state.abis["variant"] is not None:
        state.store_target_fn = state.ll.create_function(
            # gate cross-object contract
            state.layout_codegen._llvm_module,  # pyright: ignore[reportPrivateUsage]
            state.ll.create_function_type(
                # gate cross-object contract
                state.layout_codegen._void,  # pyright: ignore[reportPrivateUsage]
                [],
            ),
            "callable_storage_abi_gate_store_target_fallback",
        )
        state.block = state.store_target_fn.append_basic_block("entry")
        state.layout_codegen.set_codegen_builder(state.ll.create_ir_builder_at(state.block))
        state.tuple_source = state.MirVar(
            name="%store_target_tuple_source",
            type=state.HirTupleType(elements=[state.callable_int]),
        )
        tuple_source_type = cast(HirType, state.tuple_source.type)
        state.tuple_target = state.MirVar(name="%store_target_tuple_target", type=tuple_source_type)
        state.tuple_target.callable_storage_abi = state.clean_callable_storage_abi_for_type(
            tuple_source_type
        )
        # gate cross-object contract
        state.tuple_llvm_type = state.layout_codegen._llvm_type_for_callable_storage_abi(  # pyright: ignore[reportPrivateUsage]
            tuple_source_type, state.tuple_target.callable_storage_abi
        )
        # gate cross-object contract
        state.layout_codegen._bind_mir_var(  # pyright: ignore[reportPrivateUsage, reportUnusedCallResult]
            state.tuple_source, state.ll.create_constant(state.tuple_llvm_type, None)
        )
        # gate cross-object contract
        state.layout_codegen._bind_mir_var(  # pyright: ignore[reportPrivateUsage, reportUnusedCallResult]
            state.tuple_target,
            # gate cross-object contract
            state.layout_codegen._builder.alloca(  # pyright: ignore[reportPrivateUsage]
                state.tuple_llvm_type, name="store_target_tuple_target"
            ),
        )
        # gate cross-object contract
        state.layout_codegen._emit_memory_instr(  # pyright: ignore[reportPrivateUsage, reportUnusedCallResult]
            state.MirInstr(
                opcode=state.Opcode.STORE,
                lhs=state.MirOperand(kind="var", value=state.tuple_source),
                rhs=state.MirOperand(kind="var", value=state.tuple_target),
            )
        )
        state.variant_source = state.MirVar(
            name="%store_target_variant_source", type=state.variant_type
        )
        state.variant_target = state.MirVar(
            name="%store_target_variant_target", type=state.variant_type
        )
        state.variant_target.callable_storage_abi = state.abis["variant"]
        # gate cross-object contract
        state.variant_llvm_type = state.layout_codegen._llvm_type_for_callable_storage_abi(  # pyright: ignore[reportPrivateUsage]
            state.variant_type, state.abis["variant"]
        )
        # gate cross-object contract
        state.layout_codegen._bind_mir_var(  # pyright: ignore[reportPrivateUsage, reportUnusedCallResult]
            state.variant_source,
            state.ll.create_constant(state.variant_llvm_type, None),
        )
        # gate cross-object contract
        state.layout_codegen._bind_mir_var(  # pyright: ignore[reportPrivateUsage, reportUnusedCallResult]
            state.variant_target,
            # gate cross-object contract
            state.layout_codegen._builder.alloca(  # pyright: ignore[reportPrivateUsage]
                state.variant_llvm_type, name="store_target_variant_target"
            ),
        )
        # gate cross-object contract
        state.layout_codegen._emit_memory_instr(  # pyright: ignore[reportPrivateUsage, reportUnusedCallResult]
            state.MirInstr(
                opcode=state.Opcode.STORE,
                lhs=state.MirOperand(kind="var", value=state.variant_source),
                rhs=state.MirOperand(kind="var", value=state.variant_target),
            )
        )
        for (
            label,
            source_type,
            target_abi,
            target_llvm_type,
        ) in (
            (
                "list",
                state.list_tuple_type,
                state.abis["list_tuple"],
                state.ll.create_pointer_type(
                    # gate cross-object contract
                    state.layout_codegen._int8,  # pyright: ignore[reportPrivateUsage]
                ),
            ),
            (
                "dict",
                state.dict_tuple_type,
                state.abis["dict_tuple"],
                state.ll.create_pointer_type(
                    # gate cross-object contract
                    state.layout_codegen._int8,  # pyright: ignore[reportPrivateUsage]
                ),
            ),
            (
                "set",
                state.set_tuple_type,
                state.abis["set_tuple"],
                state.ll.create_pointer_type(
                    # gate cross-object contract
                    state.layout_codegen._int8,  # pyright: ignore[reportPrivateUsage]
                ),
            ),
            (
                "array",
                state.array_tuple_type,
                state.abis["array_tuple"],
                # gate cross-object contract
                state.layout_codegen._llvm_type_for_callable_storage_abi(  # pyright: ignore[reportPrivateUsage]
                    state.array_tuple_type, state.abis["array_tuple"]
                ),
            ),
        ):
            source = state.MirVar(name=f"%store_target_{label}_source", type=source_type)
            target = state.MirVar(name=f"%store_target_{label}_target", type=source_type)
            target.callable_storage_abi = target_abi
            source_value = (
                state.ll.create_constant(target_llvm_type, None)
                if isinstance(source_type, state.HirArrayType)
                else state.container_ptr
            )
            # gate cross-object contract
            state.layout_codegen._bind_mir_var(  # pyright: ignore[reportPrivateUsage, reportUnusedCallResult]
                source, source_value
            )
            # gate cross-object contract
            state.layout_codegen._bind_mir_var(  # pyright: ignore[reportPrivateUsage, reportUnusedCallResult]
                target,
                # gate cross-object contract
                state.layout_codegen._builder.alloca(  # pyright: ignore[reportPrivateUsage]
                    target_llvm_type, name=f"store_target_{label}_target"
                ),
            )
            # gate cross-object contract
            state.layout_codegen._emit_memory_instr(  # pyright: ignore[reportPrivateUsage, reportUnusedCallResult]
                state.MirInstr(
                    opcode=state.Opcode.STORE,
                    lhs=state.MirOperand(kind="var", value=source),
                    rhs=state.MirOperand(kind="var", value=target),
                )
            )
        # gate cross-object contract
        state.layout_codegen._builder.ret_void()  # pyright: ignore[reportPrivateUsage, reportUnusedCallResult]
    state.store_target_fallback_tuple_abis = state.seen_tuple_copy_abis[
        state.store_target_fallback_tuple_seen_offset :
    ]
    state.store_target_fallback_variant_member_abis = state.seen_variant_copy_member_abis[
        state.store_target_fallback_variant_seen_offset :
    ]
    state.store_target_fallback_container_abis = state.seen_container_retain_abis[
        state.store_target_fallback_container_seen_offset :
    ]
    state.store_target_fallback_array_abis = state.seen_array_retain_abis[
        state.store_target_fallback_array_seen_offset :
    ]
    state.container_cleanup_seen_offset = len(state.seen_container_cleanup_abis)
