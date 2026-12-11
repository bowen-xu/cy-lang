"""Explicit responsibility-oriented implementation of the TypeFlow CFG builder."""

from __future__ import annotations

from collections.abc import Callable as TypingCallable
from collections.abc import Iterable

from typeflow.cfg_models import (
    BasicBlock,
    BlockId,
    ControlFinally,
    ControlFlowGraph,
    Edge,
    ExceptionRoute,
    conservative_exception_route,
    is_stop_iteration_raise,
)
from typeflow.match_pattern_analysis import match_pattern_has_binding
from typeflow.model import (
    Assign,
    Break,
    ClassPatternMatch,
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
    IsInstance,
    Literal,
    LiteralPatternMatch,
    Match,
    MatchBind,
    MatchCase,
    MatchNonExhaustive,
    MatchPattern,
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
    TuplePatternMatch,
    VarDecl,
    While,
)

__all__: list[str] = ["CFGBuilder"]


def _never_stops(_value: Expr | Stmt) -> bool:
    """Indicate that the current expression does not trigger a StopIteration branch."""

    return False


class CFGBuilder:
    """Construct the control-flow graph for standalone TypeFlow IR."""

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
        self._next_id: int = 0
        self._next_temp: int = 0
        self._loop_stack: list[tuple[BlockId, BlockId]] = []
        self._for_break_stack: list[BlockId] = []
        self._exception_stack: list[
            tuple[tuple[ExceptHandler, ...], tuple[BlockId, ...], tuple[Stmt, ...]]
        ] = []
        self._control_finally_stack: list[ControlFinally] = []
        self._case_cleanup_stack: list[tuple[str, ...]] = []
        self._stop_iteration_expr: TypingCallable[[Expr | Stmt], bool] = (
            stop_iteration_expr or _never_stops
        )
        self._condition_stop_iteration_expr: TypingCallable[[Expr], bool] = (
            condition_stop_iteration_expr or self._stop_iteration_expr
        )
        self._exception_route: TypingCallable[
            [Expr | None, tuple[ExceptHandler, ...]], ExceptionRoute
        ] = exception_route or conservative_exception_route

    def build(self, statements: Iterable[Stmt]) -> ControlFlowGraph:
        """Provide TypeFlow's build operation."""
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
                    and not is_stop_iteration_raise(stmt)
                    and self._stop_iteration_expr(stmt.value)
                ):
                    raise_entries = self._build_stop_iteration_split(
                        raise_entries, stmt.value
                    )
                raise_entries = self._build_active_case_cleanup(raise_entries)
                for block_id in raise_entries:
                    if self._for_break_stack and is_stop_iteration_raise(stmt):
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
        _ = self._loop_stack.pop()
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
        _ = self._for_break_stack.pop()
        _ = self._loop_stack.pop()
        for block_id in body_exits:
            self._add_edge(block_id, repeat_header)
        return (after_loop,)

    def _build_try(
        self, stmt: Try, current: tuple[BlockId, ...]
    ) -> tuple[BlockId, ...]:
        preheader = self._coalesce(current)
        try_entry = self._empty_successor(preheader)
        handlers = tuple(stmt.handlers)
        handler_entries = tuple(self._new_block() for _ in handlers)
        finally_body = tuple(stmt.finally_body)

        if handler_entries or finally_body:
            self._exception_stack.append((handlers, handler_entries, finally_body))
        if finally_body:
            self._control_finally_stack.append(
                ControlFinally(finally_body, len(self._loop_stack))
            )
        try:
            try_exits = self._build_sequence(stmt.try_body, (try_entry,))
        finally:
            if finally_body:
                _ = self._control_finally_stack.pop()
            if handler_entries or finally_body:
                _ = self._exception_stack.pop()

        handler_exits: tuple[BlockId, ...] = ()
        if handler_entries:
            exits: list[BlockId] = []
            for current_handler_entry, handler in zip(handler_entries, handlers):
                if handler.name:
                    self._blocks[current_handler_entry].statements.append(
                        ExceptionBind(
                            handler.name, handler.type_name, handler.binding_annotation
                        )
                    )
                if finally_body:
                    self._exception_stack.append(((), (), finally_body))
                    self._control_finally_stack.append(
                        ControlFinally(finally_body, len(self._loop_stack))
                    )
                try:
                    exits.extend(
                        self._build_sequence(handler.body, (current_handler_entry,))
                    )
                finally:
                    if finally_body:
                        _ = self._control_finally_stack.pop()
                        _ = self._exception_stack.pop()
            handler_exits = tuple(exits)

        all_exits = (*try_exits, *handler_exits)
        if not finally_body:
            return all_exits
        finally_entry = self._coalesce(all_exits)
        return self._build_sequence(list(finally_body), (finally_entry,))

    def _lower_finally_abrupts(
        self,
        body: list[Stmt],
        finally_body: list[Stmt],
        *,
        include_raise: bool = True,
        include_loop_jumps: bool = True,
    ) -> tuple[list[Stmt], bool]:
        lowered: list[Stmt] = []
        changed = False
        for stmt in body:
            if isinstance(stmt, Return):
                temp_name = self._new_temp_name("__typeflow_return")
                lowered.append(
                    VarDecl(
                        temp_name,
                        stmt.value if stmt.value is not None else Literal(None),
                    )
                )
                lowered.extend(finally_body)
                lowered.append(Return(Name(temp_name)))
                changed = True
                continue
            if (include_loop_jumps and isinstance(stmt, (Break, Continue))) or (
                include_raise and isinstance(stmt, Raise)
            ):
                lowered.extend(finally_body)
                lowered.append(stmt)
                changed = True
                continue
            if isinstance(stmt, If):
                then_body, then_changed = self._lower_finally_abrupts(
                    stmt.then_body,
                    finally_body,
                    include_raise=include_raise,
                    include_loop_jumps=include_loop_jumps,
                )
                else_body, else_changed = self._lower_finally_abrupts(
                    stmt.else_body,
                    finally_body,
                    include_raise=include_raise,
                    include_loop_jumps=include_loop_jumps,
                )
                if then_changed or else_changed:
                    lowered.append(If(stmt.condition, then_body, else_body))
                    changed = True
                    continue
            if isinstance(stmt, While):
                loop_body, loop_changed = self._lower_finally_abrupts(
                    stmt.body,
                    finally_body,
                    include_raise=include_raise,
                    include_loop_jumps=False,
                )
                if loop_changed:
                    lowered.append(While(stmt.condition, loop_body))
                    changed = True
                    continue
            if isinstance(stmt, For):
                loop_body, loop_changed = self._lower_finally_abrupts(
                    stmt.body,
                    finally_body,
                    include_raise=include_raise,
                    include_loop_jumps=False,
                )
                if loop_changed:
                    lowered.append(For(stmt.target, stmt.iterable, loop_body))
                    changed = True
                    continue
            if isinstance(stmt, Match):
                cases: list[MatchCase] = []
                match_changed = False
                for case in stmt.cases:
                    case_body, case_changed = self._lower_finally_abrupts(
                        case.body,
                        finally_body,
                        include_raise=include_raise,
                        include_loop_jumps=include_loop_jumps,
                    )
                    match_changed = match_changed or case_changed
                    cases.append(
                        MatchCase(
                            body=case_body,
                            type_name=case.type_name,
                            literal=case.literal,
                            tuple_pattern=case.tuple_pattern,
                            class_pattern=case.class_pattern,
                            guard=case.guard,
                            bind_name=case.bind_name,
                        )
                    )
                if match_changed:
                    lowered.append(Match(stmt.subject, cases))
                    changed = True
                    continue
            lowered.append(stmt)
        return lowered, changed

    def _build_try_finally_return(
        self, stmt: Try, current: tuple[BlockId, ...]
    ) -> tuple[BlockId, ...]:
        return_stmt = stmt.try_body[-1]
        assert isinstance(return_stmt, Return)
        temp_name = self._new_temp_name("__typeflow_return")
        lowered = [
            *stmt.try_body[:-1],
            VarDecl(
                temp_name,
                return_stmt.value if return_stmt.value is not None else Literal(None),
            ),
            *stmt.finally_body,
            Return(Name(temp_name)),
        ]
        return self._build_sequence(lowered, current)

    def _build_try_finally_trailing_abrupt(
        self, stmt: Try, current: tuple[BlockId, ...]
    ) -> tuple[BlockId, ...]:
        abrupt_stmt = stmt.try_body[-1]
        assert isinstance(abrupt_stmt, (Break, Continue, Raise))
        lowered = [
            *stmt.try_body[:-1],
            *stmt.finally_body,
            abrupt_stmt,
        ]
        return self._build_sequence(lowered, current)

    def _build_match(
        self, stmt: Match, current: tuple[BlockId, ...]
    ) -> tuple[BlockId, ...]:
        if not isinstance(stmt.subject, Name):
            temp_name = self._new_temp_name("__typeflow_match_subject")
            lowered: list[Stmt] = [
                VarDecl(temp_name, stmt.subject),
                Match(Name(temp_name), stmt.cases),
            ]
            match_exits = self._build_match_with_subject_cleanup(
                lowered, current, (temp_name,)
            )
            if not match_exits:
                return match_exits
            return self._build_sequence([MatchUnbind((temp_name,))], match_exits)

        condition_block = self._coalesce(current)
        exits: list[BlockId] = []
        unmatched = condition_block

        for case in stmt.cases:
            case_entry = self._new_block()
            pattern_condition = self._match_case_condition(stmt, case)
            bindings = self._match_case_bindings(stmt, case)
            if pattern_condition is None and case.guard is None:
                self._add_edge(unmatched, case_entry)
                self._blocks[case_entry].statements.extend(bindings)
                exits.extend(
                    self._match_case_body(
                        case.body, (case_entry,), self._match_bound_names(case)
                    )
                )
                return self._join_exits(exits)

            next_unmatched = self._new_block()
            bind_block = (
                self._new_block() if bindings or case.guard is not None else case_entry
            )
            if pattern_condition is None:
                self._add_edge(unmatched, bind_block)
            else:
                pattern_matched = (
                    bind_block if (bindings or case.guard is not None) else case_entry
                )
                pattern_source = unmatched
                if self._condition_stop_iteration_expr(pattern_condition):
                    pattern_source = self._coalesce(
                        self._build_stop_iteration_split(
                            (pattern_source,), pattern_condition, condition=True
                        )
                    )
                self._add_edge(
                    pattern_source,
                    pattern_matched,
                    condition=pattern_condition,
                    truthy=True,
                )
                self._add_edge(
                    pattern_source,
                    next_unmatched,
                    condition=pattern_condition,
                    truthy=False,
                )

            if bindings:
                self._blocks[bind_block].statements.extend(bindings)

            if case.guard is not None:
                guard_source = bind_block
                if self._condition_stop_iteration_expr(case.guard):
                    guard_source = self._coalesce(
                        self._build_stop_iteration_split(
                            (guard_source,), case.guard, condition=True
                        )
                    )
                self._add_edge(
                    guard_source, case_entry, condition=case.guard, truthy=True
                )
                self._add_edge(
                    guard_source, next_unmatched, condition=case.guard, truthy=False
                )
            elif pattern_condition is None or bindings:
                self._add_edge(bind_block, case_entry)

            exits.extend(
                self._match_case_body(
                    case.body, (case_entry,), self._match_bound_names(case)
                )
            )
            unmatched = next_unmatched

        self._blocks[unmatched].statements.append(MatchNonExhaustive(stmt.subject))
        exits.append(unmatched)
        return self._join_exits(exits)

    def _build_match_with_subject_cleanup(
        self,
        lowered: list[Stmt],
        current: tuple[BlockId, ...],
        cleanup_names: tuple[str, ...],
    ) -> tuple[BlockId, ...]:
        self._case_cleanup_stack.append(cleanup_names)
        try:
            return self._build_sequence(lowered, current)
        finally:
            _ = self._case_cleanup_stack.pop()

    def _match_case_condition(self, stmt: Match, case: MatchCase) -> Expr | None:
        if case.type_name is not None:
            return IsInstance(stmt.subject, case.type_name)
        if case.literal is not None:
            return LiteralPatternMatch(stmt.subject, case.literal)
        if case.tuple_pattern is not None:
            return TuplePatternMatch(stmt.subject, case.tuple_pattern)
        if case.class_pattern is not None:
            return ClassPatternMatch(stmt.subject, case.class_pattern)
        return None

    def _match_case_bindings(
        self, stmt: Match, case: MatchCase
    ) -> tuple[MatchBind, ...]:
        pattern = self._match_case_pattern(case)
        if pattern is None or not match_pattern_has_binding(pattern):
            return ()
        return (MatchBind(stmt.subject, pattern),)

    def _match_case_pattern(self, case: MatchCase) -> MatchPattern | None:
        if case.type_name is not None:
            return MatchPattern(
                "type", type_name=case.type_name, bind_name=case.bind_name
            )
        if case.literal is not None:
            return MatchPattern(
                "literal", literal=case.literal, bind_name=case.bind_name
            )
        if case.tuple_pattern is not None:
            return MatchPattern(
                "tuple", elements=case.tuple_pattern, bind_name=case.bind_name
            )
        if case.class_pattern is not None:
            if case.bind_name is None:
                return case.class_pattern
            return MatchPattern(
                "class",
                type_name=case.class_pattern.type_name,
                literal=case.class_pattern.literal,
                elements=case.class_pattern.elements,
                fields=case.class_pattern.fields,
                bind_name=case.bind_name,
            )
        if case.bind_name is not None:
            return MatchPattern("wildcard", bind_name=case.bind_name)
        return None

    def _match_case_body(
        self,
        body: list[Stmt],
        current: tuple[BlockId, ...],
        bound_names: tuple[str, ...],
    ) -> tuple[BlockId, ...]:
        if bound_names:
            self._case_cleanup_stack.append(bound_names)
        try:
            exits = self._build_sequence(body, current)
        finally:
            if bound_names:
                _ = self._case_cleanup_stack.pop()
        if not exits or not bound_names:
            return exits
        cleanup_exits: list[BlockId] = []
        for block_id in exits:
            cleanup = self._new_block()
            self._add_edge(block_id, cleanup)
            self._blocks[cleanup].statements.append(MatchUnbind(bound_names))
            cleanup_exits.append(cleanup)
        return tuple(cleanup_exits)

    def _match_bound_names(self, case: MatchCase) -> tuple[str, ...]:
        pattern = self._match_case_pattern(case)
        if pattern is None:
            return ()
        names: list[str] = []
        self._collect_pattern_bound_names(pattern, names)
        return tuple(dict.fromkeys(names))

    def _collect_pattern_bound_names(
        self, pattern: MatchPattern, names: list[str]
    ) -> None:
        if pattern.bind_name is not None:
            names.append(pattern.bind_name)
        for element in pattern.elements:
            self._collect_pattern_bound_names(element, names)
        for _, field_pattern in pattern.fields:
            self._collect_pattern_bound_names(field_pattern, names)

    def _join_exits(self, exits: list[BlockId]) -> tuple[BlockId, ...]:
        if not exits:
            return ()
        join_block = self._new_block()
        for block_id in exits:
            self._add_edge(block_id, join_block)
        return (join_block,)

    def _coalesce(self, current: tuple[BlockId, ...]) -> BlockId:
        if len(current) == 1:
            return current[0]
        join_block = self._new_block()
        for block_id in current:
            self._add_edge(block_id, join_block)
        return join_block

    def _new_block(self) -> BlockId:
        block_id = self._next_id
        self._next_id += 1
        self._blocks[block_id] = BasicBlock(id=block_id)
        return block_id

    def _new_temp_name(self, prefix: str) -> str:
        name = f"{prefix}_{self._next_temp}"
        self._next_temp += 1
        return name

    def _empty_successor(self, block_id: BlockId) -> BlockId:
        block = self._blocks[block_id]
        if (
            not block.statements
            and not block.terminated
            and not self._has_successor(block_id)
        ):
            return block_id
        successor = self._new_block()
        self._add_edge(block_id, successor)
        return successor

    def _has_successor(self, block_id: BlockId) -> bool:
        return any(edge.source == block_id for edge in self._edges)

    def _build_active_case_cleanup(
        self, current: tuple[BlockId, ...]
    ) -> tuple[BlockId, ...]:
        if not current or not self._case_cleanup_stack:
            return current
        cleanup_entries = current
        for names in reversed(self._case_cleanup_stack):
            next_entries: list[BlockId] = []
            for block_id in cleanup_entries:
                cleanup = self._new_block()
                self._add_edge(block_id, cleanup)
                self._blocks[cleanup].statements.append(MatchUnbind(names))
                next_entries.append(cleanup)
            cleanup_entries = tuple(next_entries)
        return cleanup_entries

    def _build_active_finally_cleanup(
        self, current: tuple[BlockId, ...], *, loop_jump: bool = False
    ) -> tuple[BlockId, ...]:
        if not current or not self._control_finally_stack:
            return current
        finally_entry = self._active_control_finally(loop_jump=loop_jump)
        if finally_entry is None:
            return current
        _ = self._control_finally_stack.pop()
        current_try = self._pop_matching_exception_finally(finally_entry.body)
        try:
            cleanup_exits = self._build_sequence(list(finally_entry.body), current)
            return self._build_active_finally_cleanup(
                cleanup_exits, loop_jump=loop_jump
            )
        finally:
            if current_try is not None:
                self._exception_stack.append(current_try)
            self._control_finally_stack.append(finally_entry)

    def _active_control_finally(self, *, loop_jump: bool) -> ControlFinally | None:
        if not self._control_finally_stack:
            return None
        finally_entry = self._control_finally_stack[-1]
        if loop_jump and finally_entry.loop_depth < len(self._loop_stack):
            return None
        return finally_entry

    def _pop_matching_exception_finally(
        self,
        finally_body: tuple[Stmt, ...],
    ) -> tuple[tuple[ExceptHandler, ...], tuple[BlockId, ...], tuple[Stmt, ...]] | None:
        if self._exception_stack and self._exception_stack[-1][2] == finally_body:
            return self._exception_stack.pop()
        return None

    def _pop_matching_control_finally(
        self, finally_body: tuple[Stmt, ...]
    ) -> ControlFinally | None:
        if (
            self._control_finally_stack
            and self._control_finally_stack[-1].body == finally_body
        ):
            return self._control_finally_stack.pop()
        return None

    def _add_for_break_edges(
        self,
        sources: tuple[BlockId, ...],
        *,
        stop_iteration_expr: Expr | Stmt | None = None,
        stop_iteration_condition: bool = False,
        mark_sources: bool = False,
    ) -> None:
        break_target = self._for_break_stack[-1]
        control_finally = self._active_control_finally(loop_jump=True)
        if control_finally is None:
            for source in sources:
                self._add_edge(
                    source,
                    break_target,
                    stop_iteration_expr=stop_iteration_expr,
                    stop_iteration_condition=stop_iteration_condition,
                )
                if mark_sources:
                    self._blocks[source].jumps = True
            return

        _ = self._control_finally_stack.pop()
        current_try = self._pop_matching_exception_finally(control_finally.body)
        try:
            cleanup_exits: list[BlockId] = []
            for source in sources:
                cleanup_entry = self._new_block()
                self._add_edge(
                    source,
                    cleanup_entry,
                    stop_iteration_expr=stop_iteration_expr,
                    stop_iteration_condition=stop_iteration_condition,
                )
                if mark_sources:
                    self._blocks[source].jumps = True
                cleanup_exits.extend(
                    self._build_sequence(list(control_finally.body), (cleanup_entry,))
                )
            if cleanup_exits:
                self._add_for_break_edges(tuple(cleanup_exits), mark_sources=True)
        finally:
            if current_try is not None:
                self._exception_stack.append(current_try)
            self._control_finally_stack.append(control_finally)

    def _add_edge(
        self,
        source: BlockId,
        target: BlockId,
        *,
        condition: Expr | None = None,
        truthy: bool | None = None,
        exception_value: Expr | None = None,
        exception_handler_type: str | None = None,
        exception_bind_name: str | None = None,
        exception_bind_annotation: str | None = None,
        exception_prior_handlers: tuple[str | None, ...] = (),
        exception_unhandled_handlers: tuple[str | None, ...] | None = None,
        stop_iteration_expr: Expr | Stmt | None = None,
        stop_iteration_condition: bool = False,
    ) -> None:
        self._edges.append(
            Edge(
                source=source,
                target=target,
                condition=condition,
                truthy=truthy,
                exception_value=exception_value,
                exception_handler_type=exception_handler_type,
                exception_bind_name=exception_bind_name,
                exception_bind_annotation=exception_bind_annotation,
                exception_prior_handlers=exception_prior_handlers,
                exception_unhandled_handlers=exception_unhandled_handlers,
                stop_iteration_expr=stop_iteration_expr,
                stop_iteration_condition=stop_iteration_condition,
            )
        )

    def _add_exception_edges(
        self,
        source: BlockId,
        value: Expr | None,
        *,
        stop_iteration_expr: Expr | Stmt | None = None,
        stop_iteration_condition: bool = False,
    ) -> None:
        handlers, entries, finally_body = self._exception_stack[-1]
        route = self._exception_route(value, handlers)
        for index in route.handler_indices:
            if 0 <= index < len(entries):
                self._add_edge(
                    source,
                    entries[index],
                    exception_value=value,
                    exception_handler_type=handlers[index].type_name,
                    exception_bind_name=handlers[index].name,
                    exception_bind_annotation=handlers[index].binding_annotation,
                    exception_prior_handlers=tuple(
                        handler.type_name for handler in handlers[:index]
                    ),
                    stop_iteration_expr=stop_iteration_expr,
                    stop_iteration_condition=stop_iteration_condition,
                )
        if route.may_unhandled:
            self._add_unhandled_exception_edge(
                source,
                value,
                finally_body,
                handlers,
                stop_iteration_expr=stop_iteration_expr,
                stop_iteration_condition=stop_iteration_condition,
            )

    def _add_unhandled_exception_edge(
        self,
        source: BlockId,
        value: Expr | None,
        finally_body: tuple[Stmt, ...],
        handlers: tuple[ExceptHandler, ...] = (),
        *,
        stop_iteration_expr: Expr | Stmt | None = None,
        stop_iteration_condition: bool = False,
    ) -> None:
        handler_types = tuple(handler.type_name for handler in handlers)
        if not finally_body:
            if len(self._exception_stack) > 1:
                current_try = self._exception_stack.pop()
                try:
                    self._add_exception_edges(
                        source,
                        value,
                        stop_iteration_expr=stop_iteration_expr,
                        stop_iteration_condition=stop_iteration_condition,
                    )
                finally:
                    self._exception_stack.append(current_try)
                return
            raise_block = self._new_block()
            self._blocks[raise_block].raises = True
            self._blocks[raise_block].raise_value = value
            self._add_edge(
                source,
                raise_block,
                exception_value=value,
                exception_unhandled_handlers=handler_types,
                stop_iteration_expr=stop_iteration_expr,
                stop_iteration_condition=stop_iteration_condition,
            )
            return

        finally_entry = self._new_block()
        self._add_edge(
            source,
            finally_entry,
            exception_value=value,
            exception_unhandled_handlers=handler_types,
            stop_iteration_expr=stop_iteration_expr,
            stop_iteration_condition=stop_iteration_condition,
        )
        current_try = self._exception_stack.pop()
        control_finally = self._pop_matching_control_finally(finally_body)
        try:
            _ = self._build_sequence([*finally_body, Raise(value)], (finally_entry,))
        finally:
            if control_finally is not None:
                self._control_finally_stack.append(control_finally)
            self._exception_stack.append(current_try)
