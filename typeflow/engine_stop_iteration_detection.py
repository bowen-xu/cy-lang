"""TypeFlow explicit StopIteration raise detection responsibilities."""

from __future__ import annotations

from typing import Protocol

__all__ = ["StopIterationDetection"]

from collections.abc import Iterable

from typeflow.domain import TypeEnv
from typeflow.match_pattern_analysis import match_pattern_literal_expressions
from typeflow.model import (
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
    Match,
    Name,
    Raise,
    RefAssign,
    Return,
    Stmt,
    Try,
    TupleAssign,
    VarDecl,
    While,
)


class _StopIterationDetectionHost(Protocol):
    """停止迭代扫描所需的最小宿主协作契约。"""

    def _is_stop_iteration_expr(self, expr: Expr) -> bool: ...

    def _index_assign_may_raise_stop_iteration(
        self, stmt: IndexAssign, env: TypeEnv | None
    ) -> bool: ...

    def _expr_may_raise_stop_iteration(self, expr: Expr, env: TypeEnv) -> bool: ...

    def _stmt_stop_iteration_effect_exprs(self, stmt: Stmt) -> tuple[Expr, ...]: ...

    def _stmts_contain_stop_iteration_raise(
        self, statements: Iterable[Stmt]
    ) -> bool: ...


class StopIterationDetection:
    """检测 statement/expression 中显式 StopIteration raise。"""

    def _stmts_contain_stop_iteration_raise(
        self: _StopIterationDetectionHost, statements: Iterable[Stmt]
    ) -> bool:
        for stmt in statements:
            if (
                isinstance(stmt, Raise)
                and stmt.value is not None
                # 跨界
                and self._is_stop_iteration_expr(stmt.value)  # pyright: ignore[reportPrivateUsage]
            ):
                return True
            # 跨界
            if isinstance(
                stmt, IndexAssign
            ) and self._index_assign_may_raise_stop_iteration(  # pyright: ignore[reportPrivateUsage]  # 跨界 contract
                stmt, None
            ):
                return True
            # 跨界
            for expr in self._stmt_stop_iteration_effect_exprs(stmt):  # pyright: ignore[reportPrivateUsage]
                # 跨界
                if self._expr_may_raise_stop_iteration(expr, TypeEnv()):  # pyright: ignore[reportPrivateUsage]
                    return True
            if isinstance(stmt, If):
                # 跨界
                if self._stmts_contain_stop_iteration_raise(  # pyright: ignore[reportPrivateUsage]
                    stmt.then_body
                    # 跨界
                ) or self._stmts_contain_stop_iteration_raise(stmt.else_body):  # pyright: ignore[reportPrivateUsage]
                    return True
            elif isinstance(stmt, (While, For)):
                # 跨界
                if self._stmts_contain_stop_iteration_raise(stmt.body):  # pyright: ignore[reportPrivateUsage]
                    return True
            elif isinstance(stmt, Try):
                if (
                    # 跨界
                    self._stmts_contain_stop_iteration_raise(stmt.try_body)  # pyright: ignore[reportPrivateUsage]
                    or any(
                        # 跨界
                        self._stmts_contain_stop_iteration_raise(handler.body)  # pyright: ignore[reportPrivateUsage]
                        for handler in stmt.handlers
                    )
                    # 跨界
                    or self._stmts_contain_stop_iteration_raise(stmt.finally_body)  # pyright: ignore[reportPrivateUsage]
                ):
                    return True
            elif isinstance(stmt, Match) and any(
                # 跨界
                self._stmts_contain_stop_iteration_raise(case.body)  # pyright: ignore[reportPrivateUsage]
                for case in stmt.cases
            ):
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
                    exprs.extend(match_pattern_literal_expressions(case.tuple_pattern))
                if case.class_pattern is not None:
                    exprs.extend(
                        match_pattern_literal_expressions((case.class_pattern,))
                    )
                if case.guard is not None:
                    exprs.append(case.guard)
            return tuple(exprs)
        return ()

    def _is_stop_iteration_expr(self, expr: Expr) -> bool:
        if isinstance(expr, Name):
            return expr.name == "StopIteration"
        if isinstance(expr, Call):
            return (
                expr.name == "StopIteration"
                and not expr.args
                and not expr.kwargs
                and not expr.kwarg_unpacks
            )
        return False
