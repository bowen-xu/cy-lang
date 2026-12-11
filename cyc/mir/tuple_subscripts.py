"""MIR lowering helpers for tuple subscripting and index dispatch."""

from __future__ import annotations

from typing import TYPE_CHECKING

from cyc.hir.nodes import (
    HirLiteral,
    HirPrimitiveType,
    HirRefType,
    HirSubscript,
    HirTupleType,
    HirType,
    PrimitiveKind,
)
from cyc.mir.callable_storage_abi import CallableStorageAbi
from cyc.mir.expression_contract import ExpressionLoweringResult
from cyc.mir.expression_helper_contract import (
    CallableStorageMetadata,
    callable_storage_metadata_for_abi,
)
from cyc.mir.ir import MirBasicBlock, MirInstr, MirOperand, MirVar, Opcode
from cyc.mir.tuple_contract import TupleLoweringHost

__all__: list[str] = ["TupleSubscriptLoweringMixin"]


class TupleSubscriptLoweringMixin:
    """Lower tuple value and lvalue subscripting."""

    if TYPE_CHECKING:
        @property
        def _current_block(self) -> MirBasicBlock: ...
        @_current_block.setter
        def _current_block(self, value: MirBasicBlock) -> None: ...  # pyright: ignore[reportUnusedParameter]  # Parameter name matching property setter contract

    def _lower_tuple_subscript_value(
        self: TupleLoweringHost, expr: HirSubscript, tuple_type: HirTupleType
    ) -> ExpressionLoweringResult:
        if isinstance(expr.index, HirLiteral) and expr.index.kind == "int":
            index_value = expr.index.value
            if not isinstance(index_value, int):
                raise TypeError("tuple index must be an integer")
            return self._lower_static_tuple_subscript_value(  # pyright: ignore[reportPrivateUsage]  # tuple subscript fragment calls shared lowering via host contract
                expr, tuple_type, index_value
            )
        return self._lower_dynamic_tuple_subscript_value(expr, tuple_type)  # pyright: ignore[reportPrivateUsage]  # tuple subscript fragment calls shared lowering via host contract

    def _lower_static_tuple_subscript_value(
        self: TupleLoweringHost,
        expr: HirSubscript,
        tuple_type: HirTupleType,
        index: int,
    ) -> ExpressionLoweringResult:
        if index < 0 or index >= len(tuple_type.elements):
            raise IndexError(f"tuple index {index} out of bounds")
        tuple_ptr = self._tuple_subscript_source_addr(expr)  # pyright: ignore[reportPrivateUsage]  # tuple subscript fragment calls shared lowering via host contract
        elem_addr = self._tuple_elem_addr(  # pyright: ignore[reportPrivateUsage]  # tuple subscript fragment calls shared lowering via host contract
            tuple_ptr, tuple_type.elements[index], index, "tuple_elem"
        )
        elem_val = self._current_func.new_var("subscript")  # pyright: ignore[reportPrivateUsage]  # tuple subscript fragment calls shared lowering via host contract
        elem_val.type = expr.resolved_type
        self._copy_callable_storage_abi(elem_val, elem_addr)  # pyright: ignore[reportPrivateUsage]  # tuple subscript fragment calls shared lowering via host contract
        self._current_block.instructions.append(  # pyright: ignore[reportPrivateUsage]  # tuple subscript fragment calls shared lowering via host contract
            MirInstr(
                opcode=Opcode.LOAD,
                dest=elem_val,
                lhs=MirOperand(kind="var", value=elem_addr),
            )
        )
        return elem_val, expr.resolved_type

    def _lower_dynamic_tuple_subscript_value(
        self: TupleLoweringHost, expr: HirSubscript, tuple_type: HirTupleType
    ) -> ExpressionLoweringResult:
        if not tuple_type.elements:
            raise TypeError("cannot dynamically index empty tuple")
        tuple_ptr = self._tuple_subscript_source_addr(expr)  # pyright: ignore[reportPrivateUsage]  # tuple subscript fragment calls shared lowering via host contract
        index_var, _ = self._lower_expr(expr.index)  # pyright: ignore[reportPrivateUsage]  # tuple subscript fragment calls shared lowering via host contract
        result_type = self._canonical_type(expr.resolved_type)  # pyright: ignore[reportPrivateUsage]  # tuple subscript fragment calls shared lowering via host contract
        if result_type is None:
            raise TypeError("dynamic tuple subscript must have a resolved result type")
        result_callable_storage_abi = self._dynamic_tuple_subscript_callable_storage_abi(  # pyright: ignore[reportPrivateUsage]  # tuple subscript fragment calls shared lowering via host contract
            tuple_ptr, tuple_type, result_type
        )
        result_metadata = self._project_dynamic_tuple_subscript_metadata(  # pyright: ignore[reportPrivateUsage]  # tuple subscript fragment calls shared lowering via host contract
            result_callable_storage_abi
        )

        result_slot = self._current_func.new_var("tuple_dyn_result_addr")  # pyright: ignore[reportPrivateUsage]  # tuple subscript fragment calls shared lowering via host contract
        result_slot.type = result_type
        result_slot.callable_storage_abi = result_callable_storage_abi
        self._apply_projected_callable_storage_metadata(  # pyright: ignore[reportPrivateUsage]  # tuple subscript fragment calls shared lowering via host contract
            result_slot, result_type, result_metadata
        )
        self._current_block.instructions.append(  # pyright: ignore[reportPrivateUsage]  # tuple subscript fragment calls shared lowering via host contract
            MirInstr(opcode=Opcode.ALLOCA, dest=result_slot)
        )

        merge_block = self._current_func.new_block("tuple_dyn_merge")  # pyright: ignore[reportPrivateUsage]  # tuple subscript fragment calls shared lowering via host contract
        cases = [
            self._current_func.new_block(f"tuple_dyn_case{idx}")  # pyright: ignore[reportPrivateUsage]  # tuple subscript fragment calls shared lowering via host contract
            for idx, _ in enumerate(tuple_type.elements)
        ]
        trap_block = self._current_func.new_block("tuple_dyn_oob")  # pyright: ignore[reportPrivateUsage]  # tuple subscript fragment calls shared lowering via host contract

        self._emit_tuple_index_dispatch(index_var, cases, trap_block)  # pyright: ignore[reportPrivateUsage]  # tuple subscript fragment calls shared lowering via host contract

        for idx, elem_type in enumerate(tuple_type.elements):
            self._current_block = cases[idx]  # pyright: ignore[reportPrivateUsage]  # tuple subscript fragment calls shared lowering via host contract
            elem_addr = self._tuple_elem_addr(  # pyright: ignore[reportPrivateUsage]  # tuple subscript fragment calls shared lowering via host contract
                tuple_ptr, elem_type, idx, "tuple_dyn_elem"
            )
            elem_val = self._current_func.new_var("tuple_dyn_value")  # pyright: ignore[reportPrivateUsage]  # tuple subscript fragment calls shared lowering via host contract
            elem_val.type = elem_type
            self._copy_callable_storage_abi(elem_val, elem_addr)  # pyright: ignore[reportPrivateUsage]  # tuple subscript fragment calls shared lowering via host contract
            self._current_block.instructions.append(  # pyright: ignore[reportPrivateUsage]  # tuple subscript fragment calls shared lowering via host contract
                MirInstr(
                    opcode=Opcode.LOAD,
                    dest=elem_val,
                    lhs=MirOperand(kind="var", value=elem_addr),
                )
            )
            value_to_store = self._coerce_tuple_iter_value(  # pyright: ignore[reportPrivateUsage]  # tuple subscript fragment calls shared lowering via host contract
                elem_val, elem_type, result_type
            )
            self._current_block.instructions.append(  # pyright: ignore[reportPrivateUsage]  # tuple subscript fragment calls shared lowering via host contract
                MirInstr(
                    opcode=Opcode.STORE,
                    lhs=MirOperand(kind="var", value=value_to_store),
                    rhs=MirOperand(kind="var", value=result_slot),
                )
            )
            self._current_block.terminator = MirInstr(  # pyright: ignore[reportPrivateUsage]  # tuple subscript fragment calls shared lowering via host contract
                opcode=Opcode.BR,
                lhs=MirOperand(kind="const", value=merge_block.label),
            )

        self._current_block = trap_block  # pyright: ignore[reportPrivateUsage]  # tuple subscript fragment calls shared lowering via host contract
        self._current_block.instructions.append(MirInstr(opcode=Opcode.TRAP))  # pyright: ignore[reportPrivateUsage]  # tuple subscript fragment calls shared lowering via host contract

        self._current_block = merge_block  # pyright: ignore[reportPrivateUsage]  # tuple subscript fragment calls shared lowering via host contract
        result_var = self._current_func.new_var("tuple_dyn_result")  # pyright: ignore[reportPrivateUsage]  # tuple subscript fragment calls shared lowering via host contract
        result_var.type = result_type
        self._copy_callable_storage_abi(result_var, result_slot)  # pyright: ignore[reportPrivateUsage]  # tuple subscript fragment calls shared lowering via host contract
        self._current_block.instructions.append(  # pyright: ignore[reportPrivateUsage]  # tuple subscript fragment calls shared lowering via host contract
            MirInstr(
                opcode=Opcode.LOAD,
                dest=result_var,
                lhs=MirOperand(kind="var", value=result_slot),
            )
        )
        return result_var, expr.resolved_type

    def _dynamic_tuple_subscript_callable_storage_abi(
        self: TupleLoweringHost,
        tuple_ptr: MirVar,
        tuple_type: HirTupleType,
        result_type: HirType,
    ) -> CallableStorageAbi | None:
        tuple_callable_storage_abi = tuple_ptr.callable_storage_abi
        if (
            tuple_callable_storage_abi is None
            or tuple_callable_storage_abi.kind != "tuple"
            or not self._callable_storage_has_child_coverage(  # pyright: ignore[reportPrivateUsage]  # tuple subscript fragment calls shared lowering via host contract
                tuple_callable_storage_abi, "tuple", len(tuple_type.elements)
            )
        ):
            return None
        result_type = self._canonical_type(result_type)  # pyright: ignore[reportPrivateUsage]  # tuple subscript fragment calls shared lowering via host contract
        child_abis: list[CallableStorageAbi | None] = []
        for index, elem_type in enumerate(tuple_type.elements):
            if not self._types_match(elem_type, result_type):  # pyright: ignore[reportPrivateUsage]  # tuple subscript fragment calls shared lowering via host contract
                return None
            child_abis.append(
                self._tuple_child_callable_storage_abi(  # pyright: ignore[reportPrivateUsage]  # tuple subscript fragment calls shared lowering via host contract
                    tuple_callable_storage_abi, index
                )
            )
        if not child_abis:
            return None
        first_child = child_abis[0]
        if first_child is None:
            return None
        if not all(child == first_child for child in child_abis):
            return None
        return first_child

    def _project_dynamic_tuple_subscript_metadata(
        self: TupleLoweringHost, callable_storage_abi: CallableStorageAbi | None
    ) -> CallableStorageMetadata:
        return callable_storage_metadata_for_abi(callable_storage_abi)

    def _tuple_subscript_source_addr(
        self: TupleLoweringHost, expr: HirSubscript
    ) -> MirVar:
        narrowed = self._match_narrowed_expr_var(expr.obj)  # pyright: ignore[reportPrivateUsage]  # tuple subscript fragment calls shared lowering via host contract
        if narrowed is not None:
            return narrowed
        if self._is_lowerable_lvalue_expr(expr.obj):  # pyright: ignore[reportPrivateUsage]  # tuple subscript fragment calls shared lowering via host contract
            return self._lower_lvalue_addr(expr.obj)  # pyright: ignore[reportPrivateUsage]  # tuple subscript fragment calls shared lowering via host contract
        value, value_type = self._lower_expr(expr.obj)  # pyright: ignore[reportPrivateUsage]  # tuple subscript fragment calls shared lowering via host contract
        if value.is_address_value:
            return value
        slot = self._current_func.new_var("tuple_subscript_tmp")  # pyright: ignore[reportPrivateUsage]  # tuple subscript fragment calls shared lowering via host contract
        slot.type = value_type or expr.obj.resolved_type
        self._copy_callable_storage_abi(slot, value)  # pyright: ignore[reportPrivateUsage]  # tuple subscript fragment calls shared lowering via host contract
        self._current_block.instructions.append(  # pyright: ignore[reportPrivateUsage]  # tuple subscript fragment calls shared lowering via host contract
            MirInstr(opcode=Opcode.ALLOCA, dest=slot)
        )
        self._current_block.instructions.append(  # pyright: ignore[reportPrivateUsage]  # tuple subscript fragment calls shared lowering via host contract
            MirInstr(
                opcode=Opcode.STORE,
                lhs=MirOperand(kind="var", value=value),
                rhs=MirOperand(kind="var", value=slot),
            )
        )
        return slot

    def _lower_dynamic_tuple_subscript_addr(
        self: TupleLoweringHost, expr: HirSubscript, tuple_type: HirTupleType
    ) -> MirVar:
        elem_type = self._homogeneous_tuple_lvalue_type(tuple_type)  # pyright: ignore[reportPrivateUsage]  # tuple subscript fragment calls shared lowering via host contract
        if elem_type is None:
            raise TypeError(
                "dynamic tuple ref/cref lvalue requires a non-empty homogeneous tuple"
            )

        tuple_ptr = self._lower_lvalue_addr(expr.obj)  # pyright: ignore[reportPrivateUsage]  # tuple subscript fragment calls shared lowering via host contract
        index_var, _ = self._lower_expr(expr.index)  # pyright: ignore[reportPrivateUsage]  # tuple subscript fragment calls shared lowering via host contract
        result_callable_storage_abi = self._dynamic_tuple_subscript_callable_storage_abi(  # pyright: ignore[reportPrivateUsage]  # tuple subscript fragment calls shared lowering via host contract
            tuple_ptr, tuple_type, elem_type
        )
        result_metadata = self._project_dynamic_tuple_subscript_metadata(  # pyright: ignore[reportPrivateUsage]  # tuple subscript fragment calls shared lowering via host contract
            result_callable_storage_abi
        )

        addr_slot = self._current_func.new_var("tuple_dyn_addr_slot")  # pyright: ignore[reportPrivateUsage]  # tuple subscript fragment calls shared lowering via host contract
        addr_slot.type = HirRefType(inner=elem_type)
        addr_slot.callable_storage_abi = result_callable_storage_abi
        self._apply_projected_callable_storage_metadata(  # pyright: ignore[reportPrivateUsage]  # tuple subscript fragment calls shared lowering via host contract
            addr_slot, elem_type, result_metadata
        )
        self._current_block.instructions.append(  # pyright: ignore[reportPrivateUsage]  # tuple subscript fragment calls shared lowering via host contract
            MirInstr(opcode=Opcode.ALLOCA, dest=addr_slot)
        )

        merge_block = self._current_func.new_block("tuple_dyn_addr_merge")  # pyright: ignore[reportPrivateUsage]  # tuple subscript fragment calls shared lowering via host contract
        cases = [
            self._current_func.new_block(f"tuple_dyn_addr_case{idx}")  # pyright: ignore[reportPrivateUsage]  # tuple subscript fragment calls shared lowering via host contract
            for idx, _ in enumerate(tuple_type.elements)
        ]
        trap_block = self._current_func.new_block("tuple_dyn_addr_oob")  # pyright: ignore[reportPrivateUsage]  # tuple subscript fragment calls shared lowering via host contract

        self._emit_tuple_index_dispatch(index_var, cases, trap_block)  # pyright: ignore[reportPrivateUsage]  # tuple subscript fragment calls shared lowering via host contract

        for idx, case_block in enumerate(cases):
            self._current_block = case_block  # pyright: ignore[reportPrivateUsage]  # tuple subscript fragment calls shared lowering via host contract
            elem_addr = self._tuple_elem_addr(  # pyright: ignore[reportPrivateUsage]  # tuple subscript fragment calls shared lowering via host contract
                tuple_ptr, elem_type, idx, "tuple_dyn_addr_elem"
            )
            self._current_block.instructions.append(  # pyright: ignore[reportPrivateUsage]  # tuple subscript fragment calls shared lowering via host contract
                MirInstr(
                    opcode=Opcode.STORE,
                    lhs=MirOperand(kind="var", value=elem_addr),
                    rhs=MirOperand(kind="var", value=addr_slot),
                )
            )
            self._current_block.terminator = MirInstr(  # pyright: ignore[reportPrivateUsage]  # tuple subscript fragment calls shared lowering via host contract
                opcode=Opcode.BR,
                lhs=MirOperand(kind="const", value=merge_block.label),
            )

        self._current_block = trap_block  # pyright: ignore[reportPrivateUsage]  # tuple subscript fragment calls shared lowering via host contract
        self._current_block.instructions.append(MirInstr(opcode=Opcode.TRAP))  # pyright: ignore[reportPrivateUsage]  # tuple subscript fragment calls shared lowering via host contract

        self._current_block = merge_block  # pyright: ignore[reportPrivateUsage]  # tuple subscript fragment calls shared lowering via host contract
        result_var = self._current_func.new_var("tuple_dyn_addr")  # pyright: ignore[reportPrivateUsage]  # tuple subscript fragment calls shared lowering via host contract
        result_var.type = HirRefType(inner=elem_type)
        self._copy_callable_storage_abi(result_var, addr_slot)  # pyright: ignore[reportPrivateUsage]  # tuple subscript fragment calls shared lowering via host contract
        self._current_block.instructions.append(  # pyright: ignore[reportPrivateUsage]  # tuple subscript fragment calls shared lowering via host contract
            MirInstr(
                opcode=Opcode.LOAD,
                dest=result_var,
                lhs=MirOperand(kind="var", value=addr_slot),
            )
        )
        return result_var

    def _emit_tuple_index_dispatch(
        self: TupleLoweringHost,
        index_var: MirVar,
        cases: list[MirBasicBlock],
        trap_block: MirBasicBlock,
    ) -> None:
        int64_type = HirPrimitiveType(kind=PrimitiveKind.INT64)
        for idx, case_block in enumerate(cases):
            next_block = (
                self._current_func.new_block(f"tuple_dyn_check{idx + 1}")  # pyright: ignore[reportPrivateUsage]  # tuple subscript fragment calls shared lowering via host contract
                if idx + 1 < len(cases)
                else trap_block
            )
            is_match = self._current_func.new_var("tuple_dyn_is_index")  # pyright: ignore[reportPrivateUsage]  # tuple subscript fragment calls shared lowering via host contract
            is_match.type = HirPrimitiveType(kind=PrimitiveKind.BOOL)
            self._current_block.instructions.append(  # pyright: ignore[reportPrivateUsage]  # tuple subscript fragment calls shared lowering via host contract
                MirInstr(
                    opcode=Opcode.CMP_EQ,
                    dest=is_match,
                    lhs=MirOperand(kind="var", value=index_var),
                    rhs=MirOperand(kind="const", value=idx, type=int64_type),
                )
            )
            self._current_block.terminator = MirInstr(  # pyright: ignore[reportPrivateUsage]  # tuple subscript fragment calls shared lowering via host contract
                opcode=Opcode.BR_COND,
                lhs=MirOperand(kind="var", value=is_match),
                rhs=MirOperand(
                    kind="const", value=(case_block.label, next_block.label)
                ),
            )
            if idx + 1 < len(cases):
                self._current_block = next_block  # pyright: ignore[reportPrivateUsage]  # tuple subscript fragment calls shared lowering via host contract
