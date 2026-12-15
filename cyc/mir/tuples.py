"""MIR lowering helpers for tuple-specific operations."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import TYPE_CHECKING, overload, override

from cyc.hir.nodes import (
    HirBinOp,
    HirExpression,
    HirPrimitiveType,
    HirSubscript,
    HirTupleType,
    HirType,
    PrimitiveKind,
)
from cyc.mir.callable_storage_abi import CallableStorageAbi
from cyc.mir.expression_contract import ExpressionLoweringResult
from cyc.mir.expression_helper_contract import CallableStorageMetadata
from cyc.mir.ir import MirBasicBlock, MirFunction, MirInstr, MirOperand, MirVar, Opcode
from cyc.mir.tuple_contract import TupleLoweringHost
from cyc.mir.tuple_subscripts import TupleSubscriptLoweringMixin

__all__: list[str] = ["TupleLoweringMixin", "TupleLoweringOrchestrator"]


class TupleLoweringMixin(TupleSubscriptLoweringMixin):
    """Lower tuple operations that need tuple-aware control flow."""

    if TYPE_CHECKING:
        @property
        def _current_func(self) -> MirFunction: ...
        @property
        @override
        def _current_block(self) -> MirBasicBlock: ...
        @_current_block.setter
        @override
        def _current_block(self, value: MirBasicBlock) -> None: ...

        @overload
        def _canonical_type(self, typ: None) -> None: ...
        @overload
        def _canonical_type(self, typ: HirType) -> HirType: ...
        def _canonical_type(self, typ: HirType | None) -> HirType | None:
            _ = typ
            ...

        def _lower_expr(
            self, expression: HirExpression
        ) -> ExpressionLoweringResult:
            _ = expression
            raise NotImplementedError
        def _copy_callable_storage_abi(
            self, target: MirVar, source: MirVar
        ) -> None:
            _ = (target, source)
        def _is_lowerable_lvalue_expr(self, expr: HirExpression) -> bool:
            _ = expr
            raise NotImplementedError
        def _lower_lvalue_addr(self, expression: HirExpression) -> MirVar:
            _ = expression
            raise NotImplementedError
        def _tuple_child_callable_storage_abi(
            self, abi: CallableStorageAbi, index: int
        ) -> CallableStorageAbi | None:
            _ = (abi, index)
            ...
        def _project_tuple_element_callable_metadata(
            self,
            tuple_ptr: MirVar,
            index: int,
            tuple_callable_storage_abi: CallableStorageAbi | None,
        ) -> CallableStorageMetadata:
            _ = (tuple_ptr, index, tuple_callable_storage_abi)
            raise NotImplementedError
        def _apply_projected_callable_storage_metadata(
            self,
            target: MirVar,
            target_type: HirType | None,
            metadata: Mapping[str, object],
        ) -> None:
            _ = (target, target_type, metadata)
        def _types_match(self, left: HirType, right: HirType) -> bool:
            _ = (left, right)
            raise NotImplementedError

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

    def _lower_tuple_comparison_expr(
        self, expr: HirBinOp
    ) -> ExpressionLoweringResult:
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

    def _lower_tuple_equality_expr(
        self, expr: HirBinOp
    ) -> ExpressionLoweringResult:
        return self._lower_tuple_comparison_expr(expr)

    def _lower_empty_tuple_comparison(
        self, expr: HirBinOp
    ) -> ExpressionLoweringResult:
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
        if equal is None:
            raise AssertionError("non-empty tuple comparison produced no result")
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

    def _lower_tuple_operand_addr(
        self, expr: HirExpression
    ) -> MirVar:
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

    def _and_bool_vars(
        self, left: MirVar, right: MirVar, name: str
    ) -> MirVar:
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

    def _or_bool_vars(
        self, left: MirVar, right: MirVar, name: str
    ) -> MirVar:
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
        self,
        value: MirVar,
        result_type: HirType | None,
        name: str,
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

    def _tuple_elem_addr(
        self,
        tuple_ptr: MirVar,
        elem_type: HirType,
        index: int,
        name: str,
    ) -> MirVar:
        elem_addr = self._current_func.new_var(name)
        elem_addr.type = elem_type
        tuple_callable_storage_abi = tuple_ptr.callable_storage_abi
        if (
            isinstance(tuple_callable_storage_abi, CallableStorageAbi)
            and tuple_callable_storage_abi.kind == "ref"
        ):
            tuple_callable_storage_abi = tuple_callable_storage_abi.child("ref")
        elif tuple_callable_storage_abi is None and isinstance(
            tuple_ptr.ref_inner_callable_storage_abi, CallableStorageAbi
        ):
            tuple_callable_storage_abi = tuple_ptr.ref_inner_callable_storage_abi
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


@dataclass(slots=True)
class TupleLoweringOrchestrator(TupleLoweringMixin):
    """Own tuple comparison/subscript lowering and forward narrow host capabilities."""

    host: TupleLoweringHost

    def const_bool_var(self, value: bool, name: str) -> MirVar:
        """Build a boolean constant used in tuple comparison."""

        return self._const_bool_var(value, name)

    def and_bool_vars(self, left: MirVar, right: MirVar, name: str) -> MirVar:
        """Combine boolean AND results for tuple comparison."""

        return self._and_bool_vars(left, right, name)

    def or_bool_vars(self, left: MirVar, right: MirVar, name: str) -> MirVar:
        """Combine boolean OR results for tuple comparison."""

        return self._or_bool_vars(left, right, name)

    def lower_tuple_operand_addr(self, expr: HirExpression) -> MirVar:
        """Obtain the address of a tuple comparison operand."""

        return self._lower_tuple_operand_addr(expr)

    def load_tuple_equality_elem(
        self,
        elem_addr: MirVar,
        elem_type: HirType,
        name: str,
    ) -> MirVar:
        """Load an element value for tuple equality comparison."""

        return self._load_tuple_equality_elem(elem_addr, elem_type, name)

    @property
    @override
    def _current_func(self) -> MirFunction:
        return self.host._current_func  # pyright: ignore[reportPrivateUsage]  # Narrow host contract

    @property
    @override
    def _current_block(self) -> MirBasicBlock:
        return self.host._current_block  # pyright: ignore[reportPrivateUsage]  # Narrow host contract

    @_current_block.setter
    @override
    def _current_block(self, value: MirBasicBlock) -> None:
        self.host._current_block = value  # pyright: ignore[reportPrivateUsage]  # Narrow host contract

    @overload
    def _canonical_type(self, typ: None) -> None: ...

    @overload
    def _canonical_type(self, typ: HirType) -> HirType: ...

    @override
    def _canonical_type(self, typ: HirType | None) -> HirType | None:
        # Access the root's type normalization capability via the narrow host contract.
        return self.host._canonical_type(typ)  # pyright: ignore[reportPrivateUsage]  # Narrow interface

    @override
    def _is_lowerable_lvalue_expr(self, expr: HirExpression) -> bool:
        # Query lvalue capability via the narrow host contract.
        host = self.host
        # Narrow interface.
        lowerable = host._is_lowerable_lvalue_expr  # pyright: ignore[reportPrivateUsage]
        return lowerable(expr)

    @override
    def _lower_lvalue_addr(self, expression: HirExpression) -> MirVar:
        # Materialize lvalue address via the narrow host contract.
        host = self.host
        # Narrow interface.
        lower_addr = host._lower_lvalue_addr  # pyright: ignore[reportPrivateUsage]
        return lower_addr(expression)

    def _match_narrowed_expr_var(self, expr: HirExpression) -> MirVar | None:
        # Query narrowing result via the narrow host contract.
        host = self.host
        # Narrow interface.
        match_narrowed = host._match_narrowed_expr_var  # pyright: ignore[reportPrivateUsage]
        return match_narrowed(expr)

    @override
    def _types_match(self, left: HirType, right: HirType) -> bool:
        host = self.host
        return host._types_match(left, right)  # pyright: ignore[reportPrivateUsage]  # Narrow interface

    def _callable_storage_has_child_coverage(
        self,
        abi: CallableStorageAbi,
        kind: str,
        count: int,
    ) -> bool:
        # Narrow host contract.
        host = self.host
        # Narrow interface.
        coverage = host._callable_storage_has_child_coverage  # pyright: ignore[reportPrivateUsage]
        return coverage(abi, kind, count)

    @override
    def _tuple_child_callable_storage_abi(
        self,
        abi: CallableStorageAbi,
        index: int,
    ) -> CallableStorageAbi | None:
        # Narrow host contract.
        host = self.host
        # Narrow interface.
        fn = host._tuple_child_callable_storage_abi  # pyright: ignore[reportPrivateUsage]
        return fn(abi, index)

    def _coerce_tuple_iter_value(
        self,
        value: MirVar,
        value_type: HirType,
        target_type: HirType | None,
    ) -> MirVar:
        # Narrow host contract.
        host = self.host
        # Narrow interface.
        fn = host._coerce_tuple_iter_value  # pyright: ignore[reportPrivateUsage]
        return fn(value, value_type, target_type)

    @override
    def _project_tuple_element_callable_metadata(
        self,
        tuple_ptr: MirVar,
        index: int,
        tuple_callable_storage_abi: CallableStorageAbi | None,
    ) -> CallableStorageMetadata:
        # Narrow host contract.
        host = self.host
        # Narrow interface.
        fn = host._project_tuple_element_callable_metadata  # pyright: ignore[reportPrivateUsage]
        return fn(
            tuple_ptr,
            index,
            tuple_callable_storage_abi,
        )

    @override
    def _apply_projected_callable_storage_metadata(
        self,
        target: MirVar,
        target_type: HirType | None,
        metadata: Mapping[str, object],
    ) -> None:
        # Narrow host contract.
        host = self.host
        # Narrow interface.
        fn = host._apply_projected_callable_storage_metadata  # pyright: ignore[reportPrivateUsage]
        fn(
            target,
            target_type,
            metadata,
        )

    @override
    def _lower_expr(
        self,
        expression: HirExpression,
    ) -> ExpressionLoweringResult:
        # Narrow host contract.
        host = self.host
        # Narrow interface.
        fn = host._lower_expr  # pyright: ignore[reportPrivateUsage]
        return fn(expression)

    @override
    def _copy_callable_storage_abi(self, target: MirVar, source: MirVar) -> None:
        # Narrow host contract.
        host = self.host
        # Narrow interface.
        fn = host._copy_callable_storage_abi  # pyright: ignore[reportPrivateUsage]
        fn(target, source)

    def is_comparison(self, expr: HirBinOp) -> bool:
        """Return whether the expression should be handled by tuple comparison lowering."""

        return self._is_tuple_comparison_expr(expr)

    def lower_comparison(self, expr: HirBinOp) -> ExpressionLoweringResult:
        """Lower a tuple comparison."""

        return self._lower_tuple_comparison_expr(expr)

    def lower_subscript_value(
        self,
        expr: HirSubscript,
        tuple_type: HirTupleType,
    ) -> ExpressionLoweringResult:
        """Lower a tuple value subscript."""

        return self._lower_tuple_subscript_value(expr, tuple_type)

    def lower_dynamic_subscript_addr(
        self,
        expr: HirSubscript,
        tuple_type: HirTupleType,
    ) -> MirVar:
        """Lower a tuple dynamic lvalue subscript."""

        return self._lower_dynamic_tuple_subscript_addr(expr, tuple_type)

    def tuple_elem_addr(
        self,
        tuple_ptr: MirVar,
        elem_type: HirType,
        index: int,
        name: str,
    ) -> MirVar:
        """Project a tuple element address."""

        return self._tuple_elem_addr(tuple_ptr, elem_type, index, name)

    def homogeneous_lvalue_type(
        self,
        tuple_type: HirTupleType,
    ) -> HirType | None:
        """Return the homogeneous element type usable for a dynamic lvalue subscript."""

        return self._homogeneous_tuple_lvalue_type(tuple_type)
