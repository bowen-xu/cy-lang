"""TypeFlow named method-call effect orchestration."""

from __future__ import annotations

from collections.abc import Callable
from typing import Protocol

from typeflow.domain import AbstractValue, TypeEnv, TypeSet
from typeflow.model import Expr, MethodCall
from typeflow.policy import TypeFlowPolicy
from typeflow.types import TypeKey

__all__: list[str] = [
    "BuiltinMethodEffectOrchestrationHost",
    "apply_method_call_effects_named",
]


class BuiltinMethodEffectOrchestrationHost(Protocol):
    """Minimal host capabilities required for top-level named method-call effect dispatch."""

    policy: TypeFlowPolicy
    max_variant_members: int
    _apply_method_call_effects: Callable[..., TypeEnv]
    _apply_unknown_external_call_effects: Callable[..., TypeEnv]
    _is_type_object_value: Callable[..., bool]
    _apply_type_object_method_call_effects: Callable[..., TypeEnv]
    _normalize_builtin_method_kwargs: Callable[..., list[AbstractValue] | None]
    _normalize_builtin_method_expr_kwargs: Callable[..., list[Expr] | None]
    _method_receiver_dispatch_types: Callable[..., tuple[TypeKey, ...]]
    _apply_named_builtin_type_effects: Callable[..., tuple[TypeEnv, bool]]
    _apply_named_custom_type_effects: Callable[..., tuple[TypeEnv, bool]]


def _apply_receiver_dispatch_effects(
    host: BuiltinMethodEffectOrchestrationHost,
    expr: MethodCall,
    positional_exprs: tuple[Expr, ...],
    kwarg_exprs: tuple[tuple[str, Expr], ...],
    receiver: AbstractValue,
    args: list[AbstractValue],
    kwargs: tuple[tuple[str, AbstractValue], ...],
    env: TypeEnv,
    *,
    call_site: str | None,
    stop_iteration_only: bool,
) -> TypeEnv:
    """Merge builtin and custom effect branches according to the receiver's concrete type."""
    current = TypeEnv.unreachable()
    matched = False
    # Cross-responsibility receiver dispatch contract.
    for typ in host._method_receiver_dispatch_types(  # pyright: ignore[reportPrivateUsage]
        receiver
    ):
        member_receiver = receiver.with_type_set(
            TypeSet.of(typ), origin=f"builtin method effects {typ}"
        )
        # Cross-responsibility builtin effect contract.
        branch, branch_matched = host._apply_named_builtin_type_effects(  # pyright: ignore[reportPrivateUsage]
            expr,
            positional_exprs,
            kwarg_exprs,
            member_receiver,
            args[1:],
            kwargs,
            env,
            call_site=call_site,
            stop_iteration_only=stop_iteration_only,
        )
        if branch_matched:
            current = current.join(branch, max_members=host.max_variant_members)
            matched = True
            continue
        # Cross-responsibility custom effect contract.
        custom_branch, custom_matched = host._apply_named_custom_type_effects(  # pyright: ignore[reportPrivateUsage]
            typ,
            expr,
            positional_exprs,
            kwarg_exprs,
            receiver,
            args[1:],
            kwargs,
            env,
            call_site=call_site,
            stop_iteration_only=stop_iteration_only,
        )
        if custom_matched:
            current = current.join(custom_branch, max_members=host.max_variant_members)
            matched = True
    return current if matched else env


def apply_method_call_effects_named(
    host: BuiltinMethodEffectOrchestrationHost,
    expr: MethodCall,
    positional_exprs: tuple[Expr, ...],
    kwarg_exprs: tuple[tuple[str, Expr], ...],
    args: list[AbstractValue],
    kwargs: tuple[tuple[str, AbstractValue], ...],
    env: TypeEnv,
    *,
    call_site: str | None = None,
    stop_iteration_only: bool = False,
) -> TypeEnv:
    """Orchestrate effect dispatch for named method calls by receiver shape."""

    # Bind the four dispatch kinds via a typed host contract to preserve the unique fallback order.
    apply_method_effects = (
        # Cross-module.
        host._apply_method_call_effects  # pyright: ignore[reportPrivateUsage]
    )
    apply_unknown_external_effects = (
        # Cross-boundary.
        host._apply_unknown_external_call_effects  # pyright: ignore[reportPrivateUsage]
    )
    is_type_object_value = (
        # Cross-module.
        host._is_type_object_value  # pyright: ignore[reportPrivateUsage]
    )
    apply_type_object_effects = (
        # Cross-boundary.
        host._apply_type_object_method_call_effects  # pyright: ignore[reportPrivateUsage]
    )
    normalize_kwargs = (
        # Cross-boundary.
        host._normalize_builtin_method_kwargs  # pyright: ignore[reportPrivateUsage]
    )
    normalize_expr_kwargs = (
        # Cross-boundary.
        host._normalize_builtin_method_expr_kwargs  # pyright: ignore[reportPrivateUsage]
    )
    if not kwargs:
        return apply_method_effects(
            expr,
            (expr.receiver, *positional_exprs),
            args,
            env,
            call_site=call_site,
            stop_iteration_only=stop_iteration_only,
        )
    receiver = args[0]
    if receiver.type_set.is_top:
        current = env.invalidate_value_fields(receiver, preserve_possible=True)
        if host.policy.unknown_external_calls == "allow":
            keyword_values = tuple(value for _, value in kwargs)
            keyword_expr_values = tuple(expr for _, expr in kwarg_exprs)
            current = apply_unknown_external_effects(
                (*positional_exprs, *keyword_expr_values),
                [*args[1:], *keyword_values],
                current,
            )
        return current
    if is_type_object_value(receiver):
        return apply_type_object_effects(
            expr.method_name,
            receiver,
            positional_exprs,
            kwarg_exprs,
            args[1:],
            kwargs,
            env,
            call_site=call_site,
            stop_iteration_only=stop_iteration_only,
        )
    builtin_args = normalize_kwargs(expr.method_name, receiver, args[1:], kwargs)
    if builtin_args is not None:
        builtin_arg_exprs = normalize_expr_kwargs(
            expr.method_name,
            receiver,
            positional_exprs,
            kwarg_exprs,
        )
        return apply_method_effects(
            expr,
            (
                expr.receiver,
                *(
                    tuple(builtin_arg_exprs)
                    if builtin_arg_exprs is not None
                    else positional_exprs
                ),
            ),
            [receiver, *builtin_args],
            env,
            call_site=call_site,
            stop_iteration_only=stop_iteration_only,
        )
    return _apply_receiver_dispatch_effects(
        host,
        expr,
        positional_exprs,
        kwarg_exprs,
        receiver,
        args,
        kwargs,
        env,
        call_site=call_site,
        stop_iteration_only=stop_iteration_only,
    )
