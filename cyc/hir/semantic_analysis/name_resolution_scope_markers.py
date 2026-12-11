"""Scope-read marking and loop-break detection for control-flow name resolution."""

from __future__ import annotations

from abc import ABC
from typing import TYPE_CHECKING, override

from cyc.hir.match_coverage import (
    match_case_guard_value,
    match_case_is_exhaustive_wildcard,
)
from cyc.hir.nodes import (
    HirBreak,
    HirContinue,
    HirIf,
    HirMatch,
    HirRaise,
    HirReturn,
    HirStatement,
    HirTry,
    HirWhile,
)

if TYPE_CHECKING:
    from cyc.hir.semantic_analysis.name_resolution_flow_contract import (
        FlowNameResolutionContext,
    )

    class _FlowNameResolutionMixinBase(FlowNameResolutionContext, ABC):
        pass
else:

    class _FlowNameResolutionMixinBase:
        pass


__all__: list[str] = ["ScopeMarkerNameResolutionMixin"]


class ScopeMarkerNameResolutionMixin(_FlowNameResolutionMixinBase, ABC):
    """Maintain outer-read markers and check whether a loop body contains a current-level break."""

    @override
    def _record_outer_read_before_local_write(
        self: FlowNameResolutionContext,
        name: str,
    ) -> None:
        if not self._is_outer_binding_name(name):
            return
        self._current_scope.binding_scope().outer_reads_before_local_write.add(name)

    @override
    def _check_implicit_local_write_after_outer_read(
        self: FlowNameResolutionContext,
        name: str,
    ) -> None:
        if name not in self._current_scope.binding_scope().outer_reads_before_local_write:
            return
        raise self._name_error(
            f"ambiguous name {name}: read from an outer binding before creating a local binding"
        )

    @override
    def _outer_read_marker(self: FlowNameResolutionContext) -> set[str]:
        return set(self._current_scope.binding_scope().outer_reads_before_local_write)

    @override
    def _set_outer_read_marker(
        self: FlowNameResolutionContext,
        reads: set[str],
    ) -> None:
        marker = self._current_scope.binding_scope().outer_reads_before_local_write
        marker.clear()
        marker.update(reads)

    @override
    def _merge_outer_read_marker(
        self: FlowNameResolutionContext,
        reads: set[str],
    ) -> None:
        merged = self._outer_read_marker()
        merged.update(reads)
        self._set_outer_read_marker(merged)

    @override
    def _check_if_outer_read_local_write_ambiguity(
        self: FlowNameResolutionContext,
        stmt: HirIf,
    ) -> None:
        branch_bodies = self._reachable_if_branch_bodies(stmt)
        self._check_branch_outer_read_local_write_ambiguity(branch_bodies)

    @override
    def _reachable_if_branch_bodies(
        self: FlowNameResolutionContext,
        stmt: HirIf,
    ) -> list[list[HirStatement]]:
        branch_bodies: list[list[HirStatement]] = []
        fallthrough_possible = True

        cond_value = self._const_bool(stmt.cond)
        if cond_value is not False:
            branch_bodies.append(stmt.then_body)
        if cond_value is True:
            fallthrough_possible = False

        for cond, body in stmt.elif_clauses:
            if not fallthrough_possible:
                break
            cond_value = self._const_bool(cond)
            if cond_value is not False:
                branch_bodies.append(body)
            if cond_value is True:
                fallthrough_possible = False

        if stmt.else_body and fallthrough_possible:
            branch_bodies.append(stmt.else_body)
        return branch_bodies

    @override
    def _block_has_break_to_current_loop(
        self: FlowNameResolutionContext,
        body: list[HirStatement],
    ) -> bool:
        for child in body:
            if isinstance(child, HirBreak):
                return True
            if isinstance(child, (HirContinue, HirRaise, HirReturn)):
                return False
            if isinstance(child, HirIf):
                branch_bodies = self._reachable_if_branch_bodies(child)
                if any(
                    self._block_has_break_to_current_loop(branch)
                    for branch in branch_bodies
                ):
                    return True
                if not self._if_variant_union_has_implicit_fallthrough(child):
                    return False
                continue
            if isinstance(child, HirMatch):
                has_wildcard = False
                for case_index, case in enumerate(child.cases):
                    if match_case_guard_value(case) is False:
                        continue
                    if self._block_has_break_to_current_loop(case.body):
                        return True
                    if match_case_is_exhaustive_wildcard(
                        case,
                        child.cases[case_index - 1] if case_index else None,
                    ):
                        has_wildcard = True
                        break
                if has_wildcard and not self._name_resolution_match_can_fallthrough(
                    child
                ):
                    return False
                continue
            if isinstance(child, HirTry):
                if child.finally_body and self._block_has_break_to_current_loop(
                    child.finally_body
                ):
                    return True
                if (
                    child.finally_body
                    and not self._name_resolution_block_can_fallthrough(
                        child.finally_body
                    )
                ):
                    return False
                if self._block_has_break_to_current_loop(child.body):
                    return True
                if any(
                    self._block_has_break_to_current_loop(except_body)
                    for _exc_type, _as_name, except_body in child.except_clauses
                ):
                    return True
                if not self._name_resolution_try_can_fallthrough(child):
                    return False
                continue
            if isinstance(
                child,
                HirWhile,
            ) and self._name_resolution_stmt_stops_current_flow(child):
                return False
        return False
