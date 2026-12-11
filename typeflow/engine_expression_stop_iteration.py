"""TypeFlow expression StopIteration responsibilities."""

from __future__ import annotations

__all__ = ["ExpressionStopIteration"]

from collections.abc import Callable, Iterable
from typing import Protocol

from typeflow.domain import (
    AbstractValue,
    TypeEnv,
    TypeSet,
)
from typeflow.engine_constants import INTEGER_LIKE_PRIMITIVES
from typeflow.engine_helpers import (
    operator_method_names,
    reflected_operator_method_names,
    unary_operator_method_name,
)
from typeflow.engine_model import TypeFlowError
from typeflow.functions import FunctionDef
from typeflow.match_pattern_analysis import match_pattern_literal_expressions
from typeflow.model import (
    BinOp,
    Call,
    ConditionalExpr,
    Expr,
    FieldAssign,
    IndexAssign,
    MatchPattern,
    NewObject,
    RefAssign,
    Stmt,
    UnaryOp,
)
from typeflow.types import TypeKey


class _ExpressionStopIterationHost(Protocol):
    """Minimal host contract required for expression StopIteration risk analysis."""

    _type_object_call_target: Callable[[str, TypeEnv], AbstractValue | None]
    _type_object_constructible_class_names: Callable[
        [str, AbstractValue], tuple[str, ...]
    ]
    _new_object_constructor_may_raise_stop_iteration: Callable[..., bool]
    _condition_may_raise_stop_iteration: Callable[..., bool]
    _expr_may_raise_stop_iteration: Callable[..., bool]
    _infer_expr_for_statement: Callable[[Expr, TypeEnv], tuple[AbstractValue, TypeEnv]]
    _refine_condition_after_statement: Callable[
        [Expr, AbstractValue, TypeEnv], tuple[TypeEnv, TypeEnv]
    ]
    _read_cref_value: Callable[..., AbstractValue]
    _membership_may_raise_stop_iteration: Callable[..., bool]
    _operator_overload_may_raise_stop_iteration: Callable[..., bool]
    _is_builtin_iterable_type: Callable[[TypeKey], bool]
    _is_ref_like_type: Callable[[TypeKey], bool]
    _read_ref_like_value: Callable[..., AbstractValue]
    _lazy_iterator_effect_may_raise_stop_iteration: Callable[..., bool]
    _sequence_protocol_element_type_set: Callable[
        [AbstractValue, TypeKey], TypeSet | None
    ]
    _sequence_len_may_raise_stop_iteration: Callable[..., bool]
    _sequence_getitem_may_raise_stop_iteration: Callable[..., bool]
    _iterator_protocol_iter_value: Callable[
        [AbstractValue, TypeKey], AbstractValue | None
    ]
    _iterator_iter_may_raise_stop_iteration: Callable[..., bool]
    _iterator_next_may_raise_stop_iteration: Callable[..., bool]
    _dispatch_classes_for_type: Callable[[TypeKey], tuple[object, ...]]
    _lookup_methods: Callable[..., tuple[FunctionDef, ...]]
    _function_may_raise_stop_iteration: Callable[[FunctionDef], bool]
    _prepare_method_call: Callable[
        ...,
        tuple[FunctionDef, AbstractValue, list[AbstractValue]] | None,
    ]
    _binop_candidate_types: Callable[[TypeKey], tuple[TypeKey, ...]]
    _operator_methods_may_raise_stop_iteration: Callable[..., bool]
    _primitive_supports_unary_operator: Callable[[TypeKey, str], bool]
    _binop_result_type: Callable[..., str | None]
    _narrow_args_for_params: Callable[..., list[AbstractValue] | None]
    _specialize_function: Callable[[FunctionDef, list[AbstractValue]], FunctionDef]
    _infer_match_pattern_literals_for_statement: Callable[..., TypeEnv]
    _match_pattern_literals_may_raise_stop_iteration: Callable[..., bool]
    _apply_stop_iteration_prefix_effects_inner: Callable[..., TypeEnv]
    _apply_field_assign_stop_iteration_prefix_effects: Callable[..., TypeEnv]
    _apply_index_assign_stop_iteration_prefix_effects: Callable[..., TypeEnv]
    _apply_ref_assign_stop_iteration_prefix_effects: Callable[..., TypeEnv]
    _apply_dunder_backed_builtin_call_effects: Callable[..., TypeEnv]
    _apply_sequence_setitem_stop_iteration_prefix_effects: Callable[..., TypeEnv]


class ExpressionStopIteration:
    """Determine StopIteration risk for expressions, operators, patterns, and assignments."""

    def _type_object_call_may_raise_stop_iteration(
        self: _ExpressionStopIterationHost, expr: Call, env: TypeEnv | None
    ) -> bool:
        call_target = (
            # Cross-responsibility host contract.
            self._type_object_call_target  # pyright: ignore[reportPrivateUsage]
        )
        constructible_names = (
            # Cross-responsibility host contract.
            self._type_object_constructible_class_names  # pyright: ignore[reportPrivateUsage]
        )
        constructor_may_raise = (
            # Cross-responsibility host contract.
            self._new_object_constructor_may_raise_stop_iteration  # pyright: ignore[reportPrivateUsage]
        )
        current = env or TypeEnv()
        try:
            type_object = call_target(expr.name, current)
            if type_object is None:
                return env is None
            class_names = constructible_names(expr.name, type_object)
        except TypeFlowError:
            return env is None
        for class_name in class_names:
            if constructor_may_raise(
                NewObject(class_name, expr.args, expr.kwargs, expr.kwarg_unpacks),
                env,
            ):
                return True
        return False

    def _conditional_expr_may_raise_stop_iteration(
        self: _ExpressionStopIterationHost,
        expr: ConditionalExpr,
        env: TypeEnv | None,
    ) -> bool:
        condition_may_raise = (
            # Cross-responsibility host contract.
            self._condition_may_raise_stop_iteration  # pyright: ignore[reportPrivateUsage]
        )
        expr_may_raise = (
            # Cross-responsibility host contract.
            self._expr_may_raise_stop_iteration  # pyright: ignore[reportPrivateUsage]
        )
        infer_expr = (
            # Cross-responsibility host contract.
            self._infer_expr_for_statement  # pyright: ignore[reportPrivateUsage]
        )
        refine_condition = (
            # Cross-responsibility host contract.
            self._refine_condition_after_statement  # pyright: ignore[reportPrivateUsage]
        )
        if condition_may_raise(expr.condition, env):
            return True
        if env is None:
            return expr_may_raise(expr.true_expr, env) or expr_may_raise(
                expr.false_expr, env
            )
        try:
            condition_value, condition_env = infer_expr(expr.condition, env)
            true_env, false_env = refine_condition(
                expr.condition, condition_value, condition_env
            )
        except TypeFlowError:
            return expr_may_raise(expr.true_expr, env) or expr_may_raise(
                expr.false_expr, env
            )
        return (true_env.reachable and expr_may_raise(expr.true_expr, true_env)) or (
            false_env.reachable and expr_may_raise(expr.false_expr, false_env)
        )

    def _short_circuit_boolop_may_raise_stop_iteration(
        self: _ExpressionStopIterationHost,
        expr: BinOp,
        env: TypeEnv | None,
    ) -> bool:
        condition_may_raise = (
            # Cross-responsibility host contract.
            self._condition_may_raise_stop_iteration  # pyright: ignore[reportPrivateUsage]
        )
        expr_may_raise = (
            # Cross-responsibility host contract.
            self._expr_may_raise_stop_iteration  # pyright: ignore[reportPrivateUsage]
        )
        infer_expr = (
            # Cross-responsibility host contract.
            self._infer_expr_for_statement  # pyright: ignore[reportPrivateUsage]
        )
        refine_condition = (
            # Cross-responsibility host contract.
            self._refine_condition_after_statement  # pyright: ignore[reportPrivateUsage]
        )
        if condition_may_raise(expr.left, env):
            return True
        if env is None:
            return expr_may_raise(expr.right, env)
        try:
            left_value, left_out = infer_expr(expr.left, env)
            if expr.op == "and":
                right_env, _ = refine_condition(expr.left, left_value, left_out)
            else:
                _, right_env = refine_condition(expr.left, left_value, left_out)
        except TypeFlowError:
            return expr_may_raise(expr.right, env)
        return right_env.reachable and expr_may_raise(expr.right, right_env)

    def _binop_may_raise_stop_iteration(
        self: _ExpressionStopIterationHost, expr: BinOp, env: TypeEnv | None
    ) -> bool:
        if expr.op in {"is", "is not"}:
            return False
        if env is None:
            return True
        try:
            infer_expr = (
                # Cross-responsibility host contract.
                self._infer_expr_for_statement  # pyright: ignore[reportPrivateUsage]
            )
            read_cref = (
                # Cross-responsibility host contract.
                self._read_cref_value  # pyright: ignore[reportPrivateUsage]
            )
            left, current = infer_expr(expr.left, env)
            right, current = infer_expr(expr.right, current)
            left = read_cref(left, current)
            right = read_cref(right, current)
        except TypeFlowError:
            return False
        if expr.op in {"in", "not in"}:
            # Cross-responsibility host contract.
            return self._membership_may_raise_stop_iteration(left, right, current)  # pyright: ignore[reportPrivateUsage]
        if left.type_set.is_top or right.type_set.is_top:
            return False
        # Cross-responsibility host contract.
        return self._operator_overload_may_raise_stop_iteration(expr.op, left, right)  # pyright: ignore[reportPrivateUsage]

    def _membership_may_raise_stop_iteration(
        self: _ExpressionStopIterationHost,
        item: AbstractValue,
        container: AbstractValue,
        env: TypeEnv | None,
    ) -> bool:
        lazy_effect_may_raise = (
            # Cross-responsibility host contract.
            self._lazy_iterator_effect_may_raise_stop_iteration  # pyright: ignore[reportPrivateUsage]
        )
        is_builtin_iterable = (
            # Cross-responsibility host contract.
            self._is_builtin_iterable_type  # pyright: ignore[reportPrivateUsage]
        )
        is_ref_like = (
            # Cross-responsibility host contract.
            self._is_ref_like_type  # pyright: ignore[reportPrivateUsage]
        )
        read_ref_like = (
            # Cross-responsibility host contract.
            self._read_ref_like_value  # pyright: ignore[reportPrivateUsage]
        )
        membership_may_raise = (
            # Cross-responsibility host contract.
            self._membership_may_raise_stop_iteration  # pyright: ignore[reportPrivateUsage]
        )
        sequence_element_set = (
            # Cross-responsibility host contract.
            self._sequence_protocol_element_type_set  # pyright: ignore[reportPrivateUsage]
        )
        sequence_len_may_raise = (
            # Cross-responsibility host contract.
            self._sequence_len_may_raise_stop_iteration  # pyright: ignore[reportPrivateUsage]
        )
        sequence_getitem_may_raise = (
            # Cross-responsibility host contract.
            self._sequence_getitem_may_raise_stop_iteration  # pyright: ignore[reportPrivateUsage]
        )
        iterator_value = (
            # Cross-responsibility host contract.
            self._iterator_protocol_iter_value  # pyright: ignore[reportPrivateUsage]
        )
        iterator_may_raise = (
            # Cross-responsibility host contract.
            self._iterator_iter_may_raise_stop_iteration  # pyright: ignore[reportPrivateUsage]
        )
        next_may_raise = (
            # Cross-responsibility host contract.
            self._iterator_next_may_raise_stop_iteration  # pyright: ignore[reportPrivateUsage]
        )
        if item.type_set.is_top or container.type_set.is_top:
            return False
        current = env or TypeEnv()
        for container_type in container.type_set.members:
            member_container = container.with_type_set(
                TypeSet.of(container_type), origin="membership container"
            )
            if member_container.lazy_iterator_effects:
                return any(
                    lazy_effect_may_raise(effect, current)
                    for effect in member_container.lazy_iterator_effects
                )
            if is_builtin_iterable(container_type):
                continue
            if is_ref_like(container_type):
                inner = read_ref_like(member_container)
                if membership_may_raise(item, inner, current):
                    return True
                continue
            if sequence_element_set(member_container, container_type) is not None:
                index = AbstractValue.of_type(
                    "int64", origin="membership sequence index"
                )
                return sequence_len_may_raise(
                    member_container, current
                ) or sequence_getitem_may_raise(
                    member_container,
                    index,
                    current,
                )
            iterator = iterator_value(member_container, container_type)
            if iterator is None:
                continue
            if iterator_may_raise(member_container, container_type, current):
                return True
            if next_may_raise(iterator, current):
                return True
        return False

    def _iterator_iter_may_raise_stop_iteration(
        self: _ExpressionStopIterationHost,
        receiver: AbstractValue,
        receiver_type: TypeKey,
        env: TypeEnv | None,
    ) -> bool:
        dispatch_classes = (
            # Cross-responsibility host contract.
            self._dispatch_classes_for_type  # pyright: ignore[reportPrivateUsage]
        )
        lookup_methods = (
            # Cross-responsibility host contract.
            self._lookup_methods  # pyright: ignore[reportPrivateUsage]
        )
        prepare_method = (
            # Cross-responsibility host contract.
            self._prepare_method_call  # pyright: ignore[reportPrivateUsage]
        )
        function_may_raise = (
            # Cross-responsibility host contract.
            self._function_may_raise_stop_iteration  # pyright: ignore[reportPrivateUsage]
        )
        current = env or TypeEnv()
        narrowed_receiver = receiver.with_type_set(
            TypeSet.of(receiver_type), origin="iterator __iter__ receiver"
        )
        for class_def in dispatch_classes(receiver_type):
            for method in lookup_methods(class_def, "__iter__"):
                prepared = prepare_method(
                    method, narrowed_receiver, [], (), current, class_def=class_def
                )
                if prepared is None:
                    continue
                specialized, _, _ = prepared
                if function_may_raise(specialized):
                    return True
        return False

    def _unaryop_may_raise_stop_iteration(
        self: _ExpressionStopIterationHost, expr: UnaryOp, env: TypeEnv | None
    ) -> bool:
        infer_expr = (
            # Cross-responsibility host contract.
            self._infer_expr_for_statement  # pyright: ignore[reportPrivateUsage]
        )
        read_cref = (
            # Cross-responsibility host contract.
            self._read_cref_value  # pyright: ignore[reportPrivateUsage]
        )
        candidate_types = (
            # Cross-responsibility host contract.
            self._binop_candidate_types  # pyright: ignore[reportPrivateUsage]
        )
        primitive_supports = (
            # Cross-responsibility host contract.
            self._primitive_supports_unary_operator  # pyright: ignore[reportPrivateUsage]
        )
        operator_methods = (
            # Cross-responsibility host contract.
            self._operator_methods_may_raise_stop_iteration  # pyright: ignore[reportPrivateUsage]
        )
        if expr.op == "not":
            return False
        if env is None:
            return True
        try:
            operand, current = infer_expr(expr.operand, env)
            operand = read_cref(operand, current)
        except TypeFlowError:
            return False
        if operand.type_set.is_top:
            return False
        for member in operand.type_set.members:
            for operand_type in candidate_types(member):
                if expr.op in {"+", "-"} and primitive_supports(operand_type, expr.op):
                    continue
                if expr.op == "~" and operand_type in INTEGER_LIKE_PRIMITIVES:
                    continue
                method_name = unary_operator_method_name(expr.op)
                if method_name is not None and operator_methods(
                    (method_name,),
                    operand.with_type_set(
                        TypeSet.of(operand_type), origin=f"unary {expr.op} receiver"
                    ),
                    None,
                ):
                    return True
        return False

    def _operator_overload_may_raise_stop_iteration(
        self: _ExpressionStopIterationHost,
        op: str,
        left: AbstractValue,
        right: AbstractValue,
    ) -> bool:
        candidate_types = (
            # Cross-responsibility host contract.
            self._binop_candidate_types  # pyright: ignore[reportPrivateUsage]
        )
        result_type = (
            # Cross-responsibility host contract.
            self._binop_result_type  # pyright: ignore[reportPrivateUsage]
        )
        operator_methods = (
            # Cross-responsibility host contract.
            self._operator_methods_may_raise_stop_iteration  # pyright: ignore[reportPrivateUsage]
        )
        for left_type in left.type_set.members:
            for expanded_left_type in candidate_types(left_type):
                for right_type in right.type_set.members:
                    for expanded_right_type in candidate_types(right_type):
                        if (
                            result_type(op, expanded_left_type, expanded_right_type)
                            is not None
                        ):
                            continue
                        if operator_methods(
                            operator_method_names(op),
                            left.with_type_set(
                                TypeSet.of(expanded_left_type),
                                origin=f"operator {op} receiver",
                            ),
                            right.with_type_set(
                                TypeSet.of(expanded_right_type),
                                origin=f"operator {op} argument",
                            ),
                        ):
                            return True
                        if operator_methods(
                            reflected_operator_method_names(op),
                            right.with_type_set(
                                TypeSet.of(expanded_right_type),
                                origin=f"operator {op} reflected receiver",
                            ),
                            left.with_type_set(
                                TypeSet.of(expanded_left_type),
                                origin=f"operator {op} reflected argument",
                            ),
                        ):
                            return True
        return False

    def _operator_methods_may_raise_stop_iteration(
        self: _ExpressionStopIterationHost,
        method_names: tuple[str, ...],
        receiver: AbstractValue,
        argument: AbstractValue | None,
    ) -> bool:
        dispatch_classes = (
            # Cross-responsibility host contract.
            self._dispatch_classes_for_type  # pyright: ignore[reportPrivateUsage]
        )
        lookup_methods = (
            # Cross-responsibility host contract.
            self._lookup_methods  # pyright: ignore[reportPrivateUsage]
        )
        narrow_args = (
            # Cross-responsibility host contract.
            self._narrow_args_for_params  # pyright: ignore[reportPrivateUsage]
        )
        specialize = (
            # Cross-responsibility host contract.
            self._specialize_function  # pyright: ignore[reportPrivateUsage]
        )
        function_may_raise = (
            # Cross-responsibility host contract.
            self._function_may_raise_stop_iteration  # pyright: ignore[reportPrivateUsage]
        )
        if not method_names:
            return False
        receiver_type = (
            next(iter(receiver.type_set.members), None)
            if receiver.type_set.is_singleton
            else None
        )
        if receiver_type is None:
            return False
        args = [receiver] if argument is None else [receiver, argument]
        for class_def in dispatch_classes(receiver_type):
            for method_name in method_names:
                for method in lookup_methods(class_def, method_name):
                    narrowed = narrow_args(method, args, allow_owned_to_ref=True)
                    if narrowed is None:
                        continue
                    specialized = specialize(method, narrowed)
                    if function_may_raise(specialized):
                        return True
        return False

    def _infer_match_pattern_literals_for_statement(
        self: _ExpressionStopIterationHost,
        patterns: Iterable[MatchPattern],
        env: TypeEnv,
    ) -> TypeEnv:
        infer_expr = (
            # Cross-responsibility host contract.
            self._infer_expr_for_statement  # pyright: ignore[reportPrivateUsage]
        )
        infer_literals = (
            # Cross-responsibility host contract.
            self._infer_match_pattern_literals_for_statement  # pyright: ignore[reportPrivateUsage]
        )
        current = env
        for pattern in patterns:
            if pattern.kind == "literal" and pattern.literal is not None:
                _, current = infer_expr(pattern.literal, current)
            if pattern.elements:
                current = infer_literals(pattern.elements, current)
            if pattern.fields:
                current = infer_literals(
                    (field_pattern for _, field_pattern in pattern.fields),
                    current,
                )
        return current

    def _match_pattern_literals_may_raise_stop_iteration(
        self: _ExpressionStopIterationHost,
        patterns: Iterable[MatchPattern],
        env: TypeEnv | None,
    ) -> bool:
        expr_may_raise = (
            # Cross-responsibility host contract.
            self._expr_may_raise_stop_iteration  # pyright: ignore[reportPrivateUsage]
        )
        infer_expr = (
            # Cross-responsibility host contract.
            self._infer_expr_for_statement  # pyright: ignore[reportPrivateUsage]
        )
        match_may_raise = (
            # Cross-responsibility host contract.
            self._match_pattern_literals_may_raise_stop_iteration  # pyright: ignore[reportPrivateUsage]
        )
        if env is None:
            return any(
                expr_may_raise(literal, None)
                for literal in match_pattern_literal_expressions(patterns)
            )
        current = env
        for pattern in patterns:
            if pattern.kind == "literal" and pattern.literal is not None:
                if expr_may_raise(pattern.literal, current):
                    return True
                try:
                    _, current = infer_expr(pattern.literal, current)
                except TypeFlowError:
                    return True
            if pattern.elements and match_may_raise(pattern.elements, current):
                return True
            if pattern.fields and match_may_raise(
                (field_pattern for _, field_pattern in pattern.fields),
                current,
            ):
                return True
        return False

    def _apply_stop_iteration_prefix_effects(
        self: _ExpressionStopIterationHost, expr: Expr | Stmt, env: TypeEnv
    ) -> TypeEnv:
        apply_field = (
            # Cross-responsibility host contract.
            self._apply_field_assign_stop_iteration_prefix_effects  # pyright: ignore[reportPrivateUsage]
        )
        apply_index = (
            # Cross-responsibility host contract.
            self._apply_index_assign_stop_iteration_prefix_effects  # pyright: ignore[reportPrivateUsage]
        )
        apply_ref = (
            # Cross-responsibility host contract.
            self._apply_ref_assign_stop_iteration_prefix_effects  # pyright: ignore[reportPrivateUsage]
        )
        apply_inner = (
            # Cross-responsibility host contract.
            self._apply_stop_iteration_prefix_effects_inner  # pyright: ignore[reportPrivateUsage]
        )
        if not env.reachable:
            return env
        try:
            if isinstance(expr, FieldAssign):
                return apply_field(expr, env)
            if isinstance(expr, IndexAssign):
                return apply_index(expr, env)
            if isinstance(expr, RefAssign):
                return apply_ref(expr, env)
            return apply_inner(expr, env)
        except TypeFlowError:
            return env

    def _apply_condition_stop_iteration_prefix_effects(
        self: _ExpressionStopIterationHost, expr: Expr, env: TypeEnv
    ) -> TypeEnv:
        expr_may_raise = (
            # Cross-responsibility host contract.
            self._expr_may_raise_stop_iteration  # pyright: ignore[reportPrivateUsage]
        )
        apply_inner = (
            # Cross-responsibility host contract.
            self._apply_stop_iteration_prefix_effects_inner  # pyright: ignore[reportPrivateUsage]
        )
        infer_expr = (
            # Cross-responsibility host contract.
            self._infer_expr_for_statement  # pyright: ignore[reportPrivateUsage]
        )
        apply_builtin = (
            # Cross-responsibility host contract.
            self._apply_dunder_backed_builtin_call_effects  # pyright: ignore[reportPrivateUsage]
        )
        if not env.reachable:
            return env
        try:
            if expr_may_raise(expr, env):
                return apply_inner(expr, env)
            value, current = infer_expr(expr, env)
            return apply_builtin(
                "bool",
                (expr,),
                [value],
                current,
                call_site=f"condition:{id(expr)}",
                stop_iteration_only=True,
            )
        except TypeFlowError:
            return env

    def _apply_field_assign_stop_iteration_prefix_effects(
        self: _ExpressionStopIterationHost, stmt: FieldAssign, env: TypeEnv
    ) -> TypeEnv:
        expr_may_raise = (
            # Cross-responsibility host contract.
            self._expr_may_raise_stop_iteration  # pyright: ignore[reportPrivateUsage]
        )
        apply_inner = (
            # Cross-responsibility host contract.
            self._apply_stop_iteration_prefix_effects_inner  # pyright: ignore[reportPrivateUsage]
        )
        infer_expr = (
            # Cross-responsibility host contract.
            self._infer_expr_for_statement  # pyright: ignore[reportPrivateUsage]
        )
        current = env
        if expr_may_raise(stmt.receiver, current):
            return apply_inner(stmt.receiver, current)
        _, current = infer_expr(stmt.receiver, current)
        if expr_may_raise(stmt.value, current):
            return apply_inner(stmt.value, current)
        _, current = infer_expr(stmt.value, current)
        return current

    def _apply_index_assign_stop_iteration_prefix_effects(
        self: _ExpressionStopIterationHost, stmt: IndexAssign, env: TypeEnv
    ) -> TypeEnv:
        expr_may_raise = (
            # Cross-responsibility host contract.
            self._expr_may_raise_stop_iteration  # pyright: ignore[reportPrivateUsage]
        )
        apply_inner = (
            # Cross-responsibility host contract.
            self._apply_stop_iteration_prefix_effects_inner  # pyright: ignore[reportPrivateUsage]
        )
        infer_expr = (
            # Cross-responsibility host contract.
            self._infer_expr_for_statement  # pyright: ignore[reportPrivateUsage]
        )
        apply_setitem = (
            # Cross-responsibility host contract.
            self._apply_sequence_setitem_stop_iteration_prefix_effects  # pyright: ignore[reportPrivateUsage]
        )
        current = env
        if expr_may_raise(stmt.receiver, current):
            return apply_inner(stmt.receiver, current)
        receiver, current = infer_expr(stmt.receiver, current)
        if expr_may_raise(stmt.index, current):
            return apply_inner(stmt.index, current)
        index, current = infer_expr(stmt.index, current)
        if expr_may_raise(stmt.value, current):
            return apply_inner(stmt.value, current)
        value, current = infer_expr(stmt.value, current)
        return apply_setitem(
            stmt.receiver,
            receiver,
            stmt.index,
            index,
            stmt.value,
            value,
            current,
        )

    def _apply_ref_assign_stop_iteration_prefix_effects(
        self: _ExpressionStopIterationHost, stmt: RefAssign, env: TypeEnv
    ) -> TypeEnv:
        expr_may_raise = (
            # Cross-responsibility host contract.
            self._expr_may_raise_stop_iteration  # pyright: ignore[reportPrivateUsage]
        )
        apply_inner = (
            # Cross-responsibility host contract.
            self._apply_stop_iteration_prefix_effects_inner  # pyright: ignore[reportPrivateUsage]
        )
        infer_expr = (
            # Cross-responsibility host contract.
            self._infer_expr_for_statement  # pyright: ignore[reportPrivateUsage]
        )
        current = env
        if expr_may_raise(stmt.ref, current):
            return apply_inner(stmt.ref, current)
        _, current = infer_expr(stmt.ref, current)
        if expr_may_raise(stmt.value, current):
            return apply_inner(stmt.value, current)
        _, current = infer_expr(stmt.value, current)
        return current
