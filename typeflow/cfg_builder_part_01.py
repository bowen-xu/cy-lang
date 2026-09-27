"""CFGBuilder 的第 1 个有界职责分片。"""

from __future__ import annotations

from collections.abc import Callable as TypingCallable
from collections.abc import Iterable

__all__: list[str] = ["CFGBuilderPart01"]

from typeflow.cfg import (
    BasicBlock,
    BlockId,
    ControlFinally,
    ControlFlowGraph,
    Edge,
    ExceptionRoute,
    _conservative_exception_route,
    _is_stop_iteration_raise,
)
from typeflow.model import (
    Assign,
    Break,
    Continue,
    Del,
    Escape,
    ExceptHandler,
    ExceptionBind,
    Expr,
    ExprStmt,
    FieldAssign,
    For,
    ForIterableNonEmpty,
    ForIterBinding,
    GlobalDecl,
    If,
    IndexAssign,
    Literal,
    Match,
    MatchBind,
    MatchUnbind,
    Name,
    NonlocalDecl,
    Pass,
    Raise,
    RefAssign,
    Return,
    Stmt,
    Try,
    TupleAssign,
    VarDecl,
    While,
)


class CFGBuilderPart01:
    """保留原协作类方法契约的内部实现分片。"""

    def __init__(
        self,
        stop_iteration_expr: TypingCallable[[Expr | Stmt], bool] | None = None,
        condition_stop_iteration_expr: TypingCallable[[Expr], bool] | None = None,
        exception_route: TypingCallable[
            [Expr | None, tuple[ExceptHandler, ...]], ExceptionRoute
        ]
        | None = None,
    ) -> None:
        self._blocks: dict[BlockId, BasicBlock] = {}
        self._edges: list[Edge] = []
        self._next_id = 0
        self._next_temp = 0
        self._loop_stack: list[tuple[BlockId, BlockId]] = []
        self._for_break_stack: list[BlockId] = []
        self._exception_stack: list[
            tuple[tuple[ExceptHandler, ...], tuple[BlockId, ...], tuple[Stmt, ...]]
        ] = []
        self._control_finally_stack: list[ControlFinally] = []
        self._case_cleanup_stack: list[tuple[str, ...]] = []
        self._stop_iteration_expr = stop_iteration_expr or (lambda _: False)
        self._condition_stop_iteration_expr = (
            condition_stop_iteration_expr or self._stop_iteration_expr
        )
        self._exception_route = exception_route or _conservative_exception_route

    def build(self, statements: Iterable[Stmt]) -> ControlFlowGraph:
        """提供 TypeFlow 的 build 操作。"""
        entry = self._new_block()
        exits = self._build_sequence(list(statements), (entry,))
        exit_block = self._new_block()
        for block_id in exits:
            self._add_edge(block_id, exit_block)
        return ControlFlowGraph(
            entry=entry,
            exit=exit_block,
            blocks=self._blocks,
            edges=tuple(self._edges),
        )

    def _build_sequence(
        self, statements: list[Stmt], current: tuple[BlockId, ...]
    ) -> tuple[BlockId, ...]:
        for stmt in statements:
            if isinstance(stmt, Pass):
                continue
            if not current:
                return ()
            if isinstance(
                stmt,
                (
                    VarDecl,
                    Assign,
                    TupleAssign,
                    FieldAssign,
                    IndexAssign,
                    RefAssign,
                    Del,
                    Escape,
                ),
            ):
                current = self._build_linear_stmt(stmt, current)
                continue
            if isinstance(
                stmt,
                (
                    GlobalDecl,
                    NonlocalDecl,
                    ForIterBinding,
                    MatchBind,
                    MatchUnbind,
                    ExceptionBind,
                ),
            ):
                block_id = self._coalesce(current)
                self._blocks[block_id].statements.append(stmt)
                current = (block_id,)
                continue
            if isinstance(stmt, ExprStmt):
                current = self._build_linear_stmt(stmt, current)
                continue
            if isinstance(stmt, If):
                current = self._build_if(stmt, current)
                continue
            if isinstance(stmt, While):
                current = self._build_while(stmt, current)
                continue
            if isinstance(stmt, For):
                current = self._build_for(stmt, current)
                continue
            if isinstance(stmt, Try):
                current = self._build_try(stmt, current)
                continue
            if isinstance(stmt, Match):
                current = self._build_match(stmt, current)
                continue
            if isinstance(stmt, Break):
                if not self._loop_stack:
                    raise TypeError("break outside loop")
                _, break_target = self._loop_stack[-1]
                break_entries = self._build_active_case_cleanup(current)
                break_entries = self._build_active_finally_cleanup(
                    break_entries, loop_jump=True
                )
                for block_id in break_entries:
                    self._add_edge(block_id, break_target)
                    self._blocks[block_id].jumps = True
                current = ()
                continue
            if isinstance(stmt, Continue):
                if not self._loop_stack:
                    raise TypeError("continue outside loop")
                continue_target, _ = self._loop_stack[-1]
                continue_entries = self._build_active_case_cleanup(current)
                continue_entries = self._build_active_finally_cleanup(
                    continue_entries, loop_jump=True
                )
                for block_id in continue_entries:
                    self._add_edge(block_id, continue_target)
                    self._blocks[block_id].jumps = True
                current = ()
                continue
            if isinstance(stmt, Raise):
                raise_entries = current
                if (
                    stmt.value is not None
                    and not _is_stop_iteration_raise(stmt)
                    and self._stop_iteration_expr(stmt.value)
                ):
                    raise_entries = self._build_stop_iteration_split(
                        raise_entries, stmt.value
                    )
                raise_entries = self._build_active_case_cleanup(raise_entries)
                for block_id in raise_entries:
                    if self._for_break_stack and _is_stop_iteration_raise(stmt):
                        self._add_for_break_edges((block_id,), mark_sources=True)
                    elif self._exception_stack:
                        self._add_exception_edges(block_id, stmt.value)
                        self._blocks[block_id].jumps = True
                        self._blocks[block_id].raise_value = stmt.value
                    else:
                        self._blocks[block_id].raises = True
                        self._blocks[block_id].raise_value = stmt.value
                current = ()
                continue
            if isinstance(stmt, Return):
                if stmt.value is not None and self._stop_iteration_expr(stmt.value):
                    normal_entry = self._build_stop_iteration_split(current, stmt.value)
                    self._mark_return(normal_entry, stmt)
                else:
                    self._mark_return(current, stmt)
                current = ()
                continue
            raise TypeError(f"unsupported CFG statement: {stmt!r}")
        return current

    def _mark_return(self, current: tuple[BlockId, ...], stmt: Return) -> None:
        value = stmt.value
        if self._case_cleanup_stack or self._control_finally_stack:
            temp_name = self._new_temp_name("__typeflow_return")
            block_id = self._coalesce(current)
            self._blocks[block_id].statements.append(
                VarDecl(temp_name, value if value is not None else Literal(None))
            )
            return_entries = self._build_active_case_cleanup((block_id,))
            return_entries = self._build_active_finally_cleanup(return_entries)
            self._mark_return_direct(return_entries, Name(temp_name), stmt)
            return
        self._mark_return_direct(current, value, stmt)

    def _mark_return_direct(
        self,
        current: tuple[BlockId, ...],
        value: Expr | None,
        stmt: Return | None = None,
    ) -> None:
        for block_id in current:
            block = self._blocks[block_id]
            block.returns = True
            block.return_value = value
            block.return_stmt = stmt

    def _build_linear_stmt(
        self, stmt: Stmt, current: tuple[BlockId, ...]
    ) -> tuple[BlockId, ...]:
        stop_iteration_expr = self._linear_stmt_stop_iteration_expr(stmt)
        if stop_iteration_expr is not None:
            current = self._build_stop_iteration_split(current, stop_iteration_expr)
        block_id = self._coalesce(current)
        self._blocks[block_id].statements.append(stmt)
        return (block_id,)

    def _build_stop_iteration_split(
        self,
        current: tuple[BlockId, ...],
        expr: Expr | Stmt,
        *,
        condition: bool = False,
    ) -> tuple[BlockId, ...]:
        normal_entries: list[BlockId] = []
        for source in current:
            block_id = self._coalesce((source,))
            stop_entries = self._build_active_case_cleanup((block_id,))
            if self._for_break_stack:
                self._add_for_break_edges(
                    stop_entries,
                    stop_iteration_expr=expr,
                    stop_iteration_condition=condition,
                )
            elif self._exception_stack:
                for stop_entry in stop_entries:
                    self._add_exception_edges(
                        stop_entry,
                        Name("StopIteration"),
                        stop_iteration_expr=expr,
                        stop_iteration_condition=condition,
                    )
            else:
                for stop_entry in stop_entries:
                    raise_block = self._new_block()
                    self._blocks[raise_block].raises = True
                    self._blocks[raise_block].raise_value = Name("StopIteration")
                    self._add_edge(
                        stop_entry,
                        raise_block,
                        stop_iteration_expr=expr,
                        stop_iteration_condition=condition,
                    )
            normal_entry = self._new_block()
            self._add_edge(block_id, normal_entry)
            normal_entries.append(normal_entry)
        return tuple(normal_entries)

    def _linear_stmt_stop_iteration_expr(self, stmt: Stmt) -> Expr | Stmt | None:
        if isinstance(stmt, VarDecl):
            return (
                stmt.initializer
                if stmt.initializer is not None
                and self._stop_iteration_expr(stmt.initializer)
                else None
            )
        if isinstance(stmt, Assign):
            return stmt.value if self._stop_iteration_expr(stmt.value) else None
        if isinstance(stmt, FieldAssign):
            if self._stop_iteration_expr(stmt.receiver) or self._stop_iteration_expr(
                stmt.value
            ):
                return stmt
            return stmt if self._stop_iteration_expr(stmt) else None
        if isinstance(stmt, IndexAssign):
            if (
                self._stop_iteration_expr(stmt.receiver)
                or self._stop_iteration_expr(stmt.index)
                or self._stop_iteration_expr(stmt.value)
            ):
                return stmt
            return stmt if self._stop_iteration_expr(stmt) else None
        if isinstance(stmt, RefAssign):
            if self._stop_iteration_expr(stmt.ref) or self._stop_iteration_expr(
                stmt.value
            ):
                return stmt
            return stmt if self._stop_iteration_expr(stmt) else None
        if isinstance(stmt, Del):
            return stmt.target if self._stop_iteration_expr(stmt.target) else None
        if isinstance(stmt, Escape):
            return stmt.value if self._stop_iteration_expr(stmt.value) else None
        if isinstance(stmt, ExprStmt):
            return stmt.expr if self._stop_iteration_expr(stmt.expr) else None
        return None

    def _build_if(self, stmt: If, current: tuple[BlockId, ...]) -> tuple[BlockId, ...]:
        condition_block = self._coalesce(current)
        condition_entries = (condition_block,)
        if self._condition_stop_iteration_expr(stmt.condition):
            condition_entries = self._build_stop_iteration_split(
                condition_entries, stmt.condition, condition=True
            )
        condition_block = self._coalesce(condition_entries)
        then_entry = self._new_block()
        else_entry = self._new_block()
        join_block = self._new_block()

        self._add_edge(
            condition_block, then_entry, condition=stmt.condition, truthy=True
        )
        self._add_edge(
            condition_block, else_entry, condition=stmt.condition, truthy=False
        )

        then_exits = self._build_sequence(stmt.then_body, (then_entry,))
        else_exits = self._build_sequence(stmt.else_body, (else_entry,))
        for block_id in (*then_exits, *else_exits):
            self._add_edge(block_id, join_block)
        return (join_block,)

    def _build_while(
        self, stmt: While, current: tuple[BlockId, ...]
    ) -> tuple[BlockId, ...]:
        preheader = self._coalesce(current)
        header = self._empty_successor(preheader)
        condition_entries = (header,)
        if self._condition_stop_iteration_expr(stmt.condition):
            condition_entries = self._build_stop_iteration_split(
                condition_entries, stmt.condition, condition=True
            )
        condition_block = self._coalesce(condition_entries)
        body_entry = self._new_block()
        after_loop = self._new_block()

        self._add_edge(
            condition_block, body_entry, condition=stmt.condition, truthy=True
        )
        self._add_edge(
            condition_block, after_loop, condition=stmt.condition, truthy=False
        )

        self._loop_stack.append((header, after_loop))
        body_exits = self._build_sequence(stmt.body, (body_entry,))
        self._loop_stack.pop()
        for block_id in body_exits:
            self._add_edge(block_id, header)
        return (after_loop,)

    def _build_for(
        self, stmt: For, current: tuple[BlockId, ...]
    ) -> tuple[BlockId, ...]:
        preheader = self._coalesce(current)
        preheader_entries = (preheader,)
        if self._stop_iteration_expr(stmt.iterable):
            preheader_entries = self._build_stop_iteration_split(
                preheader_entries, stmt.iterable
            )
        preheader = self._coalesce(preheader_entries)
        body_entry = self._new_block()
        repeat_header = self._new_block()
        after_loop = self._new_block()

        nonempty = ForIterableNonEmpty(stmt.iterable)
        self._add_edge(preheader, body_entry, condition=nonempty, truthy=True)
        self._add_edge(preheader, after_loop, condition=nonempty, truthy=False)
        repeat_condition = ForIterableNonEmpty(stmt.iterable, after_first=True)
        self._add_edge(
            repeat_header, body_entry, condition=repeat_condition, truthy=True
        )
        self._add_edge(
            repeat_header, after_loop, condition=repeat_condition, truthy=False
        )
        self._blocks[body_entry].statements.append(
            ForIterBinding(stmt.target, stmt.iterable)
        )

        self._loop_stack.append((repeat_header, after_loop))
        self._for_break_stack.append(after_loop)
        body_exits = self._build_sequence(stmt.body, (body_entry,))
        self._for_break_stack.pop()
        self._loop_stack.pop()
        for block_id in body_exits:
            self._add_edge(block_id, repeat_header)
        return (after_loop,)
