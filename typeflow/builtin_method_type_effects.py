"""TypeFlow builtin method effects for one receiver type."""

from __future__ import annotations

from collections.abc import Callable
from typing import Protocol

from typeflow.domain import AbstractValue, TypeEnv
from typeflow.model import Expr, MethodCall

__all__: list[str] = [
    "BuiltinMethodTypeEffectsHost",
    "apply_named_builtin_type_effects",
]


class BuiltinMethodTypeEffectsHost(Protocol):
    """Host capabilities required for builtin method effects of a single receiver type."""

    max_variant_members: int
    _normalize_builtin_method_kwargs: Callable[..., list[AbstractValue] | None]
    _infer_builtin_method: Callable[..., AbstractValue | None]
    _normalize_builtin_method_expr_kwargs: Callable[..., list[Expr] | None]
    _builtin_method_mutates_receiver: Callable[..., bool]
    _list_sort_key_reverse_args: Callable[
        ..., tuple[AbstractValue | None, AbstractValue | None]
    ]
    _arg_expr_for_value_slot: Callable[..., Expr]
    _apply_bool_like_stop_prefix_and_normal_effects: Callable[
        ..., tuple[TypeEnv, TypeEnv]
    ]
    _sort_key_callback_may_raise_stop_iteration: Callable[..., bool]
    _apply_sort_key_callback_effects: Callable[..., TypeEnv]
    _apply_builtin_method_iterable_consumption_effects: Callable[..., TypeEnv]
    _apply_builtin_mutation_effects: Callable[..., TypeEnv]
    _apply_builtin_readonly_method_effects: Callable[..., TypeEnv]


def _apply_stop_iteration_only_builtin_effects(
    host: BuiltinMethodTypeEffectsHost,
    expr: MethodCall,
    member_receiver: AbstractValue,
    member_builtin_args: list[AbstractValue],
    member_arg_exprs: tuple[Expr, ...],
    env: TypeEnv,
    *,
    call_site: str | None,
) -> TypeEnv:
    """Apply the StopIteration-only effect branch of a builtin method."""
    if expr.method_name == "sort":
        # Cross-responsibility sort argument contract.
        key, reverse = host._list_sort_key_reverse_args(  # pyright: ignore[reportPrivateUsage]
            member_builtin_args
        )
        branch = TypeEnv.unreachable()
        prefix = env
        if reverse is not None:
            # Cross-responsibility value-slot contract.
            reverse_expr = host._arg_expr_for_value_slot(  # pyright: ignore[reportPrivateUsage]
                member_builtin_args, member_arg_exprs, reverse
            )
            # Cross-responsibility stop-prefix contract.
            reverse_branch, prefix = (
                host._apply_bool_like_stop_prefix_and_normal_effects(  # pyright: ignore[reportPrivateUsage]  # Cross-responsibility.
                    reverse_expr,
                    reverse,
                    prefix,
                    call_site=f"{call_site}:reverse",
                )
            )
            branch = branch.join(reverse_branch, max_members=host.max_variant_members)
        # Cross-responsibility callback effect contract.
        if host._sort_key_callback_may_raise_stop_iteration(  # pyright: ignore[reportPrivateUsage]
            "list.sort", key, member_receiver, prefix
        ):
            branch = branch.join(
                # Cross-responsibility callback effect contract.
                host._apply_sort_key_callback_effects(  # pyright: ignore[reportPrivateUsage]
                    "list.sort",
                    key,
                    member_receiver,
                    prefix,
                    call_site=call_site,
                    stop_iteration_only=True,
                ),
                max_members=host.max_variant_members,
            )
        return branch
    # Cross-responsibility iterable effect contract.
    return host._apply_builtin_method_iterable_consumption_effects(  # pyright: ignore[reportPrivateUsage]
        expr.method_name,
        member_arg_exprs,
        member_receiver,
        member_builtin_args,
        env,
        stop_iteration_only=True,
    )


def apply_named_builtin_type_effects(
    host: BuiltinMethodTypeEffectsHost,
    expr: MethodCall,
    positional_exprs: tuple[Expr, ...],
    kwarg_exprs: tuple[tuple[str, Expr], ...],
    member_receiver: AbstractValue,
    args: list[AbstractValue],
    kwargs: tuple[tuple[str, AbstractValue], ...],
    env: TypeEnv,
    *,
    call_site: str | None,
    stop_iteration_only: bool,
) -> tuple[TypeEnv, bool]:
    """Apply builtin method effects for a single receiver type."""

    # Bind effect collaborators via a typed host contract to preserve the unique dispatch order.
    normalize_kwargs = (
        # Cross-boundary.
        host._normalize_builtin_method_kwargs  # pyright: ignore[reportPrivateUsage]
    )
    infer_builtin_method = (
        # Cross-boundary.
        host._infer_builtin_method  # pyright: ignore[reportPrivateUsage]
    )
    normalize_expr_kwargs = (
        # Cross-boundary
        host._normalize_builtin_method_expr_kwargs  # pyright: ignore[reportPrivateUsage]
    )
    method_mutates_receiver = (
        # Cross-boundary
        host._builtin_method_mutates_receiver  # pyright: ignore[reportPrivateUsage]
    )
    apply_mutation_effects = (
        # Cross-boundary
        host._apply_builtin_mutation_effects  # pyright: ignore[reportPrivateUsage]
    )
    apply_readonly_effects = (
        # Cross-boundary
        host._apply_builtin_readonly_method_effects  # pyright: ignore[reportPrivateUsage]
    )

    member_builtin_args = normalize_kwargs(
        expr.method_name, member_receiver, args, kwargs
    )
    if (
        member_builtin_args is None
        or infer_builtin_method(expr.method_name, member_receiver, member_builtin_args)
        is None
    ):
        return TypeEnv.unreachable(), False
    member_builtin_arg_exprs = normalize_expr_kwargs(
        expr.method_name,
        member_receiver,
        positional_exprs,
        kwarg_exprs,
    )
    member_arg_exprs = (
        tuple(member_builtin_arg_exprs)
        if member_builtin_arg_exprs is not None
        else positional_exprs
    )
    if method_mutates_receiver(expr.method_name, member_receiver):
        if stop_iteration_only:
            return (
                _apply_stop_iteration_only_builtin_effects(
                    host,
                    expr,
                    member_receiver,
                    member_builtin_args,
                    member_arg_exprs,
                    env,
                    call_site=call_site,
                ),
                True,
            )
        branch = apply_mutation_effects(
            expr,
            member_arg_exprs,
            member_receiver,
            member_builtin_args,
            env,
            call_site=call_site,
        )
    else:
        branch = apply_readonly_effects(
            expr.method_name,
            expr.receiver,
            member_arg_exprs,
            member_receiver,
            member_builtin_args,
            env,
            stop_iteration_only=stop_iteration_only,
        )
    return branch, True
