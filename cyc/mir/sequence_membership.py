"""MIR lowering for sequence-protocol membership checks."""

from __future__ import annotations

from typing import TYPE_CHECKING, Protocol, override

from cyc.hir.nodes import (
    HirBinOp,
    HirFunction,
    HirPrimitiveType,
    HirType,
    PrimitiveKind,
)
from cyc.mir.function_host import FunctionLoweringHost
from cyc.mir.ir import MirBasicBlock, MirInstr, MirOperand, MirVar, Opcode

__all__: list[str] = ["SequenceMembershipLoweringMixin"]

if TYPE_CHECKING:

    class _SequenceMembershipHost(FunctionLoweringHost, Protocol):
        """声明 sequence protocol membership 的循环与访问能力。"""

        @override
        def _zero_value(self, function: object, value_type: HirType | None) -> MirVar: ...
        def _emit_sequence_protocol_len(
            self, _obj: MirVar, _method: HirFunction
        ) -> MirVar: ...
        def _load_int64(self, _slot: MirVar, _prefix: str) -> MirVar: ...
        def _sequence_protocol_item_type(
            self, _method: HirFunction
        ) -> HirType: ...
        def _emit_sequence_protocol_getitem(
            self,
            _obj: MirVar,
            _index: MirVar,
            _method: HirFunction,
            _item_type: HirType | None,
        ) -> MirVar: ...
        def _increment_int64_slot(self, _slot: MirVar, _prefix: str) -> None: ...


class SequenceMembershipLoweringMixin:
    """Lower ``value in obj`` for ``__len__``/``__getitem__`` sequence objects."""

    if TYPE_CHECKING:
        @property
        def _current_block(self) -> MirBasicBlock: ...
        @_current_block.setter
        def _current_block(self, value: MirBasicBlock) -> None: ...

    def _lower_sequence_protocol_membership(
        self: _SequenceMembershipHost, expr: HirBinOp
    ) -> MirVar:
        len_method = expr.membership_dispatch.sequence_len_function
        getitem_method = expr.membership_dispatch.sequence_getitem_function
        if not isinstance(len_method, HirFunction) or not isinstance(
            getitem_method,
            HirFunction,
        ):
            raise TypeError("sequence protocol membership is missing resolved methods")

        mf = self._current_func
        int64_type = HirPrimitiveType(kind=PrimitiveKind.INT64)
        bool_type = HirPrimitiveType(kind=PrimitiveKind.BOOL)

        result_slot = mf.new_var("seq_contains_addr")
        result_slot.type = bool_type
        self._current_block.instructions.append(
            MirInstr(opcode=Opcode.ALLOCA, dest=result_slot)
        )
        zero_bool = self._zero_value(mf, bool_type)
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.STORE,
                lhs=MirOperand(kind="var", value=zero_bool),
                rhs=MirOperand(kind="var", value=result_slot),
            )
        )

        receiver_expr = expr.membership_dispatch.cref_receiver or expr.right
        obj_var, _ = self._lower_expr(receiver_expr)
        needle_var, _ = self._lower_expr(expr.left)
        len_var = self._emit_sequence_protocol_len(obj_var, len_method)

        idx_slot = mf.new_var("seq_contains_idx_addr")
        idx_slot.type = int64_type
        self._current_block.instructions.append(
            MirInstr(opcode=Opcode.ALLOCA, dest=idx_slot)
        )
        zero = self._zero_value(mf, int64_type)
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.STORE,
                lhs=MirOperand(kind="var", value=zero),
                rhs=MirOperand(kind="var", value=idx_slot),
            )
        )

        cond_block = mf.new_block("seq_contains_cond")
        body_block = mf.new_block("seq_contains_body")
        step_block = mf.new_block("seq_contains_step")
        match_block = mf.new_block("seq_contains_match")
        done_block = mf.new_block("seq_contains_done")

        self._current_block.terminator = MirInstr(
            opcode=Opcode.BR, lhs=MirOperand(kind="const", value=cond_block.label)
        )

        self._current_block = cond_block
        idx_val = self._load_int64(idx_slot, "seq_contains_idx")
        has_next = mf.new_var("seq_contains_has_next")
        has_next.type = bool_type
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.CMP_LT,
                dest=has_next,
                lhs=MirOperand(kind="var", value=idx_val),
                rhs=MirOperand(kind="var", value=len_var),
            )
        )
        self._current_block.terminator = MirInstr(
            opcode=Opcode.BR_COND,
            lhs=MirOperand(kind="var", value=has_next),
            rhs=MirOperand(kind="const", value=(body_block.label, done_block.label)),
        )

        self._current_block = body_block
        item_type = self._sequence_protocol_item_type(getitem_method)
        item_var = self._emit_sequence_protocol_getitem(
            obj_var, idx_val, getitem_method, item_type
        )
        matches = mf.new_var("seq_contains_match")
        matches.type = bool_type
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.CMP_EQ,
                dest=matches,
                lhs=MirOperand(kind="var", value=item_var),
                rhs=MirOperand(kind="var", value=needle_var),
            )
        )
        self._current_block.terminator = MirInstr(
            opcode=Opcode.BR_COND,
            lhs=MirOperand(kind="var", value=matches),
            rhs=MirOperand(kind="const", value=(match_block.label, step_block.label)),
        )

        self._current_block = match_block
        one_bool = mf.new_var("seq_contains_true")
        one_bool.type = bool_type
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.ADD,
                dest=one_bool,
                lhs=MirOperand(kind="const", value=1, type=bool_type),
                rhs=MirOperand(kind="const", value=0, type=bool_type),
            )
        )
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.STORE,
                lhs=MirOperand(kind="var", value=one_bool),
                rhs=MirOperand(kind="var", value=result_slot),
            )
        )
        self._current_block.terminator = MirInstr(
            opcode=Opcode.BR, lhs=MirOperand(kind="const", value=done_block.label)
        )

        self._current_block = step_block
        self._increment_int64_slot(idx_slot, "seq_contains_idx")
        self._current_block.terminator = MirInstr(
            opcode=Opcode.BR, lhs=MirOperand(kind="const", value=cond_block.label)
        )

        self._current_block = done_block
        result = mf.new_var("seq_contains")
        result.type = expr.resolved_type
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.LOAD,
                dest=result,
                lhs=MirOperand(kind="var", value=result_slot),
            )
        )
        return result
