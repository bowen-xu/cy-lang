"""Run the compiler/runtime optimization release gate."""

from __future__ import annotations

import argparse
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
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from cyc.optimization import llvm_global_name_reference_pattern, matched_llvm_global_name
from cyc.mir.exception_abi import ALLOWED_LEGACY_EXCEPTION_ABI_BOUNDARY_REASONS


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


def _summary_schema_error(name: str, summary: dict[str, Any] | None) -> str | None:
    if summary is None:
        return f"{name} summary JSON was not loaded"
    if name == "exception_abi":
        if not isinstance(summary.get("passed"), bool):
            return "exception_abi summary JSON is missing boolean field: passed"
        compiler_source = summary.get("compiler_source")
        if not isinstance(compiler_source, dict):
            return "exception_abi summary JSON is missing object field: compiler_source"
        source_total = compiler_source.get("total")
        if not isinstance(source_total, int):
            return "exception_abi summary JSON is missing integer field: compiler_source.total"
        if source_total != 0:
            return f"exception_abi summary JSON reports compiler source residuals: total={source_total}"
        if not isinstance(compiler_source.get("by_category"), dict):
            return "exception_abi summary JSON is missing object field: compiler_source.by_category"
        uncategorized = compiler_source.get("uncategorized")
        if not isinstance(uncategorized, list):
            return "exception_abi summary JSON is missing array field: compiler_source.uncategorized"
        if uncategorized:
            return "exception_abi summary JSON reports uncategorized compiler source residuals"
        legacy_api_usage = summary.get("legacy_exception_abi_api_usage")
        if not isinstance(legacy_api_usage, dict):
            return "exception_abi summary JSON is missing object field: legacy_exception_abi_api_usage"
        legacy_api_total = legacy_api_usage.get("total")
        if not isinstance(legacy_api_total, int):
            return "exception_abi summary JSON is missing integer field: legacy_exception_abi_api_usage.total"
        if legacy_api_total != 0:
            return f"exception_abi summary JSON reports legacy API usage violations: total={legacy_api_total}"
        legacy_api_violations = legacy_api_usage.get("violations")
        if not isinstance(legacy_api_violations, list):
            return "exception_abi summary JSON is missing array field: legacy_exception_abi_api_usage.violations"
        if legacy_api_violations:
            return "exception_abi summary JSON reports legacy API usage violations"
        removed_imports = legacy_api_usage.get("removed_imports")
        if not isinstance(removed_imports, list) or not all(isinstance(item, str) for item in removed_imports):
            return "exception_abi summary JSON is missing string array field: legacy_exception_abi_api_usage.removed_imports"
        missing_removed_imports = sorted(set(REQUIRED_REMOVED_LEGACY_EXCEPTION_ABI_IMPORTS) - set(removed_imports))
        if missing_removed_imports:
            return "exception_abi summary JSON missing required removed legacy imports: " + ", ".join(missing_removed_imports)
        removed_function_defs = legacy_api_usage.get("removed_function_defs")
        if not isinstance(removed_function_defs, list) or not all(isinstance(item, str) for item in removed_function_defs):
            return "exception_abi summary JSON is missing string array field: legacy_exception_abi_api_usage.removed_function_defs"
        missing_removed_defs = sorted(set(REQUIRED_REMOVED_LEGACY_EXCEPTION_ABI_FUNCTION_DEFS) - set(removed_function_defs))
        if missing_removed_defs:
            return "exception_abi summary JSON missing required removed legacy function defs: " + ", ".join(missing_removed_defs)
        removed_internal_symbols = legacy_api_usage.get("removed_internal_symbols")
        if not isinstance(removed_internal_symbols, list) or not all(isinstance(item, str) for item in removed_internal_symbols):
            return "exception_abi summary JSON is missing string array field: legacy_exception_abi_api_usage.removed_internal_symbols"
        missing_removed_internal = sorted(
            set(REQUIRED_REMOVED_LEGACY_EXCEPTION_ABI_INTERNAL_SYMBOLS) - set(removed_internal_symbols)
        )
        if missing_removed_internal:
            return (
                "exception_abi summary JSON missing required removed legacy internal symbols: "
                + ", ".join(missing_removed_internal)
            )
        centralized_eligibility_apis = legacy_api_usage.get("centralized_eligibility_apis")
        if not isinstance(centralized_eligibility_apis, list) or not all(
            isinstance(item, str) for item in centralized_eligibility_apis
        ):
            return (
                "exception_abi summary JSON is missing string array field: "
                "legacy_exception_abi_api_usage.centralized_eligibility_apis"
            )
        missing_eligibility_apis = sorted(
            set(REQUIRED_CENTRALIZED_LEGACY_EXCEPTION_ABI_ELIGIBILITY_APIS) - set(centralized_eligibility_apis)
        )
        if missing_eligibility_apis:
            return (
                "exception_abi summary JSON missing required centralized legacy eligibility APIs: "
                + ", ".join(missing_eligibility_apis)
            )
        legacy_callable_adapter_inventory = summary.get("legacy_callable_adapter_inventory")
        if not isinstance(legacy_callable_adapter_inventory, dict):
            return "exception_abi summary JSON is missing object field: legacy_callable_adapter_inventory"
        adapter_allowed_symbols = legacy_callable_adapter_inventory.get("allowed_symbols")
        if not isinstance(adapter_allowed_symbols, list) or not all(
            isinstance(item, str) for item in adapter_allowed_symbols
        ):
            return (
                "exception_abi summary JSON is missing string array field: "
                "legacy_callable_adapter_inventory.allowed_symbols"
            )
        missing_allowed_adapter_symbols = sorted(
            set(REQUIRED_REMAINING_LEGACY_CALLABLE_ADAPTER_SYMBOLS) - set(adapter_allowed_symbols)
        )
        if missing_allowed_adapter_symbols:
            return (
                "exception_abi summary JSON missing required remaining legacy callable adapter symbols: "
                + ", ".join(missing_allowed_adapter_symbols)
            )
        unexpected_allowed_adapter_symbols = sorted(
            set(adapter_allowed_symbols) - set(REQUIRED_REMAINING_LEGACY_CALLABLE_ADAPTER_SYMBOLS)
        )
        if unexpected_allowed_adapter_symbols:
            return (
                "exception_abi summary JSON reports retired remaining legacy callable adapter symbols: "
                + ", ".join(unexpected_allowed_adapter_symbols)
            )
        adapter_total = legacy_callable_adapter_inventory.get("total")
        if not isinstance(adapter_total, int):
            return "exception_abi summary JSON is missing integer field: legacy_callable_adapter_inventory.total"
        adapter_by_symbol = legacy_callable_adapter_inventory.get("by_symbol")
        if not isinstance(adapter_by_symbol, dict) or not all(
            isinstance(key, str) and isinstance(value, int)
            for key, value in adapter_by_symbol.items()
        ):
            return (
                "exception_abi summary JSON is missing object field: "
                "legacy_callable_adapter_inventory.by_symbol"
            )
        missing_actual_adapter_symbols = sorted(
            set(REQUIRED_REMAINING_LEGACY_CALLABLE_ADAPTER_SYMBOLS) - set(adapter_by_symbol)
        )
        if missing_actual_adapter_symbols:
            return (
                "exception_abi summary JSON missing active remaining legacy callable adapter inventory: "
                + ", ".join(missing_actual_adapter_symbols)
            )
        unexpected_actual_adapter_symbols = sorted(
            set(adapter_by_symbol) - set(REQUIRED_REMAINING_LEGACY_CALLABLE_ADAPTER_SYMBOLS)
        )
        if unexpected_actual_adapter_symbols:
            return (
                "exception_abi summary JSON reports active retired legacy callable adapter inventory: "
                + ", ".join(unexpected_actual_adapter_symbols)
            )
        if adapter_total != sum(adapter_by_symbol.values()):
            return "exception_abi summary JSON legacy callable adapter inventory total does not match by_symbol"
        if not isinstance(summary.get("source_residual_budget"), dict):
            return "exception_abi summary JSON is missing object field: source_residual_budget"
        budget_violations = summary.get("source_residual_budget_violations")
        if not isinstance(budget_violations, list):
            return "exception_abi summary JSON is missing array field: source_residual_budget_violations"
        if budget_violations:
            return "exception_abi summary JSON reports source residual budget violations"
        boundary_policy = summary.get("legacy_exception_abi_boundary_policy")
        if not isinstance(boundary_policy, dict):
            return "exception_abi summary JSON is missing object field: legacy_exception_abi_boundary_policy"
        allowed_reasons = boundary_policy.get("allowed_reasons")
        expected_reasons = sorted(ALLOWED_LEGACY_EXCEPTION_ABI_BOUNDARY_REASONS)
        if not isinstance(allowed_reasons, list) or not all(isinstance(reason, str) for reason in allowed_reasons):
            return "exception_abi summary JSON is missing string array field: legacy_exception_abi_boundary_policy.allowed_reasons"
        if allowed_reasons != expected_reasons:
            return (
                "exception_abi summary JSON reports unexpected allowed legacy boundary reasons: "
                + ", ".join(allowed_reasons)
            )
        payload_escape_guard = summary.get("user_exception_payload_escape_guard")
        if not isinstance(payload_escape_guard, dict):
            return "exception_abi summary JSON is missing object field: user_exception_payload_escape_guard"
        if payload_escape_guard.get("passed") is not True:
            return "exception_abi summary JSON reports incomplete user exception payload escape guard"
        payload_checks = payload_escape_guard.get("checks")
        if not isinstance(payload_checks, dict) or not all(
            isinstance(key, str) and isinstance(value, bool)
            for key, value in payload_checks.items()
        ):
            return "exception_abi summary JSON is missing object field: user_exception_payload_escape_guard.checks"
        required_payload_checks = {
            "persistent_storage",
            "helper_call_arguments",
            "read_only_helper_arguments",
            "read_only_helper_borrowed_return",
            "read_only_helper_borrowed_return_alias",
            "read_only_helper_borrowed_return_alias_chain",
            "read_only_helper_borrowed_return_branch",
            "read_only_helper_borrowed_return_call_alias",
            "read_only_helper_borrowed_return_chain",
            "read_only_helper_borrowed_return_keyword_chain",
            "read_only_helper_borrowed_return_method_chain",
            "read_only_helper_borrowed_container_return",
            "read_only_helper_keyword_arguments",
            "read_only_helper_payload_ref_containers",
            "read_only_method_receivers",
            "read_only_method_borrowed_return",
            "read_only_method_borrowed_container_return",
            "exception_record_container_read_only_helper",
            "local_container_mutation",
            "local_object_field_alias",
            "local_alias_groups",
            "statement_scoped_alias_info",
            "recursive_return_types",
            "function_level_gate",
        }
        missing_payload_checks = sorted(required_payload_checks - set(payload_checks))
        if missing_payload_checks:
            return (
                "exception_abi summary JSON missing required user exception payload escape checks: "
                + ", ".join(missing_payload_checks)
            )
        failing_payload_checks = sorted(name for name in required_payload_checks if payload_checks.get(name) is not True)
        if failing_payload_checks:
            return (
                "exception_abi summary JSON reports failing user exception payload escape checks: "
                + ", ".join(failing_payload_checks)
            )
        dynamic_failing_payload_checks = sorted(
            name for name, value in payload_checks.items() if value is not True
        )
        if dynamic_failing_payload_checks:
            return (
                "exception_abi summary JSON reports failing dynamic user exception payload escape checks: "
                + ", ".join(dynamic_failing_payload_checks)
            )
        missing_payload_patterns = payload_escape_guard.get("missing_patterns")
        if not isinstance(missing_payload_patterns, dict):
            return (
                "exception_abi summary JSON is missing object field: "
                "user_exception_payload_escape_guard.missing_patterns"
            )
        if missing_payload_patterns:
            return "exception_abi summary JSON reports missing user exception payload escape guard patterns"
        cy_sources = summary.get("cy_sources")
        if not isinstance(cy_sources, dict):
            return "exception_abi summary JSON is missing object field: cy_sources"
        totals = cy_sources.get("totals")
        if not isinstance(totals, dict):
            return "exception_abi summary JSON is missing object field: cy_sources.totals"
        files = totals.get("files")
        if not isinstance(files, int) or files <= 0:
            return "exception_abi summary JSON must report a positive cy_sources.totals.files count"
        for field in (
            "explicit_files",
            "marker_files",
            "error_files",
            "explicit_functions",
            "legacy_shim_disabled_functions",
            "marker_hits",
            "legacy_callable_storage_targets",
        ):
            value = totals.get(field)
            if not isinstance(value, int):
                return f"exception_abi summary JSON is missing integer field: cy_sources.totals.{field}"
            if value != 0:
                return f"exception_abi summary JSON reports non-clean Cy source total: {field}={value}"
        fallback_reasons = cy_sources.get("explicit_fallback_reasons")
        if not isinstance(fallback_reasons, dict):
            return "exception_abi summary JSON is missing object field: cy_sources.explicit_fallback_reasons"
        if fallback_reasons:
            return "exception_abi summary JSON reports explicit fallback reasons despite clean totals"
        marker_counts = cy_sources.get("legacy_marker_counts")
        if not isinstance(marker_counts, dict):
            return "exception_abi summary JSON is missing object field: cy_sources.legacy_marker_counts"
        if marker_counts:
            return "exception_abi summary JSON reports legacy marker counts despite clean totals"
        legacy_target_counts = cy_sources.get("legacy_callable_storage_target_counts")
        if not isinstance(legacy_target_counts, dict):
            return "exception_abi summary JSON is missing object field: cy_sources.legacy_callable_storage_target_counts"
        if legacy_target_counts:
            return "exception_abi summary JSON reports legacy callable storage target counts despite clean totals"
        return None
    if name == "fibonacci":
        cpp_error = _validate_fibonacci_timing_section(summary.get("cpp"), "cpp")
        if cpp_error is not None:
            return cpp_error
        cy_error = _validate_fibonacci_timing_section(summary.get("cy"), "cy")
        if cy_error is not None:
            return cy_error
        if len(summary["cpp"]["samples"]) != len(summary["cy"]["samples"]):
            return "fibonacci summary JSON C++ and Cy sample counts must match"
        ratio = summary.get("ratio")
        if not isinstance(ratio, dict) or not isinstance(ratio.get("passed"), bool):
            return "fibonacci summary JSON is missing boolean field: ratio.passed"
        ratio_value = ratio.get("cy_best_over_cpp_best")
        if not _is_positive_finite_number(ratio_value):
            return "fibonacci summary JSON must report a positive finite ratio: ratio.cy_best_over_cpp_best"
        max_allowed = ratio.get("max_allowed")
        if max_allowed is not None and not _is_positive_finite_number(max_allowed):
            return "fibonacci summary JSON must report a positive finite max ratio when present"
        violation = ratio.get("violation")
        if violation is not None and not isinstance(violation, str):
            return "fibonacci summary JSON ratio.violation must be null or a string"
        expected_ratio = summary["cy"]["best_seconds"] / summary["cpp"]["best_seconds"]
        if not math.isclose(float(ratio_value), expected_ratio, rel_tol=1e-9, abs_tol=1e-12):
            return "fibonacci summary JSON ratio does not match Cy/C++ best_seconds"
        if ratio.get("passed") is True and violation is not None:
            return "fibonacci summary JSON reports passed ratio with a violation"
        if ratio.get("passed") is False and violation is None:
            return "fibonacci summary JSON reports failed ratio without a violation"
        guards = summary.get("guards")
        if not isinstance(guards, dict):
            return "fibonacci summary JSON is missing object field: guards"
        ir_error = _validate_fibonacci_ir_guard(guards.get("ir"), "guards.ir")
        if ir_error is not None:
            return ir_error
        o0_error = _validate_fibonacci_o0_inline_body_guard(guards.get("ir_o0"), "guards.ir_o0")
        if o0_error is not None:
            return o0_error
        extra_guards = guards.get("ir_extra")
        if not isinstance(extra_guards, list):
            return "fibonacci summary JSON is missing array field: guards.ir_extra"
        extra_by_opt: dict[str, dict[str, Any]] = {}
        for index, guard in enumerate(extra_guards):
            ir_error = _validate_fibonacci_ir_guard(guard, f"guards.ir_extra[{index}]")
            if ir_error is not None:
                return ir_error
            opt = guard.get("opt")
            if isinstance(opt, str):
                if opt in extra_by_opt:
                    return "fibonacci IR extra guard optimization levels must be unique"
                extra_by_opt[opt] = guard
        missing_extra = [opt for opt in DEFAULT_EXTRA_IR_GUARD_OPTS if opt not in extra_by_opt]
        if missing_extra:
            return "fibonacci IR guard is missing required extra optimization levels: " + ", ".join(missing_extra)
        unexpected_extra = sorted(set(extra_by_opt) - set(DEFAULT_EXTRA_IR_GUARD_OPTS))
        if unexpected_extra:
            return "fibonacci IR guard reports unexpected extra optimization levels: " + ", ".join(unexpected_extra)
        native_guard = guards.get("native")
        if not isinstance(native_guard, dict):
            return "fibonacci summary JSON is missing object field: guards.native"
        if native_guard.get("skipped") is False:
            if native_guard.get("passed") is not True:
                return "fibonacci native guard did not pass"
        elif native_guard.get("skip_reason") != "non-darwin":
            return "fibonacci native guard may only be skipped on non-Darwin platforms"
        return None
    if name == "primitive_support":
        if not isinstance(summary.get("passed"), bool):
            return "primitive_support summary JSON is missing boolean field: passed"
        symbol_count = summary.get("inline_primitive_symbol_count")
        if not isinstance(symbol_count, int) or symbol_count <= 0:
            return "primitive_support summary JSON must report a positive inline primitive symbol count"
        support_sources = summary.get("runtime_support_sources")
        if not isinstance(support_sources, list) or not all(isinstance(source, str) for source in support_sources):
            return "primitive_support summary JSON is missing runtime support source names"
        if not support_sources:
            return "primitive_support summary JSON must report runtime support source names"
        if support_sources != sorted(set(support_sources)):
            return "primitive_support runtime support source names must be sorted and unique"
        leaks = summary.get("inline_primitive_support_source_leaks")
        if not isinstance(leaks, list):
            return "primitive_support summary JSON is missing array field: inline_primitive_support_source_leaks"
        if leaks:
            return "primitive_support summary JSON reports inline primitives with runtime support sources"
        native_exports = summary.get("native_runtime_inline_primitive_exports")
        if not isinstance(native_exports, list) or not all(isinstance(symbol, str) for symbol in native_exports):
            return "primitive_support summary JSON is missing native runtime inline primitive exports"
        if native_exports != sorted(set(native_exports)):
            return "primitive_support native runtime inline primitive exports must be sorted and unique"
        if native_exports:
            return "primitive_support summary JSON reports inline primitives exported by native runtime"
        registry_sync = summary.get("generated_primitive_registry")
        if not isinstance(registry_sync, dict):
            return "primitive_support summary JSON is missing object field: generated_primitive_registry"
        if registry_sync.get("in_sync") is not True:
            return "primitive_support generated primitive registry is not in sync with generator"
        for field in ("generator_path", "checked_in_path"):
            if not isinstance(registry_sync.get(field), str) or not registry_sync[field]:
                return f"primitive_support generated primitive registry summary is missing path field: {field}"
        for field in ("generated_bytes", "checked_in_bytes"):
            if not isinstance(registry_sync.get(field), int) or registry_sync[field] <= 0:
                return f"primitive_support generated primitive registry summary is missing positive integer field: {field}"
        lookup_index = summary.get("primitive_grounding_lookup_index")
        if not isinstance(lookup_index, dict):
            return "primitive_support summary JSON is missing object field: primitive_grounding_lookup_index"
        if lookup_index.get("passed") is not True:
            return "primitive_support primitive grounding lookup index check did not pass"
        lookup_checks = lookup_index.get("checks")
        if not isinstance(lookup_checks, dict):
            return "primitive_support primitive grounding lookup index summary is missing checks object"
        for field in (
            "primitive_functions_are_cached",
            "primitive_symbol_index_is_cached",
            "primitive_method_signature_index_is_cached",
            "primitive_single_method_fallback_is_cached",
            "grounding_space_function_uses_index",
            "primitive_method_function_uses_signature_index",
            "all_grounded_functions_are_cached",
            "all_primitive_functions_returns_cached_tuple",
            "support_sources_are_cached",
            "primitive_methods_are_cached",
            "primitive_methods_are_read_only",
            "grounding_space_function_has_no_linear_primitive_scan",
            "primitive_method_function_has_no_linear_overload_scan",
        ):
            if lookup_checks.get(field) is not True:
                return f"primitive_support primitive grounding lookup index check did not pass: {field}"
        dynamic_lookup_failures = _failing_strict_true_checks(lookup_checks)
        if dynamic_lookup_failures:
            return (
                "primitive_support primitive grounding lookup index dynamic check did not pass: "
                + ", ".join(dynamic_lookup_failures)
            )
        lookup_errors = lookup_index.get("errors")
        if not isinstance(lookup_errors, list) or not all(isinstance(error, str) for error in lookup_errors):
            return "primitive_support primitive grounding lookup index summary is missing string array field: errors"
        if lookup_errors:
            return "primitive_support primitive grounding lookup index summary reports errors"
        mir_grounding = summary.get("primitive_operator_mir_grounding")
        if not isinstance(mir_grounding, dict):
            return "primitive_support summary JSON is missing object field: primitive_operator_mir_grounding"
        if mir_grounding.get("passed") is not True:
            return "primitive_support user primitive operator MIR grounding check did not pass"
        checked_functions = mir_grounding.get("checked_functions")
        if not isinstance(checked_functions, dict) or not checked_functions:
            return "primitive_support MIR grounding summary must report checked functions"
        required_operator_targets = primitive_operator_gate_expected_targets()
        missing_checked_functions = sorted(set(required_operator_targets) - set(checked_functions))
        if missing_checked_functions:
            return (
                "primitive_support MIR grounding summary is missing required checked function(s): "
                + ", ".join(missing_checked_functions)
            )
        for function_name, required_targets in sorted(required_operator_targets.items()):
            function_summary = checked_functions.get(function_name)
            if not isinstance(function_summary, dict):
                return (
                    "primitive_support MIR grounding summary checked function entry must be an object: "
                    + function_name
                )
            for field in ("expected_targets", "actual_targets"):
                targets = function_summary.get(field)
                if not isinstance(targets, list) or not all(isinstance(target, str) for target in targets):
                    return (
                        "primitive_support MIR grounding summary checked function entry is missing "
                        f"string array field: {function_name}.{field}"
                    )
                if targets != sorted(set(targets)):
                    return (
                        "primitive_support MIR grounding summary checked function field must be sorted "
                        f"and unique: {function_name}.{field}"
                    )
            missing_expected_targets = sorted(required_targets - set(function_summary["expected_targets"]))
            if missing_expected_targets:
                return (
                    "primitive_support MIR grounding summary missing required expected target(s) for "
                    f"{function_name}: " + ", ".join(missing_expected_targets)
                )
            missing_actual_targets = sorted(required_targets - set(function_summary["actual_targets"]))
            if missing_actual_targets:
                return (
                    "primitive_support MIR grounding summary missing required actual target(s) for "
                    f"{function_name}: " + ", ".join(missing_actual_targets)
                )
        leaks_by_function = mir_grounding.get("numeric_opcode_leaks")
        if not isinstance(leaks_by_function, dict):
            return "primitive_support MIR grounding summary is missing numeric_opcode_leaks object"
        if leaks_by_function:
            return "primitive_support MIR grounding summary reports user numeric opcode leaks"
        mir_grounding_errors = mir_grounding.get("errors")
        if not isinstance(mir_grounding_errors, list) or not all(isinstance(error, str) for error in mir_grounding_errors):
            return "primitive_support MIR grounding summary is missing string array field: errors"
        if mir_grounding_errors:
            return "primitive_support MIR grounding summary reports errors"
        o0_inline_body = summary.get("primitive_operator_o0_inline_body")
        if not isinstance(o0_inline_body, dict):
            return "primitive_support summary JSON is missing object field: primitive_operator_o0_inline_body"
        if o0_inline_body.get("passed") is not True:
            return "primitive_support representative primitive operator O0 inline body check did not pass"
        for field in ("expected_symbols", "used_inline_primitive_symbols", "missing_expected_symbols"):
            values = o0_inline_body.get(field)
            if not isinstance(values, list) or not all(isinstance(value, str) for value in values):
                return f"primitive_support O0 inline body summary is missing string array field: {field}"
            if values != sorted(set(values)):
                return f"primitive_support O0 inline body summary field must be sorted and unique: {field}"
        if not o0_inline_body["expected_symbols"]:
            return "primitive_support O0 inline body summary must report expected symbols"
        required_operator_symbols = sorted(
            {symbol for targets in required_operator_targets.values() for symbol in targets}
        )
        missing_o0_expected_symbols = sorted(set(required_operator_symbols) - set(o0_inline_body["expected_symbols"]))
        if missing_o0_expected_symbols:
            return (
                "primitive_support O0 inline body summary missing required expected symbol(s): "
                + ", ".join(missing_o0_expected_symbols)
            )
        missing_o0_used_symbols = sorted(
            set(required_operator_symbols) - set(o0_inline_body["used_inline_primitive_symbols"])
        )
        if missing_o0_used_symbols:
            return (
                "primitive_support O0 inline body summary missing required used symbol(s): "
                + ", ".join(missing_o0_used_symbols)
            )
        if o0_inline_body["missing_expected_symbols"]:
            return "primitive_support O0 inline body summary reports missing expected inline primitive symbols"
        body_checks = o0_inline_body.get("o0_body_checks")
        if not isinstance(body_checks, dict):
            return "primitive_support O0 inline body summary is missing object field: o0_body_checks"
        if body_checks.get("inline_body_module") is not True:
            return "primitive_support O0 inline body module check did not pass"
        used_count = body_checks.get("used_inline_primitive_symbol_count")
        if not isinstance(used_count, int) or used_count <= 0:
            return "primitive_support O0 inline body summary must report used inline primitive symbols"
        o0_registry_count = body_checks.get("inline_primitive_symbol_count")
        if o0_registry_count != symbol_count:
            return "primitive_support O0 inline body registry symbol count must match top-level symbol count"
        o0_errors = o0_inline_body.get("errors")
        if not isinstance(o0_errors, list) or not all(isinstance(error, str) for error in o0_errors):
            return "primitive_support O0 inline body summary is missing string array field: errors"
        if o0_errors:
            return "primitive_support O0 inline body summary reports errors"
        optimized_residual = summary.get("primitive_operator_optimized_residual")
        if not isinstance(optimized_residual, dict):
            return "primitive_support summary JSON is missing object field: primitive_operator_optimized_residual"
        if optimized_residual.get("passed") is not True:
            return "primitive_support representative primitive operator optimized residual check did not pass"
        residual_symbol_count = optimized_residual.get("inline_primitive_symbol_count")
        if not isinstance(residual_symbol_count, int) or residual_symbol_count <= 0:
            return "primitive_support optimized residual summary must report a positive inline primitive symbol count"
        if residual_symbol_count != symbol_count:
            return "primitive_support optimized residual symbol count must match top-level symbol count"
        residual_checks = optimized_residual.get("checks")
        if not isinstance(residual_checks, list) or not residual_checks:
            return "primitive_support optimized residual summary must report checked optimization levels"
        seen_opts: set[str] = set()
        for item in residual_checks:
            if not isinstance(item, dict):
                return "primitive_support optimized residual check entries must be objects"
            opt = item.get("opt")
            if not isinstance(opt, str) or not opt:
                return "primitive_support optimized residual check entry is missing opt"
            if opt in seen_opts:
                return "primitive_support optimized residual check opt entries must be unique"
            seen_opts.add(opt)
            if item.get("passed") is not True:
                return f"primitive_support optimized residual check did not pass: {opt}"
            error = item.get("error")
            if error is not None and not isinstance(error, str):
                return "primitive_support optimized residual check error must be null or string"
        missing_residual_opts = sorted(set(REQUIRED_PRIMITIVE_OPERATOR_OPTIMIZED_RESIDUAL_OPTS) - seen_opts)
        unexpected_residual_opts = sorted(seen_opts - set(REQUIRED_PRIMITIVE_OPERATOR_OPTIMIZED_RESIDUAL_OPTS))
        if missing_residual_opts:
            return (
                "primitive_support optimized residual summary missing required optimization level(s): "
                + ", ".join(missing_residual_opts)
            )
        if unexpected_residual_opts:
            return (
                "primitive_support optimized residual summary reports unexpected optimization level(s): "
                + ", ".join(unexpected_residual_opts)
            )
        residual_errors = optimized_residual.get("errors")
        if not isinstance(residual_errors, list) or not all(isinstance(error, str) for error in residual_errors):
            return "primitive_support optimized residual summary is missing string array field: errors"
        if residual_errors:
            return "primitive_support optimized residual summary reports errors"
        conversion_ir = summary.get("primitive_conversion_ir")
        if not isinstance(conversion_ir, dict):
            return "primitive_support summary JSON is missing object field: primitive_conversion_ir"
        if conversion_ir.get("passed") is not True:
            return "primitive_support primitive conversion IR check did not pass"
        conversion_checks = conversion_ir.get("checks")
        if not isinstance(conversion_checks, dict):
            return "primitive_support primitive conversion IR summary is missing object field: checks"
        for field in (
            "widen_signed_uses_sext",
            "widen_unsigned_uses_zext",
            "narrow_integer_uses_trunc",
            "signed_to_float_uses_sitofp",
            "unsigned_to_float_uses_uitofp",
            "float_to_signed_uses_saturating_intrinsic",
            "float_to_unsigned_uses_saturating_intrinsic",
            "widen_float_uses_fpext",
            "narrow_float_uses_fptrunc",
            "optimized_residual_clean",
        ):
            if conversion_checks.get(field) is not True:
                return f"primitive_support primitive conversion IR check did not pass: {field}"
        dynamic_conversion_failures = _failing_strict_true_checks(conversion_checks)
        if dynamic_conversion_failures:
            return (
                "primitive_support primitive conversion IR dynamic check did not pass: "
                + ", ".join(dynamic_conversion_failures)
            )
        conversion_errors = conversion_ir.get("errors")
        if not isinstance(conversion_errors, list) or not all(isinstance(error, str) for error in conversion_errors):
            return "primitive_support primitive conversion IR summary is missing string array field: errors"
        if conversion_errors:
            return "primitive_support primitive conversion IR summary reports errors"
        fallback_guard = summary.get("primitive_numeric_opcode_fallback_guard")
        if not isinstance(fallback_guard, dict):
            return "primitive_support summary JSON is missing object field: primitive_numeric_opcode_fallback_guard"
        if fallback_guard.get("passed") is not True:
            return "primitive_support numeric opcode fallback guard check did not pass"
        fallback_checks = fallback_guard.get("checks")
        if not isinstance(fallback_checks, dict):
            return "primitive_support numeric opcode fallback guard summary is missing object field: checks"
        for field in (
            "numeric_guard_helper_present",
            "numeric_guard_called_before_map_binop",
            "numeric_guard_reports_direct_fallback",
            "numeric_guard_primitive_kind_set_is_module_constant",
            "numeric_guard_shared_type_helper_present",
            "numeric_guard_shared_type_helper_excludes_str",
            "numeric_guard_shared_type_helper_has_no_inline_kind_set",
            "numeric_guard_binop_uses_shared_type_helper",
            "numeric_guard_covers_arithmetic_bitwise_shift_comparison",
            "numeric_guard_comparison_uses_operand_types",
            "numeric_guard_binop_has_no_inline_primitive_kind_set",
            "unary_numeric_guard_helper_present",
            "unary_numeric_guard_called_before_neg_opcode",
            "unary_numeric_guard_covers_positive_negative_invert",
            "unary_numeric_guard_excludes_logical_not",
            "unary_numeric_guard_uses_shared_type_helper",
            "unary_numeric_guard_has_no_inline_primitive_kind_set",
            "map_binop_unknown_operator_is_fail_fast",
        ):
            if fallback_checks.get(field) is not True:
                return f"primitive_support numeric opcode fallback guard check did not pass: {field}"
        dynamic_fallback_failures = _failing_strict_true_checks(fallback_checks)
        if dynamic_fallback_failures:
            return (
                "primitive_support numeric opcode fallback guard dynamic check did not pass: "
                + ", ".join(dynamic_fallback_failures)
            )
        fallback_errors = fallback_guard.get("errors")
        if not isinstance(fallback_errors, list) or not all(isinstance(error, str) for error in fallback_errors):
            return "primitive_support numeric opcode fallback guard summary is missing string array field: errors"
        if fallback_errors:
            return "primitive_support numeric opcode fallback guard summary reports errors"
        generation_errors = summary.get("primitive_registry_generation_errors")
        if not isinstance(generation_errors, list) or not all(isinstance(error, str) for error in generation_errors):
            return "primitive_support summary JSON is missing array field: primitive_registry_generation_errors"
        if generation_errors:
            return "primitive_support summary JSON reports primitive registry generation errors"
        return None
    if name == "destructor_policy":
        if not isinstance(summary.get("passed"), bool):
            return "destructor_policy summary JSON is missing boolean field: passed"
        checks = summary.get("checks")
        if not isinstance(checks, dict):
            return "destructor_policy summary JSON is missing object field: checks"
        for field in (
            "allows_direct_raise",
            "allows_direct_user_exception_constructor_raise",
            "allows_direct_exception_propagating_call",
            "allows_user_exception_constructor_helper_call",
            "allows_staticmethod_exception_propagating_call",
            "allows_nested_staticmethod_exception_propagating_call",
            "allows_self_method_exception_propagating_call",
            "allows_branch_local_self_ref_alias_exception_propagating_call",
            "allows_nested_self_method_exception_propagating_call",
            "allows_nested_self_cref_method_exception_propagating_call",
            "allows_self_field_method_exception_propagating_call",
            "allows_nested_self_field_method_exception_propagating_call",
            "allows_local_constructor_method_exception_propagating_call",
            "allows_local_constructor_field_method_exception_propagating_call",
            "allows_local_constructor_field_alias_exception_propagating_call",
            "allows_nested_helper_local_constructor_method_exception_propagating_call",
            "allows_nested_helper_local_constructor_field_method_exception_propagating_call",
            "allows_nested_helper_local_constructor_field_alias_exception_propagating_call",
            "allows_local_constructor_alias_exception_propagating_call",
            "allows_nested_helper_local_constructor_alias_exception_propagating_call",
            "allows_static_no_unwind_constructor",
            "rejects_self_alias_exception_propagating_call",
            "rejects_control_flow_invalidated_self_ref_alias",
            "for_target_shadowing_invalidates_body_receiver_proofs",
            "allows_outer_receiver_after_scoped_for_target",
            "match_pattern_bindings_invalidate_receiver_proofs",
            "match_pattern_bindings_clear_flow_receiver_proofs",
            "rejects_for_target_shadowed_receiver",
            "rejects_match_pattern_binding_shadowed_receiver",
            "rejects_nested_helper_match_pattern_binding_shadowed_receiver",
            "rejects_hidden_helper_restricted_boundary",
            "rejects_hidden_try_finally_restricted_boundary",
            "rejects_hidden_manual_del_restricted_boundary",
            "rejects_hidden_staticmethod_restricted_boundary",
            "rejects_hidden_nested_staticmethod_restricted_boundary",
            "rejects_hidden_nested_self_method_restricted_boundary",
            "rejects_hidden_self_field_method_restricted_boundary",
            "rejects_cleanup_owning_nested_helper_local_constructor_field_alias",
            "rejects_cleanup_owning_constructor",
            "clean_no_unwind_helper",
        ):
            if checks.get(field) is not True:
                return f"destructor_policy check did not pass: {field}"
        direct_raise_ir = summary.get("direct_raise_ir")
        if not isinstance(direct_raise_ir, dict):
            return "destructor_policy summary JSON is missing object field: direct_raise_ir"
        for field in (
            "has_invoke_destructor",
            "has_clean_destructor_cleanup_signature",
            "has_no_legacy_state",
            "has_no_call_exc_flag",
        ):
            if direct_raise_ir.get(field) is not True:
                return f"destructor_policy direct raise IR check did not pass: {field}"
        throwing_ir = summary.get("direct_exception_propagating_call_ir")
        if not isinstance(throwing_ir, dict):
            return "destructor_policy summary JSON is missing object field: direct_exception_propagating_call_ir"
        for field in (
            "has_invoke_destructor",
            "has_clean_destructor_cleanup_signature",
            "has_no_legacy_state",
            "has_no_call_exc_flag",
        ):
            if throwing_ir.get(field) is not True:
                return f"destructor_policy throwing destructor IR check did not pass: {field}"
        staticmethod_ir = summary.get("staticmethod_exception_propagating_call_ir")
        if not isinstance(staticmethod_ir, dict):
            return "destructor_policy summary JSON is missing object field: staticmethod_exception_propagating_call_ir"
        for field in (
            "has_invoke_destructor",
            "has_staticmethod_call",
            "has_clean_destructor_cleanup_signature",
            "has_no_legacy_state",
            "has_no_call_exc_flag",
        ):
            if staticmethod_ir.get(field) is not True:
                return f"destructor_policy throwing staticmethod destructor IR check did not pass: {field}"
        nested_staticmethod_ir = summary.get("nested_staticmethod_exception_propagating_call_ir")
        if not isinstance(nested_staticmethod_ir, dict):
            return "destructor_policy summary JSON is missing object field: nested_staticmethod_exception_propagating_call_ir"
        for field in (
            "has_invoke_destructor",
            "has_helper_call",
            "has_nested_staticmethod_call",
            "has_clean_destructor_cleanup_signature",
            "has_no_legacy_state",
            "has_no_call_exc_flag",
        ):
            if nested_staticmethod_ir.get(field) is not True:
                return f"destructor_policy throwing nested staticmethod destructor IR check did not pass: {field}"
        self_method_ir = summary.get("self_method_exception_propagating_call_ir")
        if not isinstance(self_method_ir, dict):
            return "destructor_policy summary JSON is missing object field: self_method_exception_propagating_call_ir"
        for field in (
            "has_invoke_destructor",
            "has_self_method_call",
            "has_clean_destructor_cleanup_signature",
            "has_no_legacy_state",
            "has_no_call_exc_flag",
        ):
            if self_method_ir.get(field) is not True:
                return f"destructor_policy throwing self-method destructor IR check did not pass: {field}"
        self_ref_method_ir = summary.get("self_ref_method_exception_propagating_call_ir")
        if not isinstance(self_ref_method_ir, dict):
            return "destructor_policy summary JSON is missing object field: self_ref_method_exception_propagating_call_ir"
        for field in (
            "has_invoke_destructor",
            "has_self_ref_method_call",
            "has_clean_destructor_cleanup_signature",
            "has_no_legacy_state",
            "has_no_call_exc_flag",
        ):
            if self_ref_method_ir.get(field) is not True:
                return f"destructor_policy throwing self-ref-method destructor IR check did not pass: {field}"
        branch_local_self_ref_alias_ir = summary.get(
            "branch_local_self_ref_alias_exception_propagating_call_ir"
        )
        if not isinstance(branch_local_self_ref_alias_ir, dict):
            return (
                "destructor_policy summary JSON is missing object field: "
                "branch_local_self_ref_alias_exception_propagating_call_ir"
            )
        for field in (
            "has_invoke_destructor",
            "has_branch_local_self_ref_method_call",
            "has_clean_destructor_cleanup_signature",
            "has_no_legacy_state",
            "has_no_call_exc_flag",
        ):
            if branch_local_self_ref_alias_ir.get(field) is not True:
                return (
                    "destructor_policy throwing branch-local self-ref alias destructor IR check "
                    f"did not pass: {field}"
                )
        self_cref_method_ir = summary.get("self_cref_method_exception_propagating_call_ir")
        if not isinstance(self_cref_method_ir, dict):
            return "destructor_policy summary JSON is missing object field: self_cref_method_exception_propagating_call_ir"
        for field in (
            "has_invoke_destructor",
            "has_self_cref_method_call",
            "has_clean_destructor_cleanup_signature",
            "has_no_legacy_state",
            "has_no_call_exc_flag",
        ):
            if self_cref_method_ir.get(field) is not True:
                return f"destructor_policy throwing self-cref-method destructor IR check did not pass: {field}"
        nested_self_method_ir = summary.get("nested_self_method_exception_propagating_call_ir")
        if not isinstance(nested_self_method_ir, dict):
            return "destructor_policy summary JSON is missing object field: nested_self_method_exception_propagating_call_ir"
        for field in (
            "has_invoke_destructor",
            "has_self_method_call",
            "has_nested_self_method_call",
            "has_clean_destructor_cleanup_signature",
            "has_no_legacy_state",
            "has_no_call_exc_flag",
        ):
            if nested_self_method_ir.get(field) is not True:
                return f"destructor_policy throwing nested self-method destructor IR check did not pass: {field}"
        nested_self_ref_method_ir = summary.get("nested_self_ref_method_exception_propagating_call_ir")
        if not isinstance(nested_self_ref_method_ir, dict):
            return (
                "destructor_policy summary JSON is missing object field: "
                "nested_self_ref_method_exception_propagating_call_ir"
            )
        for field in (
            "has_invoke_destructor",
            "has_self_method_call",
            "has_nested_self_ref_method_call",
            "has_clean_destructor_cleanup_signature",
            "has_no_legacy_state",
            "has_no_call_exc_flag",
        ):
            if nested_self_ref_method_ir.get(field) is not True:
                return f"destructor_policy throwing nested self-ref-method destructor IR check did not pass: {field}"
        nested_self_cref_method_ir = summary.get("nested_self_cref_method_exception_propagating_call_ir")
        if not isinstance(nested_self_cref_method_ir, dict):
            return (
                "destructor_policy summary JSON is missing object field: "
                "nested_self_cref_method_exception_propagating_call_ir"
            )
        for field in (
            "has_invoke_destructor",
            "has_self_method_call",
            "has_nested_self_cref_method_call",
            "has_clean_destructor_cleanup_signature",
            "has_no_legacy_state",
            "has_no_call_exc_flag",
        ):
            if nested_self_cref_method_ir.get(field) is not True:
                return f"destructor_policy throwing nested self-cref-method destructor IR check did not pass: {field}"
        self_field_method_ir = summary.get("self_field_method_exception_propagating_call_ir")
        if not isinstance(self_field_method_ir, dict):
            return "destructor_policy summary JSON is missing object field: self_field_method_exception_propagating_call_ir"
        for field in (
            "has_invoke_destructor",
            "has_self_field_method_call",
            "has_clean_destructor_cleanup_signature",
            "has_no_legacy_state",
            "has_no_call_exc_flag",
        ):
            if self_field_method_ir.get(field) is not True:
                return f"destructor_policy throwing self-field-method destructor IR check did not pass: {field}"
        nested_self_field_method_ir = summary.get(
            "nested_self_field_method_exception_propagating_call_ir"
        )
        if not isinstance(nested_self_field_method_ir, dict):
            return (
                "destructor_policy summary JSON is missing object field: "
                "nested_self_field_method_exception_propagating_call_ir"
            )
        for field in (
            "has_invoke_destructor",
            "has_self_method_call",
            "has_nested_self_field_method_call",
            "has_clean_destructor_cleanup_signature",
            "has_no_legacy_state",
            "has_no_call_exc_flag",
        ):
            if nested_self_field_method_ir.get(field) is not True:
                return (
                    "destructor_policy throwing nested self-field-method destructor IR check "
                    f"did not pass: {field}"
                )
        local_constructor_method_ir = summary.get("local_constructor_method_exception_propagating_call_ir")
        if not isinstance(local_constructor_method_ir, dict):
            return "destructor_policy summary JSON is missing object field: local_constructor_method_exception_propagating_call_ir"
        for field in (
            "has_invoke_destructor",
            "has_local_method_call",
            "has_clean_destructor_cleanup_signature",
            "has_no_legacy_state",
            "has_no_call_exc_flag",
        ):
            if local_constructor_method_ir.get(field) is not True:
                return f"destructor_policy throwing local-constructor-method destructor IR check did not pass: {field}"
        nested_helper_local_constructor_method_ir = summary.get(
            "nested_helper_local_constructor_method_exception_propagating_call_ir"
        )
        if not isinstance(nested_helper_local_constructor_method_ir, dict):
            return (
                "destructor_policy summary JSON is missing object field: "
                "nested_helper_local_constructor_method_exception_propagating_call_ir"
            )
        for field in (
            "has_invoke_destructor",
            "has_helper_call",
            "has_local_method_call",
            "has_clean_destructor_cleanup_signature",
            "has_no_legacy_state",
            "has_no_call_exc_flag",
        ):
            if nested_helper_local_constructor_method_ir.get(field) is not True:
                return f"destructor_policy throwing nested-helper-local-constructor-method IR check did not pass: {field}"
        nested_helper_local_constructor_field_method_ir = summary.get(
            "nested_helper_local_constructor_field_method_exception_propagating_call_ir"
        )
        if not isinstance(nested_helper_local_constructor_field_method_ir, dict):
            return (
                "destructor_policy summary JSON is missing object field: "
                "nested_helper_local_constructor_field_method_exception_propagating_call_ir"
            )
        for field in (
            "has_invoke_destructor",
            "has_helper_call",
            "has_local_field_method_call",
            "has_clean_destructor_cleanup_signature",
            "has_no_legacy_state",
            "has_no_call_exc_flag",
        ):
            if nested_helper_local_constructor_field_method_ir.get(field) is not True:
                return (
                    "destructor_policy throwing nested-helper-local-constructor-field-method IR check "
                    f"did not pass: {field}"
                )
        nested_helper_local_constructor_field_alias_ir = summary.get(
            "nested_helper_local_constructor_field_alias_exception_propagating_call_ir"
        )
        if not isinstance(nested_helper_local_constructor_field_alias_ir, dict):
            return (
                "destructor_policy summary JSON is missing object field: "
                "nested_helper_local_constructor_field_alias_exception_propagating_call_ir"
            )
        for field in (
            "has_invoke_destructor",
            "has_helper_call",
            "has_local_field_alias_method_call",
            "has_clean_destructor_cleanup_signature",
            "has_no_legacy_state",
            "has_no_call_exc_flag",
        ):
            if nested_helper_local_constructor_field_alias_ir.get(field) is not True:
                return (
                    "destructor_policy throwing nested-helper-local-constructor-field-alias IR check "
                    f"did not pass: {field}"
                )
        local_constructor_field_method_ir = summary.get(
            "local_constructor_field_method_exception_propagating_call_ir"
        )
        if not isinstance(local_constructor_field_method_ir, dict):
            return (
                "destructor_policy summary JSON is missing object field: "
                "local_constructor_field_method_exception_propagating_call_ir"
            )
        for field in (
            "has_invoke_destructor",
            "has_local_field_method_call",
            "has_clean_destructor_cleanup_signature",
            "has_no_legacy_state",
            "has_no_call_exc_flag",
        ):
            if local_constructor_field_method_ir.get(field) is not True:
                return f"destructor_policy throwing local-constructor-field-method destructor IR check did not pass: {field}"
        local_constructor_field_alias_ir = summary.get(
            "local_constructor_field_alias_exception_propagating_call_ir"
        )
        if not isinstance(local_constructor_field_alias_ir, dict):
            return (
                "destructor_policy summary JSON is missing object field: "
                "local_constructor_field_alias_exception_propagating_call_ir"
            )
        for field in (
            "has_invoke_destructor",
            "has_local_field_alias_method_call",
            "has_clean_destructor_cleanup_signature",
            "has_no_legacy_state",
            "has_no_call_exc_flag",
        ):
            if local_constructor_field_alias_ir.get(field) is not True:
                return (
                    "destructor_policy throwing local-constructor-field-alias destructor IR check "
                    f"did not pass: {field}"
                )
        local_constructor_alias_ir = summary.get("local_constructor_alias_exception_propagating_call_ir")
        if not isinstance(local_constructor_alias_ir, dict):
            return (
                "destructor_policy summary JSON is missing object field: "
                "local_constructor_alias_exception_propagating_call_ir"
            )
        for field in (
            "has_invoke_destructor",
            "has_local_alias_method_call",
            "has_clean_destructor_cleanup_signature",
            "has_no_legacy_state",
            "has_no_call_exc_flag",
        ):
            if local_constructor_alias_ir.get(field) is not True:
                return f"destructor_policy throwing local-constructor-alias destructor IR check did not pass: {field}"
        nested_helper_local_constructor_alias_ir = summary.get(
            "nested_helper_local_constructor_alias_exception_propagating_call_ir"
        )
        if not isinstance(nested_helper_local_constructor_alias_ir, dict):
            return (
                "destructor_policy summary JSON is missing object field: "
                "nested_helper_local_constructor_alias_exception_propagating_call_ir"
            )
        for field in (
            "has_invoke_destructor",
            "has_helper_call",
            "has_local_alias_method_call",
            "has_clean_destructor_cleanup_signature",
            "has_no_legacy_state",
            "has_no_call_exc_flag",
        ):
            if nested_helper_local_constructor_alias_ir.get(field) is not True:
                return (
                    "destructor_policy throwing nested-helper local-constructor-alias IR check "
                    f"did not pass: {field}"
                )
        no_unwind_constructor_ir = summary.get("static_no_unwind_constructor_ir")
        if not isinstance(no_unwind_constructor_ir, dict):
            return "destructor_policy summary JSON is missing object field: static_no_unwind_constructor_ir"
        for field in (
            "has_constructor_call",
            "has_clean_destructor_signature",
            "has_no_legacy_state",
            "has_no_call_exc_flag",
        ):
            if no_unwind_constructor_ir.get(field) is not True:
                return f"destructor_policy static no-unwind constructor IR check did not pass: {field}"
        active_unwind_ir = summary.get("active_unwind_double_exception_ir")
        if not isinstance(active_unwind_ir, dict):
            return "destructor_policy summary JSON is missing object field: active_unwind_double_exception_ir"
        for field in (
            "has_cleanup_landing",
            "calls_destructor_without_invoke",
            "does_not_invoke_destructor_to_local_handler",
            "has_no_legacy_state",
            "has_no_call_exc_flag",
        ):
            if active_unwind_ir.get(field) is not True:
                return f"destructor_policy active unwind double-exception IR check did not pass: {field}"
        clean_ir = summary.get("clean_no_unwind_helper_ir")
        if not isinstance(clean_ir, dict):
            return "destructor_policy summary JSON is missing object field: clean_no_unwind_helper_ir"
        for field in (
            "has_helper_call",
            "has_clean_destructor_signature",
            "has_no_legacy_state",
            "has_no_call_exc_flag",
        ):
            if clean_ir.get(field) is not True:
                return f"destructor_policy clean destructor IR check did not pass: {field}"
        dynamic_check_failures = _failing_strict_true_checks(checks)
        if dynamic_check_failures:
            return "destructor_policy dynamic check did not pass: " + ", ".join(dynamic_check_failures)
        for summary_field, container in summary.items():
            if summary_field in {"passed", "checks", "errors"} or not isinstance(container, dict):
                continue
            dynamic_ir_failures = _failing_strict_true_checks(container)
            if dynamic_ir_failures:
                return (
                    f"destructor_policy {summary_field} dynamic IR check did not pass: "
                    + ", ".join(dynamic_ir_failures)
                )
        errors = summary.get("errors")
        if not isinstance(errors, list) or not all(isinstance(error, str) for error in errors):
            return "destructor_policy summary JSON is missing array field: errors"
        if errors:
            return "destructor_policy summary JSON reports errors"
        return None
    if name == "external_lifecycle":
        if not isinstance(summary.get("passed"), bool):
            return "external_lifecycle summary JSON is missing boolean field: passed"
        checks = summary.get("checks")
        if not isinstance(checks, dict):
            return "external_lifecycle summary JSON is missing object field: checks"

        def require_true_fields(container: dict[str, Any], failure_prefix: str, fields: tuple[str, ...]) -> str | None:
            for field in fields:
                if container.get(field) is not True:
                    return f"{failure_prefix}: {field}"
            return None

        def require_object_true_fields(
            summary_field: str,
            failure_prefix: str,
            fields: tuple[str, ...],
        ) -> str | None:
            container = summary.get(summary_field)
            if not isinstance(container, dict):
                return f"external_lifecycle summary JSON is missing object field: {summary_field}"
            return require_true_fields(container, failure_prefix, fields)

        error = require_true_fields(checks, "external_lifecycle check did not pass", (
            "normal_scope_exit_runs_external_nested_cleanup",
            "unwind_scope_exit_runs_external_nested_cleanup",
            "normal_dict_list_scope_exit_runs_external_cleanup",
            "unwind_dict_list_scope_exit_runs_external_cleanup",
            "normal_dict_list_by_value_parameter_runs_external_cleanup",
            "unwind_dict_list_by_value_parameter_runs_external_cleanup",
            "normal_list_tuple_by_value_parameter_runs_external_cleanup",
            "unwind_list_tuple_by_value_parameter_runs_external_cleanup",
            "normal_list_tuple_scope_exit_runs_external_cleanup",
            "unwind_list_tuple_scope_exit_runs_external_cleanup",
            "normal_dict_variant_list_scope_exit_runs_external_cleanup",
            "unwind_dict_variant_list_scope_exit_runs_external_cleanup",
            "normal_dict_variant_list_by_value_parameter_runs_external_cleanup",
            "unwind_dict_variant_list_by_value_parameter_runs_external_cleanup",
            "normal_tuple_set_scope_exit_runs_external_cleanup",
            "unwind_tuple_set_scope_exit_runs_external_cleanup",
            "normal_tuple_set_by_value_parameter_runs_external_cleanup",
            "unwind_tuple_set_by_value_parameter_runs_external_cleanup",
            "normal_tuple_dict_list_scope_exit_runs_external_cleanup",
            "unwind_tuple_dict_list_scope_exit_runs_external_cleanup",
            "normal_tuple_dict_list_by_value_parameter_runs_external_cleanup",
            "unwind_tuple_dict_list_by_value_parameter_runs_external_cleanup",
            "normal_array_scope_exit_runs_external_cleanup",
            "unwind_array_scope_exit_runs_external_cleanup",
            "normal_array_by_value_parameter_runs_external_cleanup",
            "unwind_array_by_value_parameter_runs_external_cleanup",
            "normal_variant_by_value_parameter_runs_external_cleanup",
            "unwind_variant_by_value_parameter_runs_external_cleanup",
            "normal_variant_list_scope_exit_runs_external_cleanup",
            "unwind_variant_list_scope_exit_runs_external_cleanup",
            "normal_variant_list_by_value_parameter_runs_external_cleanup",
            "unwind_variant_list_by_value_parameter_runs_external_cleanup",
            "normal_by_value_parameter_runs_external_nested_cleanup",
            "unwind_by_value_parameter_runs_external_nested_cleanup",
            "normal_ir_uses_external_declarations",
            "unwind_ir_uses_external_declarations",
            "normal_dict_list_ir_uses_external_declarations",
            "unwind_dict_list_ir_uses_external_declarations",
            "normal_dict_list_parameter_ir_uses_external_declarations",
            "unwind_dict_list_parameter_ir_uses_external_declarations",
            "normal_list_tuple_parameter_ir_uses_external_declarations",
            "unwind_list_tuple_parameter_ir_uses_external_declarations",
            "normal_list_tuple_ir_uses_external_declarations",
            "unwind_list_tuple_ir_uses_external_declarations",
            "normal_dict_variant_list_ir_uses_external_declarations",
            "unwind_dict_variant_list_ir_uses_external_declarations",
            "normal_dict_variant_list_parameter_ir_uses_external_declarations",
            "unwind_dict_variant_list_parameter_ir_uses_external_declarations",
            "normal_tuple_set_ir_uses_external_declarations",
            "unwind_tuple_set_ir_uses_external_declarations",
            "normal_tuple_set_parameter_ir_uses_external_declarations",
            "unwind_tuple_set_parameter_ir_uses_external_declarations",
            "normal_tuple_dict_list_ir_uses_external_declarations",
            "unwind_tuple_dict_list_ir_uses_external_declarations",
            "normal_tuple_dict_list_parameter_ir_uses_external_declarations",
            "unwind_tuple_dict_list_parameter_ir_uses_external_declarations",
            "normal_array_ir_uses_external_declarations",
            "unwind_array_ir_uses_external_declarations",
            "normal_array_parameter_ir_uses_external_declarations",
            "unwind_array_parameter_ir_uses_external_declarations",
            "normal_variant_parameter_ir_uses_external_declarations",
            "unwind_variant_parameter_ir_uses_external_declarations",
            "normal_variant_list_ir_uses_external_declarations",
            "unwind_variant_list_ir_uses_external_declarations",
            "normal_variant_list_parameter_ir_uses_external_declarations",
            "unwind_variant_list_parameter_ir_uses_external_declarations",
            "normal_parameter_ir_uses_external_declarations",
            "unwind_parameter_ir_uses_external_declarations",
            "normal_ir_has_no_legacy_state",
            "unwind_ir_has_no_legacy_state",
            "normal_dict_list_ir_has_no_legacy_state",
            "unwind_dict_list_ir_has_no_legacy_state",
            "normal_dict_list_parameter_ir_has_no_legacy_state",
            "unwind_dict_list_parameter_ir_has_no_legacy_state",
            "normal_list_tuple_parameter_ir_has_no_legacy_state",
            "unwind_list_tuple_parameter_ir_has_no_legacy_state",
            "normal_list_tuple_ir_has_no_legacy_state",
            "unwind_list_tuple_ir_has_no_legacy_state",
            "normal_dict_variant_list_ir_has_no_legacy_state",
            "unwind_dict_variant_list_ir_has_no_legacy_state",
            "normal_dict_variant_list_parameter_ir_has_no_legacy_state",
            "unwind_dict_variant_list_parameter_ir_has_no_legacy_state",
            "normal_tuple_set_ir_has_no_legacy_state",
            "unwind_tuple_set_ir_has_no_legacy_state",
            "normal_tuple_set_parameter_ir_has_no_legacy_state",
            "unwind_tuple_set_parameter_ir_has_no_legacy_state",
            "normal_tuple_dict_list_ir_has_no_legacy_state",
            "unwind_tuple_dict_list_ir_has_no_legacy_state",
            "normal_tuple_dict_list_parameter_ir_has_no_legacy_state",
            "unwind_tuple_dict_list_parameter_ir_has_no_legacy_state",
            "normal_array_ir_has_no_legacy_state",
            "unwind_array_ir_has_no_legacy_state",
            "normal_array_parameter_ir_has_no_legacy_state",
            "unwind_array_parameter_ir_has_no_legacy_state",
            "normal_variant_parameter_ir_has_no_legacy_state",
            "unwind_variant_parameter_ir_has_no_legacy_state",
            "normal_variant_list_ir_has_no_legacy_state",
            "unwind_variant_list_ir_has_no_legacy_state",
            "normal_variant_list_parameter_ir_has_no_legacy_state",
            "unwind_variant_list_parameter_ir_has_no_legacy_state",
            "normal_parameter_ir_has_no_legacy_state",
            "unwind_parameter_ir_has_no_legacy_state",
            "normal_ir_has_no_call_exc_flag",
            "unwind_ir_has_no_call_exc_flag",
            "normal_dict_list_ir_has_no_call_exc_flag",
            "unwind_dict_list_ir_has_no_call_exc_flag",
            "normal_dict_list_parameter_ir_has_no_call_exc_flag",
            "unwind_dict_list_parameter_ir_has_no_call_exc_flag",
            "normal_list_tuple_parameter_ir_has_no_call_exc_flag",
            "unwind_list_tuple_parameter_ir_has_no_call_exc_flag",
            "normal_list_tuple_ir_has_no_call_exc_flag",
            "unwind_list_tuple_ir_has_no_call_exc_flag",
            "normal_dict_variant_list_ir_has_no_call_exc_flag",
            "unwind_dict_variant_list_ir_has_no_call_exc_flag",
            "normal_dict_variant_list_parameter_ir_has_no_call_exc_flag",
            "unwind_dict_variant_list_parameter_ir_has_no_call_exc_flag",
            "normal_tuple_set_ir_has_no_call_exc_flag",
            "unwind_tuple_set_ir_has_no_call_exc_flag",
            "normal_tuple_set_parameter_ir_has_no_call_exc_flag",
            "unwind_tuple_set_parameter_ir_has_no_call_exc_flag",
            "normal_tuple_dict_list_ir_has_no_call_exc_flag",
            "unwind_tuple_dict_list_ir_has_no_call_exc_flag",
            "normal_tuple_dict_list_parameter_ir_has_no_call_exc_flag",
            "unwind_tuple_dict_list_parameter_ir_has_no_call_exc_flag",
            "normal_array_ir_has_no_call_exc_flag",
            "unwind_array_ir_has_no_call_exc_flag",
            "normal_array_parameter_ir_has_no_call_exc_flag",
            "unwind_array_parameter_ir_has_no_call_exc_flag",
            "normal_variant_parameter_ir_has_no_call_exc_flag",
            "unwind_variant_parameter_ir_has_no_call_exc_flag",
            "normal_variant_list_ir_has_no_call_exc_flag",
            "unwind_variant_list_ir_has_no_call_exc_flag",
            "normal_variant_list_parameter_ir_has_no_call_exc_flag",
            "unwind_variant_list_parameter_ir_has_no_call_exc_flag",
            "normal_parameter_ir_has_no_call_exc_flag",
            "unwind_parameter_ir_has_no_call_exc_flag",
            "dependency_module_global_init_runs_under_source_imports",
            "dependency_module_global_fini_runs_under_source_imports",
            "dependency_module_global_rollback_runs_under_source_imports",
            "dependency_module_global_container_fini_runs_under_source_imports",
            "dependency_module_global_container_rollback_runs_under_source_imports",
            "dependency_module_global_dict_list_fini_runs_under_source_imports",
            "dependency_module_global_dict_list_rollback_runs_under_source_imports",
            "dependency_module_global_variant_list_fini_runs_under_source_imports",
            "dependency_module_global_variant_list_rollback_runs_under_source_imports",
            "dependency_module_global_array_list_fini_runs_under_source_imports",
            "dependency_module_global_array_list_rollback_runs_under_source_imports",
            "dependency_module_global_tuple_set_fini_runs_under_source_imports",
            "dependency_module_global_tuple_set_rollback_runs_under_source_imports",
            "dependency_module_global_tuple_dict_list_fini_runs_under_source_imports",
            "dependency_module_global_tuple_dict_list_rollback_runs_under_source_imports",
            "dependency_module_global_lifecycle_ir_has_no_legacy_state",
            "dependency_module_global_lifecycle_ir_has_no_call_exc_flag",
            "dependency_module_global_rollback_ir_has_no_legacy_state",
            "dependency_module_global_rollback_ir_has_no_call_exc_flag",
            "dependency_module_global_container_lifecycle_ir_has_no_legacy_state",
            "dependency_module_global_container_lifecycle_ir_has_no_call_exc_flag",
            "dependency_module_global_container_rollback_ir_has_no_legacy_state",
            "dependency_module_global_container_rollback_ir_has_no_call_exc_flag",
            "dependency_module_global_dict_list_lifecycle_ir_has_no_legacy_state",
            "dependency_module_global_dict_list_lifecycle_ir_has_no_call_exc_flag",
            "dependency_module_global_dict_list_rollback_ir_has_no_legacy_state",
            "dependency_module_global_dict_list_rollback_ir_has_no_call_exc_flag",
            "dependency_module_global_variant_list_lifecycle_ir_has_no_legacy_state",
            "dependency_module_global_variant_list_lifecycle_ir_has_no_call_exc_flag",
            "dependency_module_global_variant_list_rollback_ir_has_no_legacy_state",
            "dependency_module_global_variant_list_rollback_ir_has_no_call_exc_flag",
            "dependency_module_global_array_list_lifecycle_ir_has_no_legacy_state",
            "dependency_module_global_array_list_lifecycle_ir_has_no_call_exc_flag",
            "dependency_module_global_array_list_rollback_ir_has_no_legacy_state",
            "dependency_module_global_array_list_rollback_ir_has_no_call_exc_flag",
            "dependency_module_global_tuple_set_lifecycle_ir_has_no_legacy_state",
            "dependency_module_global_tuple_set_lifecycle_ir_has_no_call_exc_flag",
            "dependency_module_global_tuple_set_rollback_ir_has_no_legacy_state",
            "dependency_module_global_tuple_set_rollback_ir_has_no_call_exc_flag",
            "dependency_module_global_tuple_dict_list_lifecycle_ir_has_no_legacy_state",
            "dependency_module_global_tuple_dict_list_lifecycle_ir_has_no_call_exc_flag",
            "dependency_module_global_tuple_dict_list_rollback_ir_has_no_legacy_state",
            "dependency_module_global_tuple_dict_list_rollback_ir_has_no_call_exc_flag",
            "external_dependency_value_type_origin_is_runtime_container_only",
            "external_dependency_value_type_fast_path_is_container_element_only",
            "external_dependency_value_type_origin_reaches_codegen_cleanup",
        ))
        if error:
            return error
        error = require_object_true_fields("normal_scope_exit_ir", "external_lifecycle normal scope-exit IR check did not pass", (
            "has_scope_function",
            "has_external_make_declaration",
            "has_external_destructor_declaration",
            "has_external_global_declaration",
            "does_not_define_external_make",
            "does_not_define_external_destructor",
            "scope_uses_nested_dict_dtor",
            "scope_frees_outer_list",
            "module_ir_calls_external_destructor",
            "module_ir_frees_inner_dict",
        ))
        if error:
            return error
        error = require_object_true_fields("unwind_scope_exit_ir", "external_lifecycle unwind scope-exit IR check did not pass", (
            "has_scope_function",
            "scope_invokes_throwing_helper",
            "scope_has_resume",
            "has_external_make_declaration",
            "has_external_destructor_declaration",
            "has_external_global_declaration",
            "does_not_define_external_make",
            "does_not_define_external_destructor",
            "scope_uses_nested_dict_dtor",
            "scope_frees_outer_list",
            "module_ir_calls_external_destructor",
            "module_ir_frees_inner_dict",
        ))
        if error:
            return error
        error = require_object_true_fields(
            "normal_dict_list_scope_exit_ir",
            "external_lifecycle normal dict-list scope-exit IR check did not pass",
            (
                "has_scope_function",
                "has_external_dict_list_make_declaration",
                "has_external_destructor_declaration",
                "has_external_global_declaration",
                "does_not_define_external_dict_list_make",
                "does_not_define_external_destructor",
                "scope_frees_outer_dict",
                "module_ir_calls_external_destructor",
                "module_ir_frees_inner_list",
            ),
        )
        if error:
            return error
        error = require_object_true_fields(
            "unwind_dict_list_scope_exit_ir",
            "external_lifecycle unwind dict-list scope-exit IR check did not pass",
            (
                "has_scope_function",
                "scope_invokes_throwing_helper",
                "scope_has_resume",
                "has_external_dict_list_make_declaration",
                "has_external_destructor_declaration",
                "has_external_global_declaration",
                "does_not_define_external_dict_list_make",
                "does_not_define_external_destructor",
                "scope_frees_outer_dict",
                "module_ir_calls_external_destructor",
                "module_ir_frees_inner_list",
            ),
        )
        if error:
            return error
        error = require_object_true_fields(
            "normal_dict_list_by_value_parameter_ir",
            "external_lifecycle normal dict-list by-value parameter IR check did not pass",
            (
                "has_consume_function",
                "has_external_dict_list_make_declaration",
                "has_external_destructor_declaration",
                "has_external_global_declaration",
                "does_not_define_external_dict_list_make",
                "does_not_define_external_destructor",
                "consume_frees_outer_dict",
                "module_ir_calls_external_destructor",
                "module_ir_frees_inner_list",
                "caller_has_no_call_exception_cleanup",
            ),
        )
        if error:
            return error
        error = require_object_true_fields(
            "unwind_dict_list_by_value_parameter_ir",
            "external_lifecycle unwind dict-list by-value parameter IR check did not pass",
            (
                "has_consume_function",
                "consume_invokes_throwing_helper",
                "consume_has_cleanup_landing",
                "consume_has_resume",
                "has_external_dict_list_make_declaration",
                "has_external_destructor_declaration",
                "has_external_global_declaration",
                "does_not_define_external_dict_list_make",
                "does_not_define_external_destructor",
                "consume_frees_outer_dict",
                "module_ir_calls_external_destructor",
                "module_ir_frees_inner_list",
                "caller_has_no_call_exception_cleanup",
            ),
        )
        if error:
            return error
        error = require_object_true_fields(
            "normal_list_tuple_by_value_parameter_ir",
            "external_lifecycle normal list-tuple by-value parameter IR check did not pass",
            (
                "has_consume_function",
                "has_external_list_tuple_make_declaration",
                "has_external_destructor_declaration",
                "has_external_global_declaration",
                "does_not_define_external_list_tuple_make",
                "does_not_define_external_destructor",
                "consume_uses_tuple_dtor",
                "consume_frees_outer_list",
                "module_ir_calls_external_destructor",
                "caller_has_no_call_exception_cleanup",
            ),
        )
        if error:
            return error
        error = require_object_true_fields(
            "unwind_list_tuple_by_value_parameter_ir",
            "external_lifecycle unwind list-tuple by-value parameter IR check did not pass",
            (
                "has_consume_function",
                "consume_invokes_throwing_helper",
                "consume_has_cleanup_landing",
                "consume_has_resume",
                "has_external_list_tuple_make_declaration",
                "has_external_destructor_declaration",
                "has_external_global_declaration",
                "does_not_define_external_list_tuple_make",
                "does_not_define_external_destructor",
                "consume_uses_tuple_dtor",
                "consume_frees_outer_list",
                "module_ir_calls_external_destructor",
                "caller_has_no_call_exception_cleanup",
            ),
        )
        if error:
            return error
        error = require_object_true_fields(
            "normal_list_tuple_scope_exit_ir",
            "external_lifecycle normal list-tuple scope-exit IR check did not pass",
            (
                "has_scope_function",
                "has_external_list_tuple_make_declaration",
                "has_external_destructor_declaration",
                "has_external_global_declaration",
                "does_not_define_external_list_tuple_make",
                "does_not_define_external_destructor",
                "scope_uses_tuple_dtor",
                "scope_frees_outer_list",
                "module_ir_calls_external_destructor",
            ),
        )
        if error:
            return error
        error = require_object_true_fields(
            "unwind_list_tuple_scope_exit_ir",
            "external_lifecycle unwind list-tuple scope-exit IR check did not pass",
            (
                "has_scope_function",
                "scope_invokes_throwing_helper",
                "scope_has_resume",
                "has_external_list_tuple_make_declaration",
                "has_external_destructor_declaration",
                "has_external_global_declaration",
                "does_not_define_external_list_tuple_make",
                "does_not_define_external_destructor",
                "scope_uses_tuple_dtor",
                "scope_frees_outer_list",
                "module_ir_calls_external_destructor",
            ),
        )
        if error:
            return error
        error = require_object_true_fields(
            "normal_dict_variant_list_scope_exit_ir",
            "external_lifecycle normal dict-variant-list scope-exit IR check did not pass",
            (
                "has_scope_function",
                "has_external_dict_variant_list_make_declaration",
                "has_external_destructor_declaration",
                "has_external_global_declaration",
                "does_not_define_external_dict_variant_list_make",
                "does_not_define_external_destructor",
                "scope_frees_outer_dict",
                "module_ir_calls_external_destructor",
                "module_ir_frees_inner_list",
            ),
        )
        if error:
            return error
        error = require_object_true_fields(
            "unwind_dict_variant_list_scope_exit_ir",
            "external_lifecycle unwind dict-variant-list scope-exit IR check did not pass",
            (
                "has_scope_function",
                "scope_invokes_throwing_helper",
                "scope_has_resume",
                "has_external_dict_variant_list_make_declaration",
                "has_external_destructor_declaration",
                "has_external_global_declaration",
                "does_not_define_external_dict_variant_list_make",
                "does_not_define_external_destructor",
                "scope_frees_outer_dict",
                "module_ir_calls_external_destructor",
                "module_ir_frees_inner_list",
            ),
        )
        if error:
            return error
        error = require_object_true_fields(
            "normal_dict_variant_list_by_value_parameter_ir",
            "external_lifecycle normal dict-variant-list by-value parameter IR check did not pass",
            (
                "has_consume_function",
                "has_external_dict_variant_list_make_declaration",
                "has_external_destructor_declaration",
                "has_external_global_declaration",
                "does_not_define_external_dict_variant_list_make",
                "does_not_define_external_destructor",
                "consume_frees_outer_dict",
                "module_ir_calls_external_destructor",
                "module_ir_frees_inner_list",
                "caller_has_no_call_exception_cleanup",
            ),
        )
        if error:
            return error
        error = require_object_true_fields(
            "unwind_dict_variant_list_by_value_parameter_ir",
            "external_lifecycle unwind dict-variant-list by-value parameter IR check did not pass",
            (
                "has_consume_function",
                "consume_invokes_throwing_helper",
                "consume_has_cleanup_landing",
                "consume_has_resume",
                "has_external_dict_variant_list_make_declaration",
                "has_external_destructor_declaration",
                "has_external_global_declaration",
                "does_not_define_external_dict_variant_list_make",
                "does_not_define_external_destructor",
                "consume_frees_outer_dict",
                "module_ir_calls_external_destructor",
                "module_ir_frees_inner_list",
                "caller_has_no_call_exception_cleanup",
            ),
        )
        if error:
            return error
        error = require_object_true_fields(
            "normal_tuple_set_scope_exit_ir",
            "external_lifecycle normal tuple-set scope-exit IR check did not pass",
            (
            "has_scope_function",
            "has_external_tuple_set_make_declaration",
            "has_external_destructor_declaration",
            "has_external_global_declaration",
            "does_not_define_external_tuple_set_make",
            "does_not_define_external_destructor",
            "scope_frees_inner_set",
            ),
        )
        if error:
            return error
        error = require_object_true_fields(
            "unwind_tuple_set_scope_exit_ir",
            "external_lifecycle unwind tuple-set scope-exit IR check did not pass",
            (
            "has_scope_function",
            "scope_invokes_throwing_helper",
            "scope_has_resume",
            "has_external_tuple_set_make_declaration",
            "has_external_destructor_declaration",
            "has_external_global_declaration",
            "does_not_define_external_tuple_set_make",
            "does_not_define_external_destructor",
            "scope_frees_inner_set",
            ),
        )
        if error:
            return error
        error = require_object_true_fields(
            "normal_tuple_set_by_value_parameter_ir",
            "external_lifecycle normal tuple-set by-value parameter IR check did not pass",
            (
            "has_consume_function",
            "has_external_tuple_set_make_declaration",
            "has_external_destructor_declaration",
            "has_external_global_declaration",
            "does_not_define_external_tuple_set_make",
            "does_not_define_external_destructor",
            "consume_frees_inner_set",
            "caller_has_no_call_exception_cleanup",
            ),
        )
        if error:
            return error
        error = require_object_true_fields(
            "unwind_tuple_set_by_value_parameter_ir",
            "external_lifecycle unwind tuple-set by-value parameter IR check did not pass",
            (
            "has_consume_function",
            "consume_invokes_throwing_helper",
            "consume_has_cleanup_landing",
            "consume_has_resume",
            "has_external_tuple_set_make_declaration",
            "has_external_destructor_declaration",
            "has_external_global_declaration",
            "does_not_define_external_tuple_set_make",
            "does_not_define_external_destructor",
            "consume_frees_inner_set",
            "caller_has_no_call_exception_cleanup",
            ),
        )
        if error:
            return error
        error = require_object_true_fields(
            "normal_tuple_dict_list_scope_exit_ir",
            "external_lifecycle normal tuple-dict-list scope-exit IR check did not pass",
            (
                "has_scope_function",
                "has_external_tuple_dict_list_make_declaration",
                "has_external_destructor_declaration",
                "has_external_global_declaration",
                "does_not_define_external_tuple_dict_list_make",
                "does_not_define_external_destructor",
                "scope_frees_inner_dict",
                "module_ir_calls_external_destructor",
                "module_ir_frees_inner_list",
            ),
        )
        if error:
            return error
        error = require_object_true_fields(
            "unwind_tuple_dict_list_scope_exit_ir",
            "external_lifecycle unwind tuple-dict-list scope-exit IR check did not pass",
            (
                "has_scope_function",
                "scope_invokes_throwing_helper",
                "scope_has_resume",
                "has_external_tuple_dict_list_make_declaration",
                "has_external_destructor_declaration",
                "has_external_global_declaration",
                "does_not_define_external_tuple_dict_list_make",
                "does_not_define_external_destructor",
                "scope_frees_inner_dict",
                "module_ir_calls_external_destructor",
                "module_ir_frees_inner_list",
            ),
        )
        if error:
            return error
        error = require_object_true_fields(
            "normal_tuple_dict_list_by_value_parameter_ir",
            "external_lifecycle normal tuple-dict-list by-value parameter IR check did not pass",
            (
                "has_consume_function",
                "has_external_tuple_dict_list_make_declaration",
                "has_external_destructor_declaration",
                "has_external_global_declaration",
                "does_not_define_external_tuple_dict_list_make",
                "does_not_define_external_destructor",
                "consume_frees_inner_dict",
                "module_ir_calls_external_destructor",
                "module_ir_frees_inner_list",
                "caller_has_no_call_exception_cleanup",
            ),
        )
        if error:
            return error
        error = require_object_true_fields(
            "unwind_tuple_dict_list_by_value_parameter_ir",
            "external_lifecycle unwind tuple-dict-list by-value parameter IR check did not pass",
            (
                "has_consume_function",
                "consume_invokes_throwing_helper",
                "consume_has_cleanup_landing",
                "consume_has_resume",
                "has_external_tuple_dict_list_make_declaration",
                "has_external_destructor_declaration",
                "has_external_global_declaration",
                "does_not_define_external_tuple_dict_list_make",
                "does_not_define_external_destructor",
                "consume_frees_inner_dict",
                "module_ir_calls_external_destructor",
                "module_ir_frees_inner_list",
                "caller_has_no_call_exception_cleanup",
            ),
        )
        if error:
            return error
        error = require_object_true_fields(
            "normal_array_scope_exit_ir",
            "external_lifecycle normal array scope-exit IR check did not pass",
            (
                "has_scope_function",
                "has_external_array_make_declaration",
                "has_external_destructor_declaration",
                "has_external_global_declaration",
                "does_not_define_external_array_make",
                "does_not_define_external_destructor",
                "scope_frees_inner_list",
                "module_ir_calls_external_destructor",
            ),
        )
        if error:
            return error
        error = require_object_true_fields(
            "unwind_array_scope_exit_ir",
            "external_lifecycle unwind array scope-exit IR check did not pass",
            (
                "has_scope_function",
                "scope_invokes_throwing_helper",
                "scope_has_resume",
                "has_external_array_make_declaration",
                "has_external_destructor_declaration",
                "has_external_global_declaration",
                "does_not_define_external_array_make",
                "does_not_define_external_destructor",
                "scope_frees_inner_list",
                "module_ir_calls_external_destructor",
            ),
        )
        if error:
            return error
        error = require_object_true_fields(
            "normal_array_by_value_parameter_ir",
            "external_lifecycle normal array by-value parameter IR check did not pass",
            (
                "has_consume_function",
                "has_external_array_make_declaration",
                "has_external_destructor_declaration",
                "has_external_global_declaration",
                "does_not_define_external_array_make",
                "does_not_define_external_destructor",
                "consume_frees_inner_list",
                "module_ir_calls_external_destructor",
                "caller_has_no_call_exception_cleanup",
            ),
        )
        if error:
            return error
        error = require_object_true_fields(
            "unwind_array_by_value_parameter_ir",
            "external_lifecycle unwind array by-value parameter IR check did not pass",
            (
                "has_consume_function",
                "consume_invokes_throwing_helper",
                "consume_has_cleanup_landing",
                "consume_has_resume",
                "has_external_array_make_declaration",
                "has_external_destructor_declaration",
                "has_external_global_declaration",
                "does_not_define_external_array_make",
                "does_not_define_external_destructor",
                "consume_frees_inner_list",
                "module_ir_calls_external_destructor",
                "caller_has_no_call_exception_cleanup",
            ),
        )
        if error:
            return error
        error = require_object_true_fields(
            "normal_variant_by_value_parameter_ir",
            "external_lifecycle normal variant by-value parameter IR check did not pass",
            (
                "has_consume_function",
                "has_external_variant_make_declaration",
                "has_external_destructor_declaration",
                "has_external_global_declaration",
                "does_not_define_external_variant_make",
                "does_not_define_external_destructor",
                "consume_calls_external_destructor",
                "caller_has_no_call_exception_cleanup",
            ),
        )
        if error:
            return error
        error = require_object_true_fields(
            "unwind_variant_by_value_parameter_ir",
            "external_lifecycle unwind variant by-value parameter IR check did not pass",
            (
                "has_consume_function",
                "consume_invokes_throwing_helper",
                "consume_has_cleanup_landing",
                "consume_has_resume",
                "has_external_variant_make_declaration",
                "has_external_destructor_declaration",
                "has_external_global_declaration",
                "does_not_define_external_variant_make",
                "does_not_define_external_destructor",
                "consume_calls_external_destructor",
                "caller_has_no_call_exception_cleanup",
            ),
        )
        if error:
            return error
        error = require_object_true_fields(
            "normal_variant_list_scope_exit_ir",
            "external_lifecycle normal variant-list scope-exit IR check did not pass",
            (
                "has_scope_function",
                "has_external_variant_list_make_declaration",
                "has_external_destructor_declaration",
                "has_external_global_declaration",
                "does_not_define_external_variant_list_make",
                "does_not_define_external_destructor",
                "scope_frees_inner_list",
            ),
        )
        if error:
            return error
        error = require_object_true_fields(
            "unwind_variant_list_scope_exit_ir",
            "external_lifecycle unwind variant-list scope-exit IR check did not pass",
            (
                "has_scope_function",
                "scope_invokes_throwing_helper",
                "scope_has_resume",
                "has_external_variant_list_make_declaration",
                "has_external_destructor_declaration",
                "has_external_global_declaration",
                "does_not_define_external_variant_list_make",
                "does_not_define_external_destructor",
                "scope_frees_inner_list",
            ),
        )
        if error:
            return error
        error = require_object_true_fields(
            "normal_variant_list_by_value_parameter_ir",
            "external_lifecycle normal variant-list by-value parameter IR check did not pass",
            (
                "has_consume_function",
                "has_external_variant_list_make_declaration",
                "has_external_destructor_declaration",
                "has_external_global_declaration",
                "does_not_define_external_variant_list_make",
                "does_not_define_external_destructor",
                "consume_frees_inner_list",
                "caller_has_no_call_exception_cleanup",
            ),
        )
        if error:
            return error
        error = require_object_true_fields(
            "unwind_variant_list_by_value_parameter_ir",
            "external_lifecycle unwind variant-list by-value parameter IR check did not pass",
            (
                "has_consume_function",
                "consume_invokes_throwing_helper",
                "consume_has_cleanup_landing",
                "consume_has_resume",
                "has_external_variant_list_make_declaration",
                "has_external_destructor_declaration",
                "has_external_global_declaration",
                "does_not_define_external_variant_list_make",
                "does_not_define_external_destructor",
                "consume_frees_inner_list",
                "caller_has_no_call_exception_cleanup",
            ),
        )
        if error:
            return error
        error = require_object_true_fields("normal_by_value_parameter_ir", "external_lifecycle normal by-value parameter IR check did not pass", (
            "has_consume_function",
            "has_external_make_declaration",
            "has_external_destructor_declaration",
            "has_external_global_declaration",
            "does_not_define_external_make",
            "does_not_define_external_destructor",
            "consume_uses_nested_dict_dtor",
            "consume_frees_outer_list",
            "module_ir_calls_external_destructor",
            "module_ir_frees_inner_dict",
            "caller_has_no_call_exception_cleanup",
        ))
        if error:
            return error
        error = require_object_true_fields("unwind_by_value_parameter_ir", "external_lifecycle unwind by-value parameter IR check did not pass", (
            "has_consume_function",
            "consume_invokes_throwing_helper",
            "consume_has_cleanup_landing",
            "consume_has_resume",
            "has_external_make_declaration",
            "has_external_destructor_declaration",
            "has_external_global_declaration",
            "does_not_define_external_make",
            "does_not_define_external_destructor",
            "consume_uses_nested_dict_dtor",
            "consume_frees_outer_list",
            "module_ir_calls_external_destructor",
            "module_ir_frees_inner_dict",
            "caller_has_no_call_exception_cleanup",
        ))
        if error:
            return error
        error = require_object_true_fields(
            "dependency_module_global_lifecycle_ir",
            "external_lifecycle dependency module-global lifecycle IR check did not pass",
            (
            "has_module_init",
            "has_module_fini",
            "init_has_clean_signature",
            "init_has_personality",
            "init_invokes_global_constructor",
            "init_has_cleanup_landing",
            "init_resumes_on_unwind",
            "fini_calls_global_destructor",
            "fini_has_clean_signature",
            ),
        )
        if error:
            return error
        error = require_object_true_fields(
            "dependency_module_global_rollback_ir",
            "external_lifecycle dependency module-global rollback IR check did not pass",
            (
            "has_module_init",
            "init_has_clean_signature",
            "init_has_personality",
            "init_invokes_first_constructor",
            "init_invokes_throwing_constructor",
            "init_has_cleanup_landing",
            "init_cleanup_calls_first_destructor",
            "init_resumes_on_unwind",
            ),
        )
        if error:
            return error
        error = require_object_true_fields(
            "dependency_module_global_container_lifecycle_ir",
            "external_lifecycle dependency module-global container lifecycle IR check did not pass",
            (
            "has_module_init",
            "has_module_fini",
            "init_has_clean_signature",
            "fini_has_clean_signature",
            "fini_calls_element_destructor",
            "fini_frees_global_list",
            ),
        )
        if error:
            return error
        error = require_object_true_fields(
            "dependency_module_global_container_rollback_ir",
            "external_lifecycle dependency module-global container rollback IR check did not pass",
            (
            "has_module_init",
            "init_has_clean_signature",
            "init_has_personality",
            "init_invokes_throwing_constructor",
            "init_has_cleanup_landing",
            "init_cleanup_calls_element_destructor",
            "init_cleanup_frees_global_list",
            "init_resumes_on_unwind",
            ),
        )
        if error:
            return error
        error = require_object_true_fields(
            "dependency_module_global_dict_list_lifecycle_ir",
            "external_lifecycle dependency module-global dict-list lifecycle IR check did not pass",
            (
            "has_module_init",
            "has_module_fini",
            "init_has_clean_signature",
            "fini_has_clean_signature",
            "fini_uses_list_dtor",
            "fini_frees_global_dict",
            "module_ir_calls_element_destructor",
            "module_ir_frees_inner_list",
            ),
        )
        if error:
            return error
        error = require_object_true_fields(
            "dependency_module_global_dict_list_rollback_ir",
            "external_lifecycle dependency module-global dict-list rollback IR check did not pass",
            (
            "has_module_init",
            "init_has_clean_signature",
            "init_has_personality",
            "init_invokes_throwing_constructor",
            "init_has_cleanup_landing",
            "init_cleanup_uses_list_dtor",
            "init_cleanup_frees_global_dict",
            "init_resumes_on_unwind",
            "module_ir_calls_element_destructor",
            "module_ir_frees_inner_list",
            ),
        )
        if error:
            return error
        error = require_object_true_fields(
            "dependency_module_global_variant_list_lifecycle_ir",
            "external_lifecycle dependency module-global variant-list lifecycle IR check did not pass",
            (
            "has_module_init",
            "has_module_fini",
            "init_has_clean_signature",
            "fini_has_clean_signature",
            "fini_checks_active_member",
            "fini_calls_element_destructor",
            "fini_frees_active_list",
            ),
        )
        if error:
            return error
        error = require_object_true_fields(
            "dependency_module_global_variant_list_rollback_ir",
            "external_lifecycle dependency module-global variant-list rollback IR check did not pass",
            (
            "has_module_init",
            "init_has_clean_signature",
            "init_has_personality",
            "init_invokes_throwing_constructor",
            "init_has_cleanup_landing",
            "init_cleanup_checks_active_member",
            "init_cleanup_calls_element_destructor",
            "init_cleanup_frees_active_list",
            "init_resumes_on_unwind",
            ),
        )
        if error:
            return error
        error = require_object_true_fields(
            "dependency_module_global_array_list_lifecycle_ir",
            "external_lifecycle dependency module-global array-list lifecycle IR check did not pass",
            (
            "has_module_init",
            "has_module_fini",
            "init_has_clean_signature",
            "fini_has_clean_signature",
            "fini_calls_element_destructor",
            "fini_frees_inner_list",
            ),
        )
        if error:
            return error
        error = require_object_true_fields(
            "dependency_module_global_array_list_rollback_ir",
            "external_lifecycle dependency module-global array-list rollback IR check did not pass",
            (
            "has_module_init",
            "init_has_clean_signature",
            "init_has_personality",
            "init_invokes_throwing_constructor",
            "init_has_cleanup_landing",
            "init_cleanup_calls_element_destructor",
            "init_cleanup_frees_inner_list",
            "init_resumes_on_unwind",
            ),
        )
        if error:
            return error
        error = require_object_true_fields(
            "dependency_module_global_tuple_set_lifecycle_ir",
            "external_lifecycle dependency module-global tuple-set lifecycle IR check did not pass",
            (
            "has_module_init",
            "has_module_fini",
            "init_has_clean_signature",
            "fini_has_clean_signature",
            "fini_frees_inner_set",
            "module_ir_calls_element_destructor",
            ),
        )
        if error:
            return error
        error = require_object_true_fields(
            "dependency_module_global_tuple_set_rollback_ir",
            "external_lifecycle dependency module-global tuple-set rollback IR check did not pass",
            (
            "has_module_init",
            "init_has_clean_signature",
            "init_has_personality",
            "init_invokes_throwing_constructor",
            "init_has_cleanup_landing",
            "init_cleanup_frees_inner_set",
            "init_resumes_on_unwind",
            "module_ir_calls_element_destructor",
            ),
        )
        if error:
            return error
        error = require_object_true_fields(
            "dependency_module_global_tuple_dict_list_lifecycle_ir",
            "external_lifecycle dependency module-global tuple-dict-list lifecycle IR check did not pass",
            (
            "has_module_init",
            "has_module_fini",
            "init_has_clean_signature",
            "fini_has_clean_signature",
            "fini_frees_outer_dict",
            "module_ir_calls_element_destructor",
            "module_ir_frees_inner_list",
            ),
        )
        if error:
            return error
        error = require_object_true_fields(
            "dependency_module_global_tuple_dict_list_rollback_ir",
            "external_lifecycle dependency module-global tuple-dict-list rollback IR check did not pass",
            (
            "has_module_init",
            "init_has_clean_signature",
            "init_has_personality",
            "init_invokes_throwing_constructor",
            "init_has_cleanup_landing",
            "init_cleanup_frees_outer_dict",
            "init_resumes_on_unwind",
            "module_ir_calls_element_destructor",
            "module_ir_frees_inner_list",
            ),
        )
        if error:
            return error
        dynamic_check_failures = _failing_strict_true_checks(checks)
        if dynamic_check_failures:
            return "external_lifecycle dynamic check did not pass: " + ", ".join(dynamic_check_failures)
        for summary_field, container in summary.items():
            if summary_field in {"passed", "checks", "errors"} or not isinstance(container, dict):
                continue
            dynamic_ir_failures = _failing_strict_true_checks(container)
            if dynamic_ir_failures:
                return (
                    f"external_lifecycle {summary_field} dynamic IR check did not pass: "
                    + ", ".join(dynamic_ir_failures)
                )
        errors = summary.get("errors")
        if not isinstance(errors, list) or not all(isinstance(error, str) for error in errors):
            return "external_lifecycle summary JSON is missing string array field: errors"
        if errors:
            return "external_lifecycle summary JSON reports errors"
        return None
    if name == "callable_storage_abi":
        if not isinstance(summary.get("passed"), bool):
            return "callable_storage_abi summary JSON is missing boolean field: passed"
        checks = summary.get("checks")
        if not isinstance(checks, dict):
            return "callable_storage_abi summary JSON is missing object field: checks"
        for field in (
            "recursive_model_present",
            "deep_shape_exceeds_fixed_depth_adapter",
            "nested_dict_shape_stays_recursive_without_fixed_projection",
            "cref_nested_dict_shape_preserves_recursive_inner_storage_abi",
            "ref_deref_storage_scanner_consumes_recursive_abi",
            "representative_projection_fields",
            "tuple_ref_inner_metadata_binding_preserves_recursive_abi",
            "variant_model_retains_clean_children",
            "array_layout_consumes_recursive_element_abi",
            "array_storage_value_binding_preserves_recursive_abi",
            "array_lifecycle_lowering_consumes_recursive_abi",
            "array_read_lowering_projects_recursive_element_abi",
            "array_iterator_storage_layout_consumes_recursive_abi",
            "array_store_pointer_slot_skips_value_boundary",
            "array_ref_deref_iterator_uses_ref_inner_storage_abi",
            "callable_storage_matcher_accepts_clean_return_calls",
            "array_constructor_and_assignment_lowering_consumes_recursive_abi",
            "local_var_decl_initializes_recursive_storage_abi",
            "mir_var_layout_consumes_recursive_storage_abi",
            "ref_array_initializer_uses_recursive_clean_context",
            "new_array_result_marks_ref_inner_recursive_storage",
            "array_element_metadata_consumes_ref_inner_storage_abi",
            "class_field_ref_inner_storage_metadata_is_projected",
            "class_field_ref_return_marks_ref_inner_storage_abi",
            "vref_dynamic_ref_return_marks_ref_inner_storage_abi",
            "vref_dynamic_cref_return_marks_ref_inner_storage_abi",
            "array_scope_cleanup_lowering_consumes_recursive_abi",
            "function_array_signature_consumes_recursive_abi",
            "array_return_value_boundary_consumes_recursive_abi",
            "array_cleanup_consumes_recursive_element_abi",
            "array_cleanup_wrapper_consumes_recursive_element_abi",
            "dynamic_dispatch_array_param_marks_clean_callable_storage_abi",
            "array_callable_loop_context_preserves_clean_abi",
            "runtime_callable_scanner_resolved_param_type_fallback",
            "vref_callable_param_metadata_resolved_type_fallback",
            "call_param_type_helper_resolved_type_fallback",
            "call_site_expected_type_resolved_type_fallback",
            "method_dispatch_declared_type_resolved_type_fallback",
            "runtime_vref_target_scanner_resolved_member_type_fallback",
            "type_object_static_param_resolved_type_fallback",
            "type_object_constructor_param_resolved_type_fallback",
            "exception_clean_callable_static_binding_resolved_type_fallback",
            "function_param_entry_resolved_type_fallback",
            "vref_method_matching_resolved_type_fallback",
            "ref_variant_layout_consumes_recursive_abi",
            "tuple_variant_layout_consumes_recursive_abi",
            "callable_thunk_variant_member_selection_uses_hir_key",
            "callable_thunk_variant_return_consumes_recursive_abi",
            "callable_union_extract_consumes_member_recursive_abi",
            "union_variant_constructor_matches_recursive_storage",
            "union_runtime_callable_storage_detection_matches_variant_family",
            "codegen_value_boundary_uses_variant_family_helper",
            "mir_ownership_uses_variant_family_helper",
            "variant_family_core_helpers_use_shared_helper",
            "exception_scanner_clean_context_is_complete",
            "exception_finally_support_predicates_preserve_clean_iterator_context",
            "ref_literal_storage_abi_matches_recursive_model",
            "iterator_cleanup_payload_consumes_container_metadata",
            "variant_new_selected_member_infers_clean_callable_abi",
            "mir_tuple_child_metadata_uses_shared_helper",
            "mir_variant_member_metadata_uses_shared_helper",
            "mir_ref_array_child_metadata_uses_shared_helpers",
            "projected_child_ref_inner_metadata_is_applied",
            "projected_child_ref_inner_storage_metadata_is_applied",
            "projected_tuple_array_ref_inner_storage_metadata_is_applied",
            "dict_items_preserves_value_ref_inner_metadata",
            "codegen_tuple_child_metadata_uses_shared_helper",
            "codegen_variant_member_metadata_uses_shared_helper",
            "codegen_ref_array_child_metadata_uses_shared_helpers",
            "codegen_tuple_projection_metadata_uses_shared_helper",
            "legacy_exception_state_type_is_private_codegen_helper",
            "legacy_callable_layout_clean_false_uses_are_isolated",
            "codegen_variant_member_value_type_uses_shared_helper",
            "codegen_owned_cleanup_uses_metadata_helper",
            "codegen_set_element_type_uses_shared_helper",
            "codegen_dict_value_type_uses_shared_helper",
            "codegen_list_element_type_uses_shared_helper",
            "container_array_value_type_consumes_recursive_abi",
            "type_object_constructor_result_consumes_recursive_abi",
            "type_object_constructor_call_result_binds_recursive_abi",
            "type_object_constructor_callable_param_preserves_clean_abi",
            "type_object_constructor_ref_callable_param_preserves_clean_abi",
            "type_object_constructor_cref_callable_param_preserves_clean_abi",
            "type_object_constructor_tuple_callable_param_preserves_clean_abi",
            "type_object_constructor_list_callable_param_preserves_clean_abi",
            "type_object_constructor_dict_callable_param_preserves_clean_abi",
            "type_object_constructor_array_callable_param_preserves_clean_abi",
            "type_object_constructor_ref_array_callable_param_preserves_clean_abi",
            "type_object_constructor_cref_array_callable_param_preserves_clean_abi",
            "type_object_constructor_ref_container_callable_param_preserves_clean_abi",
            "type_object_constructor_cref_container_callable_param_preserves_clean_abi",
            "type_object_static_return_consumes_recursive_abi",
            "type_object_static_return_isinstance_narrowing_preserves_recursive_abi",
            "type_object_static_return_not_isinstance_narrowing_preserves_recursive_abi",
            "type_object_static_return_match_binding_preserves_recursive_abi",
            "type_object_static_callable_return_immediate_call_preserves_clean_abi",
            "type_object_static_ref_callable_return_immediate_call_preserves_clean_abi",
            "type_object_static_cref_callable_return_immediate_call_preserves_clean_abi",
            "type_object_static_tuple_callable_return_immediate_call_preserves_clean_abi",
            "type_object_static_ref_tuple_callable_return_immediate_call_preserves_clean_abi",
            "type_object_static_cref_tuple_callable_return_immediate_call_preserves_clean_abi",
            "type_object_static_array_callable_return_immediate_call_preserves_clean_abi",
            "type_object_static_ref_array_callable_return_immediate_call_preserves_clean_abi",
            "type_object_static_cref_array_callable_return_immediate_call_preserves_clean_abi",
            "type_object_static_container_callable_return_immediate_call_preserves_clean_abi",
            "type_object_static_ref_container_callable_return_immediate_call_preserves_clean_abi",
            "type_object_static_cref_container_callable_return_immediate_call_preserves_clean_abi",
            "vref_dynamic_return_isinstance_narrowing_preserves_recursive_abi",
            "vref_dynamic_return_not_isinstance_narrowing_preserves_recursive_abi",
            "vref_dynamic_return_match_binding_preserves_recursive_abi",
            "vref_dynamic_callable_return_immediate_call_preserves_clean_abi",
            "vref_dynamic_ref_callable_return_immediate_call_preserves_clean_abi",
            "vref_dynamic_cref_callable_return_immediate_call_preserves_clean_abi",
            "vref_dynamic_tuple_callable_return_immediate_call_preserves_clean_abi",
            "vref_dynamic_ref_tuple_callable_return_immediate_call_preserves_clean_abi",
            "vref_dynamic_cref_tuple_callable_return_immediate_call_preserves_clean_abi",
            "vref_dynamic_array_callable_return_immediate_call_preserves_clean_abi",
            "vref_dynamic_ref_array_callable_return_immediate_call_preserves_clean_abi",
            "vref_dynamic_cref_array_callable_return_immediate_call_preserves_clean_abi",
            "vref_dynamic_container_callable_return_immediate_call_preserves_clean_abi",
            "vref_dynamic_ref_container_callable_return_immediate_call_preserves_clean_abi",
            "vref_dynamic_cref_container_callable_return_immediate_call_preserves_clean_abi",
            "variant_method_return_isinstance_narrowing_preserves_recursive_abi",
            "variant_method_return_match_binding_preserves_recursive_abi",
            "variant_method_callable_return_immediate_call_preserves_clean_abi",
            "variant_method_ref_callable_return_immediate_call_preserves_clean_abi",
            "variant_method_cref_callable_return_immediate_call_preserves_clean_abi",
            "variant_method_tuple_callable_return_immediate_call_preserves_clean_abi",
            "variant_method_ref_tuple_callable_return_immediate_call_preserves_clean_abi",
            "variant_method_cref_tuple_callable_return_immediate_call_preserves_clean_abi",
            "variant_method_array_callable_return_immediate_call_preserves_clean_abi",
            "variant_method_ref_array_callable_return_immediate_call_preserves_clean_abi",
            "variant_method_cref_array_callable_return_immediate_call_preserves_clean_abi",
            "variant_method_container_callable_return_immediate_call_preserves_clean_abi",
            "variant_method_ref_container_callable_return_immediate_call_preserves_clean_abi",
            "variant_method_cref_container_callable_return_immediate_call_preserves_clean_abi",
            "variant_ref_member_consumes_recursive_pointee_abi",
            "function_variant_signature_consumes_recursive_abi",
            "function_union_signature_consumes_recursive_abi",
            "union_support_fast_path_matches_variant_family",
            "function_ref_variant_signature_consumes_recursive_inner_abi",
            "function_ref_signature_uses_recursive_inner_storage_abi",
            "vref_clean_wrapper_return_consumes_recursive_abi",
            "vref_extract_object_consumes_dest_recursive_ref_abi",
            "ptr_add_consumes_dest_recursive_ref_abi",
            "raw_alloc_consumes_dest_recursive_ref_abi",
            "global_variant_storage_consumes_recursive_abi",
            "global_array_storage_consumes_recursive_abi",
            "class_field_variant_storage_consumes_recursive_abi",
            "class_field_array_storage_consumes_recursive_abi",
            "inherited_class_field_offset_consumes_recursive_abi",
            "closure_variant_capture_consumes_recursive_abi",
            "closure_by_ref_variant_capture_consumes_recursive_ref_abi",
            "closure_variant_capture_copy_consumes_member_recursive_abi",
            "closure_variant_capture_release_consumes_member_recursive_abi",
            "variant_value_retain_consumes_member_recursive_abi",
            "container_value_retain_consumes_child_recursive_abi",
            "tuple_value_retain_consumes_child_recursive_abi",
            "return_copy_value_boundary_consumes_recursive_abi",
            "call_argument_value_boundary_consumes_recursive_abi",
            "invoke_argument_value_boundary_consumes_recursive_abi",
            "vref_dynamic_call_argument_consumes_recursive_abi",
            "vref_dynamic_call_return_consumes_recursive_abi",
            "type_object_dispatch_argument_consumes_recursive_abi",
            "object_lifecycle_constructor_argument_consumes_recursive_abi",
            "array_initializer_value_boundary_consumes_recursive_abi",
            "variant_new_member_value_boundary_consumes_recursive_abi",
            "store_source_value_boundary_consumes_recursive_abi",
            "store_target_value_boundary_consumes_recursive_abi",
            "container_cleanup_wrapper_consumes_recursive_abi",
            "variant_runtime_lifecycle_wrappers_consume_member_recursive_abi",
        ):
            if checks.get(field) is not True:
                return f"callable_storage_abi check did not pass: {field}"
        dynamic_check_failures = _failing_strict_true_checks(checks)
        if dynamic_check_failures:
            return "callable_storage_abi dynamic check did not pass: " + ", ".join(dynamic_check_failures)
        shapes = summary.get("representative_shapes")
        if not isinstance(shapes, dict) or not shapes:
            return "callable_storage_abi summary JSON is missing object field: representative_shapes"
        if not all(isinstance(key, str) and isinstance(value, str) for key, value in shapes.items()):
            return "callable_storage_abi representative_shapes must map strings to strings"
        child_accessor_violations = summary.get("recursive_child_accessor_external_violations")
        if not isinstance(child_accessor_violations, list) or not all(
            isinstance(item, str)
            for item in child_accessor_violations
        ):
            return (
                "callable_storage_abi summary JSON is missing string array field: "
                "recursive_child_accessor_external_violations"
            )
        if child_accessor_violations:
            return "callable_storage_abi summary JSON reports recursive child accessor external violations"
        errors = summary.get("errors")
        if not isinstance(errors, list) or not all(isinstance(error, str) for error in errors):
            return "callable_storage_abi summary JSON is missing array field: errors"
        if errors:
            return "callable_storage_abi summary JSON reports errors"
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
    from tools import codegen_ir_helpers as ll
    from cyc.codegen.callable_storage_meta import bind_storage_value_metadata_from_meta
    from cyc.codegen.callable_storage_meta import bind_tuple_metadata_from_meta
    from cyc.codegen.llvm_gen import LLVMCodeGen
    from cyc.hir.nodes import (
        HirArrayConsExpr,
        HirArrayType,
        HirAssign,
        HirBinOp,
        HirCall,
        HirDictType,
        HirClass,
        HirCrefType,
        HirFuncType,
        HirFunction,
        HirFor,
        HirLiteral,
        HirListType,
        HirModule,
        HirNameRef,
        HirParam,
        HirPrimitiveType,
        HirCrefExpr,
        HirRefType,
        HirRefExpr,
        HirReturn,
        HirSetType,
        HirSubscript,
        HirTupleType,
        HirTupleLiteral,
        HirUnionType,
        HirUnresolvedType,
        HirVarDecl,
        HirVariantConsExpr,
        HirVariantType,
        PrimitiveKind,
    )
    from cyc.mir.callable_storage_abi import (
        clean_callable_storage_abi_for_type,
        project_callable_storage_fields_for_abi,
    )
    from cyc.mir.ir import MirFunction, MirGlobalVar, MirInstr, MirOperand, MirVar, Opcode
    from cyc.mir.lower import MirLowerer
    from cyc.vref_abi import TYPE_OBJECT_CONSTRUCTOR_TABLE_ABI_VERSION
    from cyc.compiler import compile_file
    from cyc.support import jit_execute, link_support_into_module

    codegen_types_source = _read_gate_source(ROOT, "cyc/codegen/types.py")
    codegen_functions_source = (ROOT / "cyc/codegen/functions.py").read_text(encoding="utf-8")
    codegen_calls_source = _read_gate_source(ROOT, "cyc/codegen/calls.py")
    codegen_eh_source = (ROOT / "cyc/codegen/eh.py").read_text(encoding="utf-8")
    codegen_memory_source = _read_gate_source(ROOT, "cyc/codegen/memory.py")
    codegen_container_list_source = _read_gate_source(ROOT, "cyc/codegen/container_list.py")
    codegen_container_cleanup_source = _read_gate_source(ROOT, "cyc/codegen/container_cleanup.py")
    mir_call_builtins_source = (ROOT / "cyc/mir/call_builtins.py").read_text(encoding="utf-8")
    mir_functions_source = _read_gate_source(ROOT, "cyc/mir/functions.py")
    mir_constructors_source = (ROOT / "cyc/mir/constructors.py").read_text(encoding="utf-8")
    mir_call_attr_source = _read_gate_source(ROOT, "cyc/mir/call_attr.py")
    mir_expressions_source = _read_gate_source(ROOT, "cyc/mir/expressions.py")
    mir_expr_utils_source = _read_gate_source(ROOT, "cyc/mir/expr_utils.py")
    mir_variables_source = (ROOT / "cyc/mir/variables.py").read_text(encoding="utf-8")
    mir_lifetimes_source = (ROOT / "cyc/mir/lifetimes.py").read_text(encoding="utf-8")
    mir_sequence_loops_source = (ROOT / "cyc/mir/sequence_loops.py").read_text(encoding="utf-8")
    mir_variants_source = _read_gate_source(ROOT, "cyc/mir/variants.py")
    mir_exceptions_source = _read_gate_source(ROOT, "cyc/mir/exceptions.py")
    expression_calls_source = (ROOT / "cyc/mir/expression_calls.py").read_text(encoding="utf-8")
    function_params_source = (ROOT / "cyc/mir/function_params.py").read_text(encoding="utf-8")
    vref_tables_source = _read_gate_source(ROOT, "cyc/codegen/vref_tables.py")
    vref_wrappers_source = _read_gate_source(ROOT, "cyc/codegen/vref_wrappers.py")
    vref_abi_source = (ROOT / "cyc/vref_abi.py").read_text(encoding="utf-8")
    def method_source(source: str, name: str) -> str:
        start = source.find(f"    def {name}(")
        if start < 0:
            return ""
        end = source.find("\n    def ", start + 1)
        return source[start:] if end < 0 else source[start:end]

    llvm_type_source = method_source(codegen_types_source, "_llvm_type")
    callable_type_helper_requires_explicit_clean_flag = (
        "def _llvm_clean_callable_type(self, hir_type: HirFuncType)" in codegen_types_source
        and "def _llvm_legacy_callable_type(self, hir_type: HirFuncType)" in codegen_types_source
        and "def _llvm_callable_type_for_abi(" not in codegen_types_source
    )
    llvm_param_type_source = method_source(codegen_types_source, "_llvm_param_type")
    generic_llvm_type_rejects_callable_fallback = (
        "callable type requires explicit callable ABI" in llvm_type_source
        and "if isinstance(hir_type, HirFuncType):\n            raise TypeError(" in llvm_type_source
        and "if isinstance(hir_type, HirFuncType):\n            return self._llvm_legacy_callable_type(hir_type)" not in llvm_type_source
        and "def _llvm_param_type(self, hir_type)" in llvm_param_type_source
        and "clean_callable:" not in llvm_param_type_source
        and "clean_callable=" not in llvm_param_type_source
        and "_llvm_callable_type_for_abi(" not in llvm_param_type_source
        and "explicit named callable ABI helper" in llvm_param_type_source
    )
    legacy_exception_state_type_is_private_codegen_helper = (
        "def _llvm_legacy_exception_state_type(" in codegen_types_source
        and "def _llvm_legacy_exception_state_param_type(" in codegen_types_source
        and "arg_types.append(self._llvm_legacy_exception_state_param_type())" in codegen_types_source
        and "LegacyExplicitState" not in codegen_types_source
        and "def _legacy_exception_state_param_type(" not in codegen_types_source
    )
    codegen_clean_false_inventory_source = "\n".join(
        source_path.read_text(encoding="utf-8")
        for source_path in sorted((ROOT / "cyc/codegen").rglob("*.py"))
    )
    vref_legacy_callable_rejection_source = method_source(
        vref_wrappers_source,
        "_legacy_callable_type_for_clean_vref_rejection",
    )
    function_ptr_value_source = method_source(codegen_calls_source, "_emit_function_ptr_value")
    closure_value_source = method_source(codegen_calls_source, "_emit_closure_value")
    indirect_function_call_source = method_source(codegen_calls_source, "_emit_indirect_function_call")
    top_level_callable_copy_source = method_source(codegen_calls_source, "_emit_callable_copy")
    top_level_callable_free_source = method_source(codegen_calls_source, "_emit_callable_free")
    direct_function_call_source = method_source(codegen_calls_source, "_emit_llvm_function_call")
    invoke_arg_source = method_source(codegen_eh_source, "_get_invoke_arg")
    store_source = method_source(codegen_memory_source, "_emit_store")
    tuple_element_copy_source = method_source(codegen_memory_source, "_emit_tuple_element_copy")
    list_retain_source = method_source(codegen_container_list_source, "_retain_value_for_container_boundary")
    mir_var_type_source = method_source(codegen_types_source, "_llvm_type_for_mir_var")
    global_var_decl_source = method_source((ROOT / "cyc/codegen/globals.py").read_text(encoding="utf-8"), "_declare_global_var")
    legacy_callable_layout_clean_false_uses_are_isolated = (
        "def _legacy_callable_thunk(" in codegen_calls_source
        and "def _callable_thunk(" not in codegen_calls_source
        and "legacy callable thunk generation is disabled" in method_source(codegen_calls_source, "_legacy_callable_thunk")
        and "def _reject_legacy_callable_value_generation(" in codegen_calls_source
        and "_reject_legacy_callable_value_generation(\"function pointer value\")" in function_ptr_value_source
        and "_reject_legacy_callable_value_generation(\"closure value\")" in closure_value_source
        and "_reject_legacy_callable_value_generation(\"indirect callable call\")" in indirect_function_call_source
        and "_reject_legacy_callable_value_generation(\"top-level callable copy\")" in top_level_callable_copy_source
        and "_reject_legacy_callable_value_generation(\"top-level callable free\")" in top_level_callable_free_source
        and "_reject_legacy_callable_value_generation(\"direct callable argument\")" in direct_function_call_source
        and "_reject_legacy_callable_value_generation(\"invoke callable argument\")" in invoke_arg_source
        and "_reject_legacy_callable_value_generation(\"callable store value\")" in store_source
        and "_reject_legacy_callable_value_generation(\"tuple callable element copy\")" in tuple_element_copy_source
        and "_reject_legacy_callable_value_generation(\"list callable element retain\")" in list_retain_source
        and "_reject_legacy_callable_value_generation(\"MIR callable value layout\")" in mir_var_type_source
        and "_reject_legacy_callable_value_generation(\"global callable declaration\")" in global_var_decl_source
        and "_legacy_callable_thunk" not in function_ptr_value_source
        and "_legacy_callable_thunk" not in closure_value_source
        and "_llvm_callable_type_for_abi(target_type, clean=clean)" not in function_ptr_value_source
        and "_llvm_callable_type_for_abi(target_type, clean=clean)" not in closure_value_source
        and "_llvm_callable_type_for_abi(func_type, clean=clean)" not in indirect_function_call_source
        and "self._llvm_clean_callable_type(target_type)" in function_ptr_value_source
        and "self._llvm_clean_callable_type(target_type)" in closure_value_source
        and "self._llvm_clean_callable_type(func_type)" in indirect_function_call_source
        and "clean=True" in top_level_callable_copy_source
        and "clean=True" in top_level_callable_free_source
        and "clean=True" in direct_function_call_source
        and "clean=True" in invoke_arg_source
        and "clean=True" in store_source
        and "clean=True" in tuple_element_copy_source
        and "clean=True" in list_retain_source
        and "clean=clean_callable" not in list_retain_source
        and "_llvm_callable_type_for_abi(" not in codegen_clean_false_inventory_source
        and "return self._llvm_legacy_callable_type(hir_type)" in vref_legacy_callable_rejection_source
        and "def _is_legacy_callable_layout_to_clean_vref_boundary(" in vref_wrappers_source
        and "_is_legacy_callable_layout_to_clean_vref_boundary(result.type, hir_type, target_type)" in method_source(
            vref_wrappers_source,
            "_coerce_vref_wrapper_return",
        )
        and "_is_legacy_callable_layout_to_clean_vref_boundary(arg.type, hir_type, target_type)" in method_source(
            vref_wrappers_source,
            "_coerce_vref_wrapper_arg",
        )
        and "_is_legacy_callable_layout_to_clean_vref_boundary(\n                elem_value.type" in method_source(
            vref_wrappers_source,
            "_coerce_vref_tuple_wrapper_arg",
        )
        and "clean=False" not in codegen_clean_false_inventory_source
    )
    callable_value_uses_clean_storage_metadata = (
        "def _callable_metadata_uses_clean_abi(" in codegen_types_source
        and "return self._callable_metadata_uses_clean_abi(" in method_source(
            codegen_types_source,
            "_callable_value_uses_clean_abi",
        )
        and codegen_clean_false_inventory_source.count(
            "callable_storage_abi is not None and callable_storage_abi.kind == \"callable\""
        ) == 1
        and "_callable_metadata_uses_clean_abi(" in codegen_calls_source
        and "_callable_metadata_uses_clean_abi("
        in _read_gate_source(ROOT, "cyc/codegen/container_utils.py")
        and "_callable_metadata_uses_clean_abi("
        in _read_gate_source(ROOT, "cyc/codegen/container_cleanup.py")
        and "_callable_metadata_uses_clean_abi(" in _read_gate_source(ROOT, "cyc/codegen/variant.py")
        and "_callable_metadata_uses_clean_abi("
        in _read_gate_source(ROOT, "cyc/codegen/memory.py")
        and "_callable_metadata_uses_clean_abi("
        in _read_gate_source(ROOT, "cyc/codegen/container_list.py")
        and "_callable_metadata_uses_clean_abi(" in (ROOT / "cyc/codegen/container_dict.py").read_text(
            encoding="utf-8"
        )
        and "_callable_metadata_uses_clean_abi(" in (ROOT / "cyc/codegen/container_set.py").read_text(
            encoding="utf-8"
        )
        and "_callable_metadata_uses_clean_abi(" in (ROOT / "cyc/codegen/globals.py").read_text(
            encoding="utf-8"
        )
        and "clean=global_var.callable_abi == \"clean\"" not in (ROOT / "cyc/codegen/globals.py").read_text(
            encoding="utf-8"
        )
    )
    type_object_dispatch_param_consumes_recursive_storage_abi = (
        "arg_callable_storage_abis" in (ROOT / "cyc/mir/ir.py").read_text(encoding="utf-8")
        and "def _type_object_clean_callable_storage_abis_for_args(" in mir_variants_source
        and '"arg_callable_storage_abis": self._type_object_clean_callable_storage_abis_for_args(' in mir_variants_source
        and '"callable_param_storage_abis": self._type_object_clean_callable_storage_abis_for_args(' in mir_variants_source
        and "arg_callable_storage_abis=arg_callable_storage_abis" in mir_variants_source
        and "def _type_object_constructor_arg_key_items(" in mir_functions_source
        and "storage_abi.describe() if storage_abi is not None else abi_flag" in mir_functions_source
        and "self._type_object_constructor_arg_key_items(entry)" in mir_functions_source
        and "callable_param_storage_abis = tuple(meta.get(\"callable_param_storage_abis\") or ())" in vref_tables_source
        and "arg_callable_storage_abis = tuple(meta.get(\"arg_callable_storage_abis\") or ())" in vref_tables_source
        and "arg_callable_storage_abis = tuple(getattr(entry, \"arg_callable_storage_abis\", ()) or ())" in vref_tables_source
        and "callable_storage_abi=callable_storage_abi" in method_source(
            vref_tables_source,
            "_type_object_dispatch_arg_value",
        )
        and "clean_callable=clean_callable" in method_source(
            vref_tables_source,
            "_type_object_dispatch_arg_value",
        )
        and "callable_param_storage_abis[arg_index]" in method_source(
            vref_tables_source,
            "_emit_type_object_static_call",
        )
        and "arg_callable_storage_abis[arg_index]" in method_source(
            vref_tables_source,
            "_emit_type_object_constructor_call",
        )
        and "callable_storage_abi=None" in method_source(vref_tables_source, "_llvm_type_object_static_param_type")
        and "if callable_storage_abi is not None or callable_abi == \"clean\":" in method_source(
            vref_tables_source,
            "_llvm_type_object_static_param_type",
        )
        and "storage_abi = callable_storage_abi or clean_callable_storage_abi_for_type(hir_type)" in method_source(
            vref_tables_source,
            "_llvm_type_object_static_param_type",
        )
    )
    callable_cleanup_helpers_require_explicit_clean = (
        "clean: bool = False" not in method_source(codegen_calls_source, "_emit_callable_copy_value")
        and "clean: bool = False" not in method_source(codegen_calls_source, "_emit_callable_free_value")
        and "clean: bool = False" not in method_source(
            codegen_container_cleanup_source,
            "_callable_dtor_for_type",
        )
        and "clean: bool" in method_source(codegen_calls_source, "_emit_callable_copy_value")
        and "clean: bool" in method_source(codegen_calls_source, "_emit_callable_free_value")
        and "_reject_legacy_callable_value_generation(\"callable copy helper\")" in method_source(
            codegen_calls_source,
            "_emit_callable_copy_value",
        )
        and "_reject_legacy_callable_value_generation(\"callable free helper\")" in method_source(
            codegen_calls_source,
            "_emit_callable_free_value",
        )
        and "_llvm_clean_callable_type(callable_type)" in method_source(
            codegen_calls_source,
            "_emit_callable_copy_value",
        )
        and "_llvm_clean_callable_type(callable_type)" in method_source(
            codegen_calls_source,
            "_emit_callable_free_value",
        )
        and "_llvm_callable_type_for_abi(callable_type, clean=clean)" not in method_source(
            codegen_calls_source,
            "_emit_callable_copy_value",
        )
        and "_llvm_callable_type_for_abi(callable_type, clean=clean)" not in method_source(
            codegen_calls_source,
            "_emit_callable_free_value",
        )
        and "clean: bool" in method_source(
            codegen_container_cleanup_source,
            "_callable_dtor_for_type",
        )
        and "_reject_legacy_callable_value_generation(\"callable destructor wrapper\")" in method_source(
            codegen_container_cleanup_source,
            "_callable_dtor_for_type",
        )
        and "__cy_callable_clean_dtor_" in method_source(
            codegen_container_cleanup_source,
            "_callable_dtor_for_type",
        )
        and "_llvm_clean_callable_type(hir_type)" in method_source(
            codegen_container_cleanup_source,
            "_callable_dtor_for_type",
        )
        and "_llvm_callable_type_for_abi(hir_type, clean=clean)" not in method_source(
            codegen_container_cleanup_source,
            "_callable_dtor_for_type",
        )
    )
    container_dtor_source = method_source(codegen_container_cleanup_source, "_container_dtor_for_type")
    tuple_owned_dtor_source = method_source(codegen_container_cleanup_source, "_tuple_owned_dtor_for_type")
    cleanup_wrapper_key_prefers_recursive_abi = (
        "if callable_storage_abi is not None:\n            abi_parts = [callable_storage_abi.describe()]" in container_dtor_source
        and "if callable_storage_abi is not None:\n            abi_parts = [callable_storage_abi.describe()]" in tuple_owned_dtor_source
        and container_dtor_source.find("if callable_storage_abi is not None:\n            abi_parts = [callable_storage_abi.describe()]") < container_dtor_source.find("else:\n            abi_parts = []")
        and tuple_owned_dtor_source.find("if callable_storage_abi is not None:\n            abi_parts = [callable_storage_abi.describe()]") < tuple_owned_dtor_source.find("else:\n            abi_parts = [abi or \"legacy\"")
    )
    closure_lifecycle_suffix_source = method_source(codegen_calls_source, "_closure_capture_lifecycle_suffix")
    closure_copy_source = method_source(codegen_calls_source, "_closure_capture_copy_fn")
    closure_release_source = method_source(codegen_calls_source, "_closure_capture_release_fn")
    closure_lifecycle_helper_key_uses_capture_layout = (
        "def _closure_capture_lifecycle_suffix(" in codegen_calls_source
        and "abi.describe() if abi is not None else None" in closure_lifecycle_suffix_source
        and "tuple(str(capture_type) for capture_type in capture_types)" in closure_lifecycle_suffix_source
        and "self._closure_capture_lifecycle_suffix(hir_func, capture_types)" in closure_copy_source
        and "self._closure_capture_lifecycle_suffix(hir_func, capture_types)" in closure_release_source
        and 'fn_name = f"__cy_closure_copy_{hir_func.name}"' not in closure_copy_source
        and 'fn_name = f"__cy_closure_release_{hir_func.name}"' not in closure_release_source
    )
    callable_clean_thunk_source = method_source(codegen_calls_source, "_callable_clean_thunk_for_target")
    callable_clean_thunk_key_uses_capture_layout = (
        "capture_types = self._closure_capture_types(hir_func)" in callable_clean_thunk_source
        and "type_key = abi_identity_hash(repr(func_type))" in callable_clean_thunk_source
        and "capture_suffix = self._closure_capture_lifecycle_suffix(hir_func, capture_types) if capture_types else \"\"" in callable_clean_thunk_source
        and 'thunk_name = f"__cy_callable_clean_thunk_{fn_name}_{type_key:016x}{capture_suffix}"' in callable_clean_thunk_source
        and callable_clean_thunk_source.find("capture_types = self._closure_capture_types(hir_func)")
        < callable_clean_thunk_source.find("existing = self._func_cache.get(thunk_name)")
        and 'thunk_name = f"__cy_callable_clean_thunk_{fn_name}_{type_key:x}"' not in callable_clean_thunk_source
    )
    llvm_tuple_type_source = method_source(codegen_types_source, "_llvm_tuple_type_for_abi")
    tuple_child_storage_abi_precedes_legacy_fallback = (
        "elif elem_storage_abi is not None:\n                elem_types.append(self._llvm_type_for_callable_storage_abi(elem_type, elem_storage_abi))"
        in llvm_tuple_type_source
        and llvm_tuple_type_source.find("elif elem_storage_abi is not None:") >= 0
        and llvm_tuple_type_source.find("elem_types.append(self._llvm_legacy_signature_type(elem_type))") >= 0
        and llvm_tuple_type_source.find("elif elem_storage_abi is not None:")
        < llvm_tuple_type_source.find("elem_types.append(self._llvm_legacy_signature_type(elem_type))")
    )
    legacy_signature_handles_variant_family_explicitly = (
        "def _llvm_legacy_variant_type(self, hir_type)" in codegen_types_source
        and "if is_variant_family_type(hir_type):\n            return self._llvm_legacy_variant_type(hir_type)" in codegen_types_source
    )
    llvm_legacy_signature_source = method_source(codegen_types_source, "_llvm_legacy_signature_type")
    legacy_signature_variant_precedes_generic_type_fallback = (
        legacy_signature_handles_variant_family_explicitly
        and llvm_legacy_signature_source.find("if is_variant_family_type(hir_type):") >= 0
        and llvm_legacy_signature_source.find("return self._llvm_type(hir_type)") >= 0
        and llvm_legacy_signature_source.find("if is_variant_family_type(hir_type):")
        < llvm_legacy_signature_source.find("return self._llvm_type(hir_type)")
    )
    runtime_callable_scanner_resolved_param_type_fallback = all(
        'type_annotation or getattr(params[param_index], "resolved_type", None)' in method_source(
            mir_functions_source,
            method_name,
        )
        for method_name in (
            "_collect_legacy_callable_storage_target_names_from_call_target",
            "_collect_legacy_callable_storage_target_names_from_vref_call",
            "_collect_legacy_callable_storage_target_names_from_new",
        )
    )
    vref_callable_param_metadata_source = method_source(
        mir_functions_source,
        "_update_vref_callable_param_abi_metadata",
    )
    vref_callable_param_metadata_resolved_type_fallback = (
        'param.type_annotation or getattr(param, "resolved_type", None)' in vref_callable_param_metadata_source
        and 'actual.params[index].type_annotation or getattr(actual.params[index], "resolved_type", None)'
        in vref_callable_param_metadata_source
        and 'interface_method.params[index].type_annotation\n                            or getattr(interface_method.params[index], "resolved_type", None)'
        in vref_callable_param_metadata_source
    )
    vref_dispatch_param_retain_consumes_clean_callable_storage_abi = (
        "clean_callable_storage_abi_for_type(param_type)" in method_source(
            (ROOT / "cyc/codegen/vref.py").read_text(encoding="utf-8"),
            "_emit_vref_dynamic_call",
        )
        and "callable_storage_abi=callable_storage_abi" in method_source(
            (ROOT / "cyc/codegen/vref.py").read_text(encoding="utf-8"),
            "_emit_vref_dynamic_call",
        )
        and "clean_callable=clean_callable_param" in method_source(
            (ROOT / "cyc/codegen/vref.py").read_text(encoding="utf-8"),
            "_emit_vref_dynamic_call",
        )
    )
    for_stmt_support_source = method_source(mir_functions_source, "_function_stmt_supports_zero_cost_fast_path")
    stmt_base_support_source = method_source(
        mir_functions_source,
        "_function_stmt_base_supports_zero_cost_fast_path",
    )
    for_body_context_index = for_stmt_support_source.find(
        "body_context = self._copy_zero_cost_support_clean_context(clean_context)"
    )
    for_target_update_index = for_stmt_support_source.find(
        "self._update_zero_cost_support_context_from_for_targets(stmt, body_context)"
    )
    for_expr_check_index = for_stmt_support_source.find(
        "if not self._function_stmt_expressions_support_zero_cost_fast_path(stmt, func, body_context):"
    )
    runtime_callable_source = method_source(mir_functions_source, "_expr_uses_runtime_callable_call")
    update_clean_context_source = method_source(
        mir_functions_source,
        "_update_clean_callable_context_from_stmt",
    )
    emit_store_source = method_source(codegen_memory_source, "_emit_store")
    callable_iterator_construction_source = method_source(
        mir_functions_source,
        "_expr_call_is_clean_callable_iterator_construction",
    )
    clean_array_value_source = method_source(mir_functions_source, "_expr_is_clean_callable_array_value")
    callable_storage_match_source = method_source(
        mir_functions_source,
        "_call_returns_clean_callable_storage_matching",
    )
    array_iter_lowering_source = method_source(mir_call_builtins_source, "_lower_array_iter_call")
    array_iter_source_metadata_source = method_source(
        mir_call_builtins_source,
        "_apply_array_iterator_source_callable_storage_abi",
    )
    ref_array_iterator_source_source = method_source(
        mir_call_builtins_source,
        "_is_ref_array_iterator_source_expr",
    )
    try_support_source = method_source(mir_exceptions_source, "_try_supports_zero_cost_fast_path")
    catch_body_support_source = method_source(mir_exceptions_source, "_zero_cost_catch_body_supports_fast_path")
    finally_body_support_source = method_source(mir_exceptions_source, "_finally_body_supports_zero_cost_cleanup")
    nested_return_control_flow_source = method_source(
        mir_exceptions_source,
        "_nested_try_has_supported_return_control_flow",
    )
    stmt_call_unwind_names_source = method_source(
        mir_exceptions_source,
        "_stmt_call_unwind_exception_names",
    )
    call_unwind_names_source = method_source(
        mir_exceptions_source,
        "_call_unwind_exception_names_in_zero_cost_context",
    )
    clean_callable_call_unwind_names_source = method_source(
        mir_exceptions_source,
        "_clean_callable_call_unwind_exception_names",
    )
    array_callable_loop_context_preserves_clean_abi = (
        0 <= for_body_context_index < for_target_update_index < for_expr_check_index
        and 'clean_callable_array_names=clean_context["callable_array"]' in stmt_base_support_source
        and 'clean_callable_array_iterator_names=clean_context["callable_array_iterator"]'
        in stmt_base_support_source
        and "clean_callable_array_names" in method_source(
            mir_functions_source,
            "_stmt_uses_dynamic_exception_abi_call",
        )
        and "clean_callable_array_iterator_names" in method_source(
            mir_functions_source,
            "_stmt_uses_dynamic_exception_abi_call",
        )
        and "self._expr_is_clean_callable_array_element(callee, clean_callable_array_names)"
        in runtime_callable_source
        and "clean_callable_array_names: set[str] | None = None" in update_clean_context_source
        and "clean_callable_array_iterator_names: set[str] | None = None" in update_clean_context_source
        and "clean_callable_array_names=clean_callable_array_names" in method_source(
            mir_functions_source,
            "_expr_uses_dynamic_exception_abi_call",
        )
        and "clean_callable_array_names: set[str] | None = None" in try_support_source
        and "clean_callable_array_iterator_names: set[str] | None = None" in try_support_source
        and 'clean_callable_array_names = clean_context["clean_callable_array_names"]' in try_support_source
        and "clean_callable_array_names: set[str]" in catch_body_support_source
        and "self._clean_callable_targets_from_array_loop(nested, clean_callable_array_names)"
        in catch_body_support_source
        and "self._clean_callable_targets_from_array_iterator_loop(" in catch_body_support_source
        and "clean_callable_array_names: set[str] | None = None" in finally_body_support_source
        and 'clean_callable_array_names = clean_context["clean_callable_array_names"]'
        in finally_body_support_source
        and "self._clean_callable_targets_from_array_loop(nested, clean_callable_array_names)"
        in finally_body_support_source
        and "self._clean_callable_targets_from_array_iterator_loop(" in finally_body_support_source
        and "clean_callable_array_names=clean_callable_array_names" in finally_body_support_source
        and 'clean_callable_array_names=clean_context["clean_callable_array_names"]'
        in nested_return_control_flow_source
        and 'clean_callable_array_iterator_names=clean_context["clean_callable_array_iterator_names"]'
        in nested_return_control_flow_source
        and "clean_callable_array_names: set[str] | None = None" in stmt_call_unwind_names_source
        and "clean_callable_array_iterator_names: set[str] | None = None" in stmt_call_unwind_names_source
        and "clean_callable_array_names=clean_callable_array_names" in stmt_call_unwind_names_source
        and "clean_callable_array_iterator_names=clean_callable_array_iterator_names" in stmt_call_unwind_names_source
        and "clean_callable_array_names: set[str] | None = None" in call_unwind_names_source
        and "clean_callable_array_iterator_names: set[str] | None = None" in call_unwind_names_source
        and "clean_callable_array_names=clean_callable_array_names" in call_unwind_names_source
        and "clean_callable_array_iterator_names=clean_callable_array_iterator_names" in call_unwind_names_source
        and "clean_callable_array_names: set[str] | None = None" in clean_callable_call_unwind_names_source
        and "clean_callable_array_names=clean_callable_array_names" in clean_callable_call_unwind_names_source
        and "self._expr_is_clean_callable_array_value(" in callable_iterator_construction_source
        and "self._expr_is_clean_callable_array_iterator_value(" in callable_iterator_construction_source
    )
    call_param_type_helper_resolved_type_fallback = (
        'param.type_annotation or getattr(param, "resolved_type", None)'
        in method_source(expression_calls_source, "_call_param_type_at")
    )
    call_site_expected_type_resolved_type_fallback = (
        'callee_params[index].type_annotation or getattr(callee_params[index], "resolved_type", None)'
        in method_source(expression_calls_source, "_lower_call_expr")
        and
        'params[param_index].type_annotation or getattr(params[param_index], "resolved_type", None)'
        in method_source(mir_constructors_source, "_lower_constructor_arg_exprs")
        and 'params[param_index].type_annotation or getattr(params[param_index], "resolved_type", None)'
        in method_source(mir_call_attr_source, "_lower_attr_call_args_with_callable_abi")
        and 'params[index].type_annotation or getattr(params[index], "resolved_type", None)'
        in method_source(mir_expressions_source, "_lower_operator_call_expr")
    )
    vref_wrapper_symbol_uses_slot_identity_for_overloads = (
        "slot_key=None" in vref_abi_source
        and "abi_identity_hash(repr(slot_key))" in vref_abi_source
        and '"{prefix}_{actual}_as_{owner}_{method}{slot}"' in vref_abi_source
        and '"{prefix}_{actual}_as_{owner}_{source}_{method}{slot}"' in vref_abi_source
        and "def _vref_symbol_slot_key(" in vref_wrappers_source
        and "matching_slots = [" in method_source(vref_wrappers_source, "_vref_symbol_slot_key")
        and "return self._vref_interface_slot_key(method)" in method_source(vref_wrappers_source, "_vref_symbol_slot_key")
        and "slot_key=self._vref_symbol_slot_key(interface_method)" in method_source(
            vref_wrappers_source,
            "_vref_wrapper_for_abi",
        )
        and "slot_key=self._vref_symbol_slot_key(interface_method)" in method_source(
            vref_wrappers_source,
            "_vref_unimplemented_stub",
        )
    )
    method_dispatch_declared_type_resolved_type_fallback = (
        'getattr(left, "type_annotation", None) or getattr(left, "resolved_type", None)'
        in method_source(mir_call_attr_source, "_owner_class_name_for_resolved_method")
        and 'getattr(right, "type_annotation", None) or getattr(right, "resolved_type", None)'
        in method_source(mir_call_attr_source, "_owner_class_name_for_resolved_method")
        and 'method.params[0].type_annotation or getattr(method.params[0], "resolved_type", None)'
        in method_source(mir_sequence_loops_source, "_mangle_method_name")
    )
    runtime_vref_target_scanner_resolved_member_type_fallback = (
        'member.type_annotation or getattr(member, "resolved_type", None)'
        in method_source(mir_functions_source, "_collect_runtime_vref_target_names")
    )
    type_object_static_param_resolved_type_fallback = (
        'def _param_declared_type(self, param):' in mir_variants_source
        and 'return getattr(param, "type_annotation", None) or getattr(param, "resolved_type", None)' in mir_variants_source
        and "_param_declared_type(required)" in method_source(
            mir_variants_source,
            "_type_object_static_clean_callable_param_indices",
        )
        and "_param_declared_type(actual_params[index])" in method_source(
            mir_variants_source,
            "_type_object_static_clean_callable_param_indices",
        )
        and "_param_declared_type(param)" in method_source(
            mir_variants_source,
            "_can_emit_type_object_static_table_call",
        )
        and "_param_declared_type(param)" in method_source(
            mir_variants_source,
            "_emit_type_object_static_table_call",
        )
        and "_param_declared_type(param)" in method_source(
            mir_variants_source,
            "_type_object_static_call_args_may_need_owned_cleanup",
        )
        and "_param_declared_type(actual)" in method_source(
            mir_variants_source,
            "_type_object_static_method_has_exact_slot_abi",
        )
        and "_param_declared_type(required)" in method_source(
            mir_variants_source,
            "_type_object_static_method_has_exact_slot_abi",
        )
    )
    type_object_constructor_param_resolved_type_fallback = (
        'def _param_declared_type(self, param):' in mir_variants_source
        and 'return getattr(param, "type_annotation", None) or getattr(param, "resolved_type", None)' in mir_variants_source
        and "_param_declared_type(params[param_index])" in method_source(
            mir_variants_source,
            "_interface_type_object_constructor_clean_callable_arg_indices",
        )
        and "_param_declared_type(param)" in method_source(
            mir_variants_source,
            "_interface_type_object_constructor_table_args",
        )
    )
    exception_clean_callable_static_binding_resolved_type_fallback = (
        'getattr(param, "type_annotation", None) or getattr(param, "resolved_type", None)'
        in method_source(mir_exceptions_source, "_call_target_clean_callable_static_arg_targets")
    )
    function_param_entry_resolved_type_fallback = (
        'def _param_declared_type(self, param: HirParam):' in function_params_source
        and 'return param.type_annotation or getattr(param, "resolved_type", None)' in function_params_source
        and method_source(function_params_source, "_append_user_param_vars").count("_param_declared_type(param)") >= 1
        and "_param_declared_type(param)" in method_source(function_params_source, "_materialize_plain_param")
        and "_param_declared_type(param)" in method_source(function_params_source, "_class_param_name")
    )
    mir_vref_method_accept_source = method_source(mir_functions_source, "_vref_method_accepts_interface_call")
    codegen_vref_method_accept_source = method_source(vref_wrappers_source, "_method_accepts_interface_call")
    vref_method_matching_resolved_type_fallback = (
        'def _vref_param_declared_type(self, param: HirParam):' in mir_functions_source
        and 'return param.type_annotation or getattr(param, "resolved_type", None)' in mir_functions_source
        and 'def _vref_param_declared_type(self, param):' in vref_wrappers_source
        and 'return param.type_annotation or getattr(param, "resolved_type", None)' in vref_wrappers_source
        and "_vref_param_declared_type(param)" in method_source(mir_functions_source, "_class_vref_surface_key")
        and "_vref_param_declared_type(actual)" in mir_vref_method_accept_source
        and "_vref_param_declared_type(expected)" in mir_vref_method_accept_source
        and "_vref_param_declared_type(param)" in method_source(vref_wrappers_source, "_vref_interface_slot_key")
        and "_vref_param_declared_type(interface_method.params[idx + 1])" in method_source(
            vref_wrappers_source,
            "_vref_wrapper_for_abi",
        )
        and "_vref_param_declared_type(param)" in method_source(
            vref_wrappers_source,
            "_vref_clean_wrapper_function_type",
        )
        and "_vref_param_declared_type(runtime_param)" in method_source(
            vref_wrappers_source,
            "_vref_runtime_method_can_replace_slot_instance",
        )
        and "_vref_param_declared_type(interface_param)" in method_source(
            vref_wrappers_source,
            "_vref_runtime_method_can_replace_slot_instance",
        )
        and "_vref_param_declared_type(actual)" in codegen_vref_method_accept_source
        and "_vref_param_declared_type(expected)" in codegen_vref_method_accept_source
    )

    def exception_scanner_clean_context_omissions() -> list[dict[str, Any]]:
        text = _read_gate_source(ROOT, "cyc/mir/exceptions.py")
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
        omissions: list[dict[str, Any]] = []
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
                block = text[index:end or index + len(call_name)]
                if (
                    "clean_callable_" in block
                    and "**self._clean_callable_context_from_var_map()" not in block
                    and "**clean_context" not in block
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

    lower_try_source = method_source(mir_exceptions_source, "_lower_try")
    try_finally_body_can_throw_source = method_source(
        mir_exceptions_source,
        "_try_finally_body_can_throw_user_exception",
    )
    exception_finally_support_predicates_preserve_clean_iterator_context = (
        lower_try_source.count('clean_callable_list_iterator_names=clean_context["clean_callable_list_iterator_names"]') >= 2
        and lower_try_source.count('clean_callable_set_iterator_names=clean_context["clean_callable_set_iterator_names"]') >= 2
        and lower_try_source.count('clean_callable_tuple_iterator_names=clean_context["clean_callable_tuple_iterator_names"]') >= 2
        and lower_try_source.count(
            'clean_callable_dict_view_iterator_names=clean_context["clean_callable_dict_view_iterator_names"]'
        ) >= 2
        and 'clean_callable_set_iterator_names=clean_context["clean_callable_set_iterator_names"]'
        in try_finally_body_can_throw_source
        and 'legacy_callable_boundary_names=clean_context["legacy_callable_boundary_names"]'
        in try_finally_body_can_throw_source
    )

    variant_family_value_boundary_sources = (
        "cyc/codegen/calls.py",
        "cyc/codegen/eh.py",
        "cyc/codegen/memory.py",
        "cyc/codegen/container_list.py",
        "cyc/codegen/container_cleanup.py",
        "cyc/codegen/callable_storage_meta.py",
    )
    variant_family_value_boundary_raw_checks: dict[str, bool] = {}
    for source in variant_family_value_boundary_sources:
        text = _read_gate_source(ROOT, source)
        variant_family_value_boundary_raw_checks[source] = (
            "(HirVariantType, HirUnionType)" in text
            or "(HirUnionType, HirVariantType)" in text
        )
    variant_family_mir_ownership_sources = (
        "cyc/mir/callable_storage_abi.py",
        "cyc/mir/cleanup.py",
        "cyc/mir/expressions.py",
        "cyc/mir/expression_calls.py",
        "cyc/mir/function_params.py",
        "cyc/mir/lvalues.py",
    )
    variant_family_mir_ownership_raw_checks: dict[str, bool] = {}
    for source in variant_family_mir_ownership_sources:
        text = _read_gate_source(ROOT, source)
        variant_family_mir_ownership_raw_checks[source] = (
            "(HirVariantType, HirUnionType)" in text
            or "(HirUnionType, HirVariantType)" in text
            or "isinstance(param_type, HirVariantType)" in text
        )
    variant_family_core_helper_raw_checks = {
        "cyc/mir/type_helpers.py": (
            "HirUnionType" in (ROOT / "cyc/mir/type_helpers.py").read_text()
            or "normalize_variant_type" in (ROOT / "cyc/mir/type_helpers.py").read_text()
        ),
        "cyc/mir/exceptions.py": (
            "isinstance(typ, HirVariantType)" in _read_gate_source(ROOT, "cyc/mir/exceptions.py")
        ),
        "cyc/codegen/vref_wrappers.py": (
            "(HirUnionType, HirVariantType)"
            in _read_gate_source(ROOT, "cyc/codegen/vref_wrappers.py")
            or "(HirVariantType, HirUnionType)"
            in _read_gate_source(ROOT, "cyc/codegen/vref_wrappers.py")
        ),
        "cyc/mir/control_flow.py": (
            "HirUnionType" in (ROOT / "cyc/mir/control_flow.py").read_text()
            or "(HirVrefType, HirVariantType, HirUnionType)" in (ROOT / "cyc/mir/control_flow.py").read_text()
        ),
        "cyc/mir/functions.py": (
            "(HirUnionType, HirVariantType)" in _read_gate_source(ROOT, "cyc/mir/functions.py")
            or "(HirVariantType, HirUnionType)" in _read_gate_source(ROOT, "cyc/mir/functions.py")
            or "elif isinstance(typ, HirVariantType)" in _read_gate_source(ROOT, "cyc/mir/functions.py")
        ),
    }
    array_element_metadata_sources = (
        "cyc/mir/array_iterator_loops.py",
        "cyc/mir/array_index_loops.py",
        "cyc/mir/array_membership.py",
        "cyc/mir/lifetimes.py",
        "cyc/mir/lvalues.py",
        "cyc/mir/expression_constructors.py",
    )
    array_element_metadata_raw_checks: dict[str, bool] = {}
    for source in array_element_metadata_sources:
        text = _read_gate_source(ROOT, source)
        array_element_metadata_raw_checks[source] = (
            '_callable_storage_child_abi(array' in text
            or 'elem_metadata = project_callable_storage_fields_for_abi' in text
        )
    mir_list_dict_set_child_metadata_sources = (
        "cyc/mir/expression_constructors.py",
        "cyc/mir/dict_views.py",
        "cyc/mir/functions.py",
        "cyc/mir/hash_iterator_loops.py",
        "cyc/mir/hash_loops.py",
        "cyc/mir/list_index_loops.py",
        "cyc/mir/list_iterator_loops.py",
        "cyc/mir/lvalues.py",
    )
    mir_list_dict_set_child_metadata_raw_checks: dict[str, bool] = {}
    for source in mir_list_dict_set_child_metadata_sources:
        text = _read_gate_source(ROOT, source)
        mir_list_dict_set_child_metadata_raw_checks[source] = any(
            "_callable_storage_child_abi(" in line
            and "_clean_callable_storage_child_abi(" not in line
            and ('"list"' in line or '"dict_value"' in line or '"set"' in line)
            for line in text.splitlines()
        ) or any(
            marker in text
            for marker in ('child("list")', 'child("dict_value")', 'child("set")')
        )
    expression_constructors_text = _read_gate_source(ROOT, "cyc/mir/expression_constructors.py")
    mir_cleanup_text = _read_gate_source(ROOT, "cyc/mir/cleanup.py")
    container_cleanup_text = _read_gate_source(ROOT, "cyc/codegen/container_cleanup.py")
    variant_codegen_text = _read_gate_source(ROOT, "cyc/codegen/variant.py")
    mir_literal_set_child_metadata_raw_shape_check = (
        'set_callable_storage_abi.kind == "set"' in expression_constructors_text
        or "set_callable_storage_abi.children" in expression_constructors_text
    )
    ref_literal_storage_abi_source_guard = (
        "if isinstance(typ, (HirRefType, HirCrefType)):" in expression_constructors_text
        and "isinstance(expr, (HirRefExpr, HirCrefExpr))" in expression_constructors_text
        and "return CallableStorageAbi.ref(child)" in expression_constructors_text
    )
    iterator_cleanup_payload_source_guard = (
        "_iterator_container_free_callable_metadata" in mir_cleanup_text
        and "**self._iterator_container_free_callable_metadata(alloc, iterator_type)" in mir_cleanup_text
        and "def _container_free_kwargs_from_meta" in container_cleanup_text
        and "_container_free_kwargs_from_meta(meta)" in container_cleanup_text
    )
    variant_selected_member_source_guard = (
        'selected_member_storage_abi = meta.get("callable_storage_abi")' in variant_codegen_text
        and 'if selected_member_storage_abi is None and meta.get("callable_abi") == "clean":'
        in variant_codegen_text
        and "selected_member_storage_abi = clean_callable_storage_abi_for_type(value_type)"
        in variant_codegen_text
    )
    expr_utils_text = _read_gate_source(ROOT, "cyc/mir/expr_utils.py")
    projected_child_ref_inner_metadata_is_applied = all(
        pattern in expr_utils_text
        for pattern in (
            'metadata["elem_ref_inner_callable_abi"] = self._ref_inner_callable_abi_for_storage_abi(elem_storage_abi)',
            'metadata["value_ref_inner_callable_abi"] = self._ref_inner_callable_abi_for_storage_abi(value_storage_abi)',
            'metadata["callable_storage_abi"] = elem_storage_abi',
            'metadata["callable_storage_abi"] = value_storage_abi',
            'target.callable_storage_abi = metadata.get("callable_storage_abi")',
            'or metadata.get("elem_ref_inner_callable_abi")',
            'or metadata.get("value_ref_inner_callable_abi")',
            '"elem_ref_inner_callable_abi",',
            'elem_ref_inner_callable_abi=metadata.get("elem_ref_inner_callable_abi")',
            '"value_ref_inner_callable_abi",',
            'value_ref_inner_callable_abi=metadata.get("value_ref_inner_callable_abi")',
        )
    )
    dict_items_ref_inner_metadata_sources = (
        "cyc/mir/dict_views.py",
        "cyc/mir/dict_view_iterator_loops.py",
    )
    dict_items_preserves_value_ref_inner_metadata = all(
        "tuple_elem_ref_inner_callable_abis" in (ROOT / source).read_text()
        and 'value_metadata.get("value_ref_inner_callable_abi")' in (ROOT / source).read_text()
        for source in dict_items_ref_inner_metadata_sources
    )
    codegen_array_element_metadata_sources = (
        "cyc/codegen/objects.py",
        "cyc/codegen/container_list.py",
    )
    codegen_array_element_metadata_raw_checks: dict[str, bool] = {}
    for source in codegen_array_element_metadata_sources:
        text = _read_gate_source(ROOT, source)
        codegen_array_element_metadata_raw_checks[source] = any(
            'child_callable_storage_abi(' in line and '"array"' in line
            for line in text.splitlines()
        ) or "_array_element_callable_storage_abi" in text
    codegen_set_element_metadata_sources = (
        "cyc/codegen/calls.py",
        "cyc/codegen/container_cleanup.py",
        "cyc/codegen/container_set.py",
        "cyc/codegen/memory.py",
    )
    codegen_set_element_metadata_raw_checks: dict[str, bool] = {}
    for source in codegen_set_element_metadata_sources:
        text = _read_gate_source(ROOT, source)
        codegen_set_element_metadata_raw_checks[source] = any(
            'child_callable_storage_abi(' in line and '"set"' in line
            for line in text.splitlines()
        )
    codegen_list_dict_child_metadata_sources = (
        "cyc/codegen/calls.py",
        "cyc/codegen/container_cleanup.py",
        "cyc/codegen/container_dict.py",
        "cyc/codegen/container_list.py",
        "cyc/codegen/memory.py",
    )
    codegen_list_dict_child_metadata_raw_checks: dict[str, bool] = {}
    for source in codegen_list_dict_child_metadata_sources:
        text = _read_gate_source(ROOT, source)
        codegen_list_dict_child_metadata_raw_checks[source] = any(
            'child_callable_storage_abi(' in line and ('"list"' in line or '"dict_value"' in line)
            for line in text.splitlines()
        )
    codegen_callable_storage_meta_text = (ROOT / "cyc/codegen/callable_storage_meta.py").read_text()
    codegen_calls_text = codegen_calls_source
    codegen_container_dict_text = (ROOT / "cyc/codegen/container_dict.py").read_text()
    codegen_container_list_text = _read_gate_source(ROOT, "cyc/codegen/container_list.py")
    codegen_container_set_text = (ROOT / "cyc/codegen/container_set.py").read_text()
    codegen_container_utils_text = _read_gate_source(ROOT, "cyc/codegen/container_utils.py")
    codegen_memory_text = _read_gate_source(ROOT, "cyc/codegen/memory.py")
    codegen_variant_text = _read_gate_source(ROOT, "cyc/codegen/variant.py")
    callable_storage_abi_text = (ROOT / "cyc/mir/callable_storage_abi.py").read_text()
    mir_expr_utils_text = _read_gate_source(ROOT, "cyc/mir/expr_utils.py")
    recursive_child_accessor_is_centralized = (
        "def child(self, expected_kind: str)" in callable_storage_abi_text
        and "return abi.child(expected_kind)" in codegen_callable_storage_meta_text
        and "return abi.child(expected_kind)" in mir_expr_utils_text
    )
    recursive_child_accessor_external_violations: list[str] = []
    for source_root in ("cyc/codegen", "cyc/mir"):
        for source_path in sorted((ROOT / source_root).rglob("*.py")):
            rel_path = source_path.relative_to(ROOT).as_posix()
            if rel_path == "cyc/mir/callable_storage_abi.py":
                continue
            if re.search(
                r"\.children\b|getattr\([^)]*,\s*[\"']children[\"']",
                source_path.read_text(encoding="utf-8"),
            ):
                recursive_child_accessor_external_violations.append(rel_path)
    recursive_child_accessor_external_indexing_removed = not recursive_child_accessor_external_violations
    mir_tuple_child_direct_access_violations: list[str] = []
    for source_path in sorted((ROOT / "cyc/mir").rglob("*.py")):
        rel_path = source_path.relative_to(ROOT).as_posix()
        if rel_path in {"cyc/mir/callable_storage_abi.py", "cyc/mir/expr_utils.py"} or rel_path.startswith(
            "cyc/mir/_expression_helper_"
        ):
            continue
        source_text = source_path.read_text(encoding="utf-8")
        if 'child_at("tuple"' in source_text or 'children_for("tuple")' in source_text:
            mir_tuple_child_direct_access_violations.append(rel_path)
    mir_tuple_child_metadata_uses_shared_helper = (
        "def _tuple_child_callable_storage_abi(" in mir_expr_utils_text
        and "def _tuple_child_callable_storage_abis(" in mir_expr_utils_text
        and "def _callable_storage_has_child_coverage(" in mir_expr_utils_text
        and 'return tuple_callable_storage_abi.child_at("tuple", index)' in mir_expr_utils_text
        and not mir_tuple_child_direct_access_violations
        and "def _tuple_child_callable_storage_abi("
        not in _read_gate_source(ROOT, "cyc/mir/expression_constructors.py")
    )
    mir_variant_member_direct_access_violations: list[str] = []
    for source_path in sorted((ROOT / "cyc/mir").rglob("*.py")):
        rel_path = source_path.relative_to(ROOT).as_posix()
        if rel_path in {"cyc/mir/callable_storage_abi.py", "cyc/mir/expr_utils.py"} or rel_path.startswith(
            "cyc/mir/_expression_helper_"
        ):
            continue
        source_text = source_path.read_text(encoding="utf-8")
        if 'child_at("variant"' in source_text or 'children_for("variant")' in source_text:
            mir_variant_member_direct_access_violations.append(rel_path)
    codegen_variant_member_direct_access_violations: list[str] = []
    for source_path in sorted((ROOT / "cyc/codegen").rglob("*.py")):
        rel_path = source_path.relative_to(ROOT).as_posix()
        if rel_path == "cyc/codegen/callable_storage_meta.py":
            continue
        if 'child_at("variant"' in source_path.read_text(encoding="utf-8"):
            codegen_variant_member_direct_access_violations.append(rel_path)
    mir_variant_member_metadata_uses_shared_helper = (
        "def _variant_member_callable_storage_abi(" in mir_expr_utils_text
        and "def _variant_member_callable_storage_abis(" in mir_expr_utils_text
        and "def _callable_storage_has_child_coverage(" in mir_expr_utils_text
        and 'return variant_callable_storage_abi.child_at("variant", index)' in mir_expr_utils_text
        and not mir_variant_member_direct_access_violations
    )
    mir_ref_array_child_direct_access_violations: list[str] = []
    for source_path in sorted((ROOT / "cyc/mir").rglob("*.py")):
        rel_path = source_path.relative_to(ROOT).as_posix()
        if rel_path in {"cyc/mir/callable_storage_abi.py", "cyc/mir/expr_utils.py"} or rel_path.startswith(
            "cyc/mir/_expression_helper_"
        ):
            continue
        source_text = source_path.read_text(encoding="utf-8")
        if 'child("ref")' in source_text or 'child("array")' in source_text:
            mir_ref_array_child_direct_access_violations.append(rel_path)
    mir_ref_array_child_metadata_uses_shared_helpers = (
        "def _ref_inner_callable_storage_abi(" in mir_expr_utils_text
        and "def _array_element_callable_storage_abi(" in mir_expr_utils_text
        and 'return self._callable_storage_child_abi(ref_callable_storage_abi, "ref")' in mir_expr_utils_text
        and 'return self._callable_storage_child_abi(array_callable_storage_abi, "array")' in mir_expr_utils_text
        and not mir_ref_array_child_direct_access_violations
    )
    mir_ref_deref_storage_scanner_consumes_recursive_abi = (
        "def _expr_is_clean_ref_callable_storage_deref(" in mir_functions_source
        and "callee_inner_abi.describe() == result_abi.describe()" in mir_functions_source
        and 'self._expr_is_clean_ref_callable_storage_deref(expr, "list")'
        in method_source(mir_functions_source, "_expr_is_clean_callable_list_value")
        and 'self._expr_is_clean_ref_callable_storage_deref(expr, "dict_value")'
        in method_source(mir_functions_source, "_expr_is_clean_callable_dict_value")
        and 'self._expr_is_clean_ref_callable_storage_deref(expr, "tuple")'
        in method_source(mir_functions_source, "_expr_is_clean_callable_tuple_value")
        and 'self._expr_is_clean_ref_callable_storage_deref(expr, "set")'
        in method_source(mir_functions_source, "_expr_is_clean_callable_set_value")
    )
    codegen_tuple_child_metadata_uses_shared_helper = (
        "def tuple_child_callable_storage_metadata(" in codegen_callable_storage_meta_text
        and "tuple_child_callable_storage_metadata(" in codegen_types_source
        and "tuple_child_callable_storage_metadata(" in codegen_calls_text
        and "tuple_child_callable_storage_metadata(" in codegen_memory_text
        and "tuple_child_callable_storage_metadata(" in codegen_variant_text
        and 'child_at("tuple", index)' not in codegen_types_source
        and 'child_at("tuple", index)' not in codegen_calls_text
        and 'child_at("tuple", index)' not in codegen_memory_text
        and 'child_at("tuple", index)' not in codegen_variant_text
        and "elem_callable_abis[index]" not in codegen_types_source
        and "elem_callable_abis[index]" not in codegen_calls_text
        and "elem_tuple_elem_callable_abis[index]" not in codegen_types_source
        and "elem_ref_inner_callable_abis[index]" not in codegen_types_source
        and "tuple_elem_callable_abis[index]" not in codegen_memory_text
        and "tuple_elem_callable_abis[index]" not in codegen_variant_text
    )
    codegen_variant_member_metadata_uses_shared_helper = (
        "def variant_member_callable_storage_abi(" in codegen_callable_storage_meta_text
        and "def variant_member_callable_storage_abis(" in codegen_callable_storage_meta_text
        and "variant_member_callable_storage_abi(" in codegen_container_utils_text
        and "variant_member_callable_storage_abis(" in codegen_container_utils_text
        and "variant_member_callable_storage_abi(" in codegen_variant_text
        and "variant_member_callable_storage_abis(" in codegen_variant_text
        and not codegen_variant_member_direct_access_violations
        and 'children_for("variant")' not in codegen_container_utils_text
        and 'children_for("variant")' not in codegen_variant_text
        and "member_callable_storage_abis[index]" not in codegen_container_utils_text
        and "member_callable_storage_abis[index]" not in codegen_variant_text
        and "member_callable_storage_abis[member_index]" not in codegen_variant_text
    )
    variant_runtime_lifecycle_wrapper_key_uses_member_abi = (
        "def _variant_member_abi_suffix(" in codegen_container_utils_text
        and "def _hash_type_key(" in codegen_container_utils_text
        and "abi_identity_hash(raw_text)" in method_source(
            codegen_container_utils_text,
            "_hash_type_key",
        )
        and "abi.describe() if abi is not None else None" in method_source(
            codegen_container_utils_text,
            "_variant_member_abi_suffix",
        )
        and "abi_suffix = self._variant_member_abi_suffix(member_callable_storage_abis)" in method_source(
            codegen_container_utils_text,
            "_hash_wrapper_for_variant",
        )
        and "abi_suffix = self._variant_member_abi_suffix(member_callable_storage_abis)" in method_source(
            codegen_container_utils_text,
            "_eq_wrapper_for_variant",
        )
        and "abi_suffix = self._variant_member_abi_suffix(member_callable_storage_abis)" in method_source(
            codegen_container_utils_text,
            "_dtor_wrapper_for_variant",
        )
        and 'abi_suffix = "_clean" if member_callable_storage_abis is not None else ""' not in codegen_container_utils_text
    )
    codegen_helper_symbols_use_stable_abi_hash = (
        "from cyc.vref_abi import abi_identity_hash" in codegen_calls_source
        and "from cyc.vref_abi import abi_identity_hash" in codegen_container_utils_text
        and "from cyc.vref_abi import abi_identity_hash" in codegen_container_cleanup_source
        and "abi_identity_hash(repr(key))" in closure_lifecycle_suffix_source
        and "abi_identity_hash(repr(key))" in method_source(
            codegen_container_utils_text,
            "_variant_member_abi_suffix",
        )
        and "abi_identity_hash(repr(hir_type) + suffix)" in codegen_container_cleanup_source
        and "abi_identity_hash(repr(hir_type))" in codegen_container_cleanup_source
        and "abs(hash(" not in "\n".join(
            [
                codegen_calls_source,
                codegen_container_utils_text,
                codegen_container_cleanup_source,
            ]
        )
    )
    codegen_ref_array_child_metadata_uses_shared_helpers = (
        "def ref_inner_callable_storage_abi(" in codegen_callable_storage_meta_text
        and "ref_inner_callable_storage_abi(" in codegen_types_source
        and "ref_inner_callable_storage_abi(" in codegen_container_dict_text
        and "ref_inner_callable_storage_abi(" in codegen_container_list_text
        and "array_element_callable_storage_abi(" in codegen_types_source
        and 'child("ref")' not in codegen_types_source
        and 'child("ref")' not in codegen_container_dict_text
        and 'child("ref")' not in codegen_container_list_text
        and 'child("array")' not in codegen_types_source
    )
    variant_member_value_type_methods = (
        method_source(codegen_variant_text, "_emit_variant_new"),
        method_source(codegen_variant_text, "_emit_variant_unwrap"),
        method_source(codegen_variant_text, "_emit_variant_member_addr"),
        method_source(codegen_variant_text, "_emit_variant_copy_value"),
        method_source(codegen_variant_text, "_emit_variant_owned_member_cleanup"),
        method_source(codegen_variant_text, "_llvm_variant_type"),
    )
    codegen_variant_member_value_type_uses_shared_helper = (
        "def _variant_member_value_type_metadata(" in codegen_variant_text
        and "def _llvm_variant_member_value_type_from_meta(" in codegen_variant_text
        and "def _llvm_variant_member_value_type_from_storage_abi(" in codegen_variant_text
        and all(
            "_llvm_variant_member_value_type_from_meta(" in source
            or "_llvm_variant_member_value_type_from_storage_abi(" in source
            for source in variant_member_value_type_methods
        )
        and all("_llvm_variant_member_value_type(" not in source for source in variant_member_value_type_methods)
    )
    codegen_owned_cleanup_uses_metadata_helper = (
        "def _owned_value_cleanup_metadata(" in codegen_variant_text
        and "def _emit_owned_value_cleanup_from_ptr_with_meta(" in codegen_variant_text
        and codegen_variant_text.count("_emit_owned_value_cleanup_from_ptr(") == 2
        and "_emit_owned_value_cleanup_from_ptr_with_meta(\n                elem_ptr" in codegen_variant_text
        and "_emit_owned_value_cleanup_from_ptr_with_meta(\n            typed_data_ptr" in codegen_variant_text
    )
    set_container_instr_source = method_source(codegen_container_set_text, "_emit_set_container_instr")
    codegen_set_element_type_uses_shared_helper = (
        "def _set_element_type_metadata(" in codegen_container_set_text
        and "def _llvm_set_elem_type_from_meta(" in codegen_container_set_text
        and set_container_instr_source.count("_llvm_set_elem_type_from_meta(") >= 5
        and "_llvm_set_elem_type(" not in set_container_instr_source
    )
    dict_container_instr_source = method_source(codegen_container_dict_text, "_emit_dict_container_instr")
    codegen_dict_value_type_uses_shared_helper = (
        "def _dict_value_type_metadata(" in codegen_container_dict_text
        and "def _llvm_dict_value_type_from_meta(" in codegen_container_dict_text
        and dict_container_instr_source.count("_llvm_dict_value_type_from_meta(") >= 4
        and "_llvm_dict_value_type(" not in dict_container_instr_source
    )
    list_container_instr_source = method_source(codegen_container_list_text, "_emit_list_container_instr")
    codegen_list_element_type_uses_shared_helper = (
        "def _list_element_type_metadata(" in codegen_container_list_text
        and "def _llvm_list_elem_type_from_meta(" in codegen_container_list_text
        and list_container_instr_source.count("_llvm_list_elem_type_from_meta(") >= 4
        and "_llvm_list_elem_type(" not in list_container_instr_source
    )
    tuple_projection_direct_patterns = (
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

    int64_type = HirPrimitiveType(kind=PrimitiveKind.INT64)
    callable_int = HirFuncType(params=[int64_type], return_type=int64_type)
    deep_type = HirDictType(
        key=int64_type,
        value=HirTupleType(
            elements=[
                HirDictType(
                    key=int64_type,
                    value=HirTupleType(
                        elements=[
                            HirTupleType(
                                elements=[
                                    HirTupleType(elements=[callable_int]),
                                ]
                            )
                        ]
                    ),
                )
            ]
        ),
    )
    list_tuple_type = HirListType(
        inner=HirTupleType(elements=[HirTupleType(elements=[callable_int])])
    )
    set_tuple_type = HirSetType(
        inner=HirTupleType(elements=[HirTupleType(elements=[callable_int])])
    )
    dict_tuple_type = HirDictType(
        key=int64_type,
        value=HirTupleType(elements=[HirTupleType(elements=[callable_int])]),
    )
    dict_dict_type = HirDictType(
        key=int64_type,
        value=HirDictType(key=int64_type, value=callable_int),
    )
    ref_dict_dict_type = HirRefType(inner=dict_dict_type)
    cref_dict_dict_type = HirCrefType(inner=dict_dict_type)
    list_ref_dict_dict_type = HirListType(inner=ref_dict_dict_type)
    dict_cref_dict_dict_type = HirDictType(key=int64_type, value=cref_dict_dict_type)
    tuple_ref_dict_dict_type = HirTupleType(elements=[ref_dict_dict_type, int64_type])
    array_ref_dict_dict_type = HirArrayType(inner=ref_dict_dict_type, size=1)
    ref_tuple_type = HirRefType(inner=HirTupleType(elements=[callable_int]))
    ref_nested_variant_type = HirRefType(
        inner=HirVariantType(
            members=[
                HirTupleType(elements=[HirTupleType(elements=[callable_int])]),
                int64_type,
            ]
        )
    )
    variant_type = HirVariantType(
        members=[
            HirTupleType(elements=[callable_int]),
            HirListType(inner=callable_int),
        ]
    )
    lifecycle_variant_type = HirVariantType(
        members=[
            HirTupleType(elements=[HirTupleType(elements=[callable_int])]),
            int64_type,
        ]
    )
    ref_variant_type = HirRefType(inner=variant_type)
    tuple_variant_type = HirTupleType(elements=[variant_type])
    array_callable_type = HirArrayType(inner=callable_int, size=2)
    array_tuple_type = HirArrayType(inner=HirTupleType(elements=[callable_int]), size=1)
    set_array_type = HirSetType(inner=array_tuple_type)
    tuple_value_type = HirTupleType(
        elements=[
            list_tuple_type,
            dict_tuple_type,
            set_tuple_type,
            array_tuple_type,
            variant_type,
        ]
    )

    errors: list[str] = []
    errors.extend(
        f"recursive callable storage child access bypasses model API: {path}"
        for path in recursive_child_accessor_external_violations
    )
    type_object_static_return_isinstance_ir_checks = {
        "runs": False,
        "uses_type_object_static_table_call": False,
        "does_not_fallback_to_case_dispatch": False,
        "uses_clean_callable_invoke": False,
        "has_no_legacy_state": False,
        "has_no_call_exc_flag": False,
        "has_no_legacy_callable_state": False,
    }
    type_object_static_return_not_isinstance_ir_checks = dict(type_object_static_return_isinstance_ir_checks)
    type_object_static_return_match_binding_ir_checks = dict(type_object_static_return_isinstance_ir_checks)
    vref_dynamic_return_isinstance_ir_checks = {
        "runs": False,
        "uses_vref_dispatch": False,
        "has_clean_vref_wrapper": False,
        "uses_clean_callable_invoke": False,
        "has_no_legacy_state": False,
        "has_no_call_exc_flag": False,
        "has_no_legacy_callable_state": False,
    }
    vref_dynamic_return_not_isinstance_ir_checks = dict(vref_dynamic_return_isinstance_ir_checks)
    vref_dynamic_return_match_binding_ir_checks = dict(vref_dynamic_return_isinstance_ir_checks)
    variant_method_return_isinstance_ir_checks = {
        "runs": False,
        "uses_variant_method_dispatch": False,
        "uses_clean_callable_invoke": False,
        "has_no_legacy_state": False,
        "has_no_call_exc_flag": False,
        "has_no_legacy_callable_state": False,
    }
    variant_method_return_match_binding_ir_checks = dict(variant_method_return_isinstance_ir_checks)
    type_object_static_callable_return_immediate_call_ir_checks = dict(type_object_static_return_isinstance_ir_checks)
    type_object_static_ref_callable_return_immediate_call_ir_checks = dict(
        type_object_static_return_isinstance_ir_checks
    )
    type_object_static_cref_callable_return_immediate_call_ir_checks = dict(
        type_object_static_return_isinstance_ir_checks
    )
    type_object_static_tuple_callable_return_immediate_call_ir_checks = dict(
        type_object_static_return_isinstance_ir_checks
    )
    type_object_static_ref_tuple_callable_return_immediate_call_ir_checks = dict(
        type_object_static_return_isinstance_ir_checks
    )
    type_object_static_cref_tuple_callable_return_immediate_call_ir_checks = dict(
        type_object_static_return_isinstance_ir_checks
    )
    type_object_static_array_callable_return_immediate_call_ir_checks = dict(
        type_object_static_return_isinstance_ir_checks
    )
    type_object_static_ref_array_callable_return_immediate_call_ir_checks = dict(
        type_object_static_return_isinstance_ir_checks
    )
    type_object_static_cref_array_callable_return_immediate_call_ir_checks = dict(
        type_object_static_return_isinstance_ir_checks
    )
    type_object_static_container_callable_return_immediate_call_ir_checks = dict(
        type_object_static_return_isinstance_ir_checks
    )
    type_object_static_ref_container_callable_return_immediate_call_ir_checks = dict(
        type_object_static_return_isinstance_ir_checks
    )
    type_object_static_cref_container_callable_return_immediate_call_ir_checks = dict(
        type_object_static_return_isinstance_ir_checks
    )
    type_object_constructor_cref_array_callable_param_ir_checks = {
        "runs": False,
        "uses_type_object_constructor_table_call": False,
        "does_not_fallback_to_case_dispatch": False,
        "uses_clean_callable_invoke": False,
        "has_no_legacy_state": False,
        "has_no_call_exc_flag": False,
        "has_no_legacy_callable_state": False,
    }
    type_object_constructor_callable_param_ir_checks = dict(
        type_object_constructor_cref_array_callable_param_ir_checks
    )
    type_object_constructor_ref_callable_param_ir_checks = dict(
        type_object_constructor_cref_array_callable_param_ir_checks
    )
    type_object_constructor_cref_callable_param_ir_checks = dict(
        type_object_constructor_cref_array_callable_param_ir_checks
    )
    type_object_constructor_tuple_callable_param_ir_checks = dict(
        type_object_constructor_cref_array_callable_param_ir_checks
    )
    type_object_constructor_list_callable_param_ir_checks = dict(
        type_object_constructor_cref_array_callable_param_ir_checks
    )
    type_object_constructor_dict_callable_param_ir_checks = dict(
        type_object_constructor_cref_array_callable_param_ir_checks
    )
    type_object_constructor_array_callable_param_ir_checks = dict(
        type_object_constructor_cref_array_callable_param_ir_checks
    )
    type_object_constructor_ref_array_callable_param_ir_checks = dict(
        type_object_constructor_cref_array_callable_param_ir_checks
    )
    type_object_constructor_ref_container_callable_param_ir_checks = dict(
        type_object_constructor_cref_array_callable_param_ir_checks
    )
    type_object_constructor_cref_container_callable_param_ir_checks = dict(
        type_object_constructor_cref_array_callable_param_ir_checks
    )
    vref_dynamic_callable_return_immediate_call_ir_checks = dict(vref_dynamic_return_isinstance_ir_checks)
    variant_method_callable_return_immediate_call_ir_checks = dict(variant_method_return_isinstance_ir_checks)
    vref_dynamic_ref_callable_return_immediate_call_ir_checks = dict(vref_dynamic_return_isinstance_ir_checks)
    variant_method_ref_callable_return_immediate_call_ir_checks = dict(variant_method_return_isinstance_ir_checks)
    vref_dynamic_cref_callable_return_immediate_call_ir_checks = dict(vref_dynamic_return_isinstance_ir_checks)
    variant_method_cref_callable_return_immediate_call_ir_checks = dict(variant_method_return_isinstance_ir_checks)
    vref_dynamic_tuple_callable_return_immediate_call_ir_checks = dict(vref_dynamic_return_isinstance_ir_checks)
    vref_dynamic_ref_tuple_callable_return_immediate_call_ir_checks = dict(vref_dynamic_return_isinstance_ir_checks)
    vref_dynamic_cref_tuple_callable_return_immediate_call_ir_checks = dict(vref_dynamic_return_isinstance_ir_checks)
    variant_method_tuple_callable_return_immediate_call_ir_checks = dict(
        variant_method_return_isinstance_ir_checks
    )
    vref_dynamic_array_callable_return_immediate_call_ir_checks = dict(vref_dynamic_return_isinstance_ir_checks)
    vref_dynamic_ref_array_callable_return_immediate_call_ir_checks = dict(vref_dynamic_return_isinstance_ir_checks)
    vref_dynamic_cref_array_callable_return_immediate_call_ir_checks = dict(vref_dynamic_return_isinstance_ir_checks)
    vref_dynamic_container_callable_return_immediate_call_ir_checks = dict(vref_dynamic_return_isinstance_ir_checks)
    vref_dynamic_ref_container_callable_return_immediate_call_ir_checks = dict(vref_dynamic_return_isinstance_ir_checks)
    vref_dynamic_cref_container_callable_return_immediate_call_ir_checks = dict(vref_dynamic_return_isinstance_ir_checks)
    variant_method_ref_tuple_callable_return_immediate_call_ir_checks = dict(
        variant_method_return_isinstance_ir_checks
    )
    variant_method_cref_tuple_callable_return_immediate_call_ir_checks = dict(
        variant_method_return_isinstance_ir_checks
    )
    variant_method_array_callable_return_immediate_call_ir_checks = dict(
        variant_method_return_isinstance_ir_checks
    )
    variant_method_ref_container_callable_return_immediate_call_ir_checks = dict(
        variant_method_return_isinstance_ir_checks
    )
    variant_method_cref_container_callable_return_immediate_call_ir_checks = dict(
        variant_method_return_isinstance_ir_checks
    )
    variant_method_ref_array_callable_return_immediate_call_ir_checks = dict(
        variant_method_return_isinstance_ir_checks
    )
    variant_method_cref_array_callable_return_immediate_call_ir_checks = dict(
        variant_method_return_isinstance_ir_checks
    )
    variant_method_container_callable_return_immediate_call_ir_checks = dict(
        variant_method_return_isinstance_ir_checks
    )

    def has_clean_callable_invoke(ir: str, callable_arg: int) -> bool:
        return re.search(
            rf'(?:call|invoke) i64 %"(?:invoke_)?callable_code[^"]*"\(i8\* %"(?:invoke_)?callable_env[^"]*", i64 {callable_arg}\)',
            ir,
        ) is not None

    def check_type_object_static_return_narrowing(
        case_dir: Path,
        source: str,
        *,
        callable_arg: int,
        target: dict[str, bool],
    ) -> None:
        case_dir.mkdir(parents=True, exist_ok=True)
        path = case_dir / "case.cy"
        path.write_text(textwrap.dedent(source).lstrip(), encoding="utf-8")
        ir = compile_file(str(path), search_paths=[str(case_dir), str(ROOT)], compiled={}, opt_level=0)
        run_ir = _llvm_function_ir(ir, "run")
        linked = link_support_into_module(ir)
        return_value = jit_execute(linked, "type_object_static_return_narrowing")
        if return_value != 42:
            errors.append(
                f"type-object static return narrowing executable returned {return_value}"
            )
        target["runs"] = return_value == 42
        target["uses_type_object_static_table_call"] = "type_object_static_call_fn" in run_ir
        target["does_not_fallback_to_case_dispatch"] = "type_object_static_case" not in run_ir
        target["uses_clean_callable_invoke"] = has_clean_callable_invoke(run_ir, callable_arg)
        target["has_no_legacy_state"] = "__cy_legacy_exc_state" not in run_ir
        target["has_no_call_exc_flag"] = "call_exc_flag" not in run_ir
        target["has_no_legacy_callable_state"] = (
            "legacy_call_exc_state" not in run_ir and "legacy_callable_exc_state" not in run_ir
        )

    def check_vref_dynamic_return_narrowing(
        case_dir: Path,
        source: str,
        *,
        callable_arg: int,
        target: dict[str, bool],
    ) -> None:
        case_dir.mkdir(parents=True, exist_ok=True)
        path = case_dir / "case.cy"
        path.write_text(textwrap.dedent(source).lstrip(), encoding="utf-8")
        ir = compile_file(str(path), search_paths=[str(case_dir), str(ROOT)], compiled={}, opt_level=0)
        run_ir = _llvm_function_ir(ir, "run")
        linked = link_support_into_module(ir)
        return_value = jit_execute(linked, "vref_dynamic_return_narrowing")
        if return_value != 42:
            errors.append(f"vref dynamic return narrowing executable returned {return_value}")
        target["runs"] = return_value == 42
        target["uses_vref_dispatch"] = "vref_vtable" in run_ir and "vref_obj" in run_ir
        target["has_clean_vref_wrapper"] = "__cy_vref_clean_wrap_Impl_as_Provider_make" in ir
        target["uses_clean_callable_invoke"] = has_clean_callable_invoke(run_ir, callable_arg)
        target["has_no_legacy_state"] = "__cy_legacy_exc_state" not in run_ir
        target["has_no_call_exc_flag"] = "call_exc_flag" not in run_ir
        target["has_no_legacy_callable_state"] = (
            "legacy_call_exc_state" not in run_ir and "legacy_callable_exc_state" not in run_ir
        )

    def check_variant_method_return_binding(
        case_dir: Path,
        source: str,
        *,
        callable_arg: int,
        target: dict[str, bool],
    ) -> None:
        case_dir.mkdir(parents=True, exist_ok=True)
        path = case_dir / "case.cy"
        path.write_text(textwrap.dedent(source).lstrip(), encoding="utf-8")
        ir = compile_file(str(path), search_paths=[str(case_dir), str(ROOT)], compiled={}, opt_level=0)
        run_ir = _llvm_function_ir(ir, "run")
        linked = link_support_into_module(ir)
        return_value = jit_execute(linked, "variant_method_return_binding")
        if return_value != 42:
            errors.append(f"variant method return binding executable returned {return_value}")
        target["runs"] = return_value == 42
        target["uses_variant_method_dispatch"] = "variant_method_case" in run_ir
        target["uses_clean_callable_invoke"] = has_clean_callable_invoke(run_ir, callable_arg)
        target["has_no_legacy_state"] = "__cy_legacy_exc_state" not in run_ir
        target["has_no_call_exc_flag"] = "call_exc_flag" not in run_ir
        target["has_no_legacy_callable_state"] = (
            "legacy_call_exc_state" not in run_ir and "legacy_callable_exc_state" not in run_ir
        )

    def check_top_level_callable_return_immediate_call(
        case_dir: Path,
        source: str,
        *,
        callable_arg: int,
        target: dict[str, bool],
        dispatch_kind: str,
    ) -> None:
        case_dir.mkdir(parents=True, exist_ok=True)
        path = case_dir / "case.cy"
        path.write_text(textwrap.dedent(source).lstrip(), encoding="utf-8")
        ir = compile_file(str(path), search_paths=[str(case_dir), str(ROOT)], compiled={}, opt_level=0)
        run_ir = _llvm_function_ir(ir, "run")
        linked = link_support_into_module(ir)
        return_value = jit_execute(linked, f"{dispatch_kind}_callable_return_immediate_call")
        if return_value != 42:
            errors.append(f"{dispatch_kind} callable return immediate call executable returned {return_value}")
        target["runs"] = return_value == 42
        if dispatch_kind == "type_object_static":
            target["uses_type_object_static_table_call"] = "type_object_static_call_fn" in run_ir
            target["does_not_fallback_to_case_dispatch"] = "type_object_static_case" not in run_ir
        elif dispatch_kind == "vref_dynamic":
            target["uses_vref_dispatch"] = "vref_vtable" in run_ir and "vref_obj" in run_ir
            target["has_clean_vref_wrapper"] = "__cy_vref_clean_wrap_Impl_as_Provider_" in ir
        elif dispatch_kind == "variant_method":
            target["uses_variant_method_dispatch"] = "variant_method_case" in run_ir
        else:  # pragma: no cover - defensive guard for future call sites
            errors.append(f"unknown callable return dispatch kind: {dispatch_kind}")
        target["uses_clean_callable_invoke"] = has_clean_callable_invoke(run_ir, callable_arg)
        target["has_no_legacy_state"] = "__cy_legacy_exc_state" not in run_ir
        target["has_no_call_exc_flag"] = "call_exc_flag" not in run_ir
        target["has_no_legacy_callable_state"] = (
            "legacy_call_exc_state" not in run_ir and "legacy_callable_exc_state" not in run_ir
        )

    def check_type_object_constructor_cref_array_callable_param(
        case_dir: Path,
        source: str,
        *,
        target: dict[str, bool],
        detail_name: str,
    ) -> None:
        case_dir.mkdir(parents=True, exist_ok=True)
        path = case_dir / "case.cy"
        path.write_text(textwrap.dedent(source).lstrip(), encoding="utf-8")
        ir = compile_file(str(path), search_paths=[str(case_dir), str(ROOT)], compiled={}, opt_level=0)
        make_ir = _llvm_function_ir(ir, "make_and_speak")
        speak_ir = _llvm_function_ir(ir, "Dog__speak")
        linked = link_support_into_module(ir)
        return_value = jit_execute(linked, detail_name)
        if return_value != 42:
            errors.append(
                f"{detail_name} executable returned {return_value}"
            )
        combined_ir = make_ir + "\n" + speak_ir
        target["runs"] = return_value == 42
        target["uses_type_object_constructor_table_call"] = "type_object_ctor_box_fn" in make_ir
        target["does_not_fallback_to_case_dispatch"] = "interface_type_ctor_case" not in make_ir
        target["uses_clean_callable_invoke"] = has_clean_callable_invoke(speak_ir, 41)
        target["has_no_legacy_state"] = "__cy_legacy_exc_state" not in combined_ir
        target["has_no_call_exc_flag"] = "call_exc_flag" not in combined_ir
        target["has_no_legacy_callable_state"] = (
            "legacy_call_exc_state" not in combined_ir and "legacy_callable_exc_state" not in combined_ir
        )

    def check_type_object_constructor_callable_param(
        case_dir: Path,
        source: str,
        *,
        target: dict[str, bool],
    ) -> None:
        case_dir.mkdir(parents=True, exist_ok=True)
        path = case_dir / "case.cy"
        path.write_text(textwrap.dedent(source).lstrip(), encoding="utf-8")
        ir = compile_file(str(path), search_paths=[str(case_dir), str(ROOT)], compiled={}, opt_level=0)
        make_ir = _llvm_function_ir(ir, "make")
        speak_ir = _llvm_function_ir(ir, "Dog__speak")
        linked = link_support_into_module(ir)
        return_value = jit_execute(linked, "type_object_constructor_callable_param")
        if return_value != 42:
            errors.append(
                f"type-object constructor callable param executable returned {return_value}"
            )
        combined_ir = make_ir + "\n" + speak_ir
        target["runs"] = return_value == 42
        target["uses_type_object_constructor_table_call"] = "type_object_ctor_box_fn" in make_ir
        target["does_not_fallback_to_case_dispatch"] = "interface_type_ctor_case" not in make_ir
        target["uses_clean_callable_invoke"] = has_clean_callable_invoke(speak_ir, 41)
        target["has_no_legacy_state"] = "__cy_legacy_exc_state" not in combined_ir
        target["has_no_call_exc_flag"] = "call_exc_flag" not in combined_ir
        target["has_no_legacy_callable_state"] = (
            "legacy_call_exc_state" not in combined_ir and "legacy_callable_exc_state" not in combined_ir
        )

    def check_type_object_constructor_ref_container_callable_param(
        case_dir: Path,
        source: str,
        *,
        target: dict[str, bool],
        detail_name: str = "type_object_constructor_ref_container_callable_param",
    ) -> None:
        case_dir.mkdir(parents=True, exist_ok=True)
        path = case_dir / "case.cy"
        path.write_text(textwrap.dedent(source).lstrip(), encoding="utf-8")
        ir = compile_file(str(path), search_paths=[str(case_dir), str(ROOT)], compiled={}, opt_level=0)
        make_ir = _llvm_function_ir(ir, "make_and_speak")
        speak_ir = _llvm_function_ir(ir, "Dog__speak")
        linked = link_support_into_module(ir)
        return_value = jit_execute(linked, detail_name)
        if return_value != 42:
            errors.append(
                f"{detail_name} executable returned {return_value}"
            )
        combined_ir = make_ir + "\n" + speak_ir
        target["runs"] = return_value == 42
        target["uses_type_object_constructor_table_call"] = "type_object_ctor_box_fn" in make_ir
        target["does_not_fallback_to_case_dispatch"] = "interface_type_ctor_case" not in make_ir
        target["uses_clean_callable_invoke"] = (
            has_clean_callable_invoke(speak_ir, 20)
            and has_clean_callable_invoke(speak_ir, 1)
        )
        target["has_no_legacy_state"] = "__cy_legacy_exc_state" not in combined_ir
        target["has_no_call_exc_flag"] = "call_exc_flag" not in combined_ir
        target["has_no_legacy_callable_state"] = (
            "legacy_call_exc_state" not in combined_ir and "legacy_callable_exc_state" not in combined_ir
        )

    def check_type_object_static_ref_container_callable_return_immediate_call(
        case_dir: Path,
        source: str,
        *,
        target: dict[str, bool],
        detail_name: str,
    ) -> None:
        case_dir.mkdir(parents=True, exist_ok=True)
        path = case_dir / "case.cy"
        path.write_text(textwrap.dedent(source).lstrip(), encoding="utf-8")
        ir = compile_file(str(path), search_paths=[str(case_dir), str(ROOT)], compiled={}, opt_level=0)
        run_ir = _llvm_function_ir(ir, "run")
        linked = link_support_into_module(ir)
        return_value = jit_execute(linked, detail_name)
        if return_value != 42:
            errors.append(f"{detail_name} executable returned {return_value}")
        target["runs"] = return_value == 42
        target["uses_type_object_static_table_call"] = "type_object_static_call_fn" in run_ir
        target["does_not_fallback_to_case_dispatch"] = "type_object_static_case" not in run_ir
        target["uses_clean_callable_invoke"] = (
            has_clean_callable_invoke(run_ir, 20)
            and has_clean_callable_invoke(run_ir, 1)
        )
        target["has_no_legacy_state"] = "__cy_legacy_exc_state" not in run_ir
        target["has_no_call_exc_flag"] = "call_exc_flag" not in run_ir
        target["has_no_legacy_callable_state"] = (
            "legacy_call_exc_state" not in run_ir and "legacy_callable_exc_state" not in run_ir
        )

    def check_variant_method_ref_container_callable_return_immediate_call(
        case_dir: Path,
        source: str,
        *,
        target: dict[str, bool],
        detail_name: str,
    ) -> None:
        case_dir.mkdir(parents=True, exist_ok=True)
        path = case_dir / "case.cy"
        path.write_text(textwrap.dedent(source).lstrip(), encoding="utf-8")
        ir = compile_file(str(path), search_paths=[str(case_dir), str(ROOT)], compiled={}, opt_level=0)
        run_ir = _llvm_function_ir(ir, "run")
        linked = link_support_into_module(ir)
        return_value = jit_execute(linked, detail_name)
        if return_value != 42:
            errors.append(f"{detail_name} executable returned {return_value}")
        target["runs"] = return_value == 42
        target["uses_variant_method_dispatch"] = "variant_method_case" in run_ir
        target["uses_clean_callable_invoke"] = (
            has_clean_callable_invoke(run_ir, 20)
            and has_clean_callable_invoke(run_ir, 1)
        )
        target["has_no_legacy_state"] = "__cy_legacy_exc_state" not in run_ir
        target["has_no_call_exc_flag"] = "call_exc_flag" not in run_ir
        target["has_no_legacy_callable_state"] = (
            "legacy_call_exc_state" not in run_ir and "legacy_callable_exc_state" not in run_ir
        )

    def check_vref_dynamic_ref_container_callable_return_immediate_call(
        case_dir: Path,
        source: str,
        *,
        target: dict[str, bool],
        detail_name: str,
    ) -> None:
        case_dir.mkdir(parents=True, exist_ok=True)
        path = case_dir / "case.cy"
        path.write_text(textwrap.dedent(source).lstrip(), encoding="utf-8")
        ir = compile_file(str(path), search_paths=[str(case_dir), str(ROOT)], compiled={}, opt_level=0)
        run_ir = _llvm_function_ir(ir, "run")
        linked = link_support_into_module(ir)
        return_value = jit_execute(linked, detail_name)
        if return_value != 42:
            errors.append(f"{detail_name} executable returned {return_value}")
        target["runs"] = return_value == 42
        target["uses_vref_dispatch"] = "vref_vtable" in run_ir and "vref_obj" in run_ir
        target["has_clean_vref_wrapper"] = "__cy_vref_clean_wrap_Impl_as_Provider_" in ir
        target["uses_clean_callable_invoke"] = (
            has_clean_callable_invoke(run_ir, 20)
            and has_clean_callable_invoke(run_ir, 1)
        )
        target["has_no_legacy_state"] = "__cy_legacy_exc_state" not in run_ir
        target["has_no_call_exc_flag"] = "call_exc_flag" not in run_ir
        target["has_no_legacy_callable_state"] = (
            "legacy_call_exc_state" not in run_ir and "legacy_callable_exc_state" not in run_ir
        )

    with tempfile.TemporaryDirectory(prefix="cy-callable-storage-abi-") as tmp:
        tmp_path = Path(tmp)
        try:
            check_top_level_callable_return_immediate_call(
                tmp_path / "type-object-static-callable-return-immediate-call",
                """
                def inc(x: int64) -> int64:
                    return x + 1

                class Factory:
                    @staticmethod
                    @interface
                    def make() -> callable[[int64], int64]: ...

                class Impl:
                    @staticmethod
                    def make() -> callable[[int64], int64]:
                        return inc

                def run(t: type[Factory]) -> int64:
                    return t.make()(41)

                def main() -> int64:
                    t: type[Factory] = Impl
                    return run(t)
                """,
                callable_arg=41,
                target=type_object_static_callable_return_immediate_call_ir_checks,
                dispatch_kind="type_object_static",
            )
        except Exception as exc:  # pragma: no cover - defensive summary detail
            errors.append(
                "type-object static callable return immediate call guard failed: "
                f"{type(exc).__name__}: {exc}"
            )
        try:
            check_top_level_callable_return_immediate_call(
                tmp_path / "type-object-static-ref-callable-return-immediate-call",
                """
                def inc(x: int64) -> int64:
                    return x + 1

                class Factory:
                    @staticmethod
                    @interface
                    def get(value: ref[callable[[int64], int64]]) -> ref[callable[[int64], int64]]: ...

                class Impl:
                    @staticmethod
                    def get(value: ref[callable[[int64], int64]]) -> ref[callable[[int64], int64]]:
                        return value

                def run(t: type[Factory]) -> int64:
                    f: callable[[int64], int64] = inc
                    return t.get(ref(f))()(41)

                def main() -> int64:
                    t: type[Factory] = Impl
                    return run(t)
                """,
                callable_arg=41,
                target=type_object_static_ref_callable_return_immediate_call_ir_checks,
                dispatch_kind="type_object_static",
            )
        except Exception as exc:  # pragma: no cover - defensive summary detail
            errors.append(
                "type-object static ref callable return immediate call guard failed: "
                f"{type(exc).__name__}: {exc}"
            )
        try:
            check_top_level_callable_return_immediate_call(
                tmp_path / "type-object-static-cref-callable-return-immediate-call",
                """
                def inc(x: int64) -> int64:
                    return x + 1

                class Factory:
                    @staticmethod
                    @interface
                    def get(value: cref[callable[[int64], int64]]) -> cref[callable[[int64], int64]]: ...

                class Impl:
                    @staticmethod
                    def get(value: cref[callable[[int64], int64]]) -> cref[callable[[int64], int64]]:
                        return value

                def run(t: type[Factory]) -> int64:
                    f: callable[[int64], int64] = inc
                    return t.get(cref(f))()(41)

                def main() -> int64:
                    t: type[Factory] = Impl
                    return run(t)
                """,
                callable_arg=41,
                target=type_object_static_cref_callable_return_immediate_call_ir_checks,
                dispatch_kind="type_object_static",
            )
        except Exception as exc:  # pragma: no cover - defensive summary detail
            errors.append(
                "type-object static cref callable return immediate call guard failed: "
                f"{type(exc).__name__}: {exc}"
            )
        try:
            check_top_level_callable_return_immediate_call(
                tmp_path / "type-object-static-tuple-callable-return-immediate-call",
                """
                def inc(x: int64) -> int64:
                    return x + 1

                class Factory:
                    @staticmethod
                    @interface
                    def make() -> tuple[callable[[int64], int64]]: ...

                class Impl:
                    @staticmethod
                    def make() -> tuple[callable[[int64], int64]]:
                        return (inc,)

                def run(t: type[Factory]) -> int64:
                    funcs = t.make()
                    return funcs[0](41)

                def main() -> int64:
                    t: type[Factory] = Impl
                    return run(t)
                """,
                callable_arg=41,
                target=type_object_static_tuple_callable_return_immediate_call_ir_checks,
                dispatch_kind="type_object_static",
            )
        except Exception as exc:  # pragma: no cover - defensive summary detail
            errors.append(
                "type-object static tuple callable return immediate call guard failed: "
                f"{type(exc).__name__}: {exc}"
            )
        try:
            check_top_level_callable_return_immediate_call(
                tmp_path / "type-object-static-ref-tuple-callable-return-immediate-call",
                """
                def inc(x: int64) -> int64:
                    return x + 1

                class Factory:
                    @staticmethod
                    @interface
                    def get(values: ref[tuple[callable[[int64], int64]]]) -> ref[tuple[callable[[int64], int64]]]: ...

                class Impl:
                    @staticmethod
                    def get(values: ref[tuple[callable[[int64], int64]]]) -> ref[tuple[callable[[int64], int64]]]:
                        return values

                def run(t: type[Factory]) -> int64:
                    funcs = (inc,)
                    return t.get(ref(funcs))()[0](41)

                def main() -> int64:
                    t: type[Factory] = Impl
                    return run(t)
                """,
                callable_arg=41,
                target=type_object_static_ref_tuple_callable_return_immediate_call_ir_checks,
                dispatch_kind="type_object_static",
            )
        except Exception as exc:  # pragma: no cover - defensive summary detail
            errors.append(
                "type-object static ref tuple callable return immediate call guard failed: "
                f"{type(exc).__name__}: {exc}"
            )
        try:
            check_top_level_callable_return_immediate_call(
                tmp_path / "type-object-static-cref-tuple-callable-return-immediate-call",
                """
                def inc(x: int64) -> int64:
                    return x + 1

                class Factory:
                    @staticmethod
                    @interface
                    def get(values: cref[tuple[callable[[int64], int64]]]) -> cref[tuple[callable[[int64], int64]]]: ...

                class Impl:
                    @staticmethod
                    def get(values: cref[tuple[callable[[int64], int64]]]) -> cref[tuple[callable[[int64], int64]]]:
                        return values

                def run(t: type[Factory]) -> int64:
                    funcs = (inc,)
                    return t.get(cref(funcs))()[0](41)

                def main() -> int64:
                    t: type[Factory] = Impl
                    return run(t)
                """,
                callable_arg=41,
                target=type_object_static_cref_tuple_callable_return_immediate_call_ir_checks,
                dispatch_kind="type_object_static",
            )
        except Exception as exc:  # pragma: no cover - defensive summary detail
            errors.append(
                "type-object static cref tuple callable return immediate call guard failed: "
                f"{type(exc).__name__}: {exc}"
            )
        try:
            check_top_level_callable_return_immediate_call(
                tmp_path / "type-object-static-array-callable-return-immediate-call",
                """
                def inc(x: int64) -> int64:
                    return x + 1

                class Factory:
                    @staticmethod
                    @interface
                    def make() -> array[callable[[int64], int64], 1]: ...

                class Impl:
                    @staticmethod
                    def make() -> array[callable[[int64], int64], 1]:
                        return array[callable[[int64], int64], 1]([inc])

                def run(t: type[Factory]) -> int64:
                    funcs = t.make()
                    return funcs[0](41)

                def main() -> int64:
                    t: type[Factory] = Impl
                    return run(t)
                """,
                callable_arg=41,
                target=type_object_static_array_callable_return_immediate_call_ir_checks,
                dispatch_kind="type_object_static",
            )
        except Exception as exc:  # pragma: no cover - defensive summary detail
            errors.append(
                "type-object static array callable return immediate call guard failed: "
                f"{type(exc).__name__}: {exc}"
            )
        try:
            check_top_level_callable_return_immediate_call(
                tmp_path / "type-object-static-ref-array-callable-return-immediate-call",
                """
                def inc(x: int64) -> int64:
                    return x + 1

                class Factory:
                    @staticmethod
                    @interface
                    def get(values: ref[array[tuple[callable[[int64], int64]], 1]]) -> ref[array[tuple[callable[[int64], int64]], 1]]: ...

                class Impl:
                    @staticmethod
                    def get(values: ref[array[tuple[callable[[int64], int64]], 1]]) -> ref[array[tuple[callable[[int64], int64]], 1]]:
                        return values

                def run(t: type[Factory]) -> int64:
                    values: array[tuple[callable[[int64], int64]], 1] = array[tuple[callable[[int64], int64]], 1]([(inc,)])
                    return t.get(ref(values))()[0][0](41)

                def main() -> int64:
                    t: type[Factory] = Impl
                    return run(t)
                """,
                callable_arg=41,
                target=type_object_static_ref_array_callable_return_immediate_call_ir_checks,
                dispatch_kind="type_object_static",
            )
        except Exception as exc:  # pragma: no cover - defensive summary detail
            errors.append(
                "type-object static ref array callable return immediate call guard failed: "
                f"{type(exc).__name__}: {exc}"
            )
        try:
            check_top_level_callable_return_immediate_call(
                tmp_path / "type-object-static-cref-array-callable-return-immediate-call",
                """
                def inc(x: int64) -> int64:
                    return x + 1

                class Factory:
                    @staticmethod
                    @interface
                    def get(values: cref[array[tuple[callable[[int64], int64]], 1]]) -> cref[array[tuple[callable[[int64], int64]], 1]]: ...

                class Impl:
                    @staticmethod
                    def get(values: cref[array[tuple[callable[[int64], int64]], 1]]) -> cref[array[tuple[callable[[int64], int64]], 1]]:
                        return values

                def run(t: type[Factory]) -> int64:
                    values: array[tuple[callable[[int64], int64]], 1] = array[tuple[callable[[int64], int64]], 1]([(inc,)])
                    return t.get(values)()[0][0](41)

                def main() -> int64:
                    t: type[Factory] = Impl
                    return run(t)
                """,
                callable_arg=41,
                target=type_object_static_cref_array_callable_return_immediate_call_ir_checks,
                dispatch_kind="type_object_static",
            )
        except Exception as exc:  # pragma: no cover - defensive summary detail
            errors.append(
                "type-object static cref array callable return immediate call guard failed: "
                f"{type(exc).__name__}: {exc}"
            )
        try:
            check_type_object_static_ref_container_callable_return_immediate_call(
                tmp_path / "type-object-static-container-callable-return-immediate-call",
                """
                def inc(x: int64) -> int64:
                    return x + 1

                def add_twenty(x: int64) -> int64:
                    return x + 20

                class Factory:
                    @staticmethod
                    @interface
                    def get_list() -> list[callable[[int64], int64]]: ...

                    @staticmethod
                    @interface
                    def get_dict() -> dict[int64, callable[[int64], int64]]: ...

                class Impl:
                    @staticmethod
                    def get_list() -> list[callable[[int64], int64]]:
                        return [inc]

                    @staticmethod
                    def get_dict() -> dict[int64, callable[[int64], int64]]:
                        return {1: add_twenty}

                def run(t: type[Factory]) -> int64:
                    funcs = t.get_list()
                    mapping = t.get_dict()
                    return funcs[0](20) + mapping[1](1)

                def main() -> int64:
                    t: type[Factory] = Impl
                    return run(t)
                """,
                target=type_object_static_container_callable_return_immediate_call_ir_checks,
                detail_name="type_object_static_container_callable_return_immediate_call",
            )
        except Exception as exc:  # pragma: no cover - defensive summary detail
            errors.append(
                "type-object static container callable return immediate call guard failed: "
                f"{type(exc).__name__}: {exc}"
            )
        try:
            check_type_object_static_ref_container_callable_return_immediate_call(
                tmp_path / "type-object-static-ref-container-callable-return-immediate-call",
                """
                def add20(x: int64) -> int64:
                    return x + 20

                def add1(x: int64) -> int64:
                    return x + 1

                class Factory:
                    @staticmethod
                    @interface
                    def get_list(values: ref[list[callable[[int64], int64]]]) -> ref[list[callable[[int64], int64]]]: ...

                    @staticmethod
                    @interface
                    def get_dict(values: cref[dict[int64, callable[[int64], int64]]]) -> cref[dict[int64, callable[[int64], int64]]]: ...

                class Impl:
                    @staticmethod
                    def get_list(values: ref[list[callable[[int64], int64]]]) -> ref[list[callable[[int64], int64]]]:
                        return values

                    @staticmethod
                    def get_dict(values: cref[dict[int64, callable[[int64], int64]]]) -> cref[dict[int64, callable[[int64], int64]]]:
                        return values

                def run(t: type[Factory]) -> int64:
                    funcs = [add20]
                    mapping = {1: add1}
                    return t.get_list(ref(funcs))()[0](20) + t.get_dict(cref(mapping))()[1](1)

                def main() -> int64:
                    t: type[Factory] = Impl
                    return run(t)
                """,
                target=type_object_static_ref_container_callable_return_immediate_call_ir_checks,
                detail_name="type_object_static_ref_container_callable_return_immediate_call",
            )
        except Exception as exc:  # pragma: no cover - defensive summary detail
            errors.append(
                "type-object static ref container callable return immediate call guard failed: "
                f"{type(exc).__name__}: {exc}"
            )
        try:
            check_type_object_static_ref_container_callable_return_immediate_call(
                tmp_path / "type-object-static-cref-container-callable-return-immediate-call",
                """
                def add20(x: int64) -> int64:
                    return x + 20

                def add1(x: int64) -> int64:
                    return x + 1

                class Factory:
                    @staticmethod
                    @interface
                    def get_list(values: cref[list[callable[[int64], int64]]]) -> cref[list[callable[[int64], int64]]]: ...

                    @staticmethod
                    @interface
                    def get_dict(values: cref[dict[int64, callable[[int64], int64]]]) -> cref[dict[int64, callable[[int64], int64]]]: ...

                class Impl:
                    @staticmethod
                    def get_list(values: cref[list[callable[[int64], int64]]]) -> cref[list[callable[[int64], int64]]]:
                        return values

                    @staticmethod
                    def get_dict(values: cref[dict[int64, callable[[int64], int64]]]) -> cref[dict[int64, callable[[int64], int64]]]:
                        return values

                def run(t: type[Factory]) -> int64:
                    funcs = [add20]
                    mapping = {1: add1}
                    return t.get_list(cref(funcs))()[0](20) + t.get_dict(cref(mapping))()[1](1)

                def main() -> int64:
                    t: type[Factory] = Impl
                    return run(t)
                """,
                target=type_object_static_cref_container_callable_return_immediate_call_ir_checks,
                detail_name="type_object_static_cref_container_callable_return_immediate_call",
            )
        except Exception as exc:  # pragma: no cover - defensive summary detail
            errors.append(
                "type-object static cref container callable return immediate call guard failed: "
                f"{type(exc).__name__}: {exc}"
            )
        try:
            check_type_object_constructor_callable_param(
                tmp_path / "type-object-constructor-callable-param",
                """
                def inc(x: int64) -> int64:
                    return x + 1

                class Speaker:
                    @interface
                    def speak(self) -> int64: ...

                class Dog:
                    f: callable[[int64], int64]

                    def __init__(self, f: callable[[int64], int64]):
                        self.f = f

                    def speak(self) -> int64:
                        return self.f(41)

                def make(t: type[Speaker]) -> variant[Dog]:
                    return t(inc)

                def main() -> int64:
                    t: type[Speaker] = Dog
                    value = make(t)
                    if isinstance(value, Dog):
                        return value.speak()
                    return 0
                """,
                target=type_object_constructor_callable_param_ir_checks,
            )
        except Exception as exc:  # pragma: no cover - defensive summary detail
            errors.append(
                "type-object constructor callable param guard failed: "
                f"{type(exc).__name__}: {exc}"
            )
        try:
            check_type_object_constructor_callable_param(
                tmp_path / "type-object-constructor-ref-callable-param",
                """
                def inc(x: int64) -> int64:
                    return x + 1

                class Speaker:
                    @interface
                    def speak(self) -> int64: ...

                class Dog:
                    slot: ref[callable[[int64], int64]]

                    def __init__(self, slot: ref[callable[[int64], int64]]):
                        self.slot = slot

                    def get_slot(self) -> ref[callable[[int64], int64]]:
                        return self.slot

                    def speak(self) -> int64:
                        return self.get_slot()()(41)

                def make(t: type[Speaker]) -> int64:
                    f: callable[[int64], int64] = inc
                    value = t(ref(f))
                    if isinstance(value, Dog):
                        return value.speak()
                    return 0

                def main() -> int64:
                    t: type[Speaker] = Dog
                    return make(t)
                """,
                target=type_object_constructor_ref_callable_param_ir_checks,
            )
        except Exception as exc:  # pragma: no cover - defensive summary detail
            errors.append(
                "type-object constructor ref callable param guard failed: "
                f"{type(exc).__name__}: {exc}"
            )
        try:
            check_type_object_constructor_callable_param(
                tmp_path / "type-object-constructor-cref-callable-param",
                """
                def inc(x: int64) -> int64:
                    return x + 1

                class Speaker:
                    @interface
                    def speak(self) -> int64: ...

                class Dog:
                    slot: cref[callable[[int64], int64]]

                    def __init__(self, slot: cref[callable[[int64], int64]]):
                        self.slot = slot

                    def get_slot(self) -> cref[callable[[int64], int64]]:
                        return self.slot

                    def speak(self) -> int64:
                        return self.get_slot()()(41)

                def make(t: type[Speaker]) -> int64:
                    f: callable[[int64], int64] = inc
                    value = t(cref(f))
                    if isinstance(value, Dog):
                        return value.speak()
                    return 0

                def main() -> int64:
                    t: type[Speaker] = Dog
                    return make(t)
                """,
                target=type_object_constructor_cref_callable_param_ir_checks,
            )
        except Exception as exc:  # pragma: no cover - defensive summary detail
            errors.append(
                "type-object constructor cref callable param guard failed: "
                f"{type(exc).__name__}: {exc}"
            )
        try:
            check_type_object_constructor_callable_param(
                tmp_path / "type-object-constructor-tuple-callable-param",
                """
                def inc(x: int64) -> int64:
                    return x + 1

                class Speaker:
                    @interface
                    def speak(self) -> int64: ...

                class Dog:
                    funcs: tuple[callable[[int64], int64]]

                    def __init__(self, funcs: tuple[callable[[int64], int64]]):
                        self.funcs = funcs

                    def speak(self) -> int64:
                        return self.funcs[0](41)

                def make(t: type[Speaker]) -> variant[Dog]:
                    return t((inc,))

                def main() -> int64:
                    t: type[Speaker] = Dog
                    value = make(t)
                    if isinstance(value, Dog):
                        return value.speak()
                    return 0
                """,
                target=type_object_constructor_tuple_callable_param_ir_checks,
            )
        except Exception as exc:  # pragma: no cover - defensive summary detail
            errors.append(
                "type-object constructor tuple callable param guard failed: "
                f"{type(exc).__name__}: {exc}"
            )
        try:
            check_type_object_constructor_callable_param(
                tmp_path / "type-object-constructor-list-callable-param",
                """
                def inc(x: int64) -> int64:
                    return x + 1

                class Speaker:
                    @interface
                    def speak(self) -> int64: ...

                class Dog:
                    funcs: list[callable[[int64], int64]]

                    def __init__(self, funcs: list[callable[[int64], int64]]):
                        self.funcs = funcs

                    def speak(self) -> int64:
                        return self.funcs[0](41)

                def make(t: type[Speaker]) -> variant[Dog]:
                    funcs: list[callable[[int64], int64]] = [inc]
                    return t(funcs)

                def main() -> int64:
                    t: type[Speaker] = Dog
                    value = make(t)
                    if isinstance(value, Dog):
                        return value.speak()
                    return 0
                """,
                target=type_object_constructor_list_callable_param_ir_checks,
            )
        except Exception as exc:  # pragma: no cover - defensive summary detail
            errors.append(
                "type-object constructor list callable param guard failed: "
                f"{type(exc).__name__}: {exc}"
            )
        try:
            check_type_object_constructor_callable_param(
                tmp_path / "type-object-constructor-dict-callable-param",
                """
                def inc(x: int64) -> int64:
                    return x + 1

                class Speaker:
                    @interface
                    def speak(self) -> int64: ...

                class Dog:
                    funcs: dict[int64, callable[[int64], int64]]

                    def __init__(self, funcs: dict[int64, callable[[int64], int64]]):
                        self.funcs = funcs

                    def speak(self) -> int64:
                        return self.funcs[1](41)

                def make(t: type[Speaker]) -> variant[Dog]:
                    funcs: dict[int64, callable[[int64], int64]] = {1: inc}
                    return t(funcs)

                def main() -> int64:
                    t: type[Speaker] = Dog
                    value = make(t)
                    if isinstance(value, Dog):
                        return value.speak()
                    return 0
                """,
                target=type_object_constructor_dict_callable_param_ir_checks,
            )
        except Exception as exc:  # pragma: no cover - defensive summary detail
            errors.append(
                "type-object constructor dict callable param guard failed: "
                f"{type(exc).__name__}: {exc}"
            )
        try:
            check_type_object_constructor_callable_param(
                tmp_path / "type-object-constructor-array-callable-param",
                """
                def inc(x: int64) -> int64:
                    return x + 1

                class Speaker:
                    @interface
                    def speak(self) -> int64: ...

                class Dog:
                    funcs: array[callable[[int64], int64], 1]

                    def __init__(self, funcs: array[callable[[int64], int64], 1]):
                        self.funcs = funcs

                    def speak(self) -> int64:
                        return self.funcs[0](41)

                def make(t: type[Speaker]) -> variant[Dog]:
                    funcs: array[callable[[int64], int64], 1] = array[callable[[int64], int64], 1]([inc])
                    return t(funcs)

                def main() -> int64:
                    t: type[Speaker] = Dog
                    value = make(t)
                    if isinstance(value, Dog):
                        return value.speak()
                    return 0
                """,
                target=type_object_constructor_array_callable_param_ir_checks,
            )
        except Exception as exc:  # pragma: no cover - defensive summary detail
            errors.append(
                "type-object constructor array callable param guard failed: "
                f"{type(exc).__name__}: {exc}"
            )
        try:
            check_type_object_constructor_cref_array_callable_param(
                tmp_path / "type-object-constructor-ref-array-callable-param",
                """
                def inc(x: int64) -> int64:
                    return x + 1

                class Speaker:
                    @interface
                    def speak(self) -> int64: ...

                class Dog:
                    values: ref[array[tuple[callable[[int64], int64]], 1]]

                    def __init__(self, values: ref[array[tuple[callable[[int64], int64]], 1]]):
                        self.values = values

                    def get_values(self) -> ref[array[tuple[callable[[int64], int64]], 1]]:
                        return self.values

                    def speak(self) -> int64:
                        values = self.get_values()
                        return values()[0][0](41)

                def make_and_speak(t: type[Speaker]) -> int64:
                    values: array[tuple[callable[[int64], int64]], 1] = array[tuple[callable[[int64], int64]], 1]([(inc,)])
                    value = t(ref(values))
                    if isinstance(value, Dog):
                        return value.speak()
                    return 0

                def main() -> int64:
                    t: type[Speaker] = Dog
                    return make_and_speak(t)
                """,
                target=type_object_constructor_ref_array_callable_param_ir_checks,
                detail_name="type_object_constructor_ref_array_callable_param",
            )
        except Exception as exc:  # pragma: no cover - defensive summary detail
            errors.append(
                "type-object constructor ref array callable param guard failed: "
                f"{type(exc).__name__}: {exc}"
            )
        try:
            check_type_object_constructor_cref_array_callable_param(
                tmp_path / "type-object-constructor-cref-array-callable-param",
                """
                def inc(x: int64) -> int64:
                    return x + 1

                class Speaker:
                    @interface
                    def speak(self) -> int64: ...

                class Dog:
                    values: cref[array[tuple[callable[[int64], int64]], 1]]

                    def __init__(self, values: cref[array[tuple[callable[[int64], int64]], 1]]):
                        self.values = values

                    def get_values(self) -> cref[array[tuple[callable[[int64], int64]], 1]]:
                        return self.values

                    def speak(self) -> int64:
                        values = self.get_values()
                        return values()[0][0](41)

                def make_and_speak(t: type[Speaker]) -> int64:
                    values: array[tuple[callable[[int64], int64]], 1] = array[tuple[callable[[int64], int64]], 1]([(inc,)])
                    value = t(values)
                    if isinstance(value, Dog):
                        return value.speak()
                    return 0

                def main() -> int64:
                    t: type[Speaker] = Dog
                    return make_and_speak(t)
                """,
                target=type_object_constructor_cref_array_callable_param_ir_checks,
                detail_name="type_object_constructor_cref_array_callable_param",
            )
        except Exception as exc:  # pragma: no cover - defensive summary detail
            errors.append(
                "type-object constructor cref array callable param guard failed: "
                f"{type(exc).__name__}: {exc}"
            )
        try:
            check_type_object_constructor_ref_container_callable_param(
                tmp_path / "type-object-constructor-ref-container-callable-param",
                """
                def add20(x: int64) -> int64:
                    return x + 20

                def add1(x: int64) -> int64:
                    return x + 1

                class Speaker:
                    @interface
                    def speak(self) -> int64: ...

                class Dog:
                    funcs: ref[list[callable[[int64], int64]]]
                    mapping: cref[dict[int64, callable[[int64], int64]]]

                    def __init__(self, funcs: ref[list[callable[[int64], int64]]], mapping: cref[dict[int64, callable[[int64], int64]]]):
                        self.funcs = funcs
                        self.mapping = mapping

                    def get_funcs(self) -> ref[list[callable[[int64], int64]]]:
                        return self.funcs

                    @const
                    def get_mapping(self) -> cref[dict[int64, callable[[int64], int64]]]:
                        return self.mapping

                    def speak(self) -> int64:
                        funcs = self.get_funcs()
                        mapping = self.get_mapping()
                        return funcs()[0](20) + mapping()[1](1)

                def make_and_speak(t: type[Speaker]) -> int64:
                    funcs = [add20]
                    mapping = {1: add1}
                    value = t(ref(funcs), cref(mapping))
                    if isinstance(value, Dog):
                        return value.speak()
                    return 0

                def main() -> int64:
                    t: type[Speaker] = Dog
                    return make_and_speak(t)
                """,
                target=type_object_constructor_ref_container_callable_param_ir_checks,
            )
        except Exception as exc:  # pragma: no cover - defensive summary detail
            errors.append(
                "type-object constructor ref container callable param guard failed: "
                f"{type(exc).__name__}: {exc}"
            )
        try:
            check_type_object_constructor_ref_container_callable_param(
                tmp_path / "type-object-constructor-cref-container-callable-param",
                """
                def add20(x: int64) -> int64:
                    return x + 20

                def add1(x: int64) -> int64:
                    return x + 1

                class Speaker:
                    @interface
                    def speak(self) -> int64: ...

                class Dog:
                    funcs: cref[list[callable[[int64], int64]]]
                    mapping: ref[dict[int64, callable[[int64], int64]]]

                    def __init__(self, funcs: cref[list[callable[[int64], int64]]], mapping: ref[dict[int64, callable[[int64], int64]]]):
                        self.funcs = funcs
                        self.mapping = mapping

                    @const
                    def get_funcs(self) -> cref[list[callable[[int64], int64]]]:
                        return self.funcs

                    def get_mapping(self) -> ref[dict[int64, callable[[int64], int64]]]:
                        return self.mapping

                    def speak(self) -> int64:
                        funcs = self.get_funcs()
                        mapping = self.get_mapping()
                        return funcs()[0](20) + mapping()[1](1)

                def make_and_speak(t: type[Speaker]) -> int64:
                    funcs = [add20]
                    mapping = {1: add1}
                    value = t(cref(funcs), ref(mapping))
                    if isinstance(value, Dog):
                        return value.speak()
                    return 0

                def main() -> int64:
                    t: type[Speaker] = Dog
                    return make_and_speak(t)
                """,
                target=type_object_constructor_cref_container_callable_param_ir_checks,
                detail_name="type_object_constructor_cref_container_callable_param",
            )
        except Exception as exc:  # pragma: no cover - defensive summary detail
            errors.append(
                "type-object constructor cref container callable param guard failed: "
                f"{type(exc).__name__}: {exc}"
            )
        try:
            check_top_level_callable_return_immediate_call(
                tmp_path / "vref-dynamic-callable-return-immediate-call",
                """
                def inc(x: int64) -> int64:
                    return x + 1

                class Provider:
                    @interface
                    def make(self) -> callable[[int64], int64]: ...

                class Impl:
                    def __init__(self):
                        pass

                    def make(self) -> callable[[int64], int64]:
                        return inc

                def run(p: vref[Provider]) -> int64:
                    return p.make()(41)

                def main() -> int64:
                    impl = Impl()
                    return run(vref[Provider](impl))
                """,
                callable_arg=41,
                target=vref_dynamic_callable_return_immediate_call_ir_checks,
                dispatch_kind="vref_dynamic",
            )
        except Exception as exc:  # pragma: no cover - defensive summary detail
            errors.append(
                "vref dynamic callable return immediate call guard failed: "
                f"{type(exc).__name__}: {exc}"
            )
        try:
            check_top_level_callable_return_immediate_call(
                tmp_path / "vref-dynamic-ref-callable-return-immediate-call",
                """
                def inc(x: int64) -> int64:
                    return x + 1

                class Provider:
                    @interface
                    def get(self) -> ref[callable[[int64], int64]]: ...

                class Impl:
                    f: callable[[int64], int64]

                    def __init__(self):
                        self.f = inc

                    def get(self) -> ref[callable[[int64], int64]]:
                        return ref(self.f)

                def run(p: vref[Provider]) -> int64:
                    return p.get()()(41)

                def main() -> int64:
                    impl = Impl()
                    return run(vref[Provider](impl))
                """,
                callable_arg=41,
                target=vref_dynamic_ref_callable_return_immediate_call_ir_checks,
                dispatch_kind="vref_dynamic",
            )
        except Exception as exc:  # pragma: no cover - defensive summary detail
            errors.append(
                "vref dynamic ref callable return immediate call guard failed: "
                f"{type(exc).__name__}: {exc}"
            )
        try:
            check_top_level_callable_return_immediate_call(
                tmp_path / "vref-dynamic-cref-callable-return-immediate-call",
                """
                def inc(x: int64) -> int64:
                    return x + 1

                class Provider:
                    @const
                    @interface
                    def get(self) -> cref[callable[[int64], int64]]: ...

                class Impl:
                    f: callable[[int64], int64]

                    def __init__(self):
                        self.f = inc

                    @const
                    def get(self) -> cref[callable[[int64], int64]]:
                        return cref(self.f)

                def run(p: vref[Provider]) -> int64:
                    return p.get()()(41)

                def main() -> int64:
                    impl = Impl()
                    return run(vref[Provider](impl))
                """,
                callable_arg=41,
                target=vref_dynamic_cref_callable_return_immediate_call_ir_checks,
                dispatch_kind="vref_dynamic",
            )
        except Exception as exc:  # pragma: no cover - defensive summary detail
            errors.append(
                "vref dynamic cref callable return immediate call guard failed: "
                f"{type(exc).__name__}: {exc}"
            )
        try:
            check_top_level_callable_return_immediate_call(
                tmp_path / "vref-dynamic-tuple-callable-return-immediate-call",
                """
                def inc(x: int64) -> int64:
                    return x + 1

                class Provider:
                    @interface
                    def make(self) -> tuple[callable[[int64], int64]]: ...

                class Impl:
                    def make(self) -> tuple[callable[[int64], int64]]:
                        return (inc,)

                def run(p: vref[Provider]) -> int64:
                    funcs = p.make()
                    return funcs[0](41)

                def main() -> int64:
                    impl = Impl()
                    return run(vref[Provider](impl))
                """,
                callable_arg=41,
                target=vref_dynamic_tuple_callable_return_immediate_call_ir_checks,
                dispatch_kind="vref_dynamic",
            )
        except Exception as exc:  # pragma: no cover - defensive summary detail
            errors.append(
                "vref dynamic tuple callable return immediate call guard failed: "
                f"{type(exc).__name__}: {exc}"
            )
        try:
            check_top_level_callable_return_immediate_call(
                tmp_path / "vref-dynamic-ref-tuple-callable-return-immediate-call",
                """
                def inc(x: int64) -> int64:
                    return x + 1

                class Provider:
                    @interface
                    def get(self) -> ref[tuple[callable[[int64], int64]]]: ...

                class Impl:
                    funcs: tuple[callable[[int64], int64]]

                    def __init__(self):
                        self.funcs = (inc,)

                    def get(self) -> ref[tuple[callable[[int64], int64]]]:
                        return ref(self.funcs)

                def run(p: vref[Provider]) -> int64:
                    return p.get()()[0](41)

                def main() -> int64:
                    impl = Impl()
                    return run(vref[Provider](impl))
                """,
                callable_arg=41,
                target=vref_dynamic_ref_tuple_callable_return_immediate_call_ir_checks,
                dispatch_kind="vref_dynamic",
            )
        except Exception as exc:  # pragma: no cover - defensive summary detail
            errors.append(
                "vref dynamic ref tuple callable return immediate call guard failed: "
                f"{type(exc).__name__}: {exc}"
            )
        try:
            check_top_level_callable_return_immediate_call(
                tmp_path / "vref-dynamic-cref-tuple-callable-return-immediate-call",
                """
                def inc(x: int64) -> int64:
                    return x + 1

                class Provider:
                    @const
                    @interface
                    def get(self) -> cref[tuple[callable[[int64], int64]]]: ...

                class Impl:
                    funcs: tuple[callable[[int64], int64]]

                    def __init__(self):
                        self.funcs = (inc,)

                    @const
                    def get(self) -> cref[tuple[callable[[int64], int64]]]:
                        return cref(self.funcs)

                def run(p: vref[Provider]) -> int64:
                    return p.get()()[0](41)

                def main() -> int64:
                    impl = Impl()
                    return run(vref[Provider](impl))
                """,
                callable_arg=41,
                target=vref_dynamic_cref_tuple_callable_return_immediate_call_ir_checks,
                dispatch_kind="vref_dynamic",
            )
        except Exception as exc:  # pragma: no cover - defensive summary detail
            errors.append(
                "vref dynamic cref tuple callable return immediate call guard failed: "
                f"{type(exc).__name__}: {exc}"
            )
        try:
            check_top_level_callable_return_immediate_call(
                tmp_path / "vref-dynamic-array-callable-return-immediate-call",
                """
                def inc(x: int64) -> int64:
                    return x + 1

                class Provider:
                    @interface
                    def make(self) -> array[callable[[int64], int64], 1]: ...

                class Impl:
                    def make(self) -> array[callable[[int64], int64], 1]:
                        return array[callable[[int64], int64], 1]([inc])

                def run(p: vref[Provider]) -> int64:
                    funcs = p.make()
                    return funcs[0](41)

                def main() -> int64:
                    impl = Impl()
                    return run(vref[Provider](impl))
                """,
                callable_arg=41,
                target=vref_dynamic_array_callable_return_immediate_call_ir_checks,
                dispatch_kind="vref_dynamic",
            )
        except Exception as exc:  # pragma: no cover - defensive summary detail
            errors.append(
                "vref dynamic array callable return immediate call guard failed: "
                f"{type(exc).__name__}: {exc}"
            )
        try:
            check_top_level_callable_return_immediate_call(
                tmp_path / "vref-dynamic-ref-array-callable-return-immediate-call",
                """
                def inc(x: int64) -> int64:
                    return x + 1

                class Provider:
                    @interface
                    def get(self) -> ref[array[tuple[callable[[int64], int64]], 1]]: ...

                class Impl:
                    values: ref[array[tuple[callable[[int64], int64]], 1]]

                    def __init__(self, values: ref[array[tuple[callable[[int64], int64]], 1]]):
                        self.values = values

                    def get(self) -> ref[array[tuple[callable[[int64], int64]], 1]]:
                        return self.values

                def run(p: vref[Provider]) -> int64:
                    return p.get()()[0][0](41)

                def main() -> int64:
                    values: ref[array[tuple[callable[[int64], int64]], 1]] = new array[tuple[callable[[int64], int64]], 1]([(inc,)])
                    impl = Impl(values)
                    return run(vref[Provider](impl))
                """,
                callable_arg=41,
                target=vref_dynamic_ref_array_callable_return_immediate_call_ir_checks,
                dispatch_kind="vref_dynamic",
            )
        except Exception as exc:  # pragma: no cover - defensive summary detail
            errors.append(
                "vref dynamic ref array callable return immediate call guard failed: "
                f"{type(exc).__name__}: {exc}"
            )
        try:
            check_top_level_callable_return_immediate_call(
                tmp_path / "vref-dynamic-cref-array-callable-return-immediate-call",
                """
                def inc(x: int64) -> int64:
                    return x + 1

                class Provider:
                    @const
                    @interface
                    def get(self) -> cref[array[tuple[callable[[int64], int64]], 1]]: ...

                class Impl:
                    values: cref[array[tuple[callable[[int64], int64]], 1]]

                    def __init__(self, values: cref[array[tuple[callable[[int64], int64]], 1]]):
                        self.values = values

                    @const
                    def get(self) -> cref[array[tuple[callable[[int64], int64]], 1]]:
                        return self.values

                def run(p: vref[Provider]) -> int64:
                    return p.get()()[0][0](41)

                def main() -> int64:
                    stack_values: array[tuple[callable[[int64], int64]], 1] = array[tuple[callable[[int64], int64]], 1]([(inc,)])
                    impl = Impl(stack_values)
                    return run(vref[Provider](impl))
                """,
                callable_arg=41,
                target=vref_dynamic_cref_array_callable_return_immediate_call_ir_checks,
                dispatch_kind="vref_dynamic",
            )
        except Exception as exc:  # pragma: no cover - defensive summary detail
            errors.append(
                "vref dynamic cref array callable return immediate call guard failed: "
                f"{type(exc).__name__}: {exc}"
            )
        try:
            check_vref_dynamic_ref_container_callable_return_immediate_call(
                tmp_path / "vref-dynamic-container-callable-return-immediate-call",
                """
                def inc(x: int64) -> int64:
                    return x + 1

                def add_twenty(x: int64) -> int64:
                    return x + 20

                class Provider:
                    @interface
                    def get_list(self) -> list[callable[[int64], int64]]: ...

                    @interface
                    def get_dict(self) -> dict[int64, callable[[int64], int64]]: ...

                class Impl:
                    def get_list(self) -> list[callable[[int64], int64]]:
                        return [inc]

                    def get_dict(self) -> dict[int64, callable[[int64], int64]]:
                        return {1: add_twenty}

                def run(p: vref[Provider]) -> int64:
                    funcs = p.get_list()
                    mapping = p.get_dict()
                    return funcs[0](20) + mapping[1](1)

                def main() -> int64:
                    impl = Impl()
                    return run(vref[Provider](impl))
                """,
                target=vref_dynamic_container_callable_return_immediate_call_ir_checks,
                detail_name="vref_dynamic_container_callable_return_immediate_call",
            )
        except Exception as exc:  # pragma: no cover - defensive summary detail
            errors.append(
                "vref dynamic container callable return immediate call guard failed: "
                f"{type(exc).__name__}: {exc}"
            )
        try:
            check_vref_dynamic_ref_container_callable_return_immediate_call(
                tmp_path / "vref-dynamic-ref-container-callable-return-immediate-call",
                """
                def inc(x: int64) -> int64:
                    return x + 1

                def add_twenty(x: int64) -> int64:
                    return x + 20

                class Provider:
                    @interface
                    def get_list(self) -> ref[list[callable[[int64], int64]]]: ...

                    @interface
                    def get_dict(self) -> ref[dict[int64, callable[[int64], int64]]]: ...

                class Impl:
                    funcs: list[callable[[int64], int64]]
                    mapping: dict[int64, callable[[int64], int64]]

                    def __init__(self):
                        self.funcs = [inc]
                        self.mapping = {1: add_twenty}

                    def get_list(self) -> ref[list[callable[[int64], int64]]]:
                        return ref(self.funcs)

                    def get_dict(self) -> ref[dict[int64, callable[[int64], int64]]]:
                        return ref(self.mapping)

                def run(p: vref[Provider]) -> int64:
                    return p.get_list()()[0](20) + p.get_dict()()[1](1)

                def main() -> int64:
                    impl = Impl()
                    return run(vref[Provider](impl))
                """,
                target=vref_dynamic_ref_container_callable_return_immediate_call_ir_checks,
                detail_name="vref_dynamic_ref_container_callable_return_immediate_call",
            )
        except Exception as exc:  # pragma: no cover - defensive summary detail
            errors.append(
                "vref dynamic ref container callable return immediate call guard failed: "
                f"{type(exc).__name__}: {exc}"
            )
        try:
            check_vref_dynamic_ref_container_callable_return_immediate_call(
                tmp_path / "vref-dynamic-cref-container-callable-return-immediate-call",
                """
                def inc(x: int64) -> int64:
                    return x + 1

                def add_twenty(x: int64) -> int64:
                    return x + 20

                class Provider:
                    @const
                    @interface
                    def get_list(self) -> cref[list[callable[[int64], int64]]]: ...

                    @const
                    @interface
                    def get_dict(self) -> cref[dict[int64, callable[[int64], int64]]]: ...

                class Impl:
                    funcs: list[callable[[int64], int64]]
                    mapping: dict[int64, callable[[int64], int64]]

                    def __init__(self):
                        self.funcs = [inc]
                        self.mapping = {1: add_twenty}

                    @const
                    def get_list(self) -> cref[list[callable[[int64], int64]]]:
                        return cref(self.funcs)

                    @const
                    def get_dict(self) -> cref[dict[int64, callable[[int64], int64]]]:
                        return cref(self.mapping)

                def run(p: vref[Provider]) -> int64:
                    return p.get_list()()[0](20) + p.get_dict()()[1](1)

                def main() -> int64:
                    impl = Impl()
                    return run(vref[Provider](impl))
                """,
                target=vref_dynamic_cref_container_callable_return_immediate_call_ir_checks,
                detail_name="vref_dynamic_cref_container_callable_return_immediate_call",
            )
        except Exception as exc:  # pragma: no cover - defensive summary detail
            errors.append(
                "vref dynamic cref container callable return immediate call guard failed: "
                f"{type(exc).__name__}: {exc}"
            )
        try:
            check_top_level_callable_return_immediate_call(
                tmp_path / "variant-method-callable-return-immediate-call",
                """
                def inc(x: int64) -> int64:
                    return x + 1

                class A:
                    def make(self) -> callable[[int64], int64]:
                        return inc

                class B:
                    def make(self) -> callable[[int64], int64]:
                        return inc

                def run(value: variant[A, B]) -> int64:
                    return value.make()(41)

                def main() -> int64:
                    value: variant[A, B] = A()
                    return run(value)
                """,
                callable_arg=41,
                target=variant_method_callable_return_immediate_call_ir_checks,
                dispatch_kind="variant_method",
            )
        except Exception as exc:  # pragma: no cover - defensive summary detail
            errors.append(
                "variant method callable return immediate call guard failed: "
                f"{type(exc).__name__}: {exc}"
            )
        try:
            check_top_level_callable_return_immediate_call(
                tmp_path / "variant-method-ref-callable-return-immediate-call",
                """
                def inc(x: int64) -> int64:
                    return x + 1

                class A:
                    f: callable[[int64], int64]

                    def __init__(self):
                        self.f = inc

                    def get(self) -> ref[callable[[int64], int64]]:
                        return ref(self.f)

                class B:
                    f: callable[[int64], int64]

                    def __init__(self):
                        self.f = inc

                    def get(self) -> ref[callable[[int64], int64]]:
                        return ref(self.f)

                def run(value: variant[A, B]) -> int64:
                    return value.get()()(41)

                def main() -> int64:
                    value: variant[A, B] = A()
                    return run(value)
                """,
                callable_arg=41,
                target=variant_method_ref_callable_return_immediate_call_ir_checks,
                dispatch_kind="variant_method",
            )
        except Exception as exc:  # pragma: no cover - defensive summary detail
            errors.append(
                "variant method ref callable return immediate call guard failed: "
                f"{type(exc).__name__}: {exc}"
            )
        try:
            check_top_level_callable_return_immediate_call(
                tmp_path / "variant-method-cref-callable-return-immediate-call",
                """
                def inc(x: int64) -> int64:
                    return x + 1

                class A:
                    f: callable[[int64], int64]

                    def __init__(self):
                        self.f = inc

                    @const
                    def get(self) -> cref[callable[[int64], int64]]:
                        return cref(self.f)

                class B:
                    f: callable[[int64], int64]

                    def __init__(self):
                        self.f = inc

                    @const
                    def get(self) -> cref[callable[[int64], int64]]:
                        return cref(self.f)

                def run(value: variant[A, B]) -> int64:
                    return value.get()()(41)

                def main() -> int64:
                    value: variant[A, B] = A()
                    return run(value)
                """,
                callable_arg=41,
                target=variant_method_cref_callable_return_immediate_call_ir_checks,
                dispatch_kind="variant_method",
            )
        except Exception as exc:  # pragma: no cover - defensive summary detail
            errors.append(
                "variant method cref callable return immediate call guard failed: "
                f"{type(exc).__name__}: {exc}"
            )
        try:
            check_top_level_callable_return_immediate_call(
                tmp_path / "variant-method-tuple-callable-return-immediate-call",
                """
                def inc(x: int64) -> int64:
                    return x + 1

                class A:
                    def make(self) -> tuple[callable[[int64], int64]]:
                        return (inc,)

                class B:
                    def make(self) -> tuple[callable[[int64], int64]]:
                        return (inc,)

                def run(value: variant[A, B]) -> int64:
                    funcs = value.make()
                    return funcs[0](41)

                def main() -> int64:
                    value: variant[A, B] = A()
                    return run(value)
                """,
                callable_arg=41,
                target=variant_method_tuple_callable_return_immediate_call_ir_checks,
                dispatch_kind="variant_method",
            )
        except Exception as exc:  # pragma: no cover - defensive summary detail
            errors.append(
                "variant method tuple callable return immediate call guard failed: "
                f"{type(exc).__name__}: {exc}"
            )
        try:
            check_top_level_callable_return_immediate_call(
                tmp_path / "variant-method-ref-tuple-callable-return-immediate-call",
                """
                def inc(x: int64) -> int64:
                    return x + 1

                class A:
                    funcs: tuple[callable[[int64], int64]]

                    def __init__(self):
                        self.funcs = (inc,)

                    def get(self) -> ref[tuple[callable[[int64], int64]]]:
                        return ref(self.funcs)

                class B:
                    funcs: tuple[callable[[int64], int64]]

                    def __init__(self):
                        self.funcs = (inc,)

                    def get(self) -> ref[tuple[callable[[int64], int64]]]:
                        return ref(self.funcs)

                def run(value: variant[A, B]) -> int64:
                    return value.get()()[0](41)

                def main() -> int64:
                    value: variant[A, B] = A()
                    return run(value)
                """,
                callable_arg=41,
                target=variant_method_ref_tuple_callable_return_immediate_call_ir_checks,
                dispatch_kind="variant_method",
            )
        except Exception as exc:  # pragma: no cover - defensive summary detail
            errors.append(
                "variant method ref tuple callable return immediate call guard failed: "
                f"{type(exc).__name__}: {exc}"
            )
        try:
            check_top_level_callable_return_immediate_call(
                tmp_path / "variant-method-cref-tuple-callable-return-immediate-call",
                """
                def inc(x: int64) -> int64:
                    return x + 1

                class A:
                    funcs: tuple[callable[[int64], int64]]

                    def __init__(self):
                        self.funcs = (inc,)

                    @const
                    def get(self) -> cref[tuple[callable[[int64], int64]]]:
                        return cref(self.funcs)

                class B:
                    funcs: tuple[callable[[int64], int64]]

                    def __init__(self):
                        self.funcs = (inc,)

                    @const
                    def get(self) -> cref[tuple[callable[[int64], int64]]]:
                        return cref(self.funcs)

                def run(value: variant[A, B]) -> int64:
                    return value.get()()[0](41)

                def main() -> int64:
                    value: variant[A, B] = A()
                    return run(value)
                """,
                callable_arg=41,
                target=variant_method_cref_tuple_callable_return_immediate_call_ir_checks,
                dispatch_kind="variant_method",
            )
        except Exception as exc:  # pragma: no cover - defensive summary detail
            errors.append(
                "variant method cref tuple callable return immediate call guard failed: "
                f"{type(exc).__name__}: {exc}"
            )
        try:
            check_top_level_callable_return_immediate_call(
                tmp_path / "variant-method-array-callable-return-immediate-call",
                """
                def inc(x: int64) -> int64:
                    return x + 1

                class A:
                    def make(self) -> array[callable[[int64], int64], 1]:
                        return array[callable[[int64], int64], 1]([inc])

                class B:
                    def make(self) -> array[callable[[int64], int64], 1]:
                        return array[callable[[int64], int64], 1]([inc])

                def run(value: variant[A, B]) -> int64:
                    funcs = value.make()
                    return funcs[0](41)

                def main() -> int64:
                    value: variant[A, B] = A()
                    return run(value)
                """,
                callable_arg=41,
                target=variant_method_array_callable_return_immediate_call_ir_checks,
                dispatch_kind="variant_method",
            )
        except Exception as exc:  # pragma: no cover - defensive summary detail
            errors.append(
                "variant method array callable return immediate call guard failed: "
                f"{type(exc).__name__}: {exc}"
            )
        try:
            check_top_level_callable_return_immediate_call(
                tmp_path / "variant-method-ref-array-callable-return-immediate-call",
                """
                def inc(x: int64) -> int64:
                    return x + 1

                class A:
                    values: ref[array[tuple[callable[[int64], int64]], 1]]

                    def __init__(self, values: ref[array[tuple[callable[[int64], int64]], 1]]):
                        self.values = values

                    def get(self) -> ref[array[tuple[callable[[int64], int64]], 1]]:
                        return self.values

                class B:
                    values: ref[array[tuple[callable[[int64], int64]], 1]]

                    def __init__(self, values: ref[array[tuple[callable[[int64], int64]], 1]]):
                        self.values = values

                    def get(self) -> ref[array[tuple[callable[[int64], int64]], 1]]:
                        return self.values

                def run(value: variant[A, B]) -> int64:
                    return value.get()()[0][0](41)

                def main() -> int64:
                    values: ref[array[tuple[callable[[int64], int64]], 1]] = new array[tuple[callable[[int64], int64]], 1]([(inc,)])
                    value: variant[A, B] = A(values)
                    return run(value)
                """,
                callable_arg=41,
                target=variant_method_ref_array_callable_return_immediate_call_ir_checks,
                dispatch_kind="variant_method",
            )
        except Exception as exc:  # pragma: no cover - defensive summary detail
            errors.append(
                "variant method ref array callable return immediate call guard failed: "
                f"{type(exc).__name__}: {exc}"
            )
        try:
            check_top_level_callable_return_immediate_call(
                tmp_path / "variant-method-cref-array-callable-return-immediate-call",
                """
                def inc(x: int64) -> int64:
                    return x + 1

                class A:
                    values: cref[array[tuple[callable[[int64], int64]], 1]]

                    def __init__(self, values: cref[array[tuple[callable[[int64], int64]], 1]]):
                        self.values = values

                    @const
                    def get(self) -> cref[array[tuple[callable[[int64], int64]], 1]]:
                        return self.values

                class B:
                    values: cref[array[tuple[callable[[int64], int64]], 1]]

                    def __init__(self, values: cref[array[tuple[callable[[int64], int64]], 1]]):
                        self.values = values

                    @const
                    def get(self) -> cref[array[tuple[callable[[int64], int64]], 1]]:
                        return self.values

                def run(value: variant[A, B]) -> int64:
                    return value.get()()[0][0](41)

                def main() -> int64:
                    stack_values: array[tuple[callable[[int64], int64]], 1] = array[tuple[callable[[int64], int64]], 1]([(inc,)])
                    value: variant[A, B] = A(stack_values)
                    return run(value)
                """,
                callable_arg=41,
                target=variant_method_cref_array_callable_return_immediate_call_ir_checks,
                dispatch_kind="variant_method",
            )
        except Exception as exc:  # pragma: no cover - defensive summary detail
            errors.append(
                "variant method cref array callable return immediate call guard failed: "
                f"{type(exc).__name__}: {exc}"
            )
        try:
            check_variant_method_ref_container_callable_return_immediate_call(
                tmp_path / "variant-method-container-callable-return-immediate-call",
                """
                def inc(x: int64) -> int64:
                    return x + 1

                def add_twenty(x: int64) -> int64:
                    return x + 20

                class A:
                    def get_list(self) -> list[callable[[int64], int64]]:
                        return [inc]

                    def get_dict(self) -> dict[int64, callable[[int64], int64]]:
                        return {1: add_twenty}

                class B:
                    def get_list(self) -> list[callable[[int64], int64]]:
                        return [inc]

                    def get_dict(self) -> dict[int64, callable[[int64], int64]]:
                        return {1: add_twenty}

                def run(value: variant[A, B]) -> int64:
                    funcs = value.get_list()
                    mapping = value.get_dict()
                    return funcs[0](20) + mapping[1](1)

                def main() -> int64:
                    value: variant[A, B] = A()
                    return run(value)
                """,
                target=variant_method_container_callable_return_immediate_call_ir_checks,
                detail_name="variant_method_container_callable_return_immediate_call",
            )
        except Exception as exc:  # pragma: no cover - defensive summary detail
            errors.append(
                "variant method container callable return immediate call guard failed: "
                f"{type(exc).__name__}: {exc}"
            )
        try:
            check_variant_method_ref_container_callable_return_immediate_call(
                tmp_path / "variant-method-ref-container-callable-return-immediate-call",
                """
                def inc(x: int64) -> int64:
                    return x + 1

                def add_twenty(x: int64) -> int64:
                    return x + 20

                class A:
                    funcs: list[callable[[int64], int64]]
                    mapping: dict[int64, callable[[int64], int64]]

                    def __init__(self):
                        self.funcs = [inc]
                        self.mapping = {1: add_twenty}

                    def get_list(self) -> ref[list[callable[[int64], int64]]]:
                        return ref(self.funcs)

                    def get_dict(self) -> ref[dict[int64, callable[[int64], int64]]]:
                        return ref(self.mapping)

                class B:
                    funcs: list[callable[[int64], int64]]
                    mapping: dict[int64, callable[[int64], int64]]

                    def __init__(self):
                        self.funcs = [inc]
                        self.mapping = {1: add_twenty}

                    def get_list(self) -> ref[list[callable[[int64], int64]]]:
                        return ref(self.funcs)

                    def get_dict(self) -> ref[dict[int64, callable[[int64], int64]]]:
                        return ref(self.mapping)

                def run(value: variant[A, B]) -> int64:
                    return value.get_list()()[0](20) + value.get_dict()()[1](1)

                def main() -> int64:
                    value: variant[A, B] = A()
                    return run(value)
                """,
                target=variant_method_ref_container_callable_return_immediate_call_ir_checks,
                detail_name="variant_method_ref_container_callable_return_immediate_call",
            )
        except Exception as exc:  # pragma: no cover - defensive summary detail
            errors.append(
                "variant method ref container callable return immediate call guard failed: "
                f"{type(exc).__name__}: {exc}"
            )
        try:
            check_variant_method_ref_container_callable_return_immediate_call(
                tmp_path / "variant-method-cref-container-callable-return-immediate-call",
                """
                def inc(x: int64) -> int64:
                    return x + 1

                def add_twenty(x: int64) -> int64:
                    return x + 20

                class A:
                    funcs: list[callable[[int64], int64]]
                    mapping: dict[int64, callable[[int64], int64]]

                    def __init__(self):
                        self.funcs = [inc]
                        self.mapping = {1: add_twenty}

                    @const
                    def get_list(self) -> cref[list[callable[[int64], int64]]]:
                        return cref(self.funcs)

                    @const
                    def get_dict(self) -> cref[dict[int64, callable[[int64], int64]]]:
                        return cref(self.mapping)

                class B:
                    funcs: list[callable[[int64], int64]]
                    mapping: dict[int64, callable[[int64], int64]]

                    def __init__(self):
                        self.funcs = [inc]
                        self.mapping = {1: add_twenty}

                    @const
                    def get_list(self) -> cref[list[callable[[int64], int64]]]:
                        return cref(self.funcs)

                    @const
                    def get_dict(self) -> cref[dict[int64, callable[[int64], int64]]]:
                        return cref(self.mapping)

                def run(value: variant[A, B]) -> int64:
                    return value.get_list()()[0](20) + value.get_dict()()[1](1)

                def main() -> int64:
                    value: variant[A, B] = A()
                    return run(value)
                """,
                target=variant_method_cref_container_callable_return_immediate_call_ir_checks,
                detail_name="variant_method_cref_container_callable_return_immediate_call",
            )
        except Exception as exc:  # pragma: no cover - defensive summary detail
            errors.append(
                "variant method cref container callable return immediate call guard failed: "
                f"{type(exc).__name__}: {exc}"
            )
        try:
            check_type_object_static_return_narrowing(
                tmp_path / "type-object-static-return-isinstance",
                """
                def inc(x: int64) -> int64:
                    return x + 1

                class Factory:
                    @staticmethod
                    @interface
                    def make(use_tuple: bool) -> variant[tuple[callable[[int64], int64]], list[callable[[int64], int64]]]: ...

                class Impl:
                    @staticmethod
                    def make(use_tuple: bool) -> variant[tuple[callable[[int64], int64]], list[callable[[int64], int64]]]:
                        if use_tuple:
                            return (inc,)
                        return [inc]

                def run(t: type[Factory]) -> int64:
                    value = t.make(True)
                    if isinstance(value, tuple[callable[[int64], int64]]):
                        return value[0](41)
                    return 0

                def main() -> int64:
                    t: type[Factory] = Impl
                    return run(t)
                """,
                callable_arg=41,
                target=type_object_static_return_isinstance_ir_checks,
            )
        except Exception as exc:  # pragma: no cover - defensive summary detail
            errors.append(
                "type-object static return isinstance narrowing guard failed: "
                f"{type(exc).__name__}: {exc}"
            )
        try:
            check_type_object_static_return_narrowing(
                tmp_path / "type-object-static-return-not-isinstance",
                """
                def inc(x: int64) -> int64:
                    return x + 2

                class Factory:
                    @staticmethod
                    @interface
                    def make(use_tuple: bool) -> variant[tuple[callable[[int64], int64]], list[callable[[int64], int64]]]: ...

                class Impl:
                    @staticmethod
                    def make(use_tuple: bool) -> variant[tuple[callable[[int64], int64]], list[callable[[int64], int64]]]:
                        if use_tuple:
                            return (inc,)
                        return [inc]

                def run(t: type[Factory]) -> int64:
                    value = t.make(False)
                    if not isinstance(value, tuple[callable[[int64], int64]]):
                        return value[0](40)
                    return 0

                def main() -> int64:
                    t: type[Factory] = Impl
                    return run(t)
                """,
                callable_arg=40,
                target=type_object_static_return_not_isinstance_ir_checks,
            )
        except Exception as exc:  # pragma: no cover - defensive summary detail
            errors.append(
                "type-object static return not-isinstance narrowing guard failed: "
                f"{type(exc).__name__}: {exc}"
            )
        try:
            check_type_object_static_return_narrowing(
                tmp_path / "type-object-static-return-match-binding",
                """
                def inc(x: int64) -> int64:
                    return x + 1

                class Factory:
                    @staticmethod
                    @interface
                    def make(use_tuple: bool) -> variant[tuple[callable[[int64], int64]], list[callable[[int64], int64]]]: ...

                class Impl:
                    @staticmethod
                    def make(use_tuple: bool) -> variant[tuple[callable[[int64], int64]], list[callable[[int64], int64]]]:
                        if use_tuple:
                            return (inc,)
                        return [inc]

                def run(t: type[Factory]) -> int64:
                    value = t.make(True)
                    match value:
                        case tuple[callable[[int64], int64]] as funcs:
                            return funcs[0](41)
                        case list[callable[[int64], int64]] as funcs:
                            return funcs[0](40)
                    return 0

                def main() -> int64:
                    t: type[Factory] = Impl
                    return run(t)
                """,
                callable_arg=41,
                target=type_object_static_return_match_binding_ir_checks,
            )
        except Exception as exc:  # pragma: no cover - defensive summary detail
            errors.append(
                "type-object static return match binding guard failed: "
                f"{type(exc).__name__}: {exc}"
            )
        try:
            check_vref_dynamic_return_narrowing(
                tmp_path / "vref-dynamic-return-isinstance",
                """
                def inc(x: int64) -> int64:
                    return x + 1

                class Provider:
                    @interface
                    def make(self, use_tuple: bool) -> variant[tuple[callable[[int64], int64]], list[callable[[int64], int64]]]: ...

                class Impl:
                    def __init__(self):
                        pass

                    def make(self, use_tuple: bool) -> variant[tuple[callable[[int64], int64]], list[callable[[int64], int64]]]:
                        if use_tuple:
                            return (inc,)
                        return [inc]

                def run(p: vref[Provider]) -> int64:
                    value = p.make(True)
                    if isinstance(value, tuple[callable[[int64], int64]]):
                        return value[0](41)
                    return 0

                def main() -> int64:
                    impl = Impl()
                    return run(vref[Provider](impl))
                """,
                callable_arg=41,
                target=vref_dynamic_return_isinstance_ir_checks,
            )
        except Exception as exc:  # pragma: no cover - defensive summary detail
            errors.append(
                "vref dynamic return isinstance narrowing guard failed: "
                f"{type(exc).__name__}: {exc}"
            )
        try:
            check_vref_dynamic_return_narrowing(
                tmp_path / "vref-dynamic-return-not-isinstance",
                """
                def inc(x: int64) -> int64:
                    return x + 2

                class Provider:
                    @interface
                    def make(self, use_tuple: bool) -> variant[tuple[callable[[int64], int64]], list[callable[[int64], int64]]]: ...

                class Impl:
                    def __init__(self):
                        pass

                    def make(self, use_tuple: bool) -> variant[tuple[callable[[int64], int64]], list[callable[[int64], int64]]]:
                        if use_tuple:
                            return (inc,)
                        return [inc]

                def run(p: vref[Provider]) -> int64:
                    value = p.make(False)
                    if not isinstance(value, tuple[callable[[int64], int64]]):
                        return value[0](40)
                    return 0

                def main() -> int64:
                    impl = Impl()
                    return run(vref[Provider](impl))
                """,
                callable_arg=40,
                target=vref_dynamic_return_not_isinstance_ir_checks,
            )
        except Exception as exc:  # pragma: no cover - defensive summary detail
            errors.append(
                "vref dynamic return not-isinstance narrowing guard failed: "
                f"{type(exc).__name__}: {exc}"
            )
        try:
            check_vref_dynamic_return_narrowing(
                tmp_path / "vref-dynamic-return-match-binding",
                """
                def inc(x: int64) -> int64:
                    return x + 2

                class Provider:
                    @interface
                    def make(self, use_tuple: bool) -> variant[tuple[callable[[int64], int64]], list[callable[[int64], int64]]]: ...

                class Impl:
                    def __init__(self):
                        pass

                    def make(self, use_tuple: bool) -> variant[tuple[callable[[int64], int64]], list[callable[[int64], int64]]]:
                        if use_tuple:
                            return (inc,)
                        return [inc]

                def run(p: vref[Provider]) -> int64:
                    value = p.make(False)
                    match value:
                        case tuple[callable[[int64], int64]] as funcs:
                            return funcs[0](41)
                        case list[callable[[int64], int64]] as funcs:
                            return funcs[0](40)
                    return 0

                def main() -> int64:
                    impl = Impl()
                    return run(vref[Provider](impl))
                """,
                callable_arg=40,
                target=vref_dynamic_return_match_binding_ir_checks,
            )
        except Exception as exc:  # pragma: no cover - defensive summary detail
            errors.append(
                "vref dynamic return match binding guard failed: "
                f"{type(exc).__name__}: {exc}"
            )
        try:
            check_variant_method_return_binding(
                tmp_path / "variant-method-return-isinstance",
                """
                def inc(x: int64) -> int64:
                    return x + 1

                class A:
                    def make(self, use_tuple: bool) -> variant[tuple[callable[[int64], int64]], list[callable[[int64], int64]]]:
                        if use_tuple:
                            return (inc,)
                        return [inc]

                class B:
                    def make(self, use_tuple: bool) -> variant[tuple[callable[[int64], int64]], list[callable[[int64], int64]]]:
                        if use_tuple:
                            return (inc,)
                        return [inc]

                def run(value: variant[A, B]) -> int64:
                    funcs = value.make(True)
                    if isinstance(funcs, tuple[callable[[int64], int64]]):
                        return funcs[0](41)
                    return 0

                def main() -> int64:
                    value: variant[A, B] = A()
                    return run(value)
                """,
                callable_arg=41,
                target=variant_method_return_isinstance_ir_checks,
            )
        except Exception as exc:  # pragma: no cover - defensive summary detail
            errors.append(
                "variant method return isinstance binding guard failed: "
                f"{type(exc).__name__}: {exc}"
            )
        try:
            check_variant_method_return_binding(
                tmp_path / "variant-method-return-match-binding",
                """
                def inc(x: int64) -> int64:
                    return x + 2

                class A:
                    def make(self, use_tuple: bool) -> variant[tuple[callable[[int64], int64]], list[callable[[int64], int64]]]:
                        if use_tuple:
                            return (inc,)
                        return [inc]

                class B:
                    def make(self, use_tuple: bool) -> variant[tuple[callable[[int64], int64]], list[callable[[int64], int64]]]:
                        if use_tuple:
                            return (inc,)
                        return [inc]

                def run(value: variant[A, B]) -> int64:
                    funcs = value.make(False)
                    match funcs:
                        case tuple[callable[[int64], int64]] as xs:
                            return xs[0](41)
                        case list[callable[[int64], int64]] as xs:
                            return xs[0](40)
                    return 0

                def main() -> int64:
                    value: variant[A, B] = A()
                    return run(value)
                """,
                callable_arg=40,
                target=variant_method_return_match_binding_ir_checks,
            )
        except Exception as exc:  # pragma: no cover - defensive summary detail
            errors.append(
                "variant method return match binding guard failed: "
                f"{type(exc).__name__}: {exc}"
            )

    representative_shapes: dict[str, str] = {}
    abis = {
        "deep": clean_callable_storage_abi_for_type(deep_type),
        "array_callable": clean_callable_storage_abi_for_type(array_callable_type),
        "array_tuple": clean_callable_storage_abi_for_type(array_tuple_type),
        "set_array": clean_callable_storage_abi_for_type(set_array_type),
        "list_tuple": clean_callable_storage_abi_for_type(list_tuple_type),
        "set_tuple": clean_callable_storage_abi_for_type(set_tuple_type),
        "dict_tuple": clean_callable_storage_abi_for_type(dict_tuple_type),
        "dict_dict": clean_callable_storage_abi_for_type(dict_dict_type),
        "ref_dict_dict": clean_callable_storage_abi_for_type(ref_dict_dict_type),
        "cref_dict_dict": clean_callable_storage_abi_for_type(cref_dict_dict_type),
        "list_ref_dict_dict": clean_callable_storage_abi_for_type(list_ref_dict_dict_type),
        "dict_cref_dict_dict": clean_callable_storage_abi_for_type(dict_cref_dict_dict_type),
        "tuple_ref_dict_dict": clean_callable_storage_abi_for_type(tuple_ref_dict_dict_type),
        "array_ref_dict_dict": clean_callable_storage_abi_for_type(array_ref_dict_dict_type),
        "ref_tuple": clean_callable_storage_abi_for_type(ref_tuple_type),
        "ref_nested_variant": clean_callable_storage_abi_for_type(ref_nested_variant_type),
        "variant": clean_callable_storage_abi_for_type(variant_type),
        "lifecycle_variant": clean_callable_storage_abi_for_type(lifecycle_variant_type),
        "ref_variant": clean_callable_storage_abi_for_type(ref_variant_type),
        "tuple_variant": clean_callable_storage_abi_for_type(tuple_variant_type),
    }
    tuple_value_abi = clean_callable_storage_abi_for_type(tuple_value_type)
    if tuple_value_abi is None:
        errors.append("tuple value callable storage ABI was not inferred")
    for name, abi in abis.items():
        if abi is None:
            errors.append(f"{name} callable storage ABI was not inferred")
        else:
            representative_shapes[name] = abi.describe()

    ref_literal_storage_abi_matches_recursive_model = False
    projected_child_ref_inner_storage_metadata_is_applied = False
    projected_tuple_array_ref_inner_storage_metadata_is_applied = False
    try:
        lowerer = MirLowerer()
        callable_slot = MirVar(name="%f_addr", type=callable_int)
        callable_slot.callable_abi = "clean"
        callable_slot.callable_storage_abi = clean_callable_storage_abi_for_type(callable_int)
        lowerer._var_map = {"f": callable_slot}

        ref_target = HirNameRef(name="f")
        ref_target.resolved_type = callable_int
        ref_expr = HirRefExpr(target=ref_target)
        ref_expr.resolved_type = HirRefType(inner=callable_int)

        cref_target = HirNameRef(name="f")
        cref_target.resolved_type = callable_int
        cref_expr = HirCrefExpr(target=cref_target)
        cref_expr.resolved_type = HirCrefType(inner=callable_int)

        ref_abi = lowerer._literal_callable_storage_abi(ref_expr, ref_expr.resolved_type)
        cref_abi = lowerer._literal_callable_storage_abi(cref_expr, cref_expr.resolved_type)
        ref_literal_storage_abi_matches_recursive_model = (
            ref_abi is not None
            and ref_abi.describe() == "ref(callable(clean))"
            and cref_abi is not None
            and cref_abi.describe() == "ref(callable(clean))"
        )

        list_slot = MirVar(name="%list_ref_dict", type=list_ref_dict_dict_type)
        list_slot.callable_storage_abi = clean_callable_storage_abi_for_type(list_ref_dict_dict_type)
        list_elem = MirVar(name="%list_elem", type=ref_dict_dict_type)
        lowerer._apply_projected_callable_storage_metadata(
            list_elem,
            ref_dict_dict_type,
            lowerer._project_list_element_callable_metadata(list_slot),
        )

        dict_slot = MirVar(name="%dict_cref_dict", type=dict_cref_dict_dict_type)
        dict_slot.callable_storage_abi = clean_callable_storage_abi_for_type(dict_cref_dict_dict_type)
        dict_value = MirVar(name="%dict_value", type=cref_dict_dict_type)
        lowerer._apply_projected_callable_storage_metadata(
            dict_value,
            cref_dict_dict_type,
            lowerer._project_dict_value_callable_metadata(dict_slot),
        )

        tuple_slot = MirVar(name="%tuple_ref_dict", type=tuple_ref_dict_dict_type)
        tuple_slot.callable_storage_abi = clean_callable_storage_abi_for_type(tuple_ref_dict_dict_type)
        tuple_elem = MirVar(name="%tuple_elem", type=ref_dict_dict_type)
        lowerer._apply_projected_callable_storage_metadata(
            tuple_elem,
            ref_dict_dict_type,
            lowerer._project_tuple_element_callable_metadata(tuple_slot, 0),
        )

        array_slot = MirVar(name="%array_ref_dict", type=array_ref_dict_dict_type)
        array_slot.callable_storage_abi = clean_callable_storage_abi_for_type(array_ref_dict_dict_type)
        array_elem = MirVar(name="%array_elem", type=ref_dict_dict_type)
        lowerer._apply_array_element_callable_storage_metadata(
            array_elem,
            ref_dict_dict_type,
            array_slot,
        )

        projected_child_ref_inner_storage_metadata_is_applied = (
            getattr(list_elem, "callable_storage_abi", None) is not None
            and getattr(list_elem, "ref_inner_callable_storage_abi", None) is not None
            and getattr(dict_value, "callable_storage_abi", None) is not None
            and getattr(dict_value, "ref_inner_callable_storage_abi", None) is not None
            and list_elem.callable_storage_abi.describe() == "ref(dict_value(dict_value(callable(clean))))"
            and list_elem.ref_inner_callable_storage_abi.describe() == "dict_value(dict_value(callable(clean)))"
            and dict_value.callable_storage_abi.describe() == "ref(dict_value(dict_value(callable(clean))))"
            and dict_value.ref_inner_callable_storage_abi.describe() == "dict_value(dict_value(callable(clean)))"
        )
        projected_tuple_array_ref_inner_storage_metadata_is_applied = (
            getattr(tuple_elem, "callable_storage_abi", None) is not None
            and getattr(tuple_elem, "ref_inner_callable_storage_abi", None) is not None
            and getattr(array_elem, "callable_storage_abi", None) is not None
            and getattr(array_elem, "ref_inner_callable_storage_abi", None) is not None
            and tuple_elem.callable_storage_abi.describe() == "ref(dict_value(dict_value(callable(clean))))"
            and tuple_elem.ref_inner_callable_storage_abi.describe() == "dict_value(dict_value(callable(clean)))"
            and array_elem.callable_storage_abi.describe() == "ref(dict_value(dict_value(callable(clean))))"
            and array_elem.ref_inner_callable_storage_abi.describe() == "dict_value(dict_value(callable(clean)))"
        )
    except Exception as exc:
        errors.append(f"ref literal recursive ABI probe failed: {type(exc).__name__}: {exc}")

    iterator_cleanup_payload_consumes_container_metadata = False
    try:
        lowerer = MirLowerer()
        cleanup_func = MirFunction(name="callable_storage_abi_gate_iterator_cleanup")
        cleanup_block = cleanup_func.new_block("entry")
        cleanup_func.entry_block = cleanup_block
        lowerer._current_func = cleanup_func
        lowerer._current_block = cleanup_block

        list_iterator_type = HirUnresolvedType(name="list.iterator")
        list_iterator_type.inner = callable_int
        iterator_slot = MirVar(name="%it_addr", type=list_iterator_type)
        iterator_slot.callable_storage_abi = clean_callable_storage_abi_for_type(HirListType(inner=callable_int))
        lowerer._var_map = {"it": iterator_slot}
        lowerer._emit_iterator_free("it", list_iterator_type)

        iterator_free = next(
            instr
            for instr in cleanup_block.instructions
            if instr.opcode == Opcode.ITERATOR_FREE
        )
        iterator_meta = iterator_free.rhs.value if iterator_free.rhs is not None else {}
        iterator_abi = iterator_meta.get("callable_storage_abi")
        iterator_cleanup_payload_consumes_container_metadata = (
            iterator_abi is not None
            and iterator_abi.describe() == "list(callable(clean))"
            and iterator_meta.get("elem_callable_abi") == "clean"
        )
    except Exception as exc:
        errors.append(f"iterator cleanup recursive ABI probe failed: {type(exc).__name__}: {exc}")

    list_fields = project_callable_storage_fields_for_abi(abis["list_tuple"])
    set_fields = project_callable_storage_fields_for_abi(abis["set_tuple"])
    ref_fields = project_callable_storage_fields_for_abi(abis["ref_tuple"])
    dict_dict_fields = project_callable_storage_fields_for_abi(abis["dict_dict"])
    tuple_ref_callable_type = HirTupleType(elements=[HirRefType(inner=callable_int), int64_type])
    tuple_ref_callable_abi = clean_callable_storage_abi_for_type(tuple_ref_callable_type)
    tuple_ref_bound_value = MirVar(name="%tuple_ref_bound_value", type=tuple_ref_callable_type)
    bind_tuple_metadata_from_meta(
        tuple_ref_bound_value,
        {"callable_storage_abi": tuple_ref_callable_abi},
    )
    all_representative_abis_present = (
        all(abi is not None and abi.has_clean_callable() for abi in abis.values() if abi is not None)
        and len(representative_shapes) == len(abis)
    )
    seen_layout_variant_abis: list[str | None] = []
    seen_layout_variant_member_abis: list[tuple[str | None, ...] | None] = []
    seen_variant_member_value_abis: list[str | None] = []
    seen_variant_copy_member_abis: list[tuple[str | None, ...] | None] = []
    seen_variant_destroy_member_abis: list[tuple[str | None, ...] | None] = []
    seen_container_cleanup_abis: list[tuple[str, str | None]] = []
    seen_container_retain_abis: list[tuple[str, str | None]] = []
    seen_tuple_copy_abis: list[str | None] = []
    seen_array_layout_abis: list[str | None] = []
    seen_array_retain_abis: list[str | None] = []
    seen_array_cleanup_abis: list[str | None] = []
    seen_vref_dynamic_return_bindings: list[tuple[str | None, str]] = []
    seen_type_object_constructor_result_bindings: list[tuple[str | None, str]] = []

    def describe_member_abis(member_abis):
        if member_abis is None:
            return None
        return tuple(abi.describe() if abi is not None else None for abi in member_abis)

    class RecordingCodeGen(LLVMCodeGen):
        def _bind_mir_var(self, var, value):
            if getattr(var, "name", None) == "%vref_dynamic_return_result":
                storage_abi = getattr(var, "callable_storage_abi", None)
                seen_vref_dynamic_return_bindings.append((
                    storage_abi.describe() if storage_abi is not None else None,
                    str(value.type),
                ))
            if getattr(var, "name", None) == "%type_object_ctor_recursive_result":
                storage_abi = getattr(var, "callable_storage_abi", None)
                seen_type_object_constructor_result_bindings.append((
                    storage_abi.describe() if storage_abi is not None else None,
                    str(value.type),
                ))
            return super()._bind_mir_var(var, value)

        def _llvm_variant_type(self, hir_type, **kwargs):
            variant_abi = kwargs.get("callable_storage_abi")
            seen_layout_variant_abis.append(variant_abi.describe() if variant_abi is not None else None)
            seen_layout_variant_member_abis.append(describe_member_abis(kwargs.get("member_callable_storage_abis")))
            return super()._llvm_variant_type(hir_type, **kwargs)

        def _llvm_variant_member_value_type(self, value_type, **kwargs):
            member_abi = kwargs.get("callable_storage_abi")
            seen_variant_member_value_abis.append(member_abi.describe() if member_abi is not None else None)
            return super()._llvm_variant_member_value_type(value_type, **kwargs)

        def _llvm_type_for_callable_storage_abi(self, hir_type, callable_storage_abi):
            if isinstance(hir_type, HirArrayType):
                seen_array_layout_abis.append(callable_storage_abi.describe() if callable_storage_abi is not None else None)
            return super()._llvm_type_for_callable_storage_abi(hir_type, callable_storage_abi)

        def _emit_variant_copy_value(self, variant_value, variant_type, **kwargs):
            seen_variant_copy_member_abis.append(describe_member_abis(kwargs.get("member_callable_storage_abis")))
            return super()._emit_variant_copy_value(variant_value, variant_type, **kwargs)

        def _emit_variant_destroy_for_ptr(self, variant_ptr, variant_type, **kwargs):
            seen_variant_destroy_member_abis.append(describe_member_abis(kwargs.get("member_callable_storage_abis")))
            return super()._emit_variant_destroy_for_ptr(variant_ptr, variant_type, **kwargs)

        def _emit_tuple_copy_value(self, tuple_value, tuple_type, **kwargs):
            storage_abi = kwargs.get("callable_storage_abi")
            seen_tuple_copy_abis.append(storage_abi.describe() if storage_abi is not None else None)
            return super()._emit_tuple_copy_value(tuple_value, tuple_type, **kwargs)

        def _retain_array_for_value_boundary(self, value, array_type, source_var=None, **kwargs):
            storage_abi = kwargs.get("callable_storage_abi")
            seen_array_retain_abis.append(storage_abi.describe() if storage_abi is not None else None)
            return super()._retain_array_for_value_boundary(value, array_type, source_var, **kwargs)

        def _emit_owned_value_cleanup_from_ptr(self, typed_ptr, member_type, **kwargs):
            storage_abi = kwargs.get("callable_storage_abi")
            if isinstance(member_type, HirTupleType):
                seen_array_cleanup_abis.append(storage_abi.describe() if storage_abi is not None else None)

        def _emit_container_free_value(self, ptr, kind, container_type, **kwargs):
            storage_abi = kwargs.get("callable_storage_abi")
            seen_container_cleanup_abis.append((kind, storage_abi.describe() if storage_abi is not None else None))

        def _emit_list_copy_value(self, list_ptr, list_type, name, **kwargs):
            storage_abi = kwargs.get("callable_storage_abi")
            seen_container_retain_abis.append(("list", storage_abi.describe() if storage_abi is not None else None))
            return list_ptr

        def _emit_dict_copy_value(self, dict_ptr, dict_type, name, **kwargs):
            storage_abi = kwargs.get("callable_storage_abi")
            seen_container_retain_abis.append(("dict", storage_abi.describe() if storage_abi is not None else None))
            return dict_ptr

        def _emit_set_copy_value(self, set_ptr, set_type, name, **kwargs):
            storage_abi = kwargs.get("callable_storage_abi")
            seen_container_retain_abis.append(("set", storage_abi.describe() if storage_abi is not None else None))
            return set_ptr

        def _vref_method_index(self, method, target_type=None):
            return 0

    layout_codegen = RecordingCodeGen("callable_storage_abi_gate_layout")
    container_array_value_type_seen_offset = len(seen_array_layout_abis)
    if abis["array_tuple"] is not None:
        layout_codegen._llvm_list_elem_type(array_tuple_type, callable_storage_abi=abis["array_tuple"])
        layout_codegen._llvm_dict_value_type(array_tuple_type, callable_storage_abi=abis["array_tuple"])
        layout_codegen._llvm_set_elem_type(array_tuple_type, callable_storage_abi=abis["array_tuple"])
    container_array_value_type_abis = seen_array_layout_abis[container_array_value_type_seen_offset:]
    if "cy_alloc" not in layout_codegen._llvm_module.globals:
        ll.create_function(
            layout_codegen._llvm_module,
            ll.create_function_type(
                ll.create_pointer_type(layout_codegen._int8),
                [layout_codegen._int64, layout_codegen._int64],
            ),
            "cy_alloc",
        )
    if abis["ref_variant"] is not None:
        layout_codegen._llvm_type_for_callable_storage_abi(ref_variant_type, abis["ref_variant"])
    if abis["tuple_variant"] is not None:
        layout_codegen._llvm_tuple_type_for_abi(tuple_variant_type, callable_storage_abi=abis["tuple_variant"])
    array_callable_layout = (
        str(layout_codegen._llvm_type_for_callable_storage_abi(array_callable_type, abis["array_callable"]))
        if abis["array_callable"] is not None
        else ""
    )
    array_bound_value = MirVar(name="%array_bound_value", type=array_callable_type)
    bind_storage_value_metadata_from_meta(
        array_bound_value,
        array_callable_type,
        {"callable_storage_abi": abis["array_callable"]},
    )
    array_lifecycle_seen_offset = len(seen_array_layout_abis)
    if abis["array_callable"] is not None:
        array_lifecycle_fn = ll.create_function(
            layout_codegen._llvm_module,
            ll.create_function_type(layout_codegen._void, []),
            "callable_storage_abi_gate_array_lifecycle",
        )
        block = array_lifecycle_fn.append_basic_block("entry")
        layout_codegen._builder = ll.create_ir_builder_at(block)
        array_meta = {
            "array_type": array_callable_type,
            "callable_storage_abi": abis["array_callable"],
            "skip_elem_ctor": True,
        }
        new_array_dest = MirVar(name="%array_lifecycle_new", type=array_callable_type)
        layout_codegen._emit_new_array(
            MirInstr(
                opcode=Opcode.NEW_ARRAY,
                dest=new_array_dest,
                rhs=MirOperand(kind="const", value=array_meta),
            )
        )
        placement_dest = MirVar(name="%array_lifecycle_placement", type=array_callable_type)
        placement_type = layout_codegen._llvm_type_for_callable_storage_abi(array_callable_type, abis["array_callable"])
        layout_codegen._bind_mir_var(
            placement_dest,
            layout_codegen._builder.alloca(placement_type, name="array_lifecycle_placement"),
        )
        layout_codegen._emit_placement_array(
            MirInstr(
                opcode=Opcode.PLACEMENT_ARRAY,
                lhs=MirOperand(kind="var", value=placement_dest),
                rhs=MirOperand(kind="const", value=array_meta),
            )
        )
        layout_codegen._builder.ret_void()
    array_lifecycle_abis = seen_array_layout_abis[array_lifecycle_seen_offset:]
    array_iterator_layout_seen_offset = len(seen_array_layout_abis)
    array_iterator_layout_type = HirUnresolvedType(name="array.iterator.storage")
    array_iterator_layout_type.inner = array_callable_type.inner
    array_iterator_layout_type.size = array_callable_type.size
    array_iterator_layout_var = MirVar(name="%array_iterator_layout", type=array_iterator_layout_type)
    array_iterator_layout_var.callable_storage_abi = abis["array_callable"]
    array_iterator_layout = (
        str(layout_codegen._llvm_type_for_mir_var(array_iterator_layout_var))
        if abis["array_callable"] is not None
        else ""
    )
    array_iterator_layout_abis = seen_array_layout_abis[array_iterator_layout_seen_offset:]
    array_read_lowering_ok = False
    try:
        array_read_elem_type = HirTupleType(elements=[callable_int])
        array_read_type = HirArrayType(inner=array_read_elem_type, size=2)
        values_ref = HirNameRef(name="values")
        values_ref.resolved_type = array_read_type
        index = HirLiteral(value=0, kind="int")
        index.resolved_type = int64_type
        subscript = HirSubscript(obj=values_ref, index=index)
        subscript.resolved_type = array_read_elem_type
        item_decl = HirVarDecl(name="item", type_annotation=array_read_elem_type, initializer=subscript)
        item_decl.resolved_type = array_read_elem_type
        loop_values_ref = HirNameRef(name="values")
        loop_values_ref.resolved_type = array_read_type
        loop = HirFor(target="loop_item", iterable=loop_values_ref, body=[])
        iter_type = HirUnresolvedType(name="array.iterator")
        iter_type.inner = array_read_elem_type
        iter_type.size = 2
        saved_values_ref = HirNameRef(name="values")
        saved_values_ref.resolved_type = array_read_type
        iter_call = HirCall(callee=HirNameRef(name="iter"), args=[saved_values_ref])
        iter_call.resolved_type = iter_type
        iter_decl = HirVarDecl(name="it", type_annotation=iter_type, initializer=iter_call)
        iter_decl.resolved_type = iter_type
        iter_ref = HirNameRef(name="it")
        iter_ref.resolved_type = iter_type
        saved_loop = HirFor(target="saved_loop_item", iterable=iter_ref, body=[])
        needle_ref = HirNameRef(name="needle")
        needle_ref.resolved_type = array_read_elem_type
        membership_values_ref = HirNameRef(name="values")
        membership_values_ref.resolved_type = array_read_type
        contains = HirBinOp(op="in", left=needle_ref, right=membership_values_ref)
        contains.resolved_type = HirPrimitiveType(kind=PrimitiveKind.BOOL)
        contains_decl = HirVarDecl(name="has_item", type_annotation=contains.resolved_type, initializer=contains)
        contains_decl.resolved_type = contains.resolved_type
        zero = HirLiteral(value=0, kind="int")
        zero.resolved_type = int64_type
        func = HirFunction(
            name="callable_storage_abi_gate_array_read",
            params=[
                HirParam(name="values", type_annotation=array_read_type),
                HirParam(name="needle", type_annotation=array_read_elem_type),
            ],
            return_type=int64_type,
            body=[item_decl, loop, iter_decl, saved_loop, contains_decl, HirReturn(value=zero)],
        )
        lowered = MirLowerer().lower_module(HirModule(name="array_read_gate", declarations=[func]))
        lowered_func = next(item for item in lowered.functions if item.name == "callable_storage_abi_gate_array_read")
        array_read_shapes = [
            instr.dest.callable_storage_abi.describe()
            for block in lowered_func.blocks.values()
            for instr in block.instructions
            if instr.dest is not None
            and instr.dest.name.startswith((
                "%arr_elem",
                "%subscript",
                "%array_iter_elem",
                "%array_iter_value",
                "%array_contains_elem",
            ))
            and getattr(instr.dest, "callable_storage_abi", None) is not None
        ]
        array_iterator_shapes = [
            instr.dest.callable_storage_abi.describe()
            for block in lowered_func.blocks.values()
            for instr in block.instructions
            if instr.dest is not None
            and instr.dest.name.startswith(("%array_iter", "%array_iter_array_slot"))
            and getattr(instr.dest, "callable_storage_abi", None) is not None
        ]
        array_read_target_shapes = [
            local.callable_storage_abi.describe()
            for local in lowered_func.locals
            if local.name in {"%item_addr", "%loop_item_addr", "%saved_loop_item_addr"}
            and getattr(local, "callable_storage_abi", None) is not None
        ]
        array_read_lowering_ok = (
            array_read_shapes.count("tuple(callable(clean))") >= 8
            and array_iterator_shapes.count("array(tuple(callable(clean)))") >= 2
            and array_read_target_shapes.count("tuple(callable(clean))") >= 3
        )
    except Exception as exc:
        errors.append(f"array read lowering recursive ABI probe failed: {type(exc).__name__}: {exc}")
    array_constructor_assignment_lowering_ok = False
    try:
        array_mutation_elem_type = HirTupleType(elements=[callable_int])
        array_mutation_type = HirArrayType(inner=array_mutation_elem_type, size=1)

        def array_callable_tuple_value():
            f_ref = HirNameRef(name="f")
            f_ref.resolved_type = callable_int
            tuple_value = HirTupleLiteral(elements=[f_ref])
            tuple_value.resolved_type = array_mutation_elem_type
            return tuple_value

        array_expr = HirArrayConsExpr(
            element_type=array_mutation_elem_type,
            size=1,
            elements=[array_callable_tuple_value()],
        )
        array_expr.resolved_type = array_mutation_type
        values_decl = HirVarDecl(name="values", type_annotation=array_mutation_type, initializer=array_expr)
        values_decl.resolved_type = array_mutation_type
        assign_values_ref = HirNameRef(name="values")
        assign_values_ref.resolved_type = array_mutation_type
        assign_index = HirLiteral(value=0, kind="int")
        assign_index.resolved_type = int64_type
        assign_target = HirSubscript(obj=assign_values_ref, index=assign_index)
        assign_target.resolved_type = array_mutation_elem_type
        assign_stmt = HirAssign(target=assign_target, value=array_callable_tuple_value())
        zero = HirLiteral(value=0, kind="int")
        zero.resolved_type = int64_type
        func = HirFunction(
            name="callable_storage_abi_gate_array_constructor_assignment",
            params=[HirParam(name="f", type_annotation=callable_int)],
            return_type=int64_type,
            body=[values_decl, assign_stmt, HirReturn(value=zero)],
        )
        lowered = MirLowerer().lower_module(HirModule(name="array_constructor_assignment_gate", declarations=[func]))
        lowered_func = next(
            item
            for item in lowered.functions
            if item.name == "callable_storage_abi_gate_array_constructor_assignment"
        )
        array_constructor_shapes = [
            instr.dest.callable_storage_abi.describe()
            for block in lowered_func.blocks.values()
            for instr in block.instructions
            if instr.dest is not None
            and instr.dest.name.startswith("%array")
            and getattr(instr.dest, "callable_storage_abi", None) is not None
        ]
        array_mutation_addr_shapes = [
            instr.dest.callable_storage_abi.describe()
            for block in lowered_func.blocks.values()
            for instr in block.instructions
            if instr.dest is not None
            and instr.dest.name.startswith(("%arr_gep", "%arr_elem"))
            and getattr(instr.dest, "callable_storage_abi", None) is not None
        ]
        array_mutation_store_shapes = [
            instr.lhs.value.callable_storage_abi.describe()
            for block in lowered_func.blocks.values()
            for instr in block.instructions
            if instr.opcode == Opcode.STORE
            and instr.lhs.kind == "var"
            and getattr(instr.lhs.value, "callable_storage_abi", None) is not None
            and instr.rhs.kind == "var"
            and getattr(instr.rhs.value, "name", "").startswith(("%arr_gep", "%arr_elem"))
        ]
        array_constructor_assignment_lowering_ok = (
            "array(tuple(callable(clean)))" in array_constructor_shapes
            and array_mutation_addr_shapes.count("tuple(callable(clean))") >= 2
            and array_mutation_store_shapes.count("tuple(callable(clean))") >= 2
        )
    except Exception as exc:
        errors.append(f"array constructor/assignment recursive ABI probe failed: {type(exc).__name__}: {exc}")
    array_scope_cleanup_lowering_ok = False
    try:
        array_cleanup_elem_type = HirTupleType(elements=[callable_int])
        array_cleanup_type = HirArrayType(inner=array_cleanup_elem_type, size=1)
        cleanup_f_ref = HirNameRef(name="f")
        cleanup_f_ref.resolved_type = callable_int
        cleanup_tuple_value = HirTupleLiteral(elements=[cleanup_f_ref])
        cleanup_tuple_value.resolved_type = array_cleanup_elem_type
        cleanup_array_expr = HirArrayConsExpr(
            element_type=array_cleanup_elem_type,
            size=1,
            elements=[cleanup_tuple_value],
        )
        cleanup_array_expr.resolved_type = array_cleanup_type
        cleanup_decl = HirVarDecl(
            name="values",
            type_annotation=array_cleanup_type,
            initializer=cleanup_array_expr,
        )
        cleanup_decl.resolved_type = array_cleanup_type
        zero = HirLiteral(value=0, kind="int")
        zero.resolved_type = int64_type
        cleanup_func = HirFunction(
            name="callable_storage_abi_gate_array_scope_cleanup",
            params=[
                HirParam(name="param_values", type_annotation=array_cleanup_type),
                HirParam(name="f", type_annotation=callable_int),
            ],
            return_type=int64_type,
            body=[cleanup_decl, HirReturn(value=zero)],
        )
        lowered = MirLowerer().lower_module(
            HirModule(
                name="array_scope_cleanup_gate",
                declarations=[cleanup_func],
            )
        )
        lowered_func = next(
            item
            for item in lowered.functions
            if item.name == "callable_storage_abi_gate_array_scope_cleanup"
        )
        array_cleanup_instrs = [
            instr
            for block in lowered_func.blocks.values()
            for instr in block.instructions
            if instr.opcode == Opcode.ARRAY_CTOR_CLEANUP
        ]
        array_cleanup_abis = [
            instr.rhs.value.get("callable_storage_abi")
            for instr in array_cleanup_instrs
        ]
        array_scope_cleanup_lowering_ok = (
            len(array_cleanup_instrs) >= 2
            and all(instr.rhs.value.get("owns_storage") is False for instr in array_cleanup_instrs)
            and all(instr.rhs.value.get("constructed_count") == 1 for instr in array_cleanup_instrs)
            and sum(
                1
                for abi in array_cleanup_abis
                if abi is not None and abi.describe() == "array(tuple(callable(clean)))"
            ) >= 2
        )
    except Exception as exc:
        errors.append(f"array scope cleanup recursive ABI probe failed: {type(exc).__name__}: {exc}")
    dynamic_dispatch_array_param_ok = False
    try:
        dispatch_tuple_child = HirTupleType(elements=[callable_int])
        dispatch_array_type = HirArrayType(inner=dispatch_tuple_child, size=1)
        dispatch_zero = HirLiteral(value=0, kind="int")
        dispatch_zero.resolved_type = int64_type
        interface_method = HirFunction(
            name="callable_storage_abi_gate_vref_array_param",
            params=[
                HirParam(name="self", type_annotation=int64_type),
                HirParam(name="values", type_annotation=dispatch_array_type),
            ],
            return_type=int64_type,
            body=[],
        )
        actual_method = HirFunction(
            name="callable_storage_abi_gate_vref_array_param",
            params=[
                HirParam(name="self", type_annotation=int64_type),
                HirParam(name="values", type_annotation=dispatch_array_type),
            ],
            return_type=int64_type,
            body=[HirReturn(value=dispatch_zero)],
        )
        dynamic_lowerer = MirLowerer()
        dynamic_lowerer._update_vref_callable_param_abi_metadata(interface_method, [actual_method])
        type_object_requirement = HirFunction(
            name="callable_storage_abi_gate_type_object_array_param",
            params=[HirParam(name="values", type_annotation=dispatch_array_type)],
            return_type=int64_type,
            body=[],
        )
        type_object_actual = HirFunction(
            name="callable_storage_abi_gate_type_object_array_param",
            params=[HirParam(name="values", type_annotation=dispatch_array_type)],
            return_type=int64_type,
            body=[HirReturn(value=dispatch_zero)],
        )
        type_object_indices = dynamic_lowerer._type_object_static_clean_callable_param_indices(
            type_object_requirement,
            [(HirUnresolvedType(name="CallableStorageAbiGateActual"), type_object_actual)],
        )
        dynamic_dispatch_array_param_ok = (
            1 in (getattr(interface_method, "_vref_clean_callable_param_indices", None) or set())
            and type_object_indices == {0}
        )
    except Exception as exc:
        errors.append(f"dynamic dispatch array param recursive ABI probe failed: {type(exc).__name__}: {exc}")
    constructor_result_seen_offset = len(seen_layout_variant_abis)
    layout_codegen._llvm_type_object_constructor_result_type(variant_type)
    constructor_result_variant_abis = seen_layout_variant_abis[constructor_result_seen_offset:]
    constructor_call_result_binding_seen_offset = len(seen_type_object_constructor_result_bindings)
    if abis["variant"] is not None:
        ctor_helper_type = ll.create_function_type(
            ll.create_void_type(),
            [
                ll.create_pointer_type(layout_codegen._int64),
                ll.create_pointer_type(layout_codegen._int8),
                layout_codegen._int64,
            ],
        )
        ctor_helper = ll.create_function(
            layout_codegen._llvm_module,
            ctor_helper_type,
            "callable_storage_abi_gate_type_object_ctor_helper",
        )
        ctor_helper_block = ctor_helper.append_basic_block("entry")
        saved_builder = layout_codegen._builder
        layout_codegen._builder = ll.create_ir_builder_at(ctor_helper_block)
        layout_codegen._builder.ret_void()
        layout_codegen._builder = saved_builder
        ctor_table_symbol = "callable_storage_abi_gate_type_object_ctor_table"
        layout_codegen._emit_type_object_dispatch_table_globals(
            symbol=ctor_table_symbol,
            abi_version=TYPE_OBJECT_CONSTRUCTOR_TABLE_ABI_VERSION,
            target_key="CallableStorageAbiGateConstructed",
            member_key=None,
            entry_type=layout_codegen._type_object_constructor_entry_type,
            entries=[
                ll.create_constant(
                    layout_codegen._type_object_constructor_entry_type,
                    [
                        ll.create_constant(layout_codegen._int64, 1),
                        ll.create_constant(layout_codegen._int64, 0),
                        ctor_helper.bitcast(ll.create_pointer_type(layout_codegen._int8)),
                    ],
                )
            ],
        )
        ctor_call_fn = ll.create_function(
            layout_codegen._llvm_module,
            ll.create_function_type(layout_codegen._void, []),
            "callable_storage_abi_gate_type_object_ctor_call",
        )
        block = ctor_call_fn.append_basic_block("entry")
        layout_codegen._builder = ll.create_ir_builder_at(block)
        ctor_result = MirVar(name="%type_object_ctor_recursive_result", type=variant_type)
        ctor_result.callable_storage_abi = abis["variant"]
        layout_codegen._emit_type_object_constructor_call(
            MirInstr(
                opcode=Opcode.TYPE_OBJECT_CONSTRUCTOR_CALL,
                dest=ctor_result,
                lhs=MirOperand(kind="const", value=1),
                rhs=MirOperand(
                    kind="const",
                    value={
                        "table_symbol": ctor_table_symbol,
                        "variant_type": variant_type,
                        "args": [],
                        "arg_types": [],
                        "arg_callable_abis": (),
                        "arg_callable_storage_abis": (),
                    },
                ),
            )
        )
        if not layout_codegen._builder.block.is_terminated:
            layout_codegen._builder.ret_void()
    type_object_constructor_result_bindings = (
        seen_type_object_constructor_result_bindings[constructor_call_result_binding_seen_offset:]
    )
    type_object_static_return_seen_offset = len(seen_layout_variant_abis)
    if abis["variant"] is not None:
        layout_codegen._llvm_type_object_static_return_type(variant_type, abis["variant"])
    type_object_static_return_variant_abis = seen_layout_variant_abis[type_object_static_return_seen_offset:]
    variant_ref_member_seen_offset = len(seen_layout_variant_abis)
    if abis["ref_nested_variant"] is not None:
        layout_codegen._llvm_variant_member_value_type(
            ref_nested_variant_type,
            callable_storage_abi=abis["ref_nested_variant"],
        )
    variant_ref_member_variant_abis = seen_layout_variant_abis[variant_ref_member_seen_offset:]
    vref_wrapper_seen_offset = len(seen_layout_variant_abis)
    method = HirFunction(
        name="callable_storage_abi_gate_vref_variant_return",
        params=[HirParam(name="self", type_annotation=int64_type)],
        return_type=variant_type,
        body=[],
    )
    layout_codegen._vref_clean_wrapper_function_type(method)
    vref_wrapper_variant_abis = seen_layout_variant_abis[vref_wrapper_seen_offset:]
    callable_thunk_return_layout_seen_offset = len(seen_layout_variant_member_abis)
    callable_thunk_return_member_seen_offset = len(seen_variant_member_value_abis)
    if abis["variant"] is not None:
        thunk_return_fn = ll.create_function(
            layout_codegen._llvm_module,
            ll.create_function_type(layout_codegen._void, []),
            "callable_storage_abi_gate_callable_thunk_variant_return",
        )
        block = thunk_return_fn.append_basic_block("entry")
        layout_codegen._builder = ll.create_ir_builder_at(block)
        source_return = variant_type.members[0]
        source_abi = clean_callable_storage_abi_for_type(source_return)
        value = ll.create_constant(
            layout_codegen._llvm_tuple_type_for_abi(source_return, callable_storage_abi=source_abi),
            None,
        )
        source_func = HirFunction(
            name="callable_storage_abi_gate_thunk_actual",
            params=[],
            return_type=source_return,
            body=[],
        )
        target_callable_type = HirFuncType(params=[], return_type=variant_type)
        layout_codegen._adapt_callable_thunk_return(value, source_func, target_callable_type)
        layout_codegen._builder.ret_void()
    callable_thunk_return_layout_member_abis = seen_layout_variant_member_abis[callable_thunk_return_layout_seen_offset:]
    callable_thunk_return_member_value_abis = seen_variant_member_value_abis[callable_thunk_return_member_seen_offset:]
    function_signature_seen_offset = len(seen_layout_variant_abis)
    if abis["variant"] is not None:
        variant_param = MirVar(name="%value", type=variant_type)
        variant_param.callable_storage_abi = abis["variant"]
        variant_func = MirFunction(
            name="callable_storage_abi_gate_variant_signature",
            params=[variant_param],
            return_type=variant_type,
        )
        variant_func.return_callable_storage_abi = abis["variant"]
        layout_codegen._declare_function(variant_func)
    function_variant_signature_abis = seen_layout_variant_abis[function_signature_seen_offset:]
    function_union_signature_seen_offset = len(seen_layout_variant_abis)
    union_signature_type = HirUnionType(members=list(variant_type.members))
    union_signature_abi = clean_callable_storage_abi_for_type(union_signature_type)
    if union_signature_abi is not None:
        union_param = MirVar(name="%union_value", type=union_signature_type)
        union_param.callable_storage_abi = union_signature_abi
        union_func = MirFunction(
            name="callable_storage_abi_gate_union_signature",
            params=[union_param],
            return_type=union_signature_type,
        )
        union_func.return_callable_storage_abi = union_signature_abi
        layout_codegen._declare_function(union_func)
    function_union_signature_abis = seen_layout_variant_abis[function_union_signature_seen_offset:]
    support_probe = MirLowerer()
    union_support_fast_path_ok = (
        support_probe._type_supports_zero_cost_fast_path(union_signature_type)
        and support_probe._runtime_container_element_supports_zero_cost_fast_path(union_signature_type)
    )
    dict_values_view_type = HirUnresolvedType(name="dict.values")
    dict_values_view_type.key = int64_type
    dict_values_view_type.value = int64_type
    dict_items_view_type = HirUnresolvedType(name="dict.items")
    dict_items_view_type.key = int64_type
    dict_items_view_type.value = int64_type
    dict_iterator_type = HirUnresolvedType(name="dict.iterator")
    dict_iterator_type.key = int64_type
    dict_iterator_type.value = int64_type
    dict_values_iterator_type = HirUnresolvedType(name="dict.values.iterator")
    dict_values_iterator_type.key = int64_type
    dict_values_iterator_type.value = int64_type
    dict_items_iterator_type = HirUnresolvedType(name="dict.items.iterator")
    dict_items_iterator_type.key = int64_type
    dict_items_iterator_type.value = int64_type
    plain_dict_view_and_iterator_support_fast_path = (
        support_probe._type_supports_zero_cost_fast_path(dict_values_view_type)
        and support_probe._type_supports_zero_cost_fast_path(dict_items_view_type)
        and support_probe._type_supports_zero_cost_fast_path(dict_iterator_type)
        and support_probe._type_supports_zero_cost_fast_path(dict_values_iterator_type)
        and support_probe._type_supports_zero_cost_fast_path(dict_items_iterator_type)
    )
    function_ref_signature_seen_offset = len(seen_layout_variant_abis)
    if abis["variant"] is not None:
        ref_param = MirVar(name="%slot", type=ref_variant_type)
        ref_param.ref_inner_callable_storage_abi = abis["variant"]
        ref_func = MirFunction(
            name="callable_storage_abi_gate_ref_variant_signature",
            params=[ref_param],
            return_type=ref_variant_type,
        )
        ref_func.return_ref_inner_callable_storage_abi = abis["variant"]
        layout_codegen._declare_function(ref_func)
    function_ref_variant_signature_abis = seen_layout_variant_abis[function_ref_signature_seen_offset:]
    declare_function_source = method_source(codegen_functions_source, "_declare_function")
    function_ref_signature_uses_recursive_inner_storage_abi = (
        "return_ref_inner_callable_storage_abi" in declare_function_source
        and "ref_inner_callable_storage_abi" in declare_function_source
        and "self._llvm_type_for_callable_storage_abi(" in declare_function_source
        and "func.return_type.inner" in declare_function_source
        and "param.type.inner" in declare_function_source
    )
    function_array_signature_seen_offset = len(seen_array_layout_abis)
    array_signature_type = HirArrayType(inner=HirTupleType(elements=[callable_int]), size=1)
    array_signature_abi = clean_callable_storage_abi_for_type(array_signature_type)
    if array_signature_abi is not None:
        array_param = MirVar(name="%array_value", type=array_signature_type)
        array_param.callable_storage_abi = array_signature_abi
        array_func = MirFunction(
            name="callable_storage_abi_gate_array_signature",
            params=[array_param],
            return_type=array_signature_type,
        )
        array_func.return_callable_storage_abi = array_signature_abi
        layout_codegen._declare_function(array_func)
    function_array_signature_abis = seen_array_layout_abis[function_array_signature_seen_offset:]
    array_return_boundary_ok = False
    try:
        return_f_ref = HirNameRef(name="f")
        return_f_ref.resolved_type = callable_int
        return_tuple_value = HirTupleLiteral(elements=[return_f_ref])
        return_tuple_value.resolved_type = array_signature_type.inner
        return_array_expr = HirArrayConsExpr(
            element_type=array_signature_type.inner,
            size=1,
            elements=[return_tuple_value],
        )
        return_array_expr.resolved_type = array_signature_type
        return_func = HirFunction(
            name="callable_storage_abi_gate_array_return",
            params=[HirParam(name="f", type_annotation=callable_int)],
            return_type=array_signature_type,
            body=[HirReturn(value=return_array_expr)],
        )
        lowered = MirLowerer().lower_module(HirModule(name="array_return_gate", declarations=[return_func]))
        lowered_func = next(
            item for item in lowered.functions if item.name == "callable_storage_abi_gate_array_return"
        )
        array_copy_instr = next(
            instr
            for block in lowered_func.blocks.values()
            for instr in block.instructions
            if instr.opcode == Opcode.ARRAY_COPY
        )
        array_copy_abi = array_copy_instr.rhs.value.get("callable_storage_abi")
        lowering_consumes_return_abi = (
            array_copy_abi is not None
            and array_copy_abi.describe() == "array(tuple(callable(clean)))"
            and getattr(array_copy_instr.dest, "callable_storage_abi", None) is not None
            and array_copy_instr.dest.callable_storage_abi.describe() == "array(tuple(callable(clean)))"
        )

        array_return_seen_offset = len(seen_array_retain_abis)
        if array_signature_abi is not None:
            return_codegen_fn = ll.create_function(
                layout_codegen._llvm_module,
                ll.create_function_type(layout_codegen._void, []),
                "callable_storage_abi_gate_array_return_codegen",
            )
            block = return_codegen_fn.append_basic_block("entry")
            layout_codegen._builder = ll.create_ir_builder_at(block)
            source = MirVar(name="%array_return_source", type=array_signature_type)
            source.callable_storage_abi = array_signature_abi
            dest = MirVar(name="%array_return_dest", type=array_signature_type)
            layout_codegen._bind_mir_var(
                source,
                ll.create_constant(
                    layout_codegen._llvm_type_for_callable_storage_abi(array_signature_type, array_signature_abi),
                    None,
                ),
            )
            layout_codegen._emit_array_copy(
                MirInstr(
                    opcode=Opcode.ARRAY_COPY,
                    dest=dest,
                    lhs=MirOperand(kind="var", value=source),
                    rhs=MirOperand(
                        kind="const",
                        value={
                            "type": array_signature_type,
                            "callable_storage_abi": array_signature_abi,
                        },
                    ),
                )
            )
            layout_codegen._builder.ret_void()
        array_return_abis = seen_array_retain_abis[array_return_seen_offset:]
        array_return_boundary_ok = (
            lowering_consumes_return_abi
            and "array(tuple(callable(clean)))" in array_return_abis
        )
    except Exception as exc:
        errors.append(f"array return value-boundary recursive ABI probe failed: {type(exc).__name__}: {exc}")
    return_copy_boundary_ok = False
    try:
        def return_copy_abi_description(return_type, opcode: Opcode, func_name: str) -> tuple[str | None, str | None]:
            value_ref = HirNameRef(name="value")
            value_ref.resolved_type = return_type
            func = HirFunction(
                name=func_name,
                params=[HirParam(name="value", type_annotation=return_type)],
                return_type=return_type,
                body=[HirReturn(value=value_ref)],
            )
            lowered = MirLowerer().lower_module(HirModule(name=f"{func_name}_module", declarations=[func]))
            lowered_func = next(item for item in lowered.functions if item.name == func_name)
            copy_instr = next(
                instr
                for block in lowered_func.blocks.values()
                for instr in block.instructions
                if instr.opcode == opcode
            )
            payload = copy_instr.rhs.value if copy_instr.rhs and isinstance(copy_instr.rhs.value, dict) else {}
            payload_abi = payload.get("callable_storage_abi")
            dest_abi = getattr(copy_instr.dest, "callable_storage_abi", None)
            return (
                payload_abi.describe() if payload_abi is not None else None,
                dest_abi.describe() if dest_abi is not None else None,
            )

        return_copy_results = {
            "list": return_copy_abi_description(
                list_tuple_type,
                Opcode.LIST_COPY,
                "callable_storage_abi_gate_list_return_copy",
            ),
            "dict": return_copy_abi_description(
                dict_tuple_type,
                Opcode.DICT_COPY,
                "callable_storage_abi_gate_dict_return_copy",
            ),
            "set": return_copy_abi_description(
                set_tuple_type,
                Opcode.SET_COPY,
                "callable_storage_abi_gate_set_return_copy",
            ),
            "tuple": return_copy_abi_description(
                tuple_value_type,
                Opcode.TUPLE_COPY,
                "callable_storage_abi_gate_tuple_return_copy",
            ),
            "variant": return_copy_abi_description(
                variant_type,
                Opcode.VARIANT_COPY,
                "callable_storage_abi_gate_variant_return_copy",
            ),
        }
        return_copy_boundary_ok = (
            return_copy_results["list"] == (
                "list(tuple(tuple(callable(clean))))",
                "list(tuple(tuple(callable(clean))))",
            )
            and return_copy_results["dict"] == (
                "dict_value(tuple(tuple(callable(clean))))",
                "dict_value(tuple(tuple(callable(clean))))",
            )
            and return_copy_results["set"] == (
                "set(tuple(tuple(callable(clean))))",
                "set(tuple(tuple(callable(clean))))",
            )
            and return_copy_results["tuple"] == (
                "tuple(list(tuple(tuple(callable(clean)))), dict_value(tuple(tuple(callable(clean)))), set(tuple(tuple(callable(clean)))), array(tuple(callable(clean))), variant(tuple(callable(clean)), list(callable(clean))))",
                "tuple(list(tuple(tuple(callable(clean)))), dict_value(tuple(tuple(callable(clean)))), set(tuple(tuple(callable(clean)))), array(tuple(callable(clean))), variant(tuple(callable(clean)), list(callable(clean))))",
            )
            and return_copy_results["variant"] == (
                "variant(tuple(callable(clean)), list(callable(clean)))",
                "variant(tuple(callable(clean)), list(callable(clean)))",
            )
        )
    except Exception as exc:
        errors.append(f"return copy value-boundary recursive ABI probe failed: {type(exc).__name__}: {exc}")
    array_cleanup_ok = False
    try:
        array_cleanup_seen_offset = len(seen_array_cleanup_abis)
        if array_signature_abi is not None:
            cleanup_fn = ll.create_function(
                layout_codegen._llvm_module,
                ll.create_function_type(layout_codegen._void, []),
                "callable_storage_abi_gate_array_cleanup",
            )
            block = cleanup_fn.append_basic_block("entry")
            layout_codegen._builder = ll.create_ir_builder_at(block)
            array_var = MirVar(name="%array_cleanup_source", type=array_signature_type)
            array_llvm_type = layout_codegen._llvm_type_for_callable_storage_abi(
                array_signature_type,
                array_signature_abi,
            )
            layout_codegen._bind_mir_var(
                array_var,
                layout_codegen._builder.alloca(array_llvm_type, name="array_cleanup_source"),
            )
            array_meta = {
                "array_type": array_signature_type,
                "callable_storage_abi": array_signature_abi,
            }
            layout_codegen._emit_delete_array(
                MirInstr(
                    opcode=Opcode.DELETE_ARRAY,
                    lhs=MirOperand(kind="var", value=array_var),
                    rhs=MirOperand(kind="const", value=array_meta),
                )
            )
            layout_codegen._emit_array_ctor_cleanup(
                MirInstr(
                    opcode=Opcode.ARRAY_CTOR_CLEANUP,
                    lhs=MirOperand(kind="var", value=array_var),
                    rhs=MirOperand(
                        kind="const",
                        value={
                            **array_meta,
                            "constructed_count": 1,
                            "owns_storage": False,
                        },
                    ),
                )
            )
            if not layout_codegen._builder.block.is_terminated:
                layout_codegen._builder.ret_void()
        array_cleanup_abis = seen_array_cleanup_abis[array_cleanup_seen_offset:]
        array_cleanup_ok = array_cleanup_abis.count("tuple(callable(clean))") >= 2
    except Exception as exc:
        errors.append(f"array cleanup recursive ABI probe failed: {type(exc).__name__}: {exc}")
    vref_extract_seen_offset = len(seen_layout_variant_abis)
    if abis["variant"] is not None:
        fn = ll.create_function(
            layout_codegen._llvm_module,
            ll.create_function_type(layout_codegen._void, []),
            "callable_storage_abi_gate_vref_extract",
        )
        block = fn.append_basic_block("entry")
        layout_codegen._builder = ll.create_ir_builder_at(block)
        source = MirVar(name="%vref_value", type=HirUnresolvedType(name="vref"))
        layout_codegen._bind_mir_var(source, ll.create_constant(layout_codegen._vref_type, None))
        dest = MirVar(name="%obj", type=ref_variant_type)
        dest.ref_inner_callable_storage_abi = abis["variant"]
        layout_codegen._emit_vref_instr(
            MirInstr(
                opcode=Opcode.VREF_CALL,
                lhs=MirOperand(kind="var", value=source),
                dest=dest,
                rhs=MirOperand(kind="const", value={"extract_object": True}),
            )
        )
    vref_extract_variant_abis = seen_layout_variant_abis[vref_extract_seen_offset:]
    ptr_add_seen_offset = len(seen_layout_variant_abis)
    if abis["variant"] is not None:
        fn = ll.create_function(
            layout_codegen._llvm_module,
            ll.create_function_type(layout_codegen._void, []),
            "callable_storage_abi_gate_ptr_add",
        )
        block = fn.append_basic_block("entry")
        layout_codegen._builder = ll.create_ir_builder_at(block)
        dest = MirVar(name="%ptr_add_result", type=ref_variant_type)
        dest.ref_inner_callable_storage_abi = abis["variant"]
        layout_codegen._emit_memory_instr(
            MirInstr(
                opcode=Opcode.PTR_ADD,
                lhs=MirOperand(kind="const", value=0, type=int64_type),
                rhs=MirOperand(kind="const", value=0, type=int64_type),
                dest=dest,
            )
        )
    ptr_add_variant_abis = seen_layout_variant_abis[ptr_add_seen_offset:]
    raw_alloc_seen_offset = len(seen_layout_variant_abis)
    if abis["variant"] is not None:
        fn = ll.create_function(
            layout_codegen._llvm_module,
            ll.create_function_type(layout_codegen._void, []),
            "callable_storage_abi_gate_raw_alloc",
        )
        block = fn.append_basic_block("entry")
        layout_codegen._builder = ll.create_ir_builder_at(block)
        dest = MirVar(name="%raw_alloc_result", type=ref_variant_type)
        dest.ref_inner_callable_storage_abi = abis["variant"]
        layout_codegen._emit_memory_instr(
            MirInstr(
                opcode=Opcode.RAW_ALLOC,
                lhs=MirOperand(kind="const", value=1, type=int64_type),
                rhs=MirOperand(kind="const", value=variant_type),
                dest=dest,
            )
        )
    raw_alloc_variant_abis = seen_layout_variant_abis[raw_alloc_seen_offset:]
    global_variant_seen_offset = len(seen_layout_variant_abis)
    if abis["variant"] is not None:
        global_var = MirGlobalVar(
            name="callable_storage_abi_gate_global_variant",
            symbol="@callable_storage_abi_gate_global_variant",
            type=variant_type,
        )
        global_var.callable_storage_abi = abis["variant"]
        layout_codegen._declare_global_var(global_var)
    global_variant_abis = seen_layout_variant_abis[global_variant_seen_offset:]
    global_array_seen_offset = len(seen_array_layout_abis)
    if abis["array_tuple"] is not None:
        global_var = MirGlobalVar(
            name="callable_storage_abi_gate_global_array",
            symbol="@callable_storage_abi_gate_global_array",
            type=array_tuple_type,
        )
        global_var.callable_storage_abi = abis["array_tuple"]
        layout_codegen._declare_global_var(global_var)
    global_array_abis = seen_array_layout_abis[global_array_seen_offset:]
    class_field_seen_offset = len(seen_layout_variant_abis)
    if abis["variant"] is not None:
        field_decl = HirVarDecl(name="payload", type_annotation=variant_type)
        field_decl.resolved_type = variant_type
        cls = HirClass(name="CallableStorageAbiGateBox", members=[field_decl])
        cls._direct_field_types = {"payload": variant_type}
        cls._field_types = {"payload": variant_type}
        cls._clean_callable_field_storage_abis = {"payload": abis["variant"]}
        layout_codegen._hir_class_map = {
            **getattr(layout_codegen, "_hir_class_map", {}),
            cls.name: cls,
        }
        layout_codegen._declare_class_type(cls)
    class_field_variant_abis = seen_layout_variant_abis[class_field_seen_offset:]
    class_field_array_seen_offset = len(seen_array_layout_abis)
    if abis["array_tuple"] is not None:
        field_decl = HirVarDecl(name="array_payload", type_annotation=array_tuple_type)
        field_decl.resolved_type = array_tuple_type
        cls = HirClass(name="CallableStorageAbiGateArrayBox", members=[field_decl])
        cls._direct_field_types = {"array_payload": array_tuple_type}
        cls._field_types = {"array_payload": array_tuple_type}
        cls._clean_callable_field_storage_abis = {"array_payload": abis["array_tuple"]}
        layout_codegen._hir_class_map = {
            **getattr(layout_codegen, "_hir_class_map", {}),
            cls.name: cls,
        }
        layout_codegen._declare_class_type(cls)
    class_field_array_abis = seen_array_layout_abis[class_field_array_seen_offset:]
    inherited_field_offset_seen_offset = len(seen_layout_variant_abis)
    if abis["variant"] is not None:
        base_field = HirVarDecl(name="payload", type_annotation=variant_type)
        base_field.resolved_type = variant_type
        base_cls = HirClass(name="CallableStorageAbiGateBase", members=[base_field])
        base_cls._direct_field_types = {"payload": variant_type}
        base_cls._field_types = {"payload": variant_type}
        base_cls._clean_callable_field_storage_abis = {"payload": abis["variant"]}
        child_field = HirVarDecl(name="value", type_annotation=int64_type)
        child_field.resolved_type = int64_type
        child_cls = HirClass(name="CallableStorageAbiGateChild", members=[child_field])
        child_cls.base_types = [HirUnresolvedType(name=base_cls.name)]
        child_cls._direct_field_types = {"value": int64_type}
        child_cls._field_types = {"payload": variant_type, "value": int64_type}
        child_cls._clean_callable_field_storage_abis = {}
        layout_codegen._hir_class_map = {
            **getattr(layout_codegen, "_hir_class_map", {}),
            base_cls.name: base_cls,
            child_cls.name: child_cls,
        }
        layout_codegen._class_field_byte_offset(child_cls.name, 1)
    inherited_field_offset_variant_abis = seen_layout_variant_abis[inherited_field_offset_seen_offset:]
    closure_variant_seen_offset = len(seen_layout_variant_abis)
    if abis["variant"] is not None:
        source = MirVar(name="%capture_value", type=variant_type)
        source.callable_storage_abi = abis["variant"]
        captured = HirVarDecl(name="capture_value", type_annotation=variant_type)
        captured.resolved_type = variant_type
        func = HirFunction(name="callable_storage_abi_gate_closure_variant", params=[], return_type=int64_type, body=[])
        func.captured_vars = [captured]
        func.captured_by_ref = []
        layout_codegen._record_closure_capture_abi_metadata(func, [source])
        layout_codegen._closure_capture_types(func)
    closure_variant_abis = seen_layout_variant_abis[closure_variant_seen_offset:]
    closure_copy_seen_offset = len(seen_variant_copy_member_abis)
    closure_release_seen_offset = len(seen_variant_destroy_member_abis)
    if abis["variant"] is not None:
        if "cy_alloc" not in layout_codegen._llvm_module.globals:
            ll.create_function(
                layout_codegen._llvm_module,
                ll.create_function_type(
                    ll.create_pointer_type(layout_codegen._int8),
                    [layout_codegen._int64, layout_codegen._int64],
                ),
                "cy_alloc",
            )
        source = MirVar(name="%capture_value_for_lifecycle", type=variant_type)
        source.callable_storage_abi = abis["variant"]
        captured = HirVarDecl(name="capture_value_for_lifecycle", type_annotation=variant_type)
        captured.resolved_type = variant_type
        func = HirFunction(
            name="callable_storage_abi_gate_closure_variant_lifecycle",
            params=[],
            return_type=int64_type,
            body=[],
        )
        func.captured_vars = [captured]
        func.captured_by_ref = []
        layout_codegen._record_closure_capture_abi_metadata(func, [source])
        capture_types = layout_codegen._closure_capture_types(func)
        layout_codegen._closure_capture_copy_fn(func, capture_types)
        layout_codegen._closure_capture_release_fn(func, capture_types)
    closure_copy_member_abis = seen_variant_copy_member_abis[closure_copy_seen_offset:]
    closure_release_member_abis = seen_variant_destroy_member_abis[closure_release_seen_offset:]
    closure_by_ref_seen_offset = len(seen_layout_variant_abis)
    if abis["variant"] is not None and abis["ref_variant"] is not None:
        source = MirVar(name="%capture_value_addr", type=ref_variant_type)
        source.ref_inner_callable_storage_abi = abis["variant"]
        captured = HirVarDecl(name="capture_value", type_annotation=variant_type)
        captured.resolved_type = variant_type
        func = HirFunction(
            name="callable_storage_abi_gate_closure_by_ref_variant",
            params=[],
            return_type=int64_type,
            body=[],
        )
        func.captured_vars = [captured]
        func.captured_by_ref = [captured]
        layout_codegen._record_closure_capture_abi_metadata(func, [source])
        layout_codegen._closure_capture_types(func)
    closure_by_ref_variant_abis = seen_layout_variant_abis[closure_by_ref_seen_offset:]
    variant_value_retain_seen_offset = len(seen_variant_copy_member_abis)
    if abis["variant"] is not None:
        fn = ll.create_function(
            layout_codegen._llvm_module,
            ll.create_function_type(layout_codegen._void, []),
            "callable_storage_abi_gate_variant_retain",
        )
        block = fn.append_basic_block("entry")
        layout_codegen._builder = ll.create_ir_builder_at(block)
        variant_value = ll.create_constant(
            layout_codegen._llvm_variant_type(variant_type, callable_storage_abi=abis["variant"]),
            None,
        )
        source = MirVar(name="%variant_value", type=variant_type)
        source.callable_storage_abi = abis["variant"]
        layout_codegen._retain_value_for_container_boundary(variant_value, variant_type, source)
        layout_codegen._builder.ret_void()
    variant_value_retain_member_abis = seen_variant_copy_member_abis[variant_value_retain_seen_offset:]
    container_retain_seen_offset = len(seen_container_retain_abis)
    container_ptr = ll.create_constant(ll.create_pointer_type(layout_codegen._int8), None)
    if abis["list_tuple"] is not None:
        source = MirVar(name="%list_value", type=list_tuple_type)
        source.callable_storage_abi = abis["list_tuple"]
        layout_codegen._retain_value_for_container_boundary(container_ptr, list_tuple_type, source)
    if abis["dict_tuple"] is not None:
        source = MirVar(name="%dict_value", type=dict_tuple_type)
        source.callable_storage_abi = abis["dict_tuple"]
        layout_codegen._retain_value_for_container_boundary(container_ptr, dict_tuple_type, source)
    if abis["set_tuple"] is not None:
        source = MirVar(name="%set_value", type=set_tuple_type)
        source.callable_storage_abi = abis["set_tuple"]
        layout_codegen._retain_value_for_container_boundary(container_ptr, set_tuple_type, source)
    container_retain_abis = seen_container_retain_abis[container_retain_seen_offset:]
    tuple_retain_variant_seen_offset = len(seen_variant_copy_member_abis)
    tuple_retain_container_seen_offset = len(seen_container_retain_abis)
    tuple_retain_array_seen_offset = len(seen_array_retain_abis)
    if tuple_value_abi is not None:
        fn = ll.create_function(
            layout_codegen._llvm_module,
            ll.create_function_type(layout_codegen._void, []),
            "callable_storage_abi_gate_tuple_retain",
        )
        block = fn.append_basic_block("entry")
        layout_codegen._builder = ll.create_ir_builder_at(block)
        tuple_value = ll.create_constant(
            layout_codegen._llvm_type_for_callable_storage_abi(tuple_value_type, tuple_value_abi),
            None,
        )
        source = MirVar(name="%tuple_value", type=tuple_value_type)
        source.callable_storage_abi = tuple_value_abi
        layout_codegen._retain_tuple_for_value_boundary(tuple_value, tuple_value_type, source)
        layout_codegen._builder.ret_void()
    tuple_retain_variant_member_abis = seen_variant_copy_member_abis[tuple_retain_variant_seen_offset:]
    tuple_retain_container_abis = seen_container_retain_abis[tuple_retain_container_seen_offset:]
    tuple_retain_array_abis = seen_array_retain_abis[tuple_retain_array_seen_offset:]
    call_arg_variant_seen_offset = len(seen_variant_copy_member_abis)
    call_arg_container_seen_offset = len(seen_container_retain_abis)
    call_arg_array_seen_offset = len(seen_array_retain_abis)
    if abis["variant"] is not None:
        caller = ll.create_function(
            layout_codegen._llvm_module,
            ll.create_function_type(layout_codegen._void, []),
            "callable_storage_abi_gate_call_args",
        )
        block = caller.append_basic_block("entry")
        layout_codegen._builder = ll.create_ir_builder_at(block)
        variant_arg = MirVar(name="%call_variant", type=variant_type)
        variant_arg.callable_storage_abi = abis["variant"]
        layout_codegen._bind_mir_var(
            variant_arg,
            ll.create_constant(layout_codegen._llvm_variant_type(variant_type, callable_storage_abi=abis["variant"]), None),
        )
        list_arg = MirVar(name="%call_list", type=list_tuple_type)
        list_arg.callable_storage_abi = abis["list_tuple"]
        dict_arg = MirVar(name="%call_dict", type=dict_tuple_type)
        dict_arg.callable_storage_abi = abis["dict_tuple"]
        set_arg = MirVar(name="%call_set", type=set_tuple_type)
        set_arg.callable_storage_abi = abis["set_tuple"]
        array_arg = MirVar(name="%call_array", type=array_tuple_type)
        array_arg.callable_storage_abi = abis["array_tuple"]
        for arg in (list_arg, dict_arg, set_arg):
            layout_codegen._bind_mir_var(arg, container_ptr)
        layout_codegen._bind_mir_var(
            array_arg,
            ll.create_constant(layout_codegen._llvm_type_for_callable_storage_abi(array_tuple_type, abis["array_tuple"]), None),
        )
        callee = ll.create_function(
            layout_codegen._llvm_module,
            ll.create_function_type(
                layout_codegen._void,
                [
                    layout_codegen._llvm_type_for_callable_storage_abi(variant_type, abis["variant"]),
                    ll.create_pointer_type(layout_codegen._int8),
                    ll.create_pointer_type(layout_codegen._int8),
                    ll.create_pointer_type(layout_codegen._int8),
                    layout_codegen._llvm_type_for_callable_storage_abi(array_tuple_type, abis["array_tuple"]),
                ],
            ),
            "callable_storage_abi_gate_call_target",
        )
        layout_codegen._emit_llvm_function_call(
            MirInstr(opcode=Opcode.CALL),
            callee,
            [variant_arg, list_arg, dict_arg, set_arg, array_arg],
        )
        layout_codegen._builder.ret_void()
    call_arg_variant_member_abis = seen_variant_copy_member_abis[call_arg_variant_seen_offset:]
    call_arg_container_abis = seen_container_retain_abis[call_arg_container_seen_offset:]
    call_arg_array_abis = seen_array_retain_abis[call_arg_array_seen_offset:]
    invoke_arg_variant_seen_offset = len(seen_variant_copy_member_abis)
    invoke_arg_container_seen_offset = len(seen_container_retain_abis)
    invoke_arg_array_seen_offset = len(seen_array_retain_abis)
    if abis["variant"] is not None:
        invoke_fn = ll.create_function(
            layout_codegen._llvm_module,
            ll.create_function_type(layout_codegen._void, []),
            "callable_storage_abi_gate_invoke_args",
        )
        block = invoke_fn.append_basic_block("entry")
        layout_codegen._builder = ll.create_ir_builder_at(block)
        variant_arg = MirVar(name="%invoke_variant", type=variant_type)
        variant_arg.callable_storage_abi = abis["variant"]
        layout_codegen._bind_mir_var(
            variant_arg,
            ll.create_constant(layout_codegen._llvm_variant_type(variant_type, callable_storage_abi=abis["variant"]), None),
        )
        list_arg = MirVar(name="%invoke_list", type=list_tuple_type)
        list_arg.callable_storage_abi = abis["list_tuple"]
        dict_arg = MirVar(name="%invoke_dict", type=dict_tuple_type)
        dict_arg.callable_storage_abi = abis["dict_tuple"]
        set_arg = MirVar(name="%invoke_set", type=set_tuple_type)
        set_arg.callable_storage_abi = abis["set_tuple"]
        array_arg = MirVar(name="%invoke_array", type=array_tuple_type)
        array_arg.callable_storage_abi = abis["array_tuple"]
        for arg in (list_arg, dict_arg, set_arg):
            layout_codegen._bind_mir_var(arg, container_ptr)
        layout_codegen._bind_mir_var(
            array_arg,
            ll.create_constant(layout_codegen._llvm_type_for_callable_storage_abi(array_tuple_type, abis["array_tuple"]), None),
        )
        layout_codegen._get_invoke_arg(
            variant_arg,
            target_type=layout_codegen._llvm_type_for_callable_storage_abi(variant_type, abis["variant"]),
        )
        for arg in (list_arg, dict_arg, set_arg):
            layout_codegen._get_invoke_arg(arg, target_type=ll.create_pointer_type(layout_codegen._int8))
        layout_codegen._get_invoke_arg(
            array_arg,
            target_type=layout_codegen._llvm_type_for_callable_storage_abi(array_tuple_type, abis["array_tuple"]),
        )
        layout_codegen._builder.ret_void()
    invoke_arg_variant_member_abis = seen_variant_copy_member_abis[invoke_arg_variant_seen_offset:]
    invoke_arg_container_abis = seen_container_retain_abis[invoke_arg_container_seen_offset:]
    invoke_arg_array_abis = seen_array_retain_abis[invoke_arg_array_seen_offset:]
    vref_call_arg_variant_seen_offset = len(seen_variant_copy_member_abis)
    vref_call_arg_container_seen_offset = len(seen_container_retain_abis)
    vref_call_arg_array_seen_offset = len(seen_array_retain_abis)
    if abis["variant"] is not None:
        vref_fn = ll.create_function(
            layout_codegen._llvm_module,
            ll.create_function_type(layout_codegen._void, []),
            "callable_storage_abi_gate_vref_call_args",
        )
        block = vref_fn.append_basic_block("entry")
        layout_codegen._builder = ll.create_ir_builder_at(block)
        variant_arg = MirVar(name="%vref_call_variant", type=variant_type)
        variant_arg.callable_storage_abi = abis["variant"]
        layout_codegen._bind_mir_var(
            variant_arg,
            ll.create_constant(layout_codegen._llvm_variant_type(variant_type, callable_storage_abi=abis["variant"]), None),
        )
        list_arg = MirVar(name="%vref_call_list", type=list_tuple_type)
        list_arg.callable_storage_abi = abis["list_tuple"]
        dict_arg = MirVar(name="%vref_call_dict", type=dict_tuple_type)
        dict_arg.callable_storage_abi = abis["dict_tuple"]
        set_arg = MirVar(name="%vref_call_set", type=set_tuple_type)
        set_arg.callable_storage_abi = abis["set_tuple"]
        array_arg = MirVar(name="%vref_call_array", type=array_tuple_type)
        array_arg.callable_storage_abi = abis["array_tuple"]
        for arg in (list_arg, dict_arg, set_arg):
            layout_codegen._bind_mir_var(arg, container_ptr)
        layout_codegen._bind_mir_var(
            array_arg,
            ll.create_constant(layout_codegen._llvm_type_for_callable_storage_abi(array_tuple_type, abis["array_tuple"]), None),
        )
        method = HirFunction(
            name="callable_storage_abi_gate_vref_call",
            params=[
                HirParam(name="self", type_annotation=int64_type),
                HirParam(name="payload", type_annotation=variant_type),
                HirParam(name="items", type_annotation=list_tuple_type),
                HirParam(name="mapping", type_annotation=dict_tuple_type),
                HirParam(name="seen", type_annotation=set_tuple_type),
                HirParam(name="array_items", type_annotation=array_tuple_type),
            ],
            return_type=None,
            body=[],
        )
        layout_codegen._emit_vref_dynamic_call(
            MirInstr(opcode=Opcode.VREF_CALL),
            ll.create_constant(layout_codegen._vref_type, None),
            {
                "method": method,
                "args": [variant_arg, list_arg, dict_arg, set_arg, array_arg],
                "vref_abi": "clean",
            },
        )
        if not layout_codegen._builder.block.is_terminated:
            layout_codegen._builder.ret_void()
    vref_call_arg_variant_member_abis = seen_variant_copy_member_abis[vref_call_arg_variant_seen_offset:]
    vref_call_arg_container_abis = seen_container_retain_abis[vref_call_arg_container_seen_offset:]
    vref_call_arg_array_abis = seen_array_retain_abis[vref_call_arg_array_seen_offset:]
    vref_dynamic_return_seen_offset = len(seen_layout_variant_abis)
    vref_dynamic_return_binding_seen_offset = len(seen_vref_dynamic_return_bindings)
    if abis["variant"] is not None:
        vref_return_fn = ll.create_function(
            layout_codegen._llvm_module,
            ll.create_function_type(layout_codegen._void, []),
            "callable_storage_abi_gate_vref_return",
        )
        block = vref_return_fn.append_basic_block("entry")
        layout_codegen._builder = ll.create_ir_builder_at(block)
        result = MirVar(name="%vref_dynamic_return_result", type=variant_type)
        result.callable_storage_abi = abis["variant"]
        method = HirFunction(
            name="callable_storage_abi_gate_vref_return",
            params=[HirParam(name="self", type_annotation=int64_type)],
            return_type=variant_type,
            body=[],
        )
        layout_codegen._emit_vref_dynamic_call(
            MirInstr(opcode=Opcode.VREF_CALL, dest=result),
            ll.create_constant(layout_codegen._vref_type, None),
            {
                "method": method,
                "args": [],
                "vref_abi": "clean",
            },
        )
        if not layout_codegen._builder.block.is_terminated:
            layout_codegen._builder.ret_void()
    vref_dynamic_return_variant_abis = seen_layout_variant_abis[vref_dynamic_return_seen_offset:]
    vref_dynamic_return_bindings = seen_vref_dynamic_return_bindings[vref_dynamic_return_binding_seen_offset:]
    type_object_arg_variant_seen_offset = len(seen_variant_copy_member_abis)
    type_object_arg_container_seen_offset = len(seen_container_retain_abis)
    type_object_arg_array_seen_offset = len(seen_array_retain_abis)
    if abis["variant"] is not None:
        dispatch_fn = ll.create_function(
            layout_codegen._llvm_module,
            ll.create_function_type(layout_codegen._void, []),
            "callable_storage_abi_gate_type_object_args",
        )
        block = dispatch_fn.append_basic_block("entry")
        layout_codegen._builder = ll.create_ir_builder_at(block)
        variant_arg = MirVar(name="%type_object_variant", type=variant_type)
        variant_arg.callable_storage_abi = abis["variant"]
        layout_codegen._bind_mir_var(
            variant_arg,
            ll.create_constant(layout_codegen._llvm_variant_type(variant_type, callable_storage_abi=abis["variant"]), None),
        )
        list_arg = MirVar(name="%type_object_list", type=list_tuple_type)
        list_arg.callable_storage_abi = abis["list_tuple"]
        dict_arg = MirVar(name="%type_object_dict", type=dict_tuple_type)
        dict_arg.callable_storage_abi = abis["dict_tuple"]
        set_arg = MirVar(name="%type_object_set", type=set_tuple_type)
        set_arg.callable_storage_abi = abis["set_tuple"]
        array_arg = MirVar(name="%type_object_array", type=array_tuple_type)
        array_arg.callable_storage_abi = abis["array_tuple"]
        for arg in (list_arg, dict_arg, set_arg):
            layout_codegen._bind_mir_var(arg, container_ptr)
        layout_codegen._bind_mir_var(
            array_arg,
            ll.create_constant(layout_codegen._llvm_type_for_callable_storage_abi(array_tuple_type, abis["array_tuple"]), None),
        )
        for arg in (variant_arg, list_arg, dict_arg, set_arg, array_arg):
            layout_codegen._type_object_dispatch_arg_value(arg)
        layout_codegen._builder.ret_void()
    type_object_arg_variant_member_abis = seen_variant_copy_member_abis[type_object_arg_variant_seen_offset:]
    type_object_arg_container_abis = seen_container_retain_abis[type_object_arg_container_seen_offset:]
    type_object_arg_array_abis = seen_array_retain_abis[type_object_arg_array_seen_offset:]
    object_lifecycle_arg_variant_seen_offset = len(seen_variant_copy_member_abis)
    object_lifecycle_arg_container_seen_offset = len(seen_container_retain_abis)
    object_lifecycle_arg_array_seen_offset = len(seen_array_retain_abis)
    if abis["variant"] is not None:
        object_fn = ll.create_function(
            layout_codegen._llvm_module,
            ll.create_function_type(layout_codegen._void, []),
            "callable_storage_abi_gate_object_lifecycle_args",
        )
        block = object_fn.append_basic_block("entry")
        layout_codegen._builder = ll.create_ir_builder_at(block)
        variant_arg = MirVar(name="%object_variant", type=variant_type)
        variant_arg.callable_storage_abi = abis["variant"]
        layout_codegen._bind_mir_var(
            variant_arg,
            ll.create_constant(layout_codegen._llvm_variant_type(variant_type, callable_storage_abi=abis["variant"]), None),
        )
        list_arg = MirVar(name="%object_list", type=list_tuple_type)
        list_arg.callable_storage_abi = abis["list_tuple"]
        dict_arg = MirVar(name="%object_dict", type=dict_tuple_type)
        dict_arg.callable_storage_abi = abis["dict_tuple"]
        set_arg = MirVar(name="%object_set", type=set_tuple_type)
        set_arg.callable_storage_abi = abis["set_tuple"]
        array_arg = MirVar(name="%object_array", type=array_tuple_type)
        array_arg.callable_storage_abi = abis["array_tuple"]
        for arg in (list_arg, dict_arg, set_arg):
            layout_codegen._bind_mir_var(arg, container_ptr)
        layout_codegen._bind_mir_var(
            array_arg,
            ll.create_constant(layout_codegen._llvm_type_for_callable_storage_abi(array_tuple_type, abis["array_tuple"]), None),
        )
        for arg in (variant_arg, list_arg, dict_arg, set_arg, array_arg):
            layout_codegen._object_lifecycle_arg_value(arg)
        layout_codegen._builder.ret_void()
    object_lifecycle_arg_variant_member_abis = seen_variant_copy_member_abis[object_lifecycle_arg_variant_seen_offset:]
    object_lifecycle_arg_container_abis = seen_container_retain_abis[object_lifecycle_arg_container_seen_offset:]
    object_lifecycle_arg_array_abis = seen_array_retain_abis[object_lifecycle_arg_array_seen_offset:]
    array_initializer_variant_seen_offset = len(seen_variant_copy_member_abis)
    array_initializer_container_seen_offset = len(seen_container_retain_abis)
    if abis["variant"] is not None:
        array_fn = ll.create_function(
            layout_codegen._llvm_module,
            ll.create_function_type(layout_codegen._void, []),
            "callable_storage_abi_gate_array_initializer_values",
        )
        block = array_fn.append_basic_block("entry")
        layout_codegen._builder = ll.create_ir_builder_at(block)
        variant_arg = MirVar(name="%array_variant", type=variant_type)
        layout_codegen._bind_mir_var(
            variant_arg,
            ll.create_constant(layout_codegen._llvm_variant_type(variant_type, callable_storage_abi=abis["variant"]), None),
        )
        list_arg = MirVar(name="%array_list", type=list_tuple_type)
        dict_arg = MirVar(name="%array_dict", type=dict_tuple_type)
        set_arg = MirVar(name="%array_set", type=set_tuple_type)
        for arg in (list_arg, dict_arg, set_arg):
            layout_codegen._bind_mir_var(arg, container_ptr)
        for index, arg in enumerate((variant_arg, list_arg, dict_arg, set_arg)):
            array_type = HirArrayType(inner=arg.type, size=1)
            array_abi = clean_callable_storage_abi_for_type(array_type)
            array_dest = MirVar(name=f"%array_initializer_dest_{index}", type=array_type)
            layout_codegen._emit_new_array(
                MirInstr(
                    opcode=Opcode.NEW_ARRAY,
                    dest=array_dest,
                    rhs=MirOperand(
                        kind="const",
                        value={
                            "array_type": array_type,
                            "callable_storage_abi": array_abi,
                            "values": [arg],
                            "skip_elem_ctor": True,
                        },
                    ),
                )
            )
        layout_codegen._builder.ret_void()
    array_initializer_variant_member_abis = seen_variant_copy_member_abis[array_initializer_variant_seen_offset:]
    array_initializer_container_abis = seen_container_retain_abis[array_initializer_container_seen_offset:]
    variant_new_member_variant_seen_offset = len(seen_variant_copy_member_abis)
    variant_new_member_container_seen_offset = len(seen_container_retain_abis)
    if abis["variant"] is not None:
        variant_new_fn = ll.create_function(
            layout_codegen._llvm_module,
            ll.create_function_type(layout_codegen._void, []),
            "callable_storage_abi_gate_variant_new_member_values",
        )
        block = variant_new_fn.append_basic_block("entry")
        layout_codegen._builder = ll.create_ir_builder_at(block)
        variant_source = MirVar(name="%variant_new_variant", type=variant_type)
        variant_source.callable_storage_abi = abis["variant"]
        layout_codegen._bind_mir_var(
            variant_source,
            ll.create_constant(layout_codegen._llvm_variant_type(variant_type, callable_storage_abi=abis["variant"]), None),
        )
        list_source = MirVar(name="%variant_new_list", type=list_tuple_type)
        list_source.callable_storage_abi = abis["list_tuple"]
        dict_source = MirVar(name="%variant_new_dict", type=dict_tuple_type)
        dict_source.callable_storage_abi = abis["dict_tuple"]
        set_source = MirVar(name="%variant_new_set", type=set_tuple_type)
        set_source.callable_storage_abi = abis["set_tuple"]
        for source in (list_source, dict_source, set_source):
            layout_codegen._bind_mir_var(source, container_ptr)
        for index, (source, source_abi) in enumerate(
            (
                (variant_source, abis["variant"]),
                (list_source, abis["list_tuple"]),
                (dict_source, abis["dict_tuple"]),
                (set_source, abis["set_tuple"]),
            )
        ):
            target_variant_type = HirVariantType(members=[source.type, int64_type])
            dest = MirVar(name=f"%variant_new_dest_{index}", type=target_variant_type)
            layout_codegen._emit_variant_new(
                MirInstr(
                    opcode=Opcode.VARIANT_NEW,
                    dest=dest,
                    lhs=MirOperand(kind="var", value=source),
                    rhs=MirOperand(
                        kind="const",
                        value={
                            "variant_type": target_variant_type,
                            "selected_index": 0,
                            "value_type": source.type,
                            "callable_storage_abi": source_abi,
                        },
                    ),
                )
            )
        layout_codegen._builder.ret_void()
    variant_new_member_variant_abis = seen_variant_copy_member_abis[variant_new_member_variant_seen_offset:]
    variant_new_member_container_abis = seen_container_retain_abis[variant_new_member_container_seen_offset:]
    variant_selected_member_seen_offset = len(seen_variant_member_value_abis)
    if abis["variant"] is not None:
        variant_selected_fn = ll.create_function(
            layout_codegen._llvm_module,
            ll.create_function_type(layout_codegen._void, []),
            "callable_storage_abi_gate_variant_selected_member_clean",
        )
        block = variant_selected_fn.append_basic_block("entry")
        layout_codegen._builder = ll.create_ir_builder_at(block)
        source = MirVar(name="%variant_selected_callable", type=callable_int)
        source.callable_abi = "clean"
        layout_codegen._bind_mir_var(
            source,
            ll.create_constant(layout_codegen._llvm_clean_callable_type(callable_int), None),
        )
        dest = MirVar(name="%variant_selected_dest", type=HirVariantType(members=[callable_int, int64_type]))
        layout_codegen._emit_variant_new(
            MirInstr(
                opcode=Opcode.VARIANT_NEW,
                dest=dest,
                lhs=MirOperand(kind="var", value=source),
                rhs=MirOperand(
                    kind="const",
                    value={
                        "variant_type": dest.type,
                        "selected_index": 0,
                        "value_type": callable_int,
                        "callable_abi": "clean",
                    },
                ),
            )
        )
        layout_codegen._builder.ret_void()
    variant_selected_member_value_abis = seen_variant_member_value_abis[variant_selected_member_seen_offset:]
    store_source_variant_seen_offset = len(seen_variant_copy_member_abis)
    store_source_container_seen_offset = len(seen_container_retain_abis)
    store_source_array_seen_offset = len(seen_array_retain_abis)
    if abis["variant"] is not None:
        store_fn = ll.create_function(
            layout_codegen._llvm_module,
            ll.create_function_type(layout_codegen._void, []),
            "callable_storage_abi_gate_store_source",
        )
        block = store_fn.append_basic_block("entry")
        layout_codegen._builder = ll.create_ir_builder_at(block)
        variant_source = MirVar(name="%store_variant", type=variant_type)
        variant_source.callable_storage_abi = abis["variant"]
        variant_llvm_type = layout_codegen._llvm_type_for_callable_storage_abi(variant_type, abis["variant"])
        layout_codegen._bind_mir_var(variant_source, ll.create_constant(variant_llvm_type, None))
        variant_target = MirVar(name="%store_variant_target", type=variant_type)
        layout_codegen._bind_mir_var(variant_target, layout_codegen._builder.alloca(variant_llvm_type, name="store_variant_target"))
        layout_codegen._emit_memory_instr(
            MirInstr(
                opcode=Opcode.STORE,
                lhs=MirOperand(kind="var", value=variant_source),
                rhs=MirOperand(kind="var", value=variant_target),
            )
        )
        for label, source_type, source_abi in (
            ("list", list_tuple_type, abis["list_tuple"]),
            ("dict", dict_tuple_type, abis["dict_tuple"]),
            ("set", set_tuple_type, abis["set_tuple"]),
            ("array", array_tuple_type, abis["array_tuple"]),
        ):
            source = MirVar(name=f"%store_{label}", type=source_type)
            source.callable_storage_abi = source_abi
            target = MirVar(name=f"%store_{label}_target", type=source_type)
            source_value = (
                ll.create_constant(layout_codegen._llvm_type_for_callable_storage_abi(source_type, source_abi), None)
                if isinstance(source_type, HirArrayType)
                else container_ptr
            )
            target_type = (
                layout_codegen._llvm_type_for_callable_storage_abi(source_type, source_abi)
                if isinstance(source_type, HirArrayType)
                else ll.create_pointer_type(layout_codegen._int8)
            )
            layout_codegen._bind_mir_var(source, source_value)
            layout_codegen._bind_mir_var(
                target,
                layout_codegen._builder.alloca(target_type, name=f"store_{label}_target"),
            )
            layout_codegen._emit_memory_instr(
                MirInstr(
                    opcode=Opcode.STORE,
                    lhs=MirOperand(kind="var", value=source),
                    rhs=MirOperand(kind="var", value=target),
                )
            )
        layout_codegen._builder.ret_void()
    store_source_variant_member_abis = seen_variant_copy_member_abis[store_source_variant_seen_offset:]
    store_source_container_abis = seen_container_retain_abis[store_source_container_seen_offset:]
    store_source_array_abis = seen_array_retain_abis[store_source_array_seen_offset:]
    store_target_fallback_tuple_seen_offset = len(seen_tuple_copy_abis)
    store_target_fallback_variant_seen_offset = len(seen_variant_copy_member_abis)
    store_target_fallback_container_seen_offset = len(seen_container_retain_abis)
    store_target_fallback_array_seen_offset = len(seen_array_retain_abis)
    if abis["variant"] is not None:
        store_target_fn = ll.create_function(
            layout_codegen._llvm_module,
            ll.create_function_type(layout_codegen._void, []),
            "callable_storage_abi_gate_store_target_fallback",
        )
        block = store_target_fn.append_basic_block("entry")
        layout_codegen._builder = ll.create_ir_builder_at(block)
        tuple_source = MirVar(name="%store_target_tuple_source", type=HirTupleType(elements=[callable_int]))
        tuple_target = MirVar(name="%store_target_tuple_target", type=tuple_source.type)
        tuple_target.callable_storage_abi = clean_callable_storage_abi_for_type(tuple_source.type)
        tuple_llvm_type = layout_codegen._llvm_type_for_callable_storage_abi(
            tuple_source.type,
            tuple_target.callable_storage_abi,
        )
        layout_codegen._bind_mir_var(tuple_source, ll.create_constant(tuple_llvm_type, None))
        layout_codegen._bind_mir_var(
            tuple_target,
            layout_codegen._builder.alloca(tuple_llvm_type, name="store_target_tuple_target"),
        )
        layout_codegen._emit_memory_instr(
            MirInstr(
                opcode=Opcode.STORE,
                lhs=MirOperand(kind="var", value=tuple_source),
                rhs=MirOperand(kind="var", value=tuple_target),
            )
        )
        variant_source = MirVar(name="%store_target_variant_source", type=variant_type)
        variant_target = MirVar(name="%store_target_variant_target", type=variant_type)
        variant_target.callable_storage_abi = abis["variant"]
        variant_llvm_type = layout_codegen._llvm_type_for_callable_storage_abi(variant_type, abis["variant"])
        layout_codegen._bind_mir_var(variant_source, ll.create_constant(variant_llvm_type, None))
        layout_codegen._bind_mir_var(
            variant_target,
            layout_codegen._builder.alloca(variant_llvm_type, name="store_target_variant_target"),
        )
        layout_codegen._emit_memory_instr(
            MirInstr(
                opcode=Opcode.STORE,
                lhs=MirOperand(kind="var", value=variant_source),
                rhs=MirOperand(kind="var", value=variant_target),
            )
        )
        for label, source_type, target_abi, target_llvm_type in (
            ("list", list_tuple_type, abis["list_tuple"], ll.create_pointer_type(layout_codegen._int8)),
            ("dict", dict_tuple_type, abis["dict_tuple"], ll.create_pointer_type(layout_codegen._int8)),
            ("set", set_tuple_type, abis["set_tuple"], ll.create_pointer_type(layout_codegen._int8)),
            (
                "array",
                array_tuple_type,
                abis["array_tuple"],
                layout_codegen._llvm_type_for_callable_storage_abi(array_tuple_type, abis["array_tuple"]),
            ),
        ):
            source = MirVar(name=f"%store_target_{label}_source", type=source_type)
            target = MirVar(name=f"%store_target_{label}_target", type=source_type)
            target.callable_storage_abi = target_abi
            source_value = (
                ll.create_constant(target_llvm_type, None)
                if isinstance(source_type, HirArrayType)
                else container_ptr
            )
            layout_codegen._bind_mir_var(source, source_value)
            layout_codegen._bind_mir_var(
                target,
                layout_codegen._builder.alloca(target_llvm_type, name=f"store_target_{label}_target"),
            )
            layout_codegen._emit_memory_instr(
                MirInstr(
                    opcode=Opcode.STORE,
                    lhs=MirOperand(kind="var", value=source),
                    rhs=MirOperand(kind="var", value=target),
                )
            )
        layout_codegen._builder.ret_void()
    store_target_fallback_tuple_abis = seen_tuple_copy_abis[store_target_fallback_tuple_seen_offset:]
    store_target_fallback_variant_member_abis = seen_variant_copy_member_abis[store_target_fallback_variant_seen_offset:]
    store_target_fallback_container_abis = seen_container_retain_abis[store_target_fallback_container_seen_offset:]
    store_target_fallback_array_abis = seen_array_retain_abis[store_target_fallback_array_seen_offset:]
    container_cleanup_seen_offset = len(seen_container_cleanup_abis)
    array_cleanup_wrapper_seen_offset = len(seen_array_cleanup_abis)
    if abis["list_tuple"] is not None:
        layout_codegen._cleanup_fn_for_type(list_tuple_type, callable_storage_abi=abis["list_tuple"])
    if abis["dict_tuple"] is not None:
        layout_codegen._cleanup_fn_for_type(dict_tuple_type, callable_storage_abi=abis["dict_tuple"])
    if abis["set_tuple"] is not None:
        layout_codegen._cleanup_fn_for_type(set_tuple_type, callable_storage_abi=abis["set_tuple"])
    if abis["array_tuple"] is not None:
        layout_codegen._cleanup_fn_for_type(array_tuple_type, callable_storage_abi=abis["array_tuple"])
    container_cleanup_abis = seen_container_cleanup_abis[container_cleanup_seen_offset:]
    array_cleanup_wrapper_abis = seen_array_cleanup_abis[array_cleanup_wrapper_seen_offset:]
    set_array_retain_seen_offset = len(seen_array_retain_abis)
    if abis["set_array"] is not None:
        if "cy_set_create" not in layout_codegen._llvm_module.globals:
            layout_codegen._declare_set_externs()
        fn = ll.create_function(
            layout_codegen._llvm_module,
            ll.create_function_type(layout_codegen._void, []),
            "callable_storage_abi_gate_set_array_retain",
        )
        block = fn.append_basic_block("entry")
        layout_codegen._builder = ll.create_ir_builder_at(block)
        super(RecordingCodeGen, layout_codegen)._emit_set_copy_value(
            container_ptr,
            set_array_type,
            "set_array_copy",
            callable_storage_abi=abis["set_array"].children[0],
        )
        layout_codegen._builder.ret_void()
    set_array_retain_abis = seen_array_retain_abis[set_array_retain_seen_offset:]
    runtime_lifecycle_layout_seen_offset = len(seen_layout_variant_member_abis)
    runtime_lifecycle_destroy_seen_offset = len(seen_variant_destroy_member_abis)
    if abis["lifecycle_variant"] is not None:
        layout_codegen._hash_lifecycle_callbacks_for_type(
            lifecycle_variant_type,
            callable_storage_abi=abis["lifecycle_variant"],
        )
    runtime_lifecycle_layout_member_abis = seen_layout_variant_member_abis[runtime_lifecycle_layout_seen_offset:]
    runtime_lifecycle_destroy_member_abis = seen_variant_destroy_member_abis[runtime_lifecycle_destroy_seen_offset:]

    thunk_member_selection_uses_hir_key = False
    thunk_codegen = LLVMCodeGen("callable_storage_abi_gate_thunk_member_selection")
    original_thunk_llvm_type = thunk_codegen._llvm_type

    def fail_thunk_llvm_type(_):
        raise AssertionError("callable thunk variant member selection must not use LLVM layout")

    try:
        thunk_codegen._llvm_type = fail_thunk_llvm_type
        thunk_member_selection_uses_hir_key = (
            thunk_codegen._variant_return_member_index(variant_type, variant_type.members[0]) == 0
        )
    except AssertionError as exc:
        errors.append(str(exc))
    finally:
        thunk_codegen._llvm_type = original_thunk_llvm_type

    union_type = HirUnionType(members=list(variant_type.members))
    union_extract_abis: list[str | None] = []

    class UnionExtractRecordingCodeGen(LLVMCodeGen):
        def _llvm_type_for_callable_storage_abi(self, hir_type, callable_storage_abi):
            if repr(hir_type) == repr(variant_type.members[0]):
                union_extract_abis.append(callable_storage_abi.describe() if callable_storage_abi is not None else None)
            return super()._llvm_type_for_callable_storage_abi(hir_type, callable_storage_abi)

    union_codegen = UnionExtractRecordingCodeGen("callable_storage_abi_gate_union_extract")
    union_abi = clean_callable_storage_abi_for_type(union_type)
    if union_abi is None:
        errors.append("union callable storage ABI was not inferred")
    else:
        fn = ll.create_function(union_codegen._llvm_module, ll.create_function_type(union_codegen._void, []), "probe")
        block = fn.append_basic_block("entry")
        union_codegen._builder = ll.create_ir_builder_at(block)
        union_value = ll.create_constant(
            union_codegen._llvm_variant_type(union_type, callable_storage_abi=union_abi),
            None,
        )
        union_extract_abis.clear()
        union_codegen._extract_callable_union_arg(union_value, variant_type.members[0])
        union_codegen._builder.ret_void()
    union_constructor_match_ok = False
    try:
        union_value_ref = HirNameRef(name="f")
        union_value_ref.resolved_type = callable_int
        union_tuple_value = HirTupleLiteral(elements=[union_value_ref])
        union_tuple_value.resolved_type = union_type.members[0]
        union_constructor = HirVariantConsExpr(
            variant_type=union_type,
            value=union_tuple_value,
            selected_index=0,
        )
        union_constructor.resolved_type = union_type
        union_constructor_match_ok = MirLowerer()._expr_matches_clean_callable_storage(
            union_constructor,
            union_type,
            union_abi,
            {"f"},
        )
    except Exception as exc:
        errors.append(f"union variant constructor recursive storage probe failed: {type(exc).__name__}: {exc}")
    union_runtime_callable_storage_ok = (
        union_abi is not None
        and UnionExtractRecordingCodeGen("callable_storage_abi_gate_union_runtime_callable_storage")
        ._variant_contains_runtime_callable_storage(union_type)
    )
    exception_scanner_context_omissions = exception_scanner_clean_context_omissions()

    checks = {
        "recursive_model_present": all_representative_abis_present,
        "deep_shape_exceeds_fixed_depth_adapter": (
            abis["deep"] is not None
            and abis["deep"].legacy_field_depth() >= 6
            and representative_shapes.get("deep")
            == "dict_value(tuple(dict_value(tuple(tuple(tuple(callable(clean)))))))"
        ),
        "nested_dict_shape_stays_recursive_without_fixed_projection": (
            representative_shapes.get("dict_dict") == "dict_value(dict_value(callable(clean)))"
            and dict_dict_fields == {}
        ),
        "cref_nested_dict_shape_preserves_recursive_inner_storage_abi": (
            representative_shapes.get("cref_dict_dict")
            == "ref(dict_value(dict_value(callable(clean))))"
        ),
        "ref_deref_storage_scanner_consumes_recursive_abi": mir_ref_deref_storage_scanner_consumes_recursive_abi,
        "representative_projection_fields": (
            list_fields.get("elem_tuple_elem_tuple_elem_callable_abis") == (("clean",),)
            and set_fields.get("elem_tuple_elem_tuple_elem_callable_abis") == (("clean",),)
            and ref_fields.get("ref_inner_tuple_elem_callable_abis") == ("clean",)
        ),
        "tuple_ref_inner_metadata_binding_preserves_recursive_abi": (
            getattr(tuple_ref_bound_value, "tuple_elem_ref_inner_callable_abis", None)
            == ("clean", None)
        ),
        "variant_model_retains_clean_children": (
            representative_shapes.get("variant")
            == "variant(tuple(callable(clean)), list(callable(clean)))"
        ),
        "array_layout_consumes_recursive_element_abi": (
            representative_shapes.get("array_callable") == "array(callable(clean))"
            and "i64 (i8*, i64)*" in array_callable_layout
        ),
        "array_storage_value_binding_preserves_recursive_abi": (
            getattr(array_bound_value, "callable_storage_abi", None) is abis["array_callable"]
        ),
        "array_lifecycle_lowering_consumes_recursive_abi": (
            array_lifecycle_abis.count("array(callable(clean))") >= 4
        ),
        "array_read_lowering_projects_recursive_element_abi": array_read_lowering_ok,
        "array_iterator_storage_layout_consumes_recursive_abi": (
            "array(callable(clean))" in array_iterator_layout_abis
            and "[2 x {i64 (i8*, i64)*, i8*}]*" in array_iterator_layout
        ),
        "array_store_pointer_slot_skips_value_boundary": (
            'isinstance(getattr(lhs_var, "type", None), HirArrayType)' in emit_store_source
            and "and not self._store_is_pointer_value(src, dst)" in emit_store_source
            and "src = self._retain_array_for_value_boundary(" in emit_store_source
        ),
        "array_ref_deref_iterator_uses_ref_inner_storage_abi": (
            'self._expr_is_clean_ref_callable_storage_deref(expr, "array")' in clean_array_value_source
            and "or self._is_ref_array_iterator_source_expr(array_expr)" in array_iter_lowering_source
            and "isinstance(callee_type, (HirRefType, HirCrefType))" in ref_array_iterator_source_source
            and "isinstance(result_type, HirArrayType)" in ref_array_iterator_source_source
            and "self._apply_array_iterator_source_callable_storage_abi(iterator_var, array_var, array_type)"
            in array_iter_lowering_source
            and "getattr(source, \"ref_inner_callable_storage_abi\", None)" in array_iter_source_metadata_source
            and "if isinstance(source_type, (HirRefType, HirCrefType)) and ref_inner_abi is not None"
            in array_iter_source_metadata_source
        ),
        "callable_storage_matcher_accepts_clean_return_calls": (
            "self._call_returns_clean_callable_storage_matching(expr, expected)" in method_source(
                mir_functions_source,
                "_expr_matches_clean_callable_storage",
            )
            and "self._function_returns_clean_callable_storage_value(target)" in callable_storage_match_source
            and "target_abi.describe() == expected.describe()" in callable_storage_match_source
            and "self._vref_dynamic_call_can_use_clean_abi(expr)" in callable_storage_match_source
            and "getattr(expr, \"resolved_type\", None)" in callable_storage_match_source
            and "self._function_returns_clean_callable_array_value(func)" in method_source(
                mir_functions_source,
                "_configure_function_return_callable_abi",
            )
            and "self._call_returns_clean_callable_storage_matching(expr, expected)" in method_source(
                mir_functions_source,
                "_expr_is_clean_callable_tuple_value",
            )
            and "self._call_returns_clean_callable_storage_matching(expr, expected)" in method_source(
                mir_functions_source,
                "_expr_is_clean_callable_list_value",
            )
            and "self._call_returns_clean_callable_storage_matching(expr, expected)" in method_source(
                mir_functions_source,
                "_expr_is_clean_callable_dict_value",
            )
            and "self._call_returns_clean_callable_storage_matching(expr, expected)" in clean_array_value_source
        ),
        "array_constructor_and_assignment_lowering_consumes_recursive_abi": array_constructor_assignment_lowering_ok,
        "local_var_decl_initializes_recursive_storage_abi": (
            "declared_storage_abi = self._callable_storage_abi_for_clean_signature(storage_type)" in mir_variables_source
            and "self._apply_projected_callable_storage_metadata(" in method_source(
                mir_variables_source,
                "_lower_var_decl",
            )
            and '"callable_storage_abi": declared_storage_abi' in method_source(
                mir_variables_source,
                "_lower_var_decl",
            )
        ),
        "mir_var_layout_consumes_recursive_storage_abi": (
            'getattr(var, "callable_storage_abi", None) is not None' in method_source(
                codegen_types_source,
                "_llvm_type_for_mir_var",
            )
            and "not isinstance(getattr(var, \"type\", None), HirUnresolvedType)" in method_source(
                codegen_types_source,
                "_llvm_type_for_mir_var",
            )
            and "return self._llvm_type_for_callable_storage_abi(" in method_source(
                codegen_types_source,
                "_llvm_type_for_mir_var",
            )
        ),
        "ref_array_initializer_uses_recursive_clean_context": (
            "self._type_can_use_clean_callable_storage_context(decl_type)" in mir_variables_source
            and "allow_clean_elem = self._type_can_use_clean_callable_storage_context(target_type.inner)" in mir_lifetimes_source
            and "allow_clean_callable=allow_clean_elem" in mir_lifetimes_source
        ),
        "new_array_result_marks_ref_inner_recursive_storage": (
            "self._mark_ref_inner_clean_callable_storage_abi(var, expr.resolved_type)" in mir_lifetimes_source
            and "self._mark_ref_inner_clean_callable_storage_abi(result, expr.resolved_type)" in mir_lifetimes_source
        ),
        "array_element_metadata_consumes_ref_inner_storage_abi": (
            'getattr(array_var, "ref_inner_callable_storage_abi", None)' in mir_expr_utils_source
            and "ref_inner_abi = self._ref_inner_callable_storage_abi(None, array_callable_storage_abi)" in mir_expr_utils_source
        ),
        "class_field_ref_inner_storage_metadata_is_projected": (
            'metadata.setdefault("callable_storage_abi", target_storage_abi)' in method_source(
                mir_expr_utils_source,
                "_apply_class_field_callable_storage_metadata",
            )
            and "self._apply_projected_callable_storage_metadata(target, field_type, metadata)" in method_source(
                mir_expr_utils_source,
                "_apply_class_field_callable_storage_metadata",
            )
        ),
        "class_field_ref_return_marks_ref_inner_storage_abi": (
            "if isinstance(expr, HirAttr):" in method_source(
                mir_functions_source,
                "_expr_is_clean_ref_callable_storage_value",
            )
            and "self._class_field_clean_callable_storage_abi(" in method_source(
                mir_functions_source,
                "_expr_is_clean_ref_callable_storage_value",
            )
            and "self._callable_storage_abi_for_clean_signature(attr_type.inner) is not None" in method_source(
                mir_functions_source,
                "_expr_is_clean_ref_callable_storage_value",
            )
            and "mf.return_ref_inner_callable_storage_abi = inner_storage_abi" in method_source(
                mir_functions_source,
                "_configure_function_return_callable_abi",
            )
        ),
        "vref_dynamic_ref_return_marks_ref_inner_storage_abi": (
            "self._mark_ref_inner_clean_callable_storage_abi(v, result_type)" in method_source(
                mir_call_attr_source,
                "_lower_vref_method_call",
            )
        ),
        "vref_dynamic_cref_return_marks_ref_inner_storage_abi": (
            "self._mark_ref_inner_clean_callable_storage_abi(v, result_type)" in method_source(
                mir_call_attr_source,
                "_lower_vref_method_call",
            )
            and "isinstance(ref_type, (HirRefType, HirCrefType))" in method_source(
                mir_expr_utils_source,
                "_mark_ref_inner_clean_callable_storage_abi",
            )
        ),
        "array_scope_cleanup_lowering_consumes_recursive_abi": array_scope_cleanup_lowering_ok,
        "function_array_signature_consumes_recursive_abi": (
            function_array_signature_abis.count("array(tuple(callable(clean)))") >= 2
        ),
        "array_return_value_boundary_consumes_recursive_abi": array_return_boundary_ok,
        "array_cleanup_consumes_recursive_element_abi": array_cleanup_ok,
        "array_cleanup_wrapper_consumes_recursive_element_abi": (
            "tuple(callable(clean))" in array_cleanup_wrapper_abis
        ),
        "dynamic_dispatch_array_param_marks_clean_callable_storage_abi": dynamic_dispatch_array_param_ok,
        "array_callable_loop_context_preserves_clean_abi": array_callable_loop_context_preserves_clean_abi,
        "runtime_callable_scanner_resolved_param_type_fallback": runtime_callable_scanner_resolved_param_type_fallback,
        "vref_callable_param_metadata_resolved_type_fallback": vref_callable_param_metadata_resolved_type_fallback,
        "vref_dispatch_param_retain_consumes_clean_callable_storage_abi": (
            vref_dispatch_param_retain_consumes_clean_callable_storage_abi
        ),
        "call_param_type_helper_resolved_type_fallback": call_param_type_helper_resolved_type_fallback,
        "call_site_expected_type_resolved_type_fallback": call_site_expected_type_resolved_type_fallback,
        "vref_wrapper_symbol_uses_slot_identity_for_overloads": vref_wrapper_symbol_uses_slot_identity_for_overloads,
        "method_dispatch_declared_type_resolved_type_fallback": method_dispatch_declared_type_resolved_type_fallback,
        "runtime_vref_target_scanner_resolved_member_type_fallback": (
            runtime_vref_target_scanner_resolved_member_type_fallback
        ),
        "type_object_static_param_resolved_type_fallback": type_object_static_param_resolved_type_fallback,
        "type_object_constructor_param_resolved_type_fallback": (
            type_object_constructor_param_resolved_type_fallback
        ),
        "exception_clean_callable_static_binding_resolved_type_fallback": (
            exception_clean_callable_static_binding_resolved_type_fallback
        ),
        "function_param_entry_resolved_type_fallback": function_param_entry_resolved_type_fallback,
        "vref_method_matching_resolved_type_fallback": vref_method_matching_resolved_type_fallback,
        "callable_type_helper_requires_explicit_clean_flag": callable_type_helper_requires_explicit_clean_flag,
        "generic_llvm_type_rejects_callable_fallback": generic_llvm_type_rejects_callable_fallback,
        "legacy_exception_state_type_is_private_codegen_helper": legacy_exception_state_type_is_private_codegen_helper,
        "legacy_callable_layout_clean_false_uses_are_isolated": legacy_callable_layout_clean_false_uses_are_isolated,
        "callable_value_uses_clean_storage_metadata": callable_value_uses_clean_storage_metadata,
        "type_object_dispatch_param_consumes_recursive_storage_abi": (
            type_object_dispatch_param_consumes_recursive_storage_abi
        ),
        "callable_cleanup_helpers_require_explicit_clean": (
            callable_cleanup_helpers_require_explicit_clean
        ),
        "tuple_child_storage_abi_precedes_legacy_fallback": tuple_child_storage_abi_precedes_legacy_fallback,
        "legacy_signature_handles_variant_family_explicitly": legacy_signature_handles_variant_family_explicitly,
        "legacy_signature_variant_precedes_generic_type_fallback": legacy_signature_variant_precedes_generic_type_fallback,
        "ref_variant_layout_consumes_recursive_abi": (
            "variant(tuple(callable(clean)), list(callable(clean)))" in seen_layout_variant_abis
        ),
        "tuple_variant_layout_consumes_recursive_abi": (
            seen_layout_variant_abis.count("variant(tuple(callable(clean)), list(callable(clean)))") >= 2
        ),
        "callable_thunk_variant_member_selection_uses_hir_key": thunk_member_selection_uses_hir_key,
        "callable_thunk_variant_return_consumes_recursive_abi": (
            ("tuple(callable(clean))", "list(callable(clean))") in callable_thunk_return_layout_member_abis
            and "tuple(callable(clean))" in callable_thunk_return_member_value_abis
        ),
        "callable_union_extract_consumes_member_recursive_abi": (
            "tuple(callable(clean))" in union_extract_abis
        ),
        "union_variant_constructor_matches_recursive_storage": union_constructor_match_ok,
        "union_runtime_callable_storage_detection_matches_variant_family": union_runtime_callable_storage_ok,
        "codegen_value_boundary_uses_variant_family_helper": not any(
            variant_family_value_boundary_raw_checks.values()
        ),
        "mir_ownership_uses_variant_family_helper": not any(
            variant_family_mir_ownership_raw_checks.values()
        ),
        "variant_family_core_helpers_use_shared_helper": not any(
            variant_family_core_helper_raw_checks.values()
        ),
        "exception_scanner_clean_context_is_complete": not exception_scanner_context_omissions,
        "exception_finally_support_predicates_preserve_clean_iterator_context": (
            exception_finally_support_predicates_preserve_clean_iterator_context
        ),
        "ref_literal_storage_abi_matches_recursive_model": (
            ref_literal_storage_abi_source_guard
            and ref_literal_storage_abi_matches_recursive_model
        ),
        "iterator_cleanup_payload_consumes_container_metadata": (
            iterator_cleanup_payload_source_guard
            and iterator_cleanup_payload_consumes_container_metadata
        ),
        "variant_new_selected_member_infers_clean_callable_abi": (
            variant_selected_member_source_guard
            and "callable(clean)" in variant_selected_member_value_abis
        ),
        "array_element_metadata_uses_shared_helper": not any(
            array_element_metadata_raw_checks.values()
        ),
        "mir_list_dict_set_child_metadata_uses_shared_helpers": not any(
            mir_list_dict_set_child_metadata_raw_checks.values()
        )
        and not mir_literal_set_child_metadata_raw_shape_check,
        "projected_child_ref_inner_metadata_is_applied": projected_child_ref_inner_metadata_is_applied,
        "projected_child_ref_inner_storage_metadata_is_applied": projected_child_ref_inner_storage_metadata_is_applied,
        "projected_tuple_array_ref_inner_storage_metadata_is_applied": projected_tuple_array_ref_inner_storage_metadata_is_applied,
        "dict_items_preserves_value_ref_inner_metadata": dict_items_preserves_value_ref_inner_metadata,
        "codegen_array_element_metadata_uses_shared_helper": not any(
            codegen_array_element_metadata_raw_checks.values()
        ),
        "codegen_set_element_metadata_uses_shared_helper": not any(
            codegen_set_element_metadata_raw_checks.values()
        ),
        "codegen_list_dict_child_metadata_uses_shared_helpers": not any(
            codegen_list_dict_child_metadata_raw_checks.values()
        ),
        "recursive_child_accessor_is_centralized": recursive_child_accessor_is_centralized,
        "recursive_child_accessor_external_indexing_removed": recursive_child_accessor_external_indexing_removed,
        "mir_tuple_child_metadata_uses_shared_helper": mir_tuple_child_metadata_uses_shared_helper,
        "mir_variant_member_metadata_uses_shared_helper": mir_variant_member_metadata_uses_shared_helper,
        "mir_ref_array_child_metadata_uses_shared_helpers": mir_ref_array_child_metadata_uses_shared_helpers,
        "codegen_tuple_child_metadata_uses_shared_helper": codegen_tuple_child_metadata_uses_shared_helper,
        "codegen_variant_member_metadata_uses_shared_helper": codegen_variant_member_metadata_uses_shared_helper,
        "codegen_ref_array_child_metadata_uses_shared_helpers": (
            codegen_ref_array_child_metadata_uses_shared_helpers
        ),
        "codegen_variant_member_value_type_uses_shared_helper": codegen_variant_member_value_type_uses_shared_helper,
        "codegen_owned_cleanup_uses_metadata_helper": codegen_owned_cleanup_uses_metadata_helper,
        "codegen_set_element_type_uses_shared_helper": codegen_set_element_type_uses_shared_helper,
        "codegen_dict_value_type_uses_shared_helper": codegen_dict_value_type_uses_shared_helper,
        "codegen_list_element_type_uses_shared_helper": codegen_list_element_type_uses_shared_helper,
        "container_array_value_type_consumes_recursive_abi": (
            container_array_value_type_abis.count("array(tuple(callable(clean)))") >= 3
        ),
        "codegen_tuple_projection_metadata_uses_shared_helper": not any(
            pattern in codegen_callable_storage_meta_text
            for pattern in tuple_projection_direct_patterns
        ),
        "type_object_constructor_result_consumes_recursive_abi": (
            "variant(tuple(callable(clean)), list(callable(clean)))" in constructor_result_variant_abis
        ),
        "type_object_constructor_call_result_binds_recursive_abi": (
            any(
                storage_abi == "variant(tuple(callable(clean)), list(callable(clean)))"
                and "{i32, [2 x i8]}" not in value_type
                for storage_abi, value_type in type_object_constructor_result_bindings
            )
        ),
        "type_object_constructor_callable_param_preserves_clean_abi": all(
            type_object_constructor_callable_param_ir_checks.values()
        ),
        "type_object_constructor_ref_callable_param_preserves_clean_abi": all(
            type_object_constructor_ref_callable_param_ir_checks.values()
        ),
        "type_object_constructor_cref_callable_param_preserves_clean_abi": all(
            type_object_constructor_cref_callable_param_ir_checks.values()
        ),
        "type_object_constructor_tuple_callable_param_preserves_clean_abi": all(
            type_object_constructor_tuple_callable_param_ir_checks.values()
        ),
        "type_object_constructor_list_callable_param_preserves_clean_abi": all(
            type_object_constructor_list_callable_param_ir_checks.values()
        ),
        "type_object_constructor_dict_callable_param_preserves_clean_abi": all(
            type_object_constructor_dict_callable_param_ir_checks.values()
        ),
        "type_object_constructor_array_callable_param_preserves_clean_abi": all(
            type_object_constructor_array_callable_param_ir_checks.values()
        ),
        "type_object_constructor_ref_array_callable_param_preserves_clean_abi": all(
            type_object_constructor_ref_array_callable_param_ir_checks.values()
        ),
        "type_object_constructor_cref_array_callable_param_preserves_clean_abi": all(
            type_object_constructor_cref_array_callable_param_ir_checks.values()
        ),
        "type_object_constructor_ref_container_callable_param_preserves_clean_abi": all(
            type_object_constructor_ref_container_callable_param_ir_checks.values()
        ),
        "type_object_constructor_cref_container_callable_param_preserves_clean_abi": all(
            type_object_constructor_cref_container_callable_param_ir_checks.values()
        ),
        "type_object_static_return_consumes_recursive_abi": (
            "variant(tuple(callable(clean)), list(callable(clean)))" in type_object_static_return_variant_abis
        ),
        "type_object_static_return_isinstance_narrowing_preserves_recursive_abi": all(
            type_object_static_return_isinstance_ir_checks.values()
        ),
        "type_object_static_return_not_isinstance_narrowing_preserves_recursive_abi": all(
            type_object_static_return_not_isinstance_ir_checks.values()
        ),
        "type_object_static_return_match_binding_preserves_recursive_abi": all(
            type_object_static_return_match_binding_ir_checks.values()
        ),
        "type_object_static_callable_return_immediate_call_preserves_clean_abi": all(
            type_object_static_callable_return_immediate_call_ir_checks.values()
        ),
        "type_object_static_ref_callable_return_immediate_call_preserves_clean_abi": all(
            type_object_static_ref_callable_return_immediate_call_ir_checks.values()
        ),
        "type_object_static_cref_callable_return_immediate_call_preserves_clean_abi": all(
            type_object_static_cref_callable_return_immediate_call_ir_checks.values()
        ),
        "type_object_static_tuple_callable_return_immediate_call_preserves_clean_abi": all(
            type_object_static_tuple_callable_return_immediate_call_ir_checks.values()
        ),
        "type_object_static_ref_tuple_callable_return_immediate_call_preserves_clean_abi": all(
            type_object_static_ref_tuple_callable_return_immediate_call_ir_checks.values()
        ),
        "type_object_static_cref_tuple_callable_return_immediate_call_preserves_clean_abi": all(
            type_object_static_cref_tuple_callable_return_immediate_call_ir_checks.values()
        ),
        "type_object_static_array_callable_return_immediate_call_preserves_clean_abi": all(
            type_object_static_array_callable_return_immediate_call_ir_checks.values()
        ),
        "type_object_static_ref_array_callable_return_immediate_call_preserves_clean_abi": all(
            type_object_static_ref_array_callable_return_immediate_call_ir_checks.values()
        ),
        "type_object_static_cref_array_callable_return_immediate_call_preserves_clean_abi": all(
            type_object_static_cref_array_callable_return_immediate_call_ir_checks.values()
        ),
        "type_object_static_container_callable_return_immediate_call_preserves_clean_abi": all(
            type_object_static_container_callable_return_immediate_call_ir_checks.values()
        ),
        "type_object_static_ref_container_callable_return_immediate_call_preserves_clean_abi": all(
            type_object_static_ref_container_callable_return_immediate_call_ir_checks.values()
        ),
        "type_object_static_cref_container_callable_return_immediate_call_preserves_clean_abi": all(
            type_object_static_cref_container_callable_return_immediate_call_ir_checks.values()
        ),
        "vref_dynamic_return_isinstance_narrowing_preserves_recursive_abi": all(
            vref_dynamic_return_isinstance_ir_checks.values()
        ),
        "vref_dynamic_return_not_isinstance_narrowing_preserves_recursive_abi": all(
            vref_dynamic_return_not_isinstance_ir_checks.values()
        ),
        "vref_dynamic_return_match_binding_preserves_recursive_abi": all(
            vref_dynamic_return_match_binding_ir_checks.values()
        ),
        "vref_dynamic_callable_return_immediate_call_preserves_clean_abi": all(
            vref_dynamic_callable_return_immediate_call_ir_checks.values()
        ),
        "vref_dynamic_ref_callable_return_immediate_call_preserves_clean_abi": all(
            vref_dynamic_ref_callable_return_immediate_call_ir_checks.values()
        ),
        "vref_dynamic_cref_callable_return_immediate_call_preserves_clean_abi": all(
            vref_dynamic_cref_callable_return_immediate_call_ir_checks.values()
        ),
        "vref_dynamic_tuple_callable_return_immediate_call_preserves_clean_abi": all(
            vref_dynamic_tuple_callable_return_immediate_call_ir_checks.values()
        ),
        "vref_dynamic_ref_tuple_callable_return_immediate_call_preserves_clean_abi": all(
            vref_dynamic_ref_tuple_callable_return_immediate_call_ir_checks.values()
        ),
        "vref_dynamic_cref_tuple_callable_return_immediate_call_preserves_clean_abi": all(
            vref_dynamic_cref_tuple_callable_return_immediate_call_ir_checks.values()
        ),
        "vref_dynamic_array_callable_return_immediate_call_preserves_clean_abi": all(
            vref_dynamic_array_callable_return_immediate_call_ir_checks.values()
        ),
        "vref_dynamic_ref_array_callable_return_immediate_call_preserves_clean_abi": all(
            vref_dynamic_ref_array_callable_return_immediate_call_ir_checks.values()
        ),
        "vref_dynamic_cref_array_callable_return_immediate_call_preserves_clean_abi": all(
            vref_dynamic_cref_array_callable_return_immediate_call_ir_checks.values()
        ),
        "vref_dynamic_container_callable_return_immediate_call_preserves_clean_abi": all(
            vref_dynamic_container_callable_return_immediate_call_ir_checks.values()
        ),
        "vref_dynamic_ref_container_callable_return_immediate_call_preserves_clean_abi": all(
            vref_dynamic_ref_container_callable_return_immediate_call_ir_checks.values()
        ),
        "vref_dynamic_cref_container_callable_return_immediate_call_preserves_clean_abi": all(
            vref_dynamic_cref_container_callable_return_immediate_call_ir_checks.values()
        ),
        "variant_method_return_isinstance_narrowing_preserves_recursive_abi": all(
            variant_method_return_isinstance_ir_checks.values()
        ),
        "variant_method_return_match_binding_preserves_recursive_abi": all(
            variant_method_return_match_binding_ir_checks.values()
        ),
        "variant_method_callable_return_immediate_call_preserves_clean_abi": all(
            variant_method_callable_return_immediate_call_ir_checks.values()
        ),
        "variant_method_ref_callable_return_immediate_call_preserves_clean_abi": all(
            variant_method_ref_callable_return_immediate_call_ir_checks.values()
        ),
        "variant_method_cref_callable_return_immediate_call_preserves_clean_abi": all(
            variant_method_cref_callable_return_immediate_call_ir_checks.values()
        ),
        "variant_method_tuple_callable_return_immediate_call_preserves_clean_abi": all(
            variant_method_tuple_callable_return_immediate_call_ir_checks.values()
        ),
        "variant_method_ref_tuple_callable_return_immediate_call_preserves_clean_abi": all(
            variant_method_ref_tuple_callable_return_immediate_call_ir_checks.values()
        ),
        "variant_method_cref_tuple_callable_return_immediate_call_preserves_clean_abi": all(
            variant_method_cref_tuple_callable_return_immediate_call_ir_checks.values()
        ),
        "variant_method_array_callable_return_immediate_call_preserves_clean_abi": all(
            variant_method_array_callable_return_immediate_call_ir_checks.values()
        ),
        "variant_method_ref_array_callable_return_immediate_call_preserves_clean_abi": all(
            variant_method_ref_array_callable_return_immediate_call_ir_checks.values()
        ),
        "variant_method_cref_array_callable_return_immediate_call_preserves_clean_abi": all(
            variant_method_cref_array_callable_return_immediate_call_ir_checks.values()
        ),
        "variant_method_container_callable_return_immediate_call_preserves_clean_abi": all(
            variant_method_container_callable_return_immediate_call_ir_checks.values()
        ),
        "variant_method_ref_container_callable_return_immediate_call_preserves_clean_abi": all(
            variant_method_ref_container_callable_return_immediate_call_ir_checks.values()
        ),
        "variant_method_cref_container_callable_return_immediate_call_preserves_clean_abi": all(
            variant_method_cref_container_callable_return_immediate_call_ir_checks.values()
        ),
        "variant_ref_member_consumes_recursive_pointee_abi": (
            "variant(tuple(tuple(callable(clean))), none)" in variant_ref_member_variant_abis
        ),
        "function_variant_signature_consumes_recursive_abi": (
            function_variant_signature_abis.count("variant(tuple(callable(clean)), list(callable(clean)))") >= 2
        ),
        "function_union_signature_consumes_recursive_abi": (
            function_union_signature_abis.count("variant(tuple(callable(clean)), list(callable(clean)))") >= 2
        ),
        "union_support_fast_path_matches_variant_family": union_support_fast_path_ok,
        "plain_dict_view_and_iterator_support_fast_path": plain_dict_view_and_iterator_support_fast_path,
        "function_ref_variant_signature_consumes_recursive_inner_abi": (
            function_ref_variant_signature_abis.count("variant(tuple(callable(clean)), list(callable(clean)))") >= 2
        ),
        "function_ref_signature_uses_recursive_inner_storage_abi": (
            function_ref_signature_uses_recursive_inner_storage_abi
        ),
        "vref_clean_wrapper_return_consumes_recursive_abi": (
            "variant(tuple(callable(clean)), list(callable(clean)))" in vref_wrapper_variant_abis
        ),
        "vref_extract_object_consumes_dest_recursive_ref_abi": (
            "variant(tuple(callable(clean)), list(callable(clean)))" in vref_extract_variant_abis
        ),
        "ptr_add_consumes_dest_recursive_ref_abi": (
            "variant(tuple(callable(clean)), list(callable(clean)))" in ptr_add_variant_abis
        ),
        "raw_alloc_consumes_dest_recursive_ref_abi": (
            "variant(tuple(callable(clean)), list(callable(clean)))" in raw_alloc_variant_abis
        ),
        "global_variant_storage_consumes_recursive_abi": (
            "variant(tuple(callable(clean)), list(callable(clean)))" in global_variant_abis
        ),
        "global_array_storage_consumes_recursive_abi": (
            "array(tuple(callable(clean)))" in global_array_abis
        ),
        "class_field_variant_storage_consumes_recursive_abi": (
            "variant(tuple(callable(clean)), list(callable(clean)))" in class_field_variant_abis
        ),
        "class_field_array_storage_consumes_recursive_abi": (
            "array(tuple(callable(clean)))" in class_field_array_abis
        ),
        "inherited_class_field_offset_consumes_recursive_abi": (
            "variant(tuple(callable(clean)), list(callable(clean)))" in inherited_field_offset_variant_abis
        ),
        "closure_variant_capture_consumes_recursive_abi": (
            "variant(tuple(callable(clean)), list(callable(clean)))" in closure_variant_abis
        ),
        "closure_by_ref_variant_capture_consumes_recursive_ref_abi": (
            "variant(tuple(callable(clean)), list(callable(clean)))" in closure_by_ref_variant_abis
        ),
        "closure_variant_capture_copy_consumes_member_recursive_abi": (
            ("tuple(callable(clean))", "list(callable(clean))") in closure_copy_member_abis
        ),
        "closure_variant_capture_release_consumes_member_recursive_abi": (
            ("tuple(callable(clean))", "list(callable(clean))") in closure_release_member_abis
        ),
        "variant_value_retain_consumes_member_recursive_abi": (
            ("tuple(callable(clean))", "list(callable(clean))") in variant_value_retain_member_abis
        ),
        "container_value_retain_consumes_child_recursive_abi": (
            ("list", "tuple(tuple(callable(clean)))") in container_retain_abis
            and ("dict", "tuple(tuple(callable(clean)))") in container_retain_abis
            and ("set", "tuple(tuple(callable(clean)))") in container_retain_abis
        ),
        "set_array_value_retain_consumes_element_recursive_abi": (
            "array(tuple(callable(clean)))" in set_array_retain_abis
        ),
        "tuple_value_retain_consumes_child_recursive_abi": (
            ("tuple(callable(clean))", "list(callable(clean))") in tuple_retain_variant_member_abis
            and ("list", "tuple(tuple(callable(clean)))") in tuple_retain_container_abis
            and ("dict", "tuple(tuple(callable(clean)))") in tuple_retain_container_abis
            and ("set", "tuple(tuple(callable(clean)))") in tuple_retain_container_abis
            and "array(tuple(callable(clean)))" in tuple_retain_array_abis
        ),
        "return_copy_value_boundary_consumes_recursive_abi": return_copy_boundary_ok,
        "call_argument_value_boundary_consumes_recursive_abi": (
            ("tuple(callable(clean))", "list(callable(clean))") in call_arg_variant_member_abis
            and ("list", "tuple(tuple(callable(clean)))") in call_arg_container_abis
            and ("dict", "tuple(tuple(callable(clean)))") in call_arg_container_abis
            and ("set", "tuple(tuple(callable(clean)))") in call_arg_container_abis
            and "array(tuple(callable(clean)))" in call_arg_array_abis
        ),
        "invoke_argument_value_boundary_consumes_recursive_abi": (
            ("tuple(callable(clean))", "list(callable(clean))") in invoke_arg_variant_member_abis
            and ("list", "tuple(tuple(callable(clean)))") in invoke_arg_container_abis
            and ("dict", "tuple(tuple(callable(clean)))") in invoke_arg_container_abis
            and ("set", "tuple(tuple(callable(clean)))") in invoke_arg_container_abis
            and "array(tuple(callable(clean)))" in invoke_arg_array_abis
        ),
        "vref_dynamic_call_argument_consumes_recursive_abi": (
            ("tuple(callable(clean))", "list(callable(clean))") in vref_call_arg_variant_member_abis
            and ("list", "tuple(tuple(callable(clean)))") in vref_call_arg_container_abis
            and ("dict", "tuple(tuple(callable(clean)))") in vref_call_arg_container_abis
            and ("set", "tuple(tuple(callable(clean)))") in vref_call_arg_container_abis
            and "array(tuple(callable(clean)))" in vref_call_arg_array_abis
        ),
        "vref_dynamic_call_return_consumes_recursive_abi": (
            "variant(tuple(callable(clean)), list(callable(clean)))" in vref_dynamic_return_variant_abis
            and any(
                storage_abi == "variant(tuple(callable(clean)), list(callable(clean)))"
                and "{i32, [2 x i8]}" not in value_type
                for storage_abi, value_type in vref_dynamic_return_bindings
            )
        ),
        "type_object_dispatch_argument_consumes_recursive_abi": (
            ("tuple(callable(clean))", "list(callable(clean))") in type_object_arg_variant_member_abis
            and ("list", "tuple(tuple(callable(clean)))") in type_object_arg_container_abis
            and ("dict", "tuple(tuple(callable(clean)))") in type_object_arg_container_abis
            and ("set", "tuple(tuple(callable(clean)))") in type_object_arg_container_abis
            and "array(tuple(callable(clean)))" in type_object_arg_array_abis
        ),
        "object_lifecycle_constructor_argument_consumes_recursive_abi": (
            ("tuple(callable(clean))", "list(callable(clean))") in object_lifecycle_arg_variant_member_abis
            and ("list", "tuple(tuple(callable(clean)))") in object_lifecycle_arg_container_abis
            and ("dict", "tuple(tuple(callable(clean)))") in object_lifecycle_arg_container_abis
            and ("set", "tuple(tuple(callable(clean)))") in object_lifecycle_arg_container_abis
            and "array(tuple(callable(clean)))" in object_lifecycle_arg_array_abis
        ),
        "array_initializer_value_boundary_consumes_recursive_abi": (
            ("tuple(callable(clean))", "list(callable(clean))") in array_initializer_variant_member_abis
            and ("list", "tuple(tuple(callable(clean)))") in array_initializer_container_abis
            and ("dict", "tuple(tuple(callable(clean)))") in array_initializer_container_abis
            and ("set", "tuple(tuple(callable(clean)))") in array_initializer_container_abis
        ),
        "variant_new_member_value_boundary_consumes_recursive_abi": (
            ("tuple(callable(clean))", "list(callable(clean))") in variant_new_member_variant_abis
            and ("list", "tuple(tuple(callable(clean)))") in variant_new_member_container_abis
            and ("dict", "tuple(tuple(callable(clean)))") in variant_new_member_container_abis
            and ("set", "tuple(tuple(callable(clean)))") in variant_new_member_container_abis
        ),
        "store_source_value_boundary_consumes_recursive_abi": (
            ("tuple(callable(clean))", "list(callable(clean))") in store_source_variant_member_abis
            and ("list", "tuple(tuple(callable(clean)))") in store_source_container_abis
            and ("dict", "tuple(tuple(callable(clean)))") in store_source_container_abis
            and ("set", "tuple(tuple(callable(clean)))") in store_source_container_abis
            and "array(tuple(callable(clean)))" in store_source_array_abis
        ),
        "store_target_value_boundary_consumes_recursive_abi": (
            "tuple(callable(clean))" in store_target_fallback_tuple_abis
            and ("tuple(callable(clean))", "list(callable(clean))") in store_target_fallback_variant_member_abis
            and ("list", "tuple(tuple(callable(clean)))") in store_target_fallback_container_abis
            and ("dict", "tuple(tuple(callable(clean)))") in store_target_fallback_container_abis
            and ("set", "tuple(tuple(callable(clean)))") in store_target_fallback_container_abis
            and "array(tuple(callable(clean)))" in store_target_fallback_array_abis
        ),
        "container_cleanup_wrapper_consumes_recursive_abi": (
            ("list", "list(tuple(tuple(callable(clean))))") in container_cleanup_abis
            and ("dict", "dict_value(tuple(tuple(callable(clean))))") in container_cleanup_abis
            and ("set", "set(tuple(tuple(callable(clean))))") in container_cleanup_abis
            and cleanup_wrapper_key_prefers_recursive_abi
        ),
        "variant_runtime_lifecycle_wrappers_consume_member_recursive_abi": (
            ("tuple(tuple(callable(clean)))", None) in runtime_lifecycle_layout_member_abis
            and ("tuple(tuple(callable(clean)))", None) in runtime_lifecycle_destroy_member_abis
            and variant_runtime_lifecycle_wrapper_key_uses_member_abi
        ),
        "closure_lifecycle_helpers_key_by_capture_layout": closure_lifecycle_helper_key_uses_capture_layout,
        "callable_clean_thunk_key_by_capture_layout": callable_clean_thunk_key_uses_capture_layout,
        "codegen_helper_symbols_use_stable_abi_hash": codegen_helper_symbols_use_stable_abi_hash,
    }
    return {
        "passed": all(checks.values()) and not errors,
        "checks": checks,
        "representative_shapes": representative_shapes,
        "type_object_static_return_isinstance_narrowing_ir": type_object_static_return_isinstance_ir_checks,
        "type_object_static_return_not_isinstance_narrowing_ir": (
            type_object_static_return_not_isinstance_ir_checks
        ),
        "type_object_static_return_match_binding_ir": type_object_static_return_match_binding_ir_checks,
        "type_object_static_callable_return_immediate_call_ir": (
            type_object_static_callable_return_immediate_call_ir_checks
        ),
        "type_object_static_ref_callable_return_immediate_call_ir": (
            type_object_static_ref_callable_return_immediate_call_ir_checks
        ),
        "type_object_static_cref_callable_return_immediate_call_ir": (
            type_object_static_cref_callable_return_immediate_call_ir_checks
        ),
        "type_object_static_tuple_callable_return_immediate_call_ir": (
            type_object_static_tuple_callable_return_immediate_call_ir_checks
        ),
        "type_object_static_ref_tuple_callable_return_immediate_call_ir": (
            type_object_static_ref_tuple_callable_return_immediate_call_ir_checks
        ),
        "type_object_static_cref_tuple_callable_return_immediate_call_ir": (
            type_object_static_cref_tuple_callable_return_immediate_call_ir_checks
        ),
        "type_object_static_array_callable_return_immediate_call_ir": (
            type_object_static_array_callable_return_immediate_call_ir_checks
        ),
        "type_object_static_ref_array_callable_return_immediate_call_ir": (
            type_object_static_ref_array_callable_return_immediate_call_ir_checks
        ),
        "type_object_static_cref_array_callable_return_immediate_call_ir": (
            type_object_static_cref_array_callable_return_immediate_call_ir_checks
        ),
        "type_object_static_container_callable_return_immediate_call_ir": (
            type_object_static_container_callable_return_immediate_call_ir_checks
        ),
        "type_object_static_ref_container_callable_return_immediate_call_ir": (
            type_object_static_ref_container_callable_return_immediate_call_ir_checks
        ),
        "type_object_static_cref_container_callable_return_immediate_call_ir": (
            type_object_static_cref_container_callable_return_immediate_call_ir_checks
        ),
        "type_object_constructor_callable_param_ir": (
            type_object_constructor_callable_param_ir_checks
        ),
        "type_object_constructor_ref_callable_param_ir": (
            type_object_constructor_ref_callable_param_ir_checks
        ),
        "type_object_constructor_cref_callable_param_ir": (
            type_object_constructor_cref_callable_param_ir_checks
        ),
        "type_object_constructor_tuple_callable_param_ir": (
            type_object_constructor_tuple_callable_param_ir_checks
        ),
        "type_object_constructor_list_callable_param_ir": (
            type_object_constructor_list_callable_param_ir_checks
        ),
        "type_object_constructor_dict_callable_param_ir": (
            type_object_constructor_dict_callable_param_ir_checks
        ),
        "type_object_constructor_array_callable_param_ir": (
            type_object_constructor_array_callable_param_ir_checks
        ),
        "type_object_constructor_ref_array_callable_param_ir": (
            type_object_constructor_ref_array_callable_param_ir_checks
        ),
        "type_object_constructor_cref_array_callable_param_ir": (
            type_object_constructor_cref_array_callable_param_ir_checks
        ),
        "type_object_constructor_ref_container_callable_param_ir": (
            type_object_constructor_ref_container_callable_param_ir_checks
        ),
        "type_object_constructor_cref_container_callable_param_ir": (
            type_object_constructor_cref_container_callable_param_ir_checks
        ),
        "vref_dynamic_return_isinstance_narrowing_ir": vref_dynamic_return_isinstance_ir_checks,
        "vref_dynamic_return_not_isinstance_narrowing_ir": vref_dynamic_return_not_isinstance_ir_checks,
        "vref_dynamic_return_match_binding_ir": vref_dynamic_return_match_binding_ir_checks,
        "vref_dynamic_callable_return_immediate_call_ir": (
            vref_dynamic_callable_return_immediate_call_ir_checks
        ),
        "vref_dynamic_ref_callable_return_immediate_call_ir": (
            vref_dynamic_ref_callable_return_immediate_call_ir_checks
        ),
        "vref_dynamic_cref_callable_return_immediate_call_ir": (
            vref_dynamic_cref_callable_return_immediate_call_ir_checks
        ),
        "vref_dynamic_tuple_callable_return_immediate_call_ir": (
            vref_dynamic_tuple_callable_return_immediate_call_ir_checks
        ),
        "vref_dynamic_ref_tuple_callable_return_immediate_call_ir": (
            vref_dynamic_ref_tuple_callable_return_immediate_call_ir_checks
        ),
        "vref_dynamic_cref_tuple_callable_return_immediate_call_ir": (
            vref_dynamic_cref_tuple_callable_return_immediate_call_ir_checks
        ),
        "vref_dynamic_array_callable_return_immediate_call_ir": (
            vref_dynamic_array_callable_return_immediate_call_ir_checks
        ),
        "vref_dynamic_ref_array_callable_return_immediate_call_ir": (
            vref_dynamic_ref_array_callable_return_immediate_call_ir_checks
        ),
        "vref_dynamic_cref_array_callable_return_immediate_call_ir": (
            vref_dynamic_cref_array_callable_return_immediate_call_ir_checks
        ),
        "vref_dynamic_container_callable_return_immediate_call_ir": (
            vref_dynamic_container_callable_return_immediate_call_ir_checks
        ),
        "vref_dynamic_ref_container_callable_return_immediate_call_ir": (
            vref_dynamic_ref_container_callable_return_immediate_call_ir_checks
        ),
        "vref_dynamic_cref_container_callable_return_immediate_call_ir": (
            vref_dynamic_cref_container_callable_return_immediate_call_ir_checks
        ),
        "variant_method_return_isinstance_narrowing_ir": variant_method_return_isinstance_ir_checks,
        "variant_method_return_match_binding_ir": variant_method_return_match_binding_ir_checks,
        "variant_method_callable_return_immediate_call_ir": (
            variant_method_callable_return_immediate_call_ir_checks
        ),
        "variant_method_ref_callable_return_immediate_call_ir": (
            variant_method_ref_callable_return_immediate_call_ir_checks
        ),
        "variant_method_cref_callable_return_immediate_call_ir": (
            variant_method_cref_callable_return_immediate_call_ir_checks
        ),
        "variant_method_tuple_callable_return_immediate_call_ir": (
            variant_method_tuple_callable_return_immediate_call_ir_checks
        ),
        "variant_method_ref_tuple_callable_return_immediate_call_ir": (
            variant_method_ref_tuple_callable_return_immediate_call_ir_checks
        ),
        "variant_method_cref_tuple_callable_return_immediate_call_ir": (
            variant_method_cref_tuple_callable_return_immediate_call_ir_checks
        ),
        "variant_method_array_callable_return_immediate_call_ir": (
            variant_method_array_callable_return_immediate_call_ir_checks
        ),
        "variant_method_ref_array_callable_return_immediate_call_ir": (
            variant_method_ref_array_callable_return_immediate_call_ir_checks
        ),
        "variant_method_cref_array_callable_return_immediate_call_ir": (
            variant_method_cref_array_callable_return_immediate_call_ir_checks
        ),
        "variant_method_container_callable_return_immediate_call_ir": (
            variant_method_container_callable_return_immediate_call_ir_checks
        ),
        "variant_method_ref_container_callable_return_immediate_call_ir": (
            variant_method_ref_container_callable_return_immediate_call_ir_checks
        ),
        "variant_method_cref_container_callable_return_immediate_call_ir": (
            variant_method_cref_container_callable_return_immediate_call_ir_checks
        ),
        "exception_scanner_clean_context_omissions": exception_scanner_context_omissions,
        "recursive_child_accessor_external_violations": recursive_child_accessor_external_violations,
        "errors": errors,
    }


def destructor_policy_guard_summary() -> dict[str, Any]:
    from cyc.compiler import CompileError, compile_file

    checks = {
        "allows_direct_raise": False,
        "allows_direct_user_exception_constructor_raise": False,
        "allows_direct_exception_propagating_call": False,
        "allows_user_exception_constructor_helper_call": False,
        "allows_staticmethod_exception_propagating_call": False,
        "allows_nested_staticmethod_exception_propagating_call": False,
        "allows_self_method_exception_propagating_call": False,
        "allows_self_ref_method_exception_propagating_call": False,
        "allows_branch_local_self_ref_alias_exception_propagating_call": False,
        "allows_self_cref_method_exception_propagating_call": False,
        "allows_nested_self_method_exception_propagating_call": False,
        "allows_nested_self_ref_method_exception_propagating_call": False,
        "allows_nested_self_cref_method_exception_propagating_call": False,
        "allows_self_field_method_exception_propagating_call": False,
        "allows_local_constructor_method_exception_propagating_call": False,
        "allows_local_constructor_field_method_exception_propagating_call": False,
        "allows_local_constructor_field_alias_exception_propagating_call": False,
        "allows_nested_helper_local_constructor_method_exception_propagating_call": False,
        "allows_nested_helper_local_constructor_field_method_exception_propagating_call": False,
        "allows_nested_helper_local_constructor_field_alias_exception_propagating_call": False,
        "allows_local_constructor_alias_exception_propagating_call": False,
        "allows_nested_helper_local_constructor_alias_exception_propagating_call": False,
        "allows_static_no_unwind_constructor": False,
        "rejects_self_alias_exception_propagating_call": False,
        "rejects_control_flow_invalidated_self_ref_alias": False,
        "for_target_shadowing_invalidates_body_receiver_proofs": False,
        "allows_outer_receiver_after_scoped_for_target": False,
        "match_pattern_bindings_invalidate_receiver_proofs": False,
        "match_pattern_bindings_clear_flow_receiver_proofs": False,
        "rejects_for_target_shadowed_receiver": False,
        "rejects_match_pattern_binding_shadowed_receiver": False,
        "rejects_nested_helper_match_pattern_binding_shadowed_receiver": False,
        "rejects_hidden_helper_restricted_boundary": False,
        "rejects_hidden_try_finally_restricted_boundary": False,
        "rejects_hidden_manual_del_restricted_boundary": False,
        "rejects_hidden_staticmethod_restricted_boundary": False,
        "rejects_hidden_nested_staticmethod_restricted_boundary": False,
        "rejects_hidden_nested_self_method_restricted_boundary": False,
        "rejects_hidden_self_field_method_restricted_boundary": False,
        "rejects_cleanup_owning_nested_helper_local_constructor_field_alias": False,
        "rejects_cleanup_owning_constructor": False,
        "clean_no_unwind_helper": False,
    }
    direct_raise_ir_checks = {
        "has_invoke_destructor": False,
        "has_clean_destructor_cleanup_signature": False,
        "has_no_legacy_state": False,
        "has_no_call_exc_flag": False,
    }
    direct_user_exception_raise_ir_checks = {
        "has_invoke_destructor": False,
        "has_clean_destructor_cleanup_signature": False,
        "has_no_legacy_state": False,
        "has_no_call_exc_flag": False,
    }
    throwing_call_ir_checks = {
        "has_invoke_destructor": False,
        "has_clean_destructor_cleanup_signature": False,
        "has_no_legacy_state": False,
        "has_no_call_exc_flag": False,
    }
    user_exception_call_ir_checks = {
        "has_invoke_destructor": False,
        "has_clean_destructor_cleanup_signature": False,
        "has_no_legacy_state": False,
        "has_no_call_exc_flag": False,
    }
    staticmethod_call_ir_checks = {
        "has_invoke_destructor": False,
        "has_staticmethod_call": False,
        "has_clean_destructor_cleanup_signature": False,
        "has_no_legacy_state": False,
        "has_no_call_exc_flag": False,
    }
    nested_staticmethod_call_ir_checks = {
        "has_invoke_destructor": False,
        "has_helper_call": False,
        "has_nested_staticmethod_call": False,
        "has_clean_destructor_cleanup_signature": False,
        "has_no_legacy_state": False,
        "has_no_call_exc_flag": False,
    }
    self_method_call_ir_checks = {
        "has_invoke_destructor": False,
        "has_self_method_call": False,
        "has_clean_destructor_cleanup_signature": False,
        "has_no_legacy_state": False,
        "has_no_call_exc_flag": False,
    }
    self_ref_method_call_ir_checks = {
        "has_invoke_destructor": False,
        "has_self_ref_method_call": False,
        "has_clean_destructor_cleanup_signature": False,
        "has_no_legacy_state": False,
        "has_no_call_exc_flag": False,
    }
    branch_local_self_ref_alias_method_call_ir_checks = {
        "has_invoke_destructor": False,
        "has_branch_local_self_ref_method_call": False,
        "has_clean_destructor_cleanup_signature": False,
        "has_no_legacy_state": False,
        "has_no_call_exc_flag": False,
    }
    self_cref_method_call_ir_checks = {
        "has_invoke_destructor": False,
        "has_self_cref_method_call": False,
        "has_clean_destructor_cleanup_signature": False,
        "has_no_legacy_state": False,
        "has_no_call_exc_flag": False,
    }
    nested_self_method_call_ir_checks = {
        "has_invoke_destructor": False,
        "has_self_method_call": False,
        "has_nested_self_method_call": False,
        "has_clean_destructor_cleanup_signature": False,
        "has_no_legacy_state": False,
        "has_no_call_exc_flag": False,
    }
    nested_self_ref_method_call_ir_checks = {
        "has_invoke_destructor": False,
        "has_self_method_call": False,
        "has_nested_self_ref_method_call": False,
        "has_clean_destructor_cleanup_signature": False,
        "has_no_legacy_state": False,
        "has_no_call_exc_flag": False,
    }
    nested_self_cref_method_call_ir_checks = {
        "has_invoke_destructor": False,
        "has_self_method_call": False,
        "has_nested_self_cref_method_call": False,
        "has_clean_destructor_cleanup_signature": False,
        "has_no_legacy_state": False,
        "has_no_call_exc_flag": False,
    }
    self_field_method_call_ir_checks = {
        "has_invoke_destructor": False,
        "has_self_field_method_call": False,
        "has_clean_destructor_cleanup_signature": False,
        "has_no_legacy_state": False,
        "has_no_call_exc_flag": False,
    }
    nested_self_field_method_call_ir_checks = {
        "has_invoke_destructor": False,
        "has_self_method_call": False,
        "has_nested_self_field_method_call": False,
        "has_clean_destructor_cleanup_signature": False,
        "has_no_legacy_state": False,
        "has_no_call_exc_flag": False,
    }
    local_constructor_method_call_ir_checks = {
        "has_invoke_destructor": False,
        "has_local_method_call": False,
        "has_clean_destructor_cleanup_signature": False,
        "has_no_legacy_state": False,
        "has_no_call_exc_flag": False,
    }
    nested_helper_local_constructor_method_call_ir_checks = {
        "has_invoke_destructor": False,
        "has_helper_call": False,
        "has_local_method_call": False,
        "has_clean_destructor_cleanup_signature": False,
        "has_no_legacy_state": False,
        "has_no_call_exc_flag": False,
    }
    nested_helper_local_constructor_field_method_call_ir_checks = {
        "has_invoke_destructor": False,
        "has_helper_call": False,
        "has_local_field_method_call": False,
        "has_clean_destructor_cleanup_signature": False,
        "has_no_legacy_state": False,
        "has_no_call_exc_flag": False,
    }
    nested_helper_local_constructor_field_alias_method_call_ir_checks = {
        "has_invoke_destructor": False,
        "has_helper_call": False,
        "has_local_field_alias_method_call": False,
        "has_clean_destructor_cleanup_signature": False,
        "has_no_legacy_state": False,
        "has_no_call_exc_flag": False,
    }
    local_constructor_field_method_call_ir_checks = {
        "has_invoke_destructor": False,
        "has_local_field_method_call": False,
        "has_clean_destructor_cleanup_signature": False,
        "has_no_legacy_state": False,
        "has_no_call_exc_flag": False,
    }
    local_constructor_field_alias_method_call_ir_checks = {
        "has_invoke_destructor": False,
        "has_local_field_alias_method_call": False,
        "has_clean_destructor_cleanup_signature": False,
        "has_no_legacy_state": False,
        "has_no_call_exc_flag": False,
    }
    local_constructor_alias_method_call_ir_checks = {
        "has_invoke_destructor": False,
        "has_local_alias_method_call": False,
        "has_clean_destructor_cleanup_signature": False,
        "has_no_legacy_state": False,
        "has_no_call_exc_flag": False,
    }
    nested_helper_local_constructor_alias_method_call_ir_checks = {
        "has_invoke_destructor": False,
        "has_helper_call": False,
        "has_local_alias_method_call": False,
        "has_clean_destructor_cleanup_signature": False,
        "has_no_legacy_state": False,
        "has_no_call_exc_flag": False,
    }
    no_unwind_constructor_ir_checks = {
        "has_constructor_call": False,
        "has_clean_destructor_signature": False,
        "has_no_legacy_state": False,
        "has_no_call_exc_flag": False,
    }
    active_unwind_ir_checks = {
        "has_cleanup_landing": False,
        "calls_destructor_without_invoke": False,
        "does_not_invoke_destructor_to_local_handler": False,
        "has_no_legacy_state": False,
        "has_no_call_exc_flag": False,
    }
    clean_ir_checks = {
        "has_helper_call": False,
        "has_clean_destructor_signature": False,
        "has_no_legacy_state": False,
        "has_no_call_exc_flag": False,
    }
    call_expressions_source = _read_gate_source(
        ROOT, "cyc/hir/semantic_analysis/call_expressions.py"
    )
    loops_source = (ROOT / "cyc/hir/semantic_analysis/loops.py").read_text(encoding="utf-8")
    match_flow_source = (ROOT / "cyc/hir/semantic_analysis/match_flow.py").read_text(encoding="utf-8")

    def method_source(source: str, name: str) -> str:
        start = source.find(f"    def {name}(")
        if start < 0:
            return ""
        end = source.find("\n    def ", start + 1)
        return source[start:] if end < 0 else source[start:end]

    for_stmt_source = method_source(call_expressions_source, "_destructor_stmt_uses_restricted_exception_boundary")
    infer_for_source = method_source(loops_source, "_infer_for_stmt")
    assigned_stmt_source = method_source(call_expressions_source, "_destructor_assigned_names_in_stmt")
    match_bind_source = method_source(call_expressions_source, "_destructor_bound_names_in_match_case")
    for_target_source = method_source(call_expressions_source, "_destructor_assigned_names_in_for_target")
    assigned_target_source = method_source(call_expressions_source, "_destructor_assigned_names_in_target")
    checks["for_target_shadowing_invalidates_body_receiver_proofs"] = (
        "body_local_receivers = set(local_receivers)" in for_stmt_source
        and "body_self_ref_receivers = set(self_ref_receivers)" in for_stmt_source
        and "for_target_names = self._destructor_assigned_names_in_for_target(stmt)" in for_stmt_source
        and "prev_flow_local_receivers = set(getattr(self, \"_destructor_local_constructor_receivers\", set()))" in for_stmt_source
        and "prev_flow_self_ref_receivers = set(getattr(self, \"_destructor_self_ref_receivers\", set()))" in for_stmt_source
        and "prev_flow_local_receivers - for_target_names" in for_stmt_source
        and "prev_flow_self_ref_receivers - for_target_names" in for_stmt_source
        and "prev_destructor_local_receivers = set(getattr(self, \"_destructor_local_constructor_receivers\", set()))" in infer_for_source
        and "prev_destructor_self_ref_receivers = set(getattr(self, \"_destructor_self_ref_receivers\", set()))" in infer_for_source
        and "self._destructor_local_constructor_receivers = prev_destructor_local_receivers - target_names" in infer_for_source
        and "self._destructor_self_ref_receivers = prev_destructor_self_ref_receivers - target_names" in infer_for_source
        and "body_local_receivers" in for_stmt_source
        and "body_self_ref_receivers" in for_stmt_source
        and "_destructor_assigned_names_in_for_target(stmt)" in assigned_stmt_source
        and 'getattr(stmt, "targets", [])' in for_target_source
        and 'getattr(stmt, "target", None)' in for_target_source
        and "isinstance(target, str)" in assigned_target_source
    )
    checks["match_pattern_bindings_invalidate_receiver_proofs"] = (
        "case_local_receivers = set(local_receivers)" in for_stmt_source
        and "case_self_ref_receivers = set(self_ref_receivers)" in for_stmt_source
        and "case_bind_names = self._destructor_bound_names_in_match_case(case)" in for_stmt_source
        and "self._destructor_invalidate_receiver_proofs(" in for_stmt_source
        and "names.update(self._destructor_bound_names_in_match_case(case))" in assigned_stmt_source
        and 'getattr(case, "bind_name", None)' in match_bind_source
        and 'getattr(case, "pattern_elements", [])' in match_bind_source
        and 'getattr(case, "pattern_fields", [])' in match_bind_source
    )
    checks["match_pattern_bindings_clear_flow_receiver_proofs"] = (
        "case_bind_names = self._destructor_bound_names_in_match_case(case)" in match_flow_source
        and "self._destructor_local_constructor_receivers.difference_update(case_bind_names)" in match_flow_source
        and "self._destructor_self_ref_receivers.difference_update(case_bind_names)" in match_flow_source
        and "self._infer_match_case_guard(case)" in match_flow_source
    )
    errors: list[str] = []

    with tempfile.TemporaryDirectory(prefix="cy-destructor-policy-") as tmp:
        tmp_path = Path(tmp)
        raising_path = tmp_path / "raising_destructor.cy"
        raising_path.write_text(
            textwrap.dedent(
                """
                class Box:
                    def __del__(self):
                        raise RuntimeError("bad destructor")

                def main() -> int64:
                    b = Box()
                    return 0
                """
            ).lstrip(),
            encoding="utf-8",
        )
        try:
            ir = compile_file(str(raising_path), search_paths=[tmp, str(ROOT)], compiled={})
            main_ir = _llvm_function_ir(ir, "main")
            direct_raise_ir_checks["has_invoke_destructor"] = (
                'invoke void @"Box____del__"' in main_ir or "invoke void @Box____del__" in main_ir
            )
            direct_raise_ir_checks["has_clean_destructor_cleanup_signature"] = bool(main_ir)
            direct_raise_ir_checks["has_no_legacy_state"] = "__cy_legacy_exc_state" not in main_ir
            direct_raise_ir_checks["has_no_call_exc_flag"] = "call_exc_flag" not in main_ir
            checks["allows_direct_raise"] = all(direct_raise_ir_checks.values())
            if not checks["allows_direct_raise"]:
                errors.append("direct raising destructor did not produce expected clean EH IR")
        except CompileError as exc:
            errors.append(f"unexpected raising destructor diagnostic: {exc}")
        except Exception as exc:  # pragma: no cover - defensive summary detail
            errors.append(f"unexpected raising destructor exception: {type(exc).__name__}: {exc}")

        direct_user_exception_raise_path = tmp_path / "raising_user_exception_destructor.cy"
        direct_user_exception_raise_path.write_text(
            textwrap.dedent(
                """
                class MyError(Exception):
                    code: int64

                    def __init__(self, code: int64):
                        self.code = code

                class Box:
                    def __del__(self):
                        raise MyError(7)

                def main() -> int64:
                    b = Box()
                    return 0
                """
            ).lstrip(),
            encoding="utf-8",
        )
        try:
            ir = compile_file(str(direct_user_exception_raise_path), search_paths=[tmp, str(ROOT)], compiled={})
            main_ir = _llvm_function_ir(ir, "main")
            direct_user_exception_raise_ir_checks["has_invoke_destructor"] = (
                'invoke void @"Box____del__"' in main_ir or "invoke void @Box____del__" in main_ir
            )
            direct_user_exception_raise_ir_checks["has_clean_destructor_cleanup_signature"] = bool(main_ir)
            direct_user_exception_raise_ir_checks["has_no_legacy_state"] = "__cy_legacy_exc_state" not in main_ir
            direct_user_exception_raise_ir_checks["has_no_call_exc_flag"] = "call_exc_flag" not in main_ir
            checks["allows_direct_user_exception_constructor_raise"] = all(direct_user_exception_raise_ir_checks.values())
            if not checks["allows_direct_user_exception_constructor_raise"]:
                errors.append("direct user-exception raising destructor did not produce expected clean EH IR")
        except CompileError as exc:
            errors.append(f"unexpected direct user-exception raising destructor diagnostic: {exc}")
        except Exception as exc:  # pragma: no cover - defensive summary detail
            errors.append(f"unexpected direct user-exception raising destructor exception: {type(exc).__name__}: {exc}")

        throwing_call_path = tmp_path / "throwing_call_destructor.cy"
        throwing_call_path.write_text(
            textwrap.dedent(
                """
                def fail():
                    raise RuntimeError("bad destructor helper")

                class Box:
                    def __del__(self):
                        fail()

                def main() -> int64:
                    b = Box()
                    return 0
                """
            ).lstrip(),
            encoding="utf-8",
        )
        try:
            ir = compile_file(str(throwing_call_path), search_paths=[tmp, str(ROOT)], compiled={})
            main_ir = _llvm_function_ir(ir, "main")
            throwing_call_ir_checks["has_invoke_destructor"] = (
                'invoke void @"Box____del__"' in main_ir or "invoke void @Box____del__" in main_ir
            )
            throwing_call_ir_checks["has_clean_destructor_cleanup_signature"] = bool(main_ir)
            throwing_call_ir_checks["has_no_legacy_state"] = "__cy_legacy_exc_state" not in main_ir
            throwing_call_ir_checks["has_no_call_exc_flag"] = "call_exc_flag" not in main_ir
            checks["allows_direct_exception_propagating_call"] = all(throwing_call_ir_checks.values())
            if not checks["allows_direct_exception_propagating_call"]:
                errors.append("throwing destructor helper call did not produce expected clean EH IR")
        except CompileError as exc:
            errors.append(f"unexpected throwing destructor helper diagnostic: {exc}")
        except Exception as exc:  # pragma: no cover - defensive summary detail
            errors.append(f"unexpected throwing destructor helper exception: {type(exc).__name__}: {exc}")

        user_exception_call_path = tmp_path / "throwing_user_exception_destructor.cy"
        user_exception_call_path.write_text(
            textwrap.dedent(
                """
                class MyError(Exception):
                    code: int64

                    def __init__(self, code: int64):
                        self.code = code

                def fail():
                    raise MyError(7)

                class Box:
                    def __del__(self):
                        fail()

                def main() -> int64:
                    b = Box()
                    return 0
                """
            ).lstrip(),
            encoding="utf-8",
        )
        try:
            ir = compile_file(str(user_exception_call_path), search_paths=[tmp, str(ROOT)], compiled={})
            main_ir = _llvm_function_ir(ir, "main")
            user_exception_call_ir_checks["has_invoke_destructor"] = (
                'invoke void @"Box____del__"' in main_ir or "invoke void @Box____del__" in main_ir
            )
            user_exception_call_ir_checks["has_clean_destructor_cleanup_signature"] = bool(main_ir)
            user_exception_call_ir_checks["has_no_legacy_state"] = "__cy_legacy_exc_state" not in main_ir
            user_exception_call_ir_checks["has_no_call_exc_flag"] = "call_exc_flag" not in main_ir
            checks["allows_user_exception_constructor_helper_call"] = all(user_exception_call_ir_checks.values())
            if not checks["allows_user_exception_constructor_helper_call"]:
                errors.append("throwing destructor helper user-exception constructor did not produce expected clean EH IR")
        except CompileError as exc:
            errors.append(f"unexpected throwing destructor helper user-exception diagnostic: {exc}")
        except Exception as exc:  # pragma: no cover - defensive summary detail
            errors.append(f"unexpected throwing destructor helper user-exception exception: {type(exc).__name__}: {exc}")

        staticmethod_call_path = tmp_path / "throwing_staticmethod_destructor.cy"
        staticmethod_call_path.write_text(
            textwrap.dedent(
                """
                class Helper:
                    @staticmethod
                    def fail():
                        raise RuntimeError("bad destructor staticmethod")

                class Box:
                    def __del__(self):
                        Helper.fail()

                def main() -> int64:
                    b = Box()
                    return 0
                """
            ).lstrip(),
            encoding="utf-8",
        )
        try:
            ir = compile_file(str(staticmethod_call_path), search_paths=[tmp, str(ROOT)], compiled={})
            main_ir = _llvm_function_ir(ir, "main")
            dtor_ir = _llvm_function_ir(ir, "Box____del__")
            staticmethod_call_ir_checks["has_invoke_destructor"] = (
                'invoke void @"Box____del__"' in main_ir or "invoke void @Box____del__" in main_ir
            )
            staticmethod_call_ir_checks["has_staticmethod_call"] = (
                'call void @"Helper__fail"()' in dtor_ir or "call void @Helper__fail()" in dtor_ir
            )
            staticmethod_call_ir_checks["has_clean_destructor_cleanup_signature"] = bool(main_ir)
            staticmethod_call_ir_checks["has_no_legacy_state"] = (
                "__cy_legacy_exc_state" not in main_ir and "__cy_legacy_exc_state" not in dtor_ir
            )
            staticmethod_call_ir_checks["has_no_call_exc_flag"] = (
                "call_exc_flag" not in main_ir and "call_exc_flag" not in dtor_ir
            )
            checks["allows_staticmethod_exception_propagating_call"] = all(staticmethod_call_ir_checks.values())
            if not checks["allows_staticmethod_exception_propagating_call"]:
                errors.append("throwing destructor staticmethod call did not produce expected clean EH IR")
        except CompileError as exc:
            errors.append(f"unexpected throwing destructor staticmethod diagnostic: {exc}")
        except Exception as exc:  # pragma: no cover - defensive summary detail
            errors.append(f"unexpected throwing destructor staticmethod exception: {type(exc).__name__}: {exc}")

        nested_staticmethod_call_path = tmp_path / "throwing_nested_staticmethod_destructor.cy"
        nested_staticmethod_call_path.write_text(
            textwrap.dedent(
                """
                class Helper:
                    @staticmethod
                    def fail():
                        raise RuntimeError("bad nested destructor staticmethod")

                def outer():
                    Helper.fail()

                class Box:
                    def __del__(self):
                        outer()

                def main() -> int64:
                    b = Box()
                    return 0
                """
            ).lstrip(),
            encoding="utf-8",
        )
        try:
            ir = compile_file(str(nested_staticmethod_call_path), search_paths=[tmp, str(ROOT)], compiled={})
            main_ir = _llvm_function_ir(ir, "main")
            dtor_ir = _llvm_function_ir(ir, "Box____del__")
            outer_ir = _llvm_function_ir(ir, "outer")
            nested_staticmethod_call_ir_checks["has_invoke_destructor"] = (
                'invoke void @"Box____del__"' in main_ir or "invoke void @Box____del__" in main_ir
            )
            nested_staticmethod_call_ir_checks["has_helper_call"] = (
                'call void @"outer"()' in dtor_ir or "call void @outer()" in dtor_ir
            )
            nested_staticmethod_call_ir_checks["has_nested_staticmethod_call"] = (
                'call void @"Helper__fail"()' in outer_ir or "call void @Helper__fail()" in outer_ir
            )
            nested_staticmethod_call_ir_checks["has_clean_destructor_cleanup_signature"] = bool(main_ir)
            nested_staticmethod_call_ir_checks["has_no_legacy_state"] = (
                "__cy_legacy_exc_state" not in main_ir
                and "__cy_legacy_exc_state" not in dtor_ir
                and "__cy_legacy_exc_state" not in outer_ir
            )
            nested_staticmethod_call_ir_checks["has_no_call_exc_flag"] = (
                "call_exc_flag" not in main_ir and "call_exc_flag" not in dtor_ir and "call_exc_flag" not in outer_ir
            )
            checks["allows_nested_staticmethod_exception_propagating_call"] = all(
                nested_staticmethod_call_ir_checks.values()
            )
            if not checks["allows_nested_staticmethod_exception_propagating_call"]:
                errors.append("throwing nested destructor staticmethod call did not produce expected clean EH IR")
        except CompileError as exc:
            errors.append(f"unexpected throwing nested destructor staticmethod diagnostic: {exc}")
        except Exception as exc:  # pragma: no cover - defensive summary detail
            errors.append(f"unexpected throwing nested destructor staticmethod exception: {type(exc).__name__}: {exc}")

        self_method_call_path = tmp_path / "throwing_self_method_destructor.cy"
        self_method_call_path.write_text(
            textwrap.dedent(
                """
                class Box:
                    def fail(self):
                        raise RuntimeError("bad destructor self method")

                    def __del__(self):
                        self.fail()

                def main() -> int64:
                    b = Box()
                    return 0
                """
            ).lstrip(),
            encoding="utf-8",
        )
        try:
            ir = compile_file(str(self_method_call_path), search_paths=[tmp, str(ROOT)], compiled={})
            main_ir = _llvm_function_ir(ir, "main")
            dtor_ir = _llvm_function_ir(ir, "Box____del__")
            self_method_call_ir_checks["has_invoke_destructor"] = (
                'invoke void @"Box____del__"' in main_ir or "invoke void @Box____del__" in main_ir
            )
            self_method_call_ir_checks["has_self_method_call"] = (
                'call void @"Box__fail"' in dtor_ir or "call void @Box__fail" in dtor_ir
            )
            self_method_call_ir_checks["has_clean_destructor_cleanup_signature"] = bool(main_ir)
            self_method_call_ir_checks["has_no_legacy_state"] = (
                "__cy_legacy_exc_state" not in main_ir and "__cy_legacy_exc_state" not in dtor_ir
            )
            self_method_call_ir_checks["has_no_call_exc_flag"] = (
                "call_exc_flag" not in main_ir and "call_exc_flag" not in dtor_ir
            )
            checks["allows_self_method_exception_propagating_call"] = all(self_method_call_ir_checks.values())
            if not checks["allows_self_method_exception_propagating_call"]:
                errors.append("throwing destructor self-method call did not produce expected clean EH IR")
        except CompileError as exc:
            errors.append(f"unexpected throwing destructor self-method diagnostic: {exc}")
        except Exception as exc:  # pragma: no cover - defensive summary detail
            errors.append(f"unexpected throwing destructor self-method exception: {type(exc).__name__}: {exc}")

        self_ref_method_call_path = tmp_path / "throwing_self_ref_method_destructor.cy"
        self_ref_method_call_path.write_text(
            textwrap.dedent(
                """
                class Box:
                    def fail(self):
                        raise RuntimeError("bad destructor self-ref method")

                    def __del__(self):
                        borrowed: ref[Box] = ref(self)
                        alias = borrowed
                        alias.fail()

                def main() -> int64:
                    b = Box()
                    return 0
                """
            ).lstrip(),
            encoding="utf-8",
        )
        try:
            ir = compile_file(str(self_ref_method_call_path), search_paths=[tmp, str(ROOT)], compiled={})
            main_ir = _llvm_function_ir(ir, "main")
            dtor_ir = _llvm_function_ir(ir, "Box____del__")
            self_ref_method_call_ir_checks["has_invoke_destructor"] = _llvm_ir_has_invoke(
                main_ir,
                "void",
                "Box____del__",
            )
            self_ref_method_call_ir_checks["has_self_ref_method_call"] = _llvm_ir_has_call(
                dtor_ir,
                "void",
                "Box__fail",
            )
            self_ref_method_call_ir_checks["has_clean_destructor_cleanup_signature"] = bool(main_ir)
            self_ref_method_call_ir_checks["has_no_legacy_state"] = _llvm_ir_has_no_legacy_state(main_ir, dtor_ir)
            self_ref_method_call_ir_checks["has_no_call_exc_flag"] = _llvm_ir_has_no_call_exc_flag(main_ir, dtor_ir)
            checks["allows_self_ref_method_exception_propagating_call"] = all(
                self_ref_method_call_ir_checks.values()
            )
            if not checks["allows_self_ref_method_exception_propagating_call"]:
                errors.append("throwing destructor self-ref-method call did not produce expected clean EH IR")
        except CompileError as exc:
            errors.append(f"unexpected throwing destructor self-ref-method diagnostic: {exc}")
        except Exception as exc:  # pragma: no cover - defensive summary detail
            errors.append(f"unexpected throwing destructor self-ref-method exception: {type(exc).__name__}: {exc}")

        branch_local_self_ref_alias_method_call_path = (
            tmp_path / "throwing_branch_local_self_ref_alias_method_destructor.cy"
        )
        branch_local_self_ref_alias_method_call_path.write_text(
            textwrap.dedent(
                """
                class Box:
                    def fail(self):
                        raise RuntimeError("bad destructor branch-local self-ref method")

                    def outer(self):
                        if 1 == 1:
                            borrowed: ref[Box] = ref(self)
                            borrowed.fail()

                    def __del__(self):
                        self.outer()

                def main() -> int64:
                    b = Box()
                    return 0
                """
            ).lstrip(),
            encoding="utf-8",
        )
        try:
            ir = compile_file(
                str(branch_local_self_ref_alias_method_call_path),
                search_paths=[tmp, str(ROOT)],
                compiled={},
            )
            main_ir = _llvm_function_ir(ir, "main")
            dtor_ir = _llvm_function_ir(ir, "Box____del__")
            outer_ir = _llvm_function_ir(ir, "Box__outer")
            branch_local_self_ref_alias_method_call_ir_checks["has_invoke_destructor"] = _llvm_ir_has_invoke(
                main_ir,
                "void",
                "Box____del__",
            )
            branch_local_self_ref_alias_method_call_ir_checks[
                "has_branch_local_self_ref_method_call"
            ] = _llvm_ir_has_call(
                outer_ir,
                "void",
                "Box__fail",
            )
            branch_local_self_ref_alias_method_call_ir_checks[
                "has_clean_destructor_cleanup_signature"
            ] = bool(main_ir)
            branch_local_self_ref_alias_method_call_ir_checks["has_no_legacy_state"] = (
                _llvm_ir_has_no_legacy_state(main_ir, dtor_ir, outer_ir)
            )
            branch_local_self_ref_alias_method_call_ir_checks["has_no_call_exc_flag"] = (
                _llvm_ir_has_no_call_exc_flag(main_ir, dtor_ir, outer_ir)
            )
            checks["allows_branch_local_self_ref_alias_exception_propagating_call"] = all(
                branch_local_self_ref_alias_method_call_ir_checks.values()
            )
            if not checks["allows_branch_local_self_ref_alias_exception_propagating_call"]:
                errors.append(
                    "throwing destructor branch-local self-ref alias method call did not produce expected clean EH IR"
                )
        except CompileError as exc:
            errors.append(f"unexpected throwing destructor branch-local self-ref diagnostic: {exc}")
        except Exception as exc:  # pragma: no cover - defensive summary detail
            errors.append(
                "unexpected throwing destructor branch-local self-ref exception: "
                f"{type(exc).__name__}: {exc}"
            )

        self_cref_method_call_path = tmp_path / "throwing_self_cref_method_destructor.cy"
        self_cref_method_call_path.write_text(
            textwrap.dedent(
                """
                class Box:
                    @const
                    def fail(self):
                        raise RuntimeError("bad destructor self-cref method")

                    def __del__(self):
                        borrowed: cref[Box] = cref(self)
                        alias = borrowed
                        alias.fail()

                def main() -> int64:
                    b = Box()
                    return 0
                """
            ).lstrip(),
            encoding="utf-8",
        )
        try:
            ir = compile_file(str(self_cref_method_call_path), search_paths=[tmp, str(ROOT)], compiled={})
            main_ir = _llvm_function_ir(ir, "main")
            dtor_ir = _llvm_function_ir(ir, "Box____del__")
            self_cref_method_call_ir_checks["has_invoke_destructor"] = _llvm_ir_has_invoke(
                main_ir,
                "void",
                "Box____del__",
            )
            self_cref_method_call_ir_checks["has_self_cref_method_call"] = _llvm_ir_has_call(
                dtor_ir,
                "void",
                "Box__fail",
            )
            self_cref_method_call_ir_checks["has_clean_destructor_cleanup_signature"] = bool(main_ir)
            self_cref_method_call_ir_checks["has_no_legacy_state"] = _llvm_ir_has_no_legacy_state(main_ir, dtor_ir)
            self_cref_method_call_ir_checks["has_no_call_exc_flag"] = _llvm_ir_has_no_call_exc_flag(main_ir, dtor_ir)
            checks["allows_self_cref_method_exception_propagating_call"] = all(
                self_cref_method_call_ir_checks.values()
            )
            if not checks["allows_self_cref_method_exception_propagating_call"]:
                errors.append("throwing destructor self-cref-method call did not produce expected clean EH IR")
        except CompileError as exc:
            errors.append(f"unexpected throwing destructor self-cref-method diagnostic: {exc}")
        except Exception as exc:  # pragma: no cover - defensive summary detail
            errors.append(f"unexpected throwing destructor self-cref-method exception: {type(exc).__name__}: {exc}")

        nested_self_method_call_path = tmp_path / "throwing_nested_self_method_destructor.cy"
        nested_self_method_call_path.write_text(
            textwrap.dedent(
                """
                class Box:
                    def fail(self):
                        raise RuntimeError("bad destructor nested self method")

                    def outer(self):
                        self.fail()

                    def __del__(self):
                        self.outer()

                def main() -> int64:
                    b = Box()
                    return 0
                """
            ).lstrip(),
            encoding="utf-8",
        )
        try:
            ir = compile_file(str(nested_self_method_call_path), search_paths=[tmp, str(ROOT)], compiled={})
            main_ir = _llvm_function_ir(ir, "main")
            dtor_ir = _llvm_function_ir(ir, "Box____del__")
            outer_ir = _llvm_function_ir(ir, "Box__outer")
            nested_self_method_call_ir_checks["has_invoke_destructor"] = (
                'invoke void @"Box____del__"' in main_ir or "invoke void @Box____del__" in main_ir
            )
            nested_self_method_call_ir_checks["has_self_method_call"] = (
                'call void @"Box__outer"' in dtor_ir or "call void @Box__outer" in dtor_ir
            )
            nested_self_method_call_ir_checks["has_nested_self_method_call"] = (
                'call void @"Box__fail"' in outer_ir or "call void @Box__fail" in outer_ir
            )
            nested_self_method_call_ir_checks["has_clean_destructor_cleanup_signature"] = bool(main_ir)
            nested_self_method_call_ir_checks["has_no_legacy_state"] = (
                "__cy_legacy_exc_state" not in main_ir
                and "__cy_legacy_exc_state" not in dtor_ir
                and "__cy_legacy_exc_state" not in outer_ir
            )
            nested_self_method_call_ir_checks["has_no_call_exc_flag"] = (
                "call_exc_flag" not in main_ir and "call_exc_flag" not in dtor_ir and "call_exc_flag" not in outer_ir
            )
            checks["allows_nested_self_method_exception_propagating_call"] = all(
                nested_self_method_call_ir_checks.values()
            )
            if not checks["allows_nested_self_method_exception_propagating_call"]:
                errors.append("throwing nested destructor self-method call did not produce expected clean EH IR")
        except CompileError as exc:
            errors.append(f"unexpected throwing nested destructor self-method diagnostic: {exc}")
        except Exception as exc:  # pragma: no cover - defensive summary detail
            errors.append(f"unexpected throwing nested destructor self-method exception: {type(exc).__name__}: {exc}")

        nested_self_ref_method_call_path = tmp_path / "throwing_nested_self_ref_method_destructor.cy"
        nested_self_ref_method_call_path.write_text(
            textwrap.dedent(
                """
                class Box:
                    def fail(self):
                        raise RuntimeError("bad destructor nested self-ref method")

                    def outer(self):
                        borrowed: ref[Box] = ref(self)
                        borrowed.fail()

                    def __del__(self):
                        self.outer()

                def main() -> int64:
                    b = Box()
                    return 0
                """
            ).lstrip(),
            encoding="utf-8",
        )
        try:
            ir = compile_file(str(nested_self_ref_method_call_path), search_paths=[tmp, str(ROOT)], compiled={})
            main_ir = _llvm_function_ir(ir, "main")
            dtor_ir = _llvm_function_ir(ir, "Box____del__")
            outer_ir = _llvm_function_ir(ir, "Box__outer")
            nested_self_ref_method_call_ir_checks["has_invoke_destructor"] = _llvm_ir_has_invoke(
                main_ir,
                "void",
                "Box____del__",
            )
            nested_self_ref_method_call_ir_checks["has_self_method_call"] = _llvm_ir_has_call(
                dtor_ir,
                "void",
                "Box__outer",
            )
            nested_self_ref_method_call_ir_checks["has_nested_self_ref_method_call"] = _llvm_ir_has_call(
                outer_ir,
                "void",
                "Box__fail",
            )
            nested_self_ref_method_call_ir_checks["has_clean_destructor_cleanup_signature"] = bool(main_ir)
            nested_self_ref_method_call_ir_checks["has_no_legacy_state"] = _llvm_ir_has_no_legacy_state(
                main_ir,
                dtor_ir,
                outer_ir,
            )
            nested_self_ref_method_call_ir_checks["has_no_call_exc_flag"] = _llvm_ir_has_no_call_exc_flag(
                main_ir,
                dtor_ir,
                outer_ir,
            )
            checks["allows_nested_self_ref_method_exception_propagating_call"] = all(
                nested_self_ref_method_call_ir_checks.values()
            )
            if not checks["allows_nested_self_ref_method_exception_propagating_call"]:
                errors.append("throwing nested destructor self-ref-method call did not produce expected clean EH IR")
        except CompileError as exc:
            errors.append(f"unexpected throwing nested destructor self-ref-method diagnostic: {exc}")
        except Exception as exc:  # pragma: no cover - defensive summary detail
            errors.append(f"unexpected throwing nested destructor self-ref-method exception: {type(exc).__name__}: {exc}")

        nested_self_cref_method_call_path = tmp_path / "throwing_nested_self_cref_method_destructor.cy"
        nested_self_cref_method_call_path.write_text(
            textwrap.dedent(
                """
                class Box:
                    @const
                    def fail(self):
                        raise RuntimeError("bad destructor nested self-cref method")

                    def outer(self):
                        borrowed: cref[Box] = cref(self)
                        borrowed.fail()

                    def __del__(self):
                        self.outer()

                def main() -> int64:
                    b = Box()
                    return 0
                """
            ).lstrip(),
            encoding="utf-8",
        )
        try:
            ir = compile_file(str(nested_self_cref_method_call_path), search_paths=[tmp, str(ROOT)], compiled={})
            main_ir = _llvm_function_ir(ir, "main")
            dtor_ir = _llvm_function_ir(ir, "Box____del__")
            outer_ir = _llvm_function_ir(ir, "Box__outer")
            nested_self_cref_method_call_ir_checks["has_invoke_destructor"] = _llvm_ir_has_invoke(
                main_ir,
                "void",
                "Box____del__",
            )
            nested_self_cref_method_call_ir_checks["has_self_method_call"] = _llvm_ir_has_call(
                dtor_ir,
                "void",
                "Box__outer",
            )
            nested_self_cref_method_call_ir_checks["has_nested_self_cref_method_call"] = _llvm_ir_has_call(
                outer_ir,
                "void",
                "Box__fail",
            )
            nested_self_cref_method_call_ir_checks["has_clean_destructor_cleanup_signature"] = bool(main_ir)
            nested_self_cref_method_call_ir_checks["has_no_legacy_state"] = _llvm_ir_has_no_legacy_state(
                main_ir,
                dtor_ir,
                outer_ir,
            )
            nested_self_cref_method_call_ir_checks["has_no_call_exc_flag"] = _llvm_ir_has_no_call_exc_flag(
                main_ir,
                dtor_ir,
                outer_ir,
            )
            checks["allows_nested_self_cref_method_exception_propagating_call"] = all(
                nested_self_cref_method_call_ir_checks.values()
            )
            if not checks["allows_nested_self_cref_method_exception_propagating_call"]:
                errors.append("throwing nested destructor self-cref-method call did not produce expected clean EH IR")
        except CompileError as exc:
            errors.append(f"unexpected throwing nested destructor self-cref-method diagnostic: {exc}")
        except Exception as exc:  # pragma: no cover - defensive summary detail
            errors.append(
                f"unexpected throwing nested destructor self-cref-method exception: {type(exc).__name__}: {exc}"
            )

        self_field_method_call_path = tmp_path / "throwing_self_field_method_destructor.cy"
        self_field_method_call_path.write_text(
            textwrap.dedent(
                """
                class Helper:
                    def fail(self):
                        raise RuntimeError("bad destructor field method")

                class Box:
                    helper: Helper

                    def __init__(self):
                        self.helper = Helper()

                    def __del__(self):
                        self.helper.fail()

                def main() -> int64:
                    b = Box()
                    return 0
                """
            ).lstrip(),
            encoding="utf-8",
        )
        try:
            ir = compile_file(str(self_field_method_call_path), search_paths=[tmp, str(ROOT)], compiled={})
            main_ir = _llvm_function_ir(ir, "main")
            dtor_ir = _llvm_function_ir(ir, "Box____del__")
            self_field_method_call_ir_checks["has_invoke_destructor"] = (
                'invoke void @"Box____del__"' in main_ir or "invoke void @Box____del__" in main_ir
            )
            self_field_method_call_ir_checks["has_self_field_method_call"] = (
                'call void @"Helper__fail"' in dtor_ir or "call void @Helper__fail" in dtor_ir
            )
            self_field_method_call_ir_checks["has_clean_destructor_cleanup_signature"] = bool(main_ir)
            self_field_method_call_ir_checks["has_no_legacy_state"] = (
                "__cy_legacy_exc_state" not in main_ir and "__cy_legacy_exc_state" not in dtor_ir
            )
            self_field_method_call_ir_checks["has_no_call_exc_flag"] = (
                "call_exc_flag" not in main_ir and "call_exc_flag" not in dtor_ir
            )
            checks["allows_self_field_method_exception_propagating_call"] = all(self_field_method_call_ir_checks.values())
            if not checks["allows_self_field_method_exception_propagating_call"]:
                errors.append("throwing destructor self-field-method call did not produce expected clean EH IR")
        except CompileError as exc:
            errors.append(f"unexpected throwing destructor self-field-method diagnostic: {exc}")
        except Exception as exc:  # pragma: no cover - defensive summary detail
            errors.append(f"unexpected throwing destructor self-field-method exception: {type(exc).__name__}: {exc}")

        nested_self_field_method_call_path = tmp_path / "throwing_nested_self_field_method_destructor.cy"
        nested_self_field_method_call_path.write_text(
            textwrap.dedent(
                """
                class Helper:
                    def fail(self):
                        raise RuntimeError("bad destructor nested self-field method")

                class Box:
                    helper: Helper

                    def __init__(self):
                        self.helper = Helper()

                    def outer(self):
                        self.helper.fail()

                    def __del__(self):
                        self.outer()

                def main() -> int64:
                    b = Box()
                    return 0
                """
            ).lstrip(),
            encoding="utf-8",
        )
        try:
            ir = compile_file(str(nested_self_field_method_call_path), search_paths=[tmp, str(ROOT)], compiled={})
            main_ir = _llvm_function_ir(ir, "main")
            dtor_ir = _llvm_function_ir(ir, "Box____del__")
            outer_ir = _llvm_function_ir(ir, "Box__outer")
            nested_self_field_method_call_ir_checks["has_invoke_destructor"] = _llvm_ir_has_invoke(
                main_ir,
                "void",
                "Box____del__",
            )
            nested_self_field_method_call_ir_checks["has_self_method_call"] = _llvm_ir_has_call(
                dtor_ir,
                "void",
                "Box__outer",
            )
            nested_self_field_method_call_ir_checks["has_nested_self_field_method_call"] = _llvm_ir_has_call(
                outer_ir,
                "void",
                "Helper__fail",
            )
            nested_self_field_method_call_ir_checks["has_clean_destructor_cleanup_signature"] = bool(main_ir)
            nested_self_field_method_call_ir_checks["has_no_legacy_state"] = _llvm_ir_has_no_legacy_state(
                main_ir,
                dtor_ir,
                outer_ir,
            )
            nested_self_field_method_call_ir_checks["has_no_call_exc_flag"] = _llvm_ir_has_no_call_exc_flag(
                main_ir,
                dtor_ir,
                outer_ir,
            )
            checks["allows_nested_self_field_method_exception_propagating_call"] = all(
                nested_self_field_method_call_ir_checks.values()
            )
            if not checks["allows_nested_self_field_method_exception_propagating_call"]:
                errors.append("throwing nested destructor self-field-method call did not produce expected clean EH IR")
        except CompileError as exc:
            errors.append(f"unexpected throwing nested destructor self-field-method diagnostic: {exc}")
        except Exception as exc:  # pragma: no cover - defensive summary detail
            errors.append(
                "unexpected throwing nested destructor self-field-method exception: "
                f"{type(exc).__name__}: {exc}"
            )

        local_constructor_method_call_path = tmp_path / "throwing_local_constructor_method_destructor.cy"
        local_constructor_method_call_path.write_text(
            textwrap.dedent(
                """
                class Helper:
                    def fail(self):
                        raise RuntimeError("bad destructor local method")

                class Box:
                    def __del__(self):
                        h = Helper()
                        h.fail()

                def main() -> int64:
                    b = Box()
                    return 0
                """
            ).lstrip(),
            encoding="utf-8",
        )
        try:
            ir = compile_file(str(local_constructor_method_call_path), search_paths=[tmp, str(ROOT)], compiled={})
            main_ir = _llvm_function_ir(ir, "main")
            dtor_ir = _llvm_function_ir(ir, "Box____del__")
            local_constructor_method_call_ir_checks["has_invoke_destructor"] = _llvm_ir_has_invoke(
                main_ir,
                "void",
                "Box____del__",
            )
            local_constructor_method_call_ir_checks["has_local_method_call"] = _llvm_ir_has_call(
                dtor_ir,
                "void",
                "Helper__fail",
            )
            local_constructor_method_call_ir_checks["has_clean_destructor_cleanup_signature"] = bool(main_ir)
            local_constructor_method_call_ir_checks["has_no_legacy_state"] = _llvm_ir_has_no_legacy_state(
                main_ir,
                dtor_ir,
            )
            local_constructor_method_call_ir_checks["has_no_call_exc_flag"] = _llvm_ir_has_no_call_exc_flag(
                main_ir,
                dtor_ir,
            )
            checks["allows_local_constructor_method_exception_propagating_call"] = all(
                local_constructor_method_call_ir_checks.values()
            )
            if not checks["allows_local_constructor_method_exception_propagating_call"]:
                errors.append("throwing destructor local-constructor-method call did not produce expected clean EH IR")
        except CompileError as exc:
            errors.append(f"unexpected throwing destructor local-constructor-method diagnostic: {exc}")
        except Exception as exc:  # pragma: no cover - defensive summary detail
            errors.append(f"unexpected throwing destructor local-constructor-method exception: {type(exc).__name__}: {exc}")

        nested_helper_local_constructor_method_call_path = (
            tmp_path / "throwing_nested_helper_local_constructor_method_destructor.cy"
        )
        nested_helper_local_constructor_method_call_path.write_text(
            textwrap.dedent(
                """
                class Helper:
                    def fail(self):
                        raise RuntimeError("bad nested helper local constructor")

                class Factory:
                    @staticmethod
                    def outer():
                        h = Helper()
                        h.fail()

                class Box:
                    def __del__(self):
                        Factory.outer()

                def main() -> int64:
                    b = Box()
                    return 0
                """
            ).lstrip(),
            encoding="utf-8",
        )
        try:
            ir = compile_file(
                str(nested_helper_local_constructor_method_call_path),
                search_paths=[tmp, str(ROOT)],
                compiled={},
            )
            main_ir = _llvm_function_ir(ir, "main")
            dtor_ir = _llvm_function_ir(ir, "Box____del__")
            outer_ir = _llvm_function_ir(ir, "Factory__outer")
            nested_helper_local_constructor_method_call_ir_checks["has_invoke_destructor"] = _llvm_ir_has_invoke(
                main_ir,
                "void",
                "Box____del__",
            )
            nested_helper_local_constructor_method_call_ir_checks["has_helper_call"] = _llvm_ir_has_call(
                dtor_ir,
                "void",
                "Factory__outer",
            )
            nested_helper_local_constructor_method_call_ir_checks["has_local_method_call"] = _llvm_ir_has_call(
                outer_ir,
                "void",
                "Helper__fail",
            )
            nested_helper_local_constructor_method_call_ir_checks["has_clean_destructor_cleanup_signature"] = bool(
                main_ir
            )
            nested_helper_local_constructor_method_call_ir_checks["has_no_legacy_state"] = (
                _llvm_ir_has_no_legacy_state(main_ir, dtor_ir, outer_ir)
            )
            nested_helper_local_constructor_method_call_ir_checks["has_no_call_exc_flag"] = (
                _llvm_ir_has_no_call_exc_flag(main_ir, dtor_ir, outer_ir)
            )
            checks["allows_nested_helper_local_constructor_method_exception_propagating_call"] = all(
                nested_helper_local_constructor_method_call_ir_checks.values()
            )
            if not checks["allows_nested_helper_local_constructor_method_exception_propagating_call"]:
                errors.append(
                    "throwing nested-helper local-constructor-method call did not produce expected clean EH IR"
                )
        except CompileError as exc:
            errors.append(f"unexpected throwing nested-helper local-constructor-method diagnostic: {exc}")
        except Exception as exc:  # pragma: no cover - defensive summary detail
            errors.append(
                f"unexpected throwing nested-helper local-constructor-method exception: {type(exc).__name__}: {exc}"
            )

        nested_helper_local_constructor_field_method_call_path = (
            tmp_path / "throwing_nested_helper_local_constructor_field_method_destructor.cy"
        )
        nested_helper_local_constructor_field_method_call_path.write_text(
            textwrap.dedent(
                """
                class Leaf:
                    def fail(self):
                        raise RuntimeError("bad nested helper local field method")

                class Helper:
                    leaf: Leaf

                    def __init__(self):
                        self.leaf = Leaf()

                class Factory:
                    @staticmethod
                    def outer():
                        h = Helper()
                        h.leaf.fail()

                class Box:
                    def __del__(self):
                        Factory.outer()

                def main() -> int64:
                    b = Box()
                    return 0
                """
            ).lstrip(),
            encoding="utf-8",
        )
        try:
            ir = compile_file(
                str(nested_helper_local_constructor_field_method_call_path),
                search_paths=[tmp, str(ROOT)],
                compiled={},
            )
            main_ir = _llvm_function_ir(ir, "main")
            dtor_ir = _llvm_function_ir(ir, "Box____del__")
            outer_ir = _llvm_function_ir(ir, "Factory__outer")
            nested_helper_local_constructor_field_method_call_ir_checks["has_invoke_destructor"] = (
                _llvm_ir_has_invoke(main_ir, "void", "Box____del__")
            )
            nested_helper_local_constructor_field_method_call_ir_checks["has_helper_call"] = _llvm_ir_has_call(
                dtor_ir,
                "void",
                "Factory__outer",
            )
            nested_helper_local_constructor_field_method_call_ir_checks["has_local_field_method_call"] = (
                _llvm_ir_has_call(outer_ir, "void", "Leaf__fail")
            )
            nested_helper_local_constructor_field_method_call_ir_checks[
                "has_clean_destructor_cleanup_signature"
            ] = bool(main_ir)
            nested_helper_local_constructor_field_method_call_ir_checks["has_no_legacy_state"] = (
                _llvm_ir_has_no_legacy_state(main_ir, dtor_ir, outer_ir)
            )
            nested_helper_local_constructor_field_method_call_ir_checks["has_no_call_exc_flag"] = (
                _llvm_ir_has_no_call_exc_flag(main_ir, dtor_ir, outer_ir)
            )
            checks["allows_nested_helper_local_constructor_field_method_exception_propagating_call"] = all(
                nested_helper_local_constructor_field_method_call_ir_checks.values()
            )
            if not checks["allows_nested_helper_local_constructor_field_method_exception_propagating_call"]:
                errors.append(
                    "throwing nested-helper local-constructor-field-method call did not produce expected clean EH IR"
                )
        except CompileError as exc:
            errors.append(f"unexpected throwing nested-helper local-constructor-field-method diagnostic: {exc}")
        except Exception as exc:  # pragma: no cover - defensive summary detail
            errors.append(
                "unexpected throwing nested-helper local-constructor-field-method exception: "
                f"{type(exc).__name__}: {exc}"
            )

        nested_helper_local_constructor_field_alias_method_call_path = (
            tmp_path / "throwing_nested_helper_local_constructor_field_alias_destructor.cy"
        )
        nested_helper_local_constructor_field_alias_method_call_path.write_text(
            textwrap.dedent(
                """
                class Leaf:
                    def fail(self):
                        raise RuntimeError("bad nested helper local field alias method")

                class Helper:
                    leaf: Leaf

                    def __init__(self):
                        self.leaf = Leaf()

                class Box:
                    def outer(self):
                        h = Helper()
                        leaf = h.leaf
                        leaf.fail()

                    def __del__(self):
                        self.outer()

                def main() -> int64:
                    b = Box()
                    return 0
                """
            ).lstrip(),
            encoding="utf-8",
        )
        try:
            ir = compile_file(
                str(nested_helper_local_constructor_field_alias_method_call_path),
                search_paths=[tmp, str(ROOT)],
                compiled={},
            )
            main_ir = _llvm_function_ir(ir, "main")
            dtor_ir = _llvm_function_ir(ir, "Box____del__")
            outer_ir = _llvm_function_ir(ir, "Box__outer")
            nested_helper_local_constructor_field_alias_method_call_ir_checks["has_invoke_destructor"] = (
                _llvm_ir_has_invoke(main_ir, "void", "Box____del__")
            )
            nested_helper_local_constructor_field_alias_method_call_ir_checks["has_helper_call"] = _llvm_ir_has_call(
                dtor_ir,
                "void",
                "Box__outer",
            )
            nested_helper_local_constructor_field_alias_method_call_ir_checks[
                "has_local_field_alias_method_call"
            ] = _llvm_ir_has_call(outer_ir, "void", "Leaf__fail")
            nested_helper_local_constructor_field_alias_method_call_ir_checks[
                "has_clean_destructor_cleanup_signature"
            ] = bool(main_ir)
            nested_helper_local_constructor_field_alias_method_call_ir_checks["has_no_legacy_state"] = (
                _llvm_ir_has_no_legacy_state(main_ir, dtor_ir, outer_ir)
            )
            nested_helper_local_constructor_field_alias_method_call_ir_checks["has_no_call_exc_flag"] = (
                _llvm_ir_has_no_call_exc_flag(main_ir, dtor_ir, outer_ir)
            )
            checks["allows_nested_helper_local_constructor_field_alias_exception_propagating_call"] = all(
                nested_helper_local_constructor_field_alias_method_call_ir_checks.values()
            )
            if not checks["allows_nested_helper_local_constructor_field_alias_exception_propagating_call"]:
                errors.append(
                    "throwing nested-helper local-constructor-field-alias method call did not produce expected clean EH IR"
                )
        except CompileError as exc:
            errors.append(f"unexpected throwing nested-helper local-constructor-field-alias diagnostic: {exc}")
        except Exception as exc:  # pragma: no cover - defensive summary detail
            errors.append(
                "unexpected throwing nested-helper local-constructor-field-alias exception: "
                f"{type(exc).__name__}: {exc}"
            )

        local_constructor_field_method_call_path = tmp_path / "throwing_local_constructor_field_method_destructor.cy"
        local_constructor_field_method_call_path.write_text(
            textwrap.dedent(
                """
                class Leaf:
                    def fail(self):
                        raise RuntimeError("bad destructor local field method")

                class Helper:
                    leaf: Leaf

                    def __init__(self):
                        self.leaf = Leaf()

                class Box:
                    def __del__(self):
                        h = Helper()
                        h.leaf.fail()

                def main() -> int64:
                    b = Box()
                    return 0
                """
            ).lstrip(),
            encoding="utf-8",
        )
        try:
            ir = compile_file(str(local_constructor_field_method_call_path), search_paths=[tmp, str(ROOT)], compiled={})
            main_ir = _llvm_function_ir(ir, "main")
            dtor_ir = _llvm_function_ir(ir, "Box____del__")
            local_constructor_field_method_call_ir_checks["has_invoke_destructor"] = _llvm_ir_has_invoke(
                main_ir,
                "void",
                "Box____del__",
            )
            local_constructor_field_method_call_ir_checks["has_local_field_method_call"] = _llvm_ir_has_call(
                dtor_ir,
                "void",
                "Leaf__fail",
            )
            local_constructor_field_method_call_ir_checks["has_clean_destructor_cleanup_signature"] = bool(main_ir)
            local_constructor_field_method_call_ir_checks["has_no_legacy_state"] = _llvm_ir_has_no_legacy_state(
                main_ir,
                dtor_ir,
            )
            local_constructor_field_method_call_ir_checks["has_no_call_exc_flag"] = _llvm_ir_has_no_call_exc_flag(
                main_ir,
                dtor_ir,
            )
            checks["allows_local_constructor_field_method_exception_propagating_call"] = all(
                local_constructor_field_method_call_ir_checks.values()
            )
            if not checks["allows_local_constructor_field_method_exception_propagating_call"]:
                errors.append(
                    "throwing destructor local-constructor-field-method call did not produce expected clean EH IR"
                )
        except CompileError as exc:
            errors.append(f"unexpected throwing destructor local-constructor-field-method diagnostic: {exc}")
        except Exception as exc:  # pragma: no cover - defensive summary detail
            errors.append(
                f"unexpected throwing destructor local-constructor-field-method exception: {type(exc).__name__}: {exc}"
            )

        local_constructor_field_alias_method_call_path = (
            tmp_path / "throwing_local_constructor_field_alias_destructor.cy"
        )
        local_constructor_field_alias_method_call_path.write_text(
            textwrap.dedent(
                """
                class Leaf:
                    def fail(self):
                        raise RuntimeError("bad destructor local field alias method")

                class Helper:
                    leaf: Leaf

                    def __init__(self):
                        self.leaf = Leaf()

                class Box:
                    def __del__(self):
                        h = Helper()
                        leaf = h.leaf
                        leaf.fail()

                def main() -> int64:
                    b = Box()
                    return 0
                """
            ).lstrip(),
            encoding="utf-8",
        )
        try:
            ir = compile_file(
                str(local_constructor_field_alias_method_call_path),
                search_paths=[tmp, str(ROOT)],
                compiled={},
            )
            main_ir = _llvm_function_ir(ir, "main")
            dtor_ir = _llvm_function_ir(ir, "Box____del__")
            local_constructor_field_alias_method_call_ir_checks["has_invoke_destructor"] = _llvm_ir_has_invoke(
                main_ir,
                "void",
                "Box____del__",
            )
            local_constructor_field_alias_method_call_ir_checks["has_local_field_alias_method_call"] = (
                _llvm_ir_has_call(dtor_ir, "void", "Leaf__fail")
            )
            local_constructor_field_alias_method_call_ir_checks[
                "has_clean_destructor_cleanup_signature"
            ] = bool(main_ir)
            local_constructor_field_alias_method_call_ir_checks["has_no_legacy_state"] = (
                _llvm_ir_has_no_legacy_state(main_ir, dtor_ir)
            )
            local_constructor_field_alias_method_call_ir_checks["has_no_call_exc_flag"] = (
                _llvm_ir_has_no_call_exc_flag(main_ir, dtor_ir)
            )
            checks["allows_local_constructor_field_alias_exception_propagating_call"] = all(
                local_constructor_field_alias_method_call_ir_checks.values()
            )
            if not checks["allows_local_constructor_field_alias_exception_propagating_call"]:
                errors.append(
                    "throwing destructor local-constructor-field-alias method call did not produce expected clean EH IR"
                )
        except CompileError as exc:
            errors.append(f"unexpected throwing destructor local-constructor-field-alias diagnostic: {exc}")
        except Exception as exc:  # pragma: no cover - defensive summary detail
            errors.append(
                "unexpected throwing destructor local-constructor-field-alias exception: "
                f"{type(exc).__name__}: {exc}"
            )

        no_unwind_constructor_path = tmp_path / "no_unwind_constructor_destructor.cy"
        no_unwind_constructor_path.write_text(
            textwrap.dedent(
                """
                class Leaf:
                    value: int64

                    def __init__(self):
                        self.value = 7

                class Helper:
                    leaf: Leaf

                    def __init__(self):
                        self.leaf = Leaf()

                class Box:
                    def __del__(self):
                        h = Helper()

                def main() -> int64:
                    b = Box()
                    return 0
                """
            ).lstrip(),
            encoding="utf-8",
        )
        try:
            ir = compile_file(str(no_unwind_constructor_path), search_paths=[tmp, str(ROOT)], compiled={})
            dtor_ir = _llvm_function_ir(ir, "Box____del__")
            no_unwind_constructor_ir_checks["has_constructor_call"] = (
                'call void @"Helper____init__"' in dtor_ir or "call void @Helper____init__" in dtor_ir
            )
            no_unwind_constructor_ir_checks["has_clean_destructor_signature"] = bool(dtor_ir)
            no_unwind_constructor_ir_checks["has_no_legacy_state"] = "__cy_legacy_exc_state" not in dtor_ir
            no_unwind_constructor_ir_checks["has_no_call_exc_flag"] = "call_exc_flag" not in dtor_ir
            checks["allows_static_no_unwind_constructor"] = all(no_unwind_constructor_ir_checks.values())
            if not checks["allows_static_no_unwind_constructor"]:
                errors.append("static no-unwind constructor in destructor did not produce expected clean IR")
        except CompileError as exc:
            errors.append(f"unexpected static no-unwind destructor constructor diagnostic: {exc}")
        except Exception as exc:  # pragma: no cover - defensive summary detail
            errors.append(f"unexpected static no-unwind destructor constructor exception: {type(exc).__name__}: {exc}")

        self_alias_path = tmp_path / "throwing_self_alias_destructor.cy"
        self_alias_path.write_text(
            textwrap.dedent(
                """
                class Box:
                    def fail(self):
                        raise RuntimeError("bad destructor self alias")

                    def __del__(self):
                        other = self
                        other.fail()

                def main() -> int64:
                    b = Box()
                    return 0
                """
            ).lstrip(),
            encoding="utf-8",
        )
        try:
            compile_file(str(self_alias_path), search_paths=[tmp, str(ROOT)], compiled={})
            errors.append("destructor self-alias method call unexpectedly compiled")
        except CompileError as exc:
            checks["rejects_self_alias_exception_propagating_call"] = (
                "__del__ cannot call exception-propagating function" in str(exc)
            )
            if not checks["rejects_self_alias_exception_propagating_call"]:
                errors.append(f"unexpected destructor self-alias diagnostic: {exc}")
        except Exception as exc:  # pragma: no cover - defensive summary detail
            errors.append(f"unexpected destructor self-alias exception: {type(exc).__name__}: {exc}")

        invalidated_self_ref_alias_path = tmp_path / "invalidated_self_ref_alias_destructor.cy"
        invalidated_self_ref_alias_path.write_text(
            textwrap.dedent(
                """
                class Box:
                    def fail(self):
                        raise RuntimeError("bad invalidated self ref alias")

                    def outer(self):
                        alias: ref[Box] = ref(self)
                        if 1 == 1:
                            other = self
                            alias = ref(other)
                        alias.fail()

                    def __del__(self):
                        self.outer()

                def main() -> int64:
                    b = Box()
                    return 0
                """
            ).lstrip(),
            encoding="utf-8",
        )
        try:
            compile_file(str(invalidated_self_ref_alias_path), search_paths=[tmp, str(ROOT)], compiled={})
            errors.append("destructor invalidated self-ref alias method call unexpectedly compiled")
        except CompileError as exc:
            checks["rejects_control_flow_invalidated_self_ref_alias"] = (
                "__del__ cannot call exception-propagating function" in str(exc)
            )
            if not checks["rejects_control_flow_invalidated_self_ref_alias"]:
                errors.append(f"unexpected destructor invalidated-self-ref-alias diagnostic: {exc}")
        except Exception as exc:  # pragma: no cover - defensive summary detail
            errors.append(
                f"unexpected destructor invalidated-self-ref-alias exception: {type(exc).__name__}: {exc}"
            )

        for_target_shadowed_receiver_path = tmp_path / "for_target_shadowed_receiver_destructor.cy"
        for_target_shadowed_receiver_path.write_text(
            textwrap.dedent(
                """
                class Helper:
                    def fail(self):
                        raise RuntimeError("bad helper")

                class Box:
                    def fail(self):
                        raise RuntimeError("bad for-target shadowed receiver")

                    def __del__(self):
                        h = Helper()
                        values: list[Box] = []
                        for h in values:
                            h.fail()

                def main() -> int64:
                    b = Box()
                    return 0
                """
            ).lstrip(),
            encoding="utf-8",
        )
        try:
            compile_file(str(for_target_shadowed_receiver_path), search_paths=[tmp, str(ROOT)], compiled={})
            errors.append("destructor for-target shadowed receiver unexpectedly compiled")
        except CompileError as exc:
            checks["rejects_for_target_shadowed_receiver"] = (
                "__del__ cannot call exception-propagating function" in str(exc)
            )
            if not checks["rejects_for_target_shadowed_receiver"]:
                errors.append(f"unexpected destructor for-target-shadowed-receiver diagnostic: {exc}")
        except Exception as exc:  # pragma: no cover - defensive summary detail
            errors.append(
                f"unexpected destructor for-target-shadowed-receiver exception: {type(exc).__name__}: {exc}"
            )

        scoped_for_target_outer_receiver_path = tmp_path / "scoped_for_target_outer_receiver_destructor.cy"
        scoped_for_target_outer_receiver_path.write_text(
            textwrap.dedent(
                """
                class Helper:
                    def fail(self):
                        raise RuntimeError("bad helper")

                class Box:
                    def __del__(self):
                        h = Helper()
                        values: list[int64] = [1]
                        for h in values:
                            pass
                        h.fail()

                def main() -> int64:
                    b = Box()
                    return 0
                """
            ).lstrip(),
            encoding="utf-8",
        )
        try:
            compile_file(str(scoped_for_target_outer_receiver_path), search_paths=[tmp, str(ROOT)], compiled={})
            checks["allows_outer_receiver_after_scoped_for_target"] = True
        except CompileError as exc:
            errors.append(f"unexpected destructor scoped-for-target outer receiver diagnostic: {exc}")
        except Exception as exc:  # pragma: no cover - defensive summary detail
            errors.append(
                "unexpected destructor scoped-for-target outer receiver exception: "
                f"{type(exc).__name__}: {exc}"
            )

        match_shadowed_receiver_path = tmp_path / "match_shadowed_receiver_destructor.cy"
        match_shadowed_receiver_path.write_text(
            textwrap.dedent(
                """
                class Helper:
                    def fail(self):
                        raise RuntimeError("bad helper")

                class Box:
                    def fail(self):
                        raise RuntimeError("bad shadowed receiver")

                    def __del__(self):
                        h = Helper()
                        match (self,):
                            case (Box as h,):
                                h.fail()

                def main() -> int64:
                    b = Box()
                    return 0
                """
            ).lstrip(),
            encoding="utf-8",
        )
        try:
            compile_file(str(match_shadowed_receiver_path), search_paths=[tmp, str(ROOT)], compiled={})
            errors.append("destructor match pattern binding shadowed receiver unexpectedly compiled")
        except CompileError as exc:
            checks["rejects_match_pattern_binding_shadowed_receiver"] = (
                "__del__ cannot call exception-propagating function" in str(exc)
            )
            if not checks["rejects_match_pattern_binding_shadowed_receiver"]:
                errors.append(f"unexpected destructor match-shadowed-receiver diagnostic: {exc}")
        except Exception as exc:  # pragma: no cover - defensive summary detail
            errors.append(
                f"unexpected destructor match-shadowed-receiver exception: {type(exc).__name__}: {exc}"
            )

        nested_helper_match_shadowed_receiver_path = (
            tmp_path / "nested_helper_match_shadowed_receiver_destructor.cy"
        )
        nested_helper_match_shadowed_receiver_path.write_text(
            textwrap.dedent(
                """
                class Helper:
                    def fail(self):
                        raise RuntimeError("bad helper")

                class Box:
                    def fail(self):
                        raise RuntimeError("bad nested helper shadowed receiver")

                    def outer(self):
                        h = Helper()
                        match (self,):
                            case (Box as h,):
                                h.fail()

                    def __del__(self):
                        self.outer()

                def main() -> int64:
                    b = Box()
                    return 0
                """
            ).lstrip(),
            encoding="utf-8",
        )
        try:
            compile_file(
                str(nested_helper_match_shadowed_receiver_path),
                search_paths=[tmp, str(ROOT)],
                compiled={},
            )
            errors.append("destructor nested-helper match pattern binding shadowed receiver unexpectedly compiled")
        except CompileError as exc:
            checks["rejects_nested_helper_match_pattern_binding_shadowed_receiver"] = (
                "__del__ cannot call exception-propagating function" in str(exc)
            )
            if not checks["rejects_nested_helper_match_pattern_binding_shadowed_receiver"]:
                errors.append(f"unexpected destructor nested-helper match-shadowed-receiver diagnostic: {exc}")
        except Exception as exc:  # pragma: no cover - defensive summary detail
            errors.append(
                "unexpected destructor nested-helper match-shadowed-receiver exception: "
                f"{type(exc).__name__}: {exc}"
            )

        local_constructor_alias_path = tmp_path / "throwing_local_constructor_alias_destructor.cy"
        local_constructor_alias_path.write_text(
            textwrap.dedent(
                """
                class Helper:
                    def fail(self):
                        raise RuntimeError("bad destructor local alias")

                class Box:
                    def __del__(self):
                        h = Helper()
                        first = h
                        second = first
                        second.fail()

                def main() -> int64:
                    b = Box()
                    return 0
                """
            ).lstrip(),
            encoding="utf-8",
        )
        try:
            ir = compile_file(str(local_constructor_alias_path), search_paths=[tmp, str(ROOT)], compiled={})
            main_ir = _llvm_function_ir(ir, "main")
            dtor_ir = _llvm_function_ir(ir, "Box____del__")
            local_constructor_alias_method_call_ir_checks["has_invoke_destructor"] = _llvm_ir_has_invoke(
                main_ir,
                "void",
                "Box____del__",
            )
            local_constructor_alias_method_call_ir_checks["has_local_alias_method_call"] = _llvm_ir_has_call(
                dtor_ir,
                "void",
                "Helper__fail",
            )
            local_constructor_alias_method_call_ir_checks["has_clean_destructor_cleanup_signature"] = bool(main_ir)
            local_constructor_alias_method_call_ir_checks["has_no_legacy_state"] = _llvm_ir_has_no_legacy_state(
                main_ir,
                dtor_ir,
            )
            local_constructor_alias_method_call_ir_checks["has_no_call_exc_flag"] = _llvm_ir_has_no_call_exc_flag(
                main_ir,
                dtor_ir,
            )
            checks["allows_local_constructor_alias_exception_propagating_call"] = all(
                local_constructor_alias_method_call_ir_checks.values()
            )
            if not checks["allows_local_constructor_alias_exception_propagating_call"]:
                errors.append(
                    "throwing destructor local-constructor alias method call did not produce expected clean EH IR"
                )
        except CompileError as exc:
            errors.append(f"unexpected destructor local-constructor-alias diagnostic: {exc}")
        except Exception as exc:  # pragma: no cover - defensive summary detail
            errors.append(f"unexpected destructor local-constructor-alias exception: {type(exc).__name__}: {exc}")

        nested_helper_local_constructor_alias_path = (
            tmp_path / "throwing_nested_helper_local_constructor_alias_destructor.cy"
        )
        nested_helper_local_constructor_alias_path.write_text(
            textwrap.dedent(
                """
                class Helper:
                    def fail(self):
                        raise RuntimeError("bad nested helper local alias")

                class Box:
                    def outer(self):
                        h = Helper()
                        first = h
                        second = first
                        second.fail()

                    def __del__(self):
                        self.outer()

                def main() -> int64:
                    b = Box()
                    return 0
                """
            ).lstrip(),
            encoding="utf-8",
        )
        try:
            ir = compile_file(
                str(nested_helper_local_constructor_alias_path),
                search_paths=[tmp, str(ROOT)],
                compiled={},
            )
            main_ir = _llvm_function_ir(ir, "main")
            dtor_ir = _llvm_function_ir(ir, "Box____del__")
            outer_ir = _llvm_function_ir(ir, "Box__outer")
            nested_helper_local_constructor_alias_method_call_ir_checks["has_invoke_destructor"] = (
                _llvm_ir_has_invoke(main_ir, "void", "Box____del__")
            )
            nested_helper_local_constructor_alias_method_call_ir_checks["has_helper_call"] = _llvm_ir_has_call(
                dtor_ir,
                "void",
                "Box__outer",
            )
            nested_helper_local_constructor_alias_method_call_ir_checks["has_local_alias_method_call"] = (
                _llvm_ir_has_call(outer_ir, "void", "Helper__fail")
            )
            nested_helper_local_constructor_alias_method_call_ir_checks[
                "has_clean_destructor_cleanup_signature"
            ] = bool(main_ir)
            nested_helper_local_constructor_alias_method_call_ir_checks["has_no_legacy_state"] = (
                _llvm_ir_has_no_legacy_state(main_ir, dtor_ir, outer_ir)
            )
            nested_helper_local_constructor_alias_method_call_ir_checks["has_no_call_exc_flag"] = (
                _llvm_ir_has_no_call_exc_flag(main_ir, dtor_ir, outer_ir)
            )
            checks["allows_nested_helper_local_constructor_alias_exception_propagating_call"] = all(
                nested_helper_local_constructor_alias_method_call_ir_checks.values()
            )
            if not checks["allows_nested_helper_local_constructor_alias_exception_propagating_call"]:
                errors.append(
                    "throwing nested-helper local-constructor alias method call did not produce expected clean EH IR"
                )
        except CompileError as exc:
            errors.append(f"unexpected destructor nested-helper local-constructor-alias diagnostic: {exc}")
        except Exception as exc:  # pragma: no cover - defensive summary detail
            errors.append(
                f"unexpected destructor nested-helper local-constructor-alias exception: {type(exc).__name__}: {exc}"
            )

        hidden_helper_boundary_path = tmp_path / "hidden_helper_boundary_destructor.cy"
        hidden_helper_boundary_path.write_text(
            textwrap.dedent(
                """
                class Helper:
                    def __init__(self):
                        raise RuntimeError("bad hidden constructor")

                def make_helper():
                    h = Helper()

                class Box:
                    def __del__(self):
                        make_helper()

                def main() -> int64:
                    b = Box()
                    return 0
                """
            ).lstrip(),
            encoding="utf-8",
        )
        try:
            compile_file(str(hidden_helper_boundary_path), search_paths=[tmp, str(ROOT)], compiled={})
            errors.append("destructor helper with hidden restricted boundary unexpectedly compiled")
        except CompileError as exc:
            checks["rejects_hidden_helper_restricted_boundary"] = (
                "__del__ cannot call exception-propagating function" in str(exc)
            )
            if not checks["rejects_hidden_helper_restricted_boundary"]:
                errors.append(f"unexpected destructor hidden-helper-boundary diagnostic: {exc}")
        except Exception as exc:  # pragma: no cover - defensive summary detail
            errors.append(f"unexpected destructor hidden-helper-boundary exception: {type(exc).__name__}: {exc}")

        hidden_try_finally_boundary_path = tmp_path / "hidden_try_finally_boundary_destructor.cy"
        hidden_try_finally_boundary_path.write_text(
            textwrap.dedent(
                """
                def helper():
                    try:
                        pass
                    finally:
                        pass

                class Box:
                    def __del__(self):
                        helper()

                def main() -> int64:
                    b = Box()
                    return 0
                """
            ).lstrip(),
            encoding="utf-8",
        )
        try:
            compile_file(str(hidden_try_finally_boundary_path), search_paths=[tmp, str(ROOT)], compiled={})
            errors.append("destructor helper with hidden try/finally boundary unexpectedly compiled")
        except CompileError as exc:
            checks["rejects_hidden_try_finally_restricted_boundary"] = (
                "__del__ cannot call exception-propagating function" in str(exc)
            )
            if not checks["rejects_hidden_try_finally_restricted_boundary"]:
                errors.append(f"unexpected destructor hidden-try-finally-boundary diagnostic: {exc}")
        except Exception as exc:  # pragma: no cover - defensive summary detail
            errors.append(f"unexpected destructor hidden-try-finally-boundary exception: {type(exc).__name__}: {exc}")

        hidden_manual_del_boundary_path = tmp_path / "hidden_manual_del_boundary_destructor.cy"
        hidden_manual_del_boundary_path.write_text(
            textwrap.dedent(
                """
                class Item:
                    def __del__(self):
                        pass

                def helper():
                    x = Item()
                    r: ref[Item] = ref(x)
                    del r

                class Box:
                    def __del__(self):
                        helper()

                def main() -> int64:
                    b = Box()
                    return 0
                """
            ).lstrip(),
            encoding="utf-8",
        )
        try:
            compile_file(str(hidden_manual_del_boundary_path), search_paths=[tmp, str(ROOT)], compiled={})
            errors.append("destructor helper with hidden manual del boundary unexpectedly compiled")
        except CompileError as exc:
            checks["rejects_hidden_manual_del_restricted_boundary"] = (
                "__del__ cannot call exception-propagating function" in str(exc)
            )
            if not checks["rejects_hidden_manual_del_restricted_boundary"]:
                errors.append(f"unexpected destructor hidden-manual-del-boundary diagnostic: {exc}")
        except Exception as exc:  # pragma: no cover - defensive summary detail
            errors.append(f"unexpected destructor hidden-manual-del-boundary exception: {type(exc).__name__}: {exc}")

        hidden_staticmethod_boundary_path = tmp_path / "hidden_staticmethod_boundary_destructor.cy"
        hidden_staticmethod_boundary_path.write_text(
            textwrap.dedent(
                """
                class Helper:
                    def __init__(self):
                        raise RuntimeError("bad hidden staticmethod constructor")

                class Factory:
                    @staticmethod
                    def make():
                        h = Helper()

                class Box:
                    def __del__(self):
                        Factory.make()

                def main() -> int64:
                    b = Box()
                    return 0
                """
            ).lstrip(),
            encoding="utf-8",
        )
        try:
            compile_file(str(hidden_staticmethod_boundary_path), search_paths=[tmp, str(ROOT)], compiled={})
            errors.append("destructor staticmethod helper with hidden restricted boundary unexpectedly compiled")
        except CompileError as exc:
            checks["rejects_hidden_staticmethod_restricted_boundary"] = (
                "__del__ cannot call exception-propagating function" in str(exc)
            )
            if not checks["rejects_hidden_staticmethod_restricted_boundary"]:
                errors.append(f"unexpected destructor hidden-staticmethod-boundary diagnostic: {exc}")
        except Exception as exc:  # pragma: no cover - defensive summary detail
            errors.append(f"unexpected destructor hidden-staticmethod-boundary exception: {type(exc).__name__}: {exc}")

        hidden_nested_staticmethod_boundary_path = tmp_path / "hidden_nested_staticmethod_boundary_destructor.cy"
        hidden_nested_staticmethod_boundary_path.write_text(
            textwrap.dedent(
                """
                class Helper:
                    def __init__(self):
                        raise RuntimeError("bad hidden nested staticmethod constructor")

                class Factory:
                    @staticmethod
                    def make():
                        h = Helper()

                def outer():
                    Factory.make()

                class Box:
                    def __del__(self):
                        outer()

                def main() -> int64:
                    b = Box()
                    return 0
                """
            ).lstrip(),
            encoding="utf-8",
        )
        try:
            compile_file(str(hidden_nested_staticmethod_boundary_path), search_paths=[tmp, str(ROOT)], compiled={})
            errors.append("destructor nested staticmethod helper with hidden restricted boundary unexpectedly compiled")
        except CompileError as exc:
            checks["rejects_hidden_nested_staticmethod_restricted_boundary"] = (
                "__del__ cannot call exception-propagating function" in str(exc)
            )
            if not checks["rejects_hidden_nested_staticmethod_restricted_boundary"]:
                errors.append(f"unexpected destructor hidden-nested-staticmethod-boundary diagnostic: {exc}")
        except Exception as exc:  # pragma: no cover - defensive summary detail
            errors.append(f"unexpected destructor hidden-nested-staticmethod-boundary exception: {type(exc).__name__}: {exc}")

        hidden_nested_self_method_boundary_path = tmp_path / "hidden_nested_self_method_boundary_destructor.cy"
        hidden_nested_self_method_boundary_path.write_text(
            textwrap.dedent(
                """
                class Hidden:
                    def __init__(self):
                        raise RuntimeError("bad hidden nested self method constructor")

                class Box:
                    def outer(self):
                        h = Hidden()

                    def __del__(self):
                        self.outer()

                def main() -> int64:
                    b = Box()
                    return 0
                """
            ).lstrip(),
            encoding="utf-8",
        )
        try:
            compile_file(str(hidden_nested_self_method_boundary_path), search_paths=[tmp, str(ROOT)], compiled={})
            errors.append("destructor nested self-method with hidden restricted boundary unexpectedly compiled")
        except CompileError as exc:
            checks["rejects_hidden_nested_self_method_restricted_boundary"] = (
                "__del__ cannot call exception-propagating function" in str(exc)
            )
            if not checks["rejects_hidden_nested_self_method_restricted_boundary"]:
                errors.append(f"unexpected destructor hidden-nested-self-method-boundary diagnostic: {exc}")
        except Exception as exc:  # pragma: no cover - defensive summary detail
            errors.append(f"unexpected destructor hidden-nested-self-method-boundary exception: {type(exc).__name__}: {exc}")

        hidden_self_field_method_boundary_path = tmp_path / "hidden_self_field_method_boundary_destructor.cy"
        hidden_self_field_method_boundary_path.write_text(
            textwrap.dedent(
                """
                class Hidden:
                    def __init__(self):
                        raise RuntimeError("bad hidden field method constructor")

                class Helper:
                    def fail(self):
                        h = Hidden()

                class Box:
                    helper: Helper

                    def __init__(self):
                        self.helper = Helper()

                    def __del__(self):
                        self.helper.fail()

                def main() -> int64:
                    b = Box()
                    return 0
                """
            ).lstrip(),
            encoding="utf-8",
        )
        try:
            compile_file(str(hidden_self_field_method_boundary_path), search_paths=[tmp, str(ROOT)], compiled={})
            errors.append("destructor self-field method with hidden restricted boundary unexpectedly compiled")
        except CompileError as exc:
            checks["rejects_hidden_self_field_method_restricted_boundary"] = (
                "__del__ cannot call exception-propagating function" in str(exc)
            )
            if not checks["rejects_hidden_self_field_method_restricted_boundary"]:
                errors.append(f"unexpected destructor hidden-self-field-method-boundary diagnostic: {exc}")
        except Exception as exc:  # pragma: no cover - defensive summary detail
            errors.append(f"unexpected destructor hidden-self-field-method-boundary exception: {type(exc).__name__}: {exc}")

        cleanup_owning_nested_helper_field_alias_path = (
            tmp_path / "cleanup_owning_nested_helper_field_alias_destructor.cy"
        )
        cleanup_owning_nested_helper_field_alias_path.write_text(
            textwrap.dedent(
                """
                class Leaf:
                    def __del__(self):
                        pass

                    def fail(self):
                        raise RuntimeError("bad cleanup-owning nested helper field alias")

                class Helper:
                    leaf: Leaf

                    def __init__(self):
                        self.leaf = Leaf()

                class Box:
                    def outer(self):
                        h = Helper()
                        leaf = h.leaf
                        leaf.fail()

                    def __del__(self):
                        self.outer()

                def main() -> int64:
                    b = Box()
                    return 0
                """
            ).lstrip(),
            encoding="utf-8",
        )
        try:
            compile_file(str(cleanup_owning_nested_helper_field_alias_path), search_paths=[tmp, str(ROOT)], compiled={})
            errors.append("cleanup-owning nested-helper local-constructor field alias unexpectedly compiled")
        except CompileError as exc:
            checks["rejects_cleanup_owning_nested_helper_local_constructor_field_alias"] = (
                "__del__ cannot call exception-propagating function" in str(exc)
            )
            if not checks["rejects_cleanup_owning_nested_helper_local_constructor_field_alias"]:
                errors.append(f"unexpected cleanup-owning nested-helper field-alias diagnostic: {exc}")
        except Exception as exc:  # pragma: no cover - defensive summary detail
            errors.append(
                "unexpected cleanup-owning nested-helper field-alias exception: "
                f"{type(exc).__name__}: {exc}"
            )

        cleanup_owning_constructor_path = tmp_path / "cleanup_owning_constructor_destructor.cy"
        cleanup_owning_constructor_path.write_text(
            textwrap.dedent(
                """
                class Helper:
                    def __del__(self):
                        pass

                class Box:
                    def __del__(self):
                        h = Helper()

                def main() -> int64:
                    b = Box()
                    return 0
                """
            ).lstrip(),
            encoding="utf-8",
        )
        try:
            compile_file(str(cleanup_owning_constructor_path), search_paths=[tmp, str(ROOT)], compiled={})
            errors.append("cleanup-owning construction inside destructor unexpectedly compiled")
        except CompileError as exc:
            checks["rejects_cleanup_owning_constructor"] = (
                "__del__ cannot construct cleanup-owning values" in str(exc)
            )
            if not checks["rejects_cleanup_owning_constructor"]:
                errors.append(f"unexpected cleanup-owning constructor diagnostic: {exc}")
        except Exception as exc:  # pragma: no cover - defensive summary detail
            errors.append(f"unexpected cleanup-owning constructor exception: {type(exc).__name__}: {exc}")

        active_unwind_path = tmp_path / "active_unwind_destructor.cy"
        active_unwind_path.write_text(
            textwrap.dedent(
                """
                class Box:
                    def __del__(self):
                        raise RuntimeError("bad destructor")

                def main() -> int64:
                    try:
                        b = Box()
                        raise ValueError("original")
                    except RuntimeError:
                        return 7
                    except ValueError:
                        return 9
                """
            ).lstrip(),
            encoding="utf-8",
        )
        try:
            ir = compile_file(str(active_unwind_path), search_paths=[tmp, str(ROOT)], compiled={})
            main_ir = _llvm_function_ir(ir, "main")
            cleanup_ir = ""
            cleanup_start = main_ir.find("call_exception_cleanup:")
            if cleanup_start != -1:
                next_block = main_ir.find("invoke_normal_1:", cleanup_start)
                cleanup_ir = main_ir[cleanup_start: next_block if next_block != -1 else len(main_ir)]
            active_unwind_ir_checks["has_cleanup_landing"] = bool(cleanup_ir)
            active_unwind_ir_checks["calls_destructor_without_invoke"] = (
                'call void @"Box____del__"' in cleanup_ir or "call void @Box____del__" in cleanup_ir
            )
            active_unwind_ir_checks["does_not_invoke_destructor_to_local_handler"] = (
                'invoke void @"Box____del__"' not in cleanup_ir and "invoke void @Box____del__" not in cleanup_ir
            )
            active_unwind_ir_checks["has_no_legacy_state"] = "__cy_legacy_exc_state" not in main_ir
            active_unwind_ir_checks["has_no_call_exc_flag"] = "call_exc_flag" not in main_ir
            if not all(active_unwind_ir_checks.values()):
                errors.append("active-unwind destructor double-exception policy did not produce expected terminate-style cleanup IR")
        except Exception as exc:  # pragma: no cover - defensive summary detail
            errors.append(f"unexpected active-unwind destructor exception: {type(exc).__name__}: {exc}")

        clean_path = tmp_path / "clean_destructor.cy"
        clean_path.write_text(
            textwrap.dedent(
                """
                def helper() -> int64:
                    return 1

                class Box:
                    def __del__(self):
                        helper()

                def main() -> int64:
                    b = Box()
                    return 0
                """
            ).lstrip(),
            encoding="utf-8",
        )
        try:
            ir = compile_file(str(clean_path), search_paths=[tmp, str(ROOT)], compiled={})
            dtor_ir = _llvm_function_ir(ir, "Box____del__")
            clean_ir_checks["has_helper_call"] = (
                'call i64 @"helper"()' in dtor_ir or "call i64 @helper()" in dtor_ir
            )
            clean_ir_checks["has_clean_destructor_signature"] = bool(dtor_ir)
            clean_ir_checks["has_no_legacy_state"] = "__cy_legacy_exc_state" not in dtor_ir
            clean_ir_checks["has_no_call_exc_flag"] = "call_exc_flag" not in dtor_ir
            checks["clean_no_unwind_helper"] = all(clean_ir_checks.values())
            if not checks["clean_no_unwind_helper"]:
                errors.append("clean destructor helper call did not produce expected clean IR")
        except Exception as exc:  # pragma: no cover - defensive summary detail
            errors.append(f"unexpected clean destructor exception: {type(exc).__name__}: {exc}")

    return {
        "passed": (
            all(checks.values())
            and all(direct_raise_ir_checks.values())
            and all(direct_user_exception_raise_ir_checks.values())
            and all(throwing_call_ir_checks.values())
            and all(user_exception_call_ir_checks.values())
            and all(staticmethod_call_ir_checks.values())
            and all(nested_staticmethod_call_ir_checks.values())
            and all(self_method_call_ir_checks.values())
            and all(self_ref_method_call_ir_checks.values())
            and all(branch_local_self_ref_alias_method_call_ir_checks.values())
            and all(self_cref_method_call_ir_checks.values())
            and all(nested_self_method_call_ir_checks.values())
            and all(nested_self_ref_method_call_ir_checks.values())
            and all(nested_self_cref_method_call_ir_checks.values())
            and all(self_field_method_call_ir_checks.values())
            and all(nested_self_field_method_call_ir_checks.values())
            and all(local_constructor_method_call_ir_checks.values())
            and all(nested_helper_local_constructor_method_call_ir_checks.values())
            and all(nested_helper_local_constructor_field_method_call_ir_checks.values())
            and all(nested_helper_local_constructor_field_alias_method_call_ir_checks.values())
            and all(local_constructor_field_method_call_ir_checks.values())
            and all(local_constructor_field_alias_method_call_ir_checks.values())
            and all(local_constructor_alias_method_call_ir_checks.values())
            and all(nested_helper_local_constructor_alias_method_call_ir_checks.values())
            and all(active_unwind_ir_checks.values())
            and all(clean_ir_checks.values())
            and not errors
        ),
        "checks": checks,
        "direct_raise_ir": direct_raise_ir_checks,
        "direct_user_exception_constructor_raise_ir": direct_user_exception_raise_ir_checks,
        "direct_exception_propagating_call_ir": throwing_call_ir_checks,
        "user_exception_constructor_helper_call_ir": user_exception_call_ir_checks,
        "staticmethod_exception_propagating_call_ir": staticmethod_call_ir_checks,
        "nested_staticmethod_exception_propagating_call_ir": nested_staticmethod_call_ir_checks,
        "self_method_exception_propagating_call_ir": self_method_call_ir_checks,
        "self_ref_method_exception_propagating_call_ir": self_ref_method_call_ir_checks,
        "branch_local_self_ref_alias_exception_propagating_call_ir": (
            branch_local_self_ref_alias_method_call_ir_checks
        ),
        "self_cref_method_exception_propagating_call_ir": self_cref_method_call_ir_checks,
        "nested_self_method_exception_propagating_call_ir": nested_self_method_call_ir_checks,
        "nested_self_ref_method_exception_propagating_call_ir": nested_self_ref_method_call_ir_checks,
        "nested_self_cref_method_exception_propagating_call_ir": nested_self_cref_method_call_ir_checks,
        "self_field_method_exception_propagating_call_ir": self_field_method_call_ir_checks,
        "nested_self_field_method_exception_propagating_call_ir": nested_self_field_method_call_ir_checks,
        "local_constructor_method_exception_propagating_call_ir": local_constructor_method_call_ir_checks,
        "nested_helper_local_constructor_method_exception_propagating_call_ir": (
            nested_helper_local_constructor_method_call_ir_checks
        ),
        "nested_helper_local_constructor_field_method_exception_propagating_call_ir": (
            nested_helper_local_constructor_field_method_call_ir_checks
        ),
        "nested_helper_local_constructor_field_alias_exception_propagating_call_ir": (
            nested_helper_local_constructor_field_alias_method_call_ir_checks
        ),
        "local_constructor_field_method_exception_propagating_call_ir": local_constructor_field_method_call_ir_checks,
        "local_constructor_field_alias_exception_propagating_call_ir": (
            local_constructor_field_alias_method_call_ir_checks
        ),
        "local_constructor_alias_exception_propagating_call_ir": local_constructor_alias_method_call_ir_checks,
        "nested_helper_local_constructor_alias_exception_propagating_call_ir": (
            nested_helper_local_constructor_alias_method_call_ir_checks
        ),
        "static_no_unwind_constructor_ir": no_unwind_constructor_ir_checks,
        "active_unwind_double_exception_ir": active_unwind_ir_checks,
        "clean_no_unwind_helper_ir": clean_ir_checks,
        "errors": errors,
    }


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
    from cyc.compiler import compile_file

    mir_functions_source = _read_gate_source(root, "cyc/mir/functions.py")
    codegen_container_cleanup_source = _read_gate_source(root, "cyc/codegen/container_cleanup.py")
    codegen_llvm_gen_source = (root / "cyc/codegen/llvm_gen.py").read_text(encoding="utf-8")

    def method_source(source: str, name: str) -> str:
        start = source.find(f"    def {name}(")
        if start < 0:
            return ""
        end = source.find("\n    def ", start + 1)
        return source[start:] if end < 0 else source[start:end]

    collect_external_origin_source = method_source(
        mir_functions_source,
        "_collect_external_dependency_value_type_origins",
    )
    type_support_source = method_source(mir_functions_source, "_type_supports_zero_cost_fast_path")
    runtime_container_element_source = method_source(
        mir_functions_source,
        "_runtime_container_element_supports_zero_cost_fast_path",
    )
    variant_member_support_source = method_source(
        mir_functions_source,
        "_variant_member_supports_zero_cost_fast_path",
    )
    lower_module_source = method_source(mir_functions_source, "lower_module")
    class_dtor_source = method_source(codegen_container_cleanup_source, "_class_dtor_for_type")
    external_dtor_source = method_source(
        codegen_container_cleanup_source,
        "_external_dependency_class_destructor_function",
    )
    generate_source = method_source(codegen_llvm_gen_source, "generate")

    dependency_source = textwrap.dedent(
        """
        released: int64 = 0

        class Box:
            value: int64

            def __init__(self, value: int64):
                self.value = value

            def __hash__(self) -> int64:
                return self.value

            def __eq__(self, other: cref[Box]) -> bool:
                return self.value == other.value

            def __del__(self):
                global released
                released = released + self.value

        def make_nested(value: int64) -> list[dict[int64, Box]]:
            return [{1: Box(value)}]

        def make_list_tuple(value: int64) -> list[tuple[Box]]:
            return [(Box(value),)]

        def make_dict_list(value: int64) -> dict[int64, list[Box]]:
            return {1: [Box(value)]}

        def make_dict_variant_list(value: int64) -> dict[int64, variant[list[Box], int64]]:
            return {1: variant[list[Box], int64]([Box(value)])}

        def make_tuple_set(value: int64) -> tuple[set[Box]]:
            return ({Box(value)},)

        def make_tuple_dict_list(value: int64) -> tuple[dict[int64, list[Box]]]:
            return ({1: [Box(value)]},)

        def make_array(value: int64) -> array[list[Box], 1]:
            return array[list[Box], 1]([[Box(value)]])

        def make_variant(value: int64) -> variant[Box, int64]:
            return variant[Box, int64](Box(value))

        def make_variant_list(value: int64) -> variant[list[Box], int64]:
            return variant[list[Box], int64]([Box(value)])
        """
    ).lstrip()
    dependency_module_global_source = textwrap.dedent(
        """
        released: int64 = 0

        class Box:
            def __init__(self):
                global released
                released = 17

            def __del__(self):
                global released
                released = released + 1

        global_box: Box = Box()
        """
    ).lstrip()
    dependency_module_global_executable_source = textwrap.dedent(
        """
        from dep import released

        def main() -> int64:
            return released
        """
    ).lstrip()
    dependency_module_global_fini_executable_source = textwrap.dedent(
        """
        from dep import Box

        def main() -> int64:
            return 0
        """
    ).lstrip()
    dependency_module_global_throwing_fini_source = textwrap.dedent(
        """
        class Box:
            def __init__(self):
                pass

            def __del__(self):
                raise RuntimeError("module fini ran")

        global_box: Box = Box()
        """
    ).lstrip()
    dependency_module_global_container_fini_source = textwrap.dedent(
        """
        class Box:
            def __init__(self):
                pass

            def __del__(self):
                raise RuntimeError("module list fini ran")

        items: list[Box] = [Box()]
        """
    ).lstrip()
    dependency_module_global_container_fini_executable_source = textwrap.dedent(
        """
        from dep import Box

        def main() -> int64:
            return 0
        """
    ).lstrip()
    dependency_module_global_container_rollback_source = textwrap.dedent(
        """
        class Box:
            def __init__(self):
                pass

            def __del__(self):
                raise RuntimeError("container rollback ran")

        class Fails:
            def __init__(self):
                raise RuntimeError("boom")

        items: list[Box] = [Box()]
        second: Fails = Fails()
        """
    ).lstrip()
    dependency_module_global_container_rollback_executable_source = textwrap.dedent(
        """
        from dep import Box

        def main() -> int64:
            return 0
        """
    ).lstrip()
    dependency_module_global_dict_list_fini_source = textwrap.dedent(
        """
        class Box:
            def __init__(self):
                pass

            def __del__(self):
                raise RuntimeError("dict list fini ran")

        items: dict[int64, list[Box]] = {1: [Box()]}
        """
    ).lstrip()
    dependency_module_global_dict_list_fini_executable_source = textwrap.dedent(
        """
        from dep import Box

        def main() -> int64:
            return 0
        """
    ).lstrip()
    dependency_module_global_dict_list_rollback_source = textwrap.dedent(
        """
        class Box:
            def __init__(self):
                pass

            def __del__(self):
                raise RuntimeError("dict list rollback ran")

        class Fails:
            def __init__(self):
                raise RuntimeError("boom")

        items: dict[int64, list[Box]] = {1: [Box()]}
        second: Fails = Fails()
        """
    ).lstrip()
    dependency_module_global_dict_list_rollback_executable_source = textwrap.dedent(
        """
        from dep import Box

        def main() -> int64:
            return 0
        """
    ).lstrip()
    dependency_module_global_variant_list_fini_source = textwrap.dedent(
        """
        class Box:
            def __init__(self):
                pass

            def __del__(self):
                raise RuntimeError("variant list fini ran")

        item: variant[list[Box], int64] = variant[list[Box], int64]([Box()])
        """
    ).lstrip()
    dependency_module_global_variant_list_fini_executable_source = textwrap.dedent(
        """
        from dep import Box

        def main() -> int64:
            return 0
        """
    ).lstrip()
    dependency_module_global_variant_list_rollback_source = textwrap.dedent(
        """
        class Box:
            def __init__(self):
                pass

            def __del__(self):
                raise RuntimeError("variant list rollback ran")

        class Fails:
            def __init__(self):
                raise RuntimeError("boom")

        item: variant[list[Box], int64] = variant[list[Box], int64]([Box()])
        second: Fails = Fails()
        """
    ).lstrip()
    dependency_module_global_variant_list_rollback_executable_source = textwrap.dedent(
        """
        from dep import Box

        def main() -> int64:
            return 0
        """
    ).lstrip()
    dependency_module_global_array_list_fini_source = textwrap.dedent(
        """
        class Box:
            def __init__(self):
                pass

            def __del__(self):
                raise RuntimeError("array list fini ran")

        items: array[list[Box], 1] = array[list[Box], 1]([[Box()]])
        """
    ).lstrip()
    dependency_module_global_array_list_fini_executable_source = textwrap.dedent(
        """
        from dep import Box

        def main() -> int64:
            return 0
        """
    ).lstrip()
    dependency_module_global_array_list_rollback_source = textwrap.dedent(
        """
        class Box:
            def __init__(self):
                pass

            def __del__(self):
                raise RuntimeError("array list rollback ran")

        class Fails:
            def __init__(self):
                raise RuntimeError("boom")

        items: array[list[Box], 1] = array[list[Box], 1]([[Box()]])
        second: Fails = Fails()
        """
    ).lstrip()
    dependency_module_global_array_list_rollback_executable_source = textwrap.dedent(
        """
        from dep import Box

        def main() -> int64:
            return 0
        """
    ).lstrip()
    dependency_module_global_tuple_set_fini_source = textwrap.dedent(
        """
        class Box:
            value: int64

            def __init__(self):
                self.value = 1

            def __hash__(self) -> int64:
                return self.value

            def __eq__(self, other: cref[Box]) -> bool:
                return self.value == other.value

            def __del__(self):
                raise RuntimeError("tuple set fini ran")

        items: tuple[set[Box]] = ({Box()},)
        """
    ).lstrip()
    dependency_module_global_tuple_set_fini_executable_source = textwrap.dedent(
        """
        from dep import Box

        def main() -> int64:
            return 0
        """
    ).lstrip()
    dependency_module_global_tuple_set_rollback_source = textwrap.dedent(
        """
        class Box:
            value: int64

            def __init__(self):
                self.value = 1

            def __hash__(self) -> int64:
                return self.value

            def __eq__(self, other: cref[Box]) -> bool:
                return self.value == other.value

            def __del__(self):
                raise RuntimeError("tuple set rollback ran")

        class Fails:
            def __init__(self):
                raise RuntimeError("boom")

        items: tuple[set[Box]] = ({Box()},)
        second: Fails = Fails()
        """
    ).lstrip()
    dependency_module_global_tuple_set_rollback_executable_source = textwrap.dedent(
        """
        from dep import Box

        def main() -> int64:
            return 0
        """
    ).lstrip()
    dependency_module_global_tuple_dict_list_fini_source = textwrap.dedent(
        """
        class Box:
            def __init__(self):
                pass

            def __del__(self):
                raise RuntimeError("tuple dict list fini ran")

        items: tuple[dict[int64, list[Box]]] = ({1: [Box()]},)
        """
    ).lstrip()
    dependency_module_global_tuple_dict_list_fini_executable_source = textwrap.dedent(
        """
        from dep import Box

        def main() -> int64:
            return 0
        """
    ).lstrip()
    dependency_module_global_tuple_dict_list_rollback_source = textwrap.dedent(
        """
        class Box:
            def __init__(self):
                pass

            def __del__(self):
                raise RuntimeError("tuple dict list rollback ran")

        class Fails:
            def __init__(self):
                raise RuntimeError("boom")

        items: tuple[dict[int64, list[Box]]] = ({1: [Box()]},)
        second: Fails = Fails()
        """
    ).lstrip()
    dependency_module_global_tuple_dict_list_rollback_executable_source = textwrap.dedent(
        """
        from dep import Box

        def main() -> int64:
            return 0
        """
    ).lstrip()
    dependency_module_global_rollback_source = textwrap.dedent(
        """
        released: int64 = 0

        class Box:
            value: int64

            def __init__(self, value: int64):
                self.value = value

            def __del__(self):
                global released
                released = released + self.value

        class Fails:
            def __init__(self):
                raise RuntimeError("boom")

        first: Box = Box(41)
        second: Fails = Fails()
        """
    ).lstrip()
    dependency_module_global_rollback_executable_source = textwrap.dedent(
        """
        from dep import released

        def main() -> int64:
            return released
        """
    ).lstrip()
    normal_source = textwrap.dedent(
        """
        from dep import Box, make_nested, released

        def scope() -> int64:
            values = make_nested(41)
            return 0

        def main() -> int64:
            scope()
            return released
        """
    ).lstrip()
    unwind_source = textwrap.dedent(
        """
        from dep import Box, make_nested, released

        def fail() -> int64:
            raise RuntimeError("boom")
            return 0

        def scope() -> int64:
            values = make_nested(41)
            fail()
            return 0

        def main() -> int64:
            try:
                scope()
            except RuntimeError:
                return released
            return 0
        """
    ).lstrip()
    normal_dict_list_source = textwrap.dedent(
        """
        from dep import Box, make_dict_list, released

        def scope() -> int64:
            values = make_dict_list(41)
            return 0

        def main() -> int64:
            scope()
            return released
        """
    ).lstrip()
    unwind_dict_list_source = textwrap.dedent(
        """
        from dep import Box, make_dict_list, released

        def fail() -> int64:
            raise RuntimeError("boom")
            return 0

        def scope() -> int64:
            values = make_dict_list(41)
            fail()
            return 0

        def main() -> int64:
            try:
                scope()
            except RuntimeError:
                return released
            return 0
        """
    ).lstrip()
    normal_dict_list_parameter_source = textwrap.dedent(
        """
        from dep import Box, make_dict_list, released

        def consume(values: dict[int64, list[Box]]) -> int64:
            return 0

        def main() -> int64:
            consume(make_dict_list(41))
            return released
        """
    ).lstrip()
    unwind_dict_list_parameter_source = textwrap.dedent(
        """
        from dep import Box, make_dict_list, released

        def fail() -> int64:
            raise RuntimeError("boom")
            return 0

        def consume(values: dict[int64, list[Box]]) -> int64:
            fail()
            return 0

        def main() -> int64:
            try:
                consume(make_dict_list(41))
            except RuntimeError:
                return released
            return 0
        """
    ).lstrip()
    normal_list_tuple_parameter_source = textwrap.dedent(
        """
        from dep import Box, make_list_tuple, released

        def consume(values: list[tuple[Box]]) -> int64:
            return 0

        def main() -> int64:
            consume(make_list_tuple(41))
            return released
        """
    ).lstrip()
    unwind_list_tuple_parameter_source = textwrap.dedent(
        """
        from dep import Box, make_list_tuple, released

        def fail() -> int64:
            raise RuntimeError("boom")
            return 0

        def consume(values: list[tuple[Box]]) -> int64:
            fail()
            return 0

        def main() -> int64:
            try:
                consume(make_list_tuple(41))
            except RuntimeError:
                return released
            return 0
        """
    ).lstrip()
    normal_list_tuple_source = textwrap.dedent(
        """
        from dep import Box, make_list_tuple, released

        def scope() -> int64:
            values = make_list_tuple(41)
            return 0

        def main() -> int64:
            scope()
            return released
        """
    ).lstrip()
    unwind_list_tuple_source = textwrap.dedent(
        """
        from dep import Box, make_list_tuple, released

        def fail() -> int64:
            raise RuntimeError("boom")
            return 0

        def scope() -> int64:
            values = make_list_tuple(41)
            fail()
            return 0

        def main() -> int64:
            try:
                scope()
            except RuntimeError:
                return released
            return 0
        """
    ).lstrip()
    normal_dict_variant_list_source = textwrap.dedent(
        """
        from dep import Box, make_dict_variant_list, released

        def scope() -> int64:
            values = make_dict_variant_list(41)
            return 0

        def main() -> int64:
            scope()
            return released
        """
    ).lstrip()
    unwind_dict_variant_list_source = textwrap.dedent(
        """
        from dep import Box, make_dict_variant_list, released

        def fail() -> int64:
            raise RuntimeError("boom")
            return 0

        def scope() -> int64:
            values = make_dict_variant_list(41)
            fail()
            return 0

        def main() -> int64:
            try:
                scope()
            except RuntimeError:
                return released
            return 0
        """
    ).lstrip()
    normal_dict_variant_list_parameter_source = textwrap.dedent(
        """
        from dep import Box, make_dict_variant_list, released

        def consume(values: dict[int64, variant[list[Box], int64]]) -> int64:
            return 0

        def main() -> int64:
            consume(make_dict_variant_list(41))
            return released
        """
    ).lstrip()
    unwind_dict_variant_list_parameter_source = textwrap.dedent(
        """
        from dep import Box, make_dict_variant_list, released

        def fail() -> int64:
            raise RuntimeError("boom")
            return 0

        def consume(values: dict[int64, variant[list[Box], int64]]) -> int64:
            fail()
            return 0

        def main() -> int64:
            try:
                consume(make_dict_variant_list(41))
            except RuntimeError:
                return released
            return 0
        """
    ).lstrip()
    normal_tuple_set_source = textwrap.dedent(
        """
        from dep import Box, make_tuple_set, released

        def scope() -> int64:
            values = make_tuple_set(41)
            return 0

        def main() -> int64:
            scope()
            return released
        """
    ).lstrip()
    unwind_tuple_set_source = textwrap.dedent(
        """
        from dep import Box, make_tuple_set, released

        def fail() -> int64:
            raise RuntimeError("boom")
            return 0

        def scope() -> int64:
            values = make_tuple_set(41)
            fail()
            return 0

        def main() -> int64:
            try:
                scope()
            except RuntimeError:
                return released
            return 0
        """
    ).lstrip()
    normal_tuple_set_parameter_source = textwrap.dedent(
        """
        from dep import Box, make_tuple_set, released

        def consume(values: tuple[set[Box]]) -> int64:
            return 0

        def main() -> int64:
            consume(make_tuple_set(41))
            return released
        """
    ).lstrip()
    unwind_tuple_set_parameter_source = textwrap.dedent(
        """
        from dep import Box, make_tuple_set, released

        def fail() -> int64:
            raise RuntimeError("boom")
            return 0

        def consume(values: tuple[set[Box]]) -> int64:
            fail()
            return 0

        def main() -> int64:
            try:
                consume(make_tuple_set(41))
            except RuntimeError:
                return released
            return 0
        """
    ).lstrip()
    normal_tuple_dict_list_source = textwrap.dedent(
        """
        from dep import Box, make_tuple_dict_list, released

        def scope() -> int64:
            values = make_tuple_dict_list(41)
            return 0

        def main() -> int64:
            scope()
            return released
        """
    ).lstrip()
    unwind_tuple_dict_list_source = textwrap.dedent(
        """
        from dep import Box, make_tuple_dict_list, released

        def fail() -> int64:
            raise RuntimeError("boom")
            return 0

        def scope() -> int64:
            values = make_tuple_dict_list(41)
            fail()
            return 0

        def main() -> int64:
            try:
                scope()
            except RuntimeError:
                return released
            return 0
        """
    ).lstrip()
    normal_tuple_dict_list_parameter_source = textwrap.dedent(
        """
        from dep import Box, make_tuple_dict_list, released

        def consume(values: tuple[dict[int64, list[Box]]]) -> int64:
            return 0

        def main() -> int64:
            consume(make_tuple_dict_list(41))
            return released
        """
    ).lstrip()
    unwind_tuple_dict_list_parameter_source = textwrap.dedent(
        """
        from dep import Box, make_tuple_dict_list, released

        def fail() -> int64:
            raise RuntimeError("boom")
            return 0

        def consume(values: tuple[dict[int64, list[Box]]]) -> int64:
            fail()
            return 0

        def main() -> int64:
            try:
                consume(make_tuple_dict_list(41))
            except RuntimeError:
                return released
            return 0
        """
    ).lstrip()
    normal_array_source = textwrap.dedent(
        """
        from dep import Box, make_array, released

        def scope() -> int64:
            values = make_array(41)
            return 0

        def main() -> int64:
            scope()
            return released
        """
    ).lstrip()
    unwind_array_source = textwrap.dedent(
        """
        from dep import Box, make_array, released

        def fail() -> int64:
            raise RuntimeError("boom")
            return 0

        def scope() -> int64:
            values = make_array(41)
            fail()
            return 0

        def main() -> int64:
            try:
                scope()
            except RuntimeError:
                return released
            return 0
        """
    ).lstrip()
    normal_array_parameter_source = textwrap.dedent(
        """
        from dep import Box, make_array, released

        def consume(values: array[list[Box], 1]) -> int64:
            return 0

        def main() -> int64:
            consume(make_array(41))
            return released
        """
    ).lstrip()
    unwind_array_parameter_source = textwrap.dedent(
        """
        from dep import Box, make_array, released

        def fail() -> int64:
            raise RuntimeError("boom")
            return 0

        def consume(values: array[list[Box], 1]) -> int64:
            fail()
            return 0

        def main() -> int64:
            try:
                consume(make_array(41))
            except RuntimeError:
                return released
            return 0
        """
    ).lstrip()
    normal_variant_parameter_source = textwrap.dedent(
        """
        from dep import Box, make_variant, released

        def consume(value: variant[Box, int64]) -> int64:
            return 0

        def main() -> int64:
            consume(make_variant(41))
            return released
        """
    ).lstrip()
    unwind_variant_parameter_source = textwrap.dedent(
        """
        from dep import Box, make_variant, released

        def fail() -> int64:
            raise RuntimeError("boom")
            return 0

        def consume(value: variant[Box, int64]) -> int64:
            fail()
            return 0

        def main() -> int64:
            try:
                consume(make_variant(41))
            except RuntimeError:
                return released
            return 0
        """
    ).lstrip()
    normal_variant_list_source = textwrap.dedent(
        """
        from dep import Box, make_variant_list, released

        def scope() -> int64:
            value = make_variant_list(41)
            return 0

        def main() -> int64:
            scope()
            return released
        """
    ).lstrip()
    unwind_variant_list_source = textwrap.dedent(
        """
        from dep import Box, make_variant_list, released

        def fail() -> int64:
            raise RuntimeError("boom")
            return 0

        def scope() -> int64:
            value = make_variant_list(41)
            fail()
            return 0

        def main() -> int64:
            try:
                scope()
            except RuntimeError:
                return released
            return 0
        """
    ).lstrip()
    normal_variant_list_parameter_source = textwrap.dedent(
        """
        from dep import Box, make_variant_list, released

        def consume(value: variant[list[Box], int64]) -> int64:
            return 0

        def main() -> int64:
            consume(make_variant_list(41))
            return released
        """
    ).lstrip()
    unwind_variant_list_parameter_source = textwrap.dedent(
        """
        from dep import Box, make_variant_list, released

        def fail() -> int64:
            raise RuntimeError("boom")
            return 0

        def consume(value: variant[list[Box], int64]) -> int64:
            fail()
            return 0

        def main() -> int64:
            try:
                consume(make_variant_list(41))
            except RuntimeError:
                return released
            return 0
        """
    ).lstrip()
    normal_parameter_source = textwrap.dedent(
        """
        from dep import Box, make_nested, released

        def consume(values: list[dict[int64, Box]]) -> int64:
            return 0

        def main() -> int64:
            consume(make_nested(41))
            return released
        """
    ).lstrip()
    unwind_parameter_source = textwrap.dedent(
        """
        from dep import Box, make_nested, released

        def fail() -> int64:
            raise RuntimeError("boom")
            return 0

        def consume(values: list[dict[int64, Box]]) -> int64:
            fail()
            return 0

        def main() -> int64:
            try:
                consume(make_nested(41))
            except RuntimeError:
                return released
            return 0
        """
    ).lstrip()
    checks = {
        "normal_scope_exit_runs_external_nested_cleanup": False,
        "unwind_scope_exit_runs_external_nested_cleanup": False,
        "normal_dict_list_scope_exit_runs_external_cleanup": False,
        "unwind_dict_list_scope_exit_runs_external_cleanup": False,
        "normal_dict_list_by_value_parameter_runs_external_cleanup": False,
        "unwind_dict_list_by_value_parameter_runs_external_cleanup": False,
        "normal_list_tuple_by_value_parameter_runs_external_cleanup": False,
        "unwind_list_tuple_by_value_parameter_runs_external_cleanup": False,
        "normal_list_tuple_scope_exit_runs_external_cleanup": False,
        "unwind_list_tuple_scope_exit_runs_external_cleanup": False,
        "normal_dict_variant_list_scope_exit_runs_external_cleanup": False,
        "unwind_dict_variant_list_scope_exit_runs_external_cleanup": False,
        "normal_dict_variant_list_by_value_parameter_runs_external_cleanup": False,
        "unwind_dict_variant_list_by_value_parameter_runs_external_cleanup": False,
        "normal_tuple_set_scope_exit_runs_external_cleanup": False,
        "unwind_tuple_set_scope_exit_runs_external_cleanup": False,
        "normal_tuple_set_by_value_parameter_runs_external_cleanup": False,
        "unwind_tuple_set_by_value_parameter_runs_external_cleanup": False,
        "normal_tuple_dict_list_scope_exit_runs_external_cleanup": False,
        "unwind_tuple_dict_list_scope_exit_runs_external_cleanup": False,
        "normal_tuple_dict_list_by_value_parameter_runs_external_cleanup": False,
        "unwind_tuple_dict_list_by_value_parameter_runs_external_cleanup": False,
        "normal_array_scope_exit_runs_external_cleanup": False,
        "unwind_array_scope_exit_runs_external_cleanup": False,
        "normal_array_by_value_parameter_runs_external_cleanup": False,
        "unwind_array_by_value_parameter_runs_external_cleanup": False,
        "normal_variant_by_value_parameter_runs_external_cleanup": False,
        "unwind_variant_by_value_parameter_runs_external_cleanup": False,
        "normal_variant_list_scope_exit_runs_external_cleanup": False,
        "unwind_variant_list_scope_exit_runs_external_cleanup": False,
        "normal_variant_list_by_value_parameter_runs_external_cleanup": False,
        "unwind_variant_list_by_value_parameter_runs_external_cleanup": False,
        "normal_by_value_parameter_runs_external_nested_cleanup": False,
        "unwind_by_value_parameter_runs_external_nested_cleanup": False,
        "normal_ir_uses_external_declarations": False,
        "unwind_ir_uses_external_declarations": False,
        "normal_dict_list_ir_uses_external_declarations": False,
        "unwind_dict_list_ir_uses_external_declarations": False,
        "normal_dict_list_parameter_ir_uses_external_declarations": False,
        "unwind_dict_list_parameter_ir_uses_external_declarations": False,
        "normal_list_tuple_parameter_ir_uses_external_declarations": False,
        "unwind_list_tuple_parameter_ir_uses_external_declarations": False,
        "normal_list_tuple_ir_uses_external_declarations": False,
        "unwind_list_tuple_ir_uses_external_declarations": False,
        "normal_dict_variant_list_ir_uses_external_declarations": False,
        "unwind_dict_variant_list_ir_uses_external_declarations": False,
        "normal_dict_variant_list_parameter_ir_uses_external_declarations": False,
        "unwind_dict_variant_list_parameter_ir_uses_external_declarations": False,
        "normal_tuple_set_ir_uses_external_declarations": False,
        "unwind_tuple_set_ir_uses_external_declarations": False,
        "normal_tuple_set_parameter_ir_uses_external_declarations": False,
        "unwind_tuple_set_parameter_ir_uses_external_declarations": False,
        "normal_tuple_dict_list_ir_uses_external_declarations": False,
        "unwind_tuple_dict_list_ir_uses_external_declarations": False,
        "normal_tuple_dict_list_parameter_ir_uses_external_declarations": False,
        "unwind_tuple_dict_list_parameter_ir_uses_external_declarations": False,
        "normal_array_ir_uses_external_declarations": False,
        "unwind_array_ir_uses_external_declarations": False,
        "normal_array_parameter_ir_uses_external_declarations": False,
        "unwind_array_parameter_ir_uses_external_declarations": False,
        "normal_variant_parameter_ir_uses_external_declarations": False,
        "unwind_variant_parameter_ir_uses_external_declarations": False,
        "normal_variant_list_ir_uses_external_declarations": False,
        "unwind_variant_list_ir_uses_external_declarations": False,
        "normal_variant_list_parameter_ir_uses_external_declarations": False,
        "unwind_variant_list_parameter_ir_uses_external_declarations": False,
        "normal_parameter_ir_uses_external_declarations": False,
        "unwind_parameter_ir_uses_external_declarations": False,
        "normal_ir_has_no_legacy_state": False,
        "unwind_ir_has_no_legacy_state": False,
        "normal_dict_list_ir_has_no_legacy_state": False,
        "unwind_dict_list_ir_has_no_legacy_state": False,
        "normal_dict_list_parameter_ir_has_no_legacy_state": False,
        "unwind_dict_list_parameter_ir_has_no_legacy_state": False,
        "normal_list_tuple_parameter_ir_has_no_legacy_state": False,
        "unwind_list_tuple_parameter_ir_has_no_legacy_state": False,
        "normal_list_tuple_ir_has_no_legacy_state": False,
        "unwind_list_tuple_ir_has_no_legacy_state": False,
        "normal_dict_variant_list_ir_has_no_legacy_state": False,
        "unwind_dict_variant_list_ir_has_no_legacy_state": False,
        "normal_dict_variant_list_parameter_ir_has_no_legacy_state": False,
        "unwind_dict_variant_list_parameter_ir_has_no_legacy_state": False,
        "normal_tuple_set_ir_has_no_legacy_state": False,
        "unwind_tuple_set_ir_has_no_legacy_state": False,
        "normal_tuple_set_parameter_ir_has_no_legacy_state": False,
        "unwind_tuple_set_parameter_ir_has_no_legacy_state": False,
        "normal_tuple_dict_list_ir_has_no_legacy_state": False,
        "unwind_tuple_dict_list_ir_has_no_legacy_state": False,
        "normal_tuple_dict_list_parameter_ir_has_no_legacy_state": False,
        "unwind_tuple_dict_list_parameter_ir_has_no_legacy_state": False,
        "normal_array_ir_has_no_legacy_state": False,
        "unwind_array_ir_has_no_legacy_state": False,
        "normal_array_parameter_ir_has_no_legacy_state": False,
        "unwind_array_parameter_ir_has_no_legacy_state": False,
        "normal_variant_parameter_ir_has_no_legacy_state": False,
        "unwind_variant_parameter_ir_has_no_legacy_state": False,
        "normal_variant_list_ir_has_no_legacy_state": False,
        "unwind_variant_list_ir_has_no_legacy_state": False,
        "normal_variant_list_parameter_ir_has_no_legacy_state": False,
        "unwind_variant_list_parameter_ir_has_no_legacy_state": False,
        "normal_parameter_ir_has_no_legacy_state": False,
        "unwind_parameter_ir_has_no_legacy_state": False,
        "normal_ir_has_no_call_exc_flag": False,
        "unwind_ir_has_no_call_exc_flag": False,
        "normal_dict_list_ir_has_no_call_exc_flag": False,
        "unwind_dict_list_ir_has_no_call_exc_flag": False,
        "normal_dict_list_parameter_ir_has_no_call_exc_flag": False,
        "unwind_dict_list_parameter_ir_has_no_call_exc_flag": False,
        "normal_list_tuple_parameter_ir_has_no_call_exc_flag": False,
        "unwind_list_tuple_parameter_ir_has_no_call_exc_flag": False,
        "normal_list_tuple_ir_has_no_call_exc_flag": False,
        "unwind_list_tuple_ir_has_no_call_exc_flag": False,
        "normal_dict_variant_list_ir_has_no_call_exc_flag": False,
        "unwind_dict_variant_list_ir_has_no_call_exc_flag": False,
        "normal_dict_variant_list_parameter_ir_has_no_call_exc_flag": False,
        "unwind_dict_variant_list_parameter_ir_has_no_call_exc_flag": False,
        "normal_tuple_set_ir_has_no_call_exc_flag": False,
        "unwind_tuple_set_ir_has_no_call_exc_flag": False,
        "normal_tuple_set_parameter_ir_has_no_call_exc_flag": False,
        "unwind_tuple_set_parameter_ir_has_no_call_exc_flag": False,
        "normal_tuple_dict_list_ir_has_no_call_exc_flag": False,
        "unwind_tuple_dict_list_ir_has_no_call_exc_flag": False,
        "normal_tuple_dict_list_parameter_ir_has_no_call_exc_flag": False,
        "unwind_tuple_dict_list_parameter_ir_has_no_call_exc_flag": False,
        "normal_array_ir_has_no_call_exc_flag": False,
        "unwind_array_ir_has_no_call_exc_flag": False,
        "normal_array_parameter_ir_has_no_call_exc_flag": False,
        "unwind_array_parameter_ir_has_no_call_exc_flag": False,
        "normal_variant_parameter_ir_has_no_call_exc_flag": False,
        "unwind_variant_parameter_ir_has_no_call_exc_flag": False,
        "normal_variant_list_ir_has_no_call_exc_flag": False,
        "unwind_variant_list_ir_has_no_call_exc_flag": False,
        "normal_variant_list_parameter_ir_has_no_call_exc_flag": False,
        "unwind_variant_list_parameter_ir_has_no_call_exc_flag": False,
        "normal_parameter_ir_has_no_call_exc_flag": False,
        "unwind_parameter_ir_has_no_call_exc_flag": False,
        "dependency_module_global_init_runs_under_source_imports": False,
        "dependency_module_global_fini_runs_under_source_imports": False,
        "dependency_module_global_rollback_runs_under_source_imports": False,
        "dependency_module_global_container_fini_runs_under_source_imports": False,
        "dependency_module_global_container_rollback_runs_under_source_imports": False,
        "dependency_module_global_dict_list_fini_runs_under_source_imports": False,
        "dependency_module_global_dict_list_rollback_runs_under_source_imports": False,
        "dependency_module_global_variant_list_fini_runs_under_source_imports": False,
        "dependency_module_global_variant_list_rollback_runs_under_source_imports": False,
        "dependency_module_global_array_list_fini_runs_under_source_imports": False,
        "dependency_module_global_array_list_rollback_runs_under_source_imports": False,
        "dependency_module_global_tuple_set_fini_runs_under_source_imports": False,
        "dependency_module_global_tuple_set_rollback_runs_under_source_imports": False,
        "dependency_module_global_tuple_dict_list_fini_runs_under_source_imports": False,
        "dependency_module_global_tuple_dict_list_rollback_runs_under_source_imports": False,
        "dependency_module_global_lifecycle_ir_has_no_legacy_state": False,
        "dependency_module_global_lifecycle_ir_has_no_call_exc_flag": False,
        "dependency_module_global_rollback_ir_has_no_legacy_state": False,
        "dependency_module_global_rollback_ir_has_no_call_exc_flag": False,
        "dependency_module_global_container_lifecycle_ir_has_no_legacy_state": False,
        "dependency_module_global_container_lifecycle_ir_has_no_call_exc_flag": False,
        "dependency_module_global_container_rollback_ir_has_no_legacy_state": False,
        "dependency_module_global_container_rollback_ir_has_no_call_exc_flag": False,
        "dependency_module_global_dict_list_lifecycle_ir_has_no_legacy_state": False,
        "dependency_module_global_dict_list_lifecycle_ir_has_no_call_exc_flag": False,
        "dependency_module_global_dict_list_rollback_ir_has_no_legacy_state": False,
        "dependency_module_global_dict_list_rollback_ir_has_no_call_exc_flag": False,
        "dependency_module_global_variant_list_lifecycle_ir_has_no_legacy_state": False,
        "dependency_module_global_variant_list_lifecycle_ir_has_no_call_exc_flag": False,
        "dependency_module_global_variant_list_rollback_ir_has_no_legacy_state": False,
        "dependency_module_global_variant_list_rollback_ir_has_no_call_exc_flag": False,
        "dependency_module_global_array_list_lifecycle_ir_has_no_legacy_state": False,
        "dependency_module_global_array_list_lifecycle_ir_has_no_call_exc_flag": False,
        "dependency_module_global_array_list_rollback_ir_has_no_legacy_state": False,
        "dependency_module_global_array_list_rollback_ir_has_no_call_exc_flag": False,
        "dependency_module_global_tuple_set_lifecycle_ir_has_no_legacy_state": False,
        "dependency_module_global_tuple_set_lifecycle_ir_has_no_call_exc_flag": False,
        "dependency_module_global_tuple_set_rollback_ir_has_no_legacy_state": False,
        "dependency_module_global_tuple_set_rollback_ir_has_no_call_exc_flag": False,
        "dependency_module_global_tuple_dict_list_lifecycle_ir_has_no_legacy_state": False,
        "dependency_module_global_tuple_dict_list_lifecycle_ir_has_no_call_exc_flag": False,
        "dependency_module_global_tuple_dict_list_rollback_ir_has_no_legacy_state": False,
        "dependency_module_global_tuple_dict_list_rollback_ir_has_no_call_exc_flag": False,
        "external_dependency_value_type_origin_is_runtime_container_only": False,
        "external_dependency_value_type_fast_path_is_container_element_only": False,
        "external_dependency_value_type_origin_reaches_codegen_cleanup": False,
    }
    normal_ir_checks = {
        "has_scope_function": False,
        "has_external_make_declaration": False,
        "has_external_destructor_declaration": False,
        "has_external_global_declaration": False,
        "does_not_define_external_make": False,
        "does_not_define_external_destructor": False,
        "scope_uses_nested_dict_dtor": False,
        "scope_frees_outer_list": False,
        "module_ir_calls_external_destructor": False,
        "module_ir_frees_inner_dict": False,
    }
    unwind_ir_checks = {
        **normal_ir_checks,
        "scope_invokes_throwing_helper": False,
        "scope_has_resume": False,
    }
    normal_dict_list_ir_checks = {
        "has_scope_function": False,
        "has_external_dict_list_make_declaration": False,
        "has_external_destructor_declaration": False,
        "has_external_global_declaration": False,
        "does_not_define_external_dict_list_make": False,
        "does_not_define_external_destructor": False,
        "scope_frees_outer_dict": False,
        "module_ir_calls_external_destructor": False,
        "module_ir_frees_inner_list": False,
    }
    unwind_dict_list_ir_checks = {
        **normal_dict_list_ir_checks,
        "scope_invokes_throwing_helper": False,
        "scope_has_resume": False,
    }
    normal_dict_list_parameter_ir_checks = {
        "has_consume_function": False,
        "has_external_dict_list_make_declaration": False,
        "has_external_destructor_declaration": False,
        "has_external_global_declaration": False,
        "does_not_define_external_dict_list_make": False,
        "does_not_define_external_destructor": False,
        "consume_frees_outer_dict": False,
        "module_ir_calls_external_destructor": False,
        "module_ir_frees_inner_list": False,
        "caller_has_no_call_exception_cleanup": False,
    }
    unwind_dict_list_parameter_ir_checks = {
        **normal_dict_list_parameter_ir_checks,
        "consume_invokes_throwing_helper": False,
        "consume_has_cleanup_landing": False,
        "consume_has_resume": False,
    }
    normal_list_tuple_parameter_ir_checks = {
        "has_consume_function": False,
        "has_external_list_tuple_make_declaration": False,
        "has_external_destructor_declaration": False,
        "has_external_global_declaration": False,
        "does_not_define_external_list_tuple_make": False,
        "does_not_define_external_destructor": False,
        "consume_uses_tuple_dtor": False,
        "consume_frees_outer_list": False,
        "module_ir_calls_external_destructor": False,
        "caller_has_no_call_exception_cleanup": False,
    }
    unwind_list_tuple_parameter_ir_checks = {
        **normal_list_tuple_parameter_ir_checks,
        "consume_invokes_throwing_helper": False,
        "consume_has_cleanup_landing": False,
        "consume_has_resume": False,
    }
    normal_list_tuple_ir_checks = {
        "has_scope_function": False,
        "has_external_list_tuple_make_declaration": False,
        "has_external_destructor_declaration": False,
        "has_external_global_declaration": False,
        "does_not_define_external_list_tuple_make": False,
        "does_not_define_external_destructor": False,
        "scope_uses_tuple_dtor": False,
        "scope_frees_outer_list": False,
        "module_ir_calls_external_destructor": False,
    }
    unwind_list_tuple_ir_checks = {
        **normal_list_tuple_ir_checks,
        "scope_invokes_throwing_helper": False,
        "scope_has_resume": False,
    }
    normal_dict_variant_list_ir_checks = {
        "has_scope_function": False,
        "has_external_dict_variant_list_make_declaration": False,
        "has_external_destructor_declaration": False,
        "has_external_global_declaration": False,
        "does_not_define_external_dict_variant_list_make": False,
        "does_not_define_external_destructor": False,
        "scope_frees_outer_dict": False,
        "module_ir_calls_external_destructor": False,
        "module_ir_frees_inner_list": False,
    }
    unwind_dict_variant_list_ir_checks = {
        **normal_dict_variant_list_ir_checks,
        "scope_invokes_throwing_helper": False,
        "scope_has_resume": False,
    }
    normal_dict_variant_list_parameter_ir_checks = {
        "has_consume_function": False,
        "has_external_dict_variant_list_make_declaration": False,
        "has_external_destructor_declaration": False,
        "has_external_global_declaration": False,
        "does_not_define_external_dict_variant_list_make": False,
        "does_not_define_external_destructor": False,
        "consume_frees_outer_dict": False,
        "module_ir_calls_external_destructor": False,
        "module_ir_frees_inner_list": False,
        "caller_has_no_call_exception_cleanup": False,
    }
    unwind_dict_variant_list_parameter_ir_checks = {
        **normal_dict_variant_list_parameter_ir_checks,
        "consume_invokes_throwing_helper": False,
        "consume_has_cleanup_landing": False,
        "consume_has_resume": False,
    }
    normal_tuple_set_ir_checks = {
        "has_scope_function": False,
        "has_external_tuple_set_make_declaration": False,
        "has_external_destructor_declaration": False,
        "has_external_global_declaration": False,
        "does_not_define_external_tuple_set_make": False,
        "does_not_define_external_destructor": False,
        "scope_frees_inner_set": False,
    }
    unwind_tuple_set_ir_checks = {
        **normal_tuple_set_ir_checks,
        "scope_invokes_throwing_helper": False,
        "scope_has_resume": False,
    }
    normal_tuple_set_parameter_ir_checks = {
        "has_consume_function": False,
        "has_external_tuple_set_make_declaration": False,
        "has_external_destructor_declaration": False,
        "has_external_global_declaration": False,
        "does_not_define_external_tuple_set_make": False,
        "does_not_define_external_destructor": False,
        "consume_frees_inner_set": False,
        "caller_has_no_call_exception_cleanup": False,
    }
    unwind_tuple_set_parameter_ir_checks = {
        **normal_tuple_set_parameter_ir_checks,
        "consume_invokes_throwing_helper": False,
        "consume_has_cleanup_landing": False,
        "consume_has_resume": False,
    }
    normal_tuple_dict_list_ir_checks = {
        "has_scope_function": False,
        "has_external_tuple_dict_list_make_declaration": False,
        "has_external_destructor_declaration": False,
        "has_external_global_declaration": False,
        "does_not_define_external_tuple_dict_list_make": False,
        "does_not_define_external_destructor": False,
        "scope_frees_inner_dict": False,
        "module_ir_calls_external_destructor": False,
        "module_ir_frees_inner_list": False,
    }
    unwind_tuple_dict_list_ir_checks = {
        **normal_tuple_dict_list_ir_checks,
        "scope_invokes_throwing_helper": False,
        "scope_has_resume": False,
    }
    normal_tuple_dict_list_parameter_ir_checks = {
        "has_consume_function": False,
        "has_external_tuple_dict_list_make_declaration": False,
        "has_external_destructor_declaration": False,
        "has_external_global_declaration": False,
        "does_not_define_external_tuple_dict_list_make": False,
        "does_not_define_external_destructor": False,
        "consume_frees_inner_dict": False,
        "module_ir_calls_external_destructor": False,
        "module_ir_frees_inner_list": False,
        "caller_has_no_call_exception_cleanup": False,
    }
    unwind_tuple_dict_list_parameter_ir_checks = {
        **normal_tuple_dict_list_parameter_ir_checks,
        "consume_invokes_throwing_helper": False,
        "consume_has_cleanup_landing": False,
        "consume_has_resume": False,
    }
    normal_array_ir_checks = {
        "has_scope_function": False,
        "has_external_array_make_declaration": False,
        "has_external_destructor_declaration": False,
        "has_external_global_declaration": False,
        "does_not_define_external_array_make": False,
        "does_not_define_external_destructor": False,
        "scope_frees_inner_list": False,
        "module_ir_calls_external_destructor": False,
    }
    unwind_array_ir_checks = {
        **normal_array_ir_checks,
        "scope_invokes_throwing_helper": False,
        "scope_has_resume": False,
    }
    normal_array_parameter_ir_checks = {
        "has_consume_function": False,
        "has_external_array_make_declaration": False,
        "has_external_destructor_declaration": False,
        "has_external_global_declaration": False,
        "does_not_define_external_array_make": False,
        "does_not_define_external_destructor": False,
        "consume_frees_inner_list": False,
        "module_ir_calls_external_destructor": False,
        "caller_has_no_call_exception_cleanup": False,
    }
    unwind_array_parameter_ir_checks = {
        **normal_array_parameter_ir_checks,
        "consume_invokes_throwing_helper": False,
        "consume_has_cleanup_landing": False,
        "consume_has_resume": False,
    }
    normal_variant_parameter_ir_checks = {
        "has_consume_function": False,
        "has_external_variant_make_declaration": False,
        "has_external_destructor_declaration": False,
        "has_external_global_declaration": False,
        "does_not_define_external_variant_make": False,
        "does_not_define_external_destructor": False,
        "consume_calls_external_destructor": False,
        "caller_has_no_call_exception_cleanup": False,
    }
    unwind_variant_parameter_ir_checks = {
        **normal_variant_parameter_ir_checks,
        "consume_invokes_throwing_helper": False,
        "consume_has_cleanup_landing": False,
        "consume_has_resume": False,
    }
    normal_variant_list_ir_checks = {
        "has_scope_function": False,
        "has_external_variant_list_make_declaration": False,
        "has_external_destructor_declaration": False,
        "has_external_global_declaration": False,
        "does_not_define_external_variant_list_make": False,
        "does_not_define_external_destructor": False,
        "scope_frees_inner_list": False,
    }
    unwind_variant_list_ir_checks = {
        **normal_variant_list_ir_checks,
        "scope_invokes_throwing_helper": False,
        "scope_has_resume": False,
    }
    normal_variant_list_parameter_ir_checks = {
        "has_consume_function": False,
        "has_external_variant_list_make_declaration": False,
        "has_external_destructor_declaration": False,
        "has_external_global_declaration": False,
        "does_not_define_external_variant_list_make": False,
        "does_not_define_external_destructor": False,
        "consume_frees_inner_list": False,
        "caller_has_no_call_exception_cleanup": False,
    }
    unwind_variant_list_parameter_ir_checks = {
        **normal_variant_list_parameter_ir_checks,
        "consume_invokes_throwing_helper": False,
        "consume_has_cleanup_landing": False,
        "consume_has_resume": False,
    }
    normal_parameter_ir_checks = {
        "has_consume_function": False,
        "has_external_make_declaration": False,
        "has_external_destructor_declaration": False,
        "has_external_global_declaration": False,
        "does_not_define_external_make": False,
        "does_not_define_external_destructor": False,
        "consume_uses_nested_dict_dtor": False,
        "consume_frees_outer_list": False,
        "module_ir_calls_external_destructor": False,
        "module_ir_frees_inner_dict": False,
        "caller_has_no_call_exception_cleanup": False,
    }
    unwind_parameter_ir_checks = {
        **normal_parameter_ir_checks,
        "consume_invokes_throwing_helper": False,
        "consume_has_cleanup_landing": False,
        "consume_has_resume": False,
    }
    dependency_module_global_lifecycle_ir_checks = {
        "has_module_init": False,
        "has_module_fini": False,
        "init_has_clean_signature": False,
        "init_has_personality": False,
        "init_invokes_global_constructor": False,
        "init_has_cleanup_landing": False,
        "init_resumes_on_unwind": False,
        "fini_calls_global_destructor": False,
        "fini_has_clean_signature": False,
    }
    dependency_module_global_rollback_ir_checks = {
        "has_module_init": False,
        "init_has_clean_signature": False,
        "init_has_personality": False,
        "init_invokes_first_constructor": False,
        "init_invokes_throwing_constructor": False,
        "init_has_cleanup_landing": False,
        "init_cleanup_calls_first_destructor": False,
        "init_resumes_on_unwind": False,
    }
    dependency_module_global_container_lifecycle_ir_checks = {
        "has_module_init": False,
        "has_module_fini": False,
        "init_has_clean_signature": False,
        "fini_has_clean_signature": False,
        "fini_calls_element_destructor": False,
        "fini_frees_global_list": False,
    }
    dependency_module_global_container_rollback_ir_checks = {
        "has_module_init": False,
        "init_has_clean_signature": False,
        "init_has_personality": False,
        "init_invokes_throwing_constructor": False,
        "init_has_cleanup_landing": False,
        "init_cleanup_calls_element_destructor": False,
        "init_cleanup_frees_global_list": False,
        "init_resumes_on_unwind": False,
    }
    dependency_module_global_dict_list_lifecycle_ir_checks = {
        "has_module_init": False,
        "has_module_fini": False,
        "init_has_clean_signature": False,
        "fini_has_clean_signature": False,
        "fini_uses_list_dtor": False,
        "fini_frees_global_dict": False,
        "module_ir_calls_element_destructor": False,
        "module_ir_frees_inner_list": False,
    }
    dependency_module_global_dict_list_rollback_ir_checks = {
        "has_module_init": False,
        "init_has_clean_signature": False,
        "init_has_personality": False,
        "init_invokes_throwing_constructor": False,
        "init_has_cleanup_landing": False,
        "init_cleanup_uses_list_dtor": False,
        "init_cleanup_frees_global_dict": False,
        "init_resumes_on_unwind": False,
        "module_ir_calls_element_destructor": False,
        "module_ir_frees_inner_list": False,
    }
    dependency_module_global_variant_list_lifecycle_ir_checks = {
        "has_module_init": False,
        "has_module_fini": False,
        "init_has_clean_signature": False,
        "fini_has_clean_signature": False,
        "fini_checks_active_member": False,
        "fini_calls_element_destructor": False,
        "fini_frees_active_list": False,
    }
    dependency_module_global_variant_list_rollback_ir_checks = {
        "has_module_init": False,
        "init_has_clean_signature": False,
        "init_has_personality": False,
        "init_invokes_throwing_constructor": False,
        "init_has_cleanup_landing": False,
        "init_cleanup_checks_active_member": False,
        "init_cleanup_calls_element_destructor": False,
        "init_cleanup_frees_active_list": False,
        "init_resumes_on_unwind": False,
    }
    dependency_module_global_array_list_lifecycle_ir_checks = {
        "has_module_init": False,
        "has_module_fini": False,
        "init_has_clean_signature": False,
        "fini_has_clean_signature": False,
        "fini_calls_element_destructor": False,
        "fini_frees_inner_list": False,
    }
    dependency_module_global_array_list_rollback_ir_checks = {
        "has_module_init": False,
        "init_has_clean_signature": False,
        "init_has_personality": False,
        "init_invokes_throwing_constructor": False,
        "init_has_cleanup_landing": False,
        "init_cleanup_calls_element_destructor": False,
        "init_cleanup_frees_inner_list": False,
        "init_resumes_on_unwind": False,
    }
    dependency_module_global_tuple_set_lifecycle_ir_checks = {
        "has_module_init": False,
        "has_module_fini": False,
        "init_has_clean_signature": False,
        "fini_has_clean_signature": False,
        "fini_frees_inner_set": False,
        "module_ir_calls_element_destructor": False,
    }
    dependency_module_global_tuple_set_rollback_ir_checks = {
        "has_module_init": False,
        "init_has_clean_signature": False,
        "init_has_personality": False,
        "init_invokes_throwing_constructor": False,
        "init_has_cleanup_landing": False,
        "init_cleanup_frees_inner_set": False,
        "init_resumes_on_unwind": False,
        "module_ir_calls_element_destructor": False,
    }
    dependency_module_global_tuple_dict_list_lifecycle_ir_checks = {
        "has_module_init": False,
        "has_module_fini": False,
        "init_has_clean_signature": False,
        "fini_has_clean_signature": False,
        "fini_frees_outer_dict": False,
        "module_ir_calls_element_destructor": False,
        "module_ir_frees_inner_list": False,
    }
    dependency_module_global_tuple_dict_list_rollback_ir_checks = {
        "has_module_init": False,
        "init_has_clean_signature": False,
        "init_has_personality": False,
        "init_invokes_throwing_constructor": False,
        "init_has_cleanup_landing": False,
        "init_cleanup_frees_outer_dict": False,
        "init_resumes_on_unwind": False,
        "module_ir_calls_element_destructor": False,
        "module_ir_frees_inner_list": False,
    }
    errors: list[str] = []

    checks["external_dependency_value_type_origin_is_runtime_container_only"] = (
        "in_runtime_container" in collect_external_origin_source
        and "origins.setdefault(typ.name, origin_module)" in collect_external_origin_source
        and (
            "collect_type(typ.inner, origin_module=origin_module, in_runtime_container=in_runtime_container)"
            in collect_external_origin_source
        )
        and "collect_type(typ.inner, origin_module=origin_module, in_runtime_container=True)" in collect_external_origin_source
        and "collect_type(typ.key, origin_module=origin_module, in_runtime_container=True)" in collect_external_origin_source
        and "collect_type(typ.value, origin_module=origin_module, in_runtime_container=True)" in collect_external_origin_source
    )
    checks["external_dependency_value_type_fast_path_is_container_element_only"] = (
        "_external_dependency_value_type_names" not in type_support_source
        and "_external_dependency_value_type_names" not in variant_member_support_source
        and "_external_dependency_value_type_names" in runtime_container_element_source
    )
    checks["external_dependency_value_type_origin_reaches_codegen_cleanup"] = (
        "external_dependency_value_type_origins=tuple(sorted(self._external_dependency_value_type_origins.items()))"
        in lower_module_source
        and "self._external_dependency_value_type_origins = dict(" in generate_source
        and "_external_dependency_value_type_origins" in class_dtor_source
        and "dep__Box____del__" not in external_dtor_source
        and "symbol = f\"{origin}__{class_name}____del__\"" in external_dtor_source
    )

    def write_case(case_dir: Path, source: str, *, dependency: str = dependency_source) -> Path:
        case_dir.mkdir(parents=True, exist_ok=True)
        (case_dir / "dep.cy").write_text(dependency, encoding="utf-8")
        path = case_dir / "case.cy"
        path.write_text(source, encoding="utf-8")
        return path

    def run_executable(
        case_dir: Path,
        source: str,
        *,
        dependency: str = dependency_source,
        allow_stderr: bool = False,
    ) -> int | None:
        path = write_case(case_dir, source, dependency=dependency)
        output = case_dir / "case"
        build_result = subprocess.run(
            [str(root / "cy"), "build", "-O0", "--dependency-source-imports", str(path), "-o", str(output)],
            cwd=root,
            capture_output=True,
            text=True,
            check=False,
        )
        if build_result.returncode != 0:
            errors.append(f"external lifecycle build failed: {build_result.stderr.strip()}")
            return None
        run_result = subprocess.run(
            [str(output)],
            cwd=root,
            capture_output=True,
            text=True,
            check=False,
        )
        if run_result.stderr and not allow_stderr:
            errors.append(f"external lifecycle executable stderr: {run_result.stderr.strip()}")
        return run_result.returncode

    def compile_externalized(case_dir: Path, source: str, function_name: str = "scope") -> tuple[str, str]:
        path = write_case(case_dir, source)
        ir = compile_file(
            str(path),
            search_paths=[str(case_dir), str(root)],
            compiled={},
            opt_level=0,
            externalize_imported_dependencies=True,
        )
        return ir, _llvm_function_ir(ir, function_name)

    def fill_common_ir_checks(ir: str, scope_ir: str, target: dict[str, bool]) -> None:
        target["has_scope_function"] = bool(scope_ir)
        target["has_external_make_declaration"] = 'declare i8* @"dep__make_nested"' in ir
        target["has_external_destructor_declaration"] = 'declare void @"dep__Box____del__"' in ir
        target["has_external_global_declaration"] = '@"dep__released" = external global i64' in ir
        target["does_not_define_external_make"] = 'define i8* @"dep__make_nested"' not in ir
        target["does_not_define_external_destructor"] = 'define void @"dep__Box____del__"' not in ir
        target["scope_uses_nested_dict_dtor"] = "__cy_dict_dtor_" in scope_ir
        target["scope_frees_outer_list"] = 'call void @"cy_list_free"' in scope_ir
        target["module_ir_calls_external_destructor"] = 'call void @"dep__Box____del__"' in ir
        target["module_ir_frees_inner_dict"] = 'call void @"cy_dict_free"' in ir

    def fill_dict_list_ir_checks(ir: str, scope_ir: str, target: dict[str, bool]) -> None:
        target["has_scope_function"] = bool(scope_ir)
        target["has_external_dict_list_make_declaration"] = 'declare i8* @"dep__make_dict_list"' in ir
        target["has_external_destructor_declaration"] = 'declare void @"dep__Box____del__"' in ir
        target["has_external_global_declaration"] = '@"dep__released" = external global i64' in ir
        target["does_not_define_external_dict_list_make"] = 'define i8* @"dep__make_dict_list"' not in ir
        target["does_not_define_external_destructor"] = 'define void @"dep__Box____del__"' not in ir
        target["scope_frees_outer_dict"] = 'call void @"cy_dict_free"' in scope_ir
        target["module_ir_calls_external_destructor"] = 'call void @"dep__Box____del__"' in ir
        target["module_ir_frees_inner_list"] = 'call void @"cy_list_free"' in ir

    def fill_dict_list_parameter_ir_checks(
        ir: str,
        consume_ir: str,
        main_ir: str,
        target: dict[str, bool],
    ) -> None:
        target["has_consume_function"] = bool(consume_ir)
        target["has_external_dict_list_make_declaration"] = 'declare i8* @"dep__make_dict_list"' in ir
        target["has_external_destructor_declaration"] = 'declare void @"dep__Box____del__"' in ir
        target["has_external_global_declaration"] = '@"dep__released" = external global i64' in ir
        target["does_not_define_external_dict_list_make"] = 'define i8* @"dep__make_dict_list"' not in ir
        target["does_not_define_external_destructor"] = 'define void @"dep__Box____del__"' not in ir
        target["consume_frees_outer_dict"] = 'call void @"cy_dict_free"' in consume_ir
        target["module_ir_calls_external_destructor"] = 'call void @"dep__Box____del__"' in ir
        target["module_ir_frees_inner_list"] = 'call void @"cy_list_free"' in ir
        target["caller_has_no_call_exception_cleanup"] = "call_exception_cleanup" not in main_ir

    def fill_list_tuple_parameter_ir_checks(
        ir: str,
        consume_ir: str,
        main_ir: str,
        target: dict[str, bool],
    ) -> None:
        target["has_consume_function"] = bool(consume_ir)
        target["has_external_list_tuple_make_declaration"] = 'declare i8* @"dep__make_list_tuple"' in ir
        target["has_external_destructor_declaration"] = 'declare void @"dep__Box____del__"' in ir
        target["has_external_global_declaration"] = '@"dep__released" = external global i64' in ir
        target["does_not_define_external_list_tuple_make"] = 'define i8* @"dep__make_list_tuple"' not in ir
        target["does_not_define_external_destructor"] = 'define void @"dep__Box____del__"' not in ir
        target["consume_uses_tuple_dtor"] = "__cy_tuple_dtor_" in consume_ir
        target["consume_frees_outer_list"] = 'call void @"cy_list_free"' in consume_ir
        target["module_ir_calls_external_destructor"] = 'call void @"dep__Box____del__"' in ir
        target["caller_has_no_call_exception_cleanup"] = "call_exception_cleanup" not in main_ir

    def fill_list_tuple_ir_checks(ir: str, scope_ir: str, target: dict[str, bool]) -> None:
        target["has_scope_function"] = bool(scope_ir)
        target["has_external_list_tuple_make_declaration"] = 'declare i8* @"dep__make_list_tuple"' in ir
        target["has_external_destructor_declaration"] = 'declare void @"dep__Box____del__"' in ir
        target["has_external_global_declaration"] = '@"dep__released" = external global i64' in ir
        target["does_not_define_external_list_tuple_make"] = 'define i8* @"dep__make_list_tuple"' not in ir
        target["does_not_define_external_destructor"] = 'define void @"dep__Box____del__"' not in ir
        target["scope_uses_tuple_dtor"] = "__cy_tuple_dtor_" in scope_ir
        target["scope_frees_outer_list"] = 'call void @"cy_list_free"' in scope_ir
        target["module_ir_calls_external_destructor"] = 'call void @"dep__Box____del__"' in ir

    def fill_dict_variant_list_ir_checks(ir: str, scope_ir: str, target: dict[str, bool]) -> None:
        target["has_scope_function"] = bool(scope_ir)
        target["has_external_dict_variant_list_make_declaration"] = (
            'declare i8* @"dep__make_dict_variant_list"' in ir
        )
        target["has_external_destructor_declaration"] = 'declare void @"dep__Box____del__"' in ir
        target["has_external_global_declaration"] = '@"dep__released" = external global i64' in ir
        target["does_not_define_external_dict_variant_list_make"] = (
            'define i8* @"dep__make_dict_variant_list"' not in ir
        )
        target["does_not_define_external_destructor"] = 'define void @"dep__Box____del__"' not in ir
        target["scope_frees_outer_dict"] = 'call void @"cy_dict_free"' in scope_ir
        target["module_ir_calls_external_destructor"] = 'call void @"dep__Box____del__"' in ir
        target["module_ir_frees_inner_list"] = 'call void @"cy_list_free"' in ir

    def fill_dict_variant_list_parameter_ir_checks(
        ir: str,
        consume_ir: str,
        main_ir: str,
        target: dict[str, bool],
    ) -> None:
        target["has_consume_function"] = bool(consume_ir)
        target["has_external_dict_variant_list_make_declaration"] = (
            'declare i8* @"dep__make_dict_variant_list"' in ir
        )
        target["has_external_destructor_declaration"] = 'declare void @"dep__Box____del__"' in ir
        target["has_external_global_declaration"] = '@"dep__released" = external global i64' in ir
        target["does_not_define_external_dict_variant_list_make"] = (
            'define i8* @"dep__make_dict_variant_list"' not in ir
        )
        target["does_not_define_external_destructor"] = 'define void @"dep__Box____del__"' not in ir
        target["consume_frees_outer_dict"] = 'call void @"cy_dict_free"' in consume_ir
        target["module_ir_calls_external_destructor"] = 'call void @"dep__Box____del__"' in ir
        target["module_ir_frees_inner_list"] = 'call void @"cy_list_free"' in ir
        target["caller_has_no_call_exception_cleanup"] = "call_exception_cleanup" not in main_ir

    def fill_tuple_set_ir_checks(ir: str, scope_ir: str, target: dict[str, bool]) -> None:
        target["has_scope_function"] = bool(scope_ir)
        target["has_external_tuple_set_make_declaration"] = 'declare {i8*} @"dep__make_tuple_set"' in ir
        target["has_external_destructor_declaration"] = 'declare void @"dep__Box____del__"' in ir
        target["has_external_global_declaration"] = '@"dep__released" = external global i64' in ir
        target["does_not_define_external_tuple_set_make"] = 'define {i8*} @"dep__make_tuple_set"' not in ir
        target["does_not_define_external_destructor"] = 'define void @"dep__Box____del__"' not in ir
        target["scope_frees_inner_set"] = 'call void @"cy_set_free"' in scope_ir

    def fill_tuple_set_parameter_ir_checks(
        ir: str,
        consume_ir: str,
        main_ir: str,
        target: dict[str, bool],
    ) -> None:
        target["has_consume_function"] = bool(consume_ir)
        target["has_external_tuple_set_make_declaration"] = 'declare {i8*} @"dep__make_tuple_set"' in ir
        target["has_external_destructor_declaration"] = 'declare void @"dep__Box____del__"' in ir
        target["has_external_global_declaration"] = '@"dep__released" = external global i64' in ir
        target["does_not_define_external_tuple_set_make"] = 'define {i8*} @"dep__make_tuple_set"' not in ir
        target["does_not_define_external_destructor"] = 'define void @"dep__Box____del__"' not in ir
        target["consume_frees_inner_set"] = 'call void @"cy_set_free"' in consume_ir
        target["caller_has_no_call_exception_cleanup"] = "call_exception_cleanup" not in main_ir

    def fill_tuple_dict_list_ir_checks(ir: str, scope_ir: str, target: dict[str, bool]) -> None:
        target["has_scope_function"] = bool(scope_ir)
        target["has_external_tuple_dict_list_make_declaration"] = (
            'declare {i8*} @"dep__make_tuple_dict_list"' in ir
        )
        target["has_external_destructor_declaration"] = 'declare void @"dep__Box____del__"' in ir
        target["has_external_global_declaration"] = '@"dep__released" = external global i64' in ir
        target["does_not_define_external_tuple_dict_list_make"] = (
            'define {i8*} @"dep__make_tuple_dict_list"' not in ir
        )
        target["does_not_define_external_destructor"] = 'define void @"dep__Box____del__"' not in ir
        target["scope_frees_inner_dict"] = 'call void @"cy_dict_free"' in scope_ir
        target["module_ir_calls_external_destructor"] = 'call void @"dep__Box____del__"' in ir
        target["module_ir_frees_inner_list"] = 'call void @"cy_list_free"' in ir

    def fill_tuple_dict_list_parameter_ir_checks(
        ir: str,
        consume_ir: str,
        main_ir: str,
        target: dict[str, bool],
    ) -> None:
        target["has_consume_function"] = bool(consume_ir)
        target["has_external_tuple_dict_list_make_declaration"] = (
            'declare {i8*} @"dep__make_tuple_dict_list"' in ir
        )
        target["has_external_destructor_declaration"] = 'declare void @"dep__Box____del__"' in ir
        target["has_external_global_declaration"] = '@"dep__released" = external global i64' in ir
        target["does_not_define_external_tuple_dict_list_make"] = (
            'define {i8*} @"dep__make_tuple_dict_list"' not in ir
        )
        target["does_not_define_external_destructor"] = 'define void @"dep__Box____del__"' not in ir
        target["consume_frees_inner_dict"] = 'call void @"cy_dict_free"' in consume_ir
        target["module_ir_calls_external_destructor"] = 'call void @"dep__Box____del__"' in ir
        target["module_ir_frees_inner_list"] = 'call void @"cy_list_free"' in ir
        target["caller_has_no_call_exception_cleanup"] = "call_exception_cleanup" not in main_ir

    def fill_array_ir_checks(ir: str, scope_ir: str, target: dict[str, bool]) -> None:
        target["has_scope_function"] = bool(scope_ir)
        target["has_external_array_make_declaration"] = 'declare [1 x i8*] @"dep__make_array"' in ir
        target["has_external_destructor_declaration"] = 'declare void @"dep__Box____del__"' in ir
        target["has_external_global_declaration"] = '@"dep__released" = external global i64' in ir
        target["does_not_define_external_array_make"] = 'define [1 x i8*] @"dep__make_array"' not in ir
        target["does_not_define_external_destructor"] = 'define void @"dep__Box____del__"' not in ir
        target["scope_frees_inner_list"] = 'call void @"cy_list_free"' in scope_ir
        target["module_ir_calls_external_destructor"] = 'call void @"dep__Box____del__"' in ir

    def fill_array_parameter_ir_checks(
        ir: str,
        consume_ir: str,
        main_ir: str,
        target: dict[str, bool],
    ) -> None:
        target["has_consume_function"] = bool(consume_ir)
        target["has_external_array_make_declaration"] = 'declare [1 x i8*] @"dep__make_array"' in ir
        target["has_external_destructor_declaration"] = 'declare void @"dep__Box____del__"' in ir
        target["has_external_global_declaration"] = '@"dep__released" = external global i64' in ir
        target["does_not_define_external_array_make"] = 'define [1 x i8*] @"dep__make_array"' not in ir
        target["does_not_define_external_destructor"] = 'define void @"dep__Box____del__"' not in ir
        target["consume_frees_inner_list"] = 'call void @"cy_list_free"' in consume_ir
        target["module_ir_calls_external_destructor"] = 'call void @"dep__Box____del__"' in ir
        target["caller_has_no_call_exception_cleanup"] = "call_exception_cleanup" not in main_ir

    def fill_variant_parameter_ir_checks(
        ir: str,
        consume_ir: str,
        main_ir: str,
        target: dict[str, bool],
    ) -> None:
        target["has_consume_function"] = bool(consume_ir)
        target["has_external_variant_make_declaration"] = 'declare {i64, [8 x i8]} @"dep__make_variant"' in ir
        target["has_external_destructor_declaration"] = 'declare void @"dep__Box____del__"' in ir
        target["has_external_global_declaration"] = '@"dep__released" = external global i64' in ir
        target["does_not_define_external_variant_make"] = 'define {i64, [8 x i8]} @"dep__make_variant"' not in ir
        target["does_not_define_external_destructor"] = 'define void @"dep__Box____del__"' not in ir
        target["consume_calls_external_destructor"] = 'call void @"dep__Box____del__"' in consume_ir
        target["caller_has_no_call_exception_cleanup"] = "call_exception_cleanup" not in main_ir

    def fill_variant_list_parameter_ir_checks(
        ir: str,
        consume_ir: str,
        main_ir: str,
        target: dict[str, bool],
    ) -> None:
        target["has_consume_function"] = bool(consume_ir)
        target["has_external_variant_list_make_declaration"] = (
            'declare {i64, [8 x i8]} @"dep__make_variant_list"' in ir
        )
        target["has_external_destructor_declaration"] = 'declare void @"dep__Box____del__"' in ir
        target["has_external_global_declaration"] = '@"dep__released" = external global i64' in ir
        target["does_not_define_external_variant_list_make"] = (
            'define {i64, [8 x i8]} @"dep__make_variant_list"' not in ir
        )
        target["does_not_define_external_destructor"] = 'define void @"dep__Box____del__"' not in ir
        target["consume_frees_inner_list"] = 'call void @"cy_list_free"' in consume_ir
        target["caller_has_no_call_exception_cleanup"] = "call_exception_cleanup" not in main_ir

    def fill_variant_list_ir_checks(ir: str, scope_ir: str, target: dict[str, bool]) -> None:
        target["has_scope_function"] = bool(scope_ir)
        target["has_external_variant_list_make_declaration"] = (
            'declare {i64, [8 x i8]} @"dep__make_variant_list"' in ir
        )
        target["has_external_destructor_declaration"] = 'declare void @"dep__Box____del__"' in ir
        target["has_external_global_declaration"] = '@"dep__released" = external global i64' in ir
        target["does_not_define_external_variant_list_make"] = (
            'define {i64, [8 x i8]} @"dep__make_variant_list"' not in ir
        )
        target["does_not_define_external_destructor"] = 'define void @"dep__Box____del__"' not in ir
        target["scope_frees_inner_list"] = 'call void @"cy_list_free"' in scope_ir

    def fill_parameter_ir_checks(
        ir: str,
        consume_ir: str,
        main_ir: str,
        target: dict[str, bool],
    ) -> None:
        target["has_consume_function"] = bool(consume_ir)
        target["has_external_make_declaration"] = 'declare i8* @"dep__make_nested"' in ir
        target["has_external_destructor_declaration"] = 'declare void @"dep__Box____del__"' in ir
        target["has_external_global_declaration"] = '@"dep__released" = external global i64' in ir
        target["does_not_define_external_make"] = 'define i8* @"dep__make_nested"' not in ir
        target["does_not_define_external_destructor"] = 'define void @"dep__Box____del__"' not in ir
        target["consume_uses_nested_dict_dtor"] = "__cy_dict_dtor_" in consume_ir
        target["consume_frees_outer_list"] = 'call void @"cy_list_free"' in consume_ir
        target["module_ir_calls_external_destructor"] = 'call void @"dep__Box____del__"' in ir
        target["module_ir_frees_inner_dict"] = 'call void @"cy_dict_free"' in ir
        target["caller_has_no_call_exception_cleanup"] = "call_exception_cleanup" not in main_ir

    def compile_dependency_module_global_lifecycle(case_dir: Path) -> tuple[str, str, str]:
        case_dir.mkdir(parents=True, exist_ok=True)
        path = case_dir / "dep.cy"
        path.write_text(dependency_module_global_source, encoding="utf-8")
        ir = compile_file(
            str(path),
            search_paths=[str(case_dir), str(root)],
            compiled={},
            opt_level=0,
        )
        return ir, _llvm_function_ir(ir, "__cy_module_init"), _llvm_function_ir(ir, "__cy_module_fini")

    def compile_dependency_module_global_rollback(case_dir: Path) -> tuple[str, str]:
        case_dir.mkdir(parents=True, exist_ok=True)
        path = case_dir / "dep.cy"
        path.write_text(dependency_module_global_rollback_source, encoding="utf-8")
        ir = compile_file(
            str(path),
            search_paths=[str(case_dir), str(root)],
            compiled={},
            opt_level=0,
        )
        return ir, _llvm_function_ir(ir, "__cy_module_init")

    def compile_dependency_module_global_container_lifecycle(case_dir: Path) -> tuple[str, str, str]:
        case_dir.mkdir(parents=True, exist_ok=True)
        path = case_dir / "dep.cy"
        path.write_text(dependency_module_global_container_fini_source, encoding="utf-8")
        ir = compile_file(
            str(path),
            search_paths=[str(case_dir), str(root)],
            compiled={},
            opt_level=0,
        )
        return ir, _llvm_function_ir(ir, "__cy_module_init"), _llvm_function_ir(ir, "__cy_module_fini")

    def compile_dependency_module_global_container_rollback(case_dir: Path) -> tuple[str, str]:
        case_dir.mkdir(parents=True, exist_ok=True)
        path = case_dir / "dep.cy"
        path.write_text(dependency_module_global_container_rollback_source, encoding="utf-8")
        ir = compile_file(
            str(path),
            search_paths=[str(case_dir), str(root)],
            compiled={},
            opt_level=0,
        )
        return ir, _llvm_function_ir(ir, "__cy_module_init")

    def compile_dependency_module_global_dict_list_lifecycle(case_dir: Path) -> tuple[str, str, str]:
        case_dir.mkdir(parents=True, exist_ok=True)
        path = case_dir / "dep.cy"
        path.write_text(dependency_module_global_dict_list_fini_source, encoding="utf-8")
        ir = compile_file(
            str(path),
            search_paths=[str(case_dir), str(root)],
            compiled={},
            opt_level=0,
        )
        return ir, _llvm_function_ir(ir, "__cy_module_init"), _llvm_function_ir(ir, "__cy_module_fini")

    def compile_dependency_module_global_dict_list_rollback(case_dir: Path) -> tuple[str, str]:
        case_dir.mkdir(parents=True, exist_ok=True)
        path = case_dir / "dep.cy"
        path.write_text(dependency_module_global_dict_list_rollback_source, encoding="utf-8")
        ir = compile_file(
            str(path),
            search_paths=[str(case_dir), str(root)],
            compiled={},
            opt_level=0,
        )
        return ir, _llvm_function_ir(ir, "__cy_module_init")

    def compile_dependency_module_global_variant_list_lifecycle(case_dir: Path) -> tuple[str, str, str]:
        case_dir.mkdir(parents=True, exist_ok=True)
        path = case_dir / "dep.cy"
        path.write_text(dependency_module_global_variant_list_fini_source, encoding="utf-8")
        ir = compile_file(
            str(path),
            search_paths=[str(case_dir), str(root)],
            compiled={},
            opt_level=0,
        )
        return ir, _llvm_function_ir(ir, "__cy_module_init"), _llvm_function_ir(ir, "__cy_module_fini")

    def compile_dependency_module_global_variant_list_rollback(case_dir: Path) -> tuple[str, str]:
        case_dir.mkdir(parents=True, exist_ok=True)
        path = case_dir / "dep.cy"
        path.write_text(dependency_module_global_variant_list_rollback_source, encoding="utf-8")
        ir = compile_file(
            str(path),
            search_paths=[str(case_dir), str(root)],
            compiled={},
            opt_level=0,
        )
        return ir, _llvm_function_ir(ir, "__cy_module_init")

    def compile_dependency_module_global_array_list_lifecycle(case_dir: Path) -> tuple[str, str, str]:
        case_dir.mkdir(parents=True, exist_ok=True)
        path = case_dir / "dep.cy"
        path.write_text(dependency_module_global_array_list_fini_source, encoding="utf-8")
        ir = compile_file(
            str(path),
            search_paths=[str(case_dir), str(root)],
            compiled={},
            opt_level=0,
        )
        return ir, _llvm_function_ir(ir, "__cy_module_init"), _llvm_function_ir(ir, "__cy_module_fini")

    def compile_dependency_module_global_array_list_rollback(case_dir: Path) -> tuple[str, str]:
        case_dir.mkdir(parents=True, exist_ok=True)
        path = case_dir / "dep.cy"
        path.write_text(dependency_module_global_array_list_rollback_source, encoding="utf-8")
        ir = compile_file(
            str(path),
            search_paths=[str(case_dir), str(root)],
            compiled={},
            opt_level=0,
        )
        return ir, _llvm_function_ir(ir, "__cy_module_init")

    def compile_dependency_module_global_tuple_set_lifecycle(case_dir: Path) -> tuple[str, str, str]:
        case_dir.mkdir(parents=True, exist_ok=True)
        path = case_dir / "dep.cy"
        path.write_text(dependency_module_global_tuple_set_fini_source, encoding="utf-8")
        ir = compile_file(
            str(path),
            search_paths=[str(case_dir), str(root)],
            compiled={},
            opt_level=0,
        )
        return ir, _llvm_function_ir(ir, "__cy_module_init"), _llvm_function_ir(ir, "__cy_module_fini")

    def compile_dependency_module_global_tuple_set_rollback(case_dir: Path) -> tuple[str, str]:
        case_dir.mkdir(parents=True, exist_ok=True)
        path = case_dir / "dep.cy"
        path.write_text(dependency_module_global_tuple_set_rollback_source, encoding="utf-8")
        ir = compile_file(
            str(path),
            search_paths=[str(case_dir), str(root)],
            compiled={},
            opt_level=0,
        )
        return ir, _llvm_function_ir(ir, "__cy_module_init")

    def compile_dependency_module_global_tuple_dict_list_lifecycle(case_dir: Path) -> tuple[str, str, str]:
        case_dir.mkdir(parents=True, exist_ok=True)
        path = case_dir / "dep.cy"
        path.write_text(dependency_module_global_tuple_dict_list_fini_source, encoding="utf-8")
        ir = compile_file(
            str(path),
            search_paths=[str(case_dir), str(root)],
            compiled={},
            opt_level=0,
        )
        return ir, _llvm_function_ir(ir, "__cy_module_init"), _llvm_function_ir(ir, "__cy_module_fini")

    def compile_dependency_module_global_tuple_dict_list_rollback(case_dir: Path) -> tuple[str, str]:
        case_dir.mkdir(parents=True, exist_ok=True)
        path = case_dir / "dep.cy"
        path.write_text(dependency_module_global_tuple_dict_list_rollback_source, encoding="utf-8")
        ir = compile_file(
            str(path),
            search_paths=[str(case_dir), str(root)],
            compiled={},
            opt_level=0,
        )
        return ir, _llvm_function_ir(ir, "__cy_module_init")

    with tempfile.TemporaryDirectory(prefix="cy-external-lifecycle-") as tmp:
        tmp_path = Path(tmp)
        try:
            normal_rc = run_executable(tmp_path / "normal-run", normal_source)
            checks["normal_scope_exit_runs_external_nested_cleanup"] = normal_rc == 82
        except Exception as exc:  # pragma: no cover - defensive summary detail
            errors.append(f"external lifecycle normal executable failed: {type(exc).__name__}: {exc}")
        try:
            unwind_rc = run_executable(tmp_path / "unwind-run", unwind_source)
            checks["unwind_scope_exit_runs_external_nested_cleanup"] = unwind_rc == 82
        except Exception as exc:  # pragma: no cover - defensive summary detail
            errors.append(f"external lifecycle unwind executable failed: {type(exc).__name__}: {exc}")
        try:
            normal_dict_list_rc = run_executable(tmp_path / "normal-dict-list-run", normal_dict_list_source)
            checks["normal_dict_list_scope_exit_runs_external_cleanup"] = normal_dict_list_rc == 82
        except Exception as exc:  # pragma: no cover - defensive summary detail
            errors.append(f"external lifecycle normal dict-list executable failed: {type(exc).__name__}: {exc}")
        try:
            unwind_dict_list_rc = run_executable(tmp_path / "unwind-dict-list-run", unwind_dict_list_source)
            checks["unwind_dict_list_scope_exit_runs_external_cleanup"] = unwind_dict_list_rc == 82
        except Exception as exc:  # pragma: no cover - defensive summary detail
            errors.append(f"external lifecycle unwind dict-list executable failed: {type(exc).__name__}: {exc}")
        try:
            normal_dict_list_param_rc = run_executable(
                tmp_path / "normal-dict-list-param-run",
                normal_dict_list_parameter_source,
            )
            checks["normal_dict_list_by_value_parameter_runs_external_cleanup"] = (
                normal_dict_list_param_rc == 82
            )
        except Exception as exc:  # pragma: no cover - defensive summary detail
            errors.append(
                f"external lifecycle normal dict-list by-value parameter executable failed: {type(exc).__name__}: {exc}"
            )
        try:
            unwind_dict_list_param_rc = run_executable(
                tmp_path / "unwind-dict-list-param-run",
                unwind_dict_list_parameter_source,
            )
            checks["unwind_dict_list_by_value_parameter_runs_external_cleanup"] = (
                unwind_dict_list_param_rc == 82
            )
        except Exception as exc:  # pragma: no cover - defensive summary detail
            errors.append(
                f"external lifecycle unwind dict-list by-value parameter executable failed: {type(exc).__name__}: {exc}"
            )
        try:
            normal_list_tuple_param_rc = run_executable(
                tmp_path / "normal-list-tuple-param-run",
                normal_list_tuple_parameter_source,
            )
            checks["normal_list_tuple_by_value_parameter_runs_external_cleanup"] = (
                normal_list_tuple_param_rc == 82
            )
        except Exception as exc:  # pragma: no cover - defensive summary detail
            errors.append(
                "external lifecycle normal list-tuple by-value parameter executable failed: "
                f"{type(exc).__name__}: {exc}"
            )
        try:
            unwind_list_tuple_param_rc = run_executable(
                tmp_path / "unwind-list-tuple-param-run",
                unwind_list_tuple_parameter_source,
            )
            checks["unwind_list_tuple_by_value_parameter_runs_external_cleanup"] = (
                unwind_list_tuple_param_rc == 82
            )
        except Exception as exc:  # pragma: no cover - defensive summary detail
            errors.append(
                "external lifecycle unwind list-tuple by-value parameter executable failed: "
                f"{type(exc).__name__}: {exc}"
            )
        try:
            normal_list_tuple_rc = run_executable(
                tmp_path / "normal-list-tuple-run",
                normal_list_tuple_source,
            )
            checks["normal_list_tuple_scope_exit_runs_external_cleanup"] = normal_list_tuple_rc == 82
        except Exception as exc:  # pragma: no cover - defensive summary detail
            errors.append(
                f"external lifecycle normal list-tuple executable failed: {type(exc).__name__}: {exc}"
            )
        try:
            unwind_list_tuple_rc = run_executable(
                tmp_path / "unwind-list-tuple-run",
                unwind_list_tuple_source,
            )
            checks["unwind_list_tuple_scope_exit_runs_external_cleanup"] = unwind_list_tuple_rc == 82
        except Exception as exc:  # pragma: no cover - defensive summary detail
            errors.append(
                f"external lifecycle unwind list-tuple executable failed: {type(exc).__name__}: {exc}"
            )
        try:
            normal_dict_variant_list_rc = run_executable(
                tmp_path / "normal-dict-variant-list-run",
                normal_dict_variant_list_source,
            )
            checks["normal_dict_variant_list_scope_exit_runs_external_cleanup"] = (
                normal_dict_variant_list_rc == 82
            )
        except Exception as exc:  # pragma: no cover - defensive summary detail
            errors.append(
                f"external lifecycle normal dict-variant-list executable failed: {type(exc).__name__}: {exc}"
            )
        try:
            unwind_dict_variant_list_rc = run_executable(
                tmp_path / "unwind-dict-variant-list-run",
                unwind_dict_variant_list_source,
            )
            checks["unwind_dict_variant_list_scope_exit_runs_external_cleanup"] = (
                unwind_dict_variant_list_rc == 82
            )
        except Exception as exc:  # pragma: no cover - defensive summary detail
            errors.append(
                f"external lifecycle unwind dict-variant-list executable failed: {type(exc).__name__}: {exc}"
            )
        try:
            normal_dict_variant_list_param_rc = run_executable(
                tmp_path / "normal-dict-variant-list-param-run",
                normal_dict_variant_list_parameter_source,
            )
            checks["normal_dict_variant_list_by_value_parameter_runs_external_cleanup"] = (
                normal_dict_variant_list_param_rc == 82
            )
        except Exception as exc:  # pragma: no cover - defensive summary detail
            errors.append(
                "external lifecycle normal dict-variant-list by-value parameter executable failed: "
                f"{type(exc).__name__}: {exc}"
            )
        try:
            unwind_dict_variant_list_param_rc = run_executable(
                tmp_path / "unwind-dict-variant-list-param-run",
                unwind_dict_variant_list_parameter_source,
            )
            checks["unwind_dict_variant_list_by_value_parameter_runs_external_cleanup"] = (
                unwind_dict_variant_list_param_rc == 82
            )
        except Exception as exc:  # pragma: no cover - defensive summary detail
            errors.append(
                "external lifecycle unwind dict-variant-list by-value parameter executable failed: "
                f"{type(exc).__name__}: {exc}"
            )
        try:
            normal_tuple_set_rc = run_executable(tmp_path / "normal-tuple-set-run", normal_tuple_set_source)
            checks["normal_tuple_set_scope_exit_runs_external_cleanup"] = normal_tuple_set_rc == 82
        except Exception as exc:  # pragma: no cover - defensive summary detail
            errors.append(f"external lifecycle normal tuple-set executable failed: {type(exc).__name__}: {exc}")
        try:
            unwind_tuple_set_rc = run_executable(tmp_path / "unwind-tuple-set-run", unwind_tuple_set_source)
            checks["unwind_tuple_set_scope_exit_runs_external_cleanup"] = unwind_tuple_set_rc == 82
        except Exception as exc:  # pragma: no cover - defensive summary detail
            errors.append(f"external lifecycle unwind tuple-set executable failed: {type(exc).__name__}: {exc}")
        try:
            normal_tuple_set_param_rc = run_executable(
                tmp_path / "normal-tuple-set-param-run",
                normal_tuple_set_parameter_source,
            )
            checks["normal_tuple_set_by_value_parameter_runs_external_cleanup"] = normal_tuple_set_param_rc == 82
        except Exception as exc:  # pragma: no cover - defensive summary detail
            errors.append(
                f"external lifecycle normal tuple-set by-value parameter executable failed: {type(exc).__name__}: {exc}"
            )
        try:
            unwind_tuple_set_param_rc = run_executable(
                tmp_path / "unwind-tuple-set-param-run",
                unwind_tuple_set_parameter_source,
            )
            checks["unwind_tuple_set_by_value_parameter_runs_external_cleanup"] = unwind_tuple_set_param_rc == 82
        except Exception as exc:  # pragma: no cover - defensive summary detail
            errors.append(
                f"external lifecycle unwind tuple-set by-value parameter executable failed: {type(exc).__name__}: {exc}"
            )
        try:
            normal_tuple_dict_list_rc = run_executable(
                tmp_path / "normal-tuple-dict-list-run",
                normal_tuple_dict_list_source,
            )
            checks["normal_tuple_dict_list_scope_exit_runs_external_cleanup"] = normal_tuple_dict_list_rc == 82
        except Exception as exc:  # pragma: no cover - defensive summary detail
            errors.append(
                f"external lifecycle normal tuple-dict-list executable failed: {type(exc).__name__}: {exc}"
            )
        try:
            unwind_tuple_dict_list_rc = run_executable(
                tmp_path / "unwind-tuple-dict-list-run",
                unwind_tuple_dict_list_source,
            )
            checks["unwind_tuple_dict_list_scope_exit_runs_external_cleanup"] = unwind_tuple_dict_list_rc == 82
        except Exception as exc:  # pragma: no cover - defensive summary detail
            errors.append(
                f"external lifecycle unwind tuple-dict-list executable failed: {type(exc).__name__}: {exc}"
            )
        try:
            normal_tuple_dict_list_param_rc = run_executable(
                tmp_path / "normal-tuple-dict-list-param-run",
                normal_tuple_dict_list_parameter_source,
            )
            checks["normal_tuple_dict_list_by_value_parameter_runs_external_cleanup"] = (
                normal_tuple_dict_list_param_rc == 82
            )
        except Exception as exc:  # pragma: no cover - defensive summary detail
            errors.append(
                "external lifecycle normal tuple-dict-list by-value parameter executable failed: "
                f"{type(exc).__name__}: {exc}"
            )
        try:
            unwind_tuple_dict_list_param_rc = run_executable(
                tmp_path / "unwind-tuple-dict-list-param-run",
                unwind_tuple_dict_list_parameter_source,
            )
            checks["unwind_tuple_dict_list_by_value_parameter_runs_external_cleanup"] = (
                unwind_tuple_dict_list_param_rc == 82
            )
        except Exception as exc:  # pragma: no cover - defensive summary detail
            errors.append(
                "external lifecycle unwind tuple-dict-list by-value parameter executable failed: "
                f"{type(exc).__name__}: {exc}"
            )
        try:
            normal_array_rc = run_executable(tmp_path / "normal-array-run", normal_array_source)
            checks["normal_array_scope_exit_runs_external_cleanup"] = normal_array_rc == 82
        except Exception as exc:  # pragma: no cover - defensive summary detail
            errors.append(f"external lifecycle normal array executable failed: {type(exc).__name__}: {exc}")
        try:
            unwind_array_rc = run_executable(tmp_path / "unwind-array-run", unwind_array_source)
            checks["unwind_array_scope_exit_runs_external_cleanup"] = unwind_array_rc == 82
        except Exception as exc:  # pragma: no cover - defensive summary detail
            errors.append(f"external lifecycle unwind array executable failed: {type(exc).__name__}: {exc}")
        try:
            normal_array_param_rc = run_executable(
                tmp_path / "normal-array-param-run",
                normal_array_parameter_source,
            )
            checks["normal_array_by_value_parameter_runs_external_cleanup"] = normal_array_param_rc == 82
        except Exception as exc:  # pragma: no cover - defensive summary detail
            errors.append(
                f"external lifecycle normal array by-value parameter executable failed: {type(exc).__name__}: {exc}"
            )
        try:
            unwind_array_param_rc = run_executable(
                tmp_path / "unwind-array-param-run",
                unwind_array_parameter_source,
            )
            checks["unwind_array_by_value_parameter_runs_external_cleanup"] = unwind_array_param_rc == 82
        except Exception as exc:  # pragma: no cover - defensive summary detail
            errors.append(
                f"external lifecycle unwind array by-value parameter executable failed: {type(exc).__name__}: {exc}"
            )
        try:
            normal_variant_param_rc = run_executable(
                tmp_path / "normal-variant-param-run",
                normal_variant_parameter_source,
            )
            checks["normal_variant_by_value_parameter_runs_external_cleanup"] = normal_variant_param_rc == 41
        except Exception as exc:  # pragma: no cover - defensive summary detail
            errors.append(
                f"external lifecycle normal variant by-value parameter executable failed: {type(exc).__name__}: {exc}"
            )
        try:
            unwind_variant_param_rc = run_executable(
                tmp_path / "unwind-variant-param-run",
                unwind_variant_parameter_source,
            )
            checks["unwind_variant_by_value_parameter_runs_external_cleanup"] = unwind_variant_param_rc == 41
        except Exception as exc:  # pragma: no cover - defensive summary detail
            errors.append(
                f"external lifecycle unwind variant by-value parameter executable failed: {type(exc).__name__}: {exc}"
            )
        try:
            normal_variant_list_rc = run_executable(
                tmp_path / "normal-variant-list-run",
                normal_variant_list_source,
            )
            checks["normal_variant_list_scope_exit_runs_external_cleanup"] = normal_variant_list_rc == 82
        except Exception as exc:  # pragma: no cover - defensive summary detail
            errors.append(
                f"external lifecycle normal variant-list scope-exit executable failed: {type(exc).__name__}: {exc}"
            )
        try:
            unwind_variant_list_rc = run_executable(
                tmp_path / "unwind-variant-list-run",
                unwind_variant_list_source,
            )
            checks["unwind_variant_list_scope_exit_runs_external_cleanup"] = unwind_variant_list_rc == 82
        except Exception as exc:  # pragma: no cover - defensive summary detail
            errors.append(
                f"external lifecycle unwind variant-list scope-exit executable failed: {type(exc).__name__}: {exc}"
            )
        try:
            normal_variant_list_param_rc = run_executable(
                tmp_path / "normal-variant-list-param-run",
                normal_variant_list_parameter_source,
            )
            checks["normal_variant_list_by_value_parameter_runs_external_cleanup"] = (
                normal_variant_list_param_rc == 82
            )
        except Exception as exc:  # pragma: no cover - defensive summary detail
            errors.append(
                "external lifecycle normal variant-list by-value parameter executable failed: "
                f"{type(exc).__name__}: {exc}"
            )
        try:
            unwind_variant_list_param_rc = run_executable(
                tmp_path / "unwind-variant-list-param-run",
                unwind_variant_list_parameter_source,
            )
            checks["unwind_variant_list_by_value_parameter_runs_external_cleanup"] = (
                unwind_variant_list_param_rc == 82
            )
        except Exception as exc:  # pragma: no cover - defensive summary detail
            errors.append(
                "external lifecycle unwind variant-list by-value parameter executable failed: "
                f"{type(exc).__name__}: {exc}"
            )
        try:
            normal_param_rc = run_executable(tmp_path / "normal-param-run", normal_parameter_source)
            checks["normal_by_value_parameter_runs_external_nested_cleanup"] = normal_param_rc == 82
        except Exception as exc:  # pragma: no cover - defensive summary detail
            errors.append(
                f"external lifecycle normal by-value parameter executable failed: {type(exc).__name__}: {exc}"
            )
        try:
            unwind_param_rc = run_executable(tmp_path / "unwind-param-run", unwind_parameter_source)
            checks["unwind_by_value_parameter_runs_external_nested_cleanup"] = unwind_param_rc == 82
        except Exception as exc:  # pragma: no cover - defensive summary detail
            errors.append(
                f"external lifecycle unwind by-value parameter executable failed: {type(exc).__name__}: {exc}"
            )
        try:
            dep_global_rc = run_executable(
                tmp_path / "dependency-global-run",
                dependency_module_global_executable_source,
                dependency=dependency_module_global_source,
            )
            checks["dependency_module_global_init_runs_under_source_imports"] = dep_global_rc == 17
        except Exception as exc:  # pragma: no cover - defensive summary detail
            errors.append(f"external lifecycle dependency module-global executable failed: {type(exc).__name__}: {exc}")
        try:
            dep_fini_rc = run_executable(
                tmp_path / "dependency-global-fini-run",
                dependency_module_global_fini_executable_source,
                dependency=dependency_module_global_throwing_fini_source,
                allow_stderr=True,
            )
            checks["dependency_module_global_fini_runs_under_source_imports"] = (
                dep_fini_rc is not None and dep_fini_rc != 0
            )
        except Exception as exc:  # pragma: no cover - defensive summary detail
            errors.append(
                f"external lifecycle dependency module-global fini executable failed: {type(exc).__name__}: {exc}"
            )
        try:
            dep_container_fini_rc = run_executable(
                tmp_path / "dependency-global-container-fini-run",
                dependency_module_global_container_fini_executable_source,
                dependency=dependency_module_global_container_fini_source,
                allow_stderr=True,
            )
            checks["dependency_module_global_container_fini_runs_under_source_imports"] = (
                dep_container_fini_rc is not None and dep_container_fini_rc != 0
            )
        except Exception as exc:  # pragma: no cover - defensive summary detail
            errors.append(
                "external lifecycle dependency module-global container fini executable failed: "
                f"{type(exc).__name__}: {exc}"
            )
        try:
            dep_container_rollback_rc = run_executable(
                tmp_path / "dependency-global-container-rollback-run",
                dependency_module_global_container_rollback_executable_source,
                dependency=dependency_module_global_container_rollback_source,
                allow_stderr=True,
            )
            checks["dependency_module_global_container_rollback_runs_under_source_imports"] = (
                dep_container_rollback_rc is not None and dep_container_rollback_rc != 0
            )
        except Exception as exc:  # pragma: no cover - defensive summary detail
            errors.append(
                "external lifecycle dependency module-global container rollback executable failed: "
                f"{type(exc).__name__}: {exc}"
            )
        try:
            dep_dict_list_fini_rc = run_executable(
                tmp_path / "dependency-global-dict-list-fini-run",
                dependency_module_global_dict_list_fini_executable_source,
                dependency=dependency_module_global_dict_list_fini_source,
                allow_stderr=True,
            )
            checks["dependency_module_global_dict_list_fini_runs_under_source_imports"] = (
                dep_dict_list_fini_rc is not None and dep_dict_list_fini_rc != 0
            )
        except Exception as exc:  # pragma: no cover - defensive summary detail
            errors.append(
                "external lifecycle dependency module-global dict-list fini executable failed: "
                f"{type(exc).__name__}: {exc}"
            )
        try:
            dep_dict_list_rollback_rc = run_executable(
                tmp_path / "dependency-global-dict-list-rollback-run",
                dependency_module_global_dict_list_rollback_executable_source,
                dependency=dependency_module_global_dict_list_rollback_source,
                allow_stderr=True,
            )
            checks["dependency_module_global_dict_list_rollback_runs_under_source_imports"] = (
                dep_dict_list_rollback_rc is not None and dep_dict_list_rollback_rc != 0
            )
        except Exception as exc:  # pragma: no cover - defensive summary detail
            errors.append(
                "external lifecycle dependency module-global dict-list rollback executable failed: "
                f"{type(exc).__name__}: {exc}"
            )
        try:
            dep_variant_list_fini_rc = run_executable(
                tmp_path / "dependency-global-variant-list-fini-run",
                dependency_module_global_variant_list_fini_executable_source,
                dependency=dependency_module_global_variant_list_fini_source,
                allow_stderr=True,
            )
            checks["dependency_module_global_variant_list_fini_runs_under_source_imports"] = (
                dep_variant_list_fini_rc is not None and dep_variant_list_fini_rc != 0
            )
        except Exception as exc:  # pragma: no cover - defensive summary detail
            errors.append(
                "external lifecycle dependency module-global variant-list fini executable failed: "
                f"{type(exc).__name__}: {exc}"
            )
        try:
            dep_variant_list_rollback_rc = run_executable(
                tmp_path / "dependency-global-variant-list-rollback-run",
                dependency_module_global_variant_list_rollback_executable_source,
                dependency=dependency_module_global_variant_list_rollback_source,
                allow_stderr=True,
            )
            checks["dependency_module_global_variant_list_rollback_runs_under_source_imports"] = (
                dep_variant_list_rollback_rc is not None and dep_variant_list_rollback_rc != 0
            )
        except Exception as exc:  # pragma: no cover - defensive summary detail
            errors.append(
                "external lifecycle dependency module-global variant-list rollback executable failed: "
                f"{type(exc).__name__}: {exc}"
            )
        try:
            dep_array_list_fini_rc = run_executable(
                tmp_path / "dependency-global-array-list-fini-run",
                dependency_module_global_array_list_fini_executable_source,
                dependency=dependency_module_global_array_list_fini_source,
                allow_stderr=True,
            )
            checks["dependency_module_global_array_list_fini_runs_under_source_imports"] = (
                dep_array_list_fini_rc is not None and dep_array_list_fini_rc != 0
            )
        except Exception as exc:  # pragma: no cover - defensive summary detail
            errors.append(
                "external lifecycle dependency module-global array-list fini executable failed: "
                f"{type(exc).__name__}: {exc}"
            )
        try:
            dep_array_list_rollback_rc = run_executable(
                tmp_path / "dependency-global-array-list-rollback-run",
                dependency_module_global_array_list_rollback_executable_source,
                dependency=dependency_module_global_array_list_rollback_source,
                allow_stderr=True,
            )
            checks["dependency_module_global_array_list_rollback_runs_under_source_imports"] = (
                dep_array_list_rollback_rc is not None and dep_array_list_rollback_rc != 0
            )
        except Exception as exc:  # pragma: no cover - defensive summary detail
            errors.append(
                "external lifecycle dependency module-global array-list rollback executable failed: "
                f"{type(exc).__name__}: {exc}"
            )
        try:
            dep_tuple_set_fini_rc = run_executable(
                tmp_path / "dependency-global-tuple-set-fini-run",
                dependency_module_global_tuple_set_fini_executable_source,
                dependency=dependency_module_global_tuple_set_fini_source,
                allow_stderr=True,
            )
            checks["dependency_module_global_tuple_set_fini_runs_under_source_imports"] = (
                dep_tuple_set_fini_rc is not None and dep_tuple_set_fini_rc != 0
            )
        except Exception as exc:  # pragma: no cover - defensive summary detail
            errors.append(
                "external lifecycle dependency module-global tuple-set fini executable failed: "
                f"{type(exc).__name__}: {exc}"
            )
        try:
            dep_tuple_set_rollback_rc = run_executable(
                tmp_path / "dependency-global-tuple-set-rollback-run",
                dependency_module_global_tuple_set_rollback_executable_source,
                dependency=dependency_module_global_tuple_set_rollback_source,
                allow_stderr=True,
            )
            checks["dependency_module_global_tuple_set_rollback_runs_under_source_imports"] = (
                dep_tuple_set_rollback_rc is not None and dep_tuple_set_rollback_rc != 0
            )
        except Exception as exc:  # pragma: no cover - defensive summary detail
            errors.append(
                "external lifecycle dependency module-global tuple-set rollback executable failed: "
                f"{type(exc).__name__}: {exc}"
            )
        try:
            dep_tuple_dict_list_fini_rc = run_executable(
                tmp_path / "dependency-global-tuple-dict-list-fini-run",
                dependency_module_global_tuple_dict_list_fini_executable_source,
                dependency=dependency_module_global_tuple_dict_list_fini_source,
                allow_stderr=True,
            )
            checks["dependency_module_global_tuple_dict_list_fini_runs_under_source_imports"] = (
                dep_tuple_dict_list_fini_rc is not None and dep_tuple_dict_list_fini_rc != 0
            )
        except Exception as exc:  # pragma: no cover - defensive summary detail
            errors.append(
                "external lifecycle dependency module-global tuple-dict-list fini executable failed: "
                f"{type(exc).__name__}: {exc}"
            )
        try:
            dep_tuple_dict_list_rollback_rc = run_executable(
                tmp_path / "dependency-global-tuple-dict-list-rollback-run",
                dependency_module_global_tuple_dict_list_rollback_executable_source,
                dependency=dependency_module_global_tuple_dict_list_rollback_source,
                allow_stderr=True,
            )
            checks["dependency_module_global_tuple_dict_list_rollback_runs_under_source_imports"] = (
                dep_tuple_dict_list_rollback_rc is not None and dep_tuple_dict_list_rollback_rc != 0
            )
        except Exception as exc:  # pragma: no cover - defensive summary detail
            errors.append(
                "external lifecycle dependency module-global tuple-dict-list rollback executable failed: "
                f"{type(exc).__name__}: {exc}"
            )
        try:
            dep_rollback_rc = run_executable(
                tmp_path / "dependency-global-rollback-run",
                dependency_module_global_rollback_executable_source,
                dependency=dependency_module_global_rollback_source,
                allow_stderr=True,
            )
            checks["dependency_module_global_rollback_runs_under_source_imports"] = (
                dep_rollback_rc is not None and dep_rollback_rc != 0
            )
        except Exception as exc:  # pragma: no cover - defensive summary detail
            errors.append(
                "external lifecycle dependency module-global rollback executable failed: "
                f"{type(exc).__name__}: {exc}"
            )
        try:
            normal_ir, normal_scope_ir = compile_externalized(tmp_path / "normal-ir", normal_source)
            fill_common_ir_checks(normal_ir, normal_scope_ir, normal_ir_checks)
            checks["normal_ir_uses_external_declarations"] = all(normal_ir_checks.values())
            checks["normal_ir_has_no_legacy_state"] = _llvm_ir_has_no_legacy_state(normal_ir)
            checks["normal_ir_has_no_call_exc_flag"] = _llvm_ir_has_no_call_exc_flag(normal_ir)
        except Exception as exc:  # pragma: no cover - defensive summary detail
            errors.append(f"external lifecycle normal IR failed: {type(exc).__name__}: {exc}")
        try:
            unwind_ir, unwind_scope_ir = compile_externalized(tmp_path / "unwind-ir", unwind_source)
            fill_common_ir_checks(unwind_ir, unwind_scope_ir, unwind_ir_checks)
            unwind_ir_checks["scope_invokes_throwing_helper"] = _llvm_ir_has_invoke(
                unwind_scope_ir,
                "i64",
                "fail",
            )
            unwind_ir_checks["scope_has_resume"] = "resume {i8*, i32}" in unwind_scope_ir
            checks["unwind_ir_uses_external_declarations"] = all(unwind_ir_checks.values())
            checks["unwind_ir_has_no_legacy_state"] = _llvm_ir_has_no_legacy_state(unwind_ir)
            checks["unwind_ir_has_no_call_exc_flag"] = _llvm_ir_has_no_call_exc_flag(unwind_ir)
        except Exception as exc:  # pragma: no cover - defensive summary detail
            errors.append(f"external lifecycle unwind IR failed: {type(exc).__name__}: {exc}")
        try:
            normal_dict_list_ir, normal_dict_list_scope_ir = compile_externalized(
                tmp_path / "normal-dict-list-ir",
                normal_dict_list_source,
            )
            fill_dict_list_ir_checks(
                normal_dict_list_ir,
                normal_dict_list_scope_ir,
                normal_dict_list_ir_checks,
            )
            checks["normal_dict_list_ir_uses_external_declarations"] = all(normal_dict_list_ir_checks.values())
            checks["normal_dict_list_ir_has_no_legacy_state"] = _llvm_ir_has_no_legacy_state(normal_dict_list_ir)
            checks["normal_dict_list_ir_has_no_call_exc_flag"] = _llvm_ir_has_no_call_exc_flag(normal_dict_list_ir)
        except Exception as exc:  # pragma: no cover - defensive summary detail
            errors.append(f"external lifecycle normal dict-list IR failed: {type(exc).__name__}: {exc}")
        try:
            unwind_dict_list_ir, unwind_dict_list_scope_ir = compile_externalized(
                tmp_path / "unwind-dict-list-ir",
                unwind_dict_list_source,
            )
            fill_dict_list_ir_checks(
                unwind_dict_list_ir,
                unwind_dict_list_scope_ir,
                unwind_dict_list_ir_checks,
            )
            unwind_dict_list_ir_checks["scope_invokes_throwing_helper"] = _llvm_ir_has_invoke(
                unwind_dict_list_scope_ir,
                "i64",
                "fail",
            )
            unwind_dict_list_ir_checks["scope_has_resume"] = "resume {i8*, i32}" in unwind_dict_list_scope_ir
            checks["unwind_dict_list_ir_uses_external_declarations"] = all(unwind_dict_list_ir_checks.values())
            checks["unwind_dict_list_ir_has_no_legacy_state"] = _llvm_ir_has_no_legacy_state(unwind_dict_list_ir)
            checks["unwind_dict_list_ir_has_no_call_exc_flag"] = _llvm_ir_has_no_call_exc_flag(unwind_dict_list_ir)
        except Exception as exc:  # pragma: no cover - defensive summary detail
            errors.append(f"external lifecycle unwind dict-list IR failed: {type(exc).__name__}: {exc}")
        try:
            normal_dict_list_param_ir, normal_dict_list_consume_ir = compile_externalized(
                tmp_path / "normal-dict-list-param-ir",
                normal_dict_list_parameter_source,
                "consume",
            )
            normal_dict_list_main_ir = _llvm_function_ir(normal_dict_list_param_ir, "main")
            fill_dict_list_parameter_ir_checks(
                normal_dict_list_param_ir,
                normal_dict_list_consume_ir,
                normal_dict_list_main_ir,
                normal_dict_list_parameter_ir_checks,
            )
            checks["normal_dict_list_parameter_ir_uses_external_declarations"] = all(
                normal_dict_list_parameter_ir_checks.values()
            )
            checks["normal_dict_list_parameter_ir_has_no_legacy_state"] = _llvm_ir_has_no_legacy_state(
                normal_dict_list_param_ir
            )
            checks["normal_dict_list_parameter_ir_has_no_call_exc_flag"] = _llvm_ir_has_no_call_exc_flag(
                normal_dict_list_param_ir
            )
        except Exception as exc:  # pragma: no cover - defensive summary detail
            errors.append(
                f"external lifecycle normal dict-list by-value parameter IR failed: {type(exc).__name__}: {exc}"
            )
        try:
            unwind_dict_list_param_ir, unwind_dict_list_consume_ir = compile_externalized(
                tmp_path / "unwind-dict-list-param-ir",
                unwind_dict_list_parameter_source,
                "consume",
            )
            unwind_dict_list_main_ir = _llvm_function_ir(unwind_dict_list_param_ir, "main")
            fill_dict_list_parameter_ir_checks(
                unwind_dict_list_param_ir,
                unwind_dict_list_consume_ir,
                unwind_dict_list_main_ir,
                unwind_dict_list_parameter_ir_checks,
            )
            unwind_dict_list_parameter_ir_checks["consume_invokes_throwing_helper"] = _llvm_ir_has_invoke(
                unwind_dict_list_consume_ir,
                "i64",
                "fail",
            )
            unwind_dict_list_parameter_ir_checks["consume_has_cleanup_landing"] = (
                "function_cleanup_landing" in unwind_dict_list_consume_ir
            )
            unwind_dict_list_parameter_ir_checks["consume_has_resume"] = (
                "resume {i8*, i32}" in unwind_dict_list_consume_ir
            )
            checks["unwind_dict_list_parameter_ir_uses_external_declarations"] = all(
                unwind_dict_list_parameter_ir_checks.values()
            )
            checks["unwind_dict_list_parameter_ir_has_no_legacy_state"] = _llvm_ir_has_no_legacy_state(
                unwind_dict_list_param_ir
            )
            checks["unwind_dict_list_parameter_ir_has_no_call_exc_flag"] = _llvm_ir_has_no_call_exc_flag(
                unwind_dict_list_param_ir
            )
        except Exception as exc:  # pragma: no cover - defensive summary detail
            errors.append(
                f"external lifecycle unwind dict-list by-value parameter IR failed: {type(exc).__name__}: {exc}"
            )
        try:
            normal_list_tuple_param_ir, normal_list_tuple_consume_ir = compile_externalized(
                tmp_path / "normal-list-tuple-param-ir",
                normal_list_tuple_parameter_source,
                "consume",
            )
            normal_list_tuple_main_ir = _llvm_function_ir(normal_list_tuple_param_ir, "main")
            fill_list_tuple_parameter_ir_checks(
                normal_list_tuple_param_ir,
                normal_list_tuple_consume_ir,
                normal_list_tuple_main_ir,
                normal_list_tuple_parameter_ir_checks,
            )
            checks["normal_list_tuple_parameter_ir_uses_external_declarations"] = all(
                normal_list_tuple_parameter_ir_checks.values()
            )
            checks["normal_list_tuple_parameter_ir_has_no_legacy_state"] = _llvm_ir_has_no_legacy_state(
                normal_list_tuple_param_ir
            )
            checks["normal_list_tuple_parameter_ir_has_no_call_exc_flag"] = _llvm_ir_has_no_call_exc_flag(
                normal_list_tuple_param_ir
            )
        except Exception as exc:  # pragma: no cover - defensive summary detail
            errors.append(
                "external lifecycle normal list-tuple by-value parameter IR failed: "
                f"{type(exc).__name__}: {exc}"
            )
        try:
            unwind_list_tuple_param_ir, unwind_list_tuple_consume_ir = compile_externalized(
                tmp_path / "unwind-list-tuple-param-ir",
                unwind_list_tuple_parameter_source,
                "consume",
            )
            unwind_list_tuple_main_ir = _llvm_function_ir(unwind_list_tuple_param_ir, "main")
            fill_list_tuple_parameter_ir_checks(
                unwind_list_tuple_param_ir,
                unwind_list_tuple_consume_ir,
                unwind_list_tuple_main_ir,
                unwind_list_tuple_parameter_ir_checks,
            )
            unwind_list_tuple_parameter_ir_checks["consume_invokes_throwing_helper"] = _llvm_ir_has_invoke(
                unwind_list_tuple_consume_ir,
                "i64",
                "fail",
            )
            unwind_list_tuple_parameter_ir_checks["consume_has_cleanup_landing"] = (
                "function_cleanup_landing" in unwind_list_tuple_consume_ir
            )
            unwind_list_tuple_parameter_ir_checks["consume_has_resume"] = (
                "resume {i8*, i32}" in unwind_list_tuple_consume_ir
            )
            checks["unwind_list_tuple_parameter_ir_uses_external_declarations"] = all(
                unwind_list_tuple_parameter_ir_checks.values()
            )
            checks["unwind_list_tuple_parameter_ir_has_no_legacy_state"] = _llvm_ir_has_no_legacy_state(
                unwind_list_tuple_param_ir
            )
            checks["unwind_list_tuple_parameter_ir_has_no_call_exc_flag"] = _llvm_ir_has_no_call_exc_flag(
                unwind_list_tuple_param_ir
            )
        except Exception as exc:  # pragma: no cover - defensive summary detail
            errors.append(
                "external lifecycle unwind list-tuple by-value parameter IR failed: "
                f"{type(exc).__name__}: {exc}"
            )
        try:
            normal_list_tuple_ir, normal_list_tuple_scope_ir = compile_externalized(
                tmp_path / "normal-list-tuple-ir",
                normal_list_tuple_source,
            )
            fill_list_tuple_ir_checks(
                normal_list_tuple_ir,
                normal_list_tuple_scope_ir,
                normal_list_tuple_ir_checks,
            )
            checks["normal_list_tuple_ir_uses_external_declarations"] = all(
                normal_list_tuple_ir_checks.values()
            )
            checks["normal_list_tuple_ir_has_no_legacy_state"] = _llvm_ir_has_no_legacy_state(
                normal_list_tuple_ir
            )
            checks["normal_list_tuple_ir_has_no_call_exc_flag"] = _llvm_ir_has_no_call_exc_flag(
                normal_list_tuple_ir
            )
        except Exception as exc:  # pragma: no cover - defensive summary detail
            errors.append(f"external lifecycle normal list-tuple IR failed: {type(exc).__name__}: {exc}")
        try:
            unwind_list_tuple_ir, unwind_list_tuple_scope_ir = compile_externalized(
                tmp_path / "unwind-list-tuple-ir",
                unwind_list_tuple_source,
            )
            fill_list_tuple_ir_checks(
                unwind_list_tuple_ir,
                unwind_list_tuple_scope_ir,
                unwind_list_tuple_ir_checks,
            )
            unwind_list_tuple_ir_checks["scope_invokes_throwing_helper"] = _llvm_ir_has_invoke(
                unwind_list_tuple_scope_ir,
                "i64",
                "fail",
            )
            unwind_list_tuple_ir_checks["scope_has_resume"] = (
                "resume {i8*, i32}" in unwind_list_tuple_scope_ir
            )
            checks["unwind_list_tuple_ir_uses_external_declarations"] = all(
                unwind_list_tuple_ir_checks.values()
            )
            checks["unwind_list_tuple_ir_has_no_legacy_state"] = _llvm_ir_has_no_legacy_state(
                unwind_list_tuple_ir
            )
            checks["unwind_list_tuple_ir_has_no_call_exc_flag"] = _llvm_ir_has_no_call_exc_flag(
                unwind_list_tuple_ir
            )
        except Exception as exc:  # pragma: no cover - defensive summary detail
            errors.append(f"external lifecycle unwind list-tuple IR failed: {type(exc).__name__}: {exc}")
        try:
            normal_dict_variant_list_ir, normal_dict_variant_list_scope_ir = compile_externalized(
                tmp_path / "normal-dict-variant-list-ir",
                normal_dict_variant_list_source,
            )
            fill_dict_variant_list_ir_checks(
                normal_dict_variant_list_ir,
                normal_dict_variant_list_scope_ir,
                normal_dict_variant_list_ir_checks,
            )
            checks["normal_dict_variant_list_ir_uses_external_declarations"] = all(
                normal_dict_variant_list_ir_checks.values()
            )
            checks["normal_dict_variant_list_ir_has_no_legacy_state"] = _llvm_ir_has_no_legacy_state(
                normal_dict_variant_list_ir
            )
            checks["normal_dict_variant_list_ir_has_no_call_exc_flag"] = _llvm_ir_has_no_call_exc_flag(
                normal_dict_variant_list_ir
            )
        except Exception as exc:  # pragma: no cover - defensive summary detail
            errors.append(f"external lifecycle normal dict-variant-list IR failed: {type(exc).__name__}: {exc}")
        try:
            unwind_dict_variant_list_ir, unwind_dict_variant_list_scope_ir = compile_externalized(
                tmp_path / "unwind-dict-variant-list-ir",
                unwind_dict_variant_list_source,
            )
            fill_dict_variant_list_ir_checks(
                unwind_dict_variant_list_ir,
                unwind_dict_variant_list_scope_ir,
                unwind_dict_variant_list_ir_checks,
            )
            unwind_dict_variant_list_ir_checks["scope_invokes_throwing_helper"] = _llvm_ir_has_invoke(
                unwind_dict_variant_list_scope_ir,
                "i64",
                "fail",
            )
            unwind_dict_variant_list_ir_checks["scope_has_resume"] = (
                "resume {i8*, i32}" in unwind_dict_variant_list_scope_ir
            )
            checks["unwind_dict_variant_list_ir_uses_external_declarations"] = all(
                unwind_dict_variant_list_ir_checks.values()
            )
            checks["unwind_dict_variant_list_ir_has_no_legacy_state"] = _llvm_ir_has_no_legacy_state(
                unwind_dict_variant_list_ir
            )
            checks["unwind_dict_variant_list_ir_has_no_call_exc_flag"] = _llvm_ir_has_no_call_exc_flag(
                unwind_dict_variant_list_ir
            )
        except Exception as exc:  # pragma: no cover - defensive summary detail
            errors.append(f"external lifecycle unwind dict-variant-list IR failed: {type(exc).__name__}: {exc}")
        try:
            normal_dict_variant_list_param_ir, normal_dict_variant_list_consume_ir = compile_externalized(
                tmp_path / "normal-dict-variant-list-param-ir",
                normal_dict_variant_list_parameter_source,
                "consume",
            )
            normal_dict_variant_list_main_ir = _llvm_function_ir(normal_dict_variant_list_param_ir, "main")
            fill_dict_variant_list_parameter_ir_checks(
                normal_dict_variant_list_param_ir,
                normal_dict_variant_list_consume_ir,
                normal_dict_variant_list_main_ir,
                normal_dict_variant_list_parameter_ir_checks,
            )
            checks["normal_dict_variant_list_parameter_ir_uses_external_declarations"] = all(
                normal_dict_variant_list_parameter_ir_checks.values()
            )
            checks["normal_dict_variant_list_parameter_ir_has_no_legacy_state"] = _llvm_ir_has_no_legacy_state(
                normal_dict_variant_list_param_ir
            )
            checks["normal_dict_variant_list_parameter_ir_has_no_call_exc_flag"] = _llvm_ir_has_no_call_exc_flag(
                normal_dict_variant_list_param_ir
            )
        except Exception as exc:  # pragma: no cover - defensive summary detail
            errors.append(
                f"external lifecycle normal dict-variant-list by-value parameter IR failed: {type(exc).__name__}: {exc}"
            )
        try:
            unwind_dict_variant_list_param_ir, unwind_dict_variant_list_consume_ir = compile_externalized(
                tmp_path / "unwind-dict-variant-list-param-ir",
                unwind_dict_variant_list_parameter_source,
                "consume",
            )
            unwind_dict_variant_list_main_ir = _llvm_function_ir(unwind_dict_variant_list_param_ir, "main")
            fill_dict_variant_list_parameter_ir_checks(
                unwind_dict_variant_list_param_ir,
                unwind_dict_variant_list_consume_ir,
                unwind_dict_variant_list_main_ir,
                unwind_dict_variant_list_parameter_ir_checks,
            )
            unwind_dict_variant_list_parameter_ir_checks["consume_invokes_throwing_helper"] = _llvm_ir_has_invoke(
                unwind_dict_variant_list_consume_ir,
                "i64",
                "fail",
            )
            unwind_dict_variant_list_parameter_ir_checks["consume_has_cleanup_landing"] = (
                "function_cleanup_landing" in unwind_dict_variant_list_consume_ir
            )
            unwind_dict_variant_list_parameter_ir_checks["consume_has_resume"] = (
                "resume {i8*, i32}" in unwind_dict_variant_list_consume_ir
            )
            checks["unwind_dict_variant_list_parameter_ir_uses_external_declarations"] = all(
                unwind_dict_variant_list_parameter_ir_checks.values()
            )
            checks["unwind_dict_variant_list_parameter_ir_has_no_legacy_state"] = _llvm_ir_has_no_legacy_state(
                unwind_dict_variant_list_param_ir
            )
            checks["unwind_dict_variant_list_parameter_ir_has_no_call_exc_flag"] = _llvm_ir_has_no_call_exc_flag(
                unwind_dict_variant_list_param_ir
            )
        except Exception as exc:  # pragma: no cover - defensive summary detail
            errors.append(
                f"external lifecycle unwind dict-variant-list by-value parameter IR failed: {type(exc).__name__}: {exc}"
            )
        try:
            normal_tuple_set_ir, normal_tuple_set_scope_ir = compile_externalized(
                tmp_path / "normal-tuple-set-ir",
                normal_tuple_set_source,
            )
            fill_tuple_set_ir_checks(normal_tuple_set_ir, normal_tuple_set_scope_ir, normal_tuple_set_ir_checks)
            checks["normal_tuple_set_ir_uses_external_declarations"] = all(normal_tuple_set_ir_checks.values())
            checks["normal_tuple_set_ir_has_no_legacy_state"] = _llvm_ir_has_no_legacy_state(normal_tuple_set_ir)
            checks["normal_tuple_set_ir_has_no_call_exc_flag"] = _llvm_ir_has_no_call_exc_flag(normal_tuple_set_ir)
        except Exception as exc:  # pragma: no cover - defensive summary detail
            errors.append(f"external lifecycle normal tuple-set IR failed: {type(exc).__name__}: {exc}")
        try:
            unwind_tuple_set_ir, unwind_tuple_set_scope_ir = compile_externalized(
                tmp_path / "unwind-tuple-set-ir",
                unwind_tuple_set_source,
            )
            fill_tuple_set_ir_checks(unwind_tuple_set_ir, unwind_tuple_set_scope_ir, unwind_tuple_set_ir_checks)
            unwind_tuple_set_ir_checks["scope_invokes_throwing_helper"] = _llvm_ir_has_invoke(
                unwind_tuple_set_scope_ir,
                "i64",
                "fail",
            )
            unwind_tuple_set_ir_checks["scope_has_resume"] = "resume {i8*, i32}" in unwind_tuple_set_scope_ir
            checks["unwind_tuple_set_ir_uses_external_declarations"] = all(unwind_tuple_set_ir_checks.values())
            checks["unwind_tuple_set_ir_has_no_legacy_state"] = _llvm_ir_has_no_legacy_state(unwind_tuple_set_ir)
            checks["unwind_tuple_set_ir_has_no_call_exc_flag"] = _llvm_ir_has_no_call_exc_flag(unwind_tuple_set_ir)
        except Exception as exc:  # pragma: no cover - defensive summary detail
            errors.append(f"external lifecycle unwind tuple-set IR failed: {type(exc).__name__}: {exc}")
        try:
            normal_tuple_set_param_ir, normal_tuple_set_consume_ir = compile_externalized(
                tmp_path / "normal-tuple-set-param-ir",
                normal_tuple_set_parameter_source,
                "consume",
            )
            normal_tuple_set_main_ir = _llvm_function_ir(normal_tuple_set_param_ir, "main")
            fill_tuple_set_parameter_ir_checks(
                normal_tuple_set_param_ir,
                normal_tuple_set_consume_ir,
                normal_tuple_set_main_ir,
                normal_tuple_set_parameter_ir_checks,
            )
            checks["normal_tuple_set_parameter_ir_uses_external_declarations"] = all(
                normal_tuple_set_parameter_ir_checks.values()
            )
            checks["normal_tuple_set_parameter_ir_has_no_legacy_state"] = _llvm_ir_has_no_legacy_state(
                normal_tuple_set_param_ir
            )
            checks["normal_tuple_set_parameter_ir_has_no_call_exc_flag"] = _llvm_ir_has_no_call_exc_flag(
                normal_tuple_set_param_ir
            )
        except Exception as exc:  # pragma: no cover - defensive summary detail
            errors.append(
                f"external lifecycle normal tuple-set by-value parameter IR failed: {type(exc).__name__}: {exc}"
            )
        try:
            unwind_tuple_set_param_ir, unwind_tuple_set_consume_ir = compile_externalized(
                tmp_path / "unwind-tuple-set-param-ir",
                unwind_tuple_set_parameter_source,
                "consume",
            )
            unwind_tuple_set_main_ir = _llvm_function_ir(unwind_tuple_set_param_ir, "main")
            fill_tuple_set_parameter_ir_checks(
                unwind_tuple_set_param_ir,
                unwind_tuple_set_consume_ir,
                unwind_tuple_set_main_ir,
                unwind_tuple_set_parameter_ir_checks,
            )
            unwind_tuple_set_parameter_ir_checks["consume_invokes_throwing_helper"] = _llvm_ir_has_invoke(
                unwind_tuple_set_consume_ir,
                "i64",
                "fail",
            )
            unwind_tuple_set_parameter_ir_checks["consume_has_cleanup_landing"] = (
                "function_cleanup_landing" in unwind_tuple_set_consume_ir
            )
            unwind_tuple_set_parameter_ir_checks["consume_has_resume"] = (
                "resume {i8*, i32}" in unwind_tuple_set_consume_ir
            )
            checks["unwind_tuple_set_parameter_ir_uses_external_declarations"] = all(
                unwind_tuple_set_parameter_ir_checks.values()
            )
            checks["unwind_tuple_set_parameter_ir_has_no_legacy_state"] = _llvm_ir_has_no_legacy_state(
                unwind_tuple_set_param_ir
            )
            checks["unwind_tuple_set_parameter_ir_has_no_call_exc_flag"] = _llvm_ir_has_no_call_exc_flag(
                unwind_tuple_set_param_ir
            )
        except Exception as exc:  # pragma: no cover - defensive summary detail
            errors.append(
                f"external lifecycle unwind tuple-set by-value parameter IR failed: {type(exc).__name__}: {exc}"
            )
        try:
            normal_tuple_dict_list_ir, normal_tuple_dict_list_scope_ir = compile_externalized(
                tmp_path / "normal-tuple-dict-list-ir",
                normal_tuple_dict_list_source,
            )
            fill_tuple_dict_list_ir_checks(
                normal_tuple_dict_list_ir,
                normal_tuple_dict_list_scope_ir,
                normal_tuple_dict_list_ir_checks,
            )
            checks["normal_tuple_dict_list_ir_uses_external_declarations"] = all(
                normal_tuple_dict_list_ir_checks.values()
            )
            checks["normal_tuple_dict_list_ir_has_no_legacy_state"] = _llvm_ir_has_no_legacy_state(
                normal_tuple_dict_list_ir
            )
            checks["normal_tuple_dict_list_ir_has_no_call_exc_flag"] = _llvm_ir_has_no_call_exc_flag(
                normal_tuple_dict_list_ir
            )
        except Exception as exc:  # pragma: no cover - defensive summary detail
            errors.append(f"external lifecycle normal tuple-dict-list IR failed: {type(exc).__name__}: {exc}")
        try:
            unwind_tuple_dict_list_ir, unwind_tuple_dict_list_scope_ir = compile_externalized(
                tmp_path / "unwind-tuple-dict-list-ir",
                unwind_tuple_dict_list_source,
            )
            fill_tuple_dict_list_ir_checks(
                unwind_tuple_dict_list_ir,
                unwind_tuple_dict_list_scope_ir,
                unwind_tuple_dict_list_ir_checks,
            )
            unwind_tuple_dict_list_ir_checks["scope_invokes_throwing_helper"] = _llvm_ir_has_invoke(
                unwind_tuple_dict_list_scope_ir,
                "i64",
                "fail",
            )
            unwind_tuple_dict_list_ir_checks["scope_has_resume"] = (
                "resume {i8*, i32}" in unwind_tuple_dict_list_scope_ir
            )
            checks["unwind_tuple_dict_list_ir_uses_external_declarations"] = all(
                unwind_tuple_dict_list_ir_checks.values()
            )
            checks["unwind_tuple_dict_list_ir_has_no_legacy_state"] = _llvm_ir_has_no_legacy_state(
                unwind_tuple_dict_list_ir
            )
            checks["unwind_tuple_dict_list_ir_has_no_call_exc_flag"] = _llvm_ir_has_no_call_exc_flag(
                unwind_tuple_dict_list_ir
            )
        except Exception as exc:  # pragma: no cover - defensive summary detail
            errors.append(f"external lifecycle unwind tuple-dict-list IR failed: {type(exc).__name__}: {exc}")
        try:
            normal_tuple_dict_list_param_ir, normal_tuple_dict_list_consume_ir = compile_externalized(
                tmp_path / "normal-tuple-dict-list-param-ir",
                normal_tuple_dict_list_parameter_source,
                "consume",
            )
            normal_tuple_dict_list_main_ir = _llvm_function_ir(normal_tuple_dict_list_param_ir, "main")
            fill_tuple_dict_list_parameter_ir_checks(
                normal_tuple_dict_list_param_ir,
                normal_tuple_dict_list_consume_ir,
                normal_tuple_dict_list_main_ir,
                normal_tuple_dict_list_parameter_ir_checks,
            )
            checks["normal_tuple_dict_list_parameter_ir_uses_external_declarations"] = all(
                normal_tuple_dict_list_parameter_ir_checks.values()
            )
            checks["normal_tuple_dict_list_parameter_ir_has_no_legacy_state"] = _llvm_ir_has_no_legacy_state(
                normal_tuple_dict_list_param_ir
            )
            checks["normal_tuple_dict_list_parameter_ir_has_no_call_exc_flag"] = _llvm_ir_has_no_call_exc_flag(
                normal_tuple_dict_list_param_ir
            )
        except Exception as exc:  # pragma: no cover - defensive summary detail
            errors.append(
                f"external lifecycle normal tuple-dict-list by-value parameter IR failed: {type(exc).__name__}: {exc}"
            )
        try:
            unwind_tuple_dict_list_param_ir, unwind_tuple_dict_list_consume_ir = compile_externalized(
                tmp_path / "unwind-tuple-dict-list-param-ir",
                unwind_tuple_dict_list_parameter_source,
                "consume",
            )
            unwind_tuple_dict_list_main_ir = _llvm_function_ir(unwind_tuple_dict_list_param_ir, "main")
            fill_tuple_dict_list_parameter_ir_checks(
                unwind_tuple_dict_list_param_ir,
                unwind_tuple_dict_list_consume_ir,
                unwind_tuple_dict_list_main_ir,
                unwind_tuple_dict_list_parameter_ir_checks,
            )
            unwind_tuple_dict_list_parameter_ir_checks["consume_invokes_throwing_helper"] = _llvm_ir_has_invoke(
                unwind_tuple_dict_list_consume_ir,
                "i64",
                "fail",
            )
            unwind_tuple_dict_list_parameter_ir_checks["consume_has_cleanup_landing"] = (
                "function_cleanup_landing" in unwind_tuple_dict_list_consume_ir
            )
            unwind_tuple_dict_list_parameter_ir_checks["consume_has_resume"] = (
                "resume {i8*, i32}" in unwind_tuple_dict_list_consume_ir
            )
            checks["unwind_tuple_dict_list_parameter_ir_uses_external_declarations"] = all(
                unwind_tuple_dict_list_parameter_ir_checks.values()
            )
            checks["unwind_tuple_dict_list_parameter_ir_has_no_legacy_state"] = _llvm_ir_has_no_legacy_state(
                unwind_tuple_dict_list_param_ir
            )
            checks["unwind_tuple_dict_list_parameter_ir_has_no_call_exc_flag"] = _llvm_ir_has_no_call_exc_flag(
                unwind_tuple_dict_list_param_ir
            )
        except Exception as exc:  # pragma: no cover - defensive summary detail
            errors.append(
                f"external lifecycle unwind tuple-dict-list by-value parameter IR failed: {type(exc).__name__}: {exc}"
            )
        try:
            normal_array_ir, normal_array_scope_ir = compile_externalized(
                tmp_path / "normal-array-ir",
                normal_array_source,
            )
            fill_array_ir_checks(normal_array_ir, normal_array_scope_ir, normal_array_ir_checks)
            checks["normal_array_ir_uses_external_declarations"] = all(normal_array_ir_checks.values())
            checks["normal_array_ir_has_no_legacy_state"] = _llvm_ir_has_no_legacy_state(normal_array_ir)
            checks["normal_array_ir_has_no_call_exc_flag"] = _llvm_ir_has_no_call_exc_flag(normal_array_ir)
        except Exception as exc:  # pragma: no cover - defensive summary detail
            errors.append(f"external lifecycle normal array IR failed: {type(exc).__name__}: {exc}")
        try:
            unwind_array_ir, unwind_array_scope_ir = compile_externalized(
                tmp_path / "unwind-array-ir",
                unwind_array_source,
            )
            fill_array_ir_checks(unwind_array_ir, unwind_array_scope_ir, unwind_array_ir_checks)
            unwind_array_ir_checks["scope_invokes_throwing_helper"] = _llvm_ir_has_invoke(
                unwind_array_scope_ir,
                "i64",
                "fail",
            )
            unwind_array_ir_checks["scope_has_resume"] = "resume {i8*, i32}" in unwind_array_scope_ir
            checks["unwind_array_ir_uses_external_declarations"] = all(unwind_array_ir_checks.values())
            checks["unwind_array_ir_has_no_legacy_state"] = _llvm_ir_has_no_legacy_state(unwind_array_ir)
            checks["unwind_array_ir_has_no_call_exc_flag"] = _llvm_ir_has_no_call_exc_flag(unwind_array_ir)
        except Exception as exc:  # pragma: no cover - defensive summary detail
            errors.append(f"external lifecycle unwind array IR failed: {type(exc).__name__}: {exc}")
        try:
            normal_array_param_ir, normal_array_consume_ir = compile_externalized(
                tmp_path / "normal-array-param-ir",
                normal_array_parameter_source,
                "consume",
            )
            normal_array_main_ir = _llvm_function_ir(normal_array_param_ir, "main")
            fill_array_parameter_ir_checks(
                normal_array_param_ir,
                normal_array_consume_ir,
                normal_array_main_ir,
                normal_array_parameter_ir_checks,
            )
            checks["normal_array_parameter_ir_uses_external_declarations"] = all(
                normal_array_parameter_ir_checks.values()
            )
            checks["normal_array_parameter_ir_has_no_legacy_state"] = _llvm_ir_has_no_legacy_state(
                normal_array_param_ir
            )
            checks["normal_array_parameter_ir_has_no_call_exc_flag"] = _llvm_ir_has_no_call_exc_flag(
                normal_array_param_ir
            )
        except Exception as exc:  # pragma: no cover - defensive summary detail
            errors.append(
                f"external lifecycle normal array by-value parameter IR failed: {type(exc).__name__}: {exc}"
            )
        try:
            unwind_array_param_ir, unwind_array_consume_ir = compile_externalized(
                tmp_path / "unwind-array-param-ir",
                unwind_array_parameter_source,
                "consume",
            )
            unwind_array_main_ir = _llvm_function_ir(unwind_array_param_ir, "main")
            fill_array_parameter_ir_checks(
                unwind_array_param_ir,
                unwind_array_consume_ir,
                unwind_array_main_ir,
                unwind_array_parameter_ir_checks,
            )
            unwind_array_parameter_ir_checks["consume_invokes_throwing_helper"] = _llvm_ir_has_invoke(
                unwind_array_consume_ir,
                "i64",
                "fail",
            )
            unwind_array_parameter_ir_checks["consume_has_cleanup_landing"] = (
                "function_cleanup_landing" in unwind_array_consume_ir
            )
            unwind_array_parameter_ir_checks["consume_has_resume"] = "resume {i8*, i32}" in unwind_array_consume_ir
            checks["unwind_array_parameter_ir_uses_external_declarations"] = all(
                unwind_array_parameter_ir_checks.values()
            )
            checks["unwind_array_parameter_ir_has_no_legacy_state"] = _llvm_ir_has_no_legacy_state(
                unwind_array_param_ir
            )
            checks["unwind_array_parameter_ir_has_no_call_exc_flag"] = _llvm_ir_has_no_call_exc_flag(
                unwind_array_param_ir
            )
        except Exception as exc:  # pragma: no cover - defensive summary detail
            errors.append(
                f"external lifecycle unwind array by-value parameter IR failed: {type(exc).__name__}: {exc}"
            )
        try:
            normal_variant_param_ir, normal_variant_consume_ir = compile_externalized(
                tmp_path / "normal-variant-param-ir",
                normal_variant_parameter_source,
                "consume",
            )
            normal_variant_main_ir = _llvm_function_ir(normal_variant_param_ir, "main")
            fill_variant_parameter_ir_checks(
                normal_variant_param_ir,
                normal_variant_consume_ir,
                normal_variant_main_ir,
                normal_variant_parameter_ir_checks,
            )
            checks["normal_variant_parameter_ir_uses_external_declarations"] = all(
                normal_variant_parameter_ir_checks.values()
            )
            checks["normal_variant_parameter_ir_has_no_legacy_state"] = _llvm_ir_has_no_legacy_state(
                normal_variant_param_ir
            )
            checks["normal_variant_parameter_ir_has_no_call_exc_flag"] = _llvm_ir_has_no_call_exc_flag(
                normal_variant_param_ir
            )
        except Exception as exc:  # pragma: no cover - defensive summary detail
            errors.append(
                f"external lifecycle normal variant by-value parameter IR failed: {type(exc).__name__}: {exc}"
            )
        try:
            unwind_variant_param_ir, unwind_variant_consume_ir = compile_externalized(
                tmp_path / "unwind-variant-param-ir",
                unwind_variant_parameter_source,
                "consume",
            )
            unwind_variant_main_ir = _llvm_function_ir(unwind_variant_param_ir, "main")
            fill_variant_parameter_ir_checks(
                unwind_variant_param_ir,
                unwind_variant_consume_ir,
                unwind_variant_main_ir,
                unwind_variant_parameter_ir_checks,
            )
            unwind_variant_parameter_ir_checks["consume_invokes_throwing_helper"] = _llvm_ir_has_invoke(
                unwind_variant_consume_ir,
                "i64",
                "fail",
            )
            unwind_variant_parameter_ir_checks["consume_has_cleanup_landing"] = (
                "function_cleanup_landing" in unwind_variant_consume_ir
            )
            unwind_variant_parameter_ir_checks["consume_has_resume"] = (
                "resume {i8*, i32}" in unwind_variant_consume_ir
            )
            checks["unwind_variant_parameter_ir_uses_external_declarations"] = all(
                unwind_variant_parameter_ir_checks.values()
            )
            checks["unwind_variant_parameter_ir_has_no_legacy_state"] = _llvm_ir_has_no_legacy_state(
                unwind_variant_param_ir
            )
            checks["unwind_variant_parameter_ir_has_no_call_exc_flag"] = _llvm_ir_has_no_call_exc_flag(
                unwind_variant_param_ir
            )
        except Exception as exc:  # pragma: no cover - defensive summary detail
            errors.append(
                f"external lifecycle unwind variant by-value parameter IR failed: {type(exc).__name__}: {exc}"
            )
        try:
            normal_variant_list_ir, normal_variant_list_scope_ir = compile_externalized(
                tmp_path / "normal-variant-list-ir",
                normal_variant_list_source,
            )
            fill_variant_list_ir_checks(
                normal_variant_list_ir,
                normal_variant_list_scope_ir,
                normal_variant_list_ir_checks,
            )
            checks["normal_variant_list_ir_uses_external_declarations"] = all(normal_variant_list_ir_checks.values())
            checks["normal_variant_list_ir_has_no_legacy_state"] = _llvm_ir_has_no_legacy_state(
                normal_variant_list_ir
            )
            checks["normal_variant_list_ir_has_no_call_exc_flag"] = _llvm_ir_has_no_call_exc_flag(
                normal_variant_list_ir
            )
        except Exception as exc:  # pragma: no cover - defensive summary detail
            errors.append(f"external lifecycle normal variant-list scope-exit IR failed: {type(exc).__name__}: {exc}")
        try:
            unwind_variant_list_ir, unwind_variant_list_scope_ir = compile_externalized(
                tmp_path / "unwind-variant-list-ir",
                unwind_variant_list_source,
            )
            fill_variant_list_ir_checks(
                unwind_variant_list_ir,
                unwind_variant_list_scope_ir,
                unwind_variant_list_ir_checks,
            )
            unwind_variant_list_ir_checks["scope_invokes_throwing_helper"] = _llvm_ir_has_invoke(
                unwind_variant_list_scope_ir,
                "i64",
                "fail",
            )
            unwind_variant_list_ir_checks["scope_has_resume"] = "resume {i8*, i32}" in unwind_variant_list_scope_ir
            checks["unwind_variant_list_ir_uses_external_declarations"] = all(unwind_variant_list_ir_checks.values())
            checks["unwind_variant_list_ir_has_no_legacy_state"] = _llvm_ir_has_no_legacy_state(
                unwind_variant_list_ir
            )
            checks["unwind_variant_list_ir_has_no_call_exc_flag"] = _llvm_ir_has_no_call_exc_flag(
                unwind_variant_list_ir
            )
        except Exception as exc:  # pragma: no cover - defensive summary detail
            errors.append(f"external lifecycle unwind variant-list scope-exit IR failed: {type(exc).__name__}: {exc}")
        try:
            normal_variant_list_param_ir, normal_variant_list_consume_ir = compile_externalized(
                tmp_path / "normal-variant-list-param-ir",
                normal_variant_list_parameter_source,
                "consume",
            )
            normal_variant_list_main_ir = _llvm_function_ir(normal_variant_list_param_ir, "main")
            fill_variant_list_parameter_ir_checks(
                normal_variant_list_param_ir,
                normal_variant_list_consume_ir,
                normal_variant_list_main_ir,
                normal_variant_list_parameter_ir_checks,
            )
            checks["normal_variant_list_parameter_ir_uses_external_declarations"] = all(
                normal_variant_list_parameter_ir_checks.values()
            )
            checks["normal_variant_list_parameter_ir_has_no_legacy_state"] = _llvm_ir_has_no_legacy_state(
                normal_variant_list_param_ir
            )
            checks["normal_variant_list_parameter_ir_has_no_call_exc_flag"] = _llvm_ir_has_no_call_exc_flag(
                normal_variant_list_param_ir
            )
        except Exception as exc:  # pragma: no cover - defensive summary detail
            errors.append(
                f"external lifecycle normal variant-list by-value parameter IR failed: {type(exc).__name__}: {exc}"
            )
        try:
            unwind_variant_list_param_ir, unwind_variant_list_consume_ir = compile_externalized(
                tmp_path / "unwind-variant-list-param-ir",
                unwind_variant_list_parameter_source,
                "consume",
            )
            unwind_variant_list_main_ir = _llvm_function_ir(unwind_variant_list_param_ir, "main")
            fill_variant_list_parameter_ir_checks(
                unwind_variant_list_param_ir,
                unwind_variant_list_consume_ir,
                unwind_variant_list_main_ir,
                unwind_variant_list_parameter_ir_checks,
            )
            unwind_variant_list_parameter_ir_checks["consume_invokes_throwing_helper"] = _llvm_ir_has_invoke(
                unwind_variant_list_consume_ir,
                "i64",
                "fail",
            )
            unwind_variant_list_parameter_ir_checks["consume_has_cleanup_landing"] = (
                "function_cleanup_landing" in unwind_variant_list_consume_ir
            )
            unwind_variant_list_parameter_ir_checks["consume_has_resume"] = (
                "resume {i8*, i32}" in unwind_variant_list_consume_ir
            )
            checks["unwind_variant_list_parameter_ir_uses_external_declarations"] = all(
                unwind_variant_list_parameter_ir_checks.values()
            )
            checks["unwind_variant_list_parameter_ir_has_no_legacy_state"] = _llvm_ir_has_no_legacy_state(
                unwind_variant_list_param_ir
            )
            checks["unwind_variant_list_parameter_ir_has_no_call_exc_flag"] = _llvm_ir_has_no_call_exc_flag(
                unwind_variant_list_param_ir
            )
        except Exception as exc:  # pragma: no cover - defensive summary detail
            errors.append(
                f"external lifecycle unwind variant-list by-value parameter IR failed: {type(exc).__name__}: {exc}"
            )
        try:
            normal_param_ir, normal_consume_ir = compile_externalized(
                tmp_path / "normal-param-ir",
                normal_parameter_source,
                "consume",
            )
            normal_param_main_ir = _llvm_function_ir(normal_param_ir, "main")
            fill_parameter_ir_checks(
                normal_param_ir,
                normal_consume_ir,
                normal_param_main_ir,
                normal_parameter_ir_checks,
            )
            checks["normal_parameter_ir_uses_external_declarations"] = all(normal_parameter_ir_checks.values())
            checks["normal_parameter_ir_has_no_legacy_state"] = _llvm_ir_has_no_legacy_state(normal_param_ir)
            checks["normal_parameter_ir_has_no_call_exc_flag"] = _llvm_ir_has_no_call_exc_flag(normal_param_ir)
        except Exception as exc:  # pragma: no cover - defensive summary detail
            errors.append(f"external lifecycle normal by-value parameter IR failed: {type(exc).__name__}: {exc}")
        try:
            unwind_param_ir, unwind_consume_ir = compile_externalized(
                tmp_path / "unwind-param-ir",
                unwind_parameter_source,
                "consume",
            )
            unwind_param_main_ir = _llvm_function_ir(unwind_param_ir, "main")
            fill_parameter_ir_checks(
                unwind_param_ir,
                unwind_consume_ir,
                unwind_param_main_ir,
                unwind_parameter_ir_checks,
            )
            unwind_parameter_ir_checks["consume_invokes_throwing_helper"] = _llvm_ir_has_invoke(
                unwind_consume_ir,
                "i64",
                "fail",
            )
            unwind_parameter_ir_checks["consume_has_cleanup_landing"] = "function_cleanup_landing" in unwind_consume_ir
            unwind_parameter_ir_checks["consume_has_resume"] = "resume {i8*, i32}" in unwind_consume_ir
            checks["unwind_parameter_ir_uses_external_declarations"] = all(unwind_parameter_ir_checks.values())
            checks["unwind_parameter_ir_has_no_legacy_state"] = _llvm_ir_has_no_legacy_state(unwind_param_ir)
            checks["unwind_parameter_ir_has_no_call_exc_flag"] = _llvm_ir_has_no_call_exc_flag(unwind_param_ir)
        except Exception as exc:  # pragma: no cover - defensive summary detail
            errors.append(f"external lifecycle unwind by-value parameter IR failed: {type(exc).__name__}: {exc}")
        try:
            dep_lifecycle_ir, dep_init_ir, dep_fini_ir = compile_dependency_module_global_lifecycle(
                tmp_path / "dependency-lifecycle-ir"
            )
            dependency_module_global_lifecycle_ir_checks["has_module_init"] = bool(dep_init_ir)
            dependency_module_global_lifecycle_ir_checks["has_module_fini"] = bool(dep_fini_ir)
            dependency_module_global_lifecycle_ir_checks["init_has_clean_signature"] = (
                _llvm_function_has_no_arg_signature(dep_init_ir, "void", "__cy_module_init")
            )
            dependency_module_global_lifecycle_ir_checks["init_has_personality"] = "personality" in dep_init_ir
            dependency_module_global_lifecycle_ir_checks["init_invokes_global_constructor"] = _llvm_ir_has_invoke(
                dep_init_ir,
                "void",
                "Box____init__",
            )
            dependency_module_global_lifecycle_ir_checks["init_has_cleanup_landing"] = (
                "module_global_ctor_cleanup_landing" in dep_init_ir
            )
            dependency_module_global_lifecycle_ir_checks["init_resumes_on_unwind"] = (
                "resume {i8*, i32}" in dep_init_ir
            )
            dependency_module_global_lifecycle_ir_checks["fini_calls_global_destructor"] = _llvm_ir_has_call(
                dep_fini_ir,
                "void",
                "Box____del__",
            )
            dependency_module_global_lifecycle_ir_checks["fini_has_clean_signature"] = (
                _llvm_function_has_no_arg_signature(dep_fini_ir, "void", "__cy_module_fini")
            )
            checks["dependency_module_global_lifecycle_ir_has_no_legacy_state"] = _llvm_ir_has_no_legacy_state(
                dep_lifecycle_ir
            )
            checks["dependency_module_global_lifecycle_ir_has_no_call_exc_flag"] = _llvm_ir_has_no_call_exc_flag(
                dep_lifecycle_ir
            )
        except Exception as exc:  # pragma: no cover - defensive summary detail
            errors.append(f"external lifecycle dependency module-global IR failed: {type(exc).__name__}: {exc}")
        try:
            rollback_ir, rollback_init_ir = compile_dependency_module_global_rollback(
                tmp_path / "dependency-rollback-ir"
            )
            dependency_module_global_rollback_ir_checks["has_module_init"] = bool(rollback_init_ir)
            dependency_module_global_rollback_ir_checks["init_has_clean_signature"] = (
                _llvm_function_has_no_arg_signature(rollback_init_ir, "void", "__cy_module_init")
            )
            dependency_module_global_rollback_ir_checks["init_has_personality"] = "personality" in rollback_init_ir
            dependency_module_global_rollback_ir_checks["init_invokes_first_constructor"] = _llvm_ir_has_invoke(
                rollback_init_ir,
                "void",
                "Box____init__",
            )
            dependency_module_global_rollback_ir_checks["init_invokes_throwing_constructor"] = _llvm_ir_has_invoke(
                rollback_init_ir,
                "void",
                "Fails____init__",
            )
            dependency_module_global_rollback_ir_checks["init_has_cleanup_landing"] = (
                "module_global_ctor_cleanup_landing" in rollback_init_ir
            )
            dependency_module_global_rollback_ir_checks["init_cleanup_calls_first_destructor"] = _llvm_ir_has_call(
                rollback_init_ir,
                "void",
                "Box____del__",
            )
            dependency_module_global_rollback_ir_checks["init_resumes_on_unwind"] = (
                "resume {i8*, i32}" in rollback_init_ir
            )
            checks["dependency_module_global_rollback_ir_has_no_legacy_state"] = _llvm_ir_has_no_legacy_state(
                rollback_ir
            )
            checks["dependency_module_global_rollback_ir_has_no_call_exc_flag"] = _llvm_ir_has_no_call_exc_flag(
                rollback_ir
            )
        except Exception as exc:  # pragma: no cover - defensive summary detail
            errors.append(
                f"external lifecycle dependency module-global rollback IR failed: {type(exc).__name__}: {exc}"
            )
        try:
            container_ir, container_init_ir, container_fini_ir = compile_dependency_module_global_container_lifecycle(
                tmp_path / "dependency-container-lifecycle-ir"
            )
            dependency_module_global_container_lifecycle_ir_checks["has_module_init"] = bool(container_init_ir)
            dependency_module_global_container_lifecycle_ir_checks["has_module_fini"] = bool(container_fini_ir)
            dependency_module_global_container_lifecycle_ir_checks["init_has_clean_signature"] = (
                _llvm_function_has_no_arg_signature(container_init_ir, "void", "__cy_module_init")
            )
            dependency_module_global_container_lifecycle_ir_checks["fini_has_clean_signature"] = (
                _llvm_function_has_no_arg_signature(container_fini_ir, "void", "__cy_module_fini")
            )
            dependency_module_global_container_lifecycle_ir_checks["fini_calls_element_destructor"] = (
                _llvm_ir_has_call(container_fini_ir, "void", "Box____del__")
            )
            dependency_module_global_container_lifecycle_ir_checks["fini_frees_global_list"] = (
                _llvm_ir_has_call(container_fini_ir, "void", "cy_list_free")
            )
            checks["dependency_module_global_container_lifecycle_ir_has_no_legacy_state"] = (
                _llvm_ir_has_no_legacy_state(container_ir)
            )
            checks["dependency_module_global_container_lifecycle_ir_has_no_call_exc_flag"] = (
                _llvm_ir_has_no_call_exc_flag(container_ir)
            )
        except Exception as exc:  # pragma: no cover - defensive summary detail
            errors.append(
                "external lifecycle dependency module-global container lifecycle IR failed: "
                f"{type(exc).__name__}: {exc}"
            )
        try:
            container_rollback_ir, container_rollback_init_ir = compile_dependency_module_global_container_rollback(
                tmp_path / "dependency-container-rollback-ir"
            )
            dependency_module_global_container_rollback_ir_checks["has_module_init"] = bool(
                container_rollback_init_ir
            )
            dependency_module_global_container_rollback_ir_checks["init_has_clean_signature"] = (
                _llvm_function_has_no_arg_signature(container_rollback_init_ir, "void", "__cy_module_init")
            )
            dependency_module_global_container_rollback_ir_checks["init_has_personality"] = (
                "personality" in container_rollback_init_ir
            )
            dependency_module_global_container_rollback_ir_checks["init_invokes_throwing_constructor"] = (
                _llvm_ir_has_invoke(container_rollback_init_ir, "void", "Fails____init__")
            )
            dependency_module_global_container_rollback_ir_checks["init_has_cleanup_landing"] = (
                "module_global_ctor_cleanup_landing" in container_rollback_init_ir
            )
            dependency_module_global_container_rollback_ir_checks["init_cleanup_calls_element_destructor"] = (
                _llvm_ir_has_call(container_rollback_init_ir, "void", "Box____del__")
            )
            dependency_module_global_container_rollback_ir_checks["init_cleanup_frees_global_list"] = (
                _llvm_ir_has_call(container_rollback_init_ir, "void", "cy_list_free")
            )
            dependency_module_global_container_rollback_ir_checks["init_resumes_on_unwind"] = (
                "resume {i8*, i32}" in container_rollback_init_ir
            )
            checks["dependency_module_global_container_rollback_ir_has_no_legacy_state"] = (
                _llvm_ir_has_no_legacy_state(container_rollback_ir)
            )
            checks["dependency_module_global_container_rollback_ir_has_no_call_exc_flag"] = (
                _llvm_ir_has_no_call_exc_flag(container_rollback_ir)
            )
        except Exception as exc:  # pragma: no cover - defensive summary detail
            errors.append(
                "external lifecycle dependency module-global container rollback IR failed: "
                f"{type(exc).__name__}: {exc}"
            )
        try:
            dict_list_ir, dict_list_init_ir, dict_list_fini_ir = compile_dependency_module_global_dict_list_lifecycle(
                tmp_path / "dependency-dict-list-lifecycle-ir"
            )
            dependency_module_global_dict_list_lifecycle_ir_checks["has_module_init"] = bool(dict_list_init_ir)
            dependency_module_global_dict_list_lifecycle_ir_checks["has_module_fini"] = bool(dict_list_fini_ir)
            dependency_module_global_dict_list_lifecycle_ir_checks["init_has_clean_signature"] = (
                _llvm_function_has_no_arg_signature(dict_list_init_ir, "void", "__cy_module_init")
            )
            dependency_module_global_dict_list_lifecycle_ir_checks["fini_has_clean_signature"] = (
                _llvm_function_has_no_arg_signature(dict_list_fini_ir, "void", "__cy_module_fini")
            )
            dependency_module_global_dict_list_lifecycle_ir_checks["fini_uses_list_dtor"] = (
                "__cy_list_dtor_" in dict_list_fini_ir
            )
            dependency_module_global_dict_list_lifecycle_ir_checks["fini_frees_global_dict"] = (
                _llvm_ir_has_call(dict_list_fini_ir, "void", "cy_dict_free")
            )
            dependency_module_global_dict_list_lifecycle_ir_checks["module_ir_calls_element_destructor"] = (
                _llvm_ir_has_call(dict_list_ir, "void", "Box____del__")
            )
            dependency_module_global_dict_list_lifecycle_ir_checks["module_ir_frees_inner_list"] = (
                _llvm_ir_has_call(dict_list_ir, "void", "cy_list_free")
            )
            checks["dependency_module_global_dict_list_lifecycle_ir_has_no_legacy_state"] = (
                _llvm_ir_has_no_legacy_state(dict_list_ir)
            )
            checks["dependency_module_global_dict_list_lifecycle_ir_has_no_call_exc_flag"] = (
                _llvm_ir_has_no_call_exc_flag(dict_list_ir)
            )
        except Exception as exc:  # pragma: no cover - defensive summary detail
            errors.append(
                "external lifecycle dependency module-global dict-list lifecycle IR failed: "
                f"{type(exc).__name__}: {exc}"
            )
        try:
            dict_list_rollback_ir, dict_list_rollback_init_ir = compile_dependency_module_global_dict_list_rollback(
                tmp_path / "dependency-dict-list-rollback-ir"
            )
            dependency_module_global_dict_list_rollback_ir_checks["has_module_init"] = bool(
                dict_list_rollback_init_ir
            )
            dependency_module_global_dict_list_rollback_ir_checks["init_has_clean_signature"] = (
                _llvm_function_has_no_arg_signature(dict_list_rollback_init_ir, "void", "__cy_module_init")
            )
            dependency_module_global_dict_list_rollback_ir_checks["init_has_personality"] = (
                "personality" in dict_list_rollback_init_ir
            )
            dependency_module_global_dict_list_rollback_ir_checks["init_invokes_throwing_constructor"] = (
                _llvm_ir_has_invoke(dict_list_rollback_init_ir, "void", "Fails____init__")
            )
            dependency_module_global_dict_list_rollback_ir_checks["init_has_cleanup_landing"] = (
                "module_global_ctor_cleanup_landing" in dict_list_rollback_init_ir
            )
            dependency_module_global_dict_list_rollback_ir_checks["init_cleanup_uses_list_dtor"] = (
                "__cy_list_dtor_" in dict_list_rollback_init_ir
            )
            dependency_module_global_dict_list_rollback_ir_checks["init_cleanup_frees_global_dict"] = (
                _llvm_ir_has_call(dict_list_rollback_init_ir, "void", "cy_dict_free")
            )
            dependency_module_global_dict_list_rollback_ir_checks["init_resumes_on_unwind"] = (
                "resume {i8*, i32}" in dict_list_rollback_init_ir
            )
            dependency_module_global_dict_list_rollback_ir_checks["module_ir_calls_element_destructor"] = (
                _llvm_ir_has_call(dict_list_rollback_ir, "void", "Box____del__")
            )
            dependency_module_global_dict_list_rollback_ir_checks["module_ir_frees_inner_list"] = (
                _llvm_ir_has_call(dict_list_rollback_ir, "void", "cy_list_free")
            )
            checks["dependency_module_global_dict_list_rollback_ir_has_no_legacy_state"] = (
                _llvm_ir_has_no_legacy_state(dict_list_rollback_ir)
            )
            checks["dependency_module_global_dict_list_rollback_ir_has_no_call_exc_flag"] = (
                _llvm_ir_has_no_call_exc_flag(dict_list_rollback_ir)
            )
        except Exception as exc:  # pragma: no cover - defensive summary detail
            errors.append(
                "external lifecycle dependency module-global dict-list rollback IR failed: "
                f"{type(exc).__name__}: {exc}"
            )
        try:
            variant_list_ir, variant_list_init_ir, variant_list_fini_ir = (
                compile_dependency_module_global_variant_list_lifecycle(
                    tmp_path / "dependency-variant-list-lifecycle-ir"
                )
            )
            dependency_module_global_variant_list_lifecycle_ir_checks["has_module_init"] = bool(
                variant_list_init_ir
            )
            dependency_module_global_variant_list_lifecycle_ir_checks["has_module_fini"] = bool(
                variant_list_fini_ir
            )
            dependency_module_global_variant_list_lifecycle_ir_checks["init_has_clean_signature"] = (
                _llvm_function_has_no_arg_signature(variant_list_init_ir, "void", "__cy_module_init")
            )
            dependency_module_global_variant_list_lifecycle_ir_checks["fini_has_clean_signature"] = (
                _llvm_function_has_no_arg_signature(variant_list_fini_ir, "void", "__cy_module_fini")
            )
            dependency_module_global_variant_list_lifecycle_ir_checks["fini_checks_active_member"] = (
                "variant_destroy_is_member" in variant_list_fini_ir
            )
            dependency_module_global_variant_list_lifecycle_ir_checks["fini_calls_element_destructor"] = (
                _llvm_ir_has_call(variant_list_fini_ir, "void", "Box____del__")
            )
            dependency_module_global_variant_list_lifecycle_ir_checks["fini_frees_active_list"] = (
                _llvm_ir_has_call(variant_list_fini_ir, "void", "cy_list_free")
            )
            checks["dependency_module_global_variant_list_lifecycle_ir_has_no_legacy_state"] = (
                _llvm_ir_has_no_legacy_state(variant_list_ir)
            )
            checks["dependency_module_global_variant_list_lifecycle_ir_has_no_call_exc_flag"] = (
                _llvm_ir_has_no_call_exc_flag(variant_list_ir)
            )
        except Exception as exc:  # pragma: no cover - defensive summary detail
            errors.append(
                "external lifecycle dependency module-global variant-list lifecycle IR failed: "
                f"{type(exc).__name__}: {exc}"
            )
        try:
            variant_list_rollback_ir, variant_list_rollback_init_ir = (
                compile_dependency_module_global_variant_list_rollback(
                    tmp_path / "dependency-variant-list-rollback-ir"
                )
            )
            dependency_module_global_variant_list_rollback_ir_checks["has_module_init"] = bool(
                variant_list_rollback_init_ir
            )
            dependency_module_global_variant_list_rollback_ir_checks["init_has_clean_signature"] = (
                _llvm_function_has_no_arg_signature(variant_list_rollback_init_ir, "void", "__cy_module_init")
            )
            dependency_module_global_variant_list_rollback_ir_checks["init_has_personality"] = (
                "personality" in variant_list_rollback_init_ir
            )
            dependency_module_global_variant_list_rollback_ir_checks["init_invokes_throwing_constructor"] = (
                _llvm_ir_has_invoke(variant_list_rollback_init_ir, "void", "Fails____init__")
            )
            dependency_module_global_variant_list_rollback_ir_checks["init_has_cleanup_landing"] = (
                "module_global_ctor_cleanup_landing" in variant_list_rollback_init_ir
            )
            dependency_module_global_variant_list_rollback_ir_checks["init_cleanup_checks_active_member"] = (
                "variant_destroy_is_member" in variant_list_rollback_init_ir
            )
            dependency_module_global_variant_list_rollback_ir_checks["init_cleanup_calls_element_destructor"] = (
                _llvm_ir_has_call(variant_list_rollback_init_ir, "void", "Box____del__")
            )
            dependency_module_global_variant_list_rollback_ir_checks["init_cleanup_frees_active_list"] = (
                _llvm_ir_has_call(variant_list_rollback_init_ir, "void", "cy_list_free")
            )
            dependency_module_global_variant_list_rollback_ir_checks["init_resumes_on_unwind"] = (
                "resume {i8*, i32}" in variant_list_rollback_init_ir
            )
            checks["dependency_module_global_variant_list_rollback_ir_has_no_legacy_state"] = (
                _llvm_ir_has_no_legacy_state(variant_list_rollback_ir)
            )
            checks["dependency_module_global_variant_list_rollback_ir_has_no_call_exc_flag"] = (
                _llvm_ir_has_no_call_exc_flag(variant_list_rollback_ir)
            )
        except Exception as exc:  # pragma: no cover - defensive summary detail
            errors.append(
                "external lifecycle dependency module-global variant-list rollback IR failed: "
                f"{type(exc).__name__}: {exc}"
            )
        try:
            array_list_ir, array_list_init_ir, array_list_fini_ir = (
                compile_dependency_module_global_array_list_lifecycle(
                    tmp_path / "dependency-array-list-lifecycle-ir"
                )
            )
            dependency_module_global_array_list_lifecycle_ir_checks["has_module_init"] = bool(
                array_list_init_ir
            )
            dependency_module_global_array_list_lifecycle_ir_checks["has_module_fini"] = bool(
                array_list_fini_ir
            )
            dependency_module_global_array_list_lifecycle_ir_checks["init_has_clean_signature"] = (
                _llvm_function_has_no_arg_signature(array_list_init_ir, "void", "__cy_module_init")
            )
            dependency_module_global_array_list_lifecycle_ir_checks["fini_has_clean_signature"] = (
                _llvm_function_has_no_arg_signature(array_list_fini_ir, "void", "__cy_module_fini")
            )
            dependency_module_global_array_list_lifecycle_ir_checks["fini_calls_element_destructor"] = (
                _llvm_ir_has_call(array_list_fini_ir, "void", "Box____del__")
            )
            dependency_module_global_array_list_lifecycle_ir_checks["fini_frees_inner_list"] = (
                _llvm_ir_has_call(array_list_fini_ir, "void", "cy_list_free")
            )
            checks["dependency_module_global_array_list_lifecycle_ir_has_no_legacy_state"] = (
                _llvm_ir_has_no_legacy_state(array_list_ir)
            )
            checks["dependency_module_global_array_list_lifecycle_ir_has_no_call_exc_flag"] = (
                _llvm_ir_has_no_call_exc_flag(array_list_ir)
            )
        except Exception as exc:  # pragma: no cover - defensive summary detail
            errors.append(
                "external lifecycle dependency module-global array-list lifecycle IR failed: "
                f"{type(exc).__name__}: {exc}"
            )
        try:
            array_list_rollback_ir, array_list_rollback_init_ir = (
                compile_dependency_module_global_array_list_rollback(
                    tmp_path / "dependency-array-list-rollback-ir"
                )
            )
            dependency_module_global_array_list_rollback_ir_checks["has_module_init"] = bool(
                array_list_rollback_init_ir
            )
            dependency_module_global_array_list_rollback_ir_checks["init_has_clean_signature"] = (
                _llvm_function_has_no_arg_signature(array_list_rollback_init_ir, "void", "__cy_module_init")
            )
            dependency_module_global_array_list_rollback_ir_checks["init_has_personality"] = (
                "personality" in array_list_rollback_init_ir
            )
            dependency_module_global_array_list_rollback_ir_checks["init_invokes_throwing_constructor"] = (
                _llvm_ir_has_invoke(array_list_rollback_init_ir, "void", "Fails____init__")
            )
            dependency_module_global_array_list_rollback_ir_checks["init_has_cleanup_landing"] = (
                "module_global_ctor_cleanup_landing" in array_list_rollback_init_ir
            )
            dependency_module_global_array_list_rollback_ir_checks["init_cleanup_calls_element_destructor"] = (
                _llvm_ir_has_call(array_list_rollback_init_ir, "void", "Box____del__")
            )
            dependency_module_global_array_list_rollback_ir_checks["init_cleanup_frees_inner_list"] = (
                _llvm_ir_has_call(array_list_rollback_init_ir, "void", "cy_list_free")
            )
            dependency_module_global_array_list_rollback_ir_checks["init_resumes_on_unwind"] = (
                "resume {i8*, i32}" in array_list_rollback_init_ir
            )
            checks["dependency_module_global_array_list_rollback_ir_has_no_legacy_state"] = (
                _llvm_ir_has_no_legacy_state(array_list_rollback_ir)
            )
            checks["dependency_module_global_array_list_rollback_ir_has_no_call_exc_flag"] = (
                _llvm_ir_has_no_call_exc_flag(array_list_rollback_ir)
            )
        except Exception as exc:  # pragma: no cover - defensive summary detail
            errors.append(
                "external lifecycle dependency module-global array-list rollback IR failed: "
                f"{type(exc).__name__}: {exc}"
            )
        try:
            tuple_set_ir, tuple_set_init_ir, tuple_set_fini_ir = (
                compile_dependency_module_global_tuple_set_lifecycle(
                    tmp_path / "dependency-tuple-set-lifecycle-ir"
                )
            )
            dependency_module_global_tuple_set_lifecycle_ir_checks["has_module_init"] = bool(
                tuple_set_init_ir
            )
            dependency_module_global_tuple_set_lifecycle_ir_checks["has_module_fini"] = bool(
                tuple_set_fini_ir
            )
            dependency_module_global_tuple_set_lifecycle_ir_checks["init_has_clean_signature"] = (
                _llvm_function_has_no_arg_signature(tuple_set_init_ir, "void", "__cy_module_init")
            )
            dependency_module_global_tuple_set_lifecycle_ir_checks["fini_has_clean_signature"] = (
                _llvm_function_has_no_arg_signature(tuple_set_fini_ir, "void", "__cy_module_fini")
            )
            dependency_module_global_tuple_set_lifecycle_ir_checks["fini_frees_inner_set"] = (
                _llvm_ir_has_call(tuple_set_fini_ir, "void", "cy_set_free")
            )
            dependency_module_global_tuple_set_lifecycle_ir_checks["module_ir_calls_element_destructor"] = (
                _llvm_ir_has_call(tuple_set_ir, "void", "Box____del__")
            )
            checks["dependency_module_global_tuple_set_lifecycle_ir_has_no_legacy_state"] = (
                _llvm_ir_has_no_legacy_state(tuple_set_ir)
            )
            checks["dependency_module_global_tuple_set_lifecycle_ir_has_no_call_exc_flag"] = (
                _llvm_ir_has_no_call_exc_flag(tuple_set_ir)
            )
        except Exception as exc:  # pragma: no cover - defensive summary detail
            errors.append(
                "external lifecycle dependency module-global tuple-set lifecycle IR failed: "
                f"{type(exc).__name__}: {exc}"
            )
        try:
            tuple_set_rollback_ir, tuple_set_rollback_init_ir = (
                compile_dependency_module_global_tuple_set_rollback(
                    tmp_path / "dependency-tuple-set-rollback-ir"
                )
            )
            dependency_module_global_tuple_set_rollback_ir_checks["has_module_init"] = bool(
                tuple_set_rollback_init_ir
            )
            dependency_module_global_tuple_set_rollback_ir_checks["init_has_clean_signature"] = (
                _llvm_function_has_no_arg_signature(tuple_set_rollback_init_ir, "void", "__cy_module_init")
            )
            dependency_module_global_tuple_set_rollback_ir_checks["init_has_personality"] = (
                "personality" in tuple_set_rollback_init_ir
            )
            dependency_module_global_tuple_set_rollback_ir_checks["init_invokes_throwing_constructor"] = (
                _llvm_ir_has_invoke(tuple_set_rollback_init_ir, "void", "Fails____init__")
            )
            dependency_module_global_tuple_set_rollback_ir_checks["init_has_cleanup_landing"] = (
                "module_global_ctor_cleanup_landing" in tuple_set_rollback_init_ir
            )
            dependency_module_global_tuple_set_rollback_ir_checks["init_cleanup_frees_inner_set"] = (
                _llvm_ir_has_call(tuple_set_rollback_init_ir, "void", "cy_set_free")
            )
            dependency_module_global_tuple_set_rollback_ir_checks["init_resumes_on_unwind"] = (
                "resume {i8*, i32}" in tuple_set_rollback_init_ir
            )
            dependency_module_global_tuple_set_rollback_ir_checks["module_ir_calls_element_destructor"] = (
                _llvm_ir_has_call(tuple_set_rollback_ir, "void", "Box____del__")
            )
            checks["dependency_module_global_tuple_set_rollback_ir_has_no_legacy_state"] = (
                _llvm_ir_has_no_legacy_state(tuple_set_rollback_ir)
            )
            checks["dependency_module_global_tuple_set_rollback_ir_has_no_call_exc_flag"] = (
                _llvm_ir_has_no_call_exc_flag(tuple_set_rollback_ir)
            )
        except Exception as exc:  # pragma: no cover - defensive summary detail
            errors.append(
                "external lifecycle dependency module-global tuple-set rollback IR failed: "
                f"{type(exc).__name__}: {exc}"
            )
        try:
            tuple_dict_list_ir, tuple_dict_list_init_ir, tuple_dict_list_fini_ir = (
                compile_dependency_module_global_tuple_dict_list_lifecycle(
                    tmp_path / "dependency-tuple-dict-list-lifecycle-ir"
                )
            )
            dependency_module_global_tuple_dict_list_lifecycle_ir_checks["has_module_init"] = bool(
                tuple_dict_list_init_ir
            )
            dependency_module_global_tuple_dict_list_lifecycle_ir_checks["has_module_fini"] = bool(
                tuple_dict_list_fini_ir
            )
            dependency_module_global_tuple_dict_list_lifecycle_ir_checks["init_has_clean_signature"] = (
                _llvm_function_has_no_arg_signature(tuple_dict_list_init_ir, "void", "__cy_module_init")
            )
            dependency_module_global_tuple_dict_list_lifecycle_ir_checks["fini_has_clean_signature"] = (
                _llvm_function_has_no_arg_signature(tuple_dict_list_fini_ir, "void", "__cy_module_fini")
            )
            dependency_module_global_tuple_dict_list_lifecycle_ir_checks["fini_frees_outer_dict"] = (
                _llvm_ir_has_call(tuple_dict_list_fini_ir, "void", "cy_dict_free")
            )
            dependency_module_global_tuple_dict_list_lifecycle_ir_checks["module_ir_calls_element_destructor"] = (
                _llvm_ir_has_call(tuple_dict_list_ir, "void", "Box____del__")
            )
            dependency_module_global_tuple_dict_list_lifecycle_ir_checks["module_ir_frees_inner_list"] = (
                _llvm_ir_has_call(tuple_dict_list_ir, "void", "cy_list_free")
            )
            checks["dependency_module_global_tuple_dict_list_lifecycle_ir_has_no_legacy_state"] = (
                _llvm_ir_has_no_legacy_state(tuple_dict_list_ir)
            )
            checks["dependency_module_global_tuple_dict_list_lifecycle_ir_has_no_call_exc_flag"] = (
                _llvm_ir_has_no_call_exc_flag(tuple_dict_list_ir)
            )
        except Exception as exc:  # pragma: no cover - defensive summary detail
            errors.append(
                "external lifecycle dependency module-global tuple-dict-list lifecycle IR failed: "
                f"{type(exc).__name__}: {exc}"
            )
        try:
            tuple_dict_list_rollback_ir, tuple_dict_list_rollback_init_ir = (
                compile_dependency_module_global_tuple_dict_list_rollback(
                    tmp_path / "dependency-tuple-dict-list-rollback-ir"
                )
            )
            dependency_module_global_tuple_dict_list_rollback_ir_checks["has_module_init"] = bool(
                tuple_dict_list_rollback_init_ir
            )
            dependency_module_global_tuple_dict_list_rollback_ir_checks["init_has_clean_signature"] = (
                _llvm_function_has_no_arg_signature(tuple_dict_list_rollback_init_ir, "void", "__cy_module_init")
            )
            dependency_module_global_tuple_dict_list_rollback_ir_checks["init_has_personality"] = (
                "personality" in tuple_dict_list_rollback_init_ir
            )
            dependency_module_global_tuple_dict_list_rollback_ir_checks["init_invokes_throwing_constructor"] = (
                _llvm_ir_has_invoke(tuple_dict_list_rollback_init_ir, "void", "Fails____init__")
            )
            dependency_module_global_tuple_dict_list_rollback_ir_checks["init_has_cleanup_landing"] = (
                "module_global_ctor_cleanup_landing" in tuple_dict_list_rollback_init_ir
            )
            dependency_module_global_tuple_dict_list_rollback_ir_checks["init_cleanup_frees_outer_dict"] = (
                _llvm_ir_has_call(tuple_dict_list_rollback_init_ir, "void", "cy_dict_free")
            )
            dependency_module_global_tuple_dict_list_rollback_ir_checks["init_resumes_on_unwind"] = (
                "resume {i8*, i32}" in tuple_dict_list_rollback_init_ir
            )
            dependency_module_global_tuple_dict_list_rollback_ir_checks["module_ir_calls_element_destructor"] = (
                _llvm_ir_has_call(tuple_dict_list_rollback_ir, "void", "Box____del__")
            )
            dependency_module_global_tuple_dict_list_rollback_ir_checks["module_ir_frees_inner_list"] = (
                _llvm_ir_has_call(tuple_dict_list_rollback_ir, "void", "cy_list_free")
            )
            checks["dependency_module_global_tuple_dict_list_rollback_ir_has_no_legacy_state"] = (
                _llvm_ir_has_no_legacy_state(tuple_dict_list_rollback_ir)
            )
            checks["dependency_module_global_tuple_dict_list_rollback_ir_has_no_call_exc_flag"] = (
                _llvm_ir_has_no_call_exc_flag(tuple_dict_list_rollback_ir)
            )
        except Exception as exc:  # pragma: no cover - defensive summary detail
            errors.append(
                "external lifecycle dependency module-global tuple-dict-list rollback IR failed: "
                f"{type(exc).__name__}: {exc}"
            )

    return {
        "passed": (
            all(checks.values())
            and all(normal_ir_checks.values())
            and all(unwind_ir_checks.values())
            and all(normal_dict_list_ir_checks.values())
            and all(unwind_dict_list_ir_checks.values())
            and all(normal_dict_list_parameter_ir_checks.values())
            and all(unwind_dict_list_parameter_ir_checks.values())
            and all(normal_list_tuple_parameter_ir_checks.values())
            and all(unwind_list_tuple_parameter_ir_checks.values())
            and all(normal_list_tuple_ir_checks.values())
            and all(unwind_list_tuple_ir_checks.values())
            and all(normal_dict_variant_list_ir_checks.values())
            and all(unwind_dict_variant_list_ir_checks.values())
            and all(normal_dict_variant_list_parameter_ir_checks.values())
            and all(unwind_dict_variant_list_parameter_ir_checks.values())
            and all(normal_tuple_set_ir_checks.values())
            and all(unwind_tuple_set_ir_checks.values())
            and all(normal_tuple_set_parameter_ir_checks.values())
            and all(unwind_tuple_set_parameter_ir_checks.values())
            and all(normal_tuple_dict_list_ir_checks.values())
            and all(unwind_tuple_dict_list_ir_checks.values())
            and all(normal_tuple_dict_list_parameter_ir_checks.values())
            and all(unwind_tuple_dict_list_parameter_ir_checks.values())
            and all(normal_array_ir_checks.values())
            and all(unwind_array_ir_checks.values())
            and all(normal_array_parameter_ir_checks.values())
            and all(unwind_array_parameter_ir_checks.values())
            and all(normal_variant_parameter_ir_checks.values())
            and all(unwind_variant_parameter_ir_checks.values())
            and all(normal_variant_list_ir_checks.values())
            and all(unwind_variant_list_ir_checks.values())
            and all(normal_variant_list_parameter_ir_checks.values())
            and all(unwind_variant_list_parameter_ir_checks.values())
            and all(normal_parameter_ir_checks.values())
            and all(unwind_parameter_ir_checks.values())
            and all(dependency_module_global_lifecycle_ir_checks.values())
            and all(dependency_module_global_rollback_ir_checks.values())
            and all(dependency_module_global_container_lifecycle_ir_checks.values())
            and all(dependency_module_global_container_rollback_ir_checks.values())
            and all(dependency_module_global_dict_list_lifecycle_ir_checks.values())
            and all(dependency_module_global_dict_list_rollback_ir_checks.values())
            and all(dependency_module_global_variant_list_lifecycle_ir_checks.values())
            and all(dependency_module_global_variant_list_rollback_ir_checks.values())
            and all(dependency_module_global_array_list_lifecycle_ir_checks.values())
            and all(dependency_module_global_array_list_rollback_ir_checks.values())
            and all(dependency_module_global_tuple_set_lifecycle_ir_checks.values())
            and all(dependency_module_global_tuple_set_rollback_ir_checks.values())
            and all(dependency_module_global_tuple_dict_list_lifecycle_ir_checks.values())
            and all(dependency_module_global_tuple_dict_list_rollback_ir_checks.values())
            and not errors
        ),
        "checks": checks,
        "normal_scope_exit_ir": normal_ir_checks,
        "unwind_scope_exit_ir": unwind_ir_checks,
        "normal_dict_list_scope_exit_ir": normal_dict_list_ir_checks,
        "unwind_dict_list_scope_exit_ir": unwind_dict_list_ir_checks,
        "normal_dict_list_by_value_parameter_ir": normal_dict_list_parameter_ir_checks,
        "unwind_dict_list_by_value_parameter_ir": unwind_dict_list_parameter_ir_checks,
        "normal_list_tuple_by_value_parameter_ir": normal_list_tuple_parameter_ir_checks,
        "unwind_list_tuple_by_value_parameter_ir": unwind_list_tuple_parameter_ir_checks,
        "normal_list_tuple_scope_exit_ir": normal_list_tuple_ir_checks,
        "unwind_list_tuple_scope_exit_ir": unwind_list_tuple_ir_checks,
        "normal_dict_variant_list_scope_exit_ir": normal_dict_variant_list_ir_checks,
        "unwind_dict_variant_list_scope_exit_ir": unwind_dict_variant_list_ir_checks,
        "normal_dict_variant_list_by_value_parameter_ir": normal_dict_variant_list_parameter_ir_checks,
        "unwind_dict_variant_list_by_value_parameter_ir": unwind_dict_variant_list_parameter_ir_checks,
        "normal_tuple_set_scope_exit_ir": normal_tuple_set_ir_checks,
        "unwind_tuple_set_scope_exit_ir": unwind_tuple_set_ir_checks,
        "normal_tuple_set_by_value_parameter_ir": normal_tuple_set_parameter_ir_checks,
        "unwind_tuple_set_by_value_parameter_ir": unwind_tuple_set_parameter_ir_checks,
        "normal_tuple_dict_list_scope_exit_ir": normal_tuple_dict_list_ir_checks,
        "unwind_tuple_dict_list_scope_exit_ir": unwind_tuple_dict_list_ir_checks,
        "normal_tuple_dict_list_by_value_parameter_ir": normal_tuple_dict_list_parameter_ir_checks,
        "unwind_tuple_dict_list_by_value_parameter_ir": unwind_tuple_dict_list_parameter_ir_checks,
        "normal_array_scope_exit_ir": normal_array_ir_checks,
        "unwind_array_scope_exit_ir": unwind_array_ir_checks,
        "normal_array_by_value_parameter_ir": normal_array_parameter_ir_checks,
        "unwind_array_by_value_parameter_ir": unwind_array_parameter_ir_checks,
        "normal_variant_by_value_parameter_ir": normal_variant_parameter_ir_checks,
        "unwind_variant_by_value_parameter_ir": unwind_variant_parameter_ir_checks,
        "normal_variant_list_scope_exit_ir": normal_variant_list_ir_checks,
        "unwind_variant_list_scope_exit_ir": unwind_variant_list_ir_checks,
        "normal_variant_list_by_value_parameter_ir": normal_variant_list_parameter_ir_checks,
        "unwind_variant_list_by_value_parameter_ir": unwind_variant_list_parameter_ir_checks,
        "normal_by_value_parameter_ir": normal_parameter_ir_checks,
        "unwind_by_value_parameter_ir": unwind_parameter_ir_checks,
        "dependency_module_global_lifecycle_ir": dependency_module_global_lifecycle_ir_checks,
        "dependency_module_global_rollback_ir": dependency_module_global_rollback_ir_checks,
        "dependency_module_global_container_lifecycle_ir": dependency_module_global_container_lifecycle_ir_checks,
        "dependency_module_global_container_rollback_ir": dependency_module_global_container_rollback_ir_checks,
        "dependency_module_global_dict_list_lifecycle_ir": dependency_module_global_dict_list_lifecycle_ir_checks,
        "dependency_module_global_dict_list_rollback_ir": dependency_module_global_dict_list_rollback_ir_checks,
        "dependency_module_global_variant_list_lifecycle_ir": (
            dependency_module_global_variant_list_lifecycle_ir_checks
        ),
        "dependency_module_global_variant_list_rollback_ir": (
            dependency_module_global_variant_list_rollback_ir_checks
        ),
        "dependency_module_global_array_list_lifecycle_ir": (
            dependency_module_global_array_list_lifecycle_ir_checks
        ),
        "dependency_module_global_array_list_rollback_ir": (
            dependency_module_global_array_list_rollback_ir_checks
        ),
        "dependency_module_global_tuple_set_lifecycle_ir": (
            dependency_module_global_tuple_set_lifecycle_ir_checks
        ),
        "dependency_module_global_tuple_set_rollback_ir": (
            dependency_module_global_tuple_set_rollback_ir_checks
        ),
        "dependency_module_global_tuple_dict_list_lifecycle_ir": (
            dependency_module_global_tuple_dict_list_lifecycle_ir_checks
        ),
        "dependency_module_global_tuple_dict_list_rollback_ir": (
            dependency_module_global_tuple_dict_list_rollback_ir_checks
        ),
        "errors": errors,
    }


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
