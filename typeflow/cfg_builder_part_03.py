"""CFGBuilder 的第 3 个有界职责分片。"""

from __future__ import annotations

__all__: list[str] = ["CFGBuilderPart03"]

from typeflow.cfg import (
    BasicBlock,
    BlockId,
    ControlFinally,
    Edge,
)
from typeflow.model import ExceptHandler, Expr, MatchPattern, MatchUnbind, Raise, Stmt


class CFGBuilderPart03:
    """保留原协作类方法契约的内部实现分片。"""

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
        self._control_finally_stack.pop()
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

        self._control_finally_stack.pop()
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
            self._build_sequence([*finally_body, Raise(value)], (finally_entry,))
        finally:
            if control_finally is not None:
                self._control_finally_stack.append(control_finally)
            self._exception_stack.append(current_try)
