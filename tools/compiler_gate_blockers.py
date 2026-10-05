"""Derive completion blockers and remaining-track status."""

from __future__ import annotations

from collections.abc import Mapping
from typing import cast

from tools.compiler_gate_evidence import (
    callable_storage_stage_evidence,
    destructor_policy_stage_evidence,
    external_lifecycle_stage_evidence,
    payload_guard_stage_evidence,
)
from tools.compiler_gate_policy import (
    REMAINING_MAINLINE_TRACKS,
    REMAINING_TRACK_COMPLETION_BLOCKERS,
)
from tools.compiler_gate_schema_runtime import GateCommandResult, object_map

__all__: list[str] = ["build_remaining_track_evidence"]


def _stage_evidence_is_green(evidence: Mapping[str, object]) -> bool:
    check_count = evidence.get("check_count")
    return (
        evidence.get("guard_present") is True
        and evidence.get("guard_passed") is True
        and evidence.get("checks_all_true") is True
        and isinstance(check_count, int)
        and check_count > 0
        and evidence.get("failing_checks") == []
    )


def _matrix_category_passed(evidence: Mapping[str, object], *categories: str) -> dict[str, object]:
    matrix = evidence.get("completion_matrix")
    if not isinstance(matrix, dict):
        return {
            "matrix_present": False,
            "categories": list(categories),
            "categories_passed": False,
        }
    matrix_map = cast(dict[str, object], matrix)
    category_status = {
        category: object_map(matrix_map.get(category)).get("passed") is True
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
    track_evidence: Mapping[str, object],
    exception_summary: dict[str, object] | None,
) -> dict[str, object]:
    if blocker_id in {
        "recursive_storage_full_coverage_matrix",
        "external_lifecycle_full_ownership_matrix",
    }:
        return {
            "matrix_complete": track_evidence.get("matrix_complete") is True,
            "check_count": track_evidence.get("check_count", 0),
        }
    if blocker_id == "legacy_storage_diagnostic_boundaries":
        exception_map = object_map(exception_summary)
        cy_totals = object_map(object_map(exception_map.get("cy_sources")).get("totals"))
        adapter_inventory = object_map(exception_map.get("legacy_callable_adapter_inventory"))
        boundary_policy = object_map(exception_map.get("legacy_exception_abi_boundary_policy"))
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


def _blocker_status(blocker_id: str, blocker_evidence: Mapping[str, object]) -> str:
    if (
        blocker_id == "legacy_storage_diagnostic_boundaries"
        and blocker_evidence.get("diagnostic_inventory_clean") is True
    ):
        return "stage_closed"
    if blocker_id in {
        "recursive_storage_full_coverage_matrix",
        "external_lifecycle_full_ownership_matrix",
    } and (
        blocker_evidence.get("matrix_complete") is True
        and isinstance(blocker_evidence.get("check_count"), int)
        and cast(int, blocker_evidence.get("check_count")) > 0
    ):
        return "stage_closed"
    if (
        blocker_id
        in {
            "borrowed_payload_ref_ownership_model",
            "complete_destructor_exception_policy",
            "destructor_dynamic_and_alias_boundaries",
        }
        and blocker_evidence.get("categories_passed") is True
    ):
        return "stage_closed"
    if blocker_id == "payload_cleanup_alias_lifetime" and (
        blocker_evidence.get("categories_passed") is True
        and blocker_evidence.get("missing_patterns_empty") is True
    ):
        return "stage_closed"
    if blocker_id == "external_lifecycle_no_hidden_state_entries" and (
        blocker_evidence.get("matrix_complete") is True
        and blocker_evidence.get("checks_all_true") is True
        and isinstance(blocker_evidence.get("check_count"), int)
        and cast(int, blocker_evidence.get("check_count")) > 0
    ):
        return "stage_closed"
    return "open"


def _blocker_stage_evidence_label(
    *,
    blocker_id: str,
    track_evidence: Mapping[str, object],
    blocker_evidence: Mapping[str, object],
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


def _build_remaining_track_specs(
    *,
    command_passed: dict[str, bool],
    exception_summary: dict[str, object] | None,
    result_by_name: dict[str, GateCommandResult],
) -> dict[str, dict[str, object]]:
    """Prepare stage evidence and next steps for each remaining lifecycle track."""

    payload_evidence = payload_guard_stage_evidence(exception_summary)
    callable_result = result_by_name.get("callable_storage_abi")
    destructor_result = result_by_name.get("destructor_policy")
    external_lifecycle_result = result_by_name.get("external_lifecycle")
    callable_summary = callable_result.summary if callable_result is not None else None
    destructor_summary = destructor_result.summary if destructor_result is not None else None
    external_lifecycle_summary = (
        external_lifecycle_result.summary if external_lifecycle_result is not None else None
    )
    callable_evidence = callable_storage_stage_evidence(callable_summary)
    destructor_evidence = destructor_policy_stage_evidence(destructor_summary)
    external_evidence = external_lifecycle_stage_evidence(external_lifecycle_summary)
    external_evidence["external_lifecycle_gate_present"] = "external_lifecycle" in result_by_name
    external_evidence["external_lifecycle_gate_passed"] = command_passed.get(
        "external_lifecycle", False
    )
    return {
        "dynamic_dispatch_storage_abi": {
            "stage_evidence_passed": (
                command_passed.get("callable_storage_abi", False)
                and _stage_evidence_is_green(callable_evidence)
                and callable_evidence.get("matrix_complete") is True
            ),
            "evidence": callable_evidence,
            "next_completion_step": (
                "turn recursive callable/vref/container storage coverage into an explicit "
                "full-track completion matrix"
            ),
        },
        "exception_payload_ownership": {
            "stage_evidence_passed": (
                _stage_evidence_is_green(payload_evidence)
                and payload_evidence.get("matrix_complete") is True
                and payload_evidence.get("missing_patterns_empty") is True
            ),
            "evidence": payload_evidence,
            "next_completion_step": (
                "close the remaining borrowed payload ownership matrix or keep unsupported "
                "escapes explicit"
            ),
        },
        "destructor_unwind_policy": {
            "stage_evidence_passed": (
                command_passed.get("destructor_policy", False)
                and _stage_evidence_is_green(destructor_evidence)
                and destructor_evidence.get("matrix_complete") is True
            ),
            "evidence": destructor_evidence,
            "next_completion_step": (
                "define the complete destructor exception propagation policy beyond the "
                "proven helper slice"
            ),
        },
        "external_lifecycle_cleanup": {
            "stage_evidence_passed": (
                "external_lifecycle" in result_by_name
                and command_passed.get("external_lifecycle", False)
                and _stage_evidence_is_green(external_evidence)
                and external_evidence.get("matrix_complete") is True
            ),
            "evidence": external_evidence,
            "next_completion_step": (
                "promote the external lifecycle matrix from sampled coverage to an explicit "
                "completion checklist"
            ),
        },
    }


def _build_track_evidence(
    *,
    track_name: str,
    spec: Mapping[str, object],
    exception_summary: dict[str, object] | None,
) -> dict[str, object]:
    """Materialize blocker status for one remaining lifecycle track."""

    stage_passed = bool(spec["stage_evidence_passed"])
    completion_blocker_details: list[dict[str, object]] = []
    for blocker in REMAINING_TRACK_COMPLETION_BLOCKERS[track_name]:
        blocker_detail: dict[str, object] = dict(blocker)
        blocker_id = cast(str, blocker_detail["id"])
        blocker_evidence = _blocker_stage_evidence(
            track_name=track_name,
            blocker_id=blocker_id,
            track_evidence=cast(Mapping[str, object], spec["evidence"]),
            exception_summary=exception_summary,
        )
        blocker_detail["status"] = _blocker_status(blocker_id, blocker_evidence)
        blocker_detail["stage_evidence"] = _blocker_stage_evidence_label(
            blocker_id=blocker_id,
            track_evidence=cast(Mapping[str, object], spec["evidence"]),
            blocker_evidence=blocker_evidence,
        )
        blocker_detail["evidence"] = blocker_evidence
        completion_blocker_details.append(blocker_detail)
    completion_blockers = [
        cast(str, blocker["description"]) for blocker in completion_blocker_details
    ]
    open_completion_blockers = [
        cast(str, blocker["description"])
        for blocker in completion_blocker_details
        if blocker["status"] == "open"
    ]
    return {
        "track": track_name,
        "stage_status": (
            "mainline_sample_guarded" if stage_passed else "missing_or_failing_stage_evidence"
        ),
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


def build_remaining_track_evidence(
    *,
    command_passed: dict[str, bool],
    exception_summary: dict[str, object] | None,
    result_by_name: dict[str, GateCommandResult],
) -> list[dict[str, object]]:
    """构建各条主线的剩余完成证据与阻塞项。"""
    specs = _build_remaining_track_specs(
        command_passed=command_passed,
        exception_summary=exception_summary,
        result_by_name=result_by_name,
    )
    track_evidence: list[dict[str, object]] = []
    for track in REMAINING_MAINLINE_TRACKS:
        track_name = track["track"]
        track_evidence.append(
            _build_track_evidence(
                track_name=track_name,
                spec=specs[track_name],
                exception_summary=exception_summary,
            )
        )
    return track_evidence
