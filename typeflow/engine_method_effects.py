"""TypeFlow method call effect responsibilities."""

from __future__ import annotations

__all__ = ["MethodEffects"]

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
from typeflow.types import TypeKey


class _MethodEffectsHost(Protocol):
    """方法 effect 应用所需的 receiver、summary 与 cleanup 协作契约。"""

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
    _apply_bool_like_stop_prefix_and_normal_effects: Callable[..., tuple[TypeEnv, TypeEnv]]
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


class MethodEffects:
    """应用方法调用的 receiver、argument 和 cleanup effects。"""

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
        field_assignment_root_name = self._field_assignment_root_name  # pyright: ignore[reportPrivateUsage] 跨职责 host contract
        record_param_mutation = self._record_param_mutation  # pyright: ignore[reportPrivateUsage] 跨职责 host contract
        apply_unknown_external_call_effects = self._apply_unknown_external_call_effects  # pyright: ignore[reportPrivateUsage] 跨职责 host contract
        is_type_object_value = self._is_type_object_value  # pyright: ignore[reportPrivateUsage] 跨职责 host contract
        apply_type_object_method_call_effects = self._apply_type_object_method_call_effects  # pyright: ignore[reportPrivateUsage] 跨职责 host contract
        apply_positional_builtin_effects = self._apply_positional_builtin_effects  # pyright: ignore[reportPrivateUsage] 跨职责 host contract
        method_receiver_dispatch_types = self._method_receiver_dispatch_types  # pyright: ignore[reportPrivateUsage] 跨职责 host contract
        apply_positional_builtin_type_effects = self._apply_positional_builtin_type_effects  # pyright: ignore[reportPrivateUsage] 跨职责 host contract
        apply_positional_custom_method_effects = self._apply_positional_custom_method_effects  # pyright: ignore[reportPrivateUsage] 跨职责 host contract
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
        """应用 receiver 已确定时的 builtin method effects。"""
        infer_builtin_method = self._infer_builtin_method  # pyright: ignore[reportPrivateUsage] 跨职责 host contract
        builtin_method_mutates_receiver = self._builtin_method_mutates_receiver  # pyright: ignore[reportPrivateUsage] 跨职责 host contract
        apply_builtin_readonly_method_effects = self._apply_builtin_readonly_method_effects  # pyright: ignore[reportPrivateUsage] 跨职责 host contract
        apply_builtin_method_iterable_consumption_effects = self._apply_builtin_method_iterable_consumption_effects  # pyright: ignore[reportPrivateUsage] 跨职责 host contract
        list_sort_key_reverse_args = self._list_sort_key_reverse_args  # pyright: ignore[reportPrivateUsage] 跨职责 host contract
        arg_expr_for_value_slot = self._arg_expr_for_value_slot  # pyright: ignore[reportPrivateUsage] 跨职责 host contract
        apply_bool_like_stop_prefix_and_normal_effects = self._apply_bool_like_stop_prefix_and_normal_effects  # pyright: ignore[reportPrivateUsage] 跨职责 host contract
        sort_key_callback_may_raise_stop_iteration = self._sort_key_callback_may_raise_stop_iteration  # pyright: ignore[reportPrivateUsage] 跨职责 host contract
        apply_sort_key_callback_effects = self._apply_sort_key_callback_effects  # pyright: ignore[reportPrivateUsage] 跨职责 host contract
        field_assignment_root_name = self._field_assignment_root_name  # pyright: ignore[reportPrivateUsage] 跨职责 host contract
        record_param_mutation = self._record_param_mutation  # pyright: ignore[reportPrivateUsage] 跨职责 host contract
        apply_bool_like_value_effects = self._apply_bool_like_value_effects  # pyright: ignore[reportPrivateUsage] 跨职责 host contract
        update_static_builtin_method_fact = self._update_static_builtin_method_fact  # pyright: ignore[reportPrivateUsage] 跨职责 host contract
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
            if expr.method_name != "sort":
                return apply_builtin_method_iterable_consumption_effects(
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
                reverse_expr = arg_expr_for_value_slot(
                    args, arg_exprs[1:], reverse
                )
                reverse_branch, current = (
                    apply_bool_like_stop_prefix_and_normal_effects(
                        reverse_expr,
                        reverse,
                        current,
                        call_site=f"{call_site}:reverse",
                    )
                )
                branch = branch.join(
                    reverse_branch, max_members=self.max_variant_members
                )
            if sort_key_callback_may_raise_stop_iteration(
                "list.sort", key, receiver, current
            ):
                branch = branch.join(
                    apply_sort_key_callback_effects(
                        "list.sort",
                        key,
                        receiver,
                        current,
                        call_site=call_site,
                        stop_iteration_only=True,
                    ),
                    max_members=self.max_variant_members,
                )
            return branch if branch.reachable else env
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
        current = apply_builtin_method_iterable_consumption_effects(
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
        """应用单一 receiver type 的 builtin method effects。"""
        infer_builtin_method = self._infer_builtin_method  # pyright: ignore[reportPrivateUsage] 跨职责 host contract
        builtin_method_mutates_receiver = self._builtin_method_mutates_receiver  # pyright: ignore[reportPrivateUsage] 跨职责 host contract
        apply_builtin_method_iterable_consumption_effects = self._apply_builtin_method_iterable_consumption_effects  # pyright: ignore[reportPrivateUsage] 跨职责 host contract
        list_sort_key_reverse_args = self._list_sort_key_reverse_args  # pyright: ignore[reportPrivateUsage] 跨职责 host contract
        apply_sort_key_callback_effects = self._apply_sort_key_callback_effects  # pyright: ignore[reportPrivateUsage] 跨职责 host contract
        field_assignment_root_name = self._field_assignment_root_name  # pyright: ignore[reportPrivateUsage] 跨职责 host contract
        record_param_mutation = self._record_param_mutation  # pyright: ignore[reportPrivateUsage] 跨职责 host contract
        clear_static_container_facts = self._clear_static_container_facts  # pyright: ignore[reportPrivateUsage] 跨职责 host contract
        builtin_mutation_written_values = self._builtin_mutation_written_values  # pyright: ignore[reportPrivateUsage] 跨职责 host contract
        apply_builtin_readonly_method_effects = self._apply_builtin_readonly_method_effects  # pyright: ignore[reportPrivateUsage] 跨职责 host contract
        if infer_builtin_method(expr.method_name, receiver, args) is None:
            return TypeEnv.unreachable(), False
        if builtin_method_mutates_receiver(expr.method_name, receiver):
            if stop_iteration_only:
                branch = apply_builtin_method_iterable_consumption_effects(
                    expr.method_name,
                    arg_exprs[1:],
                    receiver,
                    args,
                    env,
                    stop_iteration_only=True,
                )
                if expr.method_name == "sort":
                    key, _ = list_sort_key_reverse_args(args)
                    branch = apply_sort_key_callback_effects(
                        "list.sort",
                        key,
                        receiver,
                        branch,
                        call_site=call_site,
                        stop_iteration_only=True,
                    )
                return branch, True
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
                extra_values=builtin_mutation_written_values(
                    expr.method_name, args
                ),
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
        """应用无 kwargs 方法调用的用户方法 summary effects。"""
        dispatch_classes_for_type = self._dispatch_classes_for_type  # pyright: ignore[reportPrivateUsage] 跨职责 host contract
        lookup_method_layers = self._lookup_method_layers  # pyright: ignore[reportPrivateUsage] 跨职责 host contract
        substitute_method_for_receiver_type = self._substitute_method_for_receiver_type  # pyright: ignore[reportPrivateUsage] 跨职责 host contract
        method_expects_receiver = self._method_expects_receiver  # pyright: ignore[reportPrivateUsage] 跨职责 host contract
        complete_call_args = self._complete_call_args  # pyright: ignore[reportPrivateUsage] 跨职责 host contract
        complete_call_exprs = self._complete_call_exprs  # pyright: ignore[reportPrivateUsage] 跨职责 host contract
        function_call_narrowed_candidates = self._function_call_narrowed_candidates  # pyright: ignore[reportPrivateUsage] 跨职责 host contract
        specialize_function = self._specialize_function  # pyright: ignore[reportPrivateUsage] 跨职责 host contract
        record_generic_specialization = self._record_generic_specialization  # pyright: ignore[reportPrivateUsage] 跨职责 host contract
        method_specialization_owner = self._method_specialization_owner  # pyright: ignore[reportPrivateUsage] 跨职责 host contract
        method_key = self._method_key  # pyright: ignore[reportPrivateUsage] 跨职责 host contract
        function_may_raise_stop_iteration = self._function_may_raise_stop_iteration  # pyright: ignore[reportPrivateUsage] 跨职责 host contract
        solve_static_method_summary = self._solve_static_method_summary  # pyright: ignore[reportPrivateUsage] 跨职责 host contract
        apply_summary_effects = self._apply_summary_effects  # pyright: ignore[reportPrivateUsage] 跨职责 host contract
        is_interface_type = self._is_interface_type  # pyright: ignore[reportPrivateUsage] 跨职责 host contract
        prepare_method_call_candidates = self._prepare_method_call_candidates  # pyright: ignore[reportPrivateUsage] 跨职责 host contract
        arg_storage_signature = self._arg_storage_signature  # pyright: ignore[reportPrivateUsage] 跨职责 host contract
        solve_method_summary = self._solve_method_summary  # pyright: ignore[reportPrivateUsage] 跨职责 host contract
        summaries = self._summaries  # pyright: ignore[reportPrivateUsage] 跨职责 host contract
        current = TypeEnv.unreachable()
        matched = False
        for class_def in dispatch_classes_for_type(typ):
            for method_owner, methods in lookup_method_layers(
                class_def, expr.method_name
            ):
                layer_matched = False
                for method in methods:
                    method = substitute_method_for_receiver_type(
                        method, typ, method_owner
                    )
                    if not method_expects_receiver(method):
                        ordered = complete_call_args(method.params, args, (), env)
                        ordered_exprs = complete_call_exprs(
                            method.params, arg_exprs[1:], ()
                        )
                        if ordered is None or ordered_exprs is None:
                            continue
                        for narrowed_args in function_call_narrowed_candidates(
                            method, ordered, ordered_exprs, env
                        ):
                            specialized = specialize_function(method, narrowed_args)
                            record_generic_specialization(
                                method,
                                specialized,
                                narrowed_args,
                                owner_name=method_specialization_owner(
                                    method_owner, method
                                ),
                            )
                            key = method_key(method_owner, specialized, narrowed_args)
                            summary = summaries.get(key)
                            if (
                                stop_iteration_only
                                and not function_may_raise_stop_iteration(specialized)
                            ):
                                continue
                            if summary is None:
                                _ = solve_static_method_summary(
                                    method_owner, specialized, narrowed_args
                                )
                                summary = summaries.get(key)
                            if summary is not None:
                                branch = apply_summary_effects(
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
                    ordered_tail = complete_call_args(
                        method.params[1:], args, (), env
                    )
                    ordered_tail_exprs = complete_call_exprs(
                        method.params[1:], arg_exprs[1:], ()
                    )
                    if ordered_tail is None or ordered_tail_exprs is None:
                        continue
                    dispatch_receiver = receiver.with_type_set(
                        TypeSet.of(typ), origin=f"method effects {typ}"
                    )
                    if is_interface_type(typ):
                        dispatch_receiver = receiver.with_type_set(
                            TypeSet.of(class_def.name),
                            origin=f"interface method effects {typ}",
                        )
                    prepared_candidates = prepare_method_call_candidates(
                        method,
                        dispatch_receiver,
                        ordered_tail,
                        ordered_tail_exprs,
                        env,
                        class_def=method_owner,
                    )
                    for specialized, narrowed_receiver, narrowed_tail in prepared_candidates:
                        call_args = [narrowed_receiver, *narrowed_tail]
                        call_exprs = (arg_exprs[0], *ordered_tail_exprs)
                        key = FunctionKey(
                            name=f"{method_owner.name}.{specialized.name}",
                            arg_storage_types=arg_storage_signature(call_args),
                            module=specialized.module,
                            param_signature=tuple(
                                param.annotation for param in specialized.params
                            ),
                        )
                        summary = summaries.get(key)
                        if stop_iteration_only and not function_may_raise_stop_iteration(
                            specialized
                        ):
                            continue
                        if summary is None:
                            _ = solve_method_summary(
                                method_owner,
                                specialized,
                                narrowed_receiver,
                                narrowed_tail,
                            )
                            summary = summaries.get(key)
                        if summary is not None:
                            branch = apply_summary_effects(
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
