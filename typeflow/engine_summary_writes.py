"""TypeFlow summary write and delete extraction responsibilities."""

from __future__ import annotations

from typing import Protocol, cast

__all__ = ["SummaryWrites", "SummaryWritesHost"]

from collections.abc import Iterable
from dataclasses import replace

from typeflow.domain import (
    AbstractValue,
    BindingFact,
    TypeEnv,
    TypeSet,
)
from typeflow.engine_helpers import (
    summary_param_contained_object_id,
    summary_param_object_id,
)
from typeflow.functions import FunctionKey, FunctionSummary
from typeflow.types import TypeKey


class _SummaryWritesHost(Protocol):
    """Minimal host contract required for summary write/delete extraction."""

    max_variant_members: int
    _summaries: dict[FunctionKey, FunctionSummary]

    def _is_ref_like_type(self, typ: TypeKey) -> bool: ...

    def _read_ref_like_value(
        self, value: AbstractValue, env: TypeEnv | None = None
    ) -> AbstractValue: ...

    def _type_set_assignable_to(self, actual: TypeSet, expected: str) -> bool: ...

    def _materialize_summary_return(
        self,
        value: AbstractValue,
        key: FunctionKey,
        args: list[AbstractValue],
        *,
        env: TypeEnv | None = None,
        materialization_site: str | None = None,
    ) -> AbstractValue: ...

    def _summary_param_index_for_object_id(
        self, key: FunctionKey, object_id: str
    ) -> int | None: ...

    def _summary_param_contained_index_for_object_id(
        self, key: FunctionKey, object_id: str
    ) -> int | None: ...


SummaryWritesHost = _SummaryWritesHost


class SummaryWrites:
    """Extract global, captured, and parameter writes/deletes from summary result."""

    def _materialize_summary_param_ref_read(
        self: _SummaryWritesHost,
        value: AbstractValue,
        key: FunctionKey,
        args: list[AbstractValue],
        env: TypeEnv | None,
    ) -> AbstractValue | None:
        if (
            env is None
            or not value.param_ref_targets
            or value.type_set.is_top
            or value.type_set.is_bottom
        ):
            return None
        # Cross-boundary
        if any(self._is_ref_like_type(member) for member in value.type_set.members):  # pyright: ignore[reportPrivateUsage]
            return None
        # Cross-boundary
        summary = self._summaries.get(key)  # pyright: ignore[reportPrivateUsage]
        param_names = summary.param_names if summary is not None else ()
        result = AbstractValue.bottom()
        for target in sorted(value.param_ref_targets):
            if target not in param_names:
                return None
            index = param_names.index(target)
            if index >= len(args):
                return None
            # Cross-boundary
            read_value = self._read_ref_like_value(args[index], env)  # pyright: ignore[reportPrivateUsage]
            result = result.join(read_value, max_members=self.max_variant_members)
        if result.type_set.is_bottom:
            return None
        # Cross-boundary
        type_set_assignable_to = self._type_set_assignable_to  # pyright: ignore[reportPrivateUsage]
        if not type_set_assignable_to(
            result.type_set, value.type_set.to_storage_type()
        ):
            return None
        return result.with_type_set(result.type_set, origin="summary param ref read")

    def _materialize_summary_binding(
        self: _SummaryWritesHost,
        binding: BindingFact,
        key: FunctionKey,
        args: list[AbstractValue],
        *,
        env: TypeEnv | None = None,
        materialization_site: str | None = None,
    ) -> BindingFact:
        # Cross-boundary
        value = self._materialize_summary_return(  # pyright: ignore[reportPrivateUsage]
            binding.value,
            key,
            args,
            env=env,
            materialization_site=materialization_site,
        )
        return binding if value is binding.value else replace(binding, value=value)

    def _global_writes_from_result(
        self, base_env: TypeEnv, result_env: TypeEnv
    ) -> dict[str, BindingFact]:
        writes: dict[str, BindingFact] = {}
        for name, binding in result_env.bindings.items():
            if binding.scope != "global":
                continue
            if base_env.bindings.get(name) != binding:
                writes[name] = binding
        return writes

    def _captured_writes_from_result(
        self, base_env: TypeEnv, result_env: TypeEnv
    ) -> dict[str, BindingFact]:
        writes: dict[str, BindingFact] = {}
        for name, binding in result_env.bindings.items():
            if (
                binding.scope != "captured"
                and name not in result_env.nonlocal_declarations
            ):
                continue
            if base_env.bindings.get(name) != binding:
                writes[name] = binding
        return writes

    def _param_field_writes_from_result(
        self: _SummaryWritesHost,
        key: FunctionKey,
        result_env: TypeEnv,
        *,
        include_maybe: bool = False,
    ) -> dict[tuple[int, str], AbstractValue]:
        writes: dict[tuple[int, str], AbstractValue] = {}
        field_facts = (
            result_env.possible_field_facts()
            if include_maybe
            else result_env.field_facts
        )
        for (object_id, field_name), value in field_facts.items():
            # Cross-boundary
            index = self._summary_param_index_for_object_id(key, object_id)  # pyright: ignore[reportPrivateUsage]
            if index is None:
                continue
            writes[(index, field_name)] = value
        return writes

    def _param_contained_field_writes_from_result(
        self: _SummaryWritesHost,
        key: FunctionKey,
        result_env: TypeEnv,
        *,
        include_maybe: bool = False,
    ) -> dict[tuple[int, str], AbstractValue]:
        writes: dict[tuple[int, str], AbstractValue] = {}
        field_facts = (
            result_env.possible_field_facts()
            if include_maybe
            else result_env.field_facts
        )
        for (object_id, field_name), value in field_facts.items():
            # Cross-boundary
            index = self._summary_param_contained_index_for_object_id(key, object_id)  # pyright: ignore[reportPrivateUsage]
            if index is None:
                continue
            key_value = (index, field_name)
            existing = writes.get(key_value)
            writes[key_value] = (
                value
                if existing is None
                else existing.join(value, max_members=self.max_variant_members)
            )
        return writes

    def _param_index_writes_from_result(
        self: _SummaryWritesHost,
        param_indices: dict[str, int],
        result_env: TypeEnv,
        *,
        include_maybe: bool = False,
    ) -> dict[tuple[int, object], AbstractValue]:
        writes: dict[tuple[int, object], AbstractValue] = {}
        facts = (
            result_env.possible_param_index_write_facts()
            if include_maybe
            else result_env.param_index_write_facts
        )
        definite_facts = result_env.param_index_write_facts if include_maybe else {}
        for (param_name, index_value), value in facts.items():
            if include_maybe and (param_name, index_value) in definite_facts:
                continue
            param_index = param_indices.get(param_name)
            if param_index is None:
                continue
            key = (param_index, index_value)
            existing = writes.get(key)
            writes[key] = (
                value
                if existing is None
                else existing.join(value, max_members=self.max_variant_members)
            )
        return writes

    def _param_field_index_writes_from_result(
        self: _SummaryWritesHost,
        param_indices: dict[str, int],
        result_env: TypeEnv,
        *,
        include_maybe: bool = False,
    ) -> dict[tuple[int, tuple[str, ...], object], AbstractValue]:
        writes: dict[tuple[int, tuple[str, ...], object], AbstractValue] = {}
        facts = (
            result_env.possible_param_field_index_write_facts()
            if include_maybe
            else result_env.param_field_index_write_facts
        )
        definite_facts = (
            result_env.param_field_index_write_facts if include_maybe else {}
        )
        for (param_name, field_path, index_value), value in facts.items():
            if (
                include_maybe
                and (param_name, field_path, index_value) in definite_facts
            ):
                continue
            param_index = param_indices.get(param_name)
            if param_index is None:
                continue
            key = (param_index, field_path, index_value)
            existing = writes.get(key)
            writes[key] = (
                value
                if existing is None
                else existing.join(value, max_members=self.max_variant_members)
            )
        return writes

    def _param_index_field_writes_from_result(
        self: _SummaryWritesHost,
        param_indices: dict[str, int],
        result_env: TypeEnv,
        *,
        include_maybe: bool = False,
    ) -> dict[tuple[int, object, tuple[str, ...]], AbstractValue]:
        writes: dict[tuple[int, object, tuple[str, ...]], AbstractValue] = {}
        facts = (
            result_env.possible_param_index_field_write_facts()
            if include_maybe
            else result_env.param_index_field_write_facts
        )
        definite_facts = (
            result_env.param_index_field_write_facts if include_maybe else {}
        )
        for (param_name, index_value, field_path), value in facts.items():
            if (
                include_maybe
                and (param_name, index_value, field_path) in definite_facts
            ):
                continue
            param_index = param_indices.get(param_name)
            if param_index is None:
                continue
            key = (param_index, index_value, field_path)
            existing = writes.get(key)
            writes[key] = (
                value
                if existing is None
                else existing.join(value, max_members=self.max_variant_members)
            )
        return writes

    def _param_field_index_field_writes_from_result(
        self: _SummaryWritesHost,
        param_indices: dict[str, int],
        result_env: TypeEnv,
        *,
        include_maybe: bool = False,
    ) -> dict[tuple[int, tuple[str, ...], object, tuple[str, ...]], AbstractValue]:
        writes: dict[
            tuple[int, tuple[str, ...], object, tuple[str, ...]], AbstractValue
        ] = {}
        facts = (
            result_env.possible_param_field_index_field_write_facts()
            if include_maybe
            else result_env.param_field_index_field_write_facts
        )
        definite_facts = (
            result_env.param_field_index_field_write_facts if include_maybe else {}
        )
        for (
            param_name,
            container_path,
            index_value,
            field_path,
        ), value in facts.items():
            if (
                include_maybe
                and (param_name, container_path, index_value, field_path)
                in definite_facts
            ):
                continue
            param_index = param_indices.get(param_name)
            if param_index is None:
                continue
            key = (param_index, container_path, index_value, field_path)
            existing = writes.get(key)
            writes[key] = (
                value
                if existing is None
                else existing.join(value, max_members=self.max_variant_members)
            )
        return writes

    def _param_deletes_from_result(
        self,
        key: FunctionKey,
        result_env: TypeEnv,
        *,
        include_maybe: bool = False,
    ) -> frozenset[int]:
        deletes: set[int] = set()
        if include_maybe:
            for index in range(len(key.arg_storage_types)):
                object_id = summary_param_object_id(key, index)
                if (
                    object_id in result_env.maybe_deleted_object_ids
                    and object_id not in result_env.deleted_object_ids
                ):
                    deletes.add(index)
        else:
            for binding in result_env.bindings.values():
                if not binding.deleted:
                    continue
                for object_id in binding.value.object_ids:
                    index = self._summary_param_index_for_object_id(key, object_id)
                    if index is not None:
                        deletes.add(index)
        return frozenset(deletes)

    def _param_child_deletes_from_result(
        self,
        param_indices: dict[str, int],
        result_env: TypeEnv,
        *,
        include_maybe: bool = False,
    ) -> tuple[
        frozenset[tuple[int, tuple[str, ...]]],
        frozenset[tuple[int, object]],
        frozenset[tuple[int, tuple[str, ...], object]],
        frozenset[tuple[int, object, tuple[str, ...]]],
        frozenset[tuple[int, tuple[str, ...], object, tuple[str, ...]]],
    ]:
        paths = (
            result_env.maybe_deleted_param_child_paths
            - result_env.deleted_param_child_paths
            if include_maybe
            else result_env.deleted_param_child_paths
        )
        field_deletes: set[tuple[int, tuple[str, ...]]] = set()
        index_deletes: set[tuple[int, object]] = set()
        field_index_deletes: set[tuple[int, tuple[str, ...], object]] = set()
        index_field_deletes: set[tuple[int, object, tuple[str, ...]]] = set()
        field_index_field_deletes: set[
            tuple[int, tuple[str, ...], object, tuple[str, ...]]
        ] = set()

        def field_path(value: object) -> tuple[str, ...] | None:
            if not isinstance(value, tuple):
                return None
            items = cast(tuple[object, ...], value)
            if not all(isinstance(item, str) for item in items):
                return None
            return cast(tuple[str, ...], items)

        for path in paths:
            if len(path) < 2:
                continue
            kind = path[0]
            param_name = path[1]
            if not isinstance(param_name, str):
                continue
            index = param_indices.get(param_name)
            if index is None:
                continue
            if kind == "field" and len(path) == 3:
                resolved_path = field_path(path[2])
                if resolved_path is not None:
                    field_deletes.add((index, resolved_path))
            elif kind == "index" and len(path) == 3:
                index_deletes.add((index, path[2]))
            elif kind == "field_index" and len(path) == 4:
                resolved_path = field_path(path[2])
                if resolved_path is not None:
                    field_index_deletes.add((index, resolved_path, path[3]))
            elif kind == "index_field" and len(path) == 4:
                resolved_path = field_path(path[3])
                if resolved_path is not None:
                    index_field_deletes.add((index, path[2], resolved_path))
            elif kind == "field_index_field" and len(path) == 5:
                container_path = field_path(path[2])
                field_path_value = field_path(path[4])
                if container_path is not None and field_path_value is not None:
                    field_index_field_deletes.add(
                        (index, container_path, path[3], field_path_value)
                    )
        return (
            frozenset(field_deletes),
            frozenset(index_deletes),
            frozenset(field_index_deletes),
            frozenset(index_field_deletes),
            frozenset(field_index_field_deletes),
        )

    def _return_field_writes_from_result(
        self,
        key: FunctionKey,
        return_value: AbstractValue,
        result_env: TypeEnv,
        *,
        extra_roots: Iterable[AbstractValue] = (),
        include_maybe: bool = False,
    ) -> dict[tuple[str, str], AbstractValue]:
        _ = key
        writes: dict[tuple[str, str], AbstractValue] = {}
        pending = list(
            self._summary_return_field_root_object_ids(
                (return_value, *tuple(extra_roots)), result_env
            )
        )
        if not pending:
            return writes
        field_facts = (
            result_env.possible_field_facts()
            if include_maybe
            else result_env.field_facts
        )
        visited: set[str] = set()
        while pending:
            object_id = pending.pop()
            if object_id in visited:
                continue
            visited.add(object_id)
            for (field_object_id, field_name), value in field_facts.items():
                if field_object_id != object_id:
                    continue
                writes[(object_id, field_name)] = value
                for child_object_id in sorted(
                    value.object_ids | value.contained_object_ids
                ):
                    if child_object_id not in visited:
                        pending.append(child_object_id)
        return writes

    def _summary_return_field_root_object_ids(
        self,
        values: Iterable[AbstractValue],
        env: TypeEnv,
    ) -> tuple[str, ...]:
        pending = list(values)
        object_ids: list[str] = []
        visited_values: set[int] = set()
        while pending:
            value = pending.pop()
            value_id = id(value)
            if value_id in visited_values:
                continue
            visited_values.add(value_id)
            object_ids.extend(sorted(value.object_ids | value.contained_object_ids))
            for _, child in env.static_child_values(value):
                pending.append(child)
        return tuple(dict.fromkeys(object_ids))

    def _summary_param_index_for_object_id(
        self, key: FunctionKey, object_id: str
    ) -> int | None:
        for index in range(len(key.arg_storage_types)):
            if object_id == summary_param_object_id(key, index):
                return index
        return None

    def _summary_param_contained_index_for_object_id(
        self, key: FunctionKey, object_id: str
    ) -> int | None:
        for index in range(len(key.arg_storage_types)):
            if object_id == summary_param_contained_object_id(key, index):
                return index
        return None

    def _join_global_writes(
        self: _SummaryWritesHost,
        left: dict[str, BindingFact],
        right: dict[str, BindingFact],
    ) -> dict[str, BindingFact]:
        result = dict(left)
        for name, binding in right.items():
            existing = result.get(name)
            result[name] = (
                binding
                if existing is None
                else existing.join(binding, max_members=self.max_variant_members)
            )
        return result
