"""TypeFlow aggregate builtin result responsibilities."""

from __future__ import annotations

__all__ = ["AggregateBuiltins"]

from collections.abc import Callable
from typing import Protocol

from typeflow.domain import (
    UNKNOWN_CONST,
    AbstractValue,
    LazyIteratorEffect,
    TypeEnv,
    TypeSet,
)
from typeflow.engine_constants import (
    FLOAT_PRIMITIVES,
    INTEGER_PRIMITIVES,
    MIN_MAX_DEFAULT_MARKER,
    MIN_MAX_KEY_MARKER,
)
from typeflow.engine_model import TypeFlowError
from typeflow.model import (
    Deref,
    Expr,
    FieldAccess,
    IndexAccess,
    Literal,
    Name,
)
from typeflow.types import (
    TypeKey,
    parse_type,
)


class _AggregateBuiltinsHost(Protocol):
    """Minimal host collaboration contract required for aggregate builtin result inference."""

    max_variant_members: int
    _static_callable_const_depth: int
    _stable_lazy_iterator_source_expr: Callable[..., Expr]
    _check_bool_like: Callable[..., None]
    _infer_invoke_with_values: Callable[..., AbstractValue]
    _static_iterable_entries: Callable[..., tuple[AbstractValue, ...] | None]
    _static_iterable_prefix_entries: Callable[..., tuple[AbstractValue, ...] | None]
    _static_bool_like_value_truth: Callable[..., bool | None]
    _static_iterable_child_facts_after_prefix: Callable[
        ..., tuple[frozenset[str], frozenset[str]]
    ]
    _iter_prefix_const: Callable[..., object]
    _filter_predicate_is_none: Callable[..., bool]
    _binop_candidate_types: Callable[..., tuple[TypeKey, ...]]
    _primitive_is_numeric: Callable[..., bool]
    _static_unary_const: Callable[..., object]
    _infer_class_unary_overload: Callable[..., AbstractValue | None]
    _type_set_assignable_to: Callable[..., bool]
    _is_static_numeric_const: Callable[..., bool]
    _is_static_int_const: Callable[..., bool]
    _const_value_fits_type: Callable[..., bool]
    _static_min_max_value: Callable[..., AbstractValue]
    _iter_element_value_from_storage: Callable[..., AbstractValue]
    _check_higher_order_callable_accepts_all: Callable[..., None]
    _check_orderable_candidates: Callable[..., None]
    _static_iterable_len: Callable[..., int | None]
    _min_max_marker_value: Callable[..., AbstractValue | None]
    _value_is_none: Callable[..., bool]
    _type_assignable_to: Callable[..., bool]
    _literal_pattern_matching_type_set: Callable[..., TypeSet]
    _infer_static_callable_item: Callable[..., AbstractValue]
    _lazy_iterator_effect: Callable[..., LazyIteratorEffect]
    _round_result_type: Callable[..., str]
    _static_round_const: Callable[..., object]
    _min_max_call_parts: Callable[
        ...,
        tuple[list[AbstractValue], AbstractValue | None, AbstractValue | None, bool],
    ]

    def _infer_single_iterable_min_max_call(
        self,
        name: str,
        iterable: AbstractValue,
        key: AbstractValue | None,
        default: AbstractValue | None,
    ) -> AbstractValue: ...


class AggregateBuiltins:
    """Infer results for aggregate builtins such as filter/abs/round/min-max."""

    def _infer_single_iterable_min_max_call(
        self: _AggregateBuiltinsHost,
        name: str,
        iterable: AbstractValue,
        key: AbstractValue | None,
        default: AbstractValue | None,
    ) -> AbstractValue:
        """Infer single-iterable min/max and handle prefix/tail."""

        static_iterable_entries = (
            # Cross-concern host contract.
            self._static_iterable_entries  # pyright: ignore[reportPrivateUsage]
        )
        static_min_max_value = (
            # Cross-concern host contract.
            self._static_min_max_value  # pyright: ignore[reportPrivateUsage]
        )
        static_iterable_prefix_entries = (
            # Cross-concern host contract.
            self._static_iterable_prefix_entries  # pyright: ignore[reportPrivateUsage]
        )
        iter_element_value_from_storage = (
            # Cross-concern host contract.
            self._iter_element_value_from_storage  # pyright: ignore[reportPrivateUsage]
        )
        infer_static_callable_item = (
            # Cross-concern host contract.
            self._infer_static_callable_item  # pyright: ignore[reportPrivateUsage]
        )
        check_higher_order_callable_accepts_all = (
            # Cross-responsibility host contract.
            self._check_higher_order_callable_accepts_all  # pyright: ignore[reportPrivateUsage]
        )
        infer_invoke_with_values = (
            # Cross-responsibility host contract.
            self._infer_invoke_with_values  # pyright: ignore[reportPrivateUsage]
        )
        check_orderable_candidates = (
            # Cross-responsibility host contract.
            self._check_orderable_candidates  # pyright: ignore[reportPrivateUsage]
        )
        static_iterable_len = (
            # Cross-responsibility host contract.
            self._static_iterable_len  # pyright: ignore[reportPrivateUsage]
        )
        entries = static_iterable_entries(iterable)
        if entries is not None:
            if not entries:
                if default is not None:
                    return default.with_type_set(
                        default.type_set, origin=f"{name} default"
                    )
                raise TypeFlowError(
                    f"{name}(...) cannot accept a statically empty iterable"
                )
            return static_min_max_value(name, entries, key=key, env=TypeEnv())

        prefix_entries = static_iterable_prefix_entries(iterable)
        if prefix_entries:
            item = iter_element_value_from_storage(iterable, f"{name} item")
            if item.type_set.is_top:
                tail_result = AbstractValue.unknown(origin=name)
            else:
                if key is not None:
                    prefix_key_values = tuple(
                        infer_static_callable_item(
                            key,
                            [candidate],
                            TypeEnv(),
                            call_site=f"{name}:key-prefix{index}",
                        )
                        for index, candidate in enumerate(prefix_entries)
                    )
                    check_higher_order_callable_accepts_all(
                        f"{name} key", key, [item], TypeEnv()
                    )
                    key_value = infer_invoke_with_values(
                        key,
                        [item],
                        None,
                        TypeEnv(),
                        call_site=f"{name}:key",
                    )
                    check_orderable_candidates(
                        f"{name} key", (*prefix_key_values, key_value)
                    )
                else:
                    check_orderable_candidates(name, (*prefix_entries, item))
                tail_result = item.with_type_set(item.type_set, origin=name)
            return static_min_max_value(
                name, prefix_entries, key=key, env=TypeEnv()
            ).join(tail_result, max_members=self.max_variant_members)

        length = static_iterable_len(iterable)
        if length == 0:
            if default is not None:
                return default.with_type_set(default.type_set, origin=f"{name} default")
            raise TypeFlowError(
                f"{name}(...) cannot accept a statically empty iterable"
            )
        item = iter_element_value_from_storage(iterable, f"{name} item")
        if item.type_set.is_top:
            return AbstractValue.unknown(origin=name)
        if key is not None:
            check_higher_order_callable_accepts_all(
                f"{name} key", key, [item], TypeEnv()
            )
            key_value = infer_invoke_with_values(
                key,
                [item],
                None,
                TypeEnv(),
                call_site=f"{name}:key",
            )
            check_orderable_candidates(f"{name} key", (key_value,))
        else:
            check_orderable_candidates(name, (item,))
        result = item.with_type_set(item.type_set, origin=name)
        if default is not None and length is None:
            result = result.join(
                default.with_type_set(default.type_set, origin=f"{name} default"),
                max_members=self.max_variant_members,
            )
        return result

    def _lazy_iterator_effect(
        self: _AggregateBuiltinsHost,
        kind: str,
        callback: AbstractValue,
        args: list[AbstractValue],
        source_values: list[AbstractValue],
        source_exprs: tuple[Expr, ...],
        *,
        arg_groups: tuple[tuple[AbstractValue, ...], ...] = (),
        arg_group_batches: tuple[tuple[tuple[AbstractValue, ...], ...], ...] = (),
        pending_arg_groups: tuple[tuple[AbstractValue, ...], ...] = (),
        stop_arg_groups: tuple[tuple[AbstractValue, ...], ...] = (),
    ) -> LazyIteratorEffect:
        stable_lazy_iterator_source_expr = (
            # Cross-responsibility host contract.
            self._stable_lazy_iterator_source_expr  # pyright: ignore[reportPrivateUsage]
        )
        return LazyIteratorEffect(
            kind=kind,
            callback=callback,
            args=tuple(args),
            arg_exprs=tuple(Literal(index) for index, _ in enumerate(args)),
            arg_groups=arg_groups,
            arg_group_batches=arg_group_batches,
            pending_arg_groups=pending_arg_groups,
            stop_arg_groups=stop_arg_groups,
            source_values=tuple(source_values),
            source_exprs=tuple(
                stable_lazy_iterator_source_expr(expr)
                for expr in source_exprs[: len(source_values)]
            ),
        )

    def _stable_lazy_iterator_source_expr(
        self: _AggregateBuiltinsHost, expr: Expr
    ) -> Expr:
        if isinstance(expr, (Name, FieldAccess, IndexAccess, Deref)):
            return expr
        return Literal(0)

    def _check_filter_predicate(
        self: _AggregateBuiltinsHost,
        predicate: AbstractValue,
        item: AbstractValue,
        env: TypeEnv,
        *,
        call_site: str | None,
    ) -> None:
        filter_predicate_is_none = (
            # Cross-responsibility host contract.
            self._filter_predicate_is_none  # pyright: ignore[reportPrivateUsage]
        )
        check_bool_like = (
            # Cross-responsibility host contract.
            self._check_bool_like  # pyright: ignore[reportPrivateUsage]
        )
        infer_invoke_with_values = (
            # Cross-responsibility host contract.
            self._infer_invoke_with_values  # pyright: ignore[reportPrivateUsage]
        )
        if filter_predicate_is_none(predicate):
            check_bool_like(item, "filter(...) item")
            return
        result = infer_invoke_with_values(
            predicate,
            [item],
            None,
            env,
            call_site=f"{call_site or 'filter'}:predicate",
        )
        check_bool_like(result, "filter(...) predicate result")

    def _static_filter_iter_const(
        self: _AggregateBuiltinsHost,
        predicate: AbstractValue,
        iterable: AbstractValue,
        env: TypeEnv,
        *,
        call_site: str | None,
    ) -> object:
        static_iterable_entries = (
            # Cross-responsibility host contract.
            self._static_iterable_entries  # pyright: ignore[reportPrivateUsage]
        )
        static_iterable_prefix_entries = (
            # Cross-responsibility host contract.
            self._static_iterable_prefix_entries  # pyright: ignore[reportPrivateUsage]
        )
        filter_predicate_is_none = (
            # Cross-responsibility host contract.
            self._filter_predicate_is_none  # pyright: ignore[reportPrivateUsage]
        )
        check_bool_like = (
            # Cross-responsibility host contract.
            self._check_bool_like  # pyright: ignore[reportPrivateUsage]
        )
        static_bool_like_value_truth = (
            # Cross-responsibility host contract.
            self._static_bool_like_value_truth  # pyright: ignore[reportPrivateUsage]
        )
        static_iterable_child_facts_after_prefix = (
            # Cross-responsibility host contract.
            self._static_iterable_child_facts_after_prefix  # pyright: ignore[reportPrivateUsage]
        )
        iter_prefix_const = (
            # Cross-responsibility host contract.
            self._iter_prefix_const  # pyright: ignore[reportPrivateUsage]
        )
        infer_static_callable_item = (
            # Cross-responsibility host contract.
            self._infer_static_callable_item  # pyright: ignore[reportPrivateUsage]
        )
        entries = static_iterable_entries(iterable)
        exact_entries = entries is not None
        if entries is None:
            entries = static_iterable_prefix_entries(iterable)
            if entries is None:
                return UNKNOWN_CONST
        filtered: list[AbstractValue] = []
        for index, entry in enumerate(entries):
            if filter_predicate_is_none(predicate):
                check_bool_like(entry, "filter(...) item")
                truth = static_bool_like_value_truth(entry)
                if truth is None:
                    if exact_entries:
                        return UNKNOWN_CONST
                    tail_local_refs, tail_object_ids = (
                        static_iterable_child_facts_after_prefix(
                            iterable,
                            entries,
                            index,
                            env,
                        )
                    )
                    return iter_prefix_const(
                        filtered,
                        tail_local_ref_targets=tail_local_refs,
                        tail_contained_object_ids=tail_object_ids,
                        tail_child_facts_known=True,
                    )
                keep = truth
            else:
                result = infer_static_callable_item(
                    predicate,
                    [entry],
                    env,
                    call_site=f"{call_site or 'filter'}:predicate{index}",
                )
                check_bool_like(result, "filter(...) predicate result")
                if not isinstance(result.const_value, bool):
                    if exact_entries:
                        return UNKNOWN_CONST
                    tail_local_refs, tail_object_ids = (
                        static_iterable_child_facts_after_prefix(
                            iterable,
                            entries,
                            index,
                            env,
                        )
                    )
                    return iter_prefix_const(
                        filtered,
                        tail_local_ref_targets=tail_local_refs,
                        tail_contained_object_ids=tail_object_ids,
                        tail_child_facts_known=True,
                    )
                keep = result.const_value
            if keep:
                filtered.append(
                    entry.with_type_set(entry.type_set, origin="filter item")
                )
        if exact_entries:
            return ("iter_static", tuple(filtered))
        tail_local_refs, tail_object_ids = static_iterable_child_facts_after_prefix(
            iterable,
            entries,
            len(entries),
            env,
        )
        return iter_prefix_const(
            filtered,
            tail_local_ref_targets=tail_local_refs,
            tail_contained_object_ids=tail_object_ids,
            tail_child_facts_known=True,
        )

    def _filter_predicate_is_none(
        self: _AggregateBuiltinsHost, predicate: AbstractValue
    ) -> bool:
        return (
            predicate.type_set == TypeSet.of("NoneType")
            and predicate.const_value is None
        )

    def _infer_static_callable_item(
        self: _AggregateBuiltinsHost,
        callback: AbstractValue,
        args: list[AbstractValue],
        env: TypeEnv,
        *,
        call_site: str | None,
    ) -> AbstractValue:
        infer_invoke_with_values = (
            # Cross-responsibility host contract.
            self._infer_invoke_with_values  # pyright: ignore[reportPrivateUsage]
        )
        static_callable_const_depth = (
            # Cross-responsibility host contract.
            self._static_callable_const_depth  # pyright: ignore[reportPrivateUsage]
        )
        object.__setattr__(
            self,
            "_static_callable_const_depth",
            static_callable_const_depth + 1,
        )
        try:
            return infer_invoke_with_values(
                callback,
                args,
                None,
                env,
                call_site=call_site,
            )
        finally:
            object.__setattr__(
                self,
                "_static_callable_const_depth",
                static_callable_const_depth,
            )

    def _infer_abs_call(
        self: _AggregateBuiltinsHost, args: list[AbstractValue]
    ) -> AbstractValue:
        binop_candidate_types = (
            # Cross-responsibility host contract.
            self._binop_candidate_types  # pyright: ignore[reportPrivateUsage]
        )
        primitive_is_numeric = (
            # Cross-responsibility host contract.
            self._primitive_is_numeric  # pyright: ignore[reportPrivateUsage]
        )
        static_unary_const = (
            # Cross-responsibility host contract.
            self._static_unary_const  # pyright: ignore[reportPrivateUsage]
        )
        infer_class_unary_overload = (
            # Cross-responsibility host contract.
            self._infer_class_unary_overload  # pyright: ignore[reportPrivateUsage]
        )
        if len(args) != 1:
            raise TypeFlowError("abs(...) expects 1 argument")
        value = args[0]
        if value.type_set.is_top:
            return AbstractValue.unknown(origin="abs")
        invalid: list[TypeKey] = []
        result = AbstractValue.bottom()
        for member in value.type_set.members:
            for operand_type in binop_candidate_types(member):
                if primitive_is_numeric(operand_type):
                    const_value = static_unary_const(
                        "abs", value, operand_type, str(operand_type)
                    )
                    result = result.join(
                        AbstractValue.of_type(
                            operand_type, const_value=const_value, origin="abs"
                        ),
                        max_members=self.max_variant_members,
                    )
                    continue
                overloaded = infer_class_unary_overload("abs", value, operand_type)
                if overloaded is None:
                    invalid.append(operand_type)
                else:
                    result = result.join(
                        overloaded, max_members=self.max_variant_members
                    )
        if invalid:
            raise TypeFlowError(
                "abs(...) expects numeric, got possible type(s): "
                + f"{', '.join(str(item) for item in sorted(invalid))}"
            )
        return result if not result.type_set.is_bottom else AbstractValue.bottom()

    def _infer_round_call(
        self: _AggregateBuiltinsHost, args: list[AbstractValue]
    ) -> AbstractValue:
        type_set_assignable_to = (
            # Cross-responsibility host contract.
            self._type_set_assignable_to  # pyright: ignore[reportPrivateUsage]
        )
        primitive_is_numeric = (
            # Cross-responsibility host contract.
            self._primitive_is_numeric  # pyright: ignore[reportPrivateUsage]
        )
        round_result_type = (
            # Cross-responsibility host contract.
            self._round_result_type  # pyright: ignore[reportPrivateUsage]
        )
        static_round_const = (
            # Cross-responsibility host contract.
            self._static_round_const  # pyright: ignore[reportPrivateUsage]
        )
        if len(args) not in {1, 2}:
            raise TypeFlowError("round(...) expects 1 or 2 arguments")
        value = args[0]
        ndigits = args[1] if len(args) == 2 else None
        if ndigits is not None and not type_set_assignable_to(
            ndigits.type_set, "int64"
        ):
            raise TypeFlowError(
                f"round(...) ndigits expects int64, got {ndigits.type_set.to_storage_type()}"
            )
        if value.type_set.is_top:
            return AbstractValue.unknown(origin="round")
        if value.type_set.is_bottom:
            return AbstractValue.bottom()
        result = AbstractValue.bottom()
        invalid: list[TypeKey] = []
        for member in value.type_set.members:
            if not primitive_is_numeric(member):
                invalid.append(member)
                continue
            result_type = round_result_type(member, has_ndigits=ndigits is not None)
            result = result.join(
                AbstractValue.of_type(
                    result_type,
                    const_value=static_round_const(value, ndigits, result_type),
                    origin="round",
                ),
                max_members=self.max_variant_members,
            )
        if invalid:
            raise TypeFlowError(
                "round(...) expects numeric, got possible type(s): "
                + f"{', '.join(str(item) for item in sorted(invalid))}"
            )
        return result if not result.type_set.is_bottom else AbstractValue.bottom()

    def _round_result_type(
        self: _AggregateBuiltinsHost, value_type: TypeKey, *, has_ndigits: bool
    ) -> str:
        if has_ndigits and value_type in FLOAT_PRIMITIVES:
            return str(value_type)
        return "int64"

    def _static_round_const(
        self: _AggregateBuiltinsHost,
        value: AbstractValue,
        ndigits: AbstractValue | None,
        result_type: str,
    ) -> object:
        is_static_numeric_const = (
            # Cross-responsibility host contract.
            self._is_static_numeric_const  # pyright: ignore[reportPrivateUsage]
        )
        is_static_int_const = (
            # Cross-responsibility host contract.
            self._is_static_int_const  # pyright: ignore[reportPrivateUsage]
        )
        const_value_fits_type = (
            # Cross-responsibility host contract.
            self._const_value_fits_type  # pyright: ignore[reportPrivateUsage]
        )
        if value.const_value is UNKNOWN_CONST:
            return UNKNOWN_CONST
        if ndigits is not None and ndigits.const_value is UNKNOWN_CONST:
            return UNKNOWN_CONST
        numeric_value = value.const_value
        if not is_static_numeric_const(numeric_value) or not isinstance(
            numeric_value, (int, float)
        ):
            return UNKNOWN_CONST
        ndigits_value: int | None = None
        if ndigits is not None:
            if not is_static_int_const(ndigits.const_value) or not isinstance(
                ndigits.const_value, int
            ):
                return UNKNOWN_CONST
            ndigits_value = ndigits.const_value
        try:
            rounded = (
                round(numeric_value)
                if ndigits_value is None
                else round(numeric_value, ndigits_value)
            )
        except (ArithmeticError, OverflowError, TypeError, ValueError):
            return UNKNOWN_CONST
        result_key = parse_type(result_type)
        if result_key in INTEGER_PRIMITIVES:
            return (
                rounded if const_value_fits_type(rounded, result_key) else UNKNOWN_CONST
            )
        if result_key in FLOAT_PRIMITIVES:
            return (
                float(rounded)
                if const_value_fits_type(rounded, result_key)
                else UNKNOWN_CONST
            )
        return UNKNOWN_CONST

    def _infer_min_max_call(
        self: _AggregateBuiltinsHost, name: str, args: list[AbstractValue]
    ) -> AbstractValue:
        min_max_call_parts = (
            # Cross-responsibility host contract.
            self._min_max_call_parts  # pyright: ignore[reportPrivateUsage]
        )
        static_min_max_value = (
            # Cross-responsibility host contract.
            self._static_min_max_value  # pyright: ignore[reportPrivateUsage]
        )
        infer_single_iterable = (
            # Narrow-responsibility collaborator
            self._infer_single_iterable_min_max_call  # pyright: ignore[reportPrivateUsage]
        )
        candidates, key, default, is_single_iterable = min_max_call_parts(name, args)
        if not candidates:
            raise TypeFlowError(f"{name}(...) expects at least 1 argument")
        if default is not None and not is_single_iterable:
            raise TypeFlowError(
                f"{name}(...) default is only valid for a single iterable argument"
            )
        if is_single_iterable:
            return infer_single_iterable(name, candidates[0], key, default)
        return static_min_max_value(name, tuple(candidates), key=key, env=TypeEnv())

    def _min_max_call_parts(
        self: _AggregateBuiltinsHost,
        name: str,
        args: list[AbstractValue],
    ) -> tuple[list[AbstractValue], AbstractValue | None, AbstractValue | None, bool]:
        min_max_marker_value = (
            # Cross-responsibility host contract.
            self._min_max_marker_value  # pyright: ignore[reportPrivateUsage]
        )
        value_is_none = (
            # Cross-responsibility host contract.
            self._value_is_none  # pyright: ignore[reportPrivateUsage]
        )
        key: AbstractValue | None = None
        default: AbstractValue | None = None
        candidates = list(args)
        while candidates:
            marker_key = min_max_marker_value(candidates[-1], MIN_MAX_KEY_MARKER)
            marker_default = min_max_marker_value(
                candidates[-1], MIN_MAX_DEFAULT_MARKER
            )
            if marker_key is not None:
                if key is not None:
                    raise TypeFlowError(
                        f"{name}(...) got multiple values for argument 'key'"
                    )
                key = None if value_is_none(marker_key) else marker_key
                _ = candidates.pop()
                continue
            if marker_default is not None:
                if default is not None:
                    raise TypeFlowError(
                        f"{name}(...) got multiple values for argument 'default'"
                    )
                default = marker_default
                _ = candidates.pop()
                continue
            break
        return candidates, key, default, len(candidates) == 1
