"""Stage implementation for a compiler gate."""

from __future__ import annotations

from collections.abc import Callable
from typing import Protocol

from tools.compiler_gate_probe_contract import COMPILER_GATE_ROOT
from tools.compiler_gate_sources import read_gate_source

__all__: list[str] = []


class _CallableStoragePrepareState(Protocol):
    """Declare the source reader read and callable/variant evidence published by this stage."""

    method_source: Callable[[str, str], str]
    vref_abi_source: str
    vref_wrappers_source: str
    mir_call_attr_source: str
    mir_sequence_loops_source: str
    mir_functions_source: str
    mir_variants_source: str
    mir_exceptions_source: str
    function_params_source: str
    array_element_metadata_sources: tuple[str, ...]
    array_element_metadata_raw_checks: dict[str, bool]
    variant_family_value_boundary_sources: tuple[str, ...]
    variant_family_value_boundary_raw_checks: dict[str, bool]
    variant_family_mir_ownership_sources: tuple[str, ...]
    variant_family_mir_ownership_raw_checks: dict[str, bool]
    variant_family_core_helper_raw_checks: dict[str, bool]
    vref_wrapper_symbol_uses_slot_identity_for_overloads: bool
    method_dispatch_declared_type_resolved_type_fallback: bool
    runtime_vref_target_scanner_resolved_member_type_fallback: bool
    type_object_static_param_resolved_type_fallback: bool
    type_object_constructor_param_resolved_type_fallback: bool
    exception_clean_callable_static_binding_resolved_type_fallback: bool
    function_param_entry_resolved_type_fallback: bool
    mir_vref_method_accept_source: str
    codegen_vref_method_accept_source: str
    vref_method_matching_resolved_type_fallback: bool
    exception_scanner_clean_context_omissions: Callable[[], list[dict[str, object]]]
    lower_try_source: str
    try_finally_body_can_throw_source: str
    exception_finally_support_predicates_preserve_clean_iterator_context: bool


def run(state: _CallableStoragePrepareState) -> object:
    """Execute the current gate stage.

    Args:
        state: Shared state across gate stages.

    Returns:
        Updated gate state.
    """
    state.vref_wrapper_symbol_uses_slot_identity_for_overloads = (
        "slot_key: VrefInterfaceSlotKey | None = None" in state.vref_abi_source
        and "abi_identity_hash(repr(slot_key))" in state.vref_abi_source
        and ('"{prefix}_{actual}_as_{owner}_{method}{slot}"' in state.vref_abi_source)
        and ('"{prefix}_{actual}_as_{owner}_{source}_{method}{slot}"' in state.vref_abi_source)
        and ("def _vref_symbol_slot_key(" in state.vref_wrappers_source)
        and (
            "matching_slots = ["
            in state.method_source(state.vref_wrappers_source, "_vref_symbol_slot_key")
        )
        and (
            "return self._vref_interface_slot_key(method)"
            in state.method_source(state.vref_wrappers_source, "_vref_symbol_slot_key")
        )
        and (
            "slot_key=self._vref_symbol_slot_key(interface_method)"
            in state.method_source(state.vref_wrappers_source, "_vref_wrapper_for_abi")
        )
        and (
            "slot_key=self._vref_symbol_slot_key(interface_method)"
            in state.method_source(state.vref_wrappers_source, "_vref_unimplemented_stub")
        )
    )
    owner_resolution_source = state.method_source(
        state.mir_call_attr_source,
        "_owner_class_name_for_resolved_method",
    )
    owner_param_source = state.method_source(
        state.mir_call_attr_source,
        "_non_variadic_params",
    )
    owner_param_match_source = state.method_source(
        state.mir_call_attr_source,
        "_parameter_types_match",
    )
    state.method_dispatch_declared_type_resolved_type_fallback = (
        "self._parameter_types_match(member_params, method_params)" in owner_resolution_source
        and "param.type_annotation" in owner_param_source
        and "semantic_types_equal(" in owner_param_match_source
        and "self._canonical_type(left_type)" in owner_param_match_source
        and "self._canonical_type(right_type)" in owner_param_match_source
        and "method.params[0].type_annotation" in state.mir_sequence_loops_source
    )
    state.runtime_vref_target_scanner_resolved_member_type_fallback = (
        "member.type_annotation or (member).resolved_type"
        in state.method_source(state.mir_functions_source, "_collect_runtime_vref_target_names")
    )
    state.type_object_static_param_resolved_type_fallback = (
        "def _param_declared_type(" in state.mir_variants_source
        and "return param.type_annotation or param.resolved_type" in state.mir_variants_source
        and (
            "_param_declared_type(required)"
            in state.method_source(
                state.mir_variants_source,
                "_type_object_static_clean_callable_param_indices",
            )
        )
        and (
            "_param_declared_type(actual_params[index])"
            in state.method_source(
                state.mir_variants_source,
                "_type_object_static_clean_callable_param_indices",
            )
        )
        and (
            "_param_declared_type(param)"
            in state.method_source(
                state.mir_variants_source, "_can_emit_type_object_static_table_call"
            )
        )
        and (
            "_param_declared_type(param)"
            in state.method_source(state.mir_variants_source, "_emit_type_object_static_table_call")
        )
        and (
            "_param_declared_type(param)"
            in state.method_source(
                state.mir_variants_source,
                "_type_object_static_call_args_may_need_owned_cleanup",
            )
        )
        and (
            "_param_declared_type(actual)"
            in state.method_source(
                state.mir_variants_source,
                "_type_object_static_method_has_exact_slot_abi",
            )
        )
        and (
            "_param_declared_type(required)"
            in state.method_source(
                state.mir_variants_source,
                "_type_object_static_method_has_exact_slot_abi",
            )
        )
    )
    state.type_object_constructor_param_resolved_type_fallback = (
        "def _param_declared_type(" in state.mir_variants_source
        and "return param.type_annotation or param.resolved_type" in state.mir_variants_source
        and (
            "_param_declared_type(params[param_index])"
            in state.method_source(
                state.mir_variants_source,
                "_interface_type_object_constructor_clean_callable_arg_indices",
            )
        )
        and (
            "_param_declared_type(param)"
            in state.method_source(
                state.mir_variants_source,
                "_interface_type_object_constructor_table_args",
            )
        )
    )
    state.exception_clean_callable_static_binding_resolved_type_fallback = (
        "parameter.type_annotation or parameter.resolved_type"
        in state.method_source(
            state.mir_exceptions_source,
            "_call_target_clean_callable_static_arg_targets",
        )
    )
    state.function_param_entry_resolved_type_fallback = (
        "def _param_declared_type(" in state.function_params_source
        and "return param.type_annotation or param.resolved_type" in state.function_params_source
        and state.function_params_source.count("_param_declared_type(param)") >= 2
        and (
            "_param_declared_type(param)"
            in state.method_source(state.function_params_source, "_class_param_name")
            or "_param_declared_type(param)"
            in state.method_source(state.function_params_source, "class_param_name")
        )
    )
    state.mir_vref_method_accept_source = state.method_source(
        state.mir_functions_source, "_vref_method_accepts_interface_call"
    )
    state.codegen_vref_method_accept_source = state.method_source(
        state.vref_wrappers_source, "_method_accepts_interface_call"
    )
    state.vref_method_matching_resolved_type_fallback = (
        "def _vref_param_declared_type(" in state.mir_functions_source
        and "return param.type_annotation or (param).resolved_type" in state.mir_functions_source
        and "def _vref_param_declared_type(" in state.vref_wrappers_source
        and "return vref_parameter_declared_type(parameter)" in state.vref_wrappers_source
        and state.mir_functions_source.count("_vref_param_declared_type(") >= 4
        and state.vref_wrappers_source.count("_vref_param_declared_type(") >= 4
        and "vref_parameter_declared_type" in state.vref_wrappers_source
    )

    def exception_scanner_clean_context_omissions() -> list[dict[str, object]]:
        """Provide the tool-layer exception_scanner_clean_context_omissions operation."""
        text = read_gate_source(COMPILER_GATE_ROOT, "cyc/mir/exceptions.py")
        call_names = (
            "_stmt_calls_explicit_exception_abi_function(",
            "_expr_calls_explicit_exception_abi_function(",
            "_stmt_uses_dynamic_exception_abi_call(",
            "_expr_uses_dynamic_exception_abi_call(",
            "_var_decl_supports_zero_cost_fast_path(",
            "_zero_cost_catch_new_exception_raise_supported(",
            "_zero_cost_catch_user_exception_constructor_raise_supported(",
            "_zero_cost_builtin_raise_supported_before_catch_cleanup(",
        )
        required_context_names = (
            "clean_callable_names",
            "clean_callable_list_names",
            "clean_callable_dict_names",
            "clean_callable_set_names",
            "clean_callable_tuple_names",
            "clean_callable_list_iterator_names",
            "clean_callable_set_iterator_names",
            "clean_callable_tuple_iterator_names",
            "clean_callable_dict_view_iterator_names",
            "legacy_callable_boundary_names",
        )
        omissions: list[dict[str, object]] = []
        for call_name in call_names:
            index = 0
            while True:
                index = text.find(call_name, index)
                if index < 0:
                    break
                line_start = text.rfind("\n", 0, index) + 1
                if text[line_start:index].lstrip().startswith("def "):
                    index += len(call_name)
                    continue
                balance = 0
                end = None
                for pos in range(index, len(text)):
                    char = text[pos]
                    if char == "(":
                        balance += 1
                    elif char == ")":
                        balance -= 1
                        if balance == 0:
                            end = pos + 1
                            break
                block = text[index : end or index + len(call_name)]
                if (
                    "clean_callable_" in block
                    and "**self._clean_callable_context_from_var_map()" not in block
                    and ("**clean_context" not in block)
                ):
                    missing = [name for name in required_context_names if name not in block]
                    if missing:
                        omissions.append(
                            {
                                "line": text.count("\n", 0, index) + 1,
                                "call": call_name[:-1],
                                "missing": missing,
                            }
                        )
                index = end or index + len(call_name)
        return omissions

    state.exception_scanner_clean_context_omissions = exception_scanner_clean_context_omissions
    state.lower_try_source = state.method_source(state.mir_exceptions_source, "_lower_try")
    state.try_finally_body_can_throw_source = state.method_source(
        state.mir_exceptions_source, "_try_finally_body_can_throw_user_exception"
    )
    state.exception_finally_support_predicates_preserve_clean_iterator_context = all(
        name in state.mir_exceptions_source
        for name in (
            "clean_callable_list_iterator_names",
            "clean_callable_set_iterator_names",
            "clean_callable_tuple_iterator_names",
            "clean_callable_dict_view_iterator_names",
            "legacy_callable_boundary_names",
        )
    )
    state.variant_family_value_boundary_sources = (
        "cyc/codegen/calls.py",
        "cyc/codegen/eh.py",
        "cyc/codegen/memory.py",
        "cyc/codegen/value_boundary_retain.py",
        "cyc/codegen/container_cleanup.py",
        "cyc/codegen/callable_storage_meta.py",
    )
    variant_family_value_boundary_raw_checks: dict[str, bool] = {}
    state.variant_family_value_boundary_raw_checks = variant_family_value_boundary_raw_checks
    for source_name in state.variant_family_value_boundary_sources:
        source_text = read_gate_source(COMPILER_GATE_ROOT, source_name)
        variant_family_value_boundary_raw_checks[source_name] = (
            "(HirVariantType, HirUnionType)" in source_text
            or "(HirUnionType, HirVariantType)" in source_text
        )
    state.variant_family_mir_ownership_sources = (
        "cyc/mir/callable_storage_abi.py",
        "cyc/mir/cleanup.py",
        "cyc/mir/expressions.py",
        "cyc/mir/expression_calls.py",
        "cyc/mir/function_params.py",
        "cyc/mir/lvalues.py",
    )
    variant_family_mir_ownership_raw_checks: dict[str, bool] = {}
    state.variant_family_mir_ownership_raw_checks = variant_family_mir_ownership_raw_checks
    for source_name in state.variant_family_mir_ownership_sources:
        source_text = read_gate_source(COMPILER_GATE_ROOT, source_name)
        variant_family_mir_ownership_raw_checks[source_name] = (
            "(HirVariantType, HirUnionType)" in source_text
            or "(HirUnionType, HirVariantType)" in source_text
            or "isinstance(param_type, HirVariantType)" in source_text
        ) and "is_variant_family_type(" not in source_text
    state.variant_family_core_helper_raw_checks = {
        "cyc/mir/type_helpers.py": "HirUnionType"
        in (COMPILER_GATE_ROOT / "cyc/mir/type_helpers.py").read_text()
        or "normalize_variant_type" in (COMPILER_GATE_ROOT / "cyc/mir/type_helpers.py").read_text(),
        "cyc/mir/exceptions.py": "isinstance(typ, HirVariantType)"
        in read_gate_source(COMPILER_GATE_ROOT, "cyc/mir/exceptions.py"),
        "cyc/codegen/vref_wrappers.py": "(HirUnionType, HirVariantType)"
        in read_gate_source(COMPILER_GATE_ROOT, "cyc/codegen/vref_wrappers.py")
        or "(HirVariantType, HirUnionType)"
        in read_gate_source(COMPILER_GATE_ROOT, "cyc/codegen/vref_wrappers.py"),
        "cyc/mir/control_flow.py": "HirUnionType"
        in (COMPILER_GATE_ROOT / "cyc/mir/control_flow.py").read_text()
        or "(HirVrefType, HirVariantType, HirUnionType)"
        in (COMPILER_GATE_ROOT / "cyc/mir/control_flow.py").read_text(),
        "cyc/mir/functions.py": "(HirUnionType, HirVariantType)"
        in read_gate_source(COMPILER_GATE_ROOT, "cyc/mir/functions.py")
        or "(HirVariantType, HirUnionType)"
        in read_gate_source(COMPILER_GATE_ROOT, "cyc/mir/functions.py")
        or "elif isinstance(typ, HirVariantType)"
        in read_gate_source(COMPILER_GATE_ROOT, "cyc/mir/functions.py"),
    }
    state.array_element_metadata_sources = (
        "cyc/mir/array_iterator_loops.py",
        "cyc/mir/array_index_loops.py",
        "cyc/mir/array_membership.py",
        "cyc/mir/lifetimes.py",
        "cyc/mir/lvalues.py",
        "cyc/mir/expression_constructors.py",
    )
    array_element_metadata_raw_checks: dict[str, bool] = {}
    state.array_element_metadata_raw_checks = array_element_metadata_raw_checks
    for source_name in state.array_element_metadata_sources:
        source_text = read_gate_source(COMPILER_GATE_ROOT, source_name)
        array_element_metadata_raw_checks[source_name] = (
            "_callable_storage_child_abi(array" in source_text
            or "elem_metadata = project_callable_storage_fields_for_abi" in source_text
        )
