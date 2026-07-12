"""Flow name resolution 的 branch_ambiguity 职责分片。"""

from __future__ import annotations

__all__: list[str] = []

from cyc.hir.semantic_analysis.name_resolution_flow import (
    HirStatement,
    HirTry,
)


class _FlowNameResolutionBranchAmbiguity:
    """封装名称解析控制流的 branch_ambiguity 阶段。"""

    def _check_try_outer_read_local_write_ambiguity(self, stmt: HirTry) -> None:
        branch_bodies = [stmt.body]
        branch_bodies.extend(body for _exc_type, _as_name, body in stmt.except_clauses)
        self._check_branch_outer_read_local_write_ambiguity(branch_bodies)

    def _check_branch_outer_read_local_write_ambiguity(self, branch_bodies: list[list[HirStatement]]) -> None:
        branch_reads = [self._outer_reads_in_branch(body) for body in branch_bodies]
        branch_writes = [self._implicit_local_writes_in_branch(body) for body in branch_bodies]

        for write_index, writes in enumerate(branch_writes):
            if not writes:
                continue
            for read_index, reads in enumerate(branch_reads):
                if read_index == write_index:
                    continue
                conflict = writes & reads
                if conflict:
                    name = sorted(conflict)[0]
                    raise self._name_error(
                        f"ambiguous name {name}: one branch reads an outer binding while another branch creates a local binding"
                    )

    def _outer_reads_in_branch(self, body: list[HirStatement]) -> set[str]:
        reads: set[str] = set()
        for stmt in body:
            self._collect_outer_reads(stmt, reads)
        return reads

    def _implicit_local_writes_in_branch(self, body: list[HirStatement]) -> set[str]:
        writes: set[str] = set()
        for stmt in body:
            self._collect_implicit_local_writes(stmt, writes)
        return writes
