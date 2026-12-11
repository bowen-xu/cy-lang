"""TypeFlow method call effect responsibilities."""

from __future__ import annotations

__all__ = ["MethodEffects"]

from collections.abc import Callable
from typing import Protocol

from typeflow.builtin_method_custom_effects import apply_named_custom_type_effects
from typeflow.classes import ClassDef
from typeflow.domain import (
    AbstractValue,
    TypeEnv,
    TypeSet,
)
from typeflow.functions import FunctionDef, FunctionKey, FunctionSummary
from typeflow.model import (
    Expr,
    MethodCall,
)
from typeflow.policy import TypeFlowPolicy
from typeflow.types import TypeKey


class _MethodEffectsHost(Protocol):
    """Receiver, summary, and cleanup collaboration contract required for applying method effects."""

    max_variant_members: int
    policy: TypeFlowPolicy
    _summaries: dict[FunctionKey, FunctionSummary]

    _field_assignment_root_name: Callable[..., str | None]
    _record_param_mutation: Callable[..., None]
    _apply_unknown_external_call_effects: Callable[..., TypeEnv]
    _is_type_object_value: Callable[..., bool]
    _apply_type_object_method_call_effects: Callable[..., TypeEnv]
    _infer_builtin_method: Callable[..., AbstractValue | None]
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
    _apply_bool_like_value_effects: Callable[..., TypeEnv]
    _update_static_builtin_method_fact: Callable[..., TypeEnv]
    _apply_builtin_readonly_method_effects: Callable[..., TypeEnv]
    _method_receiver_dispatch_types: Callable[..., tuple[TypeKey, ...]]
    _clear_static_container_facts: Callable[..., TypeEnv]
    _builtin_mutation_written_values: Callable[..., tuple[AbstractValue, ...]]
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
        ...,
        tuple[tuple[FunctionDef, AbstractValue, list[AbstractValue]], ...],
    ]
    _arg_storage_signature: Callable[..., tuple[str, ...]]
    _solve_method_summary: Callable[..., AbstractValue]
    _apply_positional_custom_method_effects: Callable[..., tuple[TypeEnv, bool]]
    _apply_positional_builtin_effects: Callable[..., TypeEnv | None]
    _apply_positional_builtin_type_effects: Callable[..., tuple[TypeEnv, bool]]


def _apply_builtin_stop_iteration_effects(
    host: _MethodEffectsHost,
    expr: MethodCall,
    arg_exprs: tuple[Expr, ...],
    receiver: AbstractValue,
    args: list[AbstractValue],
    env: TypeEnv,
    *,
    call_site: str | None,
) -> TypeEnv:
    """Apply StopIteration-only effects for builtin mutations."""

    apply_iterable_consumption_effects = (
        # Cross-responsibility host contract.
        host._apply_builtin_method_iterable_consumption_effects  # pyright: ignore[reportPrivateUsage]
    )
    list_sort_key_reverse_args = (
        # Cross-responsibility host contract.
        host._list_sort_key_reverse_args  # pyright: ignore[reportPrivateUsage]
    )
    arg_expr_for_value_slot = (
        # Cross-responsibility host contract.
        host._arg_expr_for_value_slot  # pyright: ignore[reportPrivateUsage]
    )
    apply_bool_like_stop_prefix_and_normal_effects = (
        # Cross-responsibility host contract.
        host._apply_bool_like_stop_prefix_and_normal_effects  # pyright: ignore[reportPrivateUsage]
    )
    sort_key_callback_may_raise_stop_iteration = (
        # Cross-responsibility host contract.
        host._sort_key_callback_may_raise_stop_iteration  # pyright: ignore[reportPrivateUsage]
    )
    apply_sort_key_callback_effects = (
        # Cross-responsibility host contract.
        host._apply_sort_key_callback_effects  # pyright: ignore[reportPrivateUsage]
    )
    if expr.method_name != "sort":
        return apply_iterable_consumption_effects(
            expr.method_name,
            arg_exprs[1:],
            receiver,
            args,
            env,
            stop_iteration_only=True,
        )
    key, reverse = list_sort_key_reverse_args(args)
    branch = TypeEnv.unreachable()
    current = env
    if reverse is not None:
        reverse_expr = arg_expr_for_value_slot(args, arg_exprs[1:], reverse)
        reverse_branch, current = apply_bool_like_stop_prefix_and_normal_effects(
            reverse_expr,
            reverse,
            current,
            call_site=f"{call_site}:reverse",
        )
        branch = branch.join(reverse_branch, max_members=host.max_variant_members)
    if sort_key_callback_may_raise_stop_iteration("list.sort", key, receiver, current):
        branch = branch.join(
            apply_sort_key_callback_effects(
                "list.sort",
                key,
                receiver,
                current,
                call_site=call_site,
                stop_iteration_only=True,
            ),
            max_members=host.max_variant_members,
        )
    return branch if branch.reachable else env


def _apply_builtin_mutation_effects(
    host: _MethodEffectsHost,
    expr: MethodCall,
    arg_exprs: tuple[Expr, ...],
    receiver: AbstractValue,
    args: list[AbstractValue],
    env: TypeEnv,
    *,
    call_site: str | None,
) -> TypeEnv:
    """Apply standard effects for builtin mutations."""

    field_assignment_root_name = (
        # Cross-responsibility host contract.
        host._field_assignment_root_name  # pyright: ignore[reportPrivateUsage]
    )
    record_param_mutation = (
        # Cross-responsibility host contract.
        host._record_param_mutation  # pyright: ignore[reportPrivateUsage]
    )
    list_sort_key_reverse_args = (
        # Cross-responsibility host contract.
        host._list_sort_key_reverse_args  # pyright: ignore[reportPrivateUsage]
    )
    arg_expr_for_value_slot = (
        # Cross-responsibility host contract.
        host._arg_expr_for_value_slot  # pyright: ignore[reportPrivateUsage]
    )
    apply_bool_like_value_effects = (
        # Cross-responsibility host contract.
        host._apply_bool_like_value_effects  # pyright: ignore[reportPrivateUsage]
    )
    apply_iterable_consumption_effects = (
        # Cross-responsibility host contract.
        host._apply_builtin_method_iterable_consumption_effects  # pyright: ignore[reportPrivateUsage]
    )
    apply_sort_key_callback_effects = (
        # Cross-responsibility host contract.
        host._apply_sort_key_callback_effects  # pyright: ignore[reportPrivateUsage]
    )
    update_static_builtin_method_fact = (
        # Cross-responsibility host contract.
        host._update_static_builtin_method_fact  # pyright: ignore[reportPrivateUsage]
    )
    root_name = field_assignment_root_name(expr.receiver)
    if root_name is not None:
        record_param_mutation(root_name)
    current = env
    if expr.method_name == "sort":
        _, reverse = list_sort_key_reverse_args(args)
        if reverse is not None:
            current = apply_bool_like_value_effects(
                arg_expr_for_value_slot(args, arg_exprs[1:], reverse),
                reverse,
                current,
                call_site=f"{call_site}:reverse",
            )
    current = current.invalidate_value_fields(receiver)
    current = apply_iterable_consumption_effects(
        expr.method_name,
        arg_exprs[1:],
        receiver,
        args,
        current,
    )
    if expr.method_name == "sort":
        key, _ = list_sort_key_reverse_args(args)
        current = apply_sort_key_callback_effects(
            "list.sort",
            key,
            receiver,
            current,
            call_site=call_site,
        )
    return update_static_builtin_method_fact(expr, receiver, args, current)


class MethodEffects:
    """Apply receiver, argument, and cleanup effects for a method call."""

    def _apply_method_call_effects(
        self: _MethodEffectsHost,
        expr: MethodCall,
        arg_exprs: tuple[Expr, ...],
        args: list[AbstractValue],
        env: TypeEnv,
        *,
        call_site: str | None = None,
        stop_iteration_only: bool = False,
    ) -> TypeEnv:
        field_assignment_root_name = (
            # Cross-responsibility host contract.
            self._field_assignment_root_name  # pyright: ignore[reportPrivateUsage]
        )
        record_param_mutation = (
            # Cross-responsibility host contract.
            self._record_param_mutation  # pyright: ignore[reportPrivateUsage]
        )
        apply_unknown_external_call_effects = (
            # Cross-responsibility host contract.
            self._apply_unknown_external_call_effects  # pyright: ignore[reportPrivateUsage]
        )
        is_type_object_value = (
            # Cross-responsibility host contract.
            self._is_type_object_value  # pyright: ignore[reportPrivateUsage]
        )
        apply_type_object_method_call_effects = (
            # Cross-responsibility host contract.
            self._apply_type_object_method_call_effects  # pyright: ignore[reportPrivateUsage]
        )
        apply_positional_builtin_effects = (
            # Cross-responsibility host contract.
            self._apply_positional_builtin_effects  # pyright: ignore[reportPrivateUsage]
        )
        method_receiver_dispatch_types = (
            # Cross-responsibility host contract.
            self._method_receiver_dispatch_types  # pyright: ignore[reportPrivateUsage]
        )
        apply_positional_builtin_type_effects = (
            # Cross-responsibility host contract.
            self._apply_positional_builtin_type_effects  # pyright: ignore[reportPrivateUsage]
        )
        apply_positional_custom_method_effects = (
            # Cross-responsibility host contract.
            self._apply_positional_custom_method_effects  # pyright: ignore[reportPrivateUsage]
        )
        receiver = args[0]
        if receiver.type_set.is_top:
            current = env.invalidate_value_fields(receiver, preserve_possible=True)
            root_name = field_assignment_root_name(expr.receiver)
            if root_name is not None:
                record_param_mutation(root_name)
            if self.policy.unknown_external_calls == "allow":
                current = apply_unknown_external_call_effects(
                    arg_exprs[1:], args[1:], current
                )
            return current
        if is_type_object_value(receiver):
            return apply_type_object_method_call_effects(
                expr.method_name,
                receiver,
                arg_exprs[1:],
                (),
                args[1:],
                (),
                env,
                call_site=call_site,
                stop_iteration_only=stop_iteration_only,
            )
        builtin_effects = apply_positional_builtin_effects(
            expr,
            arg_exprs,
            receiver,
            args[1:],
            env,
            call_site=call_site,
            stop_iteration_only=stop_iteration_only,
        )
        if builtin_effects is not None:
            return builtin_effects
        current = TypeEnv.unreachable()
        matched = False
        for typ in method_receiver_dispatch_types(receiver):
            member_receiver = receiver.with_type_set(
                TypeSet.of(typ), origin=f"builtin method effects {typ}"
            )
            branch, branch_matched = apply_positional_builtin_type_effects(
                expr,
                arg_exprs,
                member_receiver,
                args[1:],
                env,
                call_site=call_site,
                stop_iteration_only=stop_iteration_only,
            )
            if branch_matched:
                current = current.join(branch, max_members=self.max_variant_members)
                matched = True
                continue
            custom_branch, custom_matched = apply_positional_custom_method_effects(
                typ,
                expr,
                arg_exprs,
                receiver,
                args[1:],
                env,
                call_site=call_site,
                stop_iteration_only=stop_iteration_only,
            )
            if custom_matched:
                current = current.join(
                    custom_branch, max_members=self.max_variant_members
                )
                matched = True
        return current if matched else env

    def _apply_positional_builtin_effects(
        self: _MethodEffectsHost,
        expr: MethodCall,
        arg_exprs: tuple[Expr, ...],
        receiver: AbstractValue,
        args: list[AbstractValue],
        env: TypeEnv,
        *,
        call_site: str | None,
        stop_iteration_only: bool,
    ) -> TypeEnv | None:
        """Apply builtin method effects when the receiver is resolved."""
        infer_builtin_method = (
            # Cross-responsibility host contract.
            self._infer_builtin_method  # pyright: ignore[reportPrivateUsage]
        )
        builtin_method_mutates_receiver = (
            # Cross-responsibility host contract.
            self._builtin_method_mutates_receiver  # pyright: ignore[reportPrivateUsage]
        )
        apply_builtin_readonly_method_effects = (
            # Cross-responsibility host contract.
            self._apply_builtin_readonly_method_effects  # pyright: ignore[reportPrivateUsage]
        )
        if infer_builtin_method(expr.method_name, receiver, args) is None:
            return None
        if not builtin_method_mutates_receiver(expr.method_name, receiver):
            return apply_builtin_readonly_method_effects(
                expr.method_name,
                expr.receiver,
                arg_exprs[1:],
                receiver,
                args,
                env,
                stop_iteration_only=stop_iteration_only,
            )
        if stop_iteration_only:
            return _apply_builtin_stop_iteration_effects(
                self,
                expr,
                arg_exprs,
                receiver,
                args,
                env,
                call_site=call_site,
            )
        return _apply_builtin_mutation_effects(
            self,
            expr,
            arg_exprs,
            receiver,
            args,
            env,
            call_site=call_site,
        )

    def _apply_positional_builtin_type_effects(
        self: _MethodEffectsHost,
        expr: MethodCall,
        arg_exprs: tuple[Expr, ...],
        receiver: AbstractValue,
        args: list[AbstractValue],
        env: TypeEnv,
        *,
        call_site: str | None,
        stop_iteration_only: bool,
    ) -> tuple[TypeEnv, bool]:
        """Apply builtin method effects for a single receiver type."""
        infer_builtin_method = (
            # Cross-responsibility host contract.
            self._infer_builtin_method  # pyright: ignore[reportPrivateUsage]
        )
        builtin_method_mutates_receiver = (
            # Cross-responsibility host contract.
            self._builtin_method_mutates_receiver  # pyright: ignore[reportPrivateUsage]
        )
        list_sort_key_reverse_args = (
            # Cross-responsibility host contract.
            self._list_sort_key_reverse_args  # pyright: ignore[reportPrivateUsage]
        )
        apply_builtin_method_iterable_consumption_effects = (
            # Cross-responsibility host contract.
            self._apply_builtin_method_iterable_consumption_effects  # pyright: ignore[reportPrivateUsage]
        )
        apply_sort_key_callback_effects = (
            # Cross-responsibility host contract.
            self._apply_sort_key_callback_effects  # pyright: ignore[reportPrivateUsage]
        )
        field_assignment_root_name = (
            # Cross-responsibility host contract.
            self._field_assignment_root_name  # pyright: ignore[reportPrivateUsage]
        )
        record_param_mutation = (
            # Cross-responsibility host contract.
            self._record_param_mutation  # pyright: ignore[reportPrivateUsage]
        )
        clear_static_container_facts = (
            # Cross-responsibility host contract.
            self._clear_static_container_facts  # pyright: ignore[reportPrivateUsage]
        )
        builtin_mutation_written_values = (
            # Cross-responsibility host contract.
            self._builtin_mutation_written_values  # pyright: ignore[reportPrivateUsage]
        )
        apply_builtin_readonly_method_effects = (
            # Cross-responsibility host contract.
            self._apply_builtin_readonly_method_effects  # pyright: ignore[reportPrivateUsage]
        )
        if infer_builtin_method(expr.method_name, receiver, args) is None:
            return TypeEnv.unreachable(), False
        if builtin_method_mutates_receiver(expr.method_name, receiver):
            if stop_iteration_only:
                return (
                    _apply_builtin_stop_iteration_effects(
                        self,
                        expr,
                        arg_exprs,
                        receiver,
                        args,
                        env,
                        call_site=call_site,
                    ),
                    True,
                )
            root_name = field_assignment_root_name(expr.receiver)
            if root_name is not None:
                record_param_mutation(root_name)
            branch = env.invalidate_value_fields(receiver)
            branch = apply_builtin_method_iterable_consumption_effects(
                expr.method_name,
                arg_exprs[1:],
                receiver,
                args,
                branch,
            )
            if expr.method_name == "sort":
                key, _ = list_sort_key_reverse_args(args)
                branch = apply_sort_key_callback_effects(
                    "list.sort",
                    key,
                    receiver,
                    branch,
                    call_site=call_site,
                )
            branch = clear_static_container_facts(
                expr.receiver,
                receiver,
                branch,
                extra_values=builtin_mutation_written_values(expr.method_name, args),
            )
        else:
            branch = apply_builtin_readonly_method_effects(
                expr.method_name,
                expr.receiver,
                arg_exprs[1:],
                receiver,
                args,
                env,
                stop_iteration_only=stop_iteration_only,
            )
        return branch, True

    def _apply_positional_custom_method_effects(
        self: _MethodEffectsHost,
        typ: TypeKey,
        expr: MethodCall,
        arg_exprs: tuple[Expr, ...],
        receiver: AbstractValue,
        args: list[AbstractValue],
        env: TypeEnv,
        *,
        call_site: str | None,
        stop_iteration_only: bool,
    ) -> tuple[TypeEnv, bool]:
        """Apply user method summary effects for a method call without kwargs."""

        return apply_named_custom_type_effects(
            self,
            typ,
            expr,
            arg_exprs[1:],
            (),
            receiver,
            args,
            (),
            env,
            call_site=call_site,
            stop_iteration_only=stop_iteration_only,
        )
