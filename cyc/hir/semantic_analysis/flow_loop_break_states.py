"""The loop_break_states responsibility slice of flow inference."""

from __future__ import annotations

from abc import ABC
from typing import TYPE_CHECKING, override

from cyc.hir.match_coverage import (
    match_case_guard_value,
    match_case_is_exhaustive_wildcard,
)
from cyc.hir.semantic_analysis.flow_contract import FlowState
from cyc.hir.statement_nodes import (
    HirBreak,
    HirContinue,
    HirIf,
    HirMatch,
    HirRaise,
    HirReturn,
    HirStatement,
    HirTry,
    HirVarDecl,
    HirWhile,
)

if TYPE_CHECKING:
    from cyc.hir.semantic_analysis.flow_contract import FlowInferenceContext

    class _FlowInferenceMixinBase(FlowInferenceContext, ABC):
        pass
else:

    class _FlowInferenceMixinBase:
        pass


__all__: list[str] = ["LoopBreakStateInferenceMixin"]


class LoopBreakStateInferenceMixin(_FlowInferenceMixinBase, ABC):
    """Encapsulate the loop_break_states phase of flow inference."""

    @override
    def _infer_while_stmt(
        self: FlowInferenceContext,
        stmt: HirWhile,
    ) -> None:
        self._infer_expr(stmt.cond)
        cond_value = self._const_bool(stmt.cond)
        if cond_value is False:
            return
        incoming = self._flow_snapshot()
        _ = self._infer_flow_body(stmt.body)
        if cond_value is True:
            break_states = self._while_true_break_states(stmt.body, incoming)
            if break_states:
                self._flow_restore(self._flow_intersection(break_states))
                return
        self._flow_restore(incoming)

    @override
    def _while_true_break_states(
        self: FlowInferenceContext,
        body: list[HirStatement],
        incoming: FlowState,
    ) -> list[FlowState]:
        self._flow_restore(incoming)
        return self._collect_break_states_in_block(body)

    @override
    def _collect_break_states_in_block(
        self: FlowInferenceContext,
        body: list[HirStatement],
    ) -> list[FlowState]:
        break_states: list[FlowState] = []
        for child in body:
            if isinstance(child, HirBreak):
                break_states.append(self._flow_snapshot())
                return break_states
            if isinstance(child, (HirContinue, HirRaise, HirReturn)):
                return break_states
            if isinstance(child, HirIf):
                before_if = self._flow_snapshot()
                branch_breaks, fallthrough_state = self._collect_break_states_in_if(
                    child, before_if
                )
                break_states.extend(branch_breaks)
                if fallthrough_state is None:
                    return break_states
                self._flow_restore(fallthrough_state)
                continue
            if isinstance(child, HirMatch):
                before_match = self._flow_snapshot()
                case_breaks, fallthrough_state = self._collect_break_states_in_match(
                    child, before_match
                )
                break_states.extend(case_breaks)
                if fallthrough_state is None:
                    return break_states
                self._flow_restore(fallthrough_state)
                continue
            if isinstance(child, HirTry):
                before_try = self._flow_snapshot()
                try_breaks, fallthrough_state = self._collect_break_states_in_try(
                    child, before_try
                )
                break_states.extend(try_breaks)
                if fallthrough_state is None:
                    return break_states
                self._flow_restore(fallthrough_state)
                continue
            self._infer_stmt(child)
        return break_states

    @override
    def _collect_break_states_in_if(
        self: FlowInferenceContext,
        stmt: HirIf,
        incoming: FlowState,
    ) -> tuple[list[FlowState], FlowState | None]:
        branch_specs = self._reachable_if_branch_specs(stmt)
        branch_breaks: list[FlowState] = []
        fallthrough_states: list[FlowState] = []
        for body in branch_specs:
            self._flow_restore(incoming)
            breaks = self._collect_break_states_in_block(body)
            branch_breaks.extend(breaks)
            if self._block_can_fallthrough(body):
                fallthrough_states.append(self._flow_snapshot())
        if not branch_specs or self._if_has_implicit_fallthrough(stmt):
            fallthrough_states.append(incoming)
        if not fallthrough_states:
            return branch_breaks, None
        return branch_breaks, self._flow_intersection(fallthrough_states)

    @override
    def _collect_break_states_in_match(
        self: FlowInferenceContext,
        stmt: HirMatch,
        incoming: FlowState,
    ) -> tuple[list[FlowState], FlowState | None]:
        case_breaks: list[FlowState] = []
        fallthrough_states: list[FlowState] = []
        has_wildcard = False
        for case_index, case in enumerate(stmt.cases):
            if (
                self._match_case_is_statically_unreachable(stmt, case)
                or match_case_guard_value(case) is False
            ):
                continue
            self._flow_restore(incoming)
            narrowed_subject = case.narrowed_subject_decl
            if isinstance(narrowed_subject, HirVarDecl):
                narrowed_type = self._match_case_narrowed_type(stmt, case)
                narrowed_subject.type_annotation = narrowed_type
                narrowed_subject.resolved_type = narrowed_type
                self._assigned.add(narrowed_subject.name)
            if case.bind_name:
                self._assigned.add(case.bind_name)
            self._mark_match_pattern_bindings_assigned(case)
            self._push_match_case_narrowing(stmt, case)
            try:
                case_breaks.extend(self._collect_break_states_in_block(case.body))
            finally:
                _ = self._match_narrowing_stack.pop()
            if self._block_can_fallthrough(case.body):
                fallthrough_states.append(self._flow_snapshot())
            if match_case_is_exhaustive_wildcard(
                case,
                stmt.cases[case_index - 1] if case_index else None,
            ):
                has_wildcard = True
                break
        if not has_wildcard:
            fallthrough_states.append(incoming)
        if not fallthrough_states:
            return case_breaks, None
        return case_breaks, self._flow_intersection(fallthrough_states)

    @override
    def _collect_break_states_in_try(
        self: FlowInferenceContext,
        stmt: HirTry,
        incoming: FlowState,
    ) -> tuple[list[FlowState], FlowState | None]:
        self._flow_restore(incoming)
        body_breaks = self._collect_break_states_in_block(stmt.body)
        body_state = self._flow_snapshot()
        all_branch_states = [body_state, *body_breaks]
        fallthrough_states = (
            [body_state] if self._block_can_fallthrough(stmt.body) else []
        )
        break_states = list(body_breaks)
        try_deleted_delta = body_state.deleted_refs - incoming.deleted_refs
        except_decls = stmt.except_decls

        for index, (exc_type, as_name, body) in enumerate(stmt.except_clauses):
            self._flow_restore(incoming)
            self._deleted_refs.update(try_deleted_delta)
            self._check_except_exception_type(exc_type)
            if as_name:
                except_decl = except_decls[index] if index < len(except_decls) else None
                if isinstance(except_decl, HirVarDecl):
                    except_decl.resolved_type = self._except_binding_inferred_type(
                        exc_type, except_decl
                    )
                self._assigned.add(as_name)
            # The flow host updates the except depth while collecting break states.
            self._except_depth += 1  # pyright: ignore[reportUnannotatedClassAttribute]
            try:
                except_breaks = self._collect_break_states_in_block(body)
                except_state = self._flow_snapshot()
            finally:
                self._except_depth -= 1
            if as_name and as_name not in incoming.assigned:
                except_state.assigned.discard(as_name)
                except_state.local_constructor_receivers.discard(as_name)
                except_state.self_ref_receivers.discard(as_name)
            break_states.extend(except_breaks)
            all_branch_states.extend([except_state, *except_breaks])
            if self._block_can_fallthrough(body):
                fallthrough_states.append(except_state)

        all_branch_state = self._flow_intersection(all_branch_states)
        post_try_state = (
            self._flow_intersection(fallthrough_states)
            if fallthrough_states
            else incoming
        )
        if not stmt.finally_body:
            return break_states, post_try_state if fallthrough_states else None

        self._flow_restore(all_branch_state)
        _ = self._infer_flow_body(stmt.finally_body)
        after_finally_state = self._flow_snapshot()
        if not self._block_can_fallthrough(stmt.finally_body):
            return [], None
        finally_assigned = after_finally_state.assigned - all_branch_state.assigned
        finally_deleted_refs = (
            after_finally_state.deleted_refs - all_branch_state.deleted_refs
        )
        finally_local_receivers = (
            after_finally_state.local_constructor_receivers
            - all_branch_state.local_constructor_receivers
        )
        finally_self_ref_receivers = (
            after_finally_state.self_ref_receivers - all_branch_state.self_ref_receivers
        )
        break_states = [
            FlowState(
                state.assigned | finally_assigned,
                state.deleted_refs | finally_deleted_refs,
                state.local_constructor_receivers | finally_local_receivers,
                state.self_ref_receivers | finally_self_ref_receivers,
            )
            for state in break_states
        ]
        fallthrough_state = (
            FlowState(
                post_try_state.assigned | finally_assigned,
                post_try_state.deleted_refs | finally_deleted_refs,
                post_try_state.local_constructor_receivers | finally_local_receivers,
                post_try_state.self_ref_receivers | finally_self_ref_receivers,
            )
            if fallthrough_states
            else None
        )
        return break_states, fallthrough_state
