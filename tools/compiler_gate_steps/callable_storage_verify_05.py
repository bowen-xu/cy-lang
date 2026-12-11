"""Phase implementation of a compiler gate."""

from __future__ import annotations

from collections.abc import Container
from typing import Protocol

from cyc.hir.declaration_nodes import HirClass, HirFunction
from cyc.hir.statement_nodes import HirVarDecl
from cyc.hir.type_nodes import HirType, HirUnresolvedType
from cyc.mir.callable_storage_abi import CallableStorageAbi
from cyc.mir.ir import MirGlobalVar, MirInstr, MirOperand, MirVar, Opcode
from cyc.mir.module_abi import ClassCallableFieldStorageMetadata

__all__: list[str] = []


def _field_storage_metadata(
    field_name: str, storage_abi: CallableStorageAbi
) -> ClassCallableFieldStorageMetadata:
    """Construct public callable ABI metadata for the class field fixture."""

    return ClassCallableFieldStorageMetadata(
        clean_field_names=frozenset(),
        field_storage_abis={field_name: storage_abi},
        tuple_field_abis={},
        list_field_abis={},
        nested_list_field_abis={},
        list_tuple_field_abis={},
        dict_field_abis={},
        dict_list_field_abis={},
        dict_tuple_field_abis={},
    )


class _Block(Protocol):
    """Declare the basic block interface required by gate probes."""

    is_terminated: bool


class _Builder(Protocol):
    """Declare the builder interface required by gate probes."""

    block: _Block

    def ret_void(self) -> object:
        """Emit a void return."""

        ...


class _Function(Protocol):
    """Declare the backend function interface required by gate probes."""

    def append_basic_block(self, name: str) -> _Block:
        """Create a basic block."""

        ...


class _Ll(Protocol):
    """Declare the minimal LLVM provider interface required by gate probes."""

    def create_function_type(self, return_type: object, arg_types: list[object]) -> object:
        """Construct a backend function type."""

        ...

    def create_function(self, module: object, function_type: object, name: str) -> _Function:
        """Create a backend function."""

        ...

    def create_ir_builder_at(self, block: _Block) -> _Builder:
        """Create a builder at the basic block."""

        ...

    def create_constant(self, value_type: object, value: object) -> object:
        """Create a backend constant."""

        ...

    def create_pointer_type(self, value_type: object) -> object:
        """Create a backend pointer type."""

        ...


class _Module(Protocol):
    globals: Container[str]


class _CallableAbiMetadata(Protocol):
    class_callable_field_storage: dict[str, ClassCallableFieldStorageMetadata]


class _CodeGen(Protocol):
    """Declare the codegen capabilities used by this phase rather than the full facade."""

    _llvm_module: _Module
    _void: object
    _int8: object
    _int64: object
    _vref_type: object
    _builder: _Builder
    _callable_abi_metadata: _CallableAbiMetadata

    def set_codegen_builder(self, builder: _Builder) -> None:
        """Install a temporary builder."""

        ...

    def _bind_mir_var(self, variable: MirVar, value: object) -> object:
        """Bind a MIR variable."""

        ...

    def _emit_vref_instr(self, instruction: MirInstr) -> bool:
        """Emit a vref instruction."""

        ...

    def _emit_memory_instr(self, instruction: MirInstr) -> bool:
        """Emit a memory instruction."""

        ...

    def _declare_global_var(self, variable: MirGlobalVar) -> None:
        """Declare a global variable."""

        ...

    def register_hir_classes(self, classes: list[HirClass]) -> None:
        """Register an HIR class."""

        ...

    def _declare_class_type(self, cls: HirClass) -> None:
        """Declare a class type."""

        ...

    def _closure_capture_metadata(
        self, function: HirFunction, capture_sources: list[object]
    ) -> object:
        """Construct closure capture metadata."""

        ...

    def _closure_capture_types(
        self, function: HirFunction | None, metadata: object
    ) -> list[object]:
        """Construct the closure capture LLVM type."""

        ...

    def _closure_capture_copy_fn(
        self, function: HirFunction, capture_types: list[object], metadata: object
    ) -> object | None:
        """Construct the closure capture copy callback."""

        ...

    def _closure_capture_release_fn(
        self, function: HirFunction, capture_types: list[object], metadata: object
    ) -> object | None:
        """Construct the closure capture release callback."""

        ...

    def _llvm_variant_type(
        self,
        hir_type: HirType,
        *,
        callable_storage_abi: CallableStorageAbi | None,
    ) -> object:
        """Resolve the variant LLVM type."""

        ...

    def _llvm_type_for_callable_storage_abi(
        self, hir_type: HirType, callable_storage_abi: CallableStorageAbi | None
    ) -> object:
        """Resolve the LLVM type according to the callable storage ABI."""

        ...

    def _retain_value_for_container_boundary(
        self, value: object, hir_type: HirType, source_var: MirVar | None
    ) -> object:
        """Retain the container boundary value."""

        ...

    def _retain_tuple_for_value_boundary(
        self, value: object, hir_type: HirType, source_var: MirVar | None
    ) -> object:
        """Retain the tuple value boundary value."""

        ...


class _CallableStorageVerifyState(Protocol):
    """Explicit state contract actually consumed by the current gate phase."""

    abis: dict[str, CallableStorageAbi | None]
    ll: _Ll
    layout_codegen: _CodeGen
    MirVar: type[MirVar]
    MirInstr: type[MirInstr]
    MirOperand: type[MirOperand]
    MirGlobalVar: type[MirGlobalVar]
    Opcode: type[Opcode]
    HirUnresolvedType: type[HirUnresolvedType]
    HirClass: type[HirClass]
    HirVarDecl: type[HirVarDecl]
    HirFunction: type[HirFunction]
    int64_type: HirType
    callable_int: HirType
    ref_variant_type: HirType
    list_tuple_type: HirType
    dict_tuple_type: HirType
    set_tuple_type: HirType
    array_tuple_type: HirType
    tuple_value_type: HirType
    variant_type: HirType
    tuple_value_abi: CallableStorageAbi | None
    seen_layout_variant_abis: list[str]
    seen_array_layout_abis: list[str]
    seen_array_retain_abis: list[str]
    seen_variant_copy_member_abis: list[str]
    seen_variant_destroy_member_abis: list[str]
    seen_container_retain_abis: list[str]
    container_retain_abis: list[str]
    container_ptr: object
    block: _Block
    fn: _Function
    source: MirVar
    dest: MirVar
    global_var: MirGlobalVar
    field_decl: HirVarDecl
    cls: HirClass
    base_field: HirVarDecl
    base_cls: HirClass
    child_field: HirVarDecl
    child_cls: HirClass
    captured: HirVarDecl
    func: HirFunction
    capture_metadata: object
    capture_types: list[object]
    variant_value: object
    tuple_value: object
    closure_variant_seen_offset: int
    closure_variant_abis: list[str]
    closure_copy_seen_offset: int
    closure_copy_member_abis: list[str]
    closure_release_seen_offset: int
    closure_release_member_abis: list[str]
    closure_by_ref_seen_offset: int
    closure_by_ref_variant_abis: list[str]
    variant_value_retain_seen_offset: int
    variant_value_retain_member_abis: list[str]
    container_retain_seen_offset: int
    tuple_retain_variant_seen_offset: int
    tuple_retain_variant_member_abis: list[str]
    tuple_retain_container_seen_offset: int
    tuple_retain_container_abis: list[str]
    tuple_retain_array_seen_offset: int
    tuple_retain_array_abis: list[str]
    vref_extract_seen_offset: int
    vref_extract_variant_abis: list[str]
    ptr_add_seen_offset: int
    ptr_add_variant_abis: list[str]
    raw_alloc_seen_offset: int
    raw_alloc_variant_abis: list[str]
    global_variant_seen_offset: int
    global_variant_abis: list[str]
    global_array_seen_offset: int
    global_array_abis: list[str]
    class_field_seen_offset: int
    class_field_variant_abis: list[str]
    class_field_array_seen_offset: int
    class_field_array_abis: list[str]
    inherited_field_offset_seen_offset: int
    inherited_field_offset_variant_abis: list[str]
    call_arg_variant_seen_offset: int
    call_arg_container_seen_offset: int
    call_arg_array_seen_offset: int


def run(state: _CallableStorageVerifyState) -> object:
    """Execute the current gate phase.

    Args:
        state: Shared state for the gate phase.

    Returns:
        Updated gate state.
    """
    if state.abis["variant"] is not None:
        state.fn = state.ll.create_function(
            # Cross-object gate contract
            state.layout_codegen._llvm_module,  # pyright: ignore[reportPrivateUsage]
            state.ll.create_function_type(
                # Cross-object gate contract
                state.layout_codegen._void,  # pyright: ignore[reportPrivateUsage]
                [],
            ),
            "callable_storage_abi_gate_vref_extract",
        )
        state.block = state.fn.append_basic_block("entry")
        state.layout_codegen.set_codegen_builder(state.ll.create_ir_builder_at(state.block))
        state.source = state.MirVar(name="%vref_value", type=state.HirUnresolvedType(name="vref"))
        # Cross-object gate contract
        state.layout_codegen._bind_mir_var(  # pyright: ignore[reportPrivateUsage, reportUnusedCallResult]
            state.source,
            state.ll.create_constant(
                # Cross-object gate contract
                state.layout_codegen._vref_type,  # pyright: ignore[reportPrivateUsage]
                None,
            ),
        )
        state.dest = state.MirVar(name="%obj", type=state.ref_variant_type)
        state.dest.ref_inner_callable_storage_abi = state.abis["variant"]
        # Cross-object gate contract
        state.layout_codegen._emit_vref_instr(  # pyright: ignore[reportPrivateUsage, reportUnusedCallResult]
            state.MirInstr(
                opcode=state.Opcode.VREF_CALL,
                lhs=state.MirOperand(kind="var", value=state.source),
                dest=state.dest,
                rhs=state.MirOperand(kind="const", value={"extract_object": True}),
            )
        )
    state.vref_extract_variant_abis = state.seen_layout_variant_abis[
        state.vref_extract_seen_offset :
    ]
    state.ptr_add_seen_offset = len(state.seen_layout_variant_abis)
    if state.abis["variant"] is not None:
        state.fn = state.ll.create_function(
            # Cross-object gate contract
            state.layout_codegen._llvm_module,  # pyright: ignore[reportPrivateUsage]
            state.ll.create_function_type(
                # Cross-object gate contract
                state.layout_codegen._void,  # pyright: ignore[reportPrivateUsage]
                [],
            ),
            "callable_storage_abi_gate_ptr_add",
        )
        state.block = state.fn.append_basic_block("entry")
        state.layout_codegen.set_codegen_builder(state.ll.create_ir_builder_at(state.block))
        state.dest = state.MirVar(name="%ptr_add_result", type=state.ref_variant_type)
        state.dest.ref_inner_callable_storage_abi = state.abis["variant"]
        # Cross-object gate contract
        state.layout_codegen._emit_memory_instr(  # pyright: ignore[reportPrivateUsage, reportUnusedCallResult]
            state.MirInstr(
                opcode=state.Opcode.PTR_ADD,
                lhs=state.MirOperand(kind="const", value=0, type=state.int64_type),
                rhs=state.MirOperand(kind="const", value=0, type=state.int64_type),
                dest=state.dest,
            )
        )
    state.ptr_add_variant_abis = state.seen_layout_variant_abis[state.ptr_add_seen_offset :]
    state.raw_alloc_seen_offset = len(state.seen_layout_variant_abis)
    if state.abis["variant"] is not None:
        state.fn = state.ll.create_function(
            # Cross-object gate contract
            state.layout_codegen._llvm_module,  # pyright: ignore[reportPrivateUsage]
            state.ll.create_function_type(
                # Cross-object gate contract
                state.layout_codegen._void,  # pyright: ignore[reportPrivateUsage]
                [],
            ),
            "callable_storage_abi_gate_raw_alloc",
        )
        state.block = state.fn.append_basic_block("entry")
        state.layout_codegen.set_codegen_builder(state.ll.create_ir_builder_at(state.block))
        state.dest = state.MirVar(name="%raw_alloc_result", type=state.ref_variant_type)
        state.dest.ref_inner_callable_storage_abi = state.abis["variant"]
        # Cross-object gate contract
        state.layout_codegen._emit_memory_instr(  # pyright: ignore[reportPrivateUsage, reportUnusedCallResult]
            state.MirInstr(
                opcode=state.Opcode.RAW_ALLOC,
                lhs=state.MirOperand(kind="const", value=1, type=state.int64_type),
                rhs=state.MirOperand(kind="const", value=state.variant_type),
                dest=state.dest,
            )
        )
    state.raw_alloc_variant_abis = state.seen_layout_variant_abis[state.raw_alloc_seen_offset :]
    state.global_variant_seen_offset = len(state.seen_layout_variant_abis)
    if state.abis["variant"] is not None:
        state.global_var = state.MirGlobalVar(
            name="callable_storage_abi_gate_global_variant",
            symbol="@callable_storage_abi_gate_global_variant",
            type=state.variant_type,
        )
        state.global_var.callable_storage_abi = state.abis["variant"]
        # Gate cross-object contract
        state.layout_codegen._declare_global_var(  # pyright: ignore[reportPrivateUsage]
            state.global_var
        )
    state.global_variant_abis = state.seen_layout_variant_abis[state.global_variant_seen_offset :]
    state.global_array_seen_offset = len(state.seen_array_layout_abis)
    if state.abis["array_tuple"] is not None:
        state.global_var = state.MirGlobalVar(
            name="callable_storage_abi_gate_global_array",
            symbol="@callable_storage_abi_gate_global_array",
            type=state.array_tuple_type,
        )
        state.global_var.callable_storage_abi = state.abis["array_tuple"]
        # Gate cross-object contract
        state.layout_codegen._declare_global_var(  # pyright: ignore[reportPrivateUsage]
            state.global_var
        )
    state.global_array_abis = state.seen_array_layout_abis[state.global_array_seen_offset :]
    state.class_field_seen_offset = len(state.seen_layout_variant_abis)
    if state.abis["variant"] is not None:
        state.field_decl = state.HirVarDecl(name="payload", type_annotation=state.variant_type)
        state.field_decl.resolved_type = state.variant_type
        state.cls = state.HirClass(name="CallableStorageAbiGateBox", members=[state.field_decl])
        state.cls.direct_field_types = {"payload": state.variant_type}
        state.cls.field_types = {"payload": state.variant_type}
        # Gate cross-object contract
        state.layout_codegen._callable_abi_metadata.class_callable_field_storage[  # pyright: ignore[reportPrivateUsage]
            state.cls.name
        ] = _field_storage_metadata(
            "payload",
            state.abis["variant"],
        )
        state.layout_codegen.register_hir_classes([state.cls])
        # Gate cross-object contract
        state.layout_codegen._declare_class_type(  # pyright: ignore[reportPrivateUsage]
            state.cls
        )
    state.class_field_variant_abis = state.seen_layout_variant_abis[state.class_field_seen_offset :]
    state.class_field_array_seen_offset = len(state.seen_array_layout_abis)
    if state.abis["array_tuple"] is not None:
        state.field_decl = state.HirVarDecl(
            name="array_payload", type_annotation=state.array_tuple_type
        )
        state.field_decl.resolved_type = state.array_tuple_type
        state.cls = state.HirClass(
            name="CallableStorageAbiGateArrayBox", members=[state.field_decl]
        )
        state.cls.direct_field_types = {"array_payload": state.array_tuple_type}
        state.cls.field_types = {"array_payload": state.array_tuple_type}
        # Gate cross-object contract
        state.layout_codegen._callable_abi_metadata.class_callable_field_storage[  # pyright: ignore[reportPrivateUsage]
            state.cls.name
        ] = _field_storage_metadata(
            "array_payload",
            state.abis["array_tuple"],
        )
        state.layout_codegen.register_hir_classes([state.cls])
        # Gate cross-object contract
        state.layout_codegen._declare_class_type(  # pyright: ignore[reportPrivateUsage]
            state.cls
        )
    state.class_field_array_abis = state.seen_array_layout_abis[
        state.class_field_array_seen_offset :
    ]
    state.inherited_field_offset_seen_offset = len(state.seen_layout_variant_abis)
    if state.abis["variant"] is not None:
        state.base_field = state.HirVarDecl(name="payload", type_annotation=state.variant_type)
        state.base_field.resolved_type = state.variant_type
        state.base_cls = state.HirClass(
            name="CallableStorageAbiGateBase", members=[state.base_field]
        )
        state.base_cls.direct_field_types = {"payload": state.variant_type}
        state.base_cls.field_types = {"payload": state.variant_type}
        # Gate cross-object contract
        state.layout_codegen._callable_abi_metadata.class_callable_field_storage[  # pyright: ignore[reportPrivateUsage]
            state.base_cls.name
        ] = _field_storage_metadata(
            "payload",
            state.abis["variant"],
        )
        state.child_field = state.HirVarDecl(name="value", type_annotation=state.int64_type)
        state.child_field.resolved_type = state.int64_type
        state.child_cls = state.HirClass(
            name="CallableStorageAbiGateChild", members=[state.child_field]
        )
        state.child_cls.base_types = [state.HirUnresolvedType(name=state.base_cls.name)]
        state.child_cls.direct_field_types = {"value": state.int64_type}
        state.child_cls.field_types = {
            "payload": state.variant_type,
            "value": state.int64_type,
        }
        state.layout_codegen.register_hir_classes([state.base_cls, state.child_cls])
        # Gate cross-object contract
        state.layout_codegen._declare_class_type(  # pyright: ignore[reportPrivateUsage]
            state.child_cls
        )
    state.inherited_field_offset_variant_abis = state.seen_layout_variant_abis[
        state.inherited_field_offset_seen_offset :
    ]
    state.closure_variant_seen_offset = len(state.seen_layout_variant_abis)
    if state.abis["variant"] is not None:
        state.source = state.MirVar(name="%capture_value", type=state.variant_type)
        state.source.callable_storage_abi = state.abis["variant"]
        state.captured = state.HirVarDecl(name="capture_value", type_annotation=state.variant_type)
        state.captured.resolved_type = state.variant_type
        state.func = state.HirFunction(
            name="callable_storage_abi_gate_closure_variant",
            params=[],
            return_type=state.int64_type,
            body=[],
        )
        state.func.captured_vars = [state.captured]
        state.func.captured_by_ref = []
        # Gate cross-object contract
        state.capture_metadata = state.layout_codegen._closure_capture_metadata(  # pyright: ignore[reportPrivateUsage]
            state.func,
            [state.source],
        )
        # Gate cross-object contract
        state.layout_codegen._closure_capture_types(  # pyright: ignore[reportPrivateUsage, reportUnusedCallResult]
            state.func,
            state.capture_metadata,
        )
    state.closure_variant_abis = state.seen_layout_variant_abis[state.closure_variant_seen_offset :]
    state.closure_copy_seen_offset = len(state.seen_variant_copy_member_abis)
    state.closure_release_seen_offset = len(state.seen_variant_destroy_member_abis)
    if state.abis["variant"] is not None:
        # Gate cross-object contract
        if "cy_alloc" not in state.layout_codegen._llvm_module.globals:  # pyright: ignore[reportPrivateUsage]
            # Gate cross-object contract
            state.ll.create_function(  # pyright: ignore[reportUnusedCallResult]
                # Gate cross-object contract
                state.layout_codegen._llvm_module,  # pyright: ignore[reportPrivateUsage]
                state.ll.create_function_type(
                    state.ll.create_pointer_type(
                        # Gate cross-object contract
                        state.layout_codegen._int8,  # pyright: ignore[reportPrivateUsage]
                    ),
                    [
                        # Gate cross-object contract
                        state.layout_codegen._int64,  # pyright: ignore[reportPrivateUsage]
                        # Gate cross-object contract
                        state.layout_codegen._int64,  # pyright: ignore[reportPrivateUsage]
                    ],
                ),
                "cy_alloc",
            )
        state.source = state.MirVar(name="%capture_value_for_lifecycle", type=state.variant_type)
        state.source.callable_storage_abi = state.abis["variant"]
        state.captured = state.HirVarDecl(
            name="capture_value_for_lifecycle", type_annotation=state.variant_type
        )
        state.captured.resolved_type = state.variant_type
        state.func = state.HirFunction(
            name="callable_storage_abi_gate_closure_variant_lifecycle",
            params=[],
            return_type=state.int64_type,
            body=[],
        )
        state.func.captured_vars = [state.captured]
        state.func.captured_by_ref = []
        # Gate cross-object contract
        state.capture_metadata = state.layout_codegen._closure_capture_metadata(  # pyright: ignore[reportPrivateUsage]
            state.func,
            [state.source],
        )
        # Gate cross-object contract
        state.capture_types = state.layout_codegen._closure_capture_types(  # pyright: ignore[reportPrivateUsage]
            state.func,
            state.capture_metadata,
        )
        # Gate cross-object contract
        state.layout_codegen._closure_capture_copy_fn(  # pyright: ignore[reportPrivateUsage, reportUnusedCallResult]
            state.func,
            state.capture_types,
            state.capture_metadata,
        )
        # Gate cross-object contract
        state.layout_codegen._closure_capture_release_fn(  # pyright: ignore[reportPrivateUsage, reportUnusedCallResult]
            state.func,
            state.capture_types,
            state.capture_metadata,
        )
    state.closure_copy_member_abis = state.seen_variant_copy_member_abis[
        state.closure_copy_seen_offset :
    ]
    state.closure_release_member_abis = state.seen_variant_destroy_member_abis[
        state.closure_release_seen_offset :
    ]
    state.closure_by_ref_seen_offset = len(state.seen_layout_variant_abis)
    if state.abis["variant"] is not None and state.abis["ref_variant"] is not None:
        state.source = state.MirVar(name="%capture_value_addr", type=state.ref_variant_type)
        state.source.ref_inner_callable_storage_abi = state.abis["variant"]
        state.captured = state.HirVarDecl(name="capture_value", type_annotation=state.variant_type)
        state.captured.resolved_type = state.variant_type
        state.func = state.HirFunction(
            name="callable_storage_abi_gate_closure_by_ref_variant",
            params=[],
            return_type=state.int64_type,
            body=[],
        )
        state.func.captured_vars = [state.captured]
        state.func.captured_by_ref = [state.captured]
        # Gate cross-object contract
        state.capture_metadata = state.layout_codegen._closure_capture_metadata(  # pyright: ignore[reportPrivateUsage]
            state.func,
            [state.source],
        )
        # Gate cross-object contract
        state.layout_codegen._closure_capture_types(  # pyright: ignore[reportPrivateUsage, reportUnusedCallResult]
            state.func,
            state.capture_metadata,
        )
    state.closure_by_ref_variant_abis = state.seen_layout_variant_abis[
        state.closure_by_ref_seen_offset :
    ]
    state.variant_value_retain_seen_offset = len(state.seen_variant_copy_member_abis)
    if state.abis["variant"] is not None:
        state.fn = state.ll.create_function(
            # Gate cross-object contract
            state.layout_codegen._llvm_module,  # pyright: ignore[reportPrivateUsage]
            state.ll.create_function_type(
                # Gate cross-object contract
                state.layout_codegen._void,  # pyright: ignore[reportPrivateUsage]
                [],
            ),
            "callable_storage_abi_gate_variant_retain",
        )
        state.block = state.fn.append_basic_block("entry")
        state.layout_codegen.set_codegen_builder(state.ll.create_ir_builder_at(state.block))
        state.variant_value = state.ll.create_constant(
            # Gate cross-object contract
            state.layout_codegen._llvm_variant_type(  # pyright: ignore[reportPrivateUsage]
                state.variant_type, callable_storage_abi=state.abis["variant"]
            ),
            None,
        )
        state.source = state.MirVar(name="%variant_value", type=state.variant_type)
        state.source.callable_storage_abi = state.abis["variant"]
        # Gate cross-object contract
        state.layout_codegen._retain_value_for_container_boundary(  # pyright: ignore[reportPrivateUsage, reportUnusedCallResult]
            state.variant_value, state.variant_type, state.source
        )
        # Gate cross-object contract
        state.layout_codegen._builder.ret_void()  # pyright: ignore[reportPrivateUsage, reportUnusedCallResult]
    state.variant_value_retain_member_abis = state.seen_variant_copy_member_abis[
        state.variant_value_retain_seen_offset :
    ]
    state.container_retain_seen_offset = len(state.seen_container_retain_abis)
    state.container_ptr = state.ll.create_constant(
        state.ll.create_pointer_type(
            # Gate cross-object contract
            state.layout_codegen._int8,  # pyright: ignore[reportPrivateUsage]
        ),
        None,
    )
    if state.abis["list_tuple"] is not None:
        state.source = state.MirVar(name="%list_value", type=state.list_tuple_type)
        state.source.callable_storage_abi = state.abis["list_tuple"]
        # Gate cross-object contract
        state.layout_codegen._retain_value_for_container_boundary(  # pyright: ignore[reportPrivateUsage, reportUnusedCallResult]
            state.container_ptr, state.list_tuple_type, state.source
        )
    if state.abis["dict_tuple"] is not None:
        state.source = state.MirVar(name="%dict_value", type=state.dict_tuple_type)
        state.source.callable_storage_abi = state.abis["dict_tuple"]
        # Gate cross-object contract
        state.layout_codegen._retain_value_for_container_boundary(  # pyright: ignore[reportPrivateUsage, reportUnusedCallResult]
            state.container_ptr, state.dict_tuple_type, state.source
        )
    if state.abis["set_tuple"] is not None:
        state.source = state.MirVar(name="%set_value", type=state.set_tuple_type)
        state.source.callable_storage_abi = state.abis["set_tuple"]
        # Gate cross-object contract
        state.layout_codegen._retain_value_for_container_boundary(  # pyright: ignore[reportPrivateUsage, reportUnusedCallResult]
            state.container_ptr, state.set_tuple_type, state.source
        )
    state.container_retain_abis = state.seen_container_retain_abis[
        state.container_retain_seen_offset :
    ]
    state.tuple_retain_variant_seen_offset = len(state.seen_variant_copy_member_abis)
    state.tuple_retain_container_seen_offset = len(state.seen_container_retain_abis)
    state.tuple_retain_array_seen_offset = len(state.seen_array_retain_abis)
    if state.tuple_value_abi is not None:
        state.fn = state.ll.create_function(
            # Gate cross-object contract
            state.layout_codegen._llvm_module,  # pyright: ignore[reportPrivateUsage]
            state.ll.create_function_type(
                # Gate cross-object contract
                state.layout_codegen._void,  # pyright: ignore[reportPrivateUsage]
                [],
            ),
            "callable_storage_abi_gate_tuple_retain",
        )
        state.block = state.fn.append_basic_block("entry")
        state.layout_codegen.set_codegen_builder(state.ll.create_ir_builder_at(state.block))
        state.tuple_value = state.ll.create_constant(
            # Gate cross-object contract
            state.layout_codegen._llvm_type_for_callable_storage_abi(  # pyright: ignore[reportPrivateUsage]
                state.tuple_value_type, state.tuple_value_abi
            ),
            None,
        )
        state.source = state.MirVar(name="%tuple_value", type=state.tuple_value_type)
        state.source.callable_storage_abi = state.tuple_value_abi
        # Gate cross-object contract
        state.layout_codegen._retain_tuple_for_value_boundary(  # pyright: ignore[reportPrivateUsage, reportUnusedCallResult]
            state.tuple_value, state.tuple_value_type, state.source
        )
        # Gate cross-object contract
        state.layout_codegen._builder.ret_void()  # pyright: ignore[reportPrivateUsage, reportUnusedCallResult]
    state.tuple_retain_variant_member_abis = state.seen_variant_copy_member_abis[
        state.tuple_retain_variant_seen_offset :
    ]
    state.tuple_retain_container_abis = state.seen_container_retain_abis[
        state.tuple_retain_container_seen_offset :
    ]
    state.tuple_retain_array_abis = state.seen_array_retain_abis[
        state.tuple_retain_array_seen_offset :
    ]
    state.call_arg_variant_seen_offset = len(state.seen_variant_copy_member_abis)
    state.call_arg_container_seen_offset = len(state.seen_container_retain_abis)
    state.call_arg_array_seen_offset = len(state.seen_array_retain_abis)
