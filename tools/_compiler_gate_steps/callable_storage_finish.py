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
    return {
        "passed": all(state.checks.values()) and (not state.errors),
        "checks": state.checks,
        "representative_shapes": state.representative_shapes,
        "type_object_static_return_isinstance_narrowing_ir": state.type_object_static_return_isinstance_ir_checks,
        "type_object_static_return_not_isinstance_narrowing_ir": state.type_object_static_return_not_isinstance_ir_checks,
        "type_object_static_return_match_binding_ir": state.type_object_static_return_match_binding_ir_checks,
        "type_object_static_callable_return_immediate_call_ir": state.type_object_static_callable_return_immediate_call_ir_checks,
        "type_object_static_ref_callable_return_immediate_call_ir": state.type_object_static_ref_callable_return_immediate_call_ir_checks,
        "type_object_static_cref_callable_return_immediate_call_ir": state.type_object_static_cref_callable_return_immediate_call_ir_checks,
        "type_object_static_tuple_callable_return_immediate_call_ir": state.type_object_static_tuple_callable_return_immediate_call_ir_checks,
        "type_object_static_ref_tuple_callable_return_immediate_call_ir": state.type_object_static_ref_tuple_callable_return_immediate_call_ir_checks,
        "type_object_static_cref_tuple_callable_return_immediate_call_ir": state.type_object_static_cref_tuple_callable_return_immediate_call_ir_checks,
        "type_object_static_array_callable_return_immediate_call_ir": state.type_object_static_array_callable_return_immediate_call_ir_checks,
        "type_object_static_ref_array_callable_return_immediate_call_ir": state.type_object_static_ref_array_callable_return_immediate_call_ir_checks,
        "type_object_static_cref_array_callable_return_immediate_call_ir": state.type_object_static_cref_array_callable_return_immediate_call_ir_checks,
        "type_object_static_container_callable_return_immediate_call_ir": state.type_object_static_container_callable_return_immediate_call_ir_checks,
        "type_object_static_ref_container_callable_return_immediate_call_ir": state.type_object_static_ref_container_callable_return_immediate_call_ir_checks,
        "type_object_static_cref_container_callable_return_immediate_call_ir": state.type_object_static_cref_container_callable_return_immediate_call_ir_checks,
        "type_object_constructor_callable_param_ir": state.type_object_constructor_callable_param_ir_checks,
        "type_object_constructor_ref_callable_param_ir": state.type_object_constructor_ref_callable_param_ir_checks,
        "type_object_constructor_cref_callable_param_ir": state.type_object_constructor_cref_callable_param_ir_checks,
        "type_object_constructor_tuple_callable_param_ir": state.type_object_constructor_tuple_callable_param_ir_checks,
        "type_object_constructor_list_callable_param_ir": state.type_object_constructor_list_callable_param_ir_checks,
        "type_object_constructor_dict_callable_param_ir": state.type_object_constructor_dict_callable_param_ir_checks,
        "type_object_constructor_array_callable_param_ir": state.type_object_constructor_array_callable_param_ir_checks,
        "type_object_constructor_ref_array_callable_param_ir": state.type_object_constructor_ref_array_callable_param_ir_checks,
        "type_object_constructor_cref_array_callable_param_ir": state.type_object_constructor_cref_array_callable_param_ir_checks,
        "type_object_constructor_ref_container_callable_param_ir": state.type_object_constructor_ref_container_callable_param_ir_checks,
        "type_object_constructor_cref_container_callable_param_ir": state.type_object_constructor_cref_container_callable_param_ir_checks,
        "vref_dynamic_return_isinstance_narrowing_ir": state.vref_dynamic_return_isinstance_ir_checks,
        "vref_dynamic_return_not_isinstance_narrowing_ir": state.vref_dynamic_return_not_isinstance_ir_checks,
        "vref_dynamic_return_match_binding_ir": state.vref_dynamic_return_match_binding_ir_checks,
        "vref_dynamic_callable_return_immediate_call_ir": state.vref_dynamic_callable_return_immediate_call_ir_checks,
        "vref_dynamic_ref_callable_return_immediate_call_ir": state.vref_dynamic_ref_callable_return_immediate_call_ir_checks,
        "vref_dynamic_cref_callable_return_immediate_call_ir": state.vref_dynamic_cref_callable_return_immediate_call_ir_checks,
        "vref_dynamic_tuple_callable_return_immediate_call_ir": state.vref_dynamic_tuple_callable_return_immediate_call_ir_checks,
        "vref_dynamic_ref_tuple_callable_return_immediate_call_ir": state.vref_dynamic_ref_tuple_callable_return_immediate_call_ir_checks,
        "vref_dynamic_cref_tuple_callable_return_immediate_call_ir": state.vref_dynamic_cref_tuple_callable_return_immediate_call_ir_checks,
        "vref_dynamic_array_callable_return_immediate_call_ir": state.vref_dynamic_array_callable_return_immediate_call_ir_checks,
        "vref_dynamic_ref_array_callable_return_immediate_call_ir": state.vref_dynamic_ref_array_callable_return_immediate_call_ir_checks,
        "vref_dynamic_cref_array_callable_return_immediate_call_ir": state.vref_dynamic_cref_array_callable_return_immediate_call_ir_checks,
        "vref_dynamic_container_callable_return_immediate_call_ir": state.vref_dynamic_container_callable_return_immediate_call_ir_checks,
        "vref_dynamic_ref_container_callable_return_immediate_call_ir": state.vref_dynamic_ref_container_callable_return_immediate_call_ir_checks,
        "vref_dynamic_cref_container_callable_return_immediate_call_ir": state.vref_dynamic_cref_container_callable_return_immediate_call_ir_checks,
        "variant_method_return_isinstance_narrowing_ir": state.variant_method_return_isinstance_ir_checks,
        "variant_method_return_match_binding_ir": state.variant_method_return_match_binding_ir_checks,
        "variant_method_callable_return_immediate_call_ir": state.variant_method_callable_return_immediate_call_ir_checks,
        "variant_method_ref_callable_return_immediate_call_ir": state.variant_method_ref_callable_return_immediate_call_ir_checks,
        "variant_method_cref_callable_return_immediate_call_ir": state.variant_method_cref_callable_return_immediate_call_ir_checks,
        "variant_method_tuple_callable_return_immediate_call_ir": state.variant_method_tuple_callable_return_immediate_call_ir_checks,
        "variant_method_ref_tuple_callable_return_immediate_call_ir": state.variant_method_ref_tuple_callable_return_immediate_call_ir_checks,
        "variant_method_cref_tuple_callable_return_immediate_call_ir": state.variant_method_cref_tuple_callable_return_immediate_call_ir_checks,
        "variant_method_array_callable_return_immediate_call_ir": state.variant_method_array_callable_return_immediate_call_ir_checks,
        "variant_method_ref_array_callable_return_immediate_call_ir": state.variant_method_ref_array_callable_return_immediate_call_ir_checks,
        "variant_method_cref_array_callable_return_immediate_call_ir": state.variant_method_cref_array_callable_return_immediate_call_ir_checks,
        "variant_method_container_callable_return_immediate_call_ir": state.variant_method_container_callable_return_immediate_call_ir_checks,
        "variant_method_ref_container_callable_return_immediate_call_ir": state.variant_method_ref_container_callable_return_immediate_call_ir_checks,
        "variant_method_cref_container_callable_return_immediate_call_ir": state.variant_method_cref_container_callable_return_immediate_call_ir_checks,
        "exception_scanner_clean_context_omissions": state.exception_scanner_context_omissions,
        "recursive_child_accessor_external_violations": state.recursive_child_accessor_external_violations,
        "errors": state.errors,
    }
