"""TypeFlow builtin method mutation effect responsibilities."""

from __future__ import annotations

__all__ = ["BuiltinMethodEffects"]

from collections.abc import Callable
from typing import Protocol

from typeflow.builtin_method_custom_effects import apply_named_custom_type_effects
from typeflow.builtin_method_effect_orchestration import apply_method_call_effects_named
from typeflow.builtin_method_type_effects import apply_named_builtin_type_effects
from typeflow.classes import ClassDef
from typeflow.domain import (
    AbstractValue,
    TypeEnv,
)
from typeflow.functions import FunctionDef, FunctionKey, FunctionSummary
from typeflow.model import (
    Expr,
    MethodCall,
)
from typeflow.policy import TypeFlowPolicy
from typeflow.types import (
    TypeKey,
    TypeKind,
    parse_type,
)


class _BuiltinMethodEffectsHost(Protocol):
    """Minimal host collaboration contract required for applying builtin method effects."""

    policy: TypeFlowPolicy
    max_variant_members: int
    _summaries: dict[FunctionKey, FunctionSummary]
    _apply_method_call_effects: Callable[..., TypeEnv]
    _apply_unknown_external_call_effects: Callable[..., TypeEnv]
    _is_type_object_value: Callable[[AbstractValue], bool]
    _apply_type_object_method_call_effects: Callable[..., TypeEnv]
    _normalize_builtin_method_kwargs: Callable[..., list[AbstractValue] | None]
    _normalize_builtin_method_expr_kwargs: Callable[..., list[Expr] | None]
    _method_receiver_dispatch_types: Callable[[AbstractValue], tuple[TypeKey, ...]]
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
    _field_assignment_root_name: Callable[[Expr], str | None]
    _record_param_mutation: Callable[[str], None]
    _apply_bool_like_value_effects: Callable[..., TypeEnv]
    _clear_static_container_facts: Callable[..., TypeEnv]
    _builtin_mutation_written_values: Callable[..., tuple[AbstractValue, ...]]
    _update_static_builtin_method_fact: Callable[..., TypeEnv]
    _apply_builtin_readonly_method_effects: Callable[..., TypeEnv]
    _dispatch_classes_for_type: Callable[[TypeKey], tuple[ClassDef, ...]]
    _lookup_method_layers: Callable[
        [ClassDef, str], tuple[tuple[ClassDef, tuple[FunctionDef, ...]], ...]
    ]
    _substitute_method_for_receiver_type: Callable[..., FunctionDef]
    _method_expects_receiver: Callable[[FunctionDef], bool]
    _complete_call_args: Callable[..., list[AbstractValue] | None]
    _complete_call_exprs: Callable[..., tuple[Expr | None, ...] | None]
    _function_call_narrowed_candidates: Callable[..., tuple[list[AbstractValue], ...]]
    _specialize_function: Callable[..., FunctionDef]
    _record_generic_specialization: Callable[..., None]
    _method_specialization_owner: Callable[..., str]
    _method_key: Callable[..., FunctionKey]
    _function_may_raise_stop_iteration: Callable[[FunctionDef], bool]
    _solve_static_method_summary: Callable[..., AbstractValue]
    _apply_summary_effects: Callable[..., TypeEnv]
    _is_interface_type: Callable[[TypeKey], bool]
    _prepare_method_call_candidates: Callable[
        ..., tuple[tuple[FunctionDef, AbstractValue, list[AbstractValue]], ...]
    ]
    _arg_storage_signature: Callable[[list[AbstractValue]], tuple[str, ...]]
    _solve_method_summary: Callable[..., AbstractValue]
    _dict_constructor_pair_type: Callable[[TypeKey], tuple[TypeKey, TypeKey] | None]
    _dict_receiver_key_value_types: Callable[..., tuple[TypeKey, TypeKey]]
    _dict_update_source_key_value_types: Callable[..., tuple[TypeKey, TypeKey] | None]
    _builtin_method_consumed_iterable_indices: Callable[..., tuple[int, ...]]
    _apply_membership_effects: Callable[..., TypeEnv]
    _read_ref_like_value: Callable[..., AbstractValue]
    _apply_iterable_consumption_stop_prefix_and_normal_effects: Callable[
        ..., tuple[TypeEnv, TypeEnv]
    ]
    _apply_builtin_mutation_effects: Callable[..., TypeEnv]
    _apply_named_builtin_type_effects: Callable[..., tuple[TypeEnv, bool]]
    _apply_named_custom_type_effects: Callable[..., tuple[TypeEnv, bool]]


class BuiltinMethodEffects:
    """Apply builtin method receiver mutation and dictionary effects."""

    def _apply_method_call_effects_named(
        self: _BuiltinMethodEffectsHost,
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
        return apply_method_call_effects_named(
            self,
            expr,
            positional_exprs,
            kwarg_exprs,
            args,
            kwargs,
            env,
            call_site=call_site,
            stop_iteration_only=stop_iteration_only,
        )

    def _apply_named_custom_type_effects(
        self: _BuiltinMethodEffectsHost,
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
        return apply_named_custom_type_effects(
            self,
            typ,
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

    def _apply_named_builtin_type_effects(
        self: _BuiltinMethodEffectsHost,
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
        return apply_named_builtin_type_effects(
            self,
            expr,
            positional_exprs,
            kwarg_exprs,
            member_receiver,
            args,
            kwargs,
            env,
            call_site=call_site,
            stop_iteration_only=stop_iteration_only,
        )

    def _apply_builtin_mutation_effects(
        self: _BuiltinMethodEffectsHost,
        expr: MethodCall,
        member_arg_exprs: tuple[Expr, ...],
        member_receiver: AbstractValue,
        member_builtin_args: list[AbstractValue],
        env: TypeEnv,
        *,
        call_site: str | None,
    ) -> TypeEnv:
        """Apply receiver, parameter, and static fact effects for a regular mutating builtin."""

        # Cross-responsibility host contract.
        field_assignment_root_name = self._field_assignment_root_name  # pyright: ignore[reportPrivateUsage]
        # Cross-responsibility host contract.
        record_param_mutation = self._record_param_mutation  # pyright: ignore[reportPrivateUsage]
        # Cross-responsibility host contract.
        list_sort_key_reverse_args = self._list_sort_key_reverse_args  # pyright: ignore[reportPrivateUsage]
        # Cross-responsibility host contract.
        apply_bool_like_value_effects = self._apply_bool_like_value_effects  # pyright: ignore[reportPrivateUsage]
        # Cross-responsibility host contract.
        arg_expr_for_value_slot = self._arg_expr_for_value_slot  # pyright: ignore[reportPrivateUsage]
        # Cross-responsibility host contract.
        apply_iterable_consumption = (
            self._apply_builtin_method_iterable_consumption_effects  # pyright: ignore[reportPrivateUsage]  # Cross-responsibility
        )
        # Cross-responsibility host contract.
        apply_sort_key_callback = self._apply_sort_key_callback_effects  # pyright: ignore[reportPrivateUsage]
        # Cross-responsibility host contract.
        clear_static_container_facts = self._clear_static_container_facts  # pyright: ignore[reportPrivateUsage]
        # Cross-responsibility host contract.
        builtin_mutation_written_values = self._builtin_mutation_written_values  # pyright: ignore[reportPrivateUsage]
        # Cross-responsibility host contract.
        update_static_builtin_method_fact = self._update_static_builtin_method_fact  # pyright: ignore[reportPrivateUsage]

        root_name = field_assignment_root_name(expr.receiver)
        if root_name is not None:
            record_param_mutation(root_name)
        branch = env
        if expr.method_name == "sort":
            _, reverse = list_sort_key_reverse_args(member_builtin_args)
            if reverse is not None:
                branch = apply_bool_like_value_effects(
                    arg_expr_for_value_slot(
                        member_builtin_args, member_arg_exprs, reverse
                    ),
                    reverse,
                    branch,
                    call_site=f"{call_site}:reverse",
                )
        branch = branch.invalidate_value_fields(member_receiver)
        branch = apply_iterable_consumption(
            expr.method_name,
            member_arg_exprs,
            member_receiver,
            member_builtin_args,
            branch,
        )
        if expr.method_name == "sort":
            key, _ = list_sort_key_reverse_args(member_builtin_args)
            branch = apply_sort_key_callback(
                "list.sort",
                key,
                member_receiver,
                branch,
                call_site=call_site,
            )
        branch = clear_static_container_facts(
            expr.receiver,
            member_receiver,
            branch,
            extra_values=builtin_mutation_written_values(
                expr.method_name, member_builtin_args
            ),
        )
        return update_static_builtin_method_fact(
            expr,
            member_receiver,
            member_builtin_args,
            branch,
        )

    def _builtin_method_mutates_receiver(
        self: _BuiltinMethodEffectsHost, name: str, receiver: AbstractValue
    ) -> bool:
        if receiver.type_set.is_top:
            return False
        for typ in receiver.type_set.members:
            if typ.kind == TypeKind.LIST and name in {
                "append",
                "extend",
                "insert",
                "remove",
                "pop",
                "reverse",
                "sort",
                "clear",
            }:
                return True
            if typ.kind == TypeKind.DICT and name in {
                "update",
                "remove",
                "pop",
                "popitem",
                "setdefault",
                "clear",
            }:
                return True
            if typ.kind == TypeKind.SET and name in {
                "add",
                "update",
                "intersection_update",
                "difference_update",
                "symmetric_difference_update",
                "remove",
                "discard",
                "pop",
                "clear",
            }:
                return True
        return False

    def _builtin_mutation_written_values(
        self: _BuiltinMethodEffectsHost, name: str, args: list[AbstractValue]
    ) -> tuple[AbstractValue, ...]:
        if (
            name in {"append", "extend", "add", "symmetric_difference_update"}
            and len(args) == 1
        ):
            return (args[0],)
        if name == "update":
            return tuple(args)
        if name == "insert" and len(args) == 2:
            return (args[1],)
        if name == "setdefault":
            if len(args) == 2:
                return (args[1],)
            if len(args) == 1:
                return (
                    AbstractValue.of_type(
                        "NoneType", const_value=None, origin="dict.setdefault default"
                    ),
                )
        return ()

    def _dict_receiver_key_value_types(
        self: _BuiltinMethodEffectsHost, receiver: AbstractValue, typ: TypeKey
    ) -> tuple[TypeKey, TypeKey]:
        if receiver.storage_type is not None:
            storage = parse_type(receiver.storage_type)
            if storage.kind == TypeKind.DICT and len(storage.args) == 2:
                return storage.args[0], storage.args[1]
        return typ.args[0], typ.args[1]

    def _dict_update_source_key_value_types(
        self: _BuiltinMethodEffectsHost,
        source: AbstractValue,
        member: TypeKey,
    ) -> tuple[TypeKey, TypeKey] | None:
        # Cross-responsibility host contract.
        dict_constructor_pair_type = self._dict_constructor_pair_type  # pyright: ignore[reportPrivateUsage]
        if source.storage_type is not None:
            storage = parse_type(source.storage_type)
            if storage.kind == TypeKind.DICT and len(storage.args) == 2:
                return storage.args[0], storage.args[1]
            pair_type = dict_constructor_pair_type(storage)
            if pair_type is not None:
                return pair_type
        if member.kind == TypeKind.DICT and len(member.args) == 2:
            return member.args[0], member.args[1]
        return dict_constructor_pair_type(member)
