"""Collect outer reads and implicit local writes for control-flow name resolution."""

from __future__ import annotations

from abc import ABC
from typing import TYPE_CHECKING, override

from cyc.hir.nodes import (
    HirArrayConsExpr,
    HirAssign,
    HirAttr,
    HirBinOp,
    HirCall,
    HirCrefExpr,
    HirCrefLoadExpr,
    HirDictLiteral,
    HirExpression,
    HirExprStmt,
    HirFor,
    HirFunction,
    HirHasattr,
    HirIf,
    HirIsinstance,
    HirKwStarArg,
    HirListLiteral,
    HirMatch,
    HirMatchCase,
    HirNameRef,
    HirNewExpr,
    HirNode,
    HirRaise,
    HirRefExpr,
    HirReturn,
    HirSetLiteral,
    HirSlice,
    HirStarArg,
    HirSubscript,
    HirTernary,
    HirTry,
    HirTupleLiteral,
    HirTypeExpr,
    HirUnaryOp,
    HirUnsafeCastExpr,
    HirVarDecl,
    HirVariantConsExpr,
    HirVrefExpr,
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


__all__: list[str] = ["ReadWriteNameResolutionMixin"]


class ReadWriteNameResolutionMixin(_FlowNameResolutionMixinBase, ABC):
    """Collect outer reads and implicit local writes across control-flow branches."""

    @override
    def _collect_outer_reads(
        self: FlowNameResolutionContext,
        node: HirNode,
        reads: set[str],
    ) -> None:
        if isinstance(node, HirNameRef):
            if self._is_outer_binding_name(node.name):
                reads.add(node.name)
            return
        if isinstance(node, HirAssign):
            self._collect_outer_reads(node.value, reads)
            self._collect_outer_reads_from_assignment_target(node.target, reads)
            return
        if isinstance(node, HirVarDecl):
            if node.initializer:
                self._collect_outer_reads(node.initializer, reads)
            return
        if isinstance(node, HirReturn):
            if node.value:
                self._collect_outer_reads(node.value, reads)
            return
        if isinstance(node, HirExprStmt):
            self._collect_outer_reads(node.expr, reads)
            return
        if isinstance(node, HirIf):
            self._collect_outer_reads(node.cond, reads)
            for stmt in node.then_body:
                self._collect_outer_reads(stmt, reads)
            for cond, body in node.elif_clauses:
                self._collect_outer_reads(cond, reads)
                for stmt in body:
                    self._collect_outer_reads(stmt, reads)
            for stmt in node.else_body or []:
                self._collect_outer_reads(stmt, reads)
            return
        if isinstance(node, HirWhile):
            self._collect_outer_reads(node.cond, reads)
            for stmt in node.body:
                self._collect_outer_reads(stmt, reads)
            return
        if isinstance(node, HirFor):
            self._collect_outer_reads(node.iterable, reads)
            for stmt in node.body:
                self._collect_outer_reads(stmt, reads)
            return
        if isinstance(node, HirTry):
            for stmt in node.body:
                self._collect_outer_reads(stmt, reads)
            for _exc_type, _as_name, body in node.except_clauses:
                for stmt in body:
                    self._collect_outer_reads(stmt, reads)
            for stmt in node.finally_body:
                self._collect_outer_reads(stmt, reads)
            return
        if isinstance(node, HirRaise):
            if node.expr:
                self._collect_outer_reads(node.expr, reads)
            return
        if isinstance(node, HirFunction):
            return
        if isinstance(node, HirBinOp):
            self._collect_outer_reads(node.left, reads)
            self._collect_outer_reads(node.right, reads)
        elif isinstance(node, HirUnaryOp):
            self._collect_outer_reads(node.operand, reads)
        elif isinstance(node, HirCall):
            self._collect_outer_reads(node.callee, reads)
            for arg in node.args:
                self._collect_outer_reads(arg, reads)
            for arg in node.kwargs.values():
                self._collect_outer_reads(arg, reads)
            for arg in node.kw_unpack_args:
                self._collect_outer_reads(arg, reads)
            for arg in node.kw_unpack_args:
                self._collect_outer_reads(arg, reads)
        elif isinstance(node, (HirStarArg, HirKwStarArg)):
            self._collect_outer_reads(node.value, reads)
        elif isinstance(node, (HirTupleLiteral, HirListLiteral, HirSetLiteral)):
            for element in node.elements:
                self._collect_outer_reads(element, reads)
        elif isinstance(node, HirDictLiteral):
            for key, value in node.entries:
                self._collect_outer_reads(key, reads)
                self._collect_outer_reads(value, reads)
        elif isinstance(node, HirArrayConsExpr):
            for element in node.elements:
                self._collect_outer_reads(element, reads)
        elif isinstance(node, HirTernary):
            self._collect_outer_reads(node.cond, reads)
            self._collect_outer_reads(node.true_val, reads)
            self._collect_outer_reads(node.false_val, reads)
        elif isinstance(node, HirSubscript):
            self._collect_outer_reads(node.obj, reads)
            self._collect_outer_reads(node.index, reads)
        elif isinstance(node, HirSlice):
            if node.start:
                self._collect_outer_reads(node.start, reads)
            if node.stop:
                self._collect_outer_reads(node.stop, reads)
            if node.step:
                self._collect_outer_reads(node.step, reads)
        elif isinstance(node, HirAttr):
            self._collect_outer_reads(node.obj, reads)
        elif isinstance(node, (HirRefExpr, HirCrefExpr)):
            self._collect_outer_reads(node.target, reads)
        elif isinstance(node, HirCrefLoadExpr):
            self._collect_outer_reads(node.source, reads)
        elif isinstance(node, HirVrefExpr):
            self._collect_outer_reads(node.target, reads)
        elif isinstance(node, (HirVariantConsExpr, HirUnsafeCastExpr)):
            self._collect_outer_reads(node.value, reads)
        elif isinstance(node, HirNewExpr):
            if node.placement is not None:
                self._collect_outer_reads(node.placement, reads)
            for arg in node.args:
                self._collect_outer_reads(arg, reads)
            for arg in node.kwargs.values():
                self._collect_outer_reads(arg, reads)
        elif isinstance(node, (HirIsinstance, HirTypeExpr)):
            self._collect_outer_reads(node.expr, reads)
        elif isinstance(node, HirHasattr):
            self._collect_outer_reads(node.obj, reads)

    @override
    def _collect_outer_reads_from_assignment_target(
        self: FlowNameResolutionContext,
        target: HirExpression,
        reads: set[str],
    ) -> None:
        if isinstance(target, HirNameRef):
            return
        self._collect_outer_reads(target, reads)

    @override
    def _collect_implicit_local_writes(
        self: FlowNameResolutionContext,
        node: HirNode,
        writes: set[str],
    ) -> None:
        if isinstance(node, HirVarDecl):
            if self._is_outer_binding_name(node.name):
                writes.add(node.name)
            return
        if isinstance(node, HirAssign):
            self._collect_implicit_local_writes_from_target(node.target, writes)
            return
        if isinstance(node, HirIf):
            for stmt in node.then_body:
                self._collect_implicit_local_writes(stmt, writes)
            for _cond, body in node.elif_clauses:
                for stmt in body:
                    self._collect_implicit_local_writes(stmt, writes)
            for stmt in node.else_body or []:
                self._collect_implicit_local_writes(stmt, writes)
            return
        if isinstance(node, HirWhile):
            for stmt in node.body:
                self._collect_implicit_local_writes(stmt, writes)
            return
        if isinstance(node, HirFor):
            for target_name in node.targets:
                if self._is_outer_binding_name(target_name):
                    writes.add(target_name)
            for stmt in node.body:
                self._collect_implicit_local_writes(stmt, writes)
            return
        if isinstance(node, HirMatch):
            for case in node.cases:
                case_locals: set[str] = set()
                pending_cases: list[HirMatchCase] = [case]
                while pending_cases:
                    current_case = pending_cases.pop()
                    if current_case.bind_name:
                        case_locals.add(current_case.bind_name)
                    pending_cases.extend(current_case.pattern_elements)
                    pending_cases.extend(current_case.pattern_fields)
                case_writes: set[str] = set()
                for stmt in case.body:
                    self._collect_implicit_local_writes(stmt, case_writes)
                writes.update(case_writes - case_locals)
            return
        if isinstance(node, HirTry):
            for stmt in node.body:
                self._collect_implicit_local_writes(stmt, writes)
            for _exc_type, as_name, body in node.except_clauses:
                clause_writes: set[str] = set()
                for stmt in body:
                    self._collect_implicit_local_writes(stmt, clause_writes)
                if as_name:
                    clause_writes.discard(as_name)
                writes.update(clause_writes)
            for stmt in node.finally_body:
                self._collect_implicit_local_writes(stmt, writes)

    @override
    def _collect_implicit_local_writes_from_target(
        self: FlowNameResolutionContext,
        target: HirExpression,
        writes: set[str],
    ) -> None:
        if isinstance(target, HirNameRef):
            if self._is_outer_binding_name(target.name):
                writes.add(target.name)
            return
        if isinstance(target, HirTupleLiteral):
            for element in target.elements:
                self._collect_implicit_local_writes_from_target(element, writes)

    @override
    def _is_outer_binding_name(
        self: FlowNameResolutionContext,
        name: str,
    ) -> bool:
        return (
            self._current_scope.lookup_in_function_scope(name) is None
            and self._current_scope.lookup(name) is not None
        )
