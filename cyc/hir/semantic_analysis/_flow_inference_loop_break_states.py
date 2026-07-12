"""Flow inference 的 loop_break_states 职责分片。"""

from __future__ import annotations

__all__: list[str] = []

from cyc.hir.semantic_analysis.flow import (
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


class _FlowInferenceLoopBreakStates:
    """封装控制流推导的 loop_break_states 阶段。"""

    def _infer_while_stmt(self, stmt: HirWhile) -> None:
        self._infer_expr(stmt.cond)
        cond_value = self._const_bool(stmt.cond)
        if cond_value is False:
            return
        incoming = self._flow_snapshot()
        self._infer_flow_body(stmt.body)
        if cond_value is True:
            break_states = self._while_true_break_states(stmt.body, incoming)
            if break_states:
                self._flow_restore(self._flow_intersection(break_states))
                return
        self._flow_restore(incoming)

    def _while_true_break_states(
        self,
        body: list[HirStatement],
        incoming: tuple[set[str], set[str], set[str], set[str]],
    ) -> list[tuple[set[str], set[str], set[str], set[str]]]:
        self._flow_restore(incoming)
        return self._collect_break_states_in_block(body)

    def _collect_break_states_in_block(self, body: list[HirStatement]) -> list[tuple[set[str], set[str], set[str], set[str]]]:
        break_states: list[tuple[set[str], set[str], set[str], set[str]]] = []
        for child in body:
            if isinstance(child, HirBreak):
                break_states.append(self._flow_snapshot())
                return break_states
            if isinstance(child, (HirContinue, HirRaise, HirReturn)):
                return break_states
            if isinstance(child, HirIf):
                before_if = self._flow_snapshot()
                branch_breaks, fallthrough_state = self._collect_break_states_in_if(child, before_if)
                break_states.extend(branch_breaks)
                if fallthrough_state is None:
                    return break_states
                self._flow_restore(fallthrough_state)
                continue
            if isinstance(child, HirMatch):
                before_match = self._flow_snapshot()
                case_breaks, fallthrough_state = self._collect_break_states_in_match(child, before_match)
                break_states.extend(case_breaks)
                if fallthrough_state is None:
                    return break_states
                self._flow_restore(fallthrough_state)
                continue
            if isinstance(child, HirTry):
                before_try = self._flow_snapshot()
                try_breaks, fallthrough_state = self._collect_break_states_in_try(child, before_try)
                break_states.extend(try_breaks)
                if fallthrough_state is None:
                    return break_states
                self._flow_restore(fallthrough_state)
                continue
            self._infer_stmt(child)
        return break_states

    def _collect_break_states_in_if(
        self,
        stmt: HirIf,
        incoming: tuple[set[str], set[str], set[str], set[str]],
    ) -> tuple[
        list[tuple[set[str], set[str], set[str], set[str]]],
        tuple[set[str], set[str], set[str], set[str]] | None,
    ]:
        branch_specs = self._reachable_if_branch_specs(stmt)
        branch_breaks: list[tuple[set[str], set[str], set[str], set[str]]] = []
        fallthrough_states: list[tuple[set[str], set[str], set[str], set[str]]] = []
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

    def _collect_break_states_in_match(
        self,
        stmt: HirMatch,
        incoming: tuple[set[str], set[str], set[str], set[str]],
    ) -> tuple[
        list[tuple[set[str], set[str], set[str], set[str]]],
        tuple[set[str], set[str], set[str], set[str]] | None,
    ]:
        case_breaks: list[tuple[set[str], set[str], set[str], set[str]]] = []
        fallthrough_states: list[tuple[set[str], set[str], set[str], set[str]]] = []
        has_wildcard = False
        for case in stmt.cases:
            if self._match_case_is_statically_unreachable(stmt, case):
                continue
            self._flow_restore(incoming)
            narrowed_subject = getattr(case, "narrowed_subject_decl", None)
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
                self._match_narrowing_stack.pop()
            if self._block_can_fallthrough(case.body):
                fallthrough_states.append(self._flow_snapshot())
            if case.kind == "wildcard":
                has_wildcard = True
                break
        if not has_wildcard:
            fallthrough_states.append(incoming)
        if not fallthrough_states:
            return case_breaks, None
        return case_breaks, self._flow_intersection(fallthrough_states)

    def _collect_break_states_in_try(
        self,
        stmt: HirTry,
        incoming: tuple[set[str], set[str], set[str], set[str]],
    ) -> tuple[
        list[tuple[set[str], set[str], set[str], set[str]]],
        tuple[set[str], set[str], set[str], set[str]] | None,
    ]:
        self._flow_restore(incoming)
        body_breaks = self._collect_break_states_in_block(stmt.body)
        body_state = self._flow_snapshot()
        all_branch_states = [body_state, *body_breaks]
        fallthrough_states = [body_state] if self._block_can_fallthrough(stmt.body) else []
        break_states = list(body_breaks)
        try_deleted_delta = body_state[1] - incoming[1]
        except_decls = getattr(stmt, "_except_decls", [])

        for index, (exc_type, as_name, body) in enumerate(stmt.except_clauses):
            self._flow_restore(incoming)
            self._deleted_refs.update(try_deleted_delta)
            self._check_except_exception_type(exc_type)
            if as_name:
                except_decl = except_decls[index] if index < len(except_decls) else None
                if isinstance(except_decl, HirVarDecl):
                    except_decl.resolved_type = self._except_binding_inferred_type(exc_type, except_decl)
                self._assigned.add(as_name)
            self._except_depth += 1
            try:
                except_breaks = self._collect_break_states_in_block(body)
                assigned, deleted_refs, local_receivers, self_ref_receivers = self._flow_snapshot()
            finally:
                self._except_depth -= 1
            if as_name and as_name not in incoming[0]:
                assigned.discard(as_name)
                local_receivers.discard(as_name)
                self_ref_receivers.discard(as_name)
            except_state = (assigned, deleted_refs, local_receivers, self_ref_receivers)
            break_states.extend(except_breaks)
            all_branch_states.extend([except_state, *except_breaks])
            if self._block_can_fallthrough(body):
                fallthrough_states.append(except_state)

        all_branch_state = self._flow_intersection(all_branch_states)
        post_try_state = self._flow_intersection(fallthrough_states) if fallthrough_states else incoming
        if not stmt.finally_body:
            return break_states, post_try_state if fallthrough_states else None

        self._flow_restore(all_branch_state)
        self._infer_flow_body(stmt.finally_body)
        after_finally_state = self._flow_snapshot()
        if not self._block_can_fallthrough(stmt.finally_body):
            return [], None
        finally_assigned = after_finally_state[0] - all_branch_state[0]
        finally_deleted_refs = after_finally_state[1] - all_branch_state[1]
        finally_local_receivers = after_finally_state[2] - all_branch_state[2]
        finally_self_ref_receivers = after_finally_state[3] - all_branch_state[3]
        break_states = [
            (
                assigned | finally_assigned,
                deleted_refs | finally_deleted_refs,
                local_receivers | finally_local_receivers,
                self_ref_receivers | finally_self_ref_receivers,
            )
            for assigned, deleted_refs, local_receivers, self_ref_receivers in break_states
        ]
        fallthrough_state = (
            post_try_state[0] | finally_assigned,
            post_try_state[1] | finally_deleted_refs,
            post_try_state[2] | finally_local_receivers,
            post_try_state[3] | finally_self_ref_receivers,
        ) if fallthrough_states else None
        return break_states, fallthrough_state
