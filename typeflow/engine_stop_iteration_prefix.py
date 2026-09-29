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
    """StopIteration prefix effect 编排所需的表达式、调用和赋值协作契约。"""

    max_variant_members: int
    _expr_may_raise_stop_iteration: Callable[..., bool]
    _condition_may_raise_stop_iteration: Callable[..., bool]
    _infer_expr_for_statement: Callable[[Expr, TypeEnv], tuple[AbstractValue, TypeEnv]]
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
    """编排 StopIteration prefix effects 的内部递归流程。"""

    def _apply_stop_iteration_prefix_effects_inner(
        self: _StopIterationPrefixHost, expr: Expr, env: TypeEnv
    ) -> TypeEnv:
        handled = self._apply_call_stop_iteration_prefix(expr, env)
        if handled is not None:
            return handled
        handled = self._apply_method_stop_iteration_prefix(expr, env)
        if handled is not None:
            return handled
        handled = self._apply_invoke_stop_iteration_prefix(expr, env)
        if handled is not None:
            return handled
        handled = self._apply_new_object_stop_iteration_prefix(expr, env)
        if handled is not None:
            return handled
        handled = self._apply_placement_new_stop_iteration_prefix(expr, env)
        if handled is not None:
            return handled
        handled = self._apply_conditional_stop_iteration_prefix(expr, env)
        if handled is not None:
            return handled
        handled = self._apply_boolop_stop_iteration_prefix(expr, env)
        if handled is not None:
            return handled
        handled = self._apply_binop_stop_iteration_prefix(expr, env)
        if handled is not None:
            return handled
        handled = self._apply_unary_stop_iteration_prefix(expr, env)
        if handled is not None:
            return handled
        handled = self._apply_index_stop_iteration_prefix(expr, env)
        if handled is not None:
            return handled
        return self._apply_subexpression_stop_iteration_prefix(expr, env)

    def _apply_call_stop_iteration_prefix(
        self: _StopIterationPrefixHost, expr: Expr, env: TypeEnv
    ) -> TypeEnv | None:
        """处理 StopIteration prefix 的 call 分支。"""
        if isinstance(expr, Call):
            current = env
            args: list[AbstractValue] = []
            arg_exprs: list[Expr] = []
            for arg_expr in expr.args:
                if self._expr_may_raise_stop_iteration(arg_expr, current):
                    return self._apply_stop_iteration_prefix_effects_inner(
                        arg_expr, current
                    )
                expanded, expanded_exprs, current = self._infer_call_arg_for_statement(
                    arg_expr, current
                )
                args.extend(expanded)
                arg_exprs.extend(expanded_exprs)
            kwargs: list[tuple[str, AbstractValue]] = []
            kwarg_exprs: list[tuple[str, Expr]] = []
            for name, kwarg_expr in expr.kwargs:
                if self._expr_may_raise_stop_iteration(kwarg_expr, current):
                    return self._apply_stop_iteration_prefix_effects_inner(
                        kwarg_expr, current
                    )
                name, arg, stable_expr, current = self._infer_call_kwarg_for_statement(
                    name, kwarg_expr, current
                )
                kwargs.append((name, arg))
                kwarg_exprs.append((name, stable_expr))
            for kwarg_unpack in expr.kwarg_unpacks:
                unpack_value = kwstar_value(kwarg_unpack)
                if self._expr_may_raise_stop_iteration(unpack_value, current):
                    return self._apply_stop_iteration_prefix_effects_inner(
                        unpack_value, current
                    )
                expanded, expanded_exprs, current = (
                    self._infer_kwarg_unpack_for_statement(kwarg_unpack, current)
                )
                kwargs.extend(expanded)
                kwarg_exprs.extend(expanded_exprs)
            return self._apply_call_effects_named(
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
        """处理 StopIteration prefix 的 method 分支。"""
        if isinstance(expr, MethodCall):
            current = env
            if self._expr_may_raise_stop_iteration(expr.receiver, current):
                return self._apply_stop_iteration_prefix_effects_inner(
                    expr.receiver, current
                )
            receiver, current = self._infer_expr_for_statement(expr.receiver, current)
            args: list[AbstractValue] = []
            arg_exprs: list[Expr] = []
            for arg_expr in expr.args:
                if self._expr_may_raise_stop_iteration(arg_expr, current):
                    return self._apply_stop_iteration_prefix_effects_inner(
                        arg_expr, current
                    )
                expanded, expanded_exprs, current = self._infer_call_arg_for_statement(
                    arg_expr, current
                )
                args.extend(expanded)
                arg_exprs.extend(expanded_exprs)
            kwargs: list[tuple[str, AbstractValue]] = []
            kwarg_exprs: list[tuple[str, Expr]] = []
            for name, kwarg_expr in expr.kwargs:
                if self._expr_may_raise_stop_iteration(kwarg_expr, current):
                    return self._apply_stop_iteration_prefix_effects_inner(
                        kwarg_expr, current
                    )
                name, arg, stable_expr, current = self._infer_call_kwarg_for_statement(
                    name, kwarg_expr, current
                )
                kwargs.append((name, arg))
                kwarg_exprs.append((name, stable_expr))
            for kwarg_unpack in expr.kwarg_unpacks:
                unpack_value = kwstar_value(kwarg_unpack)
                if self._expr_may_raise_stop_iteration(unpack_value, current):
                    return self._apply_stop_iteration_prefix_effects_inner(
                        unpack_value, current
                    )
                expanded, expanded_exprs, current = (
                    self._infer_kwarg_unpack_for_statement(kwarg_unpack, current)
                )
                kwargs.extend(expanded)
                kwarg_exprs.extend(expanded_exprs)
            call_receiver = self._method_call_surface_receiver(
                receiver, current, expr.method_name
            )
            return self._apply_method_call_effects_named(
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
        """处理 StopIteration prefix 的 invoke 分支。"""
        if isinstance(expr, Invoke):
            current = env
            if self._expr_may_raise_stop_iteration(expr.callable_expr, current):
                return self._apply_stop_iteration_prefix_effects_inner(
                    expr.callable_expr, current
                )
            callable_value, current = self._infer_expr_for_statement(
                expr.callable_expr, current
            )
            args: list[AbstractValue] = []
            arg_exprs: list[Expr] = []
            for arg_expr in expr.args:
                if self._expr_may_raise_stop_iteration(arg_expr, current):
                    return self._apply_stop_iteration_prefix_effects_inner(
                        arg_expr, current
                    )
                expanded, expanded_exprs, current = self._infer_call_arg_for_statement(
                    arg_expr, current
                )
                args.extend(expanded)
                arg_exprs.extend(expanded_exprs)
            kwargs: list[tuple[str, AbstractValue]] = []
            kwarg_exprs: list[tuple[str, Expr]] = []
            for name, kwarg_expr in expr.kwargs:
                if self._expr_may_raise_stop_iteration(kwarg_expr, current):
                    return self._apply_stop_iteration_prefix_effects_inner(
                        kwarg_expr, current
                    )
                name, arg, stable_expr, current = self._infer_call_kwarg_for_statement(
                    name, kwarg_expr, current
                )
                kwargs.append((name, arg))
                kwarg_exprs.append((name, stable_expr))
            for kwarg_unpack in expr.kwarg_unpacks:
                unpack_value = kwstar_value(kwarg_unpack)
                if self._expr_may_raise_stop_iteration(unpack_value, current):
                    return self._apply_stop_iteration_prefix_effects_inner(
                        unpack_value, current
                    )
                expanded, expanded_exprs, current = (
                    self._infer_kwarg_unpack_for_statement(kwarg_unpack, current)
                )
                kwargs.extend(expanded)
                kwarg_exprs.extend(expanded_exprs)
            return self._apply_invoke_effects(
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
        """处理 StopIteration prefix 的 new_object 分支。"""
        if isinstance(expr, NewObject):
            current = env
            args: list[AbstractValue] = []
            arg_exprs: list[Expr] = []
            for arg_expr in expr.args:
                if self._expr_may_raise_stop_iteration(arg_expr, current):
                    return self._apply_stop_iteration_prefix_effects_inner(
                        arg_expr, current
                    )
                expanded, expanded_exprs, current = self._infer_call_arg_for_statement(
                    arg_expr, current
                )
                args.extend(expanded)
                arg_exprs.extend(expanded_exprs)
            kwargs: list[tuple[str, AbstractValue]] = []
            kwarg_exprs: list[tuple[str, Expr]] = []
            for name, kwarg_expr in expr.kwargs:
                if self._expr_may_raise_stop_iteration(kwarg_expr, current):
                    return self._apply_stop_iteration_prefix_effects_inner(
                        kwarg_expr, current
                    )
                name, arg, stable_expr, current = self._infer_call_kwarg_for_statement(
                    name, kwarg_expr, current
                )
                kwargs.append((name, arg))
                kwarg_exprs.append((name, stable_expr))
            for kwarg_unpack in expr.kwarg_unpacks:
                unpack_value = kwstar_value(kwarg_unpack)
                if self._expr_may_raise_stop_iteration(unpack_value, current):
                    return self._apply_stop_iteration_prefix_effects_inner(
                        unpack_value, current
                    )
                expanded, expanded_exprs, current = (
                    self._infer_kwarg_unpack_for_statement(kwarg_unpack, current)
                )
                kwargs.extend(expanded)
                kwarg_exprs.extend(expanded_exprs)
            value = self._infer_new_object_with_values(
                expr, args, tuple(kwargs), current, tuple(arg_exprs), tuple(kwarg_exprs)
            )
            return self._apply_constructor_effects(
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
        """处理 StopIteration prefix 的 placement_new 分支。"""
        if isinstance(expr, PlacementNew):
            current = env
            args: list[AbstractValue] = []
            arg_exprs: list[Expr] = []
            for arg_expr in expr.args:
                if self._expr_may_raise_stop_iteration(arg_expr, current):
                    return self._apply_stop_iteration_prefix_effects_inner(
                        arg_expr, current
                    )
                expanded, expanded_exprs, current = self._infer_call_arg_for_statement(
                    arg_expr, current
                )
                args.extend(expanded)
                arg_exprs.extend(expanded_exprs)
            kwargs: list[tuple[str, AbstractValue]] = []
            kwarg_exprs: list[tuple[str, Expr]] = []
            for name, kwarg_expr in expr.kwargs:
                if self._expr_may_raise_stop_iteration(kwarg_expr, current):
                    return self._apply_stop_iteration_prefix_effects_inner(
                        kwarg_expr, current
                    )
                name, arg, stable_expr, current = self._infer_call_kwarg_for_statement(
                    name, kwarg_expr, current
                )
                kwargs.append((name, arg))
                kwarg_exprs.append((name, stable_expr))
            for kwarg_unpack in expr.kwarg_unpacks:
                unpack_value = kwstar_value(kwarg_unpack)
                if self._expr_may_raise_stop_iteration(unpack_value, current):
                    return self._apply_stop_iteration_prefix_effects_inner(
                        unpack_value, current
                    )
                expanded, expanded_exprs, current = (
                    self._infer_kwarg_unpack_for_statement(kwarg_unpack, current)
                )
                kwargs.extend(expanded)
                kwarg_exprs.extend(expanded_exprs)
            new_expr = NewObject(
                expr.class_name, expr.args, expr.kwargs, expr.kwarg_unpacks
            )
            value = self._infer_new_object_with_values(
                new_expr,
                args,
                tuple(kwargs),
                current,
                tuple(arg_exprs),
                tuple(kwarg_exprs),
                allocation_site_key=("placement", id(expr)),
            )
            current = self._apply_constructor_effects(
                new_expr,
                value,
                tuple(arg_exprs),
                tuple(kwarg_exprs),
                args,
                tuple(kwargs),
                current,
                stop_iteration_only=True,
            )
            if self._expr_may_raise_stop_iteration(expr.placement, current):
                return self._apply_stop_iteration_prefix_effects_inner(
                    expr.placement, current
                )
            _, current, _, _ = self._infer_placement_target_for_statement(
                expr.placement, current
            )
            return current

    def _apply_conditional_stop_iteration_prefix(
        self: _StopIterationPrefixHost, expr: Expr, env: TypeEnv
    ) -> TypeEnv | None:
        """处理 StopIteration prefix 的 conditional 分支。"""
        if isinstance(expr, ConditionalExpr):
            if self._condition_may_raise_stop_iteration(expr.condition, env):
                return self._apply_condition_stop_iteration_prefix_effects(
                    expr.condition, env
                )
            condition_value, condition_env = self._infer_expr_for_statement(
                expr.condition, env
            )
            true_env, false_env = self._refine_condition_after_statement(
                expr.condition, condition_value, condition_env
            )
            result = TypeEnv.unreachable()
            if true_env.reachable and self._expr_may_raise_stop_iteration(
                expr.true_expr, true_env
            ):
                result = result.join(
                    self._apply_stop_iteration_prefix_effects_inner(
                        expr.true_expr, true_env
                    ),
                    max_members=self.max_variant_members,
                )
            if false_env.reachable and self._expr_may_raise_stop_iteration(
                expr.false_expr, false_env
            ):
                result = result.join(
                    self._apply_stop_iteration_prefix_effects_inner(
                        expr.false_expr, false_env
                    ),
                    max_members=self.max_variant_members,
                )
            return result if result.reachable else env

    def _apply_boolop_stop_iteration_prefix(
        self: _StopIterationPrefixHost, expr: Expr, env: TypeEnv
    ) -> TypeEnv | None:
        """处理 StopIteration prefix 的 boolop 分支。"""
        if isinstance(expr, BinOp) and expr.op in {"and", "or"}:
            if self._condition_may_raise_stop_iteration(expr.left, env):
                return self._apply_condition_stop_iteration_prefix_effects(
                    expr.left, env
                )
            left_value, left_out = self._infer_expr_for_statement(expr.left, env)
            if expr.op == "and":
                right_env, _ = self._refine_condition_after_statement(
                    expr.left, left_value, left_out
                )
            else:
                _, right_env = self._refine_condition_after_statement(
                    expr.left, left_value, left_out
                )
            if right_env.reachable and self._expr_may_raise_stop_iteration(
                expr.right, right_env
            ):
                return self._apply_stop_iteration_prefix_effects_inner(
                    expr.right, right_env
                )
            return env

    def _apply_binop_stop_iteration_prefix(
        self: _StopIterationPrefixHost, expr: Expr, env: TypeEnv
    ) -> TypeEnv | None:
        """处理 StopIteration prefix 的 binop 分支。"""
        if isinstance(expr, BinOp):
            current = env
            if self._expr_may_raise_stop_iteration(expr.left, current):
                return self._apply_stop_iteration_prefix_effects_inner(
                    expr.left, current
                )
            left, current = self._infer_expr_for_statement(expr.left, current)
            if self._expr_may_raise_stop_iteration(expr.right, current):
                return self._apply_stop_iteration_prefix_effects_inner(
                    expr.right, current
                )
            right, current = self._infer_expr_for_statement(expr.right, current)
            left = self._read_cref_value(left, current)
            right = self._read_cref_value(right, current)
            if expr.op in {"in", "not in"}:
                right = self._read_ref_like_value(right, current)
            return self._apply_binop_effects(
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
        """处理 StopIteration prefix 的 unary 分支。"""
        if isinstance(expr, UnaryOp):
            current = env
            if self._expr_may_raise_stop_iteration(expr.operand, current):
                return self._apply_stop_iteration_prefix_effects_inner(
                    expr.operand, current
                )
            operand, current = self._infer_expr_for_statement(expr.operand, current)
            operand = self._read_cref_value(operand, current)
            return self._apply_unaryop_effects(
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
        """处理 StopIteration prefix 的 index 分支。"""
        if isinstance(expr, IndexAccess):
            current = env
            if self._expr_may_raise_stop_iteration(expr.receiver, current):
                return self._apply_stop_iteration_prefix_effects_inner(
                    expr.receiver, current
                )
            receiver, current = self._infer_expr_for_statement(expr.receiver, current)
            if self._expr_may_raise_stop_iteration(expr.index, current):
                return self._apply_stop_iteration_prefix_effects_inner(
                    expr.index, current
                )
            index, current = self._infer_expr_for_statement(expr.index, current)
            return self._apply_sequence_getitem_effects(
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
        """按表达式结构递归推进 StopIteration prefix 环境。"""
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
            if self._expr_may_raise_stop_iteration(subexpr, current):
                return self._apply_stop_iteration_prefix_effects_inner(subexpr, current)
            _, current = self._infer_expr_for_statement(subexpr, current)
        return current
