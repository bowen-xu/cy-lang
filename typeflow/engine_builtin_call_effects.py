"""TypeFlow builtin call effect responsibilities."""

from __future__ import annotations

__all__ = ["BuiltinCallEffects"]

from collections.abc import Callable
from typing import Protocol

from typeflow.domain import (
    AbstractValue,
    TypeEnv,
)
from typeflow.engine_model import TypeFlowError
from typeflow.functions import FunctionDef, FunctionKey, FunctionSummary
from typeflow.model import (
    Expr,
    Literal,
)
from typeflow.policy import TypeFlowPolicy


class _BuiltinCallEffectsHost(Protocol):
    """Minimal host collaboration contract required for applying builtin call effects."""

    policy: TypeFlowPolicy
    functions: dict[str, list[FunctionDef]]
    _summaries: dict[FunctionKey, FunctionSummary]
    max_variant_members: int
    _resolve_function_lookup: Callable[[str], str | None]
    _type_object_call_target: Callable[..., AbstractValue | None]
    _apply_type_object_call_effects_named: Callable[..., TypeEnv]
    _apply_unknown_external_call_effects: Callable[..., TypeEnv]
    _complete_call_args: Callable[..., list[AbstractValue] | None]
    _complete_call_exprs: Callable[..., tuple[Expr | None, ...] | None]
    _function_call_narrowed_candidates: Callable[..., tuple[list[AbstractValue], ...]]
    _specialize_function: Callable[[FunctionDef, list[AbstractValue]], FunctionDef]
    _record_generic_specialization: Callable[..., None]
    _function_may_raise_stop_iteration: Callable[[FunctionDef], bool]
    _function_key: Callable[[FunctionDef, list[AbstractValue]], FunctionKey]
    _infer_function_candidate: Callable[..., AbstractValue]
    _apply_summary_effects: Callable[..., TypeEnv]
    _read_ref_like_value: Callable[..., AbstractValue]
    _apply_sequence_len_effects: Callable[..., TypeEnv]
    _apply_iterator_next_effects: Callable[..., TypeEnv]
    _dunder_backed_builtin_method_name: Callable[[str], str | None]
    _apply_dunder_backed_builtin_call_effects: Callable[..., TypeEnv]
    _sorted_key_reverse_args: Callable[
        ..., tuple[AbstractValue, AbstractValue | None, AbstractValue | None]
    ]
    _arg_expr_for_value_slot: Callable[..., Expr]
    _apply_bool_like_stop_prefix_and_normal_effects: Callable[
        ..., tuple[TypeEnv, TypeEnv]
    ]
    _apply_bool_like_value_effects: Callable[..., TypeEnv]
    _iterable_consumption_may_raise_stop_iteration: Callable[..., bool]
    _apply_iterable_consumption_effects: Callable[..., TypeEnv]
    _sort_key_callback_may_raise_stop_iteration: Callable[..., bool]
    _apply_sort_key_callback_effects: Callable[..., TypeEnv]
    _min_max_call_parts: Callable[
        ...,
        tuple[
            list[AbstractValue],
            AbstractValue | None,
            AbstractValue | None,
            bool,
        ],
    ]
    _apply_min_max_key_callback_effects: Callable[..., TypeEnv]
    _zip_call_parts: Callable[..., tuple[list[AbstractValue], AbstractValue | None]]
    _apply_iterable_bool_reduction_effects: Callable[..., TypeEnv]
    _builtin_consumed_iterable_indices: Callable[..., tuple[int, ...]]
    _apply_iterable_consumption_stop_prefix_and_normal_effects: Callable[
        ..., tuple[TypeEnv, TypeEnv]
    ]
    _apply_sorted_builtin_call_effects: Callable[..., TypeEnv]
    _apply_min_max_builtin_call_effects: Callable[..., TypeEnv]
    _apply_consumed_builtin_call_effects: Callable[..., TypeEnv | None]
    _mark_param_child_delete_fact: Callable[..., TypeEnv]
    _mark_region_deleted: Callable[..., TypeEnv]
    _print_call_parts: Callable[
        ...,
        tuple[list[AbstractValue], AbstractValue | None, AbstractValue | None],
    ]
    _dunder_backed_builtin_value_may_raise_stop_iteration: Callable[..., bool]
    _apply_call_effects: Callable[..., TypeEnv]
    _apply_builtin_call_effects: Callable[..., TypeEnv | None]
    _apply_builtin_named_effects: Callable[..., TypeEnv | None]
    _apply_builtin_cleanup_effects: Callable[..., TypeEnv | None]
    _apply_print_call_effects: Callable[..., TypeEnv]


class BuiltinCallEffects:
    """Apply ownership/effect changes for regular and builtin calls."""

    def _apply_call_effects(
        self: _BuiltinCallEffectsHost,
        name: str,
        arg_exprs: tuple[Expr, ...],
        args: list[AbstractValue],
        env: TypeEnv,
        *,
        call_site: str | None = None,
        stop_iteration_only: bool = False,
    ) -> TypeEnv:
        apply_builtin_call_effects = (
            # Cross-responsibility host contract.
            self._apply_builtin_call_effects  # pyright: ignore[reportPrivateUsage]
        )
        resolve_function_lookup = (
            # Cross-responsibility host contract.
            self._resolve_function_lookup  # pyright: ignore[reportPrivateUsage]
        )
        type_object_call_target = (
            # Cross-responsibility host contract.
            self._type_object_call_target  # pyright: ignore[reportPrivateUsage]
        )
        apply_type_object_call_effects_named = (
            # Cross-responsibility host contract.
            self._apply_type_object_call_effects_named  # pyright: ignore[reportPrivateUsage]
        )
        apply_unknown_external_call_effects = (
            # Cross-responsibility host contract.
            self._apply_unknown_external_call_effects  # pyright: ignore[reportPrivateUsage]
        )
        complete_call_args = (
            # Cross-responsibility host contract.
            self._complete_call_args  # pyright: ignore[reportPrivateUsage]
        )
        complete_call_exprs = (
            # Cross-responsibility host contract.
            self._complete_call_exprs  # pyright: ignore[reportPrivateUsage]
        )
        function_call_narrowed_candidates = (
            # Cross-responsibility host contract.
            self._function_call_narrowed_candidates  # pyright: ignore[reportPrivateUsage]
        )
        specialize_function = (
            # Cross-responsibility host contract.
            self._specialize_function  # pyright: ignore[reportPrivateUsage]
        )
        record_generic_specialization = (
            # Cross-responsibility host contract.
            self._record_generic_specialization  # pyright: ignore[reportPrivateUsage]
        )
        function_may_raise_stop_iteration = (
            # Cross-responsibility host contract.
            self._function_may_raise_stop_iteration  # pyright: ignore[reportPrivateUsage]
        )
        function_key = (
            # Cross-responsibility host contract.
            self._function_key  # pyright: ignore[reportPrivateUsage]
        )
        summaries = (
            # Cross-responsibility host contract.
            self._summaries  # pyright: ignore[reportPrivateUsage]
        )
        infer_function_candidate = (
            # Cross-responsibility host contract.
            self._infer_function_candidate  # pyright: ignore[reportPrivateUsage]
        )
        apply_summary_effects = (
            # Cross-responsibility host contract.
            self._apply_summary_effects  # pyright: ignore[reportPrivateUsage]
        )
        builtin_effect = apply_builtin_call_effects(
            name,
            arg_exprs,
            args,
            env,
            call_site=call_site,
            stop_iteration_only=stop_iteration_only,
        )
        if builtin_effect is not None:
            return builtin_effect
        if name == "len":
            return env
        lookup_name = resolve_function_lookup(name)
        if lookup_name is None:
            type_object = type_object_call_target(name, env)
            if type_object is not None:
                return apply_type_object_call_effects_named(
                    name,
                    type_object,
                    arg_exprs,
                    (),
                    args,
                    (),
                    env,
                    call_site=call_site,
                    stop_iteration_only=stop_iteration_only,
                )
            if self.policy.unknown_external_calls == "allow":
                return apply_unknown_external_call_effects(arg_exprs, args, env)
            return env
        current = TypeEnv.unreachable()
        matched = False
        for function in self.functions[lookup_name]:
            ordered = complete_call_args(function.params, args, (), env)
            ordered_exprs = complete_call_exprs(function.params, arg_exprs, ())
            if ordered is None:
                continue
            for narrowed_args in function_call_narrowed_candidates(
                function, ordered, ordered_exprs, env
            ):
                specialized = specialize_function(function, narrowed_args)
                record_generic_specialization(function, specialized, narrowed_args)
                if stop_iteration_only and not function_may_raise_stop_iteration(
                    specialized
                ):
                    continue
                key = function_key(specialized, narrowed_args)
                summary = summaries.get(key)
                if summary is None:
                    _ = infer_function_candidate(function, narrowed_args)
                    summary = summaries.get(key)
                if summary is not None:
                    branch = apply_summary_effects(
                        summary,
                        ordered_exprs or arg_exprs,
                        narrowed_args,
                        env,
                        materialization_site=call_site,
                    )
                    current = current.join(branch, max_members=self.max_variant_members)
                    matched = True
        return current if matched else env

    def _apply_builtin_call_effects(
        self: _BuiltinCallEffectsHost,
        name: str,
        arg_exprs: tuple[Expr, ...],
        args: list[AbstractValue],
        env: TypeEnv,
        *,
        call_site: str | None = None,
        stop_iteration_only: bool = False,
    ) -> TypeEnv | None:
        apply_named = (
            # Cross-host
            self._apply_builtin_named_effects  # pyright: ignore[reportPrivateUsage]
        )
        named = apply_named(
            name,
            arg_exprs,
            args,
            env,
            call_site=call_site,
            stop_iteration_only=stop_iteration_only,
        )
        if named is not None:
            return named
        apply_cleanup = (
            # Cross-host
            self._apply_builtin_cleanup_effects  # pyright: ignore[reportPrivateUsage]
        )
        return apply_cleanup(
            name,
            arg_exprs,
            args,
            env,
            stop_iteration_only=stop_iteration_only,
        )

    def _apply_builtin_named_effects(
        self: _BuiltinCallEffectsHost,
        name: str,
        arg_exprs: tuple[Expr, ...],
        args: list[AbstractValue],
        env: TypeEnv,
        *,
        call_site: str | None,
        stop_iteration_only: bool,
    ) -> TypeEnv | None:
        """Apply regular builtin, dunder, and bool-reduction effects."""

        apply_sequence_len_effects = (
            # Cross-host
            self._apply_sequence_len_effects  # pyright: ignore[reportPrivateUsage]
        )
        read_ref_like_value = (
            # Cross-host
            self._read_ref_like_value  # pyright: ignore[reportPrivateUsage]
        )
        apply_iterator_next_effects = (
            # Cross-host
            self._apply_iterator_next_effects  # pyright: ignore[reportPrivateUsage]
        )
        apply_print_call_effects = (
            # Cross-host
            self._apply_print_call_effects  # pyright: ignore[reportPrivateUsage]
        )
        dunder_name = (
            # Cross-host
            self._dunder_backed_builtin_method_name  # pyright: ignore[reportPrivateUsage]
        )
        apply_dunder = (
            # Cross-host
            self._apply_dunder_backed_builtin_call_effects  # pyright: ignore[reportPrivateUsage]
        )
        apply_sorted = (
            # Cross-host
            self._apply_sorted_builtin_call_effects  # pyright: ignore[reportPrivateUsage]
        )
        apply_min_max = (
            # Cross-host
            self._apply_min_max_builtin_call_effects  # pyright: ignore[reportPrivateUsage]
        )
        zip_call_parts = (
            # Cross-host
            self._zip_call_parts  # pyright: ignore[reportPrivateUsage]
        )
        apply_bool = (
            # Cross-host
            self._apply_bool_like_value_effects  # pyright: ignore[reportPrivateUsage]
        )
        apply_reduction = (
            # Cross-host
            self._apply_iterable_bool_reduction_effects  # pyright: ignore[reportPrivateUsage]
        )
        if name == "len":
            if len(args) == 1 and arg_exprs:
                return apply_sequence_len_effects(
                    arg_exprs[0],
                    read_ref_like_value(args[0], env),
                    env,
                    stop_iteration_only=stop_iteration_only,
                )
            return env
        if name == "next":
            if len(args) in {1, 2} and arg_exprs:
                return apply_iterator_next_effects(
                    arg_exprs[0], args[0], env, stop_iteration_only=stop_iteration_only
                )
            return env
        if name == "print":
            return apply_print_call_effects(
                arg_exprs,
                args,
                env,
                call_site=call_site,
                stop_iteration_only=stop_iteration_only,
            )
        if dunder_name(name) is not None:
            return apply_dunder(
                name,
                arg_exprs,
                args,
                env,
                call_site=call_site,
                stop_iteration_only=stop_iteration_only,
            )
        if name == "sorted":
            return apply_sorted(
                arg_exprs, args, env, stop_iteration_only=stop_iteration_only
            )
        if name in {"min", "max"}:
            return apply_min_max(
                name,
                arg_exprs,
                args,
                env,
                stop_iteration_only=stop_iteration_only,
            )
        if name == "zip":
            _, strict = zip_call_parts(args)
            if strict is None:
                return env
            strict_expr = arg_exprs[-1] if arg_exprs else Literal(0)
            return apply_bool(
                strict_expr,
                strict,
                env,
                call_site=f"{call_site or 'zip'}:strict",
                stop_iteration_only=stop_iteration_only,
            )
        if name in {"all", "any"} and len(args) == 1 and arg_exprs:
            return apply_reduction(
                name,
                arg_exprs[0],
                read_ref_like_value(args[0], env),
                env,
                stop_iteration_only=stop_iteration_only,
            )
        return None

    def _apply_builtin_cleanup_effects(
        self: _BuiltinCallEffectsHost,
        name: str,
        arg_exprs: tuple[Expr, ...],
        args: list[AbstractValue],
        env: TypeEnv,
        *,
        stop_iteration_only: bool,
    ) -> TypeEnv | None:
        """Apply iterable consumption and dealloc cleanup effects."""

        consumed_indices = (
            # Cross-host
            self._builtin_consumed_iterable_indices  # pyright: ignore[reportPrivateUsage]
        )
        apply_consumed = (
            # Cross-host
            self._apply_consumed_builtin_call_effects  # pyright: ignore[reportPrivateUsage]
        )
        mark_param_delete = (
            # Cross-host
            self._mark_param_child_delete_fact  # pyright: ignore[reportPrivateUsage]
        )
        mark_region = (
            # Cross-host
            self._mark_region_deleted  # pyright: ignore[reportPrivateUsage]
        )
        consumed = consumed_indices(name, args)
        if consumed:
            return apply_consumed(
                consumed,
                arg_exprs,
                args,
                env,
                stop_iteration_only=stop_iteration_only,
            )
        if name != "dealloc":
            return None
        if len(args) != 1 or len(arg_exprs) != 1:
            return env
        value = args[0]
        current = mark_param_delete(arg_exprs[0], env)
        return current if not value.object_ids else mark_region(value, current)

    def _apply_sorted_builtin_call_effects(
        self: _BuiltinCallEffectsHost,
        arg_exprs: tuple[Expr, ...],
        args: list[AbstractValue],
        env: TypeEnv,
        *,
        stop_iteration_only: bool,
    ) -> TypeEnv:
        """Apply iterable, reverse, and key callback effects for sorted."""
        sorted_key_reverse_args = (
            # Cross-responsibility host contract.
            self._sorted_key_reverse_args  # pyright: ignore[reportPrivateUsage]
        )
        arg_expr_for_value_slot = (
            # Cross-responsibility host contract.
            self._arg_expr_for_value_slot  # pyright: ignore[reportPrivateUsage]
        )
        apply_bool_like_stop_prefix_and_normal_effects = (
            # Cross-responsibility host contract.
            self._apply_bool_like_stop_prefix_and_normal_effects  # pyright: ignore[reportPrivateUsage]
        )
        apply_bool_like_value_effects = (
            # Cross-responsibility host contract.
            self._apply_bool_like_value_effects  # pyright: ignore[reportPrivateUsage]
        )
        read_ref_like_value = (
            # Cross-responsibility host contract.
            self._read_ref_like_value  # pyright: ignore[reportPrivateUsage]
        )
        iterable_consumption_may_raise_stop_iteration = (
            # Cross-responsibility host contract.
            self._iterable_consumption_may_raise_stop_iteration  # pyright: ignore[reportPrivateUsage]
        )
        apply_iterable_consumption_effects = (
            # Cross-responsibility host contract.
            self._apply_iterable_consumption_effects  # pyright: ignore[reportPrivateUsage]
        )
        sort_key_callback_may_raise_stop_iteration = (
            # Cross-responsibility host contract.
            self._sort_key_callback_may_raise_stop_iteration  # pyright: ignore[reportPrivateUsage]
        )
        apply_sort_key_callback_effects = (
            # Cross-responsibility host contract.
            self._apply_sort_key_callback_effects  # pyright: ignore[reportPrivateUsage]
        )
        try:
            iterable, key, reverse = sorted_key_reverse_args(args)
        except TypeFlowError:
            return env
        current = env
        if reverse is not None:
            reverse_expr = arg_expr_for_value_slot(args, arg_exprs, reverse)
            if stop_iteration_only:
                branch, current = apply_bool_like_stop_prefix_and_normal_effects(
                    reverse_expr,
                    reverse,
                    current,
                    call_site="sorted:reverse",
                )
            else:
                branch = TypeEnv.unreachable()
                current = apply_bool_like_value_effects(
                    reverse_expr,
                    reverse,
                    current,
                    call_site="sorted:reverse",
                )
        else:
            branch = TypeEnv.unreachable()
        if arg_exprs:
            iterable_value = read_ref_like_value(iterable, current)
            if stop_iteration_only and iterable_consumption_may_raise_stop_iteration(
                iterable_value, current
            ):
                branch = branch.join(
                    apply_iterable_consumption_effects(
                        arg_exprs[0],
                        iterable_value,
                        current,
                        stop_iteration_only=True,
                    ),
                    max_members=self.max_variant_members,
                )
            current = apply_iterable_consumption_effects(
                arg_exprs[0], iterable_value, current
            )
        if stop_iteration_only:
            iterable_value = read_ref_like_value(iterable, current)
            if sort_key_callback_may_raise_stop_iteration(
                "sorted", key, iterable_value, current
            ):
                branch = branch.join(
                    apply_sort_key_callback_effects(
                        "sorted",
                        key,
                        iterable_value,
                        current,
                        call_site="sorted:key",
                        stop_iteration_only=True,
                    ),
                    max_members=self.max_variant_members,
                )
            return branch if branch.reachable else env
        return apply_sort_key_callback_effects(
            "sorted",
            key,
            read_ref_like_value(iterable, current),
            current,
            call_site="sorted:key",
        )

    def _apply_min_max_builtin_call_effects(
        self: _BuiltinCallEffectsHost,
        name: str,
        arg_exprs: tuple[Expr, ...],
        args: list[AbstractValue],
        env: TypeEnv,
        *,
        stop_iteration_only: bool,
    ) -> TypeEnv:
        """Apply iterable and key callback effects for min/max."""
        min_max_call_parts = (
            # Cross-responsibility host contract.
            self._min_max_call_parts  # pyright: ignore[reportPrivateUsage]
        )
        apply_iterable_consumption_effects = (
            # Cross-responsibility host contract.
            self._apply_iterable_consumption_effects  # pyright: ignore[reportPrivateUsage]
        )
        read_ref_like_value = (
            # Cross-responsibility host contract.
            self._read_ref_like_value  # pyright: ignore[reportPrivateUsage]
        )
        apply_min_max_key_callback_effects = (
            # Cross-responsibility host contract.
            self._apply_min_max_key_callback_effects  # pyright: ignore[reportPrivateUsage]
        )
        try:
            candidates, key, _, is_single_iterable = min_max_call_parts(name, args)
        except TypeFlowError:
            return env
        current = env
        if is_single_iterable and candidates and arg_exprs:
            current = apply_iterable_consumption_effects(
                arg_exprs[0],
                read_ref_like_value(candidates[0], current),
                current,
                stop_iteration_only=stop_iteration_only,
            )
            return apply_min_max_key_callback_effects(
                name,
                key,
                [read_ref_like_value(candidates[0], current)],
                True,
                current,
                call_site=f"{name}:key",
                stop_iteration_only=stop_iteration_only,
            )
        return apply_min_max_key_callback_effects(
            name,
            key,
            candidates,
            False,
            current,
            call_site=f"{name}:key",
            stop_iteration_only=stop_iteration_only,
        )

    def _apply_consumed_builtin_call_effects(
        self: _BuiltinCallEffectsHost,
        consumed_indices: tuple[int, ...],
        arg_exprs: tuple[Expr, ...],
        args: list[AbstractValue],
        env: TypeEnv,
        *,
        stop_iteration_only: bool,
    ) -> TypeEnv:
        """Apply builtin iterable consumption effects declared by argument index."""
        apply_iterable_consumption_stop_prefix_and_normal_effects = (
            # Cross-responsibility host contract.
            self._apply_iterable_consumption_stop_prefix_and_normal_effects  # pyright: ignore[reportPrivateUsage]
        )
        read_ref_like_value = (
            # Cross-responsibility host contract.
            self._read_ref_like_value  # pyright: ignore[reportPrivateUsage]
        )
        apply_iterable_consumption_effects = (
            # Cross-responsibility host contract.
            self._apply_iterable_consumption_effects  # pyright: ignore[reportPrivateUsage]
        )
        current = env
        if stop_iteration_only:
            branch = TypeEnv.unreachable()
            for index in consumed_indices:
                if index >= len(args):
                    continue
                iterable_expr = (
                    arg_exprs[index] if index < len(arg_exprs) else Literal(index)
                )
                stopped, current = (
                    apply_iterable_consumption_stop_prefix_and_normal_effects(
                        iterable_expr,
                        read_ref_like_value(args[index], current),
                        current,
                    )
                )
                branch = branch.join(stopped, max_members=self.max_variant_members)
            return branch if branch.reachable else env
        for index in consumed_indices:
            if index >= len(args):
                continue
            iterable_expr = (
                arg_exprs[index] if index < len(arg_exprs) else Literal(index)
            )
            current = apply_iterable_consumption_effects(
                iterable_expr,
                read_ref_like_value(args[index], current),
                current,
            )
        return current

    def _apply_print_call_effects(
        self: _BuiltinCallEffectsHost,
        arg_exprs: tuple[Expr, ...],
        args: list[AbstractValue],
        env: TypeEnv,
        *,
        call_site: str | None = None,
        stop_iteration_only: bool = False,
    ) -> TypeEnv:
        print_call_parts = (
            # Cross-responsibility host contract.
            self._print_call_parts  # pyright: ignore[reportPrivateUsage]
        )
        dunder_backed_builtin_value_may_raise_stop_iteration = (
            # Cross-responsibility host contract.
            self._dunder_backed_builtin_value_may_raise_stop_iteration  # pyright: ignore[reportPrivateUsage]
        )
        apply_dunder_backed_builtin_call_effects = (
            # Cross-responsibility host contract.
            self._apply_dunder_backed_builtin_call_effects  # pyright: ignore[reportPrivateUsage]
        )
        ordinary_args, _, _ = print_call_parts(args)
        ordinary_exprs = arg_exprs[: len(ordinary_args)]
        if stop_iteration_only:
            stopped = TypeEnv.unreachable()
            current = env
            for index, (arg_expr, arg) in enumerate(
                zip(ordinary_exprs, ordinary_args, strict=True)
            ):
                if dunder_backed_builtin_value_may_raise_stop_iteration(
                    "str", arg, current
                ):
                    stopped = stopped.join(
                        apply_dunder_backed_builtin_call_effects(
                            "str",
                            (arg_expr,),
                            [arg],
                            current,
                            call_site=f"{call_site or 'print'}:arg{index}",
                            stop_iteration_only=True,
                        ),
                        max_members=self.max_variant_members,
                    )
                current = apply_dunder_backed_builtin_call_effects(
                    "str",
                    (arg_expr,),
                    [arg],
                    current,
                    call_site=f"{call_site or 'print'}:arg{index}",
                )
            return stopped if stopped.reachable else env
        current = env
        for index, (arg_expr, arg) in enumerate(
            zip(ordinary_exprs, ordinary_args, strict=True)
        ):
            current = apply_dunder_backed_builtin_call_effects(
                "str",
                (arg_expr,),
                [arg],
                current,
                call_site=f"{call_site or 'print'}:arg{index}",
            )
        return current
