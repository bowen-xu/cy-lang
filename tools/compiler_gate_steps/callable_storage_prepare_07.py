"""Stage implementation for a compiler gate."""

from __future__ import annotations

import textwrap
from collections.abc import Callable
from pathlib import Path
from typing import Protocol

from tools.compiler_gate_probe_contract import COMPILER_GATE_ROOT, compile_gate_file
from tools.compiler_gate_probe_contract import llvm_function_ir as _llvm_function_ir

__all__: list[str] = []


class _CallableStoragePrepareProbeState(Protocol):
    """Declare the source probe callbacks, execution boundaries, and result container for this stage."""

    errors: list[str]
    link_support_into_module: Callable[[object], object]
    jit_execute: Callable[[object, str], object]
    has_clean_callable_invoke: Callable[[str, int], bool]
    check_type_object_constructor_ref_container_callable_param: Callable[..., None]
    check_type_object_static_ref_container_callable_return_immediate_call: Callable[..., None]
    check_variant_method_ref_container_callable_return_immediate_call: Callable[..., None]
    check_vref_dynamic_ref_container_callable_return_immediate_call: Callable[..., None]


def run(state: _CallableStoragePrepareProbeState) -> object:
    """Execute the current gate stage.

    Args:
        state: Shared state across gate stages.

    Returns:
        Updated gate state.
    """

    def check_type_object_constructor_ref_container_callable_param(
        case_dir: Path,
        source: str,
        *,
        target: dict[str, bool],
        detail_name: str = "type_object_constructor_ref_container_callable_param",
    ) -> None:
        """Provide the tool-layer check_type_object_constructor_ref_container_callable_param operation."""
        case_dir.mkdir(parents=True, exist_ok=True)
        path = case_dir / "case.cy"
        _ = path.write_text(textwrap.dedent(source).lstrip(), encoding="utf-8")
        ir = compile_gate_file(
            str(path),
            search_paths=[str(case_dir), str(COMPILER_GATE_ROOT)],
            compiled={},
            opt_level=0,
        )
        make_ir = _llvm_function_ir(ir, "make_and_speak")
        speak_ir = _llvm_function_ir(ir, "Dog__speak")
        linked = state.link_support_into_module(ir)
        return_value = state.jit_execute(linked, detail_name)
        if return_value != 42:
            state.errors.append(f"{detail_name} executable returned {return_value}")
        combined_ir = make_ir + "\n" + speak_ir
        target["runs"] = return_value == 42
        target["uses_type_object_constructor_table_call"] = (
            "type_object_ctor_box_fn" in make_ir
            or "type_object_dispatch_entry_constructor" in make_ir
        )
        target["does_not_fallback_to_case_dispatch"] = "interface_type_ctor_case" not in make_ir
        target["uses_clean_callable_invoke"] = state.has_clean_callable_invoke(
            speak_ir, 20
        ) and state.has_clean_callable_invoke(speak_ir, 1)
        target["has_no_legacy_state"] = "__cy_legacy_exc_state" not in combined_ir
        target["has_no_call_exc_flag"] = "call_exc_flag" not in combined_ir
        target["has_no_legacy_callable_state"] = (
            "legacy_call_exc_state" not in combined_ir
            and "legacy_callable_exc_state" not in combined_ir
        )

    state.check_type_object_constructor_ref_container_callable_param = (
        check_type_object_constructor_ref_container_callable_param
    )

    def check_type_object_static_ref_container_callable_return_immediate_call(
        case_dir: Path, source: str, *, target: dict[str, bool], detail_name: str
    ) -> None:
        """Provide the tool-layer check_type_object_static_ref_container_callable_return_immediate_call operation."""
        case_dir.mkdir(parents=True, exist_ok=True)
        path = case_dir / "case.cy"
        _ = path.write_text(textwrap.dedent(source).lstrip(), encoding="utf-8")
        ir = compile_gate_file(
            str(path),
            search_paths=[str(case_dir), str(COMPILER_GATE_ROOT)],
            compiled={},
            opt_level=0,
        )
        run_ir = _llvm_function_ir(ir, "run")
        linked = state.link_support_into_module(ir)
        return_value = state.jit_execute(linked, detail_name)
        if return_value != 42:
            state.errors.append(f"{detail_name} executable returned {return_value}")
        target["runs"] = return_value == 42
        target["uses_type_object_static_table_call"] = (
            "type_object_static_call_fn" in run_ir
            or "type_object_dispatch_entry_function" in run_ir
        )
        target["does_not_fallback_to_case_dispatch"] = "type_object_static_case" not in run_ir
        target["uses_clean_callable_invoke"] = state.has_clean_callable_invoke(
            run_ir, 20
        ) and state.has_clean_callable_invoke(run_ir, 1)
        target["has_no_legacy_state"] = "__cy_legacy_exc_state" not in run_ir
        target["has_no_call_exc_flag"] = "call_exc_flag" not in run_ir
        target["has_no_legacy_callable_state"] = (
            "legacy_call_exc_state" not in run_ir and "legacy_callable_exc_state" not in run_ir
        )

    state.check_type_object_static_ref_container_callable_return_immediate_call = (
        check_type_object_static_ref_container_callable_return_immediate_call
    )

    def check_variant_method_ref_container_callable_return_immediate_call(
        case_dir: Path, source: str, *, target: dict[str, bool], detail_name: str
    ) -> None:
        """Provide the tool-layer check_variant_method_ref_container_callable_return_immediate_call operation."""
        case_dir.mkdir(parents=True, exist_ok=True)
        path = case_dir / "case.cy"
        _ = path.write_text(textwrap.dedent(source).lstrip(), encoding="utf-8")
        ir = compile_gate_file(
            str(path),
            search_paths=[str(case_dir), str(COMPILER_GATE_ROOT)],
            compiled={},
            opt_level=0,
        )
        run_ir = _llvm_function_ir(ir, "run")
        linked = state.link_support_into_module(ir)
        return_value = state.jit_execute(linked, detail_name)
        if return_value != 42:
            state.errors.append(f"{detail_name} executable returned {return_value}")
        target["runs"] = return_value == 42
        target["uses_variant_method_dispatch"] = "variant_method_case" in run_ir
        target["uses_clean_callable_invoke"] = state.has_clean_callable_invoke(
            run_ir, 20
        ) and state.has_clean_callable_invoke(run_ir, 1)
        target["has_no_legacy_state"] = "__cy_legacy_exc_state" not in run_ir
        target["has_no_call_exc_flag"] = "call_exc_flag" not in run_ir
        target["has_no_legacy_callable_state"] = (
            "legacy_call_exc_state" not in run_ir and "legacy_callable_exc_state" not in run_ir
        )

    state.check_variant_method_ref_container_callable_return_immediate_call = (
        check_variant_method_ref_container_callable_return_immediate_call
    )

    def check_vref_dynamic_ref_container_callable_return_immediate_call(
        case_dir: Path, source: str, *, target: dict[str, bool], detail_name: str
    ) -> None:
        """Provide the tool-layer check_vref_dynamic_ref_container_callable_return_immediate_call operation."""
        case_dir.mkdir(parents=True, exist_ok=True)
        path = case_dir / "case.cy"
        _ = path.write_text(textwrap.dedent(source).lstrip(), encoding="utf-8")
        ir = compile_gate_file(
            str(path),
            search_paths=[str(case_dir), str(COMPILER_GATE_ROOT)],
            compiled={},
            opt_level=0,
        )
        run_ir = _llvm_function_ir(ir, "run")
        linked = state.link_support_into_module(ir)
        return_value = state.jit_execute(linked, detail_name)
        if return_value != 42:
            state.errors.append(f"{detail_name} executable returned {return_value}")
        target["runs"] = return_value == 42
        target["uses_vref_dispatch"] = "vref_vtable" in run_ir and "vref_obj" in run_ir
        target["has_clean_vref_wrapper"] = "__cy_vref_clean_wrap_Impl_as_Provider_" in ir
        target["uses_clean_callable_invoke"] = state.has_clean_callable_invoke(
            run_ir, 20
        ) and state.has_clean_callable_invoke(run_ir, 1)
        target["has_no_legacy_state"] = "__cy_legacy_exc_state" not in run_ir
        target["has_no_call_exc_flag"] = "call_exc_flag" not in run_ir
        target["has_no_legacy_callable_state"] = (
            "legacy_call_exc_state" not in run_ir and "legacy_callable_exc_state" not in run_ir
        )

    state.check_vref_dynamic_ref_container_callable_return_immediate_call = (
        check_vref_dynamic_ref_container_callable_return_immediate_call
    )
