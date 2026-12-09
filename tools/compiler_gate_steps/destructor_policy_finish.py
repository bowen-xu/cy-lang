"""编译器 gate 的 destructor_policy 汇总阶段实现。"""

from __future__ import annotations

from typing import Protocol

__all__: list[str] = []


class _DestructorPolicyFinishState(Protocol):
    """声明 destructor policy 汇总阶段消费的 checks 与 IR evidence。"""

    checks: dict[str, bool]
    errors: list[str]
    unraisable_wrapper_ir_checks: dict[str, bool]
    unrestricted_body_ir_checks: dict[str, bool]
    active_unwind_ir_checks: dict[str, bool]
    clean_ir_checks: dict[str, bool]


def run(state: _DestructorPolicyFinishState) -> object:
    """汇总 Python 风格 ``__del__`` 门禁结果。

    Args:
        state: gate 阶段共享状态。

    Returns:
        门禁摘要字典。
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
