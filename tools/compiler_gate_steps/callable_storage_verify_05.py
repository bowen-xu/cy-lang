"""编译器 gate 的一个阶段实现。"""

from __future__ import annotations

from cyc.mir.module_abi import ClassCallableFieldStorageMetadata

__all__: list[str] = []


def _field_storage_metadata(
    field_name: str, storage_abi: object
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


def run(state: object) -> object:
    """执行当前 gate 阶段。

    Args:
        state: gate 阶段共享状态。

    Returns:
        更新后的 gate 状态。"""
    if state.abis["variant"] is not None:
        state.fn = state.ll.create_function(
            state.layout_codegen._llvm_module,
            state.ll.create_function_type(state.layout_codegen._void, []),
            "callable_storage_abi_gate_vref_extract",
        )
        state.block = state.fn.append_basic_block("entry")
        state.layout_codegen.set_codegen_builder(
            state.ll.create_ir_builder_at(state.block)
        )
        state.source = state.MirVar(
            name="%vref_value", type=state.HirUnresolvedType(name="vref")
        )
        state.layout_codegen._bind_mir_var(
            state.source,
            state.ll.create_constant(state.layout_codegen._vref_type, None),
        )
        state.dest = state.MirVar(name="%obj", type=state.ref_variant_type)
        state.dest.ref_inner_callable_storage_abi = state.abis["variant"]
        state.layout_codegen._emit_vref_instr(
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
            state.layout_codegen._llvm_module,
            state.ll.create_function_type(state.layout_codegen._void, []),
            "callable_storage_abi_gate_ptr_add",
        )
        state.block = state.fn.append_basic_block("entry")
        state.layout_codegen.set_codegen_builder(
            state.ll.create_ir_builder_at(state.block)
        )
        state.dest = state.MirVar(name="%ptr_add_result", type=state.ref_variant_type)
        state.dest.ref_inner_callable_storage_abi = state.abis["variant"]
        state.layout_codegen._emit_memory_instr(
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
            state.layout_codegen._llvm_module,
            state.ll.create_function_type(state.layout_codegen._void, []),
            "callable_storage_abi_gate_raw_alloc",
        )
        state.block = state.fn.append_basic_block("entry")
        state.layout_codegen.set_codegen_builder(
            state.ll.create_ir_builder_at(state.block)
        )
        state.dest = state.MirVar(name="%raw_alloc_result", type=state.ref_variant_type)
        state.dest.ref_inner_callable_storage_abi = state.abis["variant"]
        state.layout_codegen._emit_memory_instr(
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
        state.layout_codegen._declare_global_var(state.global_var)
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
        state.layout_codegen._declare_global_var(state.global_var)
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
        state.layout_codegen._callable_abi_metadata.class_callable_field_storage[
            state.cls.name
        ] = _field_storage_metadata(
            "payload",
            state.abis["variant"],
        )
        state.layout_codegen._hir_class_map = {
            **getattr(state.layout_codegen, "_hir_class_map", {}),
            state.cls.name: state.cls,
        }
        state.layout_codegen._declare_class_type(state.cls)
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
        state.layout_codegen._callable_abi_metadata.class_callable_field_storage[
            state.cls.name
        ] = _field_storage_metadata(
            "array_payload",
            state.abis["array_tuple"],
        )
        state.layout_codegen._hir_class_map = {
            **getattr(state.layout_codegen, "_hir_class_map", {}),
            state.cls.name: state.cls,
        }
        state.layout_codegen._declare_class_type(state.cls)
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
        state.layout_codegen._callable_abi_metadata.class_callable_field_storage[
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
        state.layout_codegen._hir_class_map = {
            **getattr(state.layout_codegen, "_hir_class_map", {}),
            state.base_cls.name: state.base_cls,
            state.child_cls.name: state.child_cls,
        }
        state.layout_codegen._class_field_byte_offset(state.child_cls.name, 1)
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
        state.capture_metadata = state.layout_codegen._closure_capture_metadata(
            state.func,
            [state.source],
        )
        state.layout_codegen._closure_capture_types(
            state.func,
            state.capture_metadata,
        )
    state.closure_variant_abis = state.seen_layout_variant_abis[
        state.closure_variant_seen_offset :
    ]
    state.closure_copy_seen_offset = len(state.seen_variant_copy_member_abis)
    state.closure_release_seen_offset = len(state.seen_variant_destroy_member_abis)
    if state.abis["variant"] is not None:
        if "cy_alloc" not in state.layout_codegen._llvm_module.globals:
            state.ll.create_function(
                state.layout_codegen._llvm_module,
                state.ll.create_function_type(
                    state.ll.create_pointer_type(state.layout_codegen._int8),
                    [state.layout_codegen._int64, state.layout_codegen._int64],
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
        state.capture_metadata = state.layout_codegen._closure_capture_metadata(
            state.func,
            [state.source],
        )
        state.capture_types = state.layout_codegen._closure_capture_types(
            state.func,
            state.capture_metadata,
        )
        state.layout_codegen._closure_capture_copy_fn(
            state.func,
            state.capture_types,
            state.capture_metadata,
        )
        state.layout_codegen._closure_capture_release_fn(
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
        state.capture_metadata = state.layout_codegen._closure_capture_metadata(
            state.func,
            [state.source],
        )
        state.layout_codegen._closure_capture_types(
            state.func,
            state.capture_metadata,
        )
    state.closure_by_ref_variant_abis = state.seen_layout_variant_abis[
        state.closure_by_ref_seen_offset :
    ]
    state.variant_value_retain_seen_offset = len(state.seen_variant_copy_member_abis)
    if state.abis["variant"] is not None:
        state.fn = state.ll.create_function(
            state.layout_codegen._llvm_module,
            state.ll.create_function_type(state.layout_codegen._void, []),
            "callable_storage_abi_gate_variant_retain",
        )
        state.block = state.fn.append_basic_block("entry")
        state.layout_codegen.set_codegen_builder(
            state.ll.create_ir_builder_at(state.block)
        )
        state.variant_value = state.ll.create_constant(
            state.layout_codegen._llvm_variant_type(
                state.variant_type, callable_storage_abi=state.abis["variant"]
            ),
            None,
        )
        state.source = state.MirVar(name="%variant_value", type=state.variant_type)
        state.source.callable_storage_abi = state.abis["variant"]
        state.layout_codegen._retain_value_for_container_boundary(
            state.variant_value, state.variant_type, state.source
        )
        state.layout_codegen._builder.ret_void()
    state.variant_value_retain_member_abis = state.seen_variant_copy_member_abis[
        state.variant_value_retain_seen_offset :
    ]
    state.container_retain_seen_offset = len(state.seen_container_retain_abis)
    state.container_ptr = state.ll.create_constant(
        state.ll.create_pointer_type(state.layout_codegen._int8), None
    )
    if state.abis["list_tuple"] is not None:
        state.source = state.MirVar(name="%list_value", type=state.list_tuple_type)
        state.source.callable_storage_abi = state.abis["list_tuple"]
        state.layout_codegen._retain_value_for_container_boundary(
            state.container_ptr, state.list_tuple_type, state.source
        )
    if state.abis["dict_tuple"] is not None:
        state.source = state.MirVar(name="%dict_value", type=state.dict_tuple_type)
        state.source.callable_storage_abi = state.abis["dict_tuple"]
        state.layout_codegen._retain_value_for_container_boundary(
            state.container_ptr, state.dict_tuple_type, state.source
        )
    if state.abis["set_tuple"] is not None:
        state.source = state.MirVar(name="%set_value", type=state.set_tuple_type)
        state.source.callable_storage_abi = state.abis["set_tuple"]
        state.layout_codegen._retain_value_for_container_boundary(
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
            state.layout_codegen._llvm_module,
            state.ll.create_function_type(state.layout_codegen._void, []),
            "callable_storage_abi_gate_tuple_retain",
        )
        state.block = state.fn.append_basic_block("entry")
        state.layout_codegen.set_codegen_builder(
            state.ll.create_ir_builder_at(state.block)
        )
        state.tuple_value = state.ll.create_constant(
            state.layout_codegen._llvm_type_for_callable_storage_abi(
                state.tuple_value_type, state.tuple_value_abi
            ),
            None,
        )
        state.source = state.MirVar(name="%tuple_value", type=state.tuple_value_type)
        state.source.callable_storage_abi = state.tuple_value_abi
        state.layout_codegen._retain_tuple_for_value_boundary(
            state.tuple_value, state.tuple_value_type, state.source
        )
        state.layout_codegen._builder.ret_void()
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
