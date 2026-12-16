"""Stage implementation for a compiler gate."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from typing import Protocol

from cyc.hir.nodes import (
    HirArrayType,
    HirClass,
    HirCrefType,
    HirFuncType,
    HirPrimitiveType,
    HirPtrType,
    HirRefType,
    HirTupleType,
    HirType,
    HirUnresolvedType,
    HirVarDecl,
    HirVariantType,
    PrimitiveKind,
)
from tools.compiler_gate_probe_contract import COMPILER_GATE_ROOT

__all__: list[str] = []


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
    HirClass: type[HirClass]
    HirCrefType: type[HirCrefType]
    HirFuncType: type[HirFuncType]
    HirPrimitiveType: type[HirPrimitiveType]
    HirPtrType: type[HirPtrType]
    HirRefType: type[HirRefType]
    HirTupleType: type[HirTupleType]
    HirUnresolvedType: type[HirUnresolvedType]
    HirVarDecl: type[HirVarDecl]
    HirVariantType: type[HirVariantType]
    PrimitiveKind: type[PrimitiveKind]
    classes: dict[str, HirClass]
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
    deep_type: HirUnresolvedType
    list_tuple_type: HirUnresolvedType
    set_tuple_type: HirUnresolvedType
    dict_tuple_type: HirUnresolvedType
    dict_dict_type: HirUnresolvedType
    ref_dict_dict_type: HirRefType
    cref_dict_dict_type: HirCrefType
    list_ref_dict_dict_type: HirUnresolvedType
    dict_cref_dict_dict_type: HirUnresolvedType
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
    set_array_type: HirUnresolvedType
    user_box_type: HirUnresolvedType
    self_ref_node_type: HirUnresolvedType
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
    # Legacy C-runtime list/dict/set container emitters are retired (`std.cylib` classes).
    state.set_container_instr_source = ""
    state.codegen_set_element_type_uses_shared_helper = True
    state.dict_container_instr_source = ""
    state.codegen_dict_value_type_uses_shared_helper = True
    state.list_container_instr_source = ""
    state.codegen_list_element_type_uses_shared_helper = True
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

    classes: dict[str, HirClass] = {}

    def register_class(name: str, fields: list[tuple[str, HirType]]) -> HirUnresolvedType:
        members: list[HirVarDecl] = []
        field_types: dict[str, HirType] = {}
        for field_name, field_type in fields:
            decl = state.HirVarDecl(name=field_name, type_annotation=field_type)
            decl.resolved_type = field_type
            members.append(decl)
            field_types[field_name] = field_type
        cls = state.HirClass(name=name, members=members)
        cls.direct_field_types = dict(field_types)
        cls.field_types = dict(field_types)
        classes[name] = cls
        return state.HirUnresolvedType(name=name)

    nested_tup2_fn = state.HirTupleType(
        elements=[state.HirTupleType(elements=[state.callable_int])]
    )
    nested_tup3_fn = state.HirTupleType(elements=[nested_tup2_fn])
    list_fn_type = register_class(
        "std_list__fn",
        [("__data", state.HirPtrType(inner=state.callable_int))],
    )
    dict_fn_type = register_class(
        "std_dict__i64_fn",
        [("__values", state.HirPtrType(inner=state.callable_int))],
    )
    dict_tup3_type = register_class(
        "std_dict__i64_tup3_fn",
        [("__values", state.HirPtrType(inner=nested_tup3_fn))],
    )
    state.deep_type = register_class(
        "std_dict__i64_deep",
        [("__values", state.HirPtrType(inner=state.HirTupleType(elements=[dict_tup3_type])))],
    )
    state.list_tuple_type = register_class(
        "std_list__tup2_fn",
        [("__data", state.HirPtrType(inner=nested_tup2_fn))],
    )
    state.set_tuple_type = register_class(
        "std_set__tup2_fn",
        [("__elems", state.HirPtrType(inner=nested_tup2_fn))],
    )
    state.dict_tuple_type = register_class(
        "std_dict__i64_tup2_fn",
        [("__values", state.HirPtrType(inner=nested_tup2_fn))],
    )
    state.dict_dict_type = register_class(
        "std_dict__i64_dict_fn",
        [("__values", state.HirPtrType(inner=dict_fn_type))],
    )
    state.ref_dict_dict_type = state.HirRefType(inner=state.dict_dict_type)
    state.cref_dict_dict_type = state.HirCrefType(inner=state.dict_dict_type)
    state.list_ref_dict_dict_type = register_class(
        "std_list__ref_dict_dict",
        [("__data", state.HirPtrType(inner=state.ref_dict_dict_type))],
    )
    state.dict_cref_dict_dict_type = register_class(
        "std_dict__i64_cref_dict_dict",
        [("__values", state.HirPtrType(inner=state.cref_dict_dict_type))],
    )
    state.tuple_ref_dict_dict_type = state.HirTupleType(
        elements=[state.ref_dict_dict_type, state.int64_type]
    )
    state.array_ref_dict_dict_type = state.HirArrayType(inner=state.ref_dict_dict_type, size=1)
    state.ref_tuple_type = state.HirRefType(inner=state.HirTupleType(elements=[state.callable_int]))
    state.ref_nested_variant_type = state.HirRefType(
        inner=state.HirVariantType(
            members=[
                nested_tup2_fn,
                state.int64_type,
            ]
        )
    )
    state.variant_type = state.HirVariantType(
        members=[
            state.HirTupleType(elements=[state.callable_int]),
            list_fn_type,
        ]
    )
    state.lifecycle_variant_type = state.HirVariantType(
        members=[
            nested_tup2_fn,
            state.int64_type,
        ]
    )
    state.ref_variant_type = state.HirRefType(inner=state.variant_type)
    state.tuple_variant_type = state.HirTupleType(elements=[state.variant_type])
    state.array_callable_type = state.HirArrayType(inner=state.callable_int, size=2)
    state.array_tuple_type = state.HirArrayType(
        inner=state.HirTupleType(elements=[state.callable_int]), size=1
    )
    state.set_array_type = register_class(
        "std_set__arr_tup_fn",
        [("__elems", state.HirPtrType(inner=state.array_tuple_type))],
    )
    state.user_box_type = register_class(
        "UserBox__fn",
        [("callback", state.callable_int)],
    )
    state.self_ref_node_type = register_class(
        "SelfRefNode__fn",
        [
            ("next", state.HirPtrType(inner=state.HirUnresolvedType(name="SelfRefNode__fn"))),
            ("callback", state.callable_int),
        ],
    )
    state.classes = classes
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
