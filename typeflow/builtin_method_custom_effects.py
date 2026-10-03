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
    """用户方法 summary effect 分析所需的最小宿主能力。"""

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
    """应用单一 receiver type 的用户方法 summary effects。"""

    current = TypeEnv.unreachable()
    matched = False
    for class_def in host._dispatch_classes_for_type(typ):
        for method_owner, methods in host._lookup_method_layers(
            class_def, expr.method_name
        ):
            layer_matched = False
            for method in methods:
                method = host._substitute_method_for_receiver_type(
                    method, typ, method_owner
                )
                if not host._method_expects_receiver(method):
                    ordered = host._complete_call_args(method.params, args, kwargs, env)
                    ordered_exprs = host._complete_call_exprs(
                        method.params, positional_exprs, kwarg_exprs
                    )
                    if ordered is None or ordered_exprs is None:
                        continue
                    for narrowed_args in host._function_call_narrowed_candidates(
                        method, ordered, ordered_exprs, env
                    ):
                        specialized = host._specialize_function(method, narrowed_args)
                        host._record_generic_specialization(
                            method,
                            specialized,
                            narrowed_args,
                            owner_name=host._method_specialization_owner(
                                method_owner, method
                            ),
                        )
                        key = host._method_key(method_owner, specialized, narrowed_args)
                        summary = host._summaries.get(key)
                        if stop_iteration_only and not host._function_may_raise_stop_iteration(
                            specialized
                        ):
                            continue
                        if summary is None:
                            host._solve_static_method_summary(
                                method_owner, specialized, narrowed_args
                            )
                            summary = host._summaries.get(key)
                        if summary is not None:
                            branch = host._apply_summary_effects(
                                summary,
                                ordered_exprs,
                                narrowed_args,
                                env,
                                materialization_site=call_site,
                            )
                            current = current.join(
                                branch, max_members=host.max_variant_members
                            )
                            matched = True
                            layer_matched = True
                    continue
                ordered_tail = host._complete_call_args(
                    method.params[1:], args, kwargs, env
                )
                ordered_tail_exprs = host._complete_call_exprs(
                    method.params[1:], positional_exprs, kwarg_exprs
                )
                if ordered_tail is None or ordered_tail_exprs is None:
                    continue
                dispatch_receiver = receiver.with_type_set(
                    TypeSet.of(typ), origin=f"method effects {typ}"
                )
                if host._is_interface_type(typ):
                    dispatch_receiver = receiver.with_type_set(
                        TypeSet.of(class_def.name),
                        origin=f"interface method effects {typ}",
                    )
                prepared_candidates = host._prepare_method_call_candidates(
                    method,
                    dispatch_receiver,
                    ordered_tail,
                    ordered_tail_exprs,
                    env,
                    class_def=method_owner,
                )
                for specialized, narrowed_receiver, narrowed_tail in prepared_candidates:
                    call_args = [narrowed_receiver, *narrowed_tail]
                    call_exprs = (expr.receiver, *ordered_tail_exprs)
                    key = FunctionKey(
                        name=f"{method_owner.name}.{specialized.name}",
                        arg_storage_types=host._arg_storage_signature(call_args),
                        module=specialized.module,
                        param_signature=tuple(
                            param.annotation for param in specialized.params
                        ),
                    )
                    summary = host._summaries.get(key)
                    if stop_iteration_only and not host._function_may_raise_stop_iteration(
                        specialized
                    ):
                        continue
                    if summary is None:
                        host._solve_method_summary(
                            method_owner,
                            specialized,
                            narrowed_receiver,
                            narrowed_tail,
                        )
                        summary = host._summaries.get(key)
                    if summary is not None:
                        branch = host._apply_summary_effects(
                            summary,
                            call_exprs,
                            call_args,
                            env,
                            materialization_site=call_site,
                        )
                        current = current.join(
                            branch, max_members=host.max_variant_members
                        )
                        matched = True
                        layer_matched = True
            if layer_matched:
                break
    return current, matched
