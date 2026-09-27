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
            "codegen_array_element_metadata_uses_shared_helper": not any(
                state.codegen_array_element_metadata_raw_checks.values()
            ),
            "codegen_set_element_metadata_uses_shared_helper": not any(
                state.codegen_set_element_metadata_raw_checks.values()
            ),
            "codegen_list_dict_child_metadata_uses_shared_helpers": not any(
                state.codegen_list_dict_child_metadata_raw_checks.values()
            ),
            "recursive_child_accessor_is_centralized": state.recursive_child_accessor_is_centralized,
            "recursive_child_accessor_external_indexing_removed": state.recursive_child_accessor_external_indexing_removed,
            "mir_tuple_child_metadata_uses_shared_helper": state.mir_tuple_child_metadata_uses_shared_helper,
            "mir_variant_member_metadata_uses_shared_helper": state.mir_variant_member_metadata_uses_shared_helper,
            "mir_ref_array_child_metadata_uses_shared_helpers": state.mir_ref_array_child_metadata_uses_shared_helpers,
            "codegen_tuple_child_metadata_uses_shared_helper": state.codegen_tuple_child_metadata_uses_shared_helper,
            "codegen_variant_member_metadata_uses_shared_helper": state.codegen_variant_member_metadata_uses_shared_helper,
            "codegen_ref_array_child_metadata_uses_shared_helpers": state.codegen_ref_array_child_metadata_uses_shared_helpers,
            "codegen_variant_member_value_type_uses_shared_helper": state.codegen_variant_member_value_type_uses_shared_helper,
            "codegen_owned_cleanup_uses_metadata_helper": state.codegen_owned_cleanup_uses_metadata_helper,
            "codegen_set_element_type_uses_shared_helper": state.codegen_set_element_type_uses_shared_helper,
            "codegen_dict_value_type_uses_shared_helper": state.codegen_dict_value_type_uses_shared_helper,
            "codegen_list_element_type_uses_shared_helper": state.codegen_list_element_type_uses_shared_helper,
            "container_array_value_type_consumes_recursive_abi": state.container_array_value_type_abis.count(
                "array(tuple(callable(clean)))"
            )
            >= 3,
            "codegen_tuple_projection_metadata_uses_shared_helper": not any(
                pattern in state.codegen_callable_storage_meta_text
                for pattern in state.tuple_projection_direct_patterns
            ),
            "type_object_constructor_result_consumes_recursive_abi": "variant(tuple(callable(clean)), list(callable(clean)))"
            in state.constructor_result_variant_abis,
            "type_object_constructor_call_result_binds_recursive_abi": any(
                (
                    storage_abi
                    == "variant(tuple(callable(clean)), list(callable(clean)))"
                    and "{i32, [2 x i8]}" not in value_type
                    for storage_abi, value_type in state.type_object_constructor_result_bindings
                )
            ),
            "type_object_constructor_callable_param_preserves_clean_abi": all(
                state.type_object_constructor_callable_param_ir_checks.values()
            ),
            "type_object_constructor_ref_callable_param_preserves_clean_abi": all(
                state.type_object_constructor_ref_callable_param_ir_checks.values()
            ),
            "type_object_constructor_cref_callable_param_preserves_clean_abi": all(
                state.type_object_constructor_cref_callable_param_ir_checks.values()
            ),
            "type_object_constructor_tuple_callable_param_preserves_clean_abi": all(
                state.type_object_constructor_tuple_callable_param_ir_checks.values()
            ),
            "type_object_constructor_list_callable_param_preserves_clean_abi": all(
                state.type_object_constructor_list_callable_param_ir_checks.values()
            ),
            "type_object_constructor_dict_callable_param_preserves_clean_abi": all(
                state.type_object_constructor_dict_callable_param_ir_checks.values()
            ),
            "type_object_constructor_array_callable_param_preserves_clean_abi": all(
                state.type_object_constructor_array_callable_param_ir_checks.values()
            ),
            "type_object_constructor_ref_array_callable_param_preserves_clean_abi": all(
                state.type_object_constructor_ref_array_callable_param_ir_checks.values()
            ),
            "type_object_constructor_cref_array_callable_param_preserves_clean_abi": all(
                state.type_object_constructor_cref_array_callable_param_ir_checks.values()
            ),
            "type_object_constructor_ref_container_callable_param_preserves_clean_abi": all(
                state.type_object_constructor_ref_container_callable_param_ir_checks.values()
            ),
            "type_object_constructor_cref_container_callable_param_preserves_clean_abi": all(
                state.type_object_constructor_cref_container_callable_param_ir_checks.values()
            ),
            "type_object_static_return_consumes_recursive_abi": "variant(tuple(callable(clean)), list(callable(clean)))"
            in state.type_object_static_return_variant_abis,
            "type_object_static_return_isinstance_narrowing_preserves_recursive_abi": all(
                state.type_object_static_return_isinstance_ir_checks.values()
            ),
            "type_object_static_return_not_isinstance_narrowing_preserves_recursive_abi": all(
                state.type_object_static_return_not_isinstance_ir_checks.values()
            ),
            "type_object_static_return_match_binding_preserves_recursive_abi": all(
                state.type_object_static_return_match_binding_ir_checks.values()
            ),
            "type_object_static_callable_return_immediate_call_preserves_clean_abi": all(
                state.type_object_static_callable_return_immediate_call_ir_checks.values()
            ),
            "type_object_static_ref_callable_return_immediate_call_preserves_clean_abi": all(
                state.type_object_static_ref_callable_return_immediate_call_ir_checks.values()
            ),
            "type_object_static_cref_callable_return_immediate_call_preserves_clean_abi": all(
                state.type_object_static_cref_callable_return_immediate_call_ir_checks.values()
            ),
            "type_object_static_tuple_callable_return_immediate_call_preserves_clean_abi": all(
                state.type_object_static_tuple_callable_return_immediate_call_ir_checks.values()
            ),
            "type_object_static_ref_tuple_callable_return_immediate_call_preserves_clean_abi": all(
                state.type_object_static_ref_tuple_callable_return_immediate_call_ir_checks.values()
            ),
            "type_object_static_cref_tuple_callable_return_immediate_call_preserves_clean_abi": all(
                state.type_object_static_cref_tuple_callable_return_immediate_call_ir_checks.values()
            ),
            "type_object_static_array_callable_return_immediate_call_preserves_clean_abi": all(
                state.type_object_static_array_callable_return_immediate_call_ir_checks.values()
            ),
            "type_object_static_ref_array_callable_return_immediate_call_preserves_clean_abi": all(
                state.type_object_static_ref_array_callable_return_immediate_call_ir_checks.values()
            ),
            "type_object_static_cref_array_callable_return_immediate_call_preserves_clean_abi": all(
                state.type_object_static_cref_array_callable_return_immediate_call_ir_checks.values()
            ),
            "type_object_static_container_callable_return_immediate_call_preserves_clean_abi": all(
                state.type_object_static_container_callable_return_immediate_call_ir_checks.values()
            ),
            "type_object_static_ref_container_callable_return_immediate_call_preserves_clean_abi": all(
                state.type_object_static_ref_container_callable_return_immediate_call_ir_checks.values()
            ),
            "type_object_static_cref_container_callable_return_immediate_call_preserves_clean_abi": all(
                state.type_object_static_cref_container_callable_return_immediate_call_ir_checks.values()
            ),
            "vref_dynamic_return_isinstance_narrowing_preserves_recursive_abi": all(
                state.vref_dynamic_return_isinstance_ir_checks.values()
            ),
            "vref_dynamic_return_not_isinstance_narrowing_preserves_recursive_abi": all(
                state.vref_dynamic_return_not_isinstance_ir_checks.values()
            ),
            "vref_dynamic_return_match_binding_preserves_recursive_abi": all(
                state.vref_dynamic_return_match_binding_ir_checks.values()
            ),
            "vref_dynamic_callable_return_immediate_call_preserves_clean_abi": all(
                state.vref_dynamic_callable_return_immediate_call_ir_checks.values()
            ),
            "vref_dynamic_ref_callable_return_immediate_call_preserves_clean_abi": all(
                state.vref_dynamic_ref_callable_return_immediate_call_ir_checks.values()
            ),
            "vref_dynamic_cref_callable_return_immediate_call_preserves_clean_abi": all(
                state.vref_dynamic_cref_callable_return_immediate_call_ir_checks.values()
            ),
            "vref_dynamic_tuple_callable_return_immediate_call_preserves_clean_abi": all(
                state.vref_dynamic_tuple_callable_return_immediate_call_ir_checks.values()
            ),
            "vref_dynamic_ref_tuple_callable_return_immediate_call_preserves_clean_abi": all(
                state.vref_dynamic_ref_tuple_callable_return_immediate_call_ir_checks.values()
            ),
            "vref_dynamic_cref_tuple_callable_return_immediate_call_preserves_clean_abi": all(
                state.vref_dynamic_cref_tuple_callable_return_immediate_call_ir_checks.values()
            ),
            "vref_dynamic_array_callable_return_immediate_call_preserves_clean_abi": all(
                state.vref_dynamic_array_callable_return_immediate_call_ir_checks.values()
            ),
            "vref_dynamic_ref_array_callable_return_immediate_call_preserves_clean_abi": all(
                state.vref_dynamic_ref_array_callable_return_immediate_call_ir_checks.values()
            ),
            "vref_dynamic_cref_array_callable_return_immediate_call_preserves_clean_abi": all(
                state.vref_dynamic_cref_array_callable_return_immediate_call_ir_checks.values()
            ),
            "vref_dynamic_container_callable_return_immediate_call_preserves_clean_abi": all(
                state.vref_dynamic_container_callable_return_immediate_call_ir_checks.values()
            ),
            "vref_dynamic_ref_container_callable_return_immediate_call_preserves_clean_abi": all(
                state.vref_dynamic_ref_container_callable_return_immediate_call_ir_checks.values()
            ),
            "vref_dynamic_cref_container_callable_return_immediate_call_preserves_clean_abi": all(
                state.vref_dynamic_cref_container_callable_return_immediate_call_ir_checks.values()
            ),
            "variant_method_return_isinstance_narrowing_preserves_recursive_abi": all(
                state.variant_method_return_isinstance_ir_checks.values()
            ),
            "variant_method_return_match_binding_preserves_recursive_abi": all(
                state.variant_method_return_match_binding_ir_checks.values()
            ),
            "variant_method_callable_return_immediate_call_preserves_clean_abi": all(
                state.variant_method_callable_return_immediate_call_ir_checks.values()
            ),
            "variant_method_ref_callable_return_immediate_call_preserves_clean_abi": all(
                state.variant_method_ref_callable_return_immediate_call_ir_checks.values()
            ),
            "variant_method_cref_callable_return_immediate_call_preserves_clean_abi": all(
                state.variant_method_cref_callable_return_immediate_call_ir_checks.values()
            ),
            "variant_method_tuple_callable_return_immediate_call_preserves_clean_abi": all(
                state.variant_method_tuple_callable_return_immediate_call_ir_checks.values()
            ),
            "variant_method_ref_tuple_callable_return_immediate_call_preserves_clean_abi": all(
                state.variant_method_ref_tuple_callable_return_immediate_call_ir_checks.values()
            ),
            "variant_method_cref_tuple_callable_return_immediate_call_preserves_clean_abi": all(
                state.variant_method_cref_tuple_callable_return_immediate_call_ir_checks.values()
            ),
            "variant_method_array_callable_return_immediate_call_preserves_clean_abi": all(
                state.variant_method_array_callable_return_immediate_call_ir_checks.values()
            ),
            "variant_method_ref_array_callable_return_immediate_call_preserves_clean_abi": all(
                state.variant_method_ref_array_callable_return_immediate_call_ir_checks.values()
            ),
            "variant_method_cref_array_callable_return_immediate_call_preserves_clean_abi": all(
                state.variant_method_cref_array_callable_return_immediate_call_ir_checks.values()
            ),
            "variant_method_container_callable_return_immediate_call_preserves_clean_abi": all(
                state.variant_method_container_callable_return_immediate_call_ir_checks.values()
            ),
            "variant_method_ref_container_callable_return_immediate_call_preserves_clean_abi": all(
                state.variant_method_ref_container_callable_return_immediate_call_ir_checks.values()
            ),
            "variant_method_cref_container_callable_return_immediate_call_preserves_clean_abi": all(
                state.variant_method_cref_container_callable_return_immediate_call_ir_checks.values()
            ),
            "variant_ref_member_consumes_recursive_pointee_abi": "variant(tuple(tuple(callable(clean))), none)"
            in state.variant_ref_member_variant_abis,
            "function_variant_signature_consumes_recursive_abi": state.function_variant_signature_abis.count(
                "variant(tuple(callable(clean)), list(callable(clean)))"
            )
            >= 2,
            "function_union_signature_consumes_recursive_abi": state.function_union_signature_abis.count(
                "variant(tuple(callable(clean)), list(callable(clean)))"
            )
            >= 2,
            "union_support_fast_path_matches_variant_family": state.union_support_fast_path_ok,
            "plain_dict_view_and_iterator_support_fast_path": state.plain_dict_view_and_iterator_support_fast_path,
            "function_ref_variant_signature_consumes_recursive_inner_abi": state.function_ref_variant_signature_abis.count(
                "variant(tuple(callable(clean)), list(callable(clean)))"
            )
            >= 2,
            "function_ref_signature_uses_recursive_inner_storage_abi": state.function_ref_signature_uses_recursive_inner_storage_abi,
            "vref_clean_wrapper_return_consumes_recursive_abi": "variant(tuple(callable(clean)), list(callable(clean)))"
            in state.vref_wrapper_variant_abis,
            "vref_extract_object_consumes_dest_recursive_ref_abi": "variant(tuple(callable(clean)), list(callable(clean)))"
            in state.vref_extract_variant_abis,
            "ptr_add_consumes_dest_recursive_ref_abi": "variant(tuple(callable(clean)), list(callable(clean)))"
            in state.ptr_add_variant_abis,
            "raw_alloc_consumes_dest_recursive_ref_abi": "variant(tuple(callable(clean)), list(callable(clean)))"
            in state.raw_alloc_variant_abis,
            "global_variant_storage_consumes_recursive_abi": "variant(tuple(callable(clean)), list(callable(clean)))"
            in state.global_variant_abis,
            "global_array_storage_consumes_recursive_abi": "array(tuple(callable(clean)))"
            in state.global_array_abis,
            "class_field_variant_storage_consumes_recursive_abi": "variant(tuple(callable(clean)), list(callable(clean)))"
            in state.class_field_variant_abis,
            "class_field_array_storage_consumes_recursive_abi": "array(tuple(callable(clean)))"
            in state.class_field_array_abis,
            "inherited_class_field_offset_consumes_recursive_abi": "variant(tuple(callable(clean)), list(callable(clean)))"
            in state.inherited_field_offset_variant_abis,
            "closure_variant_capture_consumes_recursive_abi": "variant(tuple(callable(clean)), list(callable(clean)))"
            in state.closure_variant_abis,
            "closure_by_ref_variant_capture_consumes_recursive_ref_abi": "variant(tuple(callable(clean)), list(callable(clean)))"
            in state.closure_by_ref_variant_abis,
            "closure_variant_capture_copy_consumes_member_recursive_abi": (
                "tuple(callable(clean))",
                "list(callable(clean))",
            )
            in state.closure_copy_member_abis,
            "closure_variant_capture_release_consumes_member_recursive_abi": (
                "tuple(callable(clean))",
                "list(callable(clean))",
            )
            in state.closure_release_member_abis,
            "variant_value_retain_consumes_member_recursive_abi": (
                "tuple(callable(clean))",
                "list(callable(clean))",
            )
            in state.variant_value_retain_member_abis,
        }
    )
