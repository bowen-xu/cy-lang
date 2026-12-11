"""A stage implementation for the compiler gate."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Protocol

from tools.compiler_gate_probe_contract import (
    compiler_gate_probe_errors,
)
from tools.compiler_gate_probe_contract import (
    llvm_function_has_no_arg_signature as _llvm_function_has_no_arg_signature,
)
from tools.compiler_gate_probe_contract import (
    llvm_function_ir as _llvm_function_ir,
)
from tools.compiler_gate_probe_contract import (
    llvm_ir_has_call as _llvm_ir_has_call,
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
from tools.compiler_gate_probe_contract import (
    llvm_reachable_cleanup_ir as _llvm_reachable_cleanup_ir,
)

__all__: list[str] = []


class _ExternalLifecycleWorkspaceState(Protocol):
    """Declare the state capability for the external lifecycle workspace-06 stage."""

    tmp_path: Path
    checks: dict[str, bool]
    errors: list[str]
    compile_externalized: Callable[[Path, str, str], tuple[str, str]]
    compile_dependency_module_global_lifecycle: Callable[[Path], tuple[str, str, str]]
    compile_dependency_module_global_rollback: Callable[[Path], tuple[str, str]]
    compile_dependency_module_global_container_lifecycle: Callable[[Path], tuple[str, str, str]]
    compile_dependency_module_global_container_rollback: Callable[[Path], tuple[str, str]]
    fill_parameter_ir_checks: Callable[[str, str, str, dict[str, bool]], None]
    fill_variant_list_parameter_ir_checks: Callable[[str, str, str, dict[str, bool]], None]
    normal_variant_list_parameter_source: str
    unwind_variant_list_parameter_source: str
    normal_parameter_source: str
    unwind_parameter_source: str
    normal_variant_list_parameter_ir_checks: dict[str, bool]
    unwind_variant_list_parameter_ir_checks: dict[str, bool]
    normal_parameter_ir_checks: dict[str, bool]
    unwind_parameter_ir_checks: dict[str, bool]
    dependency_module_global_lifecycle_ir_checks: dict[str, bool]
    dependency_module_global_rollback_ir_checks: dict[str, bool]
    dependency_module_global_container_lifecycle_ir_checks: dict[str, bool]
    dependency_module_global_container_rollback_ir_checks: dict[str, bool]
    normal_variant_list_param_ir: str
    normal_variant_list_consume_ir: str
    normal_variant_list_main_ir: str
    unwind_variant_list_param_ir: str
    unwind_variant_list_consume_ir: str
    unwind_variant_list_main_ir: str
    normal_param_ir: str
    normal_consume_ir: str
    normal_param_main_ir: str
    unwind_param_ir: str
    unwind_consume_ir: str
    unwind_param_main_ir: str
    dep_lifecycle_ir: str
    dep_init_ir: str
    dep_fini_ir: str
    rollback_ir: str
    rollback_init_ir: str
    container_ir: str
    container_init_ir: str
    container_fini_ir: str
    container_rollback_ir: str
    container_rollback_init_ir: str


def run(state: _ExternalLifecycleWorkspaceState) -> object:
    """Execute the current gate stage.

    Args:
        state: Shared state for the gate stage.

    Returns:
        Updated gate state.
    """
    try:
        state.normal_variant_list_param_ir, state.normal_variant_list_consume_ir = (
            state.compile_externalized(
                state.tmp_path / "normal-variant-list-param-ir",
                state.normal_variant_list_parameter_source,
                "consume",
            )
        )
        state.normal_variant_list_main_ir = _llvm_function_ir(
            state.normal_variant_list_param_ir, "main"
        )
        state.fill_variant_list_parameter_ir_checks(
            state.normal_variant_list_param_ir,
            state.normal_variant_list_consume_ir,
            state.normal_variant_list_main_ir,
            state.normal_variant_list_parameter_ir_checks,
        )
        state.checks["normal_variant_list_parameter_ir_uses_external_declarations"] = all(
            state.normal_variant_list_parameter_ir_checks.values()
        )
        state.checks["normal_variant_list_parameter_ir_has_no_legacy_state"] = (
            _llvm_ir_has_no_legacy_state(state.normal_variant_list_param_ir)
        )
        state.checks["normal_variant_list_parameter_ir_has_no_call_exc_flag"] = (
            _llvm_ir_has_no_call_exc_flag(state.normal_variant_list_param_ir)
        )
    except compiler_gate_probe_errors() as exc:
        state.errors.append(
            "external lifecycle normal variant-list by-value parameter IR failed: "
            + f"{type(exc).__name__}: {exc}"
        )
    try:
        state.unwind_variant_list_param_ir, state.unwind_variant_list_consume_ir = (
            state.compile_externalized(
                state.tmp_path / "unwind-variant-list-param-ir",
                state.unwind_variant_list_parameter_source,
                "consume",
            )
        )
        state.unwind_variant_list_main_ir = _llvm_function_ir(
            state.unwind_variant_list_param_ir, "main"
        )
        state.fill_variant_list_parameter_ir_checks(
            state.unwind_variant_list_param_ir,
            state.unwind_variant_list_consume_ir,
            state.unwind_variant_list_main_ir,
            state.unwind_variant_list_parameter_ir_checks,
        )
        state.unwind_variant_list_parameter_ir_checks["consume_invokes_throwing_helper"] = (
            _llvm_ir_has_invoke(state.unwind_variant_list_consume_ir, "i64", "fail")
        )
        state.unwind_variant_list_parameter_ir_checks["consume_has_cleanup_landing"] = (
            "function_cleanup_landing" in state.unwind_variant_list_consume_ir
        )
        state.unwind_variant_list_parameter_ir_checks["consume_has_resume"] = (
            "resume {i8*, i32}" in state.unwind_variant_list_consume_ir
        )
        state.checks["unwind_variant_list_parameter_ir_uses_external_declarations"] = all(
            state.unwind_variant_list_parameter_ir_checks.values()
        )
        state.checks["unwind_variant_list_parameter_ir_has_no_legacy_state"] = (
            _llvm_ir_has_no_legacy_state(state.unwind_variant_list_param_ir)
        )
        state.checks["unwind_variant_list_parameter_ir_has_no_call_exc_flag"] = (
            _llvm_ir_has_no_call_exc_flag(state.unwind_variant_list_param_ir)
        )
    except compiler_gate_probe_errors() as exc:
        state.errors.append(
            "external lifecycle unwind variant-list by-value parameter IR failed: "
            + f"{type(exc).__name__}: {exc}"
        )
    try:
        state.normal_param_ir, state.normal_consume_ir = state.compile_externalized(
            state.tmp_path / "normal-param-ir", state.normal_parameter_source, "consume"
        )
        state.normal_param_main_ir = _llvm_function_ir(state.normal_param_ir, "main")
        state.fill_parameter_ir_checks(
            state.normal_param_ir,
            state.normal_consume_ir,
            state.normal_param_main_ir,
            state.normal_parameter_ir_checks,
        )
        state.checks["normal_parameter_ir_uses_external_declarations"] = all(
            state.normal_parameter_ir_checks.values()
        )
        state.checks["normal_parameter_ir_has_no_legacy_state"] = _llvm_ir_has_no_legacy_state(
            state.normal_param_ir
        )
        state.checks["normal_parameter_ir_has_no_call_exc_flag"] = _llvm_ir_has_no_call_exc_flag(
            state.normal_param_ir
        )
    except compiler_gate_probe_errors() as exc:
        state.errors.append(
            "external lifecycle normal by-value parameter IR failed: "
            + f"{type(exc).__name__}: {exc}"
        )
    try:
        state.unwind_param_ir, state.unwind_consume_ir = state.compile_externalized(
            state.tmp_path / "unwind-param-ir", state.unwind_parameter_source, "consume"
        )
        state.unwind_param_main_ir = _llvm_function_ir(state.unwind_param_ir, "main")
        state.fill_parameter_ir_checks(
            state.unwind_param_ir,
            state.unwind_consume_ir,
            state.unwind_param_main_ir,
            state.unwind_parameter_ir_checks,
        )
        state.unwind_parameter_ir_checks["consume_invokes_throwing_helper"] = _llvm_ir_has_invoke(
            state.unwind_consume_ir, "i64", "fail"
        )
        state.unwind_parameter_ir_checks["consume_has_cleanup_landing"] = (
            "function_cleanup_landing" in state.unwind_consume_ir
        )
        state.unwind_parameter_ir_checks["consume_has_resume"] = (
            "resume {i8*, i32}" in state.unwind_consume_ir
        )
        state.checks["unwind_parameter_ir_uses_external_declarations"] = all(
            state.unwind_parameter_ir_checks.values()
        )
        state.checks["unwind_parameter_ir_has_no_legacy_state"] = _llvm_ir_has_no_legacy_state(
            state.unwind_param_ir
        )
        state.checks["unwind_parameter_ir_has_no_call_exc_flag"] = _llvm_ir_has_no_call_exc_flag(
            state.unwind_param_ir
        )
    except compiler_gate_probe_errors() as exc:
        state.errors.append(
            "external lifecycle unwind by-value parameter IR failed: "
            + f"{type(exc).__name__}: {exc}"
        )
    try:
        state.dep_lifecycle_ir, state.dep_init_ir, state.dep_fini_ir = (
            state.compile_dependency_module_global_lifecycle(
                state.tmp_path / "dependency-lifecycle-ir"
            )
        )
        state.dependency_module_global_lifecycle_ir_checks["has_module_init"] = bool(
            state.dep_init_ir
        )
        state.dependency_module_global_lifecycle_ir_checks["has_module_fini"] = bool(
            state.dep_fini_ir
        )
        state.dependency_module_global_lifecycle_ir_checks["init_has_clean_signature"] = (
            _llvm_function_has_no_arg_signature(state.dep_init_ir, "void", "__cy_module_init")
        )
        state.dependency_module_global_lifecycle_ir_checks["init_has_personality"] = (
            "personality" in state.dep_init_ir
        )
        state.dependency_module_global_lifecycle_ir_checks["init_invokes_global_constructor"] = (
            _llvm_ir_has_invoke(state.dep_init_ir, "void", "Box____init__")
        )
        state.dependency_module_global_lifecycle_ir_checks["init_has_cleanup_landing"] = (
            "module_global_ctor_cleanup_landing" in state.dep_init_ir
        )
        state.dependency_module_global_lifecycle_ir_checks["init_resumes_on_unwind"] = (
            "resume {i8*, i32}" in state.dep_init_ir
        )
        state.dependency_module_global_lifecycle_ir_checks["fini_calls_global_destructor"] = (
            _llvm_ir_has_call(state.dep_fini_ir, "void", "Box____del__")
        )
        state.dependency_module_global_lifecycle_ir_checks["fini_has_clean_signature"] = (
            _llvm_function_has_no_arg_signature(state.dep_fini_ir, "void", "__cy_module_fini")
        )
        state.checks["dependency_module_global_lifecycle_ir_has_no_legacy_state"] = (
            _llvm_ir_has_no_legacy_state(state.dep_lifecycle_ir)
        )
        state.checks["dependency_module_global_lifecycle_ir_has_no_call_exc_flag"] = (
            _llvm_ir_has_no_call_exc_flag(state.dep_lifecycle_ir)
        )
    except compiler_gate_probe_errors() as exc:
        state.errors.append(
            "external lifecycle dependency module-global IR failed: "
            + f"{type(exc).__name__}: {exc}"
        )
    try:
        state.rollback_ir, state.rollback_init_ir = state.compile_dependency_module_global_rollback(
            state.tmp_path / "dependency-rollback-ir"
        )
        state.dependency_module_global_rollback_ir_checks["has_module_init"] = bool(
            state.rollback_init_ir
        )
        state.dependency_module_global_rollback_ir_checks["init_has_clean_signature"] = (
            _llvm_function_has_no_arg_signature(state.rollback_init_ir, "void", "__cy_module_init")
        )
        state.dependency_module_global_rollback_ir_checks["init_has_personality"] = (
            "personality" in state.rollback_init_ir
        )
        state.dependency_module_global_rollback_ir_checks["init_invokes_first_constructor"] = (
            _llvm_ir_has_invoke(state.rollback_init_ir, "void", "Box____init__")
        )
        state.dependency_module_global_rollback_ir_checks["init_invokes_throwing_constructor"] = (
            _llvm_ir_has_invoke(state.rollback_init_ir, "void", "Fails____init__")
        )
        state.dependency_module_global_rollback_ir_checks["init_has_cleanup_landing"] = (
            "module_global_ctor_cleanup_landing" in state.rollback_init_ir
        )
        state.dependency_module_global_rollback_ir_checks["init_cleanup_calls_first_destructor"] = (
            _llvm_ir_has_call(state.rollback_init_ir, "void", "Box____del__")
        )
        state.dependency_module_global_rollback_ir_checks["init_resumes_on_unwind"] = (
            "resume {i8*, i32}" in state.rollback_init_ir
        )
        state.checks["dependency_module_global_rollback_ir_has_no_legacy_state"] = (
            _llvm_ir_has_no_legacy_state(state.rollback_ir)
        )
        state.checks["dependency_module_global_rollback_ir_has_no_call_exc_flag"] = (
            _llvm_ir_has_no_call_exc_flag(state.rollback_ir)
        )
    except compiler_gate_probe_errors() as exc:
        state.errors.append(
            "external lifecycle dependency module-global rollback IR failed: "
            + f"{type(exc).__name__}: {exc}"
        )
    try:
        state.container_ir, state.container_init_ir, state.container_fini_ir = (
            state.compile_dependency_module_global_container_lifecycle(
                state.tmp_path / "dependency-container-lifecycle-ir"
            )
        )
        state.dependency_module_global_container_lifecycle_ir_checks["has_module_init"] = bool(
            state.container_init_ir
        )
        state.dependency_module_global_container_lifecycle_ir_checks["has_module_fini"] = bool(
            state.container_fini_ir
        )
        state.dependency_module_global_container_lifecycle_ir_checks["init_has_clean_signature"] = (
            _llvm_function_has_no_arg_signature(state.container_init_ir, "void", "__cy_module_init")
        )
        state.dependency_module_global_container_lifecycle_ir_checks["fini_has_clean_signature"] = (
            _llvm_function_has_no_arg_signature(state.container_fini_ir, "void", "__cy_module_fini")
        )
        state.dependency_module_global_container_lifecycle_ir_checks[
            "fini_calls_element_destructor"
        ] = _llvm_ir_has_call(
            _llvm_reachable_cleanup_ir(state.container_ir, state.container_fini_ir),
            "void",
            "Box____del__",
        ) or _llvm_ir_has_invoke(
            _llvm_reachable_cleanup_ir(state.container_ir, state.container_fini_ir),
            "void",
            "Box____del__",
        )
        state.dependency_module_global_container_lifecycle_ir_checks["fini_frees_global_list"] = (
            _llvm_ir_has_call(_llvm_reachable_cleanup_ir(state.container_ir, state.container_fini_ir), "void", "cy_list_free")
        )
        state.checks["dependency_module_global_container_lifecycle_ir_has_no_legacy_state"] = (
            _llvm_ir_has_no_legacy_state(state.container_ir)
        )
        state.checks["dependency_module_global_container_lifecycle_ir_has_no_call_exc_flag"] = (
            _llvm_ir_has_no_call_exc_flag(state.container_ir)
        )
    except compiler_gate_probe_errors() as exc:
        state.errors.append(
            "external lifecycle dependency module-global container lifecycle IR failed: "
            + f"{type(exc).__name__}: {exc}"
        )
    try:
        state.container_rollback_ir, state.container_rollback_init_ir = (
            state.compile_dependency_module_global_container_rollback(
                state.tmp_path / "dependency-container-rollback-ir"
            )
        )
        state.dependency_module_global_container_rollback_ir_checks["has_module_init"] = bool(
            state.container_rollback_init_ir
        )
        state.dependency_module_global_container_rollback_ir_checks["init_has_clean_signature"] = (
            _llvm_function_has_no_arg_signature(
                state.container_rollback_init_ir, "void", "__cy_module_init"
            )
        )
        state.dependency_module_global_container_rollback_ir_checks["init_has_personality"] = (
            "personality" in state.container_rollback_init_ir
        )
        state.dependency_module_global_container_rollback_ir_checks[
            "init_invokes_throwing_constructor"
        ] = _llvm_ir_has_invoke(state.container_rollback_init_ir, "void", "Fails____init__")
        state.dependency_module_global_container_rollback_ir_checks["init_has_cleanup_landing"] = (
            "module_global_ctor_cleanup_landing" in state.container_rollback_init_ir
        )
        state.dependency_module_global_container_rollback_ir_checks[
            "init_cleanup_calls_element_destructor"
        ] = _llvm_ir_has_call(
            _llvm_reachable_cleanup_ir(
                state.container_rollback_ir, state.container_rollback_init_ir
            ),
            "void",
            "Box____del__",
        ) or _llvm_ir_has_invoke(
            _llvm_reachable_cleanup_ir(
                state.container_rollback_ir, state.container_rollback_init_ir
            ),
            "void",
            "Box____del__",
        )
        state.dependency_module_global_container_rollback_ir_checks[
            "init_cleanup_frees_global_list"
        ] = _llvm_ir_has_call(_llvm_reachable_cleanup_ir(state.container_rollback_ir, state.container_rollback_init_ir), "void", "cy_list_free")
        state.dependency_module_global_container_rollback_ir_checks["init_resumes_on_unwind"] = (
            "resume {i8*, i32}" in state.container_rollback_init_ir
        )
        state.checks["dependency_module_global_container_rollback_ir_has_no_legacy_state"] = (
            _llvm_ir_has_no_legacy_state(state.container_rollback_ir)
        )
        state.checks["dependency_module_global_container_rollback_ir_has_no_call_exc_flag"] = (
            _llvm_ir_has_no_call_exc_flag(state.container_rollback_ir)
        )
    except compiler_gate_probe_errors() as exc:
        state.errors.append(
            "external lifecycle dependency module-global container rollback IR failed: "
            + f"{type(exc).__name__}: {exc}"
        )
