"""CFGBuilder 的第 2 个有界职责分片。"""

from __future__ import annotations

__all__: list[str] = ["CFGBuilderPart02"]

from typeflow.cfg import (
    BlockId,
    ControlFinally,
)
from typeflow.match_pattern_analysis import match_pattern_has_binding
from typeflow.model import (
    Break,
    ClassPatternMatch,
    Continue,
    ExceptionBind,
    Expr,
    For,
    If,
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
    Raise,
    Return,
    Stmt,
    Try,
    TuplePatternMatch,
    VarDecl,
    While,
)


class CFGBuilderPart02:
    """保留原协作类方法契约的内部实现分片。"""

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
                self._control_finally_stack.pop()
            if handler_entries or finally_body:
                self._exception_stack.pop()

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
                        self._control_finally_stack.pop()
                        self._exception_stack.pop()
            handler_exits = tuple(exits)

        exits = (*try_exits, *handler_exits)
        if not finally_body:
            return exits
        finally_entry = self._coalesce(exits)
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
            lowered = [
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
            self._case_cleanup_stack.pop()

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
                self._case_cleanup_stack.pop()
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
