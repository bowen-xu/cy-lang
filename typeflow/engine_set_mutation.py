"""TypeFlow static set mutation responsibilities."""

from __future__ import annotations

__all__ = ["SetMutation"]

from collections.abc import (
    Iterable,
    Sequence,
)
from dataclasses import replace
from typing import Protocol

from typeflow.domain import (
    UNKNOWN_CONST,
    AbstractValue,
    TypeEnv,
    TypeSet,
)
from typeflow.engine_constants import SET_MAYBE_PRESENT_ORIGIN
from typeflow.engine_helpers import (
    join_static_set_entries,
)
from typeflow.engine_model import TypeFlowError
from typeflow.model import (
    Expr,
    FieldAccess,
    Name,
)
from typeflow.types import TypeKind


class _SetMutationHost(Protocol):
    """Minimal host collaboration contract required for static set mutation."""

    def _static_or_dynamic_sized_iterable_entries(
        self, source: AbstractValue, origin: str
    ) -> tuple[AbstractValue, ...] | None: ...

    def _static_iterable_prefix_entries(
        self, value: AbstractValue
    ) -> tuple[AbstractValue, ...] | None: ...

    def _iter_element_value_from_storage(
        self, value: AbstractValue, origin: str, storage_type: str | None = None
    ) -> AbstractValue: ...

    def _static_list_entries(
        self, receiver: AbstractValue
    ) -> tuple[AbstractValue, ...] | None: ...

    def _static_set_prefix_update_entries(
        self,
        base_entries: tuple[AbstractValue, ...],
        update_value: AbstractValue,
    ) -> tuple[AbstractValue, ...] | None: ...

    def _static_set_update_entries(
        self,
        base_entries: tuple[AbstractValue, ...],
        update_value: AbstractValue,
    ) -> tuple[AbstractValue, ...] | None: ...

    def _static_set_maybe_present_entry(
        self, value: AbstractValue
    ) -> AbstractValue: ...

    def _static_set_entry_maybe_present(self, value: AbstractValue) -> bool: ...

    def _static_set_filter_entries(
        self,
        name: str,
        left_entries: tuple[AbstractValue, ...],
        right_entries: tuple[AbstractValue, ...],
    ) -> tuple[AbstractValue, ...] | None: ...

    def _static_set_symmetric_difference_dynamic_entries(
        self,
        left_entries: tuple[AbstractValue, ...],
        right_entries: tuple[AbstractValue, ...],
    ) -> tuple[AbstractValue, ...] | None: ...

    def _static_set_binary_entries(
        self,
        name: str,
        left: AbstractValue,
        right: AbstractValue,
    ) -> tuple[AbstractValue, ...] | None: ...

    def _static_set_disjoint_result(
        self,
        left_entries: tuple[AbstractValue, ...],
        right_entries: tuple[AbstractValue, ...],
    ) -> bool | None: ...

    def _static_set_subset_result(
        self,
        left_entries: tuple[AbstractValue, ...],
        right_entries: tuple[AbstractValue, ...],
    ) -> bool | None: ...

    def _static_set_entries_value_present(
        self, entries: tuple[AbstractValue, ...], item: AbstractValue
    ) -> bool | None: ...

    def _type_sets_may_overlap(self, left: TypeSet, right: TypeSet) -> bool: ...

    def infer_expr(self, expr: Expr, env: TypeEnv) -> AbstractValue:
        """Infer the expression value for set mutation analysis."""

        ...

    def _assign_lvalue_expr_value(
        self, target: Expr, value: AbstractValue, env: TypeEnv
    ) -> TypeEnv: ...

    def _values_local_ref_targets(
        self, values: Iterable[AbstractValue], env: TypeEnv | None = None
    ) -> frozenset[str]: ...

    def _values_contained_object_ids(
        self, values: Iterable[AbstractValue], env: TypeEnv | None = None
    ) -> frozenset[str]: ...

    def _updated_container_local_ref_targets(
        self,
        old_value: AbstractValue,
        const_value: object,
        env: TypeEnv,
        extra_values: Iterable[AbstractValue] = (),
    ) -> frozenset[str]: ...

    def _updated_container_contained_object_ids(
        self,
        old_value: AbstractValue,
        const_value: object,
        env: TypeEnv,
        extra_values: Iterable[AbstractValue] = (),
    ) -> frozenset[str]: ...


class SetMutation:
    """Handle set updates, relation queries, and container fact replacement."""

    def _static_set_update_entries(
        self: _SetMutationHost,
        base_entries: tuple[AbstractValue, ...],
        update_value: AbstractValue,
    ) -> tuple[AbstractValue, ...] | None:
        sized_entries = (
            # Cross-responsibility host contract.
            self._static_or_dynamic_sized_iterable_entries  # pyright: ignore[reportPrivateUsage]
        )
        prefix_update = (
            # Cross-responsibility host contract.
            self._static_set_prefix_update_entries  # pyright: ignore[reportPrivateUsage]
        )
        maybe_present = (
            # Cross-responsibility host contract.
            self._static_set_maybe_present_entry  # pyright: ignore[reportPrivateUsage]
        )
        updates = sized_entries(update_value, "set.update")
        if updates is None:
            return prefix_update(base_entries, update_value)
        updates = tuple(
            maybe_present(item) if item.const_value is UNKNOWN_CONST else item
            for item in updates
        )
        return join_static_set_entries(base_entries, updates)

    def _static_set_prefix_update_entries(
        self: _SetMutationHost,
        base_entries: tuple[AbstractValue, ...],
        update_value: AbstractValue,
    ) -> tuple[AbstractValue, ...] | None:
        iterable_prefix = (
            # Cross-responsibility host contract.
            self._static_iterable_prefix_entries  # pyright: ignore[reportPrivateUsage]
        )
        maybe_present = (
            # Cross-responsibility host contract.
            self._static_set_maybe_present_entry  # pyright: ignore[reportPrivateUsage]
        )
        iter_element = (
            # Cross-responsibility host contract.
            self._iter_element_value_from_storage  # pyright: ignore[reportPrivateUsage]
        )
        prefix = iterable_prefix(update_value)
        if prefix is None:
            return None
        updates: list[AbstractValue] = [
            maybe_present(item) if item.const_value is UNKNOWN_CONST else item
            for item in prefix
        ]
        tail = iter_element(update_value, "set prefix tail")
        updates.append(maybe_present(tail))
        return join_static_set_entries(base_entries, tuple(updates))

    def _static_set_binary_entries(
        self: _SetMutationHost,
        name: str,
        left: AbstractValue,
        right: AbstractValue,
    ) -> tuple[AbstractValue, ...] | None:
        list_entries = (
            # Cross-responsibility host contract.
            self._static_list_entries  # pyright: ignore[reportPrivateUsage]
        )
        update_entries = (
            # Cross-responsibility host contract.
            self._static_set_update_entries  # pyright: ignore[reportPrivateUsage]
        )
        sized_entries = (
            # Cross-responsibility host contract.
            self._static_or_dynamic_sized_iterable_entries  # pyright: ignore[reportPrivateUsage]
        )
        filter_entries = (
            # Cross-responsibility host contract.
            self._static_set_filter_entries  # pyright: ignore[reportPrivateUsage]
        )
        symmetric_dynamic = (
            # Cross-responsibility host contract.
            self._static_set_symmetric_difference_dynamic_entries  # pyright: ignore[reportPrivateUsage]
        )
        left_entries = list_entries(left)
        if left_entries is None:
            return None
        if name == "union":
            return update_entries(left_entries, right) or None
        right_entries = sized_entries(right, f"set.{name}")
        if right_entries is None:
            return None
        left_values = [entry.const_value for entry in left_entries]
        right_values = [entry.const_value for entry in right_entries]
        if name in {"intersection", "difference"}:
            return filter_entries(name, left_entries, right_entries)
        if any(value is UNKNOWN_CONST for value in (*left_values, *right_values)):
            if name == "symmetric_difference":
                return symmetric_dynamic(left_entries, right_entries)
            return None
        if name == "symmetric_difference":
            symmetric_values = set(left_values) ^ set(right_values)
            result: list[AbstractValue] = []
            seen: set[object] = set()
            for entry in (*left_entries, *right_entries):
                if (
                    entry.const_value in symmetric_values
                    and entry.const_value not in seen
                ):
                    result.append(entry)
                    seen.add(entry.const_value)
            return tuple(result)
        return None

    def _static_set_symmetric_difference_dynamic_entries(
        self: _SetMutationHost,
        left_entries: tuple[AbstractValue, ...],
        right_entries: tuple[AbstractValue, ...],
    ) -> tuple[AbstractValue, ...] | None:
        types_overlap = (
            # Cross-responsibility host contract.
            self._type_sets_may_overlap  # pyright: ignore[reportPrivateUsage]
        )
        maybe_present = (
            # Cross-responsibility host contract.
            self._static_set_maybe_present_entry  # pyright: ignore[reportPrivateUsage]
        )
        result = list(left_entries)
        for right_entry in right_entries:
            if right_entry.const_value is not UNKNOWN_CONST:
                if any(
                    left_entry.const_value == right_entry.const_value
                    for left_entry in left_entries
                ):
                    return None
                result.append(right_entry)
                continue
            if any(
                types_overlap(left_entry.type_set, right_entry.type_set)
                for left_entry in left_entries
            ):
                return None
            result.append(maybe_present(right_entry))
        return join_static_set_entries((), tuple(result))

    def _static_set_filter_entries(
        self: _SetMutationHost,
        name: str,
        left_entries: tuple[AbstractValue, ...],
        right_entries: tuple[AbstractValue, ...],
    ) -> tuple[AbstractValue, ...] | None:
        entry_maybe_present = (
            # Cross-responsibility host contract.
            self._static_set_entry_maybe_present  # pyright: ignore[reportPrivateUsage]
        )
        types_overlap = (
            # Cross-responsibility host contract.
            self._type_sets_may_overlap  # pyright: ignore[reportPrivateUsage]
        )
        maybe_present = (
            # Cross-responsibility host contract.
            self._static_set_maybe_present_entry  # pyright: ignore[reportPrivateUsage]
        )
        result: list[AbstractValue] = []
        for left_entry in left_entries:
            if left_entry.const_value is UNKNOWN_CONST:
                return None
            definite_match = False
            possible_match = False
            for right_entry in right_entries:
                if right_entry.const_value is not UNKNOWN_CONST:
                    if right_entry.const_value != left_entry.const_value:
                        continue
                    if entry_maybe_present(right_entry):
                        possible_match = True
                    else:
                        definite_match = True
                    continue
                if types_overlap(left_entry.type_set, right_entry.type_set):
                    possible_match = True
            if name == "intersection":
                if definite_match:
                    result.append(left_entry)
                elif possible_match:
                    result.append(maybe_present(left_entry))
                continue
            if name == "difference":
                if definite_match:
                    continue
                result.append(
                    maybe_present(left_entry) if possible_match else left_entry
                )
                continue
            return None
        return tuple(result)

    def _static_set_multi_entries(
        self: _SetMutationHost,
        name: str,
        receiver: AbstractValue,
        args: Sequence[AbstractValue],
    ) -> tuple[AbstractValue, ...] | None:
        list_entries = (
            # Cross-responsibility host contract.
            self._static_list_entries  # pyright: ignore[reportPrivateUsage]
        )
        binary_entries = (
            # Cross-responsibility host contract.
            self._static_set_binary_entries  # pyright: ignore[reportPrivateUsage]
        )
        current_entries = list_entries(receiver)
        if current_entries is None:
            return None
        if not args:
            return current_entries
        current_value = receiver
        for arg in args:
            current_value = replace(current_value, const_value=current_entries)
            next_entries = binary_entries(name, current_value, arg)
            if next_entries is None:
                return None
            current_entries = next_entries
        return current_entries

    def _static_set_relation_result(
        self: _SetMutationHost,
        name: str,
        left: AbstractValue,
        right: AbstractValue,
    ) -> bool | None:
        list_entries = (
            # Cross-responsibility host contract.
            self._static_list_entries  # pyright: ignore[reportPrivateUsage]
        )
        sized_entries = (
            # Cross-responsibility host contract.
            self._static_or_dynamic_sized_iterable_entries  # pyright: ignore[reportPrivateUsage]
        )
        disjoint_result = (
            # Cross-responsibility host contract.
            self._static_set_disjoint_result  # pyright: ignore[reportPrivateUsage]
        )
        subset_result = (
            # Cross-responsibility host contract.
            self._static_set_subset_result  # pyright: ignore[reportPrivateUsage]
        )
        left_entries = list_entries(left)
        right_entries = sized_entries(right, f"set.{name}")
        if left_entries is not None:
            left_values = [entry.const_value for entry in left_entries]
            if not left_values and name in {"issubset", "isdisjoint"}:
                return True
        if right_entries is not None:
            right_values = [entry.const_value for entry in right_entries]
            if not right_values and name in {"issuperset", "isdisjoint"}:
                return True
        if left_entries is None or right_entries is None:
            return None
        if name == "isdisjoint":
            return disjoint_result(left_entries, right_entries)
        if name == "issubset":
            return subset_result(left_entries, right_entries)
        if name == "issuperset":
            return subset_result(right_entries, left_entries)
        return None

    def _static_set_subset_result(
        self: _SetMutationHost,
        left_entries: tuple[AbstractValue, ...],
        right_entries: tuple[AbstractValue, ...],
    ) -> bool | None:
        entry_maybe_present = (
            # Cross-responsibility host contract.
            self._static_set_entry_maybe_present  # pyright: ignore[reportPrivateUsage]
        )
        value_present = (
            # Cross-responsibility host contract.
            self._static_set_entries_value_present  # pyright: ignore[reportPrivateUsage]
        )
        unknown = False
        for left_entry in left_entries:
            if entry_maybe_present(left_entry):
                unknown = True
                continue
            present = value_present(right_entries, left_entry)
            if present is False:
                return False
            if present is None:
                unknown = True
        return None if unknown else True

    def _static_set_disjoint_result(
        self: _SetMutationHost,
        left_entries: tuple[AbstractValue, ...],
        right_entries: tuple[AbstractValue, ...],
    ) -> bool | None:
        entry_maybe_present = (
            # Cross-responsibility host contract.
            self._static_set_entry_maybe_present  # pyright: ignore[reportPrivateUsage]
        )
        types_overlap = (
            # Cross-responsibility host contract.
            self._type_sets_may_overlap  # pyright: ignore[reportPrivateUsage]
        )
        possible_overlap = False
        for left_entry in left_entries:
            for right_entry in right_entries:
                if (
                    left_entry.const_value is not UNKNOWN_CONST
                    and right_entry.const_value is not UNKNOWN_CONST
                ):
                    if left_entry.const_value != right_entry.const_value:
                        continue
                    if entry_maybe_present(left_entry) or entry_maybe_present(
                        right_entry
                    ):
                        possible_overlap = True
                        continue
                    return False
                if types_overlap(left_entry.type_set, right_entry.type_set):
                    possible_overlap = True
        return None if possible_overlap else True

    def _static_set_value_present(
        self: _SetMutationHost, receiver: AbstractValue, item: AbstractValue
    ) -> bool | None:
        list_entries = (
            # Cross-responsibility host contract.
            self._static_list_entries  # pyright: ignore[reportPrivateUsage]
        )
        entries_value_present = (
            # Cross-responsibility host contract.
            self._static_set_entries_value_present  # pyright: ignore[reportPrivateUsage]
        )
        entries = list_entries(receiver)
        if entries is None:
            return None
        return entries_value_present(entries, item)

    def _static_set_entries_value_present(
        self: _SetMutationHost,
        entries: tuple[AbstractValue, ...],
        item: AbstractValue,
    ) -> bool | None:
        entry_maybe_present = (
            # Cross-responsibility host contract.
            self._static_set_entry_maybe_present  # pyright: ignore[reportPrivateUsage]
        )
        types_overlap = (
            # Cross-responsibility host contract.
            self._type_sets_may_overlap  # pyright: ignore[reportPrivateUsage]
        )
        possible_match = False
        for entry in entries:
            if (
                item.const_value is not UNKNOWN_CONST
                and entry.const_value is not UNKNOWN_CONST
            ):
                if entry.const_value != item.const_value:
                    continue
                if entry_maybe_present(entry):
                    possible_match = True
                    continue
                return True
            if types_overlap(entry.type_set, item.type_set):
                possible_match = True
        return None if possible_match else False

    def _static_set_remove_entries(
        self: _SetMutationHost,
        entries: tuple[AbstractValue, ...],
        item: AbstractValue,
    ) -> tuple[AbstractValue, ...]:
        types_overlap = (
            # Cross-responsibility host contract.
            self._type_sets_may_overlap  # pyright: ignore[reportPrivateUsage]
        )
        maybe_present = (
            # Cross-responsibility host contract.
            self._static_set_maybe_present_entry  # pyright: ignore[reportPrivateUsage]
        )
        if item.const_value is not UNKNOWN_CONST:
            return tuple(
                entry for entry in entries if entry.const_value != item.const_value
            )
        updated: list[AbstractValue] = []
        for entry in entries:
            if types_overlap(entry.type_set, item.type_set):
                updated.append(maybe_present(entry))
            else:
                updated.append(entry)
        return tuple(updated)

    def _static_set_maybe_present_entry(self, value: AbstractValue) -> AbstractValue:
        return value.with_type_set(value.type_set, origin=SET_MAYBE_PRESENT_ORIGIN)

    def _static_set_entry_maybe_present(self, value: AbstractValue) -> bool:
        return any(
            origin.reason == SET_MAYBE_PRESENT_ORIGIN for origin in value.origins
        )

    def _replace_static_container_facts(
        self: _SetMutationHost,
        receiver_expr: Expr,
        receiver: AbstractValue,
        const_value: object,
        env: TypeEnv,
        extra_values: Iterable[AbstractValue] = (),
    ) -> TypeEnv:
        if not env.reachable:
            return env
        updated_local_refs = (
            # Cross-responsibility host contract.
            self._updated_container_local_ref_targets  # pyright: ignore[reportPrivateUsage]
        )
        updated_object_ids = (
            # Cross-responsibility host contract.
            self._updated_container_contained_object_ids  # pyright: ignore[reportPrivateUsage]
        )
        infer_expression = self.infer_expr
        assign_lvalue = (
            # Cross-responsibility host contract.
            self._assign_lvalue_expr_value  # pyright: ignore[reportPrivateUsage]
        )
        ids = receiver.object_ids
        target_names = {
            name
            for name, binding in env.bindings.items()
            if ids and binding.value.object_ids & ids
        }
        if not target_names and isinstance(receiver_expr, Name):
            target_names.add(receiver_expr.name)
        current = env
        for name in sorted(target_names):
            binding = current.lookup(name)
            if binding is None:
                continue
            updated_value = replace(
                binding.value,
                const_value=const_value,
                local_ref_targets=updated_local_refs(
                    binding.value, const_value, current, extra_values
                ),
                contained_object_ids=updated_object_ids(
                    binding.value, const_value, current, extra_values
                ),
            )
            current = current.with_binding(
                replace(
                    binding,
                    value=updated_value,
                    version=binding.version + 1,
                )
            )
        if isinstance(receiver_expr, FieldAccess):
            owner_value = infer_expression(receiver_expr.receiver, current)
            updated_value = replace(
                receiver,
                const_value=const_value,
                local_ref_targets=updated_local_refs(
                    receiver, const_value, current, extra_values
                ),
                contained_object_ids=updated_object_ids(
                    receiver, const_value, current, extra_values
                ),
            )
            current = current.with_value_field(
                owner_value, receiver_expr.field_name, updated_value
            )
        elif not isinstance(receiver_expr, Name):
            updated_value = replace(
                receiver,
                const_value=const_value,
                local_ref_targets=updated_local_refs(
                    receiver, const_value, current, extra_values
                ),
                contained_object_ids=updated_object_ids(
                    receiver, const_value, current, extra_values
                ),
            )
            try:
                current = assign_lvalue(receiver_expr, updated_value, current)
            except TypeFlowError:
                return current
        return current

    def _updated_container_local_ref_targets(
        self: _SetMutationHost,
        old_value: AbstractValue,
        const_value: object,
        env: TypeEnv,
        extra_values: Iterable[AbstractValue] = (),
    ) -> frozenset[str]:
        local_refs = (
            # Cross-responsibility host contract.
            self._values_local_ref_targets  # pyright: ignore[reportPrivateUsage]
        )
        if const_value is UNKNOWN_CONST:
            extra_targets = local_refs(extra_values, env)
            return old_value.local_ref_targets | extra_targets
        updated_value = replace(
            old_value,
            const_value=const_value,
            local_ref_targets=frozenset(),
            object_ids=frozenset(),
        )
        return env.value_local_ref_targets(updated_value) | local_refs(
            extra_values, env
        )

    def _updated_container_contained_object_ids(
        self: _SetMutationHost,
        old_value: AbstractValue,
        const_value: object,
        env: TypeEnv,
        extra_values: Iterable[AbstractValue] = (),
    ) -> frozenset[str]:
        contained_ids = (
            # Cross-responsibility host contract.
            self._values_contained_object_ids  # pyright: ignore[reportPrivateUsage]
        )
        if const_value is UNKNOWN_CONST:
            extra_ids = contained_ids(extra_values, env)
            return old_value.contained_object_ids | extra_ids
        updated_value = replace(
            old_value,
            const_value=const_value,
            contained_object_ids=frozenset(),
            object_ids=frozenset(),
        )
        return env.value_contained_object_ids(updated_value) | contained_ids(
            extra_values, env
        )

    def _value_has_type_kind(self, value: AbstractValue, kind: TypeKind) -> bool:
        return not value.type_set.is_top and any(
            member.kind == kind for member in value.type_set.members
        )

    def _is_list_like_kind(self, kind: TypeKind) -> bool:
        return kind in {TypeKind.LIST, TypeKind.ILIST}
