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


class _BuiltinMethodFactsHost(Protocol):
    """builtin 静态事实更新所需的最小宿主协作契约。"""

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
        tail_local_ref_targets: frozenset[str] = frozenset(),
        tail_contained_object_ids: frozenset[str] = frozenset(),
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
    """更新 builtin method 的静态 container facts。"""

    def _update_static_builtin_method_fact(
        self: _BuiltinMethodFactsHost,
        expr: MethodCall,
        receiver: AbstractValue,
        args: list[AbstractValue],
        env: TypeEnv,
    ) -> TypeEnv:
        """按静态容器职责顺序更新 builtin method facts。"""
        handled = self._update_static_list_entries_fact(expr, receiver, args, env)
        if handled is not None:
            return handled
        handled = self._update_static_list_prefix_fact(expr, receiver, args, env)
        if handled is not None:
            return handled
        handled = self._update_static_set_fact(expr, receiver, args, env)
        if handled is not None:
            return handled
        handled = self._update_static_dict_fact(expr, receiver, args, env)
        if handled is not None:
            return handled
        handled = self._update_static_clear_fact(expr, receiver, args, env)
        if handled is not None:
            return handled
        return self._clear_static_container_facts(
            expr.receiver,
            receiver,
            env,
            extra_values=self._builtin_mutation_written_values(expr.method_name, args),
        )

    def _update_static_list_entries_fact(
        self: _BuiltinMethodFactsHost,
        expr: MethodCall,
        receiver: AbstractValue,
        args: list[AbstractValue],
        env: TypeEnv,
    ) -> TypeEnv | None:
        """处理静态 builtin 的 list_entries 事实。"""
        list_entries = self._static_list_entries(receiver)
        if list_entries is not None and self._receiver_has_kind(
            receiver, TypeKind.LIST
        ):
            list_element_type = self._single_container_element_storage(
                receiver, TypeKind.LIST
            )
            if expr.method_name == "append" and len(args) == 1:
                item = self._coerce_value_for_static_container_storage(
                    args[0], list_element_type
                )
                return self._replace_static_container_facts(
                    expr.receiver, receiver, (*list_entries, item), env
                )
            if expr.method_name == "extend" and len(args) == 1:
                return self._update_static_list_entries_extend(
                    expr,
                    receiver,
                    list_entries,
                    list_element_type,
                    args,
                    env,
                )
            if expr.method_name in {"insert", "pop"}:
                handled = self._update_static_list_indexed_mutation(
                    expr, receiver, list_entries, list_element_type, args, env
                )
                if handled is not None:
                    return handled
            if expr.method_name in {"remove", "reverse", "sort", "clear"}:
                handled = self._update_static_list_ordered_mutation(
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
        """处理静态 list 的 insert/pop 索引变更。"""
        if expr.method_name == "insert" and len(args) == 2:
            item = self._coerce_value_for_static_container_storage(
                args[1], list_element_type
            )
            if not isinstance(args[0].const_value, int):
                if not list_entries and self._type_set_assignable_to(
                    args[0].type_set, "int64"
                ):
                    return self._replace_static_container_facts(
                        expr.receiver, receiver, (item,), env
                    )
                if self._type_set_assignable_to(args[0].type_set, "int64"):
                    updated = self._dynamic_static_list_insert_entries(
                        list_entries, item
                    )
                    return self._replace_static_container_facts(
                        expr.receiver, receiver, updated, env
                    )
                return self._clear_static_container_facts(
                    expr.receiver, receiver, env, extra_values=(item,)
                )
            position = self._normalize_list_insert_index(
                args[0].const_value, len(list_entries)
            )
            updated = list(list_entries)
            updated.insert(position, item)
            return self._replace_static_container_facts(
                expr.receiver, receiver, tuple(updated), env
            )
        if expr.method_name != "pop":
            return None
        if not list_entries:
            return self._clear_static_container_facts(expr.receiver, receiver, env)
        if not args:
            return self._replace_static_container_facts(
                expr.receiver, receiver, tuple(list_entries[:-1]), env
            )
        if len(args) == 1 and isinstance(args[0].const_value, int):
            position = args[0].const_value
            if position < 0:
                position += len(list_entries)
            if position < 0 or position >= len(list_entries):
                raise TypeFlowError(f"list index {args[0].const_value} is out of range")
            updated = list(list_entries)
            updated.pop(position)
            return self._replace_static_container_facts(
                expr.receiver, receiver, tuple(updated), env
            )
        if len(args) == 1 and self._type_set_assignable_to(args[0].type_set, "int64"):
            updated = self._dynamic_static_list_pop_entries(list_entries)
            return self._replace_static_container_facts(
                expr.receiver, receiver, updated, env
            )
        return None

    def _update_static_list_ordered_mutation(
        self: _BuiltinMethodFactsHost,
        expr: MethodCall,
        receiver: AbstractValue,
        list_entries: tuple[AbstractValue, ...],
        args: list[AbstractValue],
        env: TypeEnv,
    ) -> TypeEnv | None:
        """处理静态 list 的 remove/reverse/sort/clear 变更。"""
        if expr.method_name == "remove" and len(args) == 1:
            updated = self._static_list_remove_entries(list_entries, args[0])
            if updated is None:
                return self._clear_static_container_facts(expr.receiver, receiver, env)
            return self._replace_static_container_facts(expr.receiver, receiver, updated, env)
        if expr.method_name == "reverse" and not args:
            return self._replace_static_container_facts(
                expr.receiver, receiver, tuple(reversed(list_entries)), env
            )
        if expr.method_name == "sort" and len(args) <= 2:
            key, reverse_arg = self._list_sort_key_reverse_args(args)
            reverse = False
            if reverse_arg is not None:
                if not isinstance(reverse_arg.const_value, bool):
                    return self._clear_static_container_facts(expr.receiver, receiver, env)
                reverse = reverse_arg.const_value
            updated = (
                self._static_list_sort_entries_by_key(
                    list_entries,
                    key,
                    env,
                    reverse=reverse,
                    call_site=f"method:{id(expr)}",
                )
                if key is not None
                else self._static_list_sort_entries(list_entries, reverse=reverse)
            )
            if updated is None:
                return self._clear_static_container_facts(expr.receiver, receiver, env)
            return self._replace_static_container_facts(expr.receiver, receiver, updated, env)
        if expr.method_name == "clear" and not args:
            return self._replace_static_container_facts(expr.receiver, receiver, (), env)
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
        """处理 list.extend 的静态 entries 与尾部事实。"""
        source = args[0]
        extension = self._static_iterable_entries(source)
        if extension is not None:
            extension = tuple(
                self._coerce_value_for_static_container_storage(item, list_element_type)
                for item in extension
            )
            return self._replace_static_container_facts(
                expr.receiver, receiver, (*list_entries, *extension), env
            )

        dynamic_extension = self._dynamic_entries_from_sized_iterable(
            source, "list.extend"
        )
        if dynamic_extension is not None:
            dynamic_extension = tuple(
                self._coerce_value_for_static_container_storage(item, list_element_type)
                for item in dynamic_extension
            )
            return self._replace_static_container_facts(
                expr.receiver, receiver, (*list_entries, *dynamic_extension), env
            )

        prefix_extension = self._static_iterable_prefix_entries(source)
        if prefix_extension is not None:
            prefix_extension = tuple(
                self._coerce_value_for_static_container_storage(item, list_element_type)
                for item in prefix_extension
            )
            tail_facts = self._static_iterable_prefix_tail_child_facts(source)
            tail_local_ref_targets, tail_contained_object_ids = (
                tail_facts
                if tail_facts is not None
                else (
                    self._iter_element_local_ref_targets(source),
                    self._iter_element_contained_object_ids(source),
                )
            )
            return self._replace_static_container_facts(
                expr.receiver,
                receiver,
                self._list_prefix_const(
                    (*list_entries, *prefix_extension),
                    tail_local_ref_targets=tail_local_ref_targets,
                    tail_contained_object_ids=tail_contained_object_ids,
                    tail_child_facts_known=True,
                ),
                env,
                extra_values=(source,),
            )

        return self._replace_static_container_facts(
            expr.receiver,
            receiver,
            self._list_prefix_const(
                list_entries,
                tail_local_ref_targets=self._values_local_ref_targets((source,), env),
                tail_contained_object_ids=self._values_contained_object_ids(
                    (source,), env
                ),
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
        """处理静态 builtin 的 list_prefix 事实。"""
        list_prefix = self._static_list_prefix_entries(receiver)
        if list_prefix is not None and self._receiver_has_kind(receiver, TypeKind.LIST):
            if expr.method_name in {"append", "extend"} and len(args) == 1:
                return self._replace_static_container_facts(
                    expr.receiver,
                    receiver,
                    self._list_prefix_const_preserving_tail(receiver, list_prefix),
                    env,
                    extra_values=(args[0],),
                )
            if expr.method_name == "pop":
                return self._update_static_list_prefix_pop(
                    expr, receiver, list_prefix, args, env
                )
            if expr.method_name == "insert" and len(args) == 2:
                return self._update_static_list_prefix_insert(
                    expr, receiver, list_prefix, args, env
                )
            if expr.method_name == "remove" and len(args) == 1:
                updated = self._static_list_remove_entries(list_prefix, args[0])
                if updated is not None:
                    if not (
                        isinstance(updated, tuple)
                        and len(updated) == 2
                        and updated[0] == "list_prefix"
                    ):
                        updated_entries = tuple(
                            item for item in updated if isinstance(item, AbstractValue)
                        )
                        updated = self._list_prefix_const_preserving_tail(
                            receiver, updated_entries
                        )
                    return self._replace_static_container_facts(
                        expr.receiver, receiver, updated, env
                    )
                return self._clear_static_container_facts(expr.receiver, receiver, env)
            if expr.method_name in {"reverse", "sort"}:
                return self._clear_static_container_facts(expr.receiver, receiver, env)
            if expr.method_name == "clear" and not args:
                return self._replace_static_container_facts(
                    expr.receiver, receiver, (), env
                )

    def _update_static_list_prefix_insert(
        self: _BuiltinMethodFactsHost,
        expr: MethodCall,
        receiver: AbstractValue,
        list_prefix: tuple[AbstractValue, ...],
        args: list[AbstractValue],
        env: TypeEnv,
    ) -> TypeEnv | None:
        """处理带未知尾部的 list prefix insert。"""
        list_element_type = self._single_container_element_storage(
            receiver, TypeKind.LIST
        )
        item = self._coerce_value_for_static_container_storage(
            args[1], list_element_type
        )
        index = args[0].const_value
        if isinstance(index, int) and index >= 0:
            if index <= len(list_prefix):
                updated = list(list_prefix)
                updated.insert(index, item)
                return self._replace_static_container_facts(
                    expr.receiver,
                    receiver,
                    self._list_prefix_const_preserving_tail(receiver, updated),
                    env,
                )
            return self._replace_static_container_facts(
                expr.receiver,
                receiver,
                self._list_prefix_const_preserving_tail(receiver, list_prefix),
                env,
                extra_values=(item,),
            )
        if isinstance(index, int) and index < 0:
            keep = max(0, len(list_prefix) + index)
            return self._replace_static_container_facts(
                expr.receiver,
                receiver,
                self._list_prefix_const_preserving_tail(receiver, list_prefix[:keep]),
                env,
                extra_values=(item,),
            )
        if self._type_set_assignable_to(args[0].type_set, "int64"):
            updated = self._dynamic_list_prefix_insert_entries(list_prefix, item)
            return self._replace_static_container_facts(
                expr.receiver,
                receiver,
                self._list_prefix_const_preserving_tail(receiver, updated),
                env,
                extra_values=(item,),
            )
        return self._clear_static_container_facts(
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
        """更新带未知尾部的 list prefix 的 pop 事实。"""
        if not args:
            return self._replace_static_container_facts(
                expr.receiver,
                receiver,
                self._list_prefix_const_preserving_tail(receiver, list_prefix[:-1]),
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
                updated.pop(position)
                return self._replace_static_container_facts(
                    expr.receiver,
                    receiver,
                    self._list_prefix_const_preserving_tail(receiver, updated),
                    env,
                )
            return self._replace_static_container_facts(
                expr.receiver,
                receiver,
                self._list_prefix_const_preserving_tail(receiver, list_prefix),
                env,
            )
        if (
            len(args) == 1
            and isinstance(args[0].const_value, int)
            and args[0].const_value < 0
        ):
            keep = max(0, len(list_prefix) + args[0].const_value)
            return self._replace_static_container_facts(
                expr.receiver,
                receiver,
                self._list_prefix_const_preserving_tail(receiver, list_prefix[:keep]),
                env,
            )
        if len(args) == 1 and self._type_set_assignable_to(args[0].type_set, "int64"):
            updated = self._dynamic_static_list_pop_entries(list_prefix)
            return self._replace_static_container_facts(
                expr.receiver,
                receiver,
                self._list_prefix_const_preserving_tail(receiver, updated),
                env,
            )
        return self._clear_static_container_facts(expr.receiver, receiver, env)

    def _update_static_set_fact(
        self: _BuiltinMethodFactsHost,
        expr: MethodCall,
        receiver: AbstractValue,
        args: list[AbstractValue],
        env: TypeEnv,
    ) -> TypeEnv | None:
        """处理静态 builtin 的 set 事实。"""
        if self._receiver_has_kind(receiver, TypeKind.SET):
            set_entries = self._static_list_entries(receiver)
            if set_entries is not None:
                set_element_type = self._single_container_element_storage(
                    receiver, TypeKind.SET
                )
                if expr.method_name == "add" and len(args) == 1:
                    item = self._coerce_value_for_static_container_storage(
                        args[0], set_element_type
                    )
                    if item.const_value is UNKNOWN_CONST:
                        maybe_item = self._static_set_maybe_present_entry(item)
                        return self._replace_static_container_facts(
                            expr.receiver, receiver, (*set_entries, maybe_item), env
                        )
                    if any(
                        entry.const_value == item.const_value for entry in set_entries
                    ):
                        return self._replace_static_container_facts(
                            expr.receiver, receiver, set_entries, env
                        )
                    return self._replace_static_container_facts(
                        expr.receiver, receiver, (*set_entries, item), env
                    )
                if expr.method_name == "update":
                    updated = self._static_set_multi_entries("union", receiver, args)
                    if updated is None:
                        return self._clear_static_container_facts(
                            expr.receiver, receiver, env, extra_values=args
                        )
                    return self._replace_static_container_facts(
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
                        return self._clear_static_container_facts(
                            expr.receiver, receiver, env, extra_values=args
                        )
                    op_name = expr.method_name.removesuffix("_update")
                    updated = self._static_set_multi_entries(op_name, receiver, args)
                    if updated is None:
                        extra_values = (
                            args
                            if expr.method_name == "symmetric_difference_update"
                            else ()
                        )
                        return self._clear_static_container_facts(
                            expr.receiver, receiver, env, extra_values=extra_values
                        )
                    return self._replace_static_container_facts(
                        expr.receiver, receiver, updated, env
                    )
                if expr.method_name in {"remove", "discard"} and len(args) == 1:
                    updated = self._static_set_remove_entries(set_entries, args[0])
                    return self._replace_static_container_facts(
                        expr.receiver, receiver, updated, env
                    )
                if expr.method_name == "pop" and not args:
                    return self._replace_static_container_facts(
                        expr.receiver,
                        receiver,
                        self._dynamic_static_set_pop_entries(set_entries),
                        env,
                    )
                if expr.method_name == "clear" and not args:
                    return self._replace_static_container_facts(
                        expr.receiver, receiver, (), env
                    )

    def _update_static_dict_fact(
        self: _BuiltinMethodFactsHost,
        expr: MethodCall,
        receiver: AbstractValue,
        args: list[AbstractValue],
        env: TypeEnv,
    ) -> TypeEnv | None:
        """处理静态 builtin 的 dict 事实。"""
        dict_entries = self._static_dict_entries(receiver)
        if dict_entries is not None:
            if expr.method_name == "update" and not args:
                return self._replace_static_container_facts(
                    expr.receiver, receiver, dict_entries, env
                )
            if expr.method_name == "update" and args:
                return self._update_static_dict_update_fact(
                    expr, receiver, dict_entries, args, env
                )
            if expr.method_name == "remove":
                handled = self._update_static_dict_remove_fact(
                    expr, receiver, dict_entries, args, env
                )
                if handled is not None:
                    return handled
            if expr.method_name == "pop":
                handled = self._update_static_dict_pop_fact(
                    expr, receiver, dict_entries, args, env
                )
                if handled is not None:
                    return handled
            if expr.method_name == "popitem" and not args:
                updated = self._static_dict_popitem_updated_entries(dict_entries)
                return self._replace_static_container_facts(
                    expr.receiver, receiver, updated, env
                )
            if expr.method_name == "setdefault":
                handled = self._update_static_dict_setdefault_fact(
                    expr, receiver, dict_entries, args, env
                )
                if handled is not None:
                    return handled
            if expr.method_name == "clear" and not args:
                return self._replace_static_container_facts(
                    expr.receiver, receiver, (), env
                )

    def _update_static_dict_remove_fact(
        self: _BuiltinMethodFactsHost,
        expr: MethodCall,
        receiver: AbstractValue,
        dict_entries: tuple[tuple[object, AbstractValue], ...],
        args: list[AbstractValue],
        env: TypeEnv,
    ) -> TypeEnv | None:
        """处理静态 dict.remove 的键删除事实。"""
        if len(args) != 1:
            return None
        key = args[0]
        if is_static_dict_key(key.const_value):
            updated = tuple(
                (entry_key, item)
                for entry_key, item in dict_entries
                if entry_key != key.const_value
            )
            return self._replace_static_container_facts(expr.receiver, receiver, updated, env)
        if self._static_dict_dynamic_key_cannot_match(dict_entries, key):
            return self._replace_static_container_facts(expr.receiver, receiver, dict_entries, env)
        updated = self._static_dict_dynamic_remove_entries(dict_entries, key)
        if updated is not None:
            return self._replace_static_container_facts(expr.receiver, receiver, updated, env)
        return None

    def _update_static_dict_pop_fact(
        self: _BuiltinMethodFactsHost,
        expr: MethodCall,
        receiver: AbstractValue,
        dict_entries: tuple[tuple[object, AbstractValue], ...],
        args: list[AbstractValue],
        env: TypeEnv,
    ) -> TypeEnv | None:
        """处理静态 dict.pop 的键删除与 fail-closed 事实。"""
        if len(args) not in {1, 2}:
            return None
        key = args[0]
        if not is_static_dict_key(key.const_value):
            if self._static_dict_dynamic_key_cannot_match(dict_entries, key):
                return self._replace_static_container_facts(
                    expr.receiver, receiver, dict_entries, env
                )
            updated = self._static_dict_dynamic_remove_entries(dict_entries, key)
            if updated is not None:
                return self._replace_static_container_facts(expr.receiver, receiver, updated, env)
            return self._clear_static_container_facts(expr.receiver, receiver, env)
        updated = tuple(
            (entry_key, item)
            for entry_key, item in dict_entries
            if entry_key != key.const_value
        )
        return self._replace_static_container_facts(expr.receiver, receiver, updated, env)

    def _update_static_dict_setdefault_fact(
        self: _BuiltinMethodFactsHost,
        expr: MethodCall,
        receiver: AbstractValue,
        dict_entries: tuple[tuple[object, AbstractValue], ...],
        args: list[AbstractValue],
        env: TypeEnv,
    ) -> TypeEnv | None:
        """处理静态 dict.setdefault 的默认值与键事实。"""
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
            return self._replace_static_container_facts(expr.receiver, receiver, updated, env)
        if any(entry_key == key.const_value for entry_key, _ in dict_entries):
            return self._replace_static_container_facts(expr.receiver, receiver, dict_entries, env)
        return self._replace_static_container_facts(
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
        """应用静态 dict.update 的 source 事实。"""
        updated = dict_entries
        for source in args:
            updates = self._static_dict_entries(source)
            if updates is None:
                updates = self._static_dict_constructor_entries(source)
            if updates is None:
                prefix_updates = self._static_dict_prefix_update_entries(updated, source)
                if prefix_updates is not None:
                    updated = prefix_updates
                    continue
            if updates is None:
                dynamic_update = self._static_dict_dynamic_update_entry(
                    updated, source, require_disjoint=False
                )
                if dynamic_update is not None:
                    updated = normalize_static_dict_entries((*updated, dynamic_update))
                    continue
                return self._clear_static_container_facts(
                    expr.receiver, receiver, env, extra_values=args
                )
            updated = self._apply_static_dict_update_entries(updated, updates)
        return self._replace_static_container_facts(expr.receiver, receiver, updated, env)

    def _update_static_clear_fact(
        self: _BuiltinMethodFactsHost,
        expr: MethodCall,
        receiver: AbstractValue,
        args: list[AbstractValue],
        env: TypeEnv,
    ) -> TypeEnv | None:
        """处理静态 builtin 的 clear 事实。"""
        if (
            expr.method_name == "clear"
            and not args
            and (
                self._receiver_has_kind(receiver, TypeKind.LIST)
                or self._receiver_has_kind(receiver, TypeKind.DICT)
                or self._receiver_has_kind(receiver, TypeKind.SET)
            )
        ):
            return self._replace_static_container_facts(
                expr.receiver, receiver, (), env
            )
