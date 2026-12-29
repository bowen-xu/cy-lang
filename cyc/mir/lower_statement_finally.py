"""MIR lowering for statement dispatch and finally body execution."""

from __future__ import annotations

from contextlib import AbstractContextManager, ExitStack, nullcontext
from dataclasses import dataclass
from typing import cast

from cyc.hir.nodes import (
    HirAssign,
    HirBreak,
    HirContinue,
    HirDel,
    HirExprStmt,
    HirFor,
    HirFunction,
    HirGlobal,
    HirIf,
    HirMatch,
    HirNonlocal,
    HirPass,
    HirRaise,
    HirReturn,
    HirStatement,
    HirTry,
    HirTypeAlias,
    HirVarDecl,
    HirWhile,
)
from cyc.mir.exception_lowering_state import FinallyRegionControlHost
from cyc.mir.ir import MirFunction
from cyc.mir.lower_contract import FinallyBody, FinallyFrame
from cyc.mir.lower_host import LoweringHost

__all__: list[str] = [
    "StatementFinallyLoweringMixin",
    "StatementFinallyLoweringOrchestrator",
]


@dataclass(slots=True)
class StatementFinallyLoweringOrchestrator:
    """MIR collaboration boundary owning statement dispatch and finally lifecycle."""

    host: LoweringHost

    def lower_stmt(self, stmt: HirStatement) -> None:
        """Dispatch an HIR statement to the corresponding syntax unit.

        The exception a ``finally`` body runs for stays ended only until the statement
        that ended it is lowered: a block reached without that statement still owes it.
        """

        host = self.host
        active_func = cast("MirFunction | None", host._current_func)
        span_ctx = (
            active_func.push_debug_span(stmt.span)
            if active_func is not None
            else nullcontext()
        )
        ended_exception = host._zero_cost_finally_ended_exception
        try:
            with span_ctx:
                self._lower_stmt_inner(stmt)
        finally:
            host.set_zero_cost_finally_ended_exception(ended_exception)

    def _lower_stmt_inner(self, stmt: HirStatement) -> None:
        host = self.host

        # Declarations/assignments, control flow, and expressions delegate to their feature mixins; this module only orchestrates.
        if isinstance(stmt, HirVarDecl):
            host._lower_var_decl(stmt)
        elif isinstance(stmt, HirTypeAlias):
            pass
        elif isinstance(stmt, HirReturn):
            host._lower_return(stmt)
        elif isinstance(stmt, HirExprStmt):
            _ = host._lower_expr(stmt.expr)
        elif isinstance(stmt, HirAssign):
            host._lower_assign(stmt)
        elif isinstance(stmt, HirIf):
            host._lower_if(stmt)
        elif isinstance(stmt, HirMatch):
            host._lower_match(stmt)
        elif isinstance(stmt, HirWhile):
            host._lower_while(stmt)
        elif isinstance(stmt, HirFor):
            host._lower_for(stmt)
        elif isinstance(stmt, HirTry):
            host._lower_try(stmt)
        elif isinstance(stmt, HirRaise):
            if host._for_depth > 0 and host._is_stop_iteration_raise(stmt):
                host._lower_break()
                return
            host._lower_raise(stmt)
        elif isinstance(stmt, HirDel):
            host._lower_del(stmt)
        elif isinstance(stmt, (HirNonlocal, HirGlobal)):
            pass
        elif isinstance(stmt, HirFunction):
            # Nested functions are registered by the function lifecycle unit with deferred lowering.
            host._lower_nested_function(stmt)
        elif isinstance(stmt, HirBreak):
            host._lower_break()
        elif isinstance(stmt, HirContinue):
            host._lower_continue()
        elif isinstance(stmt, HirPass):
            pass

    def emit_active_finally_bodies(
        self,
        *,
        target_check_label: str | None = None,
    ) -> None:
        """Emit finally bodies in the current scope in exit order."""

        host = self.host
        if not host._finally_stack or host._current_block.terminator is not None:
            return
        # Keep parameter for exception transfer call-boundary compatibility.
        _ = target_check_label
        frames = list(host._finally_stack)
        saved_stack = list(host._finally_stack)
        region_host = cast(FinallyRegionControlHost, cast(object, host))
        try:
            with ExitStack() as exit_stack:
                for frame in reversed(frames):
                    if host._finally_stack and host._finally_stack[-1] is frame:
                        _ = host._finally_stack.pop()
                    else:
                        host._finally_stack[:] = [
                            item for item in host._finally_stack if item is not frame
                        ]
                    if frame.eh_region is not None:
                        exit_stack.enter_context(
                            region_host.suspend_finally_eh_region(frame.eh_region)
                        )
                    self._lower_finally_body_statements(frame.body)
                    if host._current_block.terminator is not None:
                        break
        finally:
            host._finally_stack[:] = saved_stack

    def emit_finally_body(
        self,
        frame_or_body: FinallyFrame | FinallyBody,
    ) -> None:
        """Lower a finally body in an isolated scope and exception state."""

        host = self.host

        if isinstance(frame_or_body, FinallyFrame):
            frame = frame_or_body
            body = frame.body
        else:
            frame = None
            body = frame_or_body
        if not body or host._current_block.terminator is not None:
            return
        saved_stack = list(host._finally_stack)
        if frame is not None and saved_stack and saved_stack[-1] is frame:
            host._finally_stack[:] = saved_stack[:-1]
        elif frame is not None:
            host._finally_stack[:] = [item for item in saved_stack if item is not frame]
        else:
            host._finally_stack[:] = [
                item for item in saved_stack if item.body is not body
            ]
        region_ctx: AbstractContextManager[None] = (
            cast(
                FinallyRegionControlHost, cast(object, host)
            ).suspend_finally_eh_region(frame.eh_region)
            if frame is not None and frame.eh_region is not None
            else nullcontext()
        )
        try:
            with region_ctx:
                self._lower_finally_body_statements(body)
        finally:
            host._finally_stack[:] = saved_stack

    def _lower_finally_body_statements(self, body: FinallyBody) -> None:
        host = self.host
        if not body or host._current_block.terminator is not None:
            return
        host._enter_scope()
        try:
            for stmt in body:
                if host._current_block.terminator is not None:
                    break
                self.lower_stmt(stmt)
        finally:
            host._leave_scope()


class StatementFinallyLoweringMixin:
    """Compatibility facade delegating to the statement dispatch and finally lifecycle collaborator."""

    def _lower_stmt(self: LoweringHost, stmt: HirStatement) -> None:
        StatementFinallyLoweringOrchestrator(self).lower_stmt(stmt)

    def _emit_active_finally_bodies(
        self: LoweringHost,
        *,
        target_check_label: str | None = None,
    ) -> None:
        StatementFinallyLoweringOrchestrator(self).emit_active_finally_bodies(
            target_check_label=target_check_label
        )

    def _emit_finally_body(
        self: LoweringHost,
        frame_or_body: FinallyFrame | FinallyBody,
    ) -> None:
        StatementFinallyLoweringOrchestrator(self).emit_finally_body(frame_or_body)
