"""编译器 gate 的一个阶段实现。"""

from __future__ import annotations

from typing import Protocol

__all__: list[str] = []


class _DestructorPolicyFinishState(Protocol):
    """声明 destructor policy 汇总阶段消费的 checks 与 IR evidence。"""

    checks: dict[str, bool]
    errors: list[str]
    direct_raise_ir_checks: dict[str, bool]
    direct_user_exception_raise_ir_checks: dict[str, bool]
    throwing_call_ir_checks: dict[str, bool]
    user_exception_call_ir_checks: dict[str, bool]
    staticmethod_call_ir_checks: dict[str, bool]
    nested_staticmethod_call_ir_checks: dict[str, bool]
    self_method_call_ir_checks: dict[str, bool]
    self_ref_method_call_ir_checks: dict[str, bool]
    branch_local_self_ref_alias_method_call_ir_checks: dict[str, bool]
    self_cref_method_call_ir_checks: dict[str, bool]
    nested_self_method_call_ir_checks: dict[str, bool]
    nested_self_ref_method_call_ir_checks: dict[str, bool]
    nested_self_cref_method_call_ir_checks: dict[str, bool]
    self_field_method_call_ir_checks: dict[str, bool]
    nested_self_field_method_call_ir_checks: dict[str, bool]
    local_constructor_method_call_ir_checks: dict[str, bool]
    nested_helper_local_constructor_method_call_ir_checks: dict[str, bool]
    nested_helper_local_constructor_field_method_call_ir_checks: dict[str, bool]
    nested_helper_local_constructor_field_alias_method_call_ir_checks: dict[str, bool]
    local_constructor_field_method_call_ir_checks: dict[str, bool]
    local_constructor_field_alias_method_call_ir_checks: dict[str, bool]
    local_constructor_alias_method_call_ir_checks: dict[str, bool]
    nested_helper_local_constructor_alias_method_call_ir_checks: dict[str, bool]
    no_unwind_constructor_ir_checks: dict[str, bool]
    active_unwind_ir_checks: dict[str, bool]
    clean_ir_checks: dict[str, bool]


def run(state: _DestructorPolicyFinishState) -> object:
    """执行当前 gate 阶段。

    Args:
        state: gate 阶段共享状态。

    Returns:
        更新后的 gate 状态。"""
    return {
        "passed": all(state.checks.values())
        and all(state.direct_raise_ir_checks.values())
        and all(state.direct_user_exception_raise_ir_checks.values())
        and all(state.throwing_call_ir_checks.values())
        and all(state.user_exception_call_ir_checks.values())
        and all(state.staticmethod_call_ir_checks.values())
        and all(state.nested_staticmethod_call_ir_checks.values())
        and all(state.self_method_call_ir_checks.values())
        and all(state.self_ref_method_call_ir_checks.values())
        and all(state.branch_local_self_ref_alias_method_call_ir_checks.values())
        and all(state.self_cref_method_call_ir_checks.values())
        and all(state.nested_self_method_call_ir_checks.values())
        and all(state.nested_self_ref_method_call_ir_checks.values())
        and all(state.nested_self_cref_method_call_ir_checks.values())
        and all(state.self_field_method_call_ir_checks.values())
        and all(state.nested_self_field_method_call_ir_checks.values())
        and all(state.local_constructor_method_call_ir_checks.values())
        and all(state.nested_helper_local_constructor_method_call_ir_checks.values())
        and all(
            state.nested_helper_local_constructor_field_method_call_ir_checks.values()
        )
        and all(
            state.nested_helper_local_constructor_field_alias_method_call_ir_checks.values()
        )
        and all(state.local_constructor_field_method_call_ir_checks.values())
        and all(state.local_constructor_field_alias_method_call_ir_checks.values())
        and all(state.local_constructor_alias_method_call_ir_checks.values())
        and all(
            state.nested_helper_local_constructor_alias_method_call_ir_checks.values()
        )
        and all(state.active_unwind_ir_checks.values())
        and all(state.clean_ir_checks.values())
        and (not state.errors),
        "checks": state.checks,
        "direct_raise_ir": state.direct_raise_ir_checks,
        "direct_user_exception_constructor_raise_ir": state.direct_user_exception_raise_ir_checks,
        "direct_exception_propagating_call_ir": state.throwing_call_ir_checks,
        "user_exception_constructor_helper_call_ir": state.user_exception_call_ir_checks,
        "staticmethod_exception_propagating_call_ir": state.staticmethod_call_ir_checks,
        "nested_staticmethod_exception_propagating_call_ir": (
            state.nested_staticmethod_call_ir_checks
        ),
        "self_method_exception_propagating_call_ir": state.self_method_call_ir_checks,
        "self_ref_method_exception_propagating_call_ir": state.self_ref_method_call_ir_checks,
        "branch_local_self_ref_alias_exception_propagating_call_ir": (
            state.branch_local_self_ref_alias_method_call_ir_checks
        ),
        "self_cref_method_exception_propagating_call_ir": state.self_cref_method_call_ir_checks,
        "nested_self_method_exception_propagating_call_ir": state.nested_self_method_call_ir_checks,
        "nested_self_ref_method_exception_propagating_call_ir": (
            state.nested_self_ref_method_call_ir_checks
        ),
        "nested_self_cref_method_exception_propagating_call_ir": (
            state.nested_self_cref_method_call_ir_checks
        ),
        "self_field_method_exception_propagating_call_ir": state.self_field_method_call_ir_checks,
        "nested_self_field_method_exception_propagating_call_ir": (
            state.nested_self_field_method_call_ir_checks
        ),
        "local_constructor_method_exception_propagating_call_ir": (
            state.local_constructor_method_call_ir_checks
        ),
        "nested_helper_local_constructor_method_exception_propagating_call_ir": (
            state.nested_helper_local_constructor_method_call_ir_checks
        ),
        "nested_helper_local_constructor_field_method_exception_propagating_call_ir": (
            state.nested_helper_local_constructor_field_method_call_ir_checks
        ),
        "nested_helper_local_constructor_field_alias_exception_propagating_call_ir": (
            state.nested_helper_local_constructor_field_alias_method_call_ir_checks
        ),
        "local_constructor_field_method_exception_propagating_call_ir": (
            state.local_constructor_field_method_call_ir_checks
        ),
        "local_constructor_field_alias_exception_propagating_call_ir": (
            state.local_constructor_field_alias_method_call_ir_checks
        ),
        "local_constructor_alias_exception_propagating_call_ir": (
            state.local_constructor_alias_method_call_ir_checks
        ),
        "nested_helper_local_constructor_alias_exception_propagating_call_ir": (
            state.nested_helper_local_constructor_alias_method_call_ir_checks
        ),
        "static_no_unwind_constructor_ir": state.no_unwind_constructor_ir_checks,
        "active_unwind_double_exception_ir": state.active_unwind_ir_checks,
        "clean_no_unwind_helper_ir": state.clean_ir_checks,
        "errors": state.errors,
    }
