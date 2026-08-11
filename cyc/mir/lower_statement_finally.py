"""语句分派与 finally body 执行的 MIR lowering。"""

from __future__ import annotations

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
from cyc.mir.lower_contract import FinallyBody, FinallyFrame
from cyc.mir.lower_host import LoweringHost

__all__: list[str] = ["StatementFinallyLoweringMixin"]


class StatementFinallyLoweringMixin:
    """分派 HIR statement，并在控制流退出时执行 active finally body。"""

    def _lower_stmt(self: LoweringHost, stmt: HirStatement) -> None:
        """把一条 HIR statement 分派给对应语法单元。"""

        # 声明/赋值、控制流与表达式分别委托给各自 feature mixin；本模块只负责编排。
        if isinstance(stmt, HirVarDecl):
            self._lower_var_decl(stmt)
        elif isinstance(stmt, HirTypeAlias):
            pass
        elif isinstance(stmt, HirReturn):
            self._lower_return(stmt)
        elif isinstance(stmt, HirExprStmt):
            _ = self._lower_expr(stmt.expr)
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
        elif isinstance(stmt, (HirNonlocal, HirGlobal)):
            pass
        elif isinstance(stmt, HirFunction):
            # nested function 由 function lifecycle 单元登记并延后 lowering。
            self._lower_nested_function(stmt)
        elif isinstance(stmt, HirBreak):
            self._lower_break()
        elif isinstance(stmt, HirContinue):
            self._lower_continue()
        elif isinstance(stmt, HirPass):
            pass

    def _emit_active_finally_bodies(
        self: LoweringHost,
        *,
        target_check_label: str | None = None,
    ) -> None:
        if not self._finally_stack or self._current_block.terminator is not None:
            return
        # 当前 FinallyFrame 仅包含 body；保留参数以兼容异常 transfer 调用边界。
        _ = target_check_label
        frames = list(self._finally_stack)
        for frame in reversed(frames):
            self._emit_finally_body(frame)
            if self._current_block.terminator is not None:
                break

    def _emit_finally_body(
        self: LoweringHost,
        frame_or_body: FinallyFrame | FinallyBody,
    ) -> None:
        """在隔离的 scope 与异常状态中降低一个 finally body。"""

        if isinstance(frame_or_body, FinallyFrame):
            frame = frame_or_body
            body = frame.body
        else:
            frame = None
            body = frame_or_body
        if not body or self._current_block.terminator is not None:
            return
        saved_stack = list(self._finally_stack)
        if frame is not None and saved_stack and saved_stack[-1] is frame:
            self._finally_stack[:] = saved_stack[:-1]
        elif frame is not None:
            self._finally_stack[:] = [item for item in saved_stack if item is not frame]
        else:
            self._finally_stack[:] = [
                item for item in saved_stack if item.body is not body
            ]
        try:
            self._enter_scope()
            for stmt in body:
                if self._current_block.terminator is not None:
                    break
                self._lower_stmt(stmt)
            self._leave_scope()
        finally:
            self._finally_stack[:] = saved_stack
