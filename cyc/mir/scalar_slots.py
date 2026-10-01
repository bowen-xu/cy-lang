"""Small scalar slot helpers shared by MIR lowering mixins."""

from __future__ import annotations

from cyc.hir.nodes import HirPrimitiveType, PrimitiveKind
from cyc.mir.function_host import FunctionLoweringHost
from cyc.mir.ir import MirInstr, MirOperand, MirVar, Opcode

__all__: list[str] = ["ScalarSlotLoweringMixin"]


class ScalarSlotLoweringMixin:
    """Allocate, load, and store primitive scalar stack slots."""

    def _alloc_int64(self: FunctionLoweringHost, prefix: str) -> MirVar:
        slot = self._current_func.new_var(prefix)
        slot.type = HirPrimitiveType(kind=PrimitiveKind.INT64)
        self._current_block.instructions.append(
            MirInstr(opcode=Opcode.ALLOCA, dest=slot)
        )
        return slot

    def _alloc_bool(self: FunctionLoweringHost, prefix: str) -> MirVar:
        slot = self._current_func.new_var(prefix)
        slot.type = HirPrimitiveType(kind=PrimitiveKind.BOOL)
        self._current_block.instructions.append(
            MirInstr(opcode=Opcode.ALLOCA, dest=slot)
        )
        return slot

    def _alloc_str(self: FunctionLoweringHost, prefix: str) -> MirVar:
        slot = self._current_func.new_var(prefix)
        slot.type = HirPrimitiveType(kind=PrimitiveKind.STR)
        self._current_block.instructions.append(
            MirInstr(opcode=Opcode.ALLOCA, dest=slot)
        )
        return slot

    def _load_int64(self: FunctionLoweringHost, slot: MirVar, prefix: str) -> MirVar:
        value = self._current_func.new_var(prefix)
        value.type = HirPrimitiveType(kind=PrimitiveKind.INT64)
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.LOAD,
                dest=value,
                lhs=MirOperand(kind="var", value=slot),
            )
        )
        return value

    def _store_int64(
        self: FunctionLoweringHost, slot: MirVar, value: int, prefix: str
    ) -> None:
        const_var = self._current_func.new_var(prefix)
        const_var.type = HirPrimitiveType(kind=PrimitiveKind.INT64)
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.ADD,
                dest=const_var,
                lhs=MirOperand(kind="const", value=value),
                rhs=MirOperand(kind="const", value=0),
            )
        )
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.STORE,
                lhs=MirOperand(kind="var", value=const_var),
                rhs=MirOperand(kind="var", value=slot),
            )
        )

    def _store_var_int64(self: FunctionLoweringHost, slot: MirVar, value: MirVar) -> None:
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.STORE,
                lhs=MirOperand(kind="var", value=value),
                rhs=MirOperand(kind="var", value=slot),
            )
        )

    def _load_str(self: FunctionLoweringHost, slot: MirVar, prefix: str) -> MirVar:
        value = self._current_func.new_var(prefix)
        value.type = HirPrimitiveType(kind=PrimitiveKind.STR)
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.LOAD,
                dest=value,
                lhs=MirOperand(kind="var", value=slot),
            )
        )
        return value

    def _store_empty_str(
        self: FunctionLoweringHost, slot: MirVar, prefix: str
    ) -> None:
        empty = self._current_func.new_var(prefix)
        empty.type = HirPrimitiveType(kind=PrimitiveKind.STR)
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.CALL,
                dest=empty,
                lhs=MirOperand(kind="const", value="_str_literal"),
                rhs=MirOperand(kind="const", value=[b""]),
            )
        )
        self._store_var(slot, empty)

    def _store_var(self: FunctionLoweringHost, slot: MirVar, value: MirVar) -> None:
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.STORE,
                lhs=MirOperand(kind="var", value=value),
                rhs=MirOperand(kind="var", value=slot),
            )
        )

    def _store_bool(
        self: FunctionLoweringHost, slot: MirVar, value: int, prefix: str
    ) -> None:
        const_var = self._current_func.new_var(prefix)
        const_var.type = HirPrimitiveType(kind=PrimitiveKind.BOOL)
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.ADD,
                dest=const_var,
                lhs=MirOperand(kind="const", value=value),
                rhs=MirOperand(kind="const", value=0),
            )
        )
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.STORE,
                lhs=MirOperand(kind="var", value=const_var),
                rhs=MirOperand(kind="var", value=slot),
            )
        )
