"""编译器 gate 的一个阶段实现。"""

from __future__ import annotations

__all__: list[str] = []


def run(state: object) -> object:
    """执行当前 gate 阶段。

    Args:
        state: gate 阶段共享状态。

    Returns:
        更新后的 gate 状态。"""
    if state.abis["variant"] is not None:
        state.caller = state.ll.create_function(
            state.layout_codegen._llvm_module,
            state.ll.create_function_type(state.layout_codegen._void, []),
            "callable_storage_abi_gate_call_args",
        )
        state.block = state.caller.append_basic_block("entry")
        state.layout_codegen.set_codegen_builder(
            state.ll.create_ir_builder_at(state.block)
        )
        state.variant_arg = state.MirVar(name="%call_variant", type=state.variant_type)
        state.variant_arg.callable_storage_abi = state.abis["variant"]
        state.layout_codegen._bind_mir_var(
            state.variant_arg,
            state.ll.create_constant(
                state.layout_codegen._llvm_variant_type(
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
        for arg in (state.list_arg, state.dict_arg, state.set_arg):
            state.layout_codegen._bind_mir_var(arg, state.container_ptr)
        state.layout_codegen._bind_mir_var(
            state.array_arg,
            state.ll.create_constant(
                state.layout_codegen._llvm_type_for_callable_storage_abi(
                    state.array_tuple_type, state.abis["array_tuple"]
                ),
                None,
            ),
        )
        state.callee = state.ll.create_function(
            state.layout_codegen._llvm_module,
            state.ll.create_function_type(
                state.layout_codegen._void,
                [
                    state.layout_codegen._llvm_type_for_callable_storage_abi(
                        state.variant_type, state.abis["variant"]
                    ),
                    state.ll.create_pointer_type(state.layout_codegen._int8),
                    state.ll.create_pointer_type(state.layout_codegen._int8),
                    state.ll.create_pointer_type(state.layout_codegen._int8),
                    state.layout_codegen._llvm_type_for_callable_storage_abi(
                        state.array_tuple_type, state.abis["array_tuple"]
                    ),
                ],
            ),
            "callable_storage_abi_gate_call_target",
        )
        state.layout_codegen._emit_llvm_function_call(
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
        state.layout_codegen._builder.ret_void()
    state.call_arg_variant_member_abis = state.seen_variant_copy_member_abis[
        state.call_arg_variant_seen_offset :
    ]
    state.call_arg_container_abis = state.seen_container_retain_abis[
        state.call_arg_container_seen_offset :
    ]
    state.call_arg_array_abis = state.seen_array_retain_abis[
        state.call_arg_array_seen_offset :
    ]
    state.invoke_arg_variant_seen_offset = len(state.seen_variant_copy_member_abis)
    state.invoke_arg_container_seen_offset = len(state.seen_container_retain_abis)
    state.invoke_arg_array_seen_offset = len(state.seen_array_retain_abis)
    if state.abis["variant"] is not None:
        state.invoke_fn = state.ll.create_function(
            state.layout_codegen._llvm_module,
            state.ll.create_function_type(state.layout_codegen._void, []),
            "callable_storage_abi_gate_invoke_args",
        )
        state.block = state.invoke_fn.append_basic_block("entry")
        state.layout_codegen.set_codegen_builder(
            state.ll.create_ir_builder_at(state.block)
        )
        state.variant_arg = state.MirVar(
            name="%invoke_variant", type=state.variant_type
        )
        state.variant_arg.callable_storage_abi = state.abis["variant"]
        state.layout_codegen._bind_mir_var(
            state.variant_arg,
            state.ll.create_constant(
                state.layout_codegen._llvm_variant_type(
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
        state.array_arg = state.MirVar(
            name="%invoke_array", type=state.array_tuple_type
        )
        state.array_arg.callable_storage_abi = state.abis["array_tuple"]
        for arg in (state.list_arg, state.dict_arg, state.set_arg):
            state.layout_codegen._bind_mir_var(arg, state.container_ptr)
        state.layout_codegen._bind_mir_var(
            state.array_arg,
            state.ll.create_constant(
                state.layout_codegen._llvm_type_for_callable_storage_abi(
                    state.array_tuple_type, state.abis["array_tuple"]
                ),
                None,
            ),
        )
        state.layout_codegen._get_invoke_arg(
            state.variant_arg,
            target_type=state.layout_codegen._llvm_type_for_callable_storage_abi(
                state.variant_type, state.abis["variant"]
            ),
        )
        for arg in (state.list_arg, state.dict_arg, state.set_arg):
            state.layout_codegen._get_invoke_arg(
                arg,
                target_type=state.ll.create_pointer_type(state.layout_codegen._int8),
            )
        state.layout_codegen._get_invoke_arg(
            state.array_arg,
            target_type=state.layout_codegen._llvm_type_for_callable_storage_abi(
                state.array_tuple_type, state.abis["array_tuple"]
            ),
        )
        state.layout_codegen._builder.ret_void()
    state.invoke_arg_variant_member_abis = state.seen_variant_copy_member_abis[
        state.invoke_arg_variant_seen_offset :
    ]
    state.invoke_arg_container_abis = state.seen_container_retain_abis[
        state.invoke_arg_container_seen_offset :
    ]
    state.invoke_arg_array_abis = state.seen_array_retain_abis[
        state.invoke_arg_array_seen_offset :
    ]
    state.vref_call_arg_variant_seen_offset = len(state.seen_variant_copy_member_abis)
    state.vref_call_arg_container_seen_offset = len(state.seen_container_retain_abis)
    state.vref_call_arg_array_seen_offset = len(state.seen_array_retain_abis)
    if state.abis["variant"] is not None:
        state.vref_fn = state.ll.create_function(
            state.layout_codegen._llvm_module,
            state.ll.create_function_type(state.layout_codegen._void, []),
            "callable_storage_abi_gate_vref_call_args",
        )
        state.block = state.vref_fn.append_basic_block("entry")
        state.layout_codegen.set_codegen_builder(
            state.ll.create_ir_builder_at(state.block)
        )
        state.variant_arg = state.MirVar(
            name="%vref_call_variant", type=state.variant_type
        )
        state.variant_arg.callable_storage_abi = state.abis["variant"]
        state.layout_codegen._bind_mir_var(
            state.variant_arg,
            state.ll.create_constant(
                state.layout_codegen._llvm_variant_type(
                    state.variant_type, callable_storage_abi=state.abis["variant"]
                ),
                None,
            ),
        )
        state.list_arg = state.MirVar(
            name="%vref_call_list", type=state.list_tuple_type
        )
        state.list_arg.callable_storage_abi = state.abis["list_tuple"]
        state.dict_arg = state.MirVar(
            name="%vref_call_dict", type=state.dict_tuple_type
        )
        state.dict_arg.callable_storage_abi = state.abis["dict_tuple"]
        state.set_arg = state.MirVar(name="%vref_call_set", type=state.set_tuple_type)
        state.set_arg.callable_storage_abi = state.abis["set_tuple"]
        state.array_arg = state.MirVar(
            name="%vref_call_array", type=state.array_tuple_type
        )
        state.array_arg.callable_storage_abi = state.abis["array_tuple"]
        for arg in (state.list_arg, state.dict_arg, state.set_arg):
            state.layout_codegen._bind_mir_var(arg, state.container_ptr)
        state.layout_codegen._bind_mir_var(
            state.array_arg,
            state.ll.create_constant(
                state.layout_codegen._llvm_type_for_callable_storage_abi(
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
                state.HirParam(
                    name="array_items", type_annotation=state.array_tuple_type
                ),
            ],
            return_type=None,
            body=[],
        )
        state.layout_codegen._emit_vref_dynamic_call(
            state.MirInstr(opcode=state.Opcode.VREF_CALL),
            state.ll.create_constant(state.layout_codegen._vref_type, None),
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
        if not state.layout_codegen._builder.block.is_terminated:
            state.layout_codegen._builder.ret_void()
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
    state.vref_dynamic_return_binding_seen_offset = len(
        state.seen_vref_dynamic_return_bindings
    )
    if state.abis["variant"] is not None:
        state.vref_return_fn = state.ll.create_function(
            state.layout_codegen._llvm_module,
            state.ll.create_function_type(state.layout_codegen._void, []),
            "callable_storage_abi_gate_vref_return",
        )
        state.block = state.vref_return_fn.append_basic_block("entry")
        state.layout_codegen.set_codegen_builder(
            state.ll.create_ir_builder_at(state.block)
        )
        state.result = state.MirVar(
            name="%vref_dynamic_return_result", type=state.variant_type
        )
        state.result.callable_storage_abi = state.abis["variant"]
        state.method = state.HirFunction(
            name="callable_storage_abi_gate_vref_return",
            params=[state.HirParam(name="self", type_annotation=state.int64_type)],
            return_type=state.variant_type,
            body=[],
        )
        state.layout_codegen._emit_vref_dynamic_call(
            state.MirInstr(opcode=state.Opcode.VREF_CALL, dest=state.result),
            state.ll.create_constant(state.layout_codegen._vref_type, None),
            {"method": state.method, "args": [], "vref_abi": "clean"},
        )
        if not state.layout_codegen._builder.block.is_terminated:
            state.layout_codegen._builder.ret_void()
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
            state.layout_codegen._llvm_module,
            state.ll.create_function_type(state.layout_codegen._void, []),
            "callable_storage_abi_gate_type_object_args",
        )
        state.block = state.dispatch_fn.append_basic_block("entry")
        state.layout_codegen.set_codegen_builder(
            state.ll.create_ir_builder_at(state.block)
        )
        state.variant_arg = state.MirVar(
            name="%type_object_variant", type=state.variant_type
        )
        state.variant_arg.callable_storage_abi = state.abis["variant"]
        state.layout_codegen._bind_mir_var(
            state.variant_arg,
            state.ll.create_constant(
                state.layout_codegen._llvm_variant_type(
                    state.variant_type, callable_storage_abi=state.abis["variant"]
                ),
                None,
            ),
        )
        state.list_arg = state.MirVar(
            name="%type_object_list", type=state.list_tuple_type
        )
        state.list_arg.callable_storage_abi = state.abis["list_tuple"]
        state.dict_arg = state.MirVar(
            name="%type_object_dict", type=state.dict_tuple_type
        )
        state.dict_arg.callable_storage_abi = state.abis["dict_tuple"]
        state.set_arg = state.MirVar(name="%type_object_set", type=state.set_tuple_type)
        state.set_arg.callable_storage_abi = state.abis["set_tuple"]
        state.array_arg = state.MirVar(
            name="%type_object_array", type=state.array_tuple_type
        )
        state.array_arg.callable_storage_abi = state.abis["array_tuple"]
        for arg in (state.list_arg, state.dict_arg, state.set_arg):
            state.layout_codegen._bind_mir_var(arg, state.container_ptr)
        state.layout_codegen._bind_mir_var(
            state.array_arg,
            state.ll.create_constant(
                state.layout_codegen._llvm_type_for_callable_storage_abi(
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
            state.layout_codegen._type_object_dispatch_arg_value(arg)
        state.layout_codegen._builder.ret_void()
    state.type_object_arg_variant_member_abis = state.seen_variant_copy_member_abis[
        state.type_object_arg_variant_seen_offset :
    ]
    state.type_object_arg_container_abis = state.seen_container_retain_abis[
        state.type_object_arg_container_seen_offset :
    ]
    state.type_object_arg_array_abis = state.seen_array_retain_abis[
        state.type_object_arg_array_seen_offset :
    ]
    state.object_lifecycle_arg_variant_seen_offset = len(
        state.seen_variant_copy_member_abis
    )
    state.object_lifecycle_arg_container_seen_offset = len(
        state.seen_container_retain_abis
    )
    state.object_lifecycle_arg_array_seen_offset = len(state.seen_array_retain_abis)
    if state.abis["variant"] is not None:
        state.object_fn = state.ll.create_function(
            state.layout_codegen._llvm_module,
            state.ll.create_function_type(state.layout_codegen._void, []),
            "callable_storage_abi_gate_object_lifecycle_args",
        )
        state.block = state.object_fn.append_basic_block("entry")
        state.layout_codegen.set_codegen_builder(
            state.ll.create_ir_builder_at(state.block)
        )
        state.variant_arg = state.MirVar(
            name="%object_variant", type=state.variant_type
        )
        state.variant_arg.callable_storage_abi = state.abis["variant"]
        state.layout_codegen._bind_mir_var(
            state.variant_arg,
            state.ll.create_constant(
                state.layout_codegen._llvm_variant_type(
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
        state.array_arg = state.MirVar(
            name="%object_array", type=state.array_tuple_type
        )
        state.array_arg.callable_storage_abi = state.abis["array_tuple"]
        for arg in (state.list_arg, state.dict_arg, state.set_arg):
            state.layout_codegen._bind_mir_var(arg, state.container_ptr)
        state.layout_codegen._bind_mir_var(
            state.array_arg,
            state.ll.create_constant(
                state.layout_codegen._llvm_type_for_callable_storage_abi(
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
            state.layout_codegen._object_lifecycle_arg_value(arg)
        state.layout_codegen._builder.ret_void()
    state.object_lifecycle_arg_variant_member_abis = (
        state.seen_variant_copy_member_abis[
            state.object_lifecycle_arg_variant_seen_offset :
        ]
    )
    state.object_lifecycle_arg_container_abis = state.seen_container_retain_abis[
        state.object_lifecycle_arg_container_seen_offset :
    ]
    state.object_lifecycle_arg_array_abis = state.seen_array_retain_abis[
        state.object_lifecycle_arg_array_seen_offset :
    ]
    state.array_initializer_variant_seen_offset = len(
        state.seen_variant_copy_member_abis
    )
    state.array_initializer_container_seen_offset = len(
        state.seen_container_retain_abis
    )
