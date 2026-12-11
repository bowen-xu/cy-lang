"""Exception record identity-preserving statement-flow analysis."""

from __future__ import annotations

from typing import TYPE_CHECKING, cast

from cyc.hir.nodes import (
    HirAssign,
    HirExpression,
    HirExprStmt,
    HirFunction,
    HirGlobal,
    HirIf,
    HirMatch,
    HirNameRef,
    HirNonlocal,
    HirPass,
    HirRaise,
    HirReturn,
    HirStatement,
    HirTypeAlias,
    HirVarDecl,
)
from cyc.mir.exception_analysis_host import ExceptionAnalysisHost
from cyc.mir.exception_catch_binding_contract import RecordIdentityVisitKey
from cyc.mir.exception_contract import ExceptBindingUseKind
from cyc.mir.exception_record_base_queries import ExceptionRecordBaseQueries

if TYPE_CHECKING:
    from cyc.hir.nodes import HirNode

__all__: list[str] = ["ExceptionRecordIdentityFlowMixin"]


class ExceptionRecordIdentityFlowMixin:
    """Encapsulate the recursive statement-flow closure for exception record identity."""

    host: ExceptionAnalysisHost = cast(ExceptionAnalysisHost, object())
    queries: ExceptionRecordBaseQueries = cast(ExceptionRecordBaseQueries, object())

    def stmt_is_exception_record_view_reraise(
        self,
        stmt: HirStatement,
        record_names: set[str],
        container_names: set[str] | None = None,
    ) -> bool:
        """Determine whether a statement rethrows the current exception record view."""

        return isinstance(stmt, HirRaise) and self.expr_is_exception_record_view_expr(
            stmt.expr, record_names, container_names
        )

    def expr_is_exception_record_view_expr(
        self,
        expr: HirExpression | None,
        record_names: set[str],
        container_names: set[str] | None = None,
    ) -> bool:
        """Determine whether an expression preserves exception record view identity."""

        if self.queries.expr_is_exception_record_name(expr, record_names):
            return True
        source_name = self.exception_record_identity_call_source_name(expr)
        if source_name in record_names:
            return True
        return bool(container_names) and any(
            self.queries.expr_is_exception_record_container_literal_index_path(
                expr, container_name
            )
            for container_name in container_names
        )

    def statements_return_exception_record_identity(
        self,
        body: list[HirStatement],
        record_names: set[str],
        visiting: set[RecordIdentityVisitKey],
    ) -> bool:
        """Determine whether a function body returns an exception record in an identity-preserving manner."""

        all_return, _ = self.statements_exception_record_identity_flow(
            body, record_names, visiting=visiting
        )
        return all_return

    def statements_exception_record_identity_flow(
        self,
        body: list[HirStatement],
        record_names: set[str],
        visiting: set[RecordIdentityVisitKey],
    ) -> tuple[bool, set[str] | None]:
        """Compute the identity-preserving return and fallthrough status for a sequence of statements."""

        current_names = set(record_names)
        for stmt in body:
            all_return, fallthrough_names = self.stmt_exception_record_identity_flow(
                stmt, current_names, visiting=visiting
            )
            if all_return and fallthrough_names is None:
                return (True, None)
            if fallthrough_names is None:
                return (False, None)
            current_names = fallthrough_names
        return (False, current_names)

    def stmt_exception_record_identity_flow(
        self,
        stmt: HirStatement,
        record_names: set[str],
        visiting: set[RecordIdentityVisitKey],
    ) -> tuple[bool, set[str] | None]:
        """Compute the identity-preserving flow for a single statement."""

        alias_name, source_name = self.except_binding_alias_pair(stmt)
        if alias_name is not None and source_name in record_names:
            updated_names = set(record_names)
            updated_names.add(alias_name)
            return (False, updated_names)
        if isinstance(stmt, HirReturn):
            if self.return_value_is_exception_record_identity(
                stmt.value, record_names, visiting=visiting
            ):
                return (True, None)
            return (False, None)
        if isinstance(stmt, HirIf):
            return self.if_exception_record_identity_flow(
                stmt, record_names, visiting=visiting
            )
        if isinstance(stmt, HirMatch):
            return self.match_exception_record_identity_flow(
                stmt, record_names, visiting=visiting
            )
        if self.stmt_is_exception_record_identity_view_only(
            stmt, record_names, visiting
        ):
            return (False, set(record_names))
        return (False, None)

    def stmt_is_exception_record_identity_view_only(
        self,
        stmt: HirStatement,
        record_names: set[str],
        visiting: set[RecordIdentityVisitKey],
    ) -> bool:
        """Determine whether a statement only observes the exception record view."""

        if isinstance(
            stmt, (HirTypeAlias, HirFunction, HirPass, HirGlobal, HirNonlocal)
        ):
            return True
        if not isinstance(stmt, (HirVarDecl, HirAssign, HirExprStmt)):
            return False
        for name in record_names:
            if self.stmt_redefines_name(stmt, name):
                return False
        for expr in self.host._stmt_expressions(stmt):
            use_kind = self.expr_exception_record_param_use_kind(
                record_names, expr, visiting=visiting
            )
            if use_kind not in {
                ExceptBindingUseKind.UNUSED,
                ExceptBindingUseKind.ZERO_COST_RECORD_VIEW,
            }:
                return False
        return True

    def return_value_is_exception_record_identity(
        self,
        value: HirExpression | None,
        record_names: set[str],
        visiting: set[RecordIdentityVisitKey],
    ) -> bool:
        """Determine whether a return value preserves exception record identity."""

        if isinstance(value, HirNameRef):
            return value.name in record_names
        source_name = self.exception_record_identity_call_source_name(
            value, visiting=visiting
        )
        return source_name in record_names

    def if_exception_record_identity_flow(
        self, stmt: HirIf, record_names: set[str], visiting: set[RecordIdentityVisitKey]
    ) -> tuple[bool, set[str] | None]:
        """Compute the identity-preserving flow for if/elif/else."""

        if not self.expr_is_exception_record_identity_view_condition(
            stmt.cond, record_names, visiting
        ):
            return (False, None)
        branch_flows = [
            self.statements_exception_record_identity_flow(
                stmt.then_body, record_names, visiting=visiting
            )
        ]
        for cond, body in stmt.elif_clauses:
            if not self.expr_is_exception_record_identity_view_condition(
                cond, record_names, visiting
            ):
                return (False, None)
            branch_flows.append(
                self.statements_exception_record_identity_flow(
                    body, record_names, visiting=visiting
                )
            )
        branch_flows.append(
            self.statements_exception_record_identity_flow(
                stmt.else_body or [], record_names, visiting=visiting
            )
        )
        return self.queries.merge_exception_record_identity_branch_flows(branch_flows)

    def match_exception_record_identity_flow(
        self,
        stmt: HirMatch,
        record_names: set[str],
        visiting: set[RecordIdentityVisitKey],
    ) -> tuple[bool, set[str] | None]:
        """Compute the identity-preserving flow for match."""

        if not self.expr_is_exception_record_identity_view_condition(
            stmt.subject, record_names, visiting
        ):
            return (False, None)
        if any(case.bind_name is not None for case in stmt.cases):
            return (False, None)
        for case in stmt.cases:
            if case.guard is not None and (
                not self.expr_is_exception_record_identity_view_condition(
                    case.guard, record_names, visiting
                )
            ):
                return (False, None)
        has_guard = any(case.guard is not None for case in stmt.cases)
        has_wildcard = any(case.kind == "wildcard" for case in stmt.cases)
        has_unguarded_wildcard = any(
            case.kind == "wildcard" and case.guard is None for case in stmt.cases
        )
        can_fallthrough_without_case = (
            has_guard
            and (not has_unguarded_wildcard)
            or (
                not has_guard
                and (not has_wildcard)
                and (
                    not self.host._zero_cost_match_has_exhaustive_bool_literal_cases(
                        stmt
                    )
                )
            )
        )
        branch_flows: list[tuple[bool, set[str] | None]] = []
        for case in stmt.cases:
            if case.kind not in {"wildcard", "literal"}:
                return (False, None)
            branch_flows.append(
                self.statements_exception_record_identity_flow(
                    case.body, record_names, visiting=visiting
                )
            )
        if can_fallthrough_without_case:
            branch_flows.append((False, set(record_names)))
        if not branch_flows:
            return (False, None)
        return self.queries.merge_exception_record_identity_branch_flows(branch_flows)

    def expr_is_exception_record_identity_view_condition(
        self,
        expr: HirExpression | None,
        record_names: set[str],
        visiting: set[RecordIdentityVisitKey],
    ) -> bool:
        """Determine whether a condition only observes the exception record view."""

        use_kind = self.expr_exception_record_param_use_kind(
            record_names, expr, visiting=visiting
        )
        return use_kind in {
            ExceptBindingUseKind.UNUSED,
            ExceptBindingUseKind.ZERO_COST_RECORD_VIEW,
        }

    def stmt_redefines_name(self, stmt: HirStatement, name: str) -> bool:
        """Determine whether a statement redefines a tracked exception record name."""

        if isinstance(stmt, HirVarDecl) and stmt.name == name:
            return True
        if isinstance(stmt, HirAssign):
            target = stmt.target
            if isinstance(target, HirNameRef) and target.name == name:
                return True
            if (
                self.expr_except_binding_use_kind(name, target)
                is not ExceptBindingUseKind.UNUSED
            ):
                return True
        return False

    if TYPE_CHECKING:
        def exception_record_identity_call_source_name(
            self,
            expr: HirExpression | None,
            visiting: set[RecordIdentityVisitKey] | None = None,
        ) -> str | None:
            """Resolve the source name of an identity call."""
            _ = (expr, visiting)
            raise NotImplementedError
        def except_binding_alias_pair(
            self, stmt: HirStatement
        ) -> tuple[str | None, str | None]:
            """Extract the alias and source name of an except binding."""
            _ = stmt
            raise NotImplementedError
        def expr_exception_record_param_use_kind(
            self,
            record_names: set[str],
            expr: HirNode | None,
            visiting: set[tuple[int, str]] | None = None,
        ) -> ExceptBindingUseKind:
            """Analyze exception record parameter usage in an expression."""
            _ = (record_names, expr, visiting)
            raise NotImplementedError
        def expr_except_binding_use_kind(
            self,
            name: str,
            expr: HirNode | None,
            record_view_aliases: set[str] | None = None,
        ) -> ExceptBindingUseKind:
            """Analyze except binding usage in an expression."""
            _ = (name, expr, record_view_aliases)
            raise NotImplementedError
