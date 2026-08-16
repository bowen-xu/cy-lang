"""MIR lowering for membership over fixed-size arrays."""

from __future__ import annotations

from cyc.hir.nodes import HirArrayType, HirExpression, HirPrimitiveType, PrimitiveKind
from cyc.mir.array_membership_host import ArrayMembershipLoweringHost
from cyc.mir.callable_storage_abi import CallableStorageAbi
from cyc.mir.ir import MirInstr, MirOperand, MirVar, Opcode

__all__: list[str] = ["ArrayMembershipLoweringMixin"]


class ArrayMembershipLoweringMixin:
    """Lower ``value in array`` by statically scanning fixed array slots."""

    def _lower_array_membership(
        self: ArrayMembershipLoweringHost,
        array_expr: HirExpression,
        needle_expr: HirExpression,
        array_type: HirArrayType,
    ) -> MirVar:
        array_ptr = self._lower_lvalue_addr(array_expr)
        needle_var, _ = self._lower_expr(needle_expr)
        array_callable_storage_abi = array_ptr.callable_storage_abi
        size = self._array_size(array_type)
        if size == 0:
            return self._const_array_membership_bool(False)

        result = self._const_array_membership_bool(False)
        for index in range(size):
            elem_var = self._lower_array_membership_elem(
                array_ptr, array_type, index, array_callable_storage_abi
            )
            matches = self._current_func.new_var("array_contains_match")
            matches.type = HirPrimitiveType(kind=PrimitiveKind.BOOL)
            self._current_block.instructions.append(
                MirInstr(
                    opcode=Opcode.CMP_EQ,
                    dest=matches,
                    lhs=MirOperand(kind="var", value=elem_var),
                    rhs=MirOperand(kind="var", value=needle_var),
                )
            )
            result = self._or_array_membership_bool(result, matches)
        return result

    def _lower_array_membership_elem(
        self: ArrayMembershipLoweringHost,
        array_ptr: MirVar,
        array_type: HirArrayType,
        index: int,
        array_callable_storage_abi: CallableStorageAbi | None,
    ) -> MirVar:
        elem_addr = self._current_func.new_var("array_contains_elem_addr")
        elem_addr.type = array_type.inner
        self._apply_array_element_callable_storage_metadata(
            elem_addr,
            array_type.inner,
            array_ptr,
            array_callable_storage_abi,
        )
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.GEP,
                dest=elem_addr,
                lhs=MirOperand(kind="var", value=array_ptr),
                rhs=MirOperand(kind="const", value=index),
            )
        )
        elem_var = self._current_func.new_var("array_contains_elem")
        elem_var.type = array_type.inner
        self._apply_array_element_callable_storage_metadata(
            elem_var,
            array_type.inner,
            array_ptr,
            array_callable_storage_abi,
        )
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.LOAD,
                dest=elem_var,
                lhs=MirOperand(kind="var", value=elem_addr),
            )
        )
        return elem_var

    def _or_array_membership_bool(
        self: ArrayMembershipLoweringHost, left: MirVar, right: MirVar
    ) -> MirVar:
        result = self._current_func.new_var("array_contains")
        result.type = HirPrimitiveType(kind=PrimitiveKind.BOOL)
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.OR,
                dest=result,
                lhs=MirOperand(kind="var", value=left),
                rhs=MirOperand(kind="var", value=right),
            )
        )
        return result

    def _const_array_membership_bool(self: ArrayMembershipLoweringHost, value: bool) -> MirVar:
        bool_type = HirPrimitiveType(kind=PrimitiveKind.BOOL)
        result = self._current_func.new_var("array_contains")
        result.type = bool_type
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.ADD,
                dest=result,
                lhs=MirOperand(kind="const", value=1 if value else 0, type=bool_type),
                rhs=MirOperand(kind="const", value=0, type=bool_type),
            )
        )
        return result
