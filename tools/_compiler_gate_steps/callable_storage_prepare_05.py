from __future__ import annotations
from typing import Any


def run(state: Any) -> Any:
    state.codegen_helper_symbols_use_stable_abi_hash = (
        "from cyc.vref_abi import abi_identity_hash" in state.codegen_calls_source
        and "from cyc.vref_abi import abi_identity_hash"
        in state.codegen_container_utils_text
        and (
            "from cyc.vref_abi import abi_identity_hash"
            in state.codegen_container_cleanup_source
        )
        and ("abi_identity_hash(repr(key))" in state.closure_lifecycle_suffix_source)
        and (
            "abi_identity_hash(repr(key))"
            in state.method_source(
                state.codegen_container_utils_text, "_variant_member_abi_suffix"
            )
        )
        and (
            "abi_identity_hash(repr(hir_type) + suffix)"
            in state.codegen_container_cleanup_source
        )
        and (
            "abi_identity_hash(repr(hir_type))"
            in state.codegen_container_cleanup_source
        )
        and (
            "abs(hash("
            not in "\n".join(
                [
                    state.codegen_calls_source,
                    state.codegen_container_utils_text,
                    state.codegen_container_cleanup_source,
                ]
            )
        )
    )
    state.codegen_ref_array_child_metadata_uses_shared_helpers = (
        "def ref_inner_callable_storage_abi("
        in state.codegen_callable_storage_meta_text
        and "ref_inner_callable_storage_abi(" in state.codegen_types_source
        and ("ref_inner_callable_storage_abi(" in state.codegen_container_dict_text)
        and ("ref_inner_callable_storage_abi(" in state.codegen_container_list_text)
        and ("array_element_callable_storage_abi(" in state.codegen_types_source)
        and ('child("ref")' not in state.codegen_types_source)
        and ('child("ref")' not in state.codegen_container_dict_text)
        and ('child("ref")' not in state.codegen_container_list_text)
        and ('child("array")' not in state.codegen_types_source)
    )
    state.variant_member_value_type_methods = (
        state.method_source(state.codegen_variant_text, "_emit_variant_new"),
        state.method_source(state.codegen_variant_text, "_emit_variant_unwrap"),
        state.method_source(state.codegen_variant_text, "_emit_variant_member_addr"),
        state.method_source(state.codegen_variant_text, "_emit_variant_copy_value"),
        state.method_source(
            state.codegen_variant_text, "_emit_variant_owned_member_cleanup"
        ),
        state.method_source(state.codegen_variant_text, "_llvm_variant_type"),
    )
    state.codegen_variant_member_value_type_uses_shared_helper = (
        "def _variant_member_value_type_metadata(" in state.codegen_variant_text
        and "def _llvm_variant_member_value_type_from_meta("
        in state.codegen_variant_text
        and (
            "def _llvm_variant_member_value_type_from_storage_abi("
            in state.codegen_variant_text
        )
        and all(
            (
                "_llvm_variant_member_value_type_from_meta(" in source
                or "_llvm_variant_member_value_type_from_storage_abi(" in source
                for source in state.variant_member_value_type_methods
            )
        )
        and all(
            (
                "_llvm_variant_member_value_type(" not in source
                for source in state.variant_member_value_type_methods
            )
        )
    )
    state.codegen_owned_cleanup_uses_metadata_helper = (
        "def _owned_value_cleanup_metadata(" in state.codegen_variant_text
        and "def _emit_owned_value_cleanup_from_ptr_with_meta("
        in state.codegen_variant_text
        and (
            state.codegen_variant_text.count("_emit_owned_value_cleanup_from_ptr(") == 2
        )
        and (
            "_emit_owned_value_cleanup_from_ptr_with_meta(\n                elem_ptr"
            in state.codegen_variant_text
        )
        and (
            "_emit_owned_value_cleanup_from_ptr_with_meta(\n            typed_data_ptr"
            in state.codegen_variant_text
        )
    )
    state.set_container_instr_source = state.method_source(
        state.codegen_container_set_text, "_emit_set_container_instr"
    )
    state.codegen_set_element_type_uses_shared_helper = (
        "def _set_element_type_metadata(" in state.codegen_container_set_text
        and "def _llvm_set_elem_type_from_meta(" in state.codegen_container_set_text
        and (
            state.set_container_instr_source.count("_llvm_set_elem_type_from_meta(")
            >= 5
        )
        and ("_llvm_set_elem_type(" not in state.set_container_instr_source)
    )
    state.dict_container_instr_source = state.method_source(
        state.codegen_container_dict_text, "_emit_dict_container_instr"
    )
    state.codegen_dict_value_type_uses_shared_helper = (
        "def _dict_value_type_metadata(" in state.codegen_container_dict_text
        and "def _llvm_dict_value_type_from_meta(" in state.codegen_container_dict_text
        and (
            state.dict_container_instr_source.count("_llvm_dict_value_type_from_meta(")
            >= 4
        )
        and ("_llvm_dict_value_type(" not in state.dict_container_instr_source)
    )
    state.list_container_instr_source = state.method_source(
        state.codegen_container_list_text, "_emit_list_container_instr"
    )
    state.codegen_list_element_type_uses_shared_helper = (
        "def _list_element_type_metadata(" in state.codegen_container_list_text
        and "def _llvm_list_elem_type_from_meta(" in state.codegen_container_list_text
        and (
            state.list_container_instr_source.count("_llvm_list_elem_type_from_meta(")
            >= 4
        )
        and ("_llvm_list_elem_type(" not in state.list_container_instr_source)
    )
    state.tuple_projection_direct_patterns = (
        "var.tuple_elem_callable_abis = meta.get(",
        "var.tuple_elem_list_elem_callable_abis = meta.get(",
        "var.tuple_elem_tuple_elem_callable_abis = meta.get(",
        "var.tuple_elem_dict_value_callable_abis = meta.get(",
        "var.tuple_elem_ref_inner_callable_abis = meta.get(",
        "var.list_elem_tuple_elem_callable_abis = meta.get(",
        "var.list_elem_tuple_elem_list_elem_callable_abis = meta.get(",
        "var.list_elem_tuple_elem_tuple_elem_callable_abis = meta.get(",
        "var.list_elem_tuple_elem_dict_value_callable_abis = meta.get(",
        "var.dict_value_tuple_elem_callable_abis = meta.get(",
        "var.dict_value_tuple_elem_list_elem_callable_abis = meta.get(",
        "var.dict_value_tuple_elem_tuple_elem_callable_abis = meta.get(",
        "var.dict_value_tuple_elem_dict_value_callable_abis = meta.get(",
        "var.set_elem_tuple_elem_callable_abis = meta.get(",
        "var.set_elem_tuple_elem_list_elem_callable_abis = meta.get(",
        "var.set_elem_tuple_elem_tuple_elem_callable_abis = meta.get(",
        "var.set_elem_tuple_elem_dict_value_callable_abis = meta.get(",
        "var.list_elem_dict_value_tuple_elem_callable_abis = meta.get(",
        "var.list_elem_dict_value_tuple_elem_list_elem_callable_abis = meta.get(",
        "var.list_elem_dict_value_tuple_elem_tuple_elem_callable_abis = meta.get(",
        "var.list_elem_dict_value_tuple_elem_dict_value_callable_abis = meta.get(",
        "var.set_elem_dict_value_tuple_elem_callable_abis = meta.get(",
        "var.set_elem_dict_value_tuple_elem_list_elem_callable_abis = meta.get(",
        "var.set_elem_dict_value_tuple_elem_tuple_elem_callable_abis = meta.get(",
        "var.set_elem_dict_value_tuple_elem_dict_value_callable_abis = meta.get(",
    )
    state.int64_type = state.HirPrimitiveType(kind=state.PrimitiveKind.INT64)
    state.callable_int = state.HirFuncType(
        params=[state.int64_type], return_type=state.int64_type
    )
    state.deep_type = state.HirDictType(
        key=state.int64_type,
        value=state.HirTupleType(
            elements=[
                state.HirDictType(
                    key=state.int64_type,
                    value=state.HirTupleType(
                        elements=[
                            state.HirTupleType(
                                elements=[
                                    state.HirTupleType(elements=[state.callable_int])
                                ]
                            )
                        ]
                    ),
                )
            ]
        ),
    )
    state.list_tuple_type = state.HirListType(
        inner=state.HirTupleType(
            elements=[state.HirTupleType(elements=[state.callable_int])]
        )
    )
    state.set_tuple_type = state.HirSetType(
        inner=state.HirTupleType(
            elements=[state.HirTupleType(elements=[state.callable_int])]
        )
    )
    state.dict_tuple_type = state.HirDictType(
        key=state.int64_type,
        value=state.HirTupleType(
            elements=[state.HirTupleType(elements=[state.callable_int])]
        ),
    )
    state.dict_dict_type = state.HirDictType(
        key=state.int64_type,
        value=state.HirDictType(key=state.int64_type, value=state.callable_int),
    )
    state.ref_dict_dict_type = state.HirRefType(inner=state.dict_dict_type)
    state.cref_dict_dict_type = state.HirCrefType(inner=state.dict_dict_type)
    state.list_ref_dict_dict_type = state.HirListType(inner=state.ref_dict_dict_type)
    state.dict_cref_dict_dict_type = state.HirDictType(
        key=state.int64_type, value=state.cref_dict_dict_type
    )
    state.tuple_ref_dict_dict_type = state.HirTupleType(
        elements=[state.ref_dict_dict_type, state.int64_type]
    )
    state.array_ref_dict_dict_type = state.HirArrayType(
        inner=state.ref_dict_dict_type, size=1
    )
    state.ref_tuple_type = state.HirRefType(
        inner=state.HirTupleType(elements=[state.callable_int])
    )
    state.ref_nested_variant_type = state.HirRefType(
        inner=state.HirVariantType(
            members=[
                state.HirTupleType(
                    elements=[state.HirTupleType(elements=[state.callable_int])]
                ),
                state.int64_type,
            ]
        )
    )
    state.variant_type = state.HirVariantType(
        members=[
            state.HirTupleType(elements=[state.callable_int]),
            state.HirListType(inner=state.callable_int),
        ]
    )
    state.lifecycle_variant_type = state.HirVariantType(
        members=[
            state.HirTupleType(
                elements=[state.HirTupleType(elements=[state.callable_int])]
            ),
            state.int64_type,
        ]
    )
    state.ref_variant_type = state.HirRefType(inner=state.variant_type)
    state.tuple_variant_type = state.HirTupleType(elements=[state.variant_type])
    state.array_callable_type = state.HirArrayType(inner=state.callable_int, size=2)
    state.array_tuple_type = state.HirArrayType(
        inner=state.HirTupleType(elements=[state.callable_int]), size=1
    )
    state.set_array_type = state.HirSetType(inner=state.array_tuple_type)
    state.tuple_value_type = state.HirTupleType(
        elements=[
            state.list_tuple_type,
            state.dict_tuple_type,
            state.set_tuple_type,
            state.array_tuple_type,
            state.variant_type,
        ]
    )
    state.errors: list[str] = []
    state.errors.extend(
        (
            f"recursive callable storage child access bypasses model API: {path}"
            for path in state.recursive_child_accessor_external_violations
        )
    )
    state.type_object_static_return_isinstance_ir_checks = {
        "runs": False,
        "uses_type_object_static_table_call": False,
        "does_not_fallback_to_case_dispatch": False,
        "uses_clean_callable_invoke": False,
        "has_no_legacy_state": False,
        "has_no_call_exc_flag": False,
        "has_no_legacy_callable_state": False,
    }
    state.type_object_static_return_not_isinstance_ir_checks = dict(
        state.type_object_static_return_isinstance_ir_checks
    )
    state.type_object_static_return_match_binding_ir_checks = dict(
        state.type_object_static_return_isinstance_ir_checks
    )
    state.vref_dynamic_return_isinstance_ir_checks = {
        "runs": False,
        "uses_vref_dispatch": False,
        "has_clean_vref_wrapper": False,
        "uses_clean_callable_invoke": False,
        "has_no_legacy_state": False,
        "has_no_call_exc_flag": False,
        "has_no_legacy_callable_state": False,
    }
    state.vref_dynamic_return_not_isinstance_ir_checks = dict(
        state.vref_dynamic_return_isinstance_ir_checks
    )
    state.vref_dynamic_return_match_binding_ir_checks = dict(
        state.vref_dynamic_return_isinstance_ir_checks
    )
    state.variant_method_return_isinstance_ir_checks = {
        "runs": False,
        "uses_variant_method_dispatch": False,
        "uses_clean_callable_invoke": False,
        "has_no_legacy_state": False,
        "has_no_call_exc_flag": False,
        "has_no_legacy_callable_state": False,
    }
    state.variant_method_return_match_binding_ir_checks = dict(
        state.variant_method_return_isinstance_ir_checks
    )
    state.type_object_static_callable_return_immediate_call_ir_checks = dict(
        state.type_object_static_return_isinstance_ir_checks
    )
    state.type_object_static_ref_callable_return_immediate_call_ir_checks = dict(
        state.type_object_static_return_isinstance_ir_checks
    )
    state.type_object_static_cref_callable_return_immediate_call_ir_checks = dict(
        state.type_object_static_return_isinstance_ir_checks
    )
    state.type_object_static_tuple_callable_return_immediate_call_ir_checks = dict(
        state.type_object_static_return_isinstance_ir_checks
    )
    state.type_object_static_ref_tuple_callable_return_immediate_call_ir_checks = dict(
        state.type_object_static_return_isinstance_ir_checks
    )
    state.type_object_static_cref_tuple_callable_return_immediate_call_ir_checks = dict(
        state.type_object_static_return_isinstance_ir_checks
    )
    state.type_object_static_array_callable_return_immediate_call_ir_checks = dict(
        state.type_object_static_return_isinstance_ir_checks
    )
    state.type_object_static_ref_array_callable_return_immediate_call_ir_checks = dict(
        state.type_object_static_return_isinstance_ir_checks
    )
    state.type_object_static_cref_array_callable_return_immediate_call_ir_checks = dict(
        state.type_object_static_return_isinstance_ir_checks
    )
    state.type_object_static_container_callable_return_immediate_call_ir_checks = dict(
        state.type_object_static_return_isinstance_ir_checks
    )
    state.type_object_static_ref_container_callable_return_immediate_call_ir_checks = (
        dict(state.type_object_static_return_isinstance_ir_checks)
    )
    state.type_object_static_cref_container_callable_return_immediate_call_ir_checks = (
        dict(state.type_object_static_return_isinstance_ir_checks)
    )
    state.type_object_constructor_cref_array_callable_param_ir_checks = {
        "runs": False,
        "uses_type_object_constructor_table_call": False,
        "does_not_fallback_to_case_dispatch": False,
        "uses_clean_callable_invoke": False,
        "has_no_legacy_state": False,
        "has_no_call_exc_flag": False,
        "has_no_legacy_callable_state": False,
    }
    state.type_object_constructor_callable_param_ir_checks = dict(
        state.type_object_constructor_cref_array_callable_param_ir_checks
    )
    state.type_object_constructor_ref_callable_param_ir_checks = dict(
        state.type_object_constructor_cref_array_callable_param_ir_checks
    )
    state.type_object_constructor_cref_callable_param_ir_checks = dict(
        state.type_object_constructor_cref_array_callable_param_ir_checks
    )
