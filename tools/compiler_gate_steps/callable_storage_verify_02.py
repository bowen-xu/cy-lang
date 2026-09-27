"""编译器 gate 的一个阶段实现。"""

from __future__ import annotations

from tools.compiler_gate_probe_contract import compiler_gate_probe_errors

__all__: list[str] = []


def run(state: object) -> object:
    """执行当前 gate 阶段。

    Args:
        state: gate 阶段共享状态。

    Returns:
        更新后的 gate 状态。"""
    if "cy_alloc" not in state.layout_codegen._llvm_module.globals:
        state.ll.create_function(
            state.layout_codegen._llvm_module,
            state.ll.create_function_type(
                state.ll.create_pointer_type(state.layout_codegen._int8),
                [state.layout_codegen._int64, state.layout_codegen._int64],
            ),
            "cy_alloc",
        )
    if state.abis["ref_variant"] is not None:
        state.layout_codegen._llvm_type_for_callable_storage_abi(
            state.ref_variant_type, state.abis["ref_variant"]
        )
    if state.abis["tuple_variant"] is not None:
        state.layout_codegen._llvm_tuple_type_for_abi(
            state.tuple_variant_type, callable_storage_abi=state.abis["tuple_variant"]
        )
    state.array_callable_layout = (
        str(
            state.layout_codegen._llvm_type_for_callable_storage_abi(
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
            state.layout_codegen._llvm_module,
            state.ll.create_function_type(state.layout_codegen._void, []),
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
        state.layout_codegen._emit_new_array(
            state.MirInstr(
                opcode=state.Opcode.NEW_ARRAY,
                dest=state.new_array_dest,
                rhs=state.MirOperand(kind="const", value=state.array_meta),
            )
        )
        state.placement_dest = state.MirVar(
            name="%array_lifecycle_placement", type=state.array_callable_type
        )
        state.placement_type = state.layout_codegen._llvm_type_for_callable_storage_abi(
            state.array_callable_type, state.abis["array_callable"]
        )
        state.layout_codegen._bind_mir_var(
            state.placement_dest,
            state.layout_codegen._builder.alloca(
                state.placement_type, name="array_lifecycle_placement"
            ),
        )
        state.layout_codegen._emit_placement_array(
            state.MirInstr(
                opcode=state.Opcode.PLACEMENT_ARRAY,
                lhs=state.MirOperand(kind="var", value=state.placement_dest),
                rhs=state.MirOperand(kind="const", value=state.array_meta),
            )
        )
        state.layout_codegen._builder.ret_void()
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
    state.array_iterator_layout_type.iterator_metadata.array_size = (
        state.array_callable_type.size
    )
    state.array_iterator_layout_var = state.MirVar(
        name="%array_iterator_layout", type=state.array_iterator_layout_type
    )
    state.array_iterator_layout_var.callable_storage_abi = state.abis["array_callable"]
    state.array_iterator_layout = (
        str(
            state.layout_codegen._llvm_type_for_mir_var(state.array_iterator_layout_var)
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
            instr.dest.callable_storage_abi.describe()
            for block in state.lowered_func.blocks.values()
            for instr in block.instructions
            if instr.dest is not None
            and instr.dest.name.startswith(
                (
                    "%arr_elem",
                    "%subscript",
                    "%array_iter_elem",
                    "%array_iter_value",
                    "%array_contains_elem",
                )
            )
            and (getattr(instr.dest, "callable_storage_abi", None) is not None)
        ]
        state.array_iterator_shapes = [
            instr.dest.callable_storage_abi.describe()
            for block in state.lowered_func.blocks.values()
            for instr in block.instructions
            if instr.dest is not None
            and instr.dest.name.startswith(("%array_iter", "%array_iter_array_slot"))
            and (getattr(instr.dest, "callable_storage_abi", None) is not None)
        ]
        state.array_read_target_shapes = [
            local.callable_storage_abi.describe()
            for local in state.lowered_func.locals
            if local.name in {"%item_addr", "%loop_item_addr", "%saved_loop_item_addr"}
            and getattr(local, "callable_storage_abi", None) is not None
        ]
        state.array_read_lowering_ok = (
            state.array_read_shapes.count("tuple(callable(clean))") >= 8
            and state.array_iterator_shapes.count("array(tuple(callable(clean)))") >= 2
            and (state.array_read_target_shapes.count("tuple(callable(clean))") >= 3)
        )
    except compiler_gate_probe_errors() as exc:
        state.errors.append(
            f"array read lowering recursive ABI probe failed: {type(exc).__name__}: {exc}"
        )
    state.array_constructor_assignment_lowering_ok = False
    try:
        state.array_mutation_elem_type = state.HirTupleType(
            elements=[state.callable_int]
        )
        state.array_mutation_type = state.HirArrayType(
            inner=state.array_mutation_elem_type, size=1
        )

        def array_callable_tuple_value() -> object:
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
            instr.dest.callable_storage_abi.describe()
            for block in state.lowered_func.blocks.values()
            for instr in block.instructions
            if instr.dest is not None
            and instr.dest.name.startswith("%array")
            and (getattr(instr.dest, "callable_storage_abi", None) is not None)
        ]
        state.array_mutation_addr_shapes = [
            instr.dest.callable_storage_abi.describe()
            for block in state.lowered_func.blocks.values()
            for instr in block.instructions
            if instr.dest is not None
            and instr.dest.name.startswith(("%arr_gep", "%arr_elem"))
            and (getattr(instr.dest, "callable_storage_abi", None) is not None)
        ]
        state.array_mutation_store_shapes = [
            instr.lhs.value.callable_storage_abi.describe()
            for block in state.lowered_func.blocks.values()
            for instr in block.instructions
            if instr.opcode == state.Opcode.STORE
            and instr.lhs.kind == "var"
            and (getattr(instr.lhs.value, "callable_storage_abi", None) is not None)
            and (instr.rhs.kind == "var")
            and getattr(instr.rhs.value, "name", "").startswith(
                ("%arr_gep", "%arr_elem")
            )
        ]
        state.array_constructor_assignment_lowering_ok = (
            "array(tuple(callable(clean)))" in state.array_constructor_shapes
            and state.array_mutation_addr_shapes.count("tuple(callable(clean))") >= 2
            and (state.array_mutation_store_shapes.count("tuple(callable(clean))") >= 2)
        )
    except compiler_gate_probe_errors() as exc:
        state.errors.append(
            f"array constructor/assignment recursive ABI probe failed: {type(exc).__name__}: {exc}"
        )
    state.array_scope_cleanup_lowering_ok = False
