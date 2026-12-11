"""MIR lowering for range-based for-loops."""

from __future__ import annotations

from typing import TYPE_CHECKING, Protocol, override

from cyc.hir.nodes import (
    HirCall,
    HirExpression,
    HirFor,
    HirPrimitiveType,
    HirType,
    PrimitiveKind,
)
from cyc.mir.cleanup_contract import CleanupLoopInfo
from cyc.mir.control_flow_static_conditions import is_zero_constant
from cyc.mir.ir import MirBasicBlock, MirFunction, MirInstr, MirOperand, MirVar, Opcode

if TYPE_CHECKING:
    from cyc.mir.lower_host import LoweringHost

__all__: list[str] = ["RangeLoopLoweringMixin"]


if TYPE_CHECKING:

    class _RangeLoopHost(LoweringHost, Protocol):
        """Declare host capabilities consumed by range loop fragments."""

        _current_func: MirFunction
        @property
        @override
        def _current_block(self) -> MirBasicBlock: ...
        @_current_block.setter
        def _current_block(self, value: MirBasicBlock) -> None: ...
        _loop_stack: list[CleanupLoopInfo]

        def _make_const_0(self, function: MirFunction) -> MirVar: ...
        def _make_const_1(self, function: MirFunction) -> MirVar: ...
        @override
        def _lower_expr(self, expression: HirExpression) -> tuple[MirVar, HirType | None]: ...
        def _bind_loop_target(
            self, name: str, target_type: HirType
        ) -> tuple[MirVar | None, MirVar]: ...
        def _loop_info(self, merge_label: str, continue_label: str) -> CleanupLoopInfo: ...
        def _emit_range_condition(
            self,
            current: MirVar,
            end: MirVar,
            step: MirVar,
            step_expr: HirExpression | None,
        ) -> MirVar: ...
        def _restore_loop_target(self, name: str, old_binding: MirVar | None) -> None: ...
        @override
        def _enter_scope(self) -> None: ...
        @override
        def _leave_scope(self) -> None: ...
        @override
        def _lower_stmt(self, statement: object) -> None: ...

else:

    class _RangeLoopHost:
        """Empty runtime base class; replaced by the loop contract during static checking."""


class RangeLoopLoweringMixin:
    """Lower `for x in range(...)` loops."""

    if TYPE_CHECKING:
        @property
        def _current_block(self) -> MirBasicBlock: ...
        @_current_block.setter
        def _current_block(self, value: MirBasicBlock) -> None: ...  # pyright: ignore[reportUnusedParameter]  # Match property setter contract parameter name

    def _lower_for_range(self: _RangeLoopHost, stmt: HirFor) -> None:
        """Optimized range-based for loop."""
        mf = self._current_func  # pyright: ignore[reportPrivateUsage]  # Narrow range-loop host contract
        if not isinstance(stmt.iterable, HirCall):
            raise TypeError("range loop requires a call source")
        args = stmt.iterable.args
        # range(stop) or range(start, stop) or range(start, stop, step)
        if len(args) == 1:
            start_const = self._make_const_0(mf)  # pyright: ignore[reportPrivateUsage]  # Narrow range-loop host contract
            end_expr = args[0]
            end_val, _ = self._lower_expr(end_expr)  # pyright: ignore[reportPrivateUsage]  # Narrow range-loop host contract
            start_val = start_const
            step_val = self._make_const_1(mf)  # pyright: ignore[reportPrivateUsage]  # Narrow range-loop host contract
        elif len(args) >= 2:
            start_expr = args[0]
            end_expr = args[1]
            start_val, _ = self._lower_expr(start_expr)  # pyright: ignore[reportPrivateUsage]  # Narrow range-loop host contract
            end_val, _ = self._lower_expr(end_expr)  # pyright: ignore[reportPrivateUsage]  # Narrow range-loop host contract
            if len(args) >= 3:
                step_val, _ = self._lower_expr(args[2])  # pyright: ignore[reportPrivateUsage]  # Narrow range-loop host contract
                if is_zero_constant(args[2]):
                    raise ValueError("range() step must not be zero")
            else:
                step_val = self._make_const_1(mf)  # pyright: ignore[reportPrivateUsage]  # Narrow range-loop host contract
        else:
            return

        loop_var = stmt.target
        int64_type = HirPrimitiveType(kind=PrimitiveKind.INT64)
        old_binding, alloc = self._bind_loop_target(  # pyright: ignore[reportPrivateUsage]  # Narrow range-loop host contract
            loop_var, int64_type
        )
        # Separate internal counter slot from user target slot: zero iterations preserve outer variable, normal exit keeps last value.
        counter_alloc = mf.new_var("range_counter_addr")
        counter_alloc.type = int64_type
        entry = mf.entry_block or self._current_block  # pyright: ignore[reportPrivateUsage]  # Narrow range-loop host contract
        insert_at = 0
        while insert_at < len(entry.instructions):
            instruction = entry.instructions[insert_at]
            if not isinstance(instruction, MirInstr) or instruction.opcode != Opcode.ALLOCA:
                break
            insert_at += 1
        entry.instructions.insert(
            insert_at, MirInstr(opcode=Opcode.ALLOCA, dest=counter_alloc)
        )
        self._current_block.instructions.append(  # pyright: ignore[reportPrivateUsage]  # Narrow range-loop host contract
            MirInstr(
                opcode=Opcode.STORE,
                lhs=MirOperand(kind="var", value=start_val),
                rhs=MirOperand(kind="var", value=counter_alloc),
            )
        )

        cond_block = mf.new_block("for_cond")
        body_block = mf.new_block("for_body")
        step_block = mf.new_block("for_step")
        merge_block = mf.new_block("for_merge")
        self._loop_stack.append(  # pyright: ignore[reportPrivateUsage]  # Narrow range-loop host contract
            self._loop_info(merge_block.label, step_block.label)  # pyright: ignore[reportPrivateUsage]  # Narrow range-loop host contract
        )

        self._current_block.terminator = MirInstr(  # pyright: ignore[reportPrivateUsage]  # Narrow range-loop host contract
            opcode=Opcode.BR, lhs=MirOperand(kind="const", value=cond_block.label)
        )

        self._current_block = cond_block  # pyright: ignore[reportPrivateUsage]  # Narrow range-loop host contract
        load_v = mf.new_var("load")
        load_v.type = int64_type
        self._current_block.instructions.append(  # pyright: ignore[reportPrivateUsage]  # Narrow range-loop host contract
            MirInstr(
                opcode=Opcode.LOAD,
                dest=load_v,
                lhs=MirOperand(kind="var", value=counter_alloc),
            )
        )
        cond_i1 = self._emit_range_condition(  # pyright: ignore[reportPrivateUsage]  # Narrow range-loop host contract
            load_v, end_val, step_val, args[2] if len(args) >= 3 else None
        )
        self._current_block.terminator = MirInstr(  # pyright: ignore[reportPrivateUsage]  # Narrow range-loop host contract
            opcode=Opcode.BR_COND,
            lhs=MirOperand(kind="var", value=cond_i1),
            rhs=MirOperand(kind="const", value=(body_block.label, merge_block.label)),
        )

        self._current_block = body_block  # pyright: ignore[reportPrivateUsage]  # Narrow range-loop host contract
        self._current_block.instructions.append(  # pyright: ignore[reportPrivateUsage]  # Narrow range-loop host contract
            MirInstr(
                opcode=Opcode.STORE,
                lhs=MirOperand(kind="var", value=load_v),
                rhs=MirOperand(kind="var", value=alloc),
            )
        )
        self._enter_scope()  # pyright: ignore[reportPrivateUsage]  # Narrow range-loop host contract
        for s in stmt.body:
            self._lower_stmt(s)  # pyright: ignore[reportPrivateUsage]  # Narrow range-loop host contract
        self._leave_scope()  # pyright: ignore[reportPrivateUsage]  # Narrow range-loop host contract

        if self._current_block.terminator is None:  # pyright: ignore[reportPrivateUsage]  # Narrow range-loop host contract
            self._current_block.terminator = MirInstr(  # pyright: ignore[reportPrivateUsage]  # Narrow range-loop host contract
                opcode=Opcode.BR, lhs=MirOperand(kind="const", value=step_block.label)
            )

        self._current_block = step_block  # pyright: ignore[reportPrivateUsage]  # Narrow range-loop host contract
        load2 = mf.new_var("load")
        load2.type = int64_type
        self._current_block.instructions.append(  # pyright: ignore[reportPrivateUsage]  # Narrow range-loop host contract
            MirInstr(
                opcode=Opcode.LOAD,
                dest=load2,
                lhs=MirOperand(kind="var", value=counter_alloc),
            )
        )
        inc_v = mf.new_var("inc")
        inc_v.type = int64_type
        self._current_block.instructions.append(  # pyright: ignore[reportPrivateUsage]  # Narrow range-loop host contract
            MirInstr(
                opcode=Opcode.ADD,
                dest=inc_v,
                lhs=MirOperand(kind="var", value=load2),
                rhs=MirOperand(kind="var", value=step_val),
            )
        )
        self._current_block.instructions.append(  # pyright: ignore[reportPrivateUsage]  # Narrow range-loop host contract
            MirInstr(
                opcode=Opcode.STORE,
                lhs=MirOperand(kind="var", value=inc_v),
                rhs=MirOperand(kind="var", value=counter_alloc),
            )
        )
        self._current_block.terminator = MirInstr(  # pyright: ignore[reportPrivateUsage]  # Narrow range-loop host contract
            opcode=Opcode.BR, lhs=MirOperand(kind="const", value=cond_block.label)
        )

        self._current_block = merge_block  # pyright: ignore[reportPrivateUsage]  # Narrow range-loop host contract
        _ = self._loop_stack.pop()  # pyright: ignore[reportPrivateUsage]  # Narrow range-loop host contract
        self._restore_loop_target(  # pyright: ignore[reportPrivateUsage]  # Narrow range-loop host contract
            loop_var, old_binding
        )
