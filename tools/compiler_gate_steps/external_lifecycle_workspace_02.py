"""编译器 gate 的一个阶段实现。"""

from __future__ import annotations

from pathlib import Path
from typing import Protocol

from tools.compiler_gate_probe_contract import compiler_gate_probe_errors

__all__: list[str] = []


class _RunExecutable(Protocol):
    """描述 external lifecycle workspace 的可执行探针能力。"""

    def __call__(
        self,
        case_dir: Path,
        source: str,
        *,
        dependency: str = "",
        allow_stderr: bool = False,
    ) -> int | None: ...


class _ExternalLifecycleWorkspaceState(Protocol):
    """声明 external lifecycle workspace-02 阶段的 state 能力。"""

    tmp_path: Path
    checks: dict[str, bool]
    errors: list[str]
    run_executable: _RunExecutable
    normal_variant_list_source: str
    unwind_variant_list_source: str
    normal_variant_list_parameter_source: str
    unwind_variant_list_parameter_source: str
    normal_parameter_source: str
    unwind_parameter_source: str
    dependency_module_global_source: str
    dependency_module_global_executable_source: str
    dependency_module_global_throwing_fini_source: str
    dependency_module_global_fini_executable_source: str
    dependency_module_global_container_fini_source: str
    dependency_module_global_container_fini_executable_source: str
    dependency_module_global_container_rollback_source: str
    dependency_module_global_container_rollback_executable_source: str
    dependency_module_global_dict_list_fini_source: str
    dependency_module_global_dict_list_fini_executable_source: str
    dependency_module_global_dict_list_rollback_source: str
    dependency_module_global_dict_list_rollback_executable_source: str
    dependency_module_global_variant_list_fini_source: str
    dependency_module_global_variant_list_fini_executable_source: str
    dependency_module_global_variant_list_rollback_source: str
    dependency_module_global_variant_list_rollback_executable_source: str
    dependency_module_global_array_list_fini_source: str
    dependency_module_global_array_list_fini_executable_source: str
    dependency_module_global_array_list_rollback_source: str
    dependency_module_global_array_list_rollback_executable_source: str
    dependency_module_global_tuple_set_fini_source: str
    dependency_module_global_tuple_set_fini_executable_source: str
    dependency_module_global_tuple_set_rollback_source: str
    dependency_module_global_tuple_set_rollback_executable_source: str
    dependency_module_global_tuple_dict_list_fini_source: str
    dependency_module_global_tuple_dict_list_fini_executable_source: str
    dependency_module_global_tuple_dict_list_rollback_source: str
    dependency_module_global_tuple_dict_list_rollback_executable_source: str
    normal_variant_list_rc: int | None
    unwind_variant_list_rc: int | None
    normal_variant_list_param_rc: int | None
    unwind_variant_list_param_rc: int | None
    normal_param_rc: int | None
    unwind_param_rc: int | None
    dep_global_rc: int | None
    dep_fini_rc: int | None
    dep_container_fini_rc: int | None
    dep_container_rollback_rc: int | None
    dep_dict_list_fini_rc: int | None
    dep_dict_list_rollback_rc: int | None
    dep_variant_list_fini_rc: int | None
    dep_variant_list_rollback_rc: int | None
    dep_array_list_fini_rc: int | None
    dep_array_list_rollback_rc: int | None
    dep_tuple_set_fini_rc: int | None
    dep_tuple_set_rollback_rc: int | None
    dep_tuple_dict_list_fini_rc: int | None
    dep_tuple_dict_list_rollback_rc: int | None


def run(state: _ExternalLifecycleWorkspaceState) -> object:
    """执行当前 gate 阶段。

    Args:
        state: gate 阶段共享状态。

    Returns:
        更新后的 gate 状态。"""
    try:
        state.normal_variant_list_rc = state.run_executable(
            state.tmp_path / "normal-variant-list-run", state.normal_variant_list_source
        )
        state.checks["normal_variant_list_scope_exit_runs_external_cleanup"] = (
            state.normal_variant_list_rc == 82
        )
    except compiler_gate_probe_errors() as exc:
        state.errors.append(
            "external lifecycle normal variant-list scope-exit executable failed: "
            + f"{type(exc).__name__}: {exc}"
        )
    try:
        state.unwind_variant_list_rc = state.run_executable(
            state.tmp_path / "unwind-variant-list-run", state.unwind_variant_list_source
        )
        state.checks["unwind_variant_list_scope_exit_runs_external_cleanup"] = (
            state.unwind_variant_list_rc == 82
        )
    except compiler_gate_probe_errors() as exc:
        state.errors.append(
            "external lifecycle unwind variant-list scope-exit executable failed: "
            + f"{type(exc).__name__}: {exc}"
        )
    try:
        state.normal_variant_list_param_rc = state.run_executable(
            state.tmp_path / "normal-variant-list-param-run",
            state.normal_variant_list_parameter_source,
        )
        state.checks["normal_variant_list_by_value_parameter_runs_external_cleanup"] = (
            state.normal_variant_list_param_rc == 82
        )
    except compiler_gate_probe_errors() as exc:
        state.errors.append(
            "external lifecycle normal variant-list by-value parameter executable failed: "
            + f"{type(exc).__name__}: {exc}"
        )
    try:
        state.unwind_variant_list_param_rc = state.run_executable(
            state.tmp_path / "unwind-variant-list-param-run",
            state.unwind_variant_list_parameter_source,
        )
        state.checks["unwind_variant_list_by_value_parameter_runs_external_cleanup"] = (
            state.unwind_variant_list_param_rc == 82
        )
    except compiler_gate_probe_errors() as exc:
        state.errors.append(
            "external lifecycle unwind variant-list by-value parameter executable failed: "
            + f"{type(exc).__name__}: {exc}"
        )
    try:
        state.normal_param_rc = state.run_executable(
            state.tmp_path / "normal-param-run", state.normal_parameter_source
        )
        state.checks["normal_by_value_parameter_runs_external_nested_cleanup"] = (
            state.normal_param_rc == 82
        )
    except compiler_gate_probe_errors() as exc:
        state.errors.append(
            "external lifecycle normal by-value parameter executable failed: "
            + f"{type(exc).__name__}: {exc}"
        )
    try:
        state.unwind_param_rc = state.run_executable(
            state.tmp_path / "unwind-param-run", state.unwind_parameter_source
        )
        state.checks["unwind_by_value_parameter_runs_external_nested_cleanup"] = (
            state.unwind_param_rc == 82
        )
    except compiler_gate_probe_errors() as exc:
        state.errors.append(
            "external lifecycle unwind by-value parameter executable failed: "
            + f"{type(exc).__name__}: {exc}"
        )
    try:
        state.dep_global_rc = state.run_executable(
            state.tmp_path / "dependency-global-run",
            state.dependency_module_global_executable_source,
            dependency=state.dependency_module_global_source,
        )
        state.checks["dependency_module_global_init_runs_under_source_imports"] = (
            state.dep_global_rc == 17
        )
    except compiler_gate_probe_errors() as exc:
        state.errors.append(
            "external lifecycle dependency module-global executable failed: "
            + f"{type(exc).__name__}: {exc}"
        )
    try:
        state.dep_fini_rc = state.run_executable(
            state.tmp_path / "dependency-global-fini-run",
            state.dependency_module_global_fini_executable_source,
            dependency=state.dependency_module_global_throwing_fini_source,
            allow_stderr=True,
        )
        state.checks["dependency_module_global_fini_runs_under_source_imports"] = (
            state.dep_fini_rc is not None and state.dep_fini_rc != 0
        )
    except compiler_gate_probe_errors() as exc:
        state.errors.append(
            "external lifecycle dependency module-global fini executable failed: "
            + f"{type(exc).__name__}: {exc}"
        )
    try:
        state.dep_container_fini_rc = state.run_executable(
            state.tmp_path / "dependency-global-container-fini-run",
            state.dependency_module_global_container_fini_executable_source,
            dependency=state.dependency_module_global_container_fini_source,
            allow_stderr=True,
        )
        state.checks[
            "dependency_module_global_container_fini_runs_under_source_imports"
        ] = state.dep_container_fini_rc is not None and state.dep_container_fini_rc != 0
    except compiler_gate_probe_errors() as exc:
        state.errors.append(
            "external lifecycle dependency module-global container fini executable failed: "
            + f"{type(exc).__name__}: {exc}"
        )
    try:
        state.dep_container_rollback_rc = state.run_executable(
            state.tmp_path / "dependency-global-container-rollback-run",
            state.dependency_module_global_container_rollback_executable_source,
            dependency=state.dependency_module_global_container_rollback_source,
            allow_stderr=True,
        )
        state.checks[
            "dependency_module_global_container_rollback_runs_under_source_imports"
        ] = (
            state.dep_container_rollback_rc is not None
            and state.dep_container_rollback_rc != 0
        )
    except compiler_gate_probe_errors() as exc:
        state.errors.append(
            "external lifecycle dependency module-global container rollback executable failed: "
            + f"{type(exc).__name__}: {exc}"
        )
    try:
        state.dep_dict_list_fini_rc = state.run_executable(
            state.tmp_path / "dependency-global-dict-list-fini-run",
            state.dependency_module_global_dict_list_fini_executable_source,
            dependency=state.dependency_module_global_dict_list_fini_source,
            allow_stderr=True,
        )
        state.checks[
            "dependency_module_global_dict_list_fini_runs_under_source_imports"
        ] = state.dep_dict_list_fini_rc is not None and state.dep_dict_list_fini_rc != 0
    except compiler_gate_probe_errors() as exc:
        state.errors.append(
            "external lifecycle dependency module-global dict-list fini executable failed: "
            + f"{type(exc).__name__}: {exc}"
        )
    try:
        state.dep_dict_list_rollback_rc = state.run_executable(
            state.tmp_path / "dependency-global-dict-list-rollback-run",
            state.dependency_module_global_dict_list_rollback_executable_source,
            dependency=state.dependency_module_global_dict_list_rollback_source,
            allow_stderr=True,
        )
        state.checks[
            "dependency_module_global_dict_list_rollback_runs_under_source_imports"
        ] = (
            state.dep_dict_list_rollback_rc is not None
            and state.dep_dict_list_rollback_rc != 0
        )
    except compiler_gate_probe_errors() as exc:
        state.errors.append(
            "external lifecycle dependency module-global dict-list rollback executable failed: "
            + f"{type(exc).__name__}: {exc}"
        )
    try:
        state.dep_variant_list_fini_rc = state.run_executable(
            state.tmp_path / "dependency-global-variant-list-fini-run",
            state.dependency_module_global_variant_list_fini_executable_source,
            dependency=state.dependency_module_global_variant_list_fini_source,
            allow_stderr=True,
        )
        state.checks[
            "dependency_module_global_variant_list_fini_runs_under_source_imports"
        ] = (
            state.dep_variant_list_fini_rc is not None
            and state.dep_variant_list_fini_rc != 0
        )
    except compiler_gate_probe_errors() as exc:
        state.errors.append(
            "external lifecycle dependency module-global variant-list fini executable failed: "
            + f"{type(exc).__name__}: {exc}"
        )
    try:
        state.dep_variant_list_rollback_rc = state.run_executable(
            state.tmp_path / "dependency-global-variant-list-rollback-run",
            state.dependency_module_global_variant_list_rollback_executable_source,
            dependency=state.dependency_module_global_variant_list_rollback_source,
            allow_stderr=True,
        )
        state.checks[
            "dependency_module_global_variant_list_rollback_runs_under_source_imports"
        ] = (
            state.dep_variant_list_rollback_rc is not None
            and state.dep_variant_list_rollback_rc != 0
        )
    except compiler_gate_probe_errors() as exc:
        state.errors.append(
            "external lifecycle dependency module-global variant-list rollback executable failed: "
            + f"{type(exc).__name__}: {exc}"
        )
    try:
        state.dep_array_list_fini_rc = state.run_executable(
            state.tmp_path / "dependency-global-array-list-fini-run",
            state.dependency_module_global_array_list_fini_executable_source,
            dependency=state.dependency_module_global_array_list_fini_source,
            allow_stderr=True,
        )
        state.checks[
            "dependency_module_global_array_list_fini_runs_under_source_imports"
        ] = (
            state.dep_array_list_fini_rc is not None
            and state.dep_array_list_fini_rc != 0
        )
    except compiler_gate_probe_errors() as exc:
        state.errors.append(
            "external lifecycle dependency module-global array-list fini executable failed: "
            + f"{type(exc).__name__}: {exc}"
        )
    try:
        state.dep_array_list_rollback_rc = state.run_executable(
            state.tmp_path / "dependency-global-array-list-rollback-run",
            state.dependency_module_global_array_list_rollback_executable_source,
            dependency=state.dependency_module_global_array_list_rollback_source,
            allow_stderr=True,
        )
        state.checks[
            "dependency_module_global_array_list_rollback_runs_under_source_imports"
        ] = (
            state.dep_array_list_rollback_rc is not None
            and state.dep_array_list_rollback_rc != 0
        )
    except compiler_gate_probe_errors() as exc:
        state.errors.append(
            "external lifecycle dependency module-global array-list rollback executable failed: "
            + f"{type(exc).__name__}: {exc}"
        )
    try:
        state.dep_tuple_set_fini_rc = state.run_executable(
            state.tmp_path / "dependency-global-tuple-set-fini-run",
            state.dependency_module_global_tuple_set_fini_executable_source,
            dependency=state.dependency_module_global_tuple_set_fini_source,
            allow_stderr=True,
        )
        state.checks[
            "dependency_module_global_tuple_set_fini_runs_under_source_imports"
        ] = state.dep_tuple_set_fini_rc is not None and state.dep_tuple_set_fini_rc != 0
    except compiler_gate_probe_errors() as exc:
        state.errors.append(
            "external lifecycle dependency module-global tuple-set fini executable failed: "
            + f"{type(exc).__name__}: {exc}"
        )
    try:
        state.dep_tuple_set_rollback_rc = state.run_executable(
            state.tmp_path / "dependency-global-tuple-set-rollback-run",
            state.dependency_module_global_tuple_set_rollback_executable_source,
            dependency=state.dependency_module_global_tuple_set_rollback_source,
            allow_stderr=True,
        )
        state.checks[
            "dependency_module_global_tuple_set_rollback_runs_under_source_imports"
        ] = (
            state.dep_tuple_set_rollback_rc is not None
            and state.dep_tuple_set_rollback_rc != 0
        )
    except compiler_gate_probe_errors() as exc:
        state.errors.append(
            "external lifecycle dependency module-global tuple-set rollback executable failed: "
            + f"{type(exc).__name__}: {exc}"
        )
    try:
        state.dep_tuple_dict_list_fini_rc = state.run_executable(
            state.tmp_path / "dependency-global-tuple-dict-list-fini-run",
            state.dependency_module_global_tuple_dict_list_fini_executable_source,
            dependency=state.dependency_module_global_tuple_dict_list_fini_source,
            allow_stderr=True,
        )
        state.checks[
            "dependency_module_global_tuple_dict_list_fini_runs_under_source_imports"
        ] = (
            state.dep_tuple_dict_list_fini_rc is not None
            and state.dep_tuple_dict_list_fini_rc != 0
        )
    except compiler_gate_probe_errors() as exc:
        state.errors.append(
            "external lifecycle dependency module-global tuple-dict-list fini executable failed: "
            + f"{type(exc).__name__}: {exc}"
        )
    try:
        state.dep_tuple_dict_list_rollback_rc = state.run_executable(
            state.tmp_path / "dependency-global-tuple-dict-list-rollback-run",
            state.dependency_module_global_tuple_dict_list_rollback_executable_source,
            dependency=state.dependency_module_global_tuple_dict_list_rollback_source,
            allow_stderr=True,
        )
        state.checks[
            "dependency_module_global_tuple_dict_list_rollback_runs_under_source_imports"
        ] = (
            state.dep_tuple_dict_list_rollback_rc is not None
            and state.dep_tuple_dict_list_rollback_rc != 0
        )
    except compiler_gate_probe_errors() as exc:
        state.errors.append(
            "external lifecycle dependency module-global tuple-dict-list rollback "
            + "executable failed: "
            + f"{type(exc).__name__}: {exc}"
        )
