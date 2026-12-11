"""Preparation stage implementation for the compiler gate's destructor_policy."""

from __future__ import annotations

from tools.compiler_gate_state import CompilerGateState

__all__: list[str] = []


def run(state: CompilerGateState) -> object:
    """Initialize gate state for the Python-style ``__del__`` noexcept contract.

    Args:
        state: Shared state across gate stages.

    Returns:
        Updated gate state.
    """
    state.checks = {
        "allows_direct_raise": False,
        "allows_direct_user_exception_constructor_raise": False,
        "allows_direct_exception_propagating_call": False,
        "allows_self_and_field_method_calls": False,
        "allows_print_in_destructor": False,
        "allows_cleanup_owning_constructor": False,
        "allows_runtime_callable_in_destructor": False,
        "allows_try_finally_and_manual_del": False,
        "caller_calls_destructor_without_invoke": False,
        "active_unwind_calls_destructor_without_terminate": False,
        "no_active_unwind_duplicate_thunks": False,
        "allows_static_no_unwind_constructor": False,
        "clean_no_unwind_helper": False,
    }
    state.unraisable_wrapper_ir_checks = {
        "has_body_invoke_wrapper": False,
        "has_report_unraisable_call": False,
        "caller_calls_destructor_without_invoke": False,
        "has_no_legacy_state": False,
        "has_no_call_exc_flag": False,
    }
    state.unrestricted_body_ir_checks = {
        "compiles_rich_destructor": False,
        "has_body_invoke_wrapper": False,
        "has_no_legacy_state": False,
        "has_no_call_exc_flag": False,
    }
    state.active_unwind_ir_checks = {
        "has_cleanup_landing": False,
        "calls_destructor_without_invoke": False,
        "does_not_call_cy_terminate": False,
        "no_active_unwind_duplicate_thunks": False,
        "has_no_legacy_state": False,
        "has_no_call_exc_flag": False,
    }
    state.clean_ir_checks = {
        "has_helper_call": False,
        "has_clean_destructor_signature": False,
        "has_no_wrapper_or_personality": False,
        "has_no_legacy_state": False,
        "has_no_call_exc_flag": False,
    }
    state.errors = []
    return state
