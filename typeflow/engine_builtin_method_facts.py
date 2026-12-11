"""TypeFlow builtin method static fact responsibilities."""

from __future__ import annotations

__all__ = ["BuiltinMethodFacts"]

from collections.abc import Iterable, Sequence
from typing import Protocol

from typeflow.domain import (
    UNKNOWN_CONST,
    AbstractValue,
    TypeEnv,
    TypeSet,
)
from typeflow.engine_helpers import (
    dynamic_dict_key_marker,
    is_static_dict_key,
    normalize_static_dict_entries,
)
from typeflow.engine_model import TypeFlowError
from typeflow.model import Expr, MethodCall
from typeflow.types import TypeKind

_EMPTY_STRING_SET: frozenset[str] = frozenset()


class _BuiltinMethodFactsHost(Protocol):
    """Minimal host collaboration contract required for updating builtin static facts."""

    def _update_static_list_entries_fact(
        self,
        expr: MethodCall,
        receiver: AbstractValue,
        args: list[AbstractValue],
        env: TypeEnv,
    ) -> TypeEnv | None: ...

    def _update_static_list_entries_extend(
        self,
        expr: MethodCall,
        receiver: AbstractValue,
        list_entries: tuple[AbstractValue, ...],
        list_element_type: str | None,
        args: list[AbstractValue],
        env: TypeEnv,
    ) -> TypeEnv | None: ...

    def _update_static_list_indexed_mutation(
        self,
        expr: MethodCall,
        receiver: AbstractValue,
        list_entries: tuple[AbstractValue, ...],
        list_element_type: str | None,
        args: list[AbstractValue],
        env: TypeEnv,
    ) -> TypeEnv | None: ...

    def _update_static_list_ordered_mutation(
        self,
        expr: MethodCall,
        receiver: AbstractValue,
        list_entries: tuple[AbstractValue, ...],
        args: list[AbstractValue],
        env: TypeEnv,
    ) -> TypeEnv | None: ...

    def _update_static_list_prefix_insert(
        self,
        expr: MethodCall,
        receiver: AbstractValue,
        list_prefix: tuple[AbstractValue, ...],
        args: list[AbstractValue],
        env: TypeEnv,
    ) -> TypeEnv | None: ...

    def _update_static_list_prefix_fact(
        self,
        expr: MethodCall,
        receiver: AbstractValue,
        args: list[AbstractValue],
        env: TypeEnv,
    ) -> TypeEnv | None: ...

    def _update_static_list_prefix_pop(
        self,
        expr: MethodCall,
        receiver: AbstractValue,
        list_prefix: tuple[AbstractValue, ...],
        args: list[AbstractValue],
        env: TypeEnv,
    ) -> TypeEnv | None: ...

    def _update_static_dict_update_fact(
        self,
        expr: MethodCall,
        receiver: AbstractValue,
        dict_entries: tuple[tuple[object, AbstractValue], ...],
        args: list[AbstractValue],
        env: TypeEnv,
    ) -> TypeEnv | None: ...

    def _update_static_set_fact(
        self,
        expr: MethodCall,
        receiver: AbstractValue,
        args: list[AbstractValue],
        env: TypeEnv,
    ) -> TypeEnv | None: ...

    def _update_static_dict_fact(
        self,
        expr: MethodCall,
        receiver: AbstractValue,
        args: list[AbstractValue],
        env: TypeEnv,
    ) -> TypeEnv | None: ...

    def _update_static_dict_remove_fact(
        self,
        expr: MethodCall,
        receiver: AbstractValue,
        dict_entries: tuple[tuple[object, AbstractValue], ...],
        args: list[AbstractValue],
        env: TypeEnv,
    ) -> TypeEnv | None: ...

    def _update_static_dict_pop_fact(
        self,
        expr: MethodCall,
        receiver: AbstractValue,
        dict_entries: tuple[tuple[object, AbstractValue], ...],
        args: list[AbstractValue],
        env: TypeEnv,
    ) -> TypeEnv | None: ...

    def _update_static_dict_setdefault_fact(
        self,
        expr: MethodCall,
        receiver: AbstractValue,
        dict_entries: tuple[tuple[object, AbstractValue], ...],
        args: list[AbstractValue],
        env: TypeEnv,
    ) -> TypeEnv | None: ...

    def _update_static_clear_fact(
        self,
        expr: MethodCall,
        receiver: AbstractValue,
        args: list[AbstractValue],
        env: TypeEnv,
    ) -> TypeEnv | None: ...

    def _builtin_mutation_written_values(
        self, name: str, args: list[AbstractValue]
    ) -> tuple[AbstractValue, ...]: ...

    def _static_list_entries(
        self, receiver: AbstractValue
    ) -> tuple[AbstractValue, ...] | None: ...

    def _static_list_prefix_entries(
        self, receiver: AbstractValue
    ) -> tuple[AbstractValue, ...] | None: ...

    def _static_dict_entries(
        self, receiver: AbstractValue
    ) -> tuple[tuple[object, AbstractValue], ...] | None: ...

    def _static_iterable_entries(
        self, value: AbstractValue
    ) -> tuple[AbstractValue, ...] | None: ...

    def _static_iterable_prefix_entries(
        self, value: AbstractValue
    ) -> tuple[AbstractValue, ...] | None: ...

    def _static_iterable_prefix_tail_child_facts(
        self, value: AbstractValue
    ) -> tuple[frozenset[str], frozenset[str]] | None: ...

    def _static_dict_constructor_entries(
        self, source: AbstractValue
    ) -> tuple[tuple[object, AbstractValue], ...] | None: ...

    def _static_dict_prefix_update_entries(
        self, entries: tuple[tuple[object, AbstractValue], ...], source: AbstractValue
    ) -> tuple[tuple[object, AbstractValue], ...] | None: ...

    def _static_dict_dynamic_key_cannot_match(
        self, entries: tuple[tuple[object, AbstractValue], ...], index: AbstractValue
    ) -> bool: ...

    def _static_dict_dynamic_remove_entries(
        self,
        entries: tuple[tuple[object, AbstractValue], ...],
        key_value: AbstractValue,
    ) -> tuple[tuple[object, AbstractValue], ...] | None: ...

    def _static_dict_dynamic_update_entry(
        self,
        entries: tuple[tuple[object, AbstractValue], ...],
        source: AbstractValue,
        *,
        require_disjoint: bool = True,
    ) -> tuple[object, AbstractValue] | None: ...

    def _static_dict_popitem_updated_entries(
        self, entries: tuple[tuple[object, AbstractValue], ...]
    ) -> tuple[tuple[object, AbstractValue], ...]: ...

    def _apply_static_dict_update_entries(
        self,
        target_entries: tuple[tuple[object, AbstractValue], ...],
        update_entries: tuple[tuple[object, AbstractValue], ...],
    ) -> tuple[tuple[object, AbstractValue], ...]: ...

    def _static_list_remove_entries(
        self, entries: tuple[AbstractValue, ...], target: AbstractValue
    ) -> tuple[AbstractValue, ...] | tuple[str, tuple[AbstractValue, ...]] | None: ...

    def _static_list_sort_entries(
        self, entries: tuple[AbstractValue, ...], *, reverse: bool = False
    ) -> tuple[AbstractValue, ...] | None: ...

    def _static_list_sort_entries_by_key(
        self,
        entries: tuple[AbstractValue, ...],
        key: AbstractValue,
        env: TypeEnv,
        *,
        reverse: bool = False,
        call_site: str | None = None,
    ) -> tuple[AbstractValue, ...] | None: ...

    def _list_sort_key_reverse_args(
        self, args: list[AbstractValue]
    ) -> tuple[AbstractValue | None, AbstractValue | None]: ...

    def _list_prefix_const(
        self,
        entries: Iterable[AbstractValue],
        *,
        tail_local_ref_targets: frozenset[str] = _EMPTY_STRING_SET,
        tail_contained_object_ids: frozenset[str] = _EMPTY_STRING_SET,
        tail_child_facts_known: bool = False,
    ) -> object: ...

    def _list_prefix_const_preserving_tail(
        self, receiver: AbstractValue, entries: Iterable[AbstractValue]
    ) -> object: ...

    def _receiver_has_kind(self, receiver: AbstractValue, kind: TypeKind) -> bool: ...

    def _single_container_element_storage(
        self, receiver: AbstractValue, kind: TypeKind
    ) -> str | None: ...

    def _coerce_value_for_static_container_storage(
        self, value: AbstractValue, storage_type: str | None
    ) -> AbstractValue: ...

    def _dynamic_entries_from_sized_iterable(
        self, source: AbstractValue, origin: str
    ) -> tuple[AbstractValue, ...] | None: ...

    def _dynamic_static_list_insert_entries(
        self, entries: tuple[AbstractValue, ...], item: AbstractValue
    ) -> tuple[AbstractValue, ...]: ...

    def _dynamic_list_prefix_insert_entries(
        self, prefix: tuple[AbstractValue, ...], item: AbstractValue
    ) -> tuple[AbstractValue, ...]: ...

    def _dynamic_static_list_pop_entries(
        self, entries: tuple[AbstractValue, ...]
    ) -> tuple[AbstractValue, ...]: ...

    def _dynamic_static_set_pop_entries(
        self, entries: tuple[AbstractValue, ...]
    ) -> tuple[AbstractValue, ...]: ...

    def _normalize_list_insert_index(self, index: int, length: int) -> int: ...

    def _static_set_maybe_present_entry(
        self, value: AbstractValue
    ) -> AbstractValue: ...

    def _static_set_multi_entries(
        self, name: str, receiver: AbstractValue, args: Sequence[AbstractValue]
    ) -> tuple[AbstractValue, ...] | None: ...

    def _static_set_remove_entries(
        self, entries: tuple[AbstractValue, ...], item: AbstractValue
    ) -> tuple[AbstractValue, ...]: ...

    def _type_set_assignable_to(self, actual: TypeSet, expected: str) -> bool: ...

    def _iter_element_local_ref_targets(
        self, iterable: AbstractValue
    ) -> frozenset[str]: ...

    def _iter_element_contained_object_ids(
        self, iterable: AbstractValue
    ) -> frozenset[str]: ...

    def _values_local_ref_targets(
        self, values: Iterable[AbstractValue], env: TypeEnv | None = None
    ) -> frozenset[str]: ...

    def _values_contained_object_ids(
        self, values: Iterable[AbstractValue], env: TypeEnv | None = None
    ) -> frozenset[str]: ...

    def _clear_static_container_facts(
        self,
        receiver_expr: Expr,
        receiver: AbstractValue,
        env: TypeEnv,
        extra_values: Iterable[AbstractValue] = (),
    ) -> TypeEnv: ...

    def _replace_static_container_facts(
        self,
        receiver_expr: Expr,
        receiver: AbstractValue,
        const_value: object,
        env: TypeEnv,
        extra_values: Iterable[AbstractValue] = (),
    ) -> TypeEnv: ...


class BuiltinMethodFacts:
    """Update static container facts for a builtin method."""

    def _update_static_builtin_method_fact(
        self: _BuiltinMethodFactsHost,
        expr: MethodCall,
        receiver: AbstractValue,
        args: list[AbstractValue],
        env: TypeEnv,
    ) -> TypeEnv:
        """Update builtin method facts in static container responsibility order."""
        update_static_list_entries_fact = (
            # Cross-responsibility host contract.
            self._update_static_list_entries_fact  # pyright: ignore[reportPrivateUsage]
        )
        update_static_list_prefix_fact = (
            # Cross-responsibility host contract.
            self._update_static_list_prefix_fact  # pyright: ignore[reportPrivateUsage]
        )
        update_static_set_fact = (
            # Cross-responsibility host contract.
            self._update_static_set_fact  # pyright: ignore[reportPrivateUsage]
        )
        update_static_dict_fact = (
            # Cross-responsibility host contract.
            self._update_static_dict_fact  # pyright: ignore[reportPrivateUsage]
        )
        update_static_clear_fact = (
            # Cross-responsibility host contract.
            self._update_static_clear_fact  # pyright: ignore[reportPrivateUsage]
        )
        clear_static_container_facts = (
            # Cross-responsibility host contract.
            self._clear_static_container_facts  # pyright: ignore[reportPrivateUsage]
        )
        builtin_mutation_written_values = (
            # Cross-responsibility host contract.
            self._builtin_mutation_written_values  # pyright: ignore[reportPrivateUsage]
        )
        handled = update_static_list_entries_fact(expr, receiver, args, env)
        if handled is not None:
            return handled
        handled = update_static_list_prefix_fact(expr, receiver, args, env)
        if handled is not None:
            return handled
        handled = update_static_set_fact(expr, receiver, args, env)
        if handled is not None:
            return handled
        handled = update_static_dict_fact(expr, receiver, args, env)
        if handled is not None:
            return handled
        handled = update_static_clear_fact(expr, receiver, args, env)
        if handled is not None:
            return handled
        return clear_static_container_facts(
            expr.receiver,
            receiver,
            env,
            extra_values=builtin_mutation_written_values(expr.method_name, args),
        )

    def _update_static_list_entries_fact(
        self: _BuiltinMethodFactsHost,
        expr: MethodCall,
        receiver: AbstractValue,
        args: list[AbstractValue],
        env: TypeEnv,
    ) -> TypeEnv | None:
        """Handle list_entries facts for static builtins."""
        static_list_entries = (
            # Cross-responsibility host contract.
            self._static_list_entries  # pyright: ignore[reportPrivateUsage]
        )
        receiver_has_kind = (
            # Cross-responsibility host contract.
            self._receiver_has_kind  # pyright: ignore[reportPrivateUsage]
        )
        single_container_element_storage = (
            # Cross-responsibility host contract.
            self._single_container_element_storage  # pyright: ignore[reportPrivateUsage]
        )
        coerce_value_for_static_container_storage = (
            # Cross-responsibility host contract.
            self._coerce_value_for_static_container_storage  # pyright: ignore[reportPrivateUsage]
        )
        update_static_list_entries_extend = (
            # Cross-responsibility host contract.
            self._update_static_list_entries_extend  # pyright: ignore[reportPrivateUsage]
        )
        update_static_list_indexed_mutation = (
            # Cross-responsibility host contract.
            self._update_static_list_indexed_mutation  # pyright: ignore[reportPrivateUsage]
        )
        update_static_list_ordered_mutation = (
            # Cross-responsibility host contract.
            self._update_static_list_ordered_mutation  # pyright: ignore[reportPrivateUsage]
        )
        replace_static_container_facts = (
            # Cross-responsibility host contract.
            self._replace_static_container_facts  # pyright: ignore[reportPrivateUsage]
        )
        list_entries = static_list_entries(receiver)
        if list_entries is not None and receiver_has_kind(receiver, TypeKind.LIST):
            list_element_type = single_container_element_storage(
                receiver, TypeKind.LIST
            )
            if expr.method_name == "append" and len(args) == 1:
                item = coerce_value_for_static_container_storage(
                    args[0], list_element_type
                )
                return replace_static_container_facts(
                    expr.receiver, receiver, (*list_entries, item), env
                )
            if expr.method_name == "extend" and len(args) == 1:
                return update_static_list_entries_extend(
                    expr,
                    receiver,
                    list_entries,
                    list_element_type,
                    args,
                    env,
                )
            if expr.method_name in {"insert", "pop"}:
                handled = update_static_list_indexed_mutation(
                    expr, receiver, list_entries, list_element_type, args, env
                )
                if handled is not None:
                    return handled
            if expr.method_name in {"remove", "reverse", "sort", "clear"}:
                handled = update_static_list_ordered_mutation(
                    expr, receiver, list_entries, args, env
                )
                if handled is not None:
                    return handled

    def _update_static_list_indexed_mutation(
        self: _BuiltinMethodFactsHost,
        expr: MethodCall,
        receiver: AbstractValue,
        list_entries: tuple[AbstractValue, ...],
        list_element_type: str | None,
        args: list[AbstractValue],
        env: TypeEnv,
    ) -> TypeEnv | None:
        """Handle insert/pop index changes for a static list."""
        coerce_value_for_static_container_storage = (
            # Cross-responsibility host contract.
            self._coerce_value_for_static_container_storage  # pyright: ignore[reportPrivateUsage]
        )
        type_set_assignable_to = (
            # Cross-responsibility host contract.
            self._type_set_assignable_to  # pyright: ignore[reportPrivateUsage]
        )
        dynamic_static_list_insert_entries = (
            # Cross-responsibility host contract.
            self._dynamic_static_list_insert_entries  # pyright: ignore[reportPrivateUsage]
        )
        normalize_list_insert_index = (
            # Cross-responsibility host contract.
            self._normalize_list_insert_index  # pyright: ignore[reportPrivateUsage]
        )
        replace_static_container_facts = (
            # Cross-responsibility host contract.
            self._replace_static_container_facts  # pyright: ignore[reportPrivateUsage]
        )
        clear_static_container_facts = (
            # Cross-responsibility host contract.
            self._clear_static_container_facts  # pyright: ignore[reportPrivateUsage]
        )
        dynamic_static_list_pop_entries = (
            # Cross-responsibility host contract.
            self._dynamic_static_list_pop_entries  # pyright: ignore[reportPrivateUsage]
        )
        if expr.method_name == "insert" and len(args) == 2:
            item = coerce_value_for_static_container_storage(args[1], list_element_type)
            if not isinstance(args[0].const_value, int):
                if not list_entries and type_set_assignable_to(
                    args[0].type_set, "int64"
                ):
                    return replace_static_container_facts(
                        expr.receiver, receiver, (item,), env
                    )
                if type_set_assignable_to(args[0].type_set, "int64"):
                    updated = dynamic_static_list_insert_entries(list_entries, item)
                    return replace_static_container_facts(
                        expr.receiver, receiver, updated, env
                    )
                return clear_static_container_facts(
                    expr.receiver, receiver, env, extra_values=(item,)
                )
            position = normalize_list_insert_index(
                args[0].const_value, len(list_entries)
            )
            updated = list(list_entries)
            updated.insert(position, item)
            return replace_static_container_facts(
                expr.receiver, receiver, tuple(updated), env
            )
        if expr.method_name != "pop":
            return None
        if not list_entries:
            return clear_static_container_facts(expr.receiver, receiver, env)
        if not args:
            return replace_static_container_facts(
                expr.receiver, receiver, tuple(list_entries[:-1]), env
            )
        if len(args) == 1 and isinstance(args[0].const_value, int):
            position = args[0].const_value
            if position < 0:
                position += len(list_entries)
            if position < 0 or position >= len(list_entries):
                raise TypeFlowError(f"list index {args[0].const_value} is out of range")
            updated = list(list_entries)
            _ = updated.pop(position)
            return replace_static_container_facts(
                expr.receiver, receiver, tuple(updated), env
            )
        if len(args) == 1 and type_set_assignable_to(args[0].type_set, "int64"):
            updated = dynamic_static_list_pop_entries(list_entries)
            return replace_static_container_facts(expr.receiver, receiver, updated, env)
        return None

    def _update_static_list_ordered_mutation(
        self: _BuiltinMethodFactsHost,
        expr: MethodCall,
        receiver: AbstractValue,
        list_entries: tuple[AbstractValue, ...],
        args: list[AbstractValue],
        env: TypeEnv,
    ) -> TypeEnv | None:
        """Handle remove/reverse/sort/clear mutations on a static list."""
        static_list_remove_entries = (
            # Cross-responsibility host contract.
            self._static_list_remove_entries  # pyright: ignore[reportPrivateUsage]
        )
        replace_static_container_facts = (
            # Cross-responsibility host contract.
            self._replace_static_container_facts  # pyright: ignore[reportPrivateUsage]
        )
        clear_static_container_facts = (
            # Cross-responsibility host contract.
            self._clear_static_container_facts  # pyright: ignore[reportPrivateUsage]
        )
        list_sort_key_reverse_args = (
            # Cross-responsibility host contract.
            self._list_sort_key_reverse_args  # pyright: ignore[reportPrivateUsage]
        )
        static_list_sort_entries_by_key = (
            # Cross-responsibility host contract.
            self._static_list_sort_entries_by_key  # pyright: ignore[reportPrivateUsage]
        )
        static_list_sort_entries = (
            # Cross-responsibility host contract.
            self._static_list_sort_entries  # pyright: ignore[reportPrivateUsage]
        )
        if expr.method_name == "remove" and len(args) == 1:
            updated = static_list_remove_entries(list_entries, args[0])
            if updated is None:
                return clear_static_container_facts(expr.receiver, receiver, env)
            return replace_static_container_facts(expr.receiver, receiver, updated, env)
        if expr.method_name == "reverse" and not args:
            return replace_static_container_facts(
                expr.receiver, receiver, tuple(reversed(list_entries)), env
            )
        if expr.method_name == "sort" and len(args) <= 2:
            key, reverse_arg = list_sort_key_reverse_args(args)
            reverse = False
            if reverse_arg is not None:
                if not isinstance(reverse_arg.const_value, bool):
                    return clear_static_container_facts(expr.receiver, receiver, env)
                reverse = reverse_arg.const_value
            updated = (
                static_list_sort_entries_by_key(
                    list_entries,
                    key,
                    env,
                    reverse=reverse,
                    call_site=f"method:{id(expr)}",
                )
                if key is not None
                else static_list_sort_entries(list_entries, reverse=reverse)
            )
            if updated is None:
                return clear_static_container_facts(expr.receiver, receiver, env)
            return replace_static_container_facts(expr.receiver, receiver, updated, env)
        if expr.method_name == "clear" and not args:
            return replace_static_container_facts(expr.receiver, receiver, (), env)
        return None

    def _update_static_list_entries_extend(
        self: _BuiltinMethodFactsHost,
        expr: MethodCall,
        receiver: AbstractValue,
        list_entries: tuple[AbstractValue, ...],
        list_element_type: str | None,
        args: list[AbstractValue],
        env: TypeEnv,
    ) -> TypeEnv | None:
        """Handle static entries and tail facts for list.extend."""
        static_iterable_entries = (
            # Cross-responsibility host contract.
            self._static_iterable_entries  # pyright: ignore[reportPrivateUsage]
        )
        coerce_value_for_static_container_storage = (
            # Cross-responsibility host contract.
            self._coerce_value_for_static_container_storage  # pyright: ignore[reportPrivateUsage]
        )
        replace_static_container_facts = (
            # Cross-responsibility host contract.
            self._replace_static_container_facts  # pyright: ignore[reportPrivateUsage]
        )
        dynamic_entries_from_sized_iterable = (
            # Cross-responsibility host contract.
            self._dynamic_entries_from_sized_iterable  # pyright: ignore[reportPrivateUsage]
        )
        static_iterable_prefix_entries = (
            # Cross-responsibility host contract.
            self._static_iterable_prefix_entries  # pyright: ignore[reportPrivateUsage]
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
        list_prefix_const = (
            # Cross-responsibility host contract.
            self._list_prefix_const  # pyright: ignore[reportPrivateUsage]
        )
        values_local_ref_targets = (
            # Cross-responsibility host contract.
            self._values_local_ref_targets  # pyright: ignore[reportPrivateUsage]
        )
        values_contained_object_ids = (
            # Cross-responsibility host contract.
            self._values_contained_object_ids  # pyright: ignore[reportPrivateUsage]
        )
        source = args[0]
        extension = static_iterable_entries(source)
        if extension is not None:
            extension = tuple(
                coerce_value_for_static_container_storage(item, list_element_type)
                for item in extension
            )
            return replace_static_container_facts(
                expr.receiver, receiver, (*list_entries, *extension), env
            )

        dynamic_extension = dynamic_entries_from_sized_iterable(source, "list.extend")
        if dynamic_extension is not None:
            dynamic_extension = tuple(
                coerce_value_for_static_container_storage(item, list_element_type)
                for item in dynamic_extension
            )
            return replace_static_container_facts(
                expr.receiver, receiver, (*list_entries, *dynamic_extension), env
            )

        prefix_extension = static_iterable_prefix_entries(source)
        if prefix_extension is not None:
            prefix_extension = tuple(
                coerce_value_for_static_container_storage(item, list_element_type)
                for item in prefix_extension
            )
            tail_facts = static_iterable_prefix_tail_child_facts(source)
            tail_local_ref_targets, tail_contained_object_ids = (
                tail_facts
                if tail_facts is not None
                else (
                    iter_element_local_ref_targets(source),
                    iter_element_contained_object_ids(source),
                )
            )
            return replace_static_container_facts(
                expr.receiver,
                receiver,
                list_prefix_const(
                    (*list_entries, *prefix_extension),
                    tail_local_ref_targets=tail_local_ref_targets,
                    tail_contained_object_ids=tail_contained_object_ids,
                    tail_child_facts_known=True,
                ),
                env,
                extra_values=(source,),
            )

        return replace_static_container_facts(
            expr.receiver,
            receiver,
            list_prefix_const(
                list_entries,
                tail_local_ref_targets=values_local_ref_targets((source,), env),
                tail_contained_object_ids=values_contained_object_ids((source,), env),
                tail_child_facts_known=True,
            ),
            env,
            extra_values=(source,),
        )

    def _update_static_list_prefix_fact(
        self: _BuiltinMethodFactsHost,
        expr: MethodCall,
        receiver: AbstractValue,
        args: list[AbstractValue],
        env: TypeEnv,
    ) -> TypeEnv | None:
        """Handle list_prefix facts for static builtins."""
        static_list_prefix_entries = (
            # Cross-responsibility host contract.
            self._static_list_prefix_entries  # pyright: ignore[reportPrivateUsage]
        )
        receiver_has_kind = (
            # Cross-responsibility host contract.
            self._receiver_has_kind  # pyright: ignore[reportPrivateUsage]
        )
        replace_static_container_facts = (
            # Cross-responsibility host contract.
            self._replace_static_container_facts  # pyright: ignore[reportPrivateUsage]
        )
        list_prefix_const_preserving_tail = (
            # Cross-responsibility host contract.
            self._list_prefix_const_preserving_tail  # pyright: ignore[reportPrivateUsage]
        )
        update_static_list_prefix_pop = (
            # Cross-responsibility host contract.
            self._update_static_list_prefix_pop  # pyright: ignore[reportPrivateUsage]
        )
        update_static_list_prefix_insert = (
            # Cross-responsibility host contract.
            self._update_static_list_prefix_insert  # pyright: ignore[reportPrivateUsage]
        )
        static_list_remove_entries = (
            # Cross-responsibility host contract.
            self._static_list_remove_entries  # pyright: ignore[reportPrivateUsage]
        )
        clear_static_container_facts = (
            # Cross-responsibility host contract.
            self._clear_static_container_facts  # pyright: ignore[reportPrivateUsage]
        )
        list_prefix = static_list_prefix_entries(receiver)
        if list_prefix is not None and receiver_has_kind(receiver, TypeKind.LIST):
            if expr.method_name in {"append", "extend"} and len(args) == 1:
                return replace_static_container_facts(
                    expr.receiver,
                    receiver,
                    list_prefix_const_preserving_tail(receiver, list_prefix),
                    env,
                    extra_values=(args[0],),
                )
            if expr.method_name == "pop":
                return update_static_list_prefix_pop(
                    expr, receiver, list_prefix, args, env
                )
            if expr.method_name == "insert" and len(args) == 2:
                return update_static_list_prefix_insert(
                    expr, receiver, list_prefix, args, env
                )
            if expr.method_name == "remove" and len(args) == 1:
                updated = static_list_remove_entries(list_prefix, args[0])
                if updated is not None:
                    if not (len(updated) == 2 and updated[0] == "list_prefix"):
                        updated_entries = tuple(
                            item for item in updated if isinstance(item, AbstractValue)
                        )
                        updated = list_prefix_const_preserving_tail(
                            receiver, updated_entries
                        )
                    return replace_static_container_facts(
                        expr.receiver, receiver, updated, env
                    )
                return clear_static_container_facts(expr.receiver, receiver, env)
            if expr.method_name in {"reverse", "sort"}:
                return clear_static_container_facts(expr.receiver, receiver, env)
            if expr.method_name == "clear" and not args:
                return replace_static_container_facts(expr.receiver, receiver, (), env)

    def _update_static_list_prefix_insert(
        self: _BuiltinMethodFactsHost,
        expr: MethodCall,
        receiver: AbstractValue,
        list_prefix: tuple[AbstractValue, ...],
        args: list[AbstractValue],
        env: TypeEnv,
    ) -> TypeEnv | None:
        """Handle list prefix insert with an unknown tail."""
        single_container_element_storage = (
            # Cross-responsibility host contract.
            self._single_container_element_storage  # pyright: ignore[reportPrivateUsage]
        )
        coerce_value_for_static_container_storage = (
            # Cross-responsibility host contract.
            self._coerce_value_for_static_container_storage  # pyright: ignore[reportPrivateUsage]
        )
        replace_static_container_facts = (
            # Cross-responsibility host contract.
            self._replace_static_container_facts  # pyright: ignore[reportPrivateUsage]
        )
        list_prefix_const_preserving_tail = (
            # Cross-responsibility host contract.
            self._list_prefix_const_preserving_tail  # pyright: ignore[reportPrivateUsage]
        )
        type_set_assignable_to = (
            # Cross-responsibility host contract.
            self._type_set_assignable_to  # pyright: ignore[reportPrivateUsage]
        )
        dynamic_list_prefix_insert_entries = (
            # Cross-responsibility host contract.
            self._dynamic_list_prefix_insert_entries  # pyright: ignore[reportPrivateUsage]
        )
        clear_static_container_facts = (
            # Cross-responsibility host contract.
            self._clear_static_container_facts  # pyright: ignore[reportPrivateUsage]
        )
        list_element_type = single_container_element_storage(receiver, TypeKind.LIST)
        item = coerce_value_for_static_container_storage(args[1], list_element_type)
        index = args[0].const_value
        if isinstance(index, int) and index >= 0:
            if index <= len(list_prefix):
                updated = list(list_prefix)
                updated.insert(index, item)
                return replace_static_container_facts(
                    expr.receiver,
                    receiver,
                    list_prefix_const_preserving_tail(receiver, updated),
                    env,
                )
            return replace_static_container_facts(
                expr.receiver,
                receiver,
                list_prefix_const_preserving_tail(receiver, list_prefix),
                env,
                extra_values=(item,),
            )
        if isinstance(index, int) and index < 0:
            keep = max(0, len(list_prefix) + index)
            return replace_static_container_facts(
                expr.receiver,
                receiver,
                list_prefix_const_preserving_tail(receiver, list_prefix[:keep]),
                env,
                extra_values=(item,),
            )
        if type_set_assignable_to(args[0].type_set, "int64"):
            updated = dynamic_list_prefix_insert_entries(list_prefix, item)
            return replace_static_container_facts(
                expr.receiver,
                receiver,
                list_prefix_const_preserving_tail(receiver, updated),
                env,
                extra_values=(item,),
            )
        return clear_static_container_facts(
            expr.receiver, receiver, env, extra_values=(item,)
        )

    def _update_static_list_prefix_pop(
        self: _BuiltinMethodFactsHost,
        expr: MethodCall,
        receiver: AbstractValue,
        list_prefix: tuple[AbstractValue, ...],
        args: list[AbstractValue],
        env: TypeEnv,
    ) -> TypeEnv | None:
        """Update pop facts for a list prefix with an unknown tail."""
        replace_static_container_facts = (
            # Cross-responsibility host contract.
            self._replace_static_container_facts  # pyright: ignore[reportPrivateUsage]
        )
        list_prefix_const_preserving_tail = (
            # Cross-responsibility host contract.
            self._list_prefix_const_preserving_tail  # pyright: ignore[reportPrivateUsage]
        )
        type_set_assignable_to = (
            # Cross-responsibility host contract.
            self._type_set_assignable_to  # pyright: ignore[reportPrivateUsage]
        )
        dynamic_static_list_pop_entries = (
            # Cross-responsibility host contract.
            self._dynamic_static_list_pop_entries  # pyright: ignore[reportPrivateUsage]
        )
        clear_static_container_facts = (
            # Cross-responsibility host contract.
            self._clear_static_container_facts  # pyright: ignore[reportPrivateUsage]
        )
        if not args:
            return replace_static_container_facts(
                expr.receiver,
                receiver,
                list_prefix_const_preserving_tail(receiver, list_prefix[:-1]),
                env,
            )
        if (
            len(args) == 1
            and isinstance(args[0].const_value, int)
            and args[0].const_value >= 0
        ):
            position = args[0].const_value
            if position < len(list_prefix):
                updated = list(list_prefix)
                _ = updated.pop(position)
                return replace_static_container_facts(
                    expr.receiver,
                    receiver,
                    list_prefix_const_preserving_tail(receiver, updated),
                    env,
                )
            return replace_static_container_facts(
                expr.receiver,
                receiver,
                list_prefix_const_preserving_tail(receiver, list_prefix),
                env,
            )
        if (
            len(args) == 1
            and isinstance(args[0].const_value, int)
            and args[0].const_value < 0
        ):
            keep = max(0, len(list_prefix) + args[0].const_value)
            return replace_static_container_facts(
                expr.receiver,
                receiver,
                list_prefix_const_preserving_tail(receiver, list_prefix[:keep]),
                env,
            )
        if len(args) == 1 and type_set_assignable_to(args[0].type_set, "int64"):
            updated = dynamic_static_list_pop_entries(list_prefix)
            return replace_static_container_facts(
                expr.receiver,
                receiver,
                list_prefix_const_preserving_tail(receiver, updated),
                env,
            )
        return clear_static_container_facts(expr.receiver, receiver, env)

    def _update_static_set_fact(
        self: _BuiltinMethodFactsHost,
        expr: MethodCall,
        receiver: AbstractValue,
        args: list[AbstractValue],
        env: TypeEnv,
    ) -> TypeEnv | None:
        """Handle set facts for static builtins."""
        receiver_has_kind = (
            # Cross-responsibility host contract.
            self._receiver_has_kind  # pyright: ignore[reportPrivateUsage]
        )
        static_list_entries = (
            # Cross-responsibility host contract.
            self._static_list_entries  # pyright: ignore[reportPrivateUsage]
        )
        single_container_element_storage = (
            # Cross-responsibility host contract.
            self._single_container_element_storage  # pyright: ignore[reportPrivateUsage]
        )
        coerce_value_for_static_container_storage = (
            # Cross-responsibility host contract.
            self._coerce_value_for_static_container_storage  # pyright: ignore[reportPrivateUsage]
        )
        static_set_maybe_present_entry = (
            # Cross-responsibility host contract.
            self._static_set_maybe_present_entry  # pyright: ignore[reportPrivateUsage]
        )
        replace_static_container_facts = (
            # Cross-responsibility host contract.
            self._replace_static_container_facts  # pyright: ignore[reportPrivateUsage]
        )
        static_set_multi_entries = (
            # Cross-responsibility host contract.
            self._static_set_multi_entries  # pyright: ignore[reportPrivateUsage]
        )
        clear_static_container_facts = (
            # Cross-responsibility host contract.
            self._clear_static_container_facts  # pyright: ignore[reportPrivateUsage]
        )
        static_set_remove_entries = (
            # Cross-responsibility host contract.
            self._static_set_remove_entries  # pyright: ignore[reportPrivateUsage]
        )
        dynamic_static_set_pop_entries = (
            # Cross-responsibility host contract.
            self._dynamic_static_set_pop_entries  # pyright: ignore[reportPrivateUsage]
        )
        if receiver_has_kind(receiver, TypeKind.SET):
            set_entries = static_list_entries(receiver)
            if set_entries is not None:
                set_element_type = single_container_element_storage(
                    receiver, TypeKind.SET
                )
                if expr.method_name == "add" and len(args) == 1:
                    item = coerce_value_for_static_container_storage(
                        args[0], set_element_type
                    )
                    if item.const_value is UNKNOWN_CONST:
                        maybe_item = static_set_maybe_present_entry(item)
                        return replace_static_container_facts(
                            expr.receiver, receiver, (*set_entries, maybe_item), env
                        )
                    if any(
                        entry.const_value == item.const_value for entry in set_entries
                    ):
                        return replace_static_container_facts(
                            expr.receiver, receiver, set_entries, env
                        )
                    return replace_static_container_facts(
                        expr.receiver, receiver, (*set_entries, item), env
                    )
                if expr.method_name == "update":
                    updated = static_set_multi_entries("union", receiver, args)
                    if updated is None:
                        return clear_static_container_facts(
                            expr.receiver, receiver, env, extra_values=args
                        )
                    return replace_static_container_facts(
                        expr.receiver, receiver, updated, env
                    )
                if expr.method_name in {
                    "intersection_update",
                    "difference_update",
                    "symmetric_difference_update",
                }:
                    if (
                        expr.method_name == "symmetric_difference_update"
                        and len(args) != 1
                    ):
                        return clear_static_container_facts(
                            expr.receiver, receiver, env, extra_values=args
                        )
                    op_name = expr.method_name.removesuffix("_update")
                    updated = static_set_multi_entries(op_name, receiver, args)
                    if updated is None:
                        extra_values = (
                            args
                            if expr.method_name == "symmetric_difference_update"
                            else ()
                        )
                        return clear_static_container_facts(
                            expr.receiver, receiver, env, extra_values=extra_values
                        )
                    return replace_static_container_facts(
                        expr.receiver, receiver, updated, env
                    )
                if expr.method_name in {"remove", "discard"} and len(args) == 1:
                    updated = static_set_remove_entries(set_entries, args[0])
                    return replace_static_container_facts(
                        expr.receiver, receiver, updated, env
                    )
                if expr.method_name == "pop" and not args:
                    return replace_static_container_facts(
                        expr.receiver,
                        receiver,
                        dynamic_static_set_pop_entries(set_entries),
                        env,
                    )
                if expr.method_name == "clear" and not args:
                    return replace_static_container_facts(
                        expr.receiver, receiver, (), env
                    )

    def _update_static_dict_fact(
        self: _BuiltinMethodFactsHost,
        expr: MethodCall,
        receiver: AbstractValue,
        args: list[AbstractValue],
        env: TypeEnv,
    ) -> TypeEnv | None:
        """Handle dict facts for static builtins."""
        static_dict_entries = (
            # Cross-responsibility host contract.
            self._static_dict_entries  # pyright: ignore[reportPrivateUsage]
        )
        replace_static_container_facts = (
            # Cross-responsibility host contract.
            self._replace_static_container_facts  # pyright: ignore[reportPrivateUsage]
        )
        update_static_dict_update_fact = (
            # Cross-responsibility host contract.
            self._update_static_dict_update_fact  # pyright: ignore[reportPrivateUsage]
        )
        update_static_dict_remove_fact = (
            # Cross-responsibility host contract.
            self._update_static_dict_remove_fact  # pyright: ignore[reportPrivateUsage]
        )
        update_static_dict_pop_fact = (
            # Cross-responsibility host contract.
            self._update_static_dict_pop_fact  # pyright: ignore[reportPrivateUsage]
        )
        static_dict_popitem_updated_entries = (
            # Cross-responsibility host contract.
            self._static_dict_popitem_updated_entries  # pyright: ignore[reportPrivateUsage]
        )
        update_static_dict_setdefault_fact = (
            # Cross-responsibility host contract.
            self._update_static_dict_setdefault_fact  # pyright: ignore[reportPrivateUsage]
        )
        dict_entries = static_dict_entries(receiver)
        if dict_entries is not None:
            if expr.method_name == "update" and not args:
                return replace_static_container_facts(
                    expr.receiver, receiver, dict_entries, env
                )
            if expr.method_name == "update" and args:
                return update_static_dict_update_fact(
                    expr, receiver, dict_entries, args, env
                )
            if expr.method_name == "remove":
                handled = update_static_dict_remove_fact(
                    expr, receiver, dict_entries, args, env
                )
                if handled is not None:
                    return handled
            if expr.method_name == "pop":
                handled = update_static_dict_pop_fact(
                    expr, receiver, dict_entries, args, env
                )
                if handled is not None:
                    return handled
            if expr.method_name == "popitem" and not args:
                updated = static_dict_popitem_updated_entries(dict_entries)
                return replace_static_container_facts(
                    expr.receiver, receiver, updated, env
                )
            if expr.method_name == "setdefault":
                handled = update_static_dict_setdefault_fact(
                    expr, receiver, dict_entries, args, env
                )
                if handled is not None:
                    return handled
            if expr.method_name == "clear" and not args:
                return replace_static_container_facts(expr.receiver, receiver, (), env)

    def _update_static_dict_remove_fact(
        self: _BuiltinMethodFactsHost,
        expr: MethodCall,
        receiver: AbstractValue,
        dict_entries: tuple[tuple[object, AbstractValue], ...],
        args: list[AbstractValue],
        env: TypeEnv,
    ) -> TypeEnv | None:
        """Handle key removal facts for static dict.remove."""
        replace_static_container_facts = (
            # Cross-responsibility host contract.
            self._replace_static_container_facts  # pyright: ignore[reportPrivateUsage]
        )
        static_dict_dynamic_key_cannot_match = (
            # Cross-responsibility host contract.
            self._static_dict_dynamic_key_cannot_match  # pyright: ignore[reportPrivateUsage]
        )
        static_dict_dynamic_remove_entries = (
            # Cross-responsibility host contract.
            self._static_dict_dynamic_remove_entries  # pyright: ignore[reportPrivateUsage]
        )
        if len(args) != 1:
            return None
        key = args[0]
        if is_static_dict_key(key.const_value):
            updated = tuple(
                (entry_key, item)
                for entry_key, item in dict_entries
                if entry_key != key.const_value
            )
            return replace_static_container_facts(expr.receiver, receiver, updated, env)
        if static_dict_dynamic_key_cannot_match(dict_entries, key):
            return replace_static_container_facts(
                expr.receiver, receiver, dict_entries, env
            )
        updated = static_dict_dynamic_remove_entries(dict_entries, key)
        if updated is not None:
            return replace_static_container_facts(expr.receiver, receiver, updated, env)
        return None

    def _update_static_dict_pop_fact(
        self: _BuiltinMethodFactsHost,
        expr: MethodCall,
        receiver: AbstractValue,
        dict_entries: tuple[tuple[object, AbstractValue], ...],
        args: list[AbstractValue],
        env: TypeEnv,
    ) -> TypeEnv | None:
        """Handle key removal and fail-closed facts for static dict.pop."""
        static_dict_dynamic_key_cannot_match = (
            # Cross-responsibility host contract.
            self._static_dict_dynamic_key_cannot_match  # pyright: ignore[reportPrivateUsage]
        )
        static_dict_dynamic_remove_entries = (
            # Cross-responsibility host contract.
            self._static_dict_dynamic_remove_entries  # pyright: ignore[reportPrivateUsage]
        )
        replace_static_container_facts = (
            # Cross-responsibility host contract.
            self._replace_static_container_facts  # pyright: ignore[reportPrivateUsage]
        )
        clear_static_container_facts = (
            # Cross-responsibility host contract.
            self._clear_static_container_facts  # pyright: ignore[reportPrivateUsage]
        )
        if len(args) not in {1, 2}:
            return None
        key = args[0]
        if not is_static_dict_key(key.const_value):
            if static_dict_dynamic_key_cannot_match(dict_entries, key):
                return replace_static_container_facts(
                    expr.receiver, receiver, dict_entries, env
                )
            updated = static_dict_dynamic_remove_entries(dict_entries, key)
            if updated is not None:
                return replace_static_container_facts(
                    expr.receiver, receiver, updated, env
                )
            return clear_static_container_facts(expr.receiver, receiver, env)
        updated = tuple(
            (entry_key, item)
            for entry_key, item in dict_entries
            if entry_key != key.const_value
        )
        return replace_static_container_facts(expr.receiver, receiver, updated, env)

    def _update_static_dict_setdefault_fact(
        self: _BuiltinMethodFactsHost,
        expr: MethodCall,
        receiver: AbstractValue,
        dict_entries: tuple[tuple[object, AbstractValue], ...],
        args: list[AbstractValue],
        env: TypeEnv,
    ) -> TypeEnv | None:
        """Handle default value and key facts for static dict.setdefault."""
        replace_static_container_facts = (
            # Cross-responsibility host contract.
            self._replace_static_container_facts  # pyright: ignore[reportPrivateUsage]
        )
        if len(args) not in {1, 2}:
            return None
        default = (
            args[1]
            if len(args) == 2
            else AbstractValue.of_type(
                "NoneType", const_value=None, origin="dict.setdefault default"
            )
        )
        key = args[0]
        if not is_static_dict_key(key.const_value):
            updated = normalize_static_dict_entries(
                (*dict_entries, (dynamic_dict_key_marker(key), default))
            )
            return replace_static_container_facts(expr.receiver, receiver, updated, env)
        if any(entry_key == key.const_value for entry_key, _ in dict_entries):
            return replace_static_container_facts(
                expr.receiver, receiver, dict_entries, env
            )
        return replace_static_container_facts(
            expr.receiver, receiver, (*dict_entries, (key.const_value, default)), env
        )

    def _update_static_dict_update_fact(
        self: _BuiltinMethodFactsHost,
        expr: MethodCall,
        receiver: AbstractValue,
        dict_entries: tuple[tuple[object, AbstractValue], ...],
        args: list[AbstractValue],
        env: TypeEnv,
    ) -> TypeEnv | None:
        """Apply source facts for static dict.update."""
        static_dict_entries = (
            # Cross-responsibility host contract.
            self._static_dict_entries  # pyright: ignore[reportPrivateUsage]
        )
        static_dict_constructor_entries = (
            # Cross-responsibility host contract.
            self._static_dict_constructor_entries  # pyright: ignore[reportPrivateUsage]
        )
        static_dict_prefix_update_entries = (
            # Cross-responsibility host contract.
            self._static_dict_prefix_update_entries  # pyright: ignore[reportPrivateUsage]
        )
        static_dict_dynamic_update_entry = (
            # Cross-responsibility host contract.
            self._static_dict_dynamic_update_entry  # pyright: ignore[reportPrivateUsage]
        )
        clear_static_container_facts = (
            # Cross-responsibility host contract.
            self._clear_static_container_facts  # pyright: ignore[reportPrivateUsage]
        )
        apply_static_dict_update_entries = (
            # Cross-responsibility host contract.
            self._apply_static_dict_update_entries  # pyright: ignore[reportPrivateUsage]
        )
        replace_static_container_facts = (
            # Cross-responsibility host contract.
            self._replace_static_container_facts  # pyright: ignore[reportPrivateUsage]
        )
        updated = dict_entries
        for source in args:
            updates = static_dict_entries(source)
            if updates is None:
                updates = static_dict_constructor_entries(source)
            if updates is None:
                prefix_updates = static_dict_prefix_update_entries(updated, source)
                if prefix_updates is not None:
                    updated = prefix_updates
                    continue
            if updates is None:
                dynamic_update = static_dict_dynamic_update_entry(
                    updated, source, require_disjoint=False
                )
                if dynamic_update is not None:
                    updated = normalize_static_dict_entries((*updated, dynamic_update))
                    continue
                return clear_static_container_facts(
                    expr.receiver, receiver, env, extra_values=args
                )
            updated = apply_static_dict_update_entries(updated, updates)
        return replace_static_container_facts(expr.receiver, receiver, updated, env)

    def _update_static_clear_fact(
        self: _BuiltinMethodFactsHost,
        expr: MethodCall,
        receiver: AbstractValue,
        args: list[AbstractValue],
        env: TypeEnv,
    ) -> TypeEnv | None:
        """Handle clear facts for static builtins."""
        receiver_has_kind = (
            # Cross-responsibility host contract.
            self._receiver_has_kind  # pyright: ignore[reportPrivateUsage]
        )
        replace_static_container_facts = (
            # Cross-responsibility host contract.
            self._replace_static_container_facts  # pyright: ignore[reportPrivateUsage]
        )
        if (
            expr.method_name == "clear"
            and not args
            and (
                receiver_has_kind(receiver, TypeKind.LIST)
                or receiver_has_kind(receiver, TypeKind.DICT)
                or receiver_has_kind(receiver, TypeKind.SET)
            )
        ):
            return replace_static_container_facts(expr.receiver, receiver, (), env)
