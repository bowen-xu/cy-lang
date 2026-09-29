"""TypeFlow lazy-iterator callback responsibilities."""

from __future__ import annotations

from collections.abc import Callable
from typing import Protocol, cast

__all__ = ["LazyIteratorCallbacks"]

from typeflow.classes import ClassDef
from typeflow.domain import (
    AbstractValue,
    LazyIteratorEffect,
    TypeEnv,
)
from typeflow.engine_model import TypeFlowError
from typeflow.functions import FunctionDef
from typeflow.model import (
    Call,
    Expr,
    Literal,
    NewObject,
)


class _LazyIteratorCallbacksHost(Protocol):
    """声明 lazy iterator callback effects 所需的最小宿主协作面。"""

    max_variant_members: int
    functions: dict[str, tuple[FunctionDef, ...]]
    _apply_lazy_iterator_effect_batch: Callable[..., TypeEnv]
    _lazy_iterator_effect_after_pending_groups: Callable[..., LazyIteratorEffect]
    _lazy_iterator_next_may_raise_stop_iteration: Callable[..., bool]
    _iterable_consumption_may_raise_stop_iteration: Callable[..., bool]
    _apply_lazy_iterator_next_effects: Callable[..., TypeEnv]
    _apply_iterable_consumption_effects: Callable[..., TypeEnv]
    _apply_bool_like_value_prefix_stop_effects: Callable[..., TypeEnv]
    _apply_bool_like_value_sequence_effects: Callable[..., TypeEnv]
    _apply_invoke_effects: Callable[..., TypeEnv]
    _dunder_backed_builtin_value_may_raise_stop_iteration: Callable[..., bool]
    _apply_bool_like_value_effects: Callable[..., TypeEnv]
    _callable_value_may_raise_stop_iteration: Callable[..., bool]
    _resolve_import_alias_name: Callable[..., str]
    _lookup_class_by_name: Callable[..., ClassDef | None]
    _lookup_methods: Callable[..., tuple[FunctionDef, ...]]
    _canonical_class_value_name: Callable[..., str]
    _class_type_arg_bindings: Callable[..., dict[str, str]]
    _infer_call_parts_for_statement: Callable[
        ...,
        tuple[
            list[AbstractValue],
            tuple[Expr, ...],
            tuple[tuple[str, AbstractValue], ...],
            tuple[tuple[str, Expr], ...],
            TypeEnv,
        ],
    ]
    _substitute_function_annotations: Callable[..., FunctionDef]
    _complete_call_args: Callable[..., list[AbstractValue] | None]
    _complete_call_exprs: Callable[..., tuple[Expr, ...] | None]
    _prepare_method_call_candidates: Callable[
        ..., tuple[tuple[FunctionDef, AbstractValue, list[AbstractValue]], ...]
    ]
    _function_may_raise_stop_iteration: Callable[..., bool]
    _function_call_narrowed_candidates: Callable[..., tuple[list[AbstractValue], ...]]
    _specialize_function: Callable[..., FunctionDef]

    _apply_lazy_iterator_static_consumption_effect: Callable[..., TypeEnv]
    _lazy_iterator_all_arg_group_batches: Callable[
        ..., tuple[tuple[tuple[AbstractValue, ...], ...], ...]
    ]
    _apply_lazy_iterator_effect: Callable[..., TypeEnv]
    _lazy_iterator_source_may_stop: Callable[..., bool]
    _apply_lazy_iterator_source_effects: Callable[..., TypeEnv]
    _lazy_iterator_source_exprs: Callable[..., tuple[Expr, ...]]
    _apply_lazy_iterator_callback_effect: Callable[..., TypeEnv]
    _lazy_iterator_callback_arg_exprs: Callable[..., tuple[Expr, ...]]
    _lazy_iterator_effect_may_raise_stop_iteration: Callable[..., bool]
    _lazy_iterator_callback_may_raise_stop_iteration: Callable[..., bool]
    _new_object_constructor_may_raise_stop_iteration: Callable[..., bool]
    _function_call_may_raise_stop_iteration: Callable[..., bool]


class LazyIteratorCallbacks:
    """处理 lazy iterator source/callback effects 和 raise detection。"""

    def _apply_lazy_iterator_static_consumption_effect(
        self: _LazyIteratorCallbacksHost,
        iterator_expr: Expr,
        effect: LazyIteratorEffect,
        env: TypeEnv,
        *,
        stop_iteration_only: bool = False,
    ) -> TypeEnv:
        batches = self._lazy_iterator_all_arg_group_batches(effect)
        if not batches and not effect.pending_arg_groups and not effect.stop_arg_groups:
            return TypeEnv.unreachable()
        if stop_iteration_only:
            branch = TypeEnv.unreachable()
            prefix = env
            for batch in batches:
                stopped = self._apply_lazy_iterator_effect_batch(
                    iterator_expr,
                    effect,
                    prefix,
                    batch,
                    next_source=True,
                    stop_iteration_only=True,
                )
                if stopped.reachable:
                    branch = branch.join(stopped, max_members=self.max_variant_members)
                prefix = self._apply_lazy_iterator_effect_batch(
                    iterator_expr,
                    effect,
                    prefix,
                    batch,
                    next_source=True,
                )
            if effect.pending_arg_groups:
                stopped = self._apply_lazy_iterator_effect_batch(
                    iterator_expr,
                    effect,
                    prefix,
                    effect.pending_arg_groups,
                    next_source=True,
                    stop_iteration_only=True,
                )
                if stopped.reachable:
                    branch = branch.join(stopped, max_members=self.max_variant_members)
                prefix = self._apply_lazy_iterator_effect_batch(
                    iterator_expr,
                    effect,
                    prefix,
                    effect.pending_arg_groups,
                    next_source=True,
                )
                tail_stopped = self._apply_lazy_iterator_effect(
                    iterator_expr,
                    self._lazy_iterator_effect_after_pending_groups(effect),
                    prefix,
                    stop_iteration_only=True,
                )
                if tail_stopped.reachable:
                    branch = branch.join(tail_stopped, max_members=self.max_variant_members)
            if effect.stop_arg_groups:
                stopped = self._apply_lazy_iterator_effect_batch(
                    iterator_expr,
                    effect,
                    prefix,
                    effect.stop_arg_groups,
                    next_source=True,
                    stop_iteration_only=True,
                )
                if stopped.reachable:
                    branch = branch.join(stopped, max_members=self.max_variant_members)
            return branch
        current = env
        for batch in batches:
            current = self._apply_lazy_iterator_effect_batch(
                iterator_expr,
                effect,
                current,
                batch,
                next_source=True,
            )
        if effect.pending_arg_groups:
            current = self._apply_lazy_iterator_effect_batch(
                iterator_expr,
                effect,
                current,
                effect.pending_arg_groups,
                next_source=True,
            )
            current = self._apply_lazy_iterator_effect(
                iterator_expr,
                self._lazy_iterator_effect_after_pending_groups(effect),
                current,
            )
        if effect.stop_arg_groups:
            current = self._apply_lazy_iterator_effect_batch(
                iterator_expr,
                effect,
                current,
                effect.stop_arg_groups,
                next_source=True,
            )
        return current

    def _lazy_iterator_all_arg_group_batches(
        self: _LazyIteratorCallbacksHost,
        effect: LazyIteratorEffect,
    ) -> tuple[tuple[tuple[AbstractValue, ...], ...], ...]:
        if effect.arg_group_batches:
            return tuple(
                tuple(
                    tuple(cast(AbstractValue, value) for value in group)
                    for group in batch
                )
                for batch in effect.arg_group_batches
            )
        if effect.arg_groups:
            return tuple(
                (tuple(cast(AbstractValue, value) for value in group),)
                for group in effect.arg_groups
            )
        return ()

    def _apply_lazy_iterator_effect(
        self: _LazyIteratorCallbacksHost,
        iterator_expr: Expr,
        effect: LazyIteratorEffect,
        env: TypeEnv,
        *,
        callback_args: tuple[AbstractValue, ...] | None = None,
        next_source: bool = False,
        stop_iteration_only: bool = False,
    ) -> TypeEnv:
        source_exprs = self._lazy_iterator_source_exprs(effect)
        if stop_iteration_only:
            branch = TypeEnv.unreachable()
            prefix = env
            for source_expr, source_value in zip(source_exprs, effect.source_values, strict=True):
                if self._lazy_iterator_source_may_stop(
                    source_value, prefix, next_source=next_source
                ):
                    branch = branch.join(
                        self._apply_lazy_iterator_source_effects(
                            source_expr,
                            source_value,
                            prefix,
                            next_source=next_source,
                            stop_iteration_only=True,
                        ),
                        max_members=self.max_variant_members,
                    )
                prefix = self._apply_lazy_iterator_source_effects(
                    source_expr,
                    source_value,
                    prefix,
                    next_source=next_source,
                )
            if self._lazy_iterator_callback_may_raise_stop_iteration(
                effect, prefix, callback_args=callback_args
            ):
                branch = branch.join(
                    self._apply_lazy_iterator_callback_effect(
                        iterator_expr,
                        effect,
                        prefix,
                        callback_args=callback_args,
                        stop_iteration_only=True,
                    ),
                    max_members=self.max_variant_members,
                )
            return branch
        current = env
        for source_expr, source_value in zip(source_exprs, effect.source_values, strict=True):
            current = self._apply_lazy_iterator_source_effects(
                source_expr,
                source_value,
                current,
                next_source=next_source,
            )
        return self._apply_lazy_iterator_callback_effect(
            iterator_expr,
            effect,
            current,
            callback_args=callback_args,
        )

    def _lazy_iterator_source_may_stop(
        self: _LazyIteratorCallbacksHost,
        source_value: AbstractValue,
        env: TypeEnv,
        *,
        next_source: bool,
    ) -> bool:
        if next_source and source_value.lazy_iterator_effects:
            return self._lazy_iterator_next_may_raise_stop_iteration(source_value, env)
        return self._iterable_consumption_may_raise_stop_iteration(source_value, env)

    def _apply_lazy_iterator_source_effects(
        self: _LazyIteratorCallbacksHost,
        source_expr: Expr,
        source_value: AbstractValue,
        env: TypeEnv,
        *,
        next_source: bool,
        stop_iteration_only: bool = False,
    ) -> TypeEnv:
        if next_source and source_value.lazy_iterator_effects:
            return self._apply_lazy_iterator_next_effects(
                source_expr,
                source_value,
                env,
                stop_iteration_only=stop_iteration_only,
            )
        return self._apply_iterable_consumption_effects(
            source_expr,
            source_value,
            env,
            stop_iteration_only=stop_iteration_only,
        )

    def _lazy_iterator_source_exprs(
        self: _LazyIteratorCallbacksHost, effect: LazyIteratorEffect
    ) -> tuple[Expr, ...]:
        exprs = list(effect.source_exprs)
        while len(exprs) < len(effect.source_values):
            exprs.append(Literal(0))
        return tuple(
            expr if isinstance(expr, Expr) else Literal(0)
            for expr in exprs[: len(effect.source_values)]
        )

    def _apply_lazy_iterator_callback_effect(
        self: _LazyIteratorCallbacksHost,
        iterator_expr: Expr,
        effect: LazyIteratorEffect,
        env: TypeEnv,
        *,
        callback_args: tuple[AbstractValue, ...] | None = None,
        stop_iteration_only: bool = False,
    ) -> TypeEnv:
        if effect.kind == "filter_none":
            args = callback_args or effect.args
            if stop_iteration_only:
                return self._apply_bool_like_value_prefix_stop_effects(tuple(args), env)
            return self._apply_bool_like_value_sequence_effects(tuple(args), env)
        return self._apply_invoke_effects(
            effect.callback,
            self._lazy_iterator_callback_arg_exprs(effect),
            list(callback_args or effect.args),
            env,
            call_site=f"lazy:{effect.kind}:{id(iterator_expr)}",
            stop_iteration_only=stop_iteration_only,
        )

    def _lazy_iterator_callback_arg_exprs(
        self: _LazyIteratorCallbacksHost, effect: LazyIteratorEffect
    ) -> tuple[Expr, ...]:
        exprs = list(effect.arg_exprs)
        while len(exprs) < len(effect.args):
            exprs.append(Literal(len(exprs)))
        return tuple(
            expr if isinstance(expr, Expr) else Literal(index)
            for index, expr in enumerate(exprs[: len(effect.args)])
        )

    def _lazy_iterator_effect_may_raise_stop_iteration(
        self: _LazyIteratorCallbacksHost,
        effect: LazyIteratorEffect,
        env: TypeEnv | None,
    ) -> bool:
        current = env or TypeEnv()
        for source_expr, source_value in zip(
            self._lazy_iterator_source_exprs(effect), effect.source_values, strict=True
        ):
            if self._iterable_consumption_may_raise_stop_iteration(source_value, current):
                return True
            current = self._apply_iterable_consumption_effects(source_expr, source_value, current)
        return self._lazy_iterator_callback_may_raise_stop_iteration(effect, current)

    def _lazy_iterator_callback_may_raise_stop_iteration(
        self: _LazyIteratorCallbacksHost,
        effect: LazyIteratorEffect,
        env: TypeEnv | None,
        *,
        callback_args: tuple[AbstractValue, ...] | None = None,
    ) -> bool:
        if effect.kind == "filter_none":
            current = env or TypeEnv()
            for value in callback_args or effect.args:
                if self._dunder_backed_builtin_value_may_raise_stop_iteration(
                    "bool", value, current
                ):
                    return True
                current = self._apply_bool_like_value_effects(Literal(0), value, current)
            return False
        return self._callable_value_may_raise_stop_iteration(
            effect.callback,
            list(callback_args or effect.args),
            self._lazy_iterator_callback_arg_exprs(effect),
            env,
        )

    def _new_object_constructor_may_raise_stop_iteration(
        self: _LazyIteratorCallbacksHost, expr: NewObject, env: TypeEnv | None
    ) -> bool:
        class_name = self._resolve_import_alias_name(expr.class_name)
        class_def = self._lookup_class_by_name(class_name)
        if class_def is None:
            return False
        methods = self._lookup_methods(class_def, "__init__")
        if not methods:
            return False
        class_name = self._canonical_class_value_name(class_name, class_def)
        class_type_bindings = self._class_type_arg_bindings(class_name, class_def)
        current = env or TypeEnv()
        try:
            args, arg_exprs, kwargs, kwarg_exprs, current = self._infer_call_parts_for_statement(
                expr.args,
                expr.kwargs,
                expr.kwarg_unpacks,
                current,
            )
        except TypeFlowError:
            return env is None
        receiver = AbstractValue.of_type(class_name, origin=f"new {class_name}")
        saw_applicable = False
        for init in methods:
            candidate = (
                self._substitute_function_annotations(init, class_type_bindings)
                if class_type_bindings
                else init
            )
            ordered = self._complete_call_args(candidate.params[1:], args, kwargs, current)
            ordered_exprs = self._complete_call_exprs(
                candidate.params[1:], tuple(arg_exprs), kwarg_exprs
            )
            if ordered is None or ordered_exprs is None:
                continue
            prepared_candidates = self._prepare_method_call_candidates(
                candidate,
                receiver,
                ordered,
                ordered_exprs,
                current,
                class_def=class_def,
            )
            for specialized, _, _ in prepared_candidates:
                saw_applicable = True
                if self._function_may_raise_stop_iteration(specialized):
                    return True
        return env is None and not saw_applicable

    def _function_call_may_raise_stop_iteration(
        self: _LazyIteratorCallbacksHost,
        lookup_name: str,
        expr: Call,
        env: TypeEnv | None,
    ) -> bool:
        current = env or TypeEnv()
        try:
            args, arg_exprs, kwargs, kwarg_exprs, current = self._infer_call_parts_for_statement(
                expr.args,
                expr.kwargs,
                expr.kwarg_unpacks,
                current,
            )
        except TypeFlowError:
            return env is None
        saw_applicable = False
        for function in self.functions.get(lookup_name, ()):
            ordered = self._complete_call_args(function.params, args, kwargs, current)
            ordered_exprs = self._complete_call_exprs(
                function.params, tuple(arg_exprs), kwarg_exprs
            )
            if ordered is None or ordered_exprs is None:
                continue
            for narrowed_args in self._function_call_narrowed_candidates(
                function, ordered, ordered_exprs, current
            ):
                saw_applicable = True
                specialized = self._specialize_function(function, narrowed_args)
                if self._function_may_raise_stop_iteration(specialized):
                    return True
        return env is None and not saw_applicable
