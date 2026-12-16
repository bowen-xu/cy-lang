"""Stage implementation for the compiler gate."""

from __future__ import annotations

from typing import Protocol

__all__: list[str] = []


class _CallableStorageVerifyState(Protocol):
    """Explicit evidence contract for the callable-storage continuation checks."""

    recursive_child_accessor_is_centralized: bool
    recursive_child_accessor_external_indexing_removed: bool
    mir_tuple_child_metadata_uses_shared_helper: bool
    mir_variant_member_metadata_uses_shared_helper: bool
    mir_ref_array_child_metadata_uses_shared_helpers: bool
    codegen_tuple_child_metadata_uses_shared_helper: bool
    codegen_variant_member_metadata_uses_shared_helper: bool
    codegen_ref_array_child_metadata_uses_shared_helpers: bool
    codegen_variant_member_value_type_uses_shared_helper: bool
    codegen_owned_cleanup_uses_metadata_helper: bool
    codegen_set_element_type_uses_shared_helper: bool
    codegen_dict_value_type_uses_shared_helper: bool
    codegen_list_element_type_uses_shared_helper: bool
    plain_dict_view_and_iterator_support_fast_path: bool
    function_ref_signature_uses_recursive_inner_storage_abi: bool
    checks: dict[str, bool]
    union_support_fast_path_ok: bool
    codegen_callable_storage_meta_text: str
    tuple_projection_direct_patterns: list[str]
    type_object_constructor_result_bindings: list[tuple[str, str]]

    codegen_array_element_metadata_raw_checks: dict[str, bool]
    codegen_set_element_metadata_raw_checks: dict[str, bool]
    codegen_list_dict_child_metadata_raw_checks: dict[str, bool]

    type_object_static_cref_tuple_callable_return_immediate_call_ir_checks: dict[str, bool]
    type_object_static_cref_array_callable_return_immediate_call_ir_checks: dict[str, bool]
    type_object_static_ref_container_callable_return_immediate_call_ir_checks: dict[str, bool]
    type_object_static_cref_container_callable_return_immediate_call_ir_checks: dict[str, bool]
    type_object_constructor_callable_param_ir_checks: dict[str, bool]
    type_object_constructor_ref_callable_param_ir_checks: dict[str, bool]
    type_object_constructor_cref_callable_param_ir_checks: dict[str, bool]
    type_object_constructor_tuple_callable_param_ir_checks: dict[str, bool]
    type_object_constructor_list_callable_param_ir_checks: dict[str, bool]
    type_object_constructor_dict_callable_param_ir_checks: dict[str, bool]
    type_object_constructor_array_callable_param_ir_checks: dict[str, bool]
    type_object_constructor_ref_array_callable_param_ir_checks: dict[str, bool]
    type_object_constructor_cref_array_callable_param_ir_checks: dict[str, bool]
    type_object_constructor_ref_container_callable_param_ir_checks: dict[str, bool]
    type_object_constructor_cref_container_callable_param_ir_checks: dict[str, bool]
    type_object_static_return_isinstance_ir_checks: dict[str, bool]
    type_object_static_return_not_isinstance_ir_checks: dict[str, bool]
    type_object_static_return_match_binding_ir_checks: dict[str, bool]
    type_object_static_callable_return_immediate_call_ir_checks: dict[str, bool]
    type_object_static_ref_callable_return_immediate_call_ir_checks: dict[str, bool]
    type_object_static_cref_callable_return_immediate_call_ir_checks: dict[str, bool]
    type_object_static_tuple_callable_return_immediate_call_ir_checks: dict[str, bool]
    type_object_static_ref_tuple_callable_return_immediate_call_ir_checks: dict[str, bool]
    type_object_static_array_callable_return_immediate_call_ir_checks: dict[str, bool]
    type_object_static_ref_array_callable_return_immediate_call_ir_checks: dict[str, bool]
    type_object_static_container_callable_return_immediate_call_ir_checks: dict[str, bool]
    vref_dynamic_return_isinstance_ir_checks: dict[str, bool]
    vref_dynamic_return_not_isinstance_ir_checks: dict[str, bool]
    vref_dynamic_return_match_binding_ir_checks: dict[str, bool]
    vref_dynamic_callable_return_immediate_call_ir_checks: dict[str, bool]
    vref_dynamic_ref_callable_return_immediate_call_ir_checks: dict[str, bool]
    vref_dynamic_cref_callable_return_immediate_call_ir_checks: dict[str, bool]
    vref_dynamic_tuple_callable_return_immediate_call_ir_checks: dict[str, bool]
    vref_dynamic_ref_tuple_callable_return_immediate_call_ir_checks: dict[str, bool]
    vref_dynamic_cref_tuple_callable_return_immediate_call_ir_checks: dict[str, bool]
    vref_dynamic_array_callable_return_immediate_call_ir_checks: dict[str, bool]
    vref_dynamic_ref_array_callable_return_immediate_call_ir_checks: dict[str, bool]
    vref_dynamic_cref_array_callable_return_immediate_call_ir_checks: dict[str, bool]
    vref_dynamic_container_callable_return_immediate_call_ir_checks: dict[str, bool]
    vref_dynamic_ref_container_callable_return_immediate_call_ir_checks: dict[str, bool]
    vref_dynamic_cref_container_callable_return_immediate_call_ir_checks: dict[str, bool]
    variant_method_return_isinstance_ir_checks: dict[str, bool]
    variant_method_return_match_binding_ir_checks: dict[str, bool]
    variant_method_callable_return_immediate_call_ir_checks: dict[str, bool]
    variant_method_ref_callable_return_immediate_call_ir_checks: dict[str, bool]
    variant_method_cref_callable_return_immediate_call_ir_checks: dict[str, bool]
    variant_method_tuple_callable_return_immediate_call_ir_checks: dict[str, bool]
    variant_method_ref_tuple_callable_return_immediate_call_ir_checks: dict[str, bool]
    variant_method_cref_tuple_callable_return_immediate_call_ir_checks: dict[str, bool]
    variant_method_array_callable_return_immediate_call_ir_checks: dict[str, bool]
    variant_method_ref_array_callable_return_immediate_call_ir_checks: dict[str, bool]
    variant_method_cref_array_callable_return_immediate_call_ir_checks: dict[str, bool]
    variant_method_container_callable_return_immediate_call_ir_checks: dict[str, bool]
    variant_method_ref_container_callable_return_immediate_call_ir_checks: dict[str, bool]
    variant_method_cref_container_callable_return_immediate_call_ir_checks: dict[str, bool]

    container_array_value_type_abis: list[object]
    constructor_result_variant_abis: list[object]
    type_object_static_return_variant_abis: list[object]
    variant_ref_member_variant_abis: list[object]
    function_variant_signature_abis: list[object]
    function_union_signature_abis: list[object]
    function_ref_variant_signature_abis: list[object]
    vref_wrapper_variant_abis: list[object]
    vref_extract_variant_abis: list[object]
    ptr_add_variant_abis: list[object]
    raw_alloc_variant_abis: list[object]
    global_variant_abis: list[object]
    class_field_variant_abis: list[object]
    inherited_field_offset_variant_abis: list[object]
    closure_variant_abis: list[object]
    closure_by_ref_variant_abis: list[object]
    global_array_abis: list[object]
    class_field_array_abis: list[object]
    closure_copy_member_abis: list[object]
    closure_release_member_abis: list[object]
    variant_value_retain_member_abis: list[object]


def run(state: _CallableStorageVerifyState) -> object:
    """Execute the current gate stage.

    Args:
        state: Shared state across gate stages.

    Returns:
        Updated gate state.
    """
    _value_00 = state.recursive_child_accessor_is_centralized
    _value_01 = state.recursive_child_accessor_external_indexing_removed
    _value_02 = state.mir_tuple_child_metadata_uses_shared_helper
    _value_03 = state.mir_variant_member_metadata_uses_shared_helper
    _value_04 = state.mir_ref_array_child_metadata_uses_shared_helpers
    _value_05 = state.codegen_tuple_child_metadata_uses_shared_helper
    _value_06 = state.codegen_variant_member_metadata_uses_shared_helper
    _value_07 = state.codegen_ref_array_child_metadata_uses_shared_helpers
    _value_08 = state.codegen_variant_member_value_type_uses_shared_helper
    _value_09 = state.codegen_owned_cleanup_uses_metadata_helper
    _value_10 = state.codegen_set_element_type_uses_shared_helper
    _value_11 = state.codegen_dict_value_type_uses_shared_helper
    _value_12 = state.codegen_list_element_type_uses_shared_helper
    _value_13 = state.plain_dict_view_and_iterator_support_fast_path
    _value_14 = state.function_ref_signature_uses_recursive_inner_storage_abi
    _entry_00 = state.container_array_value_type_abis.count("array(tuple(callable(clean)))") >= 1
    _entry_01 = (
        "variant(tuple(callable(clean)), fields(__data=ref(callable(clean))))"
        in state.constructor_result_variant_abis
    )
    _entry_02 = (
        "variant(tuple(callable(clean)), fields(__data=ref(callable(clean))))"
        in state.type_object_static_return_variant_abis
    )
    _entry_03 = all(
        state.type_object_static_cref_tuple_callable_return_immediate_call_ir_checks.values()
    )
    _entry_04 = all(
        state.type_object_static_cref_array_callable_return_immediate_call_ir_checks.values()
    )
    _entry_05 = all(
        state.type_object_static_ref_container_callable_return_immediate_call_ir_checks.values()
    )
    _entry_06 = all(
        state.type_object_static_cref_container_callable_return_immediate_call_ir_checks.values()
    )
    _entry_07 = all(
        state.variant_method_cref_container_callable_return_immediate_call_ir_checks.values()
    )
    _entry_08 = (
        "variant(tuple(tuple(callable(clean))), none)" in state.variant_ref_member_variant_abis
    )
    _entry_09 = (
        state.function_variant_signature_abis.count(
            "variant(tuple(callable(clean)), fields(__data=ref(callable(clean))))"
        )
        >= 2
    )
    _entry_10 = (
        state.function_union_signature_abis.count(
            "variant(tuple(callable(clean)), fields(__data=ref(callable(clean))))"
        )
        >= 2
    )
    _entry_11 = (
        state.function_ref_variant_signature_abis.count(
            "variant(tuple(callable(clean)), fields(__data=ref(callable(clean))))"
        )
        >= 2
    )
    _entry_12 = (
        "variant(tuple(callable(clean)), fields(__data=ref(callable(clean))))" in state.vref_wrapper_variant_abis
    )
    _entry_13 = (
        "variant(tuple(callable(clean)), fields(__data=ref(callable(clean))))" in state.vref_extract_variant_abis
    )
    _entry_14 = (
        "variant(tuple(callable(clean)), fields(__data=ref(callable(clean))))" in state.ptr_add_variant_abis
    )
    _entry_15 = (
        "variant(tuple(callable(clean)), fields(__data=ref(callable(clean))))" in state.raw_alloc_variant_abis
    )
    _entry_16 = (
        "variant(tuple(callable(clean)), fields(__data=ref(callable(clean))))" in state.global_variant_abis
    )
    _entry_17 = (
        "variant(tuple(callable(clean)), fields(__data=ref(callable(clean))))" in state.class_field_variant_abis
    )
    _entry_18 = (
        "variant(tuple(callable(clean)), fields(__data=ref(callable(clean))))"
        in state.inherited_field_offset_variant_abis
    )
    _entry_19 = (
        "variant(tuple(callable(clean)), fields(__data=ref(callable(clean))))" in state.closure_variant_abis
    )
    _entry_20 = (
        "variant(tuple(callable(clean)), fields(__data=ref(callable(clean))))"
        in state.closure_by_ref_variant_abis
    )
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
            "recursive_child_accessor_is_centralized": _value_00,
            "recursive_child_accessor_external_indexing_removed": _value_01,
            "mir_tuple_child_metadata_uses_shared_helper": _value_02,
            "mir_variant_member_metadata_uses_shared_helper": _value_03,
            "mir_ref_array_child_metadata_uses_shared_helpers": _value_04,
            "codegen_tuple_child_metadata_uses_shared_helper": _value_05,
            "codegen_variant_member_metadata_uses_shared_helper": _value_06,
            "codegen_ref_array_child_metadata_uses_shared_helpers": _value_07,
            "codegen_variant_member_value_type_uses_shared_helper": _value_08,
            "codegen_owned_cleanup_uses_metadata_helper": _value_09,
            "codegen_set_element_type_uses_shared_helper": _value_10,
            "codegen_dict_value_type_uses_shared_helper": _value_11,
            "codegen_list_element_type_uses_shared_helper": _value_12,
            "container_array_value_type_consumes_recursive_abi": _entry_00,
            "codegen_tuple_projection_metadata_uses_shared_helper": not any(
                pattern in state.codegen_callable_storage_meta_text
                for pattern in state.tuple_projection_direct_patterns
            ),
            "type_object_constructor_result_consumes_recursive_abi": _entry_01,
            "type_object_constructor_call_result_binds_recursive_abi": any(
                (
                    storage_abi == "variant(tuple(callable(clean)), fields(__data=ref(callable(clean))))"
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
            "type_object_static_return_consumes_recursive_abi": _entry_02,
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
            "type_object_static_cref_tuple_callable_return_immediate_call_preserves_clean_abi": (
                _entry_03
            ),
            "type_object_static_array_callable_return_immediate_call_preserves_clean_abi": all(
                state.type_object_static_array_callable_return_immediate_call_ir_checks.values()
            ),
            "type_object_static_ref_array_callable_return_immediate_call_preserves_clean_abi": all(
                state.type_object_static_ref_array_callable_return_immediate_call_ir_checks.values()
            ),
            "type_object_static_cref_array_callable_return_immediate_call_preserves_clean_abi": (
                _entry_04
            ),
            "type_object_static_container_callable_return_immediate_call_preserves_clean_abi": all(
                state.type_object_static_container_callable_return_immediate_call_ir_checks.values()
            ),
            "type_object_static_ref_container_callable_return_immediate_call_preserves_clean_abi": (
                _entry_05
            ),
            "type_object_static_cref_container_callable_return_"
            + "immediate_call_preserves_clean_abi": (_entry_06),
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
            "variant_method_cref_container_callable_return_immediate_call_preserves_clean_abi": (
                _entry_07
            ),
            "variant_ref_member_consumes_recursive_pointee_abi": _entry_08,
            "function_variant_signature_consumes_recursive_abi": _entry_09,
            "function_union_signature_consumes_recursive_abi": _entry_10,
            "union_support_fast_path_matches_variant_family": state.union_support_fast_path_ok,
            "plain_dict_view_and_iterator_support_fast_path": _value_13,
            "function_ref_variant_signature_consumes_recursive_inner_abi": _entry_11,
            "function_ref_signature_uses_recursive_inner_storage_abi": _value_14,
            "vref_clean_wrapper_return_consumes_recursive_abi": _entry_12,
            "vref_extract_object_consumes_dest_recursive_ref_abi": _entry_13,
            "ptr_add_consumes_dest_recursive_ref_abi": _entry_14,
            "raw_alloc_consumes_dest_recursive_ref_abi": _entry_15,
            "global_variant_storage_consumes_recursive_abi": _entry_16,
            "global_array_storage_consumes_recursive_abi": "array(tuple(callable(clean)))"
            in state.global_array_abis,
            "class_field_variant_storage_consumes_recursive_abi": _entry_17,
            "class_field_array_storage_consumes_recursive_abi": "array(tuple(callable(clean)))"
            in state.class_field_array_abis,
            "inherited_class_field_offset_consumes_recursive_abi": _entry_18,
            "closure_variant_capture_consumes_recursive_abi": _entry_19,
            "closure_by_ref_variant_capture_consumes_recursive_ref_abi": _entry_20,
            "closure_variant_capture_copy_consumes_member_recursive_abi": (
                "tuple(callable(clean))",
                "fields(__data=ref(callable(clean)))",
            )
            in state.closure_copy_member_abis,
            "closure_variant_capture_release_consumes_member_recursive_abi": (
                "tuple(callable(clean))",
                "fields(__data=ref(callable(clean)))",
            )
            in state.closure_release_member_abis,
            "variant_value_retain_consumes_member_recursive_abi": (
                "tuple(callable(clean))",
                "fields(__data=ref(callable(clean)))",
            )
            in state.variant_value_retain_member_abis,
        }
    )
