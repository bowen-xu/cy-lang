"""TypeFlow summary value and lvalue materialization responsibilities."""

from __future__ import annotations

__all__ = ["SummaryValues"]

from collections.abc import Iterable
from dataclasses import replace
from typing import Protocol

from typeflow.domain import (
    UNKNOWN_CONST,
    AbstractValue,
    TypeEnv,
)
from typeflow.engine_helpers import (
    summary_param_contained_object_id,
    summary_param_local_ref_id,
    summary_param_object_id,
    summary_return_object_id,
)
from typeflow.engine_model import TypeFlowError
from typeflow.functions import FunctionKey, FunctionSummary
from typeflow.model import (
    Expr,
    Literal,
    Name,
)
from typeflow.types import TypeKind


class _SummaryValuesHost(Protocol):
    """summary value materialization 所需的最小宿主协作契约。"""

    max_variant_members: int
    _summaries: dict[FunctionKey, FunctionSummary]

    def _replace_static_container_facts(
        self,
        receiver_expr: Expr,
        receiver: AbstractValue,
        const_value: object,
        env: TypeEnv,
        extra_values: Iterable[AbstractValue] = (),
    ) -> TypeEnv: ...

    def _lookup_value_field_path(
        self,
        receiver_value: AbstractValue,
        field_path: tuple[str, ...],
        env: TypeEnv,
    ) -> AbstractValue | None: ...

    def _assign_value_field_path(
        self,
        receiver: AbstractValue,
        field_path: tuple[str, ...],
        value: AbstractValue,
        env: TypeEnv,
    ) -> TypeEnv: ...

    def _static_list_entries(
        self, receiver: AbstractValue
    ) -> tuple[AbstractValue, ...] | None: ...

    def _static_list_prefix_entries(
        self, receiver: AbstractValue
    ) -> tuple[AbstractValue, ...] | None: ...

    def _static_tuple_entries(
        self, receiver: AbstractValue
    ) -> tuple[AbstractValue, ...] | None: ...

    def _static_dict_entries(
        self, receiver: AbstractValue
    ) -> tuple[tuple[object, AbstractValue], ...] | None: ...

    def _static_list_index_value(
        self, receiver: AbstractValue, index: AbstractValue
    ) -> AbstractValue | None: ...

    def _static_tuple_index_value(
        self, receiver: AbstractValue, position: int
    ) -> AbstractValue | None: ...

    def _static_dict_key_value(
        self, receiver: AbstractValue, index: AbstractValue
    ) -> AbstractValue | None: ...

    def _materialize_summary_param_ref_read(
        self,
        value: AbstractValue,
        key: FunctionKey,
        args: list[AbstractValue],
        env: TypeEnv | None,
    ) -> AbstractValue | None: ...

    def _possible_static_index_values(
        self, receiver: AbstractValue
    ) -> tuple[AbstractValue, ...]: ...

    def _materialize_summary_return(
        self,
        value: AbstractValue,
        key: FunctionKey,
        args: list[AbstractValue],
        *,
        env: TypeEnv | None = None,
        materialization_site: str | None = None,
    ) -> AbstractValue: ...

    def _materialize_summary_lvalue_targets(
        self,
        targets: frozenset[tuple[object, ...]],
        key: FunctionKey,
        args: list[AbstractValue],
    ) -> frozenset[tuple[object, ...]]: ...

    def _materialize_summary_lvalue_target(
        self,
        target: tuple[object, ...],
        param_names: tuple[str, ...],
        args: list[AbstractValue],
    ) -> tuple[object, ...]: ...

    def _materialize_summary_dynamic_index(
        self,
        marker: object,
        param_names: tuple[str, ...],
        args: list[AbstractValue],
    ) -> object | None: ...

    def _materialize_summary_lvalue_owner(
        self,
        owner: object,
        param_names: tuple[str, ...],
        args: list[AbstractValue],
    ) -> object: ...

    def _materialize_summary_const_value(
        self,
        const_value: object,
        key: FunctionKey,
        args: list[AbstractValue],
        *,
        env: TypeEnv | None = None,
        materialization_site: str | None = None,
    ) -> object: ...


class SummaryValues:
    """恢复 static container facts 并物化 summary values/lvalues。"""

    def _restore_static_container_fact(
        self: _SummaryValuesHost,
        receiver_expr: Expr,
        receiver: AbstractValue,
        env: TypeEnv,
    ) -> TypeEnv:
        if receiver.const_value is UNKNOWN_CONST:
            return env
        return self._replace_static_container_facts(
            receiver_expr, receiver, receiver.const_value, env
        )

    def _mark_possible_index_field_values_maybe_deleted(
        self: _SummaryValuesHost,
        receiver: AbstractValue,
        field_path: tuple[str, ...],
        env: TypeEnv,
        *,
        lookup_env: TypeEnv | None = None,
    ) -> TypeEnv:
        current = env
        source_env = lookup_env if lookup_env is not None else env
        for owner_value in self._possible_static_index_values(receiver):
            deleted_value = self._lookup_value_field_path(owner_value, field_path, source_env)
            if deleted_value is not None:
                current = current.mark_object_ids_maybe_deleted(deleted_value.object_ids)
        return current

    def _maybe_update_unknown_index_field_static_facts(
        self: _SummaryValuesHost,
        receiver: AbstractValue,
        field_path: tuple[str, ...],
        value: AbstractValue,
        env: TypeEnv,
        *,
        lookup_env: TypeEnv | None = None,
    ) -> TypeEnv:
        current = env
        source_env = lookup_env if lookup_env is not None else env
        for owner_value in self._possible_static_index_values(receiver):
            existing = self._lookup_value_field_path(owner_value, field_path, source_env)
            joined = (
                value
                if existing is None
                else existing.join(value, max_members=self.max_variant_members)
            )
            current = self._assign_value_field_path(owner_value, field_path, joined, current)
        return current

    def _possible_static_index_values(
        self: _SummaryValuesHost, receiver: AbstractValue
    ) -> tuple[AbstractValue, ...]:
        entries = self._static_list_entries(receiver)
        if entries is not None:
            return entries
        prefix_entries = self._static_list_prefix_entries(receiver)
        if prefix_entries is not None:
            return prefix_entries
        tuple_entries = self._static_tuple_entries(receiver)
        if tuple_entries is not None:
            return tuple_entries
        dict_entries = self._static_dict_entries(receiver)
        if dict_entries is not None:
            return tuple(value for _, value in dict_entries)
        return ()

    def _existing_static_index_fact(
        self: _SummaryValuesHost,
        receiver: AbstractValue,
        index: AbstractValue,
    ) -> AbstractValue | None:
        if receiver.type_set.is_top or receiver.type_set.is_bottom:
            return None
        result = AbstractValue.bottom()
        found = False
        for typ in receiver.type_set.members:
            if typ.kind in {TypeKind.LIST, TypeKind.ILIST, TypeKind.ARRAY}:
                try:
                    precise = self._static_list_index_value(receiver, index)
                except TypeFlowError:
                    precise = None
                if precise is not None:
                    result = result.join(precise, max_members=self.max_variant_members)
                    found = True
            elif typ.kind == TypeKind.TUPLE and isinstance(index.const_value, int):
                position = index.const_value
                if position < 0:
                    position += len(typ.args)
                precise = self._static_tuple_index_value(receiver, position)
                if precise is not None:
                    result = result.join(precise, max_members=self.max_variant_members)
                    found = True
            elif typ.kind == TypeKind.DICT:
                precise = self._static_dict_key_value(receiver, index)
                if precise is not None:
                    result = result.join(precise, max_members=self.max_variant_members)
                    found = True
        return result if found else None

    def _materialize_summary_return(
        self: _SummaryValuesHost,
        value: AbstractValue,
        key: FunctionKey,
        args: list[AbstractValue],
        *,
        env: TypeEnv | None = None,
        materialization_site: str | None = None,
    ) -> AbstractValue:
        param_read = self._materialize_summary_param_ref_read(value, key, args, env)
        if param_read is not None:
            return param_read
        summary = self._summaries.get(key)
        param_names = summary.param_names if summary is not None else ()
        mapped_ids: set[str] = set()
        mapped_contained_object_ids: set[str] = set()
        changed = False
        for object_id in value.object_ids:
            mapped = False
            for index, arg in enumerate(args):
                if object_id == summary_param_object_id(key, index):
                    mapped_ids.update(arg.object_ids)
                    mapped = True
                    changed = True
                    break
                if object_id == summary_param_contained_object_id(key, index):
                    mapped_ids.update(arg.contained_object_ids)
                    mapped = True
                    changed = True
                    break
            if not mapped:
                mapped_ids.add(summary_return_object_id(key, materialization_site, object_id))
                changed = True
        for object_id in value.contained_object_ids:
            mapped = False
            for index, arg in enumerate(args):
                if object_id == summary_param_object_id(key, index):
                    mapped_contained_object_ids.update(arg.object_ids)
                    mapped = True
                    changed = True
                    break
                if object_id == summary_param_contained_object_id(key, index):
                    mapped_contained_object_ids.update(arg.contained_object_ids)
                    mapped = True
                    changed = True
                    break
            if not mapped:
                mapped_contained_object_ids.add(
                    summary_return_object_id(key, materialization_site, object_id)
                )
                changed = True
        mapped_local_ref_targets: set[str] = set()
        for target in value.local_ref_targets:
            mapped = False
            for index, arg in enumerate(args):
                if target == summary_param_local_ref_id(key, index):
                    mapped_local_ref_targets.update(arg.local_ref_targets)
                    mapped = True
                    changed = True
                    break
            if not mapped:
                mapped_local_ref_targets.add(target)
        mapped_ref_targets: set[str] = set()
        mapped_param_ref_targets: set[str] = set()
        extra_lvalue_targets: set[tuple[object, ...]] = set()
        for target in value.ref_targets:
            if target in param_names:
                index = param_names.index(target)
                if index < len(args):
                    arg = args[index]
                    mapped_ref_targets.update(arg.ref_targets)
                    mapped_param_ref_targets.update(arg.param_ref_targets)
                    extra_lvalue_targets.update(arg.lvalue_targets)
                    changed = True
                    continue
            mapped_ref_targets.add(target)
        for target in value.param_ref_targets:
            if target in param_names:
                index = param_names.index(target)
                if index < len(args):
                    arg = args[index]
                    mapped_ref_targets.update(arg.ref_targets)
                    mapped_param_ref_targets.update(arg.param_ref_targets)
                    extra_lvalue_targets.update(arg.lvalue_targets)
                    changed = True
                    continue
            mapped_param_ref_targets.add(target)
        mapped_lvalue_targets = self._materialize_summary_lvalue_targets(
            value.lvalue_targets, key, args
        ) | frozenset(extra_lvalue_targets)
        if mapped_lvalue_targets != value.lvalue_targets:
            changed = True
        materialized_const = self._materialize_summary_const_value(
            value.const_value,
            key,
            args,
            env=env,
            materialization_site=materialization_site,
        )
        if materialized_const is not value.const_value:
            changed = True
        if changed:
            return replace(
                value,
                object_ids=frozenset(mapped_ids),
                contained_object_ids=frozenset(mapped_contained_object_ids),
                ref_targets=frozenset(mapped_ref_targets),
                lvalue_targets=mapped_lvalue_targets,
                local_ref_targets=frozenset(mapped_local_ref_targets),
                param_ref_targets=frozenset(mapped_param_ref_targets),
                const_value=materialized_const,
            )
        return value

    def _materialize_summary_lvalue_targets(
        self: _SummaryValuesHost,
        targets: frozenset[tuple[object, ...]],
        key: FunctionKey,
        args: list[AbstractValue],
    ) -> frozenset[tuple[object, ...]]:
        if not targets:
            return targets
        summary = self._summaries.get(key)
        param_names = summary.param_names if summary is not None else ()
        mapped = tuple(
            self._materialize_summary_lvalue_target(target, param_names, args) for target in targets
        )
        return frozenset(mapped)

    def _materialize_summary_lvalue_target(
        self: _SummaryValuesHost,
        target: tuple[object, ...],
        param_names: tuple[str, ...],
        args: list[AbstractValue],
    ) -> tuple[object, ...]:
        if not target:
            return target
        kind = target[0]
        if kind in {"field", "index"} and len(target) == 3:
            owner = self._materialize_summary_lvalue_owner(target[1], param_names, args)
            return (kind, owner, target[2])
        if kind == "index_dynamic" and len(target) in {2, 3}:
            owner = self._materialize_summary_lvalue_owner(target[1], param_names, args)
            if len(target) == 3:
                index_value = self._materialize_summary_dynamic_index(target[2], param_names, args)
                if index_value is not None:
                    return ("index", owner, index_value)
                return (kind, owner, target[2])
            return (kind, owner)
        return target

    def _materialize_summary_dynamic_index(
        self,
        marker: object,
        param_names: tuple[str, ...],
        args: list[AbstractValue],
    ) -> object | None:
        if isinstance(marker, Name) and marker.name in param_names:
            index = param_names.index(marker.name)
            if index < len(args) and args[index].const_value is not UNKNOWN_CONST:
                try:
                    hash(args[index].const_value)
                except TypeError:
                    return None
                return args[index].const_value
        if isinstance(marker, Literal):
            try:
                hash(marker.value)
            except TypeError:
                return None
            return marker.value
        return None

    def _materialize_summary_lvalue_owner(
        self: _SummaryValuesHost,
        owner: object,
        param_names: tuple[str, ...],
        args: list[AbstractValue],
    ) -> object:
        if isinstance(owner, str) and owner in param_names:
            index = param_names.index(owner)
            if index < len(args):
                arg = args[index]
                if arg.object_ids:
                    return ("object", tuple(sorted(arg.object_ids)), arg.storage_type)
                if len(arg.lvalue_targets) == 1:
                    return next(iter(arg.lvalue_targets))
            return owner
        if not isinstance(owner, tuple) or not owner:
            return owner
        kind = owner[0]
        if kind in {"field", "index"} and len(owner) == 3:
            nested = self._materialize_summary_lvalue_owner(owner[1], param_names, args)
            return (kind, nested, owner[2])
        if kind == "index_dynamic" and len(owner) in {2, 3}:
            nested = self._materialize_summary_lvalue_owner(owner[1], param_names, args)
            if len(owner) == 3:
                index_value = self._materialize_summary_dynamic_index(owner[2], param_names, args)
                if index_value is not None:
                    return ("index", nested, index_value)
            return (kind, nested, owner[2]) if len(owner) == 3 else (kind, nested)
        return owner

    def _materialize_summary_const_value(
        self: _SummaryValuesHost,
        const_value: object,
        key: FunctionKey,
        args: list[AbstractValue],
        *,
        env: TypeEnv | None = None,
        materialization_site: str | None = None,
    ) -> object:
        if const_value is UNKNOWN_CONST:
            return const_value
        if isinstance(const_value, AbstractValue):
            return self._materialize_summary_return(
                const_value,
                key,
                args,
                env=env,
                materialization_site=materialization_site,
            )
        if isinstance(const_value, tuple):
            if (
                len(const_value) in {2, 4}
                and const_value[0] == "list_prefix"
                and isinstance(const_value[1], tuple)
            ):
                materialized_entries = self._materialize_summary_const_value(
                    const_value[1],
                    key,
                    args,
                    env=env,
                    materialization_site=materialization_site,
                )
                if materialized_entries is const_value[1]:
                    return const_value
                if len(const_value) == 4:
                    return (
                        const_value[0],
                        materialized_entries,
                        const_value[2],
                        const_value[3],
                    )
                return (const_value[0], materialized_entries)
            changed = False
            items: list[object] = []
            for item in const_value:
                materialized = self._materialize_summary_const_value(
                    item,
                    key,
                    args,
                    env=env,
                    materialization_site=materialization_site,
                )
                if materialized is not item:
                    changed = True
                items.append(materialized)
            return tuple(items) if changed else const_value
        return const_value
