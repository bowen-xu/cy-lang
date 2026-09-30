"""MIR lowering for range-based for-loops."""

from __future__ import annotations

from cyc.hir.nodes import HirFor, HirPrimitiveType, PrimitiveKind
from cyc.mir.control_flow_static_conditions import is_zero_constant
from cyc.mir.ir import MirInstr, MirOperand, Opcode

__all__: list[str] = ["RangeLoopLoweringMixin"]


class RangeLoopLoweringMixin:
    """Lower `for x in range(...)` loops."""

    def _lower_for_range(self, stmt: HirFor) -> None:
        """Optimized range-based for loop."""
        mf = self._current_func
        args = stmt.iterable.args
        # range(stop) or range(start, stop) or range(start, stop, step)
        if len(args) == 1:
            start_const = self._make_const_0(mf)
            end_expr = args[0]
            end_val, _ = self._lower_expr(end_expr)
            start_val = start_const
            step_val = self._make_const_1(mf)
        elif len(args) >= 2:
            start_expr = args[0]
            end_expr = args[1]
            start_val, _ = self._lower_expr(start_expr)
            end_val, _ = self._lower_expr(end_expr)
            if len(args) >= 3:
                step_val, _ = self._lower_expr(args[2])
                if is_zero_constant(args[2]):
                    raise ValueError("range() step must not be zero")
            else:
                step_val = self._make_const_1(mf)
        else:
            return

        loop_var = stmt.target
        int64_type = HirPrimitiveType(kind=PrimitiveKind.INT64)
        old_binding, alloc = self._bind_loop_target(loop_var, int64_type)

        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.STORE,
                lhs=MirOperand(kind="var", value=start_val),
                rhs=MirOperand(kind="var", value=alloc),
            )
        )

        cond_block = mf.new_block("for_cond")
        body_block = mf.new_block("for_body")
        step_block = mf.new_block("for_step")
        merge_block = mf.new_block("for_merge")
        self._loop_stack.append(self._loop_info(merge_block.label, step_block.label))

        self._current_block.terminator = MirInstr(
            opcode=Opcode.BR, lhs=MirOperand(kind="const", value=cond_block.label)
        )

        self._current_block = cond_block
        load_v = mf.new_var("load")
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.LOAD, dest=load_v, lhs=MirOperand(kind="var", value=alloc)
            )
        )
        cond_i1 = self._emit_range_condition(
            load_v, end_val, step_val, args[2] if len(args) >= 3 else None
        )
        self._current_block.terminator = MirInstr(
            opcode=Opcode.BR_COND,
            lhs=MirOperand(kind="var", value=cond_i1),
            rhs=MirOperand(kind="const", value=(body_block.label, merge_block.label)),
        )

        self._current_block = body_block
        self._enter_scope()
        for s in stmt.body:
            self._lower_stmt(s)
        self._leave_scope()

        if self._current_block.terminator is None:
            self._current_block.terminator = MirInstr(
                opcode=Opcode.BR, lhs=MirOperand(kind="const", value=step_block.label)
            )

        self._current_block = step_block
        load2 = mf.new_var("load")
        load2.type = int64_type
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.LOAD, dest=load2, lhs=MirOperand(kind="var", value=alloc)
            )
        )
        inc_v = mf.new_var("inc")
        inc_v.type = int64_type
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.ADD,
                dest=inc_v,
                lhs=MirOperand(kind="var", value=load2),
                rhs=MirOperand(kind="var", value=step_val),
            )
        )
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.STORE,
                lhs=MirOperand(kind="var", value=inc_v),
                rhs=MirOperand(kind="var", value=alloc),
            )
        )
        self._current_block.terminator = MirInstr(
            opcode=Opcode.BR, lhs=MirOperand(kind="const", value=cond_block.label)
        )

        self._current_block = merge_block
        self._loop_stack.pop()
        self._restore_loop_target(loop_var, old_binding)
