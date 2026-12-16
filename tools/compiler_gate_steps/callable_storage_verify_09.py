"""Stage implementation for the compiler gate."""

from __future__ import annotations

import re
from collections.abc import Callable
from typing import Protocol

from cyc.mir.callable_storage_abi import CallableStorageAbi

__all__: list[str] = []


class _TupleRefBoundValue(Protocol):
    """Tuple probe value exposing recursive callable-storage ABI."""

    callable_storage_abi: CallableStorageAbi | None


class _ArrayBoundValue(Protocol):
    """Array probe value exposing its recursive callable-storage ABI."""

    callable_storage_abi: CallableStorageAbi | None


class _CallableStorageVerifyState(Protocol):
    """Explicit evidence contract consumed by the callable-storage summary phase."""

    mir_ref_deref_storage_scanner_consumes_recursive_abi: bool
    array_constructor_assignment_lowering_ok: bool
    array_scope_cleanup_lowering_ok: bool
    dynamic_dispatch_array_param_ok: bool
    array_callable_loop_context_preserves_clean_abi: bool
    runtime_callable_scanner_resolved_param_type_fallback: bool
    vref_callable_param_metadata_resolved_type_fallback: bool
    vref_dispatch_param_retain_consumes_clean_callable_storage_abi: bool
    call_param_type_helper_resolved_type_fallback: bool
    call_site_expected_type_resolved_type_fallback: bool
    vref_wrapper_symbol_uses_slot_identity_for_overloads: bool
    method_dispatch_declared_type_resolved_type_fallback: bool
    runtime_vref_target_scanner_resolved_member_type_fallback: bool
    type_object_static_param_resolved_type_fallback: bool
    type_object_constructor_param_resolved_type_fallback: bool
    exception_clean_callable_static_binding_resolved_type_fallback: bool
    function_param_entry_resolved_type_fallback: bool
    vref_method_matching_resolved_type_fallback: bool
    callable_type_helper_requires_explicit_clean_flag: bool
    generic_llvm_type_rejects_callable_fallback: bool
    legacy_exception_state_type_is_private_codegen_helper: bool
    legacy_callable_layout_clean_false_uses_are_isolated: bool
    callable_value_uses_clean_storage_metadata: bool
    type_object_dispatch_param_consumes_recursive_storage_abi: bool
    callable_cleanup_helpers_require_explicit_clean: bool
    tuple_child_storage_abi_precedes_legacy_fallback: bool
    legacy_signature_handles_variant_family_explicitly: bool
    legacy_signature_variant_precedes_generic_type_fallback: bool
    thunk_member_selection_uses_hir_key: bool
    union_runtime_callable_storage_ok: bool
    exception_finally_support_predicates_preserve_clean_iterator_context: bool
    projected_child_ref_inner_metadata_is_applied: bool
    projected_child_ref_inner_storage_metadata_is_applied: bool
    projected_tuple_array_ref_inner_storage_metadata_is_applied: bool
    dict_items_preserves_value_ref_inner_metadata: bool
    representative_shapes: dict[str, str]
    tuple_ref_bound_value: _TupleRefBoundValue
    array_bound_value: _ArrayBoundValue
    abis: dict[str, CallableStorageAbi | None]
    mir_lifetimes_source: str
    mir_expr_utils_source: str
    method_source: Callable[[str, str], str]
    function_array_signature_abis: list[str]
    seen_layout_variant_abis: list[str]
    exception_scanner_context_omissions: list[str]
    ref_literal_storage_abi_source_guard: bool
    ref_literal_storage_abi_matches_recursive_model: bool
    iterator_cleanup_payload_source_guard: bool
    iterator_cleanup_payload_consumes_container_metadata: bool
    variant_selected_member_source_guard: bool
    variant_selected_member_value_abis: list[str]
    checks: dict[str, bool]
    all_representative_abis_present: bool
    array_callable_layout: str
    array_lifecycle_abis: list[str]
    array_read_lowering_ok: bool
    array_iterator_layout_abis: list[str]
    array_iterator_layout: str
    emit_store_source: str
    clean_array_value_source: str
    array_iter_lowering_source: str
    ref_array_iterator_source_source: str
    array_iter_source_metadata_source: str
    callable_storage_match_source: str
    mir_functions_source: str
    mir_variables_source: str
    codegen_types_source: str
    mir_attr_vref_source: str
    array_return_boundary_ok: bool
    array_cleanup_ok: bool
    array_cleanup_wrapper_abis: list[str]
    callable_thunk_return_layout_member_abis: list[tuple[str | None, ...]]
    callable_thunk_return_member_value_abis: list[str]
    union_extract_abis: list[str | None]
    union_constructor_match_ok: bool
    variant_family_value_boundary_raw_checks: dict[str, bool]
    variant_family_mir_ownership_raw_checks: dict[str, bool]
    variant_family_core_helper_raw_checks: dict[str, bool]
    array_element_metadata_raw_checks: dict[str, bool]
    mir_list_dict_set_child_metadata_raw_checks: dict[str, bool]
    mir_literal_set_child_metadata_raw_shape_check: bool


def run(state: _CallableStorageVerifyState) -> object:
    """Execute the current gate stage.

    Args:
        state: Shared state across gate stages.

    Returns:
        Updated gate state.
    """
    _value_00 = state.mir_ref_deref_storage_scanner_consumes_recursive_abi
    _value_01 = state.array_constructor_assignment_lowering_ok
    _value_02 = state.array_scope_cleanup_lowering_ok
    _value_03 = state.dynamic_dispatch_array_param_ok
    _value_04 = state.array_callable_loop_context_preserves_clean_abi
    _value_05 = state.runtime_callable_scanner_resolved_param_type_fallback
    _value_06 = state.vref_callable_param_metadata_resolved_type_fallback
    _value_07 = state.vref_dispatch_param_retain_consumes_clean_callable_storage_abi
    _value_08 = state.call_param_type_helper_resolved_type_fallback
    _value_09 = state.call_site_expected_type_resolved_type_fallback
    _value_10 = state.vref_wrapper_symbol_uses_slot_identity_for_overloads
    _value_11 = state.method_dispatch_declared_type_resolved_type_fallback
    _value_12 = state.runtime_vref_target_scanner_resolved_member_type_fallback
    _value_13 = state.type_object_static_param_resolved_type_fallback
    _value_14 = state.type_object_constructor_param_resolved_type_fallback
    _value_15 = state.exception_clean_callable_static_binding_resolved_type_fallback
    _value_16 = state.function_param_entry_resolved_type_fallback
    _value_17 = state.vref_method_matching_resolved_type_fallback
    _value_18 = state.callable_type_helper_requires_explicit_clean_flag
    _value_19 = state.generic_llvm_type_rejects_callable_fallback
    _value_20 = state.legacy_exception_state_type_is_private_codegen_helper
    _value_21 = state.legacy_callable_layout_clean_false_uses_are_isolated
    _value_22 = state.callable_value_uses_clean_storage_metadata
    _value_23 = state.type_object_dispatch_param_consumes_recursive_storage_abi
    _value_24 = state.callable_cleanup_helpers_require_explicit_clean
    _value_25 = state.tuple_child_storage_abi_precedes_legacy_fallback
    _value_26 = state.legacy_signature_handles_variant_family_explicitly
    _value_27 = state.legacy_signature_variant_precedes_generic_type_fallback
    _value_28 = state.thunk_member_selection_uses_hir_key
    _value_29 = state.union_runtime_callable_storage_ok
    _value_30 = state.exception_finally_support_predicates_preserve_clean_iterator_context
    _value_31 = state.projected_child_ref_inner_metadata_is_applied
    _value_32 = state.projected_child_ref_inner_storage_metadata_is_applied
    _value_33 = state.projected_tuple_array_ref_inner_storage_metadata_is_applied
    _value_34 = state.dict_items_preserves_value_ref_inner_metadata
    dict_dict_desc = "fields(__values=ref(fields(__values=ref(callable(clean)))))"
    variant_desc = "variant(tuple(callable(clean)), fields(__data=ref(callable(clean))))"
    _entry_00 = (
        state.representative_shapes.get("dict_dict") == dict_dict_desc
        and state.abis["dict_dict"] is not None
        and state.abis["dict_dict"].field("__values") is not None
    )
    _entry_01 = state.representative_shapes.get("cref_dict_dict") == f"ref({dict_dict_desc})"
    tuple_ref_abi = state.tuple_ref_bound_value.callable_storage_abi
    tuple_ref_elem0 = (
        tuple_ref_abi.child_at("tuple", 0) if tuple_ref_abi is not None else None
    )
    _entry_02 = (
        tuple_ref_abi is not None
        and tuple_ref_elem0 is not None
        and tuple_ref_elem0.describe() == "ref(callable(clean))"
        and tuple_ref_abi.child_at("tuple", 1) is None
    )
    _entry_03 = state.array_bound_value.callable_storage_abi is state.abis["array_callable"]
    source_without_comments = re.sub(r"(?m)#.*$", "", state.mir_lifetimes_source)
    source_without_comments = re.sub(r"\s+", " ", source_without_comments)
    _entry_04 = all(
        f"self._mark_ref_inner_clean_callable_storage_abi( {name}, expr.resolved_type )"
        in source_without_comments
        for name in ("var", "result")
    )
    _entry_05 = (
        "array_var.ref_inner_callable_storage_abi" in state.mir_expr_utils_source
        and "self._ref_inner_callable_storage_abi(" in state.mir_expr_utils_source
    )
    _entry_06 = (
        "metadata = callable_storage_metadata_for_abi(field_storage_abi)"
        in state.method_source(
            state.mir_expr_utils_source,
            "_apply_class_field_callable_storage_metadata",
        )
        and (
            "self._apply_projected_callable_storage_metadata("
            in state.method_source(
                state.mir_expr_utils_source,
                "_apply_class_field_callable_storage_metadata",
            )
            or "host._apply_projected_callable_storage_metadata("
            in state.method_source(
                state.mir_expr_utils_source,
                "_apply_class_field_callable_storage_metadata",
            )
        )
    )
    _entry_07 = state.function_array_signature_abis.count("array(tuple(callable(clean)))") >= 2
    _entry_08 = variant_desc in state.seen_layout_variant_abis
    _entry_09 = not state.exception_scanner_context_omissions
    _entry_10 = (
        state.ref_literal_storage_abi_source_guard
        and state.ref_literal_storage_abi_matches_recursive_model
    )
    _entry_11 = (
        state.iterator_cleanup_payload_source_guard
        and state.iterator_cleanup_payload_consumes_container_metadata
    )
    _entry_12 = (
        state.variant_selected_member_source_guard
        and "callable(clean)" in state.variant_selected_member_value_abis
    )
    list_tuple_abi = state.abis["list_tuple"]
    set_tuple_abi = state.abis["set_tuple"]
    ref_tuple_abi = state.abis["ref_tuple"]
    user_box_abi = state.abis["user_box"]
    self_ref_node_abi = state.abis["self_ref_node"]
    representative_fields_ok = (
        list_tuple_abi is not None
        and (list_data := list_tuple_abi.field("__data")) is not None
        and list_data.describe() == "ref(tuple(tuple(callable(clean))))"
        and set_tuple_abi is not None
        and (set_elems := set_tuple_abi.field("__elems")) is not None
        and set_elems.describe() == "ref(tuple(tuple(callable(clean))))"
        and ref_tuple_abi is not None
        and (ref_inner := ref_tuple_abi.child("ref")) is not None
        and ref_inner.describe() == "tuple(callable(clean))"
        and user_box_abi is not None
        and user_box_abi.describe() == "fields(callback=callable(clean))"
        and self_ref_node_abi is not None
        and self_ref_node_abi.describe() == "fields(callback=callable(clean))"
    )
    match_storage_source = state.method_source(
        state.mir_functions_source, "_expr_matches_clean_callable_storage"
    )
    state.checks.update(
        {
            "recursive_model_present": state.all_representative_abis_present,
            "deep_shape_exceeds_fixed_depth_adapter": state.abis["deep"] is not None
            and state.abis["deep"].legacy_field_depth() >= 6
            and (
                state.representative_shapes.get("deep")
                == "fields(__values=ref(tuple(fields(__values=ref(tuple(tuple(tuple(callable(clean)))))))))"
            ),
            "nested_dict_shape_stays_recursive_without_fixed_projection": _entry_00,
            "cref_nested_dict_shape_preserves_recursive_inner_storage_abi": _entry_01,
            "ref_deref_storage_scanner_consumes_recursive_abi": _value_00,
            "representative_projection_fields": representative_fields_ok,
            "tuple_ref_inner_metadata_binding_preserves_recursive_abi": _entry_02,
            "variant_model_retains_clean_children": (
                state.representative_shapes.get("variant") == variant_desc
            ),
            "array_layout_consumes_recursive_element_abi": state.representative_shapes.get(
                "array_callable"
            )
            == "array(callable(clean))"
            and "i64 (i8*, i64)*" in state.array_callable_layout,
            "array_storage_value_binding_preserves_recursive_abi": _entry_03,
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
            and ("return self._retain_array_for_value_boundary(" in state.emit_store_source),
            "array_ref_deref_iterator_uses_ref_inner_storage_abi": (
                "self._expr_is_clean_ref_callable_storage_deref(expr, expected.kind)"
                in match_storage_source
                and "self._expr_matches_clean_callable_storage(" in state.clean_array_value_source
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
            and ("source.ref_inner_callable_storage_abi" in state.array_iter_source_metadata_source)
            and (
                "isinstance(source_type, (HirRefType, HirCrefType))"
                in state.array_iter_source_metadata_source
            ),
            "callable_storage_matcher_accepts_clean_return_calls": all(
                token in state.callable_storage_match_source
                for token in (
                    "self._vref_dynamic_call_can_use_clean_abi(expr)",
                    "expr.resolved_type",
                    "self._function_returns_clean_callable_storage_value(target)",
                    "target_abi.describe() == expected.describe()",
                )
            )
            and "self._call_returns_clean_callable_storage_matching(expr, expected)"
            in match_storage_source
            and all(
                "self._expr_matches_clean_callable_storage("
                in state.method_source(state.mir_functions_source, helper_name)
                for helper_name in (
                    "_expr_is_clean_callable_tuple_value",
                    "_expr_is_clean_callable_list_value",
                    "_expr_is_clean_callable_dict_value",
                    "_expr_is_clean_callable_array_value",
                )
            ),
            "array_constructor_and_assignment_lowering_consumes_recursive_abi": _value_01,
            "local_var_decl_initializes_recursive_storage_abi": (
                "declared_storage_abi ="
                in state.method_source(state.mir_variables_source, "_lower_var_decl")
            )
            and (
                "self._callable_storage_abi_for_clean_signature("
                in state.method_source(state.mir_variables_source, "_lower_var_decl")
            )
            and "storage_type" in state.method_source(state.mir_variables_source, "_lower_var_decl")
            and "self._apply_projected_callable_storage_metadata("
            in state.method_source(state.mir_variables_source, "_lower_var_decl")
            and (
                '"callable_storage_abi": declared_storage_abi'
                in state.method_source(state.mir_variables_source, "_lower_var_decl")
            ),
            "mir_var_layout_consumes_recursive_storage_abi": "variable.callable_storage_abi"
            in state.method_source(state.codegen_types_source, "_llvm_type_for_mir_var")
            and "callable_storage_abi is not None"
            in state.method_source(state.codegen_types_source, "_llvm_type_for_mir_var")
            and "not isinstance("
            in state.method_source(state.codegen_types_source, "_llvm_type_for_mir_var")
            and (
                "return self._llvm_type_for_callable_storage_abi("
                in state.method_source(state.codegen_types_source, "_llvm_type_for_mir_var")
            ),
            "ref_array_initializer_uses_recursive_clean_context": (
                "self._type_can_use_clean_callable_storage_context(decl_type)"
                in state.method_source(state.mir_variables_source, "_lower_var_decl")
                or "declared_storage_abi = self._callable_storage_abi_for_clean_signature("
                in state.method_source(state.mir_variables_source, "_lower_var_decl")
            )
            and "allow_clean_elem =" in state.mir_lifetimes_source
            and "self._type_can_use_clean_callable_storage_context(" in state.mir_lifetimes_source
            and "target_type.inner" in state.mir_lifetimes_source
            and ("allow_clean_callable=allow_clean_elem" in state.mir_lifetimes_source),
            "new_array_result_marks_ref_inner_recursive_storage": _entry_04,
            "array_element_metadata_consumes_ref_inner_storage_abi": _entry_05,
            "class_field_ref_inner_storage_metadata_is_projected": _entry_06,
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
            in state.method_source(state.mir_attr_vref_source, "_lower_vref_method_call"),
            "vref_dynamic_cref_return_marks_ref_inner_storage_abi": (
                "self._mark_ref_inner_clean_callable_storage_abi(result, result_type)"
            )
            in state.method_source(state.mir_attr_vref_source, "_lower_vref_method_call")
            and "isinstance(ref_type, (HirRefType, HirCrefType, HirPtrType))"
            in state.method_source(
                state.mir_expr_utils_source,
                "_mark_ref_inner_clean_callable_storage_abi",
            ),
            "array_scope_cleanup_lowering_consumes_recursive_abi": _value_02,
            "function_array_signature_consumes_recursive_abi": _entry_07,
            "array_return_value_boundary_consumes_recursive_abi": state.array_return_boundary_ok,
            "array_cleanup_consumes_recursive_element_abi": state.array_cleanup_ok,
            "array_cleanup_wrapper_consumes_recursive_element_abi": "tuple(callable(clean))"
            in state.array_cleanup_wrapper_abis,
            "dynamic_dispatch_array_param_marks_clean_callable_storage_abi": _value_03,
            "array_callable_loop_context_preserves_clean_abi": _value_04,
            "runtime_callable_scanner_resolved_param_type_fallback": _value_05,
            "vref_callable_param_metadata_resolved_type_fallback": _value_06,
            "vref_dispatch_param_retain_consumes_clean_callable_storage_abi": _value_07,
            "call_param_type_helper_resolved_type_fallback": _value_08,
            "call_site_expected_type_resolved_type_fallback": _value_09,
            "vref_wrapper_symbol_uses_slot_identity_for_overloads": _value_10,
            "method_dispatch_declared_type_resolved_type_fallback": _value_11,
            "runtime_vref_target_scanner_resolved_member_type_fallback": _value_12,
            "type_object_static_param_resolved_type_fallback": _value_13,
            "type_object_constructor_param_resolved_type_fallback": _value_14,
            "exception_clean_callable_static_binding_resolved_type_fallback": _value_15,
            "function_param_entry_resolved_type_fallback": _value_16,
            "vref_method_matching_resolved_type_fallback": _value_17,
            "callable_type_helper_requires_explicit_clean_flag": _value_18,
            "generic_llvm_type_rejects_callable_fallback": _value_19,
            "legacy_exception_state_type_is_private_codegen_helper": _value_20,
            "legacy_callable_layout_clean_false_uses_are_isolated": _value_21,
            "callable_value_uses_clean_storage_metadata": _value_22,
            "type_object_dispatch_param_consumes_recursive_storage_abi": _value_23,
            "callable_cleanup_helpers_require_explicit_clean": _value_24,
            "tuple_child_storage_abi_precedes_legacy_fallback": _value_25,
            "legacy_signature_handles_variant_family_explicitly": _value_26,
            "legacy_signature_variant_precedes_generic_type_fallback": _value_27,
            "ref_variant_layout_consumes_recursive_abi": _entry_08,
            "tuple_variant_layout_consumes_recursive_abi": state.seen_layout_variant_abis.count(
                variant_desc
            )
            >= 2,
            "callable_thunk_variant_member_selection_uses_hir_key": _value_28,
            "callable_thunk_variant_return_consumes_recursive_abi": (
                "tuple(callable(clean))",
                "fields(__data=ref(callable(clean)))",
            )
            in state.callable_thunk_return_layout_member_abis
            and "tuple(callable(clean))" in state.callable_thunk_return_member_value_abis,
            "callable_union_extract_consumes_member_recursive_abi": "tuple(callable(clean))"
            in state.union_extract_abis,
            "union_variant_constructor_matches_recursive_storage": state.union_constructor_match_ok,
            "union_runtime_callable_storage_detection_matches_variant_family": _value_29,
            "codegen_value_boundary_uses_variant_family_helper": not any(
                state.variant_family_value_boundary_raw_checks.values()
            ),
            "mir_ownership_uses_variant_family_helper": not any(
                state.variant_family_mir_ownership_raw_checks.values()
            ),
            "variant_family_core_helpers_use_shared_helper": not any(
                state.variant_family_core_helper_raw_checks.values()
            ),
            "exception_scanner_clean_context_is_complete": _entry_09,
            "exception_finally_support_predicates_preserve_clean_iterator_context": _value_30,
            "ref_literal_storage_abi_matches_recursive_model": _entry_10,
            "iterator_cleanup_payload_consumes_container_metadata": _entry_11,
            "variant_new_selected_member_infers_clean_callable_abi": _entry_12,
            "array_element_metadata_uses_shared_helper": not any(
                state.array_element_metadata_raw_checks.values()
            ),
            "mir_list_dict_set_child_metadata_uses_shared_helpers": not any(
                state.mir_list_dict_set_child_metadata_raw_checks.values()
            )
            and (not state.mir_literal_set_child_metadata_raw_shape_check),
            "projected_child_ref_inner_metadata_is_applied": _value_31,
            "projected_child_ref_inner_storage_metadata_is_applied": _value_32,
            "projected_tuple_array_ref_inner_storage_metadata_is_applied": _value_33,
            "dict_items_preserves_value_ref_inner_metadata": _value_34,
        }
    )
