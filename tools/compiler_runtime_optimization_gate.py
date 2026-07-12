"""Run the compiler/runtime optimization release gate."""

from __future__ import annotations

import argparse
import importlib
import json
import math
import os
import re
import runpy
import statistics
import subprocess
import sys
import tempfile
import textwrap
from dataclasses import dataclass
from pathlib import Path
from types import ModuleType, SimpleNamespace
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from cyc.optimization import llvm_global_name_reference_pattern, matched_llvm_global_name
from cyc.mir.exception_abi import ALLOWED_LEGACY_EXCEPTION_ABI_BOUNDARY_REASONS


# Keep this pinned scanner expression visible at the stable facade: a source
# audit verifies that child access cannot bypass the recursive ABI accessor.
_CALLABLE_STORAGE_CHILD_ACCESSOR_PATTERN = (
    r"\.children\b|getattr\([^)]*,\s*[\"']children[\"']"
)


def _compiler_gate_step_module(name: str) -> ModuleType:
    """Load one phased guard implementation and expose gate-level helpers."""

    module = importlib.import_module(f"tools._compiler_gate_steps.{name}")
    # Step modules intentionally depend on this stable facade so existing test
    # patches and source-reading helpers remain effective after decomposition.
    for global_name, value in tuple(globals().items()):
        if global_name not in {"run", "state"} and not global_name.startswith("__"):
            setattr(module, global_name, value)
    return module


def _run_compiler_gate_step(state: SimpleNamespace, name: str) -> Any:
    """Run one guard phase against the shared explicit state object."""

    return _compiler_gate_step_module(name).run(state)


def _run_compiler_gate_steps(state: SimpleNamespace, names: tuple[str, ...]) -> None:
    """Step 1..N: execute ordered guard phases within the current workspace."""

    for name in names:
        _run_compiler_gate_step(state, name)


def _run_compiler_gate_schema_validator(
    name: str,
    summary: dict[str, Any],
) -> str | None:
    """Validate one independently reviewable summary-schema section."""

    module = importlib.import_module(f"tools._compiler_gate_schema.{name}")
    for global_name, value in tuple(globals().items()):
        if global_name != "validate" and not global_name.startswith("__"):
            setattr(module, global_name, value)
    return module.validate(summary)


def _read_gate_source(root: Path, relative_path: str) -> str:
    """读取 gate 权威源码，并聚合已模块化的 MIR lowering 家族。"""

    source_path = root / relative_path
    fragments: tuple[Path, ...] = ()
    if relative_path == "cyc/mir/functions.py":
        fragments = tuple(sorted(source_path.parent.glob("_function_lowering_*.py")))
    elif relative_path == "cyc/mir/exceptions.py":
        fragments = tuple(sorted(source_path.parent.glob("_exception_lowering_*.py")))
    elif relative_path == "cyc/hir/semantic_analysis/call_expressions.py":
        fragments = tuple(sorted(source_path.parent.glob("_call_expression_inference_*.py")))
    elif relative_path == "cyc/mir/expression_constructors.py":
        fragments = tuple(sorted(source_path.parent.glob("_constructor_expression_lowering_*.py")))
    elif relative_path == "cyc/codegen/calls.py":
        fragments = tuple(sorted(source_path.parent.glob("_call_codegen_*.py")))
    elif relative_path == "cyc/mir/expr_utils.py":
        fragments = tuple(sorted(source_path.parent.glob("_expression_helper_*.py")))
    elif relative_path == "cyc/codegen/vref_tables.py":
        fragments = tuple(sorted(source_path.parent.glob("_vref_table_codegen_*.py")))
    elif relative_path == "cyc/codegen/container_list.py":
        fragments = tuple(sorted(source_path.parent.glob("_list_container_codegen_*.py")))
    elif relative_path == "cyc/mir/variants.py":
        fragments = tuple(sorted(source_path.parent.glob("_variant_lowering_*.py")))
    elif relative_path == "cyc/codegen/container_cleanup.py":
        fragments = tuple(sorted(source_path.parent.glob("_container_cleanup_codegen_*.py")))
    elif relative_path == "cyc/codegen/variant.py":
        fragments = tuple(sorted(source_path.parent.glob("_variant_codegen_*.py")))
    elif relative_path == "cyc/codegen/container_utils.py":
        fragments = tuple(sorted(source_path.parent.glob("_container_runtime_*.py")))
    elif relative_path == "cyc/mir/expressions.py":
        fragments = tuple(sorted(source_path.parent.glob("_expression_lowering_*.py")))
    elif relative_path == "cyc/codegen/types.py":
        fragments = tuple(sorted(source_path.parent.glob("_llvm_type_codegen_*.py")))
    elif relative_path == "cyc/mir/cleanup.py":
        fragments = tuple(sorted(source_path.parent.glob("_cleanup_lowering_*.py")))
    elif relative_path == "cyc/codegen/vref_wrappers.py":
        fragments = tuple(sorted(source_path.parent.glob("_vref_wrapper_codegen_*.py")))
    elif relative_path == "cyc/mir/call_attr.py":
        fragments = tuple(sorted(source_path.parent.glob("_attribute_call_lowering_*.py")))
    elif relative_path == "cyc/codegen/memory.py":
        fragments = tuple(sorted(source_path.parent.glob("_memory_codegen_*.py")))
    return "\n".join(path.read_text(encoding="utf-8") for path in (source_path, *fragments))

DEFAULT_CY_GLOBS = (
    "*.cy",
    "builtins/*.cy",
    "examples/**/*.cy",
    "web/examples/**/*.cy",
)
DEFAULT_EXTRA_IR_GUARD_OPTS = ("-O1", "-O2")
REQUIRED_GATE_COMMANDS = (
    "exception_abi",
    "fibonacci",
    "primitive_support",
    "callable_storage_abi",
    "destructor_policy",
)
REQUIRED_PRIMITIVE_OPERATOR_OPTIMIZED_RESIDUAL_OPTS = ("-O1", "-O2", "-O3")
REQUIRED_REMOVED_LEGACY_EXCEPTION_ABI_IMPORTS = (
    "append_exception_state_args",
    "except_binding_state",
    "except_binding_state_slot",
    "exception_lowering_mode_for_zero_cost_support",
    "exception_state_field",
    "exception_state_field_index",
    "exception_state_field_type",
    "exception_state_param_type",
    "exception_state_slots",
    "exception_state_slot",
    "exception_state_value_type",
    "EXCEPTION_STATE_FIELDS",
    "EXCEPTION_STATE_TYPE_NAME",
    "hir_function_allows_explicit_exception_state_abi",
    "hir_method_allows_explicit_exception_state_abi",
    "hir_function_uses_explicit_exception_abi_for_mode",
    "hidden_exception_param_vars",
    "set_except_binding_state",
    "uses_explicit_exception_state_abi",
)
REQUIRED_REMOVED_LEGACY_EXCEPTION_ABI_FUNCTION_DEFS = (
    "_collect_legacy_callable_exception_abi_function_names",
    "_call_site_should_use_explicit_exception_abi",
    "_function_exception_lowering_mode",
    "_function_requires_explicit_exception_state_fallback",
    "_set_explicit_exception_state_abi_marker",
    "exception_state_param_type",
    "exception_state_value_type",
    "hir_function_allows_explicit_exception_state_abi",
    "hir_method_allows_explicit_exception_state_abi",
    "hir_function_uses_explicit_exception_abi_for_mode",
    "set_except_binding_state",
)
REQUIRED_REMOVED_LEGACY_EXCEPTION_ABI_INTERNAL_SYMBOLS = (
    "_legacy_callable_exception_abi_function_names",
    "_collect_legacy_callable_exception_abi_function_names",
    "_call_arg_needs_legacy_to_clean_callable_adapter",
    "_adapt_clean_callable_to_legacy_slot_if_needed",
    "_clean_callable_adapter_copy_fn",
    "_clean_callable_adapter_env_type",
    "_clean_callable_adapter_release_fn",
    "_clean_callable_legacy_adapter_fn",
    "_emit_legacy_callable_adapter_exception_check",
    "_emit_legacy_callable_to_clean_callable_value",
    "_emit_clean_callable_to_legacy_callable_intrinsic",
    "_emit_clean_callable_to_legacy_callable_value",
    "hir_function_allows_explicit_exception_state_abi",
    "hir_method_allows_explicit_exception_state_abi",
    "hir_function_uses_explicit_exception_abi_for_mode",
    "_emit_vref_clean_wrapper_legacy_actual_exception_check",
    "_emit_vref_clean_wrapper_bridge_exception_check",
    "_emit_vref_legacy_slot_clean_target_adapter",
    "_emit_vref_legacy_wrapper_clean_target_bridge",
    "_vref_legacy_slot_function_type",
    "_vref_legacy_slot_unsupported_stub",
    "_vref_legacy_wrapper_or_unsupported_stub",
    "_vref_wrapper_function_type",
    "_vref_legacy_slot_needs_retired_callable_adapter",
    "_vref_legacy_slot_type_needs_retired_callable_adapter",
    "_vref_wrapper",
    "__cy_unimplemented_",
    "_function_exception_lowering_mode",
    "_lower_explicit_state_try",
    "_bind_exception_state_param_slots",
    "_bind_exception_state_field_slots",
    "_load_exception_state_type_id",
    "_load_exception_state_message",
    "_exception_state_payload_class_name",
    "_emit_except_dispatch",
    "_bind_except_as_name",
    "_bind_user_exception_as_name",
    "_bind_exception_record_as_name",
    "_emit_explicit_exception_state_check_after_call",
    "_alloc_exception_state",
    "_exception_state_object_value",
    "ExceptionBindingStateSlots",
    "LegacyExplicitStateSlots",
    "EXCEPTION_STATE_FIELDS",
    "_llvm_direct_function_type",
    "_llvm_function_type",
    "_llvm_callable_type",
    "_mir_function_uses_explicit_exception_state_abi",
    "_mir_function_uses_authorized_legacy_exception_state_shim",
    "_hidden_exception_param_vars",
    "HiddenLegacyExplicitStateParam",
    "EXC_STATE_PARAM",
    "EXCEPTION_STATE_TYPE_NAME",
    "allow_legacy_exception_state_shim",
    "_current_function_uses_explicit_exception_state_abi",
    "_legacy_exception_state_for_current_function",
    "_alloc_local_exception_state",
    "_trap_if_hash_callback_raised",
    "_legacy_callable_adapter_copy_fn",
    "_legacy_callable_adapter_env_type",
    "_legacy_callable_adapter_release_fn",
    "_legacy_callable_clean_adapter_fn",
    "_set_explicit_exception_state_abi_marker",
    "__cy_legacy_callable_adapter_copy_",
    "__cy_legacy_callable_adapter_release_",
    "__cy_legacy_callable_clean_adapter_",
    "__cy_clean_callable_adapter_copy_",
    "__cy_clean_callable_adapter_release_",
    "__cy_clean_callable_legacy_adapter_",
    "__cy_vref_wrap_",
    "bridge_exception_slots",
    "clean_callable_legacy_adapter",
    "clean_callable_legacy_adapter_caught",
    "clean_callable_legacy_adapter_landing",
    "clean_callable_legacy_adapter_lp",
    "clean_callable_legacy_adapter_ok",
    "_clean_callable_to_legacy_callable",
    "legacy_callable_adapter_exc_flag",
    "legacy_callable_adapter_exception_object",
    "legacy_callable_adapter_has_exception",
    "legacy_callable_adapter_ok",
    "legacy_callable_adapter_throw",
    "legacy_callable_bridge",
    "legacy_callable_exception_abi_names",
    "legacy_state_for_clean_target",
    "hash_cb_exc_state",
    "hash_cb_exc_value",
    "hash_cb_has_exc",
    "eq_cb_exc_value",
    "eq_cb_has_exc",
    "legacy_actual_exception_slots",
    "legacy_slot_state_for_clean_target",
    "vref_bridge_exc_flag",
    "vref_bridge_exception_object",
    "vref_bridge_has_exception",
    "vref_bridge_ok",
    "vref_bridge_throw",
    "vref_legacy_bridge",
    "vref_legacy_bridge_caught",
    "vref_legacy_bridge_landing",
    "vref_legacy_bridge_lp",
    "vref_legacy_bridge_ok",
    "vref_legacy_bridge_result",
    "vref_legacy_actual_adapter_exc_flag",
    "vref_legacy_actual_adapter_exception_object",
    "vref_legacy_actual_adapter_has_exception",
    "vref_legacy_actual_adapter_ok",
    "vref_legacy_actual_adapter_throw",
    "vref_legacy_slot_adapter",
    "vref_legacy_slot_adapter_caught",
    "vref_legacy_slot_adapter_landing",
    "vref_legacy_slot_adapter_lp",
    "vref_legacy_slot_adapter_ok",
    "vref_legacy_slot_adapter_result",
)
REQUIRED_CENTRALIZED_LEGACY_EXCEPTION_ABI_ELIGIBILITY_APIS = (
    "_current_function_uses_zero_cost_call_cleanup",
    "_mir_function_uses_zero_cost_exception_abi",
    "_current_function_uses_zero_cost_exception_abi",
)
REQUIRED_REMAINING_LEGACY_CALLABLE_ADAPTER_SYMBOLS: tuple[str, ...] = ()
UNPROVEN_FULL_GOAL_REQUIREMENTS = (
    "full zero-cost exception coverage for every currently unsupported language boundary",
    "complete user exception payload ownership, ref-escape, and cleanup semantics",
    "complete destructor exception propagation beyond the current direct-helper slice",
    "full recursive callable/vref/container storage ABI consumption across lvalue, subscript, copy, cleanup, and codegen",
    "complete externalized dependency and module lifecycle ownership cleanup matrix outside the audited sample set",
)
MAINLINE_COMPLETION_STATEMENT = (
    "Audited compiler/runtime mainline is clean for the tracked corpus: ordinary functions, direct calls, "
    "basic raise/try/except/finally slices, Fibonacci hot path, and registry-derived inline primitives are guarded. "
    "Remaining work is long-tail language-boundary migration and semantic completion, not the old hidden-state "
    "ABI as a default hot-path fallback."
)
REMAINING_WORK_BANDS = (
    {
        "band": "S",
        "scope": "tightening gates and removing small dead legacy inventory",
        "estimate": "hours to 1 day per slice",
    },
    {
        "band": "M",
        "scope": "one unsupported language boundary with executable and IR coverage",
        "estimate": "1-3 days per boundary",
    },
    {
        "band": "L",
        "scope": "full semantic model changes such as payload ownership transfer, destructor unwinding, or broad recursive storage migration",
        "estimate": "1-2+ weeks per subsystem",
    },
)
REMAINING_MAINLINE_TRACKS = (
    {
        "track": "dynamic_dispatch_storage_abi",
        "goal": "make callable/vref/container storage use recursive clean metadata end to end",
        "next_slice_shape": "pick one storage projection or cleanup boundary, prove clean IR, then add it to the callable_storage_abi gate",
        "avoid": "adding another fixed-depth metadata field unless recursive metadata cannot represent the case yet",
    },
    {
        "track": "exception_payload_ownership",
        "goal": "complete user exception payload lifetime, record-view aliasing, and ref-escape rules",
        "next_slice_shape": "open one payload access pattern with executable tests and a negative escape test",
        "avoid": "turning ambiguous payload aliases into implicit legacy-state fallbacks",
    },
    {
        "track": "destructor_unwind_policy",
        "goal": "define and implement destructor exception propagation beyond the current statically proven helper slice",
        "next_slice_shape": "only widen a destructor boundary when ownership and cleanup ordering are explicit",
        "avoid": "treating arbitrary dynamic calls from __del__ as supported before the unwind policy is settled",
    },
    {
        "track": "external_lifecycle_cleanup",
        "goal": "prove imported module, module-global, and dependency cleanup matrices without hidden exception state",
        "next_slice_shape": "add one lifecycle ownership matrix case and lock both normal and unwind cleanup IR",
        "avoid": "using externalized dependency handling as a back door for broad fallback logic",
    },
)
REMAINING_TRACK_COMPLETION_BLOCKERS = {
    "dynamic_dispatch_storage_abi": (
        {
            "id": "recursive_storage_full_coverage_matrix",
            "description": "replace representative recursive storage samples with an explicit lvalue/subscript/copy/cleanup/codegen coverage matrix",
            "close_when": "the matrix enumerates final recursive storage requirements and every required cell is proved by gate evidence",
        },
        {
            "id": "legacy_storage_diagnostic_boundaries",
            "description": "prove unsupported legacy callable/vref storage boundaries are diagnostics, not hidden-state fallback paths",
            "close_when": "legacy callable/vref storage boundaries are covered by diagnostics or migration tests and cannot generate hidden-state ABI",
        },
    ),
    "exception_payload_ownership": (
        {
            "id": "borrowed_payload_ref_ownership_model",
            "description": "define the final borrowed payload ref ownership model, including allowed read-only use and rejected escapes",
            "close_when": "allowed payload reads and rejected escapes are specified, tested, and represented in the payload matrix",
        },
        {
            "id": "payload_cleanup_alias_lifetime",
            "description": "prove payload cleanup and alias lifetime rules for every supported catch binding shape",
            "close_when": "cleanup and alias lifetime behavior is verified for supported catch bindings and ambiguous escapes remain diagnostic boundaries",
        },
    ),
    "destructor_unwind_policy": (
        {
            "id": "complete_destructor_exception_policy",
            "description": "define the complete destructor exception propagation policy, including nested cleanup and terminate boundaries",
            "close_when": "destructor propagation, nested cleanup, active-unwind double-exception, and terminate boundaries are specified and tested",
        },
        {
            "id": "destructor_dynamic_and_alias_boundaries",
            "description": "separate supported static helper propagation from dynamic calls and ownership-ambiguous receiver aliases",
            "close_when": "dynamic calls and ownership-ambiguous aliases are either supported with cleanup ordering evidence or rejected by diagnostics",
        },
    ),
    "external_lifecycle_cleanup": (
        {
            "id": "external_lifecycle_full_ownership_matrix",
            "description": "turn imported dependency/module-global cleanup samples into an explicit lifecycle ownership matrix",
            "close_when": "the matrix enumerates final external lifecycle ownership requirements and every required cell is proved by gate evidence",
        },
        {
            "id": "external_lifecycle_no_hidden_state_entries",
            "description": "prove normal, rollback, scope-exit, by-value parameter, and unwind cleanup entries without hidden state",
            "close_when": "all external lifecycle entry classes are verified to use clean signatures, cleanup IR, and no hidden-state fallback",
        },
    ),
}
PAYLOAD_OWNERSHIP_COMPLETION_MATRIX = {
    "escape_sinks": (
        "persistent_storage",
        "helper_call_arguments",
        "recursive_return_types",
    ),
    "read_only_helper_inputs": (
        "read_only_helper_arguments",
        "read_only_helper_keyword_arguments",
        "read_only_helper_payload_ref_containers",
    ),
    "borrowed_return_immediate_use": (
        "read_only_helper_borrowed_return",
        "read_only_helper_borrowed_return_alias",
        "read_only_helper_borrowed_return_alias_chain",
        "read_only_helper_borrowed_return_branch",
        "read_only_helper_borrowed_return_call_alias",
        "read_only_helper_borrowed_return_chain",
        "read_only_helper_borrowed_return_keyword_chain",
        "read_only_helper_borrowed_return_method_chain",
        "read_only_helper_borrowed_container_return",
    ),
    "receiver_methods": (
        "read_only_method_receivers",
        "read_only_method_borrowed_return",
        "read_only_method_borrowed_container_return",
    ),
    "record_view_containers": (
        "exception_record_container_read_only_helper",
    ),
    "local_alias_lifetime": (
        "local_container_mutation",
        "local_object_field_alias",
        "local_alias_groups",
        "statement_scoped_alias_info",
    ),
    "function_level_enforcement": (
        "function_level_gate",
    ),
}
DESTRUCTOR_POLICY_COMPLETION_MATRIX = {
    "direct_and_static_helper_propagation": (
        "allows_direct_raise",
        "allows_direct_user_exception_constructor_raise",
        "allows_direct_exception_propagating_call",
        "allows_user_exception_constructor_helper_call",
        "allows_staticmethod_exception_propagating_call",
        "allows_nested_staticmethod_exception_propagating_call",
    ),
    "self_receiver_propagation": (
        "allows_self_method_exception_propagating_call",
        "allows_self_ref_method_exception_propagating_call",
        "allows_branch_local_self_ref_alias_exception_propagating_call",
        "allows_self_cref_method_exception_propagating_call",
        "allows_nested_self_method_exception_propagating_call",
        "allows_nested_self_ref_method_exception_propagating_call",
        "allows_nested_self_cref_method_exception_propagating_call",
        "allows_self_field_method_exception_propagating_call",
        "allows_nested_self_field_method_exception_propagating_call",
    ),
    "local_constructor_receiver_propagation": (
        "allows_local_constructor_method_exception_propagating_call",
        "allows_nested_helper_local_constructor_method_exception_propagating_call",
        "allows_nested_helper_local_constructor_field_method_exception_propagating_call",
        "allows_nested_helper_local_constructor_field_alias_exception_propagating_call",
        "allows_local_constructor_field_method_exception_propagating_call",
        "allows_local_constructor_field_alias_exception_propagating_call",
        "allows_local_constructor_alias_exception_propagating_call",
        "allows_nested_helper_local_constructor_alias_exception_propagating_call",
    ),
    "proof_invalidation": (
        "rejects_control_flow_invalidated_self_ref_alias",
        "for_target_shadowing_invalidates_body_receiver_proofs",
        "allows_outer_receiver_after_scoped_for_target",
        "match_pattern_bindings_invalidate_receiver_proofs",
        "match_pattern_bindings_clear_flow_receiver_proofs",
        "rejects_for_target_shadowed_receiver",
        "rejects_match_pattern_binding_shadowed_receiver",
        "rejects_nested_helper_match_pattern_binding_shadowed_receiver",
    ),
    "restricted_boundaries": (
        "rejects_self_alias_exception_propagating_call",
        "rejects_hidden_helper_restricted_boundary",
        "rejects_hidden_try_finally_restricted_boundary",
        "rejects_hidden_manual_del_restricted_boundary",
        "rejects_hidden_staticmethod_restricted_boundary",
        "rejects_hidden_nested_staticmethod_restricted_boundary",
        "rejects_hidden_nested_self_method_restricted_boundary",
        "rejects_hidden_self_field_method_restricted_boundary",
        "rejects_cleanup_owning_nested_helper_local_constructor_field_alias",
        "rejects_cleanup_owning_constructor",
    ),
    "no_unwind_helpers": (
        "allows_static_no_unwind_constructor",
        "clean_no_unwind_helper",
    ),
}


def _guard_check_evidence(summary: dict[str, Any] | None) -> dict[str, Any]:
    checks = (summary or {}).get("checks")
    failing_checks = (
        sorted(name for name, value in checks.items() if value is not True)
        if isinstance(checks, dict)
        else []
    )
    return {
        "guard_present": bool(summary),
        "guard_passed": (summary or {}).get("passed") is True,
        "check_count": len(checks) if isinstance(checks, dict) else 0,
        "failing_checks": failing_checks,
        "checks_all_true": isinstance(checks, dict) and bool(checks) and not failing_checks,
    }


def _payload_guard_stage_evidence(exception_summary: dict[str, Any] | None) -> dict[str, Any]:
    guard = ((exception_summary or {}).get("user_exception_payload_escape_guard") or {})
    evidence = _guard_check_evidence(guard)
    checks = guard.get("checks") if isinstance(guard, dict) else None
    if isinstance(checks, dict):
        categorized_checks = {
            check_name
            for check_names in PAYLOAD_OWNERSHIP_COMPLETION_MATRIX.values()
            for check_name in check_names
        }
        matrix: dict[str, Any] = {}
        for category, check_names in PAYLOAD_OWNERSHIP_COMPLETION_MATRIX.items():
            missing = sorted(check_name for check_name in check_names if check_name not in checks)
            failing = sorted(
                check_name for check_name in check_names if checks.get(check_name) is not True
            )
            matrix[category] = {
                "check_count": len(check_names),
                "passed_count": len(check_names) - len(set(missing) | set(failing)),
                "missing_checks": missing,
                "failing_checks": failing,
                "passed": not missing and not failing,
            }
        evidence["completion_matrix"] = matrix
        evidence["matrix_missing_checks"] = sorted(categorized_checks - set(checks))
        evidence["matrix_uncategorized_checks"] = sorted(set(checks) - categorized_checks)
        evidence["matrix_complete"] = (
            not evidence["matrix_missing_checks"]
            and not evidence["matrix_uncategorized_checks"]
            and all(category["passed"] for category in matrix.values())
        )
    else:
        evidence["completion_matrix"] = {}
        evidence["matrix_missing_checks"] = []
        evidence["matrix_uncategorized_checks"] = []
        evidence["matrix_complete"] = False
    evidence["missing_patterns_empty"] = guard.get("missing_patterns") == {}
    return evidence


def _destructor_policy_stage_evidence(summary: dict[str, Any] | None) -> dict[str, Any]:
    evidence = _guard_check_evidence(summary)
    checks = (summary or {}).get("checks")
    if isinstance(checks, dict):
        categorized_checks = {
            check_name
            for check_names in DESTRUCTOR_POLICY_COMPLETION_MATRIX.values()
            for check_name in check_names
        }
        matrix: dict[str, Any] = {}
        for category, check_names in DESTRUCTOR_POLICY_COMPLETION_MATRIX.items():
            missing = sorted(check_name for check_name in check_names if check_name not in checks)
            failing = sorted(
                check_name for check_name in check_names if checks.get(check_name) is not True
            )
            matrix[category] = {
                "check_count": len(check_names),
                "passed_count": len(check_names) - len(set(missing) | set(failing)),
                "missing_checks": missing,
                "failing_checks": failing,
                "passed": not missing and not failing,
            }
        evidence["completion_matrix"] = matrix
        evidence["matrix_missing_checks"] = sorted(categorized_checks - set(checks))
        evidence["matrix_uncategorized_checks"] = sorted(set(checks) - categorized_checks)
        evidence["matrix_complete"] = (
            not evidence["matrix_missing_checks"]
            and not evidence["matrix_uncategorized_checks"]
            and all(category["passed"] for category in matrix.values())
        )
    else:
        evidence["completion_matrix"] = {}
        evidence["matrix_missing_checks"] = []
        evidence["matrix_uncategorized_checks"] = []
        evidence["matrix_complete"] = False
    return evidence


def _callable_storage_matrix_category(check_name: str) -> str | None:
    if check_name in {
        "recursive_model_present",
        "deep_shape_exceeds_fixed_depth_adapter",
        "nested_dict_shape_stays_recursive_without_fixed_projection",
        "representative_projection_fields",
        "recursive_child_accessor_is_centralized",
        "recursive_child_accessor_external_indexing_removed",
    }:
        return "recursive_model_core"
    if (
        check_name.startswith("array_")
        or check_name.startswith("ref_")
        or check_name.startswith("cref_")
        or check_name.startswith("new_array_")
        or check_name.startswith("function_array_")
        or check_name.startswith("function_ref_")
        or check_name.startswith("ptr_add_")
        or check_name.startswith("raw_alloc_")
        or "_array_" in check_name
        or "_ref_" in check_name
        or "_cref_" in check_name
    ):
        return "array_ref_storage"
    if (
        check_name.startswith("variant_")
        or check_name.startswith("union_")
        or check_name.startswith("function_variant_")
        or check_name.startswith("function_union_")
        or "_variant_" in check_name
        or "_union_" in check_name
    ):
        return "variant_union_storage"
    if (
        check_name.startswith("type_object_")
        or check_name.startswith("vref_dynamic_")
        or check_name.startswith("variant_method_")
        or check_name.startswith("dynamic_dispatch_")
        or check_name.startswith("vref_clean_wrapper_")
        or check_name.startswith("vref_extract_")
        or check_name.startswith("vref_callable_")
        or check_name.startswith("vref_dispatch_")
        or check_name.startswith("runtime_vref_")
        or check_name.startswith("method_dispatch_")
        or check_name.startswith("vref_method_")
        or check_name.startswith("vref_wrapper_")
    ):
        return "dynamic_dispatch"
    if (
        "value_boundary" in check_name
        or "value_retain" in check_name
        or check_name.endswith("_argument_consumes_recursive_abi")
        or check_name.startswith("call_argument_")
        or check_name.startswith("invoke_argument_")
        or check_name.startswith("return_copy_")
        or check_name.startswith("store_source_")
        or check_name.startswith("store_target_")
        or check_name.startswith("object_lifecycle_constructor_argument_")
    ):
        return "value_boundaries"
    if (
        check_name.startswith("codegen_")
        or check_name.startswith("mir_")
        or check_name.startswith("container_")
        or check_name.startswith("tuple_")
        or check_name.startswith("iterator_")
        or check_name.startswith("exception_")
        or check_name.startswith("legacy_")
        or check_name.startswith("callable_")
        or check_name.startswith("runtime_callable_")
        or check_name.startswith("call_param_")
        or check_name.startswith("call_site_")
        or check_name.startswith("function_param_")
        or check_name.startswith("generic_llvm_type_")
        or check_name.startswith("local_var_")
        or check_name.startswith("plain_dict_view_")
        or check_name.startswith("projected_")
        or check_name.startswith("dict_items_")
    ):
        return "lowering_codegen_helpers"
    if (
        check_name.startswith("global_")
        or check_name.startswith("class_field_")
        or check_name.startswith("inherited_")
        or check_name.startswith("closure_")
    ):
        return "globals_fields_closures"
    return None


def _callable_storage_stage_evidence(summary: dict[str, Any] | None) -> dict[str, Any]:
    evidence = _guard_check_evidence(summary)
    checks = (summary or {}).get("checks")
    categories = {
        "recursive_model_core": [],
        "array_ref_storage": [],
        "variant_union_storage": [],
        "dynamic_dispatch": [],
        "value_boundaries": [],
        "lowering_codegen_helpers": [],
        "globals_fields_closures": [],
    }
    uncategorized: list[str] = []
    if isinstance(checks, dict):
        for check_name in checks:
            category = _callable_storage_matrix_category(check_name)
            if category is None:
                uncategorized.append(check_name)
            else:
                categories[category].append(check_name)
        matrix: dict[str, Any] = {}
        for category, check_names in categories.items():
            failing = sorted(check_name for check_name in check_names if checks.get(check_name) is not True)
            matrix[category] = {
                "check_count": len(check_names),
                "passed_count": len(check_names) - len(failing),
                "failing_checks": failing,
                "passed": bool(check_names) and not failing,
            }
        evidence["completion_matrix"] = matrix
        evidence["matrix_uncategorized_checks"] = sorted(uncategorized)
        evidence["matrix_complete"] = (
            not evidence["matrix_uncategorized_checks"]
            and all(category["passed"] for category in matrix.values())
        )
    else:
        evidence["completion_matrix"] = {}
        evidence["matrix_uncategorized_checks"] = []
        evidence["matrix_complete"] = False
    return evidence


def _external_lifecycle_stage_evidence(summary: dict[str, Any] | None) -> dict[str, Any]:
    evidence = _guard_check_evidence(summary)
    categories = {
        "normal_scope_exit": [],
        "unwind_scope_exit": [],
        "normal_by_value_parameter": [],
        "unwind_by_value_parameter": [],
        "module_global_lifecycle": [],
        "module_global_rollback": [],
    }
    uncategorized_fields: list[str] = []
    for field, value in (summary or {}).items():
        if field in {"passed", "checks", "errors"} or not isinstance(value, dict):
            continue
        if field.startswith("normal_") and field.endswith("_scope_exit_ir"):
            categories["normal_scope_exit"].append(field)
        elif field.startswith("unwind_") and field.endswith("_scope_exit_ir"):
            categories["unwind_scope_exit"].append(field)
        elif field.startswith("normal_") and field.endswith("_by_value_parameter_ir"):
            categories["normal_by_value_parameter"].append(field)
        elif field.startswith("unwind_") and field.endswith("_by_value_parameter_ir"):
            categories["unwind_by_value_parameter"].append(field)
        elif field.startswith("dependency_module_global") and field.endswith("_lifecycle_ir"):
            categories["module_global_lifecycle"].append(field)
        elif field.startswith("dependency_module_global") and field.endswith("_rollback_ir"):
            categories["module_global_rollback"].append(field)
        else:
            uncategorized_fields.append(field)
    matrix: dict[str, Any] = {}
    for category, fields in categories.items():
        failing_fields = []
        nested_check_count = 0
        for field in sorted(fields):
            nested = (summary or {}).get(field)
            if not isinstance(nested, dict):
                failing_fields.append(field)
                continue
            nested_check_count += len(nested)
            if _failing_strict_true_checks(nested):
                failing_fields.append(field)
        matrix[category] = {
            "field_count": len(fields),
            "nested_check_count": nested_check_count,
            "failing_fields": sorted(failing_fields),
            "passed": bool(fields) and not failing_fields,
        }
    evidence["completion_matrix"] = matrix
    evidence["matrix_uncategorized_fields"] = sorted(uncategorized_fields)
    evidence["matrix_complete"] = (
        not evidence["matrix_uncategorized_fields"]
        and all(category["passed"] for category in matrix.values())
    )
    return evidence


def _stage_evidence_is_green(evidence: dict[str, Any]) -> bool:
    return (
        evidence.get("guard_present") is True
        and evidence.get("guard_passed") is True
        and evidence.get("checks_all_true") is True
        and isinstance(evidence.get("check_count"), int)
        and evidence["check_count"] > 0
        and evidence.get("failing_checks") == []
    )


def _matrix_category_passed(evidence: dict[str, Any], *categories: str) -> dict[str, Any]:
    matrix = evidence.get("completion_matrix")
    if not isinstance(matrix, dict):
        return {
            "matrix_present": False,
            "categories": list(categories),
            "categories_passed": False,
        }
    category_status = {
        category: bool((matrix.get(category) or {}).get("passed"))
        for category in categories
    }
    return {
        "matrix_present": True,
        "categories": list(categories),
        "category_status": category_status,
        "categories_passed": all(category_status.values()),
    }


def _blocker_stage_evidence(
    *,
    track_name: str,
    blocker_id: str,
    track_evidence: dict[str, Any],
    exception_summary: dict[str, Any] | None,
) -> dict[str, Any]:
    if blocker_id in {
        "recursive_storage_full_coverage_matrix",
        "external_lifecycle_full_ownership_matrix",
    }:
        return {
            "matrix_complete": track_evidence.get("matrix_complete") is True,
            "check_count": track_evidence.get("check_count", 0),
        }
    if blocker_id == "legacy_storage_diagnostic_boundaries":
        cy_totals = ((exception_summary or {}).get("cy_sources") or {}).get("totals") or {}
        adapter_inventory = (exception_summary or {}).get("legacy_callable_adapter_inventory") or {}
        boundary_policy = (exception_summary or {}).get("legacy_exception_abi_boundary_policy") or {}
        return {
            "legacy_callable_storage_targets": cy_totals.get("legacy_callable_storage_targets"),
            "legacy_callable_adapter_inventory_total": adapter_inventory.get("total"),
            "allowed_legacy_boundary_reasons": boundary_policy.get("allowed_reasons"),
            "diagnostic_inventory_clean": (
                cy_totals.get("legacy_callable_storage_targets") == 0
                and adapter_inventory.get("total") == 0
                and boundary_policy.get("allowed_reasons") == []
            ),
        }
    if blocker_id == "borrowed_payload_ref_ownership_model":
        return _matrix_category_passed(
            track_evidence,
            "escape_sinks",
            "read_only_helper_inputs",
            "borrowed_return_immediate_use",
            "receiver_methods",
        )
    if blocker_id == "payload_cleanup_alias_lifetime":
        result = _matrix_category_passed(
            track_evidence,
            "record_view_containers",
            "local_alias_lifetime",
            "function_level_enforcement",
        )
        result["missing_patterns_empty"] = track_evidence.get("missing_patterns_empty") is True
        return result
    if blocker_id == "complete_destructor_exception_policy":
        return _matrix_category_passed(
            track_evidence,
            "direct_and_static_helper_propagation",
            "self_receiver_propagation",
            "local_constructor_receiver_propagation",
            "no_unwind_helpers",
        )
    if blocker_id == "destructor_dynamic_and_alias_boundaries":
        return _matrix_category_passed(
            track_evidence,
            "proof_invalidation",
            "restricted_boundaries",
        )
    if blocker_id == "external_lifecycle_no_hidden_state_entries":
        return {
            "matrix_complete": track_evidence.get("matrix_complete") is True,
            "checks_all_true": track_evidence.get("checks_all_true") is True,
            "check_count": track_evidence.get("check_count", 0),
        }
    return {
        "track": track_name,
        "known_evidence": False,
    }


def _blocker_status(blocker_id: str, blocker_evidence: dict[str, Any]) -> str:
    if (
        blocker_id == "legacy_storage_diagnostic_boundaries"
        and blocker_evidence.get("diagnostic_inventory_clean") is True
    ):
        return "stage_closed"
    if blocker_id in {
        "recursive_storage_full_coverage_matrix",
        "external_lifecycle_full_ownership_matrix",
    }:
        if (
            blocker_evidence.get("matrix_complete") is True
            and isinstance(blocker_evidence.get("check_count"), int)
            and blocker_evidence.get("check_count") > 0
        ):
            return "stage_closed"
    if blocker_id in {
        "borrowed_payload_ref_ownership_model",
        "complete_destructor_exception_policy",
        "destructor_dynamic_and_alias_boundaries",
    }:
        if blocker_evidence.get("categories_passed") is True:
            return "stage_closed"
    if blocker_id == "payload_cleanup_alias_lifetime":
        if (
            blocker_evidence.get("categories_passed") is True
            and blocker_evidence.get("missing_patterns_empty") is True
        ):
            return "stage_closed"
    if blocker_id == "external_lifecycle_no_hidden_state_entries":
        if (
            blocker_evidence.get("matrix_complete") is True
            and blocker_evidence.get("checks_all_true") is True
            and isinstance(blocker_evidence.get("check_count"), int)
            and blocker_evidence.get("check_count") > 0
        ):
            return "stage_closed"
    return "open"


def _blocker_stage_evidence_label(
    *,
    blocker_id: str,
    track_evidence: dict[str, Any],
    blocker_evidence: dict[str, Any],
) -> str:
    if (
        blocker_id == "legacy_storage_diagnostic_boundaries"
        and blocker_evidence.get("diagnostic_inventory_clean") is True
    ):
        return "diagnostic_inventory_clean"
    if track_evidence.get("matrix_complete") is True and "matrix" in blocker_id:
        return "matrix_complete"
    if blocker_evidence.get("categories_passed") is True:
        return "completion_categories_passed"
    if (
        blocker_id == "external_lifecycle_no_hidden_state_entries"
        and blocker_evidence.get("matrix_complete") is True
        and blocker_evidence.get("checks_all_true") is True
    ):
        return "clean_lifecycle_entries_guarded"
    return "not_yet_proven_by_full_goal_audit"


def _remaining_track_evidence(
    *,
    command_passed: dict[str, bool],
    exception_summary: dict[str, Any] | None,
    result_by_name: dict[str, GateCommandResult],
) -> list[dict[str, Any]]:
    payload_evidence = _payload_guard_stage_evidence(exception_summary)
    callable_summary = (
        result_by_name.get("callable_storage_abi").summary if "callable_storage_abi" in result_by_name else None
    )
    destructor_summary = (
        result_by_name.get("destructor_policy").summary if "destructor_policy" in result_by_name else None
    )
    external_lifecycle_summary = (
        result_by_name.get("external_lifecycle").summary if "external_lifecycle" in result_by_name else None
    )
    callable_evidence = _callable_storage_stage_evidence(callable_summary)
    destructor_evidence = _destructor_policy_stage_evidence(destructor_summary)
    external_evidence = _external_lifecycle_stage_evidence(external_lifecycle_summary)
    external_evidence["external_lifecycle_gate_present"] = "external_lifecycle" in result_by_name
    external_evidence["external_lifecycle_gate_passed"] = command_passed.get("external_lifecycle", False)
    specs = {
        "dynamic_dispatch_storage_abi": {
            "stage_evidence_passed": (
                command_passed.get("callable_storage_abi", False)
                and _stage_evidence_is_green(callable_evidence)
                and callable_evidence.get("matrix_complete") is True
            ),
            "evidence": callable_evidence,
            "next_completion_step": "turn recursive callable/vref/container storage coverage into an explicit full-track completion matrix",
        },
        "exception_payload_ownership": {
            "stage_evidence_passed": (
                _stage_evidence_is_green(payload_evidence)
                and payload_evidence.get("matrix_complete") is True
                and payload_evidence.get("missing_patterns_empty") is True
            ),
            "evidence": payload_evidence,
            "next_completion_step": "close the remaining borrowed payload ownership matrix or keep unsupported escapes explicit",
        },
        "destructor_unwind_policy": {
            "stage_evidence_passed": (
                command_passed.get("destructor_policy", False)
                and _stage_evidence_is_green(destructor_evidence)
                and destructor_evidence.get("matrix_complete") is True
            ),
            "evidence": destructor_evidence,
            "next_completion_step": "define the complete destructor exception propagation policy beyond the proven helper slice",
        },
        "external_lifecycle_cleanup": {
            "stage_evidence_passed": (
                "external_lifecycle" in result_by_name
                and command_passed.get("external_lifecycle", False)
                and _stage_evidence_is_green(external_evidence)
                and external_evidence.get("matrix_complete") is True
            ),
            "evidence": external_evidence,
            "next_completion_step": "promote the external lifecycle matrix from sampled coverage to an explicit completion checklist",
        },
    }
    track_evidence: list[dict[str, Any]] = []
    for track in REMAINING_MAINLINE_TRACKS:
        track_name = track["track"]
        spec = specs[track_name]
        stage_passed = bool(spec["stage_evidence_passed"])
        completion_blocker_details = []
        for blocker in REMAINING_TRACK_COMPLETION_BLOCKERS[track_name]:
            blocker_detail = dict(blocker)
            blocker_evidence = _blocker_stage_evidence(
                track_name=track_name,
                blocker_id=blocker_detail["id"],
                track_evidence=spec["evidence"],
                exception_summary=exception_summary,
            )
            blocker_detail["status"] = _blocker_status(blocker_detail["id"], blocker_evidence)
            blocker_detail["stage_evidence"] = _blocker_stage_evidence_label(
                blocker_id=blocker_detail["id"],
                track_evidence=spec["evidence"],
                blocker_evidence=blocker_evidence,
            )
            blocker_detail["evidence"] = blocker_evidence
            completion_blocker_details.append(blocker_detail)
        completion_blockers = [
            blocker["description"]
            for blocker in completion_blocker_details
        ]
        open_completion_blockers = [
            blocker["description"]
            for blocker in completion_blocker_details
            if blocker["status"] == "open"
        ]
        track_evidence.append(
            {
                "track": track_name,
                "stage_status": "mainline_sample_guarded" if stage_passed else "missing_or_failing_stage_evidence",
                "stage_evidence_passed": stage_passed,
                "full_track_complete": False,
                "completion_blocker_count": len(completion_blockers),
                "completion_blockers": completion_blockers,
                "open_completion_blocker_count": len(open_completion_blockers),
                "open_completion_blockers": open_completion_blockers,
                "completion_blocker_details": completion_blocker_details,
                "evidence": spec["evidence"],
                "next_completion_step": spec["next_completion_step"],
            }
        )
    return track_evidence


@dataclass(frozen=True)
class GateCommandResult:
    name: str
    command: list[str]
    returncode: int
    stdout: str
    stderr: str
    summary: dict[str, Any] | None
    error: str | None = None

    @property
    def passed(self) -> bool:
        return self.returncode == 0 and self.error is None and _summary_passed(self.name, self.summary)


def _failing_bool_checks(checks: dict[str, Any]) -> list[str]:
    return sorted(name for name, value in checks.items() if isinstance(value, bool) and value is not True)


def _failing_strict_true_checks(checks: dict[str, Any]) -> list[str]:
    return sorted(name for name, value in checks.items() if value is not True)


_COMPILER_GATE_SCHEMA_VALIDATORS: dict[str, tuple[str, ...]] = {
    "exception_abi": ("exception_abi",),
    "fibonacci": ("fibonacci",),
    "primitive_support": ("primitive_support",),
    "destructor_policy": ("destructor_policy",),
    "external_lifecycle": (
        "external_lifecycle_01",
        "external_lifecycle_02",
        "external_lifecycle_03",
        "external_lifecycle_04",
        "external_lifecycle_final",
    ),
    "callable_storage_abi": ("callable_storage_abi",),
}

def _summary_schema_error(name: str, summary: dict[str, Any] | None) -> str | None:
    if summary is None:
        return f"{name} summary JSON was not loaded"
    validators = _COMPILER_GATE_SCHEMA_VALIDATORS.get(name)
    if validators is not None:
        for validator in validators:
            error = _run_compiler_gate_schema_validator(validator, summary)
            if error is not None:
                return error
        return None
    if not isinstance(summary.get("passed"), bool):
        return f"{name} summary JSON is missing boolean field: passed"
    return None


def _is_positive_finite_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value) and value > 0


def _validate_fibonacci_timing_section(value: Any, path: str) -> str | None:
    if not isinstance(value, dict):
        return f"fibonacci summary JSON is missing object field: {path}"
    opt = value.get("opt")
    if not isinstance(opt, str) or not opt:
        return f"fibonacci summary JSON is missing optimization label: {path}.opt"
    samples = value.get("samples")
    if not isinstance(samples, list) or not samples:
        return f"fibonacci summary JSON must report non-empty timing samples: {path}.samples"
    if not all(_is_positive_finite_number(sample) for sample in samples):
        return f"fibonacci summary JSON timing samples must be positive finite numbers: {path}.samples"
    best_seconds = value.get("best_seconds")
    if not _is_positive_finite_number(best_seconds):
        return f"fibonacci summary JSON must report positive finite best_seconds: {path}.best_seconds"
    median_seconds = value.get("median_seconds")
    if not _is_positive_finite_number(median_seconds):
        return f"fibonacci summary JSON must report positive finite median_seconds: {path}.median_seconds"
    if not math.isclose(float(best_seconds), min(float(sample) for sample in samples), rel_tol=1e-9, abs_tol=1e-12):
        return f"fibonacci summary JSON best_seconds does not match samples: {path}.best_seconds"
    expected_median = statistics.median(float(sample) for sample in samples)
    if not math.isclose(float(median_seconds), expected_median, rel_tol=1e-9, abs_tol=1e-12):
        return f"fibonacci summary JSON median_seconds does not match samples: {path}.median_seconds"
    if float(median_seconds) < float(best_seconds):
        return f"fibonacci summary JSON median_seconds is less than best_seconds: {path}.median_seconds"
    return None


def _validate_fibonacci_ir_guard(value: Any, path: str) -> str | None:
    if not isinstance(value, dict):
        return f"fibonacci summary JSON is missing object field: {path}"
    opt = value.get("opt")
    if not isinstance(opt, str) or not opt:
        return f"fibonacci IR guard is missing optimization label: {path}.opt"
    if value.get("skipped") is not False:
        return f"fibonacci IR guard must run and must not be skipped: {path}"
    if value.get("passed") is not True:
        return f"fibonacci IR guard did not pass: {path}"
    checks = value.get("checks")
    if not isinstance(checks, dict):
        return f"fibonacci summary JSON is missing object field: {path}.checks"
    if checks.get("hot_path") is not True:
        return f"fibonacci hot-path IR check did not pass: {path}"
    hot_path_checks = checks.get("hot_path_checks")
    if not isinstance(hot_path_checks, dict):
        return f"fibonacci summary JSON is missing object field: {path}.checks.hot_path_checks"
    for field in (
        "has_clean_signature",
        "has_no_explicit_exception_state_traffic",
        "has_no_invoke",
        "has_no_throw_object_construction",
        "has_no_inline_primitive_residuals",
        "has_unsigned_base_case",
        "has_no_signed_loop_base_case",
        "has_plain_recursive_call",
    ):
        if hot_path_checks.get(field) is not True:
            return f"fibonacci hot-path IR detailed check did not pass: {path}.{field}"
    residual_symbols = hot_path_checks.get("inline_primitive_residual_symbols")
    if not isinstance(residual_symbols, list) or not all(isinstance(symbol, str) for symbol in residual_symbols):
        return f"fibonacci hot-path IR detailed check must report residual symbols: {path}"
    if residual_symbols:
        return f"fibonacci hot-path IR detailed check reports inline primitive residual symbols: {path}"
    violations = hot_path_checks.get("violations")
    if not isinstance(violations, list) or not all(isinstance(violation, str) for violation in violations):
        return f"fibonacci hot-path IR detailed check must report violations: {path}"
    if violations:
        return f"fibonacci hot-path IR detailed check reports violations: {path}"
    if checks.get("inline_primitive_module") is not True:
        return f"fibonacci inline primitive module residual check did not pass: {path}"
    symbol_count = checks.get("inline_primitive_symbol_count")
    if not isinstance(symbol_count, int) or symbol_count <= 0:
        return f"fibonacci inline primitive module residual check must report a positive symbol count: {path}"
    dynamic_check_failures = _failing_bool_checks(checks)
    if dynamic_check_failures:
        return f"fibonacci IR guard dynamic check did not pass: {path}." + ", ".join(dynamic_check_failures)
    dynamic_hot_path_failures = _failing_bool_checks(hot_path_checks)
    if dynamic_hot_path_failures:
        return (
            f"fibonacci hot-path IR dynamic check did not pass: {path}."
            + ", ".join(dynamic_hot_path_failures)
        )
    return None


def _validate_fibonacci_o0_inline_body_guard(value: Any, path: str) -> str | None:
    if not isinstance(value, dict):
        return f"fibonacci summary JSON is missing object field: {path}"
    if value.get("skipped") is not False:
        return f"fibonacci O0 inline body guard must run and must not be skipped: {path}"
    if value.get("passed") is not True:
        return f"fibonacci O0 inline body guard did not pass: {path}"
    checks = value.get("checks")
    if not isinstance(checks, dict):
        return f"fibonacci summary JSON is missing object field: {path}.checks"
    if checks.get("inline_body_module") is not True:
        return f"fibonacci O0 inline body module check did not pass: {path}"
    if checks.get("used_inline_primitive_no_invoke") is not True:
        return f"fibonacci O0 inline primitive calls must report no invoke edges: {path}"
    if checks.get("used_inline_primitive_required_attrs") is not True:
        return f"fibonacci O0 inline primitive definitions must report required attrs: {path}"
    registry_count = checks.get("inline_primitive_symbol_count")
    if not isinstance(registry_count, int) or registry_count <= 0:
        return f"fibonacci O0 inline body guard must report a positive registry symbol count: {path}"
    used_count = checks.get("used_inline_primitive_symbol_count")
    if not isinstance(used_count, int) or used_count <= 0:
        return f"fibonacci O0 inline body guard must report a positive used symbol count: {path}"
    if used_count > registry_count:
        return f"fibonacci O0 inline body guard used symbol count exceeds registry symbol count: {path}"
    used_symbols = checks.get("used_inline_primitive_symbols")
    if not isinstance(used_symbols, list) or not all(isinstance(symbol, str) for symbol in used_symbols):
        return f"fibonacci O0 inline body guard must report used symbol names: {path}"
    if len(used_symbols) != used_count:
        return f"fibonacci O0 inline body guard used symbol count does not match names: {path}"
    if used_symbols != sorted(set(used_symbols)):
        return f"fibonacci O0 inline body guard used symbol names must be sorted and unique: {path}"
    dynamic_check_failures = _failing_bool_checks(checks)
    if dynamic_check_failures:
        return f"fibonacci O0 inline body dynamic check did not pass: {path}." + ", ".join(dynamic_check_failures)
    return None


def _summary_passed(name: str, summary: dict[str, Any] | None) -> bool:
    if _summary_schema_error(name, summary) is not None or summary is None:
        return False
    if name == "fibonacci":
        return bool(summary["ratio"]["passed"])
    return bool(summary["passed"])


def _read_summary(path: Path) -> tuple[dict[str, Any] | None, str | None]:
    try:
        return json.loads(path.read_text(encoding="utf-8")), None
    except FileNotFoundError:
        return None, f"summary JSON was not written: {path}"
    except json.JSONDecodeError as exc:
        return None, f"summary JSON is invalid: {path}: {exc}"


def _run_command(name: str, command: list[str], summary_path: Path, *, cwd: Path) -> GateCommandResult:
    result = subprocess.run(
        command,
        cwd=cwd,
        text=True,
        capture_output=True,
        check=False,
    )
    summary, error = _read_summary(summary_path)
    if error is None:
        error = _summary_schema_error(name, summary)
    return GateCommandResult(
        name=name,
        command=command,
        returncode=result.returncode,
        stdout=result.stdout,
        stderr=result.stderr,
        summary=summary,
        error=error,
    )


def build_exception_audit_command(*, root: Path, summary_path: Path, cy_globs: list[str]) -> list[str]:
    command = [
        sys.executable,
        str(root / "tools" / "audit_exception_abi_residuals.py"),
    ]
    for pattern in cy_globs:
        command.extend(["--cy-glob", pattern])
    command.extend(
        [
            "--keep-going",
            "--summary-only",
            "--enforce-source-budget",
            "--summary-json",
            str(summary_path),
        ]
    )
    return command


def build_fibonacci_command(
    *,
    root: Path,
    summary_path: Path,
    runs: int,
    cy_opt: str,
    ir_guard_opt: str,
    extra_ir_guard_opts: list[str],
    max_ratio: float | None,
    cpp_exe: Path | None = None,
) -> list[str]:
    command = [
        sys.executable,
        str(root / "tools" / "compare_fibonacci_perf.py"),
        "--runs",
        str(runs),
        f"--cy-opt={cy_opt}",
        f"--ir-guard-opt={ir_guard_opt}",
        "--summary-json",
        str(summary_path),
    ]
    for opt in extra_ir_guard_opts:
        command.append(f"--extra-ir-guard-opt={opt}")
    if max_ratio is not None:
        command.extend(["--max-ratio", str(max_ratio)])
    if cpp_exe is not None:
        command.extend(["--cpp-exe", str(cpp_exe)])
    return command


def combine_gate_summary(results: list[GateCommandResult]) -> dict[str, Any]:
    result_names = {result.name for result in results}
    missing_commands = [name for name in REQUIRED_GATE_COMMANDS if name not in result_names]
    seen_names: set[str] = set()
    duplicate_commands: list[str] = []
    for result in results:
        if result.name in seen_names and result.name not in duplicate_commands:
            duplicate_commands.append(result.name)
        seen_names.add(result.name)
    result_by_name = {result.name: result for result in results}
    schema_errors = {
        result.name: _summary_schema_error(result.name, result.summary)
        for result in results
    }
    command_passed = {
        result.name: result.passed and schema_errors[result.name] is None
        for result in results
    }
    passed = not missing_commands and not duplicate_commands and all(command_passed.values())
    exception_summary = result_by_name.get("exception_abi").summary if "exception_abi" in result_by_name else None
    fibonacci_summary = result_by_name.get("fibonacci").summary if "fibonacci" in result_by_name else None
    primitive_summary = result_by_name.get("primitive_support").summary if "primitive_support" in result_by_name else None
    destructor_summary = result_by_name.get("destructor_policy").summary if "destructor_policy" in result_by_name else None
    external_lifecycle_summary = (
        result_by_name.get("external_lifecycle").summary if "external_lifecycle" in result_by_name else None
    )
    callable_storage_summary = (
        result_by_name.get("callable_storage_abi").summary if "callable_storage_abi" in result_by_name else None
    )
    compiler_source = (exception_summary or {}).get("compiler_source") or {}
    legacy_api_usage = (exception_summary or {}).get("legacy_exception_abi_api_usage") or {}
    cy_totals = ((exception_summary or {}).get("cy_sources") or {}).get("totals") or {}
    source_budget_violations = (exception_summary or {}).get("source_residual_budget_violations")
    fibonacci_ratio = (fibonacci_summary or {}).get("ratio") or {}
    fibonacci_guards = (fibonacci_summary or {}).get("guards") or {}
    exception_compiler_source_clean = (
        command_passed.get("exception_abi", False)
        and compiler_source.get("total") == 0
        and not compiler_source.get("by_category")
        and not compiler_source.get("uncategorized")
    )
    exception_legacy_api_clean = (
        command_passed.get("exception_abi", False)
        and legacy_api_usage.get("total") == 0
        and not legacy_api_usage.get("by_api")
        and not legacy_api_usage.get("violations")
    )
    exception_source_budget_clean = (
        command_passed.get("exception_abi", False)
        and isinstance(source_budget_violations, list)
        and not source_budget_violations
    )
    exception_cy_sources_clean = (
        command_passed.get("exception_abi", False)
        and bool(exception_summary)
        and cy_totals.get("explicit_files") == 0
        and cy_totals.get("marker_files") == 0
        and cy_totals.get("error_files") == 0
        and cy_totals.get("legacy_shim_disabled_functions") == 0
        and cy_totals.get("legacy_callable_storage_targets") == 0
    )
    fibonacci_optimized_ir_guard_passed = (
        bool(fibonacci_summary)
        and _validate_fibonacci_ir_guard(fibonacci_guards.get("ir"), "guards.ir") is None
    )
    fibonacci_o0_inline_body_guard_passed = (
        bool(fibonacci_summary)
        and _validate_fibonacci_o0_inline_body_guard(fibonacci_guards.get("ir_o0"), "guards.ir_o0") is None
    )
    fibonacci_extra_ir_guards = fibonacci_guards.get("ir_extra") if isinstance(fibonacci_guards, dict) else None
    fibonacci_extra_ir_guards_passed = (
        bool(fibonacci_summary)
        and isinstance(fibonacci_extra_ir_guards, list)
        and all(
            _validate_fibonacci_ir_guard(guard, "guards.ir_extra") is None
            for guard in fibonacci_extra_ir_guards
        )
    )
    mainline_evidence = {
        "required_commands_present": not missing_commands,
        "no_duplicate_commands": not duplicate_commands,
        "exception_audit_clean": (
            exception_compiler_source_clean
            and exception_legacy_api_clean
            and exception_source_budget_clean
            and exception_cy_sources_clean
        ),
        "exception_compiler_source_clean": exception_compiler_source_clean,
        "exception_legacy_api_clean": exception_legacy_api_clean,
        "exception_source_budget_clean": exception_source_budget_clean,
        "exception_cy_sources_clean": exception_cy_sources_clean,
        "fibonacci_ratio_passed": command_passed.get("fibonacci", False) and fibonacci_ratio.get("passed") is True,
        "fibonacci_ir_guards_passed": (
            command_passed.get("fibonacci", False)
            and fibonacci_optimized_ir_guard_passed
            and fibonacci_o0_inline_body_guard_passed
            and fibonacci_extra_ir_guards_passed
        ),
        "fibonacci_optimized_ir_guard_passed": fibonacci_optimized_ir_guard_passed,
        "fibonacci_o0_inline_body_guard_passed": fibonacci_o0_inline_body_guard_passed,
        "fibonacci_extra_ir_guards_passed": fibonacci_extra_ir_guards_passed,
        "primitive_support_passed": command_passed.get("primitive_support", False),
        "destructor_policy_passed": command_passed.get("destructor_policy", False),
        "callable_storage_abi_passed": command_passed.get("callable_storage_abi", False),
    }
    if "external_lifecycle" in result_by_name:
        mainline_evidence["external_lifecycle_passed"] = command_passed.get("external_lifecycle", False)
    remaining_track_evidence = _remaining_track_evidence(
        command_passed=command_passed,
        exception_summary=exception_summary,
        result_by_name=result_by_name,
    )
    remaining_tracks_fully_guarded = all(
        item.get("stage_evidence_passed") is True
        and item.get("open_completion_blocker_count") == 0
        for item in remaining_track_evidence
    )
    full_goal_complete = (
        passed
        and "external_lifecycle" in result_by_name
        and remaining_tracks_fully_guarded
    )
    if full_goal_complete:
        for item in remaining_track_evidence:
            item["full_track_complete"] = True
    full_goal_requirements = [] if full_goal_complete else list(UNPROVEN_FULL_GOAL_REQUIREMENTS)
    completion_reason = (
        "The compiler/runtime optimization goal is covered by the current audited gate: all required "
        "commands passed, Fibonacci performance/IR guards passed, primitive inline support passed, "
        "and every tracked zero-cost exception / dynamic storage / payload / destructor / external "
        "lifecycle completion blocker is stage-closed by machine-readable evidence."
        if full_goal_complete
        else (
            "This gate proves the current audited mainline sample set, Fibonacci performance/IR guards, "
            "and inline primitive support boundaries. It does not prove the full zero-cost exception ABI migration."
        )
    )
    return {
        "passed": passed,
        "completion_assessment": {
            "gate_scope": "compiler/runtime mainline regression gate",
            "full_goal_complete": full_goal_complete,
            "mainline_regression_gate_passed": passed,
            "mainline_evidence": mainline_evidence,
            "mainline_status": MAINLINE_COMPLETION_STATEMENT,
            "remaining_mainline_tracks": list(REMAINING_MAINLINE_TRACKS),
            "remaining_track_evidence": remaining_track_evidence,
            "remaining_work_bands": list(REMAINING_WORK_BANDS),
            "reason": completion_reason,
            "unproven_full_goal_requirements": full_goal_requirements,
        },
        "missing_commands": missing_commands,
        "duplicate_commands": duplicate_commands,
        "commands": {
            result.name: {
                "argv": result.command,
                "returncode": result.returncode,
                "passed": command_passed[result.name],
                "error": result.error or schema_errors[result.name],
                "stdout": result.stdout,
                "stderr": result.stderr,
            }
            for result in results
        },
        "exception_abi": exception_summary,
        "primitive_support": primitive_summary,
        "destructor_policy": destructor_summary,
        "external_lifecycle": external_lifecycle_summary,
        "callable_storage_abi": callable_storage_summary,
        "fibonacci": fibonacci_summary,
    }


def native_runtime_inline_primitive_exports(runtime_symbols: dict[str, int], symbols: frozenset[str]) -> list[str]:
    return sorted(set(runtime_symbols) & set(symbols))


def generated_primitive_registry_summary(*, root: Path) -> dict[str, Any]:
    generator_path = root / "generate_basictype_ops.py"
    checked_in_path = root / "cyc" / "grounding" / "primitive_types.py"
    with tempfile.TemporaryDirectory(prefix="cy-primitive-registry-") as tmp:
        tmp_path = Path(tmp)
        output_dir = tmp_path / "cyc" / "grounding"
        output_dir.mkdir(parents=True)
        old_cwd = Path.cwd()
        try:
            os.chdir(tmp_path)
            runpy.run_path(str(generator_path), run_name="__main__")
        finally:
            os.chdir(old_cwd)
        generated = (output_dir / "primitive_types.py").read_text(encoding="utf-8")
    checked_in = checked_in_path.read_text(encoding="utf-8")
    return {
        "in_sync": generated == checked_in,
        "generator_path": str(generator_path),
        "checked_in_path": str(checked_in_path),
        "generated_bytes": len(generated.encode("utf-8")),
        "checked_in_bytes": len(checked_in.encode("utf-8")),
    }


def primitive_support_guard_summary() -> dict[str, Any]:
    from cyc.grounding.grounding_space import support_sources
    from cyc.optimization import inline_primitive_symbols
    from cyc.support_runtime_policy import inline_primitive_functions
    from cyc.lljit_loader import load_lljit

    errors: list[str] = []
    inline_primitives = inline_primitive_functions()
    leaks = [
        {
            "symbol": grounded.c_symbol or grounded.name,
            "support_source": grounded.support_source,
        }
        for grounded in inline_primitives
        if grounded.support_source
    ]
    symbols = inline_primitive_symbols()
    native_runtime_exports: list[str] = []
    try:
        runtime_symbols = load_lljit().cy_support_runtime_symbols()
        native_runtime_exports = native_runtime_inline_primitive_exports(runtime_symbols, symbols)
    except Exception as exc:  # pragma: no cover - defensive summary detail
        errors.append(f"native runtime symbol export check failed: {type(exc).__name__}: {exc}")
    try:
        registry_sync = generated_primitive_registry_summary(root=ROOT)
    except Exception as exc:  # pragma: no cover - defensive summary detail
        registry_sync = {
            "in_sync": False,
            "generator_path": str(ROOT / "generate_basictype_ops.py"),
            "checked_in_path": str(ROOT / "cyc" / "grounding" / "primitive_types.py"),
            "generated_bytes": 0,
            "checked_in_bytes": 0,
        }
        errors.append(f"primitive registry generation failed: {type(exc).__name__}: {exc}")
    try:
        lookup_index = primitive_grounding_lookup_index_summary(root=ROOT)
    except Exception as exc:  # pragma: no cover - defensive summary detail
        lookup_index = {
            "passed": False,
            "checks": {},
            "errors": [f"primitive grounding lookup index check failed: {type(exc).__name__}: {exc}"],
        }
        errors.extend(lookup_index["errors"])
    try:
        mir_grounding = primitive_operator_mir_grounding_summary(root=ROOT)
    except Exception as exc:  # pragma: no cover - defensive summary detail
        mir_grounding = {
            "passed": False,
            "checked_functions": {},
            "numeric_opcode_leaks": {},
            "errors": [f"primitive MIR grounding check failed: {type(exc).__name__}: {exc}"],
        }
        errors.extend(mir_grounding["errors"])
    try:
        o0_inline_body = primitive_operator_o0_inline_body_summary(root=ROOT)
    except Exception as exc:  # pragma: no cover - defensive summary detail
        o0_inline_body = {
            "passed": False,
            "expected_symbols": [],
            "used_inline_primitive_symbols": [],
            "missing_expected_symbols": [],
            "o0_body_checks": {},
            "errors": [f"primitive O0 inline body check failed: {type(exc).__name__}: {exc}"],
        }
        errors.extend(o0_inline_body["errors"])
    try:
        optimized_residual = primitive_operator_optimized_residual_summary(root=ROOT)
    except Exception as exc:  # pragma: no cover - defensive summary detail
        optimized_residual = {
            "passed": False,
            "inline_primitive_symbol_count": 0,
            "checks": [],
            "errors": [f"primitive optimized residual check failed: {type(exc).__name__}: {exc}"],
        }
        errors.extend(optimized_residual["errors"])
    try:
        conversion_ir = primitive_conversion_ir_summary(root=ROOT)
    except Exception as exc:  # pragma: no cover - defensive summary detail
        conversion_ir = {
            "passed": False,
            "checks": {},
            "errors": [f"primitive conversion IR check failed: {type(exc).__name__}: {exc}"],
        }
        errors.extend(conversion_ir["errors"])
    try:
        fallback_guard = primitive_numeric_opcode_fallback_guard_summary(root=ROOT)
    except Exception as exc:  # pragma: no cover - defensive summary detail
        fallback_guard = {
            "passed": False,
            "checks": {},
            "errors": [f"primitive numeric opcode fallback guard check failed: {type(exc).__name__}: {exc}"],
        }
        errors.extend(fallback_guard["errors"])
    return {
        "passed": (
            bool(inline_primitives)
            and not leaks
            and not native_runtime_exports
            and registry_sync["in_sync"]
            and lookup_index.get("passed") is True
            and mir_grounding.get("passed") is True
            and o0_inline_body.get("passed") is True
            and optimized_residual.get("passed") is True
            and conversion_ir.get("passed") is True
            and fallback_guard.get("passed") is True
            and not errors
        ),
        "inline_primitive_symbol_count": len(inline_primitives),
        "runtime_support_sources": sorted(support_sources()),
        "inline_primitive_support_source_leaks": leaks,
        "native_runtime_inline_primitive_exports": native_runtime_exports,
        "generated_primitive_registry": registry_sync,
        "primitive_grounding_lookup_index": lookup_index,
        "primitive_operator_mir_grounding": mir_grounding,
        "primitive_operator_o0_inline_body": o0_inline_body,
        "primitive_operator_optimized_residual": optimized_residual,
        "primitive_conversion_ir": conversion_ir,
        "primitive_numeric_opcode_fallback_guard": fallback_guard,
        "primitive_registry_generation_errors": errors,
    }


def primitive_grounding_lookup_index_summary(*, root: Path = ROOT) -> dict[str, Any]:
    source = (root / "cyc" / "grounding" / "grounding_space.py").read_text(encoding="utf-8")
    checks = {
        "primitive_functions_are_cached": "_PRIMITIVE_FUNCTIONS = _collect_primitive_functions()" in source,
        "primitive_symbol_index_is_cached": (
            "_PRIMITIVE_FUNCTION_BY_NAME" in source
            and ".setdefault(_func.name, _func)" in source
            and ".setdefault(_func.c_symbol or _func.name, _func)" in source
        ),
        "primitive_method_signature_index_is_cached": (
            "_PRIMITIVE_METHOD_BY_SIGNATURE" in source
            and "_PRIMITIVE_METHOD_BY_SIGNATURE[(_type_name, _method_name, _func.params)] = _func" in source
        ),
        "primitive_single_method_fallback_is_cached": (
            "_PRIMITIVE_SINGLE_METHOD" in source
            and "_PRIMITIVE_SINGLE_METHOD[(_type_name, _method_name)] = _overloads[0]" in source
        ),
        "grounding_space_function_uses_index": "return _PRIMITIVE_FUNCTION_BY_NAME.get(name)" in source,
        "primitive_method_function_uses_signature_index": (
            "_PRIMITIVE_METHOD_BY_SIGNATURE.get((type_name, method_name, expected))" in source
            and "_PRIMITIVE_SINGLE_METHOD.get(method_key)" in source
        ),
        "all_grounded_functions_are_cached": (
            "_ALL_GROUNDED_FUNCTIONS = _collect_all_grounded_functions()" in source
            and "return _ALL_GROUNDED_FUNCTIONS" in source
        ),
        "all_primitive_functions_returns_cached_tuple": "return _PRIMITIVE_FUNCTIONS" in source,
        "support_sources_are_cached": (
            "_SUPPORT_SOURCES = _collect_support_sources()" in source
            and "return _SUPPORT_SOURCES" in source
        ),
        "primitive_methods_are_cached": (
            "_PRIMITIVE_METHODS:" in source
            and "MappingProxyType({" in source
            and "return _PRIMITIVE_METHODS" in source
        ),
        "primitive_methods_are_read_only": (
            "from types import MappingProxyType" in source
            and "_PRIMITIVE_METHODS:" in source
            and "name: MappingProxyType({" in source
        ),
        "grounding_space_function_has_no_linear_primitive_scan": "for func in all_primitive_functions():" not in source,
        "primitive_method_function_has_no_linear_overload_scan": "for target in overloads:" not in source,
    }
    return {
        "passed": all(checks.values()),
        "checks": checks,
        "errors": [name for name, ok in checks.items() if not ok],
    }


def primitive_numeric_opcode_fallback_guard_summary(*, root: Path = ROOT) -> dict[str, Any]:
    expressions_source = (root / "cyc" / "mir" / "expressions.py").read_text(encoding="utf-8")
    expr_utils_source = (root / "cyc" / "mir" / "expr_utils.py").read_text(encoding="utf-8")
    helper_source = ""
    marker = "def _requires_inline_primitive_binop"
    if marker in expressions_source:
        helper_source = expressions_source.split(marker, 1)[1].split("\n    def ", 1)[0]
    unary_helper_source = ""
    unary_marker = "def _requires_inline_primitive_unary"
    if unary_marker in expressions_source:
        unary_helper_source = expressions_source.split(unary_marker, 1)[1].split("\n    def ", 1)[0]
    shared_helper_source = ""
    shared_marker = "def _type_requires_inline_primitive_operator"
    if shared_marker in expressions_source:
        shared_helper_source = expressions_source.split(shared_marker, 1)[1].split("\n    def ", 1)[0]
    primitive_kind_constant_source = ""
    constant_marker = "INLINE_PRIMITIVE_OPERATOR_KINDS = frozenset({"
    if constant_marker in expressions_source:
        primitive_kind_constant_source = expressions_source.split(constant_marker, 1)[1].split("})", 1)[0]
    guard_call_index = expressions_source.find("if self._requires_inline_primitive_binop(expr):")
    map_call_index = expressions_source.find(
        "opcode=self._map_binop(expr.op)",
        guard_call_index if guard_call_index >= 0 else 0,
    )
    unary_guard_call_index = expressions_source.find("if self._requires_inline_primitive_unary(expr):")
    neg_opcode_index = expressions_source.find("opcode=Opcode.NEG")
    required_ops = (
        '"+"',
        '"-"',
        '"*"',
        '"/"',
        '"//"',
        '"%"',
        '"&"',
        '"|"',
        '"^"',
        '"<<"',
        '">>"',
        '"=="',
        '"!="',
        '"<"',
        '"<="',
        '">"',
        '">="',
    )
    checks = {
        "numeric_guard_helper_present": bool(helper_source),
        "numeric_guard_called_before_map_binop": guard_call_index >= 0 and map_call_index >= 0 and guard_call_index < map_call_index,
        "numeric_guard_reports_direct_fallback": "direct numeric MIR opcode fallback" in expressions_source,
        "numeric_guard_primitive_kind_set_is_module_constant": (
            bool(primitive_kind_constant_source)
            and "canonical.kind in INLINE_PRIMITIVE_OPERATOR_KINDS" in shared_helper_source
        ),
        "numeric_guard_shared_type_helper_present": bool(shared_helper_source),
        "numeric_guard_shared_type_helper_excludes_str": "PrimitiveKind.STR" not in primitive_kind_constant_source,
        "numeric_guard_shared_type_helper_has_no_inline_kind_set": "PrimitiveKind." not in shared_helper_source,
        "numeric_guard_binop_uses_shared_type_helper": "_type_requires_inline_primitive_operator" in helper_source,
        "numeric_guard_covers_arithmetic_bitwise_shift_comparison": all(op in helper_source for op in required_ops),
        "numeric_guard_comparison_uses_operand_types": (
            "operand_types if expr.op in comparison_ops else (*operand_types, expr.resolved_type)" in helper_source
        ),
        "numeric_guard_binop_has_no_inline_primitive_kind_set": "PrimitiveKind." not in helper_source,
        "unary_numeric_guard_helper_present": bool(unary_helper_source),
        "unary_numeric_guard_called_before_neg_opcode": (
            unary_guard_call_index >= 0 and neg_opcode_index >= 0 and unary_guard_call_index < neg_opcode_index
        ),
        "unary_numeric_guard_covers_positive_negative_invert": all(
            op in unary_helper_source for op in ('"+"', '"-"', '"~"')
        ),
        "unary_numeric_guard_excludes_logical_not": '"not"' not in unary_helper_source,
        "unary_numeric_guard_uses_shared_type_helper": "_type_requires_inline_primitive_operator" in unary_helper_source,
        "unary_numeric_guard_has_no_inline_primitive_kind_set": "PrimitiveKind." not in unary_helper_source,
        "map_binop_unknown_operator_is_fail_fast": "Unsupported direct numeric opcode fallback" in expr_utils_source,
    }
    errors = [name for name, passed in checks.items() if not passed]
    return {
        "passed": not errors,
        "checks": checks,
        "errors": errors,
    }


def primitive_operator_gate_source() -> str:
    return textwrap.dedent(
        """
        def arithmetic(x: int64, y: int64) -> int64:
            return (x + y) - (x * y)

        def quotient(x: int64, y: int64) -> int64:
            return x // y

        def ratio(x: int64, y: int64) -> float64:
            return x / y

        def remainder(x: int64, y: int64) -> int64:
            return x % y

        def bit_ops(x: int64, y: int64) -> int64:
            return (x & y) | (x ^ y)

        def shifted(x: int64, y: int64) -> int64:
            return (x << y) + (x >> y)

        def int_cmp(x: int64, y: int64) -> bool:
            return (((x == y) | (x != y)) | ((x < y) | (x <= y))) | ((x > y) | (x >= y))

        def float_math(x: float64, y: float64) -> float64:
            return (x + y) / y

        def float_cmp(x: float64, y: float64) -> bool:
            return (((x == y) | (x != y)) | ((x < y) | (x <= y))) | ((x > y) | (x >= y))

        def bool_bits(x: bool, y: bool) -> bool:
            return (x & y) | (x ^ y)

        def bool_cmp(x: bool, y: bool) -> bool:
            return (((x == y) | (x != y)) | ((x < y) | (x <= y))) | ((x > y) | (x >= y))

        def mixed(x: int64, y: float64) -> float64:
            return x + y

        def plus_int(x: int64) -> int64:
            return +x

        def plus_float(x: float64) -> float64:
            return +x

        def plus_bool(x: bool) -> bool:
            return +x

        def neg_int(x: int64) -> int64:
            return -x

        def neg_float(x: float64) -> float64:
            return -x

        def invert_int(x: int64) -> int64:
            return ~x

        def invert_bool(x: bool) -> bool:
            return ~x

        def main() -> int64:
            return 0
    """
    ).lstrip()


def primitive_operator_gate_expected_targets() -> dict[str, set[str]]:
    return {
        "arithmetic": {"_add_int64_int64", "_sub_int64_int64", "_mul_int64_int64"},
        "quotient": {"_truncdiv_int64_int64"},
        "ratio": {"_div_int64_int64"},
        "remainder": {"_mod_int64_int64"},
        "bit_ops": {"_and_int64_int64", "_or_int64_int64", "_xor_int64_int64"},
        "shifted": {"_shl_int64_int64", "_shr_int64_int64"},
        "int_cmp": {
            "_eq_int64_int64",
            "_ne_int64_int64",
            "_lt_int64_int64",
            "_le_int64_int64",
            "_gt_int64_int64",
            "_ge_int64_int64",
        },
        "float_math": {"_add_float64_float64", "_div_float64_float64"},
        "float_cmp": {
            "_eq_float64_float64",
            "_ne_float64_float64",
            "_lt_float64_float64",
            "_le_float64_float64",
            "_gt_float64_float64",
            "_ge_float64_float64",
        },
        "bool_bits": {"_and_bool_bool", "_or_bool_bool", "_xor_bool_bool"},
        "bool_cmp": {
            "_eq_bool_bool",
            "_ne_bool_bool",
            "_lt_bool_bool",
            "_le_bool_bool",
            "_gt_bool_bool",
            "_ge_bool_bool",
        },
        "mixed": {"_add_int64_float64"},
        "plus_int": {"_pos_int64"},
        "plus_float": {"_pos_float64"},
        "plus_bool": {"_pos_bool"},
        "neg_int": {"_neg_int64"},
        "neg_float": {"_neg_float64"},
        "invert_int": {"_invert_int64"},
        "invert_bool": {"_invert_bool"},
    }


def _write_primitive_operator_gate_source(tmpdir: str) -> Path:
    path = Path(tmpdir) / "primitive_grounding_gate.cy"
    path.write_text(primitive_operator_gate_source(), encoding="utf-8")
    return path


def primitive_operator_mir_grounding_summary(*, root: Path = ROOT) -> dict[str, Any]:
    from cyc.compiler import _run_post_inference_hir_passes
    from cyc.hir.modules import load_semantic_hir
    from cyc.mir.ir import Opcode
    from cyc.mir.lower import MirLowerer

    expected_targets = primitive_operator_gate_expected_targets()
    numeric_opcodes = {
        Opcode.ADD,
        Opcode.SUB,
        Opcode.MUL,
        Opcode.DIV,
        Opcode.IDIV,
        Opcode.MOD,
        Opcode.NEG,
        Opcode.AND,
        Opcode.OR,
        Opcode.XOR,
        Opcode.SHL,
        Opcode.SHR,
        Opcode.CMP_EQ,
        Opcode.CMP_NE,
        Opcode.CMP_LT,
        Opcode.CMP_LE,
        Opcode.CMP_GT,
        Opcode.CMP_GE,
    }
    with tempfile.TemporaryDirectory() as tmpdir:
        path = _write_primitive_operator_gate_source(tmpdir)
        hir_module = load_semantic_hir(
            str(path),
            search_paths=[tmpdir, str(root)],
            compiled={},
            include_entry_declarations=True,
        )
        hir_module = _run_post_inference_hir_passes(hir_module)
        mir_module = MirLowerer().lower_module(hir_module)

    functions = {func.name: func for func in mir_module.functions}
    checked_functions: dict[str, dict[str, list[str]]] = {}
    numeric_opcode_leaks: dict[str, list[str]] = {}
    errors: list[str] = []
    for name, expected in expected_targets.items():
        func = functions.get(name)
        if func is None:
            errors.append(f"missing MIR function: {name}")
            continue
        targets: set[str] = set()
        leaked: list[str] = []
        for block in func.blocks.values():
            for instr in block.instructions:
                if instr.opcode == Opcode.CALL and instr.lhs is not None and instr.lhs.kind == "const":
                    targets.add(str(instr.lhs.value))
                if instr.opcode in numeric_opcodes:
                    leaked.append(instr.opcode.name)
            terminator_callee = getattr(getattr(block, "terminator", None), "callee", None)
            if terminator_callee is not None and terminator_callee.kind == "const":
                targets.add(str(terminator_callee.value))
        missing = sorted(expected - targets)
        if missing:
            errors.append(f"{name} missing grounded inline primitive call(s): {', '.join(missing)}")
        if leaked:
            numeric_opcode_leaks[name] = sorted(leaked)
            errors.append(f"{name} lowered user primitive operator to MIR numeric opcode(s): {', '.join(sorted(leaked))}")
        checked_functions[name] = {
            "expected_targets": sorted(expected),
            "actual_targets": sorted(targets),
        }
    return {
        "passed": not errors,
        "checked_functions": checked_functions,
        "numeric_opcode_leaks": numeric_opcode_leaks,
        "errors": errors,
    }


def primitive_operator_o0_inline_body_summary(*, root: Path = ROOT) -> dict[str, Any]:
    from cyc.compiler import compile_file
    from tools.compare_fibonacci_perf import inline_primitive_o0_body_summary

    expected_symbols = sorted(
        {symbol for targets in primitive_operator_gate_expected_targets().values() for symbol in targets}
    )
    with tempfile.TemporaryDirectory() as tmpdir:
        path = _write_primitive_operator_gate_source(tmpdir)
        ir = compile_file(str(path), search_paths=[tmpdir, str(root)], compiled={}, opt_level=0)
    body_checks = inline_primitive_o0_body_summary(ir)
    used_symbols = sorted(body_checks["used_inline_primitive_symbols"])
    missing = sorted(set(expected_symbols) - set(used_symbols))
    errors: list[str] = []
    if missing:
        errors.append(
            "representative primitive operator O0 IR did not use expected inline primitive symbol(s): "
            + ", ".join(missing)
        )
    return {
        "passed": not errors,
        "expected_symbols": expected_symbols,
        "used_inline_primitive_symbols": used_symbols,
        "missing_expected_symbols": missing,
        "o0_body_checks": body_checks,
        "errors": errors,
    }


def primitive_operator_optimized_residual_summary(
    *,
    root: Path = ROOT,
    opt_levels: tuple[str, ...] = REQUIRED_PRIMITIVE_OPERATOR_OPTIMIZED_RESIDUAL_OPTS,
) -> dict[str, Any]:
    from cyc.compiler import compile_file
    from cyc.optimization import assert_no_inline_primitive_calls, inline_primitive_symbols

    symbols = inline_primitive_symbols()
    checks: list[dict[str, Any]] = []
    errors: list[str] = []
    with tempfile.TemporaryDirectory() as tmpdir:
        path = _write_primitive_operator_gate_source(tmpdir)
        for opt in opt_levels:
            try:
                ir = compile_file(str(path), search_paths=[tmpdir, str(root)], compiled={}, opt_level=opt)
                assert_no_inline_primitive_calls(ir, opt)
            except Exception as exc:
                message = f"{opt}: {type(exc).__name__}: {exc}"
                errors.append(message)
                checks.append({"opt": opt, "passed": False, "error": message})
            else:
                checks.append({"opt": opt, "passed": True, "error": None})
    return {
        "passed": bool(symbols) and bool(checks) and not errors,
        "inline_primitive_symbol_count": len(symbols),
        "checks": checks,
        "errors": errors,
    }


def primitive_conversion_gate_source() -> str:
    return textwrap.dedent(
        """
        def widen_signed(x: int8) -> int64:
            y: int64 = x
            return y

        def widen_unsigned(x: uint8) -> uint64:
            y: uint64 = x
            return y

        def narrow_integer(x: int64) -> int8:
            y: int8 = x
            return y

        def signed_to_float(x: int32) -> float64:
            y: float64 = x
            return y

        def unsigned_to_float(x: uint32) -> float64:
            y: float64 = x
            return y

        def float_to_signed(x: float64) -> int32:
            y: int32 = x
            return y

        def float_to_unsigned(x: float64) -> uint32:
            y: uint32 = x
            return y

        def widen_float(x: float32) -> float64:
            y: float64 = x
            return y

        def narrow_float(x: float64) -> float32:
            y: float32 = x
            return y

        def main() -> int64:
            return widen_signed(-1)
    """
    ).lstrip()


def _write_primitive_conversion_gate_source(tmpdir: str) -> Path:
    path = Path(tmpdir) / "primitive_conversion_gate.cy"
    path.write_text(primitive_conversion_gate_source(), encoding="utf-8")
    return path


def primitive_conversion_ir_summary(*, root: Path = ROOT) -> dict[str, Any]:
    from cyc.compiler import compile_file
    from cyc.optimization import assert_no_inline_primitive_calls
    from tools.compare_fibonacci_perf import extract_ir_function

    errors: list[str] = []
    checks: dict[str, bool] = {}
    expected_snippets = {
        "widen_signed_uses_sext": ("widen_signed", "sext i8"),
        "widen_unsigned_uses_zext": ("widen_unsigned", "zext i8"),
        "narrow_integer_uses_trunc": ("narrow_integer", "trunc i64"),
        "signed_to_float_uses_sitofp": ("signed_to_float", "sitofp i32"),
        "unsigned_to_float_uses_uitofp": ("unsigned_to_float", "uitofp i32"),
        "float_to_signed_uses_saturating_intrinsic": ("float_to_signed", "llvm.fptosi.sat.i32.f64"),
        "float_to_unsigned_uses_saturating_intrinsic": ("float_to_unsigned", "llvm.fptoui.sat.i32.f64"),
        "widen_float_uses_fpext": ("widen_float", "fpext float"),
        "narrow_float_uses_fptrunc": ("narrow_float", "fptrunc double"),
    }
    with tempfile.TemporaryDirectory() as tmpdir:
        path = _write_primitive_conversion_gate_source(tmpdir)
        ir_o0 = compile_file(str(path), search_paths=[tmpdir, str(root)], compiled={}, opt_level=0)
        ir_o3 = compile_file(str(path), search_paths=[tmpdir, str(root)], compiled={}, opt_level=3)
    for check_name, (function_name, snippet) in expected_snippets.items():
        function_ir = extract_ir_function(ir_o0, function_name)
        passed = snippet in function_ir
        checks[check_name] = passed
        if not passed:
            errors.append(f"{function_name} O0 IR is missing expected conversion op: {snippet}")
    try:
        assert_no_inline_primitive_calls(ir_o3, 3)
    except Exception as exc:
        checks["optimized_residual_clean"] = False
        errors.append(f"O3 primitive conversion IR residual check failed: {type(exc).__name__}: {exc}")
    else:
        checks["optimized_residual_clean"] = True
    return {
        "passed": all(checks.values()) and not errors,
        "checks": checks,
        "errors": errors,
    }


def callable_storage_abi_guard_summary() -> dict[str, Any]:
    """Run the callable storage guard in reviewable phases."""

    state = SimpleNamespace()
    _run_compiler_gate_steps(state, ('callable_storage_prepare_01', 'callable_storage_prepare_02', 'callable_storage_prepare_03', 'callable_storage_prepare_04', 'callable_storage_prepare_05', 'callable_storage_prepare_06', 'callable_storage_prepare_07'))
    with tempfile.TemporaryDirectory(prefix='cy-callable-storage-abi-') as tmp:
        state.tmp = tmp
        _run_compiler_gate_steps(state, ('callable_storage_workspace_01', 'callable_storage_workspace_02', 'callable_storage_workspace_03', 'callable_storage_workspace_04', 'callable_storage_workspace_05', 'callable_storage_workspace_06', 'callable_storage_workspace_07', 'callable_storage_workspace_08', 'callable_storage_workspace_09'))
    _run_compiler_gate_steps(state, ('callable_storage_verify_01', 'callable_storage_verify_02', 'callable_storage_verify_03', 'callable_storage_verify_04', 'callable_storage_verify_05', 'callable_storage_verify_06', 'callable_storage_verify_07', 'callable_storage_verify_08', 'callable_storage_verify_09', 'callable_storage_verify_10', 'callable_storage_verify_11'))
    return _run_compiler_gate_step(state, 'callable_storage_finish')


def destructor_policy_guard_summary() -> dict[str, Any]:
    """Run the destructor policy guard in reviewable phases."""

    state = SimpleNamespace()
    _run_compiler_gate_steps(state, ('destructor_policy_prepare_01', 'destructor_policy_prepare_02'))
    with tempfile.TemporaryDirectory(prefix='cy-destructor-policy-') as tmp:
        state.tmp = tmp
        _run_compiler_gate_steps(state, ('destructor_policy_workspace_01', 'destructor_policy_workspace_02', 'destructor_policy_workspace_03', 'destructor_policy_workspace_04', 'destructor_policy_workspace_05', 'destructor_policy_workspace_06', 'destructor_policy_workspace_07', 'destructor_policy_workspace_08'))
    _run_compiler_gate_steps(state, ())
    return _run_compiler_gate_step(state, 'destructor_policy_finish')


def _llvm_function_ir(ir: str, name: str) -> str:
    start = 0
    while True:
        define_start = ir.find("define ", start)
        if define_start == -1:
            return ""
        line_end = ir.find("\n", define_start)
        if line_end == -1:
            line_end = len(ir)
        header = ir[define_start:line_end]
        if f'@"{name}"' in header or f"@{name}" in header:
            next_define = ir.find("\ndefine ", line_end)
            return ir[define_start:] if next_define == -1 else ir[define_start:next_define]
        start = line_end + 1


def _llvm_ir_has_call(ir: str, return_type: str, name: str) -> bool:
    return f'call {return_type} @"{name}"' in ir or f"call {return_type} @{name}" in ir


def _llvm_ir_has_invoke(ir: str, return_type: str, name: str) -> bool:
    return f'invoke {return_type} @"{name}"' in ir or f"invoke {return_type} @{name}" in ir


def _llvm_function_has_no_arg_signature(function_ir: str, return_type: str, name: str) -> bool:
    if not function_ir:
        return False
    header = function_ir.splitlines()[0]
    return f'define {return_type} @"{name}"()' in header or f"define {return_type} @{name}()" in header


def _llvm_ir_has_no_legacy_state(*irs: str) -> bool:
    return all("__cy_legacy_exc_state" not in ir for ir in irs)


def _llvm_ir_has_no_call_exc_flag(*irs: str) -> bool:
    return all("call_exc_flag" not in ir for ir in irs)


def external_lifecycle_guard_summary(*, root: Path = ROOT) -> dict[str, Any]:
    """Run the external lifecycle guard in reviewable phases."""

    state = SimpleNamespace(root=root)
    _run_compiler_gate_steps(state, ('external_lifecycle_prepare_01', 'external_lifecycle_prepare_02', 'external_lifecycle_prepare_03', 'external_lifecycle_prepare_04', 'external_lifecycle_prepare_05', 'external_lifecycle_prepare_06', 'external_lifecycle_prepare_07', 'external_lifecycle_prepare_08', 'external_lifecycle_prepare_09'))
    with tempfile.TemporaryDirectory(prefix='cy-external-lifecycle-') as tmp:
        state.tmp = tmp
        _run_compiler_gate_steps(state, ('external_lifecycle_workspace_01', 'external_lifecycle_workspace_02', 'external_lifecycle_workspace_03', 'external_lifecycle_workspace_04', 'external_lifecycle_workspace_05', 'external_lifecycle_workspace_06', 'external_lifecycle_workspace_07', 'external_lifecycle_workspace_08'))
    _run_compiler_gate_steps(state, ())
    return _run_compiler_gate_step(state, 'external_lifecycle_finish')


def run_gate(
    *,
    root: Path,
    runs: int,
    cy_opt: str,
    ir_guard_opt: str,
    extra_ir_guard_opts: list[str],
    max_ratio: float | None,
    cy_globs: list[str],
    cpp_exe: Path | None = None,
) -> dict[str, Any]:
    with tempfile.TemporaryDirectory(prefix="cy-compiler-runtime-gate-") as tmp:
        tmp_path = Path(tmp)
        exception_summary = tmp_path / "exception_abi.json"
        fibonacci_summary = tmp_path / "fibonacci.json"
        results = [
            _run_command(
                "exception_abi",
                build_exception_audit_command(
                    root=root,
                    summary_path=exception_summary,
                    cy_globs=cy_globs,
                ),
                exception_summary,
                cwd=root,
            ),
            _run_command(
                "fibonacci",
                build_fibonacci_command(
                    root=root,
                    summary_path=fibonacci_summary,
                    runs=runs,
                    cy_opt=cy_opt,
                    ir_guard_opt=ir_guard_opt,
                    extra_ir_guard_opts=extra_ir_guard_opts,
                    max_ratio=max_ratio,
                    cpp_exe=cpp_exe,
                ),
                fibonacci_summary,
                cwd=root,
            ),
            GateCommandResult(
                name="primitive_support",
                command=["internal:primitive_support_guard"],
                returncode=0,
                stdout="",
                stderr="",
                summary=primitive_support_guard_summary(),
            ),
            GateCommandResult(
                name="callable_storage_abi",
                command=["internal:callable_storage_abi_guard"],
                returncode=0,
                stdout="",
                stderr="",
                summary=callable_storage_abi_guard_summary(),
            ),
            GateCommandResult(
                name="destructor_policy",
                command=["internal:destructor_policy_guard"],
                returncode=0,
                stdout="",
                stderr="",
                summary=destructor_policy_guard_summary(),
            ),
        ]
        if (root / "cy").exists():
            results.append(GateCommandResult(
                name="external_lifecycle",
                command=["internal:external_lifecycle_guard"],
                returncode=0,
                stdout="",
                stderr="",
                summary=external_lifecycle_guard_summary(root=root),
            ))
        return combine_gate_summary(results)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", type=Path, default=ROOT)
    parser.add_argument("--runs", type=int, default=3)
    parser.add_argument("--cy-opt", default="-O3")
    parser.add_argument("--ir-guard-opt", default="-O3")
    parser.add_argument(
        "--extra-ir-guard-opt",
        action="append",
        default=None,
        help="Additional optimization level for the Fibonacci IR guard. Defaults to -O1 and -O2.",
    )
    parser.add_argument("--max-ratio", type=float, default=1.25)
    parser.add_argument(
        "--cpp-exe",
        type=Path,
        default=None,
        help=(
            "Optional prebuilt C++ fibonacci baseline executable passed through "
            "to compare_fibonacci_perf.py."
        ),
    )
    parser.add_argument(
        "--cy-glob",
        action="append",
        default=None,
        help="Cy source glob for the exception ABI audit. Defaults to the repository sample set.",
    )
    parser.add_argument(
        "--summary-json",
        type=Path,
        default=None,
        help="Write a combined machine-readable gate summary to this JSON file.",
    )
    args = parser.parse_args()

    if args.runs <= 0:
        raise SystemExit("--runs must be positive")
    if args.max_ratio is not None and args.max_ratio <= 0:
        raise SystemExit("--max-ratio must be positive")

    root = args.root.resolve()
    summary = run_gate(
        root=root,
        runs=args.runs,
        cy_opt=args.cy_opt,
        ir_guard_opt=args.ir_guard_opt,
        extra_ir_guard_opts=args.extra_ir_guard_opt or list(DEFAULT_EXTRA_IR_GUARD_OPTS),
        max_ratio=args.max_ratio,
        cy_globs=args.cy_glob or list(DEFAULT_CY_GLOBS),
        cpp_exe=args.cpp_exe,
    )
    if args.summary_json is not None:
        args.summary_json.parent.mkdir(parents=True, exist_ok=True)
        args.summary_json.write_text(json.dumps(summary, indent=2, sort_keys=True) + "\n", encoding="utf-8")

    exception_totals = (summary.get("exception_abi") or {}).get("cy_sources", {}).get("totals", {})
    fibonacci_ratio = (summary.get("fibonacci") or {}).get("ratio", {}).get("cy_best_over_cpp_best")
    print(f"Compiler/runtime optimization gate: {'passed' if summary['passed'] else 'failed'}")
    if exception_totals:
        print(
            "Exception ABI audit: "
            f"files={exception_totals.get('files')}, "
            f"explicit_files={exception_totals.get('explicit_files')}, "
            f"marker_files={exception_totals.get('marker_files')}, "
            f"error_files={exception_totals.get('error_files')}, "
            f"legacy_callable_targets={exception_totals.get('legacy_callable_storage_targets')}"
        )
    if isinstance(fibonacci_ratio, (int, float)):
        print(f"Fibonacci Cy/C++ best ratio: {fibonacci_ratio:.3f}x")
    primitive_support = summary.get("primitive_support") or {}
    primitive_count = primitive_support.get("inline_primitive_symbol_count")
    if isinstance(primitive_count, int):
        print(f"Inline primitive registry: symbols={primitive_count}")
    external_lifecycle = summary.get("external_lifecycle") or {}
    if "passed" in external_lifecycle:
        print(f"External lifecycle cleanup: {'passed' if external_lifecycle.get('passed') else 'failed'}")
    for name, command in summary["commands"].items():
        if not command["passed"]:
            print(f"{name} failed with returncode={command['returncode']}", file=sys.stderr)
            if command["error"]:
                print(command["error"], file=sys.stderr)
            if command["stderr"]:
                print(command["stderr"].rstrip(), file=sys.stderr)
    return 0 if summary["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
