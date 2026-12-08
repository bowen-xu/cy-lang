"""Exception lowering 的 zero_cost_lowering 职责分片 1。"""

from __future__ import annotations

from cyc.mir.exception_lowering_host import ExceptionLoweringHost

__all__: list[str] = ["ExceptionFinallyCleanupLoweringMixin"]

from cyc.hir.nodes import (
    HirTry,
)
from cyc.mir.cleanup_contract import CleanupEntry
from cyc.mir.eh import (
    MirCatchLandingSequence,
    MirResumeTerminator,
    MirRethrowTerminator,
)
from cyc.mir.ir import (
    MirBasicBlock,
    MirInstr,
    MirOperand,
    MirVar,
    Opcode,
)
from cyc.mir.lower_contract import FinallyFrame


def _block_is_open(block: MirBasicBlock) -> bool:
    """返回 basic block 是否仍允许追加 terminator。"""

    return block.terminator is None


class ExceptionFinallyCleanupLoweringMixin:
    """封装 zero_cost_lowering 相关的 zero-cost EH 行为。"""

    def _lower_zero_cost_finally_normal_only(
        self: ExceptionLoweringHost, stmt: HirTry
    ) -> None:
        self._enter_scope()
        try:
            for s in stmt.body:
                if self._current_block.terminator is not None:
                    break
                self._lower_stmt(s)
        finally:
            self._leave_scope()
        if _block_is_open(self._current_block):
            self._emit_finally_body(stmt.finally_body)

    def _lower_zero_cost_finally_return_cleanup(
        self: ExceptionLoweringHost, stmt: HirTry
    ) -> None:
        if not self._try_body_may_unwind_in_current_zero_cost_context(stmt):
            self._lower_zero_cost_finally_control_flow_cleanup(stmt)
            return
        self._lower_zero_cost_finally_control_flow_cleanup_with_unwind_region(
            stmt,
            region_name="zero_finally_return",
        )

    def _try_body_may_unwind_in_current_zero_cost_context(
        self: ExceptionLoweringHost, stmt: HirTry
    ) -> bool:
        current_func = self._current_hir_func
        if current_func is None:
            return True
        return self._body_exception_effect_summary(
            stmt.body,
            current_func,
            set(),
        ).may_unwind

    def _try_body_contains_call(self: ExceptionLoweringHost, stmt: HirTry) -> bool:
        for nested in self._walk_statements(stmt.body):
            if nested is stmt:
                continue
            if self._stmt_contains_call_expr(nested):
                return True
        return False

    def _lower_zero_cost_finally_control_flow_cleanup_with_unwind_region(
        self: ExceptionLoweringHost,
        stmt: HirTry,
        *,
        region_name: str,
    ) -> None:
        (
            after_block,
            cleanup_block,
            landing_pad,
            region,
            handles_override,
            parent_unwind_label,
        ) = self._build_zero_cost_finally_cleanup_region(
            stmt.finally_body, region_name=region_name
        )
        initial_cleanup_vars = list(self._cleanup_vars)
        outgoing_cleanup_vars = initial_cleanup_vars

        frame = FinallyFrame(body=stmt.finally_body)
        self._finally_stack.append(frame)
        try_finally_dynamic_mark: MirVar | None = None
        with self._zero_cost_eh_region(region):
            self._enter_scope()
            if self._dynamic_cleanup_stack is not None and self._dynamic_scope_marks:
                try_finally_dynamic_mark = self._dynamic_scope_marks[-1]
                self._dynamic_region_marks[region.landing_label] = (
                    try_finally_dynamic_mark
                )
            try:
                for s in stmt.body:
                    if self._current_block.terminator is not None:
                        break
                    current_cleanup_vars = list(self._cleanup_vars)
                    outgoing_cleanup_vars = (
                        current_cleanup_vars
                        if len(current_cleanup_vars) > len(outgoing_cleanup_vars)
                        else outgoing_cleanup_vars
                    )
                    self._lower_stmt(s)
                    current_cleanup_vars = list(self._cleanup_vars)
                    outgoing_cleanup_vars = (
                        current_cleanup_vars
                        if len(current_cleanup_vars) > len(outgoing_cleanup_vars)
                        else outgoing_cleanup_vars
                    )
            finally:
                current_cleanup_vars = list(self._cleanup_vars)
                outgoing_cleanup_vars = (
                    current_cleanup_vars
                    if len(current_cleanup_vars) > len(outgoing_cleanup_vars)
                    else outgoing_cleanup_vars
                )
                try:
                    self._leave_scope()
                finally:
                    self._dynamic_region_marks.pop(region.landing_label, None)
                popped = self._finally_stack.pop()
                if popped is not frame:
                    raise RuntimeError(
                        "finally stack was unbalanced while lowering zero-cost return cleanup"
                    )

        if _block_is_open(self._current_block):
            self._emit_finally_body(stmt.finally_body)
            if self._current_block.terminator is None:
                self._current_block.terminator = MirInstr(
                    opcode=Opcode.BR,
                    lhs=MirOperand(kind="const", value=after_block.label),
                )

        self.activate_mir_block(cleanup_block)
        pending_exception = (
            self._emit_zero_cost_finally_pending_exception_sequence(landing_pad)
            if handles_override or parent_unwind_label is not None
            else None
        )
        self._zero_cost_finally_pending_exception_stack.append(pending_exception)
        if isinstance(
            pending_exception, MirCatchLandingSequence
        ) and self._finally_body_needs_active_eh_region_after_pending_exception(
            stmt.finally_body
        ):
            with self._zero_cost_eh_region(region):
                self._emit_finally_body(stmt.finally_body)
        else:
            self._emit_finally_body(stmt.finally_body)
        popped_pending = self._zero_cost_finally_pending_exception_stack.pop()
        if popped_pending is not pending_exception:
            raise RuntimeError(
                "zero-cost finally pending exception stack was unbalanced"
            )
        if _block_is_open(self._current_block):
            self._emit_zero_cost_finally_outgoing_function_cleanup(
                parent_unwind_label,
                outgoing_cleanup_vars,
                cleanup_start=len(initial_cleanup_vars),
                dynamic_mark=try_finally_dynamic_mark,
            )
            if isinstance(pending_exception, MirCatchLandingSequence):
                self._current_block.terminator = MirRethrowTerminator(
                    caught_exception=pending_exception.caught_exception,
                    unwind_label=parent_unwind_label,
                )
            else:
                landing_result = landing_pad.result
                if landing_result is None:
                    raise RuntimeError("zero-cost finally landing pad missing result")
                self._current_block.terminator = MirResumeTerminator(
                    landing_pad=landing_result
                )
        self.activate_mir_block(after_block)

    def _lower_zero_cost_finally_control_flow_cleanup(
        self: ExceptionLoweringHost, stmt: HirTry
    ) -> None:
        frame = FinallyFrame(body=stmt.finally_body)
        self._finally_stack.append(frame)
        self._enter_scope()
        try:
            for s in stmt.body:
                if self._current_block.terminator is not None:
                    break
                self._lower_stmt(s)
        finally:
            self._leave_scope()
            popped = self._finally_stack.pop()
            if popped is not frame:
                raise RuntimeError(
                    "finally stack was unbalanced while lowering zero-cost return cleanup"
                )
        if _block_is_open(self._current_block):
            self._emit_finally_body(stmt.finally_body)

    def _lower_zero_cost_finally_unwind_cleanup(
        self: ExceptionLoweringHost, stmt: HirTry
    ) -> None:
        (
            after_block,
            cleanup_block,
            landing_pad,
            region,
            handles_override,
            parent_unwind_label,
        ) = self._build_zero_cost_finally_cleanup_region(
            stmt.finally_body, region_name="zero_finally"
        )
        initial_cleanup_vars = list(self._cleanup_vars)
        outgoing_cleanup_vars = initial_cleanup_vars

        try_finally_dynamic_mark: MirVar | None = None
        with self._zero_cost_eh_region(region):
            self._enter_scope()
            if self._dynamic_cleanup_stack is not None and self._dynamic_scope_marks:
                try_finally_dynamic_mark = self._dynamic_scope_marks[-1]
                self._dynamic_region_marks[region.landing_label] = (
                    try_finally_dynamic_mark
                )
            try:
                for s in stmt.body:
                    if self._current_block.terminator is not None:
                        break
                    current_cleanup_vars = list(self._cleanup_vars)
                    outgoing_cleanup_vars = (
                        current_cleanup_vars
                        if len(current_cleanup_vars) > len(outgoing_cleanup_vars)
                        else outgoing_cleanup_vars
                    )
                    self._lower_stmt(s)
                    current_cleanup_vars = list(self._cleanup_vars)
                    outgoing_cleanup_vars = (
                        current_cleanup_vars
                        if len(current_cleanup_vars) > len(outgoing_cleanup_vars)
                        else outgoing_cleanup_vars
                    )
            finally:
                current_cleanup_vars = list(self._cleanup_vars)
                outgoing_cleanup_vars = (
                    current_cleanup_vars
                    if len(current_cleanup_vars) > len(outgoing_cleanup_vars)
                    else outgoing_cleanup_vars
                )
                try:
                    self._leave_scope()
                finally:
                    self._dynamic_region_marks.pop(region.landing_label, None)

        if self._current_block.terminator is None:
            self._emit_finally_body(stmt.finally_body)
            if self._current_block.terminator is None:
                self._current_block.terminator = MirInstr(
                    opcode=Opcode.BR,
                    lhs=MirOperand(kind="const", value=after_block.label),
                )

        self.activate_mir_block(cleanup_block)
        pending_exception = (
            self._emit_zero_cost_finally_pending_exception_sequence(landing_pad)
            if handles_override or parent_unwind_label is not None
            else None
        )
        call_override_region = (
            self._build_zero_cost_finally_call_override_region(
                landing_pad,
                region_name="zero_finally_call",
                parent_unwind_label=parent_unwind_label,
                old_exception=(
                    pending_exception
                    if isinstance(pending_exception, MirCatchLandingSequence)
                    else None
                ),
            )
            if (
                self._finally_body_contains_call(stmt.finally_body)
                and not self._finally_body_calls_only_zero_cost_no_unwind_functions(
                    stmt.finally_body
                )
            )
            else None
        )
        self._zero_cost_finally_pending_exception_stack.append(pending_exception)
        if call_override_region is not None:
            with self._zero_cost_eh_region(call_override_region):
                self._emit_finally_body(stmt.finally_body)
        elif isinstance(
            pending_exception, MirCatchLandingSequence
        ) and self._finally_body_needs_active_eh_region_after_pending_exception(
            stmt.finally_body
        ):
            with self._zero_cost_eh_region(region):
                self._emit_finally_body(stmt.finally_body)
        else:
            self._emit_finally_body(stmt.finally_body)
        popped_pending = self._zero_cost_finally_pending_exception_stack.pop()
        if popped_pending is not pending_exception:
            raise RuntimeError(
                "zero-cost finally pending exception stack was unbalanced"
            )
        if _block_is_open(self._current_block):
            self._emit_zero_cost_finally_outgoing_function_cleanup(
                parent_unwind_label,
                outgoing_cleanup_vars,
                cleanup_start=len(initial_cleanup_vars),
                dynamic_mark=try_finally_dynamic_mark,
            )
            if isinstance(pending_exception, MirCatchLandingSequence):
                self._current_block.terminator = MirRethrowTerminator(
                    caught_exception=pending_exception.caught_exception,
                    unwind_label=parent_unwind_label,
                )
            else:
                landing_result = landing_pad.result
                if landing_result is None:
                    raise RuntimeError("zero-cost finally landing pad missing result")
                self._current_block.terminator = MirResumeTerminator(
                    landing_pad=landing_result
                )
        self.activate_mir_block(after_block)

    def _emit_zero_cost_finally_outgoing_function_cleanup(
        self: ExceptionLoweringHost,
        parent_unwind_label: str | None,
        cleanup_vars: list[CleanupEntry],
        *,
        cleanup_start: int = 0,
        dynamic_mark: MirVar | None = None,
    ) -> None:
        start = cleanup_start if parent_unwind_label is not None else 0
        # finally body 之后仍在传播 pending 异常；此处的析构二次抛出必须终止。
        previous_cleanup_landing = self.set_zero_cost_cleanup_landing(True)
        try:
            if self._dynamic_cleanup_stack is not None:
                self._emit_dynamic_cleanup_drain(
                    mark=dynamic_mark if parent_unwind_label is not None else None,
                    active_unwind=True,
                )
            elif start < len(cleanup_vars):
                saved_cleanup_vars = self._cleanup_vars
                self.replace_cleanup_entries(cleanup_vars)
                try:
                    self._emit_cleanup_range(start, len(self._cleanup_vars))
                finally:
                    self.replace_cleanup_entries(saved_cleanup_vars)
            if parent_unwind_label is None:
                # 构造函数已初始化字段不属于 cleanup 列表，即使没有局部 owner 也要清理。
                self._emit_constructor_initialized_fields_cleanup()
        finally:
            _ = self.set_zero_cost_cleanup_landing(previous_cleanup_landing)
