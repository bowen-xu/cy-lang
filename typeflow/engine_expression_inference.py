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
    """语句表达式推导所需的 dispatch、effect 与 lvalue 协作契约。"""

    _infer_conditional_expr_for_statement: Callable[..., tuple[AbstractValue, TypeEnv]]
    _infer_short_circuit_boolop_for_statement: Callable[..., tuple[AbstractValue, TypeEnv]]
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
    _infer_expr_for_statement_with_expected: Callable[..., tuple[AbstractValue, TypeEnv]]

    _infer_expr_for_statement: Callable[..., tuple[AbstractValue, TypeEnv]]
    _infer_call_for_statement: Callable[..., tuple[AbstractValue, TypeEnv]]
    _infer_method_call_for_statement: Callable[..., tuple[AbstractValue, TypeEnv]]
    _infer_collection_literal_for_statement: Callable[..., tuple[AbstractValue, TypeEnv]]
    _infer_binary_for_statement: Callable[..., tuple[AbstractValue, TypeEnv]]
    _infer_unary_for_statement: Callable[..., tuple[AbstractValue, TypeEnv]]
    _infer_field_or_index_for_statement: Callable[..., tuple[AbstractValue, TypeEnv]]
    _infer_reference_expression_for_statement: Callable[..., tuple[AbstractValue, TypeEnv]]
    _infer_raise_value_for_statement: Callable[..., TypeEnv]
    _infer_call_args: Callable[..., list[AbstractValue]]
    _infer_call_args_and_exprs: Callable[..., tuple[list[AbstractValue], list[Expr]]]
    _infer_call_arg_for_statement: Callable[..., tuple[list[AbstractValue], list[Expr], TypeEnv]]
    _infer_call_arg_for_statement_with_expected: Callable[
        ..., tuple[list[AbstractValue], list[Expr], TypeEnv]
    ]
    _star_arg_source_exprs: Callable[..., list[Expr]]
    _star_arg_literal_elements: Callable[..., tuple[Expr, ...] | None]


class ExpressionInference:
    """推导语句上下文中的表达式、raise 和调用参数。"""

    def _infer_expr_for_statement(
        self: _ExpressionInferenceHost, expr: Expr, env: TypeEnv
    ) -> tuple[AbstractValue, TypeEnv]:
        if not env.reachable:
            return AbstractValue.bottom(), env
        if isinstance(expr, ConditionalExpr):
            return self._infer_conditional_expr_for_statement(expr, env)
        if isinstance(expr, BinOp) and expr.op in {"and", "or"}:
            return self._infer_short_circuit_boolop_for_statement(expr, env)
        if isinstance(expr, Call):
            return self._infer_call_for_statement(expr, env)
        if isinstance(expr, MethodCall):
            return self._infer_method_call_for_statement(expr, env)
        if isinstance(expr, Invoke):
            return self._infer_invoke_for_statement(expr, env)
        if isinstance(expr, Move):
            return self._infer_move_for_statement(expr, env)
        if isinstance(expr, NewObject):
            return self._infer_new_object_for_statement(expr, env)
        if isinstance(expr, PlacementNew):
            return self._infer_placement_new_for_statement(expr, env)
        if isinstance(expr, PlacementArray):
            return self._infer_placement_array_for_statement(expr, env)
        if isinstance(expr, (ListLiteral, ArrayLiteral, SetLiteral, TupleLiteral, DictLiteral)):
            return self._infer_collection_literal_for_statement(expr, env)
        if isinstance(expr, BinOp):
            return self._infer_binary_for_statement(expr, env)
        if isinstance(expr, UnaryOp):
            return self._infer_unary_for_statement(expr, env)
        if isinstance(expr, (FieldAccess, IndexAccess)):
            return self._infer_field_or_index_for_statement(expr, env)
        if isinstance(expr, (SliceExpr, Deref, RefOf)):
            return self._infer_reference_expression_for_statement(expr, env)
        if isinstance(expr, TypeOf):
            value, current = self._infer_expr_for_statement(expr.expr, env)
            return self._type_of_value(value, current), current
        if isinstance(expr, TypeIs):
            value, current = self._infer_expr_for_statement(expr.expr, env)
            return self._infer_type_is_expr(expr, value, current), current
        if isinstance(expr, VariantCons):
            value, current = self._infer_expr_for_statement(expr.value, env)
            return self._infer_variant_cons(expr, value), current
        if isinstance(expr, UnsafeCast):
            value, current = self._infer_expr_for_statement(expr.value, env)
            return self._infer_unsafe_cast(expr, value), current
        if isinstance(expr, IsInstance):
            value, current = self._infer_expr_for_statement(expr.expr, env)
            return self._infer_isinstance_expr(expr, value, current), current
        if isinstance(expr, HasAttr):
            value, current = self._infer_expr_for_statement(expr.expr, env)
            return self._has_attr_value(value, expr.attr_name), current
        if isinstance(expr, LiteralPatternMatch):
            subject, current = self._infer_expr_for_statement(expr.subject, env)
            literal, current = self._infer_expr_for_statement(expr.literal, current)
            return self._literal_pattern_match_value(subject, literal), current
        if isinstance(expr, TuplePatternMatch):
            value, current = self._infer_expr_for_statement(expr.subject, env)
            current = self._infer_match_pattern_literals_for_statement(expr.elements, current)
            return self._tuple_pattern_match_value(value, expr.elements), current
        if isinstance(expr, ClassPatternMatch):
            value, current = self._infer_expr_for_statement(expr.subject, env)
            current = self._infer_match_pattern_literals_for_statement((expr.pattern,), current)
            return self._class_pattern_match_value(
                expr.subject, value, expr.pattern, current
            ), current
        value = self.infer_expr(expr, env)
        return value, env

    def _infer_collection_literal_for_statement(
        self: _ExpressionInferenceHost,
        expr: Expr,
        env: TypeEnv,
    ) -> tuple[AbstractValue, TypeEnv]:
        """按容器语法单元推导 collection literal 及其子表达式。"""
        current = env
        if isinstance(expr, DictLiteral):
            entries: list[tuple[AbstractValue, AbstractValue]] = []
            for key_expr, value_expr in expr.entries:
                key_value, current = self._infer_expr_for_statement(key_expr, current)
                item_value, current = self._infer_expr_for_statement(
                    value_expr, current
                )
                entries.append((key_value, item_value))
            return self._dict_literal_from_values(expr, entries, env=current), current

        if isinstance(expr, (ListLiteral, ArrayLiteral, SetLiteral, TupleLiteral)):
            element_values: list[AbstractValue] = []
            for element in expr.elements:
                element_value, current = self._infer_expr_for_statement(element, current)
                element_values.append(element_value)
            if isinstance(expr, ListLiteral):
                return self._list_literal_from_values(
                    expr, element_values, env=current
                ), current
            if isinstance(expr, ArrayLiteral):
                return self._array_literal_from_values(
                    expr, tuple(element_values), env=current
                ), current
            if isinstance(expr, SetLiteral):
                return self._set_literal_from_values(expr, element_values, env=current), current
            return self._tuple_literal_from_values(element_values, env=current), current
        raise TypeFlowError("unsupported collection literal")

    def _infer_binary_for_statement(
        self: _ExpressionInferenceHost, expr: BinOp, env: TypeEnv
    ) -> tuple[AbstractValue, TypeEnv]:
        """推导二元运算并应用其 operand effect。"""
        left, current = self._infer_expr_for_statement(expr.left, env)
        right, current = self._infer_expr_for_statement(expr.right, current)
        left = self._read_cref_value(left, current)
        right = self._read_cref_value(right, current)
        if expr.op in {"in", "not in"}:
            right = self._read_ref_like_value(right, current)
        value = self._infer_binop(expr.op, left, right, site_key=f"binop:{id(expr)}")
        current = self._apply_binop_effects(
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
        """推导一元运算并应用 operand effect。"""
        operand, current = self._infer_expr_for_statement(expr.operand, env)
        operand = self._read_cref_value(operand, current)
        value = self._infer_unaryop(expr.op, operand)
        current = self._apply_unaryop_effects(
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
        """推导 field/index access 及其 receiver/index effect。"""
        if isinstance(expr, FieldAccess):
            if isinstance(expr.receiver, Name):
                binding = env.lookup(expr.receiver.name)
                if binding is None or not binding.initialized:
                    module_attr = self._module_namespace_attr_value(
                        expr.receiver.name, expr.field_name
                    )
                    if module_attr is not None:
                        return module_attr, env
            receiver, current = self._infer_expr_for_statement(expr.receiver, env)
            return self._field_access_with_value(expr, receiver, current), current

        receiver, current = self._infer_expr_for_statement(expr.receiver, env)
        index, current = self._infer_expr_for_statement(expr.index, current)
        value = self._index_access_with_values(expr, receiver, index, current)
        current = self._apply_sequence_getitem_effects(
            expr.receiver, receiver, expr.index, index, current
        )
        return self._reject_deallocated_region_value(value, current, "index access"), current

    def _infer_reference_expression_for_statement(
        self: _ExpressionInferenceHost,
        expr: SliceExpr | Deref | RefOf,
        env: TypeEnv,
    ) -> tuple[AbstractValue, TypeEnv]:
        """推导 slice/deref/ref-of 语法族及其 lvalue effect。"""
        if isinstance(expr, SliceExpr):
            current = env
            for part_name, part in (
                ("start", expr.start),
                ("stop", expr.stop),
                ("step", expr.step),
            ):
                if part is None:
                    continue
                value, current = self._infer_expr_for_statement(part, current)
                self._check_int_index(value, f"slice {part_name}")
            return AbstractValue.of_type(
                "slice",
                const_value=expr if self._slice_has_constant_bounds(expr) else UNKNOWN_CONST,
                origin="slice",
            ), current
        if isinstance(expr, Deref):
            ref_value, current = self._infer_expr_for_statement(expr.ref, env)
            return self._deref_value(ref_value, current), current

        if isinstance(expr.target, IndexAccess):
            current = env
            receiver, current, receiver_name, lvalue_owner = (
                self._infer_lvalue_expr_for_statement(expr.target.receiver, current)
            )
            index, current = self._infer_expr_for_statement(expr.target.index, current)
            value = self._infer_index_ref_of_with_lvalue(
                expr, receiver, index, receiver_name, lvalue_owner, current
            )
            current = self._apply_sequence_getitem_effects(
                expr.target.receiver, receiver, expr.target.index, index, current
            )
            return value, current
        if isinstance(expr.target, FieldAccess):
            receiver, current, receiver_name, lvalue_owner = (
                self._infer_lvalue_expr_for_statement(expr.target.receiver, env)
            )
            return self._infer_field_ref_of_with_lvalue(
                expr, receiver, receiver_name, lvalue_owner, current
            ), current
        if isinstance(expr.target, Name):
            return self._infer_ref_of(expr, env), env
        if expr.kind in {"ref", "cref", "vref"}:
            value, current = self._infer_expr_for_statement(expr.target, env)
            return self._infer_rvalue_ref_of_with_value(expr, value), current
        raise TypeFlowError("reference target must be a name, field, or index lvalue")

    def _infer_call_for_statement(
        self: _ExpressionInferenceHost, expr: Call, env: TypeEnv
    ) -> tuple[AbstractValue, TypeEnv]:
        """推导普通调用及其静态 iterator/allocation effect。"""
        positional_expected, keyword_expected = self._call_expected_annotations(
            expr.name, expr.args, expr.kwargs, expr.kwarg_unpacks, env
        )
        args, arg_exprs, kwargs, kwarg_exprs, current = (
            self._infer_call_parts_for_statement(
                expr.args,
                expr.kwargs,
                expr.kwarg_unpacks,
                env,
                positional_expected=positional_expected,
                keyword_expected=keyword_expected,
            )
        )
        value = self._infer_call_named(
            expr.name,
            args,
            kwargs,
            current,
            arg_exprs,
            kwarg_exprs,
            call_site=f"call:{id(expr)}",
        )
        if self._next_call_is_definitely_exhausted(expr, args, kwargs):
            return value, TypeEnv.unreachable()
        current = self._advance_static_next_iterator(
            expr, current, arg_exprs, kwarg_exprs
        )
        current = self._advance_alloc_generations_for_call(
            expr.name, args, current, call_site=f"call:{id(expr)}"
        )
        return value, self._apply_call_effects_named(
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
        """推导方法调用及其 receiver/argument effect。"""
        current = env
        receiver, current = self._infer_expr_for_statement(expr.receiver, current)
        call_receiver = self._method_call_surface_receiver(
            receiver, current, expr.method_name
        )
        positional_expected, keyword_expected = self._method_expected_annotations(
            expr, call_receiver, current
        )
        args, arg_exprs, kwargs, kwarg_exprs, current = (
            self._infer_call_parts_for_statement(
                expr.args,
                expr.kwargs,
                expr.kwarg_unpacks,
                current,
                positional_expected=positional_expected,
                keyword_expected=keyword_expected,
            )
        )
        if receiver.type_set.is_top:
            value = AbstractValue.unknown(origin=f"method {expr.method_name}")
        elif kwargs:
            value = self._infer_method_call_named(
                expr,
                call_receiver,
                args,
                kwargs,
                current,
                arg_exprs,
                kwarg_exprs,
                readonly_receiver=self._has_cref_receiver(receiver),
                call_site=f"method:{id(expr)}",
            )
        else:
            value = self._infer_method_call_with_values(
                expr,
                call_receiver,
                args,
                current,
                arg_exprs,
                readonly_receiver=self._has_cref_receiver(receiver),
                call_site=f"method:{id(expr)}",
            )
        return value, self._apply_method_call_effects_named(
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
        if isinstance(expr, Name) and self._lookup_class_by_name(expr.name) is not None:
            _, env = self._infer_expr_for_statement(NewObject(expr.name), env)
            return env
        if isinstance(expr, Call) and self._lookup_class_by_name(expr.name) is not None:
            _, env = self._infer_expr_for_statement(
                NewObject(expr.name, expr.args, expr.kwargs, expr.kwarg_unpacks),
                env,
            )
            return env
        _, env = self._infer_expr_for_statement(expr, env)
        return env

    def _infer_call_args(
        self: _ExpressionInferenceHost,
        arg_exprs: tuple[Expr, ...],
        env: TypeEnv,
    ) -> list[AbstractValue]:
        args: list[AbstractValue] = []
        for arg_expr in arg_exprs:
            if isinstance(arg_expr, StarArg):
                args.extend(self._expand_star_arg(self.infer_expr(arg_expr.value, env)))
            else:
                args.append(self.infer_expr(arg_expr, env))
        return args

    def _infer_call_args_and_exprs(
        self: _ExpressionInferenceHost, arg_exprs: tuple[Expr, ...], env: TypeEnv
    ) -> tuple[list[AbstractValue], list[Expr]]:
        args: list[AbstractValue] = []
        expanded_exprs: list[Expr] = []
        for arg_expr in arg_exprs:
            if isinstance(arg_expr, StarArg):
                source_expr = arg_expr.value
                value = self.infer_expr(source_expr, env)
                expanded = self._expand_star_arg(value)
                args.extend(expanded)
                expanded_exprs.extend(self._star_arg_source_exprs(source_expr, len(expanded)))
            else:
                args.append(self.infer_expr(arg_expr, env))
                expanded_exprs.append(arg_expr)
        return args, expanded_exprs

    def _infer_call_arg_for_statement(
        self: _ExpressionInferenceHost, arg_expr: Expr, env: TypeEnv
    ) -> tuple[list[AbstractValue], list[Expr], TypeEnv]:
        return self._infer_call_arg_for_statement_with_expected(arg_expr, env, None)

    def _infer_call_arg_for_statement_with_expected(
        self: _ExpressionInferenceHost,
        arg_expr: Expr,
        env: TypeEnv,
        expected: str | tuple[str | None, ...] | None,
    ) -> tuple[list[AbstractValue], list[Expr], TypeEnv]:
        if isinstance(arg_expr, StarArg):
            literal_elements = self._star_arg_literal_elements(arg_expr.value)
            if literal_elements is not None:
                return self._infer_static_star_arg_literal_for_statement(
                    literal_elements, env, expected
                )
            value, env = self._infer_expr_for_statement(arg_expr.value, env)
            expanded = self._expand_star_arg(value)
            env = self._apply_iterable_consumption_effects(arg_expr.value, value, env)
            return (
                expanded,
                self._star_arg_source_exprs(arg_expr.value, len(expanded)),
                env,
            )
        if is_potential_lvalue_expression(arg_expr):
            value, env, _, lvalue_target = self._infer_lvalue_expr_for_statement(arg_expr, env)
            stable_expr = lvalue_owner_expression_from_target(lvalue_target)
            return [value], [stable_expr or arg_expr], env
        value, env = (
            self._infer_expr_for_statement_with_expected(arg_expr, env, expected)
            if expected is not None
            else self._infer_expr_for_statement(arg_expr, env)
        )
        return [value], [arg_expr], env

    def _star_arg_source_exprs(
        self: _ExpressionInferenceHost, source_expr: Expr, count: int
    ) -> list[Expr]:
        literal_elements = self._star_arg_literal_elements(source_expr)
        if literal_elements is None or len(literal_elements) != count:
            return [source_expr] * count
        return list(literal_elements)

    def _star_arg_literal_elements(
        self: _ExpressionInferenceHost, source_expr: Expr
    ) -> tuple[Expr, ...] | None:
        if isinstance(source_expr, (TupleLiteral, ListLiteral)):
            return source_expr.elements
        return None
