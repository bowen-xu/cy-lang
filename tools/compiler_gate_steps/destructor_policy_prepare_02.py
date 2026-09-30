"""编译器 gate 的一个阶段实现。"""

from __future__ import annotations

from typing import Protocol

__all__: list[str] = []


class _DestructorPolicyPrepareState(Protocol):
    """声明 destructor-policy prepare-02 阶段的 state 能力。"""

    checks: dict[str, bool]
    for_stmt_source: str
    assigned_stmt_source: str
    match_bind_source: str
    match_flow_source: str
    errors: list[str]


def run(state: _DestructorPolicyPrepareState) -> object:
    """执行当前 gate 阶段。

    Args:
        state: gate 阶段共享状态。

    Returns:
        更新后的 gate 状态。"""
    state.checks["match_pattern_bindings_invalidate_receiver_proofs"] = (
        "case_local_receivers = set(local_receivers)" in state.for_stmt_source
        and "case_self_ref_receivers = set(self_ref_receivers)" in state.for_stmt_source
        and (
            "case_bind_names = self._destructor_bound_names_in_match_case(case)"
            in state.for_stmt_source
        )
        and ("self._destructor_invalidate_receiver_proofs(" in state.for_stmt_source)
        and (
            "names.update(self._destructor_bound_names_in_match_case(case))"
            in state.assigned_stmt_source
        )
        and ("bind_name = case.bind_name" in state.match_bind_source)
        and ("for element in case.pattern_elements" in state.match_bind_source)
        and ("for field in case.pattern_fields" in state.match_bind_source)
    )
    state.checks["match_pattern_bindings_clear_flow_receiver_proofs"] = (
        "case_bind_names = self._destructor_bound_names_in_match_case(case)"
        in state.match_flow_source
        and "self._destructor_local_constructor_receivers.difference_update("
        in state.match_flow_source
        and "case_bind_names" in state.match_flow_source
        and (
            "self._destructor_self_ref_receivers.difference_update(case_bind_names)"
            in state.match_flow_source
        )
        and ("self._infer_match_case_guard(case)" in state.match_flow_source)
    )
    state.errors = []
