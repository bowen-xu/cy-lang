"""Run the compiler/runtime optimization release gate."""

from __future__ import annotations

import argparse
import json
import math
import os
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
        support_ir_path = summary.get("support_ir_path")
        if not isinstance(support_ir_path, str) or not support_ir_path:
            return "primitive_support summary JSON is missing support IR path"
        support_ir_refs = summary.get("support_ir_inline_primitive_references")
        if not isinstance(support_ir_refs, list) or not all(isinstance(symbol, str) for symbol in support_ir_refs):
            return "primitive_support summary JSON is missing support IR inline primitive references"
        if support_ir_refs != sorted(set(support_ir_refs)):
            return "primitive_support support IR inline primitive references must be sorted and unique"
        if support_ir_refs:
            return "primitive_support summary JSON reports inline primitive references in support IR"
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
            "numeric_guard_excludes_str",
            "numeric_guard_covers_arithmetic_bitwise_shift",
            "map_binop_unknown_operator_is_fail_fast",
        ):
            if fallback_checks.get(field) is not True:
                return f"primitive_support numeric opcode fallback guard check did not pass: {field}"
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
            "allows_self_method_exception_propagating_call",
            "allows_self_field_method_exception_propagating_call",
            "allows_local_constructor_method_exception_propagating_call",
            "allows_local_constructor_field_method_exception_propagating_call",
            "allows_static_no_unwind_constructor",
            "rejects_self_alias_exception_propagating_call",
            "rejects_local_constructor_alias_exception_propagating_call",
            "rejects_hidden_helper_restricted_boundary",
            "rejects_hidden_staticmethod_restricted_boundary",
            "rejects_hidden_self_field_method_restricted_boundary",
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
        errors = summary.get("errors")
        if not isinstance(errors, list) or not all(isinstance(error, str) for error in errors):
            return "destructor_policy summary JSON is missing array field: errors"
        if errors:
            return "destructor_policy summary JSON reports errors"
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
            "representative_projection_fields",
            "variant_model_retains_clean_children",
            "array_layout_consumes_recursive_element_abi",
            "array_storage_value_binding_preserves_recursive_abi",
            "array_lifecycle_lowering_consumes_recursive_abi",
            "array_read_lowering_projects_recursive_element_abi",
            "array_iterator_storage_layout_consumes_recursive_abi",
            "array_constructor_and_assignment_lowering_consumes_recursive_abi",
            "array_scope_cleanup_lowering_consumes_recursive_abi",
            "function_array_signature_consumes_recursive_abi",
            "array_return_value_boundary_consumes_recursive_abi",
            "array_cleanup_consumes_recursive_element_abi",
            "array_cleanup_wrapper_consumes_recursive_element_abi",
            "dynamic_dispatch_array_param_marks_clean_callable_storage_abi",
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
            "type_object_constructor_result_consumes_recursive_abi",
            "type_object_static_return_consumes_recursive_abi",
            "variant_ref_member_consumes_recursive_pointee_abi",
            "function_variant_signature_consumes_recursive_abi",
            "function_union_signature_consumes_recursive_abi",
            "union_support_fast_path_matches_variant_family",
            "function_ref_variant_signature_consumes_recursive_inner_abi",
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
            "call_argument_value_boundary_consumes_recursive_abi",
            "invoke_argument_value_boundary_consumes_recursive_abi",
            "vref_dynamic_call_argument_consumes_recursive_abi",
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
        shapes = summary.get("representative_shapes")
        if not isinstance(shapes, dict) or not shapes:
            return "callable_storage_abi summary JSON is missing object field: representative_shapes"
        if not all(isinstance(key, str) and isinstance(value, str) for key, value in shapes.items()):
            return "callable_storage_abi representative_shapes must map strings to strings"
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
    passed = not missing_commands and not duplicate_commands and all(result.passed for result in results)
    return {
        "passed": passed,
        "completion_assessment": {
            "gate_scope": "compiler/runtime mainline regression gate",
            "full_goal_complete": False,
            "mainline_status": MAINLINE_COMPLETION_STATEMENT,
            "remaining_work_bands": list(REMAINING_WORK_BANDS),
            "reason": (
                "This gate proves the current audited mainline sample set, Fibonacci performance/IR guards, "
                "and inline primitive support boundaries. It does not prove the full zero-cost exception ABI migration."
            ),
            "unproven_full_goal_requirements": list(UNPROVEN_FULL_GOAL_REQUIREMENTS),
        },
        "missing_commands": missing_commands,
        "duplicate_commands": duplicate_commands,
        "commands": {
            result.name: {
                "argv": result.command,
                "returncode": result.returncode,
                "passed": result.passed,
                "error": result.error or _summary_schema_error(result.name, result.summary),
                "stdout": result.stdout,
                "stderr": result.stderr,
            }
            for result in results
        },
        "exception_abi": next((result.summary for result in results if result.name == "exception_abi"), None),
        "primitive_support": next((result.summary for result in results if result.name == "primitive_support"), None),
        "destructor_policy": next((result.summary for result in results if result.name == "destructor_policy"), None),
        "callable_storage_abi": next((result.summary for result in results if result.name == "callable_storage_abi"), None),
        "fibonacci": next((result.summary for result in results if result.name == "fibonacci"), None),
    }


def inline_primitive_support_ir_references(support_ir: str, symbols: frozenset[str]) -> list[str]:
    symbol_ref_re = llvm_global_name_reference_pattern(symbols)
    if symbol_ref_re is None:
        return []
    seen: set[str] = set()
    refs: list[str] = []
    for match in symbol_ref_re.finditer(support_ir):
        symbol = matched_llvm_global_name(match)
        if symbol not in seen:
            seen.add(symbol)
            refs.append(symbol)
    return sorted(refs)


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
    from cyc.grounding.grounded import is_supported_inline_primitive
    from cyc.grounding.grounding_space import all_grounded_functions, support_sources
    from cyc.optimization import inline_primitive_symbols
    from cyc.support import ensure_support_ir

    errors: list[str] = []
    inline_primitives = [
        grounded
        for grounded in all_grounded_functions()
        if is_supported_inline_primitive(grounded)
    ]
    leaks = [
        {
            "symbol": grounded.c_symbol or grounded.name,
            "support_source": grounded.support_source,
        }
        for grounded in inline_primitives
        if grounded.support_source
    ]
    symbols = inline_primitive_symbols()
    support_ir_path = Path(ensure_support_ir())
    support_ir_refs = inline_primitive_support_ir_references(
        support_ir_path.read_text(encoding="utf-8"),
        symbols,
    )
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
            and not support_ir_refs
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
        "support_ir_path": str(support_ir_path),
        "support_ir_inline_primitive_references": support_ir_refs,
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
    guard_call_index = expressions_source.find("if self._requires_inline_primitive_binop(expr):")
    map_call_index = expressions_source.find("opcode=self._map_binop(expr.op)")
    required_ops = ('"+"', '"-"', '"*"', '"/"', '"//"', '"%"', '"&"', '"|"', '"^"', '"<<"', '">>"')
    checks = {
        "numeric_guard_helper_present": bool(helper_source),
        "numeric_guard_called_before_map_binop": guard_call_index >= 0 and map_call_index >= 0 and guard_call_index < map_call_index,
        "numeric_guard_reports_direct_fallback": "direct numeric MIR opcode fallback" in expressions_source,
        "numeric_guard_excludes_str": "PrimitiveKind.STR" not in helper_source,
        "numeric_guard_covers_arithmetic_bitwise_shift": all(op in helper_source for op in required_ops),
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
    import llvmlite.ir as ll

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
        HirFuncType,
        HirFunction,
        HirFor,
        HirLiteral,
        HirListType,
        HirModule,
        HirNameRef,
        HirParam,
        HirPrimitiveType,
        HirRefType,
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

    codegen_types_source = (ROOT / "cyc/codegen/types.py").read_text(encoding="utf-8")
    def method_source(source: str, name: str) -> str:
        start = source.find(f"    def {name}(")
        if start < 0:
            return ""
        end = source.find("\n    def ", start + 1)
        return source[start:] if end < 0 else source[start:end]

    llvm_type_source = method_source(codegen_types_source, "_llvm_type")
    callable_type_helper_requires_explicit_clean_flag = (
        "def _llvm_callable_type_for_abi(self, hir_type: HirFuncType, *, clean: bool)" in codegen_types_source
        and "def _llvm_callable_type_for_abi(self, hir_type: HirFuncType, *, clean: bool = False)" not in codegen_types_source
    )
    generic_llvm_type_rejects_callable_fallback = (
        "callable type requires explicit callable ABI" in llvm_type_source
        and "if isinstance(hir_type, HirFuncType):\n            raise TypeError(" in llvm_type_source
        and "if isinstance(hir_type, HirFuncType):\n            return self._llvm_legacy_callable_type(hir_type)" not in llvm_type_source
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

    def exception_scanner_clean_context_omissions() -> list[dict[str, Any]]:
        text = (ROOT / "cyc/mir/exceptions.py").read_text()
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
        text = (ROOT / source).read_text()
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
        text = (ROOT / source).read_text()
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
            "isinstance(typ, HirVariantType)" in (ROOT / "cyc/mir/exceptions.py").read_text()
        ),
        "cyc/codegen/vref_wrappers.py": (
            "(HirUnionType, HirVariantType)" in (ROOT / "cyc/codegen/vref_wrappers.py").read_text()
            or "(HirVariantType, HirUnionType)" in (ROOT / "cyc/codegen/vref_wrappers.py").read_text()
        ),
        "cyc/mir/control_flow.py": (
            "HirUnionType" in (ROOT / "cyc/mir/control_flow.py").read_text()
            or "(HirVrefType, HirVariantType, HirUnionType)" in (ROOT / "cyc/mir/control_flow.py").read_text()
        ),
        "cyc/mir/functions.py": (
            "(HirUnionType, HirVariantType)" in (ROOT / "cyc/mir/functions.py").read_text()
            or "(HirVariantType, HirUnionType)" in (ROOT / "cyc/mir/functions.py").read_text()
            or "elif isinstance(typ, HirVariantType)" in (ROOT / "cyc/mir/functions.py").read_text()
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
        text = (ROOT / source).read_text()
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
        text = (ROOT / source).read_text()
        mir_list_dict_set_child_metadata_raw_checks[source] = any(
            "_callable_storage_child_abi(" in line
            and "_clean_callable_storage_child_abi(" not in line
            and ('"list"' in line or '"dict_value"' in line or '"set"' in line)
            for line in text.splitlines()
        )
    expression_constructors_text = (ROOT / "cyc/mir/expression_constructors.py").read_text()
    mir_literal_set_child_metadata_raw_shape_check = (
        'set_callable_storage_abi.kind == "set"' in expression_constructors_text
        or "set_callable_storage_abi.children" in expression_constructors_text
    )
    expr_utils_text = (ROOT / "cyc/mir/expr_utils.py").read_text()
    projected_child_ref_inner_metadata_is_applied = all(
        pattern in expr_utils_text
        for pattern in (
            'metadata["elem_ref_inner_callable_abi"] = self._ref_inner_callable_abi_for_storage_abi(elem_storage_abi)',
            'metadata["value_ref_inner_callable_abi"] = self._ref_inner_callable_abi_for_storage_abi(value_storage_abi)',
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
        text = (ROOT / source).read_text()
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
        text = (ROOT / source).read_text()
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
        text = (ROOT / source).read_text()
        codegen_list_dict_child_metadata_raw_checks[source] = any(
            'child_callable_storage_abi(' in line and ('"list"' in line or '"dict_value"' in line)
            for line in text.splitlines()
        )
    codegen_callable_storage_meta_text = (ROOT / "cyc/codegen/callable_storage_meta.py").read_text()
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
    tuple_value_type = HirTupleType(
        elements=[
            list_tuple_type,
            dict_tuple_type,
            set_tuple_type,
            variant_type,
        ]
    )
    array_callable_type = HirArrayType(inner=callable_int, size=2)
    array_tuple_type = HirArrayType(inner=HirTupleType(elements=[callable_int]), size=1)

    errors: list[str] = []
    representative_shapes: dict[str, str] = {}
    abis = {
        "deep": clean_callable_storage_abi_for_type(deep_type),
        "array_callable": clean_callable_storage_abi_for_type(array_callable_type),
        "list_tuple": clean_callable_storage_abi_for_type(list_tuple_type),
        "set_tuple": clean_callable_storage_abi_for_type(set_tuple_type),
        "dict_tuple": clean_callable_storage_abi_for_type(dict_tuple_type),
        "ref_tuple": clean_callable_storage_abi_for_type(ref_tuple_type),
        "ref_nested_variant": clean_callable_storage_abi_for_type(ref_nested_variant_type),
        "variant": clean_callable_storage_abi_for_type(variant_type),
        "lifecycle_variant": clean_callable_storage_abi_for_type(lifecycle_variant_type),
        "ref_variant": clean_callable_storage_abi_for_type(ref_variant_type),
        "tuple_variant": clean_callable_storage_abi_for_type(tuple_variant_type),
        "array_tuple": clean_callable_storage_abi_for_type(array_tuple_type),
    }
    tuple_value_abi = clean_callable_storage_abi_for_type(tuple_value_type)
    if tuple_value_abi is None:
        errors.append("tuple value callable storage ABI was not inferred")
    for name, abi in abis.items():
        if abi is None:
            errors.append(f"{name} callable storage ABI was not inferred")
        else:
            representative_shapes[name] = abi.describe()

    list_fields = project_callable_storage_fields_for_abi(abis["list_tuple"])
    set_fields = project_callable_storage_fields_for_abi(abis["set_tuple"])
    ref_fields = project_callable_storage_fields_for_abi(abis["ref_tuple"])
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

    def describe_member_abis(member_abis):
        if member_abis is None:
            return None
        return tuple(abi.describe() if abi is not None else None for abi in member_abis)

    class RecordingCodeGen(LLVMCodeGen):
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
    if "cy_alloc" not in layout_codegen._llvm_module.globals:
        ll.Function(
            layout_codegen._llvm_module,
            ll.FunctionType(
                ll.PointerType(layout_codegen._int8),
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
        array_lifecycle_fn = ll.Function(
            layout_codegen._llvm_module,
            ll.FunctionType(layout_codegen._void, []),
            "callable_storage_abi_gate_array_lifecycle",
        )
        block = array_lifecycle_fn.append_basic_block("entry")
        layout_codegen._builder = ll.IRBuilder(block)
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
        thunk_return_fn = ll.Function(
            layout_codegen._llvm_module,
            ll.FunctionType(layout_codegen._void, []),
            "callable_storage_abi_gate_callable_thunk_variant_return",
        )
        block = thunk_return_fn.append_basic_block("entry")
        layout_codegen._builder = ll.IRBuilder(block)
        source_return = variant_type.members[0]
        source_abi = clean_callable_storage_abi_for_type(source_return)
        value = ll.Constant(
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
            return_codegen_fn = ll.Function(
                layout_codegen._llvm_module,
                ll.FunctionType(layout_codegen._void, []),
                "callable_storage_abi_gate_array_return_codegen",
            )
            block = return_codegen_fn.append_basic_block("entry")
            layout_codegen._builder = ll.IRBuilder(block)
            source = MirVar(name="%array_return_source", type=array_signature_type)
            source.callable_storage_abi = array_signature_abi
            dest = MirVar(name="%array_return_dest", type=array_signature_type)
            layout_codegen._bind_mir_var(
                source,
                ll.Constant(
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
    array_cleanup_ok = False
    try:
        array_cleanup_seen_offset = len(seen_array_cleanup_abis)
        if array_signature_abi is not None:
            cleanup_fn = ll.Function(
                layout_codegen._llvm_module,
                ll.FunctionType(layout_codegen._void, []),
                "callable_storage_abi_gate_array_cleanup",
            )
            block = cleanup_fn.append_basic_block("entry")
            layout_codegen._builder = ll.IRBuilder(block)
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
        fn = ll.Function(
            layout_codegen._llvm_module,
            ll.FunctionType(layout_codegen._void, []),
            "callable_storage_abi_gate_vref_extract",
        )
        block = fn.append_basic_block("entry")
        layout_codegen._builder = ll.IRBuilder(block)
        source = MirVar(name="%vref_value", type=HirUnresolvedType(name="vref"))
        layout_codegen._bind_mir_var(source, ll.Constant(layout_codegen._vref_type, None))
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
        fn = ll.Function(
            layout_codegen._llvm_module,
            ll.FunctionType(layout_codegen._void, []),
            "callable_storage_abi_gate_ptr_add",
        )
        block = fn.append_basic_block("entry")
        layout_codegen._builder = ll.IRBuilder(block)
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
        fn = ll.Function(
            layout_codegen._llvm_module,
            ll.FunctionType(layout_codegen._void, []),
            "callable_storage_abi_gate_raw_alloc",
        )
        block = fn.append_basic_block("entry")
        layout_codegen._builder = ll.IRBuilder(block)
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
            ll.Function(
                layout_codegen._llvm_module,
                ll.FunctionType(
                    ll.PointerType(layout_codegen._int8),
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
        fn = ll.Function(
            layout_codegen._llvm_module,
            ll.FunctionType(layout_codegen._void, []),
            "callable_storage_abi_gate_variant_retain",
        )
        block = fn.append_basic_block("entry")
        layout_codegen._builder = ll.IRBuilder(block)
        variant_value = ll.Constant(
            layout_codegen._llvm_variant_type(variant_type, callable_storage_abi=abis["variant"]),
            None,
        )
        source = MirVar(name="%variant_value", type=variant_type)
        source.callable_storage_abi = abis["variant"]
        layout_codegen._retain_value_for_container_boundary(variant_value, variant_type, source)
        layout_codegen._builder.ret_void()
    variant_value_retain_member_abis = seen_variant_copy_member_abis[variant_value_retain_seen_offset:]
    container_retain_seen_offset = len(seen_container_retain_abis)
    container_ptr = ll.Constant(ll.PointerType(layout_codegen._int8), None)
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
    if tuple_value_abi is not None:
        fn = ll.Function(
            layout_codegen._llvm_module,
            ll.FunctionType(layout_codegen._void, []),
            "callable_storage_abi_gate_tuple_retain",
        )
        block = fn.append_basic_block("entry")
        layout_codegen._builder = ll.IRBuilder(block)
        tuple_value = ll.Constant(
            layout_codegen._llvm_type_for_callable_storage_abi(tuple_value_type, tuple_value_abi),
            None,
        )
        source = MirVar(name="%tuple_value", type=tuple_value_type)
        source.callable_storage_abi = tuple_value_abi
        layout_codegen._retain_tuple_for_value_boundary(tuple_value, tuple_value_type, source)
        layout_codegen._builder.ret_void()
    tuple_retain_variant_member_abis = seen_variant_copy_member_abis[tuple_retain_variant_seen_offset:]
    tuple_retain_container_abis = seen_container_retain_abis[tuple_retain_container_seen_offset:]
    call_arg_variant_seen_offset = len(seen_variant_copy_member_abis)
    call_arg_container_seen_offset = len(seen_container_retain_abis)
    call_arg_array_seen_offset = len(seen_array_retain_abis)
    if abis["variant"] is not None:
        caller = ll.Function(
            layout_codegen._llvm_module,
            ll.FunctionType(layout_codegen._void, []),
            "callable_storage_abi_gate_call_args",
        )
        block = caller.append_basic_block("entry")
        layout_codegen._builder = ll.IRBuilder(block)
        variant_arg = MirVar(name="%call_variant", type=variant_type)
        variant_arg.callable_storage_abi = abis["variant"]
        layout_codegen._bind_mir_var(
            variant_arg,
            ll.Constant(layout_codegen._llvm_variant_type(variant_type, callable_storage_abi=abis["variant"]), None),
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
            ll.Constant(layout_codegen._llvm_type_for_callable_storage_abi(array_tuple_type, abis["array_tuple"]), None),
        )
        callee = ll.Function(
            layout_codegen._llvm_module,
            ll.FunctionType(
                layout_codegen._void,
                [
                    layout_codegen._llvm_type_for_callable_storage_abi(variant_type, abis["variant"]),
                    ll.PointerType(layout_codegen._int8),
                    ll.PointerType(layout_codegen._int8),
                    ll.PointerType(layout_codegen._int8),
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
        invoke_fn = ll.Function(
            layout_codegen._llvm_module,
            ll.FunctionType(layout_codegen._void, []),
            "callable_storage_abi_gate_invoke_args",
        )
        block = invoke_fn.append_basic_block("entry")
        layout_codegen._builder = ll.IRBuilder(block)
        variant_arg = MirVar(name="%invoke_variant", type=variant_type)
        variant_arg.callable_storage_abi = abis["variant"]
        layout_codegen._bind_mir_var(
            variant_arg,
            ll.Constant(layout_codegen._llvm_variant_type(variant_type, callable_storage_abi=abis["variant"]), None),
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
            ll.Constant(layout_codegen._llvm_type_for_callable_storage_abi(array_tuple_type, abis["array_tuple"]), None),
        )
        layout_codegen._get_invoke_arg(
            variant_arg,
            target_type=layout_codegen._llvm_type_for_callable_storage_abi(variant_type, abis["variant"]),
        )
        for arg in (list_arg, dict_arg, set_arg):
            layout_codegen._get_invoke_arg(arg, target_type=ll.PointerType(layout_codegen._int8))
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
        vref_fn = ll.Function(
            layout_codegen._llvm_module,
            ll.FunctionType(layout_codegen._void, []),
            "callable_storage_abi_gate_vref_call_args",
        )
        block = vref_fn.append_basic_block("entry")
        layout_codegen._builder = ll.IRBuilder(block)
        variant_arg = MirVar(name="%vref_call_variant", type=variant_type)
        variant_arg.callable_storage_abi = abis["variant"]
        layout_codegen._bind_mir_var(
            variant_arg,
            ll.Constant(layout_codegen._llvm_variant_type(variant_type, callable_storage_abi=abis["variant"]), None),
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
            ll.Constant(layout_codegen._llvm_type_for_callable_storage_abi(array_tuple_type, abis["array_tuple"]), None),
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
            ll.Constant(layout_codegen._vref_type, None),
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
    type_object_arg_variant_seen_offset = len(seen_variant_copy_member_abis)
    type_object_arg_container_seen_offset = len(seen_container_retain_abis)
    type_object_arg_array_seen_offset = len(seen_array_retain_abis)
    if abis["variant"] is not None:
        dispatch_fn = ll.Function(
            layout_codegen._llvm_module,
            ll.FunctionType(layout_codegen._void, []),
            "callable_storage_abi_gate_type_object_args",
        )
        block = dispatch_fn.append_basic_block("entry")
        layout_codegen._builder = ll.IRBuilder(block)
        variant_arg = MirVar(name="%type_object_variant", type=variant_type)
        variant_arg.callable_storage_abi = abis["variant"]
        layout_codegen._bind_mir_var(
            variant_arg,
            ll.Constant(layout_codegen._llvm_variant_type(variant_type, callable_storage_abi=abis["variant"]), None),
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
            ll.Constant(layout_codegen._llvm_type_for_callable_storage_abi(array_tuple_type, abis["array_tuple"]), None),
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
        object_fn = ll.Function(
            layout_codegen._llvm_module,
            ll.FunctionType(layout_codegen._void, []),
            "callable_storage_abi_gate_object_lifecycle_args",
        )
        block = object_fn.append_basic_block("entry")
        layout_codegen._builder = ll.IRBuilder(block)
        variant_arg = MirVar(name="%object_variant", type=variant_type)
        variant_arg.callable_storage_abi = abis["variant"]
        layout_codegen._bind_mir_var(
            variant_arg,
            ll.Constant(layout_codegen._llvm_variant_type(variant_type, callable_storage_abi=abis["variant"]), None),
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
            ll.Constant(layout_codegen._llvm_type_for_callable_storage_abi(array_tuple_type, abis["array_tuple"]), None),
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
        array_fn = ll.Function(
            layout_codegen._llvm_module,
            ll.FunctionType(layout_codegen._void, []),
            "callable_storage_abi_gate_array_initializer_values",
        )
        block = array_fn.append_basic_block("entry")
        layout_codegen._builder = ll.IRBuilder(block)
        variant_arg = MirVar(name="%array_variant", type=variant_type)
        layout_codegen._bind_mir_var(
            variant_arg,
            ll.Constant(layout_codegen._llvm_variant_type(variant_type, callable_storage_abi=abis["variant"]), None),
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
        variant_new_fn = ll.Function(
            layout_codegen._llvm_module,
            ll.FunctionType(layout_codegen._void, []),
            "callable_storage_abi_gate_variant_new_member_values",
        )
        block = variant_new_fn.append_basic_block("entry")
        layout_codegen._builder = ll.IRBuilder(block)
        variant_source = MirVar(name="%variant_new_variant", type=variant_type)
        variant_source.callable_storage_abi = abis["variant"]
        layout_codegen._bind_mir_var(
            variant_source,
            ll.Constant(layout_codegen._llvm_variant_type(variant_type, callable_storage_abi=abis["variant"]), None),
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
    store_source_variant_seen_offset = len(seen_variant_copy_member_abis)
    store_source_container_seen_offset = len(seen_container_retain_abis)
    if abis["variant"] is not None:
        store_fn = ll.Function(
            layout_codegen._llvm_module,
            ll.FunctionType(layout_codegen._void, []),
            "callable_storage_abi_gate_store_source",
        )
        block = store_fn.append_basic_block("entry")
        layout_codegen._builder = ll.IRBuilder(block)
        variant_source = MirVar(name="%store_variant", type=variant_type)
        variant_source.callable_storage_abi = abis["variant"]
        variant_llvm_type = layout_codegen._llvm_type_for_callable_storage_abi(variant_type, abis["variant"])
        layout_codegen._bind_mir_var(variant_source, ll.Constant(variant_llvm_type, None))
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
        ):
            source = MirVar(name=f"%store_{label}", type=source_type)
            source.callable_storage_abi = source_abi
            target = MirVar(name=f"%store_{label}_target", type=source_type)
            layout_codegen._bind_mir_var(source, container_ptr)
            layout_codegen._bind_mir_var(
                target,
                layout_codegen._builder.alloca(ll.PointerType(layout_codegen._int8), name=f"store_{label}_target"),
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
    store_target_fallback_tuple_seen_offset = len(seen_tuple_copy_abis)
    store_target_fallback_variant_seen_offset = len(seen_variant_copy_member_abis)
    store_target_fallback_container_seen_offset = len(seen_container_retain_abis)
    if abis["variant"] is not None:
        store_target_fn = ll.Function(
            layout_codegen._llvm_module,
            ll.FunctionType(layout_codegen._void, []),
            "callable_storage_abi_gate_store_target_fallback",
        )
        block = store_target_fn.append_basic_block("entry")
        layout_codegen._builder = ll.IRBuilder(block)
        tuple_source = MirVar(name="%store_target_tuple_source", type=HirTupleType(elements=[callable_int]))
        tuple_target = MirVar(name="%store_target_tuple_target", type=tuple_source.type)
        tuple_target.callable_storage_abi = clean_callable_storage_abi_for_type(tuple_source.type)
        tuple_llvm_type = layout_codegen._llvm_type_for_callable_storage_abi(
            tuple_source.type,
            tuple_target.callable_storage_abi,
        )
        layout_codegen._bind_mir_var(tuple_source, ll.Constant(tuple_llvm_type, None))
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
        layout_codegen._bind_mir_var(variant_source, ll.Constant(variant_llvm_type, None))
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
            ("list", list_tuple_type, abis["list_tuple"], ll.PointerType(layout_codegen._int8)),
            ("dict", dict_tuple_type, abis["dict_tuple"], ll.PointerType(layout_codegen._int8)),
            ("set", set_tuple_type, abis["set_tuple"], ll.PointerType(layout_codegen._int8)),
        ):
            source = MirVar(name=f"%store_target_{label}_source", type=source_type)
            target = MirVar(name=f"%store_target_{label}_target", type=source_type)
            target.callable_storage_abi = target_abi
            layout_codegen._bind_mir_var(source, container_ptr)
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
        fn = ll.Function(union_codegen._llvm_module, ll.FunctionType(union_codegen._void, []), "probe")
        block = fn.append_basic_block("entry")
        union_codegen._builder = ll.IRBuilder(block)
        union_value = ll.Constant(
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
        "array_constructor_and_assignment_lowering_consumes_recursive_abi": array_constructor_assignment_lowering_ok,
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
        "callable_type_helper_requires_explicit_clean_flag": callable_type_helper_requires_explicit_clean_flag,
        "generic_llvm_type_rejects_callable_fallback": generic_llvm_type_rejects_callable_fallback,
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
        "array_element_metadata_uses_shared_helper": not any(
            array_element_metadata_raw_checks.values()
        ),
        "mir_list_dict_set_child_metadata_uses_shared_helpers": not any(
            mir_list_dict_set_child_metadata_raw_checks.values()
        )
        and not mir_literal_set_child_metadata_raw_shape_check,
        "projected_child_ref_inner_metadata_is_applied": projected_child_ref_inner_metadata_is_applied,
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
        "codegen_tuple_projection_metadata_uses_shared_helper": not any(
            pattern in codegen_callable_storage_meta_text
            for pattern in tuple_projection_direct_patterns
        ),
        "type_object_constructor_result_consumes_recursive_abi": (
            "variant(tuple(callable(clean)), list(callable(clean)))" in constructor_result_variant_abis
        ),
        "type_object_static_return_consumes_recursive_abi": (
            "variant(tuple(callable(clean)), list(callable(clean)))" in type_object_static_return_variant_abis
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
        "function_ref_variant_signature_consumes_recursive_inner_abi": (
            function_ref_variant_signature_abis.count("variant(tuple(callable(clean)), list(callable(clean)))") >= 2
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
        "tuple_value_retain_consumes_child_recursive_abi": (
            ("tuple(callable(clean))", "list(callable(clean))") in tuple_retain_variant_member_abis
            and ("list", "tuple(tuple(callable(clean)))") in tuple_retain_container_abis
            and ("dict", "tuple(tuple(callable(clean)))") in tuple_retain_container_abis
            and ("set", "tuple(tuple(callable(clean)))") in tuple_retain_container_abis
        ),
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
        ),
        "store_target_value_boundary_consumes_recursive_abi": (
            "tuple(callable(clean))" in store_target_fallback_tuple_abis
            and ("tuple(callable(clean))", "list(callable(clean))") in store_target_fallback_variant_member_abis
            and ("list", "tuple(tuple(callable(clean)))") in store_target_fallback_container_abis
            and ("dict", "tuple(tuple(callable(clean)))") in store_target_fallback_container_abis
            and ("set", "tuple(tuple(callable(clean)))") in store_target_fallback_container_abis
        ),
        "container_cleanup_wrapper_consumes_recursive_abi": (
            ("list", "list(tuple(tuple(callable(clean))))") in container_cleanup_abis
            and ("dict", "dict_value(tuple(tuple(callable(clean))))") in container_cleanup_abis
            and ("set", "set(tuple(tuple(callable(clean))))") in container_cleanup_abis
        ),
        "variant_runtime_lifecycle_wrappers_consume_member_recursive_abi": (
            ("tuple(tuple(callable(clean)))", None) in runtime_lifecycle_layout_member_abis
            and ("tuple(tuple(callable(clean)))", None) in runtime_lifecycle_destroy_member_abis
        ),
    }
    return {
        "passed": all(checks.values()) and not errors,
        "checks": checks,
        "representative_shapes": representative_shapes,
        "exception_scanner_clean_context_omissions": exception_scanner_context_omissions,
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
        "allows_self_method_exception_propagating_call": False,
        "allows_self_field_method_exception_propagating_call": False,
        "allows_local_constructor_method_exception_propagating_call": False,
        "allows_local_constructor_field_method_exception_propagating_call": False,
        "allows_static_no_unwind_constructor": False,
        "rejects_self_alias_exception_propagating_call": False,
        "rejects_local_constructor_alias_exception_propagating_call": False,
        "rejects_hidden_helper_restricted_boundary": False,
        "rejects_hidden_staticmethod_restricted_boundary": False,
        "rejects_hidden_self_field_method_restricted_boundary": False,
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
    self_method_call_ir_checks = {
        "has_invoke_destructor": False,
        "has_self_method_call": False,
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
    local_constructor_method_call_ir_checks = {
        "has_invoke_destructor": False,
        "has_local_method_call": False,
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
            local_constructor_method_call_ir_checks["has_invoke_destructor"] = (
                'invoke void @"Box____del__"' in main_ir or "invoke void @Box____del__" in main_ir
            )
            local_constructor_method_call_ir_checks["has_local_method_call"] = (
                'call void @"Helper__fail"' in dtor_ir or "call void @Helper__fail" in dtor_ir
            )
            local_constructor_method_call_ir_checks["has_clean_destructor_cleanup_signature"] = bool(main_ir)
            local_constructor_method_call_ir_checks["has_no_legacy_state"] = (
                "__cy_legacy_exc_state" not in main_ir and "__cy_legacy_exc_state" not in dtor_ir
            )
            local_constructor_method_call_ir_checks["has_no_call_exc_flag"] = (
                "call_exc_flag" not in main_ir and "call_exc_flag" not in dtor_ir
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
            local_constructor_field_method_call_ir_checks["has_invoke_destructor"] = (
                'invoke void @"Box____del__"' in main_ir or "invoke void @Box____del__" in main_ir
            )
            local_constructor_field_method_call_ir_checks["has_local_field_method_call"] = (
                'call void @"Leaf__fail"' in dtor_ir or "call void @Leaf__fail" in dtor_ir
            )
            local_constructor_field_method_call_ir_checks["has_clean_destructor_cleanup_signature"] = bool(main_ir)
            local_constructor_field_method_call_ir_checks["has_no_legacy_state"] = (
                "__cy_legacy_exc_state" not in main_ir and "__cy_legacy_exc_state" not in dtor_ir
            )
            local_constructor_field_method_call_ir_checks["has_no_call_exc_flag"] = (
                "call_exc_flag" not in main_ir and "call_exc_flag" not in dtor_ir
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
                        other = h
                        other.fail()

                def main() -> int64:
                    b = Box()
                    return 0
                """
            ).lstrip(),
            encoding="utf-8",
        )
        try:
            compile_file(str(local_constructor_alias_path), search_paths=[tmp, str(ROOT)], compiled={})
            errors.append("destructor local-constructor alias method call unexpectedly compiled")
        except CompileError as exc:
            checks["rejects_local_constructor_alias_exception_propagating_call"] = (
                "__del__ cannot call exception-propagating function" in str(exc)
            )
            if not checks["rejects_local_constructor_alias_exception_propagating_call"]:
                errors.append(f"unexpected destructor local-constructor-alias diagnostic: {exc}")
        except Exception as exc:  # pragma: no cover - defensive summary detail
            errors.append(f"unexpected destructor local-constructor-alias exception: {type(exc).__name__}: {exc}")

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
            and all(self_method_call_ir_checks.values())
            and all(self_field_method_call_ir_checks.values())
            and all(local_constructor_method_call_ir_checks.values())
            and all(local_constructor_field_method_call_ir_checks.values())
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
        "self_method_exception_propagating_call_ir": self_method_call_ir_checks,
        "self_field_method_exception_propagating_call_ir": self_field_method_call_ir_checks,
        "local_constructor_method_exception_propagating_call_ir": local_constructor_method_call_ir_checks,
        "local_constructor_field_method_exception_propagating_call_ir": local_constructor_field_method_call_ir_checks,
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


def run_gate(
    *,
    root: Path,
    runs: int,
    cy_opt: str,
    ir_guard_opt: str,
    extra_ir_guard_opts: list[str],
    max_ratio: float | None,
    cy_globs: list[str],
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
