"""编译器 gate 的一个阶段实现。"""

from __future__ import annotations

from pathlib import Path
from typing import Protocol

from tools.compiler_gate_probe_contract import (
    compiler_gate_probe_errors,
)
from tools.compiler_gate_probe_contract import (
    llvm_function_ir as _llvm_function_ir,
)
from tools.compiler_gate_probe_contract import (
    llvm_ir_has_invoke as _llvm_ir_has_invoke,
)
from tools.compiler_gate_probe_contract import (
    llvm_ir_has_no_call_exc_flag as _llvm_ir_has_no_call_exc_flag,
)
from tools.compiler_gate_probe_contract import (
    llvm_ir_has_no_legacy_state as _llvm_ir_has_no_legacy_state,
)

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


class _CompileExternalized(Protocol):
    """描述 externalized 模块编译回调。"""

    def __call__(
        self, case_dir: Path, source: str, function_name: str = "scope"
    ) -> tuple[str, str]: ...


class _IrChecks(Protocol):
    """描述两段 IR 检查回调。"""

    def __call__(self, ir: str, scope_ir: str, target: dict[str, bool]) -> None: ...


class _ParameterIrChecks(Protocol):
    """描述带 consume/main 函数的 IR 检查回调。"""

    def __call__(
        self, ir: str, consume_ir: str, main_ir: str, target: dict[str, bool]
    ) -> None: ...


class _ExternalLifecycleWorkspaceState(Protocol):
    """声明 external lifecycle workspace-03 阶段的 state 能力。"""

    tmp_path: Path
    checks: dict[str, bool]
    errors: list[str]
    run_executable: _RunExecutable
    compile_externalized: _CompileExternalized
    fill_common_ir_checks: _IrChecks
    fill_dict_list_ir_checks: _IrChecks
    fill_dict_list_parameter_ir_checks: _ParameterIrChecks
    fill_list_tuple_ir_checks: _IrChecks
    fill_list_tuple_parameter_ir_checks: _ParameterIrChecks
    dependency_module_global_rollback_executable_source: str
    dependency_module_global_rollback_source: str
    normal_source: str
    unwind_source: str
    normal_dict_list_source: str
    unwind_dict_list_source: str
    normal_dict_list_parameter_source: str
    unwind_dict_list_parameter_source: str
    normal_list_tuple_source: str
    unwind_list_tuple_source: str
    normal_list_tuple_parameter_source: str
    unwind_list_tuple_parameter_source: str
    normal_ir_checks: dict[str, bool]
    unwind_ir_checks: dict[str, bool]
    normal_dict_list_ir_checks: dict[str, bool]
    unwind_dict_list_ir_checks: dict[str, bool]
    normal_dict_list_parameter_ir_checks: dict[str, bool]
    unwind_dict_list_parameter_ir_checks: dict[str, bool]
    normal_list_tuple_ir_checks: dict[str, bool]
    unwind_list_tuple_ir_checks: dict[str, bool]
    normal_list_tuple_parameter_ir_checks: dict[str, bool]
    unwind_list_tuple_parameter_ir_checks: dict[str, bool]
    dep_rollback_rc: int | None
    normal_ir: str
    normal_scope_ir: str
    unwind_ir: str
    unwind_scope_ir: str
    normal_dict_list_ir: str
    normal_dict_list_scope_ir: str
    normal_dict_list_param_ir: str
    normal_dict_list_consume_ir: str
    normal_dict_list_main_ir: str
    unwind_dict_list_ir: str
    unwind_dict_list_scope_ir: str
    unwind_dict_list_param_ir: str
    unwind_dict_list_consume_ir: str
    unwind_dict_list_main_ir: str
    normal_list_tuple_param_ir: str
    normal_list_tuple_consume_ir: str
    normal_list_tuple_main_ir: str
    unwind_list_tuple_param_ir: str
    unwind_list_tuple_consume_ir: str
    unwind_list_tuple_main_ir: str
    normal_list_tuple_ir: str
    normal_list_tuple_scope_ir: str
    unwind_list_tuple_ir: str
    unwind_list_tuple_scope_ir: str


def run(state: _ExternalLifecycleWorkspaceState) -> object:
    """执行当前 gate 阶段。

    Args:
        state: gate 阶段共享状态。

    Returns:
        更新后的 gate 状态。"""
    try:
        state.dep_rollback_rc = state.run_executable(
            state.tmp_path / "dependency-global-rollback-run",
            state.dependency_module_global_rollback_executable_source,
            dependency=state.dependency_module_global_rollback_source,
            allow_stderr=True,
        )
        state.checks["dependency_module_global_rollback_runs_under_source_imports"] = (
            state.dep_rollback_rc is not None and state.dep_rollback_rc != 0
        )
    except compiler_gate_probe_errors() as exc:
        state.errors.append(
            "external lifecycle dependency module-global rollback executable failed: "
            + f"{type(exc).__name__}: {exc}"
        )
    try:
        state.normal_ir, state.normal_scope_ir = state.compile_externalized(
            state.tmp_path / "normal-ir", state.normal_source
        )
        state.fill_common_ir_checks(
            state.normal_ir, state.normal_scope_ir, state.normal_ir_checks
        )
        state.checks["normal_ir_uses_external_declarations"] = all(
            state.normal_ir_checks.values()
        )
        state.checks["normal_ir_has_no_legacy_state"] = _llvm_ir_has_no_legacy_state(
            state.normal_ir
        )
        state.checks["normal_ir_has_no_call_exc_flag"] = _llvm_ir_has_no_call_exc_flag(
            state.normal_ir
        )
    except compiler_gate_probe_errors() as exc:
        state.errors.append(
            f"external lifecycle normal IR failed: {type(exc).__name__}: {exc}"
        )
    try:
        state.unwind_ir, state.unwind_scope_ir = state.compile_externalized(
            state.tmp_path / "unwind-ir", state.unwind_source
        )
        state.fill_common_ir_checks(
            state.unwind_ir, state.unwind_scope_ir, state.unwind_ir_checks
        )
        state.unwind_ir_checks["scope_invokes_throwing_helper"] = _llvm_ir_has_invoke(
            state.unwind_scope_ir, "i64", "fail"
        )
        state.unwind_ir_checks["scope_has_resume"] = (
            "resume {i8*, i32}" in state.unwind_scope_ir
        )
        state.checks["unwind_ir_uses_external_declarations"] = all(
            state.unwind_ir_checks.values()
        )
        state.checks["unwind_ir_has_no_legacy_state"] = _llvm_ir_has_no_legacy_state(
            state.unwind_ir
        )
        state.checks["unwind_ir_has_no_call_exc_flag"] = _llvm_ir_has_no_call_exc_flag(
            state.unwind_ir
        )
    except compiler_gate_probe_errors() as exc:
        state.errors.append(
            f"external lifecycle unwind IR failed: {type(exc).__name__}: {exc}"
        )
    try:
        state.normal_dict_list_ir, state.normal_dict_list_scope_ir = (
            state.compile_externalized(
                state.tmp_path / "normal-dict-list-ir", state.normal_dict_list_source
            )
        )
        state.fill_dict_list_ir_checks(
            state.normal_dict_list_ir,
            state.normal_dict_list_scope_ir,
            state.normal_dict_list_ir_checks,
        )
        state.checks["normal_dict_list_ir_uses_external_declarations"] = all(
            state.normal_dict_list_ir_checks.values()
        )
        state.checks["normal_dict_list_ir_has_no_legacy_state"] = (
            _llvm_ir_has_no_legacy_state(state.normal_dict_list_ir)
        )
        state.checks["normal_dict_list_ir_has_no_call_exc_flag"] = (
            _llvm_ir_has_no_call_exc_flag(state.normal_dict_list_ir)
        )
    except compiler_gate_probe_errors() as exc:
        state.errors.append(
            "external lifecycle normal dict-list IR failed: "
            + f"{type(exc).__name__}: {exc}"
        )
    try:
        state.unwind_dict_list_ir, state.unwind_dict_list_scope_ir = (
            state.compile_externalized(
                state.tmp_path / "unwind-dict-list-ir", state.unwind_dict_list_source
            )
        )
        state.fill_dict_list_ir_checks(
            state.unwind_dict_list_ir,
            state.unwind_dict_list_scope_ir,
            state.unwind_dict_list_ir_checks,
        )
        state.unwind_dict_list_ir_checks["scope_invokes_throwing_helper"] = (
            _llvm_ir_has_invoke(state.unwind_dict_list_scope_ir, "i64", "fail")
        )
        state.unwind_dict_list_ir_checks["scope_has_resume"] = (
            "resume {i8*, i32}" in state.unwind_dict_list_scope_ir
        )
        state.checks["unwind_dict_list_ir_uses_external_declarations"] = all(
            state.unwind_dict_list_ir_checks.values()
        )
        state.checks["unwind_dict_list_ir_has_no_legacy_state"] = (
            _llvm_ir_has_no_legacy_state(state.unwind_dict_list_ir)
        )
        state.checks["unwind_dict_list_ir_has_no_call_exc_flag"] = (
            _llvm_ir_has_no_call_exc_flag(state.unwind_dict_list_ir)
        )
    except compiler_gate_probe_errors() as exc:
        state.errors.append(
            "external lifecycle unwind dict-list IR failed: "
            + f"{type(exc).__name__}: {exc}"
        )
    try:
        state.normal_dict_list_param_ir, state.normal_dict_list_consume_ir = (
            state.compile_externalized(
                state.tmp_path / "normal-dict-list-param-ir",
                state.normal_dict_list_parameter_source,
                "consume",
            )
        )
        state.normal_dict_list_main_ir = _llvm_function_ir(
            state.normal_dict_list_param_ir, "main"
        )
        state.fill_dict_list_parameter_ir_checks(
            state.normal_dict_list_param_ir,
            state.normal_dict_list_consume_ir,
            state.normal_dict_list_main_ir,
            state.normal_dict_list_parameter_ir_checks,
        )
        state.checks["normal_dict_list_parameter_ir_uses_external_declarations"] = all(
            state.normal_dict_list_parameter_ir_checks.values()
        )
        state.checks["normal_dict_list_parameter_ir_has_no_legacy_state"] = (
            _llvm_ir_has_no_legacy_state(state.normal_dict_list_param_ir)
        )
        state.checks["normal_dict_list_parameter_ir_has_no_call_exc_flag"] = (
            _llvm_ir_has_no_call_exc_flag(state.normal_dict_list_param_ir)
        )
    except compiler_gate_probe_errors() as exc:
        state.errors.append(
            "external lifecycle normal dict-list by-value parameter IR failed: "
            + f"{type(exc).__name__}: {exc}"
        )
    try:
        state.unwind_dict_list_param_ir, state.unwind_dict_list_consume_ir = (
            state.compile_externalized(
                state.tmp_path / "unwind-dict-list-param-ir",
                state.unwind_dict_list_parameter_source,
                "consume",
            )
        )
        state.unwind_dict_list_main_ir = _llvm_function_ir(
            state.unwind_dict_list_param_ir, "main"
        )
        state.fill_dict_list_parameter_ir_checks(
            state.unwind_dict_list_param_ir,
            state.unwind_dict_list_consume_ir,
            state.unwind_dict_list_main_ir,
            state.unwind_dict_list_parameter_ir_checks,
        )
        state.unwind_dict_list_parameter_ir_checks[
            "consume_invokes_throwing_helper"
        ] = _llvm_ir_has_invoke(state.unwind_dict_list_consume_ir, "i64", "fail")
        state.unwind_dict_list_parameter_ir_checks["consume_has_cleanup_landing"] = (
            "function_cleanup_landing" in state.unwind_dict_list_consume_ir
        )
        state.unwind_dict_list_parameter_ir_checks["consume_has_resume"] = (
            "resume {i8*, i32}" in state.unwind_dict_list_consume_ir
        )
        state.checks["unwind_dict_list_parameter_ir_uses_external_declarations"] = all(
            state.unwind_dict_list_parameter_ir_checks.values()
        )
        state.checks["unwind_dict_list_parameter_ir_has_no_legacy_state"] = (
            _llvm_ir_has_no_legacy_state(state.unwind_dict_list_param_ir)
        )
        state.checks["unwind_dict_list_parameter_ir_has_no_call_exc_flag"] = (
            _llvm_ir_has_no_call_exc_flag(state.unwind_dict_list_param_ir)
        )
    except compiler_gate_probe_errors() as exc:
        state.errors.append(
            "external lifecycle unwind dict-list by-value parameter IR failed: "
            + f"{type(exc).__name__}: {exc}"
        )
    try:
        state.normal_list_tuple_param_ir, state.normal_list_tuple_consume_ir = (
            state.compile_externalized(
                state.tmp_path / "normal-list-tuple-param-ir",
                state.normal_list_tuple_parameter_source,
                "consume",
            )
        )
        state.normal_list_tuple_main_ir = _llvm_function_ir(
            state.normal_list_tuple_param_ir, "main"
        )
        state.fill_list_tuple_parameter_ir_checks(
            state.normal_list_tuple_param_ir,
            state.normal_list_tuple_consume_ir,
            state.normal_list_tuple_main_ir,
            state.normal_list_tuple_parameter_ir_checks,
        )
        state.checks["normal_list_tuple_parameter_ir_uses_external_declarations"] = all(
            state.normal_list_tuple_parameter_ir_checks.values()
        )
        state.checks["normal_list_tuple_parameter_ir_has_no_legacy_state"] = (
            _llvm_ir_has_no_legacy_state(state.normal_list_tuple_param_ir)
        )
        state.checks["normal_list_tuple_parameter_ir_has_no_call_exc_flag"] = (
            _llvm_ir_has_no_call_exc_flag(state.normal_list_tuple_param_ir)
        )
    except compiler_gate_probe_errors() as exc:
        state.errors.append(
            "external lifecycle normal list-tuple by-value parameter IR failed: "
            + f"{type(exc).__name__}: {exc}"
        )
    try:
        state.unwind_list_tuple_param_ir, state.unwind_list_tuple_consume_ir = (
            state.compile_externalized(
                state.tmp_path / "unwind-list-tuple-param-ir",
                state.unwind_list_tuple_parameter_source,
                "consume",
            )
        )
        state.unwind_list_tuple_main_ir = _llvm_function_ir(
            state.unwind_list_tuple_param_ir, "main"
        )
        state.fill_list_tuple_parameter_ir_checks(
            state.unwind_list_tuple_param_ir,
            state.unwind_list_tuple_consume_ir,
            state.unwind_list_tuple_main_ir,
            state.unwind_list_tuple_parameter_ir_checks,
        )
        state.unwind_list_tuple_parameter_ir_checks[
            "consume_invokes_throwing_helper"
        ] = _llvm_ir_has_invoke(state.unwind_list_tuple_consume_ir, "i64", "fail")
        state.unwind_list_tuple_parameter_ir_checks["consume_has_cleanup_landing"] = (
            "function_cleanup_landing" in state.unwind_list_tuple_consume_ir
        )
        state.unwind_list_tuple_parameter_ir_checks["consume_has_resume"] = (
            "resume {i8*, i32}" in state.unwind_list_tuple_consume_ir
        )
        state.checks["unwind_list_tuple_parameter_ir_uses_external_declarations"] = all(
            state.unwind_list_tuple_parameter_ir_checks.values()
        )
        state.checks["unwind_list_tuple_parameter_ir_has_no_legacy_state"] = (
            _llvm_ir_has_no_legacy_state(state.unwind_list_tuple_param_ir)
        )
        state.checks["unwind_list_tuple_parameter_ir_has_no_call_exc_flag"] = (
            _llvm_ir_has_no_call_exc_flag(state.unwind_list_tuple_param_ir)
        )
    except compiler_gate_probe_errors() as exc:
        state.errors.append(
            "external lifecycle unwind list-tuple by-value parameter IR failed: "
            + f"{type(exc).__name__}: {exc}"
        )
    try:
        state.normal_list_tuple_ir, state.normal_list_tuple_scope_ir = (
            state.compile_externalized(
                state.tmp_path / "normal-list-tuple-ir", state.normal_list_tuple_source
            )
        )
        state.fill_list_tuple_ir_checks(
            state.normal_list_tuple_ir,
            state.normal_list_tuple_scope_ir,
            state.normal_list_tuple_ir_checks,
        )
        state.checks["normal_list_tuple_ir_uses_external_declarations"] = all(
            state.normal_list_tuple_ir_checks.values()
        )
        state.checks["normal_list_tuple_ir_has_no_legacy_state"] = (
            _llvm_ir_has_no_legacy_state(state.normal_list_tuple_ir)
        )
        state.checks["normal_list_tuple_ir_has_no_call_exc_flag"] = (
            _llvm_ir_has_no_call_exc_flag(state.normal_list_tuple_ir)
        )
    except compiler_gate_probe_errors() as exc:
        state.errors.append(
            "external lifecycle normal list-tuple IR failed: "
            + f"{type(exc).__name__}: {exc}"
        )
    try:
        state.unwind_list_tuple_ir, state.unwind_list_tuple_scope_ir = (
            state.compile_externalized(
                state.tmp_path / "unwind-list-tuple-ir", state.unwind_list_tuple_source
            )
        )
        state.fill_list_tuple_ir_checks(
            state.unwind_list_tuple_ir,
            state.unwind_list_tuple_scope_ir,
            state.unwind_list_tuple_ir_checks,
        )
        state.unwind_list_tuple_ir_checks["scope_invokes_throwing_helper"] = (
            _llvm_ir_has_invoke(state.unwind_list_tuple_scope_ir, "i64", "fail")
        )
        state.unwind_list_tuple_ir_checks["scope_has_resume"] = (
            "resume {i8*, i32}" in state.unwind_list_tuple_scope_ir
        )
        state.checks["unwind_list_tuple_ir_uses_external_declarations"] = all(
            state.unwind_list_tuple_ir_checks.values()
        )
        state.checks["unwind_list_tuple_ir_has_no_legacy_state"] = (
            _llvm_ir_has_no_legacy_state(state.unwind_list_tuple_ir)
        )
        state.checks["unwind_list_tuple_ir_has_no_call_exc_flag"] = (
            _llvm_ir_has_no_call_exc_flag(state.unwind_list_tuple_ir)
        )
    except compiler_gate_probe_errors() as exc:
        state.errors.append(
            "external lifecycle unwind list-tuple IR failed: "
            + f"{type(exc).__name__}: {exc}"
        )
