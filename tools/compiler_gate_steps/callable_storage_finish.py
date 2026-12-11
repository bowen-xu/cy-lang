"""Stage implementation for a compiler gate."""

from __future__ import annotations

from typing import Protocol

__all__: list[str] = []


class _CallableStorageFinishState(Protocol):
    """Declare check-result capabilities for the callable-storage finish stage."""

    checks: dict[str, bool]
    errors: list[str]
    representative_shapes: dict[str, str]
    exception_scanner_context_omissions: list[str]
    recursive_child_accessor_external_violations: list[str]

    type_object_static_return_isinstance_ir_checks: dict[str, bool]
    type_object_static_return_not_isinstance_ir_checks: dict[str, bool]
    type_object_static_return_match_binding_ir_checks: dict[str, bool]
    type_object_static_callable_return_immediate_call_ir_checks: dict[str, bool]
    type_object_static_ref_callable_return_immediate_call_ir_checks: dict[str, bool]
    type_object_static_cref_callable_return_immediate_call_ir_checks: dict[str, bool]
    type_object_static_tuple_callable_return_immediate_call_ir_checks: dict[str, bool]
    type_object_static_ref_tuple_callable_return_immediate_call_ir_checks: dict[str, bool]
    type_object_static_cref_tuple_callable_return_immediate_call_ir_checks: dict[str, bool]
    type_object_static_array_callable_return_immediate_call_ir_checks: dict[str, bool]
    type_object_static_ref_array_callable_return_immediate_call_ir_checks: dict[str, bool]
    type_object_static_cref_array_callable_return_immediate_call_ir_checks: dict[str, bool]
    type_object_static_container_callable_return_immediate_call_ir_checks: dict[str, bool]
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


def run(state: _CallableStorageFinishState) -> object:
    """Execute the current gate stage.

    Args:
        state: Shared state for the gate stage.

    Returns:
        Updated gate state.
    """
    _check_00 = state.type_object_static_return_isinstance_ir_checks
    _check_01 = state.type_object_static_return_not_isinstance_ir_checks
    _check_02 = state.type_object_static_return_match_binding_ir_checks
    _check_03 = state.type_object_static_callable_return_immediate_call_ir_checks
    _check_04 = state.type_object_static_ref_callable_return_immediate_call_ir_checks
    _check_05 = state.type_object_static_cref_callable_return_immediate_call_ir_checks
    _check_06 = state.type_object_static_tuple_callable_return_immediate_call_ir_checks
    _check_07 = state.type_object_static_ref_tuple_callable_return_immediate_call_ir_checks
    _check_08 = state.type_object_static_cref_tuple_callable_return_immediate_call_ir_checks
    _check_09 = state.type_object_static_array_callable_return_immediate_call_ir_checks
    _check_10 = state.type_object_static_ref_array_callable_return_immediate_call_ir_checks
    _check_11 = state.type_object_static_cref_array_callable_return_immediate_call_ir_checks
    _check_12 = state.type_object_static_container_callable_return_immediate_call_ir_checks
    _check_13 = state.type_object_static_ref_container_callable_return_immediate_call_ir_checks
    _check_14 = state.type_object_static_cref_container_callable_return_immediate_call_ir_checks
    _check_15 = state.type_object_constructor_callable_param_ir_checks
    _check_16 = state.type_object_constructor_ref_callable_param_ir_checks
    _check_17 = state.type_object_constructor_cref_callable_param_ir_checks
    _check_18 = state.type_object_constructor_tuple_callable_param_ir_checks
    _check_19 = state.type_object_constructor_list_callable_param_ir_checks
    _check_20 = state.type_object_constructor_dict_callable_param_ir_checks
    _check_21 = state.type_object_constructor_array_callable_param_ir_checks
    _check_22 = state.type_object_constructor_ref_array_callable_param_ir_checks
    _check_23 = state.type_object_constructor_cref_array_callable_param_ir_checks
    _check_24 = state.type_object_constructor_ref_container_callable_param_ir_checks
    _check_25 = state.type_object_constructor_cref_container_callable_param_ir_checks
    _check_26 = state.vref_dynamic_return_isinstance_ir_checks
    _check_27 = state.vref_dynamic_return_not_isinstance_ir_checks
    _check_28 = state.vref_dynamic_callable_return_immediate_call_ir_checks
    _check_29 = state.vref_dynamic_ref_callable_return_immediate_call_ir_checks
    _check_30 = state.vref_dynamic_cref_callable_return_immediate_call_ir_checks
    _check_31 = state.vref_dynamic_tuple_callable_return_immediate_call_ir_checks
    _check_32 = state.vref_dynamic_ref_tuple_callable_return_immediate_call_ir_checks
    _check_33 = state.vref_dynamic_cref_tuple_callable_return_immediate_call_ir_checks
    _check_34 = state.vref_dynamic_array_callable_return_immediate_call_ir_checks
    _check_35 = state.vref_dynamic_ref_array_callable_return_immediate_call_ir_checks
    _check_36 = state.vref_dynamic_cref_array_callable_return_immediate_call_ir_checks
    _check_37 = state.vref_dynamic_container_callable_return_immediate_call_ir_checks
    _check_38 = state.vref_dynamic_ref_container_callable_return_immediate_call_ir_checks
    _check_39 = state.vref_dynamic_cref_container_callable_return_immediate_call_ir_checks
    _check_40 = state.variant_method_return_isinstance_ir_checks
    _check_41 = state.variant_method_return_match_binding_ir_checks
    _check_42 = state.variant_method_callable_return_immediate_call_ir_checks
    _check_43 = state.variant_method_ref_callable_return_immediate_call_ir_checks
    _check_44 = state.variant_method_cref_callable_return_immediate_call_ir_checks
    _check_45 = state.variant_method_tuple_callable_return_immediate_call_ir_checks
    _check_46 = state.variant_method_ref_tuple_callable_return_immediate_call_ir_checks
    _check_47 = state.variant_method_cref_tuple_callable_return_immediate_call_ir_checks
    _check_48 = state.variant_method_array_callable_return_immediate_call_ir_checks
    _check_49 = state.variant_method_ref_array_callable_return_immediate_call_ir_checks
    _check_50 = state.variant_method_cref_array_callable_return_immediate_call_ir_checks
    _check_51 = state.variant_method_container_callable_return_immediate_call_ir_checks
    _check_52 = state.variant_method_ref_container_callable_return_immediate_call_ir_checks
    _check_53 = state.variant_method_cref_container_callable_return_immediate_call_ir_checks
    _check_54 = state.recursive_child_accessor_external_violations
    return {
        "passed": all(state.checks.values()) and (not state.errors),
        "checks": state.checks,
        "representative_shapes": state.representative_shapes,
        "type_object_static_return_isinstance_narrowing_ir": _check_00,
        "type_object_static_return_not_isinstance_narrowing_ir": _check_01,
        "type_object_static_return_match_binding_ir": _check_02,
        "type_object_static_callable_return_immediate_call_ir": _check_03,
        "type_object_static_ref_callable_return_immediate_call_ir": _check_04,
        "type_object_static_cref_callable_return_immediate_call_ir": _check_05,
        "type_object_static_tuple_callable_return_immediate_call_ir": _check_06,
        "type_object_static_ref_tuple_callable_return_immediate_call_ir": _check_07,
        "type_object_static_cref_tuple_callable_return_immediate_call_ir": _check_08,
        "type_object_static_array_callable_return_immediate_call_ir": _check_09,
        "type_object_static_ref_array_callable_return_immediate_call_ir": _check_10,
        "type_object_static_cref_array_callable_return_immediate_call_ir": _check_11,
        "type_object_static_container_callable_return_immediate_call_ir": _check_12,
        "type_object_static_ref_container_callable_return_immediate_call_ir": _check_13,
        "type_object_static_cref_container_callable_return_immediate_call_ir": _check_14,
        "type_object_constructor_callable_param_ir": _check_15,
        "type_object_constructor_ref_callable_param_ir": _check_16,
        "type_object_constructor_cref_callable_param_ir": _check_17,
        "type_object_constructor_tuple_callable_param_ir": _check_18,
        "type_object_constructor_list_callable_param_ir": _check_19,
        "type_object_constructor_dict_callable_param_ir": _check_20,
        "type_object_constructor_array_callable_param_ir": _check_21,
        "type_object_constructor_ref_array_callable_param_ir": _check_22,
        "type_object_constructor_cref_array_callable_param_ir": _check_23,
        "type_object_constructor_ref_container_callable_param_ir": _check_24,
        "type_object_constructor_cref_container_callable_param_ir": _check_25,
        "vref_dynamic_return_isinstance_narrowing_ir": _check_26,
        "vref_dynamic_return_not_isinstance_narrowing_ir": _check_27,
        "vref_dynamic_return_match_binding_ir": state.vref_dynamic_return_match_binding_ir_checks,
        "vref_dynamic_callable_return_immediate_call_ir": _check_28,
        "vref_dynamic_ref_callable_return_immediate_call_ir": _check_29,
        "vref_dynamic_cref_callable_return_immediate_call_ir": _check_30,
        "vref_dynamic_tuple_callable_return_immediate_call_ir": _check_31,
        "vref_dynamic_ref_tuple_callable_return_immediate_call_ir": _check_32,
        "vref_dynamic_cref_tuple_callable_return_immediate_call_ir": _check_33,
        "vref_dynamic_array_callable_return_immediate_call_ir": _check_34,
        "vref_dynamic_ref_array_callable_return_immediate_call_ir": _check_35,
        "vref_dynamic_cref_array_callable_return_immediate_call_ir": _check_36,
        "vref_dynamic_container_callable_return_immediate_call_ir": _check_37,
        "vref_dynamic_ref_container_callable_return_immediate_call_ir": _check_38,
        "vref_dynamic_cref_container_callable_return_immediate_call_ir": _check_39,
        "variant_method_return_isinstance_narrowing_ir": _check_40,
        "variant_method_return_match_binding_ir": _check_41,
        "variant_method_callable_return_immediate_call_ir": _check_42,
        "variant_method_ref_callable_return_immediate_call_ir": _check_43,
        "variant_method_cref_callable_return_immediate_call_ir": _check_44,
        "variant_method_tuple_callable_return_immediate_call_ir": _check_45,
        "variant_method_ref_tuple_callable_return_immediate_call_ir": _check_46,
        "variant_method_cref_tuple_callable_return_immediate_call_ir": _check_47,
        "variant_method_array_callable_return_immediate_call_ir": _check_48,
        "variant_method_ref_array_callable_return_immediate_call_ir": _check_49,
        "variant_method_cref_array_callable_return_immediate_call_ir": _check_50,
        "variant_method_container_callable_return_immediate_call_ir": _check_51,
        "variant_method_ref_container_callable_return_immediate_call_ir": _check_52,
        "variant_method_cref_container_callable_return_immediate_call_ir": _check_53,
        "exception_scanner_clean_context_omissions": state.exception_scanner_context_omissions,
        "recursive_child_accessor_external_violations": _check_54,
        "errors": state.errors,
    }
