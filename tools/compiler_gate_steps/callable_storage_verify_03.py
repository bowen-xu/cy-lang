"""编译器 gate 的一个阶段实现。"""

from __future__ import annotations

from tools.compiler_gate_probe_contract import compiler_gate_probe_errors
from tools.compiler_gate_state import CompilerGateState

__all__: list[str] = []


def run(state: CompilerGateState) -> object:
    """执行当前 gate 阶段。

    Args:
        state: gate 阶段共享状态。

    Returns:
        更新后的 gate 状态。"""
    try:
        state.array_cleanup_elem_type = state.HirTupleType(
            elements=[state.callable_int]
        )
        state.array_cleanup_type = state.HirArrayType(
            inner=state.array_cleanup_elem_type, size=1
        )
        state.cleanup_f_ref = state.HirNameRef(name="f")
        state.cleanup_f_ref.resolved_type = state.callable_int
        state.cleanup_tuple_value = state.HirTupleLiteral(
            elements=[state.cleanup_f_ref]
        )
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
                state.HirParam(
                    name="param_values", type_annotation=state.array_cleanup_type
                ),
                state.HirParam(name="f", type_annotation=state.callable_int),
            ],
            return_type=state.int64_type,
            body=[state.cleanup_decl, state.HirReturn(value=state.zero)],
        )
        state.lowered = state.MirLowerer().lower_module(
            state.HirModule(
                name="array_scope_cleanup_gate", declarations=[state.cleanup_func]
            )
        )
        state.lowered_func = next(
            item
            for item in state.lowered.functions
            if item.name == "callable_storage_abi_gate_array_scope_cleanup"
        )
        state.array_cleanup_instrs = [
            instr
            for block in state.lowered_func.blocks.values()
            for instr in block.instructions
            if instr.opcode == state.Opcode.ARRAY_CTOR_CLEANUP
        ]
        state.array_cleanup_abis = [
            instr.rhs.value.get("callable_storage_abi")
            for instr in state.array_cleanup_instrs
        ]
        state.array_scope_cleanup_lowering_ok = (
            len(state.array_cleanup_instrs) >= 2
            and all(
                instr.rhs.value.get("owns_storage") is False
                for instr in state.array_cleanup_instrs
            )
            and all(
                instr.rhs.value.get("constructed_count") == 1
                for instr in state.array_cleanup_instrs
            )
            and (
                sum(
                    1
                    for abi in state.array_cleanup_abis
                    if abi is not None
                    and abi.describe() == "array(tuple(callable(clean)))"
                )
                >= 2
            )
        )
    except compiler_gate_probe_errors() as exc:
        state.errors.append(
            "array scope cleanup recursive ABI probe failed: "
            + f"{type(exc).__name__}: {exc}"
        )
    state.dynamic_dispatch_array_param_ok = False
    try:
        state.dispatch_tuple_child = state.HirTupleType(elements=[state.callable_int])
        state.dispatch_array_type = state.HirArrayType(
            inner=state.dispatch_tuple_child, size=1
        )
        state.dispatch_zero = state.HirLiteral(value=0, kind="int")
        state.dispatch_zero.resolved_type = state.int64_type
        state.interface_method = state.HirFunction(
            name="callable_storage_abi_gate_vref_array_param",
            params=[
                state.HirParam(name="self", type_annotation=state.int64_type),
                state.HirParam(
                    name="values", type_annotation=state.dispatch_array_type
                ),
            ],
            return_type=state.int64_type,
            body=[],
        )
        state.actual_method = state.HirFunction(
            name="callable_storage_abi_gate_vref_array_param",
            params=[
                state.HirParam(name="self", type_annotation=state.int64_type),
                state.HirParam(
                    name="values", type_annotation=state.dispatch_array_type
                ),
            ],
            return_type=state.int64_type,
            body=[state.HirReturn(value=state.dispatch_zero)],
        )
        state.dynamic_lowerer = state.MirLowerer()
        state.dynamic_lowerer._update_vref_callable_param_abi_metadata(
            state.interface_method, [state.actual_method]
        )
        state.type_object_requirement = state.HirFunction(
            name="callable_storage_abi_gate_type_object_array_param",
            params=[
                state.HirParam(name="values", type_annotation=state.dispatch_array_type)
            ],
            return_type=state.int64_type,
            body=[],
        )
        state.type_object_actual = state.HirFunction(
            name="callable_storage_abi_gate_type_object_array_param",
            params=[
                state.HirParam(name="values", type_annotation=state.dispatch_array_type)
            ],
            return_type=state.int64_type,
            body=[state.HirReturn(value=state.dispatch_zero)],
        )
        state.type_object_indices = (
            state.dynamic_lowerer._type_object_static_clean_callable_param_indices(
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
            state.dynamic_lowerer._vref_method_param_uses_clean_callable_abi(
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
    state.layout_codegen._llvm_type_object_constructor_result_type(state.variant_type)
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
                state.ll.create_pointer_type(state.layout_codegen._int64),
                state.ll.create_pointer_type(state.layout_codegen._int8),
                state.layout_codegen._int64,
            ],
        )
        state.ctor_helper = state.ll.create_function(
            state.layout_codegen._llvm_module,
            state.ctor_helper_type,
            "callable_storage_abi_gate_type_object_ctor_helper",
        )
        state.ctor_helper_block = state.ctor_helper.append_basic_block("entry")
        state.saved_builder = state.layout_codegen._builder
        state.layout_codegen.set_codegen_builder(
            state.ll.create_ir_builder_at(state.ctor_helper_block)
        )
        state.layout_codegen._builder.ret_void()
        state.layout_codegen.set_codegen_builder(state.saved_builder)
        state.ctor_table_symbol = "callable_storage_abi_gate_type_object_ctor_table"
        state.layout_codegen._emit_type_object_dispatch_table_globals(
            symbol=state.ctor_table_symbol,
            abi_version=state.TYPE_OBJECT_CONSTRUCTOR_TABLE_ABI_VERSION,
            target_key="CallableStorageAbiGateConstructed",
            member_key=None,
            entry_type=state.layout_codegen._type_object_constructor_entry_type,
            entries=[
                state.ll.create_constant(
                    state.layout_codegen._type_object_constructor_entry_type,
                    [
                        state.ll.create_constant(state.layout_codegen._int64, 1),
                        state.ll.create_constant(state.layout_codegen._int64, 0),
                        state.ctor_helper.bitcast(
                            state.ll.create_pointer_type(state.layout_codegen._int8)
                        ),
                    ],
                )
            ],
        )
        state.ctor_call_fn = state.ll.create_function(
            state.layout_codegen._llvm_module,
            state.ll.create_function_type(state.layout_codegen._void, []),
            "callable_storage_abi_gate_type_object_ctor_call",
        )
        state.block = state.ctor_call_fn.append_basic_block("entry")
        state.layout_codegen.set_codegen_builder(
            state.ll.create_ir_builder_at(state.block)
        )
        state.ctor_result = state.MirVar(
            name="%type_object_ctor_recursive_result", type=state.variant_type
        )
        state.ctor_result.callable_storage_abi = state.abis["variant"]
        state.layout_codegen._emit_type_object_constructor_call(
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
        if not state.layout_codegen._builder.block.is_terminated:
            state.layout_codegen._builder.ret_void()
    state.type_object_constructor_result_bindings = (
        state.seen_type_object_constructor_result_bindings[
            state.constructor_call_result_binding_seen_offset :
        ]
    )
    state.type_object_static_return_seen_offset = len(state.seen_layout_variant_abis)
    if state.abis["variant"] is not None:
        state.layout_codegen._llvm_type_object_static_return_type(
            state.variant_type, state.abis["variant"]
        )
    state.type_object_static_return_variant_abis = state.seen_layout_variant_abis[
        state.type_object_static_return_seen_offset :
    ]
    state.variant_ref_member_seen_offset = len(state.seen_layout_variant_abis)
    if state.abis["ref_nested_variant"] is not None:
        state.layout_codegen._llvm_variant_member_value_type(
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
    state.layout_codegen._vref_clean_wrapper_function_type(state.method)
    state.vref_wrapper_variant_abis = state.seen_layout_variant_abis[
        state.vref_wrapper_seen_offset :
    ]
    state.callable_thunk_return_layout_seen_offset = len(
        state.seen_layout_variant_member_abis
    )
    state.callable_thunk_return_member_seen_offset = len(
        state.seen_variant_member_value_abis
    )
    if state.abis["variant"] is not None:
        state.thunk_return_fn = state.ll.create_function(
            state.layout_codegen._llvm_module,
            state.ll.create_function_type(state.layout_codegen._void, []),
            "callable_storage_abi_gate_callable_thunk_variant_return",
        )
        state.block = state.thunk_return_fn.append_basic_block("entry")
        state.layout_codegen.set_codegen_builder(
            state.ll.create_ir_builder_at(state.block)
        )
        state.source_return = state.variant_type.members[0]
        state.source_abi = state.clean_callable_storage_abi_for_type(
            state.source_return
        )
        state.value = state.ll.create_constant(
            state.layout_codegen._llvm_tuple_type_for_abi(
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
        state.target_callable_type = state.HirFuncType(
            params=[], return_type=state.variant_type
        )
        state.layout_codegen._adapt_callable_thunk_return(
            state.value, state.source_func, state.target_callable_type
        )
        state.layout_codegen._builder.ret_void()
    state.callable_thunk_return_layout_member_abis = (
        state.seen_layout_variant_member_abis[
            state.callable_thunk_return_layout_seen_offset :
        ]
    )
    state.callable_thunk_return_member_value_abis = (
        state.seen_variant_member_value_abis[
            state.callable_thunk_return_member_seen_offset :
        ]
    )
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
        state.layout_codegen._declare_function(state.variant_func)
    state.function_variant_signature_abis = state.seen_layout_variant_abis[
        state.function_signature_seen_offset :
    ]
    state.function_union_signature_seen_offset = len(state.seen_layout_variant_abis)
    state.union_signature_type = state.HirUnionType(
        members=list(state.variant_type.members)
    )
    state.union_signature_abi = state.clean_callable_storage_abi_for_type(
        state.union_signature_type
    )
    if state.union_signature_abi is not None:
        state.union_param = state.MirVar(
            name="%union_value", type=state.union_signature_type
        )
        state.union_param.callable_storage_abi = state.union_signature_abi
        state.union_func = state.MirFunction(
            name="callable_storage_abi_gate_union_signature",
            params=[state.union_param],
            return_type=state.union_signature_type,
        )
        state.union_func.return_callable_storage_abi = state.union_signature_abi
        state.layout_codegen._declare_function(state.union_func)
    state.function_union_signature_abis = state.seen_layout_variant_abis[
        state.function_union_signature_seen_offset :
    ]
    state.support_probe = state.MirLowerer()
    state.union_support_fast_path_ok = (
        state.support_probe._type_supports_zero_cost_fast_path(
            state.union_signature_type
        )
        and state.support_probe._runtime_container_element_supports_zero_cost_fast_path(
            state.union_signature_type
        )
    )
    state.dict_values_view_type = state.HirUnresolvedType(name="dict.values")
    state.dict_values_view_type.dict_view_metadata.key = state.int64_type
    state.dict_values_view_type.dict_view_metadata.value = state.int64_type
    state.dict_items_view_type = state.HirUnresolvedType(name="dict.items")
    state.dict_items_view_type.dict_view_metadata.key = state.int64_type
    state.dict_items_view_type.dict_view_metadata.value = state.int64_type
    state.dict_iterator_type = state.HirUnresolvedType(name="dict.iterator")
    state.dict_iterator_type.iterator_metadata.key = state.int64_type
