"""编译器 gate 的一个阶段实现。"""

from __future__ import annotations

from typing import Any

__all__: list[str] = []


def run(state: Any) -> Any:
    """执行当前 gate 阶段。

    Args:
        state: gate 阶段共享状态。

    Returns:
        更新后的 gate 状态。"""
    state.checks.update(
        {
            "recursive_model_present": state.all_representative_abis_present,
            "deep_shape_exceeds_fixed_depth_adapter": state.abis["deep"] is not None
            and state.abis["deep"].legacy_field_depth() >= 6
            and (
                state.representative_shapes.get("deep")
                == "dict_value(tuple(dict_value(tuple(tuple(tuple(callable(clean)))))))"
            ),
            "nested_dict_shape_stays_recursive_without_fixed_projection": state.representative_shapes.get(
                "dict_dict"
            )
            == "dict_value(dict_value(callable(clean)))"
            and state.dict_dict_fields == {},
            "cref_nested_dict_shape_preserves_recursive_inner_storage_abi": state.representative_shapes.get(
                "cref_dict_dict"
            )
            == "ref(dict_value(dict_value(callable(clean))))",
            "ref_deref_storage_scanner_consumes_recursive_abi": state.mir_ref_deref_storage_scanner_consumes_recursive_abi,
            "representative_projection_fields": state.list_fields.get(
                "elem_tuple_elem_tuple_elem_callable_abis"
            )
            == (("clean",),)
            and state.set_fields.get("elem_tuple_elem_tuple_elem_callable_abis")
            == (("clean",),)
            and (
                state.ref_fields.get("ref_inner_tuple_elem_callable_abis") == ("clean",)
            ),
            "tuple_ref_inner_metadata_binding_preserves_recursive_abi": getattr(
                state.tuple_ref_bound_value, "tuple_elem_ref_inner_callable_abis", None
            )
            == ("clean", None),
            "variant_model_retains_clean_children": state.representative_shapes.get(
                "variant"
            )
            == "variant(tuple(callable(clean)), list(callable(clean)))",
            "array_layout_consumes_recursive_element_abi": state.representative_shapes.get(
                "array_callable"
            )
            == "array(callable(clean))"
            and "i64 (i8*, i64)*" in state.array_callable_layout,
            "array_storage_value_binding_preserves_recursive_abi": getattr(
                state.array_bound_value, "callable_storage_abi", None
            )
            is state.abis["array_callable"],
            "array_lifecycle_lowering_consumes_recursive_abi": state.array_lifecycle_abis.count(
                "array(callable(clean))"
            )
            >= 4,
            "array_read_lowering_projects_recursive_element_abi": state.array_read_lowering_ok,
            "array_iterator_storage_layout_consumes_recursive_abi": "array(callable(clean))"
            in state.array_iterator_layout_abis
            and "[2 x {i64 (i8*, i64)*, i8*}]*" in state.array_iterator_layout,
            "array_store_pointer_slot_skips_value_boundary": (
                "isinstance(source_hir_type, HirArrayType)"
            )
            in state.emit_store_source
            and "and not is_reference_destination" in state.emit_store_source
            and "and not source_variable.is_address_value" in state.emit_store_source
            and "and not self._store_is_pointer_value(source, destination)"
            in state.emit_store_source
            and (
                "return self._retain_array_for_value_boundary("
                in state.emit_store_source
            ),
            "array_ref_deref_iterator_uses_ref_inner_storage_abi": (
                'self._expr_is_clean_ref_callable_storage_deref(expr, "array")'
                in state.clean_array_value_source
            )
            and "or self._is_ref_array_iterator_source_expr(array_expr)"
            in state.array_iter_lowering_source
            and (
                "isinstance(callee_type, (HirRefType, HirCrefType))"
                in state.ref_array_iterator_source_source
            )
            and (
                "result_type" in state.ref_array_iterator_source_source
                and "HirArrayType" in state.ref_array_iterator_source_source
            )
            and (
                "self._apply_array_iterator_source_callable_storage_abi("
                in state.array_iter_lowering_source
            )
            and "iterator_var" in state.array_iter_lowering_source
            and "array_var" in state.array_iter_lowering_source
            and "array_type" in state.array_iter_lowering_source
            and (
                "source.ref_inner_callable_storage_abi"
                in state.array_iter_source_metadata_source
            )
            and (
                "isinstance(source_type, (HirRefType, HirCrefType))"
                in state.array_iter_source_metadata_source
            ),
            "callable_storage_matcher_accepts_clean_return_calls": all(
                token in state.callable_storage_match_source
                for token in (
                    "self._vref_dynamic_call_can_use_clean_abi(expr)",
                    "expr).resolved_type",
                    "self._function_returns_clean_callable_storage_value(target)",
                    "target_abi.describe() == expected.describe()",
                )
            )
            and "self._call_returns_clean_callable_storage_matching(expr, expected)"
            in state.method_source(
                state.mir_functions_source, "_expr_matches_clean_callable_storage"
            )
            and (
                "self._call_returns_clean_callable_storage_matching(expr, expected)"
                in state.method_source(
                    state.mir_functions_source, "_expr_is_clean_callable_tuple_value"
                )
            )
            and (
                "self._call_returns_clean_callable_storage_matching(expr, expected)"
                in state.method_source(
                    state.mir_functions_source, "_expr_is_clean_callable_list_value"
                )
            )
            and (
                "self._call_returns_clean_callable_storage_matching(expr, expected)"
                in state.method_source(
                    state.mir_functions_source, "_expr_is_clean_callable_dict_value"
                )
            )
            and (
                "self._call_returns_clean_callable_storage_matching(expr, expected)"
                in state.clean_array_value_source
            ),
            "array_constructor_and_assignment_lowering_consumes_recursive_abi": state.array_constructor_assignment_lowering_ok,
            "local_var_decl_initializes_recursive_storage_abi": (
                "declared_storage_abi ="
                in state.method_source(state.mir_variables_source, "_lower_var_decl")
            )
            and (
                "self._callable_storage_abi_for_clean_signature("
                in state.method_source(state.mir_variables_source, "_lower_var_decl")
            )
            and "storage_type"
            in state.method_source(state.mir_variables_source, "_lower_var_decl")
            and "self._apply_projected_callable_storage_metadata("
            in state.method_source(state.mir_variables_source, "_lower_var_decl")
            and (
                '"callable_storage_abi": declared_storage_abi'
                in state.method_source(state.mir_variables_source, "_lower_var_decl")
            ),
            "mir_var_layout_consumes_recursive_storage_abi": "var.callable_storage_abi"
            in state.method_source(state.codegen_types_source, "_llvm_type_for_mir_var")
            and "if callable_storage_abi is not None and not isinstance("
            in state.method_source(state.codegen_types_source, "_llvm_type_for_mir_var")
            and (
                "return self._llvm_type_for_callable_storage_abi("
                in state.method_source(
                    state.codegen_types_source, "_llvm_type_for_mir_var"
                )
            ),
            "ref_array_initializer_uses_recursive_clean_context": (
                "self._type_can_use_clean_callable_storage_context(decl_type)"
                in state.method_source(state.mir_variables_source, "_lower_var_decl")
            )
            and "allow_clean_elem =" in state.mir_lifetimes_source
            and "self._type_can_use_clean_callable_storage_context("
            in state.mir_lifetimes_source
            and "target_type.inner" in state.mir_lifetimes_source
            and ("allow_clean_callable=allow_clean_elem" in state.mir_lifetimes_source),
            "new_array_result_marks_ref_inner_recursive_storage": "self._mark_ref_inner_clean_callable_storage_abi(var, expr.resolved_type)"
            in state.mir_lifetimes_source
            and "self._mark_ref_inner_clean_callable_storage_abi(result, expr.resolved_type)"
            in state.mir_lifetimes_source,
            "array_element_metadata_consumes_ref_inner_storage_abi": "array_var.ref_inner_callable_storage_abi"
            in state.mir_expr_utils_source
            and "self._ref_inner_callable_storage_abi(" in state.mir_expr_utils_source,
            "class_field_ref_inner_storage_metadata_is_projected": "metadata = callable_storage_metadata_for_abi(field_storage_abi)"
            in state.method_source(
                state.mir_expr_utils_source,
                "_apply_class_field_callable_storage_metadata",
            )
            and "self._apply_projected_callable_storage_metadata("
            in state.method_source(
                state.mir_expr_utils_source,
                "_apply_class_field_callable_storage_metadata",
            ),
            "class_field_ref_return_marks_ref_inner_storage_abi": "if isinstance(expr, HirAttr):"
            in state.method_source(
                state.mir_functions_source, "_expr_is_clean_ref_callable_storage_value"
            )
            and "self._class_field_clean_callable_storage_abi("
            in state.method_source(
                state.mir_functions_source, "_expr_is_clean_ref_callable_storage_value"
            )
            and (
                "self._callable_storage_abi_for_clean_signature(attr_type.inner)"
                in state.method_source(
                    state.mir_functions_source,
                    "_expr_is_clean_ref_callable_storage_value",
                )
            )
            and (
                "mf.return_ref_inner_callable_storage_abi = inner_storage_abi"
                in state.method_source(
                    state.mir_functions_source,
                    "_configure_function_return_callable_abi",
                )
            ),
            "vref_dynamic_ref_return_marks_ref_inner_storage_abi": (
                "self._mark_ref_inner_clean_callable_storage_abi(result, result_type)"
            )
            in state.method_source(
                state.mir_attr_vref_source, "_lower_vref_method_call"
            ),
            "vref_dynamic_cref_return_marks_ref_inner_storage_abi": (
                "self._mark_ref_inner_clean_callable_storage_abi(result, result_type)"
            )
            in state.method_source(
                state.mir_attr_vref_source, "_lower_vref_method_call"
            )
            and "isinstance(ref_type, (HirRefType, HirCrefType))"
            in state.method_source(
                state.mir_expr_utils_source,
                "_mark_ref_inner_clean_callable_storage_abi",
            ),
            "array_scope_cleanup_lowering_consumes_recursive_abi": state.array_scope_cleanup_lowering_ok,
            "function_array_signature_consumes_recursive_abi": state.function_array_signature_abis.count(
                "array(tuple(callable(clean)))"
            )
            >= 2,
            "array_return_value_boundary_consumes_recursive_abi": state.array_return_boundary_ok,
            "array_cleanup_consumes_recursive_element_abi": state.array_cleanup_ok,
            "array_cleanup_wrapper_consumes_recursive_element_abi": "tuple(callable(clean))"
            in state.array_cleanup_wrapper_abis,
            "dynamic_dispatch_array_param_marks_clean_callable_storage_abi": state.dynamic_dispatch_array_param_ok,
            "array_callable_loop_context_preserves_clean_abi": state.array_callable_loop_context_preserves_clean_abi,
            "runtime_callable_scanner_resolved_param_type_fallback": state.runtime_callable_scanner_resolved_param_type_fallback,
            "vref_callable_param_metadata_resolved_type_fallback": state.vref_callable_param_metadata_resolved_type_fallback,
            "vref_dispatch_param_retain_consumes_clean_callable_storage_abi": state.vref_dispatch_param_retain_consumes_clean_callable_storage_abi,
            "call_param_type_helper_resolved_type_fallback": state.call_param_type_helper_resolved_type_fallback,
            "call_site_expected_type_resolved_type_fallback": state.call_site_expected_type_resolved_type_fallback,
            "vref_wrapper_symbol_uses_slot_identity_for_overloads": state.vref_wrapper_symbol_uses_slot_identity_for_overloads,
            "method_dispatch_declared_type_resolved_type_fallback": state.method_dispatch_declared_type_resolved_type_fallback,
            "runtime_vref_target_scanner_resolved_member_type_fallback": state.runtime_vref_target_scanner_resolved_member_type_fallback,
            "type_object_static_param_resolved_type_fallback": state.type_object_static_param_resolved_type_fallback,
            "type_object_constructor_param_resolved_type_fallback": state.type_object_constructor_param_resolved_type_fallback,
            "exception_clean_callable_static_binding_resolved_type_fallback": state.exception_clean_callable_static_binding_resolved_type_fallback,
            "function_param_entry_resolved_type_fallback": state.function_param_entry_resolved_type_fallback,
            "vref_method_matching_resolved_type_fallback": state.vref_method_matching_resolved_type_fallback,
            "callable_type_helper_requires_explicit_clean_flag": state.callable_type_helper_requires_explicit_clean_flag,
            "generic_llvm_type_rejects_callable_fallback": state.generic_llvm_type_rejects_callable_fallback,
            "legacy_exception_state_type_is_private_codegen_helper": state.legacy_exception_state_type_is_private_codegen_helper,
            "legacy_callable_layout_clean_false_uses_are_isolated": state.legacy_callable_layout_clean_false_uses_are_isolated,
            "callable_value_uses_clean_storage_metadata": state.callable_value_uses_clean_storage_metadata,
            "type_object_dispatch_param_consumes_recursive_storage_abi": state.type_object_dispatch_param_consumes_recursive_storage_abi,
            "callable_cleanup_helpers_require_explicit_clean": state.callable_cleanup_helpers_require_explicit_clean,
            "tuple_child_storage_abi_precedes_legacy_fallback": state.tuple_child_storage_abi_precedes_legacy_fallback,
            "legacy_signature_handles_variant_family_explicitly": state.legacy_signature_handles_variant_family_explicitly,
            "legacy_signature_variant_precedes_generic_type_fallback": state.legacy_signature_variant_precedes_generic_type_fallback,
            "ref_variant_layout_consumes_recursive_abi": "variant(tuple(callable(clean)), list(callable(clean)))"
            in state.seen_layout_variant_abis,
            "tuple_variant_layout_consumes_recursive_abi": state.seen_layout_variant_abis.count(
                "variant(tuple(callable(clean)), list(callable(clean)))"
            )
            >= 2,
            "callable_thunk_variant_member_selection_uses_hir_key": state.thunk_member_selection_uses_hir_key,
            "callable_thunk_variant_return_consumes_recursive_abi": (
                "tuple(callable(clean))",
                "list(callable(clean))",
            )
            in state.callable_thunk_return_layout_member_abis
            and "tuple(callable(clean))"
            in state.callable_thunk_return_member_value_abis,
            "callable_union_extract_consumes_member_recursive_abi": "tuple(callable(clean))"
            in state.union_extract_abis,
            "union_variant_constructor_matches_recursive_storage": state.union_constructor_match_ok,
            "union_runtime_callable_storage_detection_matches_variant_family": state.union_runtime_callable_storage_ok,
            "codegen_value_boundary_uses_variant_family_helper": not any(
                state.variant_family_value_boundary_raw_checks.values()
            ),
            "mir_ownership_uses_variant_family_helper": not any(
                state.variant_family_mir_ownership_raw_checks.values()
            ),
            "variant_family_core_helpers_use_shared_helper": not any(
                state.variant_family_core_helper_raw_checks.values()
            ),
            "exception_scanner_clean_context_is_complete": not state.exception_scanner_context_omissions,
            "exception_finally_support_predicates_preserve_clean_iterator_context": state.exception_finally_support_predicates_preserve_clean_iterator_context,
            "ref_literal_storage_abi_matches_recursive_model": state.ref_literal_storage_abi_source_guard
            and state.ref_literal_storage_abi_matches_recursive_model,
            "iterator_cleanup_payload_consumes_container_metadata": state.iterator_cleanup_payload_source_guard
            and state.iterator_cleanup_payload_consumes_container_metadata,
            "variant_new_selected_member_infers_clean_callable_abi": state.variant_selected_member_source_guard
            and "callable(clean)" in state.variant_selected_member_value_abis,
            "array_element_metadata_uses_shared_helper": not any(
                state.array_element_metadata_raw_checks.values()
            ),
            "mir_list_dict_set_child_metadata_uses_shared_helpers": not any(
                state.mir_list_dict_set_child_metadata_raw_checks.values()
            )
            and (not state.mir_literal_set_child_metadata_raw_shape_check),
            "projected_child_ref_inner_metadata_is_applied": state.projected_child_ref_inner_metadata_is_applied,
            "projected_child_ref_inner_storage_metadata_is_applied": state.projected_child_ref_inner_storage_metadata_is_applied,
            "projected_tuple_array_ref_inner_storage_metadata_is_applied": state.projected_tuple_array_ref_inner_storage_metadata_is_applied,
            "dict_items_preserves_value_ref_inner_metadata": state.dict_items_preserves_value_ref_inner_metadata,
        }
    )
