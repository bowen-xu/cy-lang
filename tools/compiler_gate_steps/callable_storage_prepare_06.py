"""Stage implementation for a compiler gate."""

from __future__ import annotations

import re
import textwrap
from collections.abc import Callable
from pathlib import Path
from typing import Protocol

from tools.compiler_gate_probe_contract import COMPILER_GATE_ROOT, compile_gate_file
from tools.compiler_gate_probe_contract import llvm_function_ir as _llvm_function_ir

__all__: list[str] = []


class _CallableStoragePrepareProbeState(Protocol):
    """Declare the probe callbacks, execution boundaries, and IR evidence mapping for this stage."""

    errors: list[str]
    link_support_into_module: Callable[[object], object]
    jit_execute: Callable[[object, str], object]
    has_clean_callable_invoke: Callable[[str, int], bool]
    check_type_object_static_return_narrowing: Callable[..., None]
    check_vref_dynamic_return_narrowing: Callable[..., None]
    check_variant_method_return_binding: Callable[..., None]
    check_top_level_callable_return_immediate_call: Callable[..., None]
    check_type_object_constructor_cref_array_callable_param: Callable[..., None]
    check_type_object_constructor_callable_param: Callable[..., None]
    type_object_constructor_cref_array_callable_param_ir_checks: dict[str, bool]
    type_object_constructor_ref_array_callable_param_ir_checks: dict[str, bool]
    type_object_constructor_ref_container_callable_param_ir_checks: dict[str, bool]
    type_object_constructor_cref_container_callable_param_ir_checks: dict[str, bool]
    type_object_constructor_tuple_callable_param_ir_checks: dict[str, bool]
    type_object_constructor_list_callable_param_ir_checks: dict[str, bool]
    type_object_constructor_dict_callable_param_ir_checks: dict[str, bool]
    type_object_constructor_array_callable_param_ir_checks: dict[str, bool]
    vref_dynamic_return_isinstance_ir_checks: dict[str, bool]
    vref_dynamic_callable_return_immediate_call_ir_checks: dict[str, bool]
    vref_dynamic_ref_callable_return_immediate_call_ir_checks: dict[str, bool]
    vref_dynamic_cref_callable_return_immediate_call_ir_checks: dict[str, bool]
    vref_dynamic_tuple_callable_return_immediate_call_ir_checks: dict[str, bool]
    vref_dynamic_ref_tuple_callable_return_immediate_call_ir_checks: dict[str, bool]
    vref_dynamic_cref_tuple_callable_return_immediate_call_ir_checks: dict[str, bool]
    vref_dynamic_array_callable_return_immediate_call_ir_checks: dict[str, bool]
    vref_dynamic_ref_array_callable_return_immediate_call_ir_checks: dict[str, bool]
    vref_dynamic_cref_array_callable_return_immediate_call_ir_checks: dict[str, bool]
    vref_dynamic_container_callable_return_immediate_call_ir_checks: dict[str, bool]
    vref_dynamic_ref_container_callable_return_immediate_call_ir_checks: dict[str, bool]
    vref_dynamic_cref_container_callable_return_immediate_call_ir_checks: dict[str, bool]
    variant_method_return_isinstance_ir_checks: dict[str, bool]
    variant_method_callable_return_immediate_call_ir_checks: dict[str, bool]
    variant_method_ref_callable_return_immediate_call_ir_checks: dict[str, bool]
    variant_method_cref_callable_return_immediate_call_ir_checks: dict[str, bool]
    variant_method_tuple_callable_return_immediate_call_ir_checks: dict[str, bool]
    variant_method_ref_tuple_callable_return_immediate_call_ir_checks: dict[str, bool]
    variant_method_cref_tuple_callable_return_immediate_call_ir_checks: dict[str, bool]
    variant_method_array_callable_return_immediate_call_ir_checks: dict[str, bool]
    variant_method_ref_array_callable_return_immediate_call_ir_checks: dict[str, bool]
    variant_method_cref_array_callable_return_immediate_call_ir_checks: dict[str, bool]
    variant_method_container_callable_return_immediate_call_ir_checks: dict[str, bool]
    variant_method_ref_container_callable_return_immediate_call_ir_checks: dict[str, bool]
    variant_method_cref_container_callable_return_immediate_call_ir_checks: dict[str, bool]


def run(state: _CallableStoragePrepareProbeState) -> object:
    """Execute the current gate stage.

    Args:
        state: Shared state across gate stages.

    Returns:
        Updated gate state.
    """
    state.type_object_constructor_tuple_callable_param_ir_checks = dict(
        state.type_object_constructor_cref_array_callable_param_ir_checks
    )
    state.type_object_constructor_list_callable_param_ir_checks = dict(
        state.type_object_constructor_cref_array_callable_param_ir_checks
    )
    state.type_object_constructor_dict_callable_param_ir_checks = dict(
        state.type_object_constructor_cref_array_callable_param_ir_checks
    )
    state.type_object_constructor_array_callable_param_ir_checks = dict(
        state.type_object_constructor_cref_array_callable_param_ir_checks
    )
    state.type_object_constructor_ref_array_callable_param_ir_checks = dict(
        state.type_object_constructor_cref_array_callable_param_ir_checks
    )
    state.type_object_constructor_ref_container_callable_param_ir_checks = dict(
        state.type_object_constructor_cref_array_callable_param_ir_checks
    )
    state.type_object_constructor_cref_container_callable_param_ir_checks = dict(
        state.type_object_constructor_cref_array_callable_param_ir_checks
    )
    state.vref_dynamic_callable_return_immediate_call_ir_checks = dict(
        state.vref_dynamic_return_isinstance_ir_checks
    )
    state.variant_method_callable_return_immediate_call_ir_checks = dict(
        state.variant_method_return_isinstance_ir_checks
    )
    state.vref_dynamic_ref_callable_return_immediate_call_ir_checks = dict(
        state.vref_dynamic_return_isinstance_ir_checks
    )
    state.variant_method_ref_callable_return_immediate_call_ir_checks = dict(
        state.variant_method_return_isinstance_ir_checks
    )
    state.vref_dynamic_cref_callable_return_immediate_call_ir_checks = dict(
        state.vref_dynamic_return_isinstance_ir_checks
    )
    state.variant_method_cref_callable_return_immediate_call_ir_checks = dict(
        state.variant_method_return_isinstance_ir_checks
    )
    state.vref_dynamic_tuple_callable_return_immediate_call_ir_checks = dict(
        state.vref_dynamic_return_isinstance_ir_checks
    )
    state.vref_dynamic_ref_tuple_callable_return_immediate_call_ir_checks = dict(
        state.vref_dynamic_return_isinstance_ir_checks
    )
    state.vref_dynamic_cref_tuple_callable_return_immediate_call_ir_checks = dict(
        state.vref_dynamic_return_isinstance_ir_checks
    )
    state.variant_method_tuple_callable_return_immediate_call_ir_checks = dict(
        state.variant_method_return_isinstance_ir_checks
    )
    state.vref_dynamic_array_callable_return_immediate_call_ir_checks = dict(
        state.vref_dynamic_return_isinstance_ir_checks
    )
    state.vref_dynamic_ref_array_callable_return_immediate_call_ir_checks = dict(
        state.vref_dynamic_return_isinstance_ir_checks
    )
    state.vref_dynamic_cref_array_callable_return_immediate_call_ir_checks = dict(
        state.vref_dynamic_return_isinstance_ir_checks
    )
    state.vref_dynamic_container_callable_return_immediate_call_ir_checks = dict(
        state.vref_dynamic_return_isinstance_ir_checks
    )
    state.vref_dynamic_ref_container_callable_return_immediate_call_ir_checks = dict(
        state.vref_dynamic_return_isinstance_ir_checks
    )
    state.vref_dynamic_cref_container_callable_return_immediate_call_ir_checks = dict(
        state.vref_dynamic_return_isinstance_ir_checks
    )
    state.variant_method_ref_tuple_callable_return_immediate_call_ir_checks = dict(
        state.variant_method_return_isinstance_ir_checks
    )
    state.variant_method_cref_tuple_callable_return_immediate_call_ir_checks = dict(
        state.variant_method_return_isinstance_ir_checks
    )
    state.variant_method_array_callable_return_immediate_call_ir_checks = dict(
        state.variant_method_return_isinstance_ir_checks
    )
    state.variant_method_ref_container_callable_return_immediate_call_ir_checks = dict(
        state.variant_method_return_isinstance_ir_checks
    )
    state.variant_method_cref_container_callable_return_immediate_call_ir_checks = dict(
        state.variant_method_return_isinstance_ir_checks
    )
    state.variant_method_ref_array_callable_return_immediate_call_ir_checks = dict(
        state.variant_method_return_isinstance_ir_checks
    )
    state.variant_method_cref_array_callable_return_immediate_call_ir_checks = dict(
        state.variant_method_return_isinstance_ir_checks
    )
    state.variant_method_container_callable_return_immediate_call_ir_checks = dict(
        state.variant_method_return_isinstance_ir_checks
    )

    def has_clean_callable_invoke(ir: str, callable_arg: int) -> bool:
        """Provide the tool-layer has_clean_callable_invoke operation."""
        return (
            re.search(
                r'(?:call|invoke)\s+i64\s+%"?(?:invoke_)?callable_code[^"\s(]*"?\('
                + r'(?:i8\*|ptr)\s+%"?(?:invoke_)?callable_env[^",\s)]*"?,\s+'
                + rf"i64\s+{callable_arg}\)",
                ir,
            )
            is not None
        )

    state.has_clean_callable_invoke = has_clean_callable_invoke

    def check_type_object_static_return_narrowing(
        case_dir: Path, source: str, *, callable_arg: int, target: dict[str, bool]
    ) -> None:
        """Provide the tool-layer check_type_object_static_return_narrowing operation."""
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
        return_value = state.jit_execute(linked, "type_object_static_return_narrowing")
        if return_value != 42:
            state.errors.append(
                f"type-object static return narrowing executable returned {return_value}"
            )
        target["runs"] = return_value == 42
        target["uses_type_object_static_table_call"] = (
            "type_object_static_call_fn" in run_ir
            or "type_object_dispatch_entry_function" in run_ir
        )
        target["does_not_fallback_to_case_dispatch"] = "type_object_static_case" not in run_ir
        target["uses_clean_callable_invoke"] = state.has_clean_callable_invoke(run_ir, callable_arg)
        target["has_no_legacy_state"] = "__cy_legacy_exc_state" not in run_ir
        target["has_no_call_exc_flag"] = "call_exc_flag" not in run_ir
        target["has_no_legacy_callable_state"] = (
            "legacy_call_exc_state" not in run_ir and "legacy_callable_exc_state" not in run_ir
        )

    state.check_type_object_static_return_narrowing = check_type_object_static_return_narrowing

    def check_vref_dynamic_return_narrowing(
        case_dir: Path, source: str, *, callable_arg: int, target: dict[str, bool]
    ) -> None:
        """Provide the tool-layer check_vref_dynamic_return_narrowing operation."""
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
        return_value = state.jit_execute(linked, "vref_dynamic_return_narrowing")
        if return_value != 42:
            state.errors.append(f"vref dynamic return narrowing executable returned {return_value}")
        target["runs"] = return_value == 42
        target["uses_vref_dispatch"] = "vref_vtable" in run_ir and "vref_obj" in run_ir
        target["has_clean_vref_wrapper"] = "__cy_vref_clean_wrap_Impl_as_Provider_make" in ir
        target["uses_clean_callable_invoke"] = state.has_clean_callable_invoke(run_ir, callable_arg)
        target["has_no_legacy_state"] = "__cy_legacy_exc_state" not in run_ir
        target["has_no_call_exc_flag"] = "call_exc_flag" not in run_ir
        target["has_no_legacy_callable_state"] = (
            "legacy_call_exc_state" not in run_ir and "legacy_callable_exc_state" not in run_ir
        )

    state.check_vref_dynamic_return_narrowing = check_vref_dynamic_return_narrowing

    def check_variant_method_return_binding(
        case_dir: Path, source: str, *, callable_arg: int, target: dict[str, bool]
    ) -> None:
        """Provide the tool-layer check_variant_method_return_binding operation."""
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
        return_value = state.jit_execute(linked, "variant_method_return_binding")
        if return_value != 42:
            state.errors.append(f"variant method return binding executable returned {return_value}")
        target["runs"] = return_value == 42
        target["uses_variant_method_dispatch"] = "variant_method_case" in run_ir
        target["uses_clean_callable_invoke"] = state.has_clean_callable_invoke(run_ir, callable_arg)
        target["has_no_legacy_state"] = "__cy_legacy_exc_state" not in run_ir
        target["has_no_call_exc_flag"] = "call_exc_flag" not in run_ir
        target["has_no_legacy_callable_state"] = (
            "legacy_call_exc_state" not in run_ir and "legacy_callable_exc_state" not in run_ir
        )

    state.check_variant_method_return_binding = check_variant_method_return_binding

    def check_top_level_callable_return_immediate_call(
        case_dir: Path,
        source: str,
        *,
        callable_arg: int,
        target: dict[str, bool],
        dispatch_kind: str,
    ) -> None:
        """Provide the tool-layer check_top_level_callable_return_immediate_call operation."""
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
        return_value = state.jit_execute(linked, f"{dispatch_kind}_callable_return_immediate_call")
        if return_value != 42:
            state.errors.append(
                f"{dispatch_kind} callable return immediate call executable returned {return_value}"
            )
        target["runs"] = return_value == 42
        if dispatch_kind == "type_object_static":
            target["uses_type_object_static_table_call"] = (
                "type_object_static_call_fn" in run_ir
                or "type_object_dispatch_entry_function" in run_ir
            )
            target["does_not_fallback_to_case_dispatch"] = "type_object_static_case" not in run_ir
        elif dispatch_kind == "vref_dynamic":
            target["uses_vref_dispatch"] = "vref_vtable" in run_ir and "vref_obj" in run_ir
            target["has_clean_vref_wrapper"] = "__cy_vref_clean_wrap_Impl_as_Provider_" in ir
        elif dispatch_kind == "variant_method":
            target["uses_variant_method_dispatch"] = "variant_method_case" in run_ir
        else:
            state.errors.append(f"unknown callable return dispatch kind: {dispatch_kind}")
        target["uses_clean_callable_invoke"] = state.has_clean_callable_invoke(run_ir, callable_arg)
        target["has_no_legacy_state"] = "__cy_legacy_exc_state" not in run_ir
        target["has_no_call_exc_flag"] = "call_exc_flag" not in run_ir
        target["has_no_legacy_callable_state"] = (
            "legacy_call_exc_state" not in run_ir and "legacy_callable_exc_state" not in run_ir
        )

    state.check_top_level_callable_return_immediate_call = (
        check_top_level_callable_return_immediate_call
    )

    def check_type_object_constructor_cref_array_callable_param(
        case_dir: Path, source: str, *, target: dict[str, bool], detail_name: str
    ) -> None:
        """Provide the tool-layer check_type_object_constructor_cref_array_callable_param operation."""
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
        target["uses_clean_callable_invoke"] = state.has_clean_callable_invoke(speak_ir, 41)
        target["has_no_legacy_state"] = "__cy_legacy_exc_state" not in combined_ir
        target["has_no_call_exc_flag"] = "call_exc_flag" not in combined_ir
        target["has_no_legacy_callable_state"] = (
            "legacy_call_exc_state" not in combined_ir
            and "legacy_callable_exc_state" not in combined_ir
        )

    state.check_type_object_constructor_cref_array_callable_param = (
        check_type_object_constructor_cref_array_callable_param
    )

    def check_type_object_constructor_callable_param(
        case_dir: Path, source: str, *, target: dict[str, bool]
    ) -> None:
        """Provide the tool-layer check_type_object_constructor_callable_param operation."""
        case_dir.mkdir(parents=True, exist_ok=True)
        path = case_dir / "case.cy"
        _ = path.write_text(textwrap.dedent(source).lstrip(), encoding="utf-8")
        ir = compile_gate_file(
            str(path),
            search_paths=[str(case_dir), str(COMPILER_GATE_ROOT)],
            compiled={},
            opt_level=0,
        )
        make_ir = _llvm_function_ir(ir, "make")
        speak_ir = _llvm_function_ir(ir, "Dog__speak")
        linked = state.link_support_into_module(ir)
        return_value = state.jit_execute(linked, "type_object_constructor_callable_param")
        if return_value != 42:
            state.errors.append(
                f"type-object constructor callable param executable returned {return_value}"
            )
        combined_ir = make_ir + "\n" + speak_ir
        target["runs"] = return_value == 42
        target["uses_type_object_constructor_table_call"] = (
            "type_object_ctor_box_fn" in make_ir
            or "type_object_dispatch_entry_constructor" in make_ir
        )
        target["does_not_fallback_to_case_dispatch"] = "interface_type_ctor_case" not in make_ir
        target["uses_clean_callable_invoke"] = state.has_clean_callable_invoke(speak_ir, 41)
        target["has_no_legacy_state"] = "__cy_legacy_exc_state" not in combined_ir
        target["has_no_call_exc_flag"] = "call_exc_flag" not in combined_ir
        target["has_no_legacy_callable_state"] = (
            "legacy_call_exc_state" not in combined_ir
            and "legacy_callable_exc_state" not in combined_ir
        )

    state.check_type_object_constructor_callable_param = (
        check_type_object_constructor_callable_param
    )
