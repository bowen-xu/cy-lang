"""Stage implementation for a compiler gate."""

from __future__ import annotations

import ast
from collections.abc import Callable, Sequence
from typing import Protocol

from cyc.hir.nodes import (
    HirArrayType,
    HirCrefType,
    HirDictType,
    HirFuncType,
    HirListType,
    HirPrimitiveType,
    HirRefType,
    HirSetType,
    HirTupleType,
    HirVariantType,
    PrimitiveKind,
)
from tools.compiler_gate_probe_contract import COMPILER_GATE_ROOT

__all__: list[str] = []


def _list_handlers_use_projected_types(source: str, dispatcher: str) -> bool:
    """Check that actually dispatched list handlers use unified element layout projection."""
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return False
    required = {
        "_emit_list_new", "_emit_list_append", "_emit_list_get_addr", "_emit_list_concat"
    }
    handlers = {
        node.name: node
        for node in tree.body
        if isinstance(node, ast.FunctionDef) and node.name in required
    }
    if set(handlers) != required or not all(name in dispatcher for name in required):
        return False
    for handler in handlers.values():
        calls = {
            node.func.attr
            for node in ast.walk(handler)
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
        }
        if "_llvm_list_elem_type_from_meta" not in calls or "_llvm_list_elem_type" in calls:
            return False
    return True


class _CallableStoragePrepareState(Protocol):
    """Declare state capabilities for the callable-storage prepare-05 stage."""

    method_source: Callable[[str, str], str]
    implementation_method_source: Callable[[str, str], str]
    codegen_calls_source: str
    codegen_container_utils_text: str
    codegen_container_cleanup_source: str
    closure_lifecycle_suffix_source: str
    codegen_callable_storage_meta_text: str
    codegen_types_source: str
    codegen_variant_text: str
    codegen_container_set_text: str
    codegen_container_dict_text: str
    codegen_container_list_text: str
    recursive_child_accessor_external_violations: Sequence[object]
    HirArrayType: type[HirArrayType]
    HirCrefType: type[HirCrefType]
    HirDictType: type[HirDictType]
    HirFuncType: type[HirFuncType]
    HirListType: type[HirListType]
    HirPrimitiveType: type[HirPrimitiveType]
    HirRefType: type[HirRefType]
    HirSetType: type[HirSetType]
    HirTupleType: type[HirTupleType]
    HirVariantType: type[HirVariantType]
    PrimitiveKind: type[PrimitiveKind]
    codegen_helper_symbols_use_stable_abi_hash: bool
    codegen_ref_array_child_metadata_uses_shared_helpers: bool
    variant_member_value_type_methods: tuple[str, ...]
    codegen_variant_member_value_type_uses_shared_helper: bool
    codegen_owned_cleanup_uses_metadata_helper: bool
    set_container_instr_source: str
    codegen_set_element_type_uses_shared_helper: bool
    dict_container_instr_source: str
    codegen_dict_value_type_uses_shared_helper: bool
    list_container_instr_source: str
    codegen_list_element_type_uses_shared_helper: bool
    tuple_projection_direct_patterns: tuple[str, ...]
    int64_type: HirPrimitiveType
    callable_int: HirFuncType
    deep_type: HirDictType
    list_tuple_type: HirListType
    set_tuple_type: HirSetType
    dict_tuple_type: HirDictType
    dict_dict_type: HirDictType
    ref_dict_dict_type: HirRefType
    cref_dict_dict_type: HirCrefType
    list_ref_dict_dict_type: HirListType
    dict_cref_dict_dict_type: HirDictType
    tuple_ref_dict_dict_type: HirTupleType
    array_ref_dict_dict_type: HirArrayType
    ref_tuple_type: HirRefType
    ref_nested_variant_type: HirRefType
    variant_type: HirVariantType
    lifecycle_variant_type: HirVariantType
    ref_variant_type: HirRefType
    tuple_variant_type: HirTupleType
    array_callable_type: HirArrayType
    array_tuple_type: HirArrayType
    set_array_type: HirSetType
    tuple_value_type: HirTupleType
    errors: list[str]
    type_object_static_return_isinstance_ir_checks: dict[str, bool]
    type_object_static_return_not_isinstance_ir_checks: dict[str, bool]
    type_object_static_return_match_binding_ir_checks: dict[str, bool]
    vref_dynamic_return_isinstance_ir_checks: dict[str, bool]
    vref_dynamic_return_not_isinstance_ir_checks: dict[str, bool]
    vref_dynamic_return_match_binding_ir_checks: dict[str, bool]
    variant_method_return_isinstance_ir_checks: dict[str, bool]
    variant_method_return_match_binding_ir_checks: dict[str, bool]
    type_object_static_callable_return_immediate_call_ir_checks: dict[str, bool]
    type_object_static_array_callable_return_immediate_call_ir_checks: dict[str, bool]
    type_object_static_tuple_callable_return_immediate_call_ir_checks: dict[str, bool]
    type_object_static_container_callable_return_immediate_call_ir_checks: dict[str, bool]
    type_object_static_ref_callable_return_immediate_call_ir_checks: dict[str, bool]
    type_object_static_cref_callable_return_immediate_call_ir_checks: dict[str, bool]
    type_object_static_ref_array_callable_return_immediate_call_ir_checks: dict[str, bool]
    type_object_static_cref_array_callable_return_immediate_call_ir_checks: dict[str, bool]
    type_object_static_ref_tuple_callable_return_immediate_call_ir_checks: dict[str, bool]
    type_object_static_cref_tuple_callable_return_immediate_call_ir_checks: dict[str, bool]
    type_object_static_ref_container_callable_return_immediate_call_ir_checks: dict[str, bool]
    type_object_static_cref_container_callable_return_immediate_call_ir_checks: dict[str, bool]
    type_object_constructor_callable_param_ir_checks: dict[str, bool]
    type_object_constructor_ref_callable_param_ir_checks: dict[str, bool]
    type_object_constructor_cref_callable_param_ir_checks: dict[str, bool]
    type_object_constructor_cref_array_callable_param_ir_checks: dict[str, bool]


def run(state: _CallableStoragePrepareState) -> object:
    """Execute the current gate stage.

    Args:
        state: Shared state across gate stages.

    Returns:
        Updated gate state.
    """
    codegen_callable_storage_projection_text = (
        COMPILER_GATE_ROOT / "cyc/codegen/callable_storage_projection.py"
    ).read_text(encoding="utf-8")
    state.codegen_helper_symbols_use_stable_abi_hash = (
        "abi_identity_hash" in state.codegen_calls_source
        and "abi_identity_hash" in state.codegen_container_utils_text
        and ("abi_identity_hash" in state.codegen_container_cleanup_source)
        and ("storage_abi_type_key(" in state.closure_lifecycle_suffix_source)
        and ("resolved_capture_type(captured)" in state.closure_lifecycle_suffix_source)
        and ("abi_identity_hash(repr(key))" in state.closure_lifecycle_suffix_source)
        and (
            "abi_identity_hash(repr(key))"
            in state.method_source(state.codegen_container_utils_text, "_variant_member_abi_suffix")
        )
        and (
            "storage_abi_type_key(hir_type).stable_text() + suffix"
            in state.codegen_container_cleanup_source
        )
        and (
            "storage_abi_type_key(hir_type).stable_text()" in state.codegen_container_cleanup_source
        )
        and (
            "abs(hash("
            not in (
                f"{state.codegen_calls_source}\n"
                + f"{state.codegen_container_utils_text}\n"
                + f"{state.codegen_container_cleanup_source}"
            )
        )
    )
    state.codegen_ref_array_child_metadata_uses_shared_helpers = (
        "def ref_inner_callable_storage_abi(" in codegen_callable_storage_projection_text
        and "def array_element_callable_storage_abi(" in codegen_callable_storage_projection_text
        and (
            "from cyc.codegen.callable_storage_projection import"
            in state.codegen_callable_storage_meta_text
            and "array_element_callable_storage_abi" in state.codegen_callable_storage_meta_text
        )
        and ('child("ref")' not in state.codegen_types_source)
        and ('child("array")' not in state.codegen_types_source)
    )
    state.variant_member_value_type_methods = (
        state.implementation_method_source(state.codegen_variant_text, "_emit_variant_new"),
        state.implementation_method_source(state.codegen_variant_text, "_emit_variant_unwrap"),
        state.implementation_method_source(state.codegen_variant_text, "_emit_variant_member_addr"),
        state.implementation_method_source(state.codegen_variant_text, "_emit_variant_copy_value"),
        state.implementation_method_source(
            state.codegen_variant_text, "_emit_variant_owned_member_cleanup"
        ),
    )
    state.codegen_variant_member_value_type_uses_shared_helper = (
        "variant_instruction_metadata(" in state.codegen_variant_text
        and "def _llvm_variant_member_value_type_from_meta(" in state.codegen_types_source
        and ("def _llvm_variant_member_value_type_from_storage_abi(" in state.codegen_types_source)
        and all(
            "_llvm_variant_member_value_type_from_meta(" in source
            or "_llvm_variant_member_value_type_from_storage_abi(" in source
            for source in state.variant_member_value_type_methods
        )
        and all(
            "_llvm_variant_member_value_type(" not in source
            for source in state.variant_member_value_type_methods
        )
    )
    state.codegen_owned_cleanup_uses_metadata_helper = (
        "def _owned_value_cleanup_metadata(" in state.codegen_variant_text
        and "def _emit_owned_value_cleanup_from_ptr_with_meta(" in state.codegen_variant_text
        and (state.codegen_variant_text.count("_emit_owned_value_cleanup_from_ptr(") >= 2)
        and (state.codegen_variant_text.count("_emit_owned_value_cleanup_from_ptr_with_meta(") >= 3)
    )
    state.set_container_instr_source = state.method_source(
        state.codegen_container_set_text, "_emit_set_container_instr"
    )
    state.codegen_set_element_type_uses_shared_helper = (
        "def _set_element_type_metadata(" in state.codegen_container_set_text
        and "def _llvm_set_elem_type_from_meta(" in state.codegen_container_set_text
        and (state.codegen_container_set_text.count("_llvm_set_elem_type_from_meta(") >= 3)
        and ("_llvm_set_elem_type(" not in state.set_container_instr_source)
    )
    state.dict_container_instr_source = state.method_source(
        state.codegen_container_dict_text, "_emit_dict_container_instr"
    )
    state.codegen_dict_value_type_uses_shared_helper = (
        "def _dict_value_type_metadata(" in state.codegen_container_dict_text
        and "def _llvm_dict_value_type_from_meta(" in state.codegen_container_dict_text
        and (state.codegen_container_dict_text.count("_llvm_dict_value_type_from_meta(") >= 4)
        and ("_llvm_dict_value_type(" not in state.dict_container_instr_source)
    )
    state.list_container_instr_source = state.method_source(
        state.codegen_container_list_text, "_emit_list_container_instr"
    )
    state.codegen_list_element_type_uses_shared_helper = (
        "def _list_element_type_metadata(" in state.codegen_container_list_text
        and "def _llvm_list_elem_type_from_meta(" in state.codegen_container_list_text
        and _list_handlers_use_projected_types(
            state.codegen_container_list_text, state.list_container_instr_source
        )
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
    state.callable_int = state.HirFuncType(params=[state.int64_type], return_type=state.int64_type)
    state.deep_type = state.HirDictType(
        key=state.int64_type,
        value=state.HirTupleType(
            elements=[
                state.HirDictType(
                    key=state.int64_type,
                    value=state.HirTupleType(
                        elements=[
                            state.HirTupleType(
                                elements=[state.HirTupleType(elements=[state.callable_int])]
                            )
                        ]
                    ),
                )
            ]
        ),
    )
    state.list_tuple_type = state.HirListType(
        inner=state.HirTupleType(elements=[state.HirTupleType(elements=[state.callable_int])])
    )
    state.set_tuple_type = state.HirSetType(
        inner=state.HirTupleType(elements=[state.HirTupleType(elements=[state.callable_int])])
    )
    state.dict_tuple_type = state.HirDictType(
        key=state.int64_type,
        value=state.HirTupleType(elements=[state.HirTupleType(elements=[state.callable_int])]),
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
    state.array_ref_dict_dict_type = state.HirArrayType(inner=state.ref_dict_dict_type, size=1)
    state.ref_tuple_type = state.HirRefType(inner=state.HirTupleType(elements=[state.callable_int]))
    state.ref_nested_variant_type = state.HirRefType(
        inner=state.HirVariantType(
            members=[
                state.HirTupleType(elements=[state.HirTupleType(elements=[state.callable_int])]),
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
            state.HirTupleType(elements=[state.HirTupleType(elements=[state.callable_int])]),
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
    state.errors = []
    state.errors.extend(
        f"recursive callable storage child access bypasses model API: {path}"
        for path in state.recursive_child_accessor_external_violations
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
    state.type_object_static_ref_container_callable_return_immediate_call_ir_checks = dict(
        state.type_object_static_return_isinstance_ir_checks
    )
    state.type_object_static_cref_container_callable_return_immediate_call_ir_checks = dict(
        state.type_object_static_return_isinstance_ir_checks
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
