"""Control-flow state handling for HIR type inference."""

from __future__ import annotations

from cyc.exceptions import BUILTIN_EXCEPTIONS
from cyc.hir.nodes import (
    HirBreak,
    HirContinue,
    HirFor,
    HirIf,
    HirPrimitiveType,
    HirRefType,
    HirRaise,
    HirReturn,
    HirStatement,
    HirTry,
    HirUnresolvedType,
    HirVarDecl,
    HirWhile,
    PrimitiveKind,
)
from cyc.hir.semantic_analysis.const_eval import ConstEvalError, eval_const_expr
from cyc.hir.semantic_analysis.match_flow import MatchFlowInferenceMixin


class FlowInferenceMixin(MatchFlowInferenceMixin):
    """Track definite assignment and definite ref deletion across statements."""

    def _flow_snapshot(self) -> tuple[set[str], set[str]]:
        return set(self._assigned), set(self._deleted_refs)

    def _flow_restore(self, snapshot: tuple[set[str], set[str]]) -> None:
        assigned, deleted_refs = snapshot
        self._assigned = set(assigned)
        self._deleted_refs = set(deleted_refs)

    def _flow_intersection(self, snapshots: list[tuple[set[str], set[str]]]) -> tuple[set[str], set[str]]:
        if not snapshots:
            return set(), set()
        assigned_sets = [assigned for assigned, _ in snapshots]
        deleted_sets = [deleted_refs for _, deleted_refs in snapshots]
        return set.intersection(*assigned_sets), set.intersection(*deleted_sets)

    def _infer_flow_body(self, body) -> tuple[set[str], set[str]]:
        for stmt in body:
            self._infer_stmt(stmt)
        return self._flow_snapshot()

    def _infer_if_stmt(self, stmt: HirIf) -> None:
        self._infer_expr(stmt.cond)
        incoming = self._flow_snapshot()
        branch_states: list[tuple[set[str], set[str]]] = []
        fallthrough_possible = True

        cond_value = self._const_bool(stmt.cond)
        if cond_value is not False:
            self._flow_restore(incoming)
            branch_states.append(self._infer_flow_body(stmt.then_body))
        if cond_value is True:
            fallthrough_possible = False

        for cond, body in stmt.elif_clauses:
            if not fallthrough_possible:
                break
            self._flow_restore(incoming)
            self._infer_expr(cond)
            cond_value = self._const_bool(cond)
            if cond_value is not False:
                self._flow_restore(incoming)
                branch_states.append(self._infer_flow_body(body))
            if cond_value is True:
                fallthrough_possible = False

        if stmt.else_body and fallthrough_possible:
            self._flow_restore(incoming)
            branch_states.append(self._infer_flow_body(stmt.else_body))
        elif fallthrough_possible:
            branch_states.append((set(incoming[0]), set(incoming[1])))

        self._flow_restore(self._flow_intersection(branch_states))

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
        incoming: tuple[set[str], set[str]],
    ) -> list[tuple[set[str], set[str]]]:
        self._flow_restore(incoming)
        return self._collect_break_states_in_block(body)

    def _collect_break_states_in_block(self, body: list[HirStatement]) -> list[tuple[set[str], set[str]]]:
        break_states: list[tuple[set[str], set[str]]] = []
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
            self._infer_stmt(child)
        return break_states

    def _collect_break_states_in_if(
        self,
        stmt: HirIf,
        incoming: tuple[set[str], set[str]],
    ) -> tuple[list[tuple[set[str], set[str]]], tuple[set[str], set[str]] | None]:
        branch_specs = self._reachable_if_branch_specs(stmt)
        branch_breaks: list[tuple[set[str], set[str]]] = []
        fallthrough_states: list[tuple[set[str], set[str]]] = []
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

    def _reachable_if_branch_specs(self, stmt: HirIf) -> list[list[HirStatement]]:
        specs: list[list[HirStatement]] = []
        fallthrough_possible = True
        cond_value = self._const_bool(stmt.cond)
        if cond_value is not False:
            specs.append(stmt.then_body)
        if cond_value is True:
            fallthrough_possible = False
        for cond, body in stmt.elif_clauses:
            if not fallthrough_possible:
                break
            self._infer_expr(cond)
            cond_value = self._const_bool(cond)
            if cond_value is not False:
                specs.append(body)
            if cond_value is True:
                fallthrough_possible = False
        if stmt.else_body and fallthrough_possible:
            specs.append(stmt.else_body)
        return specs

    def _if_has_implicit_fallthrough(self, stmt: HirIf) -> bool:
        fallthrough_possible = True
        cond_value = self._const_bool(stmt.cond)
        if cond_value is True:
            fallthrough_possible = False
        for cond, _body in stmt.elif_clauses:
            if not fallthrough_possible:
                return False
            cond_value = self._const_bool(cond)
            if cond_value is True:
                fallthrough_possible = False
        return fallthrough_possible and stmt.else_body is None

    def _block_can_fallthrough(self, body: list[HirStatement]) -> bool:
        for child in body:
            if isinstance(child, (HirBreak, HirContinue, HirRaise, HirReturn)):
                return False
            if isinstance(child, HirIf):
                branch_specs = self._reachable_if_branch_specs(child)
                if not branch_specs or self._if_has_implicit_fallthrough(child):
                    continue
                if not any(self._block_can_fallthrough(branch) for branch in branch_specs):
                    return False
        return True

    def _const_bool(self, expr) -> bool | None:
        try:
            return bool(eval_const_expr(expr))
        except ConstEvalError:
            return None

    def _infer_for_stmt_flow(self, stmt: HirFor) -> None:
        incoming = self._flow_snapshot()
        self._infer_for_stmt(stmt)
        self._flow_restore(incoming)

    def _infer_try_stmt(self, stmt: HirTry) -> None:
        incoming = self._flow_snapshot()

        body_state = self._infer_flow_body(stmt.body)
        branch_states = [body_state]
        try_deleted_delta = body_state[1] - incoming[1]
        catch_decls = getattr(stmt, "_catch_decls", [])

        for index, (exc_type, as_name, body) in enumerate(stmt.catch_clauses):
            self._flow_restore(incoming)
            self._deleted_refs.update(try_deleted_delta)
            self._check_catch_exception_type(exc_type)
            if as_name:
                catch_decl = catch_decls[index] if index < len(catch_decls) else None
                if isinstance(catch_decl, HirVarDecl):
                    catch_decl.resolved_type = self._catch_binding_inferred_type(exc_type, catch_decl)
                self._assigned.add(as_name)
            self._catch_depth += 1
            try:
                assigned, deleted_refs = self._infer_flow_body(body)
            finally:
                self._catch_depth -= 1
            if as_name and as_name not in incoming[0]:
                assigned.discard(as_name)
            branch_states.append((assigned, deleted_refs))

        self._flow_restore(self._flow_intersection(branch_states))
        if stmt.finally_body:
            self._infer_flow_body(stmt.finally_body)

    def _catch_binding_inferred_type(self, exc_type: str, catch_decl: HirVarDecl) -> HirUnresolvedType | HirRefType:
        if catch_decl.type_annotation is not None:
            return self._resolve_type(catch_decl.type_annotation)
        if exc_type in getattr(self, "_classes", {}):
            return HirRefType(inner=HirUnresolvedType(name=exc_type))
        return HirUnresolvedType(name="ExceptionRecord")

    def _check_catch_exception_type(self, exc_type: str) -> None:
        if exc_type in BUILTIN_EXCEPTIONS:
            return
        if exc_type in getattr(self, "_classes", {}) and self._is_exception_class_name(exc_type):
            return
        raise self._type_error_cls(f"catch type {exc_type} must inherit BaseException")
