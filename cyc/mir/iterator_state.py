"""Shared MIR helpers for stateful iterator lowering."""

from __future__ import annotations

from cyc.hir.nodes import HirPrimitiveType, PrimitiveKind
from cyc.mir.ir import MirInstr, MirOperand, MirVar, Opcode

__all__: list[str] = ["IteratorStateLoweringMixin"]


class IteratorStateLoweringMixin:
    """Small operations over iterator cursor slots."""

    def _increment_int64_slot(self, addr: MirVar, name: str) -> None:
        int64_type = HirPrimitiveType(kind=PrimitiveKind.INT64)
        current = self._load_int64(addr, name)
        one = self._current_func.new_var("one")
        one.type = int64_type
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.ADD,
                dest=one,
                lhs=MirOperand(kind="const", value=1, type=int64_type),
                rhs=MirOperand(kind="const", value=0, type=int64_type),
            )
        )
        next_value = self._current_func.new_var(f"{name}_next")
        next_value.type = int64_type
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.ADD,
                dest=next_value,
                lhs=MirOperand(kind="var", value=current),
                rhs=MirOperand(kind="var", value=one),
            )
        )
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.STORE,
                lhs=MirOperand(kind="var", value=next_value),
                rhs=MirOperand(kind="var", value=addr),
            )
        )
