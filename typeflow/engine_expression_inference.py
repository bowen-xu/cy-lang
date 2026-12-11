"""TypeFlow statement expression inference responsibilities."""

from __future__ import annotations

__all__ = ["ExpressionInference"]

from collections.abc import Callable
from typing import Protocol

from typeflow.classes import ClassDef
from typeflow.domain import (
    UNKNOWN_CONST,
    AbstractValue,
    TypeEnv,
)
from typeflow.engine_model import TypeFlowError
from typeflow.lvalue_analysis import (
    is_potential_lvalue_expression,
    lvalue_owner_expression_from_target,
)
from typeflow.model import (
    ArrayLiteral,
    BinOp,
    Call,
    ClassPatternMatch,
    ConditionalExpr,
    Deref,
    DictLiteral,
    Expr,
    FieldAccess,
    HasAttr,
    IndexAccess,
    Invoke,
    IsInstance,
    ListLiteral,
    LiteralPatternMatch,
    MethodCall,
    Move,
    Name,
    NewObject,
    PlacementArray,
    PlacementNew,
    RefOf,
    SetLiteral,
    SliceExpr,
    StarArg,
    TupleLiteral,
    TuplePatternMatch,
    TypeIs,
    TypeOf,
    UnaryOp,
    UnsafeCast,
    VariantCons,
)


class _ExpressionInferenceHost(Protocol):
    """Dispatch, effect, and lvalue collaboration contract required for statement expression inference."""

    _infer_conditional_expr_for_statement: Callable[..., tuple[AbstractValue, TypeEnv]]
    _infer_short_circuit_boolop_for_statement: Callable[
        ..., tuple[AbstractValue, TypeEnv]
    ]
    _call_expected_annotations: Callable[
        ..., tuple[tuple[str | None, ...] | None, dict[str, str | None] | None]
    ]
    _infer_call_parts_for_statement: Callable[
        ...,
        tuple[
            list[AbstractValue],
            tuple[Expr, ...],
            tuple[tuple[str, AbstractValue], ...],
            tuple[tuple[str, Expr], ...],
            TypeEnv,
        ],
    ]
    _infer_call_named: Callable[..., AbstractValue]
    _next_call_is_definitely_exhausted: Callable[..., bool]
    _advance_static_next_iterator: Callable[..., TypeEnv]
    _advance_alloc_generations_for_call: Callable[..., TypeEnv]
    _apply_call_effects_named: Callable[..., TypeEnv]
    _method_call_surface_receiver: Callable[..., AbstractValue]
    _method_expected_annotations: Callable[
        ..., tuple[tuple[str | None, ...] | None, dict[str, str | None] | None]
    ]
    _infer_method_call_named: Callable[..., AbstractValue]
    _has_cref_receiver: Callable[..., bool]
    _infer_method_call_with_values: Callable[..., AbstractValue]
    _apply_method_call_effects_named: Callable[..., TypeEnv]
    _infer_invoke_for_statement: Callable[..., tuple[AbstractValue, TypeEnv]]
    _infer_move_for_statement: Callable[..., tuple[AbstractValue, TypeEnv]]
    _infer_new_object_for_statement: Callable[..., tuple[AbstractValue, TypeEnv]]
    _infer_placement_new_for_statement: Callable[..., tuple[AbstractValue, TypeEnv]]
    _infer_placement_array_for_statement: Callable[..., tuple[AbstractValue, TypeEnv]]
    _list_literal_from_values: Callable[..., AbstractValue]
    _array_literal_from_values: Callable[..., AbstractValue]
    _set_literal_from_values: Callable[..., AbstractValue]
    _tuple_literal_from_values: Callable[..., AbstractValue]
    _dict_literal_from_values: Callable[..., AbstractValue]
    _read_cref_value: Callable[..., AbstractValue]
    _read_ref_like_value: Callable[..., AbstractValue]
    _infer_binop: Callable[..., AbstractValue]
    _apply_binop_effects: Callable[..., TypeEnv]
    _infer_unaryop: Callable[..., AbstractValue]
    _apply_unaryop_effects: Callable[..., TypeEnv]
    _module_namespace_attr_value: Callable[..., AbstractValue | None]
    _field_access_with_value: Callable[..., AbstractValue]
    _index_access_with_values: Callable[..., AbstractValue]
    _apply_sequence_getitem_effects: Callable[..., TypeEnv]
    _reject_deallocated_region_value: Callable[..., AbstractValue]
    _check_int_index: Callable[..., None]
    _slice_has_constant_bounds: Callable[..., bool]
    _deref_value: Callable[..., AbstractValue]
    _infer_lvalue_expr_for_statement: Callable[
        ..., tuple[AbstractValue, TypeEnv, str | None, object]
    ]
    _infer_index_ref_of_with_lvalue: Callable[..., AbstractValue]
    _infer_field_ref_of_with_lvalue: Callable[..., AbstractValue]
    _infer_ref_of: Callable[..., AbstractValue]
    _infer_rvalue_ref_of_with_value: Callable[..., AbstractValue]
    _type_of_value: Callable[..., AbstractValue]
    _infer_type_is_expr: Callable[..., AbstractValue]
    _infer_variant_cons: Callable[..., AbstractValue]
    _infer_unsafe_cast: Callable[..., AbstractValue]
    _infer_isinstance_expr: Callable[..., AbstractValue]
    _has_attr_value: Callable[..., AbstractValue]
    _literal_pattern_match_value: Callable[..., AbstractValue]
    _infer_match_pattern_literals_for_statement: Callable[..., TypeEnv]
    _tuple_pattern_match_value: Callable[..., AbstractValue]
    _class_pattern_match_value: Callable[..., AbstractValue]
    infer_expr: Callable[..., AbstractValue]
    _lookup_class_by_name: Callable[..., ClassDef | None]
    _expand_star_arg: Callable[..., list[AbstractValue]]
    _apply_iterable_consumption_effects: Callable[..., TypeEnv]
    _infer_static_star_arg_literal_for_statement: Callable[
        ..., tuple[list[AbstractValue], list[Expr], TypeEnv]
    ]
    _infer_expr_for_statement_with_expected: Callable[
        ..., tuple[AbstractValue, TypeEnv]
    ]

    _infer_expr_for_statement: Callable[..., tuple[AbstractValue, TypeEnv]]
    _infer_call_for_statement: Callable[..., tuple[AbstractValue, TypeEnv]]
    _infer_method_call_for_statement: Callable[..., tuple[AbstractValue, TypeEnv]]
    _infer_collection_literal_for_statement: Callable[
        ..., tuple[AbstractValue, TypeEnv]
    ]
    _infer_binary_for_statement: Callable[..., tuple[AbstractValue, TypeEnv]]
    _infer_unary_for_statement: Callable[..., tuple[AbstractValue, TypeEnv]]
    _infer_field_or_index_for_statement: Callable[..., tuple[AbstractValue, TypeEnv]]
    _infer_reference_expression_for_statement: Callable[
        ..., tuple[AbstractValue, TypeEnv]
    ]
    _infer_raise_value_for_statement: Callable[..., TypeEnv]
    _infer_call_args: Callable[..., list[AbstractValue]]
    _infer_call_args_and_exprs: Callable[..., tuple[list[AbstractValue], list[Expr]]]
    _infer_call_arg_for_statement: Callable[
        ..., tuple[list[AbstractValue], list[Expr], TypeEnv]
    ]
    _infer_call_arg_for_statement_with_expected: Callable[
        ..., tuple[list[AbstractValue], list[Expr], TypeEnv]
    ]
    _star_arg_source_exprs: Callable[..., list[Expr]]
    _star_arg_literal_elements: Callable[..., tuple[Expr, ...] | None]


class ExpressionInference:
    """Infer expressions, raise targets, and call arguments in statement context."""

    def _infer_expr_for_statement(
        self: _ExpressionInferenceHost, expr: Expr, env: TypeEnv
    ) -> tuple[AbstractValue, TypeEnv]:
        infer_conditional_expr = (
            # Cross-responsibility host contract.
            self._infer_conditional_expr_for_statement  # pyright: ignore[reportPrivateUsage]
        )
        infer_short_circuit_boolop = (
            # Cross-responsibility host contract.
            self._infer_short_circuit_boolop_for_statement  # pyright: ignore[reportPrivateUsage]
        )
        infer_call = (
            # Cross-responsibility host contract.
            self._infer_call_for_statement  # pyright: ignore[reportPrivateUsage]
        )
        infer_method_call = (
            # Cross-responsibility host contract.
            self._infer_method_call_for_statement  # pyright: ignore[reportPrivateUsage]
        )
        infer_invoke = (
            # Cross-responsibility host contract.
            self._infer_invoke_for_statement  # pyright: ignore[reportPrivateUsage]
        )
        infer_move = (
            # Cross-responsibility host contract.
            self._infer_move_for_statement  # pyright: ignore[reportPrivateUsage]
        )
        infer_new_object = (
            # Cross-responsibility host contract.
            self._infer_new_object_for_statement  # pyright: ignore[reportPrivateUsage]
        )
        infer_placement_new = (
            # Cross-responsibility host contract.
            self._infer_placement_new_for_statement  # pyright: ignore[reportPrivateUsage]
        )
        infer_placement_array = (
            # Cross-responsibility host contract.
            self._infer_placement_array_for_statement  # pyright: ignore[reportPrivateUsage]
        )
        infer_collection_literal = (
            # Cross-responsibility host contract.
            self._infer_collection_literal_for_statement  # pyright: ignore[reportPrivateUsage]
        )
        infer_binary = (
            # Cross-responsibility host contract.
            self._infer_binary_for_statement  # pyright: ignore[reportPrivateUsage]
        )
        infer_unary = (
            # Cross-responsibility host contract.
            self._infer_unary_for_statement  # pyright: ignore[reportPrivateUsage]
        )
        infer_field_or_index = (
            # Cross-responsibility host contract.
            self._infer_field_or_index_for_statement  # pyright: ignore[reportPrivateUsage]
        )
        infer_reference = (
            # Cross-responsibility host contract.
            self._infer_reference_expression_for_statement  # pyright: ignore[reportPrivateUsage]
        )
        infer_expr_for_statement = (
            # Cross-responsibility host contract.
            self._infer_expr_for_statement  # pyright: ignore[reportPrivateUsage]
        )
        # Cross-responsibility host contract.
        type_of_value = self._type_of_value  # pyright: ignore[reportPrivateUsage]
        infer_type_is = (
            # Cross-responsibility host contract.
            self._infer_type_is_expr  # pyright: ignore[reportPrivateUsage]
        )
        infer_variant_cons = (
            # Cross-responsibility host contract.
            self._infer_variant_cons  # pyright: ignore[reportPrivateUsage]
        )
        infer_unsafe_cast = (
            # Cross-responsibility host contract.
            self._infer_unsafe_cast  # pyright: ignore[reportPrivateUsage]
        )
        infer_isinstance = (
            # Cross-responsibility host contract.
            self._infer_isinstance_expr  # pyright: ignore[reportPrivateUsage]
        )
        has_attr_value = (
            # Cross-responsibility host contract.
            self._has_attr_value  # pyright: ignore[reportPrivateUsage]
        )
        literal_pattern_match_value = (
            # Cross-responsibility host contract.
            self._literal_pattern_match_value  # pyright: ignore[reportPrivateUsage]
        )
        infer_match_pattern_literals = (
            # Cross-responsibility host contract.
            self._infer_match_pattern_literals_for_statement  # pyright: ignore[reportPrivateUsage]
        )
        tuple_pattern_match_value = (
            # Cross-responsibility host contract.
            self._tuple_pattern_match_value  # pyright: ignore[reportPrivateUsage]
        )
        class_pattern_match_value = (
            # Cross-responsibility host contract.
            self._class_pattern_match_value  # pyright: ignore[reportPrivateUsage]
        )
        if not env.reachable:
            return AbstractValue.bottom(), env
        if isinstance(expr, ConditionalExpr):
            return infer_conditional_expr(expr, env)
        if isinstance(expr, BinOp) and expr.op in {"and", "or"}:
            return infer_short_circuit_boolop(expr, env)
        if isinstance(expr, Call):
            return infer_call(expr, env)
        if isinstance(expr, MethodCall):
            return infer_method_call(expr, env)
        if isinstance(expr, Invoke):
            return infer_invoke(expr, env)
        if isinstance(expr, Move):
            return infer_move(expr, env)
        if isinstance(expr, NewObject):
            return infer_new_object(expr, env)
        if isinstance(expr, PlacementNew):
            return infer_placement_new(expr, env)
        if isinstance(expr, PlacementArray):
            return infer_placement_array(expr, env)
        if isinstance(
            expr, (ListLiteral, ArrayLiteral, SetLiteral, TupleLiteral, DictLiteral)
        ):
            return infer_collection_literal(expr, env)
        if isinstance(expr, BinOp):
            return infer_binary(expr, env)
        if isinstance(expr, UnaryOp):
            return infer_unary(expr, env)
        if isinstance(expr, (FieldAccess, IndexAccess)):
            return infer_field_or_index(expr, env)
        if isinstance(expr, (SliceExpr, Deref, RefOf)):
            return infer_reference(expr, env)
        if isinstance(expr, TypeOf):
            value, current = infer_expr_for_statement(expr.expr, env)
            return type_of_value(value, current), current
        if isinstance(expr, TypeIs):
            value, current = infer_expr_for_statement(expr.expr, env)
            return infer_type_is(expr, value, current), current
        if isinstance(expr, VariantCons):
            value, current = infer_expr_for_statement(expr.value, env)
            return infer_variant_cons(expr, value), current
        if isinstance(expr, UnsafeCast):
            value, current = infer_expr_for_statement(expr.value, env)
            return infer_unsafe_cast(expr, value), current
        if isinstance(expr, IsInstance):
            value, current = infer_expr_for_statement(expr.expr, env)
            return infer_isinstance(expr, value, current), current
        if isinstance(expr, HasAttr):
            value, current = infer_expr_for_statement(expr.expr, env)
            return has_attr_value(value, expr.attr_name), current
        if isinstance(expr, LiteralPatternMatch):
            subject, current = infer_expr_for_statement(expr.subject, env)
            literal, current = infer_expr_for_statement(expr.literal, current)
            return literal_pattern_match_value(subject, literal), current
        if isinstance(expr, TuplePatternMatch):
            value, current = infer_expr_for_statement(expr.subject, env)
            current = infer_match_pattern_literals(expr.elements, current)
            return tuple_pattern_match_value(value, expr.elements), current
        if isinstance(expr, ClassPatternMatch):
            value, current = infer_expr_for_statement(expr.subject, env)
            current = infer_match_pattern_literals((expr.pattern,), current)
            return class_pattern_match_value(
                expr.subject, value, expr.pattern, current
            ), current
        value = self.infer_expr(expr, env)
        return value, env

    def _infer_collection_literal_for_statement(
        self: _ExpressionInferenceHost,
        expr: Expr,
        env: TypeEnv,
    ) -> tuple[AbstractValue, TypeEnv]:
        """Infer collection literals and their subexpressions by container syntax unit."""
        current = env
        infer_expr_for_statement = (
            # Cross-responsibility host contract.
            self._infer_expr_for_statement  # pyright: ignore[reportPrivateUsage]
        )
        dict_literal_from_values = (
            # Cross-responsibility host contract.
            self._dict_literal_from_values  # pyright: ignore[reportPrivateUsage]
        )
        list_literal_from_values = (
            # Cross-responsibility host contract.
            self._list_literal_from_values  # pyright: ignore[reportPrivateUsage]
        )
        array_literal_from_values = (
            # Cross-responsibility host contract.
            self._array_literal_from_values  # pyright: ignore[reportPrivateUsage]
        )
        set_literal_from_values = (
            # Cross-responsibility host contract.
            self._set_literal_from_values  # pyright: ignore[reportPrivateUsage]
        )
        tuple_literal_from_values = (
            # Cross-responsibility host contract.
            self._tuple_literal_from_values  # pyright: ignore[reportPrivateUsage]
        )
        if isinstance(expr, DictLiteral):
            entries: list[tuple[AbstractValue, AbstractValue]] = []
            for key_expr, value_expr in expr.entries:
                key_value, current = infer_expr_for_statement(key_expr, current)
                item_value, current = infer_expr_for_statement(value_expr, current)
                entries.append((key_value, item_value))
            return dict_literal_from_values(expr, entries, env=current), current

        if isinstance(expr, (ListLiteral, ArrayLiteral, SetLiteral, TupleLiteral)):
            element_values: list[AbstractValue] = []
            for element in expr.elements:
                element_value, current = infer_expr_for_statement(element, current)
                element_values.append(element_value)
            if isinstance(expr, ListLiteral):
                return list_literal_from_values(
                    expr, element_values, env=current
                ), current
            if isinstance(expr, ArrayLiteral):
                return array_literal_from_values(
                    expr, tuple(element_values), env=current
                ), current
            if isinstance(expr, SetLiteral):
                return set_literal_from_values(
                    expr, element_values, env=current
                ), current
            return tuple_literal_from_values(element_values, env=current), current
        raise TypeFlowError("unsupported collection literal")

    def _infer_binary_for_statement(
        self: _ExpressionInferenceHost, expr: BinOp, env: TypeEnv
    ) -> tuple[AbstractValue, TypeEnv]:
        """Infer binary operations and apply their operand effects."""
        infer_expr_for_statement = (
            # Cross-responsibility host contract.
            self._infer_expr_for_statement  # pyright: ignore[reportPrivateUsage]
        )
        read_cref_value = (
            # Cross-responsibility host contract.
            self._read_cref_value  # pyright: ignore[reportPrivateUsage]
        )
        read_ref_like_value = (
            # Cross-responsibility host contract.
            self._read_ref_like_value  # pyright: ignore[reportPrivateUsage]
        )
        # Cross-responsibility host contract.
        infer_binop = self._infer_binop  # pyright: ignore[reportPrivateUsage]
        apply_binop_effects = (
            # Cross-responsibility host contract.
            self._apply_binop_effects  # pyright: ignore[reportPrivateUsage]
        )
        left, current = infer_expr_for_statement(expr.left, env)
        right, current = infer_expr_for_statement(expr.right, current)
        left = read_cref_value(left, current)
        right = read_cref_value(right, current)
        if expr.op in {"in", "not in"}:
            right = read_ref_like_value(right, current)
        value = infer_binop(expr.op, left, right, site_key=f"binop:{id(expr)}")
        current = apply_binop_effects(
            expr.op,
            expr.left,
            left,
            expr.right,
            right,
            current,
            call_site=f"binop:{id(expr)}",
        )
        return value, current

    def _infer_unary_for_statement(
        self: _ExpressionInferenceHost, expr: UnaryOp, env: TypeEnv
    ) -> tuple[AbstractValue, TypeEnv]:
        """Infer unary operations and apply operand effects."""
        infer_expr_for_statement = (
            # Cross-responsibility host contract.
            self._infer_expr_for_statement  # pyright: ignore[reportPrivateUsage]
        )
        read_cref_value = (
            # Cross-responsibility host contract.
            self._read_cref_value  # pyright: ignore[reportPrivateUsage]
        )
        # Cross-responsibility host contract.
        infer_unaryop = self._infer_unaryop  # pyright: ignore[reportPrivateUsage]
        apply_unaryop_effects = (
            # Cross-responsibility host contract.
            self._apply_unaryop_effects  # pyright: ignore[reportPrivateUsage]
        )
        operand, current = infer_expr_for_statement(expr.operand, env)
        operand = read_cref_value(operand, current)
        value = infer_unaryop(expr.op, operand)
        current = apply_unaryop_effects(
            expr.op,
            expr.operand,
            operand,
            current,
            call_site=f"unaryop:{id(expr)}",
        )
        return value, current

    def _infer_field_or_index_for_statement(
        self: _ExpressionInferenceHost,
        expr: FieldAccess | IndexAccess,
        env: TypeEnv,
    ) -> tuple[AbstractValue, TypeEnv]:
        """Infer field/index access and its receiver/index effects."""
        module_namespace_attr_value = (
            # Cross-responsibility host contract.
            self._module_namespace_attr_value  # pyright: ignore[reportPrivateUsage]
        )
        infer_expr_for_statement = (
            # Cross-responsibility host contract.
            self._infer_expr_for_statement  # pyright: ignore[reportPrivateUsage]
        )
        field_access_with_value = (
            # Cross-responsibility host contract.
            self._field_access_with_value  # pyright: ignore[reportPrivateUsage]
        )
        index_access_with_values = (
            # Cross-responsibility host contract.
            self._index_access_with_values  # pyright: ignore[reportPrivateUsage]
        )
        apply_sequence_getitem_effects = (
            # Cross-responsibility host contract.
            self._apply_sequence_getitem_effects  # pyright: ignore[reportPrivateUsage]
        )
        reject_deallocated_region_value = (
            # Cross-responsibility host contract.
            self._reject_deallocated_region_value  # pyright: ignore[reportPrivateUsage]
        )
        if isinstance(expr, FieldAccess):
            if isinstance(expr.receiver, Name):
                binding = env.lookup(expr.receiver.name)
                if binding is None or not binding.initialized:
                    module_attr = module_namespace_attr_value(
                        expr.receiver.name, expr.field_name
                    )
                    if module_attr is not None:
                        return module_attr, env
            receiver, current = infer_expr_for_statement(expr.receiver, env)
            return field_access_with_value(expr, receiver, current), current

        receiver, current = infer_expr_for_statement(expr.receiver, env)
        index, current = infer_expr_for_statement(expr.index, current)
        value = index_access_with_values(expr, receiver, index, current)
        current = apply_sequence_getitem_effects(
            expr.receiver, receiver, expr.index, index, current
        )
        return reject_deallocated_region_value(value, current, "index access"), current

    def _infer_reference_expression_for_statement(
        self: _ExpressionInferenceHost,
        expr: SliceExpr | Deref | RefOf,
        env: TypeEnv,
    ) -> tuple[AbstractValue, TypeEnv]:
        """Infer the slice/deref/ref-of syntax family and its lvalue effects."""
        infer_expr_for_statement = (
            # Cross-responsibility host contract.
            self._infer_expr_for_statement  # pyright: ignore[reportPrivateUsage]
        )
        check_int_index = (
            # Cross-responsibility host contract.
            self._check_int_index  # pyright: ignore[reportPrivateUsage]
        )
        slice_has_constant_bounds = (
            # Cross-responsibility host contract.
            self._slice_has_constant_bounds  # pyright: ignore[reportPrivateUsage]
        )
        # Cross-responsibility host contract.
        deref_value = self._deref_value  # pyright: ignore[reportPrivateUsage]
        infer_lvalue_expr_for_statement = (
            # Cross-responsibility host contract.
            self._infer_lvalue_expr_for_statement  # pyright: ignore[reportPrivateUsage]
        )
        infer_index_ref_of_with_lvalue = (
            # Cross-responsibility host contract.
            self._infer_index_ref_of_with_lvalue  # pyright: ignore[reportPrivateUsage]
        )
        apply_sequence_getitem_effects = (
            # Cross-responsibility host contract.
            self._apply_sequence_getitem_effects  # pyright: ignore[reportPrivateUsage]
        )
        infer_field_ref_of_with_lvalue = (
            # Cross-responsibility host contract.
            self._infer_field_ref_of_with_lvalue  # pyright: ignore[reportPrivateUsage]
        )
        # Cross-responsibility host contract.
        infer_ref_of = self._infer_ref_of  # pyright: ignore[reportPrivateUsage]
        infer_rvalue_ref_of_with_value = (
            # Cross-responsibility host contract.
            self._infer_rvalue_ref_of_with_value  # pyright: ignore[reportPrivateUsage]
        )
        if isinstance(expr, SliceExpr):
            current = env
            for part_name, part in (
                ("start", expr.start),
                ("stop", expr.stop),
                ("step", expr.step),
            ):
                if part is None:
                    continue
                value, current = infer_expr_for_statement(part, current)
                check_int_index(value, f"slice {part_name}")
            return AbstractValue.of_type(
                "slice",
                const_value=expr if slice_has_constant_bounds(expr) else UNKNOWN_CONST,
                origin="slice",
            ), current
        if isinstance(expr, Deref):
            ref_value, current = infer_expr_for_statement(expr.ref, env)
            return deref_value(ref_value, current), current

        if isinstance(expr.target, IndexAccess):
            current = env
            receiver, current, receiver_name, lvalue_owner = (
                infer_lvalue_expr_for_statement(expr.target.receiver, current)
            )
            index, current = infer_expr_for_statement(expr.target.index, current)
            value = infer_index_ref_of_with_lvalue(
                expr, receiver, index, receiver_name, lvalue_owner, current
            )
            current = apply_sequence_getitem_effects(
                expr.target.receiver, receiver, expr.target.index, index, current
            )
            return value, current
        if isinstance(expr.target, FieldAccess):
            receiver, current, receiver_name, lvalue_owner = (
                infer_lvalue_expr_for_statement(expr.target.receiver, env)
            )
            return infer_field_ref_of_with_lvalue(
                expr, receiver, receiver_name, lvalue_owner, current
            ), current
        if isinstance(expr.target, Name):
            return infer_ref_of(expr, env), env
        if expr.kind in {"ref", "cref", "vref"}:
            value, current = infer_expr_for_statement(expr.target, env)
            return infer_rvalue_ref_of_with_value(expr, value), current
        raise TypeFlowError("reference target must be a name, field, or index lvalue")

    def _infer_call_for_statement(
        self: _ExpressionInferenceHost, expr: Call, env: TypeEnv
    ) -> tuple[AbstractValue, TypeEnv]:
        """Infer regular calls and their static iterator/allocation effects."""
        call_expected_annotations = (
            # Cross-responsibility host contract.
            self._call_expected_annotations  # pyright: ignore[reportPrivateUsage]
        )
        infer_call_parts_for_statement = (
            # Cross-responsibility host contract.
            self._infer_call_parts_for_statement  # pyright: ignore[reportPrivateUsage]
        )
        infer_call_named = (
            # Cross-responsibility host contract.
            self._infer_call_named  # pyright: ignore[reportPrivateUsage]
        )
        next_call_is_definitely_exhausted = (
            # Cross-responsibility host contract.
            self._next_call_is_definitely_exhausted  # pyright: ignore[reportPrivateUsage]
        )
        advance_static_next_iterator = (
            # Cross-responsibility host contract.
            self._advance_static_next_iterator  # pyright: ignore[reportPrivateUsage]
        )
        advance_alloc_generations_for_call = (
            # Cross-responsibility host contract.
            self._advance_alloc_generations_for_call  # pyright: ignore[reportPrivateUsage]
        )
        apply_call_effects_named = (
            # Cross-responsibility host contract.
            self._apply_call_effects_named  # pyright: ignore[reportPrivateUsage]
        )
        call_expected_annotations_result = call_expected_annotations(
            expr.name, expr.args, expr.kwargs, expr.kwarg_unpacks, env
        )
        positional_expected, keyword_expected = call_expected_annotations_result
        args, arg_exprs, kwargs, kwarg_exprs, current = infer_call_parts_for_statement(
            expr.args,
            expr.kwargs,
            expr.kwarg_unpacks,
            env,
            positional_expected=positional_expected,
            keyword_expected=keyword_expected,
        )
        value = infer_call_named(
            expr.name,
            args,
            kwargs,
            current,
            arg_exprs,
            kwarg_exprs,
            call_site=f"call:{id(expr)}",
        )
        if next_call_is_definitely_exhausted(expr, args, kwargs):
            return value, TypeEnv.unreachable()
        current = advance_static_next_iterator(expr, current, arg_exprs, kwarg_exprs)
        current = advance_alloc_generations_for_call(
            expr.name, args, current, call_site=f"call:{id(expr)}"
        )
        return value, apply_call_effects_named(
            expr.name,
            arg_exprs,
            kwarg_exprs,
            args,
            kwargs,
            current,
            call_site=f"call:{id(expr)}",
        )

    def _infer_method_call_for_statement(
        self: _ExpressionInferenceHost, expr: MethodCall, env: TypeEnv
    ) -> tuple[AbstractValue, TypeEnv]:
        """Infer method calls and their receiver/argument effects."""
        infer_expr_for_statement = (
            # Cross-responsibility host contract.
            self._infer_expr_for_statement  # pyright: ignore[reportPrivateUsage]
        )
        method_call_surface_receiver = (
            # Cross-responsibility host contract.
            self._method_call_surface_receiver  # pyright: ignore[reportPrivateUsage]
        )
        method_expected_annotations = (
            # Cross-responsibility host contract.
            self._method_expected_annotations  # pyright: ignore[reportPrivateUsage]
        )
        infer_call_parts_for_statement = (
            # Cross-responsibility host contract.
            self._infer_call_parts_for_statement  # pyright: ignore[reportPrivateUsage]
        )
        infer_method_call_named = (
            # Cross-responsibility host contract.
            self._infer_method_call_named  # pyright: ignore[reportPrivateUsage]
        )
        has_cref_receiver = (
            # Cross-responsibility host contract.
            self._has_cref_receiver  # pyright: ignore[reportPrivateUsage]
        )
        infer_method_call_with_values = (
            # Cross-responsibility host contract.
            self._infer_method_call_with_values  # pyright: ignore[reportPrivateUsage]
        )
        apply_method_call_effects_named = (
            # Cross-responsibility host contract.
            self._apply_method_call_effects_named  # pyright: ignore[reportPrivateUsage]
        )
        current = env
        receiver, current = infer_expr_for_statement(expr.receiver, current)
        call_receiver = method_call_surface_receiver(
            receiver, current, expr.method_name
        )
        positional_expected, keyword_expected = method_expected_annotations(
            expr, call_receiver, current
        )
        args, arg_exprs, kwargs, kwarg_exprs, current = infer_call_parts_for_statement(
            expr.args,
            expr.kwargs,
            expr.kwarg_unpacks,
            current,
            positional_expected=positional_expected,
            keyword_expected=keyword_expected,
        )
        if receiver.type_set.is_top:
            value = AbstractValue.unknown(origin=f"method {expr.method_name}")
        elif kwargs:
            value = infer_method_call_named(
                expr,
                call_receiver,
                args,
                kwargs,
                current,
                arg_exprs,
                kwarg_exprs,
                readonly_receiver=has_cref_receiver(receiver),
                call_site=f"method:{id(expr)}",
            )
        else:
            value = infer_method_call_with_values(
                expr,
                call_receiver,
                args,
                current,
                arg_exprs,
                readonly_receiver=has_cref_receiver(receiver),
                call_site=f"method:{id(expr)}",
            )
        return value, apply_method_call_effects_named(
            expr,
            arg_exprs,
            kwarg_exprs,
            [call_receiver, *args],
            kwargs,
            current,
            call_site=f"method:{id(expr)}",
        )

    def _infer_raise_value_for_statement(
        self: _ExpressionInferenceHost, expr: Expr, env: TypeEnv
    ) -> TypeEnv:
        lookup_class_by_name = (
            # Cross-responsibility host contract.
            self._lookup_class_by_name  # pyright: ignore[reportPrivateUsage]
        )
        infer_expr_for_statement = (
            # Cross-responsibility host contract.
            self._infer_expr_for_statement  # pyright: ignore[reportPrivateUsage]
        )
        if isinstance(expr, Name) and lookup_class_by_name(expr.name) is not None:
            _, env = infer_expr_for_statement(NewObject(expr.name), env)
            return env
        if isinstance(expr, Call) and lookup_class_by_name(expr.name) is not None:
            _, env = infer_expr_for_statement(
                NewObject(expr.name, expr.args, expr.kwargs, expr.kwarg_unpacks),
                env,
            )
            return env
        _, env = infer_expr_for_statement(expr, env)
        return env

    def _infer_call_args(
        self: _ExpressionInferenceHost,
        arg_exprs: tuple[Expr, ...],
        env: TypeEnv,
    ) -> list[AbstractValue]:
        expand_star_arg = (
            # Cross-responsibility host contract.
            self._expand_star_arg  # pyright: ignore[reportPrivateUsage]
        )
        args: list[AbstractValue] = []
        for arg_expr in arg_exprs:
            if isinstance(arg_expr, StarArg):
                args.extend(expand_star_arg(self.infer_expr(arg_expr.value, env)))
            else:
                args.append(self.infer_expr(arg_expr, env))
        return args

    def _infer_call_args_and_exprs(
        self: _ExpressionInferenceHost, arg_exprs: tuple[Expr, ...], env: TypeEnv
    ) -> tuple[list[AbstractValue], list[Expr]]:
        expand_star_arg = (
            # Cross-responsibility host contract.
            self._expand_star_arg  # pyright: ignore[reportPrivateUsage]
        )
        star_arg_source_exprs = (
            # Cross-responsibility host contract.
            self._star_arg_source_exprs  # pyright: ignore[reportPrivateUsage]
        )
        args: list[AbstractValue] = []
        expanded_exprs: list[Expr] = []
        for arg_expr in arg_exprs:
            if isinstance(arg_expr, StarArg):
                source_expr = arg_expr.value
                value = self.infer_expr(source_expr, env)
                expanded = expand_star_arg(value)
                args.extend(expanded)
                expanded_exprs.extend(star_arg_source_exprs(source_expr, len(expanded)))
            else:
                args.append(self.infer_expr(arg_expr, env))
                expanded_exprs.append(arg_expr)
        return args, expanded_exprs

    def _infer_call_arg_for_statement(
        self: _ExpressionInferenceHost, arg_expr: Expr, env: TypeEnv
    ) -> tuple[list[AbstractValue], list[Expr], TypeEnv]:
        infer_call_arg_with_expected = (
            # Cross-responsibility host contract.
            self._infer_call_arg_for_statement_with_expected  # pyright: ignore[reportPrivateUsage]
        )
        return infer_call_arg_with_expected(arg_expr, env, None)

    def _infer_call_arg_for_statement_with_expected(
        self: _ExpressionInferenceHost,
        arg_expr: Expr,
        env: TypeEnv,
        expected: str | tuple[str | None, ...] | None,
    ) -> tuple[list[AbstractValue], list[Expr], TypeEnv]:
        star_arg_literal_elements = (
            # Cross-responsibility host contract.
            self._star_arg_literal_elements  # pyright: ignore[reportPrivateUsage]
        )
        infer_static_star_arg_literal = (
            # Cross-responsibility host contract.
            self._infer_static_star_arg_literal_for_statement  # pyright: ignore[reportPrivateUsage]
        )
        infer_expr_for_statement = (
            # Cross-responsibility host contract.
            self._infer_expr_for_statement  # pyright: ignore[reportPrivateUsage]
        )
        expand_star_arg = (
            # Cross-responsibility host contract.
            self._expand_star_arg  # pyright: ignore[reportPrivateUsage]
        )
        apply_iterable_consumption_effects = (
            # Cross-responsibility host contract.
            self._apply_iterable_consumption_effects  # pyright: ignore[reportPrivateUsage]
        )
        star_arg_source_exprs = (
            # Cross-responsibility host contract.
            self._star_arg_source_exprs  # pyright: ignore[reportPrivateUsage]
        )
        infer_lvalue_expr_for_statement = (
            # Cross-responsibility host contract.
            self._infer_lvalue_expr_for_statement  # pyright: ignore[reportPrivateUsage]
        )
        infer_expr_with_expected = (
            # Cross-responsibility host contract.
            self._infer_expr_for_statement_with_expected  # pyright: ignore[reportPrivateUsage]
        )
        if isinstance(arg_expr, StarArg):
            literal_elements = star_arg_literal_elements(arg_expr.value)
            if literal_elements is not None:
                return infer_static_star_arg_literal(literal_elements, env, expected)
            value, env = infer_expr_for_statement(arg_expr.value, env)
            expanded = expand_star_arg(value)
            env = apply_iterable_consumption_effects(arg_expr.value, value, env)
            return (
                expanded,
                star_arg_source_exprs(arg_expr.value, len(expanded)),
                env,
            )
        if is_potential_lvalue_expression(arg_expr):
            value, env, _, lvalue_target = infer_lvalue_expr_for_statement(
                arg_expr, env
            )
            stable_expr = lvalue_owner_expression_from_target(lvalue_target)
            return [value], [stable_expr or arg_expr], env
        value, env = (
            infer_expr_with_expected(arg_expr, env, expected)
            if expected is not None
            else infer_expr_for_statement(arg_expr, env)
        )
        return [value], [arg_expr], env

    def _star_arg_source_exprs(
        self: _ExpressionInferenceHost, source_expr: Expr, count: int
    ) -> list[Expr]:
        star_arg_literal_elements = (
            # Cross-responsibility host contract.
            self._star_arg_literal_elements  # pyright: ignore[reportPrivateUsage]
        )
        literal_elements = star_arg_literal_elements(source_expr)
        if literal_elements is None or len(literal_elements) != count:
            return [source_expr] * count
        return list(literal_elements)

    def _star_arg_literal_elements(
        self: _ExpressionInferenceHost, source_expr: Expr
    ) -> tuple[Expr, ...] | None:
        if isinstance(source_expr, (TupleLiteral, ListLiteral)):
            return source_expr.elements
        return None
