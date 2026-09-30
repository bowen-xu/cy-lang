"""编译器 gate 的一个阶段实现。"""

from __future__ import annotations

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
from tools.compiler_gate_state import CompilerGateState

__all__: list[str] = []


def run(state: CompilerGateState) -> object:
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
