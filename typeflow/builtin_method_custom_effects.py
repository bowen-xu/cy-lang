"""Named custom method summary effect analysis."""

from __future__ import annotations

from collections.abc import Callable
from typing import Protocol

from typeflow.classes import ClassDef
from typeflow.domain import AbstractValue, TypeEnv, TypeSet
from typeflow.functions import FunctionDef, FunctionKey, FunctionSummary
from typeflow.model import Expr, MethodCall
from typeflow.types import TypeKey

__all__: list[str] = [
    "BuiltinMethodCustomEffectsHost",
    "apply_named_custom_type_effects",
]


class BuiltinMethodCustomEffectsHost(Protocol):
    """Minimal host capabilities required for user-method summary effect analysis."""

    max_variant_members: int
    _summaries: dict[FunctionKey, FunctionSummary]
    _dispatch_classes_for_type: Callable[..., tuple[ClassDef, ...]]
    _lookup_method_layers: Callable[
        ..., tuple[tuple[ClassDef, tuple[FunctionDef, ...]], ...]
    ]
    _substitute_method_for_receiver_type: Callable[..., FunctionDef]
    _method_expects_receiver: Callable[..., bool]
    _complete_call_args: Callable[..., list[AbstractValue] | None]
    _complete_call_exprs: Callable[..., tuple[Expr | None, ...] | None]
    _function_call_narrowed_candidates: Callable[..., tuple[list[AbstractValue], ...]]
    _specialize_function: Callable[..., FunctionDef]
    _record_generic_specialization: Callable[..., None]
    _method_specialization_owner: Callable[..., str]
    _method_key: Callable[..., FunctionKey]
    _function_may_raise_stop_iteration: Callable[..., bool]
    _solve_static_method_summary: Callable[..., AbstractValue]
    _apply_summary_effects: Callable[..., TypeEnv]
    _is_interface_type: Callable[..., bool]
    _prepare_method_call_candidates: Callable[
        ..., tuple[tuple[FunctionDef, AbstractValue, list[AbstractValue]], ...]
    ]
    _arg_storage_signature: Callable[..., tuple[str, ...]]
    _solve_method_summary: Callable[..., AbstractValue]


def _apply_static_method_effects(
    host: BuiltinMethodCustomEffectsHost,
    method_owner: ClassDef,
    method: FunctionDef,
    positional_exprs: tuple[Expr, ...],
    kwarg_exprs: tuple[tuple[str, Expr], ...],
    args: list[AbstractValue],
    kwargs: tuple[tuple[str, AbstractValue], ...],
    env: TypeEnv,
    current: TypeEnv,
    *,
    call_site: str | None,
    stop_iteration_only: bool,
) -> tuple[TypeEnv, bool]:
    """Apply summary effects of a static method that takes no receiver."""

    complete_call_args = (
        # Cross-responsibility host contract.
        host._complete_call_args  # pyright: ignore[reportPrivateUsage]
    )
    complete_call_exprs = (
        # Cross-responsibility host contract.
        host._complete_call_exprs  # pyright: ignore[reportPrivateUsage]
    )
    narrowed_candidates = (
        # Cross-responsibility host contract.
        host._function_call_narrowed_candidates  # pyright: ignore[reportPrivateUsage]
    )
    specialize_function = (
        # Cross-responsibility host contract.
        host._specialize_function  # pyright: ignore[reportPrivateUsage]
    )
    record_specialization = (
        # Cross-responsibility host contract.
        host._record_generic_specialization  # pyright: ignore[reportPrivateUsage]
    )
    specialization_owner = (
        # Cross-responsibility host contract.
        host._method_specialization_owner  # pyright: ignore[reportPrivateUsage]
    )
    method_key = (
        # Cross-responsibility host contract.
        host._method_key  # pyright: ignore[reportPrivateUsage]
    )
    summaries = (
        # Cross-responsibility host contract.
        host._summaries  # pyright: ignore[reportPrivateUsage]
    )
    may_raise_stop_iteration = (
        # Cross-responsibility host contract.
        host._function_may_raise_stop_iteration  # pyright: ignore[reportPrivateUsage]
    )
    solve_summary = (
        # Cross-responsibility host contract.
        host._solve_static_method_summary  # pyright: ignore[reportPrivateUsage]
    )
    apply_summary_effects = (
        # Cross-responsibility host contract.
        host._apply_summary_effects  # pyright: ignore[reportPrivateUsage]
    )
    ordered = complete_call_args(method.params, args, kwargs, env)
    ordered_exprs = complete_call_exprs(method.params, positional_exprs, kwarg_exprs)
    if ordered is None or ordered_exprs is None:
        return current, False
    matched = False
    for narrowed_args in narrowed_candidates(method, ordered, ordered_exprs, env):
        specialized = specialize_function(method, narrowed_args)
        record_specialization(
            method,
            specialized,
            narrowed_args,
            owner_name=specialization_owner(method_owner, method),
        )
        key = method_key(method_owner, specialized, narrowed_args)
        summary = summaries.get(key)
        if stop_iteration_only and not may_raise_stop_iteration(specialized):
            continue
        if summary is None:
            _ = solve_summary(method_owner, specialized, narrowed_args)
            summary = summaries.get(key)
        if summary is None:
            continue
        branch = apply_summary_effects(
            summary,
            ordered_exprs,
            narrowed_args,
            env,
            materialization_site=call_site,
        )
        current = current.join(branch, max_members=host.max_variant_members)
        matched = True
    return current, matched


def _apply_instance_method_effects(
    host: BuiltinMethodCustomEffectsHost,
    typ: TypeKey,
    expr: MethodCall,
    method_owner: ClassDef,
    class_def: ClassDef,
    method: FunctionDef,
    positional_exprs: tuple[Expr, ...],
    kwarg_exprs: tuple[tuple[str, Expr], ...],
    receiver: AbstractValue,
    args: list[AbstractValue],
    kwargs: tuple[tuple[str, AbstractValue], ...],
    env: TypeEnv,
    current: TypeEnv,
    *,
    call_site: str | None,
    stop_iteration_only: bool,
) -> tuple[TypeEnv, bool]:
    """Apply summary effects of an instance method that takes a receiver."""

    complete_call_args = (
        # Cross-responsibility host contract.
        host._complete_call_args  # pyright: ignore[reportPrivateUsage]
    )
    complete_call_exprs = (
        # Cross-responsibility host contract.
        host._complete_call_exprs  # pyright: ignore[reportPrivateUsage]
    )
    is_interface_type = (
        # Cross-responsibility host contract.
        host._is_interface_type  # pyright: ignore[reportPrivateUsage]
    )
    prepare_candidates = (
        # Cross-responsibility host contract.
        host._prepare_method_call_candidates  # pyright: ignore[reportPrivateUsage]
    )
    arg_storage_signature = (
        # Cross-responsibility host contract.
        host._arg_storage_signature  # pyright: ignore[reportPrivateUsage]
    )
    summaries = (
        # Cross-responsibility host contract.
        host._summaries  # pyright: ignore[reportPrivateUsage]
    )
    may_raise_stop_iteration = (
        # Cross-responsibility host contract.
        host._function_may_raise_stop_iteration  # pyright: ignore[reportPrivateUsage]
    )
    solve_summary = (
        # Cross-responsibility host contract.
        host._solve_method_summary  # pyright: ignore[reportPrivateUsage]
    )
    apply_summary_effects = (
        # Cross-responsibility host contract.
        host._apply_summary_effects  # pyright: ignore[reportPrivateUsage]
    )
    ordered_tail = complete_call_args(method.params[1:], args, kwargs, env)
    ordered_tail_exprs = complete_call_exprs(
        method.params[1:], positional_exprs, kwarg_exprs
    )
    if ordered_tail is None or ordered_tail_exprs is None:
        return current, False
    dispatch_receiver = receiver.with_type_set(
        TypeSet.of(typ), origin=f"method effects {typ}"
    )
    if is_interface_type(typ):
        dispatch_receiver = receiver.with_type_set(
            TypeSet.of(class_def.name),
            origin=f"interface method effects {typ}",
        )
    prepared_candidates = prepare_candidates(
        method,
        dispatch_receiver,
        ordered_tail,
        ordered_tail_exprs,
        env,
        class_def=method_owner,
    )
    matched = False
    for specialized, narrowed_receiver, narrowed_tail in prepared_candidates:
        call_args = [narrowed_receiver, *narrowed_tail]
        call_exprs = (expr.receiver, *ordered_tail_exprs)
        key = FunctionKey(
            name=f"{method_owner.name}.{specialized.name}",
            arg_storage_types=arg_storage_signature(call_args),
            module=specialized.module,
            param_signature=tuple(param.annotation for param in specialized.params),
        )
        summary = summaries.get(key)
        if stop_iteration_only and not may_raise_stop_iteration(specialized):
            continue
        if summary is None:
            _ = solve_summary(
                method_owner,
                specialized,
                narrowed_receiver,
                narrowed_tail,
            )
            summary = summaries.get(key)
        if summary is None:
            continue
        branch = apply_summary_effects(
            summary,
            call_exprs,
            call_args,
            env,
            materialization_site=call_site,
        )
        current = current.join(branch, max_members=host.max_variant_members)
        matched = True
    return current, matched


def apply_named_custom_type_effects(
    host: BuiltinMethodCustomEffectsHost,
    typ: TypeKey,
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
) -> tuple[TypeEnv, bool]:
    """Apply user-method summary effects for a single receiver type."""

    dispatch_classes_for_type = (
        # Cross-responsibility host contract.
        host._dispatch_classes_for_type  # pyright: ignore[reportPrivateUsage]
    )
    lookup_method_layers = (
        # Cross-responsibility host contract.
        host._lookup_method_layers  # pyright: ignore[reportPrivateUsage]
    )
    substitute_method_for_receiver_type = (
        # Cross-responsibility host contract.
        host._substitute_method_for_receiver_type  # pyright: ignore[reportPrivateUsage]
    )
    method_expects_receiver = (
        # Cross-responsibility host contract.
        host._method_expects_receiver  # pyright: ignore[reportPrivateUsage]
    )
    current = TypeEnv.unreachable()
    matched = False
    for class_def in dispatch_classes_for_type(typ):
        for method_owner, methods in lookup_method_layers(class_def, expr.method_name):
            layer_matched = False
            for method in methods:
                method = substitute_method_for_receiver_type(method, typ, method_owner)
                if not method_expects_receiver(method):
                    current, method_matched = _apply_static_method_effects(
                        host,
                        method_owner,
                        method,
                        positional_exprs,
                        kwarg_exprs,
                        args,
                        kwargs,
                        env,
                        current,
                        call_site=call_site,
                        stop_iteration_only=stop_iteration_only,
                    )
                else:
                    current, method_matched = _apply_instance_method_effects(
                        host,
                        typ,
                        expr,
                        method_owner,
                        class_def,
                        method,
                        positional_exprs,
                        kwarg_exprs,
                        receiver,
                        args,
                        kwargs,
                        env,
                        current,
                        call_site=call_site,
                        stop_iteration_only=stop_iteration_only,
                    )
                if method_matched:
                    matched = True
                    layer_matched = True
            if layer_matched:
                break
    return current, matched
