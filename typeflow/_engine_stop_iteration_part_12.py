"""EngineStopIteration 职责的第 12 个有界实现分片。"""

from __future__ import annotations

__all__: list[str] = []

from typeflow._engine_model import (
    Assign,
    Call,
    Del,
    Escape,
    Expr,
    ExprStmt,
    FieldAssign,
    For,
    If,
    IndexAssign,
    Iterable,
    Match,
    MatchPattern,
    Name,
    Raise,
    RefAssign,
    Return,
    Stmt,
    Try,
    TupleAssign,
    TypeEnv,
    VarDecl,
    While,
)


class _EngineStopIterationPart12:
    """保持原 TypeFlowEngine 私有方法契约的内聚分片。"""

    def _stmts_contain_stop_iteration_raise(self, statements: Iterable[Stmt]) -> bool:
        for stmt in statements:
            if isinstance(stmt, Raise) and stmt.value is not None and self._is_stop_iteration_expr(stmt.value):
                return True
            if isinstance(stmt, IndexAssign) and self._index_assign_may_raise_stop_iteration(stmt, None):
                return True
            for expr in self._stmt_stop_iteration_effect_exprs(stmt):
                if self._expr_may_raise_stop_iteration(expr, TypeEnv()):
                    return True
            if isinstance(stmt, If):
                if self._stmts_contain_stop_iteration_raise(stmt.then_body) or self._stmts_contain_stop_iteration_raise(stmt.else_body):
                    return True
            elif isinstance(stmt, While):
                if self._stmts_contain_stop_iteration_raise(stmt.body):
                    return True
            elif isinstance(stmt, For):
                if self._stmts_contain_stop_iteration_raise(stmt.body):
                    return True
            elif isinstance(stmt, Try):
                if (
                    self._stmts_contain_stop_iteration_raise(stmt.try_body)
                    or any(self._stmts_contain_stop_iteration_raise(handler.body) for handler in stmt.handlers)
                    or self._stmts_contain_stop_iteration_raise(stmt.finally_body)
                ):
                    return True
            elif isinstance(stmt, Match):
                if any(self._stmts_contain_stop_iteration_raise(case.body) for case in stmt.cases):
                    return True
        return False

    def _stmt_stop_iteration_effect_exprs(self, stmt: Stmt) -> tuple[Expr, ...]:
        if isinstance(stmt, VarDecl):
            return (stmt.initializer,) if stmt.initializer is not None else ()
        if isinstance(stmt, Assign):
            return (stmt.value,)
        if isinstance(stmt, TupleAssign):
            return (stmt.value,)
        if isinstance(stmt, FieldAssign):
            return (stmt.receiver, stmt.value)
        if isinstance(stmt, IndexAssign):
            return (stmt.receiver, stmt.index, stmt.value)
        if isinstance(stmt, RefAssign):
            return (stmt.ref, stmt.value)
        if isinstance(stmt, Del):
            return (stmt.target,)
        if isinstance(stmt, Escape):
            return (stmt.value,)
        if isinstance(stmt, ExprStmt):
            return (stmt.expr,)
        if isinstance(stmt, Return):
            return (stmt.value,) if stmt.value is not None else ()
        if isinstance(stmt, Raise):
            return (stmt.value,) if stmt.value is not None else ()
        if isinstance(stmt, If):
            return (stmt.condition,)
        if isinstance(stmt, While):
            return (stmt.condition,)
        if isinstance(stmt, For):
            return (stmt.iterable,)
        if isinstance(stmt, Match):
            exprs: list[Expr] = [stmt.subject]
            for case in stmt.cases:
                if case.literal is not None:
                    exprs.append(case.literal)
                if case.tuple_pattern is not None:
                    exprs.extend(self._match_pattern_literal_exprs(case.tuple_pattern))
                if case.class_pattern is not None:
                    exprs.extend(self._match_pattern_literal_exprs((case.class_pattern,)))
                if case.guard is not None:
                    exprs.append(case.guard)
            return tuple(exprs)
        return ()

    def _match_pattern_literal_exprs(self, patterns: Iterable[MatchPattern]) -> tuple[Expr, ...]:
        exprs: list[Expr] = []
        for pattern in patterns:
            if pattern.kind == "literal" and pattern.literal is not None:
                exprs.append(pattern.literal)
            if pattern.elements:
                exprs.extend(self._match_pattern_literal_exprs(pattern.elements))
            if pattern.fields:
                exprs.extend(self._match_pattern_literal_exprs(field_pattern for _, field_pattern in pattern.fields))
        return tuple(exprs)

    def _is_stop_iteration_expr(self, expr: Expr) -> bool:
        if isinstance(expr, Name):
            return expr.name == "StopIteration"
        if isinstance(expr, Call):
            return expr.name == "StopIteration" and not expr.args and not expr.kwargs and not expr.kwarg_unpacks
        return False
