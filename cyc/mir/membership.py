"""MIR lowering for ``in`` and ``not in`` expressions."""

from __future__ import annotations

from typing import TYPE_CHECKING, Protocol, override

from cyc.hir.nodes import (
    HirArrayType,
    HirBinOp,
    HirDictType,
    HirExpression,
    HirListType,
    HirSetType,
    HirTupleType,
    HirType,
)
from cyc.mir.function_host import FunctionLoweringHost
from cyc.mir.ir import MirInstr, MirOperand, MirVar, Opcode

__all__: list[str] = ["MembershipExpressionLoweringMixin"]

if TYPE_CHECKING:

    class _MembershipHost(FunctionLoweringHost, Protocol):
        """声明 membership dispatch 的容器 lowering 能力。"""

        def _lower_sequence_protocol_membership(self, _expr: HirBinOp) -> MirVar: ...
        @override
        def _is_dict_view_type(self, typ: HirType | None) -> bool: ...
        @override
        def _lower_dict_view_membership(
            self, expr: HirExpression, needle_expr: HirExpression
        ) -> MirVar: ...
        def _lower_array_membership(
            self, _container: HirExpression, _needle: HirExpression, _type: HirArrayType
        ) -> MirVar: ...
        def _lower_list_membership(
            self, _container: HirExpression, _needle: HirExpression, _type: HirListType
        ) -> MirVar: ...
        def _lower_tuple_membership(
            self, _container: HirExpression, _needle: HirExpression, _type: HirTupleType
        ) -> MirVar: ...
        def _lower_hash_container_contains(
            self,
            _container: HirExpression,
            _needle: HirExpression,
            _type: HirDictType | HirSetType,
            _result_type: HirType,
        ) -> MirVar: ...
        def _lower_positive_membership_expr(self, expr: HirBinOp) -> MirVar: ...


class MembershipExpressionLoweringMixin:
    """Lower membership operators by dispatching to container-specific helpers."""

    def _lower_membership_expr(
        self: _MembershipHost, expr: HirBinOp
    ) -> tuple[MirVar, HirType]:
        result_type = expr.resolved_type
        if result_type is None:
            raise TypeError("membership expression requires a resolved result type")
        result = self._lower_positive_membership_expr(expr)
        if expr.op not in ("notin", "not in"):
            return result, result_type

        negated = self._current_func.new_var("not_contains")
        negated.type = result_type
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.CMP_EQ,
                dest=negated,
                lhs=MirOperand(kind="var", value=result),
                rhs=MirOperand(kind="const", value=0),
            )
        )
        return negated, result_type

    def _lower_positive_membership_expr(
        self: _MembershipHost, expr: HirBinOp
    ) -> MirVar:
        result_type = expr.resolved_type
        if result_type is None:
            raise TypeError("membership expression requires a resolved result type")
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
                expr.right, expr.left, container_type, result_type
            )

        raise NotImplementedError(
            f"membership lowering not implemented for {container_type}"
        )
