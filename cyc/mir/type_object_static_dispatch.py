"""Runtime type-object static method tag dispatch."""

from __future__ import annotations

from collections.abc import Sequence
from typing import TYPE_CHECKING

__all__: list[str] = ["TypeObjectStaticDispatchLoweringMixin"]

from cyc.hir.nodes import HirPrimitiveType, PrimitiveKind
from cyc.mir.ir import MirBasicBlock, MirInstr, MirOperand, MirVar, Opcode
from cyc.mir.variant_contract import TypeObjectDispatchPayload, TypeObjectStaticCase
from cyc.mir.variant_host import VariantLoweringHost


class TypeObjectStaticDispatchLoweringMixin:
    """Encapsulates MIR tag dispatch for static_method."""

    if TYPE_CHECKING:

        @property
        def _current_block(self) -> MirBasicBlock: ...
        @_current_block.setter
        def _current_block(self, _value: MirBasicBlock) -> None: ...

    def _emit_type_object_static_dispatch(
        self: VariantLoweringHost,
        type_object_value: MirVar,
        cases: Sequence[TypeObjectStaticCase],
        case_blocks: Sequence[MirBasicBlock],
        trap_block: MirBasicBlock,
        table_symbol: str | None = None,
    ) -> None:
        if table_symbol is not None:
            self._current_block.instructions.append(
                MirInstr(
                    opcode=Opcode.TYPE_OBJECT_TABLE_DISPATCH,
                    lhs=MirOperand(kind="var", value=type_object_value),
                    rhs=MirOperand(
                        kind="const",
                        value=TypeObjectDispatchPayload(
                            table_symbol=table_symbol,
                            entry_kind="static",
                            case_labels=[
                                case_block.label for case_block in case_blocks
                            ],
                            trap_label=trap_block.label,
                        ),
                    ),
                )
            )
            return
        for idx, ((actual_type, _), case_block) in enumerate(zip(cases, case_blocks)):
            next_block = (
                self._current_func.new_block(f"type_object_static_check{idx + 1}")
                if idx + 1 < len(cases)
                else trap_block
            )
            is_match = self._current_func.new_var("type_object_static_is_type")
            is_match.type = HirPrimitiveType(kind=PrimitiveKind.BOOL)
            self._current_block.instructions.append(
                MirInstr(
                    opcode=Opcode.CMP_EQ,
                    dest=is_match,
                    lhs=MirOperand(kind="var", value=type_object_value),
                    rhs=MirOperand(
                        kind="const", value=self._runtime_type_id(actual_type)
                    ),
                )
            )
            self._current_block.terminator = MirInstr(
                opcode=Opcode.BR_COND,
                lhs=MirOperand(kind="var", value=is_match),
                rhs=MirOperand(
                    kind="const", value=(case_block.label, next_block.label)
                ),
            )
            if idx + 1 < len(cases):
                self._current_block = next_block
