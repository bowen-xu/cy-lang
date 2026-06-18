"""CFG construction for the independent TypeFlow IR."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable as TypingCallable, Iterable

from typeflow.model import (
    Assign,
    BinOp,
    Break,
    Call,
    ClassPatternMatch,
    Continue,
    Del,
    Escape,
    ExceptionBind,
    ExceptHandler,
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
    MatchNonExhaustive,
    MatchPattern,
    MatchUnbind,
    Name,
    NonlocalDecl,
    Raise,
    RefAssign,
    Return,
    Stmt,
    TupleAssign,
    TuplePatternMatch,
    Try,
    VarDecl,
    While,
)


BlockId = int


@dataclass(frozen=True)
class Edge:
    source: BlockId
    target: BlockId
    condition: Expr | None = None
    truthy: bool | None = None
    exception_value: Expr | None = None
    exception_handler_type: str | None = None
    exception_bind_name: str | None = None
    exception_bind_annotation: str | None = None
    exception_prior_handlers: tuple[str | None, ...] = ()
    exception_unhandled_handlers: tuple[str | None, ...] | None = None


@dataclass(frozen=True)
class ExceptionRoute:
    handler_indices: tuple[int, ...]
    may_unhandled: bool = False


@dataclass
class BasicBlock:
    id: BlockId
    statements: list[Stmt] = field(default_factory=list)
    returns: bool = False
    raises: bool = False
    jumps: bool = False
    return_value: Expr | None = None
    raise_value: Expr | None = None

    @property
    def terminated(self) -> bool:
        return self.returns or self.raises or self.jumps


@dataclass
class ControlFlowGraph:
    entry: BlockId
    exit: BlockId
    blocks: dict[BlockId, BasicBlock]
    edges: tuple[Edge, ...]

    def successors(self, block_id: BlockId) -> tuple[Edge, ...]:
        return tuple(edge for edge in self.edges if edge.source == block_id)

    def predecessors(self, block_id: BlockId) -> tuple[Edge, ...]:
        return tuple(edge for edge in self.edges if edge.target == block_id)


class CFGBuilder:
    """Lower structured prototype statements into explicit basic blocks."""

    def __init__(
        self,
        stop_iteration_expr: TypingCallable[[Expr], bool] | None = None,
        exception_route: TypingCallable[[Expr | None, tuple[ExceptHandler, ...]], ExceptionRoute] | None = None,
    ) -> None:
        self._blocks: dict[BlockId, BasicBlock] = {}
        self._edges: list[Edge] = []
        self._next_id = 0
        self._next_temp = 0
        self._loop_stack: list[tuple[BlockId, BlockId]] = []
        self._for_break_stack: list[BlockId] = []
        self._exception_stack: list[tuple[tuple[ExceptHandler, ...], tuple[BlockId, ...], tuple[Stmt, ...]]] = []
        self._stop_iteration_expr = stop_iteration_expr or (lambda _: False)
        self._exception_route = exception_route or _conservative_exception_route

    def build(self, statements: Iterable[Stmt]) -> ControlFlowGraph:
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

    def _build_sequence(self, statements: list[Stmt], current: tuple[BlockId, ...]) -> tuple[BlockId, ...]:
        for stmt in statements:
            if not current:
                return ()
            if isinstance(stmt, (VarDecl, Assign, TupleAssign, FieldAssign, IndexAssign, RefAssign, Del, Escape)):
                current = self._build_linear_stmt(stmt, current)
                continue
            if isinstance(stmt, (GlobalDecl, NonlocalDecl, ForIterBinding, MatchBind, MatchUnbind, ExceptionBind)):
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
                for block_id in current:
                    self._add_edge(block_id, break_target)
                    self._blocks[block_id].jumps = True
                current = ()
                continue
            if isinstance(stmt, Continue):
                if not self._loop_stack:
                    raise TypeError("continue outside loop")
                continue_target, _ = self._loop_stack[-1]
                for block_id in current:
                    self._add_edge(block_id, continue_target)
                    self._blocks[block_id].jumps = True
                current = ()
                continue
            if isinstance(stmt, Raise):
                for block_id in current:
                    if self._for_break_stack and _is_stop_iteration_raise(stmt):
                        self._add_edge(block_id, self._for_break_stack[-1])
                        self._blocks[block_id].jumps = True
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
                    normal_entry = self._build_stop_iteration_split(current)
                    self._mark_return(normal_entry, stmt.value)
                else:
                    self._mark_return(current, stmt.value)
                current = ()
                continue
            raise TypeError(f"unsupported CFG statement: {stmt!r}")
        return current

    def _mark_return(self, current: tuple[BlockId, ...], value: Expr | None) -> None:
        for block_id in current:
            block = self._blocks[block_id]
            block.returns = True
            block.return_value = value

    def _build_linear_stmt(self, stmt: Stmt, current: tuple[BlockId, ...]) -> tuple[BlockId, ...]:
        if self._linear_stmt_may_raise_stop_iteration(stmt):
            current = self._build_stop_iteration_split(current)
        block_id = self._coalesce(current)
        self._blocks[block_id].statements.append(stmt)
        return (block_id,)

    def _build_stop_iteration_split(self, current: tuple[BlockId, ...]) -> tuple[BlockId, ...]:
        normal_entries: list[BlockId] = []
        for source in current:
            block_id = self._coalesce((source,))
            if self._for_break_stack:
                self._add_edge(block_id, self._for_break_stack[-1])
            elif self._exception_stack:
                self._add_exception_edges(block_id, Name("StopIteration"))
            else:
                raise_block = self._new_block()
                self._blocks[raise_block].raises = True
                self._blocks[raise_block].raise_value = Name("StopIteration")
                self._add_edge(block_id, raise_block)
            normal_entry = self._new_block()
            self._add_edge(block_id, normal_entry)
            normal_entries.append(normal_entry)
        return tuple(normal_entries)

    def _linear_stmt_may_raise_stop_iteration(self, stmt: Stmt) -> bool:
        if isinstance(stmt, VarDecl):
            return stmt.initializer is not None and self._stop_iteration_expr(stmt.initializer)
        if isinstance(stmt, Assign):
            return self._stop_iteration_expr(stmt.value)
        if isinstance(stmt, FieldAssign):
            return self._stop_iteration_expr(stmt.receiver) or self._stop_iteration_expr(stmt.value)
        if isinstance(stmt, IndexAssign):
            return self._stop_iteration_expr(stmt.receiver) or self._stop_iteration_expr(stmt.index) or self._stop_iteration_expr(stmt.value)
        if isinstance(stmt, RefAssign):
            return self._stop_iteration_expr(stmt.ref) or self._stop_iteration_expr(stmt.value)
        if isinstance(stmt, Del):
            return self._stop_iteration_expr(stmt.target)
        if isinstance(stmt, Escape):
            return self._stop_iteration_expr(stmt.value)
        if isinstance(stmt, ExprStmt):
            return self._stop_iteration_expr(stmt.expr)
        return False

    def _build_if(self, stmt: If, current: tuple[BlockId, ...]) -> tuple[BlockId, ...]:
        condition_block = self._coalesce(current)
        then_entry = self._new_block()
        else_entry = self._new_block()
        join_block = self._new_block()

        self._add_edge(condition_block, then_entry, condition=stmt.condition, truthy=True)
        self._add_edge(condition_block, else_entry, condition=stmt.condition, truthy=False)

        then_exits = self._build_sequence(stmt.then_body, (then_entry,))
        else_exits = self._build_sequence(stmt.else_body, (else_entry,))
        for block_id in (*then_exits, *else_exits):
            self._add_edge(block_id, join_block)
        return (join_block,)

    def _build_while(self, stmt: While, current: tuple[BlockId, ...]) -> tuple[BlockId, ...]:
        preheader = self._coalesce(current)
        header = self._empty_successor(preheader)
        body_entry = self._new_block()
        after_loop = self._new_block()

        self._add_edge(header, body_entry, condition=stmt.condition, truthy=True)
        self._add_edge(header, after_loop, condition=stmt.condition, truthy=False)

        self._loop_stack.append((header, after_loop))
        body_exits = self._build_sequence(stmt.body, (body_entry,))
        self._loop_stack.pop()
        for block_id in body_exits:
            self._add_edge(block_id, header)
        return (after_loop,)

    def _build_for(self, stmt: For, current: tuple[BlockId, ...]) -> tuple[BlockId, ...]:
        preheader = self._coalesce(current)
        body_entry = self._new_block()
        repeat_header = self._new_block()
        after_loop = self._new_block()

        nonempty = ForIterableNonEmpty(stmt.iterable)
        self._add_edge(preheader, body_entry, condition=nonempty, truthy=True)
        self._add_edge(preheader, after_loop, condition=nonempty, truthy=False)
        self._add_edge(repeat_header, body_entry)
        self._add_edge(repeat_header, after_loop)
        self._blocks[body_entry].statements.append(ForIterBinding(stmt.target, stmt.iterable))

        self._loop_stack.append((repeat_header, after_loop))
        self._for_break_stack.append(after_loop)
        body_exits = self._build_sequence(stmt.body, (body_entry,))
        self._for_break_stack.pop()
        self._loop_stack.pop()
        for block_id in body_exits:
            self._add_edge(block_id, repeat_header)
        return (after_loop,)

    def _build_try(self, stmt: Try, current: tuple[BlockId, ...]) -> tuple[BlockId, ...]:
        if stmt.finally_body and not stmt.handlers:
            lowered, changed = self._lower_finally_abrupts(stmt.try_body, stmt.finally_body)
            if changed:
                return self._build_sequence(lowered, current)
        if stmt.finally_body and not stmt.handlers and stmt.try_body:
            trailing = stmt.try_body[-1]
            if isinstance(trailing, Return):
                return self._build_try_finally_return(stmt, current)
            if isinstance(trailing, (Break, Continue, Raise)):
                return self._build_try_finally_trailing_abrupt(stmt, current)
        if stmt.finally_body and stmt.handlers:
            try_body, try_changed = self._lower_finally_abrupts(
                stmt.try_body,
                stmt.finally_body,
                include_raise=False,
            )
            handlers: list[ExceptHandler] = []
            handlers_changed = False
            for handler in stmt.handlers:
                body, changed = self._lower_finally_abrupts(handler.body, stmt.finally_body)
                handlers_changed = handlers_changed or changed
                handlers.append(ExceptHandler(body, handler.type_name, handler.name, handler.binding_annotation))
            if try_changed or handlers_changed:
                stmt = Try(try_body, handlers, stmt.finally_body)

        preheader = self._coalesce(current)
        try_entry = self._empty_successor(preheader)
        handlers = tuple(stmt.handlers)
        handler_entries = tuple(self._new_block() for _ in handlers)

        if handler_entries:
            self._exception_stack.append((handlers, handler_entries, tuple(stmt.finally_body)))
        try_exits = self._build_sequence(stmt.try_body, (try_entry,))
        if handler_entries:
            self._exception_stack.pop()

        handler_exits: tuple[BlockId, ...] = ()
        if handler_entries:
            exits: list[BlockId] = []
            for current_handler_entry, handler in zip(handler_entries, handlers):
                if handler.name:
                    self._blocks[current_handler_entry].statements.append(
                        ExceptionBind(handler.name, handler.type_name, handler.binding_annotation)
                    )
                exits.extend(self._build_sequence(handler.body, (current_handler_entry,)))
            handler_exits = tuple(exits)

        exits = (*try_exits, *handler_exits)
        if not stmt.finally_body:
            return exits
        finally_entry = self._coalesce(exits)
        return self._build_sequence(stmt.finally_body, (finally_entry,))

    def _lower_finally_abrupts(
        self,
        body: list[Stmt],
        finally_body: list[Stmt],
        *,
        include_raise: bool = True,
    ) -> tuple[list[Stmt], bool]:
        lowered: list[Stmt] = []
        changed = False
        for stmt in body:
            if isinstance(stmt, Return):
                temp_name = self._new_temp_name("__typeflow_return")
                lowered.append(VarDecl(temp_name, stmt.value if stmt.value is not None else Literal(None)))
                lowered.extend(finally_body)
                lowered.append(Return(Name(temp_name)))
                changed = True
                continue
            if isinstance(stmt, (Break, Continue)) or (include_raise and isinstance(stmt, Raise)):
                lowered.extend(finally_body)
                lowered.append(stmt)
                changed = True
                continue
            if isinstance(stmt, If):
                then_body, then_changed = self._lower_finally_abrupts(
                    stmt.then_body,
                    finally_body,
                    include_raise=include_raise,
                )
                else_body, else_changed = self._lower_finally_abrupts(
                    stmt.else_body,
                    finally_body,
                    include_raise=include_raise,
                )
                if then_changed or else_changed:
                    lowered.append(If(stmt.condition, then_body, else_body))
                    changed = True
                    continue
            lowered.append(stmt)
        return lowered, changed

    def _build_try_finally_return(self, stmt: Try, current: tuple[BlockId, ...]) -> tuple[BlockId, ...]:
        return_stmt = stmt.try_body[-1]
        assert isinstance(return_stmt, Return)
        temp_name = self._new_temp_name("__typeflow_return")
        lowered = [
            *stmt.try_body[:-1],
            VarDecl(temp_name, return_stmt.value if return_stmt.value is not None else Literal(None)),
            *stmt.finally_body,
            Return(Name(temp_name)),
        ]
        return self._build_sequence(lowered, current)

    def _build_try_finally_trailing_abrupt(self, stmt: Try, current: tuple[BlockId, ...]) -> tuple[BlockId, ...]:
        abrupt_stmt = stmt.try_body[-1]
        assert isinstance(abrupt_stmt, (Break, Continue, Raise))
        lowered = [
            *stmt.try_body[:-1],
            *stmt.finally_body,
            abrupt_stmt,
        ]
        return self._build_sequence(lowered, current)

    def _build_match(self, stmt: Match, current: tuple[BlockId, ...]) -> tuple[BlockId, ...]:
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
                exits.extend(self._match_case_body(case.body, (case_entry,), self._match_bound_names(case)))
                return self._join_exits(exits)

            next_unmatched = self._new_block()
            bind_block = self._new_block() if bindings or case.guard is not None else case_entry
            if pattern_condition is None:
                self._add_edge(unmatched, bind_block)
            else:
                pattern_matched = bind_block if (bindings or case.guard is not None) else case_entry
                self._add_edge(unmatched, pattern_matched, condition=pattern_condition, truthy=True)
                self._add_edge(unmatched, next_unmatched, condition=pattern_condition, truthy=False)

            if bindings:
                self._blocks[bind_block].statements.extend(bindings)

            if case.guard is not None:
                self._add_edge(bind_block, case_entry, condition=case.guard, truthy=True)
                self._add_edge(bind_block, next_unmatched, condition=case.guard, truthy=False)
            elif pattern_condition is None:
                self._add_edge(bind_block, case_entry)
            elif bindings:
                self._add_edge(bind_block, case_entry)

            exits.extend(self._match_case_body(case.body, (case_entry,), self._match_bound_names(case)))
            unmatched = next_unmatched

        self._blocks[unmatched].statements.append(MatchNonExhaustive(stmt.subject))
        exits.append(unmatched)
        return self._join_exits(exits)

    def _match_case_condition(self, stmt: Match, case) -> Expr | None:
        if case.type_name is not None:
            return IsInstance(stmt.subject, case.type_name)
        if case.literal is not None:
            return LiteralPatternMatch(stmt.subject, case.literal)
        if case.tuple_pattern is not None:
            return TuplePatternMatch(stmt.subject, case.tuple_pattern)
        if case.class_pattern is not None:
            return ClassPatternMatch(stmt.subject, case.class_pattern)
        return None

    def _match_case_bindings(self, stmt: Match, case) -> tuple[MatchBind, ...]:
        pattern = self._match_case_pattern(case)
        if pattern is None or not self._pattern_has_binding(pattern):
            return ()
        return (MatchBind(stmt.subject, pattern),)

    def _match_case_pattern(self, case) -> MatchPattern | None:
        if case.type_name is not None:
            return MatchPattern("type", type_name=case.type_name, bind_name=case.bind_name)
        if case.literal is not None:
            return MatchPattern("literal", literal=case.literal, bind_name=case.bind_name)
        if case.tuple_pattern is not None:
            return MatchPattern("tuple", elements=case.tuple_pattern, bind_name=case.bind_name)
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

    def _pattern_has_binding(self, pattern: MatchPattern) -> bool:
        return (
            pattern.bind_name is not None
            or any(self._pattern_has_binding(element) for element in pattern.elements)
            or any(self._pattern_has_binding(field_pattern) for _, field_pattern in pattern.fields)
        )

    def _match_case_body(
        self,
        body: list[Stmt],
        current: tuple[BlockId, ...],
        bound_names: tuple[str, ...],
    ) -> tuple[BlockId, ...]:
        exits = self._build_sequence(body, current)
        if not exits or not bound_names:
            return exits
        cleanup_exits: list[BlockId] = []
        for block_id in exits:
            cleanup = self._new_block()
            self._add_edge(block_id, cleanup)
            self._blocks[cleanup].statements.append(MatchUnbind(bound_names))
            cleanup_exits.append(cleanup)
        return tuple(cleanup_exits)

    def _match_bound_names(self, case) -> tuple[str, ...]:
        pattern = self._match_case_pattern(case)
        if pattern is None:
            return ()
        names: list[str] = []
        self._collect_pattern_bound_names(pattern, names)
        return tuple(dict.fromkeys(names))

    def _collect_pattern_bound_names(self, pattern: MatchPattern, names: list[str]) -> None:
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
        if not block.statements and not block.terminated and not self._has_successor(block_id):
            return block_id
        successor = self._new_block()
        self._add_edge(block_id, successor)
        return successor

    def _has_successor(self, block_id: BlockId) -> bool:
        return any(edge.source == block_id for edge in self._edges)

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
            )
        )

    def _add_exception_edges(self, source: BlockId, value: Expr | None) -> None:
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
                    exception_prior_handlers=tuple(handler.type_name for handler in handlers[:index]),
                )
        if route.may_unhandled:
            self._add_unhandled_exception_edge(source, value, finally_body, handlers)

    def _add_unhandled_exception_edge(
        self,
        source: BlockId,
        value: Expr | None,
        finally_body: tuple[Stmt, ...],
        handlers: tuple[ExceptHandler, ...] = (),
    ) -> None:
        handler_types = tuple(handler.type_name for handler in handlers)
        if not finally_body:
            if len(self._exception_stack) > 1:
                current_try = self._exception_stack.pop()
                try:
                    self._add_exception_edges(source, value)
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
            )
            return

        finally_entry = self._new_block()
        self._add_edge(
            source,
            finally_entry,
            exception_value=value,
            exception_unhandled_handlers=handler_types,
        )
        current_try = self._exception_stack.pop()
        try:
            self._build_sequence([*finally_body, Raise(value)], (finally_entry,))
        finally:
            self._exception_stack.append(current_try)


def _conservative_exception_route(value: Expr | None, handlers: tuple[ExceptHandler, ...]) -> ExceptionRoute:
    del value
    candidates: list[int] = []
    for index, handler in enumerate(handlers):
        candidates.append(index)
        if handler.type_name is None:
            return ExceptionRoute(tuple(candidates), may_unhandled=False)
    return ExceptionRoute(tuple(candidates), may_unhandled=True)


def _is_stop_iteration_raise(stmt: Raise) -> bool:
    if isinstance(stmt.value, Name):
        return stmt.value.name == "StopIteration"
    if isinstance(stmt.value, Call):
        return stmt.value.name == "StopIteration" and not stmt.value.args and not stmt.value.kwargs and not stmt.value.kwarg_unpacks
    return False
