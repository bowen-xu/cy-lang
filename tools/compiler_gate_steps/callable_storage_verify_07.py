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
        state.array_fn = state.ll.create_function(
            state.layout_codegen._llvm_module,
            state.ll.create_function_type(state.layout_codegen._void, []),
            "callable_storage_abi_gate_array_initializer_values",
        )
        state.block = state.array_fn.append_basic_block("entry")
        state.layout_codegen.set_codegen_builder(
            state.ll.create_ir_builder_at(state.block)
        )
        state.variant_arg = state.MirVar(name="%array_variant", type=state.variant_type)
        state.layout_codegen._bind_mir_var(
            state.variant_arg,
            state.ll.create_constant(
                state.layout_codegen._llvm_variant_type(
                    state.variant_type, callable_storage_abi=state.abis["variant"]
                ),
                None,
            ),
        )
        state.list_arg = state.MirVar(name="%array_list", type=state.list_tuple_type)
        state.dict_arg = state.MirVar(name="%array_dict", type=state.dict_tuple_type)
        state.set_arg = state.MirVar(name="%array_set", type=state.set_tuple_type)
        for arg in (state.list_arg, state.dict_arg, state.set_arg):
            state.layout_codegen._bind_mir_var(arg, state.container_ptr)
        for index, arg in enumerate(
            (state.variant_arg, state.list_arg, state.dict_arg, state.set_arg)
        ):
            array_type = state.HirArrayType(inner=arg.type, size=1)
            array_abi = state.clean_callable_storage_abi_for_type(array_type)
            array_dest = state.MirVar(
                name=f"%array_initializer_dest_{index}", type=array_type
            )
            state.layout_codegen._emit_new_array(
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
        state.layout_codegen._builder.ret_void()
    state.array_initializer_variant_member_abis = state.seen_variant_copy_member_abis[
        state.array_initializer_variant_seen_offset :
    ]
    state.array_initializer_container_abis = state.seen_container_retain_abis[
        state.array_initializer_container_seen_offset :
    ]
    state.variant_new_member_variant_seen_offset = len(
        state.seen_variant_copy_member_abis
    )
    state.variant_new_member_container_seen_offset = len(
        state.seen_container_retain_abis
    )
    if state.abis["variant"] is not None:
        state.variant_new_fn = state.ll.create_function(
            state.layout_codegen._llvm_module,
            state.ll.create_function_type(state.layout_codegen._void, []),
            "callable_storage_abi_gate_variant_new_member_values",
        )
        state.block = state.variant_new_fn.append_basic_block("entry")
        state.layout_codegen.set_codegen_builder(
            state.ll.create_ir_builder_at(state.block)
        )
        state.variant_source = state.MirVar(
            name="%variant_new_variant", type=state.variant_type
        )
        state.variant_source.callable_storage_abi = state.abis["variant"]
        state.layout_codegen._bind_mir_var(
            state.variant_source,
            state.ll.create_constant(
                state.layout_codegen._llvm_variant_type(
                    state.variant_type, callable_storage_abi=state.abis["variant"]
                ),
                None,
            ),
        )
        state.list_source = state.MirVar(
            name="%variant_new_list", type=state.list_tuple_type
        )
        state.list_source.callable_storage_abi = state.abis["list_tuple"]
        state.dict_source = state.MirVar(
            name="%variant_new_dict", type=state.dict_tuple_type
        )
        state.dict_source.callable_storage_abi = state.abis["dict_tuple"]
        state.set_source = state.MirVar(
            name="%variant_new_set", type=state.set_tuple_type
        )
        state.set_source.callable_storage_abi = state.abis["set_tuple"]
        for source in (state.list_source, state.dict_source, state.set_source):
            state.layout_codegen._bind_mir_var(source, state.container_ptr)
        for index, (source, source_abi) in enumerate(
            (
                (state.variant_source, state.abis["variant"]),
                (state.list_source, state.abis["list_tuple"]),
                (state.dict_source, state.abis["dict_tuple"]),
                (state.set_source, state.abis["set_tuple"]),
            )
        ):
            target_variant_type = state.HirVariantType(
                members=[source.type, state.int64_type]
            )
            dest = state.MirVar(
                name=f"%variant_new_dest_{index}", type=target_variant_type
            )
            state.layout_codegen._emit_variant_new(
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
        state.layout_codegen._builder.ret_void()
    state.variant_new_member_variant_abis = state.seen_variant_copy_member_abis[
        state.variant_new_member_variant_seen_offset :
    ]
    state.variant_new_member_container_abis = state.seen_container_retain_abis[
        state.variant_new_member_container_seen_offset :
    ]
    state.variant_selected_member_seen_offset = len(
        state.seen_variant_member_value_abis
    )
    if state.abis["variant"] is not None:
        state.variant_selected_fn = state.ll.create_function(
            state.layout_codegen._llvm_module,
            state.ll.create_function_type(state.layout_codegen._void, []),
            "callable_storage_abi_gate_variant_selected_member_clean",
        )
        state.block = state.variant_selected_fn.append_basic_block("entry")
        state.layout_codegen.set_codegen_builder(
            state.ll.create_ir_builder_at(state.block)
        )
        state.source = state.MirVar(
            name="%variant_selected_callable", type=state.callable_int
        )
        state.source.callable_abi = "clean"
        state.layout_codegen._bind_mir_var(
            state.source,
            state.ll.create_constant(
                state.layout_codegen._llvm_clean_callable_type(state.callable_int), None
            ),
        )
        state.dest = state.MirVar(
            name="%variant_selected_dest",
            type=state.HirVariantType(members=[state.callable_int, state.int64_type]),
        )
        state.layout_codegen._emit_variant_new(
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
        state.layout_codegen._builder.ret_void()
    state.variant_selected_member_value_abis = state.seen_variant_member_value_abis[
        state.variant_selected_member_seen_offset :
    ]
    state.store_source_variant_seen_offset = len(state.seen_variant_copy_member_abis)
    state.store_source_container_seen_offset = len(state.seen_container_retain_abis)
    state.store_source_array_seen_offset = len(state.seen_array_retain_abis)
    if state.abis["variant"] is not None:
        state.store_fn = state.ll.create_function(
            state.layout_codegen._llvm_module,
            state.ll.create_function_type(state.layout_codegen._void, []),
            "callable_storage_abi_gate_store_source",
        )
        state.block = state.store_fn.append_basic_block("entry")
        state.layout_codegen.set_codegen_builder(
            state.ll.create_ir_builder_at(state.block)
        )
        state.variant_source = state.MirVar(
            name="%store_variant", type=state.variant_type
        )
        state.variant_source.callable_storage_abi = state.abis["variant"]
        state.variant_llvm_type = (
            state.layout_codegen._llvm_type_for_callable_storage_abi(
                state.variant_type, state.abis["variant"]
            )
        )
        state.layout_codegen._bind_mir_var(
            state.variant_source,
            state.ll.create_constant(state.variant_llvm_type, None),
        )
        state.variant_target = state.MirVar(
            name="%store_variant_target", type=state.variant_type
        )
        state.layout_codegen._bind_mir_var(
            state.variant_target,
            state.layout_codegen._builder.alloca(
                state.variant_llvm_type, name="store_variant_target"
            ),
        )
        state.layout_codegen._emit_memory_instr(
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
                    state.layout_codegen._llvm_type_for_callable_storage_abi(
                        source_type, source_abi
                    ),
                    None,
                )
                if isinstance(source_type, state.HirArrayType)
                else state.container_ptr
            )
            target_type = (
                state.layout_codegen._llvm_type_for_callable_storage_abi(
                    source_type, source_abi
                )
                if isinstance(source_type, state.HirArrayType)
                else state.ll.create_pointer_type(state.layout_codegen._int8)
            )
            state.layout_codegen._bind_mir_var(source, source_value)
            state.layout_codegen._bind_mir_var(
                target,
                state.layout_codegen._builder.alloca(
                    target_type, name=f"store_{label}_target"
                ),
            )
            state.layout_codegen._emit_memory_instr(
                state.MirInstr(
                    opcode=state.Opcode.STORE,
                    lhs=state.MirOperand(kind="var", value=source),
                    rhs=state.MirOperand(kind="var", value=target),
                )
            )
        state.layout_codegen._builder.ret_void()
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
    state.store_target_fallback_variant_seen_offset = len(
        state.seen_variant_copy_member_abis
    )
    state.store_target_fallback_container_seen_offset = len(
        state.seen_container_retain_abis
    )
    state.store_target_fallback_array_seen_offset = len(state.seen_array_retain_abis)
    if state.abis["variant"] is not None:
        state.store_target_fn = state.ll.create_function(
            state.layout_codegen._llvm_module,
            state.ll.create_function_type(state.layout_codegen._void, []),
            "callable_storage_abi_gate_store_target_fallback",
        )
        state.block = state.store_target_fn.append_basic_block("entry")
        state.layout_codegen.set_codegen_builder(
            state.ll.create_ir_builder_at(state.block)
        )
        state.tuple_source = state.MirVar(
            name="%store_target_tuple_source",
            type=state.HirTupleType(elements=[state.callable_int]),
        )
        state.tuple_target = state.MirVar(
            name="%store_target_tuple_target", type=state.tuple_source.type
        )
        state.tuple_target.callable_storage_abi = (
            state.clean_callable_storage_abi_for_type(state.tuple_source.type)
        )
        state.tuple_llvm_type = (
            state.layout_codegen._llvm_type_for_callable_storage_abi(
                state.tuple_source.type, state.tuple_target.callable_storage_abi
            )
        )
        state.layout_codegen._bind_mir_var(
            state.tuple_source, state.ll.create_constant(state.tuple_llvm_type, None)
        )
        state.layout_codegen._bind_mir_var(
            state.tuple_target,
            state.layout_codegen._builder.alloca(
                state.tuple_llvm_type, name="store_target_tuple_target"
            ),
        )
        state.layout_codegen._emit_memory_instr(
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
        state.variant_llvm_type = (
            state.layout_codegen._llvm_type_for_callable_storage_abi(
                state.variant_type, state.abis["variant"]
            )
        )
        state.layout_codegen._bind_mir_var(
            state.variant_source,
            state.ll.create_constant(state.variant_llvm_type, None),
        )
        state.layout_codegen._bind_mir_var(
            state.variant_target,
            state.layout_codegen._builder.alloca(
                state.variant_llvm_type, name="store_target_variant_target"
            ),
        )
        state.layout_codegen._emit_memory_instr(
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
                state.ll.create_pointer_type(state.layout_codegen._int8),
            ),
            (
                "dict",
                state.dict_tuple_type,
                state.abis["dict_tuple"],
                state.ll.create_pointer_type(state.layout_codegen._int8),
            ),
            (
                "set",
                state.set_tuple_type,
                state.abis["set_tuple"],
                state.ll.create_pointer_type(state.layout_codegen._int8),
            ),
            (
                "array",
                state.array_tuple_type,
                state.abis["array_tuple"],
                state.layout_codegen._llvm_type_for_callable_storage_abi(
                    state.array_tuple_type, state.abis["array_tuple"]
                ),
            ),
        ):
            source = state.MirVar(
                name=f"%store_target_{label}_source", type=source_type
            )
            target = state.MirVar(
                name=f"%store_target_{label}_target", type=source_type
            )
            target.callable_storage_abi = target_abi
            source_value = (
                state.ll.create_constant(target_llvm_type, None)
                if isinstance(source_type, state.HirArrayType)
                else state.container_ptr
            )
            state.layout_codegen._bind_mir_var(source, source_value)
            state.layout_codegen._bind_mir_var(
                target,
                state.layout_codegen._builder.alloca(
                    target_llvm_type, name=f"store_target_{label}_target"
                ),
            )
            state.layout_codegen._emit_memory_instr(
                state.MirInstr(
                    opcode=state.Opcode.STORE,
                    lhs=state.MirOperand(kind="var", value=source),
                    rhs=state.MirOperand(kind="var", value=target),
                )
            )
        state.layout_codegen._builder.ret_void()
    state.store_target_fallback_tuple_abis = state.seen_tuple_copy_abis[
        state.store_target_fallback_tuple_seen_offset :
    ]
    state.store_target_fallback_variant_member_abis = (
        state.seen_variant_copy_member_abis[
            state.store_target_fallback_variant_seen_offset :
        ]
    )
    state.store_target_fallback_container_abis = state.seen_container_retain_abis[
        state.store_target_fallback_container_seen_offset :
    ]
    state.store_target_fallback_array_abis = state.seen_array_retain_abis[
        state.store_target_fallback_array_seen_offset :
    ]
    state.container_cleanup_seen_offset = len(state.seen_container_cleanup_abis)
