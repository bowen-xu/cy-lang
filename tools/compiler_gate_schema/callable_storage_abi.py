"""Compiler gate output schema validation."""

from __future__ import annotations

from typing import cast

from tools.compiler_gate_schema_runtime import failing_strict_true_checks

__all__: list[str] = []


def validate(summary: dict[str, object]) -> str | None:
    """Validate a gate summary.

    Args:
        summary: Gate summary to validate.

    Returns:
        Error message, or None if validation succeeds.
    """
    if not isinstance(summary.get("passed"), bool):
        return "callable_storage_abi summary JSON is missing boolean field: passed"
    checks = summary.get("checks")
    if not isinstance(checks, dict):
        return "callable_storage_abi summary JSON is missing object field: checks"
    checks = cast(dict[str, object], checks)
    for field in (
        "recursive_model_present",
        "deep_shape_exceeds_fixed_depth_adapter",
        "nested_dict_shape_stays_recursive_without_fixed_projection",
        "cref_nested_dict_shape_preserves_recursive_inner_storage_abi",
        "ref_deref_storage_scanner_consumes_recursive_abi",
        "representative_projection_fields",
        "tuple_ref_inner_metadata_binding_preserves_recursive_abi",
        "variant_model_retains_clean_children",
        "array_layout_consumes_recursive_element_abi",
        "array_storage_value_binding_preserves_recursive_abi",
        "array_lifecycle_lowering_consumes_recursive_abi",
        "array_read_lowering_projects_recursive_element_abi",
        "array_iterator_storage_layout_consumes_recursive_abi",
        "array_store_pointer_slot_skips_value_boundary",
        "array_ref_deref_iterator_uses_ref_inner_storage_abi",
        "callable_storage_matcher_accepts_clean_return_calls",
        "array_constructor_and_assignment_lowering_consumes_recursive_abi",
        "local_var_decl_initializes_recursive_storage_abi",
        "mir_var_layout_consumes_recursive_storage_abi",
        "ref_array_initializer_uses_recursive_clean_context",
        "new_array_result_marks_ref_inner_recursive_storage",
        "array_element_metadata_consumes_ref_inner_storage_abi",
        "class_field_ref_inner_storage_metadata_is_projected",
        "class_field_ref_return_marks_ref_inner_storage_abi",
        "vref_dynamic_ref_return_marks_ref_inner_storage_abi",
        "vref_dynamic_cref_return_marks_ref_inner_storage_abi",
        "array_scope_cleanup_lowering_consumes_recursive_abi",
        "function_array_signature_consumes_recursive_abi",
        "array_return_value_boundary_consumes_recursive_abi",
        "array_cleanup_consumes_recursive_element_abi",
        "array_cleanup_wrapper_consumes_recursive_element_abi",
        "dynamic_dispatch_array_param_marks_clean_callable_storage_abi",
        "array_callable_loop_context_preserves_clean_abi",
        "runtime_callable_scanner_resolved_param_type_fallback",
        "vref_callable_param_metadata_resolved_type_fallback",
        "call_param_type_helper_resolved_type_fallback",
        "call_site_expected_type_resolved_type_fallback",
        "method_dispatch_declared_type_resolved_type_fallback",
        "runtime_vref_target_scanner_resolved_member_type_fallback",
        "type_object_static_param_resolved_type_fallback",
        "type_object_constructor_param_resolved_type_fallback",
        "exception_clean_callable_static_binding_resolved_type_fallback",
        "function_param_entry_resolved_type_fallback",
        "vref_method_matching_resolved_type_fallback",
        "ref_variant_layout_consumes_recursive_abi",
        "tuple_variant_layout_consumes_recursive_abi",
        "callable_thunk_variant_member_selection_uses_hir_key",
        "callable_thunk_variant_return_consumes_recursive_abi",
        "callable_union_extract_consumes_member_recursive_abi",
        "union_variant_constructor_matches_recursive_storage",
        "union_runtime_callable_storage_detection_matches_variant_family",
        "codegen_value_boundary_uses_variant_family_helper",
        "mir_ownership_uses_variant_family_helper",
        "variant_family_core_helpers_use_shared_helper",
        "exception_scanner_clean_context_is_complete",
        "exception_finally_support_predicates_preserve_clean_iterator_context",
        "ref_literal_storage_abi_matches_recursive_model",
        "iterator_cleanup_payload_consumes_container_metadata",
        "variant_new_selected_member_infers_clean_callable_abi",
        "mir_tuple_child_metadata_uses_shared_helper",
        "mir_variant_member_metadata_uses_shared_helper",
        "mir_ref_array_child_metadata_uses_shared_helpers",
        "projected_child_ref_inner_metadata_is_applied",
        "projected_child_ref_inner_storage_metadata_is_applied",
        "projected_tuple_array_ref_inner_storage_metadata_is_applied",
        "dict_items_preserves_value_ref_inner_metadata",
        "codegen_tuple_child_metadata_uses_shared_helper",
        "codegen_variant_member_metadata_uses_shared_helper",
        "codegen_ref_array_child_metadata_uses_shared_helpers",
        "codegen_tuple_projection_metadata_uses_shared_helper",
        "legacy_exception_state_type_is_private_codegen_helper",
        "legacy_callable_layout_clean_false_uses_are_isolated",
        "codegen_variant_member_value_type_uses_shared_helper",
        "codegen_owned_cleanup_uses_metadata_helper",
        "codegen_set_element_type_uses_shared_helper",
        "codegen_dict_value_type_uses_shared_helper",
        "codegen_list_element_type_uses_shared_helper",
        "container_array_value_type_consumes_recursive_abi",
        "type_object_constructor_result_consumes_recursive_abi",
        "type_object_constructor_call_result_binds_recursive_abi",
        "type_object_constructor_callable_param_preserves_clean_abi",
        "type_object_constructor_ref_callable_param_preserves_clean_abi",
        "type_object_constructor_cref_callable_param_preserves_clean_abi",
        "type_object_constructor_tuple_callable_param_preserves_clean_abi",
        "type_object_constructor_list_callable_param_preserves_clean_abi",
        "type_object_constructor_dict_callable_param_preserves_clean_abi",
        "type_object_constructor_array_callable_param_preserves_clean_abi",
        "type_object_constructor_ref_array_callable_param_preserves_clean_abi",
        "type_object_constructor_cref_array_callable_param_preserves_clean_abi",
        "type_object_constructor_ref_container_callable_param_preserves_clean_abi",
        "type_object_constructor_cref_container_callable_param_preserves_clean_abi",
        "type_object_static_return_consumes_recursive_abi",
        "type_object_static_return_isinstance_narrowing_preserves_recursive_abi",
        "type_object_static_return_not_isinstance_narrowing_preserves_recursive_abi",
        "type_object_static_return_match_binding_preserves_recursive_abi",
        "type_object_static_callable_return_immediate_call_preserves_clean_abi",
        "type_object_static_ref_callable_return_immediate_call_preserves_clean_abi",
        "type_object_static_cref_callable_return_immediate_call_preserves_clean_abi",
        "type_object_static_tuple_callable_return_immediate_call_preserves_clean_abi",
        "type_object_static_ref_tuple_callable_return_immediate_call_preserves_clean_abi",
        "type_object_static_cref_tuple_callable_return_immediate_call_preserves_clean_abi",
        "type_object_static_array_callable_return_immediate_call_preserves_clean_abi",
        "type_object_static_ref_array_callable_return_immediate_call_preserves_clean_abi",
        "type_object_static_cref_array_callable_return_immediate_call_preserves_clean_abi",
        "type_object_static_container_callable_return_immediate_call_preserves_clean_abi",
        "type_object_static_ref_container_callable_return_immediate_call_preserves_clean_abi",
        "type_object_static_cref_container_callable_return_immediate_call_preserves_clean_abi",
        "vref_dynamic_return_isinstance_narrowing_preserves_recursive_abi",
        "vref_dynamic_return_not_isinstance_narrowing_preserves_recursive_abi",
        "vref_dynamic_return_match_binding_preserves_recursive_abi",
        "vref_dynamic_callable_return_immediate_call_preserves_clean_abi",
        "vref_dynamic_ref_callable_return_immediate_call_preserves_clean_abi",
        "vref_dynamic_cref_callable_return_immediate_call_preserves_clean_abi",
        "vref_dynamic_tuple_callable_return_immediate_call_preserves_clean_abi",
        "vref_dynamic_ref_tuple_callable_return_immediate_call_preserves_clean_abi",
        "vref_dynamic_cref_tuple_callable_return_immediate_call_preserves_clean_abi",
        "vref_dynamic_array_callable_return_immediate_call_preserves_clean_abi",
        "vref_dynamic_ref_array_callable_return_immediate_call_preserves_clean_abi",
        "vref_dynamic_cref_array_callable_return_immediate_call_preserves_clean_abi",
        "vref_dynamic_container_callable_return_immediate_call_preserves_clean_abi",
        "vref_dynamic_ref_container_callable_return_immediate_call_preserves_clean_abi",
        "vref_dynamic_cref_container_callable_return_immediate_call_preserves_clean_abi",
        "variant_method_return_isinstance_narrowing_preserves_recursive_abi",
        "variant_method_return_match_binding_preserves_recursive_abi",
        "variant_method_callable_return_immediate_call_preserves_clean_abi",
        "variant_method_ref_callable_return_immediate_call_preserves_clean_abi",
        "variant_method_cref_callable_return_immediate_call_preserves_clean_abi",
        "variant_method_tuple_callable_return_immediate_call_preserves_clean_abi",
        "variant_method_ref_tuple_callable_return_immediate_call_preserves_clean_abi",
        "variant_method_cref_tuple_callable_return_immediate_call_preserves_clean_abi",
        "variant_method_array_callable_return_immediate_call_preserves_clean_abi",
        "variant_method_ref_array_callable_return_immediate_call_preserves_clean_abi",
        "variant_method_cref_array_callable_return_immediate_call_preserves_clean_abi",
        "variant_method_container_callable_return_immediate_call_preserves_clean_abi",
        "variant_method_ref_container_callable_return_immediate_call_preserves_clean_abi",
        "variant_method_cref_container_callable_return_immediate_call_preserves_clean_abi",
        "variant_ref_member_consumes_recursive_pointee_abi",
        "function_variant_signature_consumes_recursive_abi",
        "function_union_signature_consumes_recursive_abi",
        "union_support_fast_path_matches_variant_family",
        "function_ref_variant_signature_consumes_recursive_inner_abi",
        "function_ref_signature_uses_recursive_inner_storage_abi",
        "vref_clean_wrapper_return_consumes_recursive_abi",
        "vref_extract_object_consumes_dest_recursive_ref_abi",
        "ptr_add_consumes_dest_recursive_ref_abi",
        "raw_alloc_consumes_dest_recursive_ref_abi",
        "global_variant_storage_consumes_recursive_abi",
        "global_array_storage_consumes_recursive_abi",
        "class_field_variant_storage_consumes_recursive_abi",
        "class_field_array_storage_consumes_recursive_abi",
        "inherited_class_field_offset_consumes_recursive_abi",
        "closure_variant_capture_consumes_recursive_abi",
        "closure_by_ref_variant_capture_consumes_recursive_ref_abi",
        "closure_variant_capture_copy_consumes_member_recursive_abi",
        "closure_variant_capture_release_consumes_member_recursive_abi",
        "variant_value_retain_consumes_member_recursive_abi",
        "container_value_retain_consumes_child_recursive_abi",
        "tuple_value_retain_consumes_child_recursive_abi",
        "return_copy_value_boundary_consumes_recursive_abi",
        "call_argument_value_boundary_consumes_recursive_abi",
        "invoke_argument_value_boundary_consumes_recursive_abi",
        "vref_dynamic_call_argument_consumes_recursive_abi",
        "vref_dynamic_call_return_consumes_recursive_abi",
        "type_object_dispatch_argument_consumes_recursive_abi",
        "object_lifecycle_constructor_argument_consumes_recursive_abi",
        "array_initializer_value_boundary_consumes_recursive_abi",
        "variant_new_member_value_boundary_consumes_recursive_abi",
        "store_source_value_boundary_consumes_recursive_abi",
        "store_target_value_boundary_consumes_recursive_abi",
        "container_cleanup_wrapper_consumes_recursive_abi",
        "variant_runtime_lifecycle_wrappers_consume_member_recursive_abi",
    ):
        if checks.get(field) is not True:
            return f"callable_storage_abi check did not pass: {field}"
    dynamic_check_failures = failing_strict_true_checks(checks)
    if dynamic_check_failures:
        return "callable_storage_abi dynamic check did not pass: " + ", ".join(
            dynamic_check_failures
        )
    shapes = summary.get("representative_shapes")
    if not isinstance(shapes, dict) or not shapes:
        return "callable_storage_abi summary JSON is missing object field: representative_shapes"
    shapes = cast(dict[str, object], shapes)
    if not all(isinstance(value, str) for value in shapes.values()):
        return "callable_storage_abi representative_shapes must map strings to strings"
    child_accessor_violations = summary.get("recursive_child_accessor_external_violations")
    if not isinstance(child_accessor_violations, list) or not all(
        isinstance(item, str) for item in cast(list[object], child_accessor_violations)
    ):
        return (
            "callable_storage_abi summary JSON is missing "
            "string array field: recursive_child_accessor_external_violations"
        )
    if child_accessor_violations:
        return (
            "callable_storage_abi summary JSON reports recursive child accessor external violations"
        )
    errors = summary.get("errors")
    if not isinstance(errors, list) or not all(
        isinstance(error, str) for error in cast(list[object], errors)
    ):
        return "callable_storage_abi summary JSON is missing array field: errors"
    if errors:
        return "callable_storage_abi summary JSON reports errors"
    return None
