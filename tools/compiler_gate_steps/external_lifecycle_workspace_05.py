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
    """声明 external lifecycle workspace-05 阶段的 state 能力。"""

    tmp_path: Path
    checks: dict[str, bool]
    errors: list[str]
    compile_externalized: _CompileExternalized
    fill_array_ir_checks: _IrChecks
    fill_array_parameter_ir_checks: _ParameterIrChecks
    fill_tuple_dict_list_parameter_ir_checks: _ParameterIrChecks
    fill_variant_list_ir_checks: _IrChecks
    fill_variant_parameter_ir_checks: _ParameterIrChecks
    normal_array_source: str
    unwind_array_source: str
    normal_array_parameter_source: str
    unwind_array_parameter_source: str
    normal_tuple_dict_list_parameter_source: str
    unwind_tuple_dict_list_parameter_source: str
    normal_variant_list_source: str
    unwind_variant_list_source: str
    normal_variant_parameter_source: str
    unwind_variant_parameter_source: str
    normal_array_ir_checks: dict[str, bool]
    unwind_array_ir_checks: dict[str, bool]
    normal_array_parameter_ir_checks: dict[str, bool]
    unwind_array_parameter_ir_checks: dict[str, bool]
    normal_tuple_dict_list_parameter_ir_checks: dict[str, bool]
    unwind_tuple_dict_list_parameter_ir_checks: dict[str, bool]
    normal_variant_list_ir_checks: dict[str, bool]
    unwind_variant_list_ir_checks: dict[str, bool]
    normal_variant_parameter_ir_checks: dict[str, bool]
    unwind_variant_parameter_ir_checks: dict[str, bool]

    normal_array_ir: str
    normal_array_scope_ir: str
    normal_array_param_ir: str
    normal_array_consume_ir: str
    normal_array_main_ir: str
    unwind_array_ir: str
    unwind_array_scope_ir: str
    unwind_array_param_ir: str
    unwind_array_consume_ir: str
    unwind_array_main_ir: str
    normal_tuple_dict_list_param_ir: str
    normal_tuple_dict_list_consume_ir: str
    normal_tuple_dict_list_main_ir: str
    unwind_tuple_dict_list_param_ir: str
    unwind_tuple_dict_list_consume_ir: str
    unwind_tuple_dict_list_main_ir: str
    normal_variant_list_ir: str
    normal_variant_list_scope_ir: str
    normal_variant_main_ir: str
    normal_variant_param_ir: str
    normal_variant_consume_ir: str
    unwind_variant_list_ir: str
    unwind_variant_list_scope_ir: str
    unwind_variant_param_ir: str
    unwind_variant_consume_ir: str
    unwind_variant_main_ir: str


def run(state: _ExternalLifecycleWorkspaceState) -> object:
    """执行当前 gate 阶段。

    Args:
        state: gate 阶段共享状态。

    Returns:
        更新后的 gate 状态。"""
    try:
        (
            state.normal_tuple_dict_list_param_ir,
            state.normal_tuple_dict_list_consume_ir,
        ) = state.compile_externalized(
            state.tmp_path / "normal-tuple-dict-list-param-ir",
            state.normal_tuple_dict_list_parameter_source,
            "consume",
        )
        state.normal_tuple_dict_list_main_ir = _llvm_function_ir(
            state.normal_tuple_dict_list_param_ir, "main"
        )
        state.fill_tuple_dict_list_parameter_ir_checks(
            state.normal_tuple_dict_list_param_ir,
            state.normal_tuple_dict_list_consume_ir,
            state.normal_tuple_dict_list_main_ir,
            state.normal_tuple_dict_list_parameter_ir_checks,
        )
        state.checks[
            "normal_tuple_dict_list_parameter_ir_uses_external_declarations"
        ] = all(state.normal_tuple_dict_list_parameter_ir_checks.values())
        state.checks["normal_tuple_dict_list_parameter_ir_has_no_legacy_state"] = (
            _llvm_ir_has_no_legacy_state(state.normal_tuple_dict_list_param_ir)
        )
        state.checks["normal_tuple_dict_list_parameter_ir_has_no_call_exc_flag"] = (
            _llvm_ir_has_no_call_exc_flag(state.normal_tuple_dict_list_param_ir)
        )
    except compiler_gate_probe_errors() as exc:
        state.errors.append(
            "external lifecycle normal tuple-dict-list by-value parameter IR failed: "
            + f"{type(exc).__name__}: {exc}"
        )
    try:
        (
            state.unwind_tuple_dict_list_param_ir,
            state.unwind_tuple_dict_list_consume_ir,
        ) = state.compile_externalized(
            state.tmp_path / "unwind-tuple-dict-list-param-ir",
            state.unwind_tuple_dict_list_parameter_source,
            "consume",
        )
        state.unwind_tuple_dict_list_main_ir = _llvm_function_ir(
            state.unwind_tuple_dict_list_param_ir, "main"
        )
        state.fill_tuple_dict_list_parameter_ir_checks(
            state.unwind_tuple_dict_list_param_ir,
            state.unwind_tuple_dict_list_consume_ir,
            state.unwind_tuple_dict_list_main_ir,
            state.unwind_tuple_dict_list_parameter_ir_checks,
        )
        state.unwind_tuple_dict_list_parameter_ir_checks[
            "consume_invokes_throwing_helper"
        ] = _llvm_ir_has_invoke(state.unwind_tuple_dict_list_consume_ir, "i64", "fail")
        state.unwind_tuple_dict_list_parameter_ir_checks[
            "consume_has_cleanup_landing"
        ] = "function_cleanup_landing" in state.unwind_tuple_dict_list_consume_ir
        state.unwind_tuple_dict_list_parameter_ir_checks["consume_has_resume"] = (
            "resume {i8*, i32}" in state.unwind_tuple_dict_list_consume_ir
        )
        state.checks[
            "unwind_tuple_dict_list_parameter_ir_uses_external_declarations"
        ] = all(state.unwind_tuple_dict_list_parameter_ir_checks.values())
        state.checks["unwind_tuple_dict_list_parameter_ir_has_no_legacy_state"] = (
            _llvm_ir_has_no_legacy_state(state.unwind_tuple_dict_list_param_ir)
        )
        state.checks["unwind_tuple_dict_list_parameter_ir_has_no_call_exc_flag"] = (
            _llvm_ir_has_no_call_exc_flag(state.unwind_tuple_dict_list_param_ir)
        )
    except compiler_gate_probe_errors() as exc:
        state.errors.append(
            "external lifecycle unwind tuple-dict-list by-value parameter IR failed: "
            + f"{type(exc).__name__}: {exc}"
        )
    try:
        state.normal_array_ir, state.normal_array_scope_ir = state.compile_externalized(
            state.tmp_path / "normal-array-ir", state.normal_array_source
        )
        state.fill_array_ir_checks(
            state.normal_array_ir,
            state.normal_array_scope_ir,
            state.normal_array_ir_checks,
        )
        state.checks["normal_array_ir_uses_external_declarations"] = all(
            state.normal_array_ir_checks.values()
        )
        state.checks["normal_array_ir_has_no_legacy_state"] = (
            _llvm_ir_has_no_legacy_state(state.normal_array_ir)
        )
        state.checks["normal_array_ir_has_no_call_exc_flag"] = (
            _llvm_ir_has_no_call_exc_flag(state.normal_array_ir)
        )
    except compiler_gate_probe_errors() as exc:
        state.errors.append(
            f"external lifecycle normal array IR failed: {type(exc).__name__}: {exc}"
        )
    try:
        state.unwind_array_ir, state.unwind_array_scope_ir = state.compile_externalized(
            state.tmp_path / "unwind-array-ir", state.unwind_array_source
        )
        state.fill_array_ir_checks(
            state.unwind_array_ir,
            state.unwind_array_scope_ir,
            state.unwind_array_ir_checks,
        )
        state.unwind_array_ir_checks["scope_invokes_throwing_helper"] = (
            _llvm_ir_has_invoke(state.unwind_array_scope_ir, "i64", "fail")
        )
        state.unwind_array_ir_checks["scope_has_resume"] = (
            "resume {i8*, i32}" in state.unwind_array_scope_ir
        )
        state.checks["unwind_array_ir_uses_external_declarations"] = all(
            state.unwind_array_ir_checks.values()
        )
        state.checks["unwind_array_ir_has_no_legacy_state"] = (
            _llvm_ir_has_no_legacy_state(state.unwind_array_ir)
        )
        state.checks["unwind_array_ir_has_no_call_exc_flag"] = (
            _llvm_ir_has_no_call_exc_flag(state.unwind_array_ir)
        )
    except compiler_gate_probe_errors() as exc:
        state.errors.append(
            f"external lifecycle unwind array IR failed: {type(exc).__name__}: {exc}"
        )
    try:
        state.normal_array_param_ir, state.normal_array_consume_ir = (
            state.compile_externalized(
                state.tmp_path / "normal-array-param-ir",
                state.normal_array_parameter_source,
                "consume",
            )
        )
        state.normal_array_main_ir = _llvm_function_ir(
            state.normal_array_param_ir, "main"
        )
        state.fill_array_parameter_ir_checks(
            state.normal_array_param_ir,
            state.normal_array_consume_ir,
            state.normal_array_main_ir,
            state.normal_array_parameter_ir_checks,
        )
        state.checks["normal_array_parameter_ir_uses_external_declarations"] = all(
            state.normal_array_parameter_ir_checks.values()
        )
        state.checks["normal_array_parameter_ir_has_no_legacy_state"] = (
            _llvm_ir_has_no_legacy_state(state.normal_array_param_ir)
        )
        state.checks["normal_array_parameter_ir_has_no_call_exc_flag"] = (
            _llvm_ir_has_no_call_exc_flag(state.normal_array_param_ir)
        )
    except compiler_gate_probe_errors() as exc:
        state.errors.append(
            "external lifecycle normal array by-value parameter IR failed: "
            + f"{type(exc).__name__}: {exc}"
        )
    try:
        state.unwind_array_param_ir, state.unwind_array_consume_ir = (
            state.compile_externalized(
                state.tmp_path / "unwind-array-param-ir",
                state.unwind_array_parameter_source,
                "consume",
            )
        )
        state.unwind_array_main_ir = _llvm_function_ir(
            state.unwind_array_param_ir, "main"
        )
        state.fill_array_parameter_ir_checks(
            state.unwind_array_param_ir,
            state.unwind_array_consume_ir,
            state.unwind_array_main_ir,
            state.unwind_array_parameter_ir_checks,
        )
        state.unwind_array_parameter_ir_checks["consume_invokes_throwing_helper"] = (
            _llvm_ir_has_invoke(state.unwind_array_consume_ir, "i64", "fail")
        )
        state.unwind_array_parameter_ir_checks["consume_has_cleanup_landing"] = (
            "function_cleanup_landing" in state.unwind_array_consume_ir
        )
        state.unwind_array_parameter_ir_checks["consume_has_resume"] = (
            "resume {i8*, i32}" in state.unwind_array_consume_ir
        )
        state.checks["unwind_array_parameter_ir_uses_external_declarations"] = all(
            state.unwind_array_parameter_ir_checks.values()
        )
        state.checks["unwind_array_parameter_ir_has_no_legacy_state"] = (
            _llvm_ir_has_no_legacy_state(state.unwind_array_param_ir)
        )
        state.checks["unwind_array_parameter_ir_has_no_call_exc_flag"] = (
            _llvm_ir_has_no_call_exc_flag(state.unwind_array_param_ir)
        )
    except compiler_gate_probe_errors() as exc:
        state.errors.append(
            "external lifecycle unwind array by-value parameter IR failed: "
            + f"{type(exc).__name__}: {exc}"
        )
    try:
        state.normal_variant_param_ir, state.normal_variant_consume_ir = (
            state.compile_externalized(
                state.tmp_path / "normal-variant-param-ir",
                state.normal_variant_parameter_source,
                "consume",
            )
        )
        state.normal_variant_main_ir = _llvm_function_ir(
            state.normal_variant_param_ir, "main"
        )
        state.fill_variant_parameter_ir_checks(
            state.normal_variant_param_ir,
            state.normal_variant_consume_ir,
            state.normal_variant_main_ir,
            state.normal_variant_parameter_ir_checks,
        )
        state.checks["normal_variant_parameter_ir_uses_external_declarations"] = all(
            state.normal_variant_parameter_ir_checks.values()
        )
        state.checks["normal_variant_parameter_ir_has_no_legacy_state"] = (
            _llvm_ir_has_no_legacy_state(state.normal_variant_param_ir)
        )
        state.checks["normal_variant_parameter_ir_has_no_call_exc_flag"] = (
            _llvm_ir_has_no_call_exc_flag(state.normal_variant_param_ir)
        )
    except compiler_gate_probe_errors() as exc:
        state.errors.append(
            "external lifecycle normal variant by-value parameter IR failed: "
            + f"{type(exc).__name__}: {exc}"
        )
    try:
        state.unwind_variant_param_ir, state.unwind_variant_consume_ir = (
            state.compile_externalized(
                state.tmp_path / "unwind-variant-param-ir",
                state.unwind_variant_parameter_source,
                "consume",
            )
        )
        state.unwind_variant_main_ir = _llvm_function_ir(
            state.unwind_variant_param_ir, "main"
        )
        state.fill_variant_parameter_ir_checks(
            state.unwind_variant_param_ir,
            state.unwind_variant_consume_ir,
            state.unwind_variant_main_ir,
            state.unwind_variant_parameter_ir_checks,
        )
        state.unwind_variant_parameter_ir_checks["consume_invokes_throwing_helper"] = (
            _llvm_ir_has_invoke(state.unwind_variant_consume_ir, "i64", "fail")
        )
        state.unwind_variant_parameter_ir_checks["consume_has_cleanup_landing"] = (
            "function_cleanup_landing" in state.unwind_variant_consume_ir
        )
        state.unwind_variant_parameter_ir_checks["consume_has_resume"] = (
            "resume {i8*, i32}" in state.unwind_variant_consume_ir
        )
        state.checks["unwind_variant_parameter_ir_uses_external_declarations"] = all(
            state.unwind_variant_parameter_ir_checks.values()
        )
        state.checks["unwind_variant_parameter_ir_has_no_legacy_state"] = (
            _llvm_ir_has_no_legacy_state(state.unwind_variant_param_ir)
        )
        state.checks["unwind_variant_parameter_ir_has_no_call_exc_flag"] = (
            _llvm_ir_has_no_call_exc_flag(state.unwind_variant_param_ir)
        )
    except compiler_gate_probe_errors() as exc:
        state.errors.append(
            "external lifecycle unwind variant by-value parameter IR failed: "
            + f"{type(exc).__name__}: {exc}"
        )
    try:
        state.normal_variant_list_ir, state.normal_variant_list_scope_ir = (
            state.compile_externalized(
                state.tmp_path / "normal-variant-list-ir",
                state.normal_variant_list_source,
            )
        )
        state.fill_variant_list_ir_checks(
            state.normal_variant_list_ir,
            state.normal_variant_list_scope_ir,
            state.normal_variant_list_ir_checks,
        )
        state.checks["normal_variant_list_ir_uses_external_declarations"] = all(
            state.normal_variant_list_ir_checks.values()
        )
        state.checks["normal_variant_list_ir_has_no_legacy_state"] = (
            _llvm_ir_has_no_legacy_state(state.normal_variant_list_ir)
        )
        state.checks["normal_variant_list_ir_has_no_call_exc_flag"] = (
            _llvm_ir_has_no_call_exc_flag(state.normal_variant_list_ir)
        )
    except compiler_gate_probe_errors() as exc:
        state.errors.append(
            "external lifecycle normal variant-list scope-exit IR failed: "
            + f"{type(exc).__name__}: {exc}"
        )
    try:
        state.unwind_variant_list_ir, state.unwind_variant_list_scope_ir = (
            state.compile_externalized(
                state.tmp_path / "unwind-variant-list-ir",
                state.unwind_variant_list_source,
            )
        )
        state.fill_variant_list_ir_checks(
            state.unwind_variant_list_ir,
            state.unwind_variant_list_scope_ir,
            state.unwind_variant_list_ir_checks,
        )
        state.unwind_variant_list_ir_checks["scope_invokes_throwing_helper"] = (
            _llvm_ir_has_invoke(state.unwind_variant_list_scope_ir, "i64", "fail")
        )
        state.unwind_variant_list_ir_checks["scope_has_resume"] = (
            "resume {i8*, i32}" in state.unwind_variant_list_scope_ir
        )
        state.checks["unwind_variant_list_ir_uses_external_declarations"] = all(
            state.unwind_variant_list_ir_checks.values()
        )
        state.checks["unwind_variant_list_ir_has_no_legacy_state"] = (
            _llvm_ir_has_no_legacy_state(state.unwind_variant_list_ir)
        )
        state.checks["unwind_variant_list_ir_has_no_call_exc_flag"] = (
            _llvm_ir_has_no_call_exc_flag(state.unwind_variant_list_ir)
        )
    except compiler_gate_probe_errors() as exc:
        state.errors.append(
            "external lifecycle unwind variant-list scope-exit IR failed: "
            + f"{type(exc).__name__}: {exc}"
        )
