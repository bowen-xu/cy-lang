"""MIR lowering for sequence-protocol membership checks."""

from __future__ import annotations

from typing import TYPE_CHECKING, Protocol, cast, override

from cyc.hir.nodes import (
    HirBinOp,
    HirFunction,
    HirPrimitiveType,
    HirType,
    PrimitiveKind,
)
from cyc.mir.function_host import FunctionLoweringHost
from cyc.mir.ir import MirBasicBlock, MirInstr, MirOperand, MirVar, Opcode
from cyc.mir.sequence_membership_host import SequenceMembershipLoweringHost

__all__: list[str] = [
    "SequenceMembershipLoweringHost",
    "SequenceMembershipLoweringMixin",
    "lower_sequence_protocol_membership",
]


if TYPE_CHECKING:

    class _SequenceMembershipContract(FunctionLoweringHost, Protocol):
        """Declare loop and access capabilities for sequence protocol membership."""

        @property
        @override
        def _current_block(self) -> MirBasicBlock: ...

        @_current_block.setter
        @override
        def _current_block(self, value: MirBasicBlock) -> None: ...

        def _set_sequence_membership_block(self, value: MirBasicBlock) -> None: ...

        @override
        def _zero_value(self, function: object, value_type: HirType | None) -> MirVar: ...

        def _emit_sequence_protocol_len(
            self, _obj: MirVar, _method: HirFunction
        ) -> MirVar: ...
        @override
        def _emit_sequence_protocol_method_call(
            self,
            obj_var: MirVar,
            method: HirFunction,
            args: list[MirVar],
            result: MirVar,
        ) -> None: ...

        def _load_int64(self, _slot: MirVar, _prefix: str) -> MirVar: ...
        def _sequence_protocol_item_type(self, _method: HirFunction) -> HirType: ...
        def _emit_sequence_protocol_getitem(
            self,
            _obj: MirVar,
            _index: MirVar,
            _method: HirFunction,
            _item_type: HirType | None,
        ) -> MirVar: ...
        def _increment_int64_slot(self, _slot: MirVar, _prefix: str) -> None: ...

else:
    _SequenceMembershipContract = SequenceMembershipLoweringHost


def lower_sequence_protocol_membership(
    host: object, expr: HirBinOp
) -> MirVar:
    """Lower ``value in obj`` for ``__len__``/``__getitem__`` sequence objects."""

    host = cast(_SequenceMembershipContract, host)
    contains_method = expr.membership_dispatch.contains_function
    if isinstance(contains_method, HirFunction):
        mf = host._current_func
        bool_type = HirPrimitiveType(kind=PrimitiveKind.BOOL)
        receiver_expr = expr.membership_dispatch.cref_receiver or expr.right
        arg_expr = expr.membership_dispatch.contains_argument or expr.left
        obj_var, _ = host._lower_expr(receiver_expr)
        needle_var, _ = host._lower_expr(arg_expr)
        result = mf.new_var("class_contains")
        result.type = expr.resolved_type or bool_type
        emit_method = (
            host._emit_sequence_protocol_method_call  # pyright: ignore[reportPrivateUsage]  # Cross-concern access
        )
        emit_method(obj_var, contains_method, [needle_var], result)
        return result

    len_method = expr.membership_dispatch.sequence_len_function
    getitem_method = expr.membership_dispatch.sequence_getitem_function
    if not isinstance(len_method, HirFunction) or not isinstance(
        getitem_method,
        HirFunction,
    ):
        raise TypeError("sequence protocol membership is missing resolved methods")

    mf = host._current_func
    int64_type = HirPrimitiveType(kind=PrimitiveKind.INT64)
    bool_type = HirPrimitiveType(kind=PrimitiveKind.BOOL)

    result_slot = mf.new_var("seq_contains_addr")
    result_slot.type = bool_type
    host._current_block.instructions.append(  # pyright: ignore[reportPrivateUsage]  # cross-responsibility access
        MirInstr(opcode=Opcode.ALLOCA, dest=result_slot)
    )
    zero_bool = host._zero_value(mf, bool_type)  # pyright: ignore[reportPrivateUsage]  # cross-responsibility access
    host._current_block.instructions.append(  # pyright: ignore[reportPrivateUsage]  # cross-responsibility access
        MirInstr(
            opcode=Opcode.STORE,
            lhs=MirOperand(kind="var", value=zero_bool),
            rhs=MirOperand(kind="var", value=result_slot),
        )
    )

    receiver_expr = expr.membership_dispatch.cref_receiver or expr.right
    obj_var, _ = host._lower_expr(receiver_expr)
    needle_var, _ = host._lower_expr(expr.left)
    emit_sequence_protocol_len = (
        host._emit_sequence_protocol_len  # pyright: ignore[reportPrivateUsage]  # cross-responsibility access
    )
    len_var = emit_sequence_protocol_len(obj_var, len_method)

    idx_slot = mf.new_var("seq_contains_idx_addr")
    idx_slot.type = int64_type
    host._current_block.instructions.append(  # pyright: ignore[reportPrivateUsage]  # cross-responsibility access
        MirInstr(opcode=Opcode.ALLOCA, dest=idx_slot)
    )
    zero = host._zero_value(mf, int64_type)  # pyright: ignore[reportPrivateUsage]  # cross-responsibility access
    host._current_block.instructions.append(  # pyright: ignore[reportPrivateUsage]  # cross-responsibility access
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

    host._current_block.terminator = MirInstr(  # pyright: ignore[reportPrivateUsage]  # Cross-concern access
        opcode=Opcode.BR, lhs=MirOperand(kind="const", value=cond_block.label)
    )

    set_membership_block = (
        host._set_sequence_membership_block  # pyright: ignore[reportPrivateUsage]  # Cross-concern access
    )
    set_membership_block(cond_block)
    load_int64 = host._load_int64  # pyright: ignore[reportPrivateUsage]  # Cross-concern access
    idx_val = load_int64(idx_slot, "seq_contains_idx")
    has_next = mf.new_var("seq_contains_has_next")
    has_next.type = bool_type
    host._current_block.instructions.append(  # pyright: ignore[reportPrivateUsage]  # Cross-concern access
        MirInstr(
            opcode=Opcode.CMP_LT,
            dest=has_next,
            lhs=MirOperand(kind="var", value=idx_val),
            rhs=MirOperand(kind="var", value=len_var),
        )
    )
    host._current_block.terminator = MirInstr(  # pyright: ignore[reportPrivateUsage]  # Cross-concern access
        opcode=Opcode.BR_COND,
        lhs=MirOperand(kind="var", value=has_next),
        rhs=MirOperand(kind="const", value=(body_block.label, done_block.label)),
    )

    set_membership_block(body_block)
    item_type = host._sequence_protocol_item_type(  # pyright: ignore[reportPrivateUsage]  # Cross-concern access
        getitem_method
    )
    emit_sequence_protocol_getitem = (
        host._emit_sequence_protocol_getitem  # pyright: ignore[reportPrivateUsage]  # Cross-concern access
    )
    item_var = emit_sequence_protocol_getitem(
        obj_var, idx_val, getitem_method, item_type
    )
    matches = mf.new_var("seq_contains_match")
    matches.type = bool_type
    host._current_block.instructions.append(  # pyright: ignore[reportPrivateUsage]  # Cross-concern access
        MirInstr(
            opcode=Opcode.CMP_EQ,
            dest=matches,
            lhs=MirOperand(kind="var", value=item_var),
            rhs=MirOperand(kind="var", value=needle_var),
        )
    )
    host._current_block.terminator = MirInstr(  # pyright: ignore[reportPrivateUsage]  # Cross-concern access
        opcode=Opcode.BR_COND,
        lhs=MirOperand(kind="var", value=matches),
        rhs=MirOperand(kind="const", value=(match_block.label, step_block.label)),
    )

    set_membership_block(match_block)
    one_bool = mf.new_var("seq_contains_true")
    one_bool.type = bool_type
    host._current_block.instructions.append(  # pyright: ignore[reportPrivateUsage]  # Cross-concern access
        MirInstr(
            opcode=Opcode.ADD,
            dest=one_bool,
            lhs=MirOperand(kind="const", value=1, type=bool_type),
            rhs=MirOperand(kind="const", value=0, type=bool_type),
        )
    )
    host._current_block.instructions.append(  # pyright: ignore[reportPrivateUsage]  # Cross-concern access
        MirInstr(
            opcode=Opcode.STORE,
            lhs=MirOperand(kind="var", value=one_bool),
            rhs=MirOperand(kind="var", value=result_slot),
        )
    )
    host._current_block.terminator = MirInstr(  # pyright: ignore[reportPrivateUsage]  # Cross-concern access
        opcode=Opcode.BR, lhs=MirOperand(kind="const", value=done_block.label)
    )

    set_membership_block(step_block)
    increment_int64_slot = (
        host._increment_int64_slot  # pyright: ignore[reportPrivateUsage]  # Cross-concern access
    )
    increment_int64_slot(idx_slot, "seq_contains_idx")
    host._current_block.terminator = MirInstr(  # pyright: ignore[reportPrivateUsage]  # Cross-concern access
        opcode=Opcode.BR, lhs=MirOperand(kind="const", value=cond_block.label)
    )

    set_membership_block(done_block)
    result = mf.new_var("seq_contains")
    result.type = expr.resolved_type
    host._current_block.instructions.append(  # pyright: ignore[reportPrivateUsage]  # Cross-concern access
        MirInstr(
            opcode=Opcode.LOAD,
            dest=result,
            lhs=MirOperand(kind="var", value=result_slot),
        )
    )
    return result


class SequenceMembershipLoweringMixin:
    """Compatibility mixin delegating to explicit sequence membership lowering."""

    def _lower_sequence_protocol_membership(
        self: _SequenceMembershipContract, expr: HirBinOp
    ) -> MirVar:
        return lower_sequence_protocol_membership(self, expr)
