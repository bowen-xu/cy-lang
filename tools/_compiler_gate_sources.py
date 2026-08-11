"""Read compiler gate source families after implementation decomposition."""

from __future__ import annotations

from pathlib import Path

__all__: list[str] = ["read_gate_source"]


def read_gate_source(root: Path, relative_path: str) -> str:
    """读取 gate 权威源码，并聚合已模块化的实现家族。"""

    source_path = root / relative_path
    fragment_patterns = {
        "cyc/mir/functions.py": "_function_lowering_*.py",
        "cyc/mir/exceptions.py": "_exception_lowering_*.py",
        "cyc/hir/semantic_analysis/call_expressions.py": "_call_expression_inference_*.py",
        "cyc/mir/expression_constructors.py": "_constructor_expression_lowering_*.py",
        "cyc/codegen/calls.py": "_call_codegen_*.py",
        "cyc/mir/expr_utils.py": "_expression_helper_*.py",
        "cyc/codegen/vref_tables.py": "_vref_table_codegen_*.py",
        "cyc/codegen/container_list.py": "list_container_*.py",
        "cyc/mir/variants.py": "_variant_lowering_*.py",
        "cyc/codegen/container_cleanup.py": "container_cleanup_*.py",
        "cyc/codegen/variant.py": "variant_codegen_*.py",
        "cyc/codegen/container_utils.py": "container_runtime_*.py",
        "cyc/mir/expressions.py": "_expression_lowering_*.py",
        "cyc/codegen/types.py": "llvm_type_*.py",
        "cyc/mir/cleanup.py": "cleanup_*.py",
        "cyc/codegen/vref_wrappers.py": "_vref_wrapper_codegen_*.py",
        "cyc/mir/call_attr.py": "attribute_call_*.py",
        "cyc/codegen/memory.py": "memory_*.py",
    }
    pattern = fragment_patterns.get(relative_path)
    fragments = tuple(sorted(source_path.parent.glob(pattern))) if pattern else ()
    if relative_path == "cyc/codegen/types.py":
        fragments = tuple(
            path for path in fragments if path.name != "llvm_type_contracts.py"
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
