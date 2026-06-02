"""Control-flow state handling for HIR type inference."""

from __future__ import annotations

from cyc.hir.nodes import (
    HirFor,
    HirIf,
    HirPrimitiveType,
    HirTry,
    HirVarDecl,
    HirWhile,
    PrimitiveKind,
)
from cyc.hir.semantic_analysis.const_eval import ConstEvalError, eval_const_expr


class FlowInferenceMixin:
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
        if self._const_bool(stmt.cond) is False:
            return
        incoming = self._flow_snapshot()
        self._infer_flow_body(stmt.body)
        self._flow_restore(incoming)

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
        catch_decls = getattr(stmt, "_catch_decls", [])
        int64_type = HirPrimitiveType(kind=PrimitiveKind.INT64)

        for index, (_exc_type, as_name, body) in enumerate(stmt.catch_clauses):
            self._flow_restore(incoming)
            if as_name:
                catch_decl = catch_decls[index] if index < len(catch_decls) else None
                if isinstance(catch_decl, HirVarDecl):
                    catch_decl.resolved_type = int64_type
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
