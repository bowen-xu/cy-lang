"""编译器 gate 的一个阶段实现。"""

from __future__ import annotations

from collections.abc import Callable, Container
from typing import Protocol, cast

from cyc.hir.declaration_nodes import HirFunction, HirParam
from cyc.hir.expression_nodes import (
    HirArrayConsExpr,
    HirBinOp,
    HirCall,
    HirLiteral,
    HirNameRef,
    HirSubscript,
    HirTupleLiteral,
)
from cyc.hir.module_nodes import HirModule
from cyc.hir.statement_nodes import HirAssign, HirFor, HirReturn, HirVarDecl
from cyc.hir.type_nodes import (
    HirArrayType,
    HirPrimitiveType,
    HirTupleType,
    HirType,
    HirUnresolvedType,
    PrimitiveKind,
)
from cyc.mir.callable_storage_abi import CallableStorageAbi
from cyc.mir.ir import MirInstr, MirOperand, MirVar, Opcode
from tools.compiler_gate_probe_contract import compiler_gate_probe_errors

__all__: list[str] = []


class _Block(Protocol):
    """声明 gate 探针需要的基本块接口。"""


class _Builder(Protocol):
    """声明 gate 探针需要的 builder 接口。"""

    def alloca(self, value_type: object, *, name: str) -> object:
        """为数组生命周期探针分配临时存储。"""

        ...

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

    def create_pointer_type(self, value_type: object) -> object:
        """创建后端指针类型。"""

        ...


class _Module(Protocol):
    globals: Container[str]


class _CodeGen(Protocol):
    """声明本阶段使用的 codegen 能力，而非完整 facade。"""

    _llvm_module: _Module
    _void: object
    _int8: object
    _int64: object
    _builder: _Builder

    def set_codegen_builder(self, builder: _Builder) -> None:
        """安装临时 builder。"""

        ...

    def _bind_mir_var(self, variable: MirVar, value: object) -> object:
        """绑定 MIR 变量。"""

        ...

    def _emit_new_array(self, instruction: MirInstr) -> None:
        """发出数组构造。"""

        ...

    def _emit_placement_array(self, instruction: MirInstr) -> None:
        """发出 placement array 构造。"""

        ...

    def _llvm_tuple_type_for_abi(
        self, hir_type: HirType, *, callable_storage_abi: CallableStorageAbi | None
    ) -> object:
        """解析 tuple callable storage LLVM 类型。"""

        ...

    def _llvm_type_for_callable_storage_abi(
        self, hir_type: HirType, callable_storage_abi: CallableStorageAbi | None
    ) -> object:
        """按 callable storage ABI 解析 LLVM 类型。"""

        ...

    def _llvm_type_for_mir_var(self, variable: MirVar) -> object:
        """解析 MIR 变量 LLVM 类型。"""

        ...


class _Lowerer(Protocol):
    """声明 MIR lowering 探针需要的最小接口。"""

    def lower_module(self, module: HirModule) -> _LoweredModule:
        """将 HIR module 降为 MIR module。"""

        ...


class _LoweredBlock(Protocol):
    instructions: list[MirInstr]


class _LoweredFunction(Protocol):
    name: str
    blocks: dict[str, _LoweredBlock]
    locals: list[MirVar]


class _LoweredModule(Protocol):
    functions: list[_LoweredFunction]


class _CallableStorageVerifyState(Protocol):
    """当前 gate 阶段实际消费的显式状态契约。"""

    abis: dict[str, CallableStorageAbi | None]
    ll: _Ll
    layout_codegen: _CodeGen
    MirLowerer: type[_Lowerer]
    MirVar: type[MirVar]
    MirInstr: type[MirInstr]
    MirOperand: type[MirOperand]
    Opcode: type[Opcode]
    HirArrayType: type[HirArrayType]
    HirTupleType: type[HirTupleType]
    HirUnresolvedType: type[HirUnresolvedType]
    HirNameRef: type[HirNameRef]
    HirLiteral: type[HirLiteral]
    HirSubscript: type[HirSubscript]
    HirTupleLiteral: type[HirTupleLiteral]
    HirArrayConsExpr: type[HirArrayConsExpr]
    HirBinOp: type[HirBinOp]
    HirCall: type[HirCall]
    HirVarDecl: type[HirVarDecl]
    HirFor: type[HirFor]
    HirAssign: type[HirAssign]
    HirFunction: type[HirFunction]
    HirParam: type[HirParam]
    HirReturn: type[HirReturn]
    HirModule: type[HirModule]
    HirPrimitiveType: type[HirPrimitiveType]
    PrimitiveKind: type[PrimitiveKind]
    clean_callable_storage_abi_for_type: Callable[[HirType], CallableStorageAbi | None]
    bind_storage_value_metadata_from_meta: Callable[
        [MirVar, HirType, dict[str, object]], None
    ]
    errors: list[str]
    int64_type: HirType
    callable_int: HirType
    ref_variant_type: HirType
    tuple_variant_type: HirType
    array_callable_type: HirArrayType
    array_bound_value: MirVar
    array_callable_layout: str
    array_callable_shapes: list[str]
    array_iterator_layout: str
    array_iterator_layout_abis: list[str]
    array_iterator_layout_seen_offset: int
    seen_array_layout_abis: list[str]
    array_iterator_layout_type: HirUnresolvedType
    array_iterator_layout_var: MirVar
    array_iterator_shapes: list[str]
    array_lifecycle_abis: list[str]
    array_lifecycle_seen_offset: int
    array_lifecycle_fn: _Function
    block: _Block
    array_meta: dict[str, object]
    new_array_dest: MirVar
    placement_dest: MirVar
    placement_type: object
    array_read_elem_type: HirTupleType
    array_read_type: HirArrayType
    values_ref: HirNameRef
    index: HirLiteral
    subscript: HirSubscript
    item_decl: HirVarDecl
    loop_values_ref: HirNameRef
    loop: HirFor
    iter_type: HirUnresolvedType
    saved_values_ref: HirNameRef
    iter_call: HirCall
    iter_decl: HirVarDecl
    iter_ref: HirNameRef
    saved_loop: HirFor
    needle_ref: HirNameRef
    membership_values_ref: HirNameRef
    contains: HirBinOp
    contains_decl: HirVarDecl
    zero: HirLiteral
    func: HirFunction
    lowered: _LoweredModule
    lowered_func: _LoweredFunction
    array_read_shapes: list[str]
    array_read_target_shapes: list[str]
    array_read_lowering_ok: bool
    array_mutation_elem_type: HirTupleType
    array_mutation_type: HirArrayType
    array_expr: HirArrayConsExpr
    values_decl: HirVarDecl
    assign_values_ref: HirNameRef
    assign_index: HirLiteral
    assign_target: HirSubscript
    assign_stmt: HirAssign
    array_constructor_shapes: list[str]
    array_mutation_addr_shapes: list[str]
    array_mutation_store_shapes: list[str]
    array_constructor_assignment_lowering_ok: bool
    array_scope_cleanup_lowering_ok: bool


def _dest_storage_description(
    instruction: MirInstr, prefixes: tuple[str, ...]
) -> str | None:
    """返回满足名称前缀的 MIR destination storage ABI 描述。"""

    destination = instruction.dest
    if destination is None or not destination.name.startswith(prefixes):
        return None
    abi = destination.callable_storage_abi
    return None if abi is None else abi.describe()


def _local_storage_description(variable: MirVar, names: set[str]) -> str | None:
    """返回指定 MIR local 的 storage ABI 描述。"""

    if variable.name not in names or variable.callable_storage_abi is None:
        return None
    return variable.callable_storage_abi.describe()


def _store_source_storage_description(instruction: MirInstr) -> str | None:
    """返回数组 mutation store source 的 storage ABI 描述。"""

    lhs = instruction.lhs
    rhs = instruction.rhs
    if instruction.opcode != Opcode.STORE or lhs is None or rhs is None:
        return None
    if lhs.kind != "var" or rhs.kind != "var":
        return None
    if not isinstance(lhs.value, MirVar) or not isinstance(rhs.value, MirVar):
        return None
    if not rhs.value.name.startswith(("%arr_gep", "%arr_elem")):
        return None
    abi = lhs.value.callable_storage_abi
    return None if abi is None else abi.describe()


def run(state: _CallableStorageVerifyState) -> object:
    """执行当前 gate 阶段。

    Args:
        state: gate 阶段共享状态。

    Returns:
        更新后的 gate 状态。"""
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
    if state.abis["ref_variant"] is not None:
        state.layout_codegen._llvm_type_for_callable_storage_abi(  # pyright: ignore[reportPrivateUsage, reportUnusedCallResult]  # gate probe 跨对象静态 contract 访问
            state.ref_variant_type, state.abis["ref_variant"]
        )
    if state.abis["tuple_variant"] is not None:
        state.layout_codegen._llvm_tuple_type_for_abi(  # pyright: ignore[reportPrivateUsage, reportUnusedCallResult]  # gate probe 跨对象静态 contract 访问
            state.tuple_variant_type, callable_storage_abi=state.abis["tuple_variant"]
        )
    state.array_callable_layout = (
        str(
            state.layout_codegen._llvm_type_for_callable_storage_abi(  # pyright: ignore[reportPrivateUsage]  # gate probe 跨对象静态 contract 访问
                state.array_callable_type, state.abis["array_callable"]
            )
        )
        if state.abis["array_callable"] is not None
        else ""
    )
    state.array_bound_value = state.MirVar(
        name="%array_bound_value", type=state.array_callable_type
    )
    state.bind_storage_value_metadata_from_meta(
        state.array_bound_value,
        state.array_callable_type,
        {"callable_storage_abi": state.abis["array_callable"]},
    )
    state.array_lifecycle_seen_offset = len(state.seen_array_layout_abis)
    if state.abis["array_callable"] is not None:
        state.array_lifecycle_fn = state.ll.create_function(
            state.layout_codegen._llvm_module,  # pyright: ignore[reportPrivateUsage]  # gate probe 跨对象静态 contract 访问
            state.ll.create_function_type(
                state.layout_codegen._void,  # pyright: ignore[reportPrivateUsage]  # gate probe 跨对象静态 contract 访问
                [],
            ),
            "callable_storage_abi_gate_array_lifecycle",
        )
        state.block = state.array_lifecycle_fn.append_basic_block("entry")
        state.layout_codegen.set_codegen_builder(
            state.ll.create_ir_builder_at(state.block)
        )
        state.array_meta = {
            "array_type": state.array_callable_type,
            "callable_storage_abi": state.abis["array_callable"],
            "skip_elem_ctor": True,
        }
        state.new_array_dest = state.MirVar(
            name="%array_lifecycle_new", type=state.array_callable_type
        )
        state.layout_codegen._emit_new_array(  # pyright: ignore[reportPrivateUsage]  # gate probe 跨对象静态 contract 访问
            state.MirInstr(
                opcode=state.Opcode.NEW_ARRAY,
                dest=state.new_array_dest,
                rhs=state.MirOperand(kind="const", value=state.array_meta),
            )
        )
        state.placement_dest = state.MirVar(
            name="%array_lifecycle_placement", type=state.array_callable_type
        )
        state.placement_type = state.layout_codegen._llvm_type_for_callable_storage_abi(  # pyright: ignore[reportPrivateUsage]  # gate probe 跨对象静态 contract 访问
            state.array_callable_type, state.abis["array_callable"]
        )
        state.layout_codegen._bind_mir_var(  # pyright: ignore[reportPrivateUsage, reportUnusedCallResult]  # gate probe 跨对象静态 contract 访问
            state.placement_dest,
            state.layout_codegen._builder.alloca(  # pyright: ignore[reportPrivateUsage]  # gate probe 跨对象静态 contract 访问
                state.placement_type, name="array_lifecycle_placement"
            ),
        )
        state.layout_codegen._emit_placement_array(  # pyright: ignore[reportPrivateUsage]  # gate probe 跨对象静态 contract 访问
            state.MirInstr(
                opcode=state.Opcode.PLACEMENT_ARRAY,
                lhs=state.MirOperand(kind="var", value=state.placement_dest),
                rhs=state.MirOperand(kind="const", value=state.array_meta),
            )
        )
        state.layout_codegen._builder.ret_void()  # pyright: ignore[reportPrivateUsage, reportUnusedCallResult]  # gate probe 跨对象静态 contract 访问
    state.array_lifecycle_abis = state.seen_array_layout_abis[
        state.array_lifecycle_seen_offset :
    ]
    state.array_iterator_layout_seen_offset = len(state.seen_array_layout_abis)
    state.array_iterator_layout_type = state.HirUnresolvedType(
        name="array.iterator.storage"
    )
    state.array_iterator_layout_type.iterator_metadata.inner = (
        state.array_callable_type.inner
    )
    state.array_iterator_layout_type.iterator_metadata.array_size = cast(
        int, state.array_callable_type.size
    )
    state.array_iterator_layout_var = state.MirVar(
        name="%array_iterator_layout", type=state.array_iterator_layout_type
    )
    state.array_iterator_layout_var.callable_storage_abi = state.abis["array_callable"]
    state.array_iterator_layout = (
        str(
            state.layout_codegen._llvm_type_for_mir_var(  # pyright: ignore[reportPrivateUsage]  # gate probe 跨对象静态 contract 访问
                state.array_iterator_layout_var
            )
        )
        if state.abis["array_callable"] is not None
        else ""
    )
    state.array_iterator_layout_abis = state.seen_array_layout_abis[
        state.array_iterator_layout_seen_offset :
    ]
    state.array_read_lowering_ok = False
    try:
        state.array_read_elem_type = state.HirTupleType(elements=[state.callable_int])
        state.array_read_type = state.HirArrayType(
            inner=state.array_read_elem_type, size=2
        )
        state.values_ref = state.HirNameRef(name="values")
        state.values_ref.resolved_type = state.array_read_type
        state.index = state.HirLiteral(value=0, kind="int")
        state.index.resolved_type = state.int64_type
        state.subscript = state.HirSubscript(obj=state.values_ref, index=state.index)
        state.subscript.resolved_type = state.array_read_elem_type
        state.item_decl = state.HirVarDecl(
            name="item",
            type_annotation=state.array_read_elem_type,
            initializer=state.subscript,
        )
        state.item_decl.resolved_type = state.array_read_elem_type
        state.loop_values_ref = state.HirNameRef(name="values")
        state.loop_values_ref.resolved_type = state.array_read_type
        state.loop = state.HirFor(
            target="loop_item", iterable=state.loop_values_ref, body=[]
        )
        state.iter_type = state.HirUnresolvedType(name="array.iterator")
        state.iter_type.iterator_metadata.inner = state.array_read_elem_type
        state.iter_type.iterator_metadata.array_size = 2
        state.saved_values_ref = state.HirNameRef(name="values")
        state.saved_values_ref.resolved_type = state.array_read_type
        state.iter_call = state.HirCall(
            callee=state.HirNameRef(name="iter"), args=[state.saved_values_ref]
        )
        state.iter_call.resolved_type = state.iter_type
        state.iter_decl = state.HirVarDecl(
            name="it", type_annotation=state.iter_type, initializer=state.iter_call
        )
        state.iter_decl.resolved_type = state.iter_type
        state.iter_ref = state.HirNameRef(name="it")
        state.iter_ref.resolved_type = state.iter_type
        state.saved_loop = state.HirFor(
            target="saved_loop_item", iterable=state.iter_ref, body=[]
        )
        state.needle_ref = state.HirNameRef(name="needle")
        state.needle_ref.resolved_type = state.array_read_elem_type
        state.membership_values_ref = state.HirNameRef(name="values")
        state.membership_values_ref.resolved_type = state.array_read_type
        state.contains = state.HirBinOp(
            op="in", left=state.needle_ref, right=state.membership_values_ref
        )
        state.contains.resolved_type = state.HirPrimitiveType(
            kind=state.PrimitiveKind.BOOL
        )
        state.contains_decl = state.HirVarDecl(
            name="has_item",
            type_annotation=state.contains.resolved_type,
            initializer=state.contains,
        )
        state.contains_decl.resolved_type = state.contains.resolved_type
        state.zero = state.HirLiteral(value=0, kind="int")
        state.zero.resolved_type = state.int64_type
        state.func = state.HirFunction(
            name="callable_storage_abi_gate_array_read",
            params=[
                state.HirParam(name="values", type_annotation=state.array_read_type),
                state.HirParam(
                    name="needle", type_annotation=state.array_read_elem_type
                ),
            ],
            return_type=state.int64_type,
            body=[
                state.item_decl,
                state.loop,
                state.iter_decl,
                state.saved_loop,
                state.contains_decl,
                state.HirReturn(value=state.zero),
            ],
        )
        state.lowered = state.MirLowerer().lower_module(
            state.HirModule(name="array_read_gate", declarations=[state.func])
        )
        state.lowered_func = next(
            item
            for item in state.lowered.functions
            if item.name == "callable_storage_abi_gate_array_read"
        )
        state.array_read_shapes = [
            description
            for block in state.lowered_func.blocks.values()
            for instr in block.instructions
            if (
                description := _dest_storage_description(
                    instr,
                    (
                        "%arr_elem",
                        "%subscript",
                        "%array_iter_elem",
                        "%array_iter_value",
                        "%array_contains_elem",
                    ),
                )
            )
            is not None
        ]
        state.array_iterator_shapes = [
            description
            for block in state.lowered_func.blocks.values()
            for instr in block.instructions
            if (
                description := _dest_storage_description(
                    instr, ("%array_iter", "%array_iter_array_slot")
                )
            )
            is not None
        ]
        state.array_read_target_shapes = [
            description
            for local in state.lowered_func.locals
            if (
                description := _local_storage_description(
                    local,
                    {"%item_addr", "%loop_item_addr", "%saved_loop_item_addr"},
                )
            )
            is not None
        ]
        state.array_read_lowering_ok = (
            state.array_read_shapes.count("tuple(callable(clean))") >= 8
            and state.array_iterator_shapes.count("array(tuple(callable(clean)))") >= 2
            and (state.array_read_target_shapes.count("tuple(callable(clean))") >= 3)
        )
    except compiler_gate_probe_errors() as exc:
        state.errors.append(
            "array read lowering recursive ABI probe failed: "
            + f"{type(exc).__name__}: {exc}"
        )
    state.array_constructor_assignment_lowering_ok = False
    try:
        state.array_mutation_elem_type = state.HirTupleType(
            elements=[state.callable_int]
        )
        state.array_mutation_type = state.HirArrayType(
            inner=state.array_mutation_elem_type, size=1
        )

        def array_callable_tuple_value() -> HirTupleLiteral:
            """提供工具层的 array_callable_tuple_value 操作。"""
            f_ref = state.HirNameRef(name="f")
            f_ref.resolved_type = state.callable_int
            tuple_value = state.HirTupleLiteral(elements=[f_ref])
            tuple_value.resolved_type = state.array_mutation_elem_type
            return tuple_value

        state.array_expr = state.HirArrayConsExpr(
            element_type=state.array_mutation_elem_type,
            size=1,
            elements=[array_callable_tuple_value()],
        )
        state.array_expr.resolved_type = state.array_mutation_type
        state.values_decl = state.HirVarDecl(
            name="values",
            type_annotation=state.array_mutation_type,
            initializer=state.array_expr,
        )
        state.values_decl.resolved_type = state.array_mutation_type
        state.assign_values_ref = state.HirNameRef(name="values")
        state.assign_values_ref.resolved_type = state.array_mutation_type
        state.assign_index = state.HirLiteral(value=0, kind="int")
        state.assign_index.resolved_type = state.int64_type
        state.assign_target = state.HirSubscript(
            obj=state.assign_values_ref, index=state.assign_index
        )
        state.assign_target.resolved_type = state.array_mutation_elem_type
        state.assign_stmt = state.HirAssign(
            target=state.assign_target, value=array_callable_tuple_value()
        )
        state.zero = state.HirLiteral(value=0, kind="int")
        state.zero.resolved_type = state.int64_type
        state.func = state.HirFunction(
            name="callable_storage_abi_gate_array_constructor_assignment",
            params=[state.HirParam(name="f", type_annotation=state.callable_int)],
            return_type=state.int64_type,
            body=[
                state.values_decl,
                state.assign_stmt,
                state.HirReturn(value=state.zero),
            ],
        )
        state.lowered = state.MirLowerer().lower_module(
            state.HirModule(
                name="array_constructor_assignment_gate", declarations=[state.func]
            )
        )
        state.lowered_func = next(
            item
            for item in state.lowered.functions
            if item.name == "callable_storage_abi_gate_array_constructor_assignment"
        )
        state.array_constructor_shapes = [
            description
            for block in state.lowered_func.blocks.values()
            for instr in block.instructions
            if (description := _dest_storage_description(instr, ("%array",)))
            is not None
        ]
        state.array_mutation_addr_shapes = [
            description
            for block in state.lowered_func.blocks.values()
            for instr in block.instructions
            if (
                description := _dest_storage_description(
                    instr, ("%arr_gep", "%arr_elem")
                )
            )
            is not None
        ]
        state.array_mutation_store_shapes = [
            description
            for block in state.lowered_func.blocks.values()
            for instr in block.instructions
            if (description := _store_source_storage_description(instr)) is not None
        ]
        state.array_constructor_assignment_lowering_ok = (
            "array(tuple(callable(clean)))" in state.array_constructor_shapes
            and state.array_mutation_addr_shapes.count("tuple(callable(clean))") >= 2
            and (state.array_mutation_store_shapes.count("tuple(callable(clean))") >= 2)
        )
    except compiler_gate_probe_errors() as exc:
        state.errors.append(
            "array constructor/assignment recursive ABI probe failed: "
            + f"{type(exc).__name__}: {exc}"
        )
    state.array_scope_cleanup_lowering_ok = False
