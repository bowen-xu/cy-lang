"""MIR lowering for membership over tuple values."""

from __future__ import annotations

from typing import TYPE_CHECKING, Protocol

from cyc.hir.nodes import (
    HirExpression,
    HirPrimitiveType,
    HirTupleType,
    HirType,
    PrimitiveKind,
)
from cyc.mir.ir import MirInstr, MirOperand, MirVar, Opcode
from cyc.mir.tuple_contract import TupleLoweringHost

__all__: list[str] = ["TupleMembershipLoweringMixin"]

if TYPE_CHECKING:

    class _TupleMembershipHost(TupleLoweringHost, Protocol):
        """声明 tuple membership 的比较类型查询能力。"""

        def _type_matches(self, actual: HirType, expected: HirType) -> bool: ...
        def _tuple_membership_elem_comparable(
            self, value_type: HirType | None, elem_type: HirType
        ) -> bool: ...
        def _lower_tuple_membership_elem(
            self,
            tuple_ptr: MirVar,
            needle_var: MirVar,
            elem_type: HirType,
            index: int,
        ) -> MirVar: ...


class TupleMembershipLoweringMixin:
    """Lower ``value in tuple`` by statically scanning tuple slots."""

    def _lower_tuple_membership(
        self: _TupleMembershipHost,
        tuple_expr: HirExpression,
        needle_expr: HirExpression,
        tuple_type: HirTupleType,
    ) -> MirVar:
        tuple_ptr = self._lower_tuple_operand_addr(tuple_expr)
        needle_var, _ = self._lower_expr(needle_expr)
        result = self._const_bool_var(False, "tuple_contains")
        for index, elem_type in enumerate(tuple_type.elements):
            if not self._tuple_membership_elem_comparable(
                needle_expr.resolved_type, elem_type
            ):
                continue
            result = self._or_bool_vars(
                result,
                self._lower_tuple_membership_elem(
                    tuple_ptr, needle_var, elem_type, index
                ),
                "tuple_contains",
            )
        return result

    def _lower_tuple_membership_elem(
        self: _TupleMembershipHost,
        tuple_ptr: MirVar,
        needle_var: MirVar,
        elem_type: HirType,
        index: int,
    ) -> MirVar:
        elem_addr = self._tuple_elem_addr(
            tuple_ptr, elem_type, index, "tuple_contains_elem_addr"
        )
        elem_value = self._load_tuple_equality_elem(
            elem_addr, elem_type, "tuple_contains_elem"
        )
        matches = self._current_func.new_var("tuple_contains_match")
        matches.type = HirPrimitiveType(kind=PrimitiveKind.BOOL)
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.CMP_EQ,
                dest=matches,
                lhs=MirOperand(kind="var", value=elem_value),
                rhs=MirOperand(kind="var", value=needle_var),
            )
        )
        return matches

    def _tuple_membership_elem_comparable(
        self: _TupleMembershipHost, value_type: HirType | None, elem_type: HirType
    ) -> bool:
        if value_type is None:
            return False
        return self._type_matches(value_type, elem_type) or self._type_matches(
            elem_type, value_type
        )
