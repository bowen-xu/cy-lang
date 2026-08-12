"""MIR lowering helpers for tuple-specific operations."""

from __future__ import annotations

from cyc.hir.nodes import (
    HirBinOp,
    HirExpression,
    HirLiteral,
    HirPrimitiveType,
    HirRefType,
    HirSubscript,
    HirTupleType,
    HirType,
    PrimitiveKind,
)
from cyc.mir.callable_storage_abi import (
    CallableStorageAbi,
    project_callable_storage_fields_for_abi,
)
from cyc.mir.expression_contract import ExpressionLoweringResult
from cyc.mir.expression_helper_contract import CallableStorageMetadata
from cyc.mir.ir import MirBasicBlock, MirInstr, MirOperand, MirVar, Opcode

__all__: list[str] = ["TupleLoweringMixin"]


class TupleLoweringMixin:
    """Lower tuple operations that need tuple-aware control flow."""

    def _is_tuple_comparison_expr(self, expr: HirBinOp) -> bool:
        return expr.op in ("==", "!=", "<", "<=", ">", ">=") and (
            isinstance(
                self._canonical_type(expr.left.resolved_type),
                HirTupleType,
            )
            or isinstance(
                self._canonical_type(expr.right.resolved_type),
                HirTupleType,
            )
        )

    def _lower_tuple_comparison_expr(self, expr: HirBinOp) -> ExpressionLoweringResult:
        left_type = self._canonical_type(expr.left.resolved_type)
        right_type = self._canonical_type(expr.right.resolved_type)
        if not isinstance(left_type, HirTupleType) or not isinstance(
            right_type, HirTupleType
        ):
            raise TypeError(
                f"tuple comparison expects tuple operands, got {left_type} and {right_type}"
            )
        if len(left_type.elements) != len(right_type.elements):
            raise TypeError(
                f"tuple comparison expects equal arity, got {left_type} and {right_type}"
            )

        if not left_type.elements:
            return self._lower_empty_tuple_comparison(expr)

        left_ptr = self._lower_tuple_operand_addr(expr.left)
        right_ptr = self._lower_tuple_operand_addr(expr.right)
        equal = self._lower_tuple_all_equal(left_ptr, right_ptr, left_type, right_type)

        if expr.op == "==":
            return equal, expr.resolved_type
        if expr.op == "!=":
            return self._not_bool_var(
                equal, expr.resolved_type, "tuple_ne"
            ), expr.resolved_type

        less = self._lower_tuple_less_than(left_ptr, right_ptr, left_type, right_type)
        if expr.op == "<":
            return less, expr.resolved_type
        if expr.op == "<=":
            return self._or_bool_vars(less, equal, "tuple_le"), expr.resolved_type

        greater = self._lower_tuple_less_than(
            right_ptr, left_ptr, right_type, left_type
        )
        if expr.op == ">":
            return greater, expr.resolved_type
        return self._or_bool_vars(greater, equal, "tuple_ge"), expr.resolved_type

    def _lower_tuple_equality_expr(self, expr: HirBinOp) -> ExpressionLoweringResult:
        return self._lower_tuple_comparison_expr(expr)

    def _lower_empty_tuple_comparison(self, expr: HirBinOp) -> ExpressionLoweringResult:
        if expr.op in ("==", "<=", ">="):
            return self._const_bool_var(True, "tuple_cmp"), expr.resolved_type
        return self._const_bool_var(False, "tuple_cmp"), expr.resolved_type

    def _lower_tuple_all_equal(
        self,
        left_ptr: MirVar,
        right_ptr: MirVar,
        left_type: HirTupleType,
        right_type: HirTupleType,
    ) -> MirVar:
        equal = None
        for idx, (left_elem_type, right_elem_type) in enumerate(
            zip(left_type.elements, right_type.elements)
        ):
            elem_equal = self._lower_tuple_elem_comparison(
                left_ptr,
                right_ptr,
                left_elem_type,
                right_elem_type,
                idx,
                Opcode.CMP_EQ,
                "tuple_eq_elem",
            )
            equal = (
                elem_equal
                if equal is None
                else self._and_bool_vars(equal, elem_equal, "tuple_eq_acc")
            )
        return equal

    def _lower_tuple_less_than(
        self,
        left_ptr: MirVar,
        right_ptr: MirVar,
        left_type: HirTupleType,
        right_type: HirTupleType,
    ) -> MirVar:
        result = self._const_bool_var(False, "tuple_lt_init")
        equal_prefix = self._const_bool_var(True, "tuple_lt_prefix")
        for idx, (left_elem_type, right_elem_type) in enumerate(
            zip(left_type.elements, right_type.elements)
        ):
            elem_less = self._lower_tuple_elem_comparison(
                left_ptr,
                right_ptr,
                left_elem_type,
                right_elem_type,
                idx,
                Opcode.CMP_LT,
                "tuple_lt_elem",
            )
            prefix_and_less = self._and_bool_vars(
                equal_prefix, elem_less, "tuple_lt_case"
            )
            result = self._or_bool_vars(result, prefix_and_less, "tuple_lt_acc")
            elem_equal = self._lower_tuple_elem_comparison(
                left_ptr,
                right_ptr,
                left_elem_type,
                right_elem_type,
                idx,
                Opcode.CMP_EQ,
                "tuple_lt_eq_elem",
            )
            equal_prefix = self._and_bool_vars(
                equal_prefix, elem_equal, "tuple_lt_next_prefix"
            )
        return result

    def _lower_tuple_operand_addr(self, expr: HirExpression) -> MirVar:
        if self._is_lowerable_lvalue_expr(expr):
            return self._lower_lvalue_addr(expr)
        value, _ = self._lower_expr(expr)
        return value

    def _lower_tuple_elem_equality(
        self,
        left_ptr: MirVar,
        right_ptr: MirVar,
        left_elem_type: HirType,
        right_elem_type: HirType,
        index: int,
    ) -> MirVar:
        return self._lower_tuple_elem_comparison(
            left_ptr,
            right_ptr,
            left_elem_type,
            right_elem_type,
            index,
            Opcode.CMP_EQ,
            "tuple_eq_elem",
        )

    def _lower_tuple_elem_comparison(
        self,
        left_ptr: MirVar,
        right_ptr: MirVar,
        left_elem_type: HirType,
        right_elem_type: HirType,
        index: int,
        opcode: Opcode,
        name: str,
    ) -> MirVar:
        left_addr = self._tuple_elem_addr(
            left_ptr, left_elem_type, index, "tuple_eq_left_addr"
        )
        right_addr = self._tuple_elem_addr(
            right_ptr, right_elem_type, index, "tuple_eq_right_addr"
        )
        left_value = self._load_tuple_equality_elem(
            left_addr, left_elem_type, "tuple_eq_left"
        )
        right_value = self._load_tuple_equality_elem(
            right_addr, right_elem_type, "tuple_eq_right"
        )
        elem_result = self._current_func.new_var(name)
        elem_result.type = HirPrimitiveType(kind=PrimitiveKind.BOOL)
        self._current_block.instructions.append(
            MirInstr(
                opcode=opcode,
                dest=elem_result,
                lhs=MirOperand(kind="var", value=left_value),
                rhs=MirOperand(kind="var", value=right_value),
            )
        )
        return elem_result

    def _load_tuple_equality_elem(
        self, addr: MirVar, typ: HirType, name: str
    ) -> MirVar:
        value = self._current_func.new_var(name)
        value.type = typ
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.LOAD,
                dest=value,
                lhs=MirOperand(kind="var", value=addr),
            )
        )
        return value

    def _and_bool_vars(self, left: MirVar, right: MirVar, name: str) -> MirVar:
        result = self._current_func.new_var(name)
        result.type = HirPrimitiveType(kind=PrimitiveKind.BOOL)
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.AND,
                dest=result,
                lhs=MirOperand(kind="var", value=left),
                rhs=MirOperand(kind="var", value=right),
            )
        )
        return result

    def _or_bool_vars(self, left: MirVar, right: MirVar, name: str) -> MirVar:
        result = self._current_func.new_var(name)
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

    def _not_bool_var(
        self, value: MirVar, result_type: HirType | None, name: str
    ) -> MirVar:
        result = self._current_func.new_var(name)
        result.type = result_type
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.CMP_EQ,
                dest=result,
                lhs=MirOperand(kind="var", value=value),
                rhs=MirOperand(
                    kind="const",
                    value=0,
                    type=HirPrimitiveType(kind=PrimitiveKind.BOOL),
                ),
            )
        )
        return result

    def _const_bool_var(self, value: bool, name: str) -> MirVar:
        bool_type = HirPrimitiveType(kind=PrimitiveKind.BOOL)
        result = self._current_func.new_var(name)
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

    def _lower_tuple_subscript_value(
        self, expr: HirSubscript, tuple_type: HirTupleType
    ) -> ExpressionLoweringResult:
        if isinstance(expr.index, HirLiteral) and expr.index.kind == "int":
            return self._lower_static_tuple_subscript_value(
                expr, tuple_type, int(expr.index.value)
            )
        return self._lower_dynamic_tuple_subscript_value(expr, tuple_type)

    def _lower_static_tuple_subscript_value(
        self, expr: HirSubscript, tuple_type: HirTupleType, index: int
    ) -> ExpressionLoweringResult:
        if index < 0 or index >= len(tuple_type.elements):
            raise IndexError(f"tuple index {index} out of bounds")
        tuple_ptr = self._tuple_subscript_source_addr(expr)
        elem_addr = self._tuple_elem_addr(
            tuple_ptr, tuple_type.elements[index], index, "tuple_elem"
        )
        elem_val = self._current_func.new_var("subscript")
        elem_val.type = expr.resolved_type
        self._copy_callable_storage_abi(elem_val, elem_addr)
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.LOAD,
                dest=elem_val,
                lhs=MirOperand(kind="var", value=elem_addr),
            )
        )
        return elem_val, expr.resolved_type

    def _lower_dynamic_tuple_subscript_value(
        self, expr: HirSubscript, tuple_type: HirTupleType
    ) -> ExpressionLoweringResult:
        if not tuple_type.elements:
            raise TypeError("cannot dynamically index empty tuple")
        tuple_ptr = self._tuple_subscript_source_addr(expr)
        index_var, _ = self._lower_expr(expr.index)
        result_type = self._canonical_type(expr.resolved_type)
        result_callable_storage_abi = (
            self._dynamic_tuple_subscript_callable_storage_abi(
                tuple_ptr,
                tuple_type,
                result_type,
            )
        )
        result_metadata = self._project_dynamic_tuple_subscript_metadata(
            result_callable_storage_abi
        )

        result_slot = self._current_func.new_var("tuple_dyn_result_addr")
        result_slot.type = result_type
        result_slot.callable_storage_abi = result_callable_storage_abi
        self._apply_projected_callable_storage_metadata(
            result_slot, result_type, result_metadata
        )
        self._current_block.instructions.append(
            MirInstr(opcode=Opcode.ALLOCA, dest=result_slot)
        )

        merge_block = self._current_func.new_block("tuple_dyn_merge")
        cases = [
            self._current_func.new_block(f"tuple_dyn_case{idx}")
            for idx, _ in enumerate(tuple_type.elements)
        ]
        trap_block = self._current_func.new_block("tuple_dyn_oob")

        self._emit_tuple_index_dispatch(index_var, cases, trap_block)

        for idx, elem_type in enumerate(tuple_type.elements):
            self._current_block = cases[idx]
            elem_addr = self._tuple_elem_addr(
                tuple_ptr, elem_type, idx, "tuple_dyn_elem"
            )
            elem_val = self._current_func.new_var("tuple_dyn_value")
            elem_val.type = elem_type
            self._copy_callable_storage_abi(elem_val, elem_addr)
            self._current_block.instructions.append(
                MirInstr(
                    opcode=Opcode.LOAD,
                    dest=elem_val,
                    lhs=MirOperand(kind="var", value=elem_addr),
                )
            )
            value_to_store = self._coerce_tuple_iter_value(
                elem_val, elem_type, result_type
            )
            self._current_block.instructions.append(
                MirInstr(
                    opcode=Opcode.STORE,
                    lhs=MirOperand(kind="var", value=value_to_store),
                    rhs=MirOperand(kind="var", value=result_slot),
                )
            )
            self._current_block.terminator = MirInstr(
                opcode=Opcode.BR,
                lhs=MirOperand(kind="const", value=merge_block.label),
            )

        self._current_block = trap_block
        self._current_block.instructions.append(MirInstr(opcode=Opcode.TRAP))

        self._current_block = merge_block
        result_var = self._current_func.new_var("tuple_dyn_result")
        result_var.type = result_type
        self._copy_callable_storage_abi(result_var, result_slot)
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.LOAD,
                dest=result_var,
                lhs=MirOperand(kind="var", value=result_slot),
            )
        )
        return result_var, expr.resolved_type

    def _dynamic_tuple_subscript_callable_storage_abi(
        self,
        tuple_ptr: MirVar,
        tuple_type: HirTupleType,
        result_type: HirType,
    ) -> CallableStorageAbi | None:
        tuple_callable_storage_abi = tuple_ptr.callable_storage_abi
        if (
            tuple_callable_storage_abi is None
            or tuple_callable_storage_abi.kind != "tuple"
            or not self._callable_storage_has_child_coverage(
                tuple_callable_storage_abi, "tuple", len(tuple_type.elements)
            )
        ):
            return None
        result_type = self._canonical_type(result_type)
        child_abis = []
        for index, elem_type in enumerate(tuple_type.elements):
            if not self._types_match(elem_type, result_type):
                return None
            child_abis.append(
                self._tuple_child_callable_storage_abi(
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
        self, callable_storage_abi: CallableStorageAbi | None
    ) -> CallableStorageMetadata:
        return project_callable_storage_fields_for_abi(callable_storage_abi)

    def _tuple_subscript_source_addr(self, expr: HirSubscript) -> MirVar:
        narrowed = self._match_narrowed_expr_var(expr.obj)
        if narrowed is not None:
            return narrowed
        if self._is_lowerable_lvalue_expr(expr.obj):
            return self._lower_lvalue_addr(expr.obj)
        value, value_type = self._lower_expr(expr.obj)
        if value.is_address_value:
            return value
        slot = self._current_func.new_var("tuple_subscript_tmp")
        slot.type = value_type or expr.obj.resolved_type
        self._copy_callable_storage_abi(slot, value)
        self._current_block.instructions.append(
            MirInstr(opcode=Opcode.ALLOCA, dest=slot)
        )
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.STORE,
                lhs=MirOperand(kind="var", value=value),
                rhs=MirOperand(kind="var", value=slot),
            )
        )
        return slot

    def _lower_dynamic_tuple_subscript_addr(
        self, expr: HirSubscript, tuple_type: HirTupleType
    ) -> MirVar:
        elem_type = self._homogeneous_tuple_lvalue_type(tuple_type)
        if elem_type is None:
            raise TypeError(
                "dynamic tuple ref/cref lvalue requires a non-empty homogeneous tuple"
            )

        tuple_ptr = self._lower_lvalue_addr(expr.obj)
        index_var, _ = self._lower_expr(expr.index)
        result_callable_storage_abi = (
            self._dynamic_tuple_subscript_callable_storage_abi(
                tuple_ptr,
                tuple_type,
                elem_type,
            )
        )
        result_metadata = self._project_dynamic_tuple_subscript_metadata(
            result_callable_storage_abi
        )

        addr_slot = self._current_func.new_var("tuple_dyn_addr_slot")
        addr_slot.type = HirRefType(inner=elem_type)
        addr_slot.callable_storage_abi = result_callable_storage_abi
        self._apply_projected_callable_storage_metadata(
            addr_slot, elem_type, result_metadata
        )
        self._current_block.instructions.append(
            MirInstr(opcode=Opcode.ALLOCA, dest=addr_slot)
        )

        merge_block = self._current_func.new_block("tuple_dyn_addr_merge")
        cases = [
            self._current_func.new_block(f"tuple_dyn_addr_case{idx}")
            for idx, _ in enumerate(tuple_type.elements)
        ]
        trap_block = self._current_func.new_block("tuple_dyn_addr_oob")

        self._emit_tuple_index_dispatch(index_var, cases, trap_block)

        for idx, case_block in enumerate(cases):
            self._current_block = case_block
            elem_addr = self._tuple_elem_addr(
                tuple_ptr, elem_type, idx, "tuple_dyn_addr_elem"
            )
            self._current_block.instructions.append(
                MirInstr(
                    opcode=Opcode.STORE,
                    lhs=MirOperand(kind="var", value=elem_addr),
                    rhs=MirOperand(kind="var", value=addr_slot),
                )
            )
            self._current_block.terminator = MirInstr(
                opcode=Opcode.BR,
                lhs=MirOperand(kind="const", value=merge_block.label),
            )

        self._current_block = trap_block
        self._current_block.instructions.append(MirInstr(opcode=Opcode.TRAP))

        self._current_block = merge_block
        result_var = self._current_func.new_var("tuple_dyn_addr")
        result_var.type = HirRefType(inner=elem_type)
        self._copy_callable_storage_abi(result_var, addr_slot)
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.LOAD,
                dest=result_var,
                lhs=MirOperand(kind="var", value=addr_slot),
            )
        )
        return result_var

    def _emit_tuple_index_dispatch(
        self,
        index_var: MirVar,
        cases: list[MirBasicBlock],
        trap_block: MirBasicBlock,
    ) -> None:
        int64_type = HirPrimitiveType(kind=PrimitiveKind.INT64)
        for idx, case_block in enumerate(cases):
            next_block = (
                self._current_func.new_block(f"tuple_dyn_check{idx + 1}")
                if idx + 1 < len(cases)
                else trap_block
            )
            is_match = self._current_func.new_var("tuple_dyn_is_index")
            is_match.type = HirPrimitiveType(kind=PrimitiveKind.BOOL)
            self._current_block.instructions.append(
                MirInstr(
                    opcode=Opcode.CMP_EQ,
                    dest=is_match,
                    lhs=MirOperand(kind="var", value=index_var),
                    rhs=MirOperand(kind="const", value=idx, type=int64_type),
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

    def _tuple_elem_addr(
        self, tuple_ptr: MirVar, elem_type: HirType, index: int, name: str
    ) -> MirVar:
        elem_addr = self._current_func.new_var(name)
        elem_addr.type = elem_type
        tuple_callable_storage_abi = tuple_ptr.callable_storage_abi
        elem_addr.callable_storage_abi = None
        if tuple_callable_storage_abi is not None:
            elem_addr.callable_storage_abi = self._tuple_child_callable_storage_abi(
                tuple_callable_storage_abi, index
            )
        elem_metadata = self._project_tuple_element_callable_metadata(
            tuple_ptr, index, tuple_callable_storage_abi
        )
        self._apply_projected_callable_storage_metadata(
            elem_addr, elem_type, elem_metadata
        )
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.GEP,
                dest=elem_addr,
                lhs=MirOperand(kind="var", value=tuple_ptr),
                rhs=MirOperand(kind="const", value=index),
            )
        )
        return elem_addr

    def _homogeneous_tuple_lvalue_type(
        self, tuple_type: HirTupleType
    ) -> HirType | None:
        if not tuple_type.elements:
            return None
        elem_type = self._canonical_type(tuple_type.elements[0])
        for other_type in tuple_type.elements[1:]:
            if not self._types_match(elem_type, other_type):
                return None
        return elem_type
