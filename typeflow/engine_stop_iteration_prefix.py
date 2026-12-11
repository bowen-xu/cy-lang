"""TypeFlow StopIteration prefix orchestration responsibilities."""

from __future__ import annotations

__all__ = ["StopIterationPrefix"]

from collections.abc import Callable
from typing import Protocol

from typeflow.domain import (
    AbstractValue,
    TypeEnv,
)
from typeflow.engine_helpers import (
    kwstar_value,
)
from typeflow.match_pattern_analysis import match_pattern_literal_expressions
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
    KwStarArg,
    ListLiteral,
    LiteralPatternMatch,
    MethodCall,
    Move,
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


class _StopIterationPrefixHost(Protocol):
    """Expression, call, and assignment collaboration contract for orchestrating StopIteration prefix effects."""

    max_variant_members: int
    _expr_may_raise_stop_iteration: Callable[..., bool]
    _condition_may_raise_stop_iteration: Callable[..., bool]
    _infer_expr_for_statement: Callable[[Expr, TypeEnv], tuple[AbstractValue, TypeEnv]]
    _ambiguous_invoke_ref_value: Callable[[Invoke, AbstractValue], AbstractValue | None]
    _infer_call_arg_for_statement: Callable[
        [Expr, TypeEnv], tuple[list[AbstractValue], list[Expr], TypeEnv]
    ]
    _infer_call_kwarg_for_statement: Callable[
        ..., tuple[str, AbstractValue, Expr, TypeEnv]
    ]
    _infer_kwarg_unpack_for_statement: Callable[
        ..., tuple[list[tuple[str, AbstractValue]], list[tuple[str, Expr]], TypeEnv]
    ]
    _apply_call_effects_named: Callable[..., TypeEnv]
    _apply_method_call_effects_named: Callable[..., TypeEnv]
    _apply_invoke_effects: Callable[..., TypeEnv]
    _apply_constructor_effects: Callable[..., TypeEnv]
    _apply_dunder_backed_builtin_call_effects: Callable[..., TypeEnv]
    _apply_sequence_getitem_effects: Callable[..., TypeEnv]
    _apply_sequence_setitem_stop_iteration_prefix_effects: Callable[..., TypeEnv]
    _apply_binop_effects: Callable[..., TypeEnv]
    _apply_unaryop_effects: Callable[..., TypeEnv]
    _method_call_surface_receiver: Callable[..., AbstractValue]
    _infer_new_object_with_values: Callable[..., AbstractValue]
    _infer_placement_target_for_statement: Callable[
        ..., tuple[AbstractValue, TypeEnv, str | None, str | tuple[object, ...] | None]
    ]
    _refine_condition_after_statement: Callable[..., tuple[TypeEnv, TypeEnv]]
    _read_cref_value: Callable[..., AbstractValue]
    _read_ref_like_value: Callable[..., AbstractValue]

    _apply_stop_iteration_prefix_effects_inner: Callable[..., TypeEnv]
    _apply_call_stop_iteration_prefix: Callable[..., TypeEnv | None]
    _apply_method_stop_iteration_prefix: Callable[..., TypeEnv | None]
    _apply_invoke_stop_iteration_prefix: Callable[..., TypeEnv | None]
    _apply_new_object_stop_iteration_prefix: Callable[..., TypeEnv | None]
    _apply_placement_new_stop_iteration_prefix: Callable[..., TypeEnv | None]
    _apply_conditional_stop_iteration_prefix: Callable[..., TypeEnv | None]
    _apply_boolop_stop_iteration_prefix: Callable[..., TypeEnv | None]
    _apply_binop_stop_iteration_prefix: Callable[..., TypeEnv | None]
    _apply_unary_stop_iteration_prefix: Callable[..., TypeEnv | None]
    _apply_index_stop_iteration_prefix: Callable[..., TypeEnv | None]
    _apply_subexpression_stop_iteration_prefix: Callable[..., TypeEnv]
    _apply_condition_stop_iteration_prefix_effects: Callable[..., TypeEnv]


class StopIterationPrefix:
    """Orchestrate the internal recursive flow of StopIteration prefix effects."""

    def _apply_stop_iteration_prefix_effects_inner(
        self: _StopIterationPrefixHost, expr: Expr, env: TypeEnv
    ) -> TypeEnv:
        apply_call = (
            # Cross-responsibility host contract.
            self._apply_call_stop_iteration_prefix  # pyright: ignore[reportPrivateUsage]
        )
        apply_method = (
            # Cross-responsibility host contract.
            self._apply_method_stop_iteration_prefix  # pyright: ignore[reportPrivateUsage]
        )
        apply_invoke = (
            # Cross-responsibility host contract.
            self._apply_invoke_stop_iteration_prefix  # pyright: ignore[reportPrivateUsage]
        )
        apply_new_object = (
            # Cross-responsibility host contract.
            self._apply_new_object_stop_iteration_prefix  # pyright: ignore[reportPrivateUsage]
        )
        apply_placement_new = (
            # Cross-responsibility host contract.
            self._apply_placement_new_stop_iteration_prefix  # pyright: ignore[reportPrivateUsage]
        )
        apply_conditional = (
            # Cross-responsibility host contract.
            self._apply_conditional_stop_iteration_prefix  # pyright: ignore[reportPrivateUsage]
        )
        apply_boolop = (
            # Cross-responsibility host contract.
            self._apply_boolop_stop_iteration_prefix  # pyright: ignore[reportPrivateUsage]
        )
        apply_binop = (
            # Cross-responsibility host contract.
            self._apply_binop_stop_iteration_prefix  # pyright: ignore[reportPrivateUsage]
        )
        apply_unary = (
            # Cross-responsibility host contract.
            self._apply_unary_stop_iteration_prefix  # pyright: ignore[reportPrivateUsage]
        )
        apply_index = (
            # Cross-responsibility host contract.
            self._apply_index_stop_iteration_prefix  # pyright: ignore[reportPrivateUsage]
        )
        apply_subexpression = (
            # Cross-responsibility host contract.
            self._apply_subexpression_stop_iteration_prefix  # pyright: ignore[reportPrivateUsage]
        )
        handled = apply_call(expr, env)
        if handled is not None:
            return handled
        handled = apply_method(expr, env)
        if handled is not None:
            return handled
        handled = apply_invoke(expr, env)
        if handled is not None:
            return handled
        handled = apply_new_object(expr, env)
        if handled is not None:
            return handled
        handled = apply_placement_new(expr, env)
        if handled is not None:
            return handled
        handled = apply_conditional(expr, env)
        if handled is not None:
            return handled
        handled = apply_boolop(expr, env)
        if handled is not None:
            return handled
        handled = apply_binop(expr, env)
        if handled is not None:
            return handled
        handled = apply_unary(expr, env)
        if handled is not None:
            return handled
        handled = apply_index(expr, env)
        if handled is not None:
            return handled
        return apply_subexpression(expr, env)

    def _apply_call_stop_iteration_prefix(
        self: _StopIterationPrefixHost, expr: Expr, env: TypeEnv
    ) -> TypeEnv | None:
        """Handle the call branch for StopIteration prefix."""
        if isinstance(expr, Call):
            expr_may_raise = (
                # Cross-responsibility host contract.
                self._expr_may_raise_stop_iteration  # pyright: ignore[reportPrivateUsage]
            )
            apply_inner = (
                # Cross-responsibility host contract.
                self._apply_stop_iteration_prefix_effects_inner  # pyright: ignore[reportPrivateUsage]
            )
            infer_arg = (
                # Cross-responsibility host contract.
                self._infer_call_arg_for_statement  # pyright: ignore[reportPrivateUsage]
            )
            infer_kwarg = (
                # Cross-responsibility host contract.
                self._infer_call_kwarg_for_statement  # pyright: ignore[reportPrivateUsage]
            )
            infer_unpack = (
                # Cross-responsibility host contract.
                self._infer_kwarg_unpack_for_statement  # pyright: ignore[reportPrivateUsage]
            )
            apply_call_effects = (
                # Cross-responsibility host contract.
                self._apply_call_effects_named  # pyright: ignore[reportPrivateUsage]
            )
            current = env
            args: list[AbstractValue] = []
            arg_exprs: list[Expr] = []
            for arg_expr in expr.args:
                if expr_may_raise(arg_expr, current):
                    return apply_inner(arg_expr, current)
                expanded, expanded_exprs, current = infer_arg(arg_expr, current)
                args.extend(expanded)
                arg_exprs.extend(expanded_exprs)
            kwargs: list[tuple[str, AbstractValue]] = []
            kwarg_exprs: list[tuple[str, Expr]] = []
            for name, kwarg_expr in expr.kwargs:
                if expr_may_raise(kwarg_expr, current):
                    return apply_inner(kwarg_expr, current)
                name, arg, stable_expr, current = infer_kwarg(name, kwarg_expr, current)
                kwargs.append((name, arg))
                kwarg_exprs.append((name, stable_expr))
            for kwarg_unpack in expr.kwarg_unpacks:
                unpack_value = kwstar_value(kwarg_unpack)
                if expr_may_raise(unpack_value, current):
                    return apply_inner(unpack_value, current)
                expanded, expanded_exprs, current = infer_unpack(kwarg_unpack, current)
                kwargs.extend(expanded)
                kwarg_exprs.extend(expanded_exprs)
            return apply_call_effects(
                expr.name,
                tuple(arg_exprs),
                tuple(kwarg_exprs),
                args,
                tuple(kwargs),
                current,
                call_site=f"call:{id(expr)}",
                stop_iteration_only=True,
            )

    def _apply_method_stop_iteration_prefix(
        self: _StopIterationPrefixHost, expr: Expr, env: TypeEnv
    ) -> TypeEnv | None:
        """Handle the method branch for StopIteration prefix."""
        if isinstance(expr, MethodCall):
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
            infer_arg = (
                # Cross-responsibility host contract.
                self._infer_call_arg_for_statement  # pyright: ignore[reportPrivateUsage]
            )
            infer_kwarg = (
                # Cross-responsibility host contract.
                self._infer_call_kwarg_for_statement  # pyright: ignore[reportPrivateUsage]
            )
            infer_unpack = (
                # Cross-responsibility host contract.
                self._infer_kwarg_unpack_for_statement  # pyright: ignore[reportPrivateUsage]
            )
            surface_receiver = (
                # Cross-responsibility host contract.
                self._method_call_surface_receiver  # pyright: ignore[reportPrivateUsage]
            )
            apply_method_effects = (
                # Cross-responsibility host contract.
                self._apply_method_call_effects_named  # pyright: ignore[reportPrivateUsage]
            )
            current = env
            if expr_may_raise(expr.receiver, current):
                return apply_inner(expr.receiver, current)
            receiver, current = infer_expr(expr.receiver, current)
            args: list[AbstractValue] = []
            arg_exprs: list[Expr] = []
            for arg_expr in expr.args:
                if expr_may_raise(arg_expr, current):
                    return apply_inner(arg_expr, current)
                expanded, expanded_exprs, current = infer_arg(arg_expr, current)
                args.extend(expanded)
                arg_exprs.extend(expanded_exprs)
            kwargs: list[tuple[str, AbstractValue]] = []
            kwarg_exprs: list[tuple[str, Expr]] = []
            for name, kwarg_expr in expr.kwargs:
                if expr_may_raise(kwarg_expr, current):
                    return apply_inner(kwarg_expr, current)
                name, arg, stable_expr, current = infer_kwarg(name, kwarg_expr, current)
                kwargs.append((name, arg))
                kwarg_exprs.append((name, stable_expr))
            for kwarg_unpack in expr.kwarg_unpacks:
                unpack_value = kwstar_value(kwarg_unpack)
                if expr_may_raise(unpack_value, current):
                    return apply_inner(unpack_value, current)
                expanded, expanded_exprs, current = infer_unpack(kwarg_unpack, current)
                kwargs.extend(expanded)
                kwarg_exprs.extend(expanded_exprs)
            call_receiver = surface_receiver(receiver, current, expr.method_name)
            return apply_method_effects(
                expr,
                tuple(arg_exprs),
                tuple(kwarg_exprs),
                [call_receiver, *args],
                tuple(kwargs),
                current,
                call_site=f"method:{id(expr)}",
                stop_iteration_only=True,
            )

    def _apply_invoke_stop_iteration_prefix(
        self: _StopIterationPrefixHost, expr: Expr, env: TypeEnv
    ) -> TypeEnv | None:
        """Handle the invoke branch for StopIteration prefix."""
        if isinstance(expr, Invoke):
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
            infer_arg = (
                # Cross-responsibility host contract.
                self._infer_call_arg_for_statement  # pyright: ignore[reportPrivateUsage]
            )
            infer_kwarg = (
                # Cross-responsibility host contract.
                self._infer_call_kwarg_for_statement  # pyright: ignore[reportPrivateUsage]
            )
            infer_unpack = (
                # Cross-responsibility host contract.
                self._infer_kwarg_unpack_for_statement  # pyright: ignore[reportPrivateUsage]
            )
            apply_invoke = (
                # Cross-responsibility host contract.
                self._apply_invoke_effects  # pyright: ignore[reportPrivateUsage]
            )
            current = env
            if expr_may_raise(expr.callable_expr, current):
                return apply_inner(expr.callable_expr, current)
            callable_value, current = infer_expr(expr.callable_expr, current)
            if self._ambiguous_invoke_ref_value(expr, callable_value) is not None:  # pyright: ignore[reportPrivateUsage]  # Narrow type-flow host contract
                return current
            args: list[AbstractValue] = []
            arg_exprs: list[Expr] = []
            for arg_expr in expr.args:
                if expr_may_raise(arg_expr, current):
                    return apply_inner(arg_expr, current)
                expanded, expanded_exprs, current = infer_arg(arg_expr, current)
                args.extend(expanded)
                arg_exprs.extend(expanded_exprs)
            kwargs: list[tuple[str, AbstractValue]] = []
            kwarg_exprs: list[tuple[str, Expr]] = []
            for name, kwarg_expr in expr.kwargs:
                if expr_may_raise(kwarg_expr, current):
                    return apply_inner(kwarg_expr, current)
                name, arg, stable_expr, current = infer_kwarg(name, kwarg_expr, current)
                kwargs.append((name, arg))
                kwarg_exprs.append((name, stable_expr))
            for kwarg_unpack in expr.kwarg_unpacks:
                unpack_value = kwstar_value(kwarg_unpack)
                if expr_may_raise(unpack_value, current):
                    return apply_inner(unpack_value, current)
                expanded, expanded_exprs, current = infer_unpack(kwarg_unpack, current)
                kwargs.extend(expanded)
                kwarg_exprs.extend(expanded_exprs)
            return apply_invoke(
                callable_value,
                tuple(arg_exprs),
                args,
                current,
                tuple(kwargs),
                tuple(kwarg_exprs),
                call_site=f"invoke:{id(expr)}",
                stop_iteration_only=True,
            )

    def _apply_new_object_stop_iteration_prefix(
        self: _StopIterationPrefixHost, expr: Expr, env: TypeEnv
    ) -> TypeEnv | None:
        """Handle the new_object branch for StopIteration prefix."""
        if isinstance(expr, NewObject):
            expr_may_raise = (
                # Cross-responsibility host contract.
                self._expr_may_raise_stop_iteration  # pyright: ignore[reportPrivateUsage]
            )
            apply_inner = (
                # Cross-responsibility host contract.
                self._apply_stop_iteration_prefix_effects_inner  # pyright: ignore[reportPrivateUsage]
            )
            infer_arg = (
                # Cross-responsibility host contract.
                self._infer_call_arg_for_statement  # pyright: ignore[reportPrivateUsage]
            )
            infer_kwarg = (
                # Cross-responsibility host contract.
                self._infer_call_kwarg_for_statement  # pyright: ignore[reportPrivateUsage]
            )
            infer_unpack = (
                # Cross-responsibility host contract.
                self._infer_kwarg_unpack_for_statement  # pyright: ignore[reportPrivateUsage]
            )
            infer_object = (
                # Cross-responsibility host contract.
                self._infer_new_object_with_values  # pyright: ignore[reportPrivateUsage]
            )
            apply_constructor = (
                # Cross-responsibility host contract.
                self._apply_constructor_effects  # pyright: ignore[reportPrivateUsage]
            )
            current = env
            args: list[AbstractValue] = []
            arg_exprs: list[Expr] = []
            for arg_expr in expr.args:
                if expr_may_raise(arg_expr, current):
                    return apply_inner(arg_expr, current)
                expanded, expanded_exprs, current = infer_arg(arg_expr, current)
                args.extend(expanded)
                arg_exprs.extend(expanded_exprs)
            kwargs: list[tuple[str, AbstractValue]] = []
            kwarg_exprs: list[tuple[str, Expr]] = []
            for name, kwarg_expr in expr.kwargs:
                if expr_may_raise(kwarg_expr, current):
                    return apply_inner(kwarg_expr, current)
                name, arg, stable_expr, current = infer_kwarg(name, kwarg_expr, current)
                kwargs.append((name, arg))
                kwarg_exprs.append((name, stable_expr))
            for kwarg_unpack in expr.kwarg_unpacks:
                unpack_value = kwstar_value(kwarg_unpack)
                if expr_may_raise(unpack_value, current):
                    return apply_inner(unpack_value, current)
                expanded, expanded_exprs, current = infer_unpack(kwarg_unpack, current)
                kwargs.extend(expanded)
                kwarg_exprs.extend(expanded_exprs)
            value = infer_object(
                expr, args, tuple(kwargs), current, tuple(arg_exprs), tuple(kwarg_exprs)
            )
            return apply_constructor(
                expr,
                value,
                tuple(arg_exprs),
                tuple(kwarg_exprs),
                args,
                tuple(kwargs),
                current,
                stop_iteration_only=True,
            )

    def _apply_placement_new_stop_iteration_prefix(
        self: _StopIterationPrefixHost, expr: Expr, env: TypeEnv
    ) -> TypeEnv | None:
        """Handle the placement_new branch for StopIteration prefix."""
        if isinstance(expr, PlacementNew):
            expr_may_raise = (
                # Cross-responsibility host contract.
                self._expr_may_raise_stop_iteration  # pyright: ignore[reportPrivateUsage]
            )
            apply_inner = (
                # Cross-responsibility host contract.
                self._apply_stop_iteration_prefix_effects_inner  # pyright: ignore[reportPrivateUsage]
            )
            infer_arg = (
                # Cross-responsibility host contract.
                self._infer_call_arg_for_statement  # pyright: ignore[reportPrivateUsage]
            )
            infer_kwarg = (
                # Cross-responsibility host contract.
                self._infer_call_kwarg_for_statement  # pyright: ignore[reportPrivateUsage]
            )
            infer_unpack = (
                # Cross-responsibility host contract.
                self._infer_kwarg_unpack_for_statement  # pyright: ignore[reportPrivateUsage]
            )
            infer_object = (
                # Cross-responsibility host contract.
                self._infer_new_object_with_values  # pyright: ignore[reportPrivateUsage]
            )
            apply_constructor = (
                # Cross-responsibility host contract.
                self._apply_constructor_effects  # pyright: ignore[reportPrivateUsage]
            )
            infer_placement = (
                # Cross-responsibility host contract.
                self._infer_placement_target_for_statement  # pyright: ignore[reportPrivateUsage]
            )
            current = env
            args: list[AbstractValue] = []
            arg_exprs: list[Expr] = []
            for arg_expr in expr.args:
                if expr_may_raise(arg_expr, current):
                    return apply_inner(arg_expr, current)
                expanded, expanded_exprs, current = infer_arg(arg_expr, current)
                args.extend(expanded)
                arg_exprs.extend(expanded_exprs)
            kwargs: list[tuple[str, AbstractValue]] = []
            kwarg_exprs: list[tuple[str, Expr]] = []
            for name, kwarg_expr in expr.kwargs:
                if expr_may_raise(kwarg_expr, current):
                    return apply_inner(kwarg_expr, current)
                name, arg, stable_expr, current = infer_kwarg(name, kwarg_expr, current)
                kwargs.append((name, arg))
                kwarg_exprs.append((name, stable_expr))
            for kwarg_unpack in expr.kwarg_unpacks:
                unpack_value = kwstar_value(kwarg_unpack)
                if expr_may_raise(unpack_value, current):
                    return apply_inner(unpack_value, current)
                expanded, expanded_exprs, current = infer_unpack(kwarg_unpack, current)
                kwargs.extend(expanded)
                kwarg_exprs.extend(expanded_exprs)
            new_expr = NewObject(
                expr.class_name, expr.args, expr.kwargs, expr.kwarg_unpacks
            )
            value = infer_object(
                new_expr,
                args,
                tuple(kwargs),
                current,
                tuple(arg_exprs),
                tuple(kwarg_exprs),
                allocation_site_key=("placement", id(expr)),
            )
            current = apply_constructor(
                new_expr,
                value,
                tuple(arg_exprs),
                tuple(kwarg_exprs),
                args,
                tuple(kwargs),
                current,
                stop_iteration_only=True,
            )
            if expr_may_raise(expr.placement, current):
                return apply_inner(expr.placement, current)
            _, current, _, _ = infer_placement(expr.placement, current)
            return current

    def _apply_conditional_stop_iteration_prefix(
        self: _StopIterationPrefixHost, expr: Expr, env: TypeEnv
    ) -> TypeEnv | None:
        """Handle the conditional branch for StopIteration prefix."""
        if isinstance(expr, ConditionalExpr):
            condition_may_raise = (
                # Cross-responsibility host contract.
                self._condition_may_raise_stop_iteration  # pyright: ignore[reportPrivateUsage]
            )
            apply_condition = (
                # Cross-responsibility host contract.
                self._apply_condition_stop_iteration_prefix_effects  # pyright: ignore[reportPrivateUsage]
            )
            infer_expr = (
                # Cross-responsibility host contract.
                self._infer_expr_for_statement  # pyright: ignore[reportPrivateUsage]
            )
            refine_condition = (
                # Cross-responsibility host contract.
                self._refine_condition_after_statement  # pyright: ignore[reportPrivateUsage]
            )
            expr_may_raise = (
                # Cross-responsibility host contract.
                self._expr_may_raise_stop_iteration  # pyright: ignore[reportPrivateUsage]
            )
            apply_inner = (
                # Cross-responsibility host contract.
                self._apply_stop_iteration_prefix_effects_inner  # pyright: ignore[reportPrivateUsage]
            )
            if condition_may_raise(expr.condition, env):
                return apply_condition(expr.condition, env)
            condition_value, condition_env = infer_expr(expr.condition, env)
            true_env, false_env = refine_condition(
                expr.condition, condition_value, condition_env
            )
            result = TypeEnv.unreachable()
            if true_env.reachable and expr_may_raise(expr.true_expr, true_env):
                result = result.join(
                    apply_inner(expr.true_expr, true_env),
                    max_members=self.max_variant_members,
                )
            if false_env.reachable and expr_may_raise(expr.false_expr, false_env):
                result = result.join(
                    apply_inner(expr.false_expr, false_env),
                    max_members=self.max_variant_members,
                )
            return result if result.reachable else env

    def _apply_boolop_stop_iteration_prefix(
        self: _StopIterationPrefixHost, expr: Expr, env: TypeEnv
    ) -> TypeEnv | None:
        """Handle the boolop branch for StopIteration prefix."""
        if isinstance(expr, BinOp) and expr.op in {"and", "or"}:
            condition_may_raise = (
                # Cross-responsibility host contract.
                self._condition_may_raise_stop_iteration  # pyright: ignore[reportPrivateUsage]
            )
            apply_condition = (
                # Cross-responsibility host contract.
                self._apply_condition_stop_iteration_prefix_effects  # pyright: ignore[reportPrivateUsage]
            )
            infer_expr = (
                # Cross-responsibility host contract.
                self._infer_expr_for_statement  # pyright: ignore[reportPrivateUsage]
            )
            refine_condition = (
                # Cross-responsibility host contract.
                self._refine_condition_after_statement  # pyright: ignore[reportPrivateUsage]
            )
            expr_may_raise = (
                # Cross-responsibility host contract.
                self._expr_may_raise_stop_iteration  # pyright: ignore[reportPrivateUsage]
            )
            apply_inner = (
                # Cross-responsibility host contract.
                self._apply_stop_iteration_prefix_effects_inner  # pyright: ignore[reportPrivateUsage]
            )
            if condition_may_raise(expr.left, env):
                return apply_condition(expr.left, env)
            left_value, left_out = infer_expr(expr.left, env)
            if expr.op == "and":
                right_env, _ = refine_condition(expr.left, left_value, left_out)
            else:
                _, right_env = refine_condition(expr.left, left_value, left_out)
            if right_env.reachable and expr_may_raise(expr.right, right_env):
                return apply_inner(expr.right, right_env)
            return env

    def _apply_binop_stop_iteration_prefix(
        self: _StopIterationPrefixHost, expr: Expr, env: TypeEnv
    ) -> TypeEnv | None:
        """Handle the binop branch for StopIteration prefix."""
        if isinstance(expr, BinOp):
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
            read_cref = (
                # Cross-responsibility host contract.
                self._read_cref_value  # pyright: ignore[reportPrivateUsage]
            )
            read_ref_like = (
                # Cross-responsibility host contract.
                self._read_ref_like_value  # pyright: ignore[reportPrivateUsage]
            )
            apply_binop = (
                # Cross-responsibility host contract.
                self._apply_binop_effects  # pyright: ignore[reportPrivateUsage]
            )
            current = env
            if expr_may_raise(expr.left, current):
                return apply_inner(expr.left, current)
            left, current = infer_expr(expr.left, current)
            if expr_may_raise(expr.right, current):
                return apply_inner(expr.right, current)
            right, current = infer_expr(expr.right, current)
            left = read_cref(left, current)
            right = read_cref(right, current)
            if expr.op in {"in", "not in"}:
                right = read_ref_like(right, current)
            return apply_binop(
                expr.op,
                expr.left,
                left,
                expr.right,
                right,
                current,
                call_site=f"binop:{id(expr)}",
                stop_iteration_only=True,
            )

    def _apply_unary_stop_iteration_prefix(
        self: _StopIterationPrefixHost, expr: Expr, env: TypeEnv
    ) -> TypeEnv | None:
        """Handle the unary branch for StopIteration prefix."""
        if isinstance(expr, UnaryOp):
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
            read_cref = (
                # Cross-responsibility host contract.
                self._read_cref_value  # pyright: ignore[reportPrivateUsage]
            )
            apply_unary = (
                # Cross-responsibility host contract.
                self._apply_unaryop_effects  # pyright: ignore[reportPrivateUsage]
            )
            current = env
            if expr_may_raise(expr.operand, current):
                return apply_inner(expr.operand, current)
            operand, current = infer_expr(expr.operand, current)
            operand = read_cref(operand, current)
            return apply_unary(
                expr.op,
                expr.operand,
                operand,
                current,
                call_site=f"unaryop:{id(expr)}",
                stop_iteration_only=True,
            )

    def _apply_index_stop_iteration_prefix(
        self: _StopIterationPrefixHost, expr: Expr, env: TypeEnv
    ) -> TypeEnv | None:
        """Handle the index branch for StopIteration prefix."""
        if isinstance(expr, IndexAccess):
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
            apply_getitem = (
                # Cross-responsibility host contract.
                self._apply_sequence_getitem_effects  # pyright: ignore[reportPrivateUsage]
            )
            current = env
            if expr_may_raise(expr.receiver, current):
                return apply_inner(expr.receiver, current)
            receiver, current = infer_expr(expr.receiver, current)
            if expr_may_raise(expr.index, current):
                return apply_inner(expr.index, current)
            index, current = infer_expr(expr.index, current)
            return apply_getitem(
                expr.receiver,
                receiver,
                expr.index,
                index,
                current,
                stop_iteration_only=True,
            )

    def _apply_subexpression_stop_iteration_prefix(
        self: _StopIterationPrefixHost, expr: Expr, env: TypeEnv
    ) -> TypeEnv:
        """Recursively advance the StopIteration prefix environment by expression structure."""
        expr_may_raise = (
            # Cross-responsibility host contract.
            self._expr_may_raise_stop_iteration  # pyright: ignore[reportPrivateUsage]
        )
        infer_expr = (
            # Cross-responsibility host contract.
            self._infer_expr_for_statement  # pyright: ignore[reportPrivateUsage]
        )
        apply_inner = (
            # Cross-responsibility host contract.
            self._apply_stop_iteration_prefix_effects_inner  # pyright: ignore[reportPrivateUsage]
        )
        subexprs: tuple[Expr, ...] = ()
        if isinstance(expr, (ListLiteral, SetLiteral, TupleLiteral, ArrayLiteral)):
            subexprs = expr.elements
        elif isinstance(expr, DictLiteral):
            subexprs = tuple(part for entry in expr.entries for part in entry)
        elif isinstance(expr, FieldAccess):
            subexprs = (expr.receiver,)
        elif isinstance(expr, SliceExpr):
            subexprs = tuple(
                part for part in (expr.start, expr.stop, expr.step) if part is not None
            )
        elif isinstance(expr, RefOf):
            subexprs = (expr.target,)
        elif isinstance(expr, Deref):
            subexprs = (expr.ref,)
        elif isinstance(expr, (TypeOf, HasAttr, IsInstance, TypeIs)):
            subexprs = (expr.expr,)
        elif isinstance(expr, TuplePatternMatch):
            subexprs = (expr.subject, *match_pattern_literal_expressions(expr.elements))
        elif isinstance(expr, ClassPatternMatch):
            subexprs = (
                expr.subject,
                *match_pattern_literal_expressions((expr.pattern,)),
            )
        elif isinstance(expr, LiteralPatternMatch):
            subexprs = (expr.subject, expr.literal)
        elif isinstance(expr, (StarArg, KwStarArg)):
            subexprs = (expr.value,)
        elif isinstance(expr, Move):
            subexprs = (expr.target,)
        elif isinstance(expr, (VariantCons, UnsafeCast)):
            subexprs = (expr.value,)
        elif isinstance(expr, PlacementArray):
            subexprs = (expr.array, expr.placement)
        current = env
        for subexpr in subexprs:
            if expr_may_raise(subexpr, current):
                return apply_inner(subexpr, current)
            _, current = infer_expr(subexpr, current)
        return current
