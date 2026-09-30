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
    """声明 external lifecycle workspace-04 阶段的 state 能力。"""

    tmp_path: Path
    checks: dict[str, bool]
    errors: list[str]
    compile_externalized: _CompileExternalized
    fill_dict_variant_list_ir_checks: _IrChecks
    fill_dict_variant_list_parameter_ir_checks: _ParameterIrChecks
    fill_tuple_dict_list_ir_checks: _IrChecks
    fill_tuple_set_ir_checks: _IrChecks
    fill_tuple_set_parameter_ir_checks: _ParameterIrChecks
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
    normal_dict_variant_list_ir_checks: dict[str, bool]
    unwind_dict_variant_list_ir_checks: dict[str, bool]
    normal_dict_variant_list_parameter_ir_checks: dict[str, bool]
    unwind_dict_variant_list_parameter_ir_checks: dict[str, bool]
    normal_tuple_set_ir_checks: dict[str, bool]
    unwind_tuple_set_ir_checks: dict[str, bool]
    normal_tuple_set_parameter_ir_checks: dict[str, bool]
    unwind_tuple_set_parameter_ir_checks: dict[str, bool]
    normal_tuple_dict_list_ir_checks: dict[str, bool]
    unwind_tuple_dict_list_ir_checks: dict[str, bool]

    normal_dict_variant_list_ir: str
    normal_dict_variant_list_scope_ir: str
    normal_dict_variant_list_param_ir: str
    normal_dict_variant_list_consume_ir: str
    normal_dict_variant_list_main_ir: str
    unwind_dict_variant_list_ir: str
    unwind_dict_variant_list_scope_ir: str
    unwind_dict_variant_list_param_ir: str
    unwind_dict_variant_list_consume_ir: str
    unwind_dict_variant_list_main_ir: str
    normal_tuple_set_ir: str
    normal_tuple_set_scope_ir: str
    normal_tuple_set_param_ir: str
    normal_tuple_set_consume_ir: str
    normal_tuple_set_main_ir: str
    unwind_tuple_set_ir: str
    unwind_tuple_set_scope_ir: str
    unwind_tuple_set_param_ir: str
    unwind_tuple_set_consume_ir: str
    unwind_tuple_set_main_ir: str
    normal_tuple_dict_list_ir: str
    normal_tuple_dict_list_scope_ir: str
    unwind_tuple_dict_list_ir: str
    unwind_tuple_dict_list_scope_ir: str


def run(state: _ExternalLifecycleWorkspaceState) -> object:
    """执行当前 gate 阶段。

    Args:
        state: gate 阶段共享状态。

    Returns:
        更新后的 gate 状态。"""
    try:
        state.normal_dict_variant_list_ir, state.normal_dict_variant_list_scope_ir = (
            state.compile_externalized(
                state.tmp_path / "normal-dict-variant-list-ir",
                state.normal_dict_variant_list_source,
            )
        )
        state.fill_dict_variant_list_ir_checks(
            state.normal_dict_variant_list_ir,
            state.normal_dict_variant_list_scope_ir,
            state.normal_dict_variant_list_ir_checks,
        )
        state.checks["normal_dict_variant_list_ir_uses_external_declarations"] = all(
            state.normal_dict_variant_list_ir_checks.values()
        )
        state.checks["normal_dict_variant_list_ir_has_no_legacy_state"] = (
            _llvm_ir_has_no_legacy_state(state.normal_dict_variant_list_ir)
        )
        state.checks["normal_dict_variant_list_ir_has_no_call_exc_flag"] = (
            _llvm_ir_has_no_call_exc_flag(state.normal_dict_variant_list_ir)
        )
    except compiler_gate_probe_errors() as exc:
        state.errors.append(
            "external lifecycle normal dict-variant-list IR failed: "
            + f"{type(exc).__name__}: {exc}"
        )
    try:
        state.unwind_dict_variant_list_ir, state.unwind_dict_variant_list_scope_ir = (
            state.compile_externalized(
                state.tmp_path / "unwind-dict-variant-list-ir",
                state.unwind_dict_variant_list_source,
            )
        )
        state.fill_dict_variant_list_ir_checks(
            state.unwind_dict_variant_list_ir,
            state.unwind_dict_variant_list_scope_ir,
            state.unwind_dict_variant_list_ir_checks,
        )
        state.unwind_dict_variant_list_ir_checks["scope_invokes_throwing_helper"] = (
            _llvm_ir_has_invoke(state.unwind_dict_variant_list_scope_ir, "i64", "fail")
        )
        state.unwind_dict_variant_list_ir_checks["scope_has_resume"] = (
            "resume {i8*, i32}" in state.unwind_dict_variant_list_scope_ir
        )
        state.checks["unwind_dict_variant_list_ir_uses_external_declarations"] = all(
            state.unwind_dict_variant_list_ir_checks.values()
        )
        state.checks["unwind_dict_variant_list_ir_has_no_legacy_state"] = (
            _llvm_ir_has_no_legacy_state(state.unwind_dict_variant_list_ir)
        )
        state.checks["unwind_dict_variant_list_ir_has_no_call_exc_flag"] = (
            _llvm_ir_has_no_call_exc_flag(state.unwind_dict_variant_list_ir)
        )
    except compiler_gate_probe_errors() as exc:
        state.errors.append(
            "external lifecycle unwind dict-variant-list IR failed: "
            + f"{type(exc).__name__}: {exc}"
        )
    try:
        (
            state.normal_dict_variant_list_param_ir,
            state.normal_dict_variant_list_consume_ir,
        ) = state.compile_externalized(
            state.tmp_path / "normal-dict-variant-list-param-ir",
            state.normal_dict_variant_list_parameter_source,
            "consume",
        )
        state.normal_dict_variant_list_main_ir = _llvm_function_ir(
            state.normal_dict_variant_list_param_ir, "main"
        )
        state.fill_dict_variant_list_parameter_ir_checks(
            state.normal_dict_variant_list_param_ir,
            state.normal_dict_variant_list_consume_ir,
            state.normal_dict_variant_list_main_ir,
            state.normal_dict_variant_list_parameter_ir_checks,
        )
        state.checks[
            "normal_dict_variant_list_parameter_ir_uses_external_declarations"
        ] = all(state.normal_dict_variant_list_parameter_ir_checks.values())
        state.checks["normal_dict_variant_list_parameter_ir_has_no_legacy_state"] = (
            _llvm_ir_has_no_legacy_state(state.normal_dict_variant_list_param_ir)
        )
        state.checks["normal_dict_variant_list_parameter_ir_has_no_call_exc_flag"] = (
            _llvm_ir_has_no_call_exc_flag(state.normal_dict_variant_list_param_ir)
        )
    except compiler_gate_probe_errors() as exc:
        state.errors.append(
            "external lifecycle normal dict-variant-list by-value parameter IR failed: "
            + f"{type(exc).__name__}: {exc}"
        )
    try:
        (
            state.unwind_dict_variant_list_param_ir,
            state.unwind_dict_variant_list_consume_ir,
        ) = state.compile_externalized(
            state.tmp_path / "unwind-dict-variant-list-param-ir",
            state.unwind_dict_variant_list_parameter_source,
            "consume",
        )
        state.unwind_dict_variant_list_main_ir = _llvm_function_ir(
            state.unwind_dict_variant_list_param_ir, "main"
        )
        state.fill_dict_variant_list_parameter_ir_checks(
            state.unwind_dict_variant_list_param_ir,
            state.unwind_dict_variant_list_consume_ir,
            state.unwind_dict_variant_list_main_ir,
            state.unwind_dict_variant_list_parameter_ir_checks,
        )
        state.unwind_dict_variant_list_parameter_ir_checks[
            "consume_invokes_throwing_helper"
        ] = _llvm_ir_has_invoke(
            state.unwind_dict_variant_list_consume_ir, "i64", "fail"
        )
        state.unwind_dict_variant_list_parameter_ir_checks[
            "consume_has_cleanup_landing"
        ] = "function_cleanup_landing" in state.unwind_dict_variant_list_consume_ir
        state.unwind_dict_variant_list_parameter_ir_checks["consume_has_resume"] = (
            "resume {i8*, i32}" in state.unwind_dict_variant_list_consume_ir
        )
        state.checks[
            "unwind_dict_variant_list_parameter_ir_uses_external_declarations"
        ] = all(state.unwind_dict_variant_list_parameter_ir_checks.values())
        state.checks["unwind_dict_variant_list_parameter_ir_has_no_legacy_state"] = (
            _llvm_ir_has_no_legacy_state(state.unwind_dict_variant_list_param_ir)
        )
        state.checks["unwind_dict_variant_list_parameter_ir_has_no_call_exc_flag"] = (
            _llvm_ir_has_no_call_exc_flag(state.unwind_dict_variant_list_param_ir)
        )
    except compiler_gate_probe_errors() as exc:
        state.errors.append(
            "external lifecycle unwind dict-variant-list by-value parameter IR failed: "
            + f"{type(exc).__name__}: {exc}"
        )
    try:
        state.normal_tuple_set_ir, state.normal_tuple_set_scope_ir = (
            state.compile_externalized(
                state.tmp_path / "normal-tuple-set-ir", state.normal_tuple_set_source
            )
        )
        state.fill_tuple_set_ir_checks(
            state.normal_tuple_set_ir,
            state.normal_tuple_set_scope_ir,
            state.normal_tuple_set_ir_checks,
        )
        state.checks["normal_tuple_set_ir_uses_external_declarations"] = all(
            state.normal_tuple_set_ir_checks.values()
        )
        state.checks["normal_tuple_set_ir_has_no_legacy_state"] = (
            _llvm_ir_has_no_legacy_state(state.normal_tuple_set_ir)
        )
        state.checks["normal_tuple_set_ir_has_no_call_exc_flag"] = (
            _llvm_ir_has_no_call_exc_flag(state.normal_tuple_set_ir)
        )
    except compiler_gate_probe_errors() as exc:
        state.errors.append(
            "external lifecycle normal tuple-set IR failed: "
            + f"{type(exc).__name__}: {exc}"
        )
    try:
        state.unwind_tuple_set_ir, state.unwind_tuple_set_scope_ir = (
            state.compile_externalized(
                state.tmp_path / "unwind-tuple-set-ir", state.unwind_tuple_set_source
            )
        )
        state.fill_tuple_set_ir_checks(
            state.unwind_tuple_set_ir,
            state.unwind_tuple_set_scope_ir,
            state.unwind_tuple_set_ir_checks,
        )
        state.unwind_tuple_set_ir_checks["scope_invokes_throwing_helper"] = (
            _llvm_ir_has_invoke(state.unwind_tuple_set_scope_ir, "i64", "fail")
        )
        state.unwind_tuple_set_ir_checks["scope_has_resume"] = (
            "resume {i8*, i32}" in state.unwind_tuple_set_scope_ir
        )
        state.checks["unwind_tuple_set_ir_uses_external_declarations"] = all(
            state.unwind_tuple_set_ir_checks.values()
        )
        state.checks["unwind_tuple_set_ir_has_no_legacy_state"] = (
            _llvm_ir_has_no_legacy_state(state.unwind_tuple_set_ir)
        )
        state.checks["unwind_tuple_set_ir_has_no_call_exc_flag"] = (
            _llvm_ir_has_no_call_exc_flag(state.unwind_tuple_set_ir)
        )
    except compiler_gate_probe_errors() as exc:
        state.errors.append(
            "external lifecycle unwind tuple-set IR failed: "
            + f"{type(exc).__name__}: {exc}"
        )
    try:
        state.normal_tuple_set_param_ir, state.normal_tuple_set_consume_ir = (
            state.compile_externalized(
                state.tmp_path / "normal-tuple-set-param-ir",
                state.normal_tuple_set_parameter_source,
                "consume",
            )
        )
        state.normal_tuple_set_main_ir = _llvm_function_ir(
            state.normal_tuple_set_param_ir, "main"
        )
        state.fill_tuple_set_parameter_ir_checks(
            state.normal_tuple_set_param_ir,
            state.normal_tuple_set_consume_ir,
            state.normal_tuple_set_main_ir,
            state.normal_tuple_set_parameter_ir_checks,
        )
        state.checks["normal_tuple_set_parameter_ir_uses_external_declarations"] = all(
            state.normal_tuple_set_parameter_ir_checks.values()
        )
        state.checks["normal_tuple_set_parameter_ir_has_no_legacy_state"] = (
            _llvm_ir_has_no_legacy_state(state.normal_tuple_set_param_ir)
        )
        state.checks["normal_tuple_set_parameter_ir_has_no_call_exc_flag"] = (
            _llvm_ir_has_no_call_exc_flag(state.normal_tuple_set_param_ir)
        )
    except compiler_gate_probe_errors() as exc:
        state.errors.append(
            "external lifecycle normal tuple-set by-value parameter IR failed: "
            + f"{type(exc).__name__}: {exc}"
        )
    try:
        state.unwind_tuple_set_param_ir, state.unwind_tuple_set_consume_ir = (
            state.compile_externalized(
                state.tmp_path / "unwind-tuple-set-param-ir",
                state.unwind_tuple_set_parameter_source,
                "consume",
            )
        )
        state.unwind_tuple_set_main_ir = _llvm_function_ir(
            state.unwind_tuple_set_param_ir, "main"
        )
        state.fill_tuple_set_parameter_ir_checks(
            state.unwind_tuple_set_param_ir,
            state.unwind_tuple_set_consume_ir,
            state.unwind_tuple_set_main_ir,
            state.unwind_tuple_set_parameter_ir_checks,
        )
        state.unwind_tuple_set_parameter_ir_checks[
            "consume_invokes_throwing_helper"
        ] = _llvm_ir_has_invoke(state.unwind_tuple_set_consume_ir, "i64", "fail")
        state.unwind_tuple_set_parameter_ir_checks["consume_has_cleanup_landing"] = (
            "function_cleanup_landing" in state.unwind_tuple_set_consume_ir
        )
        state.unwind_tuple_set_parameter_ir_checks["consume_has_resume"] = (
            "resume {i8*, i32}" in state.unwind_tuple_set_consume_ir
        )
        state.checks["unwind_tuple_set_parameter_ir_uses_external_declarations"] = all(
            state.unwind_tuple_set_parameter_ir_checks.values()
        )
        state.checks["unwind_tuple_set_parameter_ir_has_no_legacy_state"] = (
            _llvm_ir_has_no_legacy_state(state.unwind_tuple_set_param_ir)
        )
        state.checks["unwind_tuple_set_parameter_ir_has_no_call_exc_flag"] = (
            _llvm_ir_has_no_call_exc_flag(state.unwind_tuple_set_param_ir)
        )
    except compiler_gate_probe_errors() as exc:
        state.errors.append(
            "external lifecycle unwind tuple-set by-value parameter IR failed: "
            + f"{type(exc).__name__}: {exc}"
        )
    try:
        state.normal_tuple_dict_list_ir, state.normal_tuple_dict_list_scope_ir = (
            state.compile_externalized(
                state.tmp_path / "normal-tuple-dict-list-ir",
                state.normal_tuple_dict_list_source,
            )
        )
        state.fill_tuple_dict_list_ir_checks(
            state.normal_tuple_dict_list_ir,
            state.normal_tuple_dict_list_scope_ir,
            state.normal_tuple_dict_list_ir_checks,
        )
        state.checks["normal_tuple_dict_list_ir_uses_external_declarations"] = all(
            state.normal_tuple_dict_list_ir_checks.values()
        )
        state.checks["normal_tuple_dict_list_ir_has_no_legacy_state"] = (
            _llvm_ir_has_no_legacy_state(state.normal_tuple_dict_list_ir)
        )
        state.checks["normal_tuple_dict_list_ir_has_no_call_exc_flag"] = (
            _llvm_ir_has_no_call_exc_flag(state.normal_tuple_dict_list_ir)
        )
    except compiler_gate_probe_errors() as exc:
        state.errors.append(
            "external lifecycle normal tuple-dict-list IR failed: "
            + f"{type(exc).__name__}: {exc}"
        )
    try:
        state.unwind_tuple_dict_list_ir, state.unwind_tuple_dict_list_scope_ir = (
            state.compile_externalized(
                state.tmp_path / "unwind-tuple-dict-list-ir",
                state.unwind_tuple_dict_list_source,
            )
        )
        state.fill_tuple_dict_list_ir_checks(
            state.unwind_tuple_dict_list_ir,
            state.unwind_tuple_dict_list_scope_ir,
            state.unwind_tuple_dict_list_ir_checks,
        )
        state.unwind_tuple_dict_list_ir_checks["scope_invokes_throwing_helper"] = (
            _llvm_ir_has_invoke(state.unwind_tuple_dict_list_scope_ir, "i64", "fail")
        )
        state.unwind_tuple_dict_list_ir_checks["scope_has_resume"] = (
            "resume {i8*, i32}" in state.unwind_tuple_dict_list_scope_ir
        )
        state.checks["unwind_tuple_dict_list_ir_uses_external_declarations"] = all(
            state.unwind_tuple_dict_list_ir_checks.values()
        )
        state.checks["unwind_tuple_dict_list_ir_has_no_legacy_state"] = (
            _llvm_ir_has_no_legacy_state(state.unwind_tuple_dict_list_ir)
        )
        state.checks["unwind_tuple_dict_list_ir_has_no_call_exc_flag"] = (
            _llvm_ir_has_no_call_exc_flag(state.unwind_tuple_dict_list_ir)
        )
    except compiler_gate_probe_errors() as exc:
        state.errors.append(
            "external lifecycle unwind tuple-dict-list IR failed: "
            + f"{type(exc).__name__}: {exc}"
        )
