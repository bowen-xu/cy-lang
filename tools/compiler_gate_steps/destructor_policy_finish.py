"""Summary stage implementation for the compiler gate's destructor_policy."""

from __future__ import annotations

from typing import Protocol

__all__: list[str] = []


class _DestructorPolicyFinishState(Protocol):
    """Declare checks and IR evidence consumed by the destructor policy summary stage."""

    checks: dict[str, bool]
    errors: list[str]
    unraisable_wrapper_ir_checks: dict[str, bool]
    unrestricted_body_ir_checks: dict[str, bool]
    active_unwind_ir_checks: dict[str, bool]
    clean_ir_checks: dict[str, bool]


def run(state: _DestructorPolicyFinishState) -> object:
    """Summarize Python-style ``__del__`` gate results.

    Args:
        state: Shared state across gate stages.

    Returns:
        Gate summary dictionary.
    """
    return {
        "passed": all(state.checks.values())
        and all(state.unraisable_wrapper_ir_checks.values())
        and all(state.unrestricted_body_ir_checks.values())
        and all(state.active_unwind_ir_checks.values())
        and all(state.clean_ir_checks.values())
        and (not state.errors),
        "checks": state.checks,
        "unraisable_wrapper_ir": state.unraisable_wrapper_ir_checks,
        "unrestricted_body_ir": state.unrestricted_body_ir_checks,
        "active_unwind_ir": state.active_unwind_ir_checks,
        "clean_no_unwind_helper_ir": state.clean_ir_checks,
        "errors": state.errors,
    }
