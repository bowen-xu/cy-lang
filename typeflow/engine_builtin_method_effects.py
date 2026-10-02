"""TypeFlow builtin method mutation effect responsibilities."""

from __future__ import annotations

__all__ = ["BuiltinMethodEffects"]

from collections.abc import Callable
from typing import Protocol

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
from typeflow.types import (
    TypeKey,
    TypeKind,
    parse_type,
)


class _BuiltinMethodEffectsHost(Protocol):
    """builtin method effect 应用所需的最小宿主协作契约。"""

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
    _list_sort_key_reverse_args: Callable[..., tuple[AbstractValue | None, AbstractValue | None]]
    _arg_expr_for_value_slot: Callable[..., Expr]
    _apply_bool_like_stop_prefix_and_normal_effects: Callable[..., tuple[TypeEnv, TypeEnv]]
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
    """应用 builtin method receiver mutation 和 dictionary effects。"""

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
        if not kwargs:
            call_exprs = (expr.receiver, *positional_exprs)
            return self._apply_method_call_effects(
                expr,
                call_exprs,
                args,
                env,
                call_site=call_site,
                stop_iteration_only=stop_iteration_only,
            )
        receiver = args[0]
        if receiver.type_set.is_top:
            current = env.invalidate_value_fields(receiver, preserve_possible=True)
            if self.policy.unknown_external_calls == "allow":
                keyword_values = tuple(value for _, value in kwargs)
                keyword_expr_values = tuple(expr for _, expr in kwarg_exprs)
                current = self._apply_unknown_external_call_effects(
                    (*positional_exprs, *keyword_expr_values),
                    [*args[1:], *keyword_values],
                    current,
                )
            return current
        if self._is_type_object_value(receiver):
            return self._apply_type_object_method_call_effects(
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
        builtin_args = self._normalize_builtin_method_kwargs(
            expr.method_name, receiver, args[1:], kwargs
        )
        if builtin_args is not None:
            builtin_arg_exprs = self._normalize_builtin_method_expr_kwargs(
                expr.method_name,
                receiver,
                positional_exprs,
                kwarg_exprs,
            )
            return self._apply_method_call_effects(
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
        current = TypeEnv.unreachable()
        matched = False
        for typ in self._method_receiver_dispatch_types(receiver):
            member_receiver = receiver.with_type_set(
                TypeSet.of(typ), origin=f"builtin method effects {typ}"
            )
            branch, branch_matched = self._apply_named_builtin_type_effects(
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
                current = current.join(branch, max_members=self.max_variant_members)
                matched = True
                continue
            custom_branch, custom_matched = self._apply_named_custom_type_effects(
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
                current = current.join(
                    custom_branch, max_members=self.max_variant_members
                )
                matched = True
        return current if matched else env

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
        """应用单一 receiver type 的用户方法 summary effects。"""
        current = TypeEnv.unreachable()
        matched = False
        for class_def in self._dispatch_classes_for_type(typ):
            for method_owner, methods in self._lookup_method_layers(
                class_def, expr.method_name
            ):
                layer_matched = False
                for method in methods:
                    method = self._substitute_method_for_receiver_type(
                        method, typ, method_owner
                    )
                    if not self._method_expects_receiver(method):
                        ordered = self._complete_call_args(
                            method.params, args, kwargs, env
                        )
                        ordered_exprs = self._complete_call_exprs(
                            method.params, positional_exprs, kwarg_exprs
                        )
                        if ordered is None or ordered_exprs is None:
                            continue
                        for narrowed_args in self._function_call_narrowed_candidates(
                            method, ordered, ordered_exprs, env
                        ):
                            specialized = self._specialize_function(method, narrowed_args)
                            self._record_generic_specialization(
                                method,
                                specialized,
                                narrowed_args,
                                owner_name=self._method_specialization_owner(
                                    method_owner, method
                                ),
                            )
                            key = self._method_key(method_owner, specialized, narrowed_args)
                            summary = self._summaries.get(key)
                            if (
                                stop_iteration_only
                                and not self._function_may_raise_stop_iteration(specialized)
                            ):
                                continue
                            if summary is None:
                                self._solve_static_method_summary(
                                    method_owner, specialized, narrowed_args
                                )
                                summary = self._summaries.get(key)
                            if summary is not None:
                                branch = self._apply_summary_effects(
                                    summary,
                                    ordered_exprs,
                                    narrowed_args,
                                    env,
                                    materialization_site=call_site,
                                )
                                current = current.join(
                                    branch, max_members=self.max_variant_members
                                )
                                matched = True
                                layer_matched = True
                        continue
                    ordered_tail = self._complete_call_args(
                        method.params[1:], args, kwargs, env
                    )
                    ordered_tail_exprs = self._complete_call_exprs(
                        method.params[1:], positional_exprs, kwarg_exprs
                    )
                    if ordered_tail is None or ordered_tail_exprs is None:
                        continue
                    dispatch_receiver = receiver.with_type_set(
                        TypeSet.of(typ), origin=f"method effects {typ}"
                    )
                    if self._is_interface_type(typ):
                        dispatch_receiver = receiver.with_type_set(
                            TypeSet.of(class_def.name),
                            origin=f"interface method effects {typ}",
                        )
                    prepared_candidates = self._prepare_method_call_candidates(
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
                            arg_storage_types=self._arg_storage_signature(call_args),
                            module=specialized.module,
                            param_signature=tuple(
                                param.annotation for param in specialized.params
                            ),
                        )
                        summary = self._summaries.get(key)
                        if stop_iteration_only and not self._function_may_raise_stop_iteration(
                            specialized
                        ):
                            continue
                        if summary is None:
                            self._solve_method_summary(
                                method_owner,
                                specialized,
                                narrowed_receiver,
                                narrowed_tail,
                            )
                            summary = self._summaries.get(key)
                        if summary is not None:
                            branch = self._apply_summary_effects(
                                summary,
                                call_exprs,
                                call_args,
                                env,
                                materialization_site=call_site,
                            )
                            current = current.join(
                                branch, max_members=self.max_variant_members
                            )
                            matched = True
                            layer_matched = True
                if layer_matched:
                    break
        return current, matched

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
        """应用单一 receiver type 的 builtin method effects。"""
        member_builtin_args = self._normalize_builtin_method_kwargs(
            expr.method_name, member_receiver, args, kwargs
        )
        if (
            member_builtin_args is None
            or self._infer_builtin_method(
                expr.method_name, member_receiver, member_builtin_args
            )
            is None
        ):
            return TypeEnv.unreachable(), False
        member_builtin_arg_exprs = self._normalize_builtin_method_expr_kwargs(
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
        if self._builtin_method_mutates_receiver(expr.method_name, member_receiver):
            if stop_iteration_only:
                if expr.method_name == "sort":
                    key, reverse = self._list_sort_key_reverse_args(member_builtin_args)
                    branch = TypeEnv.unreachable()
                    prefix = env
                    if reverse is not None:
                        reverse_expr = self._arg_expr_for_value_slot(
                            member_builtin_args, member_arg_exprs, reverse
                        )
                        reverse_branch, prefix = (
                            self._apply_bool_like_stop_prefix_and_normal_effects(
                                reverse_expr,
                                reverse,
                                prefix,
                                call_site=f"{call_site}:reverse",
                            )
                        )
                        branch = branch.join(
                            reverse_branch, max_members=self.max_variant_members
                        )
                    if self._sort_key_callback_may_raise_stop_iteration(
                        "list.sort", key, member_receiver, prefix
                    ):
                        branch = branch.join(
                            self._apply_sort_key_callback_effects(
                                "list.sort",
                                key,
                                member_receiver,
                                prefix,
                                call_site=call_site,
                                stop_iteration_only=True,
                            ),
                            max_members=self.max_variant_members,
                        )
                else:
                    branch = self._apply_builtin_method_iterable_consumption_effects(
                        expr.method_name,
                        member_arg_exprs,
                        member_receiver,
                        member_builtin_args,
                        env,
                        stop_iteration_only=True,
                    )
                return branch, True
            branch = self._apply_builtin_mutation_effects(
                expr,
                member_arg_exprs,
                member_receiver,
                member_builtin_args,
                env,
                call_site=call_site,
            )
        else:
            branch = self._apply_builtin_readonly_method_effects(
                expr.method_name,
                expr.receiver,
                member_arg_exprs,
                member_receiver,
                member_builtin_args,
                env,
                stop_iteration_only=stop_iteration_only,
            )
        return branch, True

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
        """应用普通可变 builtin 的 receiver、参数与静态事实 effect。"""

        root_name = self._field_assignment_root_name(expr.receiver)
        if root_name is not None:
            self._record_param_mutation(root_name)
        branch = env
        if expr.method_name == "sort":
            _, reverse = self._list_sort_key_reverse_args(member_builtin_args)
            if reverse is not None:
                branch = self._apply_bool_like_value_effects(
                    self._arg_expr_for_value_slot(
                        member_builtin_args, member_arg_exprs, reverse
                    ),
                    reverse,
                    branch,
                    call_site=f"{call_site}:reverse",
                )
        branch = branch.invalidate_value_fields(member_receiver)
        branch = self._apply_builtin_method_iterable_consumption_effects(
            expr.method_name,
            member_arg_exprs,
            member_receiver,
            member_builtin_args,
            branch,
        )
        if expr.method_name == "sort":
            key, _ = self._list_sort_key_reverse_args(member_builtin_args)
            branch = self._apply_sort_key_callback_effects(
                "list.sort",
                key,
                member_receiver,
                branch,
                call_site=call_site,
            )
        branch = self._clear_static_container_facts(
            expr.receiver,
            member_receiver,
            branch,
            extra_values=self._builtin_mutation_written_values(
                expr.method_name, member_builtin_args
            ),
        )
        return self._update_static_builtin_method_fact(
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
        if name in {"append", "extend", "add", "symmetric_difference_update"} and len(args) == 1:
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
        if source.storage_type is not None:
            storage = parse_type(source.storage_type)
            if storage.kind == TypeKind.DICT and len(storage.args) == 2:
                return storage.args[0], storage.args[1]
            pair_type = self._dict_constructor_pair_type(storage)
            if pair_type is not None:
                return pair_type
        if member.kind == TypeKind.DICT and len(member.args) == 2:
            return member.args[0], member.args[1]
        return self._dict_constructor_pair_type(member)
