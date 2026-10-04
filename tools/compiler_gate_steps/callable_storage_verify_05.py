"""编译器 gate 的一个阶段实现。"""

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
    """构造 class field fixture 使用的公开 callable ABI metadata。"""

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
    """声明 gate 探针需要的基本块接口。"""

    is_terminated: bool


class _Builder(Protocol):
    """声明 gate 探针需要的 builder 接口。"""

    block: _Block

    def ret_void(self) -> object:
        """发出 void 返回。"""

        ...


class _Function(Protocol):
    """声明 gate 探针需要的后端函数接口。"""

    def append_basic_block(self, name: str) -> _Block:
        """创建基本块。"""

        ...


class _Ll(Protocol):
    """声明 gate 探针需要的最小 LLVM provider 接口。"""

    def create_function_type(
        self, return_type: object, arg_types: list[object]
    ) -> object:
        """构造后端函数类型。"""

        ...

    def create_function(
        self, module: object, function_type: object, name: str
    ) -> _Function:
        """创建后端函数。"""

        ...

    def create_ir_builder_at(self, block: _Block) -> _Builder:
        """在基本块处创建 builder。"""

        ...

    def create_constant(self, value_type: object, value: object) -> object:
        """创建后端常量。"""

        ...

    def create_pointer_type(self, value_type: object) -> object:
        """创建后端指针类型。"""

        ...


class _Module(Protocol):
    globals: Container[str]


class _CallableAbiMetadata(Protocol):
    class_callable_field_storage: dict[str, ClassCallableFieldStorageMetadata]


class _CodeGen(Protocol):
    """声明本阶段使用的 codegen 能力，而非完整 facade。"""

    _llvm_module: _Module
    _void: object
    _int8: object
    _int64: object
    _vref_type: object
    _builder: _Builder
    _callable_abi_metadata: _CallableAbiMetadata

    def set_codegen_builder(self, builder: _Builder) -> None:
        """安装临时 builder。"""

        ...

    def _bind_mir_var(self, variable: MirVar, value: object) -> object:
        """绑定 MIR 变量。"""

        ...

    def _emit_vref_instr(self, instruction: MirInstr) -> bool:
        """发出 vref 指令。"""

        ...

    def _emit_memory_instr(self, instruction: MirInstr) -> bool:
        """发出内存指令。"""

        ...

    def _declare_global_var(self, variable: MirGlobalVar) -> None:
        """声明全局变量。"""

        ...

    def register_hir_classes(self, classes: list[HirClass]) -> None:
        """注册 HIR class。"""

        ...

    def _declare_class_type(self, cls: HirClass) -> None:
        """声明 class 类型。"""

        ...

    def _class_field_byte_offset(self, class_name: str, field_offset: int) -> int:
        """查询 class 字段字节偏移。"""

        ...

    def _closure_capture_metadata(
        self, function: HirFunction, capture_sources: list[object]
    ) -> object:
        """构造 closure capture metadata。"""

        ...

    def _closure_capture_types(
        self, function: HirFunction | None, metadata: object
    ) -> list[object]:
        """构造 closure capture LLVM 类型。"""

        ...

    def _closure_capture_copy_fn(
        self, function: HirFunction, capture_types: list[object], metadata: object
    ) -> object | None:
        """构造 closure capture copy callback。"""

        ...

    def _closure_capture_release_fn(
        self, function: HirFunction, capture_types: list[object], metadata: object
    ) -> object | None:
        """构造 closure capture release callback。"""

        ...

    def _llvm_variant_type(
        self,
        hir_type: HirType,
        *,
        callable_storage_abi: CallableStorageAbi | None,
    ) -> object:
        """解析 variant LLVM 类型。"""

        ...

    def _llvm_type_for_callable_storage_abi(
        self, hir_type: HirType, callable_storage_abi: CallableStorageAbi | None
    ) -> object:
        """按 callable storage ABI 解析 LLVM 类型。"""

        ...

    def _retain_value_for_container_boundary(
        self, value: object, hir_type: HirType, source_var: MirVar | None
    ) -> object:
        """保留容器边界值。"""

        ...

    def _retain_tuple_for_value_boundary(
        self, value: object, hir_type: HirType, source_var: MirVar | None
    ) -> object:
        """保留 tuple value boundary 值。"""

        ...


class _CallableStorageVerifyState(Protocol):
    """当前 gate 阶段实际消费的显式状态契约。"""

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
    """执行当前 gate 阶段。

    Args:
        state: gate 阶段共享状态。

    Returns:
        更新后的 gate 状态。"""
    if state.abis["variant"] is not None:
        state.fn = state.ll.create_function(
            state.layout_codegen._llvm_module,  # pyright: ignore[reportPrivateUsage]  # gate probe 跨对象静态 contract 访问
            state.ll.create_function_type(
                state.layout_codegen._void,  # pyright: ignore[reportPrivateUsage]  # gate probe 跨对象静态 contract 访问
                [],
            ),
            "callable_storage_abi_gate_vref_extract",
        )
        state.block = state.fn.append_basic_block("entry")
        state.layout_codegen.set_codegen_builder(
            state.ll.create_ir_builder_at(state.block)
        )
        state.source = state.MirVar(
            name="%vref_value", type=state.HirUnresolvedType(name="vref")
        )
        state.layout_codegen._bind_mir_var(  # pyright: ignore[reportPrivateUsage, reportUnusedCallResult]  # gate probe 跨对象静态 contract 访问
            state.source,
            state.ll.create_constant(
                state.layout_codegen._vref_type,  # pyright: ignore[reportPrivateUsage]  # gate probe 跨对象静态 contract 访问
                None,
            ),
        )
        state.dest = state.MirVar(name="%obj", type=state.ref_variant_type)
        state.dest.ref_inner_callable_storage_abi = state.abis["variant"]
        state.layout_codegen._emit_vref_instr(  # pyright: ignore[reportPrivateUsage, reportUnusedCallResult]  # gate probe 跨对象静态 contract 访问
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
            state.layout_codegen._llvm_module,  # pyright: ignore[reportPrivateUsage]  # gate probe 跨对象静态 contract 访问
            state.ll.create_function_type(
                state.layout_codegen._void,  # pyright: ignore[reportPrivateUsage]  # gate probe 跨对象静态 contract 访问
                [],
            ),
            "callable_storage_abi_gate_ptr_add",
        )
        state.block = state.fn.append_basic_block("entry")
        state.layout_codegen.set_codegen_builder(
            state.ll.create_ir_builder_at(state.block)
        )
        state.dest = state.MirVar(name="%ptr_add_result", type=state.ref_variant_type)
        state.dest.ref_inner_callable_storage_abi = state.abis["variant"]
        state.layout_codegen._emit_memory_instr(  # pyright: ignore[reportPrivateUsage, reportUnusedCallResult]  # gate probe 跨对象静态 contract 访问
            state.MirInstr(
                opcode=state.Opcode.PTR_ADD,
                lhs=state.MirOperand(kind="const", value=0, type=state.int64_type),
                rhs=state.MirOperand(kind="const", value=0, type=state.int64_type),
                dest=state.dest,
            )
        )
    state.ptr_add_variant_abis = state.seen_layout_variant_abis[
        state.ptr_add_seen_offset :
    ]
    state.raw_alloc_seen_offset = len(state.seen_layout_variant_abis)
    if state.abis["variant"] is not None:
        state.fn = state.ll.create_function(
            state.layout_codegen._llvm_module,  # pyright: ignore[reportPrivateUsage]  # gate probe 跨对象静态 contract 访问
            state.ll.create_function_type(
                state.layout_codegen._void,  # pyright: ignore[reportPrivateUsage]  # gate probe 跨对象静态 contract 访问
                [],
            ),
            "callable_storage_abi_gate_raw_alloc",
        )
        state.block = state.fn.append_basic_block("entry")
        state.layout_codegen.set_codegen_builder(
            state.ll.create_ir_builder_at(state.block)
        )
        state.dest = state.MirVar(name="%raw_alloc_result", type=state.ref_variant_type)
        state.dest.ref_inner_callable_storage_abi = state.abis["variant"]
        state.layout_codegen._emit_memory_instr(  # pyright: ignore[reportPrivateUsage, reportUnusedCallResult]  # gate probe 跨对象静态 contract 访问
            state.MirInstr(
                opcode=state.Opcode.RAW_ALLOC,
                lhs=state.MirOperand(kind="const", value=1, type=state.int64_type),
                rhs=state.MirOperand(kind="const", value=state.variant_type),
                dest=state.dest,
            )
        )
    state.raw_alloc_variant_abis = state.seen_layout_variant_abis[
        state.raw_alloc_seen_offset :
    ]
    state.global_variant_seen_offset = len(state.seen_layout_variant_abis)
    if state.abis["variant"] is not None:
        state.global_var = state.MirGlobalVar(
            name="callable_storage_abi_gate_global_variant",
            symbol="@callable_storage_abi_gate_global_variant",
            type=state.variant_type,
        )
        state.global_var.callable_storage_abi = state.abis["variant"]
        state.layout_codegen._declare_global_var(  # pyright: ignore[reportPrivateUsage]  # gate probe 跨对象静态 contract 访问
            state.global_var
        )
    state.global_variant_abis = state.seen_layout_variant_abis[
        state.global_variant_seen_offset :
    ]
    state.global_array_seen_offset = len(state.seen_array_layout_abis)
    if state.abis["array_tuple"] is not None:
        state.global_var = state.MirGlobalVar(
            name="callable_storage_abi_gate_global_array",
            symbol="@callable_storage_abi_gate_global_array",
            type=state.array_tuple_type,
        )
        state.global_var.callable_storage_abi = state.abis["array_tuple"]
        state.layout_codegen._declare_global_var(  # pyright: ignore[reportPrivateUsage]  # gate probe 跨对象静态 contract 访问
            state.global_var
        )
    state.global_array_abis = state.seen_array_layout_abis[
        state.global_array_seen_offset :
    ]
    state.class_field_seen_offset = len(state.seen_layout_variant_abis)
    if state.abis["variant"] is not None:
        state.field_decl = state.HirVarDecl(
            name="payload", type_annotation=state.variant_type
        )
        state.field_decl.resolved_type = state.variant_type
        state.cls = state.HirClass(
            name="CallableStorageAbiGateBox", members=[state.field_decl]
        )
        state.cls.direct_field_types = {"payload": state.variant_type}
        state.cls.field_types = {"payload": state.variant_type}
        state.layout_codegen._callable_abi_metadata.class_callable_field_storage[  # pyright: ignore[reportPrivateUsage]  # gate probe 跨对象静态 contract 访问
            state.cls.name
        ] = _field_storage_metadata(
            "payload",
            state.abis["variant"],
        )
        state.layout_codegen.register_hir_classes([state.cls])
        state.layout_codegen._declare_class_type(  # pyright: ignore[reportPrivateUsage]  # gate probe 跨对象静态 contract 访问
            state.cls
        )
    state.class_field_variant_abis = state.seen_layout_variant_abis[
        state.class_field_seen_offset :
    ]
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
        state.layout_codegen._callable_abi_metadata.class_callable_field_storage[  # pyright: ignore[reportPrivateUsage]  # gate probe 跨对象静态 contract 访问
            state.cls.name
        ] = _field_storage_metadata(
            "array_payload",
            state.abis["array_tuple"],
        )
        state.layout_codegen.register_hir_classes([state.cls])
        state.layout_codegen._declare_class_type(  # pyright: ignore[reportPrivateUsage]  # gate probe 跨对象静态 contract 访问
            state.cls
        )
    state.class_field_array_abis = state.seen_array_layout_abis[
        state.class_field_array_seen_offset :
    ]
    state.inherited_field_offset_seen_offset = len(state.seen_layout_variant_abis)
    if state.abis["variant"] is not None:
        state.base_field = state.HirVarDecl(
            name="payload", type_annotation=state.variant_type
        )
        state.base_field.resolved_type = state.variant_type
        state.base_cls = state.HirClass(
            name="CallableStorageAbiGateBase", members=[state.base_field]
        )
        state.base_cls.direct_field_types = {"payload": state.variant_type}
        state.base_cls.field_types = {"payload": state.variant_type}
        state.layout_codegen._callable_abi_metadata.class_callable_field_storage[  # pyright: ignore[reportPrivateUsage]  # gate probe 跨对象静态 contract 访问
            state.base_cls.name
        ] = _field_storage_metadata(
            "payload",
            state.abis["variant"],
        )
        state.child_field = state.HirVarDecl(
            name="value", type_annotation=state.int64_type
        )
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
        state.layout_codegen._class_field_byte_offset(  # pyright: ignore[reportPrivateUsage, reportUnusedCallResult]  # gate probe 跨对象静态 contract 访问
            state.child_cls.name, 1
        )
    state.inherited_field_offset_variant_abis = state.seen_layout_variant_abis[
        state.inherited_field_offset_seen_offset :
    ]
    state.closure_variant_seen_offset = len(state.seen_layout_variant_abis)
    if state.abis["variant"] is not None:
        state.source = state.MirVar(name="%capture_value", type=state.variant_type)
        state.source.callable_storage_abi = state.abis["variant"]
        state.captured = state.HirVarDecl(
            name="capture_value", type_annotation=state.variant_type
        )
        state.captured.resolved_type = state.variant_type
        state.func = state.HirFunction(
            name="callable_storage_abi_gate_closure_variant",
            params=[],
            return_type=state.int64_type,
            body=[],
        )
        state.func.captured_vars = [state.captured]
        state.func.captured_by_ref = []
        state.capture_metadata = state.layout_codegen._closure_capture_metadata(  # pyright: ignore[reportPrivateUsage]  # gate probe 跨对象静态 contract 访问
            state.func,
            [state.source],
        )
        state.layout_codegen._closure_capture_types(  # pyright: ignore[reportPrivateUsage, reportUnusedCallResult]  # gate probe 跨对象静态 contract 访问
            state.func,
            state.capture_metadata,
        )
    state.closure_variant_abis = state.seen_layout_variant_abis[
        state.closure_variant_seen_offset :
    ]
    state.closure_copy_seen_offset = len(state.seen_variant_copy_member_abis)
    state.closure_release_seen_offset = len(state.seen_variant_destroy_member_abis)
    if state.abis["variant"] is not None:
        if "cy_alloc" not in state.layout_codegen._llvm_module.globals:  # pyright: ignore[reportPrivateUsage]  # gate probe 跨对象静态 contract 访问
            state.ll.create_function(  # pyright: ignore[reportUnusedCallResult]  # gate probe 跨对象静态 contract 访问
                state.layout_codegen._llvm_module,  # pyright: ignore[reportPrivateUsage]  # gate probe 跨对象静态 contract 访问
                state.ll.create_function_type(
                    state.ll.create_pointer_type(
                        state.layout_codegen._int8,  # pyright: ignore[reportPrivateUsage]  # gate probe 跨对象静态 contract 访问
                    ),
                    [
                        state.layout_codegen._int64,  # pyright: ignore[reportPrivateUsage]  # gate probe 跨对象静态 contract 访问
                        state.layout_codegen._int64,  # pyright: ignore[reportPrivateUsage]  # gate probe 跨对象静态 contract 访问
                    ],
                ),
                "cy_alloc",
            )
        state.source = state.MirVar(
            name="%capture_value_for_lifecycle", type=state.variant_type
        )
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
        state.capture_metadata = state.layout_codegen._closure_capture_metadata(  # pyright: ignore[reportPrivateUsage]  # gate probe 跨对象静态 contract 访问
            state.func,
            [state.source],
        )
        state.capture_types = state.layout_codegen._closure_capture_types(  # pyright: ignore[reportPrivateUsage]  # gate probe 跨对象静态 contract 访问
            state.func,
            state.capture_metadata,
        )
        state.layout_codegen._closure_capture_copy_fn(  # pyright: ignore[reportPrivateUsage, reportUnusedCallResult]  # gate probe 跨对象静态 contract 访问
            state.func,
            state.capture_types,
            state.capture_metadata,
        )
        state.layout_codegen._closure_capture_release_fn(  # pyright: ignore[reportPrivateUsage, reportUnusedCallResult]  # gate probe 跨对象静态 contract 访问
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
        state.source = state.MirVar(
            name="%capture_value_addr", type=state.ref_variant_type
        )
        state.source.ref_inner_callable_storage_abi = state.abis["variant"]
        state.captured = state.HirVarDecl(
            name="capture_value", type_annotation=state.variant_type
        )
        state.captured.resolved_type = state.variant_type
        state.func = state.HirFunction(
            name="callable_storage_abi_gate_closure_by_ref_variant",
            params=[],
            return_type=state.int64_type,
            body=[],
        )
        state.func.captured_vars = [state.captured]
        state.func.captured_by_ref = [state.captured]
        state.capture_metadata = state.layout_codegen._closure_capture_metadata(  # pyright: ignore[reportPrivateUsage]  # gate probe 跨对象静态 contract 访问
            state.func,
            [state.source],
        )
        state.layout_codegen._closure_capture_types(  # pyright: ignore[reportPrivateUsage, reportUnusedCallResult]  # gate probe 跨对象静态 contract 访问
            state.func,
            state.capture_metadata,
        )
    state.closure_by_ref_variant_abis = state.seen_layout_variant_abis[
        state.closure_by_ref_seen_offset :
    ]
    state.variant_value_retain_seen_offset = len(state.seen_variant_copy_member_abis)
    if state.abis["variant"] is not None:
        state.fn = state.ll.create_function(
            state.layout_codegen._llvm_module,  # pyright: ignore[reportPrivateUsage]  # gate probe 跨对象静态 contract 访问
            state.ll.create_function_type(
                state.layout_codegen._void,  # pyright: ignore[reportPrivateUsage]  # gate probe 跨对象静态 contract 访问
                [],
            ),
            "callable_storage_abi_gate_variant_retain",
        )
        state.block = state.fn.append_basic_block("entry")
        state.layout_codegen.set_codegen_builder(
            state.ll.create_ir_builder_at(state.block)
        )
        state.variant_value = state.ll.create_constant(
            state.layout_codegen._llvm_variant_type(  # pyright: ignore[reportPrivateUsage]  # gate probe 跨对象静态 contract 访问
                state.variant_type, callable_storage_abi=state.abis["variant"]
            ),
            None,
        )
        state.source = state.MirVar(name="%variant_value", type=state.variant_type)
        state.source.callable_storage_abi = state.abis["variant"]
        state.layout_codegen._retain_value_for_container_boundary(  # pyright: ignore[reportPrivateUsage, reportUnusedCallResult]  # gate probe 跨对象静态 contract 访问
            state.variant_value, state.variant_type, state.source
        )
        state.layout_codegen._builder.ret_void()  # pyright: ignore[reportPrivateUsage, reportUnusedCallResult]  # gate probe 跨对象静态 contract 访问
    state.variant_value_retain_member_abis = state.seen_variant_copy_member_abis[
        state.variant_value_retain_seen_offset :
    ]
    state.container_retain_seen_offset = len(state.seen_container_retain_abis)
    state.container_ptr = state.ll.create_constant(
        state.ll.create_pointer_type(
            state.layout_codegen._int8,  # pyright: ignore[reportPrivateUsage]  # gate probe 跨对象静态 contract 访问
        ),
        None,
    )
    if state.abis["list_tuple"] is not None:
        state.source = state.MirVar(name="%list_value", type=state.list_tuple_type)
        state.source.callable_storage_abi = state.abis["list_tuple"]
        state.layout_codegen._retain_value_for_container_boundary(  # pyright: ignore[reportPrivateUsage, reportUnusedCallResult]  # gate probe 跨对象静态 contract 访问
            state.container_ptr, state.list_tuple_type, state.source
        )
    if state.abis["dict_tuple"] is not None:
        state.source = state.MirVar(name="%dict_value", type=state.dict_tuple_type)
        state.source.callable_storage_abi = state.abis["dict_tuple"]
        state.layout_codegen._retain_value_for_container_boundary(  # pyright: ignore[reportPrivateUsage, reportUnusedCallResult]  # gate probe 跨对象静态 contract 访问
            state.container_ptr, state.dict_tuple_type, state.source
        )
    if state.abis["set_tuple"] is not None:
        state.source = state.MirVar(name="%set_value", type=state.set_tuple_type)
        state.source.callable_storage_abi = state.abis["set_tuple"]
        state.layout_codegen._retain_value_for_container_boundary(  # pyright: ignore[reportPrivateUsage, reportUnusedCallResult]  # gate probe 跨对象静态 contract 访问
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
            state.layout_codegen._llvm_module,  # pyright: ignore[reportPrivateUsage]  # gate probe 跨对象静态 contract 访问
            state.ll.create_function_type(
                state.layout_codegen._void,  # pyright: ignore[reportPrivateUsage]  # gate probe 跨对象静态 contract 访问
                [],
            ),
            "callable_storage_abi_gate_tuple_retain",
        )
        state.block = state.fn.append_basic_block("entry")
        state.layout_codegen.set_codegen_builder(
            state.ll.create_ir_builder_at(state.block)
        )
        state.tuple_value = state.ll.create_constant(
            state.layout_codegen._llvm_type_for_callable_storage_abi(  # pyright: ignore[reportPrivateUsage]  # gate probe 跨对象静态 contract 访问
                state.tuple_value_type, state.tuple_value_abi
            ),
            None,
        )
        state.source = state.MirVar(name="%tuple_value", type=state.tuple_value_type)
        state.source.callable_storage_abi = state.tuple_value_abi
        state.layout_codegen._retain_tuple_for_value_boundary(  # pyright: ignore[reportPrivateUsage, reportUnusedCallResult]  # gate probe 跨对象静态 contract 访问
            state.tuple_value, state.tuple_value_type, state.source
        )
        state.layout_codegen._builder.ret_void()  # pyright: ignore[reportPrivateUsage, reportUnusedCallResult]  # gate probe 跨对象静态 contract 访问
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
