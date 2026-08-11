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
    "exception_payload_borrow_solver.py",
    "exception_payload_escape_analysis.py",
    "exception_payload_type_analysis.py",
    "exception_raise_unwind_analysis.py",
    "exception_record_queries.py",
    "exception_payload_guard_analyzer.py",
    "exception_record_alias_queries.py",
    "exception_record_base_queries.py",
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


def read_gate_source(root: Path, relative_path: str) -> str:
    """读取 gate 权威源码，并聚合已模块化的实现家族。"""

    source_path = root / relative_path
    fragment_patterns = {
        "cyc/mir/functions.py": "function_*.py",
        "cyc/mir/exceptions.py": "_exception_lowering_*.py",
        "cyc/mir/expression_constructors.py": "_constructor_expression_lowering_*.py",
        "cyc/codegen/calls.py": "call_codegen_*.py",
        "cyc/mir/expr_utils.py": "_expression_helper_*.py",
        "cyc/codegen/vref_tables.py": "vref_table_codegen_*.py",
        "cyc/codegen/container_list.py": "list_container_*.py",
        "cyc/mir/variants.py": "_variant_lowering_*.py",
        "cyc/codegen/container_cleanup.py": "container_cleanup_*.py",
        "cyc/codegen/variant.py": "variant_codegen_*.py",
        "cyc/codegen/container_utils.py": "container_runtime_*.py",
        "cyc/mir/expressions.py": "_expression_lowering_*.py",
        "cyc/codegen/types.py": "llvm_type_*.py",
        "cyc/mir/cleanup.py": "cleanup_*.py",
        "cyc/codegen/vref_wrappers.py": "vref_wrapper_codegen_*.py",
        "cyc/mir/call_attr.py": "attribute_call_*.py",
        "cyc/codegen/memory.py": "memory_*.py",
    }
    pattern = fragment_patterns.get(relative_path)
    fragments = tuple(sorted(source_path.parent.glob(pattern))) if pattern else ()
    if relative_path == "cyc/hir/semantic_analysis/call_expressions.py":
        fragments = tuple(
            source_path.parent / filename
            for filename in _CALL_EXPRESSION_IMPLEMENTATION_FILES
        )
    if relative_path == "cyc/mir/exceptions.py":
        fragments = (
            *fragments,
            *(
                source_path.parent / filename
                for filename in _EXCEPTION_ANALYSIS_IMPLEMENTATION_FILES
            ),
        )
    if relative_path == "cyc/mir/functions.py":
        fragments = tuple(
            path
            for path in fragments
            if path.name
            not in {"function_contract.py", "function_host.py", "function_params.py"}
        )
    if relative_path == "cyc/codegen/types.py":
        fragments = tuple(
            path for path in fragments if path.name != "llvm_type_contracts.py"
        )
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
            if path.name
            not in {"vref_table_codegen_contracts.py", "vref_table_codegen_host.py"}
        )
    if relative_path == "cyc/mir/cleanup.py":
        fragments = tuple(
            path for path in fragments if path.name != "cleanup_contract.py"
        )
    if relative_path == "cyc/codegen/container_utils.py":
        fragments = tuple(
            path
            for path in fragments
            if path.name
            not in {"container_runtime_contracts.py", "container_runtime_host.py"}
        )
    if relative_path == "cyc/codegen/container_cleanup.py":
        fragments = tuple(
            path
            for path in fragments
            if path.name
            not in {"container_cleanup_contracts.py", "container_cleanup_host.py"}
        )
    if relative_path == "cyc/codegen/container_list.py":
        fragments = tuple(
            path
            for path in fragments
            if path.name
            not in {"list_container_contracts.py", "list_container_host.py"}
        )
    if relative_path == "cyc/codegen/variant.py":
        fragments = tuple(
            path
            for path in fragments
            if path.name
            not in {"variant_codegen_contracts.py", "variant_codegen_host.py"}
        )
    return "\n".join(
        path.read_text(encoding="utf-8") for path in (source_path, *fragments)
    )
