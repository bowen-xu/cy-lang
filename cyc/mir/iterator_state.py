"""Shared MIR helpers for stateful iterator lowering."""

from __future__ import annotations

from typing import Protocol

from cyc.hir.nodes import HirPrimitiveType, PrimitiveKind
from cyc.mir.ir import MirBasicBlock, MirFunction, MirInstr, MirOperand, MirVar, Opcode

__all__: list[str] = ["IteratorStateLoweringMixin"]


class _IteratorStateHost(Protocol):
    """Declare minimal host capabilities required for iterator cursor updates."""

    _current_func: MirFunction
    @property
    def _current_block(self) -> MirBasicBlock: ...
    @_current_block.setter
    def _current_block(self, value: MirBasicBlock) -> None: ...

    def _load_int64(self, slot: MirVar, prefix: str) -> MirVar: ...


class IteratorStateLoweringMixin:
    """Small operations over iterator cursor slots."""

    def _increment_int64_slot(
        self: _IteratorStateHost, addr: MirVar, name: str
    ) -> None:
        int64_type = HirPrimitiveType(kind=PrimitiveKind.INT64)
        # Cross-responsibility host contract.
        current = self._load_int64(  # pyright: ignore[reportPrivateUsage]
            addr, name
        )
        # Cross-responsibility host contract.
        one = self._current_func.new_var("one")  # pyright: ignore[reportPrivateUsage]
        one.type = int64_type
        # Cross-responsibility host contract.
        self._current_block.instructions.append(  # pyright: ignore[reportPrivateUsage]
            MirInstr(
                opcode=Opcode.ADD,
                dest=one,
                lhs=MirOperand(kind="const", value=1, type=int64_type),
                rhs=MirOperand(kind="const", value=0, type=int64_type),
            )
        )
        # Cross-responsibility host contract.
        next_value = self._current_func.new_var(  # pyright: ignore[reportPrivateUsage]
            f"{name}_next"
        )
        next_value.type = int64_type
        # Cross-responsibility host contract.
        self._current_block.instructions.append(  # pyright: ignore[reportPrivateUsage]
            MirInstr(
                opcode=Opcode.ADD,
                dest=next_value,
                lhs=MirOperand(kind="var", value=current),
                rhs=MirOperand(kind="var", value=one),
            )
        )
        # Cross-responsibility host contract.
        self._current_block.instructions.append(  # pyright: ignore[reportPrivateUsage]
            MirInstr(
                opcode=Opcode.STORE,
                lhs=MirOperand(kind="var", value=next_value),
                rhs=MirOperand(kind="var", value=addr),
            )
        )
