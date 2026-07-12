"""Flow name resolution 的 scope_markers 职责分片。"""

from __future__ import annotations

__all__: list[str] = []

from cyc.hir.semantic_analysis.name_resolution_flow import (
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


class _FlowNameResolutionScopeMarkers:
    """封装名称解析控制流的 scope_markers 阶段。"""

    def _record_outer_read_before_local_write(self, name: str) -> None:
        if not self._is_outer_binding_name(name):
            return
        reads = getattr(self._current_scope, "_outer_reads_before_local_write", None)
        if reads is None:
            reads = set()
            self._current_scope._outer_reads_before_local_write = reads
        reads.add(name)

    def _check_implicit_local_write_after_outer_read(self, name: str) -> None:
        reads = getattr(self._current_scope, "_outer_reads_before_local_write", set())
        if name not in reads:
            return
        raise self._name_error(
            f"ambiguous name {name}: read from an outer binding before creating a local binding"
        )

    def _outer_read_marker(self) -> set[str]:
        return set(getattr(self._current_scope, "_outer_reads_before_local_write", set()))

    def _set_outer_read_marker(self, reads: set[str]) -> None:
        self._current_scope._outer_reads_before_local_write = set(reads)

    def _merge_outer_read_marker(self, reads: set[str]) -> None:
        merged = self._outer_read_marker()
        merged.update(reads)
        self._set_outer_read_marker(merged)

    def _check_if_outer_read_local_write_ambiguity(self, stmt: HirIf) -> None:
        branch_bodies = self._reachable_if_branch_bodies(stmt)
        self._check_branch_outer_read_local_write_ambiguity(branch_bodies)

    def _reachable_if_branch_bodies(self, stmt: HirIf) -> list[list[HirStatement]]:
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

    def _block_has_break_to_current_loop(self, body: list[HirStatement]) -> bool:
        for child in body:
            if isinstance(child, HirBreak):
                return True
            if isinstance(child, (HirContinue, HirRaise, HirReturn)):
                return False
            if isinstance(child, HirIf):
                branch_bodies = self._reachable_if_branch_bodies(child)
                if any(self._block_has_break_to_current_loop(branch) for branch in branch_bodies):
                    return True
                if not self._if_variant_union_has_implicit_fallthrough(child):
                    return False
                continue
            if isinstance(child, HirMatch):
                has_wildcard = False
                for case in child.cases:
                    if self._block_has_break_to_current_loop(case.body):
                        return True
                    if case.kind == "wildcard":
                        has_wildcard = True
                        break
                if has_wildcard and not self._name_resolution_match_can_fallthrough(child):
                    return False
                continue
            if isinstance(child, HirTry):
                if child.finally_body and self._block_has_break_to_current_loop(child.finally_body):
                    return True
                if child.finally_body and not self._name_resolution_block_can_fallthrough(child.finally_body):
                    return False
                if self._block_has_break_to_current_loop(child.body):
                    return True
                if any(self._block_has_break_to_current_loop(body) for _exc_type, _as_name, body in child.except_clauses):
                    return True
                if not self._name_resolution_try_can_fallthrough(child):
                    return False
                continue
            if isinstance(child, HirWhile):
                if self._name_resolution_stmt_stops_current_flow(child):
                    return False
        return False
