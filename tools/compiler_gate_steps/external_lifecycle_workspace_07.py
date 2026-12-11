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
    """Declare the state capability for the external lifecycle workspace-07 stage."""

    tmp_path: Path
    checks: dict[str, bool]
    errors: list[str]
    compile_dependency_module_global_dict_list_lifecycle: Callable[[Path], tuple[str, str, str]]
    compile_dependency_module_global_dict_list_rollback: Callable[[Path], tuple[str, str]]
    compile_dependency_module_global_variant_list_lifecycle: Callable[[Path], tuple[str, str, str]]
    compile_dependency_module_global_variant_list_rollback: Callable[[Path], tuple[str, str]]
    compile_dependency_module_global_array_list_lifecycle: Callable[[Path], tuple[str, str, str]]
    compile_dependency_module_global_array_list_rollback: Callable[[Path], tuple[str, str]]
    dependency_module_global_dict_list_lifecycle_ir_checks: dict[str, bool]
    dependency_module_global_dict_list_rollback_ir_checks: dict[str, bool]
    dependency_module_global_variant_list_lifecycle_ir_checks: dict[str, bool]
    dependency_module_global_variant_list_rollback_ir_checks: dict[str, bool]
    dependency_module_global_array_list_lifecycle_ir_checks: dict[str, bool]
    dependency_module_global_array_list_rollback_ir_checks: dict[str, bool]
    dict_list_ir: str
    dict_list_init_ir: str
    dict_list_fini_ir: str
    dict_list_rollback_ir: str
    dict_list_rollback_init_ir: str
    variant_list_ir: str
    variant_list_init_ir: str
    variant_list_fini_ir: str
    variant_list_rollback_ir: str
    variant_list_rollback_init_ir: str
    array_list_ir: str
    array_list_init_ir: str
    array_list_fini_ir: str
    array_list_rollback_ir: str
    array_list_rollback_init_ir: str


def run(state: _ExternalLifecycleWorkspaceState) -> object:
    """Execute the current gate stage.

    Args:
        state: Shared state for the gate stage.

    Returns:
        Updated gate state.
    """
    try:
        state.dict_list_ir, state.dict_list_init_ir, state.dict_list_fini_ir = (
            state.compile_dependency_module_global_dict_list_lifecycle(
                state.tmp_path / "dependency-dict-list-lifecycle-ir"
            )
        )
        state.dependency_module_global_dict_list_lifecycle_ir_checks["has_module_init"] = bool(
            state.dict_list_init_ir
        )
        state.dependency_module_global_dict_list_lifecycle_ir_checks["has_module_fini"] = bool(
            state.dict_list_fini_ir
        )
        state.dependency_module_global_dict_list_lifecycle_ir_checks["init_has_clean_signature"] = (
            _llvm_function_has_no_arg_signature(state.dict_list_init_ir, "void", "__cy_module_init")
        )
        state.dependency_module_global_dict_list_lifecycle_ir_checks["fini_has_clean_signature"] = (
            _llvm_function_has_no_arg_signature(state.dict_list_fini_ir, "void", "__cy_module_fini")
        )
        state.dependency_module_global_dict_list_lifecycle_ir_checks["fini_uses_list_dtor"] = (
            "__cy_list_dtor_" in _llvm_reachable_cleanup_ir(state.dict_list_ir, state.dict_list_fini_ir)
        )
        state.dependency_module_global_dict_list_lifecycle_ir_checks["fini_frees_global_dict"] = (
            _llvm_ir_has_call(_llvm_reachable_cleanup_ir(state.dict_list_ir, state.dict_list_fini_ir), "void", "cy_dict_free")
        )
        state.dependency_module_global_dict_list_lifecycle_ir_checks[
            "module_ir_calls_element_destructor"
        ] = _llvm_ir_has_call(state.dict_list_ir, "void", "Box____del__") or _llvm_ir_has_invoke(
            state.dict_list_ir, "void", "Box____del__"
        )
        state.dependency_module_global_dict_list_lifecycle_ir_checks[
            "module_ir_frees_inner_list"
        ] = _llvm_ir_has_call(state.dict_list_ir, "void", "cy_list_free")
        state.checks["dependency_module_global_dict_list_lifecycle_ir_has_no_legacy_state"] = (
            _llvm_ir_has_no_legacy_state(state.dict_list_ir)
        )
        state.checks["dependency_module_global_dict_list_lifecycle_ir_has_no_call_exc_flag"] = (
            _llvm_ir_has_no_call_exc_flag(state.dict_list_ir)
        )
    except compiler_gate_probe_errors() as exc:
        state.errors.append(
            "external lifecycle dependency module-global dict-list lifecycle IR failed: "
            + f"{type(exc).__name__}: {exc}"
        )
    try:
        state.dict_list_rollback_ir, state.dict_list_rollback_init_ir = (
            state.compile_dependency_module_global_dict_list_rollback(
                state.tmp_path / "dependency-dict-list-rollback-ir"
            )
        )
        state.dependency_module_global_dict_list_rollback_ir_checks["has_module_init"] = bool(
            state.dict_list_rollback_init_ir
        )
        state.dependency_module_global_dict_list_rollback_ir_checks["init_has_clean_signature"] = (
            _llvm_function_has_no_arg_signature(
                state.dict_list_rollback_init_ir, "void", "__cy_module_init"
            )
        )
        state.dependency_module_global_dict_list_rollback_ir_checks["init_has_personality"] = (
            "personality" in state.dict_list_rollback_init_ir
        )
        state.dependency_module_global_dict_list_rollback_ir_checks[
            "init_invokes_throwing_constructor"
        ] = _llvm_ir_has_invoke(state.dict_list_rollback_init_ir, "void", "Fails____init__")
        state.dependency_module_global_dict_list_rollback_ir_checks["init_has_cleanup_landing"] = (
            "module_global_ctor_cleanup_landing" in state.dict_list_rollback_init_ir
        )
        state.dependency_module_global_dict_list_rollback_ir_checks[
            "init_cleanup_uses_list_dtor"
        ] = "__cy_list_dtor_" in _llvm_reachable_cleanup_ir(state.dict_list_rollback_ir, state.dict_list_rollback_init_ir)
        state.dependency_module_global_dict_list_rollback_ir_checks[
            "init_cleanup_frees_global_dict"
        ] = _llvm_ir_has_call(
            _llvm_reachable_cleanup_ir(
                state.dict_list_rollback_ir, state.dict_list_rollback_init_ir
            ),
            "void",
            "cy_dict_free",
        ) or _llvm_ir_has_call(
            _llvm_reachable_cleanup_ir(
                state.dict_list_rollback_ir, state.dict_list_rollback_init_ir
            ),
            "void",
            "cy_dict_free_ex",
        )
        state.dependency_module_global_dict_list_rollback_ir_checks["init_resumes_on_unwind"] = (
            "resume {i8*, i32}" in state.dict_list_rollback_init_ir
        )
        state.dependency_module_global_dict_list_rollback_ir_checks[
            "module_ir_calls_element_destructor"
        ] = _llvm_ir_has_call(
            state.dict_list_rollback_ir, "void", "Box____del__"
        ) or _llvm_ir_has_invoke(state.dict_list_rollback_ir, "void", "Box____del__")
        state.dependency_module_global_dict_list_rollback_ir_checks[
            "module_ir_frees_inner_list"
        ] = _llvm_ir_has_call(state.dict_list_rollback_ir, "void", "cy_list_free")
        state.checks["dependency_module_global_dict_list_rollback_ir_has_no_legacy_state"] = (
            _llvm_ir_has_no_legacy_state(state.dict_list_rollback_ir)
        )
        state.checks["dependency_module_global_dict_list_rollback_ir_has_no_call_exc_flag"] = (
            _llvm_ir_has_no_call_exc_flag(state.dict_list_rollback_ir)
        )
    except compiler_gate_probe_errors() as exc:
        state.errors.append(
            "external lifecycle dependency module-global dict-list rollback IR failed: "
            + f"{type(exc).__name__}: {exc}"
        )
    try:
        (
            state.variant_list_ir,
            state.variant_list_init_ir,
            state.variant_list_fini_ir,
        ) = state.compile_dependency_module_global_variant_list_lifecycle(
            state.tmp_path / "dependency-variant-list-lifecycle-ir"
        )
        state.dependency_module_global_variant_list_lifecycle_ir_checks["has_module_init"] = bool(
            state.variant_list_init_ir
        )
        state.dependency_module_global_variant_list_lifecycle_ir_checks["has_module_fini"] = bool(
            state.variant_list_fini_ir
        )
        state.dependency_module_global_variant_list_lifecycle_ir_checks[
            "init_has_clean_signature"
        ] = _llvm_function_has_no_arg_signature(
            state.variant_list_init_ir, "void", "__cy_module_init"
        )
        state.dependency_module_global_variant_list_lifecycle_ir_checks[
            "fini_has_clean_signature"
        ] = _llvm_function_has_no_arg_signature(
            state.variant_list_fini_ir, "void", "__cy_module_fini"
        )
        state.dependency_module_global_variant_list_lifecycle_ir_checks[
            "fini_checks_active_member"
        ] = "variant_destroy_is_member" in _llvm_reachable_cleanup_ir(state.variant_list_ir, state.variant_list_fini_ir)
        state.dependency_module_global_variant_list_lifecycle_ir_checks[
            "fini_calls_element_destructor"
        ] = _llvm_ir_has_call(
            _llvm_reachable_cleanup_ir(state.variant_list_ir, state.variant_list_fini_ir),
            "void",
            "Box____del__",
        ) or _llvm_ir_has_invoke(
            _llvm_reachable_cleanup_ir(state.variant_list_ir, state.variant_list_fini_ir),
            "void",
            "Box____del__",
        )
        state.dependency_module_global_variant_list_lifecycle_ir_checks[
            "fini_frees_active_list"
        ] = _llvm_ir_has_call(_llvm_reachable_cleanup_ir(state.variant_list_ir, state.variant_list_fini_ir), "void", "cy_list_free")
        state.checks["dependency_module_global_variant_list_lifecycle_ir_has_no_legacy_state"] = (
            _llvm_ir_has_no_legacy_state(state.variant_list_ir)
        )
        state.checks["dependency_module_global_variant_list_lifecycle_ir_has_no_call_exc_flag"] = (
            _llvm_ir_has_no_call_exc_flag(state.variant_list_ir)
        )
    except compiler_gate_probe_errors() as exc:
        state.errors.append(
            "external lifecycle dependency module-global variant-list lifecycle IR "
            + f"failed: {type(exc).__name__}: {exc}"
        )
    try:
        state.variant_list_rollback_ir, state.variant_list_rollback_init_ir = (
            state.compile_dependency_module_global_variant_list_rollback(
                state.tmp_path / "dependency-variant-list-rollback-ir"
            )
        )
        state.dependency_module_global_variant_list_rollback_ir_checks["has_module_init"] = bool(
            state.variant_list_rollback_init_ir
        )
        state.dependency_module_global_variant_list_rollback_ir_checks[
            "init_has_clean_signature"
        ] = _llvm_function_has_no_arg_signature(
            state.variant_list_rollback_init_ir, "void", "__cy_module_init"
        )
        state.dependency_module_global_variant_list_rollback_ir_checks["init_has_personality"] = (
            "personality" in state.variant_list_rollback_init_ir
        )
        state.dependency_module_global_variant_list_rollback_ir_checks[
            "init_invokes_throwing_constructor"
        ] = _llvm_ir_has_invoke(state.variant_list_rollback_init_ir, "void", "Fails____init__")
        state.dependency_module_global_variant_list_rollback_ir_checks[
            "init_has_cleanup_landing"
        ] = "module_global_ctor_cleanup_landing" in state.variant_list_rollback_init_ir
        state.dependency_module_global_variant_list_rollback_ir_checks[
            "init_cleanup_checks_active_member"
        ] = "variant_destroy_is_member" in _llvm_reachable_cleanup_ir(state.variant_list_rollback_ir, state.variant_list_rollback_init_ir)
        state.dependency_module_global_variant_list_rollback_ir_checks[
            "init_cleanup_calls_element_destructor"
        ] = _llvm_ir_has_call(
            _llvm_reachable_cleanup_ir(
                state.variant_list_rollback_ir, state.variant_list_rollback_init_ir
            ),
            "void",
            "Box____del__",
        ) or _llvm_ir_has_invoke(
            _llvm_reachable_cleanup_ir(
                state.variant_list_rollback_ir, state.variant_list_rollback_init_ir
            ),
            "void",
            "Box____del__",
        )
        state.dependency_module_global_variant_list_rollback_ir_checks[
            "init_cleanup_frees_active_list"
        ] = _llvm_ir_has_call(_llvm_reachable_cleanup_ir(state.variant_list_rollback_ir, state.variant_list_rollback_init_ir), "void", "cy_list_free")
        state.dependency_module_global_variant_list_rollback_ir_checks["init_resumes_on_unwind"] = (
            "resume {i8*, i32}" in state.variant_list_rollback_init_ir
        )
        state.checks["dependency_module_global_variant_list_rollback_ir_has_no_legacy_state"] = (
            _llvm_ir_has_no_legacy_state(state.variant_list_rollback_ir)
        )
        state.checks["dependency_module_global_variant_list_rollback_ir_has_no_call_exc_flag"] = (
            _llvm_ir_has_no_call_exc_flag(state.variant_list_rollback_ir)
        )
    except compiler_gate_probe_errors() as exc:
        state.errors.append(
            "external lifecycle dependency module-global variant-list rollback IR "
            + f"failed: {type(exc).__name__}: {exc}"
        )
    try:
        state.array_list_ir, state.array_list_init_ir, state.array_list_fini_ir = (
            state.compile_dependency_module_global_array_list_lifecycle(
                state.tmp_path / "dependency-array-list-lifecycle-ir"
            )
        )
        state.dependency_module_global_array_list_lifecycle_ir_checks["has_module_init"] = bool(
            state.array_list_init_ir
        )
        state.dependency_module_global_array_list_lifecycle_ir_checks["has_module_fini"] = bool(
            state.array_list_fini_ir
        )
        state.dependency_module_global_array_list_lifecycle_ir_checks[
            "init_has_clean_signature"
        ] = _llvm_function_has_no_arg_signature(
            state.array_list_init_ir, "void", "__cy_module_init"
        )
        state.dependency_module_global_array_list_lifecycle_ir_checks[
            "fini_has_clean_signature"
        ] = _llvm_function_has_no_arg_signature(
            state.array_list_fini_ir, "void", "__cy_module_fini"
        )
        state.dependency_module_global_array_list_lifecycle_ir_checks[
            "fini_calls_element_destructor"
        ] = _llvm_ir_has_call(
            _llvm_reachable_cleanup_ir(state.array_list_ir, state.array_list_fini_ir),
            "void",
            "Box____del__",
        ) or _llvm_ir_has_invoke(
            _llvm_reachable_cleanup_ir(state.array_list_ir, state.array_list_fini_ir),
            "void",
            "Box____del__",
        )
        state.dependency_module_global_array_list_lifecycle_ir_checks["fini_frees_inner_list"] = (
            _llvm_ir_has_call(_llvm_reachable_cleanup_ir(state.array_list_ir, state.array_list_fini_ir), "void", "cy_list_free")
        )
        state.checks["dependency_module_global_array_list_lifecycle_ir_has_no_legacy_state"] = (
            _llvm_ir_has_no_legacy_state(state.array_list_ir)
        )
        state.checks["dependency_module_global_array_list_lifecycle_ir_has_no_call_exc_flag"] = (
            _llvm_ir_has_no_call_exc_flag(state.array_list_ir)
        )
    except compiler_gate_probe_errors() as exc:
        state.errors.append(
            "external lifecycle dependency module-global array-list lifecycle IR "
            + f"failed: {type(exc).__name__}: {exc}"
        )
    try:
        state.array_list_rollback_ir, state.array_list_rollback_init_ir = (
            state.compile_dependency_module_global_array_list_rollback(
                state.tmp_path / "dependency-array-list-rollback-ir"
            )
        )
        state.dependency_module_global_array_list_rollback_ir_checks["has_module_init"] = bool(
            state.array_list_rollback_init_ir
        )
        state.dependency_module_global_array_list_rollback_ir_checks["init_has_clean_signature"] = (
            _llvm_function_has_no_arg_signature(
                state.array_list_rollback_init_ir, "void", "__cy_module_init"
            )
        )
        state.dependency_module_global_array_list_rollback_ir_checks["init_has_personality"] = (
            "personality" in state.array_list_rollback_init_ir
        )
        state.dependency_module_global_array_list_rollback_ir_checks[
            "init_invokes_throwing_constructor"
        ] = _llvm_ir_has_invoke(state.array_list_rollback_init_ir, "void", "Fails____init__")
        state.dependency_module_global_array_list_rollback_ir_checks["init_has_cleanup_landing"] = (
            "module_global_ctor_cleanup_landing" in state.array_list_rollback_init_ir
        )
        state.dependency_module_global_array_list_rollback_ir_checks[
            "init_cleanup_calls_element_destructor"
        ] = _llvm_ir_has_call(
            _llvm_reachable_cleanup_ir(
                state.array_list_rollback_ir, state.array_list_rollback_init_ir
            ),
            "void",
            "Box____del__",
        ) or _llvm_ir_has_invoke(
            _llvm_reachable_cleanup_ir(
                state.array_list_rollback_ir, state.array_list_rollback_init_ir
            ),
            "void",
            "Box____del__",
        )
        state.dependency_module_global_array_list_rollback_ir_checks[
            "init_cleanup_frees_inner_list"
        ] = _llvm_ir_has_call(_llvm_reachable_cleanup_ir(state.array_list_rollback_ir, state.array_list_rollback_init_ir), "void", "cy_list_free")
        state.dependency_module_global_array_list_rollback_ir_checks["init_resumes_on_unwind"] = (
            "resume {i8*, i32}" in state.array_list_rollback_init_ir
        )
        state.checks["dependency_module_global_array_list_rollback_ir_has_no_legacy_state"] = (
            _llvm_ir_has_no_legacy_state(state.array_list_rollback_ir)
        )
        state.checks["dependency_module_global_array_list_rollback_ir_has_no_call_exc_flag"] = (
            _llvm_ir_has_no_call_exc_flag(state.array_list_rollback_ir)
        )
    except compiler_gate_probe_errors() as exc:
        state.errors.append(
            "external lifecycle dependency module-global array-list rollback IR failed: "
            + f"{type(exc).__name__}: {exc}"
        )
