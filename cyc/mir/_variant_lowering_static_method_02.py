"""Variant lowering 的 static_method 职责分片 2。"""

from __future__ import annotations

__all__: list[str] = []

from cyc.mir.variants import (
    HirPrimitiveType,
    MirInstr,
    MirOperand,
    MirVar,
    Opcode,
    PrimitiveKind,
)

class _VariantLoweringStaticMethod02:
    """封装 static_method 相关的 MIR tag dispatch。"""

    def _emit_type_object_static_dispatch(self, type_object_value: MirVar, cases, case_blocks, trap_block, table_symbol: str | None = None) -> None:
        if table_symbol is not None:
            self._current_block.instructions.append(MirInstr(
                opcode=Opcode.TYPE_OBJECT_TABLE_DISPATCH,
                lhs=MirOperand(kind="var", value=type_object_value),
                rhs=MirOperand(kind="const", value={
                    "table_symbol": table_symbol,
                    "entry_kind": "static",
                    "case_labels": [case_block.label for case_block in case_blocks],
                    "trap_label": trap_block.label,
                }),
            ))
            return
        for idx, ((actual_type, _), case_block) in enumerate(zip(cases, case_blocks)):
            next_block = self._current_func.new_block(f"type_object_static_check{idx + 1}") if idx + 1 < len(cases) else trap_block
            is_match = self._current_func.new_var("type_object_static_is_type")
            is_match.type = HirPrimitiveType(kind=PrimitiveKind.BOOL)
            self._current_block.instructions.append(MirInstr(
                opcode=Opcode.CMP_EQ,
                dest=is_match,
                lhs=MirOperand(kind="var", value=type_object_value),
                rhs=MirOperand(kind="const", value=self._runtime_type_id(actual_type)),
            ))
            self._current_block.terminator = MirInstr(
                opcode=Opcode.BR_COND,
                lhs=MirOperand(kind="var", value=is_match),
                rhs=MirOperand(kind="const", value=(case_block.label, next_block.label)),
            )
            if idx + 1 < len(cases):
                self._current_block = next_block
