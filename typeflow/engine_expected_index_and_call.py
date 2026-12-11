"""Expected type inference responsibility for TypeFlow indexing, construction, and calls."""

from __future__ import annotations

__all__ = ["ExpectedIndexCallAnalysis"]

from collections.abc import Callable
from dataclasses import replace
from typing import Protocol

from typeflow.classes import ClassDef
from typeflow.domain import (
    AbstractValue,
    TypeEnv,
    TypeSet,
)
from typeflow.engine_helpers import (
    is_static_dict_key,
    slice_const,
)
from typeflow.engine_model import TypeFlowError
from typeflow.model import (
    Call,
    DictLiteral,
    Expr,
    IndexAccess,
    ListLiteral,
    NewObject,
    SliceExpr,
    TupleLiteral,
)
from typeflow.types import TypeKey, TypeKind


class _ExpectedIndexCallHost(Protocol):
    """Minimal host collaboration contract required for expected index/call analysis."""

    _infer_expr_for_statement_with_expected: Callable[
        ..., tuple[AbstractValue, TypeEnv]
    ]
    _infer_expr_for_statement: Callable[..., tuple[AbstractValue, TypeEnv]]
    _tuple_literal_from_values: Callable[..., AbstractValue]
    _list_literal_from_values: Callable[..., AbstractValue]
    _dict_literal_from_values: Callable[..., AbstractValue]
    _index_access_with_values: Callable[..., AbstractValue]
    _reject_deallocated_region_value: Callable[..., AbstractValue]
    _annotation_members: Callable[..., tuple[TypeKey, ...]]
    _static_expected_binding_value_for_expr: Callable[..., AbstractValue | None]
    _slice_has_constant_bounds: Callable[..., bool]
    _static_slice_step_is_zero: Callable[..., bool]
    _expected_container_element_annotation: Callable[..., str | None]
    _expected_tuple_element_annotations: Callable[..., tuple[str, ...] | None]
    _constructor_expected_annotations: Callable[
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
    _infer_new_object_with_values: Callable[..., AbstractValue]
    _apply_constructor_effects: Callable[..., TypeEnv]
    _resolve_import_alias_name: Callable[..., str]
    _lookup_class_by_name: Callable[..., ClassDef | None]
    _class_type_name_has_explicit_args: Callable[..., bool]
    _canonical_class_value_name: Callable[..., str]
    _builtin_call_expected_annotations: Callable[
        ...,
        tuple[tuple[str | None, ...] | None, dict[str, str | None] | None] | None,
    ]
    _call_expected_annotations: Callable[
        ...,
        tuple[tuple[str | None, ...] | None, dict[str, str | None] | None],
    ]
    _has_any_call_expected_annotation: Callable[..., bool]
    _infer_call_named: Callable[..., AbstractValue]
    _next_call_is_definitely_exhausted: Callable[..., bool]
    _advance_static_next_iterator: Callable[..., TypeEnv]
    _advance_alloc_generations_for_call: Callable[..., TypeEnv]
    _apply_call_effects_named: Callable[..., TypeEnv]
    _type_object_call_target: Callable[..., AbstractValue | None]
    _type_object_constructible_class_names: Callable[..., tuple[str, ...]]
    _infer_static_slice_access_for_statement_with_expected: Callable[
        ..., tuple[AbstractValue, TypeEnv] | None
    ]
    _infer_static_dict_index_access_for_statement_with_expected: Callable[
        ..., tuple[AbstractValue, TypeEnv] | None
    ]
    _static_int_index_position: Callable[..., int | None]
    _static_slice_expr_for_expected_context: Callable[..., SliceExpr | None]
    _static_slice_selected_indices: Callable[..., tuple[int, ...] | None]
    _static_slice_receiver_expected_annotations: Callable[..., dict[int, str] | None]
    _static_slice_result_with_expected: Callable[..., AbstractValue]
    _static_dict_literal_target_entry_index: Callable[..., int | None]
    _type_object_constructor_expr_for_expected_call: Callable[..., NewObject | None]
    _type_object_constructor_expr_for_expected_value: Callable[..., NewObject | None]
    _new_object_expr_with_expected_class: Callable[..., NewObject | None]


class ExpectedIndexCallAnalysis:
    """Infer expected types for static index, slice, constructor, and regular calls."""

    def _infer_static_index_access_for_statement_with_expected(
        self: _ExpectedIndexCallHost,
        expr: IndexAccess,
        env: TypeEnv,
        expected: str,
    ) -> tuple[AbstractValue, TypeEnv] | None:
        infer_static_slice_access = (
            # Cross-responsibility host contract.
            self._infer_static_slice_access_for_statement_with_expected  # pyright: ignore[reportPrivateUsage]
        )
        infer_static_dict_index_access = (
            # Cross-responsibility host contract.
            self._infer_static_dict_index_access_for_statement_with_expected  # pyright: ignore[reportPrivateUsage]
        )
        static_int_index_position = (
            # Cross-responsibility host contract.
            self._static_int_index_position  # pyright: ignore[reportPrivateUsage]
        )
        infer_expr_with_expected = (
            # Cross-responsibility host contract.
            self._infer_expr_for_statement_with_expected  # pyright: ignore[reportPrivateUsage]
        )
        infer_expr_for_statement = (
            # Cross-responsibility host contract.
            self._infer_expr_for_statement  # pyright: ignore[reportPrivateUsage]
        )
        tuple_literal_from_values = (
            # Cross-responsibility host contract.
            self._tuple_literal_from_values  # pyright: ignore[reportPrivateUsage]
        )
        list_literal_from_values = (
            # Cross-responsibility host contract.
            self._list_literal_from_values  # pyright: ignore[reportPrivateUsage]
        )
        index_access_with_values = (
            # Cross-responsibility host contract.
            self._index_access_with_values  # pyright: ignore[reportPrivateUsage]
        )
        reject_deallocated_region_value = (
            # Cross-responsibility host contract.
            self._reject_deallocated_region_value  # pyright: ignore[reportPrivateUsage]
        )
        value = infer_static_slice_access(expr, env, expected)
        if value is not None:
            return value
        if isinstance(expr.receiver, DictLiteral):
            return infer_static_dict_index_access(expr, env, expected)
        position = static_int_index_position(expr.index, env)
        if position is None:
            return None
        if not isinstance(expr.receiver, (TupleLiteral, ListLiteral)):
            return None
        elements = expr.receiver.elements
        normalized = position + len(elements) if position < 0 else position
        if normalized < 0 or normalized >= len(elements):
            return None
        current = env
        element_values: list[AbstractValue] = []
        for index, element in enumerate(elements):
            if index == normalized:
                element_value, current = infer_expr_with_expected(
                    element, current, expected
                )
            else:
                element_value, current = infer_expr_for_statement(element, current)
            element_values.append(element_value)
        receiver = (
            tuple_literal_from_values(element_values, env=current)
            if isinstance(expr.receiver, TupleLiteral)
            else list_literal_from_values(expr.receiver, element_values, env=current)
        )
        index_value, current = infer_expr_for_statement(expr.index, current)
        value = index_access_with_values(expr, receiver, index_value, current)
        return reject_deallocated_region_value(value, current, "index access"), current

    def _infer_static_slice_access_for_statement_with_expected(
        self: _ExpectedIndexCallHost,
        expr: IndexAccess,
        env: TypeEnv,
        expected: str,
    ) -> tuple[AbstractValue, TypeEnv] | None:
        static_slice_expr_for_expected_context = (
            # Cross-responsibility host contract.
            self._static_slice_expr_for_expected_context  # pyright: ignore[reportPrivateUsage]
        )
        static_slice_selected_indices = (
            # Cross-responsibility host contract.
            self._static_slice_selected_indices  # pyright: ignore[reportPrivateUsage]
        )
        static_slice_receiver_expected_annotations = (
            # Cross-responsibility host contract.
            self._static_slice_receiver_expected_annotations  # pyright: ignore[reportPrivateUsage]
        )
        infer_expr_for_statement = (
            # Cross-responsibility host contract.
            self._infer_expr_for_statement  # pyright: ignore[reportPrivateUsage]
        )
        infer_expr_with_expected = (
            # Cross-responsibility host contract.
            self._infer_expr_for_statement_with_expected  # pyright: ignore[reportPrivateUsage]
        )
        tuple_literal_from_values = (
            # Cross-responsibility host contract.
            self._tuple_literal_from_values  # pyright: ignore[reportPrivateUsage]
        )
        list_literal_from_values = (
            # Cross-responsibility host contract.
            self._list_literal_from_values  # pyright: ignore[reportPrivateUsage]
        )
        index_access_with_values = (
            # Cross-responsibility host contract.
            self._index_access_with_values  # pyright: ignore[reportPrivateUsage]
        )
        static_slice_result_with_expected = (
            # Cross-responsibility host contract.
            self._static_slice_result_with_expected  # pyright: ignore[reportPrivateUsage]
        )
        reject_deallocated_region_value = (
            # Cross-responsibility host contract.
            self._reject_deallocated_region_value  # pyright: ignore[reportPrivateUsage]
        )
        if not isinstance(expr.receiver, (TupleLiteral, ListLiteral)):
            return None
        slice_expr = static_slice_expr_for_expected_context(expr.index, env)
        if slice_expr is None:
            return None
        selected = static_slice_selected_indices(
            len(expr.receiver.elements), slice_expr
        )
        if selected is None:
            return None
        expected_by_index = static_slice_receiver_expected_annotations(
            expr.receiver,
            selected,
            expected,
        )
        if expected_by_index is None:
            return None
        current = env
        element_values: list[AbstractValue] = []
        for index, element in enumerate(expr.receiver.elements):
            element_expected = expected_by_index.get(index)
            if element_expected is None:
                element_value, current = infer_expr_for_statement(element, current)
            else:
                element_value, current = infer_expr_with_expected(
                    element, current, element_expected
                )
            element_values.append(element_value)
        receiver = (
            tuple_literal_from_values(element_values, env=current)
            if isinstance(expr.receiver, TupleLiteral)
            else list_literal_from_values(expr.receiver, element_values, env=current)
        )
        index_value, current = infer_expr_for_statement(expr.index, current)
        value = index_access_with_values(expr, receiver, index_value, current)
        value = static_slice_result_with_expected(value, expected)
        return reject_deallocated_region_value(value, current, "index access"), current

    def _static_slice_result_with_expected(
        self: _ExpectedIndexCallHost, value: AbstractValue, expected: str
    ) -> AbstractValue:
        annotation_members = (
            # Cross-responsibility host contract.
            self._annotation_members  # pyright: ignore[reportPrivateUsage]
        )
        try:
            expected_members = annotation_members(expected)
        except TypeFlowError:
            return value
        if not expected_members or any(
            member.kind not in {TypeKind.LIST, TypeKind.ILIST, TypeKind.TUPLE}
            for member in expected_members
        ):
            return value
        expected_set = TypeSet.from_iterable(expected_members)
        return replace(
            value,
            type_set=expected_set,
            storage_type=expected_set.to_storage_type(),
            current_type=next(iter(expected_set.members))
            if expected_set.is_singleton
            else None,
        )

    def _static_slice_expr_for_expected_context(
        self: _ExpectedIndexCallHost, index_expr: Expr, env: TypeEnv
    ) -> SliceExpr | None:
        static_expected_binding_value = (
            # Cross-responsibility host contract.
            self._static_expected_binding_value_for_expr  # pyright: ignore[reportPrivateUsage]
        )
        slice_has_constant_bounds = (
            # Cross-responsibility host contract.
            self._slice_has_constant_bounds  # pyright: ignore[reportPrivateUsage]
        )
        static_slice_step_is_zero = (
            # Cross-responsibility host contract.
            self._static_slice_step_is_zero  # pyright: ignore[reportPrivateUsage]
        )
        slice_expr = index_expr if isinstance(index_expr, SliceExpr) else None
        if slice_expr is None:
            index_value = static_expected_binding_value(index_expr, env)
            if isinstance(index_value, AbstractValue) and isinstance(
                index_value.const_value, SliceExpr
            ):
                slice_expr = index_value.const_value
        if slice_expr is None or not slice_has_constant_bounds(slice_expr):
            return None
        if static_slice_step_is_zero(slice_expr):
            return None
        return slice_expr

    def _static_slice_selected_indices(
        self: _ExpectedIndexCallHost, length: int, slice_expr: SliceExpr
    ) -> tuple[int, ...] | None:
        slice_has_constant_bounds = (
            # Cross-responsibility host contract.
            self._slice_has_constant_bounds  # pyright: ignore[reportPrivateUsage]
        )
        if not slice_has_constant_bounds(slice_expr):
            return None
        try:
            return tuple(
                range(length)[
                    slice(
                        slice_const(slice_expr.start),
                        slice_const(slice_expr.stop),
                        slice_const(slice_expr.step),
                    )
                ]
            )
        except ValueError:
            return None

    def _static_slice_receiver_expected_annotations(
        self: _ExpectedIndexCallHost,
        receiver: TupleLiteral | ListLiteral,
        selected: tuple[int, ...],
        expected: str,
    ) -> dict[int, str] | None:
        expected_container_element_annotation = (
            # Cross-responsibility host contract.
            self._expected_container_element_annotation  # pyright: ignore[reportPrivateUsage]
        )
        expected_tuple_element_annotations = (
            # Cross-responsibility host contract.
            self._expected_tuple_element_annotations  # pyright: ignore[reportPrivateUsage]
        )
        if isinstance(receiver, ListLiteral):
            element_expected = expected_container_element_annotation(
                expected,
                {TypeKind.LIST, TypeKind.ILIST},
            )
            if element_expected is None:
                return None
            return {index: element_expected for index in selected}
        element_expected = expected_tuple_element_annotations(expected, len(selected))
        if element_expected is None:
            return None
        return {
            index: annotation
            for index, annotation in zip(selected, element_expected, strict=True)
        }

    def _infer_static_dict_index_access_for_statement_with_expected(
        self: _ExpectedIndexCallHost,
        expr: IndexAccess,
        env: TypeEnv,
        expected: str,
    ) -> tuple[AbstractValue, TypeEnv] | None:
        static_dict_literal_target_entry_index = (
            # Cross-responsibility host contract.
            self._static_dict_literal_target_entry_index  # pyright: ignore[reportPrivateUsage]
        )
        infer_expr_for_statement = (
            # Cross-responsibility host contract.
            self._infer_expr_for_statement  # pyright: ignore[reportPrivateUsage]
        )
        infer_expr_with_expected = (
            # Cross-responsibility host contract.
            self._infer_expr_for_statement_with_expected  # pyright: ignore[reportPrivateUsage]
        )
        dict_literal_from_values = (
            # Cross-responsibility host contract.
            self._dict_literal_from_values  # pyright: ignore[reportPrivateUsage]
        )
        index_access_with_values = (
            # Cross-responsibility host contract.
            self._index_access_with_values  # pyright: ignore[reportPrivateUsage]
        )
        reject_deallocated_region_value = (
            # Cross-responsibility host contract.
            self._reject_deallocated_region_value  # pyright: ignore[reportPrivateUsage]
        )
        if not isinstance(expr.receiver, DictLiteral):
            return None
        target = static_dict_literal_target_entry_index(expr.receiver, expr.index, env)
        if target is None:
            return None
        current = env
        entries: list[tuple[AbstractValue, AbstractValue]] = []
        for index, (key_expr, value_expr) in enumerate(expr.receiver.entries):
            key_value, current = infer_expr_for_statement(key_expr, current)
            if index == target:
                value, current = infer_expr_with_expected(value_expr, current, expected)
            else:
                value, current = infer_expr_for_statement(value_expr, current)
            entries.append((key_value, value))
        receiver = dict_literal_from_values(expr.receiver, entries, env=current)
        index_value, current = infer_expr_for_statement(expr.index, current)
        value = index_access_with_values(expr, receiver, index_value, current)
        return reject_deallocated_region_value(value, current, "index access"), current

    def _static_dict_literal_target_entry_index(
        self: _ExpectedIndexCallHost,
        literal: DictLiteral,
        index_expr: Expr,
        env: TypeEnv,
    ) -> int | None:
        static_expected_binding_value = (
            # Cross-responsibility host contract.
            self._static_expected_binding_value_for_expr  # pyright: ignore[reportPrivateUsage]
        )
        index_value = static_expected_binding_value(index_expr, env)
        if index_value is None or not is_static_dict_key(index_value.const_value):
            return None
        target = None
        for position, (key_expr, _) in enumerate(literal.entries):
            key_value = static_expected_binding_value(key_expr, env)
            if key_value is None or not is_static_dict_key(key_value.const_value):
                return None
            if key_value.const_value == index_value.const_value:
                target = position
        return target

    def _static_int_index_position(
        self: _ExpectedIndexCallHost, expr: Expr, env: TypeEnv
    ) -> int | None:
        static_expected_binding_value = (
            # Cross-responsibility host contract.
            self._static_expected_binding_value_for_expr  # pyright: ignore[reportPrivateUsage]
        )
        index = static_expected_binding_value(expr, env)
        if (
            index is None
            or isinstance(index.const_value, bool)
            or not isinstance(index.const_value, int)
        ):
            return None
        return index.const_value

    def _infer_new_object_for_statement(
        self: _ExpectedIndexCallHost,
        expr: NewObject,
        env: TypeEnv,
        *,
        allocation_site_key: object | None = None,
    ) -> tuple[AbstractValue, TypeEnv]:
        constructor_expected_annotations = (
            # Cross-responsibility host contract.
            self._constructor_expected_annotations  # pyright: ignore[reportPrivateUsage]
        )
        infer_call_parts_for_statement = (
            # Cross-responsibility host contract.
            self._infer_call_parts_for_statement  # pyright: ignore[reportPrivateUsage]
        )
        infer_new_object_with_values = (
            # Cross-responsibility host contract.
            self._infer_new_object_with_values  # pyright: ignore[reportPrivateUsage]
        )
        apply_constructor_effects = (
            # Cross-responsibility host contract.
            self._apply_constructor_effects  # pyright: ignore[reportPrivateUsage]
        )
        positional_expected, keyword_expected = constructor_expected_annotations(
            expr, env
        )
        args, arg_exprs, kwargs, kwarg_exprs, current = infer_call_parts_for_statement(
            expr.args,
            expr.kwargs,
            expr.kwarg_unpacks,
            env,
            positional_expected=positional_expected,
            keyword_expected=keyword_expected,
        )
        value = infer_new_object_with_values(
            expr,
            args,
            kwargs,
            current,
            arg_exprs,
            kwarg_exprs,
            allocation_site_key=allocation_site_key,
        )
        current = apply_constructor_effects(
            expr, value, arg_exprs, kwarg_exprs, args, kwargs, current
        )
        return value, current

    def _new_object_expr_with_expected_class(
        self: _ExpectedIndexCallHost, expr: NewObject, expected: str
    ) -> NewObject | None:
        resolve_import_alias_name = (
            # Cross-responsibility host contract.
            self._resolve_import_alias_name  # pyright: ignore[reportPrivateUsage]
        )
        lookup_class_by_name = (
            # Cross-responsibility host contract.
            self._lookup_class_by_name  # pyright: ignore[reportPrivateUsage]
        )
        class_type_name_has_explicit_args = (
            # Cross-responsibility host contract.
            self._class_type_name_has_explicit_args  # pyright: ignore[reportPrivateUsage]
        )
        annotation_members = (
            # Cross-responsibility host contract.
            self._annotation_members  # pyright: ignore[reportPrivateUsage]
        )
        canonical_class_value_name = (
            # Cross-responsibility host contract.
            self._canonical_class_value_name  # pyright: ignore[reportPrivateUsage]
        )
        class_name = resolve_import_alias_name(expr.class_name)
        class_def = lookup_class_by_name(class_name)
        if (
            class_def is None
            or not class_def.type_params
            or class_type_name_has_explicit_args(class_name, class_def)
        ):
            return None
        try:
            expected_members = annotation_members(expected)
        except TypeFlowError:
            return None
        candidates: list[str] = []
        for member in expected_members:
            if member.kind != TypeKind.CLASS or member.name is None:
                continue
            expected_name = resolve_import_alias_name(member.name)
            expected_class = lookup_class_by_name(expected_name)
            if expected_class is not class_def:
                continue
            if class_def.type_params and not class_type_name_has_explicit_args(
                expected_name, class_def
            ):
                continue
            candidates.append(canonical_class_value_name(expected_name, class_def))
        candidates = list(dict.fromkeys(candidates))
        if len(candidates) != 1:
            return None
        if candidates[0] == expr.class_name:
            return expr
        return replace(expr, class_name=candidates[0])

    def _infer_call_for_statement_with_expected(
        self: _ExpectedIndexCallHost,
        expr: Call,
        env: TypeEnv,
        expected_return: str,
    ) -> tuple[AbstractValue, TypeEnv] | None:
        builtin_call_expected_annotations = (
            # Cross-responsibility host contract.
            self._builtin_call_expected_annotations  # pyright: ignore[reportPrivateUsage]
        )
        call_expected_annotations = (
            # Cross-responsibility host contract.
            self._call_expected_annotations  # pyright: ignore[reportPrivateUsage]
        )
        has_any_call_expected_annotation = (
            # Cross-responsibility host contract.
            self._has_any_call_expected_annotation  # pyright: ignore[reportPrivateUsage]
        )
        infer_call_parts_for_statement = (
            # Cross-responsibility host contract.
            self._infer_call_parts_for_statement  # pyright: ignore[reportPrivateUsage]
        )
        type_object_constructor_expr_for_expected_call = (
            # Cross-responsibility host contract.
            self._type_object_constructor_expr_for_expected_call  # pyright: ignore[reportPrivateUsage]
        )
        infer_new_object_with_values = (
            # Cross-responsibility host contract.
            self._infer_new_object_with_values  # pyright: ignore[reportPrivateUsage]
        )
        apply_constructor_effects = (
            # Cross-responsibility host contract.
            self._apply_constructor_effects  # pyright: ignore[reportPrivateUsage]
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
        builtin_expected = builtin_call_expected_annotations(expr, env, expected_return)
        if builtin_expected is None:
            positional_expected, keyword_expected = call_expected_annotations(
                expr.name,
                expr.args,
                expr.kwargs,
                expr.kwarg_unpacks,
                env,
                expected_return=expected_return,
            )
        else:
            positional_expected, keyword_expected = builtin_expected
        if not has_any_call_expected_annotation(positional_expected, keyword_expected):
            return None
        args, arg_exprs, kwargs, kwarg_exprs, current = infer_call_parts_for_statement(
            expr.args,
            expr.kwargs,
            expr.kwarg_unpacks,
            env,
            positional_expected=positional_expected,
            keyword_expected=keyword_expected,
        )
        constructor_expr = type_object_constructor_expr_for_expected_call(
            expr.name, current, expected_return
        )
        if constructor_expr is not None:
            call_site = f"call:{id(expr)}"
            value = infer_new_object_with_values(
                constructor_expr,
                args,
                kwargs,
                current,
                arg_exprs,
                kwarg_exprs,
                allocation_site_key=(
                    "type-object-call",
                    call_site,
                    constructor_expr.class_name,
                ),
            )
            current = apply_constructor_effects(
                constructor_expr,
                value,
                arg_exprs,
                kwarg_exprs,
                args,
                kwargs,
                current,
            )
            return value, current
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

    def _type_object_constructor_expr_for_expected_call(
        self: _ExpectedIndexCallHost,
        name: str,
        env: TypeEnv,
        expected_return: str,
    ) -> NewObject | None:
        type_object_call_target = (
            # Cross-responsibility host contract.
            self._type_object_call_target  # pyright: ignore[reportPrivateUsage]
        )
        type_object_constructor_expr_for_expected_value = (
            # Cross-responsibility host contract.
            self._type_object_constructor_expr_for_expected_value  # pyright: ignore[reportPrivateUsage]
        )
        type_object = type_object_call_target(name, env)
        if type_object is None:
            return None
        return type_object_constructor_expr_for_expected_value(
            name, type_object, expected_return
        )

    def _type_object_constructor_expr_for_expected_value(
        self: _ExpectedIndexCallHost,
        name: str,
        type_object: AbstractValue,
        expected_return: str,
    ) -> NewObject | None:
        type_object_constructible_class_names = (
            # Cross-responsibility host contract.
            self._type_object_constructible_class_names  # pyright: ignore[reportPrivateUsage]
        )
        new_object_expr_with_expected_class = (
            # Cross-responsibility host contract.
            self._new_object_expr_with_expected_class  # pyright: ignore[reportPrivateUsage]
        )
        class_names = type_object_constructible_class_names(name, type_object)
        if len(class_names) != 1:
            return None
        return new_object_expr_with_expected_class(
            NewObject(class_names[0]), expected_return
        )
