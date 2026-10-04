"""编译器 gate 的一个阶段实现。"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Protocol

from tools.compiler_gate_probe_contract import compiler_gate_probe_errors

__all__: list[str] = []


class _ExternalLifecycleWorkspaceState(Protocol):
    """声明 external lifecycle workspace-01 阶段消费的 gate state。"""

    tmp: str
    tmp_path: Path
    checks: dict[str, bool]
    errors: list[str]
    run_executable: Callable[[Path, str], int]

    normal_source: str
    unwind_source: str
    normal_dict_list_source: str
    unwind_dict_list_source: str
    normal_dict_list_parameter_source: str
    unwind_dict_list_parameter_source: str
    normal_list_tuple_parameter_source: str
    unwind_list_tuple_parameter_source: str
    normal_list_tuple_source: str
    unwind_list_tuple_source: str
    normal_dict_variant_list_source: str
    unwind_dict_variant_list_source: str
    normal_dict_variant_list_parameter_source: str
    unwind_dict_variant_list_parameter_source: str
    normal_tuple_set_source: str
    unwind_tuple_set_source: str
    normal_tuple_set_parameter_source: str
    unwind_tuple_set_parameter_source: str
    normal_tuple_dict_list_source: str
    unwind_tuple_dict_list_source: str
    normal_tuple_dict_list_parameter_source: str
    unwind_tuple_dict_list_parameter_source: str
    normal_array_source: str
    unwind_array_source: str
    normal_array_parameter_source: str
    unwind_array_parameter_source: str
    normal_variant_parameter_source: str
    unwind_variant_parameter_source: str

    normal_rc: int
    unwind_rc: int
    normal_dict_list_rc: int
    unwind_dict_list_rc: int
    normal_dict_list_param_rc: int
    unwind_dict_list_param_rc: int
    normal_list_tuple_param_rc: int
    unwind_list_tuple_param_rc: int
    normal_list_tuple_rc: int
    unwind_list_tuple_rc: int
    normal_dict_variant_list_rc: int
    unwind_dict_variant_list_rc: int
    normal_dict_variant_list_param_rc: int
    unwind_dict_variant_list_param_rc: int
    normal_tuple_set_rc: int
    unwind_tuple_set_rc: int
    normal_tuple_set_param_rc: int
    unwind_tuple_set_param_rc: int
    normal_tuple_dict_list_rc: int
    unwind_tuple_dict_list_rc: int
    normal_tuple_dict_list_param_rc: int
    unwind_tuple_dict_list_param_rc: int
    normal_array_rc: int
    unwind_array_rc: int
    normal_array_param_rc: int
    unwind_array_param_rc: int
    normal_variant_param_rc: int
    unwind_variant_param_rc: int


def run(state: _ExternalLifecycleWorkspaceState) -> object:
    """执行当前 gate 阶段。

    Args:
        state: gate 阶段共享状态。

    Returns:
        更新后的 gate 状态。"""
    state.tmp_path = Path(state.tmp)
    try:
        state.normal_rc = state.run_executable(
            state.tmp_path / "normal-run", state.normal_source
        )
        state.checks["normal_scope_exit_runs_external_nested_cleanup"] = (
            state.normal_rc == 82
        )
    except compiler_gate_probe_errors() as exc:
        state.errors.append(
            f"external lifecycle normal executable failed: {type(exc).__name__}: {exc}"
        )
    try:
        state.unwind_rc = state.run_executable(
            state.tmp_path / "unwind-run", state.unwind_source
        )
        state.checks["unwind_scope_exit_runs_external_nested_cleanup"] = (
            state.unwind_rc == 82
        )
    except compiler_gate_probe_errors() as exc:
        state.errors.append(
            f"external lifecycle unwind executable failed: {type(exc).__name__}: {exc}"
        )
    try:
        state.normal_dict_list_rc = state.run_executable(
            state.tmp_path / "normal-dict-list-run", state.normal_dict_list_source
        )
        state.checks["normal_dict_list_scope_exit_runs_external_cleanup"] = (
            state.normal_dict_list_rc == 82
        )
    except compiler_gate_probe_errors() as exc:
        state.errors.append(
            "external lifecycle normal dict-list executable failed: "
            + f"{type(exc).__name__}: {exc}"
        )
    try:
        state.unwind_dict_list_rc = state.run_executable(
            state.tmp_path / "unwind-dict-list-run", state.unwind_dict_list_source
        )
        state.checks["unwind_dict_list_scope_exit_runs_external_cleanup"] = (
            state.unwind_dict_list_rc == 82
        )
    except compiler_gate_probe_errors() as exc:
        state.errors.append(
            "external lifecycle unwind dict-list executable failed: "
            + f"{type(exc).__name__}: {exc}"
        )
    try:
        state.normal_dict_list_param_rc = state.run_executable(
            state.tmp_path / "normal-dict-list-param-run",
            state.normal_dict_list_parameter_source,
        )
        state.checks["normal_dict_list_by_value_parameter_runs_external_cleanup"] = (
            state.normal_dict_list_param_rc == 82
        )
    except compiler_gate_probe_errors() as exc:
        state.errors.append(
            "external lifecycle normal dict-list by-value parameter executable failed: "
            + f"{type(exc).__name__}: {exc}"
        )
    try:
        state.unwind_dict_list_param_rc = state.run_executable(
            state.tmp_path / "unwind-dict-list-param-run",
            state.unwind_dict_list_parameter_source,
        )
        state.checks["unwind_dict_list_by_value_parameter_runs_external_cleanup"] = (
            state.unwind_dict_list_param_rc == 82
        )
    except compiler_gate_probe_errors() as exc:
        state.errors.append(
            "external lifecycle unwind dict-list by-value parameter executable failed: "
            + f"{type(exc).__name__}: {exc}"
        )
    try:
        state.normal_list_tuple_param_rc = state.run_executable(
            state.tmp_path / "normal-list-tuple-param-run",
            state.normal_list_tuple_parameter_source,
        )
        state.checks["normal_list_tuple_by_value_parameter_runs_external_cleanup"] = (
            state.normal_list_tuple_param_rc == 82
        )
    except compiler_gate_probe_errors() as exc:
        state.errors.append(
            "external lifecycle normal list-tuple by-value parameter executable failed: "
            + f"{type(exc).__name__}: {exc}"
        )
    try:
        state.unwind_list_tuple_param_rc = state.run_executable(
            state.tmp_path / "unwind-list-tuple-param-run",
            state.unwind_list_tuple_parameter_source,
        )
        state.checks["unwind_list_tuple_by_value_parameter_runs_external_cleanup"] = (
            state.unwind_list_tuple_param_rc == 82
        )
    except compiler_gate_probe_errors() as exc:
        state.errors.append(
            "external lifecycle unwind list-tuple by-value parameter executable failed: "
            + f"{type(exc).__name__}: {exc}"
        )
    try:
        state.normal_list_tuple_rc = state.run_executable(
            state.tmp_path / "normal-list-tuple-run", state.normal_list_tuple_source
        )
        state.checks["normal_list_tuple_scope_exit_runs_external_cleanup"] = (
            state.normal_list_tuple_rc == 82
        )
    except compiler_gate_probe_errors() as exc:
        state.errors.append(
            "external lifecycle normal list-tuple executable failed: "
            + f"{type(exc).__name__}: {exc}"
        )
    try:
        state.unwind_list_tuple_rc = state.run_executable(
            state.tmp_path / "unwind-list-tuple-run", state.unwind_list_tuple_source
        )
        state.checks["unwind_list_tuple_scope_exit_runs_external_cleanup"] = (
            state.unwind_list_tuple_rc == 82
        )
    except compiler_gate_probe_errors() as exc:
        state.errors.append(
            "external lifecycle unwind list-tuple executable failed: "
            + f"{type(exc).__name__}: {exc}"
        )
    try:
        state.normal_dict_variant_list_rc = state.run_executable(
            state.tmp_path / "normal-dict-variant-list-run",
            state.normal_dict_variant_list_source,
        )
        state.checks["normal_dict_variant_list_scope_exit_runs_external_cleanup"] = (
            state.normal_dict_variant_list_rc == 82
        )
    except compiler_gate_probe_errors() as exc:
        state.errors.append(
            f"external lifecycle normal dict-variant-list executable failed: {type(exc).__name__}: "
            + f"{exc}"
        )
    try:
        state.unwind_dict_variant_list_rc = state.run_executable(
            state.tmp_path / "unwind-dict-variant-list-run",
            state.unwind_dict_variant_list_source,
        )
        state.checks["unwind_dict_variant_list_scope_exit_runs_external_cleanup"] = (
            state.unwind_dict_variant_list_rc == 82
        )
    except compiler_gate_probe_errors() as exc:
        state.errors.append(
            f"external lifecycle unwind dict-variant-list executable failed: {type(exc).__name__}: "
            + f"{exc}"
        )
    try:
        state.normal_dict_variant_list_param_rc = state.run_executable(
            state.tmp_path / "normal-dict-variant-list-param-run",
            state.normal_dict_variant_list_parameter_source,
        )
        state.checks[
            "normal_dict_variant_list_by_value_parameter_runs_external_cleanup"
        ] = state.normal_dict_variant_list_param_rc == 82
    except compiler_gate_probe_errors() as exc:
        state.errors.append(
            "external lifecycle normal dict-variant-list by-value parameter executable "
            + f"failed: {type(exc).__name__}: {exc}"
        )
    try:
        state.unwind_dict_variant_list_param_rc = state.run_executable(
            state.tmp_path / "unwind-dict-variant-list-param-run",
            state.unwind_dict_variant_list_parameter_source,
        )
        state.checks[
            "unwind_dict_variant_list_by_value_parameter_runs_external_cleanup"
        ] = state.unwind_dict_variant_list_param_rc == 82
    except compiler_gate_probe_errors() as exc:
        state.errors.append(
            "external lifecycle unwind dict-variant-list by-value parameter executable "
            + f"failed: {type(exc).__name__}: {exc}"
        )
    try:
        state.normal_tuple_set_rc = state.run_executable(
            state.tmp_path / "normal-tuple-set-run", state.normal_tuple_set_source
        )
        state.checks["normal_tuple_set_scope_exit_runs_external_cleanup"] = (
            state.normal_tuple_set_rc == 82
        )
    except compiler_gate_probe_errors() as exc:
        state.errors.append(
            "external lifecycle normal tuple-set executable failed: "
            + f"{type(exc).__name__}: {exc}"
        )
    try:
        state.unwind_tuple_set_rc = state.run_executable(
            state.tmp_path / "unwind-tuple-set-run", state.unwind_tuple_set_source
        )
        state.checks["unwind_tuple_set_scope_exit_runs_external_cleanup"] = (
            state.unwind_tuple_set_rc == 82
        )
    except compiler_gate_probe_errors() as exc:
        state.errors.append(
            "external lifecycle unwind tuple-set executable failed: "
            + f"{type(exc).__name__}: {exc}"
        )
    try:
        state.normal_tuple_set_param_rc = state.run_executable(
            state.tmp_path / "normal-tuple-set-param-run",
            state.normal_tuple_set_parameter_source,
        )
        state.checks["normal_tuple_set_by_value_parameter_runs_external_cleanup"] = (
            state.normal_tuple_set_param_rc == 82
        )
    except compiler_gate_probe_errors() as exc:
        state.errors.append(
            "external lifecycle normal tuple-set by-value parameter executable failed: "
            + f"{type(exc).__name__}: {exc}"
        )
    try:
        state.unwind_tuple_set_param_rc = state.run_executable(
            state.tmp_path / "unwind-tuple-set-param-run",
            state.unwind_tuple_set_parameter_source,
        )
        state.checks["unwind_tuple_set_by_value_parameter_runs_external_cleanup"] = (
            state.unwind_tuple_set_param_rc == 82
        )
    except compiler_gate_probe_errors() as exc:
        state.errors.append(
            "external lifecycle unwind tuple-set by-value parameter executable failed: "
            + f"{type(exc).__name__}: {exc}"
        )
    try:
        state.normal_tuple_dict_list_rc = state.run_executable(
            state.tmp_path / "normal-tuple-dict-list-run",
            state.normal_tuple_dict_list_source,
        )
        state.checks["normal_tuple_dict_list_scope_exit_runs_external_cleanup"] = (
            state.normal_tuple_dict_list_rc == 82
        )
    except compiler_gate_probe_errors() as exc:
        state.errors.append(
            f"external lifecycle normal tuple-dict-list executable failed: {type(exc).__name__}: "
            + f"{exc}"
        )
    try:
        state.unwind_tuple_dict_list_rc = state.run_executable(
            state.tmp_path / "unwind-tuple-dict-list-run",
            state.unwind_tuple_dict_list_source,
        )
        state.checks["unwind_tuple_dict_list_scope_exit_runs_external_cleanup"] = (
            state.unwind_tuple_dict_list_rc == 82
        )
    except compiler_gate_probe_errors() as exc:
        state.errors.append(
            f"external lifecycle unwind tuple-dict-list executable failed: {type(exc).__name__}: "
            + f"{exc}"
        )
    try:
        state.normal_tuple_dict_list_param_rc = state.run_executable(
            state.tmp_path / "normal-tuple-dict-list-param-run",
            state.normal_tuple_dict_list_parameter_source,
        )
        state.checks[
            "normal_tuple_dict_list_by_value_parameter_runs_external_cleanup"
        ] = state.normal_tuple_dict_list_param_rc == 82
    except compiler_gate_probe_errors() as exc:
        state.errors.append(
            "external lifecycle normal tuple-dict-list by-value parameter executable "
            + f"failed: {type(exc).__name__}: {exc}"
        )
    try:
        state.unwind_tuple_dict_list_param_rc = state.run_executable(
            state.tmp_path / "unwind-tuple-dict-list-param-run",
            state.unwind_tuple_dict_list_parameter_source,
        )
        state.checks[
            "unwind_tuple_dict_list_by_value_parameter_runs_external_cleanup"
        ] = state.unwind_tuple_dict_list_param_rc == 82
    except compiler_gate_probe_errors() as exc:
        state.errors.append(
            "external lifecycle unwind tuple-dict-list by-value parameter executable "
            + f"failed: {type(exc).__name__}: {exc}"
        )
    try:
        state.normal_array_rc = state.run_executable(
            state.tmp_path / "normal-array-run", state.normal_array_source
        )
        state.checks["normal_array_scope_exit_runs_external_cleanup"] = (
            state.normal_array_rc == 82
        )
    except compiler_gate_probe_errors() as exc:
        state.errors.append(
            "external lifecycle normal array executable failed: "
            + f"{type(exc).__name__}: {exc}"
        )
    try:
        state.unwind_array_rc = state.run_executable(
            state.tmp_path / "unwind-array-run", state.unwind_array_source
        )
        state.checks["unwind_array_scope_exit_runs_external_cleanup"] = (
            state.unwind_array_rc == 82
        )
    except compiler_gate_probe_errors() as exc:
        state.errors.append(
            "external lifecycle unwind array executable failed: "
            + f"{type(exc).__name__}: {exc}"
        )
    try:
        state.normal_array_param_rc = state.run_executable(
            state.tmp_path / "normal-array-param-run",
            state.normal_array_parameter_source,
        )
        state.checks["normal_array_by_value_parameter_runs_external_cleanup"] = (
            state.normal_array_param_rc == 82
        )
    except compiler_gate_probe_errors() as exc:
        state.errors.append(
            "external lifecycle normal array by-value parameter executable failed: "
            + f"{type(exc).__name__}: {exc}"
        )
    try:
        state.unwind_array_param_rc = state.run_executable(
            state.tmp_path / "unwind-array-param-run",
            state.unwind_array_parameter_source,
        )
        state.checks["unwind_array_by_value_parameter_runs_external_cleanup"] = (
            state.unwind_array_param_rc == 82
        )
    except compiler_gate_probe_errors() as exc:
        state.errors.append(
            "external lifecycle unwind array by-value parameter executable failed: "
            + f"{type(exc).__name__}: {exc}"
        )
    try:
        state.normal_variant_param_rc = state.run_executable(
            state.tmp_path / "normal-variant-param-run",
            state.normal_variant_parameter_source,
        )
        state.checks["normal_variant_by_value_parameter_runs_external_cleanup"] = (
            state.normal_variant_param_rc == 41
        )
    except compiler_gate_probe_errors() as exc:
        state.errors.append(
            "external lifecycle normal variant by-value parameter executable failed: "
            + f"{type(exc).__name__}: {exc}"
        )
    try:
        state.unwind_variant_param_rc = state.run_executable(
            state.tmp_path / "unwind-variant-param-run",
            state.unwind_variant_parameter_source,
        )
        state.checks["unwind_variant_by_value_parameter_runs_external_cleanup"] = (
            state.unwind_variant_param_rc == 41
        )
    except compiler_gate_probe_errors() as exc:
        state.errors.append(
            "external lifecycle unwind variant by-value parameter executable failed: "
            + f"{type(exc).__name__}: {exc}"
        )
