"""编译器 gate 的一个阶段实现。"""

from __future__ import annotations

from collections.abc import Callable
from typing import Protocol, cast

from cyc.hir.declaration_nodes import HirFunction, HirParam
from cyc.hir.expression_nodes import (
    HirArrayConsExpr,
    HirNameRef,
    HirTupleLiteral,
)
from cyc.hir.module_nodes import HirModule
from cyc.hir.statement_nodes import HirReturn
from cyc.hir.type_nodes import (
    HirArrayType,
    HirTupleType,
    HirType,
    HirUnresolvedType,
)
from cyc.mir.callable_storage_abi import CallableStorageAbi
from cyc.mir.ir import (
    MirFunction,
    MirInstr,
    MirOperand,
    MirVar,
    Opcode,
)
from cyc.mir.ir import (
    MirModule as MirModuleResult,
)
from tools.compiler_gate_probe_contract import compiler_gate_probe_errors

__all__: list[str] = []


class _DescribedValue(Protocol):
    """声明 gate 探针需要的稳定 ABI 描述接口。"""

    def describe(self) -> str:
        """返回稳定的 ABI 描述。"""

        ...


def _describe_storage_abi(value: object) -> str | None:
    """读取可选 ABI 描述，避免将动态 payload 扩散为 Any。"""

    if value is None:
        return None
    return cast(_DescribedValue, value).describe()


class _Block(Protocol):
    """声明 gate 探针需要的基本块接口。"""

    is_terminated: bool


class _Builder(Protocol):
    """声明 gate 探针需要的临时 IR builder 接口。"""

    block: _Block

    def alloca(self, value_type: object, *, name: str) -> object:
        """为清理探针分配临时存储。"""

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

    def create_constant(self, value_type: object, value: object) -> object:
        """创建后端常量。"""

        ...


class _SupportProbe(Protocol):
    """声明 zero-cost fast-path 支持探针。"""

    def _type_supports_zero_cost_fast_path(self, hir_type: HirType) -> bool:
        """判断类型是否支持 zero-cost fast path。"""

        ...


class _CodeGen(Protocol):
    """声明本阶段使用的 codegen 能力，而非完整 codegen facade。"""

    _llvm_module: object
    _void: object
    _builder: _Builder

    def _declare_function(self, function: MirFunction) -> None:
        """声明 MIR 函数。"""

        ...

    def set_codegen_builder(self, builder: _Builder) -> None:
        """安装临时 builder。"""

        ...

    def _bind_mir_var(self, variable: MirVar, value: object) -> object:
        """绑定 MIR 变量。"""

        ...

    def _llvm_type_for_callable_storage_abi(
        self, hir_type: HirType, callable_storage_abi: CallableStorageAbi | None
    ) -> object:
        """按 callable storage ABI 解析 LLVM 类型。"""

        ...

    def _emit_array_copy(self, instruction: MirInstr) -> None:
        """发出数组复制。"""

        ...

    def _emit_delete_array(self, instruction: MirInstr) -> None:
        """发出数组销毁。"""

        ...

    def _emit_array_ctor_cleanup(self, instruction: MirInstr) -> None:
        """发出数组构造失败清理。"""

        ...


class _Lowerer(Protocol):
    """声明 MIR lowering 探针需要的最小接口。"""

    def lower_module(self, module: HirModule) -> MirModuleResult:
        """将 HIR module 降为 MIR module。"""

        ...


class _CallableStorageVerifyState(Protocol):
    """当前 gate 阶段实际消费的显式状态契约。"""

    abis: dict[str, CallableStorageAbi | None]
    ll: _Ll
    layout_codegen: _CodeGen
    support_probe: _SupportProbe
    MirVar: type[MirVar]
    MirInstr: type[MirInstr]
    MirOperand: type[MirOperand]
    MirFunction: type[MirFunction]
    Opcode: type[Opcode]
    MirLowerer: type[_Lowerer]
    HirUnresolvedType: type[HirUnresolvedType]
    HirArrayType: type[HirArrayType]
    HirTupleType: type[HirTupleType]
    HirNameRef: type[HirNameRef]
    HirTupleLiteral: type[HirTupleLiteral]
    HirArrayConsExpr: type[HirArrayConsExpr]
    HirFunction: type[HirFunction]
    HirParam: type[HirParam]
    HirReturn: type[HirReturn]
    HirModule: type[HirModule]
    clean_callable_storage_abi_for_type: Callable[[HirType], CallableStorageAbi | None]
    errors: list[str]
    int64_type: HirType
    callable_int: HirType
    ref_variant_type: HirType
    list_tuple_type: HirType
    dict_tuple_type: HirType
    set_tuple_type: HirType
    tuple_value_type: HirType
    variant_type: HirType
    dict_iterator_type: HirUnresolvedType
    dict_values_view_type: HirType
    dict_items_view_type: HirType
    dict_values_iterator_type: HirUnresolvedType
    dict_items_iterator_type: HirUnresolvedType
    seen_layout_variant_abis: list[str]
    seen_array_layout_abis: list[str]
    seen_array_retain_abis: list[str]
    seen_array_cleanup_abis: list[str]
    codegen_functions_source: str
    plain_dict_view_and_iterator_support_fast_path: bool
    function_ref_signature_seen_offset: int
    ref_param: MirVar
    ref_func: MirFunction
    function_ref_variant_signature_abis: list[str]
    declare_function_source: str
    function_ref_signature_uses_recursive_inner_storage_abi: bool
    function_array_signature_seen_offset: int
    array_signature_type: HirArrayType
    array_signature_abi: CallableStorageAbi | None
    array_param: MirVar
    array_func: MirFunction
    function_array_signature_abis: list[str]
    array_return_boundary_ok: bool
    return_f_ref: HirNameRef
    return_tuple_value: HirTupleLiteral
    return_array_expr: HirArrayConsExpr
    return_func: HirFunction
    lowered: MirModuleResult
    lowered_func: MirFunction
    array_copy_instr: MirInstr
    array_copy_abi: CallableStorageAbi | None
    lowering_consumes_return_abi: bool
    array_return_seen_offset: int
    return_codegen_fn: _Function
    block: _Block
    source: MirVar
    dest: MirVar
    array_return_abis: list[str]
    return_copy_boundary_ok: bool
    return_copy_results: dict[str, tuple[str | None, str | None]]
    array_cleanup_ok: bool
    array_cleanup_seen_offset: int
    cleanup_fn: _Function
    array_var: MirVar
    array_llvm_type: object
    array_meta: dict[str, object]
    array_cleanup_abis: list[str]
    vref_extract_seen_offset: int


def run(state: _CallableStorageVerifyState) -> object:
    """执行当前 gate 阶段。

    Args:
        state: gate 阶段共享状态。

    Returns:
        更新后的 gate 状态。"""
    state.dict_iterator_type.iterator_metadata.value = state.int64_type
    state.dict_values_iterator_type = state.HirUnresolvedType(
        name="dict.values.iterator"
    )
    state.dict_values_iterator_type.iterator_metadata.key = state.int64_type
    state.dict_values_iterator_type.iterator_metadata.value = state.int64_type
    state.dict_items_iterator_type = state.HirUnresolvedType(name="dict.items.iterator")
    state.dict_items_iterator_type.iterator_metadata.key = state.int64_type
    state.dict_items_iterator_type.iterator_metadata.value = state.int64_type
    state.plain_dict_view_and_iterator_support_fast_path = (
        state.support_probe._type_supports_zero_cost_fast_path(  # pyright: ignore[reportPrivateUsage]  # gate probe 跨对象静态 contract 访问
            state.dict_values_view_type
        )
        and state.support_probe._type_supports_zero_cost_fast_path(  # pyright: ignore[reportPrivateUsage]  # gate probe 跨对象静态 contract 访问
            state.dict_items_view_type
        )
        and state.support_probe._type_supports_zero_cost_fast_path(  # pyright: ignore[reportPrivateUsage]  # gate probe 跨对象静态 contract 访问
            state.dict_iterator_type
        )
        and state.support_probe._type_supports_zero_cost_fast_path(  # pyright: ignore[reportPrivateUsage]  # gate probe 跨对象静态 contract 访问
            state.dict_values_iterator_type
        )
        and state.support_probe._type_supports_zero_cost_fast_path(  # pyright: ignore[reportPrivateUsage]  # gate probe 跨对象静态 contract 访问
            state.dict_items_iterator_type
        )
    )
    state.function_ref_signature_seen_offset = len(state.seen_layout_variant_abis)
    if state.abis["variant"] is not None:
        state.ref_param = state.MirVar(name="%slot", type=state.ref_variant_type)
        state.ref_param.ref_inner_callable_storage_abi = state.abis["variant"]
        state.ref_func = state.MirFunction(
            name="callable_storage_abi_gate_ref_variant_signature",
            params=[state.ref_param],
            return_type=state.ref_variant_type,
        )
        state.ref_func.return_ref_inner_callable_storage_abi = state.abis["variant"]
        state.layout_codegen._declare_function(  # pyright: ignore[reportPrivateUsage]  # gate probe 跨对象静态 contract 访问
            state.ref_func
        )
    state.function_ref_variant_signature_abis = state.seen_layout_variant_abis[
        state.function_ref_signature_seen_offset :
    ]
    state.declare_function_source = state.codegen_functions_source
    state.function_ref_signature_uses_recursive_inner_storage_abi = (
        "return_ref_inner_callable_storage_abi" in state.declare_function_source
        and "ref_inner_callable_storage_abi" in state.declare_function_source
        and (
            "self._llvm_type_for_callable_storage_abi(" in state.declare_function_source
        )
        and ("return_hir_type.inner" in state.declare_function_source)
        and ("parameter_type.inner" in state.declare_function_source)
    )
    state.function_array_signature_seen_offset = len(state.seen_array_layout_abis)
    state.array_signature_type = state.HirArrayType(
        inner=state.HirTupleType(elements=[state.callable_int]), size=1
    )
    state.array_signature_abi = state.clean_callable_storage_abi_for_type(
        state.array_signature_type
    )
    if state.array_signature_abi is not None:
        state.array_param = state.MirVar(
            name="%array_value", type=state.array_signature_type
        )
        state.array_param.callable_storage_abi = state.array_signature_abi
        state.array_func = state.MirFunction(
            name="callable_storage_abi_gate_array_signature",
            params=[state.array_param],
            return_type=state.array_signature_type,
        )
        state.array_func.return_callable_storage_abi = state.array_signature_abi
        state.layout_codegen._declare_function(  # pyright: ignore[reportPrivateUsage]  # gate probe 跨对象静态 contract 访问
            state.array_func
        )
    state.function_array_signature_abis = state.seen_array_layout_abis[
        state.function_array_signature_seen_offset :
    ]
    state.array_return_boundary_ok = False
    try:
        state.return_f_ref = state.HirNameRef(name="f")
        state.return_f_ref.resolved_type = state.callable_int
        state.return_tuple_value = state.HirTupleLiteral(elements=[state.return_f_ref])
        state.return_tuple_value.resolved_type = state.array_signature_type.inner
        state.return_array_expr = state.HirArrayConsExpr(
            element_type=state.array_signature_type.inner,
            size=1,
            elements=[state.return_tuple_value],
        )
        state.return_array_expr.resolved_type = state.array_signature_type
        state.return_func = state.HirFunction(
            name="callable_storage_abi_gate_array_return",
            params=[state.HirParam(name="f", type_annotation=state.callable_int)],
            return_type=state.array_signature_type,
            body=[state.HirReturn(value=state.return_array_expr)],
        )
        state.lowered = state.MirLowerer().lower_module(
            state.HirModule(name="array_return_gate", declarations=[state.return_func])
        )
        state.lowered_func = next(
            item
            for item in state.lowered.functions
            if item.name == "callable_storage_abi_gate_array_return"
        )
        state.array_copy_instr = next(
            instr
            for block in state.lowered_func.blocks.values()
            for instr in block.instructions
            if isinstance(instr, MirInstr) and instr.opcode == state.Opcode.ARRAY_COPY
        )
        array_copy_payload = state.array_copy_instr.rhs
        array_copy_value: dict[str, object] = (
            cast(dict[str, object], array_copy_payload.value)
            if array_copy_payload is not None
            and isinstance(array_copy_payload.value, dict)
            else {}
        )
        state.array_copy_abi = cast(
            CallableStorageAbi | None,
            array_copy_value.get("callable_storage_abi"),
        )
        array_copy_dest = state.array_copy_instr.dest
        array_copy_dest_abi = (
            None if array_copy_dest is None else array_copy_dest.callable_storage_abi
        )
        state.lowering_consumes_return_abi = (
            state.array_copy_abi is not None
            and _describe_storage_abi(state.array_copy_abi)
            == "array(tuple(callable(clean)))"
            and array_copy_dest_abi is not None
            and _describe_storage_abi(array_copy_dest_abi)
            == "array(tuple(callable(clean)))"
        )
        state.array_return_seen_offset = len(state.seen_array_retain_abis)
        if state.array_signature_abi is not None:
            state.return_codegen_fn = state.ll.create_function(
                state.layout_codegen._llvm_module,  # pyright: ignore[reportPrivateUsage]  # gate probe 跨对象静态 contract 访问
                state.ll.create_function_type(
                    state.layout_codegen._void,  # pyright: ignore[reportPrivateUsage]  # gate probe 跨对象静态 contract 访问
                    [],
                ),
                "callable_storage_abi_gate_array_return_codegen",
            )
            state.block = state.return_codegen_fn.append_basic_block("entry")
            state.layout_codegen.set_codegen_builder(
                state.ll.create_ir_builder_at(state.block)
            )
            state.source = state.MirVar(
                name="%array_return_source", type=state.array_signature_type
            )
            state.source.callable_storage_abi = state.array_signature_abi
            state.dest = state.MirVar(
                name="%array_return_dest", type=state.array_signature_type
            )
            state.layout_codegen._bind_mir_var(  # pyright: ignore[reportPrivateUsage, reportUnusedCallResult]  # gate probe 跨对象静态 contract 访问
                state.source,
                state.ll.create_constant(
                    state.layout_codegen._llvm_type_for_callable_storage_abi(  # pyright: ignore[reportPrivateUsage]  # gate probe 跨对象静态 contract 访问
                        state.array_signature_type, state.array_signature_abi
                    ),
                    None,
                ),
            )
            state.layout_codegen._emit_array_copy(  # pyright: ignore[reportPrivateUsage]  # gate probe 跨对象静态 contract 访问
                state.MirInstr(
                    opcode=state.Opcode.ARRAY_COPY,
                    dest=state.dest,
                    lhs=state.MirOperand(kind="var", value=state.source),
                    rhs=state.MirOperand(
                        kind="const",
                        value={
                            "type": state.array_signature_type,
                            "callable_storage_abi": state.array_signature_abi,
                        },
                    ),
                )
            )
            state.layout_codegen._builder.ret_void()  # pyright: ignore[reportPrivateUsage, reportUnusedCallResult]  # gate probe 跨对象静态 contract 访问
        state.array_return_abis = state.seen_array_retain_abis[
            state.array_return_seen_offset :
        ]
        state.array_return_boundary_ok = (
            state.lowering_consumes_return_abi
            and "array(tuple(callable(clean)))" in state.array_return_abis
        )
    except compiler_gate_probe_errors() as exc:
        state.errors.append(
            "array return value-boundary recursive ABI probe failed: "
            + f"{type(exc).__name__}: {exc}"
        )
    state.return_copy_boundary_ok = False
    try:

        def return_copy_abi_description(
            return_type: HirType, opcode: Opcode, func_name: str
        ) -> tuple[str | None, str | None]:
            """提供工具层的 return_copy_abi_description 操作。"""
            value_ref = state.HirNameRef(name="value")
            value_ref.resolved_type = return_type
            func = state.HirFunction(
                name=func_name,
                params=[state.HirParam(name="value", type_annotation=return_type)],
                return_type=return_type,
                body=[state.HirReturn(value=value_ref)],
            )
            lowered = state.MirLowerer().lower_module(
                state.HirModule(name=f"{func_name}_module", declarations=[func])
            )
            lowered_func = next(
                item for item in lowered.functions if item.name == func_name
            )
            copy_instr = next(
                instr
                for block in lowered_func.blocks.values()
                for instr in block.instructions
                if isinstance(instr, MirInstr) and instr.opcode == opcode
            )
            payload: dict[str, object] = (
                cast(dict[str, object], copy_instr.rhs.value)
                if copy_instr.rhs is not None and isinstance(copy_instr.rhs.value, dict)
                else {}
            )
            payload_abi = payload.get("callable_storage_abi")
            copy_dest = copy_instr.dest
            dest_abi = None if copy_dest is None else copy_dest.callable_storage_abi
            return (
                _describe_storage_abi(payload_abi),
                _describe_storage_abi(dest_abi),
            )

        state.return_copy_results = {
            "list": return_copy_abi_description(
                state.list_tuple_type,
                state.Opcode.LIST_COPY,
                "callable_storage_abi_gate_list_return_copy",
            ),
            "dict": return_copy_abi_description(
                state.dict_tuple_type,
                state.Opcode.DICT_COPY,
                "callable_storage_abi_gate_dict_return_copy",
            ),
            "set": return_copy_abi_description(
                state.set_tuple_type,
                state.Opcode.SET_COPY,
                "callable_storage_abi_gate_set_return_copy",
            ),
            "tuple": return_copy_abi_description(
                state.tuple_value_type,
                state.Opcode.TUPLE_COPY,
                "callable_storage_abi_gate_tuple_return_copy",
            ),
            "variant": return_copy_abi_description(
                state.variant_type,
                state.Opcode.VARIANT_COPY,
                "callable_storage_abi_gate_variant_return_copy",
            ),
        }
        state.return_copy_boundary_ok = (
            state.return_copy_results["list"]
            == (
                "list(tuple(tuple(callable(clean))))",
                "list(tuple(tuple(callable(clean))))",
            )
            and state.return_copy_results["dict"]
            == (
                "dict_value(tuple(tuple(callable(clean))))",
                "dict_value(tuple(tuple(callable(clean))))",
            )
            and (
                state.return_copy_results["set"]
                == (
                    "set(tuple(tuple(callable(clean))))",
                    "set(tuple(tuple(callable(clean))))",
                )
            )
            and (
                state.return_copy_results["tuple"]
                == (
                    (
                        "tuple(list(tuple(tuple(callable(clean)))), "
                        + "dict_value(tuple(tuple(callable(clean)))), "
                        + ""
                        + ""
                        + "set(tuple(tuple(callable(clean)))), array(tuple(callable(clean))), "
                        + "variant(tuple(callable(clean)), "
                        + ""
                        + "list(callable(clean))))"
                    ),
                    (
                        "tuple(list(tuple(tuple(callable(clean)))), "
                        + "dict_value(tuple(tuple(callable(clean)))), "
                        + ""
                        + ""
                        + "set(tuple(tuple(callable(clean)))), array(tuple(callable(clean))), "
                        + "variant(tuple(callable(clean)), "
                        + ""
                        + "list(callable(clean))))"
                    ),
                )
            )
            and (
                state.return_copy_results["variant"]
                == (
                    "variant(tuple(callable(clean)), list(callable(clean)))",
                    "variant(tuple(callable(clean)), list(callable(clean)))",
                )
            )
        )
    except compiler_gate_probe_errors() as exc:
        state.errors.append(
            "return copy value-boundary recursive ABI probe failed: "
            + f"{type(exc).__name__}: {exc}"
        )
    state.array_cleanup_ok = False
    try:
        state.array_cleanup_seen_offset = len(state.seen_array_cleanup_abis)
        if state.array_signature_abi is not None:
            state.cleanup_fn = state.ll.create_function(
                state.layout_codegen._llvm_module,  # pyright: ignore[reportPrivateUsage]  # gate probe 跨对象静态 contract 访问
                state.ll.create_function_type(
                    state.layout_codegen._void,  # pyright: ignore[reportPrivateUsage]  # gate probe 跨对象静态 contract 访问
                    [],
                ),
                "callable_storage_abi_gate_array_cleanup",
            )
            state.block = state.cleanup_fn.append_basic_block("entry")
            state.layout_codegen.set_codegen_builder(
                state.ll.create_ir_builder_at(state.block)
            )
            state.array_var = state.MirVar(
                name="%array_cleanup_source", type=state.array_signature_type
            )
            state.array_llvm_type = (
                state.layout_codegen._llvm_type_for_callable_storage_abi(  # pyright: ignore[reportPrivateUsage]  # gate probe 跨对象静态 contract 访问
                    state.array_signature_type, state.array_signature_abi
                )
            )
            state.layout_codegen._bind_mir_var(  # pyright: ignore[reportPrivateUsage, reportUnusedCallResult]  # gate probe 跨对象静态 contract 访问
                state.array_var,
                state.layout_codegen._builder.alloca(  # pyright: ignore[reportPrivateUsage]  # gate probe 跨对象静态 contract 访问
                    state.array_llvm_type, name="array_cleanup_source"
                ),
            )
            state.array_meta = {
                "array_type": state.array_signature_type,
                "callable_storage_abi": state.array_signature_abi,
            }
            state.layout_codegen._emit_delete_array(  # pyright: ignore[reportPrivateUsage]  # gate probe 跨对象静态 contract 访问
                state.MirInstr(
                    opcode=state.Opcode.DELETE_ARRAY,
                    lhs=state.MirOperand(kind="var", value=state.array_var),
                    rhs=state.MirOperand(kind="const", value=state.array_meta),
                )
            )
            state.layout_codegen._emit_array_ctor_cleanup(  # pyright: ignore[reportPrivateUsage]  # gate probe 跨对象静态 contract 访问
                state.MirInstr(
                    opcode=state.Opcode.ARRAY_CTOR_CLEANUP,
                    lhs=state.MirOperand(kind="var", value=state.array_var),
                    rhs=state.MirOperand(
                        kind="const",
                        value={
                            **state.array_meta,
                            "constructed_count": 1,
                            "owns_storage": False,
                        },
                    ),
                )
            )
            if not state.layout_codegen._builder.block.is_terminated:  # pyright: ignore[reportPrivateUsage]  # gate probe 跨对象静态 contract 访问
                state.layout_codegen._builder.ret_void()  # pyright: ignore[reportPrivateUsage, reportUnusedCallResult]  # gate probe 跨对象静态 contract 访问
        state.array_cleanup_abis = state.seen_array_cleanup_abis[
            state.array_cleanup_seen_offset :
        ]
        state.array_cleanup_ok = (
            state.array_cleanup_abis.count("tuple(callable(clean))") >= 2
        )
    except compiler_gate_probe_errors() as exc:
        state.errors.append(
            f"array cleanup recursive ABI probe failed: {type(exc).__name__}: {exc}"
        )
    state.vref_extract_seen_offset = len(state.seen_layout_variant_abis)
