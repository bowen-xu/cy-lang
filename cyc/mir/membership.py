"""MIR lowering for ``in`` and ``not in`` expressions."""

from __future__ import annotations

from cyc.hir.nodes import (
    HirArrayType,
    HirBinOp,
    HirDictType,
    HirListType,
    HirSetType,
    HirTupleType,
    HirType,
)
from cyc.mir.ir import MirInstr, MirOperand, MirVar, Opcode

__all__: list[str] = ["MembershipExpressionLoweringMixin"]


class MembershipExpressionLoweringMixin:
    """Lower membership operators by dispatching to container-specific helpers."""

    def _lower_membership_expr(self, expr: HirBinOp) -> tuple[MirVar, HirType]:
        result = self._lower_positive_membership_expr(expr)
        if expr.op not in ("notin", "not in"):
            return result, expr.resolved_type

        negated = self._current_func.new_var("not_contains")
        negated.type = expr.resolved_type
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.CMP_EQ,
                dest=negated,
                lhs=MirOperand(kind="var", value=result),
                rhs=MirOperand(kind="const", value=0),
            )
        )
        return negated, expr.resolved_type

    def _lower_positive_membership_expr(self, expr: HirBinOp) -> MirVar:
        if expr.membership_dispatch.sequence_len_function is not None:
            return self._lower_sequence_protocol_membership(expr)
        container_type = self._canonical_type(expr.right.resolved_type)
        if self._is_dict_view_type(container_type):
            return self._lower_dict_view_membership(expr.right, expr.left)
        if isinstance(container_type, HirArrayType):
            return self._lower_array_membership(expr.right, expr.left, container_type)
        if isinstance(container_type, HirListType):
            return self._lower_list_membership(expr.right, expr.left, container_type)
        if isinstance(container_type, HirTupleType):
            return self._lower_tuple_membership(expr.right, expr.left, container_type)
        if isinstance(container_type, (HirDictType, HirSetType)):
            return self._lower_hash_container_contains(
                expr.right, expr.left, container_type, expr.resolved_type
            )

        raise NotImplementedError(
            f"membership lowering not implemented for {container_type}"
        )
