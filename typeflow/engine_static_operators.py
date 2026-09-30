"""TypeFlow static operator result responsibilities."""

from __future__ import annotations

__all__ = ["StaticOperators"]

import math
from typing import Protocol, TypeGuard

from typeflow.classes import ClassDef
from typeflow.domain import (
    UNKNOWN_CONST,
    AbstractValue,
    TypeSet,
)
from typeflow.engine_constants import (
    BOOL_PRIMITIVE,
    FLOAT_PRIMITIVES,
    INTEGER_LIKE_PRIMITIVES,
    INTEGER_PRIMITIVES,
)
from typeflow.engine_helpers import (
    unary_operator_method_name,
)
from typeflow.engine_model import TypeFlowError
from typeflow.functions import FunctionDef
from typeflow.types import (
    TypeKey,
    TypeKind,
    parse_type,
    type_members_from_storage_type,
)


def _ordered_const_result(op: str, left: object, right: object) -> object:
    """计算已确认可比较的静态常量关系。"""

    if isinstance(left, (int, float)) and isinstance(right, (int, float)):
        if op == "<":
            return left < right
        if op == "<=":
            return left <= right
        if op == ">":
            return left > right
        if op == ">=":
            return left >= right
    if isinstance(left, str) and isinstance(right, str):
        if op == "<":
            return left < right
        if op == "<=":
            return left <= right
        if op == ">":
            return left > right
        if op == ">=":
            return left >= right
    return UNKNOWN_CONST


class _StaticOperatorsHost(Protocol):
    """static operator result analysis 所需的最小宿主协作契约。"""

    max_variant_members: int

    def _single_container_element_storage(
        self, value: AbstractValue, kind: TypeKind
    ) -> str | None: ...

    def _is_ref_like_type(self, typ: TypeKey) -> bool: ...

    def _dict_receiver_key_value_types(
        self, value: AbstractValue, typ: TypeKey
    ) -> tuple[TypeKey, TypeKey]: ...

    def _sequence_protocol_element_type_set(
        self, value: AbstractValue, typ: TypeKey
    ) -> TypeSet | None: ...

    def _iterator_protocol_element_type_set(
        self, value: AbstractValue, typ: TypeKey
    ) -> TypeSet | None: ...

    def _check_bool_like(self, value: AbstractValue, context: str) -> None: ...

    def _binop_candidate_types(self, typ: TypeKey) -> tuple[TypeKey, ...]: ...

    def _primitive_supports_unary_operator(self, typ: TypeKey, op: str) -> bool: ...

    def _infer_class_unary_overload(
        self, *args: object, **kwargs: object
    ) -> AbstractValue | None: ...

    def _dispatch_classes_for_type(self, typ: TypeKey) -> tuple[ClassDef, ...]: ...

    def _lookup_methods(
        self, class_def: ClassDef, method_name: str
    ) -> tuple[FunctionDef, ...]: ...

    def _narrow_args_for_params(
        self, *args: object, **kwargs: object
    ) -> list[AbstractValue] | None: ...

    def _solve_method_summary(
        self, *args: object, **kwargs: object
    ) -> AbstractValue: ...

    def _is_static_int_const(self, value: object) -> TypeGuard[int]: ...

    def _is_static_numeric_const(
        self, value: object
    ) -> TypeGuard[int | float]: ...

    def _const_value_fits_type(self, value: object, typ: TypeKey) -> bool: ...

    def _static_tuple_search_entries(
        self, value: AbstractValue, typ: TypeKey
    ) -> tuple[AbstractValue, ...] | None: ...

    def _static_equality_key(
        self, value: AbstractValue, typ: TypeKey | None
    ) -> object: ...

    def _membership_item_type_set(
        self, *args: object, **kwargs: object
    ) -> TypeSet | None: ...

    def _static_unary_const(
        self, *args: object, **kwargs: object
    ) -> object: ...

    def _static_equality_result(
        self, *args: object, **kwargs: object
    ) -> object: ...

    def _static_tuple_ordering_result(
        self, *args: object, **kwargs: object
    ) -> object: ...

    def _static_integer_binop_const(
        self, *args: object, **kwargs: object
    ) -> object: ...

    def _static_float_binop_const(
        self, *args: object, **kwargs: object
    ) -> object: ...

    def _truncating_integer_division(
        self, left: int, right: int
    ) -> int: ...


class StaticOperators:
    """计算 unary/binary、tuple ordering 和 equality 的静态结果。"""

    def _membership_item_type_set(
        self: _StaticOperatorsHost,
        container: AbstractValue,
        container_type: TypeKey,
    ) -> TypeSet | None:
        if (
            container_type.kind
            in {
                TypeKind.LIST,
                TypeKind.ILIST,
                TypeKind.SET,
                TypeKind.ARRAY,
                TypeKind.ITER,
                TypeKind.DICT_KEYS,
                TypeKind.DICT_VALUES,
            }
            and container_type.args
        ):
            storage_element = self._single_container_element_storage(container, container_type.kind)
            if storage_element is not None:
                return TypeSet.from_iterable(type_members_from_storage_type(storage_element))
            return TypeSet.from_iterable(type_members_from_storage_type(container_type.args[0]))
        if self._is_ref_like_type(container_type):
            inner = AbstractValue.from_type_set(
                TypeSet.from_iterable(type_members_from_storage_type(container_type.args[0])),
                origin="ref-like membership",
            )
            result = TypeSet.bottom()
            matched = False
            for inner_type in inner.type_set.members:
                item_set = self._membership_item_type_set(inner, inner_type)
                if item_set is None:
                    continue
                matched = True
                result = result.join(item_set, max_members=self.max_variant_members)
            return result if matched else None
        if container_type.kind == TypeKind.DICT_ITEMS and len(container_type.args) == 2:
            return TypeSet.of(
                TypeKey(
                    TypeKind.TUPLE,
                    args=(container_type.args[0], container_type.args[1]),
                )
            )
        if container_type.kind == TypeKind.DICT and len(container_type.args) == 2:
            key_type, _ = self._dict_receiver_key_value_types(container, container_type)
            return TypeSet.from_iterable(type_members_from_storage_type(key_type))
        if container_type.kind == TypeKind.TUPLE:
            return (
                TypeSet.from_iterable(container_type.args)
                if container_type.args
                else TypeSet.bottom()
            )
        if container_type == parse_type("str"):
            return TypeSet.of("str")
        if container_type == parse_type("range"):
            return TypeSet.of("int64")
        sequence_set = self._sequence_protocol_element_type_set(container, container_type)
        if sequence_set is not None:
            return sequence_set
        return self._iterator_protocol_element_type_set(container, container_type)

    def _infer_unaryop(
        self: _StaticOperatorsHost, op: str, operand: AbstractValue
    ) -> AbstractValue:
        if op == "not":
            self._check_bool_like(operand, f"unary {op}")
            const_value = (
                not operand.const_value if isinstance(operand.const_value, bool) else UNKNOWN_CONST
            )
            return AbstractValue.of_type("bool", const_value=const_value, origin=f"unary {op}")
        if op in {"+", "-"}:
            if operand.type_set.is_top:
                return AbstractValue.unknown(origin=f"unary {op}")
            invalid: list[TypeKey] = []
            result = AbstractValue.bottom()
            for member in operand.type_set.members:
                for operand_type in self._binop_candidate_types(member):
                    if self._primitive_supports_unary_operator(operand_type, op):
                        const_value = self._static_unary_const(
                            op, operand, operand_type, str(operand_type)
                        )
                        result = result.join(
                            AbstractValue.of_type(
                                operand_type,
                                const_value=const_value,
                                origin=f"unary {op}",
                            ),
                            max_members=self.max_variant_members,
                        )
                        continue
                    overloaded = self._infer_class_unary_overload(op, operand, operand_type)
                    if overloaded is None:
                        invalid.append(operand_type)
                    else:
                        result = result.join(overloaded, max_members=self.max_variant_members)
            if invalid:
                raise TypeFlowError(
                    f"unary '{op}' is not valid for possible type(s): "
                    f"{', '.join(str(item) for item in sorted(invalid))}"
                )
            return result if not result.type_set.is_bottom else AbstractValue.bottom()
        if op == "~":
            if operand.type_set.is_top:
                return AbstractValue.unknown(origin=f"unary {op}")
            invalid: list[TypeKey] = []
            result = AbstractValue.bottom()
            for member in operand.type_set.members:
                for operand_type in self._binop_candidate_types(member):
                    if operand_type in INTEGER_LIKE_PRIMITIVES:
                        const_value = self._static_unary_const(
                            op, operand, operand_type, str(operand_type)
                        )
                        result = result.join(
                            AbstractValue.of_type(
                                operand_type,
                                const_value=const_value,
                                origin=f"unary {op}",
                            ),
                            max_members=self.max_variant_members,
                        )
                        continue
                    overloaded = self._infer_class_unary_overload(op, operand, operand_type)
                    if overloaded is None:
                        invalid.append(operand_type)
                    else:
                        result = result.join(overloaded, max_members=self.max_variant_members)
            if invalid:
                raise TypeFlowError(
                    f"unary '~' is not valid for possible type(s): "
                    f"{', '.join(str(item) for item in sorted(invalid))}"
                )
            return result if not result.type_set.is_bottom else AbstractValue.bottom()
        raise TypeFlowError(f"unsupported unary operator '{op}'")

    def _infer_class_unary_overload(
        self: _StaticOperatorsHost,
        op: str,
        operand: AbstractValue,
        operand_type: TypeKey,
    ) -> AbstractValue | None:
        method_name = unary_operator_method_name(op)
        if method_name is None:
            return None
        receiver = operand.with_type_set(TypeSet.of(operand_type), origin=f"unary {op} receiver")
        result = AbstractValue.bottom()
        matched = False
        for class_def in self._dispatch_classes_for_type(operand_type):
            methods = self._lookup_methods(class_def, method_name)
            if not methods:
                continue
            for method in methods:
                narrowed = self._narrow_args_for_params(method, [receiver])
                if narrowed is None:
                    continue
                matched = True
                value = self._solve_method_summary(class_def, method, narrowed[0], [])
                result = result.join(value, max_members=self.max_variant_members)
        return result if matched else None

    def _static_binop_const(
        self: _StaticOperatorsHost,
        op: str,
        left: AbstractValue,
        left_type: TypeKey,
        right: AbstractValue,
        right_type: TypeKey,
        resolved_type: str,
    ) -> object:
        resolved_key = parse_type(resolved_type)
        try:
            if op in {"==", "!=", "<", "<=", ">", ">="}:
                if op in {"==", "!="}:
                    compared = self._static_equality_result(left, left_type, right, right_type)
                    if compared is UNKNOWN_CONST:
                        return UNKNOWN_CONST
                    value = compared if op == "==" else not compared
                    return value if resolved_key == parse_type("bool") else UNKNOWN_CONST
                if left_type.kind == TypeKind.TUPLE and right_type.kind == TypeKind.TUPLE:
                    value = self._static_tuple_ordering_result(
                        op, left, left_type, right, right_type
                    )
                    if value is not UNKNOWN_CONST:
                        return value if resolved_key == parse_type("bool") else UNKNOWN_CONST
                if left.const_value is UNKNOWN_CONST or right.const_value is UNKNOWN_CONST:
                    return UNKNOWN_CONST
                value = _ordered_const_result(op, left.const_value, right.const_value)
                return value if resolved_key == parse_type("bool") else UNKNOWN_CONST
            if left.const_value is UNKNOWN_CONST or right.const_value is UNKNOWN_CONST:
                return UNKNOWN_CONST
            if op == "+" and left_type == parse_type("str") and right_type == parse_type("str"):
                if isinstance(left.const_value, str) and isinstance(right.const_value, str):
                    return left.const_value + right.const_value
                return UNKNOWN_CONST
            if resolved_key in INTEGER_PRIMITIVES:
                if not self._is_static_int_const(left.const_value) or not self._is_static_int_const(
                    right.const_value
                ):
                    return UNKNOWN_CONST
                value = self._static_integer_binop_const(op, left.const_value, right.const_value)
                if value is UNKNOWN_CONST:
                    return UNKNOWN_CONST
                return value if self._const_value_fits_type(value, resolved_key) else UNKNOWN_CONST
            if resolved_key in FLOAT_PRIMITIVES:
                if not self._is_static_numeric_const(
                    left.const_value
                ) or not self._is_static_numeric_const(right.const_value):
                    return UNKNOWN_CONST
                if (
                    op == "/"
                    and right.const_value == 0
                    and left_type in INTEGER_LIKE_PRIMITIVES
                    and right_type in INTEGER_LIKE_PRIMITIVES
                ):
                    raise TypeFlowError("operator '/' division by zero")
                value = self._static_float_binop_const(op, left.const_value, right.const_value)
                return value if value is not UNKNOWN_CONST else UNKNOWN_CONST
        except (ArithmeticError, OverflowError, TypeError, ValueError):
            return UNKNOWN_CONST
        return UNKNOWN_CONST

    def _static_integer_binop_const(
        self: _StaticOperatorsHost, op: str, left: int, right: int
    ) -> object:
        if op == "+":
            return left + right
        if op == "-":
            return left - right
        if op == "*":
            return left * right
        if op == "//":
            if right == 0:
                raise TypeFlowError("operator '//' division by zero")
            return self._truncating_integer_division(left, right)
        if op == "%":
            if right == 0:
                raise TypeFlowError("operator '%' modulo by zero")
            return left - self._truncating_integer_division(left, right) * right
        if op == "**":
            if right < 0:
                return UNKNOWN_CONST
            return left**right
        if op == "&":
            return left & right
        if op == "|":
            return left | right
        if op == "^":
            return left ^ right
        if op == "<<":
            if right < 0:
                raise TypeFlowError("operator '<<' negative shift count")
            return left << right
        if op == ">>":
            if right < 0:
                raise TypeFlowError("operator '>>' negative shift count")
            return left >> right
        return UNKNOWN_CONST

    def _truncating_integer_division(
        self: _StaticOperatorsHost, left: int, right: int
    ) -> int:
        quotient = abs(left) // abs(right)
        return -quotient if (left < 0) != (right < 0) else quotient

    def _static_float_binop_const(
        self: _StaticOperatorsHost, op: str, left: float, right: float
    ) -> object:
        if op == "+":
            return float(left + right)
        if op == "-":
            return float(left - right)
        if op == "*":
            return float(left * right)
        if op == "/":
            return UNKNOWN_CONST if right == 0 else float(left / right)
        if op == "//":
            return UNKNOWN_CONST if right == 0 else float(math.trunc(left / right))
        if op == "**":
            return float(left**right)
        return UNKNOWN_CONST

    def _static_unary_const(
        self: _StaticOperatorsHost,
        op: str,
        operand: AbstractValue,
        operand_type: TypeKey,
        resolved_type: str,
    ) -> object:
        if operand.const_value is UNKNOWN_CONST:
            return UNKNOWN_CONST
        resolved_key = parse_type(resolved_type)
        try:
            if resolved_key == BOOL_PRIMITIVE:
                if not isinstance(operand.const_value, bool):
                    return UNKNOWN_CONST
                if op == "+":
                    return operand.const_value
                if op == "~":
                    return not operand.const_value
                return UNKNOWN_CONST
            if resolved_key in INTEGER_PRIMITIVES:
                if not self._is_static_int_const(operand.const_value):
                    return UNKNOWN_CONST
                if op == "+":
                    value = +operand.const_value
                elif op == "-":
                    value = -operand.const_value
                elif op == "abs":
                    value = abs(operand.const_value)
                elif op == "~":
                    value = ~operand.const_value
                else:
                    return UNKNOWN_CONST
                return value if self._const_value_fits_type(value, resolved_key) else UNKNOWN_CONST
            if resolved_key in FLOAT_PRIMITIVES:
                if not self._is_static_numeric_const(operand.const_value) or op not in {
                    "+",
                    "-",
                    "abs",
                }:
                    return UNKNOWN_CONST
                if op == "+":
                    value = +operand.const_value
                elif op == "-":
                    value = -operand.const_value
                else:
                    value = abs(operand.const_value)
                return float(value)
        except (ArithmeticError, OverflowError, TypeError, ValueError):
            return UNKNOWN_CONST
        return UNKNOWN_CONST

    def _static_tuple_ordering_result(
        self: _StaticOperatorsHost,
        op: str,
        left: AbstractValue,
        left_type: TypeKey,
        right: AbstractValue,
        right_type: TypeKey,
    ) -> object:
        left_entries = self._static_tuple_search_entries(left, left_type)
        right_entries = self._static_tuple_search_entries(right, right_type)
        if left_entries is None or right_entries is None or len(left_entries) != len(right_entries):
            return UNKNOWN_CONST
        for left_entry, right_entry in zip(left_entries, right_entries, strict=True):
            if left_entry.const_value is UNKNOWN_CONST or right_entry.const_value is UNKNOWN_CONST:
                return UNKNOWN_CONST
            try:
                if left_entry.const_value == right_entry.const_value:
                    continue
                return _ordered_const_result(
                    op, left_entry.const_value, right_entry.const_value
                )
            except (ArithmeticError, OverflowError, TypeError, ValueError):
                return UNKNOWN_CONST
        return op in {"<=", ">="}

    def _static_equality_result(
        self: _StaticOperatorsHost,
        left: AbstractValue,
        left_type: TypeKey | None,
        right: AbstractValue,
        right_type: TypeKey | None,
    ) -> object:
        left_key = self._static_equality_key(left, left_type)
        if left_key is UNKNOWN_CONST:
            return UNKNOWN_CONST
        right_key = self._static_equality_key(right, right_type)
        if right_key is UNKNOWN_CONST:
            return UNKNOWN_CONST
        return left_key == right_key
