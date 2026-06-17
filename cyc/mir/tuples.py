"""MIR lowering helpers for tuple-specific operations."""

from __future__ import annotations

from cyc.hir.nodes import (
    HirBinOp,
    HirDictType,
    HirExpression,
    HirFuncType,
    HirListType,
    HirLiteral,
    HirPrimitiveType,
    HirRefType,
    HirSubscript,
    HirTupleType,
    HirType,
    HirVariantType,
    PrimitiveKind,
)
from cyc.mir.ir import MirInstr, MirOperand, MirVar, Opcode


class TupleLoweringMixin:
    """Lower tuple operations that need tuple-aware control flow."""

    def _is_tuple_comparison_expr(self, expr: HirBinOp) -> bool:
        return (
            expr.op in ("==", "!=", "<", "<=", ">", ">=")
            and (
                isinstance(self._canonical_type(getattr(expr.left, "resolved_type", None)), HirTupleType)
                or isinstance(self._canonical_type(getattr(expr.right, "resolved_type", None)), HirTupleType)
            )
        )

    def _lower_tuple_comparison_expr(self, expr: HirBinOp):
        left_type = self._canonical_type(expr.left.resolved_type)
        right_type = self._canonical_type(expr.right.resolved_type)
        if not isinstance(left_type, HirTupleType) or not isinstance(right_type, HirTupleType):
            raise TypeError(f"tuple comparison expects tuple operands, got {left_type} and {right_type}")
        if len(left_type.elements) != len(right_type.elements):
            raise TypeError(f"tuple comparison expects equal arity, got {left_type} and {right_type}")

        if not left_type.elements:
            return self._lower_empty_tuple_comparison(expr)

        left_ptr = self._lower_tuple_operand_addr(expr.left)
        right_ptr = self._lower_tuple_operand_addr(expr.right)
        equal = self._lower_tuple_all_equal(left_ptr, right_ptr, left_type, right_type)

        if expr.op == "==":
            return equal, expr.resolved_type
        if expr.op == "!=":
            return self._not_bool_var(equal, expr.resolved_type, "tuple_ne"), expr.resolved_type

        less = self._lower_tuple_less_than(left_ptr, right_ptr, left_type, right_type)
        if expr.op == "<":
            return less, expr.resolved_type
        if expr.op == "<=":
            return self._or_bool_vars(less, equal, "tuple_le"), expr.resolved_type

        greater = self._lower_tuple_less_than(right_ptr, left_ptr, right_type, left_type)
        if expr.op == ">":
            return greater, expr.resolved_type
        return self._or_bool_vars(greater, equal, "tuple_ge"), expr.resolved_type

    def _lower_tuple_equality_expr(self, expr: HirBinOp):
        return self._lower_tuple_comparison_expr(expr)

    def _lower_empty_tuple_comparison(self, expr: HirBinOp):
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
        for idx, (left_elem_type, right_elem_type) in enumerate(zip(left_type.elements, right_type.elements)):
            elem_equal = self._lower_tuple_elem_comparison(left_ptr, right_ptr, left_elem_type, right_elem_type, idx, Opcode.CMP_EQ, "tuple_eq_elem")
            equal = elem_equal if equal is None else self._and_bool_vars(equal, elem_equal, "tuple_eq_acc")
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
        for idx, (left_elem_type, right_elem_type) in enumerate(zip(left_type.elements, right_type.elements)):
            elem_less = self._lower_tuple_elem_comparison(left_ptr, right_ptr, left_elem_type, right_elem_type, idx, Opcode.CMP_LT, "tuple_lt_elem")
            prefix_and_less = self._and_bool_vars(equal_prefix, elem_less, "tuple_lt_case")
            result = self._or_bool_vars(result, prefix_and_less, "tuple_lt_acc")
            elem_equal = self._lower_tuple_elem_comparison(left_ptr, right_ptr, left_elem_type, right_elem_type, idx, Opcode.CMP_EQ, "tuple_lt_eq_elem")
            equal_prefix = self._and_bool_vars(equal_prefix, elem_equal, "tuple_lt_next_prefix")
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
        return self._lower_tuple_elem_comparison(left_ptr, right_ptr, left_elem_type, right_elem_type, index, Opcode.CMP_EQ, "tuple_eq_elem")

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
        left_addr = self._tuple_elem_addr(left_ptr, left_elem_type, index, "tuple_eq_left_addr")
        right_addr = self._tuple_elem_addr(right_ptr, right_elem_type, index, "tuple_eq_right_addr")
        left_value = self._load_tuple_equality_elem(left_addr, left_elem_type, "tuple_eq_left")
        right_value = self._load_tuple_equality_elem(right_addr, right_elem_type, "tuple_eq_right")
        elem_result = self._current_func.new_var(name)
        elem_result.type = HirPrimitiveType(kind=PrimitiveKind.BOOL)
        self._current_block.instructions.append(MirInstr(
            opcode=opcode,
            dest=elem_result,
            lhs=MirOperand(kind="var", value=left_value),
            rhs=MirOperand(kind="var", value=right_value),
        ))
        return elem_result

    def _load_tuple_equality_elem(self, addr: MirVar, typ: HirType, name: str) -> MirVar:
        value = self._current_func.new_var(name)
        value.type = typ
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.LOAD,
            dest=value,
            lhs=MirOperand(kind="var", value=addr),
        ))
        return value

    def _and_bool_vars(self, left: MirVar, right: MirVar, name: str) -> MirVar:
        result = self._current_func.new_var(name)
        result.type = HirPrimitiveType(kind=PrimitiveKind.BOOL)
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.AND,
            dest=result,
            lhs=MirOperand(kind="var", value=left),
            rhs=MirOperand(kind="var", value=right),
        ))
        return result

    def _or_bool_vars(self, left: MirVar, right: MirVar, name: str) -> MirVar:
        result = self._current_func.new_var(name)
        result.type = HirPrimitiveType(kind=PrimitiveKind.BOOL)
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.OR,
            dest=result,
            lhs=MirOperand(kind="var", value=left),
            rhs=MirOperand(kind="var", value=right),
        ))
        return result

    def _not_bool_var(self, value: MirVar, result_type, name: str) -> MirVar:
        result = self._current_func.new_var(name)
        result.type = result_type
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.CMP_EQ,
            dest=result,
            lhs=MirOperand(kind="var", value=value),
            rhs=MirOperand(kind="const", value=0, type=HirPrimitiveType(kind=PrimitiveKind.BOOL)),
        ))
        return result

    def _const_bool_var(self, value: bool, name: str) -> MirVar:
        bool_type = HirPrimitiveType(kind=PrimitiveKind.BOOL)
        result = self._current_func.new_var(name)
        result.type = bool_type
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.ADD,
            dest=result,
            lhs=MirOperand(kind="const", value=1 if value else 0, type=bool_type),
            rhs=MirOperand(kind="const", value=0, type=bool_type),
        ))
        return result

    def _lower_tuple_subscript_value(self, expr: HirSubscript, tuple_type: HirTupleType):
        if isinstance(expr.index, HirLiteral) and expr.index.kind == "int":
            return self._lower_static_tuple_subscript_value(expr, tuple_type, int(expr.index.value))
        return self._lower_dynamic_tuple_subscript_value(expr, tuple_type)

    def _lower_static_tuple_subscript_value(self, expr: HirSubscript, tuple_type: HirTupleType, index: int):
        if index < 0 or index >= len(tuple_type.elements):
            raise IndexError(f"tuple index {index} out of bounds")
        tuple_ptr = self._tuple_subscript_source_addr(expr)
        elem_addr = self._tuple_elem_addr(tuple_ptr, tuple_type.elements[index], index, "tuple_elem")
        elem_val = self._current_func.new_var("subscript")
        elem_val.type = expr.resolved_type
        tuple_elem_callable_abis = getattr(tuple_ptr, "tuple_elem_callable_abis", None)
        if tuple_elem_callable_abis is not None and index < len(tuple_elem_callable_abis):
            elem_val.callable_abi = tuple_elem_callable_abis[index]
        tuple_elem_list_elem_callable_abis = getattr(tuple_ptr, "tuple_elem_list_elem_callable_abis", None)
        if (
            tuple_elem_list_elem_callable_abis is not None
            and index < len(tuple_elem_list_elem_callable_abis)
            and tuple_elem_list_elem_callable_abis[index] == "clean"
        ):
            elem_val.list_elem_callable_abi = "clean"
        tuple_elem_tuple_elem_callable_abis = getattr(tuple_ptr, "tuple_elem_tuple_elem_callable_abis", None)
        if (
            tuple_elem_tuple_elem_callable_abis is not None
            and index < len(tuple_elem_tuple_elem_callable_abis)
            and tuple_elem_tuple_elem_callable_abis[index] is not None
        ):
            elem_val.tuple_elem_callable_abis = tuple_elem_tuple_elem_callable_abis[index]
        tuple_elem_dict_value_callable_abis = getattr(tuple_ptr, "tuple_elem_dict_value_callable_abis", None)
        if (
            tuple_elem_dict_value_callable_abis is not None
            and index < len(tuple_elem_dict_value_callable_abis)
            and tuple_elem_dict_value_callable_abis[index] == "clean"
        ):
            self._apply_dict_container_callable_metadata(elem_val, expr.resolved_type)
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.LOAD,
            dest=elem_val,
            lhs=MirOperand(kind="var", value=elem_addr),
        ))
        return elem_val, expr.resolved_type

    def _lower_dynamic_tuple_subscript_value(self, expr: HirSubscript, tuple_type: HirTupleType):
        if not tuple_type.elements:
            raise TypeError("cannot dynamically index empty tuple")
        tuple_ptr = self._tuple_subscript_source_addr(expr)
        index_var, _ = self._lower_expr(expr.index)
        result_type = self._canonical_type(expr.resolved_type)
        result_callable_abi = self._dynamic_tuple_subscript_callable_abi(tuple_ptr, tuple_type, result_type)
        result_list_elem_callable_abi = self._dynamic_tuple_subscript_list_elem_callable_abi(tuple_ptr, tuple_type, result_type)
        result_dict_value_callable_abi = self._dynamic_tuple_subscript_dict_value_callable_abi(tuple_ptr, tuple_type, result_type)
        result_dict_value_list_elem_callable_abi = (
            self._dynamic_tuple_subscript_dict_value_list_elem_callable_abi(tuple_ptr, tuple_type, result_type)
        )
        result_dict_value_tuple_elem_callable_abis = (
            self._dynamic_tuple_subscript_dict_value_tuple_elem_callable_abis(tuple_ptr, tuple_type, result_type)
        )
        result_dict_value_tuple_elem_list_elem_callable_abis = (
            self._dynamic_tuple_subscript_dict_value_tuple_elem_list_elem_callable_abis(tuple_ptr, tuple_type, result_type)
        )
        result_dict_value_tuple_elem_tuple_elem_callable_abis = (
            self._dynamic_tuple_subscript_dict_value_tuple_elem_tuple_elem_callable_abis(tuple_ptr, tuple_type, result_type)
        )
        result_dict_value_tuple_elem_dict_value_callable_abis = (
            self._dynamic_tuple_subscript_dict_value_tuple_elem_dict_value_callable_abis(tuple_ptr, tuple_type, result_type)
        )

        result_slot = self._current_func.new_var("tuple_dyn_result_addr")
        result_slot.type = result_type
        result_slot.callable_abi = result_callable_abi
        result_slot.list_elem_callable_abi = result_list_elem_callable_abi
        result_slot.dict_value_callable_abi = result_dict_value_callable_abi
        result_slot.dict_value_list_elem_callable_abi = result_dict_value_list_elem_callable_abi
        result_slot.dict_value_tuple_elem_callable_abis = result_dict_value_tuple_elem_callable_abis
        result_slot.dict_value_tuple_elem_list_elem_callable_abis = result_dict_value_tuple_elem_list_elem_callable_abis
        result_slot.dict_value_tuple_elem_tuple_elem_callable_abis = result_dict_value_tuple_elem_tuple_elem_callable_abis
        result_slot.dict_value_tuple_elem_dict_value_callable_abis = result_dict_value_tuple_elem_dict_value_callable_abis
        self._current_block.instructions.append(MirInstr(opcode=Opcode.ALLOCA, dest=result_slot))

        merge_block = self._current_func.new_block("tuple_dyn_merge")
        cases = [self._current_func.new_block(f"tuple_dyn_case{idx}") for idx, _ in enumerate(tuple_type.elements)]
        trap_block = self._current_func.new_block("tuple_dyn_oob")

        self._emit_tuple_index_dispatch(index_var, cases, trap_block)

        for idx, elem_type in enumerate(tuple_type.elements):
            self._current_block = cases[idx]
            elem_addr = self._tuple_elem_addr(tuple_ptr, elem_type, idx, "tuple_dyn_elem")
            elem_val = self._current_func.new_var("tuple_dyn_value")
            elem_val.type = elem_type
            elem_val.callable_abi = getattr(elem_addr, "callable_abi", None)
            elem_val.list_elem_callable_abi = getattr(elem_addr, "list_elem_callable_abi", None)
            elem_val.dict_value_callable_abi = getattr(elem_addr, "dict_value_callable_abi", None)
            elem_val.dict_value_list_elem_callable_abi = getattr(elem_addr, "dict_value_list_elem_callable_abi", None)
            elem_val.dict_value_tuple_elem_callable_abis = getattr(elem_addr, "dict_value_tuple_elem_callable_abis", None)
            elem_val.dict_value_tuple_elem_list_elem_callable_abis = getattr(elem_addr, "dict_value_tuple_elem_list_elem_callable_abis", None)
            elem_val.dict_value_tuple_elem_tuple_elem_callable_abis = getattr(elem_addr, "dict_value_tuple_elem_tuple_elem_callable_abis", None)
            elem_val.dict_value_tuple_elem_dict_value_callable_abis = getattr(elem_addr, "dict_value_tuple_elem_dict_value_callable_abis", None)
            elem_val.tuple_elem_callable_abis = getattr(elem_addr, "tuple_elem_callable_abis", None)
            elem_val.tuple_elem_list_elem_callable_abis = getattr(elem_addr, "tuple_elem_list_elem_callable_abis", None)
            elem_val.tuple_elem_tuple_elem_callable_abis = getattr(elem_addr, "tuple_elem_tuple_elem_callable_abis", None)
            elem_val.tuple_elem_dict_value_callable_abis = getattr(elem_addr, "tuple_elem_dict_value_callable_abis", None)
            self._current_block.instructions.append(MirInstr(
                opcode=Opcode.LOAD,
                dest=elem_val,
                lhs=MirOperand(kind="var", value=elem_addr),
            ))
            value_to_store = self._coerce_tuple_iter_value(elem_val, elem_type, result_type)
            self._current_block.instructions.append(MirInstr(
                opcode=Opcode.STORE,
                lhs=MirOperand(kind="var", value=value_to_store),
                rhs=MirOperand(kind="var", value=result_slot),
            ))
            self._current_block.terminator = MirInstr(
                opcode=Opcode.BR,
                lhs=MirOperand(kind="const", value=merge_block.label),
            )

        self._current_block = trap_block
        self._current_block.instructions.append(MirInstr(opcode=Opcode.TRAP))

        self._current_block = merge_block
        result_var = self._current_func.new_var("tuple_dyn_result")
        result_var.type = result_type
        result_var.callable_abi = result_callable_abi
        result_var.list_elem_callable_abi = result_list_elem_callable_abi
        result_var.dict_value_callable_abi = result_dict_value_callable_abi
        result_var.dict_value_list_elem_callable_abi = result_dict_value_list_elem_callable_abi
        result_var.dict_value_tuple_elem_callable_abis = result_dict_value_tuple_elem_callable_abis
        result_var.dict_value_tuple_elem_list_elem_callable_abis = result_dict_value_tuple_elem_list_elem_callable_abis
        result_var.dict_value_tuple_elem_tuple_elem_callable_abis = result_dict_value_tuple_elem_tuple_elem_callable_abis
        result_var.dict_value_tuple_elem_dict_value_callable_abis = result_dict_value_tuple_elem_dict_value_callable_abis
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.LOAD,
            dest=result_var,
            lhs=MirOperand(kind="var", value=result_slot),
        ))
        return result_var, expr.resolved_type

    def _dynamic_tuple_subscript_callable_abi(
        self,
        tuple_ptr: MirVar,
        tuple_type: HirTupleType,
        result_type: HirType,
    ) -> str | None:
        if not isinstance(self._canonical_type(result_type), HirFuncType):
            return None
        elem_callable_abis = getattr(tuple_ptr, "tuple_elem_callable_abis", None)
        if elem_callable_abis is None or len(elem_callable_abis) < len(tuple_type.elements):
            return None
        if all(elem_callable_abis[index] == "clean" for index in range(len(tuple_type.elements))):
            return "clean"
        return None

    def _dynamic_tuple_subscript_list_elem_callable_abi(
        self,
        tuple_ptr: MirVar,
        tuple_type: HirTupleType,
        result_type: HirType,
    ) -> str | None:
        result_type = self._canonical_type(result_type)
        if not (
            isinstance(result_type, HirListType)
            and isinstance(self._canonical_type(result_type.inner), HirFuncType)
        ):
            return None
        elem_list_abis = getattr(tuple_ptr, "tuple_elem_list_elem_callable_abis", None)
        if elem_list_abis is None or len(elem_list_abis) < len(tuple_type.elements):
            return None
        if all(elem_list_abis[index] == "clean" for index in range(len(tuple_type.elements))):
            return "clean"
        return None

    def _dynamic_tuple_subscript_dict_value_callable_abi(
        self,
        tuple_ptr: MirVar,
        tuple_type: HirTupleType,
        result_type: HirType,
    ) -> str | None:
        result_type = self._canonical_type(result_type)
        if not (
            isinstance(result_type, HirDictType)
            and isinstance(self._canonical_type(result_type.value), HirFuncType)
        ):
            return None
        elem_dict_abis = getattr(tuple_ptr, "tuple_elem_dict_value_callable_abis", None)
        if elem_dict_abis is None or len(elem_dict_abis) < len(tuple_type.elements):
            return None
        if all(elem_dict_abis[index] == "clean" for index in range(len(tuple_type.elements))):
            return "clean"
        return None

    def _tuple_dict_elements_all_clean(
        self,
        tuple_ptr: MirVar,
        tuple_type: HirTupleType,
    ) -> bool:
        elem_dict_abis = getattr(tuple_ptr, "tuple_elem_dict_value_callable_abis", None)
        return (
            elem_dict_abis is not None
            and len(elem_dict_abis) >= len(tuple_type.elements)
            and all(elem_dict_abis[index] == "clean" for index in range(len(tuple_type.elements)))
        )

    def _dynamic_tuple_subscript_dict_value_list_elem_callable_abi(
        self,
        tuple_ptr: MirVar,
        tuple_type: HirTupleType,
        result_type: HirType,
    ) -> str | None:
        result_type = self._canonical_type(result_type)
        if not isinstance(result_type, HirDictType):
            return None
        if not self._tuple_dict_elements_all_clean(tuple_ptr, tuple_type):
            return None
        return self._dict_value_list_elem_callable_abi_for_clean_signature(result_type)

    def _dynamic_tuple_subscript_dict_value_tuple_elem_callable_abis(
        self,
        tuple_ptr: MirVar,
        tuple_type: HirTupleType,
        result_type: HirType,
    ) -> tuple[str | None, ...] | None:
        result_type = self._canonical_type(result_type)
        if not isinstance(result_type, HirDictType):
            return None
        if not self._tuple_dict_elements_all_clean(tuple_ptr, tuple_type):
            return None
        return self._dict_value_tuple_callable_abis_for_clean_signature(result_type)

    def _dynamic_tuple_subscript_dict_value_tuple_elem_list_elem_callable_abis(
        self,
        tuple_ptr: MirVar,
        tuple_type: HirTupleType,
        result_type: HirType,
    ) -> tuple[str | None, ...] | None:
        result_type = self._canonical_type(result_type)
        if not isinstance(result_type, HirDictType):
            return None
        if not self._tuple_dict_elements_all_clean(tuple_ptr, tuple_type):
            return None
        return self._dict_value_tuple_list_elem_callable_abis_for_clean_signature(result_type)

    def _dynamic_tuple_subscript_dict_value_tuple_elem_tuple_elem_callable_abis(
        self,
        tuple_ptr: MirVar,
        tuple_type: HirTupleType,
        result_type: HirType,
    ) -> tuple[tuple[str | None, ...] | None, ...] | None:
        result_type = self._canonical_type(result_type)
        if not isinstance(result_type, HirDictType):
            return None
        if not self._tuple_dict_elements_all_clean(tuple_ptr, tuple_type):
            return None
        return self._dict_value_tuple_tuple_elem_callable_abis_for_clean_signature(result_type)

    def _dynamic_tuple_subscript_dict_value_tuple_elem_dict_value_callable_abis(
        self,
        tuple_ptr: MirVar,
        tuple_type: HirTupleType,
        result_type: HirType,
    ) -> tuple[str | None, ...] | None:
        result_type = self._canonical_type(result_type)
        if not isinstance(result_type, HirDictType):
            return None
        if not self._tuple_dict_elements_all_clean(tuple_ptr, tuple_type):
            return None
        return self._dict_value_tuple_dict_value_callable_abis_for_clean_signature(result_type)

    def _tuple_subscript_source_addr(self, expr: HirSubscript) -> MirVar:
        narrowed = self._match_narrowed_expr_var(expr.obj)
        if narrowed is not None:
            return narrowed
        if self._is_lowerable_lvalue_expr(expr.obj):
            return self._lower_lvalue_addr(expr.obj)
        value, value_type = self._lower_expr(expr.obj)
        if getattr(value, "_address_value", False):
            return value
        slot = self._current_func.new_var("tuple_subscript_tmp")
        slot.type = value_type or getattr(expr.obj, "resolved_type", None)
        slot.tuple_elem_callable_abis = getattr(value, "tuple_elem_callable_abis", None)
        slot.tuple_elem_list_elem_callable_abis = getattr(value, "tuple_elem_list_elem_callable_abis", None)
        slot.tuple_elem_tuple_elem_callable_abis = getattr(value, "tuple_elem_tuple_elem_callable_abis", None)
        slot.tuple_elem_dict_value_callable_abis = getattr(value, "tuple_elem_dict_value_callable_abis", None)
        self._current_block.instructions.append(MirInstr(opcode=Opcode.ALLOCA, dest=slot))
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.STORE,
            lhs=MirOperand(kind="var", value=value),
            rhs=MirOperand(kind="var", value=slot),
        ))
        return slot

    def _lower_dynamic_tuple_subscript_addr(self, expr: HirSubscript, tuple_type: HirTupleType) -> MirVar:
        elem_type = self._homogeneous_tuple_lvalue_type(tuple_type)
        if elem_type is None:
            raise TypeError("dynamic tuple ref/cref lvalue requires a non-empty homogeneous tuple")

        tuple_ptr = self._lower_lvalue_addr(expr.obj)
        index_var, _ = self._lower_expr(expr.index)

        addr_slot = self._current_func.new_var("tuple_dyn_addr_slot")
        addr_slot.type = HirRefType(inner=elem_type)
        self._current_block.instructions.append(MirInstr(opcode=Opcode.ALLOCA, dest=addr_slot))

        merge_block = self._current_func.new_block("tuple_dyn_addr_merge")
        cases = [self._current_func.new_block(f"tuple_dyn_addr_case{idx}") for idx, _ in enumerate(tuple_type.elements)]
        trap_block = self._current_func.new_block("tuple_dyn_addr_oob")

        self._emit_tuple_index_dispatch(index_var, cases, trap_block)

        for idx, case_block in enumerate(cases):
            self._current_block = case_block
            elem_addr = self._tuple_elem_addr(tuple_ptr, elem_type, idx, "tuple_dyn_addr_elem")
            self._current_block.instructions.append(MirInstr(
                opcode=Opcode.STORE,
                lhs=MirOperand(kind="var", value=elem_addr),
                rhs=MirOperand(kind="var", value=addr_slot),
            ))
            self._current_block.terminator = MirInstr(
                opcode=Opcode.BR,
                lhs=MirOperand(kind="const", value=merge_block.label),
            )

        self._current_block = trap_block
        self._current_block.instructions.append(MirInstr(opcode=Opcode.TRAP))

        self._current_block = merge_block
        result_var = self._current_func.new_var("tuple_dyn_addr")
        result_var.type = HirRefType(inner=elem_type)
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.LOAD,
            dest=result_var,
            lhs=MirOperand(kind="var", value=addr_slot),
        ))
        return result_var

    def _emit_tuple_index_dispatch(self, index_var: MirVar, cases: list, trap_block) -> None:
        int64_type = HirPrimitiveType(kind=PrimitiveKind.INT64)
        for idx, case_block in enumerate(cases):
            next_block = self._current_func.new_block(f"tuple_dyn_check{idx + 1}") if idx + 1 < len(cases) else trap_block
            is_match = self._current_func.new_var("tuple_dyn_is_index")
            is_match.type = HirPrimitiveType(kind=PrimitiveKind.BOOL)
            self._current_block.instructions.append(MirInstr(
                opcode=Opcode.CMP_EQ,
                dest=is_match,
                lhs=MirOperand(kind="var", value=index_var),
                rhs=MirOperand(kind="const", value=idx, type=int64_type),
            ))
            self._current_block.terminator = MirInstr(
                opcode=Opcode.BR_COND,
                lhs=MirOperand(kind="var", value=is_match),
                rhs=MirOperand(kind="const", value=(case_block.label, next_block.label)),
            )
            if idx + 1 < len(cases):
                self._current_block = next_block

    def _tuple_elem_addr(self, tuple_ptr: MirVar, elem_type: HirType, index: int, name: str) -> MirVar:
        elem_addr = self._current_func.new_var(name)
        elem_addr.type = elem_type
        tuple_elem_callable_abis = getattr(tuple_ptr, "tuple_elem_callable_abis", None)
        if tuple_elem_callable_abis is not None and index < len(tuple_elem_callable_abis):
            elem_addr.callable_abi = tuple_elem_callable_abis[index]
        tuple_elem_list_elem_callable_abis = getattr(tuple_ptr, "tuple_elem_list_elem_callable_abis", None)
        if (
            tuple_elem_list_elem_callable_abis is not None
            and index < len(tuple_elem_list_elem_callable_abis)
            and tuple_elem_list_elem_callable_abis[index] == "clean"
        ):
            elem_addr.list_elem_callable_abi = "clean"
        tuple_elem_tuple_elem_callable_abis = getattr(tuple_ptr, "tuple_elem_tuple_elem_callable_abis", None)
        if (
            tuple_elem_tuple_elem_callable_abis is not None
            and index < len(tuple_elem_tuple_elem_callable_abis)
            and tuple_elem_tuple_elem_callable_abis[index] is not None
        ):
            elem_addr.tuple_elem_callable_abis = tuple_elem_tuple_elem_callable_abis[index]
        tuple_elem_dict_value_callable_abis = getattr(tuple_ptr, "tuple_elem_dict_value_callable_abis", None)
        if (
            tuple_elem_dict_value_callable_abis is not None
            and index < len(tuple_elem_dict_value_callable_abis)
            and tuple_elem_dict_value_callable_abis[index] == "clean"
        ):
            self._apply_dict_container_callable_metadata(elem_addr, elem_type)
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.GEP,
            dest=elem_addr,
            lhs=MirOperand(kind="var", value=tuple_ptr),
            rhs=MirOperand(kind="const", value=index),
        ))
        return elem_addr

    def _homogeneous_tuple_lvalue_type(self, tuple_type: HirTupleType) -> HirType | None:
        if not tuple_type.elements:
            return None
        elem_type = self._canonical_type(tuple_type.elements[0])
        for other_type in tuple_type.elements[1:]:
            if not self._types_match(elem_type, other_type):
                return None
        return elem_type
