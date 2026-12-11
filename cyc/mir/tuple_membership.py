"""MIR lowering for membership over tuple values."""

from __future__ import annotations

from typing import Protocol

from cyc.hir.nodes import (
    HirExpression,
    HirPrimitiveType,
    HirTupleType,
    HirType,
    PrimitiveKind,
)
from cyc.mir.ir import MirInstr, MirOperand, MirVar, Opcode
from cyc.mir.tuple_contract import TupleLoweringHost

__all__: list[str] = [
    "TupleMembershipLoweringHost",
    "TupleMembershipLoweringMixin",
    "lower_tuple_membership",
    "lower_tuple_membership_elem",
    "tuple_membership_elem_comparable",
]


class TupleMembershipLoweringHost(TupleLoweringHost, Protocol):
    """Declare comparison type lookup capability for tuple membership."""

    def _type_matches(self, actual: HirType, expected: HirType) -> bool: ...


def lower_tuple_membership(
    host: TupleMembershipLoweringHost,
    tuple_expr: HirExpression,
    needle_expr: HirExpression,
    tuple_type: HirTupleType,
) -> MirVar:
    """Lower ``value in tuple`` by statically scanning tuple slots."""

    # Cross-responsibility host contract.
    tuple_ptr = host._lower_tuple_operand_addr(tuple_expr)  # pyright: ignore[reportPrivateUsage]
    # Cross-responsibility host contract.
    needle_var, _ = host._lower_expr(  # pyright: ignore[reportPrivateUsage]
        needle_expr
    )
    # Cross-responsibility host contract.
    result = host._const_bool_var(False, "tuple_contains")  # pyright: ignore[reportPrivateUsage]
    for index, elem_type in enumerate(tuple_type.elements):
        if not tuple_membership_elem_comparable(host, needle_expr.resolved_type, elem_type):
            continue
        # Cross-responsibility host contract.
        result = host._or_bool_vars(  # pyright: ignore[reportPrivateUsage]
            result,
            lower_tuple_membership_elem(host, tuple_ptr, needle_var, elem_type, index),
            "tuple_contains",
        )
    return result


def lower_tuple_membership_elem(
    host: TupleMembershipLoweringHost,
    tuple_ptr: MirVar,
    needle_var: MirVar,
    elem_type: HirType,
    index: int,
) -> MirVar:
    """Lower one tuple membership comparison while preserving tuple metadata."""

    # Cross-responsibility host contract.
    elem_addr = host._tuple_elem_addr(  # pyright: ignore[reportPrivateUsage]
        tuple_ptr, elem_type, index, "tuple_contains_elem_addr"
    )
    # Cross-responsibility host contract.
    elem_value = host._load_tuple_equality_elem(  # pyright: ignore[reportPrivateUsage]
        elem_addr, elem_type, "tuple_contains_elem"
    )
    # Cross-responsibility host contract.
    matches = host._current_func.new_var(  # pyright: ignore[reportPrivateUsage]
        "tuple_contains_match"
    )
    matches.type = HirPrimitiveType(kind=PrimitiveKind.BOOL)
    # Cross-responsibility host contract.
    host._current_block.instructions.append(  # pyright: ignore[reportPrivateUsage]
        MirInstr(
            opcode=Opcode.CMP_EQ,
            dest=matches,
            lhs=MirOperand(kind="var", value=elem_value),
            rhs=MirOperand(kind="var", value=needle_var),
        )
    )
    return matches


def tuple_membership_elem_comparable(
    host: TupleMembershipLoweringHost,
    value_type: HirType | None,
    elem_type: HirType,
) -> bool:
    """Check whether a tuple element can participate in membership equality."""

    if value_type is None:
        return False
    # Cross-responsibility host contract.
    type_matches = host._type_matches  # pyright: ignore[reportPrivateUsage]
    return type_matches(value_type, elem_type) or type_matches(elem_type, value_type)


class TupleMembershipLoweringMixin:
    """Lower ``value in tuple`` by statically scanning tuple slots."""

    def _lower_tuple_membership(
        self: TupleMembershipLoweringHost,
        tuple_expr: HirExpression,
        needle_expr: HirExpression,
        tuple_type: HirTupleType,
    ) -> MirVar:
        return lower_tuple_membership(self, tuple_expr, needle_expr, tuple_type)

    def _lower_tuple_membership_elem(
        self: TupleMembershipLoweringHost,
        tuple_ptr: MirVar,
        needle_var: MirVar,
        elem_type: HirType,
        index: int,
    ) -> MirVar:
        return lower_tuple_membership_elem(self, tuple_ptr, needle_var, elem_type, index)

    def _tuple_membership_elem_comparable(
        self: TupleMembershipLoweringHost,
        value_type: HirType | None,
        elem_type: HirType,
    ) -> bool:
        return tuple_membership_elem_comparable(self, value_type, elem_type)
