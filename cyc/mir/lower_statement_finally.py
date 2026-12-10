"""语句分派与 finally body 执行的 MIR lowering。"""

from __future__ import annotations

from contextlib import nullcontext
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
from cyc.mir.ir import MirFunction, MirInstr, MirOperand, Opcode
from cyc.mir.lower_contract import FinallyBody, FinallyFrame
from cyc.mir.lower_host import LoweringHost

__all__: list[str] = [
    "StatementFinallyLoweringMixin",
    "StatementFinallyLoweringOrchestrator",
]


@dataclass(slots=True)
class StatementFinallyLoweringOrchestrator:
    """拥有语句分派与 finally 生命周期的 MIR 协作边界。"""

    host: LoweringHost

    def lower_stmt(self, stmt: HirStatement) -> None:
        """把一条 HIR statement 分派给对应语法单元。"""

        host = self.host
        active_func = cast("MirFunction | None", host._current_func)
        span_ctx = (
            active_func.push_debug_span(stmt.span)
            if active_func is not None
            else nullcontext()
        )
        with span_ctx:
            self._lower_stmt_inner(stmt)

    def _lower_stmt_inner(self, stmt: HirStatement) -> None:
        host = self.host

        # 声明/赋值、控制流与表达式分别委托给各自 feature mixin；本模块只负责编排。
        if isinstance(stmt, HirVarDecl):
            host._lower_var_decl(stmt)
        elif isinstance(stmt, HirTypeAlias):
            pass
        elif isinstance(stmt, HirReturn):
            host._lower_return(stmt)
        elif isinstance(stmt, HirExprStmt):
            expr_val, expr_type = host._lower_expr(stmt.expr)
            if (
                expr_val.owns_cleanup_resource("iterator")
                and not expr_val.cleanup_ownership_was_moved("iterator")
                and expr_type is not None
                and host._current_block.terminator is None
            ):
                mf = host._current_func
                assert mf is not None
                temp_slot = mf.new_var("discarded_iter_slot")
                temp_slot.type = expr_type
                host._copy_callable_storage_abi(temp_slot, expr_val)
                entry = mf.entry_block or host._current_block
                entry.instructions.insert(
                    0, MirInstr(opcode=Opcode.ALLOCA, dest=temp_slot)
                )
                host._current_block.instructions.append(
                    MirInstr(
                        opcode=Opcode.STORE,
                        lhs=MirOperand(kind="var", value=expr_val),
                        rhs=MirOperand(kind="var", value=temp_slot),
                    )
                )
                host._emit_destructor_for_address(temp_slot, expr_type)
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
            # nested function 由 function lifecycle 单元登记并延后 lowering。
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
        """按退出顺序发射当前作用域中的 finally body。"""

        host = self.host
        if not host._finally_stack or host._current_block.terminator is not None:
            return
        # 当前 FinallyFrame 仅包含 body；保留参数以兼容异常 transfer 调用边界。
        _ = target_check_label
        frames = list(host._finally_stack)
        for frame in reversed(frames):
            self.emit_finally_body(frame)
            if host._current_block.terminator is not None:
                break

    def emit_finally_body(
        self,
        frame_or_body: FinallyFrame | FinallyBody,
    ) -> None:
        """在隔离的 scope 与异常状态中降低一个 finally body。"""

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
        try:
            host._enter_scope()
            for stmt in body:
                if host._current_block.terminator is not None:
                    break
                self.lower_stmt(stmt)
            host._leave_scope()
        finally:
            host._finally_stack[:] = saved_stack


class StatementFinallyLoweringMixin:
    """兼容 façade，委托语句分派与 finally 生命周期协作者。"""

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
