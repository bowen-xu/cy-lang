"""TypeFlow iterable aggregate builtin responsibilities."""

from __future__ import annotations

__all__ = ["IterableCalls"]

from collections.abc import Callable
from dataclasses import replace
from typing import Protocol, cast

from typeflow.domain import (
    UNKNOWN_CONST,
    AbstractValue,
    TypeEnv,
    TypeSet,
)
from typeflow.engine_constants import (
    PRINT_END_MARKER,
    PRINT_SEP_MARKER,
    ZIP_STRICT_MARKER,
)
from typeflow.engine_model import TypeFlowError
from typeflow.types import (
    TypeKey,
    TypeKind,
    type_members_from_storage_type,
)


class _IterableCallsHost(Protocol):
    """Host contract required for iterable builtin, iterator, and reduction inference."""

    max_variant_members: int

    _sorted_key_reverse_args: Callable[
        ..., tuple[AbstractValue, AbstractValue | None, AbstractValue | None]
    ]
    _check_bool_like: Callable[..., None]
    _iter_element_type_set: Callable[..., TypeSet]
    _iter_element_storage_type: Callable[..., str]
    _iter_element_contained_object_ids: Callable[..., frozenset[str]]
    _iter_element_value_from_storage: Callable[..., AbstractValue]
    _check_higher_order_callable_accepts_all: Callable[..., None]
    _infer_invoke_with_values: Callable[..., AbstractValue]
    _check_orderable_candidates: Callable[..., None]
    _static_iterable_entries: Callable[..., tuple[AbstractValue, ...] | None]
    _dynamic_entries_from_sized_iterable: Callable[
        ..., tuple[AbstractValue, ...] | None
    ]
    _values_local_ref_targets: Callable[..., frozenset[str]]
    _values_contained_object_ids: Callable[..., frozenset[str]]
    _static_list_sort_entries_by_key: Callable[..., tuple[AbstractValue, ...] | None]
    _static_list_sort_entries: Callable[..., tuple[AbstractValue, ...] | None]
    _iterator_next_type_set: Callable[..., TypeSet | None]
    _static_iter_entries: Callable[..., tuple[AbstractValue, ...] | None]
    _static_iter_prefix_entries: Callable[..., tuple[AbstractValue, ...] | None]
    _static_iter_len_value: Callable[..., int | None]
    _static_iterable_prefix_tail_child_facts: Callable[
        ..., tuple[frozenset[str], frozenset[str]] | None
    ]
    _iter_element_local_ref_targets: Callable[..., frozenset[str]]
    _static_iterable_len: Callable[..., int | None]
    _static_iterable_prefix_entries: Callable[..., tuple[AbstractValue, ...] | None]
    _static_bool_like_value_truth: Callable[..., bool | None]
    _dynamic_iterable_bool_reduction_items: Callable[..., tuple[AbstractValue, ...]]
    _check_numeric_like: Callable[..., None]
    _infer_binop: Callable[..., AbstractValue]
    _zip_strict_marker_value: Callable[..., AbstractValue | None]
    _print_keyword_marker_value: Callable[..., AbstractValue | None]


def _materialize_iterable_to_list_entries(
    host: _IterableCallsHost,
    name: str,
    iterable: AbstractValue,
    result: AbstractValue,
    key: AbstractValue | None,
    reverse: bool | None,
    call_site: str | None,
) -> AbstractValue:
    """Materialize sorted/reversed iterable entries and ownership facts."""

    # Cross-responsibility host contract.
    static_entries = host._static_iterable_entries  # pyright: ignore[reportPrivateUsage]
    # Cross-responsibility host contract.
    dynamic_entries_from_sized_iterable = host._dynamic_entries_from_sized_iterable  # pyright: ignore[reportPrivateUsage]
    # Cross-responsibility host contract.
    values_local_ref_targets = host._values_local_ref_targets  # pyright: ignore[reportPrivateUsage]
    # Cross-responsibility host contract.
    values_contained_object_ids = host._values_contained_object_ids  # pyright: ignore[reportPrivateUsage]
    # Cross-responsibility host contract.
    static_list_sort_entries_by_key = host._static_list_sort_entries_by_key  # pyright: ignore[reportPrivateUsage]
    # Cross-responsibility host contract.
    static_list_sort_entries = host._static_list_sort_entries  # pyright: ignore[reportPrivateUsage]
    entries = static_entries(iterable)
    if entries is None:
        dynamic_entries = dynamic_entries_from_sized_iterable(iterable, name)
        if dynamic_entries is not None:
            return replace(
                result,
                local_ref_targets=values_local_ref_targets(dynamic_entries),
                contained_object_ids=values_contained_object_ids(dynamic_entries),
                const_value=dynamic_entries,
            )
        return result
    original_entries = entries
    if name == "reversed":
        entries = tuple(reversed(entries))
    elif reverse is None:
        return replace(
            result,
            local_ref_targets=values_local_ref_targets(entries),
            contained_object_ids=values_contained_object_ids(entries),
            const_value=UNKNOWN_CONST,
        )
    elif key is not None:
        entries = static_list_sort_entries_by_key(
            entries,
            key,
            TypeEnv(),
            reverse=reverse,
            call_site=call_site,
        )
        if entries is None:
            return replace(
                result,
                local_ref_targets=values_local_ref_targets(original_entries),
                contained_object_ids=values_contained_object_ids(original_entries),
                const_value=UNKNOWN_CONST,
            )
    else:
        entries = static_list_sort_entries(entries, reverse=reverse)
        if entries is None:
            return replace(
                result,
                local_ref_targets=values_local_ref_targets(original_entries),
                contained_object_ids=values_contained_object_ids(original_entries),
                const_value=UNKNOWN_CONST,
            )
    return replace(
        result,
        local_ref_targets=values_local_ref_targets(entries),
        contained_object_ids=values_contained_object_ids(entries),
        const_value=entries,
    )


class IterableCalls:
    """Infer iterable-to-list, next, bool reduction, and sum."""

    def _min_max_marker_value(
        self: _IterableCallsHost, value: AbstractValue, marker: object
    ) -> AbstractValue | None:
        const_value = value.const_value
        if isinstance(const_value, tuple):
            tuple_value = cast(tuple[object, ...], const_value)
            if (
                len(tuple_value) == 2
                and tuple_value[0] is marker
                and isinstance(tuple_value[1], AbstractValue)
            ):
                return tuple_value[1]
        return None

    def _zip_strict_marker(
        self: _IterableCallsHost, value: AbstractValue
    ) -> AbstractValue:
        return AbstractValue.of_type(
            "NoneType",
            const_value=(ZIP_STRICT_MARKER, value),
            local_ref_targets=value.local_ref_targets,
            contained_object_ids=value.contained_object_ids | value.object_ids,
            callable_ids=value.callable_ids,
            origin="zip strict",
        )

    def _zip_strict_marker_value(
        self: _IterableCallsHost, value: AbstractValue
    ) -> AbstractValue | None:
        const_value = value.const_value
        if isinstance(const_value, tuple):
            tuple_value = cast(tuple[object, ...], const_value)
            if (
                len(tuple_value) == 2
                and tuple_value[0] is ZIP_STRICT_MARKER
                and isinstance(tuple_value[1], AbstractValue)
            ):
                return tuple_value[1]
        return None

    def _zip_call_parts(
        self: _IterableCallsHost, args: list[AbstractValue]
    ) -> tuple[list[AbstractValue], AbstractValue | None]:
        zip_strict_marker_value = (
            # Cross-responsibility host contract.
            self._zip_strict_marker_value  # pyright: ignore[reportPrivateUsage]
        )
        if args:
            strict = zip_strict_marker_value(args[-1])
            if strict is not None:
                return args[:-1], strict
        return args, None

    def _print_keyword_marker(
        self: _IterableCallsHost, marker: object, value: AbstractValue, origin: str
    ) -> AbstractValue:
        return AbstractValue.of_type(
            "NoneType",
            const_value=(marker, value),
            local_ref_targets=value.local_ref_targets,
            contained_object_ids=value.contained_object_ids | value.object_ids,
            callable_ids=value.callable_ids,
            origin=origin,
        )

    def _print_keyword_marker_value(
        self: _IterableCallsHost, value: AbstractValue, marker: object
    ) -> AbstractValue | None:
        const_value = value.const_value
        if isinstance(const_value, tuple):
            tuple_value = cast(tuple[object, ...], const_value)
            if (
                len(tuple_value) == 2
                and tuple_value[0] is marker
                and isinstance(tuple_value[1], AbstractValue)
            ):
                return tuple_value[1]
        return None

    def _print_call_parts(
        self: _IterableCallsHost, args: list[AbstractValue]
    ) -> tuple[list[AbstractValue], AbstractValue | None, AbstractValue | None]:
        print_keyword_marker_value = (
            # Cross-responsibility host contract.
            self._print_keyword_marker_value  # pyright: ignore[reportPrivateUsage]
        )
        values = [*args]
        sep = None
        end = None
        if values:
            end = print_keyword_marker_value(values[-1], PRINT_END_MARKER)
            if end is not None:
                _ = values.pop()
        if values:
            sep = print_keyword_marker_value(values[-1], PRINT_SEP_MARKER)
            if sep is not None:
                _ = values.pop()
        return values, sep, end

    def _infer_iterable_to_list_call(
        self: _IterableCallsHost,
        name: str,
        args: list[AbstractValue],
        *,
        call_site: str | None,
    ) -> AbstractValue:
        sorted_key_reverse_args = (
            # Cross-responsibility host contract.
            self._sorted_key_reverse_args  # pyright: ignore[reportPrivateUsage]
        )
        check_bool_like = (
            # Cross-responsibility host contract.
            self._check_bool_like  # pyright: ignore[reportPrivateUsage]
        )
        iter_element_type_set = (
            # Cross-responsibility host contract.
            self._iter_element_type_set  # pyright: ignore[reportPrivateUsage]
        )
        iter_element_storage_type = (
            # Cross-responsibility host contract.
            self._iter_element_storage_type  # pyright: ignore[reportPrivateUsage]
        )
        iter_element_contained_object_ids = (
            # Cross-responsibility host contract.
            self._iter_element_contained_object_ids  # pyright: ignore[reportPrivateUsage]
        )
        iter_element_value_from_storage = (
            # Cross-responsibility host contract.
            self._iter_element_value_from_storage  # pyright: ignore[reportPrivateUsage]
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
        if name == "sorted":
            iterable, key, reverse_arg = sorted_key_reverse_args(args)
            reverse = False
            if reverse_arg is not None:
                check_bool_like(reverse_arg, "sorted(...) reverse")
                if not isinstance(reverse_arg.const_value, bool):
                    reverse = None
                else:
                    reverse = reverse_arg.const_value
        elif len(args) != 1:
            raise TypeFlowError(f"{name}(...) expects 1 argument")
        else:
            iterable = args[0]
            key = None
            reverse = False
        element_set = iter_element_type_set(iterable)
        element_type = iter_element_storage_type(iterable, element_set)
        result = AbstractValue.of_type(
            f"list[{element_type}]",
            object_ids=(call_site,) if call_site is not None else (),
            local_ref_targets=iterable.local_ref_targets,
            contained_object_ids=iter_element_contained_object_ids(iterable),
            origin=name,
        )
        if key is not None:
            item = iter_element_value_from_storage(
                iterable, f"{name} key item", element_type
            )
            check_higher_order_callable_accepts_all(
                f"{name} key", key, [item], TypeEnv()
            )
            key_value = infer_invoke_with_values(
                key,
                [item],
                None,
                TypeEnv(),
                call_site=f"{call_site or name}:key",
            )
            check_orderable_candidates(f"{name} key", (key_value,))
        return _materialize_iterable_to_list_entries(
            self,
            name,
            iterable,
            result,
            key,
            reverse,
            call_site,
        )

    def _infer_next_call(
        self: _IterableCallsHost, args: list[AbstractValue]
    ) -> AbstractValue:
        iterator_next_type_set = (
            # Cross-responsibility host contract.
            self._iterator_next_type_set  # pyright: ignore[reportPrivateUsage]
        )
        static_iter_entries = (
            # Cross-responsibility host contract.
            self._static_iter_entries  # pyright: ignore[reportPrivateUsage]
        )
        static_iter_prefix_entries = (
            # Cross-responsibility host contract.
            self._static_iter_prefix_entries  # pyright: ignore[reportPrivateUsage]
        )
        static_iter_len_value = (
            # Cross-responsibility host contract.
            self._static_iter_len_value  # pyright: ignore[reportPrivateUsage]
        )
        if len(args) not in {1, 2}:
            raise TypeFlowError("next(...) expects 1 or 2 arguments")
        iterator = args[0]
        default = args[1] if len(args) == 2 else None
        if iterator.type_set.is_top:
            value = AbstractValue.unknown(origin="next")
            return (
                value.join(
                    default.with_type_set(default.type_set, origin="next default"),
                    max_members=self.max_variant_members,
                )
                if default is not None
                else value
            )
        invalid: list[TypeKey] = []
        result = AbstractValue.bottom()
        for typ in iterator.type_set.members:
            if typ.kind == TypeKind.ITER and typ.args:
                value = AbstractValue.from_type_set(
                    TypeSet.from_iterable(type_members_from_storage_type(typ.args[0])),
                    object_ids=iterator.contained_object_ids,
                    local_ref_targets=iterator.local_ref_targets,
                    origin="next",
                )
                result = result.join(value, max_members=self.max_variant_members)
                continue
            next_set = iterator_next_type_set(iterator, typ)
            if next_set is None:
                invalid.append(typ)
                continue
            result = result.join(
                AbstractValue.from_type_set(
                    next_set,
                    object_ids=iterator.contained_object_ids,
                    local_ref_targets=iterator.local_ref_targets,
                    origin="next",
                ),
                max_members=self.max_variant_members,
            )
        if invalid:
            raise TypeFlowError(
                "next(...) expects iterator, got possible type(s): "
                + f"{', '.join(str(item) for item in sorted(invalid))}"
            )
        entries = static_iter_entries(iterator)
        if entries is not None:
            if entries:
                return entries[0].with_type_set(entries[0].type_set, origin="next")
            if default is not None:
                return default.with_type_set(default.type_set, origin="next default")
            return AbstractValue.bottom()
        prefix_entries = static_iter_prefix_entries(iterator)
        if prefix_entries:
            return prefix_entries[0].with_type_set(
                prefix_entries[0].type_set, origin="next"
            )
        length = static_iter_len_value(iterator)
        if length == 0:
            if default is not None:
                return default.with_type_set(default.type_set, origin="next default")
            return AbstractValue.bottom()
        if length is not None and length > 0:
            return result if not result.type_set.is_bottom else AbstractValue.bottom()
        if default is not None:
            result = result.join(
                default.with_type_set(default.type_set, origin="next default"),
                max_members=self.max_variant_members,
            )
        return result if not result.type_set.is_bottom else AbstractValue.bottom()

    def _iterator_result_child_facts(
        self: _IterableCallsHost,
        source: AbstractValue,
        const_value: object,
    ) -> tuple[frozenset[str], frozenset[str]]:
        values_local_ref_targets = (
            # Cross-responsibility host contract.
            self._values_local_ref_targets  # pyright: ignore[reportPrivateUsage]
        )
        values_contained_object_ids = (
            # Cross-responsibility host contract.
            self._values_contained_object_ids  # pyright: ignore[reportPrivateUsage]
        )
        static_iterable_prefix_tail_child_facts = (
            # Cross-responsibility host contract.
            self._static_iterable_prefix_tail_child_facts  # pyright: ignore[reportPrivateUsage]
        )
        iter_element_local_ref_targets = (
            # Cross-responsibility host contract.
            self._iter_element_local_ref_targets  # pyright: ignore[reportPrivateUsage]
        )
        iter_element_contained_object_ids = (
            # Cross-responsibility host contract.
            self._iter_element_contained_object_ids  # pyright: ignore[reportPrivateUsage]
        )
        const_tuple = (
            cast(tuple[object, ...], const_value)
            if isinstance(const_value, tuple)
            else None
        )
        if const_tuple is not None and len(const_tuple) in {2, 4}:
            tag, entries = const_tuple[:2]
            if tag == "iter_static" and isinstance(entries, tuple):
                return values_local_ref_targets(entries), values_contained_object_ids(
                    entries
                )
            if tag == "iter_prefix" and isinstance(entries, tuple):
                if (
                    len(const_tuple) == 4
                    and isinstance(const_tuple[2], frozenset)
                    and isinstance(const_tuple[3], frozenset)
                ):
                    tail_facts = (
                        cast(frozenset[str], const_tuple[2]),
                        cast(frozenset[str], const_tuple[3]),
                    )
                else:
                    tail_facts = static_iterable_prefix_tail_child_facts(source) or (
                        iter_element_local_ref_targets(source),
                        iter_element_contained_object_ids(source),
                    )
                tail_local_refs, tail_object_ids = tail_facts
                return (
                    values_local_ref_targets(entries) | tail_local_refs,
                    values_contained_object_ids(entries) | tail_object_ids,
                )
        return iter_element_local_ref_targets(
            source
        ), iter_element_contained_object_ids(source)

    def _infer_iterable_bool_reduction_call(
        self: _IterableCallsHost,
        name: str,
        args: list[AbstractValue],
        env: TypeEnv | None = None,
    ) -> AbstractValue:
        static_iterable_entries = (
            # Cross-responsibility host contract.
            self._static_iterable_entries  # pyright: ignore[reportPrivateUsage]
        )
        check_bool_like = (
            # Cross-responsibility host contract.
            self._check_bool_like  # pyright: ignore[reportPrivateUsage]
        )
        static_bool_like_value_truth = (
            # Cross-responsibility host contract.
            self._static_bool_like_value_truth  # pyright: ignore[reportPrivateUsage]
        )
        static_iterable_len = (
            # Cross-responsibility host contract.
            self._static_iterable_len  # pyright: ignore[reportPrivateUsage]
        )
        static_iterable_prefix_entries = (
            # Cross-responsibility host contract.
            self._static_iterable_prefix_entries  # pyright: ignore[reportPrivateUsage]
        )
        dynamic_iterable_bool_reduction_items = (
            # Cross-responsibility host contract.
            self._dynamic_iterable_bool_reduction_items  # pyright: ignore[reportPrivateUsage]
        )
        iter_element_value_from_storage = (
            # Cross-responsibility host contract.
            self._iter_element_value_from_storage  # pyright: ignore[reportPrivateUsage]
        )
        if len(args) != 1:
            raise TypeFlowError(f"{name}(...) expects 1 argument")
        entries = static_iterable_entries(args[0])
        if entries is not None:
            const_values: list[bool] = []
            saw_unknown_truth = False
            for entry in entries:
                check_bool_like(entry, f"{name}(...) item")
                truth = static_bool_like_value_truth(entry)
                if name == "all" and truth is False:
                    return AbstractValue.of_type("bool", const_value=False, origin=name)
                if name == "any" and truth is True:
                    return AbstractValue.of_type("bool", const_value=True, origin=name)
                if truth is None:
                    saw_unknown_truth = True
                    continue
                const_values.append(truth)
            if saw_unknown_truth:
                return AbstractValue.of_type("bool", origin=name)
            const_value = all(const_values) if name == "all" else any(const_values)
            return AbstractValue.of_type("bool", const_value=const_value, origin=name)
        length = static_iterable_len(args[0])
        if length == 0:
            return AbstractValue.of_type(
                "bool", const_value=(name == "all"), origin=name
            )
        prefix_entries = static_iterable_prefix_entries(args[0])
        if prefix_entries is not None:
            for entry in prefix_entries:
                check_bool_like(entry, f"{name}(...) item")
                truth = static_bool_like_value_truth(entry)
                if name == "all" and truth is False:
                    return AbstractValue.of_type("bool", const_value=False, origin=name)
                if name == "any" and truth is True:
                    return AbstractValue.of_type("bool", const_value=True, origin=name)
            return AbstractValue.of_type("bool", origin=name)
        if env is not None:
            items = dynamic_iterable_bool_reduction_items(name, args[0], env)
            if items:
                for item in items:
                    check_bool_like(item, f"{name}(...) item")
                return AbstractValue.of_type("bool", origin=name)
        item = iter_element_value_from_storage(args[0], f"{name} item")
        check_bool_like(item, f"{name}(...) item")
        return AbstractValue.of_type("bool", origin=name)

    def _infer_iterable_sum_call(
        self: _IterableCallsHost, args: list[AbstractValue]
    ) -> AbstractValue:
        check_numeric_like = (
            # Cross-responsibility host contract.
            self._check_numeric_like  # pyright: ignore[reportPrivateUsage]
        )
        static_iterable_entries = (
            # Cross-responsibility host contract.
            self._static_iterable_entries  # pyright: ignore[reportPrivateUsage]
        )
        infer_binop = (
            # Cross-responsibility host contract.
            self._infer_binop  # pyright: ignore[reportPrivateUsage]
        )
        static_iterable_prefix_entries = (
            # Cross-responsibility host contract.
            self._static_iterable_prefix_entries  # pyright: ignore[reportPrivateUsage]
        )
        iter_element_value_from_storage = (
            # Cross-responsibility host contract.
            self._iter_element_value_from_storage  # pyright: ignore[reportPrivateUsage]
        )
        static_iterable_len = (
            # Cross-responsibility host contract.
            self._static_iterable_len  # pyright: ignore[reportPrivateUsage]
        )
        if len(args) not in {1, 2}:
            raise TypeFlowError("sum(...) expects 1 or 2 arguments")
        start = (
            args[1]
            if len(args) == 2
            else AbstractValue.of_type("int64", const_value=0, origin="sum start")
        )
        check_numeric_like(start, "sum(...) start")
        entries = static_iterable_entries(args[0])
        if entries is not None:
            result = start
            for entry in entries:
                check_numeric_like(entry, "sum(...) item")
                result = infer_binop("+", result, entry)
            return result.with_type_set(result.type_set, origin="sum")
        prefix_entries = static_iterable_prefix_entries(args[0])
        if prefix_entries:
            result = start
            for entry in prefix_entries:
                check_numeric_like(entry, "sum(...) item")
                result = infer_binop("+", result, entry)
            item = iter_element_value_from_storage(args[0], "sum item")
            check_numeric_like(item, "sum(...) item")
            added = infer_binop("+", result, item)
            return result.with_type_set(result.type_set, origin="sum").join(
                added.with_type_set(added.type_set, origin="sum"),
                max_members=self.max_variant_members,
            )
        item = iter_element_value_from_storage(args[0], "sum item")
        check_numeric_like(item, "sum(...) item")
        added = infer_binop("+", start, item)
        length = static_iterable_len(args[0])
        if length == 0:
            return start.with_type_set(start.type_set, origin="sum")
        if length is not None and length > 0:
            return added.with_type_set(added.type_set, origin="sum")
        return start.with_type_set(start.type_set, origin="sum").join(
            added.with_type_set(added.type_set, origin="sum"),
            max_members=self.max_variant_members,
        )
