"""Statement-level exception boundary scan for destructors."""

from __future__ import annotations

from typing import override

from cyc.hir.nodes import (
    HirAssign,
    HirBreak,
    HirContinue,
    HirExpression,
    HirExprStmt,
    HirFor,
    HirGlobal,
    HirIf,
    HirListLiteral,
    HirMatch,
    HirMatchCase,
    HirNameRef,
    HirNonlocal,
    HirPass,
    HirRaise,
    HirReturn,
    HirStatement,
    HirTupleLiteral,
    HirVarDecl,
    HirWhile,
)
from cyc.hir.semantic_analysis.call_expression_host import (
    CallExpressionInferenceMixinBase,
)

__all__: list[str] = ["CallDestructorStatementMixin"]


class CallDestructorStatementMixin(CallExpressionInferenceMixinBase):
    """Scan destructor statements and maintain receiver proofs."""

    @override
    def _destructor_stmt_uses_restricted_exception_boundary(
        self,
        stmt: HirStatement,
        visiting: set[int],
        local_receivers: set[str],
        self_ref_receivers: set[str],
    ) -> bool:
        for scanner in (
            self._destructor_simple_stmt_uses_restricted_boundary,
            self._destructor_branch_stmt_uses_restricted_boundary,
            self._destructor_loop_match_stmt_uses_restricted_boundary,
        ):
            result = scanner(stmt, visiting, local_receivers, self_ref_receivers)
            if result is not None:
                return result
        return not isinstance(
            stmt,
            (HirBreak, HirContinue, HirPass, HirNonlocal, HirGlobal),
        )

    def _destructor_simple_stmt_uses_restricted_boundary(
        self,
        stmt: HirStatement,
        visiting: set[int],
        local_receivers: set[str],
        self_ref_receivers: set[str],
    ) -> bool | None:
        if isinstance(stmt, HirRaise):
            return self._destructor_raise_expr_uses_restricted_exception_boundary(
                stmt.expr,
                visiting,
                local_receivers,
                self_ref_receivers,
            )
        if isinstance(stmt, HirVarDecl):
            if (
                stmt.initializer is not None
                and self._destructor_expr_uses_restricted_exception_boundary(
                    stmt.initializer,
                    visiting,
                    local_receivers,
                    self_ref_receivers,
                )
            ):
                return True
            self._destructor_update_scanned_local_constructor_receiver(
                stmt.name,
                stmt.initializer,
                local_receivers,
            )
            self._destructor_update_scanned_self_ref_receiver(
                stmt.name,
                stmt.initializer,
                self_ref_receivers,
            )
            return False
        if isinstance(stmt, HirAssign):
            if self._destructor_expr_uses_restricted_exception_boundary(
                stmt.target,
                visiting,
                local_receivers,
                self_ref_receivers,
            ) or self._destructor_expr_uses_restricted_exception_boundary(
                stmt.value,
                visiting,
                local_receivers,
                self_ref_receivers,
            ):
                return True
            if isinstance(stmt.target, HirNameRef):
                self._destructor_update_scanned_local_constructor_receiver(
                    stmt.target.name,
                    stmt.value,
                    local_receivers,
                )
                self._destructor_update_scanned_self_ref_receiver(
                    stmt.target.name,
                    stmt.value,
                    self_ref_receivers,
                )
            return False
        if isinstance(stmt, HirReturn):
            return (
                stmt.value is not None
                and self._destructor_expr_uses_restricted_exception_boundary(
                    stmt.value,
                    visiting,
                    local_receivers,
                    self_ref_receivers,
                )
            )
        if isinstance(stmt, HirExprStmt):
            return self._destructor_expr_uses_restricted_exception_boundary(
                stmt.expr,
                visiting,
                local_receivers,
                self_ref_receivers,
            )
        return None

    def _destructor_branch_stmt_uses_restricted_boundary(
        self,
        stmt: HirStatement,
        visiting: set[int],
        local_receivers: set[str],
        self_ref_receivers: set[str],
    ) -> bool | None:
        if isinstance(stmt, HirIf):
            if self._destructor_expr_uses_restricted_exception_boundary(
                stmt.cond,
                visiting,
                local_receivers,
                self_ref_receivers,
            ):
                return True
            assigned_names = self._destructor_assigned_names_in_body(stmt.then_body)
            if self._destructor_body_uses_restricted_exception_boundary(
                stmt.then_body,
                visiting,
                local_receivers,
                self_ref_receivers,
            ):
                return True
            for cond, body in stmt.elif_clauses:
                assigned_names.update(self._destructor_assigned_names_in_body(body))
                if self._destructor_expr_uses_restricted_exception_boundary(
                    cond,
                    visiting,
                    local_receivers,
                    self_ref_receivers,
                ) or self._destructor_body_uses_restricted_exception_boundary(
                    body,
                    visiting,
                    local_receivers,
                    self_ref_receivers,
                ):
                    return True
            if stmt.else_body:
                assigned_names.update(
                    self._destructor_assigned_names_in_body(stmt.else_body)
                )
                if self._destructor_body_uses_restricted_exception_boundary(
                    stmt.else_body,
                    visiting,
                    local_receivers,
                    self_ref_receivers,
                ):
                    return True
            self._destructor_invalidate_receiver_proofs(
                assigned_names, local_receivers, self_ref_receivers
            )
            return False
        if isinstance(stmt, HirWhile):
            if self._destructor_expr_uses_restricted_exception_boundary(
                stmt.cond,
                visiting,
                local_receivers,
                self_ref_receivers,
            ):
                return True
            if self._destructor_body_uses_restricted_exception_boundary(
                stmt.body,
                visiting,
                local_receivers,
                self_ref_receivers,
            ):
                return True
            self._destructor_invalidate_receiver_proofs(
                self._destructor_assigned_names_in_body(stmt.body),
                local_receivers,
                self_ref_receivers,
            )
            return False
        return None

    def _destructor_loop_match_stmt_uses_restricted_boundary(
        self,
        stmt: HirStatement,
        visiting: set[int],
        local_receivers: set[str],
        self_ref_receivers: set[str],
    ) -> bool | None:
        if isinstance(stmt, HirFor):
            if self._destructor_expr_uses_restricted_exception_boundary(
                stmt.iterable,
                visiting,
                local_receivers,
                self_ref_receivers,
            ):
                return True
            body_local_receivers = set(local_receivers)
            body_self_ref_receivers = set(self_ref_receivers)
            for_target_names = self._destructor_assigned_names_in_for_target(stmt)
            self._destructor_invalidate_receiver_proofs(
                for_target_names,
                body_local_receivers,
                body_self_ref_receivers,
            )
            prev_flow_local_receivers = set(
                self._destructor_local_constructor_receivers
            )
            prev_flow_self_ref_receivers = set(self._destructor_self_ref_receivers)
            self._destructor_local_constructor_receivers.clear()
            self._destructor_local_constructor_receivers.update(
                prev_flow_local_receivers - for_target_names
            )
            self._destructor_self_ref_receivers.clear()
            self._destructor_self_ref_receivers.update(
                prev_flow_self_ref_receivers - for_target_names
            )
            try:
                if self._destructor_body_uses_restricted_exception_boundary(
                    stmt.body,
                    visiting,
                    body_local_receivers,
                    body_self_ref_receivers,
                ):
                    return True
            finally:
                self._destructor_local_constructor_receivers.clear()
                self._destructor_local_constructor_receivers.update(
                    prev_flow_local_receivers
                )
                self._destructor_self_ref_receivers.clear()
                self._destructor_self_ref_receivers.update(prev_flow_self_ref_receivers)
            assigned_names = self._destructor_assigned_names_in_body(stmt.body)
            self._destructor_invalidate_receiver_proofs(
                assigned_names, local_receivers, self_ref_receivers
            )
            return False
        if isinstance(stmt, HirMatch):
            if self._destructor_expr_uses_restricted_exception_boundary(
                stmt.subject,
                visiting,
                local_receivers,
                self_ref_receivers,
            ):
                return True
            assigned_names: set[str] = set()
            for case in stmt.cases:
                case_local_receivers = set(local_receivers)
                case_self_ref_receivers = set(self_ref_receivers)
                case_bind_names = self._destructor_bound_names_in_match_case(case)
                assigned_names.update(case_bind_names)
                self._destructor_invalidate_receiver_proofs(
                    case_bind_names,
                    case_local_receivers,
                    case_self_ref_receivers,
                )
                assigned_names.update(
                    self._destructor_assigned_names_in_body(case.body)
                )
                if (
                    case.guard is not None
                    and self._destructor_expr_uses_restricted_exception_boundary(
                        case.guard,
                        visiting,
                        case_local_receivers,
                        case_self_ref_receivers,
                    )
                ):
                    return True
                if self._destructor_body_uses_restricted_exception_boundary(
                    case.body,
                    visiting,
                    case_local_receivers,
                    case_self_ref_receivers,
                ):
                    return True
            self._destructor_invalidate_receiver_proofs(
                assigned_names, local_receivers, self_ref_receivers
            )
            return False
        return None

    def _destructor_invalidate_receiver_proofs(
        self,
        names: set[str],
        local_receivers: set[str],
        self_ref_receivers: set[str],
    ) -> None:
        if not names:
            return
        local_receivers.difference_update(names)
        self_ref_receivers.difference_update(names)

    def _destructor_assigned_names_in_body(
        self,
        body: list[HirStatement] | None,
    ) -> set[str]:
        names: set[str] = set()
        for stmt in body or []:
            names.update(self._destructor_assigned_names_in_stmt(stmt))
        return names

    def _destructor_assigned_names_in_stmt(self, stmt: HirStatement) -> set[str]:
        if isinstance(stmt, HirVarDecl):
            return {stmt.name}
        if isinstance(stmt, HirAssign):
            return self._destructor_assigned_names_in_target(stmt.target)
        if isinstance(stmt, HirIf):
            names = self._destructor_assigned_names_in_body(stmt.then_body)
            for _, body in stmt.elif_clauses:
                names.update(self._destructor_assigned_names_in_body(body))
            names.update(self._destructor_assigned_names_in_body(stmt.else_body))
            return names
        if isinstance(stmt, (HirWhile, HirFor)):
            names = self._destructor_assigned_names_in_body(stmt.body)
            if isinstance(stmt, HirFor):
                names.update(self._destructor_assigned_names_in_for_target(stmt))
            return names
        if isinstance(stmt, HirMatch):
            names: set[str] = set()
            for case in stmt.cases:
                names.update(self._destructor_bound_names_in_match_case(case))
                names.update(self._destructor_assigned_names_in_body(case.body))
            return names
        return set()

    def _destructor_bound_names_in_match_case(
        self,
        case: HirMatchCase,
    ) -> set[str]:
        names: set[str] = set()
        bind_name = case.bind_name
        if bind_name:
            names.add(bind_name)
        for element in case.pattern_elements:
            names.update(self._destructor_bound_names_in_match_case(element))
        for field in case.pattern_fields:
            names.update(self._destructor_bound_names_in_match_case(field))
        return names

    def _destructor_assigned_names_in_for_target(self, stmt: HirFor) -> set[str]:
        names = set(stmt.targets)
        names.update(self._destructor_assigned_names_in_target(stmt.target))
        return names

    def _destructor_assigned_names_in_target(
        self,
        target: HirExpression | str | None,
    ) -> set[str]:
        if isinstance(target, str):
            return {target}
        if isinstance(target, HirNameRef):
            return {target.name}
        if isinstance(target, (HirTupleLiteral, HirListLiteral)):
            names: set[str] = set()
            for element in target.elements:
                names.update(self._destructor_assigned_names_in_target(element))
            return names
        return set()
