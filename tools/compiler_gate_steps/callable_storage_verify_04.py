"""编译器 gate 的一个阶段实现。"""

from __future__ import annotations

from typing import Protocol, cast

from tools.compiler_gate_probe_contract import compiler_gate_probe_errors
from tools.compiler_gate_state import CompilerGateState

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


def run(state: CompilerGateState) -> object:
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
        state.support_probe._type_supports_zero_cost_fast_path(
            state.dict_values_view_type
        )
        and state.support_probe._type_supports_zero_cost_fast_path(
            state.dict_items_view_type
        )
        and state.support_probe._type_supports_zero_cost_fast_path(
            state.dict_iterator_type
        )
        and state.support_probe._type_supports_zero_cost_fast_path(
            state.dict_values_iterator_type
        )
        and state.support_probe._type_supports_zero_cost_fast_path(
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
        state.layout_codegen._declare_function(state.ref_func)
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
        state.layout_codegen._declare_function(state.array_func)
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
            if instr.opcode == state.Opcode.ARRAY_COPY
        )
        state.array_copy_abi = state.array_copy_instr.rhs.value.get(
            "callable_storage_abi"
        )
        state.lowering_consumes_return_abi = (
            state.array_copy_abi is not None
            and state.array_copy_abi.describe() == "array(tuple(callable(clean)))"
            and (state.array_copy_instr.dest.callable_storage_abi is not None)
            and (
                state.array_copy_instr.dest.callable_storage_abi.describe()
                == "array(tuple(callable(clean)))"
            )
        )
        state.array_return_seen_offset = len(state.seen_array_retain_abis)
        if state.array_signature_abi is not None:
            state.return_codegen_fn = state.ll.create_function(
                state.layout_codegen._llvm_module,
                state.ll.create_function_type(state.layout_codegen._void, []),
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
            state.layout_codegen._bind_mir_var(
                state.source,
                state.ll.create_constant(
                    state.layout_codegen._llvm_type_for_callable_storage_abi(
                        state.array_signature_type, state.array_signature_abi
                    ),
                    None,
                ),
            )
            state.layout_codegen._emit_array_copy(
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
            state.layout_codegen._builder.ret_void()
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
            return_type: object, opcode: object, func_name: str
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
                if instr.opcode == opcode
            )
            payload: dict[str, object] = (
                cast(dict[str, object], copy_instr.rhs.value)
                if copy_instr.rhs and isinstance(copy_instr.rhs.value, dict)
                else {}
            )
            payload_abi = payload.get("callable_storage_abi")
            dest_abi = copy_instr.dest.callable_storage_abi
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
                state.layout_codegen._llvm_module,
                state.ll.create_function_type(state.layout_codegen._void, []),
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
                state.layout_codegen._llvm_type_for_callable_storage_abi(
                    state.array_signature_type, state.array_signature_abi
                )
            )
            state.layout_codegen._bind_mir_var(
                state.array_var,
                state.layout_codegen._builder.alloca(
                    state.array_llvm_type, name="array_cleanup_source"
                ),
            )
            state.array_meta = {
                "array_type": state.array_signature_type,
                "callable_storage_abi": state.array_signature_abi,
            }
            state.layout_codegen._emit_delete_array(
                state.MirInstr(
                    opcode=state.Opcode.DELETE_ARRAY,
                    lhs=state.MirOperand(kind="var", value=state.array_var),
                    rhs=state.MirOperand(kind="const", value=state.array_meta),
                )
            )
            state.layout_codegen._emit_array_ctor_cleanup(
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
            if not state.layout_codegen._builder.block.is_terminated:
                state.layout_codegen._builder.ret_void()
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
