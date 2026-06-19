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
REQUIRED_GATE_COMMANDS = ("exception_abi", "fibonacci", "primitive_support", "destructor_policy")
REQUIRED_REMOVED_LEGACY_EXCEPTION_ABI_IMPORTS = (
    "append_exception_state_args",
    "exception_lowering_mode_for_zero_cost_support",
    "exception_state_slots",
    "hidden_exception_param_vars",
    "uses_explicit_exception_state_abi",
)
REQUIRED_REMOVED_LEGACY_EXCEPTION_ABI_FUNCTION_DEFS = (
    "_collect_legacy_callable_exception_abi_function_names",
    "_call_site_should_use_explicit_exception_abi",
    "_function_exception_lowering_mode",
    "_function_requires_explicit_exception_state_fallback",
    "_set_explicit_exception_state_abi_marker",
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
    "_emit_vref_clean_wrapper_legacy_actual_exception_check",
    "_emit_vref_clean_wrapper_bridge_exception_check",
    "_emit_vref_legacy_slot_clean_target_adapter",
    "_emit_vref_legacy_wrapper_clean_target_bridge",
    "_vref_legacy_slot_needs_retired_callable_adapter",
    "_vref_legacy_slot_type_needs_retired_callable_adapter",
    "_vref_wrapper",
    "_function_exception_lowering_mode",
    "_lower_explicit_state_try",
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
    "hir_function_allows_explicit_exception_state_abi",
    "hir_method_allows_explicit_exception_state_abi",
)
REQUIRED_REMAINING_LEGACY_CALLABLE_ADAPTER_SYMBOLS: tuple[str, ...] = ()
UNPROVEN_FULL_GOAL_REQUIREMENTS = (
    "complete zero-cost exception ABI migration",
    "removal of all legacy explicit-state shims and unsupported exception boundaries",
    "complete user exception payload ownership and cleanup semantics",
    "alternative destructor exception propagation beyond the current no-throw destructor policy",
    "full dynamic callable/vref/container storage migration",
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
                extra_by_opt[opt] = guard
        missing_extra = [opt for opt in DEFAULT_EXTRA_IR_GUARD_OPTS if opt not in extra_by_opt]
        if missing_extra:
            return "fibonacci IR guard is missing required extra optimization levels: " + ", ".join(missing_extra)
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
        for field in ("rejects_raise", "clean_no_unwind_helper"):
            if checks.get(field) is not True:
                return f"destructor_policy check did not pass: {field}"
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
    if value.get("skipped") is not False:
        return f"fibonacci IR guard must run and must not be skipped: {path}"
    if value.get("passed") is not True:
        return f"fibonacci IR guard did not pass: {path}"
    checks = value.get("checks")
    if not isinstance(checks, dict):
        return f"fibonacci summary JSON is missing object field: {path}.checks"
    if checks.get("hot_path") is not True:
        return f"fibonacci hot-path IR check did not pass: {path}"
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
    return {
        "passed": bool(inline_primitives) and not leaks and not support_ir_refs and registry_sync["in_sync"] and not errors,
        "inline_primitive_symbol_count": len(inline_primitives),
        "runtime_support_sources": sorted(support_sources()),
        "inline_primitive_support_source_leaks": leaks,
        "support_ir_path": str(support_ir_path),
        "support_ir_inline_primitive_references": support_ir_refs,
        "generated_primitive_registry": registry_sync,
        "primitive_registry_generation_errors": errors,
    }


def destructor_policy_guard_summary() -> dict[str, Any]:
    from cyc.compiler import CompileError, compile_file

    checks = {
        "rejects_raise": False,
        "clean_no_unwind_helper": False,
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
            compile_file(str(raising_path), search_paths=[tmp, str(ROOT)], compiled={})
        except CompileError as exc:
            message = str(exc)
            if "__del__ cannot raise exceptions" in message:
                checks["rejects_raise"] = True
            else:
                errors.append(f"unexpected raising destructor diagnostic: {message}")
        except Exception as exc:  # pragma: no cover - defensive summary detail
            errors.append(f"unexpected raising destructor exception: {type(exc).__name__}: {exc}")
        else:
            errors.append("__del__ raise was accepted")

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
        "passed": all(checks.values()) and all(clean_ir_checks.values()) and not errors,
        "checks": checks,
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
