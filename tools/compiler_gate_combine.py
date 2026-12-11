"""Combine child gate reports into the release-readiness summary."""

from __future__ import annotations

from dataclasses import dataclass
from typing import cast

from tools.compiler_gate_blockers import build_remaining_track_evidence
from tools.compiler_gate_policy import (
    MAINLINE_COMPLETION_STATEMENT,
    REMAINING_MAINLINE_TRACKS,
    REMAINING_WORK_BANDS,
    REQUIRED_GATE_COMMANDS,
    UNPROVEN_FULL_GOAL_REQUIREMENTS,
)
from tools.compiler_gate_schema_runtime import (
    GateCommandResult,
    object_map,
    summary_schema_error,
    validate_fibonacci_ir_guard,
    validate_fibonacci_o0_inline_body_guard,
)

__all__: list[str] = []


@dataclass(frozen=True)
class _GateAggregation:
    """Reader-owned normalized command results for the combine stage."""

    missing_commands: list[str]
    duplicate_commands: list[str]
    result_by_name: dict[str, GateCommandResult]
    schema_errors: dict[str, str | None]
    command_passed: dict[str, bool]


def _prepare_gate_aggregation(results: list[GateCommandResult]) -> _GateAggregation:
    """Normalize command identity, duplicate detection and schema status."""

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
        result.name: summary_schema_error(result.name, result.summary) for result in results
    }
    command_passed = {
        result.name: result.passed and schema_errors[result.name] is None for result in results
    }
    return _GateAggregation(
        missing_commands=missing_commands,
        duplicate_commands=duplicate_commands,
        result_by_name=result_by_name,
        schema_errors=schema_errors,
        command_passed=command_passed,
    )


def _build_mainline_evidence(
    command_passed: dict[str, bool],
    exception_summary: dict[str, object] | None,
    fibonacci_summary: dict[str, object] | None,
    *,
    required_commands_present: bool,
    no_duplicate_commands: bool,
) -> dict[str, object]:
    """Verify exception and Fibonacci evidence without building the final report."""

    exception_map = object_map(exception_summary)
    compiler_source = object_map(exception_map.get("compiler_source"))
    legacy_api_usage = object_map(exception_map.get("legacy_exception_abi_api_usage"))
    cy_totals = object_map(object_map(exception_map.get("cy_sources")).get("totals"))
    source_budget_violations = exception_map.get("source_residual_budget_violations")
    fibonacci_map = object_map(fibonacci_summary)
    fibonacci_ratio = object_map(fibonacci_map.get("ratio"))
    fibonacci_guards = object_map(fibonacci_map.get("guards"))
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
        and validate_fibonacci_ir_guard(fibonacci_guards.get("ir"), "guards.ir") is None
    )
    fibonacci_o0_inline_body_guard_passed = (
        bool(fibonacci_summary)
        and validate_fibonacci_o0_inline_body_guard(fibonacci_guards.get("ir_o0"), "guards.ir_o0")
        is None
    )
    fibonacci_extra_ir_guards = fibonacci_guards.get("ir_extra")
    fibonacci_extra_ir_guards_passed = (
        bool(fibonacci_summary)
        and isinstance(fibonacci_extra_ir_guards, list)
        and all(
            validate_fibonacci_ir_guard(guard, "guards.ir_extra") is None
            for guard in cast(list[object], fibonacci_extra_ir_guards)
        )
    )
    return {
        "required_commands_present": required_commands_present,
        "no_duplicate_commands": no_duplicate_commands,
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
        "fibonacci_ratio_passed": command_passed.get("fibonacci", False)
        and fibonacci_ratio.get("passed") is True,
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


def _gate_summaries(
    result_by_name: dict[str, GateCommandResult],
) -> dict[str, dict[str, object] | None]:
    """Extract the schema-validated summary of each gate for downstream verifiers."""

    names = (
        "exception_abi",
        "fibonacci",
        "primitive_support",
        "destructor_policy",
        "external_lifecycle",
        "callable_storage_abi",
    )
    return {
        name: result_by_name[name].summary if name in result_by_name else None
        for name in names
    }


def _build_completion_assessment(
    *,
    passed: bool,
    command_passed: dict[str, bool],
    result_by_name: dict[str, GateCommandResult],
    exception_summary: dict[str, object] | None,
    mainline_evidence: dict[str, object],
) -> dict[str, object]:
    """Compute a fail-closed completion assessment from verified evidence."""

    remaining_track_evidence = build_remaining_track_evidence(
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
    completion_reason = (
        (
            "The compiler/runtime optimization goal is covered by the current audited "
            "gate: all required commands passed, Fibonacci performance/IR guards passed, "
            "primitive inline support passed, and every tracked zero-cost exception / "
            "dynamic storage / payload / destructor / external lifecycle completion blocker "
            "is stage-closed by machine-readable evidence."
        )
        if full_goal_complete
        else (
            "This gate proves the current audited mainline sample set, Fibonacci "
            "performance/IR guards, "
            "and inline primitive support boundaries. It does not prove the full "
            "zero-cost exception ABI migration."
        )
    )
    return {
        "gate_scope": "compiler/runtime mainline regression gate",
        "full_goal_complete": full_goal_complete,
        "mainline_regression_gate_passed": passed,
        "mainline_evidence": mainline_evidence,
        "mainline_status": MAINLINE_COMPLETION_STATEMENT,
        "remaining_mainline_tracks": list(REMAINING_MAINLINE_TRACKS),
        "remaining_track_evidence": remaining_track_evidence,
        "remaining_work_bands": list(REMAINING_WORK_BANDS),
        "reason": completion_reason,
        "unproven_full_goal_requirements": (
            [] if full_goal_complete else list(UNPROVEN_FULL_GOAL_REQUIREMENTS)
        ),
    }


def _build_command_payload(
    results: list[GateCommandResult],
    command_passed: dict[str, bool],
    schema_errors: dict[str, str | None],
) -> dict[str, object]:
    """Construct stable JSON evidence for each gate command."""

    return {
        result.name: {
            "argv": result.command,
            "returncode": result.returncode,
            "passed": command_passed[result.name],
            "error": result.error or schema_errors[result.name],
            "stdout": result.stdout,
            "stderr": result.stderr,
        }
        for result in results
    }


def combine_gate_summary(results: list[GateCommandResult]) -> dict[str, object]:
    """Provide the tooling-layer combine_gate_summary operation."""
    aggregation = _prepare_gate_aggregation(results)
    missing_commands = aggregation.missing_commands
    duplicate_commands = aggregation.duplicate_commands
    result_by_name = aggregation.result_by_name
    schema_errors = aggregation.schema_errors
    command_passed = aggregation.command_passed
    passed = not missing_commands and not duplicate_commands and all(command_passed.values())
    summaries = _gate_summaries(result_by_name)
    exception_summary = summaries["exception_abi"]
    fibonacci_summary = summaries["fibonacci"]
    primitive_summary = summaries["primitive_support"]
    destructor_summary = summaries["destructor_policy"]
    external_lifecycle_summary = summaries["external_lifecycle"]
    callable_storage_summary = summaries["callable_storage_abi"]
    mainline_evidence = _build_mainline_evidence(
        command_passed,
        exception_summary,
        fibonacci_summary,
        required_commands_present=not missing_commands,
        no_duplicate_commands=not duplicate_commands,
    )
    if "external_lifecycle" in result_by_name:
        mainline_evidence["external_lifecycle_passed"] = command_passed.get(
            "external_lifecycle", False
        )
    completion_assessment = _build_completion_assessment(
        passed=passed,
        command_passed=command_passed,
        result_by_name=result_by_name,
        exception_summary=exception_summary,
        mainline_evidence=mainline_evidence,
    )
    return {
        "passed": passed,
        "completion_assessment": completion_assessment,
        "missing_commands": missing_commands,
        "duplicate_commands": duplicate_commands,
        "commands": {
            **_build_command_payload(results, command_passed, schema_errors)
        },
        "exception_abi": exception_summary,
        "primitive_support": primitive_summary,
        "destructor_policy": destructor_summary,
        "external_lifecycle": external_lifecycle_summary,
        "callable_storage_abi": callable_storage_summary,
        "fibonacci": fibonacci_summary,
    }
