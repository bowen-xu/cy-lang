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
    """StopIteration risk and effect collaboration contract for builtin/iterator calls."""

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
    """Analyze StopIteration and prefix effects for builtin/iterator calls."""

    def _dunder_backed_builtin_call_may_raise_stop_iteration(
        self: _StopIterationCallsHost, expr: Call, env: TypeEnv | None
    ) -> bool:
        method_name_fn = (
            # Cross-responsibility host contract.
            self._dunder_backed_builtin_method_name  # pyright: ignore[reportPrivateUsage]
        )
        infer_parts = (
            # Cross-responsibility host contract.
            self._infer_call_parts_for_statement  # pyright: ignore[reportPrivateUsage]
        )
        normalize_kwargs = (
            # Cross-responsibility host contract.
            self._normalize_builtin_call_kwargs  # pyright: ignore[reportPrivateUsage]
        )
        read_cref = (
            # Cross-responsibility host contract.
            self._read_cref_value  # pyright: ignore[reportPrivateUsage]
        )
        candidate_types = (
            # Cross-responsibility host contract.
            self._binop_candidate_types  # pyright: ignore[reportPrivateUsage]
        )
        needs_method = (
            # Cross-responsibility host contract.
            self._dunder_backed_builtin_needs_method  # pyright: ignore[reportPrivateUsage]
        )
        methods_may_raise = (
            # Cross-responsibility host contract.
            self._operator_methods_may_raise_stop_iteration  # pyright: ignore[reportPrivateUsage]
        )
        method_name = method_name_fn(expr.name)
        if method_name is None:
            return False
        if env is None:
            return True
        current = env
        try:
            args, _, kwargs, _, current = infer_parts(
                expr.args,
                expr.kwargs,
                expr.kwarg_unpacks,
                current,
            )
            ordered = normalize_kwargs(expr.name, args, kwargs) if kwargs else args
        except TypeFlowError:
            return False
        if ordered is None or len(ordered) != 1:
            return False
        value = read_cref(ordered[0], current)
        if value.type_set.is_top:
            return False
        for member in value.type_set.members:
            for operand_type in candidate_types(member):
                if not needs_method(expr.name, operand_type):
                    continue
                if methods_may_raise(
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
        infer_parts = (
            # Cross-responsibility host contract.
            self._infer_call_parts_for_statement  # pyright: ignore[reportPrivateUsage]
        )
        normalize_kwargs = (
            # Cross-responsibility host contract.
            self._normalize_builtin_call_kwargs  # pyright: ignore[reportPrivateUsage]
        )
        print_parts = (
            # Cross-responsibility host contract.
            self._print_call_parts  # pyright: ignore[reportPrivateUsage]
        )
        value_may_raise = (
            # Cross-responsibility host contract.
            self._dunder_backed_builtin_value_may_raise_stop_iteration  # pyright: ignore[reportPrivateUsage]
        )
        apply_builtin = (
            # Cross-responsibility host contract.
            self._apply_dunder_backed_builtin_call_effects  # pyright: ignore[reportPrivateUsage]
        )
        if expr.name != "print":
            return False
        if env is None:
            return True
        current = env
        try:
            args, _, kwargs, _, current = infer_parts(
                expr.args,
                expr.kwargs,
                expr.kwarg_unpacks,
                current,
            )
            ordered = normalize_kwargs("print", args, kwargs) if kwargs else args
        except TypeFlowError:
            return False
        if ordered is None:
            return False
        ordinary_args, _, _ = print_parts(ordered)
        for arg in ordinary_args:
            if value_may_raise("str", arg, current):
                return True
            current = apply_builtin("str", (Literal(0),), [arg], current)
        return False

    def _builtin_iterable_consumption_call_may_raise_stop_iteration(
        self: _StopIterationCallsHost, expr: Call, env: TypeEnv | None
    ) -> bool:
        infer_parts = (
            # Cross-responsibility host contract.
            self._infer_call_parts_for_statement  # pyright: ignore[reportPrivateUsage]
        )
        normalize_kwargs = (
            # Cross-responsibility host contract.
            self._normalize_builtin_call_kwargs  # pyright: ignore[reportPrivateUsage]
        )
        normalize_expr_kwargs = (
            # Cross-responsibility host contract.
            self._normalize_builtin_call_expr_kwargs  # pyright: ignore[reportPrivateUsage]
        )
        zip_parts = (
            # Cross-responsibility host contract.
            self._zip_call_parts  # pyright: ignore[reportPrivateUsage]
        )
        value_may_raise = (
            # Cross-responsibility host contract.
            self._dunder_backed_builtin_value_may_raise_stop_iteration  # pyright: ignore[reportPrivateUsage]
        )
        bool_reduction_may_raise = (
            # Cross-responsibility host contract.
            self._iterable_bool_reduction_may_raise_stop_iteration  # pyright: ignore[reportPrivateUsage]
        )
        read_ref_like = (
            # Cross-responsibility host contract.
            self._read_ref_like_value  # pyright: ignore[reportPrivateUsage]
        )
        sorted_parts = (
            # Cross-responsibility host contract.
            self._sorted_key_reverse_args  # pyright: ignore[reportPrivateUsage]
        )
        apply_bool = (
            # Cross-responsibility host contract.
            self._apply_bool_like_value_effects  # pyright: ignore[reportPrivateUsage]
        )
        consumption_may_raise = (
            # Cross-responsibility host contract.
            self._iterable_consumption_may_raise_stop_iteration  # pyright: ignore[reportPrivateUsage]
        )
        sorted_key_may_raise = (
            # Cross-responsibility host contract.
            self._sort_key_callback_may_raise_stop_iteration  # pyright: ignore[reportPrivateUsage]
        )
        min_max_parts = (
            # Cross-responsibility host contract.
            self._min_max_call_parts  # pyright: ignore[reportPrivateUsage]
        )
        min_max_key_may_raise = (
            # Cross-responsibility host contract.
            self._min_max_key_callback_may_raise_stop_iteration  # pyright: ignore[reportPrivateUsage]
        )
        consumed_indices = (
            # Cross-responsibility host contract.
            self._builtin_consumed_iterable_indices  # pyright: ignore[reportPrivateUsage]
        )
        apply_consumption = (
            # Cross-responsibility host contract.
            self._apply_iterable_consumption_effects  # pyright: ignore[reportPrivateUsage]
        )
        current = env or TypeEnv()
        try:
            args, arg_exprs, kwargs, kwarg_exprs, current = infer_parts(
                expr.args,
                expr.kwargs,
                expr.kwarg_unpacks,
                current,
            )
            ordered = normalize_kwargs(expr.name, args, kwargs) if kwargs else args
            ordered_exprs = (
                normalize_expr_kwargs(expr.name, tuple(arg_exprs), kwarg_exprs)
                if kwargs
                else list(arg_exprs)
            )
        except TypeFlowError:
            return env is None
        if ordered is None or ordered_exprs is None:
            return False
        if expr.name == "zip":
            _, strict = zip_parts(ordered)
            return strict is not None and value_may_raise("bool", strict, current)
        if expr.name in {"all", "any"} and len(ordered) == 1:
            return bool_reduction_may_raise(
                expr.name,
                read_ref_like(ordered[0], current),
                current,
            )
        if expr.name == "sorted":
            try:
                iterable, key, reverse = sorted_parts(ordered)
            except TypeFlowError:
                return env is None
            if reverse is not None and value_may_raise("bool", reverse, current):
                return True
            if reverse is not None:
                current = apply_bool(Literal(0), reverse, current)
            iterable = read_ref_like(iterable, current)
            if consumption_may_raise(iterable, current):
                return True
            return sorted_key_may_raise("sorted", key, iterable, current)
        if expr.name in {"min", "max"}:
            try:
                candidates, key, _, is_single_iterable = min_max_parts(
                    expr.name, ordered
                )
            except TypeFlowError:
                return env is None
            if is_single_iterable and candidates:
                iterable = read_ref_like(candidates[0], current)
                if consumption_may_raise(iterable, current):
                    return True
                return min_max_key_may_raise(expr.name, key, [iterable], True, current)
            return min_max_key_may_raise(expr.name, key, candidates, False, current)
        for index in consumed_indices(expr.name, ordered):
            if index >= len(ordered):
                continue
            iterable = read_ref_like(ordered[index], current)
            if consumption_may_raise(iterable, current):
                return True
            iterable_expr = (
                ordered_exprs[index] if index < len(ordered_exprs) else Literal(index)
            )
            current = apply_consumption(iterable_expr, iterable, current)
        return False

    def _iterable_bool_reduction_may_raise_stop_iteration(
        self: _StopIterationCallsHost,
        name: str,
        iterable: AbstractValue,
        env: TypeEnv | None,
    ) -> bool:
        consumption_may_raise = (
            # Cross-responsibility host contract.
            self._iterable_consumption_may_raise_stop_iteration  # pyright: ignore[reportPrivateUsage]
        )
        static_iterable_entries = (
            # Cross-responsibility host contract.
            self._static_iterable_entries  # pyright: ignore[reportPrivateUsage]
        )
        static_iter_entries = (
            # Cross-responsibility host contract.
            self._static_iter_entries  # pyright: ignore[reportPrivateUsage]
        )
        reduction_plans = (
            # Cross-responsibility host contract.
            self._lazy_iterator_static_bool_reduction_plans  # pyright: ignore[reportPrivateUsage]
        )
        value_may_raise = (
            # Cross-responsibility host contract.
            self._dunder_backed_builtin_value_may_raise_stop_iteration  # pyright: ignore[reportPrivateUsage]
        )
        apply_bool = (
            # Cross-responsibility host contract.
            self._apply_bool_like_value_effects  # pyright: ignore[reportPrivateUsage]
        )
        iter_element = (
            # Cross-responsibility host contract.
            self._iter_element_value_from_storage  # pyright: ignore[reportPrivateUsage]
        )
        current = env or TypeEnv()
        if consumption_may_raise(iterable, current):
            return True
        entries = static_iterable_entries(iterable)
        if entries is None:
            entries = static_iter_entries(iterable)
        if entries is not None:
            plans = reduction_plans(name, entries, len(entries))
            max_checked = max((count for count, _ in plans), default=0)
            prefix = current
            for entry in entries[:max_checked]:
                if value_may_raise("bool", entry, prefix):
                    return True
                prefix = apply_bool(Literal(0), entry, prefix)
            return False
        try:
            item = iter_element(iterable, f"{name} item")
        except TypeFlowError:
            return env is None
        return value_may_raise("bool", item, current)

    def _iterable_consumption_may_raise_stop_iteration(
        self: _StopIterationCallsHost,
        iterable: AbstractValue,
        env: TypeEnv | None,
    ) -> bool:
        lazy_effect_may_raise = (
            # Cross-responsibility host contract.
            self._lazy_iterator_effect_may_raise_stop_iteration  # pyright: ignore[reportPrivateUsage]
        )
        is_builtin_iterable = (
            # Cross-responsibility host contract.
            self._is_builtin_iterable_type  # pyright: ignore[reportPrivateUsage]
        )
        is_ref_like = (
            # Cross-responsibility host contract.
            self._is_ref_like_type  # pyright: ignore[reportPrivateUsage]
        )
        read_ref_like = (
            # Cross-responsibility host contract.
            self._read_ref_like_value  # pyright: ignore[reportPrivateUsage]
        )
        sequence_element_set = (
            # Cross-responsibility host contract.
            self._sequence_protocol_element_type_set  # pyright: ignore[reportPrivateUsage]
        )
        sequence_len_may_raise = (
            # Cross-responsibility host contract.
            self._sequence_len_may_raise_stop_iteration  # pyright: ignore[reportPrivateUsage]
        )
        apply_sequence_len = (
            # Cross-responsibility host contract.
            self._apply_sequence_len_effects  # pyright: ignore[reportPrivateUsage]
        )
        sequence_getitem_may_raise = (
            # Cross-responsibility host contract.
            self._sequence_getitem_may_raise_stop_iteration  # pyright: ignore[reportPrivateUsage]
        )
        iterator_value = (
            # Cross-responsibility host contract.
            self._iterator_protocol_iter_value  # pyright: ignore[reportPrivateUsage]
        )
        iterator_may_raise = (
            # Cross-responsibility host contract.
            self._iterator_iter_may_raise_stop_iteration  # pyright: ignore[reportPrivateUsage]
        )
        apply_iterator = (
            # Cross-responsibility host contract.
            self._apply_iterator_iter_effects  # pyright: ignore[reportPrivateUsage]
        )
        next_may_raise = (
            # Cross-responsibility host contract.
            self._iterator_next_may_raise_stop_iteration  # pyright: ignore[reportPrivateUsage]
        )
        consumption_may_raise = (
            # Cross-responsibility host contract.
            self._iterable_consumption_may_raise_stop_iteration  # pyright: ignore[reportPrivateUsage]
        )
        if iterable.type_set.is_top:
            return True
        if iterable.lazy_iterator_effects:
            return any(
                lazy_effect_may_raise(effect, env)
                for effect in iterable.lazy_iterator_effects
            )
        current = env or TypeEnv()
        for iterable_type in iterable.type_set.members:
            member_iterable = iterable.with_type_set(
                TypeSet.of(iterable_type), origin="iterable consumption"
            )
            if is_builtin_iterable(iterable_type):
                continue
            if is_ref_like(iterable_type):
                inner = read_ref_like(member_iterable)
                if consumption_may_raise(inner, current):
                    return True
                continue
            if sequence_element_set(member_iterable, iterable_type) is not None:
                index = AbstractValue.of_type(
                    "int64", origin="iterable consumption sequence index"
                )
                if sequence_len_may_raise(member_iterable, current):
                    return True
                len_current = apply_sequence_len(Literal(0), member_iterable, current)
                if sequence_getitem_may_raise(member_iterable, index, len_current):
                    return True
                continue
            iterator = iterator_value(member_iterable, iterable_type)
            if iterator is None:
                continue
            if iterator_may_raise(member_iterable, iterable_type, current):
                return True
            iter_current = apply_iterator(Literal(0), member_iterable, current)
            if next_may_raise(iterator, iter_current):
                return True
        return False

    def _iterator_next_may_raise_stop_iteration(
        self: _StopIterationCallsHost,
        iterator: AbstractValue,
        env: TypeEnv | None,
    ) -> bool:
        lazy_next_may_raise = (
            # Cross-responsibility host contract.
            self._lazy_iterator_next_may_raise_stop_iteration  # pyright: ignore[reportPrivateUsage]
        )
        static_iter_entries = (
            # Cross-responsibility host contract.
            self._static_iter_entries  # pyright: ignore[reportPrivateUsage]
        )
        static_prefix_entries = (
            # Cross-responsibility host contract.
            self._static_iter_prefix_entries  # pyright: ignore[reportPrivateUsage]
        )
        static_len = (
            # Cross-responsibility host contract.
            self._static_iter_len_value  # pyright: ignore[reportPrivateUsage]
        )
        read_ref_like = (
            # Cross-responsibility host contract.
            self._read_ref_like_value  # pyright: ignore[reportPrivateUsage]
        )
        dispatch_classes = (
            # Cross-responsibility host contract.
            self._dispatch_classes_for_type  # pyright: ignore[reportPrivateUsage]
        )
        lookup_methods = (
            # Cross-responsibility host contract.
            self._lookup_methods  # pyright: ignore[reportPrivateUsage]
        )
        prepare_method = (
            # Cross-concern host contract.
            self._prepare_method_call  # pyright: ignore[reportPrivateUsage]
        )
        function_may_raise = (
            # Cross-concern host contract.
            self._function_may_raise_stop_iteration  # pyright: ignore[reportPrivateUsage]
        )
        if iterator.type_set.is_top:
            return True
        if iterator.lazy_iterator_effects:
            return lazy_next_may_raise(iterator, env)
        current = env or TypeEnv()
        saw_applicable = False
        for typ in iterator.type_set.members:
            if typ.kind == TypeKind.ITER and typ.args:
                entries = static_iter_entries(iterator)
                if entries is not None:
                    if not entries:
                        return True
                    saw_applicable = True
                    continue
                prefix_entries = static_prefix_entries(iterator)
                if prefix_entries is not None:
                    if not prefix_entries:
                        return True
                    saw_applicable = True
                    continue
                length = static_len(iterator)
                if length is not None:
                    if length <= 0:
                        return True
                    saw_applicable = True
                    continue
                return True
            narrowed_iterator = iterator.with_type_set(
                TypeSet.of(typ), origin="iterator __next__ receiver"
            )
            dispatch_receiver = read_ref_like(narrowed_iterator)
            for dispatch_type in dispatch_receiver.type_set.members:
                receiver_value = dispatch_receiver.with_type_set(
                    TypeSet.of(dispatch_type), origin="iterator __next__ receiver"
                )
                for class_def in dispatch_classes(dispatch_type):
                    for method in lookup_methods(class_def, "__next__"):
                        prepared = prepare_method(
                            method, receiver_value, [], (), current, class_def=class_def
                        )
                        if prepared is None:
                            continue
                        specialized, _narrowed_receiver, _ = prepared
                        saw_applicable = True
                        if function_may_raise(specialized):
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
        apply_lazy_next = (
            # Cross-concern host contract.
            self._apply_lazy_iterator_next_effects  # pyright: ignore[reportPrivateUsage]
        )
        read_ref_like = (
            # Cross-concern host contract.
            self._read_ref_like_value  # pyright: ignore[reportPrivateUsage]
        )
        dispatch_classes = (
            # Cross-concern host contract.
            self._dispatch_classes_for_type  # pyright: ignore[reportPrivateUsage]
        )
        lookup_methods = (
            # Cross-concern host contract.
            self._lookup_methods  # pyright: ignore[reportPrivateUsage]
        )
        prepare_method = (
            # Cross-concern host contract.
            self._prepare_method_call  # pyright: ignore[reportPrivateUsage]
        )
        function_may_raise = (
            # Cross-concern host contract.
            self._function_may_raise_stop_iteration  # pyright: ignore[reportPrivateUsage]
        )
        arg_storage_signature = (
            # Cross-concern host contract.
            self._arg_storage_signature  # pyright: ignore[reportPrivateUsage]
        )
        solve_summary = (
            # Cross-concern host contract.
            self._solve_method_summary  # pyright: ignore[reportPrivateUsage]
        )
        apply_summary = (
            # Cross-concern host contract.
            self._apply_summary_effects  # pyright: ignore[reportPrivateUsage]
        )
        summaries = (
            # Cross-concern host contract.
            self._summaries  # pyright: ignore[reportPrivateUsage]
        )
        if iterator.type_set.is_top:
            return env.invalidate_value_fields(iterator, preserve_possible=True)
        if iterator.lazy_iterator_effects:
            return apply_lazy_next(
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
            dispatch_receiver = read_ref_like(narrowed_iterator)
            for dispatch_type in dispatch_receiver.type_set.members:
                receiver_value = dispatch_receiver.with_type_set(
                    TypeSet.of(dispatch_type), origin="iterator __next__ receiver"
                )
                for class_def in dispatch_classes(dispatch_type):
                    for method in lookup_methods(class_def, "__next__"):
                        prepared = prepare_method(
                            method, receiver_value, [], (), current, class_def=class_def
                        )
                        if prepared is None:
                            continue
                        specialized, narrowed_receiver, _ = prepared
                        if stop_iteration_only and not function_may_raise(specialized):
                            continue
                        call_args = [narrowed_receiver]
                        key = FunctionKey(
                            name=f"{class_def.name}.{specialized.name}",
                            arg_storage_types=arg_storage_signature(call_args),
                            module=specialized.module,
                            param_signature=tuple(
                                param.annotation for param in specialized.params
                            ),
                        )
                        summary = summaries.get(key)
                        if summary is None:
                            _ = solve_summary(
                                class_def, specialized, narrowed_receiver, []
                            )
                            summary = summaries.get(key)
                        if summary is not None:
                            current = apply_summary(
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
        static_iter_entries = (
            # Cross-concern host contract.
            self._static_iter_entries  # pyright: ignore[reportPrivateUsage]
        )
        static_prefix_entries = (
            # Cross-concern host contract.
            self._static_iter_prefix_entries  # pyright: ignore[reportPrivateUsage]
        )
        current_batch = (
            # Cross-concern host contract.
            self._lazy_iterator_current_arg_group_batch  # pyright: ignore[reportPrivateUsage]
        )
        apply_batch = (
            # Cross-concern host contract.
            self._apply_lazy_iterator_effect_batch  # pyright: ignore[reportPrivateUsage]
        )
        apply_effect = (
            # Cross-concern host contract.
            self._apply_lazy_iterator_effect  # pyright: ignore[reportPrivateUsage]
        )
        consumption_may_raise = (
            # Cross-concern host contract.
            self._iterable_consumption_may_raise_stop_iteration  # pyright: ignore[reportPrivateUsage]
        )
        entries = static_iter_entries(iterator)
        if entries is None:
            entries = static_prefix_entries(iterator)
        if entries is None or not entries:
            return True
        if iterator.lazy_iterator_effects:
            current = env or TypeEnv()
            for effect in iterator.lazy_iterator_effects:
                batch = current_batch(effect)
                if effect.arg_group_batches:
                    if apply_batch(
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
                if apply_effect(
                    Literal(0),
                    effect,
                    current,
                    callback_args=callback_args,
                    next_source=True,
                    stop_iteration_only=True,
                ).reachable:
                    return True
            return False
        return consumption_may_raise(iterator, env)

    def _apply_lazy_iterator_next_effects(
        self: _StopIterationCallsHost,
        iterator_expr: Expr,
        iterator: AbstractValue,
        env: TypeEnv,
        *,
        stop_iteration_only: bool = False,
    ) -> TypeEnv:
        apply_next_effect = (
            # Cross-concern host contract.
            self._apply_lazy_iterator_next_effect  # pyright: ignore[reportPrivateUsage]
        )
        current = TypeEnv.unreachable()
        for effect in iterator.lazy_iterator_effects:
            branch = apply_next_effect(
                iterator_expr,
                effect,
                env,
                stop_iteration_only=stop_iteration_only,
            )
            current = current.join(branch, max_members=self.max_variant_members)
        return current if current.reachable else env
