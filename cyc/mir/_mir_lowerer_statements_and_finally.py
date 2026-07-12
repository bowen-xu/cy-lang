"""MirLowerer 的 statements_and_finally 职责分片。"""

from __future__ import annotations

__all__: list[str] = []

from cyc.mir.lower import (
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


class _MirLowererStatementsAndFinally:
    """封装 MIR lowering 的 statements_and_finally 阶段。"""

    def _lower_stmt(self, stmt: HirStatement):
        # Statement dispatch map for readers:
        # declarations/assignments -> variables/assignments mixins,
        # control flow -> control_flow/loops/exceptions mixins,
        # expressions -> expression helper/call/constructor mixins.
        if isinstance(stmt, HirVarDecl):
            self._lower_var_decl(stmt)
        elif isinstance(stmt, HirTypeAlias):
            pass
        elif isinstance(stmt, HirReturn):
            self._lower_return(stmt)
        elif isinstance(stmt, HirExprStmt):
            self._lower_expr(stmt.expr)
        elif isinstance(stmt, HirAssign):
            self._lower_assign(stmt)
        elif isinstance(stmt, HirIf):
            self._lower_if(stmt)
        elif isinstance(stmt, HirMatch):
            self._lower_match(stmt)
        elif isinstance(stmt, HirWhile):
            self._lower_while(stmt)
        elif isinstance(stmt, HirFor):
            self._lower_for(stmt)
        elif isinstance(stmt, HirTry):
            self._lower_try(stmt)
        elif isinstance(stmt, HirRaise):
            if self._for_depth > 0 and self._is_stop_iteration_raise(stmt):
                self._lower_break()
                return
            self._lower_raise(stmt)
        elif isinstance(stmt, HirDel):
            self._lower_del(stmt)
        elif isinstance(stmt, HirNonlocal):
            pass
        elif isinstance(stmt, HirGlobal):
            pass
        elif isinstance(stmt, HirFunction):
            # Nested function: register for future lowering
            self._lower_nested_function(stmt)
        elif isinstance(stmt, HirBreak):
            self._lower_break()
        elif isinstance(stmt, HirContinue):
            self._lower_continue()
        elif isinstance(stmt, HirPass):
            pass

    def _emit_active_finally_bodies(self, *, target_check_label: str | None = None) -> None:
        if not self._finally_stack or self._current_block.terminator is not None:
            return
        frames = list(self._finally_stack)
        for frame in reversed(frames):
            if target_check_label is not None and frame.get("check_label") == target_check_label:
                break
            self._emit_finally_body(frame)
            if self._current_block.terminator is not None:
                break

    def _emit_finally_body(self, frame_or_body) -> None:
        body = frame_or_body.get("body") if isinstance(frame_or_body, dict) else frame_or_body
        if not body or self._current_block.terminator is not None:
            return
        saved_stack = self._finally_stack
        saved_try_stack = self._try_stack
        saved_exc_state = self._exc_state
        check_label = frame_or_body.get("check_label") if isinstance(frame_or_body, dict) else None
        finally_exc_state = frame_or_body.get("exc_state") if isinstance(frame_or_body, dict) else None
        pending_exception_state = frame_or_body.get("pending_exception_state") if isinstance(frame_or_body, dict) else None
        if isinstance(frame_or_body, dict) and saved_stack and saved_stack[-1] is frame_or_body:
            self._finally_stack = saved_stack[:-1]
        elif isinstance(frame_or_body, dict):
            self._finally_stack = [item for item in saved_stack if item is not frame_or_body]
        else:
            self._finally_stack = [item for item in saved_stack if item.get("body") is not body]
        if check_label is not None:
            self._try_stack = [item for item in saved_try_stack if item.get("check_label") != check_label]
        if finally_exc_state is not None:
            self._exc_state = finally_exc_state
        try:
            self._finally_pending_exception_stack.append(pending_exception_state)
            self._enter_scope()
            for stmt in body:
                if self._current_block.terminator is not None:
                    break
                self._lower_stmt(stmt)
            self._leave_scope()
        finally:
            self._finally_pending_exception_stack.pop()
            self._finally_stack = saved_stack
            self._try_stack = saved_try_stack
            self._exc_state = saved_exc_state
