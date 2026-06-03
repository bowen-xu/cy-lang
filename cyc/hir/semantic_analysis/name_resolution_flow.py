"""Control-flow ambiguity checks for name resolution."""

from __future__ import annotations

from cyc.hir.nodes import *
from cyc.hir.semantic_analysis.const_eval import ConstEvalError, eval_const_expr


class FlowNameResolutionMixin:
    """Detect branch-local bindings that conflict with outer reads."""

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

    def _const_bool(self, expr) -> bool | None:
        try:
            return bool(eval_const_expr(expr))
        except ConstEvalError:
            return None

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

    def _collect_outer_reads(self, node, reads: set[str]) -> None:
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
        elif isinstance(node, HirVariantConsExpr):
            self._collect_outer_reads(node.value, reads)
        elif isinstance(node, HirUnsafeCastExpr):
            self._collect_outer_reads(node.value, reads)
        elif isinstance(node, HirNewExpr):
            if node.placement is not None:
                self._collect_outer_reads(node.placement, reads)
            for arg in node.args:
                self._collect_outer_reads(arg, reads)
            for arg in node.kwargs.values():
                self._collect_outer_reads(arg, reads)
        elif isinstance(node, HirIsinstance):
            self._collect_outer_reads(node.expr, reads)
        elif isinstance(node, HirTypeExpr):
            self._collect_outer_reads(node.expr, reads)
        elif isinstance(node, HirHasattr):
            self._collect_outer_reads(node.obj, reads)

    def _collect_outer_reads_from_assignment_target(self, target: HirExpression, reads: set[str]) -> None:
        if isinstance(target, HirNameRef):
            return
        self._collect_outer_reads(target, reads)

    def _collect_implicit_local_writes(self, node, writes: set[str]) -> None:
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
        if isinstance(node, HirTry):
            for stmt in node.body:
                self._collect_implicit_local_writes(stmt, writes)
            for _exc_type, _as_name, body in node.except_clauses:
                for stmt in body:
                    self._collect_implicit_local_writes(stmt, writes)
            for stmt in node.finally_body:
                self._collect_implicit_local_writes(stmt, writes)

    def _collect_implicit_local_writes_from_target(self, target: HirExpression, writes: set[str]) -> None:
        if isinstance(target, HirNameRef):
            if self._is_outer_binding_name(target.name):
                writes.add(target.name)
            return
        if isinstance(target, HirTupleLiteral):
            for element in target.elements:
                self._collect_implicit_local_writes_from_target(element, writes)

    def _is_outer_binding_name(self, name: str) -> bool:
        return self._current_scope.lookup_local(name) is None and self._current_scope.lookup(name) is not None
