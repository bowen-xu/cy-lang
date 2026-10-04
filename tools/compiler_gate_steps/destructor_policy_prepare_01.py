"""编译器 gate 的一个阶段实现。"""

from __future__ import annotations

from tools.compiler_gate_probe_contract import COMPILER_GATE_ROOT
from tools.compiler_gate_sources import read_gate_source
from tools.compiler_gate_state import CompilerGateState

__all__: list[str] = []


def run(state: CompilerGateState) -> object:
    """执行当前 gate 阶段。

    Args:
        state: gate 阶段共享状态。

    Returns:
        更新后的 gate 状态。"""
    state.checks = {
        "allows_direct_raise": False,
        "allows_direct_user_exception_constructor_raise": False,
        "allows_direct_exception_propagating_call": False,
        "allows_user_exception_constructor_helper_call": False,
        "allows_staticmethod_exception_propagating_call": False,
        "allows_nested_staticmethod_exception_propagating_call": False,
        "allows_self_method_exception_propagating_call": False,
        "allows_self_ref_method_exception_propagating_call": False,
        "allows_branch_local_self_ref_alias_exception_propagating_call": False,
        "allows_self_cref_method_exception_propagating_call": False,
        "allows_nested_self_method_exception_propagating_call": False,
        "allows_nested_self_ref_method_exception_propagating_call": False,
        "allows_nested_self_cref_method_exception_propagating_call": False,
        "allows_self_field_method_exception_propagating_call": False,
        "allows_local_constructor_method_exception_propagating_call": False,
        "allows_local_constructor_field_method_exception_propagating_call": False,
        "allows_local_constructor_field_alias_exception_propagating_call": False,
        "allows_nested_helper_local_constructor_method_exception_propagating_call": False,
        "allows_nested_helper_local_constructor_field_method_exception_propagating_call": False,
        "allows_nested_helper_local_constructor_field_alias_exception_propagating_call": False,
        "allows_local_constructor_alias_exception_propagating_call": False,
        "allows_nested_helper_local_constructor_alias_exception_propagating_call": False,
        "allows_static_no_unwind_constructor": False,
        "rejects_self_alias_exception_propagating_call": False,
        "rejects_control_flow_invalidated_self_ref_alias": False,
        "for_target_shadowing_invalidates_body_receiver_proofs": False,
        "allows_outer_receiver_after_scoped_for_target": False,
        "match_pattern_bindings_invalidate_receiver_proofs": False,
        "match_pattern_bindings_clear_flow_receiver_proofs": False,
        "rejects_for_target_shadowed_receiver": False,
        "rejects_match_pattern_binding_shadowed_receiver": False,
        "rejects_nested_helper_match_pattern_binding_shadowed_receiver": False,
        "rejects_hidden_helper_restricted_boundary": False,
        "rejects_hidden_try_finally_restricted_boundary": False,
        "rejects_hidden_manual_del_restricted_boundary": False,
        "rejects_hidden_staticmethod_restricted_boundary": False,
        "rejects_hidden_nested_staticmethod_restricted_boundary": False,
        "rejects_hidden_nested_self_method_restricted_boundary": False,
        "rejects_hidden_self_field_method_restricted_boundary": False,
        "rejects_cleanup_owning_nested_helper_local_constructor_field_alias": False,
        "rejects_cleanup_owning_constructor": False,
        "clean_no_unwind_helper": False,
    }
    state.direct_raise_ir_checks = {
        "has_invoke_destructor": False,
        "has_clean_destructor_cleanup_signature": False,
        "has_no_legacy_state": False,
        "has_no_call_exc_flag": False,
    }
    state.direct_user_exception_raise_ir_checks = {
        "has_invoke_destructor": False,
        "has_clean_destructor_cleanup_signature": False,
        "has_no_legacy_state": False,
        "has_no_call_exc_flag": False,
    }
    state.throwing_call_ir_checks = {
        "has_invoke_destructor": False,
        "has_clean_destructor_cleanup_signature": False,
        "has_no_legacy_state": False,
        "has_no_call_exc_flag": False,
    }
    state.user_exception_call_ir_checks = {
        "has_invoke_destructor": False,
        "has_clean_destructor_cleanup_signature": False,
        "has_no_legacy_state": False,
        "has_no_call_exc_flag": False,
    }
    state.staticmethod_call_ir_checks = {
        "has_invoke_destructor": False,
        "has_staticmethod_call": False,
        "has_clean_destructor_cleanup_signature": False,
        "has_no_legacy_state": False,
        "has_no_call_exc_flag": False,
    }
    state.nested_staticmethod_call_ir_checks = {
        "has_invoke_destructor": False,
        "has_helper_call": False,
        "has_nested_staticmethod_call": False,
        "has_clean_destructor_cleanup_signature": False,
        "has_no_legacy_state": False,
        "has_no_call_exc_flag": False,
    }
    state.self_method_call_ir_checks = {
        "has_invoke_destructor": False,
        "has_self_method_call": False,
        "has_clean_destructor_cleanup_signature": False,
        "has_no_legacy_state": False,
        "has_no_call_exc_flag": False,
    }
    state.self_ref_method_call_ir_checks = {
        "has_invoke_destructor": False,
        "has_self_ref_method_call": False,
        "has_clean_destructor_cleanup_signature": False,
        "has_no_legacy_state": False,
        "has_no_call_exc_flag": False,
    }
    state.branch_local_self_ref_alias_method_call_ir_checks = {
        "has_invoke_destructor": False,
        "has_branch_local_self_ref_method_call": False,
        "has_clean_destructor_cleanup_signature": False,
        "has_no_legacy_state": False,
        "has_no_call_exc_flag": False,
    }
    state.self_cref_method_call_ir_checks = {
        "has_invoke_destructor": False,
        "has_self_cref_method_call": False,
        "has_clean_destructor_cleanup_signature": False,
        "has_no_legacy_state": False,
        "has_no_call_exc_flag": False,
    }
    state.nested_self_method_call_ir_checks = {
        "has_invoke_destructor": False,
        "has_self_method_call": False,
        "has_nested_self_method_call": False,
        "has_clean_destructor_cleanup_signature": False,
        "has_no_legacy_state": False,
        "has_no_call_exc_flag": False,
    }
    state.nested_self_ref_method_call_ir_checks = {
        "has_invoke_destructor": False,
        "has_self_method_call": False,
        "has_nested_self_ref_method_call": False,
        "has_clean_destructor_cleanup_signature": False,
        "has_no_legacy_state": False,
        "has_no_call_exc_flag": False,
    }
    state.nested_self_cref_method_call_ir_checks = {
        "has_invoke_destructor": False,
        "has_self_method_call": False,
        "has_nested_self_cref_method_call": False,
        "has_clean_destructor_cleanup_signature": False,
        "has_no_legacy_state": False,
        "has_no_call_exc_flag": False,
    }
    state.self_field_method_call_ir_checks = {
        "has_invoke_destructor": False,
        "has_self_field_method_call": False,
        "has_clean_destructor_cleanup_signature": False,
        "has_no_legacy_state": False,
        "has_no_call_exc_flag": False,
    }
    state.nested_self_field_method_call_ir_checks = {
        "has_invoke_destructor": False,
        "has_self_method_call": False,
        "has_nested_self_field_method_call": False,
        "has_clean_destructor_cleanup_signature": False,
        "has_no_legacy_state": False,
        "has_no_call_exc_flag": False,
    }
    state.local_constructor_method_call_ir_checks = {
        "has_invoke_destructor": False,
        "has_local_method_call": False,
        "has_clean_destructor_cleanup_signature": False,
        "has_no_legacy_state": False,
        "has_no_call_exc_flag": False,
    }
    state.nested_helper_local_constructor_method_call_ir_checks = {
        "has_invoke_destructor": False,
        "has_helper_call": False,
        "has_local_method_call": False,
        "has_clean_destructor_cleanup_signature": False,
        "has_no_legacy_state": False,
        "has_no_call_exc_flag": False,
    }
    state.nested_helper_local_constructor_field_method_call_ir_checks = {
        "has_invoke_destructor": False,
        "has_helper_call": False,
        "has_local_field_method_call": False,
        "has_clean_destructor_cleanup_signature": False,
        "has_no_legacy_state": False,
        "has_no_call_exc_flag": False,
    }
    state.nested_helper_local_constructor_field_alias_method_call_ir_checks = {
        "has_invoke_destructor": False,
        "has_helper_call": False,
        "has_local_field_alias_method_call": False,
        "has_clean_destructor_cleanup_signature": False,
        "has_no_legacy_state": False,
        "has_no_call_exc_flag": False,
    }
    state.local_constructor_field_method_call_ir_checks = {
        "has_invoke_destructor": False,
        "has_local_field_method_call": False,
        "has_clean_destructor_cleanup_signature": False,
        "has_no_legacy_state": False,
        "has_no_call_exc_flag": False,
    }
    state.local_constructor_field_alias_method_call_ir_checks = {
        "has_invoke_destructor": False,
        "has_local_field_alias_method_call": False,
        "has_clean_destructor_cleanup_signature": False,
        "has_no_legacy_state": False,
        "has_no_call_exc_flag": False,
    }
    state.local_constructor_alias_method_call_ir_checks = {
        "has_invoke_destructor": False,
        "has_local_alias_method_call": False,
        "has_clean_destructor_cleanup_signature": False,
        "has_no_legacy_state": False,
        "has_no_call_exc_flag": False,
    }
    state.nested_helper_local_constructor_alias_method_call_ir_checks = {
        "has_invoke_destructor": False,
        "has_helper_call": False,
        "has_local_alias_method_call": False,
        "has_clean_destructor_cleanup_signature": False,
        "has_no_legacy_state": False,
        "has_no_call_exc_flag": False,
    }
    state.no_unwind_constructor_ir_checks = {
        "has_constructor_call": False,
        "has_clean_destructor_signature": False,
        "has_no_legacy_state": False,
        "has_no_call_exc_flag": False,
    }
    state.active_unwind_ir_checks = {
        "has_cleanup_landing": False,
        "calls_destructor_without_invoke": False,
        "does_not_invoke_destructor_to_local_handler": False,
        "has_no_legacy_state": False,
        "has_no_call_exc_flag": False,
    }
    state.clean_ir_checks = {
        "has_helper_call": False,
        "has_clean_destructor_signature": False,
        "has_no_legacy_state": False,
        "has_no_call_exc_flag": False,
    }
    state.call_expressions_source = read_gate_source(
        COMPILER_GATE_ROOT,
        "cyc/hir/semantic_analysis/call_destructor_statements.py",
    )
    state.loops_source = (COMPILER_GATE_ROOT / "cyc/hir/semantic_analysis/loops.py").read_text(
        encoding="utf-8"
    )
    state.match_flow_source = (
        COMPILER_GATE_ROOT / "cyc/hir/semantic_analysis/match_flow.py"
    ).read_text(encoding="utf-8")

    def method_source(source: str, name: str) -> str:
        """提供工具层的 method_source 操作。"""
        start = source.find(f"    def {name}(")
        if start < 0:
            return ""
        end = source.find("\n    def ", start + 1)
        return source[start:] if end < 0 else source[start:end]

    state.method_source = method_source
    state.for_stmt_source = "\n".join(
        (
            state.method_source(
                state.call_expressions_source,
                "_destructor_stmt_uses_restricted_exception_boundary",
            ),
            state.method_source(
                state.call_expressions_source,
                "_destructor_loop_match_stmt_uses_restricted_boundary",
            ),
        )
    )
    state.infer_for_source = state.method_source(state.loops_source, "_infer_for_stmt")
    state.assigned_stmt_source = state.method_source(
        state.call_expressions_source, "_destructor_assigned_names_in_stmt"
    )
    state.match_bind_source = state.method_source(
        state.call_expressions_source, "_destructor_bound_names_in_match_case"
    )
    state.for_target_source = state.method_source(
        state.call_expressions_source, "_destructor_assigned_names_in_for_target"
    )
    state.assigned_target_source = state.method_source(
        state.call_expressions_source, "_destructor_assigned_names_in_target"
    )
    state.checks["for_target_shadowing_invalidates_body_receiver_proofs"] = (
        "body_local_receivers = set(local_receivers)" in state.for_stmt_source
        and "body_self_ref_receivers = set(self_ref_receivers)" in state.for_stmt_source
        and (
            "for_target_names = self._destructor_assigned_names_in_for_target(stmt)"
            in state.for_stmt_source
        )
        and "prev_flow_local_receivers = set(" in state.for_stmt_source
        and "prev_flow_self_ref_receivers = set(" in state.for_stmt_source
        and "self._destructor_local_constructor_receivers" in state.for_stmt_source
        and "self._destructor_self_ref_receivers" in state.for_stmt_source
        and ("prev_flow_local_receivers - for_target_names" in state.for_stmt_source)
        and ("prev_flow_self_ref_receivers - for_target_names" in state.for_stmt_source)
        and "prev_destructor_local_receivers = set(" in state.infer_for_source
        and "prev_destructor_self_ref_receivers = set(" in state.infer_for_source
        and ("state.destructor_local_constructor_receivers" in state.infer_for_source)
        and "prev_destructor_local_receivers - target_names" in state.infer_for_source
        and ("state.destructor_self_ref_receivers" in state.infer_for_source)
        and "prev_destructor_self_ref_receivers - target_names" in state.infer_for_source
        and ("body_local_receivers" in state.for_stmt_source)
        and ("body_self_ref_receivers" in state.for_stmt_source)
        and ("_destructor_assigned_names_in_for_target(stmt)" in state.assigned_stmt_source)
        and ("names = set(stmt.targets)" in state.for_target_source)
        and ("stmt.target" in state.for_target_source)
        and ("isinstance(target, str)" in state.assigned_target_source)
    )
