"""callable storage ABI gate 的大型组合探针；状态由 gate runner 提供。"""

from __future__ import annotations

from typing import Any

from tools.compiler_gate_probe_contract import compiler_gate_probe_errors

__all__: list[str] = []

def run(state: Any) -> Any:
    """运行 callable storage ABI 组合探针并将证据写回 gate state。"""
    state.representative_shapes: dict[str, str] = {}
    state.abis = {
        "deep": state.clean_callable_storage_abi_for_type(state.deep_type),
        "array_callable": state.clean_callable_storage_abi_for_type(
            state.array_callable_type
        ),
        "array_tuple": state.clean_callable_storage_abi_for_type(
            state.array_tuple_type
        ),
        "set_array": state.clean_callable_storage_abi_for_type(state.set_array_type),
        "list_tuple": state.clean_callable_storage_abi_for_type(state.list_tuple_type),
        "set_tuple": state.clean_callable_storage_abi_for_type(state.set_tuple_type),
        "dict_tuple": state.clean_callable_storage_abi_for_type(state.dict_tuple_type),
        "dict_dict": state.clean_callable_storage_abi_for_type(state.dict_dict_type),
        "ref_dict_dict": state.clean_callable_storage_abi_for_type(
            state.ref_dict_dict_type
        ),
        "cref_dict_dict": state.clean_callable_storage_abi_for_type(
            state.cref_dict_dict_type
        ),
        "list_ref_dict_dict": state.clean_callable_storage_abi_for_type(
            state.list_ref_dict_dict_type
        ),
        "dict_cref_dict_dict": state.clean_callable_storage_abi_for_type(
            state.dict_cref_dict_dict_type
        ),
        "tuple_ref_dict_dict": state.clean_callable_storage_abi_for_type(
            state.tuple_ref_dict_dict_type
        ),
        "array_ref_dict_dict": state.clean_callable_storage_abi_for_type(
            state.array_ref_dict_dict_type
        ),
        "ref_tuple": state.clean_callable_storage_abi_for_type(state.ref_tuple_type),
        "ref_nested_variant": state.clean_callable_storage_abi_for_type(
            state.ref_nested_variant_type
        ),
        "variant": state.clean_callable_storage_abi_for_type(state.variant_type),
        "lifecycle_variant": state.clean_callable_storage_abi_for_type(
            state.lifecycle_variant_type
        ),
        "ref_variant": state.clean_callable_storage_abi_for_type(
            state.ref_variant_type
        ),
        "tuple_variant": state.clean_callable_storage_abi_for_type(
            state.tuple_variant_type
        ),
    }
    state.tuple_value_abi = state.clean_callable_storage_abi_for_type(
        state.tuple_value_type
    )
    if state.tuple_value_abi is None:
        state.errors.append("tuple value callable storage ABI was not inferred")
    for abi_name, abi in state.abis.items():
        if abi is None:
            state.errors.append(f"{abi_name} callable storage ABI was not inferred")
        else:
            state.representative_shapes[abi_name] = abi.describe()
    state.ref_literal_storage_abi_matches_recursive_model = False
    state.projected_child_ref_inner_storage_metadata_is_applied = False
    state.projected_tuple_array_ref_inner_storage_metadata_is_applied = False
    try:
        state.lowerer = state.MirLowerer()
        state.callable_slot = state.MirVar(name="%f_addr", type=state.callable_int)
        state.callable_slot.callable_abi = "clean"
        state.callable_slot.callable_storage_abi = (
            state.clean_callable_storage_abi_for_type(state.callable_int)
        )
        state.lowerer._var_map = {"f": state.callable_slot}
        state.ref_target = state.HirNameRef(name="f")
        state.ref_target.resolved_type = state.callable_int
        state.ref_expr = state.HirRefExpr(target=state.ref_target)
        state.ref_expr.resolved_type = state.HirRefType(inner=state.callable_int)
        state.cref_target = state.HirNameRef(name="f")
        state.cref_target.resolved_type = state.callable_int
        state.cref_expr = state.HirCrefExpr(target=state.cref_target)
        state.cref_expr.resolved_type = state.HirCrefType(inner=state.callable_int)
        state.ref_abi = state.lowerer._literal_callable_storage_abi(
            state.ref_expr, state.ref_expr.resolved_type
        )
        state.cref_abi = state.lowerer._literal_callable_storage_abi(
            state.cref_expr, state.cref_expr.resolved_type
        )
        state.ref_literal_storage_abi_matches_recursive_model = (
            state.ref_abi is not None
            and state.ref_abi.describe() == "ref(callable(clean))"
            and (state.cref_abi is not None)
            and (state.cref_abi.describe() == "ref(callable(clean))")
        )
        state.list_slot = state.MirVar(
            name="%list_ref_dict", type=state.list_ref_dict_dict_type
        )
        state.list_slot.callable_storage_abi = (
            state.clean_callable_storage_abi_for_type(state.list_ref_dict_dict_type)
        )
        state.list_elem = state.MirVar(name="%list_elem", type=state.ref_dict_dict_type)
        state.lowerer._apply_projected_callable_storage_metadata(
            state.list_elem,
            state.ref_dict_dict_type,
            state.lowerer._project_list_element_callable_metadata(state.list_slot),
        )
        state.dict_slot = state.MirVar(
            name="%dict_cref_dict", type=state.dict_cref_dict_dict_type
        )
        state.dict_slot.callable_storage_abi = (
            state.clean_callable_storage_abi_for_type(state.dict_cref_dict_dict_type)
        )
        state.dict_value = state.MirVar(
            name="%dict_value", type=state.cref_dict_dict_type
        )
        state.lowerer._apply_projected_callable_storage_metadata(
            state.dict_value,
            state.cref_dict_dict_type,
            state.lowerer._project_dict_value_callable_metadata(state.dict_slot),
        )
        state.tuple_slot = state.MirVar(
            name="%tuple_ref_dict", type=state.tuple_ref_dict_dict_type
        )
        state.tuple_slot.callable_storage_abi = (
            state.clean_callable_storage_abi_for_type(state.tuple_ref_dict_dict_type)
        )
        state.tuple_elem = state.MirVar(
            name="%tuple_elem", type=state.ref_dict_dict_type
        )
        state.lowerer._apply_projected_callable_storage_metadata(
            state.tuple_elem,
            state.ref_dict_dict_type,
            state.lowerer._project_tuple_element_callable_metadata(state.tuple_slot, 0),
        )
        state.array_slot = state.MirVar(
            name="%array_ref_dict", type=state.array_ref_dict_dict_type
        )
        state.array_slot.callable_storage_abi = (
            state.clean_callable_storage_abi_for_type(state.array_ref_dict_dict_type)
        )
        state.array_elem = state.MirVar(
            name="%array_elem", type=state.ref_dict_dict_type
        )
        state.lowerer._apply_array_element_callable_storage_metadata(
            state.array_elem, state.ref_dict_dict_type, state.array_slot
        )
        state.projected_child_ref_inner_storage_metadata_is_applied = (
            getattr(state.list_elem, "callable_storage_abi", None) is not None
            and getattr(state.list_elem, "ref_inner_callable_storage_abi", None)
            is not None
            and (getattr(state.dict_value, "callable_storage_abi", None) is not None)
            and (
                getattr(state.dict_value, "ref_inner_callable_storage_abi", None)
                is not None
            )
            and (
                state.list_elem.callable_storage_abi.describe()
                == "ref(dict_value(dict_value(callable(clean))))"
            )
            and (
                state.list_elem.ref_inner_callable_storage_abi.describe()
                == "dict_value(dict_value(callable(clean)))"
            )
            and (
                state.dict_value.callable_storage_abi.describe()
                == "ref(dict_value(dict_value(callable(clean))))"
            )
            and (
                state.dict_value.ref_inner_callable_storage_abi.describe()
                == "dict_value(dict_value(callable(clean)))"
            )
        )
        state.projected_tuple_array_ref_inner_storage_metadata_is_applied = (
            getattr(state.tuple_elem, "callable_storage_abi", None) is not None
            and getattr(state.tuple_elem, "ref_inner_callable_storage_abi", None)
            is not None
            and (getattr(state.array_elem, "callable_storage_abi", None) is not None)
            and (
                getattr(state.array_elem, "ref_inner_callable_storage_abi", None)
                is not None
            )
            and (
                state.tuple_elem.callable_storage_abi.describe()
                == "ref(dict_value(dict_value(callable(clean))))"
            )
            and (
                state.tuple_elem.ref_inner_callable_storage_abi.describe()
                == "dict_value(dict_value(callable(clean)))"
            )
            and (
                state.array_elem.callable_storage_abi.describe()
                == "ref(dict_value(dict_value(callable(clean))))"
            )
            and (
                state.array_elem.ref_inner_callable_storage_abi.describe()
                == "dict_value(dict_value(callable(clean)))"
            )
        )
    except compiler_gate_probe_errors() as exc:
        state.errors.append(
            f"ref literal recursive ABI probe failed: {type(exc).__name__}: {exc}"
        )
    state.iterator_cleanup_payload_consumes_container_metadata = False
    try:
        state.lowerer = state.MirLowerer()
        state.cleanup_func = state.MirFunction(
            name="callable_storage_abi_gate_iterator_cleanup"
        )
        state.cleanup_block = state.cleanup_func.new_block("entry")
        state.cleanup_func.entry_block = state.cleanup_block
        state.lowerer._current_func = state.cleanup_func
        state.lowerer._current_block = state.cleanup_block
        state.list_iterator_type = state.HirUnresolvedType(name="list.iterator")
        state.list_iterator_type.inner = state.callable_int
        state.iterator_slot = state.MirVar(
            name="%it_addr", type=state.list_iterator_type
        )
        state.iterator_slot.callable_storage_abi = (
            state.clean_callable_storage_abi_for_type(
                state.HirListType(inner=state.callable_int)
            )
        )
        state.lowerer._var_map = {"it": state.iterator_slot}
        state.lowerer._emit_iterator_free("it", state.list_iterator_type)
        state.iterator_free = next(
            instr
            for instr in state.cleanup_block.instructions
            if instr.opcode == state.Opcode.ITERATOR_FREE
        )
        state.iterator_meta = (
            state.iterator_free.rhs.value if state.iterator_free.rhs is not None else {}
        )
        state.iterator_abi = state.iterator_meta.get("callable_storage_abi")
        state.iterator_cleanup_payload_consumes_container_metadata = (
            state.iterator_abi is not None
            and state.iterator_abi.describe() == "list(callable(clean))"
            and (state.iterator_meta.get("elem_callable_abi") == "clean")
        )
    except compiler_gate_probe_errors() as exc:
        state.errors.append(
            f"iterator cleanup recursive ABI probe failed: {type(exc).__name__}: {exc}"
        )
    state.list_fields = state.project_callable_storage_fields_for_abi(
        state.abis["list_tuple"]
    )
    state.set_fields = state.project_callable_storage_fields_for_abi(
        state.abis["set_tuple"]
    )
    state.ref_fields = state.project_callable_storage_fields_for_abi(
        state.abis["ref_tuple"]
    )
    state.dict_dict_fields = state.project_callable_storage_fields_for_abi(
        state.abis["dict_dict"]
    )
    state.tuple_ref_callable_type = state.HirTupleType(
        elements=[state.HirRefType(inner=state.callable_int), state.int64_type]
    )
    state.tuple_ref_callable_abi = state.clean_callable_storage_abi_for_type(
        state.tuple_ref_callable_type
    )
    state.tuple_ref_bound_value = state.MirVar(
        name="%tuple_ref_bound_value", type=state.tuple_ref_callable_type
    )
    state.bind_tuple_metadata_from_meta(
        state.tuple_ref_bound_value,
        {"callable_storage_abi": state.tuple_ref_callable_abi},
    )
    state.all_representative_abis_present = all(
        abi is not None and abi.has_clean_callable()
        for abi in state.abis.values()
        if abi is not None
    ) and len(state.representative_shapes) == len(state.abis)
    state.seen_layout_variant_abis: list[str | None] = []
    state.seen_layout_variant_member_abis: list[tuple[str | None, ...] | None] = []
    state.seen_variant_member_value_abis: list[str | None] = []
    state.seen_variant_copy_member_abis: list[tuple[str | None, ...] | None] = []
    state.seen_variant_destroy_member_abis: list[tuple[str | None, ...] | None] = []
    state.seen_container_cleanup_abis: list[tuple[str, str | None]] = []
    state.seen_container_retain_abis: list[tuple[str, str | None]] = []
    state.seen_tuple_copy_abis: list[str | None] = []
    state.seen_array_layout_abis: list[str | None] = []
    state.seen_array_retain_abis: list[str | None] = []
    state.seen_array_cleanup_abis: list[str | None] = []
    state.seen_vref_dynamic_return_bindings: list[tuple[str | None, str]] = []
    state.seen_type_object_constructor_result_bindings: list[tuple[str | None, str]] = (
        []
    )

    def describe_member_abis(member_abis: object) -> tuple[str | None, ...] | None:
        """将成员 storage ABI 转换为稳定的描述元组。"""
        if member_abis is None:
            return None
        return tuple(
            abi.describe() if abi is not None else None for abi in member_abis
        )

    state.describe_member_abis = describe_member_abis

    class RecordingCodeGen(state.LLVMCodeGen):
        """记录 codegen 传递的 callable storage ABI 元数据。"""

        def _bind_mir_var(self, var: object, value: object) -> object:
            if getattr(var, "name", None) == "%vref_dynamic_return_result":
                storage_abi = getattr(var, "callable_storage_abi", None)
                state.seen_vref_dynamic_return_bindings.append(
                    (
                        storage_abi.describe() if storage_abi is not None else None,
                        str(value.type),
                    )
                )
            if getattr(var, "name", None) == "%type_object_ctor_recursive_result":
                storage_abi = getattr(var, "callable_storage_abi", None)
                state.seen_type_object_constructor_result_bindings.append(
                    (
                        storage_abi.describe() if storage_abi is not None else None,
                        str(value.type),
                    )
                )
            return super()._bind_mir_var(var, value)

        def _llvm_variant_type(self, hir_type: object, **kwargs: object) -> object:
            variant_abi = kwargs.get("callable_storage_abi")
            state.seen_layout_variant_abis.append(
                variant_abi.describe() if variant_abi is not None else None
            )
            state.seen_layout_variant_member_abis.append(
                state.describe_member_abis(kwargs.get("member_callable_storage_abis"))
            )
            return super()._llvm_variant_type(hir_type, **kwargs)

        def _llvm_variant_member_value_type(self, value_type: object, **kwargs: object) -> object:
            member_abi = kwargs.get("callable_storage_abi")
            state.seen_variant_member_value_abis.append(
                member_abi.describe() if member_abi is not None else None
            )
            return super()._llvm_variant_member_value_type(value_type, **kwargs)

        def _llvm_type_for_callable_storage_abi(
            self, hir_type: object, callable_storage_abi: object
        ) -> object:
            if isinstance(hir_type, state.HirArrayType):
                state.seen_array_layout_abis.append(
                    callable_storage_abi.describe()
                    if callable_storage_abi is not None
                    else None
                )
            return super()._llvm_type_for_callable_storage_abi(
                hir_type, callable_storage_abi
            )

        def _emit_variant_copy_value(
            self, variant_value: object, variant_type: object, **kwargs: object
        ) -> object:
            state.seen_variant_copy_member_abis.append(
                state.describe_member_abis(kwargs.get("member_callable_storage_abis"))
            )
            return super()._emit_variant_copy_value(
                variant_value, variant_type, **kwargs
            )

        def _emit_variant_destroy_for_ptr(
            self, variant_ptr: object, variant_type: object, **kwargs: object
        ) -> object:
            state.seen_variant_destroy_member_abis.append(
                state.describe_member_abis(kwargs.get("member_callable_storage_abis"))
            )
            return super()._emit_variant_destroy_for_ptr(
                variant_ptr, variant_type, **kwargs
            )

        def _emit_tuple_copy_value(
            self, tuple_value: object, tuple_type: object, **kwargs: object
        ) -> object:
            storage_abi = kwargs.get("callable_storage_abi")
            state.seen_tuple_copy_abis.append(
                storage_abi.describe() if storage_abi is not None else None
            )
            return super()._emit_tuple_copy_value(tuple_value, tuple_type, **kwargs)

        def _retain_array_for_value_boundary(
            self,
            value: object,
            array_type: object,
            source_var: object | None = None,
            **kwargs: object,
        ) -> object:
            storage_abi = kwargs.get("callable_storage_abi")
            state.seen_array_retain_abis.append(
                storage_abi.describe() if storage_abi is not None else None
            )
            return super()._retain_array_for_value_boundary(
                value, array_type, source_var, **kwargs
            )

        def _emit_owned_value_cleanup_from_ptr(
            self, typed_ptr: object, member_type: object, **kwargs: object
        ) -> None:
            storage_abi = kwargs.get("callable_storage_abi")
            if isinstance(member_type, state.HirTupleType):
                state.seen_array_cleanup_abis.append(
                    storage_abi.describe() if storage_abi is not None else None
                )

        def _emit_container_free_value(
            self, ptr: object, kind: str, container_type: object, **kwargs: object
        ) -> None:
            storage_abi = kwargs.get("callable_storage_abi")
            state.seen_container_cleanup_abis.append(
                (kind, storage_abi.describe() if storage_abi is not None else None)
            )

        def _emit_list_copy_value(
            self, list_ptr: object, list_type: object, name: str, **kwargs: object
        ) -> object:
            storage_abi = kwargs.get("callable_storage_abi")
            state.seen_container_retain_abis.append(
                ("list", storage_abi.describe() if storage_abi is not None else None)
            )
            return list_ptr

        def _emit_dict_copy_value(
            self, dict_ptr: object, dict_type: object, name: str, **kwargs: object
        ) -> object:
            storage_abi = kwargs.get("callable_storage_abi")
            state.seen_container_retain_abis.append(
                ("dict", storage_abi.describe() if storage_abi is not None else None)
            )
            return dict_ptr

        def _emit_set_copy_value(
            self, set_ptr: object, set_type: object, name: str, **kwargs: object
        ) -> object:
            storage_abi = kwargs.get("callable_storage_abi")
            state.seen_container_retain_abis.append(
                ("set", storage_abi.describe() if storage_abi is not None else None)
            )
            return set_ptr

        def _vref_method_index(
            self, method: object, target_type: object | None = None
        ) -> int:
            return 0

    state.RecordingCodeGen = RecordingCodeGen
    state.layout_codegen = state.RecordingCodeGen("callable_storage_abi_gate_layout")
    state.container_array_value_type_seen_offset = len(state.seen_array_layout_abis)
    if state.abis["array_tuple"] is not None:
        state.layout_codegen._llvm_list_elem_type(
            state.array_tuple_type, callable_storage_abi=state.abis["array_tuple"]
        )
        state.layout_codegen._llvm_dict_value_type(
            state.array_tuple_type, callable_storage_abi=state.abis["array_tuple"]
        )
        state.layout_codegen._llvm_set_elem_type(
            state.array_tuple_type, callable_storage_abi=state.abis["array_tuple"]
        )
    state.container_array_value_type_abis = state.seen_array_layout_abis[
        state.container_array_value_type_seen_offset :
    ]
