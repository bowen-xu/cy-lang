"""Branch read/write ambiguity checks for name resolution control flow."""

from __future__ import annotations

from abc import ABC
from typing import TYPE_CHECKING, override

from cyc.hir.nodes import HirStatement, HirTry

if TYPE_CHECKING:
    from cyc.hir.semantic_analysis.name_resolution_flow_contract import (
        FlowNameResolutionContext,
    )

    class _FlowNameResolutionMixinBase(FlowNameResolutionContext, ABC):
        pass
else:

    class _FlowNameResolutionMixinBase:
        pass


__all__: list[str] = ["BranchAmbiguityNameResolutionMixin"]


class BranchAmbiguityNameResolutionMixin(_FlowNameResolutionMixinBase, ABC):
    """Check ambiguity between outer reads and local writes across different control-flow branches."""

    @override
    def _check_try_outer_read_local_write_ambiguity(
        self: FlowNameResolutionContext,
        stmt: HirTry,
    ) -> None:
        branch_bodies = [stmt.body]
        branch_bodies.extend(body for _exc_type, _as_name, body in stmt.except_clauses)
        self._check_branch_outer_read_local_write_ambiguity(branch_bodies)

    @override
    def _check_branch_outer_read_local_write_ambiguity(
        self: FlowNameResolutionContext,
        branch_bodies: list[list[HirStatement]],
    ) -> None:
        branch_reads = [self._outer_reads_in_branch(body) for body in branch_bodies]
        branch_writes = [
            self._implicit_local_writes_in_branch(body) for body in branch_bodies
        ]

        for write_index, writes in enumerate(branch_writes):
            if not writes:
                continue
            for read_index, reads in enumerate(branch_reads):
                if read_index == write_index:
                    continue
                conflict = writes & reads
                if conflict:
                    name = min(conflict)
                    message = (
                        f"ambiguous name {name}: one branch reads an outer binding "
                        "while another branch creates a local binding"
                    )
                    raise self._name_error(message)

    @override
    def _outer_reads_in_branch(
        self: FlowNameResolutionContext,
        body: list[HirStatement],
    ) -> set[str]:
        reads: set[str] = set()
        for stmt in body:
            self._collect_outer_reads(stmt, reads)
        return reads

    @override
    def _implicit_local_writes_in_branch(
        self: FlowNameResolutionContext,
        body: list[HirStatement],
    ) -> set[str]:
        writes: set[str] = set()
        for stmt in body:
            self._collect_implicit_local_writes(stmt, writes)
        return writes
