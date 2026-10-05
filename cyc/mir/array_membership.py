"""MIR lowering for membership over fixed-size arrays."""

from __future__ import annotations

from cyc.hir.nodes import HirArrayType, HirExpression, HirPrimitiveType, PrimitiveKind
from cyc.mir.array_membership_host import ArrayMembershipLoweringHost
from cyc.mir.callable_storage_abi import CallableStorageAbi
from cyc.mir.ir import MirInstr, MirOperand, MirVar, Opcode

__all__: list[str] = [
    "ArrayMembershipLoweringMixin",
    "const_array_membership_bool",
    "lower_array_membership",
    "lower_array_membership_elem",
    "or_array_membership_bool",
]


def lower_array_membership(
    host: ArrayMembershipLoweringHost,
    array_expr: HirExpression,
    needle_expr: HirExpression,
    array_type: HirArrayType,
) -> MirVar:
    """Lower ``value in array`` by statically scanning fixed array slots."""

    array_ptr = host._lower_lvalue_addr(array_expr)
    needle_var, _ = host._lower_expr(needle_expr)
    array_callable_storage_abi = array_ptr.callable_storage_abi
    size = host._array_size(array_type)
    if size == 0:
        return const_array_membership_bool(host, False)

    result = const_array_membership_bool(host, False)
    for index in range(size):
        elem_var = lower_array_membership_elem(
            host,
            array_ptr,
            array_type,
            index,
            array_callable_storage_abi,
        )
        matches = host._current_func.new_var("array_contains_match")
        matches.type = HirPrimitiveType(kind=PrimitiveKind.BOOL)
        host._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.CMP_EQ,
                dest=matches,
                lhs=MirOperand(kind="var", value=elem_var),
                rhs=MirOperand(kind="var", value=needle_var),
            )
        )
        result = or_array_membership_bool(host, result, matches)
    return result


def lower_array_membership_elem(
    host: ArrayMembershipLoweringHost,
    array_ptr: MirVar,
    array_type: HirArrayType,
    index: int,
    array_callable_storage_abi: CallableStorageAbi | None,
) -> MirVar:
    """Load one fixed-array element while preserving callable metadata."""

    elem_addr = host._current_func.new_var("array_contains_elem_addr")
    elem_addr.type = array_type.inner
    host._apply_array_element_callable_storage_metadata(
        elem_addr,
        array_type.inner,
        array_ptr,
        array_callable_storage_abi,
    )
    host._current_block.instructions.append(
        MirInstr(
            opcode=Opcode.GEP,
            dest=elem_addr,
            lhs=MirOperand(kind="var", value=array_ptr),
            rhs=MirOperand(kind="const", value=index),
        )
    )
    elem_var = host._current_func.new_var("array_contains_elem")
    elem_var.type = array_type.inner
    host._apply_array_element_callable_storage_metadata(
        elem_var,
        array_type.inner,
        array_ptr,
        array_callable_storage_abi,
    )
    host._current_block.instructions.append(
        MirInstr(
            opcode=Opcode.LOAD,
            dest=elem_var,
            lhs=MirOperand(kind="var", value=elem_addr),
        )
    )
    return elem_var


def or_array_membership_bool(
    host: ArrayMembershipLoweringHost,
    left: MirVar,
    right: MirVar,
) -> MirVar:
    """Combine two array membership booleans with a MIR OR."""

    result = host._current_func.new_var("array_contains")
    result.type = HirPrimitiveType(kind=PrimitiveKind.BOOL)
    host._current_block.instructions.append(
        MirInstr(
            opcode=Opcode.OR,
            dest=result,
            lhs=MirOperand(kind="var", value=left),
            rhs=MirOperand(kind="var", value=right),
        )
    )
    return result


def const_array_membership_bool(
    host: ArrayMembershipLoweringHost,
    value: bool,
) -> MirVar:
    """Create a constant-like MIR boolean for array membership."""

    bool_type = HirPrimitiveType(kind=PrimitiveKind.BOOL)
    result = host._current_func.new_var("array_contains")
    result.type = bool_type
    host._current_block.instructions.append(
        MirInstr(
            opcode=Opcode.ADD,
            dest=result,
            lhs=MirOperand(kind="const", value=1 if value else 0, type=bool_type),
            rhs=MirOperand(kind="const", value=0, type=bool_type),
        )
    )
    return result


class ArrayMembershipLoweringMixin:
    """Compatibility mixin delegating to explicit array membership functions."""

    def _lower_array_membership(
        self: ArrayMembershipLoweringHost,
        array_expr: HirExpression,
        needle_expr: HirExpression,
        array_type: HirArrayType,
    ) -> MirVar:
        return lower_array_membership(self, array_expr, needle_expr, array_type)

    def _lower_array_membership_elem(
        self: ArrayMembershipLoweringHost,
        array_ptr: MirVar,
        array_type: HirArrayType,
        index: int,
        array_callable_storage_abi: CallableStorageAbi | None,
    ) -> MirVar:
        return lower_array_membership_elem(
            self,
            array_ptr,
            array_type,
            index,
            array_callable_storage_abi,
        )

    def _or_array_membership_bool(
        self: ArrayMembershipLoweringHost, left: MirVar, right: MirVar
    ) -> MirVar:
        return or_array_membership_bool(self, left, right)

    def _const_array_membership_bool(self: ArrayMembershipLoweringHost, value: bool) -> MirVar:
        return const_array_membership_bool(self, value)
