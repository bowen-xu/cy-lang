"""TypeFlow expected-type-driven expression inference responsibility."""

from __future__ import annotations

__all__ = ["ExpectedExpressionAnalysis"]

from collections.abc import Callable
from typing import Protocol

from typeflow.classes import ClassDef, FieldDef
from typeflow.domain import (
    AbstractValue,
    TypeEnv,
    TypeSet,
)
from typeflow.engine_model import TypeFlowError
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
    IndexAccess,
    Invoke,
    IsInstance,
    LambdaExpr,
    ListLiteral,
    LiteralPatternMatch,
    LocalFunctionExpr,
    MethodCall,
    Name,
    NewObject,
    RefOf,
    SetLiteral,
    StarArg,
    TupleLiteral,
    TuplePatternMatch,
    TypeIs,
    TypeOf,
    UnaryOp,
    UnsafeCast,
    VariantCons,
)
from typeflow.types import (
    TypeAliasResolver,
    TypeKey,
    TypeKind,
)


class _ExpectedExpressionHost(Protocol):
    """Host collaboration contract required for expected-type expression inference."""

    max_variant_members: int
    current_module: str | None = None
    type_resolver: TypeAliasResolver

    _infer_lambda: Callable[..., AbstractValue]
    _infer_local_function: Callable[..., AbstractValue]
    _infer_invoke_for_statement: Callable[..., tuple[AbstractValue, TypeEnv]]
    _new_object_expr_with_expected_class: Callable[..., Expr | None]
    _infer_new_object_for_statement: Callable[..., tuple[AbstractValue, TypeEnv]]
    _resolve_annotation: Callable[[str | None], str | None]
    _ref_of_target_expected_annotation: Callable[..., str | None]
    _infer_rvalue_ref_of_with_value: Callable[..., AbstractValue]
    _deref_ref_expected_annotation: Callable[..., str]
    _deref_value: Callable[..., AbstractValue]
    _typeof_subject_expected_annotation: Callable[..., str | None]
    _type_of_value: Callable[..., AbstractValue]
    _infer_call_for_statement_with_expected: Callable[
        ..., tuple[AbstractValue, TypeEnv] | None
    ]
    _infer_method_call_for_statement_with_expected: Callable[
        ..., tuple[AbstractValue, TypeEnv] | None
    ]
    _field_access_with_value: Callable[..., AbstractValue]
    _infer_expr_for_statement: Callable[..., tuple[AbstractValue, TypeEnv]]
    _unary_operand_expected_annotation: Callable[..., str | None]
    _read_cref_value: Callable[..., AbstractValue]
    _infer_unaryop: Callable[..., AbstractValue]
    _apply_unaryop_effects: Callable[..., TypeEnv]
    _infer_typeof_comparison_for_statement_with_expected: Callable[
        ..., tuple[AbstractValue, TypeEnv] | None
    ]
    _infer_binop_for_statement_with_expected: Callable[
        ..., tuple[AbstractValue, TypeEnv] | None
    ]
    _variant_cons_value_expected_annotation: Callable[..., str | None]
    _infer_variant_cons: Callable[..., AbstractValue]
    _infer_unsafe_cast: Callable[..., AbstractValue]
    _infer_isinstance_for_statement_with_expected: Callable[
        ..., tuple[AbstractValue, TypeEnv] | None
    ]
    _infer_type_is_for_statement_with_expected: Callable[
        ..., tuple[AbstractValue, TypeEnv] | None
    ]
    _infer_literal_pattern_match_for_statement_with_expected: Callable[
        ..., tuple[AbstractValue, TypeEnv] | None
    ]
    _infer_tuple_pattern_match_for_statement_with_expected: Callable[
        ..., tuple[AbstractValue, TypeEnv] | None
    ]
    _infer_class_pattern_match_for_statement_with_expected: Callable[
        ..., tuple[AbstractValue, TypeEnv] | None
    ]
    _infer_static_index_access_for_statement_with_expected: Callable[
        ..., tuple[AbstractValue, TypeEnv] | None
    ]
    _expected_tuple_element_annotations: Callable[..., tuple[str, ...] | None]
    _tuple_literal_from_values: Callable[..., AbstractValue]
    _expected_container_element_annotation: Callable[..., str | None]
    _list_literal_from_values: Callable[..., AbstractValue]
    _array_literal_from_values: Callable[..., AbstractValue]
    _set_literal_from_values: Callable[..., AbstractValue]
    _expected_dict_entry_annotations: Callable[..., tuple[str, str] | None]
    _dict_literal_from_values: Callable[..., AbstractValue]
    _infer_expected_collection_literal: Callable[
        ..., tuple[AbstractValue, TypeEnv] | None
    ]
    _annotation_members: Callable[..., tuple[TypeKey, ...]]
    _check_bool_like: Callable[..., None]
    _refine_condition_after_statement: Callable[..., tuple[TypeEnv, TypeEnv]]
    _lookup_class_by_name: Callable[..., ClassDef | None]
    _class_type_name_has_explicit_args: Callable[..., bool]
    _lookup_field: Callable[..., FieldDef | None]
    _annotation_contains_generic: Callable[..., bool]
    _resolve_import_alias_type: Callable[..., TypeKey]
    _bind_generic_annotation: Callable[..., bool]
    _check_class_type_arg_bounds: Callable[..., None]
    _closed_class_value_name: Callable[..., str]
    _canonical_class_value_name: Callable[..., str]
    _resolve_import_alias_name: Callable[..., str]
    _type_object_call_target: Callable[..., AbstractValue | None]
    _type_object_constructible_class_names: Callable[..., tuple[str, ...]]
    _static_expected_binding_value_for_expr: Callable[..., AbstractValue | None]
    _is_type_object_value: Callable[..., bool]
    _type_object_value_name: Callable[..., str]

    _infer_expr_for_statement_with_expected: Callable[
        ..., tuple[AbstractValue, TypeEnv]
    ]
    _infer_expected_special_form: Callable[..., tuple[AbstractValue, TypeEnv] | None]
    _infer_expected_operator_or_cast: Callable[
        ..., tuple[AbstractValue, TypeEnv] | None
    ]
    _expected_callable_type: Callable[..., TypeKey | None]
    _infer_conditional_expr_for_statement_with_expected: Callable[
        ..., tuple[AbstractValue, TypeEnv]
    ]
    _infer_field_access_for_statement_with_expected: Callable[
        ..., tuple[AbstractValue, TypeEnv] | None
    ]
    _field_access_receiver_expected_annotation: Callable[..., str | None]
    _constructor_receiver_candidate_class_name: Callable[..., str | None]


class ExpectedExpressionAnalysis:
    """Infer expressions based on expected types from statement context."""

    current_module: str | None = None

    def _infer_expected_special_form(
        self: _ExpectedExpressionHost,
        expr: Expr,
        env: TypeEnv,
        expected: str,
    ) -> tuple[AbstractValue, TypeEnv] | None:
        """Handle special forms for lambda, reference, deref, typeof, and construction with an expected type."""

        infer_lambda = (
            # Cross-responsibility host contract.
            self._infer_lambda  # pyright: ignore[reportPrivateUsage]
        )
        expected_callable_type = (
            # Cross-responsibility host contract.
            self._expected_callable_type  # pyright: ignore[reportPrivateUsage]
        )
        infer_local_function = (
            # Cross-responsibility host contract.
            self._infer_local_function  # pyright: ignore[reportPrivateUsage]
        )
        infer_invoke_for_statement = (
            # Cross-responsibility host contract.
            self._infer_invoke_for_statement  # pyright: ignore[reportPrivateUsage]
        )
        new_object_expr_with_expected_class = (
            # Cross-responsibility host contract.
            self._new_object_expr_with_expected_class  # pyright: ignore[reportPrivateUsage]
        )
        infer_new_object_for_statement = (
            # Cross-responsibility host contract.
            self._infer_new_object_for_statement  # pyright: ignore[reportPrivateUsage]
        )
        resolve_annotation = (
            # Cross-responsibility host contract.
            self._resolve_annotation  # pyright: ignore[reportPrivateUsage]
        )
        ref_of_target_expected_annotation = (
            # Cross-responsibility host contract.
            self._ref_of_target_expected_annotation  # pyright: ignore[reportPrivateUsage]
        )
        infer_expr_for_statement_with_expected = (
            # Cross-responsibility host contract.
            self._infer_expr_for_statement_with_expected  # pyright: ignore[reportPrivateUsage]
        )
        infer_rvalue_ref_of_with_value = (
            # Cross-responsibility host contract.
            self._infer_rvalue_ref_of_with_value  # pyright: ignore[reportPrivateUsage]
        )
        deref_ref_expected_annotation = (
            # Cross-responsibility host contract.
            self._deref_ref_expected_annotation  # pyright: ignore[reportPrivateUsage]
        )
        deref_value = (
            # Cross-responsibility host contract.
            self._deref_value  # pyright: ignore[reportPrivateUsage]
        )
        typeof_subject_expected_annotation = (
            # Cross-responsibility host contract.
            self._typeof_subject_expected_annotation  # pyright: ignore[reportPrivateUsage]
        )
        type_of_value = (
            # Cross-responsibility host contract.
            self._type_of_value  # pyright: ignore[reportPrivateUsage]
        )
        if isinstance(expr, LambdaExpr):
            return infer_lambda(expr, env, expected_callable_type(expected)), env
        if isinstance(expr, LocalFunctionExpr):
            return infer_local_function(
                expr, env, expected_callable_type(expected)
            ), env
        if isinstance(expr, Invoke):
            return infer_invoke_for_statement(expr, env, expected_return=expected)
        if isinstance(expr, NewObject):
            expected_expr = new_object_expr_with_expected_class(expr, expected)
            if expected_expr is not None:
                return infer_new_object_for_statement(
                    expected_expr, env, allocation_site_key=expr
                )
        if isinstance(expr, RefOf) and not isinstance(
            expr.target, (Name, FieldAccess, IndexAccess)
        ):
            target_expected = (
                resolve_annotation(expr.target_type)
                if expr.target_type is not None
                else ref_of_target_expected_annotation(expected, expr.kind)
            )
            if target_expected is not None:
                value, current = infer_expr_for_statement_with_expected(
                    expr.target, env, target_expected
                )
                return infer_rvalue_ref_of_with_value(expr, value), current
        if isinstance(expr, Deref):
            ref_expected = deref_ref_expected_annotation(expected)
            ref_value, current = infer_expr_for_statement_with_expected(
                expr.ref, env, ref_expected
            )
            return deref_value(ref_value, current), current
        if isinstance(expr, TypeOf):
            subject_expected = typeof_subject_expected_annotation(expected)
            if subject_expected is not None:
                value, current = infer_expr_for_statement_with_expected(
                    expr.expr, env, subject_expected
                )
                return type_of_value(value, current), current
        if (
            isinstance(expr, Call)
            and expr.name == "type"
            and len(expr.args) == 1
            and not expr.kwargs
            and not expr.kwarg_unpacks
        ):
            subject_expected = typeof_subject_expected_annotation(expected)
            if subject_expected is not None:
                value, current = infer_expr_for_statement_with_expected(
                    expr.args[0], env, subject_expected
                )
                return type_of_value(value, current), current
        return None

    def _infer_expected_operator_or_cast(
        self: _ExpectedExpressionHost,
        expr: Expr,
        env: TypeEnv,
        expected: str,
    ) -> tuple[AbstractValue, TypeEnv] | None:
        unary_operand_expected_annotation = (
            # Cross-responsibility host contract.
            self._unary_operand_expected_annotation  # pyright: ignore[reportPrivateUsage]
        )
        infer_expr_for_statement_with_expected = (
            # Cross-responsibility host contract.
            self._infer_expr_for_statement_with_expected  # pyright: ignore[reportPrivateUsage]
        )
        read_cref_value = (
            # Cross-responsibility host contract.
            self._read_cref_value  # pyright: ignore[reportPrivateUsage]
        )
        infer_unaryop = (
            # Cross-responsibility host contract.
            self._infer_unaryop  # pyright: ignore[reportPrivateUsage]
        )
        apply_unaryop_effects = (
            # Cross-responsibility host contract.
            self._apply_unaryop_effects  # pyright: ignore[reportPrivateUsage]
        )
        infer_typeof_comparison = (
            # Cross-responsibility host contract.
            self._infer_typeof_comparison_for_statement_with_expected  # pyright: ignore[reportPrivateUsage]
        )
        infer_binop = (
            # Cross-responsibility host contract.
            self._infer_binop_for_statement_with_expected  # pyright: ignore[reportPrivateUsage]
        )
        variant_cons_value_expected_annotation = (
            # Cross-responsibility host contract.
            self._variant_cons_value_expected_annotation  # pyright: ignore[reportPrivateUsage]
        )
        infer_variant_cons = (
            # Cross-responsibility host contract.
            self._infer_variant_cons  # pyright: ignore[reportPrivateUsage]
        )
        resolve_annotation = (
            # Cross-responsibility host contract.
            self._resolve_annotation  # pyright: ignore[reportPrivateUsage]
        )
        infer_unsafe_cast = (
            # Cross-responsibility host contract.
            self._infer_unsafe_cast  # pyright: ignore[reportPrivateUsage]
        )
        if isinstance(expr, UnaryOp):
            operand_expected = unary_operand_expected_annotation(expr.op, expected)
            if operand_expected is not None:
                operand, current = infer_expr_for_statement_with_expected(
                    expr.operand, env, operand_expected
                )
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
        if isinstance(expr, BinOp):
            value = infer_typeof_comparison(expr, env, expected)
            if value is not None:
                return value
            return infer_binop(expr, env, expected)
        if isinstance(expr, VariantCons):
            value_expected = variant_cons_value_expected_annotation(expr)
            if value_expected is not None:
                value, current = infer_expr_for_statement_with_expected(
                    expr.value, env, value_expected
                )
                return infer_variant_cons(expr, value), current
        if isinstance(expr, UnsafeCast):
            target = resolve_annotation(expr.target_type)
            if target is not None:
                value, current = infer_expr_for_statement_with_expected(
                    expr.value, env, target
                )
                return infer_unsafe_cast(expr, value), current
        return None

    def _infer_expr_for_statement_with_expected(
        self: _ExpectedExpressionHost,
        expr: Expr,
        env: TypeEnv,
        expected: str,
    ) -> tuple[AbstractValue, TypeEnv]:
        infer_call_for_statement_with_expected = (
            # Cross-responsibility host contract.
            self._infer_call_for_statement_with_expected  # pyright: ignore[reportPrivateUsage]
        )
        infer_method_call_for_statement_with_expected = (
            # Cross-responsibility host contract.
            self._infer_method_call_for_statement_with_expected  # pyright: ignore[reportPrivateUsage]
        )
        infer_field_access_for_statement_with_expected = (
            # Cross-responsibility host contract.
            self._infer_field_access_for_statement_with_expected  # pyright: ignore[reportPrivateUsage]
        )
        infer_isinstance_for_statement_with_expected = (
            # Cross-responsibility host contract.
            self._infer_isinstance_for_statement_with_expected  # pyright: ignore[reportPrivateUsage]
        )
        infer_type_is_for_statement_with_expected = (
            # Cross-responsibility host contract.
            self._infer_type_is_for_statement_with_expected  # pyright: ignore[reportPrivateUsage]
        )
        infer_literal_pattern_match_for_statement_with_expected = (
            # Cross-responsibility host contract.
            self._infer_literal_pattern_match_for_statement_with_expected  # pyright: ignore[reportPrivateUsage]
        )
        infer_tuple_pattern_match_for_statement_with_expected = (
            # Cross-responsibility host contract.
            self._infer_tuple_pattern_match_for_statement_with_expected  # pyright: ignore[reportPrivateUsage]
        )
        infer_class_pattern_match_for_statement_with_expected = (
            # Cross-responsibility host contract.
            self._infer_class_pattern_match_for_statement_with_expected  # pyright: ignore[reportPrivateUsage]
        )
        infer_conditional_expr_for_statement_with_expected = (
            # Cross-responsibility host contract.
            self._infer_conditional_expr_for_statement_with_expected  # pyright: ignore[reportPrivateUsage]
        )
        infer_static_index_access_for_statement_with_expected = (
            # Cross-responsibility host contract.
            self._infer_static_index_access_for_statement_with_expected  # pyright: ignore[reportPrivateUsage]
        )
        infer_expected_collection_literal = (
            # Cross-responsibility host contract.
            self._infer_expected_collection_literal  # pyright: ignore[reportPrivateUsage]
        )
        infer_expr_for_statement = (
            # Cross-responsibility host contract.
            self._infer_expr_for_statement  # pyright: ignore[reportPrivateUsage]
        )
        infer_expected_operator_or_cast = (
            # Narrow-responsibility collaborator
            self._infer_expected_operator_or_cast  # pyright: ignore[reportPrivateUsage]
        )
        # Cross-responsibility host contract.
        special = self._infer_expected_special_form(  # pyright: ignore[reportPrivateUsage]
            expr, env, expected
        )
        if special is not None:
            return special
        if isinstance(expr, Call):
            value = infer_call_for_statement_with_expected(expr, env, expected)
            if value is not None:
                return value
        if isinstance(expr, MethodCall):
            value = infer_method_call_for_statement_with_expected(expr, env, expected)
            if value is not None:
                return value
        if isinstance(expr, FieldAccess):
            value = infer_field_access_for_statement_with_expected(expr, env, expected)
            if value is not None:
                return value
        operator_or_cast = infer_expected_operator_or_cast(expr, env, expected)
        if operator_or_cast is not None:
            return operator_or_cast
        if isinstance(expr, IsInstance):
            value = infer_isinstance_for_statement_with_expected(expr, env, expected)
            if value is not None:
                return value
        if isinstance(expr, TypeIs):
            value = infer_type_is_for_statement_with_expected(expr, env, expected)
            if value is not None:
                return value
        if isinstance(expr, LiteralPatternMatch):
            value = infer_literal_pattern_match_for_statement_with_expected(
                expr, env, expected
            )
            if value is not None:
                return value
        if isinstance(expr, TuplePatternMatch):
            value = infer_tuple_pattern_match_for_statement_with_expected(
                expr, env, expected
            )
            if value is not None:
                return value
        if isinstance(expr, ClassPatternMatch):
            value = infer_class_pattern_match_for_statement_with_expected(
                expr, env, expected
            )
            if value is not None:
                return value
        if isinstance(expr, ConditionalExpr):
            return infer_conditional_expr_for_statement_with_expected(
                expr, env, expected
            )
        if isinstance(expr, IndexAccess):
            value = infer_static_index_access_for_statement_with_expected(
                expr, env, expected
            )
            if value is not None:
                return value
        value = infer_expected_collection_literal(expr, env, expected)
        if value is not None:
            return value
        return infer_expr_for_statement(expr, env)

    def _infer_expected_collection_literal(
        self: _ExpectedExpressionHost,
        expr: Expr,
        env: TypeEnv,
        expected: str,
    ) -> tuple[AbstractValue, TypeEnv] | None:
        """Infer tuple/list/array/set/dict literals from the expected type."""
        expected_tuple_element_annotations = (
            # Cross-responsibility host contract.
            self._expected_tuple_element_annotations  # pyright: ignore[reportPrivateUsage]
        )
        infer_expr_for_statement_with_expected = (
            # Cross-responsibility host contract.
            self._infer_expr_for_statement_with_expected  # pyright: ignore[reportPrivateUsage]
        )
        tuple_literal_from_values = (
            # Cross-responsibility host contract.
            self._tuple_literal_from_values  # pyright: ignore[reportPrivateUsage]
        )
        expected_container_element_annotation = (
            # Cross-responsibility host contract.
            self._expected_container_element_annotation  # pyright: ignore[reportPrivateUsage]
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
        expected_dict_entry_annotations = (
            # Cross-responsibility host contract.
            self._expected_dict_entry_annotations  # pyright: ignore[reportPrivateUsage]
        )
        dict_literal_from_values = (
            # Cross-responsibility host contract.
            self._dict_literal_from_values  # pyright: ignore[reportPrivateUsage]
        )
        if isinstance(expr, TupleLiteral):
            element_expected = expected_tuple_element_annotations(
                expected, len(expr.elements)
            )
            if element_expected is None:
                return None
            current = env
            element_values: list[AbstractValue] = []
            for element, element_annotation in zip(
                expr.elements, element_expected, strict=True
            ):
                element_value, current = infer_expr_for_statement_with_expected(
                    element, current, element_annotation
                )
                element_values.append(element_value)
            return tuple_literal_from_values(element_values, env=current), current

        if isinstance(expr, (ListLiteral, ArrayLiteral, SetLiteral)):
            kind = (
                {TypeKind.LIST, TypeKind.ILIST}
                if isinstance(expr, ListLiteral)
                else {TypeKind.ARRAY}
                if isinstance(expr, ArrayLiteral)
                else {TypeKind.SET}
            )
            element_expected = expected_container_element_annotation(expected, kind)
            if element_expected is None:
                return None
            current = env
            container_values: list[AbstractValue] = []
            for element in expr.elements:
                element_value, current = infer_expr_for_statement_with_expected(
                    element, current, element_expected
                )
                container_values.append(element_value)
            if isinstance(expr, ListLiteral):
                value = list_literal_from_values(expr, container_values, env=current)
            elif isinstance(expr, ArrayLiteral):
                value = array_literal_from_values(
                    expr, tuple(container_values), env=current
                )
            else:
                value = set_literal_from_values(expr, container_values, env=current)
            return value, current

        if not isinstance(expr, DictLiteral):
            return None
        dict_expected = expected_dict_entry_annotations(expected)
        if dict_expected is None:
            return None
        key_expected, value_expected = dict_expected
        current = env
        entries: list[tuple[AbstractValue, AbstractValue]] = []
        for key_expr, value_expr in expr.entries:
            key_value, current = infer_expr_for_statement_with_expected(
                key_expr, current, key_expected
            )
            value, current = infer_expr_for_statement_with_expected(
                value_expr, current, value_expected
            )
            entries.append((key_value, value))
        return dict_literal_from_values(expr, entries, env=current), current

    def _expected_callable_type(
        self: _ExpectedExpressionHost, expected: str
    ) -> TypeKey | None:
        annotation_members = (
            # Cross-responsibility host contract.
            self._annotation_members  # pyright: ignore[reportPrivateUsage]
        )
        try:
            members = annotation_members(expected)
        except TypeFlowError:
            return None
        if len(members) != 1:
            return None
        member = members[0]
        return member if member.kind == TypeKind.CALLABLE and member.args else None

    def _infer_conditional_expr_for_statement_with_expected(
        self: _ExpectedExpressionHost,
        expr: ConditionalExpr,
        env: TypeEnv,
        expected: str,
    ) -> tuple[AbstractValue, TypeEnv]:
        infer_expr_for_statement = (
            # Cross-responsibility host contract.
            self._infer_expr_for_statement  # pyright: ignore[reportPrivateUsage]
        )
        check_bool_like = (
            # Cross-responsibility host contract.
            self._check_bool_like  # pyright: ignore[reportPrivateUsage]
        )
        refine_condition_after_statement = (
            # Cross-responsibility host contract.
            self._refine_condition_after_statement  # pyright: ignore[reportPrivateUsage]
        )
        infer_expr_for_statement_with_expected = (
            # Cross-responsibility host contract.
            self._infer_expr_for_statement_with_expected  # pyright: ignore[reportPrivateUsage]
        )
        condition_value, condition_env = infer_expr_for_statement(expr.condition, env)
        check_bool_like(condition_value, "conditional expression")
        true_env, false_env = refine_condition_after_statement(
            expr.condition, condition_value, condition_env
        )
        true_value, true_out = infer_expr_for_statement_with_expected(
            expr.true_expr, true_env, expected
        )
        false_value, false_out = infer_expr_for_statement_with_expected(
            expr.false_expr, false_env, expected
        )
        value = true_value.join(false_value, max_members=self.max_variant_members)
        out = true_out.join(false_out, max_members=self.max_variant_members)
        return value, out

    def _infer_field_access_for_statement_with_expected(
        self: _ExpectedExpressionHost,
        expr: FieldAccess,
        env: TypeEnv,
        expected: str,
    ) -> tuple[AbstractValue, TypeEnv] | None:
        field_access_receiver_expected_annotation = (
            # Cross-responsibility host contract.
            self._field_access_receiver_expected_annotation  # pyright: ignore[reportPrivateUsage]
        )
        infer_expr_for_statement_with_expected = (
            # Cross-responsibility host contract.
            self._infer_expr_for_statement_with_expected  # pyright: ignore[reportPrivateUsage]
        )
        field_access_with_value = (
            # Cross-responsibility host contract.
            self._field_access_with_value  # pyright: ignore[reportPrivateUsage]
        )
        receiver_expected = field_access_receiver_expected_annotation(
            expr, env, expected
        )
        if receiver_expected is None:
            return None
        receiver, current = infer_expr_for_statement_with_expected(
            expr.receiver, env, receiver_expected
        )
        value = field_access_with_value(expr, receiver, current)
        return value, current

    def _field_access_receiver_expected_annotation(
        self: _ExpectedExpressionHost,
        expr: FieldAccess,
        env: TypeEnv,
        expected: str,
    ) -> str | None:
        constructor_receiver_candidate_class_name = (
            # Cross-responsibility host contract.
            self._constructor_receiver_candidate_class_name  # pyright: ignore[reportPrivateUsage]
        )
        lookup_class_by_name = (
            # Cross-responsibility host contract.
            self._lookup_class_by_name  # pyright: ignore[reportPrivateUsage]
        )
        class_type_name_has_explicit_args = (
            # Cross-responsibility host contract.
            self._class_type_name_has_explicit_args  # pyright: ignore[reportPrivateUsage]
        )
        lookup_field = (
            # Cross-responsibility host contract.
            self._lookup_field  # pyright: ignore[reportPrivateUsage]
        )
        annotation_contains_generic = (
            # Cross-responsibility host contract.
            self._annotation_contains_generic  # pyright: ignore[reportPrivateUsage]
        )
        annotation_members = (
            # Cross-responsibility host contract.
            self._annotation_members  # pyright: ignore[reportPrivateUsage]
        )
        resolve_import_alias_type = (
            # Cross-responsibility host contract.
            self._resolve_import_alias_type  # pyright: ignore[reportPrivateUsage]
        )
        bind_generic_annotation = (
            # Cross-responsibility host contract.
            self._bind_generic_annotation  # pyright: ignore[reportPrivateUsage]
        )
        check_class_type_arg_bounds = (
            # Cross-responsibility host contract.
            self._check_class_type_arg_bounds  # pyright: ignore[reportPrivateUsage]
        )
        closed_class_value_name = (
            # Cross-responsibility host contract.
            self._closed_class_value_name  # pyright: ignore[reportPrivateUsage]
        )
        canonical_class_value_name = (
            # Cross-responsibility host contract.
            self._canonical_class_value_name  # pyright: ignore[reportPrivateUsage]
        )
        class_name = constructor_receiver_candidate_class_name(expr.receiver, env)
        if class_name is None:
            return None
        class_def = lookup_class_by_name(class_name)
        if (
            class_def is None
            or not class_def.type_params
            or class_type_name_has_explicit_args(class_name, class_def)
        ):
            return None
        field_def = lookup_field(class_def, expr.field_name)
        if field_def is None:
            return None
        type_params = set(class_def.type_params)
        previous_module = self.current_module
        if class_def.module is not None:
            self.current_module = class_def.module
        try:
            if not annotation_contains_generic(field_def.annotation, type_params):
                return None
            expected_members = TypeSet.from_iterable(annotation_members(expected))
            pattern = resolve_import_alias_type(
                self.type_resolver.resolve(
                    field_def.annotation,
                    module=class_def.module or self.current_module,
                )
            )
            bindings: dict[str, TypeSet] = {}
            if not bind_generic_annotation(
                pattern, expected_members, type_params, bindings
            ):
                return None
        except (TypeFlowError, ValueError):
            return None
        finally:
            self.current_module = previous_module
        storage_bindings = {
            name: bindings[name].to_storage_type()
            for name in class_def.type_params
            if name in bindings
        }
        if len(storage_bindings) != len(class_def.type_params):
            return None
        try:
            check_class_type_arg_bounds(
                class_def, storage_bindings, len(class_def.type_params)
            )
        except TypeFlowError:
            return None
        return closed_class_value_name(
            canonical_class_value_name(class_name, class_def),
            class_def,
            storage_bindings,
        )

    def _constructor_receiver_candidate_class_name(
        self: _ExpectedExpressionHost, receiver: Expr, env: TypeEnv
    ) -> str | None:
        resolve_import_alias_name = (
            # Cross-responsibility host contract.
            self._resolve_import_alias_name  # pyright: ignore[reportPrivateUsage]
        )
        type_object_call_target = (
            # Cross-responsibility host contract.
            self._type_object_call_target  # pyright: ignore[reportPrivateUsage]
        )
        type_object_constructible_class_names = (
            # Cross-responsibility host contract.
            self._type_object_constructible_class_names  # pyright: ignore[reportPrivateUsage]
        )
        static_expected_binding_value_for_expr = (
            # Cross-responsibility host contract.
            self._static_expected_binding_value_for_expr  # pyright: ignore[reportPrivateUsage]
        )
        is_type_object_value = (
            # Cross-responsibility host contract.
            self._is_type_object_value  # pyright: ignore[reportPrivateUsage]
        )
        type_object_value_name = (
            # Cross-responsibility host contract.
            self._type_object_value_name  # pyright: ignore[reportPrivateUsage]
        )
        if isinstance(receiver, NewObject):
            return resolve_import_alias_name(receiver.class_name)
        if isinstance(receiver, Call):
            if receiver.kwarg_unpacks or any(
                isinstance(arg, StarArg) for arg in receiver.args
            ):
                return None
            type_object = type_object_call_target(receiver.name, env)
            if type_object is None:
                return None
            class_names = type_object_constructible_class_names(
                receiver.name, type_object
            )
            if len(class_names) != 1:
                return None
            return class_names[0]
        if isinstance(receiver, Invoke):
            if receiver.kwarg_unpacks or any(
                isinstance(arg, StarArg) for arg in receiver.args
            ):
                return None
            type_object = static_expected_binding_value_for_expr(
                receiver.callable_expr, env
            )
            if type_object is None or not is_type_object_value(type_object):
                return None
            class_names = type_object_constructible_class_names(
                type_object_value_name(type_object),
                type_object,
            )
            if len(class_names) != 1:
                return None
            return class_names[0]
        return None
