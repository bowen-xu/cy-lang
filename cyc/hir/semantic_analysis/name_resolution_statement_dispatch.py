"""Dispatch statement name resolution and maintain branch reachability."""

from __future__ import annotations

from typing import override

from cyc.hir.diagnostics import SemanticDiagnosticError
from cyc.hir.match_coverage import (
    match_case_guard_value,
    match_case_is_exhaustive_wildcard,
)
from cyc.hir.nodes import (
    HirAssign,
    HirBreak,
    HirContinue,
    HirDel,
    HirExprStmt,
    HirFor,
    HirFunction,
    HirGlobal,
    HirIf,
    HirMatch,
    HirNonlocal,
    HirRaise,
    HirReturn,
    HirScope,
    HirStatement,
    HirTry,
    HirTypeAlias,
    HirVarDecl,
    HirWhile,
)
from cyc.hir.semantic_analysis.name_resolution_statement_host import (
    StatementNameResolutionMixinBase,
)

__all__: list[str] = ["StatementDispatchNameResolutionMixin"]


class StatementDispatchNameResolutionMixin(StatementNameResolutionMixinBase):
    """Encapsulate name-binding rules for dispatch_and_flow."""

    @override
    def _resolve_stmt(self, stmt: HirStatement) -> HirStatement:
        if isinstance(stmt, HirVarDecl):
            self._resolve_var_decl(stmt)
        elif isinstance(stmt, HirTypeAlias):
            replacement = self._type_alias_stmt_subscript_fallback(stmt)
            if replacement is not stmt:
                assert isinstance(replacement, HirVarDecl)
                self._resolve_var_decl(replacement)
                return replacement
            self._resolve_type_alias_stmt(stmt)
        elif isinstance(stmt, HirReturn):
            if stmt.value:
                self._resolve_expr(stmt.value)
        elif isinstance(stmt, HirExprStmt):
            self._resolve_expr(stmt.expr)
        elif isinstance(stmt, HirDel):
            self._resolve_expr(stmt.target)
        elif isinstance(stmt, HirAssign):
            self._resolve_expr(stmt.value)
            self._resolve_assignment_target(stmt.target)
        elif isinstance(stmt, HirIf):
            self._resolve_if_stmt(stmt)
        elif isinstance(stmt, HirMatch):
            self._resolve_match_stmt(stmt)
        elif isinstance(stmt, HirWhile):
            self._resolve_expr(stmt.cond)
            for index, child in enumerate(stmt.body):
                stmt.body[index] = self._resolve_stmt(child)
        elif isinstance(stmt, HirFor):
            self._resolve_for_stmt(stmt)
        elif isinstance(stmt, HirTry):
            self._exception_region_functions.append(self._current_function)
            try:
                self._resolve_try_stmt(stmt)
            finally:
                _ = self._exception_region_functions.pop()
        elif isinstance(stmt, HirRaise):
            if stmt.expr:
                self._resolve_expr(stmt.expr)
        elif isinstance(stmt, HirNonlocal):
            self._resolve_nonlocal_stmt(stmt)
        elif isinstance(stmt, HirGlobal):
            self._resolve_global_stmt(stmt)
        elif isinstance(stmt, HirFunction):
            self._resolve_local_function_stmt(stmt)
        return stmt

    def _resolve_if_stmt(self, stmt: HirIf) -> None:
        stmt.isolated_exit_branches.clear()
        self._resolve_expr(stmt.cond)
        incoming_after_cond = self._outer_read_marker()
        branch_specs: list[tuple[int, list[HirStatement], set[str], bool]] = []
        cond_value = self._const_bool(stmt.cond)
        if cond_value is not False:
            branch_specs.append((0, stmt.then_body, incoming_after_cond, True))
        fallthrough_possible = cond_value is not True

        current_marker = set(incoming_after_cond)
        for branch_index, (cond, body) in enumerate(stmt.elif_clauses, 1):
            if fallthrough_possible:
                self._set_outer_read_marker(current_marker)
                self._resolve_expr(cond)
                current_marker = self._outer_read_marker()
                cond_value = self._const_bool(cond)
                if cond_value is not False:
                    branch_specs.append((branch_index, body, current_marker, True))
                if cond_value is True:
                    fallthrough_possible = False
            else:
                saved_marker = self._outer_read_marker()
                self._set_outer_read_marker(set())
                self._resolve_expr(cond)
                self._set_outer_read_marker(saved_marker)
                branch_specs.append((branch_index, body, set(), False))
        if stmt.else_body:
            branch_specs.append(
                (
                    len(stmt.elif_clauses) + 1,
                    stmt.else_body,
                    current_marker,
                    fallthrough_possible,
                )
            )
        self._prepare_if_variant_union_bindings(stmt)
        self._check_if_outer_read_local_write_ambiguity(stmt)
        parent_scope = self._current_scope
        incoming_symbols = dict(parent_scope.symbols)
        fallthrough_markers: list[set[str]] = []
        for branch_index, body, marker, reachable in branch_specs:
            isolated = (
                self._current_function is not None
                and not any(
                    function is self._current_function
                    for function in self._exception_region_functions
                )
                and self._body_exits_function(body)
            )
            if isolated:
                stmt.isolated_exit_branches.add(branch_index)
                # Copy current bindings instead of creating a sub-scope to preserve existing local-write semantics.
                self._current_scope = HirScope(  # pyright: ignore[reportUnannotatedClassAttribute]  # Temporarily hold lexical state during branch resolution
                    parent=parent_scope.parent,
                    symbols=dict(incoming_symbols),
                    overloads=dict(parent_scope.overloads),
                    imports=dict(parent_scope.imports),
                )
            try:
                final_marker, can_fallthrough = (
                    self._resolve_body_with_outer_read_marker(
                        body,
                        marker if reachable else set(),
                    )
                )
            finally:
                self._current_scope = parent_scope
            if reachable and can_fallthrough:
                fallthrough_markers.append(final_marker)
        if fallthrough_possible and not stmt.else_body:
            fallthrough_markers.append(current_marker)
        merged_marker: set[str] = (
            set[str]().union(*fallthrough_markers)
            if fallthrough_markers
            else current_marker
        )
        self._set_outer_read_marker(merged_marker)

    def _body_exits_function(self, body: list[HirStatement]) -> bool:
        """Isolate declarations only along paths proven to exit the function; keep existing bindings on unknown control flow."""
        for child in body:
            if isinstance(child, (HirReturn, HirRaise)):
                return True
            if isinstance(
                child,
                (
                    HirBreak,
                    HirContinue,
                    HirTry,
                    HirGlobal,
                    HirNonlocal,
                    HirFunction,
                    HirFor,
                    HirWhile,
                    HirMatch,
                ),
            ):
                return False
            if isinstance(child, HirIf):
                branches = self._reachable_if_branch_bodies(child)
                if any(
                    not self._body_has_safe_exit_operations(branch)
                    for branch in branches
                ):
                    return False
                if not self._if_variant_union_has_implicit_fallthrough(child) and all(
                    self._body_exits_function(branch) for branch in branches
                ):
                    return True
        return False

    def _body_has_safe_exit_operations(self, body: list[HirStatement]) -> bool:
        """Reject nested paths that may reach the loop continuation or mutate enclosing lexical bindings."""
        for child in body:
            if isinstance(
                child,
                (
                    HirBreak,
                    HirContinue,
                    HirTry,
                    HirGlobal,
                    HirNonlocal,
                    HirFunction,
                    HirFor,
                    HirWhile,
                    HirMatch,
                ),
            ):
                return False
            if isinstance(child, HirIf) and any(
                not self._body_has_safe_exit_operations(branch)
                for branch in self._reachable_if_branch_bodies(child)
            ):
                return False
        return True

    @override
    def _resolve_body_with_outer_read_marker(
        self,
        body: list[HirStatement],
        incoming: set[str],
    ) -> tuple[set[str], bool]:
        self._set_outer_read_marker(incoming)
        sink = self._diagnostic_sink
        for index, child in enumerate(body):
            if sink is None:
                body[index] = self._resolve_stmt(child)
            else:
                with sink.push_span(child.span):
                    try:
                        body[index] = self._resolve_stmt(child)
                    except SemanticDiagnosticError as err:
                        sink.record_exception(
                            err,
                            stage="name_resolution",
                            fallback_span=child.name_span or child.span,
                        )
                        if (
                            isinstance(child, HirVarDecl)
                            and self._current_scope.lookup_local(child.name) is None
                        ):
                            self._current_scope.define(child.name, child)
                        continue
            child = body[index]
            if self._name_resolution_stmt_stops_current_flow(child):
                return self._outer_read_marker(), False
        return self._outer_read_marker(), True

    @override
    def _name_resolution_stmt_stops_current_flow(self, stmt: HirStatement) -> bool:
        if isinstance(stmt, (HirBreak, HirContinue, HirRaise, HirReturn)):
            return True
        if isinstance(stmt, HirIf):
            return not self._name_resolution_if_can_fallthrough(stmt)
        if isinstance(stmt, HirMatch):
            return not self._name_resolution_match_can_fallthrough(stmt)
        if isinstance(stmt, HirTry):
            return not self._name_resolution_try_can_fallthrough(stmt)
        if isinstance(stmt, HirWhile):
            cond_value = self._const_bool(stmt.cond)
            return (
                cond_value is True
                and not self._name_resolution_block_can_fallthrough(stmt.body)
                and not self._block_has_break_to_current_loop(stmt.body)
            )
        return False

    @override
    def _name_resolution_block_can_fallthrough(self, body: list[HirStatement]) -> bool:
        for child in body:
            if self._name_resolution_stmt_stops_current_flow(child):
                return False
        return True

    @override
    def _name_resolution_if_can_fallthrough(self, stmt: HirIf) -> bool:
        branch_bodies = self._reachable_if_branch_bodies(stmt)
        if self._if_variant_union_has_implicit_fallthrough(stmt):
            return True
        return any(
            self._name_resolution_block_can_fallthrough(body) for body in branch_bodies
        )

    @override
    def _name_resolution_match_can_fallthrough(self, stmt: HirMatch) -> bool:
        has_wildcard = False
        for case_index, case in enumerate(stmt.cases):
            if match_case_guard_value(case) is False:
                continue
            if self._name_resolution_block_can_fallthrough(case.body):
                return True
            if match_case_is_exhaustive_wildcard(
                case,
                stmt.cases[case_index - 1] if case_index else None,
            ):
                has_wildcard = True
                break
        return not has_wildcard

    @override
    def _name_resolution_try_can_fallthrough(self, stmt: HirTry) -> bool:
        if stmt.finally_body and not self._name_resolution_block_can_fallthrough(
            stmt.finally_body
        ):
            return False
        if self._name_resolution_block_can_fallthrough(stmt.body):
            return True
        return any(
            self._name_resolution_block_can_fallthrough(body)
            for _exc_type, _as_name, body in stmt.except_clauses
        )
