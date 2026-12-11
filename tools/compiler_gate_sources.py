"""Read compiler gate source families after implementation decomposition."""

from __future__ import annotations

from pathlib import Path

__all__: list[str] = ["read_gate_source"]

_CALL_EXPRESSION_IMPLEMENTATION_FILES: tuple[str, ...] = (
    "call_argument_dispatch.py",
    "call_constructors.py",
    "call_destructor_expressions.py",
    "call_destructor_policy.py",
    "call_destructor_raises.py",
    "call_destructor_receivers.py",
    "call_destructor_statements.py",
    "call_destructor_unwind.py",
    "call_dispatch.py",
    "call_generic_classes.py",
    "call_interface_dispatch.py",
    "call_method_resolution.py",
    "call_target_resolution.py",
)
_CODEGEN_DICT_IMPLEMENTATION_FILES: tuple[str, ...] = (
    "dict_container_instruction_dispatch.py",
    "dict_container_metadata_and_types.py",
    "dict_container_retain_and_copy.py",
    "dict_container_runtime_operations.py",
)
_CODEGEN_EH_IMPLEMENTATION_FILES: tuple[str, ...] = (
    "eh_catch_fields.py",
    "eh_invoke_resolution.py",
    "eh_personality_and_landingpad.py",
    "eh_terminator_dispatch.py",
)
_CODEGEN_FUNCTION_IMPLEMENTATION_FILES: tuple[str, ...] = (
    "function_codegen_body.py",
    "function_codegen_declarations.py",
    "function_codegen_terminators.py",
)
_CODEGEN_SET_IMPLEMENTATION_FILES: tuple[str, ...] = (
    "set_container_instruction_dispatch.py",
    "set_container_metadata_and_types.py",
    "set_container_retain_and_copy.py",
)
_CONSTRUCTOR_EXPRESSION_IMPLEMENTATION_FILES: tuple[str, ...] = (
    "constructor_expression_callable_abi_collections.py",
    "constructor_expression_callable_abi_tuples.py",
    "constructor_expression_container_literals.py",
    "constructor_expression_container_metadata_candidates.py",
    "constructor_expression_container_metadata_consensus.py",
    "constructor_expression_reference_addresses.py",
    "constructor_expression_set_array_literals.py",
    "constructor_expression_tuple_literals.py",
    "constructor_expression_variant_references.py",
)
_EXCEPTION_ANALYSIS_IMPLEMENTATION_FILES: tuple[str, ...] = (
    "exception_body_unwind_analysis.py",
    "exception_catch_binding_analysis.py",
    "exception_catch_body_analysis.py",
    "exception_catch_payload_fields.py",
    "exception_catch_statement_analysis.py",
    "exception_constructor_cleanup.py",
    "exception_effect_summary.py",
    "exception_finally_body_analysis.py",
    "exception_finally_loop_analysis.py",
    "exception_finally_nested_analysis.py",
    "exception_finally_return_analysis.py",
    "exception_finally_shape_analysis.py",
    "exception_finally_unwind_analysis.py",
    "exception_nested_try_unwind_analysis.py",
    "exception_payload_borrow_analysis.py",
    "exception_payload_alias_queries.py",
    "exception_payload_borrow_aliases.py",
    "exception_payload_borrow_analysis.py",
    "exception_payload_borrow_returns.py",
    "exception_payload_borrow_solver.py",
    "exception_payload_escape_analysis.py",
    "exception_payload_type_analysis.py",
    "exception_raise_unwind_analysis.py",
    "exception_record_queries.py",
    "exception_payload_guard_analyzer.py",
    "exception_record_alias_queries.py",
    "exception_record_base_queries.py",
    "exception_record_container_flow.py",
    "exception_record_flow_analyzer.py",
    "exception_catch_payload_cleanup.py",
    "exception_finally_cleanup_lowering.py",
    "exception_finally_cleanup_regions.py",
    "exception_payload_cleanup.py",
    "exception_raise_callable_context.py",
    "exception_raise_constructor_cleanup.py",
    "exception_raise_dispatch.py",
    "exception_raise_fast_path_primitives.py",
    "exception_raise_object_construction.py",
    "exception_raise_zero_cost_support.py",
    "exception_reraise_transfer.py",
    "exception_statement_unwind_analysis.py",
    "exception_try_catch_lowering.py",
    "exception_try_callable_context.py",
    "exception_try_except_unwind_analysis.py",
    "exception_try_finally_fast_path.py",
    "exception_try_finally_shape_analysis.py",
    "exception_try_finally_unwind_analysis.py",
    "exception_try_orchestration.py",
    "exception_try_shape_analysis.py",
    "exception_unwind_call_analysis.py",
    "exception_unwind_callable_dispatch.py",
    "exception_unwind_target_analysis.py",
    "exception_unwind_traversal.py",
    "exception_zero_cost_call_analysis.py",
    "exception_zero_cost_statement_support.py",
)
_EXPRESSION_HELPER_IMPLEMENTATION_FILES: tuple[str, ...] = (
    "expression_callable_child_projection.py",
    "expression_container_metadata_application.py",
    "expression_container_signature_metadata.py",
    "expression_projected_metadata.py",
    "expression_result_storage.py",
    "expression_scalar_operators.py",
    "expression_signature_metadata.py",
    "expression_value_context.py",
)
_EXPRESSION_LOWERING_IMPLEMENTATION_FILES: tuple[str, ...] = (
    "expression_binary_operators.py",
    "expression_dispatch_values.py",
    "expression_ternary_subscript.py",
    "expression_unary_attributes.py",
)
_VARIANT_LOWERING_IMPLEMENTATION_FILES: tuple[str, ...] = (
    "interface_type_object_constructors.py",
    "type_object_constructor_dispatch.py",
    "type_object_static_calls.py",
    "type_object_static_dispatch.py",
    "variant_member_calls.py",
    "variant_method_calls.py",
    "variant_type_object_constructors.py",
)

_EXPLICIT_IMPLEMENTATION_FILES: dict[str, tuple[str, ...]] = {
    "cyc/codegen/container_dict.py": _CODEGEN_DICT_IMPLEMENTATION_FILES,
    "cyc/codegen/eh.py": _CODEGEN_EH_IMPLEMENTATION_FILES,
    "cyc/codegen/functions.py": _CODEGEN_FUNCTION_IMPLEMENTATION_FILES,
    "cyc/codegen/container_set.py": _CODEGEN_SET_IMPLEMENTATION_FILES,
    "cyc/hir/semantic_analysis/call_expressions.py": (_CALL_EXPRESSION_IMPLEMENTATION_FILES),
    "cyc/mir/exceptions.py": _EXCEPTION_ANALYSIS_IMPLEMENTATION_FILES,
    "cyc/mir/expr_utils.py": _EXPRESSION_HELPER_IMPLEMENTATION_FILES,
    "cyc/mir/expression_constructors.py": (_CONSTRUCTOR_EXPRESSION_IMPLEMENTATION_FILES),
    "cyc/mir/expressions.py": _EXPRESSION_LOWERING_IMPLEMENTATION_FILES,
    "cyc/mir/variants.py": _VARIANT_LOWERING_IMPLEMENTATION_FILES,
}


def read_gate_source(root: Path, relative_path: str) -> str:
    """Read the authoritative gate source and aggregate modularized implementation families."""

    source_path = root / relative_path
    fragment_patterns = {
        "cyc/mir/functions.py": "function_*.py",
        "cyc/codegen/calls.py": "call_codegen_*.py",
        "cyc/codegen/vref_tables.py": "vref_table_codegen_*.py",
        "cyc/codegen/container_list.py": "list_container_*.py",
        "cyc/codegen/container_cleanup.py": "container_cleanup_*.py",
        "cyc/codegen/variant.py": "variant_codegen_*.py",
        "cyc/codegen/container_utils.py": "container_runtime_*.py",
        "cyc/codegen/types.py": "llvm_type_*.py",
        "cyc/mir/cleanup.py": "cleanup_*.py",
        "cyc/codegen/vref_wrappers.py": "vref_wrapper_codegen_*.py",
        "cyc/mir/call_attr.py": "attribute_call_*.py",
        "cyc/codegen/memory.py": "memory_*.py",
    }
    pattern = fragment_patterns.get(relative_path)
    fragments = tuple(sorted(source_path.parent.glob(pattern))) if pattern else ()
    implementation_files = _EXPLICIT_IMPLEMENTATION_FILES.get(relative_path)
    if implementation_files is not None:
        fragments = tuple(source_path.parent / filename for filename in implementation_files)
    if relative_path == "cyc/mir/functions.py":
        fragments = tuple(
            path
            for path in fragments
            if path.name not in {"function_contract.py", "function_host.py", "function_params.py"}
        )
    if relative_path == "cyc/codegen/types.py":
        fragments = tuple(path for path in fragments if path.name != "llvm_type_contracts.py")
    if relative_path == "cyc/codegen/calls.py":
        fragments = tuple(
            path
            for path in fragments
            if path.name not in {"call_codegen_contracts.py", "call_codegen_host.py"}
        )
    if relative_path == "cyc/codegen/vref_wrappers.py":
        fragments = tuple(
            path
            for path in fragments
            if path.name
            not in {"vref_wrapper_codegen_contracts.py", "vref_wrapper_codegen_host.py"}
        )
    if relative_path == "cyc/codegen/vref_tables.py":
        fragments = tuple(
            path
            for path in fragments
            if path.name not in {"vref_table_codegen_contracts.py", "vref_table_codegen_host.py"}
        )
    if relative_path == "cyc/mir/cleanup.py":
        fragments = tuple(
            path
            for path in fragments
            if path.name not in {"cleanup_contract.py", "cleanup_host.py"}
        )
    if relative_path == "cyc/codegen/container_utils.py":
        fragments = tuple(
            path
            for path in fragments
            if path.name not in {"container_runtime_contracts.py", "container_runtime_host.py"}
        )
    if relative_path == "cyc/codegen/container_cleanup.py":
        fragments = tuple(
            path
            for path in fragments
            if path.name not in {"container_cleanup_contracts.py", "container_cleanup_host.py"}
        )
    if relative_path == "cyc/codegen/container_list.py":
        fragments = tuple(
            path
            for path in fragments
            if path.name not in {"list_container_contracts.py", "list_container_host.py"}
        )
    if relative_path == "cyc/codegen/variant.py":
        fragments = tuple(
            path
            for path in fragments
            if path.name not in {"variant_codegen_contracts.py", "variant_codegen_host.py"}
        )
    return "\n".join(path.read_text(encoding="utf-8") for path in (source_path, *fragments))
