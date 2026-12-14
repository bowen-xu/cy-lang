"""MIR lowering for ``in`` and ``not in`` expressions."""

from __future__ import annotations

from collections.abc import Callable
from typing import TYPE_CHECKING, Protocol, cast, override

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

__all__: list[str] = [
    "MembershipExpressionLoweringHost",
    "MembershipExpressionLoweringMixin",
    "lower_membership_expr",
    "lower_positive_membership_expr",
]

if TYPE_CHECKING:

    class MembershipExpressionLoweringHost(FunctionLoweringHost, Protocol):
        """Declare container lowering capabilities for membership dispatch."""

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

else:

    class MembershipExpressionLoweringHost(FunctionLoweringHost):
        """Runtime-empty membership lowering host marker."""


_MembershipHost = MembershipExpressionLoweringHost


def lower_membership_expr(
    host: MembershipExpressionLoweringHost, expr: HirBinOp
) -> tuple[MirVar, HirType]:
    """Lower a membership expression through an explicit host."""

    mixin = MembershipExpressionLoweringMixin
    lower_impl = cast(
        Callable[..., tuple[MirVar, HirType]],
        mixin._lower_membership_expr,  # pyright: ignore[reportPrivateUsage] Compatibility delegation
    )
    return lower_impl(host, expr)


def lower_positive_membership_expr(
    host: MembershipExpressionLoweringHost, expr: HirBinOp
) -> MirVar:
    """Lower a non-negated membership expression through an explicit host."""

    mixin = MembershipExpressionLoweringMixin
    lower_impl = cast(
        Callable[..., MirVar],
        mixin._lower_positive_membership_expr,  # pyright: ignore[reportPrivateUsage] Compatibility delegation
    )
    return lower_impl(host, expr)


class MembershipExpressionLoweringMixin:
    """Compatibility entry point for membership expression lowering."""

    def _lower_membership_expr(
        self: object, expr: HirBinOp
    ) -> tuple[MirVar, HirType]:
        host = cast(_MembershipHost, self)
        lower_positive = (
            host._lower_positive_membership_expr  # pyright: ignore[reportPrivateUsage] Narrow host
        )
        result_type = expr.resolved_type
        if result_type is None:
            raise TypeError("membership expression requires a resolved result type")
        result = lower_positive(expr)
        if expr.op not in ("notin", "not in"):
            return result, result_type

        negated = host._current_func.new_var("not_contains")
        negated.type = result_type
        host._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.CMP_EQ,
                dest=negated,
                lhs=MirOperand(kind="var", value=result),
                rhs=MirOperand(kind="const", value=0),
            )
        )
        return negated, result_type

    def _lower_positive_membership_expr(
        self: object, expr: HirBinOp
    ) -> MirVar:
        host = cast(_MembershipHost, self)
        lower_seq = (
            host._lower_sequence_protocol_membership  # pyright: ignore[reportPrivateUsage] Narrow host
        )
        is_dict_view = host._is_dict_view_type  # pyright: ignore[reportPrivateUsage] Narrow host
        lower_dict = (
            host._lower_dict_view_membership  # pyright: ignore[reportPrivateUsage] Narrow host
        )
        lower_array = host._lower_array_membership  # pyright: ignore[reportPrivateUsage] Narrow host
        lower_list = host._lower_list_membership  # pyright: ignore[reportPrivateUsage] Narrow host
        lower_tuple = host._lower_tuple_membership  # pyright: ignore[reportPrivateUsage] Narrow host
        lower_hash = (
            host._lower_hash_container_contains  # pyright: ignore[reportPrivateUsage] Narrow host
        )
        result_type = expr.resolved_type
        if result_type is None:
            raise TypeError("membership expression requires a resolved result type")
        if (
            expr.membership_dispatch.contains_function is not None
            or expr.membership_dispatch.sequence_len_function is not None
        ):
            return lower_seq(expr)
        container_type = host._canonical_type(expr.right.resolved_type)
        if is_dict_view(container_type):
            return lower_dict(expr.right, expr.left)
        if isinstance(container_type, HirArrayType):
            return lower_array(expr.right, expr.left, container_type)
        if isinstance(container_type, HirListType):
            return lower_list(expr.right, expr.left, container_type)
        if isinstance(container_type, HirTupleType):
            return lower_tuple(expr.right, expr.left, container_type)
        if isinstance(container_type, (HirDictType, HirSetType)):
            return lower_hash(
                expr.right, expr.left, container_type, result_type
            )

        raise NotImplementedError(
            f"membership lowering not implemented for {container_type}"
        )
