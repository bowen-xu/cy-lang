"""TypeFlow StopIteration builtin-call responsibilities."""

from __future__ import annotations

__all__ = ["StopIterationCalls"]

from collections.abc import Callable
from typing import Protocol

from typeflow.classes import ClassDef
from typeflow.domain import (
    AbstractValue,
    TypeEnv,
    TypeSet,
)
from typeflow.engine_model import TypeFlowError
from typeflow.functions import FunctionDef, FunctionKey, FunctionSummary
from typeflow.model import (
    Call,
    Expr,
    Literal,
)
from typeflow.types import TypeKey, TypeKind


class _StopIterationCallsHost(Protocol):
    """builtin/iterator call 的 StopIteration 风险与 effect 协作契约。"""

    max_variant_members: int
    _summaries: dict[FunctionKey, FunctionSummary]
    _dunder_backed_builtin_method_name: Callable[[str], str | None]
    _dunder_backed_builtin_needs_method: Callable[[str, TypeKey], bool]
    _dunder_backed_builtin_value_may_raise_stop_iteration: Callable[..., bool]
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
    _normalize_builtin_call_kwargs: Callable[..., list[AbstractValue] | None]
    _normalize_builtin_call_expr_kwargs: Callable[..., list[Expr] | None]
    _read_cref_value: Callable[..., AbstractValue]
    _binop_candidate_types: Callable[..., tuple[TypeKey, ...]]
    _operator_methods_may_raise_stop_iteration: Callable[..., bool]
    _apply_dunder_backed_builtin_call_effects: Callable[..., TypeEnv]
    _print_call_parts: Callable[
        ...,
        tuple[list[AbstractValue], AbstractValue | None, AbstractValue | None],
    ]
    _builtin_consumed_iterable_indices: Callable[..., tuple[int, ...]]
    _zip_call_parts: Callable[..., tuple[list[AbstractValue], AbstractValue | None]]
    _iterable_bool_reduction_may_raise_stop_iteration: Callable[..., bool]
    _iterable_consumption_may_raise_stop_iteration: Callable[..., bool]
    _apply_bool_like_value_effects: Callable[..., TypeEnv]
    _apply_iterable_consumption_effects: Callable[..., TypeEnv]
    _min_max_call_parts: Callable[
        ...,
        tuple[list[AbstractValue], AbstractValue | None, AbstractValue | None, bool],
    ]
    _min_max_key_callback_may_raise_stop_iteration: Callable[..., bool]
    _sort_key_callback_may_raise_stop_iteration: Callable[..., bool]
    _sorted_key_reverse_args: Callable[
        ..., tuple[AbstractValue, AbstractValue | None, AbstractValue | None]
    ]
    _iter_element_value_from_storage: Callable[..., AbstractValue]
    _lazy_iterator_static_bool_reduction_plans: Callable[
        ..., tuple[tuple[int, bool], ...]
    ]
    _static_iter_entries: Callable[..., tuple[AbstractValue, ...] | None]
    _static_iterable_entries: Callable[..., tuple[AbstractValue, ...] | None]
    _is_builtin_iterable_type: Callable[..., bool]
    _is_ref_like_type: Callable[..., bool]
    _read_ref_like_value: Callable[..., AbstractValue]
    _iterator_iter_may_raise_stop_iteration: Callable[..., bool]
    _iterator_next_may_raise_stop_iteration: Callable[..., bool]
    _lazy_iterator_effect_may_raise_stop_iteration: Callable[..., bool]
    _sequence_protocol_element_type_set: Callable[..., TypeSet | None]
    _sequence_len_may_raise_stop_iteration: Callable[..., bool]
    _sequence_getitem_may_raise_stop_iteration: Callable[..., bool]
    _iterator_protocol_iter_value: Callable[..., AbstractValue | None]
    _dispatch_classes_for_type: Callable[..., tuple[ClassDef, ...]]
    _function_may_raise_stop_iteration: Callable[[FunctionDef], bool]
    _lookup_methods: Callable[..., tuple[FunctionDef, ...]]
    _prepare_method_call: Callable[
        ..., tuple[FunctionDef, AbstractValue, list[AbstractValue]] | None
    ]
    _static_iter_len_value: Callable[..., int | None]
    _static_iter_prefix_entries: Callable[..., tuple[AbstractValue, ...] | None]
    _apply_iterator_iter_effects: Callable[..., TypeEnv]
    _apply_sequence_len_effects: Callable[..., TypeEnv]
    _apply_lazy_iterator_next_effects: Callable[..., TypeEnv]
    _apply_lazy_iterator_effect: Callable[..., TypeEnv]
    _apply_lazy_iterator_effect_batch: Callable[..., TypeEnv]
    _lazy_iterator_current_arg_group_batch: Callable[
        ..., tuple[tuple[AbstractValue, ...], ...]
    ]
    _arg_storage_signature: Callable[..., tuple[str, ...]]
    _solve_method_summary: Callable[..., AbstractValue]
    _apply_summary_effects: Callable[..., TypeEnv]

    _dunder_backed_builtin_call_may_raise_stop_iteration: Callable[..., bool]
    _print_call_may_raise_stop_iteration: Callable[..., bool]
    _builtin_iterable_consumption_call_may_raise_stop_iteration: Callable[..., bool]
    _apply_lazy_iterator_next_effect: Callable[..., TypeEnv]
    _lazy_iterator_next_may_raise_stop_iteration: Callable[..., bool]


class StopIterationCalls:
    """分析 builtin/iterator call 的 StopIteration 和 prefix effects。"""

    def _dunder_backed_builtin_call_may_raise_stop_iteration(
        self: _StopIterationCallsHost, expr: Call, env: TypeEnv | None
    ) -> bool:
        method_name = self._dunder_backed_builtin_method_name(expr.name)
        if method_name is None:
            return False
        if env is None:
            return True
        current = env
        try:
            args, _, kwargs, _, current = self._infer_call_parts_for_statement(
                expr.args,
                expr.kwargs,
                expr.kwarg_unpacks,
                current,
            )
            ordered = (
                self._normalize_builtin_call_kwargs(expr.name, args, kwargs)
                if kwargs
                else args
            )
        except TypeFlowError:
            return False
        if ordered is None or len(ordered) != 1:
            return False
        value = self._read_cref_value(ordered[0], current)
        if value.type_set.is_top:
            return False
        for member in value.type_set.members:
            for operand_type in self._binop_candidate_types(member):
                if not self._dunder_backed_builtin_needs_method(
                    expr.name, operand_type
                ):
                    continue
                if self._operator_methods_may_raise_stop_iteration(
                    (method_name,),
                    value.with_type_set(
                        TypeSet.of(operand_type), origin=f"{expr.name} receiver"
                    ),
                    None,
                ):
                    return True
        return False

    def _print_call_may_raise_stop_iteration(
        self: _StopIterationCallsHost, expr: Call, env: TypeEnv | None
    ) -> bool:
        if expr.name != "print":
            return False
        if env is None:
            return True
        current = env
        try:
            args, _, kwargs, _, current = self._infer_call_parts_for_statement(
                expr.args,
                expr.kwargs,
                expr.kwarg_unpacks,
                current,
            )
            ordered = (
                self._normalize_builtin_call_kwargs("print", args, kwargs)
                if kwargs
                else args
            )
        except TypeFlowError:
            return False
        if ordered is None:
            return False
        ordinary_args, _, _ = self._print_call_parts(ordered)
        for arg in ordinary_args:
            if self._dunder_backed_builtin_value_may_raise_stop_iteration(
                "str", arg, current
            ):
                return True
            current = self._apply_dunder_backed_builtin_call_effects(
                "str", (Literal(0),), [arg], current
            )
        return False

    def _builtin_iterable_consumption_call_may_raise_stop_iteration(
        self: _StopIterationCallsHost, expr: Call, env: TypeEnv | None
    ) -> bool:
        current = env or TypeEnv()
        try:
            args, arg_exprs, kwargs, kwarg_exprs, current = (
                self._infer_call_parts_for_statement(
                    expr.args,
                    expr.kwargs,
                    expr.kwarg_unpacks,
                    current,
                )
            )
            ordered = (
                self._normalize_builtin_call_kwargs(expr.name, args, kwargs)
                if kwargs
                else args
            )
            ordered_exprs = (
                self._normalize_builtin_call_expr_kwargs(
                    expr.name, tuple(arg_exprs), kwarg_exprs
                )
                if kwargs
                else list(arg_exprs)
            )
        except TypeFlowError:
            return env is None
        if ordered is None or ordered_exprs is None:
            return False
        if expr.name == "zip":
            _, strict = self._zip_call_parts(ordered)
            return (
                strict is not None
                and self._dunder_backed_builtin_value_may_raise_stop_iteration(
                    "bool", strict, current
                )
            )
        if expr.name in {"all", "any"} and len(ordered) == 1:
            return self._iterable_bool_reduction_may_raise_stop_iteration(
                expr.name,
                self._read_ref_like_value(ordered[0], current),
                current,
            )
        if expr.name == "sorted":
            try:
                iterable, key, reverse = self._sorted_key_reverse_args(ordered)
            except TypeFlowError:
                return env is None
            if (
                reverse is not None
                and self._dunder_backed_builtin_value_may_raise_stop_iteration(
                    "bool", reverse, current
                )
            ):
                return True
            if reverse is not None:
                current = self._apply_bool_like_value_effects(
                    Literal(0), reverse, current
                )
            iterable = self._read_ref_like_value(iterable, current)
            if self._iterable_consumption_may_raise_stop_iteration(iterable, current):
                return True
            return self._sort_key_callback_may_raise_stop_iteration(
                "sorted", key, iterable, current
            )
        if expr.name in {"min", "max"}:
            try:
                candidates, key, _, is_single_iterable = self._min_max_call_parts(
                    expr.name, ordered
                )
            except TypeFlowError:
                return env is None
            if is_single_iterable and candidates:
                iterable = self._read_ref_like_value(candidates[0], current)
                if self._iterable_consumption_may_raise_stop_iteration(
                    iterable, current
                ):
                    return True
                return self._min_max_key_callback_may_raise_stop_iteration(
                    expr.name, key, [iterable], True, current
                )
            return self._min_max_key_callback_may_raise_stop_iteration(
                expr.name, key, candidates, False, current
            )
        for index in self._builtin_consumed_iterable_indices(expr.name, ordered):
            if index >= len(ordered):
                continue
            iterable = self._read_ref_like_value(ordered[index], current)
            if self._iterable_consumption_may_raise_stop_iteration(iterable, current):
                return True
            iterable_expr = (
                ordered_exprs[index] if index < len(ordered_exprs) else Literal(index)
            )
            current = self._apply_iterable_consumption_effects(
                iterable_expr, iterable, current
            )
        return False

    def _iterable_bool_reduction_may_raise_stop_iteration(
        self: _StopIterationCallsHost,
        name: str,
        iterable: AbstractValue,
        env: TypeEnv | None,
    ) -> bool:
        current = env or TypeEnv()
        if self._iterable_consumption_may_raise_stop_iteration(iterable, current):
            return True
        entries = self._static_iterable_entries(iterable)
        if entries is None:
            entries = self._static_iter_entries(iterable)
        if entries is not None:
            plans = self._lazy_iterator_static_bool_reduction_plans(
                name, entries, len(entries)
            )
            max_checked = max((count for count, _ in plans), default=0)
            prefix = current
            for entry in entries[:max_checked]:
                if self._dunder_backed_builtin_value_may_raise_stop_iteration(
                    "bool", entry, prefix
                ):
                    return True
                prefix = self._apply_bool_like_value_effects(Literal(0), entry, prefix)
            return False
        try:
            item = self._iter_element_value_from_storage(iterable, f"{name} item")
        except TypeFlowError:
            return env is None
        return self._dunder_backed_builtin_value_may_raise_stop_iteration(
            "bool", item, current
        )

    def _iterable_consumption_may_raise_stop_iteration(
        self: _StopIterationCallsHost,
        iterable: AbstractValue,
        env: TypeEnv | None,
    ) -> bool:
        if iterable.type_set.is_top:
            return True
        if iterable.lazy_iterator_effects:
            return any(
                self._lazy_iterator_effect_may_raise_stop_iteration(effect, env)
                for effect in iterable.lazy_iterator_effects
            )
        current = env or TypeEnv()
        for iterable_type in iterable.type_set.members:
            member_iterable = iterable.with_type_set(
                TypeSet.of(iterable_type), origin="iterable consumption"
            )
            if self._is_builtin_iterable_type(iterable_type):
                continue
            if self._is_ref_like_type(iterable_type):
                inner = self._read_ref_like_value(member_iterable)
                if self._iterable_consumption_may_raise_stop_iteration(inner, current):
                    return True
                continue
            if (
                self._sequence_protocol_element_type_set(member_iterable, iterable_type)
                is not None
            ):
                index = AbstractValue.of_type(
                    "int64", origin="iterable consumption sequence index"
                )
                if self._sequence_len_may_raise_stop_iteration(
                    member_iterable, current
                ):
                    return True
                len_current = self._apply_sequence_len_effects(
                    Literal(0), member_iterable, current
                )
                if self._sequence_getitem_may_raise_stop_iteration(
                    member_iterable, index, len_current
                ):
                    return True
                continue
            iterator = self._iterator_protocol_iter_value(
                member_iterable, iterable_type
            )
            if iterator is None:
                continue
            if self._iterator_iter_may_raise_stop_iteration(
                member_iterable, iterable_type, current
            ):
                return True
            iter_current = self._apply_iterator_iter_effects(
                Literal(0), member_iterable, current
            )
            if self._iterator_next_may_raise_stop_iteration(iterator, iter_current):
                return True
        return False

    def _iterator_next_may_raise_stop_iteration(
        self: _StopIterationCallsHost,
        iterator: AbstractValue,
        env: TypeEnv | None,
    ) -> bool:
        if iterator.type_set.is_top:
            return True
        if iterator.lazy_iterator_effects:
            return self._lazy_iterator_next_may_raise_stop_iteration(iterator, env)
        current = env or TypeEnv()
        saw_applicable = False
        for typ in iterator.type_set.members:
            if typ.kind == TypeKind.ITER and typ.args:
                entries = self._static_iter_entries(iterator)
                if entries is not None:
                    if not entries:
                        return True
                    saw_applicable = True
                    continue
                prefix_entries = self._static_iter_prefix_entries(iterator)
                if prefix_entries is not None:
                    if not prefix_entries:
                        return True
                    saw_applicable = True
                    continue
                length = self._static_iter_len_value(iterator)
                if length is not None:
                    if length <= 0:
                        return True
                    saw_applicable = True
                    continue
                return True
            narrowed_iterator = iterator.with_type_set(
                TypeSet.of(typ), origin="iterator __next__ receiver"
            )
            dispatch_receiver = self._read_ref_like_value(narrowed_iterator)
            for dispatch_type in dispatch_receiver.type_set.members:
                receiver_value = dispatch_receiver.with_type_set(
                    TypeSet.of(dispatch_type), origin="iterator __next__ receiver"
                )
                for class_def in self._dispatch_classes_for_type(dispatch_type):
                    for method in self._lookup_methods(class_def, "__next__"):
                        prepared = self._prepare_method_call(
                            method, receiver_value, [], (), current, class_def=class_def
                        )
                        if prepared is None:
                            continue
                        specialized, _narrowed_receiver, _ = prepared
                        saw_applicable = True
                        if self._function_may_raise_stop_iteration(specialized):
                            return True
        return env is None and not saw_applicable

    def _apply_iterator_next_effects(
        self: _StopIterationCallsHost,
        iterator_expr: Expr,
        iterator: AbstractValue,
        env: TypeEnv,
        *,
        stop_iteration_only: bool = False,
    ) -> TypeEnv:
        if iterator.type_set.is_top:
            return env.invalidate_value_fields(iterator, preserve_possible=True)
        if iterator.lazy_iterator_effects:
            return self._apply_lazy_iterator_next_effects(
                iterator_expr,
                iterator,
                env,
                stop_iteration_only=stop_iteration_only,
            )
        current = env
        for typ in iterator.type_set.members:
            if typ.kind == TypeKind.ITER and typ.args:
                continue
            narrowed_iterator = iterator.with_type_set(
                TypeSet.of(typ), origin="iterator __next__ receiver"
            )
            dispatch_receiver = self._read_ref_like_value(narrowed_iterator)
            for dispatch_type in dispatch_receiver.type_set.members:
                receiver_value = dispatch_receiver.with_type_set(
                    TypeSet.of(dispatch_type), origin="iterator __next__ receiver"
                )
                for class_def in self._dispatch_classes_for_type(dispatch_type):
                    for method in self._lookup_methods(class_def, "__next__"):
                        prepared = self._prepare_method_call(
                            method, receiver_value, [], (), current, class_def=class_def
                        )
                        if prepared is None:
                            continue
                        specialized, narrowed_receiver, _ = prepared
                        if (
                            stop_iteration_only
                            and not self._function_may_raise_stop_iteration(specialized)
                        ):
                            continue
                        call_args = [narrowed_receiver]
                        key = FunctionKey(
                            name=f"{class_def.name}.{specialized.name}",
                            arg_storage_types=self._arg_storage_signature(call_args),
                            module=specialized.module,
                            param_signature=tuple(
                                param.annotation for param in specialized.params
                            ),
                        )
                        summary = self._summaries.get(key)
                        if summary is None:
                            self._solve_method_summary(
                                class_def, specialized, narrowed_receiver, []
                            )
                            summary = self._summaries.get(key)
                        if summary is not None:
                            current = self._apply_summary_effects(
                                summary,
                                (iterator_expr,),
                                call_args,
                                current,
                                materialization_site=f"next:{id(iterator_expr)}",
                            )
        return current

    def _lazy_iterator_next_may_raise_stop_iteration(
        self: _StopIterationCallsHost,
        iterator: AbstractValue,
        env: TypeEnv | None,
    ) -> bool:
        entries = self._static_iter_entries(iterator)
        if entries is None:
            entries = self._static_iter_prefix_entries(iterator)
        if entries is None or not entries:
            return True
        if iterator.lazy_iterator_effects:
            current = env or TypeEnv()
            for effect in iterator.lazy_iterator_effects:
                batch = self._lazy_iterator_current_arg_group_batch(effect)
                if effect.arg_group_batches:
                    if self._apply_lazy_iterator_effect_batch(
                        Literal(0),
                        effect,
                        current,
                        batch,
                        next_source=True,
                        stop_iteration_only=True,
                    ).reachable:
                        return True
                    continue
                callback_args = effect.arg_groups[0] if effect.arg_groups else None
                if self._apply_lazy_iterator_effect(
                    Literal(0),
                    effect,
                    current,
                    callback_args=callback_args,
                    next_source=True,
                    stop_iteration_only=True,
                ).reachable:
                    return True
            return False
        return self._iterable_consumption_may_raise_stop_iteration(iterator, env)

    def _apply_lazy_iterator_next_effects(
        self: _StopIterationCallsHost,
        iterator_expr: Expr,
        iterator: AbstractValue,
        env: TypeEnv,
        *,
        stop_iteration_only: bool = False,
    ) -> TypeEnv:
        current = TypeEnv.unreachable()
        for effect in iterator.lazy_iterator_effects:
            branch = self._apply_lazy_iterator_next_effect(
                iterator_expr,
                effect,
                env,
                stop_iteration_only=stop_iteration_only,
            )
            current = current.join(branch, max_members=self.max_variant_members)
        return current if current.reachable else env
