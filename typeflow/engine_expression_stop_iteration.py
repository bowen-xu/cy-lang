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
    """表达式 StopIteration 风险分析所需的最小宿主协作契约。"""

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
    """判断表达式、operator、pattern 和 assignment 的 StopIteration 风险。"""

    def _type_object_call_may_raise_stop_iteration(
        self: _ExpressionStopIterationHost, expr: Call, env: TypeEnv | None
    ) -> bool:
        current = env or TypeEnv()
        try:
            type_object = self._type_object_call_target(expr.name, current)
            if type_object is None:
                return env is None
            class_names = self._type_object_constructible_class_names(
                expr.name, type_object
            )
        except TypeFlowError:
            return env is None
        for class_name in class_names:
            if self._new_object_constructor_may_raise_stop_iteration(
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
        if self._condition_may_raise_stop_iteration(expr.condition, env):
            return True
        if env is None:
            return self._expr_may_raise_stop_iteration(
                expr.true_expr, env
            ) or self._expr_may_raise_stop_iteration(expr.false_expr, env)
        try:
            condition_value, condition_env = self._infer_expr_for_statement(
                expr.condition, env
            )
            true_env, false_env = self._refine_condition_after_statement(
                expr.condition, condition_value, condition_env
            )
        except TypeFlowError:
            return self._expr_may_raise_stop_iteration(
                expr.true_expr, env
            ) or self._expr_may_raise_stop_iteration(expr.false_expr, env)
        return (
            true_env.reachable
            and self._expr_may_raise_stop_iteration(expr.true_expr, true_env)
        ) or (
            false_env.reachable
            and self._expr_may_raise_stop_iteration(expr.false_expr, false_env)
        )

    def _short_circuit_boolop_may_raise_stop_iteration(
        self: _ExpressionStopIterationHost,
        expr: BinOp,
        env: TypeEnv | None,
    ) -> bool:
        if self._condition_may_raise_stop_iteration(expr.left, env):
            return True
        if env is None:
            return self._expr_may_raise_stop_iteration(expr.right, env)
        try:
            left_value, left_out = self._infer_expr_for_statement(expr.left, env)
            if expr.op == "and":
                right_env, _ = self._refine_condition_after_statement(
                    expr.left, left_value, left_out
                )
            else:
                _, right_env = self._refine_condition_after_statement(
                    expr.left, left_value, left_out
                )
        except TypeFlowError:
            return self._expr_may_raise_stop_iteration(expr.right, env)
        return right_env.reachable and self._expr_may_raise_stop_iteration(
            expr.right, right_env
        )

    def _binop_may_raise_stop_iteration(
        self: _ExpressionStopIterationHost, expr: BinOp, env: TypeEnv | None
    ) -> bool:
        if expr.op in {"is", "is not"}:
            return False
        if env is None:
            return True
        try:
            left, current = self._infer_expr_for_statement(expr.left, env)
            right, current = self._infer_expr_for_statement(expr.right, current)
            left = self._read_cref_value(left, current)
            right = self._read_cref_value(right, current)
        except TypeFlowError:
            return False
        if expr.op in {"in", "not in"}:
            return self._membership_may_raise_stop_iteration(left, right, current)
        if left.type_set.is_top or right.type_set.is_top:
            return False
        return self._operator_overload_may_raise_stop_iteration(expr.op, left, right)

    def _membership_may_raise_stop_iteration(
        self: _ExpressionStopIterationHost,
        item: AbstractValue,
        container: AbstractValue,
        env: TypeEnv | None,
    ) -> bool:
        if item.type_set.is_top or container.type_set.is_top:
            return False
        current = env or TypeEnv()
        for container_type in container.type_set.members:
            member_container = container.with_type_set(
                TypeSet.of(container_type), origin="membership container"
            )
            if member_container.lazy_iterator_effects:
                return any(
                    self._lazy_iterator_effect_may_raise_stop_iteration(effect, current)
                    for effect in member_container.lazy_iterator_effects
                )
            if self._is_builtin_iterable_type(container_type):
                continue
            if self._is_ref_like_type(container_type):
                inner = self._read_ref_like_value(member_container)
                if self._membership_may_raise_stop_iteration(item, inner, current):
                    return True
                continue
            if (
                self._sequence_protocol_element_type_set(
                    member_container, container_type
                )
                is not None
            ):
                index = AbstractValue.of_type(
                    "int64", origin="membership sequence index"
                )
                return self._sequence_len_may_raise_stop_iteration(
                    member_container, current
                ) or self._sequence_getitem_may_raise_stop_iteration(
                    member_container,
                    index,
                    current,
                )
            iterator = self._iterator_protocol_iter_value(
                member_container, container_type
            )
            if iterator is None:
                continue
            if self._iterator_iter_may_raise_stop_iteration(
                member_container, container_type, current
            ):
                return True
            if self._iterator_next_may_raise_stop_iteration(iterator, current):
                return True
        return False

    def _iterator_iter_may_raise_stop_iteration(
        self: _ExpressionStopIterationHost,
        receiver: AbstractValue,
        receiver_type: TypeKey,
        env: TypeEnv | None,
    ) -> bool:
        current = env or TypeEnv()
        narrowed_receiver = receiver.with_type_set(
            TypeSet.of(receiver_type), origin="iterator __iter__ receiver"
        )
        for class_def in self._dispatch_classes_for_type(receiver_type):
            for method in self._lookup_methods(class_def, "__iter__"):
                prepared = self._prepare_method_call(
                    method, narrowed_receiver, [], (), current, class_def=class_def
                )
                if prepared is None:
                    continue
                specialized, _, _ = prepared
                if self._function_may_raise_stop_iteration(specialized):
                    return True
        return False

    def _unaryop_may_raise_stop_iteration(
        self: _ExpressionStopIterationHost, expr: UnaryOp, env: TypeEnv | None
    ) -> bool:
        if expr.op == "not":
            return False
        if env is None:
            return True
        try:
            operand, current = self._infer_expr_for_statement(expr.operand, env)
            operand = self._read_cref_value(operand, current)
        except TypeFlowError:
            return False
        if operand.type_set.is_top:
            return False
        for member in operand.type_set.members:
            for operand_type in self._binop_candidate_types(member):
                if expr.op in {"+", "-"} and self._primitive_supports_unary_operator(
                    operand_type, expr.op
                ):
                    continue
                if expr.op == "~" and operand_type in INTEGER_LIKE_PRIMITIVES:
                    continue
                method_name = unary_operator_method_name(expr.op)
                if (
                    method_name is not None
                    and self._operator_methods_may_raise_stop_iteration(
                        (method_name,),
                        operand.with_type_set(
                            TypeSet.of(operand_type), origin=f"unary {expr.op} receiver"
                        ),
                        None,
                    )
                ):
                    return True
        return False

    def _operator_overload_may_raise_stop_iteration(
        self: _ExpressionStopIterationHost,
        op: str,
        left: AbstractValue,
        right: AbstractValue,
    ) -> bool:
        for left_type in left.type_set.members:
            for expanded_left_type in self._binop_candidate_types(left_type):
                for right_type in right.type_set.members:
                    for expanded_right_type in self._binop_candidate_types(right_type):
                        if (
                            self._binop_result_type(
                                op, expanded_left_type, expanded_right_type
                            )
                            is not None
                        ):
                            continue
                        if self._operator_methods_may_raise_stop_iteration(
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
                        if self._operator_methods_may_raise_stop_iteration(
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
        for class_def in self._dispatch_classes_for_type(receiver_type):
            for method_name in method_names:
                for method in self._lookup_methods(class_def, method_name):
                    narrowed = self._narrow_args_for_params(
                        method, args, allow_owned_to_ref=True
                    )
                    if narrowed is None:
                        continue
                    specialized = self._specialize_function(method, narrowed)
                    if self._function_may_raise_stop_iteration(specialized):
                        return True
        return False

    def _infer_match_pattern_literals_for_statement(
        self: _ExpressionStopIterationHost,
        patterns: Iterable[MatchPattern],
        env: TypeEnv,
    ) -> TypeEnv:
        current = env
        for pattern in patterns:
            if pattern.kind == "literal" and pattern.literal is not None:
                _, current = self._infer_expr_for_statement(pattern.literal, current)
            if pattern.elements:
                current = self._infer_match_pattern_literals_for_statement(
                    pattern.elements, current
                )
            if pattern.fields:
                current = self._infer_match_pattern_literals_for_statement(
                    (field_pattern for _, field_pattern in pattern.fields),
                    current,
                )
        return current

    def _match_pattern_literals_may_raise_stop_iteration(
        self: _ExpressionStopIterationHost,
        patterns: Iterable[MatchPattern],
        env: TypeEnv | None,
    ) -> bool:
        if env is None:
            return any(
                self._expr_may_raise_stop_iteration(literal, None)
                for literal in match_pattern_literal_expressions(patterns)
            )
        current = env
        for pattern in patterns:
            if pattern.kind == "literal" and pattern.literal is not None:
                if self._expr_may_raise_stop_iteration(pattern.literal, current):
                    return True
                try:
                    _, current = self._infer_expr_for_statement(
                        pattern.literal, current
                    )
                except TypeFlowError:
                    return True
            if (
                pattern.elements
                and self._match_pattern_literals_may_raise_stop_iteration(
                    pattern.elements, current
                )
            ):
                return True
            if pattern.fields and self._match_pattern_literals_may_raise_stop_iteration(
                (field_pattern for _, field_pattern in pattern.fields),
                current,
            ):
                return True
        return False

    def _apply_stop_iteration_prefix_effects(
        self: _ExpressionStopIterationHost, expr: Expr | Stmt, env: TypeEnv
    ) -> TypeEnv:
        if not env.reachable:
            return env
        try:
            if isinstance(expr, FieldAssign):
                return self._apply_field_assign_stop_iteration_prefix_effects(expr, env)
            if isinstance(expr, IndexAssign):
                return self._apply_index_assign_stop_iteration_prefix_effects(expr, env)
            if isinstance(expr, RefAssign):
                return self._apply_ref_assign_stop_iteration_prefix_effects(expr, env)
            return self._apply_stop_iteration_prefix_effects_inner(expr, env)
        except TypeFlowError:
            return env

    def _apply_condition_stop_iteration_prefix_effects(
        self: _ExpressionStopIterationHost, expr: Expr, env: TypeEnv
    ) -> TypeEnv:
        if not env.reachable:
            return env
        try:
            if self._expr_may_raise_stop_iteration(expr, env):
                return self._apply_stop_iteration_prefix_effects_inner(expr, env)
            value, current = self._infer_expr_for_statement(expr, env)
            return self._apply_dunder_backed_builtin_call_effects(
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
        current = env
        if self._expr_may_raise_stop_iteration(stmt.receiver, current):
            return self._apply_stop_iteration_prefix_effects_inner(
                stmt.receiver, current
            )
        _, current = self._infer_expr_for_statement(stmt.receiver, current)
        if self._expr_may_raise_stop_iteration(stmt.value, current):
            return self._apply_stop_iteration_prefix_effects_inner(stmt.value, current)
        _, current = self._infer_expr_for_statement(stmt.value, current)
        return current

    def _apply_index_assign_stop_iteration_prefix_effects(
        self: _ExpressionStopIterationHost, stmt: IndexAssign, env: TypeEnv
    ) -> TypeEnv:
        current = env
        if self._expr_may_raise_stop_iteration(stmt.receiver, current):
            return self._apply_stop_iteration_prefix_effects_inner(
                stmt.receiver, current
            )
        receiver, current = self._infer_expr_for_statement(stmt.receiver, current)
        if self._expr_may_raise_stop_iteration(stmt.index, current):
            return self._apply_stop_iteration_prefix_effects_inner(stmt.index, current)
        index, current = self._infer_expr_for_statement(stmt.index, current)
        if self._expr_may_raise_stop_iteration(stmt.value, current):
            return self._apply_stop_iteration_prefix_effects_inner(stmt.value, current)
        value, current = self._infer_expr_for_statement(stmt.value, current)
        return self._apply_sequence_setitem_stop_iteration_prefix_effects(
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
        current = env
        if self._expr_may_raise_stop_iteration(stmt.ref, current):
            return self._apply_stop_iteration_prefix_effects_inner(stmt.ref, current)
        _, current = self._infer_expr_for_statement(stmt.ref, current)
        if self._expr_may_raise_stop_iteration(stmt.value, current):
            return self._apply_stop_iteration_prefix_effects_inner(stmt.value, current)
        _, current = self._infer_expr_for_statement(stmt.value, current)
        return current
