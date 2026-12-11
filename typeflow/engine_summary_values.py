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
from typeflow.engine_model import TypeFlowError
from typeflow.functions import FunctionKey, FunctionSummary
from typeflow.model import (
    Expr,
)
from typeflow.summary_const_mapping import materialize_summary_const_value
from typeflow.summary_lvalue_mapping import materialize_summary_lvalue_targets
from typeflow.summary_return_mapping import (
    map_summary_object_ids,
    map_summary_reference_targets,
)
from typeflow.types import TypeKind


class _SummaryValuesHost(Protocol):
    """Minimal host collaboration contract required for summary value materialization."""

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
    """Recover static container facts and materialize summary values/lvalues."""

    def _restore_static_container_fact(
        self: _SummaryValuesHost,
        receiver_expr: Expr,
        receiver: AbstractValue,
        env: TypeEnv,
    ) -> TypeEnv:
        if receiver.const_value is UNKNOWN_CONST:
            return env
        replace_static_container_facts = (
            # Cross-responsibility host contract.
            self._replace_static_container_facts  # pyright: ignore[reportPrivateUsage]
        )
        return replace_static_container_facts(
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
        possible_static_index_values = (
            # Cross-responsibility host contract.
            self._possible_static_index_values  # pyright: ignore[reportPrivateUsage]
        )
        lookup_value_field_path = (
            # Cross-responsibility host contract.
            self._lookup_value_field_path  # pyright: ignore[reportPrivateUsage]
        )
        current = env
        source_env = lookup_env if lookup_env is not None else env
        for owner_value in possible_static_index_values(receiver):
            deleted_value = lookup_value_field_path(owner_value, field_path, source_env)
            if deleted_value is not None:
                current = current.mark_object_ids_maybe_deleted(
                    deleted_value.object_ids
                )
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
        possible_static_index_values = (
            # Cross-responsibility host contract.
            self._possible_static_index_values  # pyright: ignore[reportPrivateUsage]
        )
        lookup_value_field_path = (
            # Cross-responsibility host contract.
            self._lookup_value_field_path  # pyright: ignore[reportPrivateUsage]
        )
        assign_value_field_path = (
            # Cross-responsibility host contract.
            self._assign_value_field_path  # pyright: ignore[reportPrivateUsage]
        )
        current = env
        source_env = lookup_env if lookup_env is not None else env
        for owner_value in possible_static_index_values(receiver):
            existing = lookup_value_field_path(owner_value, field_path, source_env)
            joined = (
                value
                if existing is None
                else existing.join(value, max_members=self.max_variant_members)
            )
            current = assign_value_field_path(owner_value, field_path, joined, current)
        return current

    def _possible_static_index_values(
        self: _SummaryValuesHost, receiver: AbstractValue
    ) -> tuple[AbstractValue, ...]:
        static_list_entries = (
            # Cross-responsibility host contract.
            self._static_list_entries  # pyright: ignore[reportPrivateUsage]
        )
        static_list_prefix_entries = (
            # Cross-responsibility host contract.
            self._static_list_prefix_entries  # pyright: ignore[reportPrivateUsage]
        )
        static_tuple_entries = (
            # Cross-responsibility host contract.
            self._static_tuple_entries  # pyright: ignore[reportPrivateUsage]
        )
        static_dict_entries = (
            # Cross-responsibility host contract.
            self._static_dict_entries  # pyright: ignore[reportPrivateUsage]
        )
        entries = static_list_entries(receiver)
        if entries is not None:
            return entries
        prefix_entries = static_list_prefix_entries(receiver)
        if prefix_entries is not None:
            return prefix_entries
        tuple_entries = static_tuple_entries(receiver)
        if tuple_entries is not None:
            return tuple_entries
        dict_entries = static_dict_entries(receiver)
        if dict_entries is not None:
            return tuple(value for _, value in dict_entries)
        return ()

    def _existing_static_index_fact(
        self: _SummaryValuesHost,
        receiver: AbstractValue,
        index: AbstractValue,
    ) -> AbstractValue | None:
        static_list_index_value = (
            # Cross-responsibility host contract.
            self._static_list_index_value  # pyright: ignore[reportPrivateUsage]
        )
        static_tuple_index_value = (
            # Cross-responsibility host contract.
            self._static_tuple_index_value  # pyright: ignore[reportPrivateUsage]
        )
        static_dict_key_value = (
            # Cross-responsibility host contract.
            self._static_dict_key_value  # pyright: ignore[reportPrivateUsage]
        )
        if receiver.type_set.is_top or receiver.type_set.is_bottom:
            return None
        result = AbstractValue.bottom()
        found = False
        for typ in receiver.type_set.members:
            if typ.kind in {TypeKind.LIST, TypeKind.ILIST, TypeKind.ARRAY}:
                try:
                    precise = static_list_index_value(receiver, index)
                except TypeFlowError:
                    precise = None
                if precise is not None:
                    result = result.join(precise, max_members=self.max_variant_members)
                    found = True
            elif typ.kind == TypeKind.TUPLE and isinstance(index.const_value, int):
                position = index.const_value
                if position < 0:
                    position += len(typ.args)
                precise = static_tuple_index_value(receiver, position)
                if precise is not None:
                    result = result.join(precise, max_members=self.max_variant_members)
                    found = True
            elif typ.kind == TypeKind.DICT:
                precise = static_dict_key_value(receiver, index)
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
        materialize_summary_param_ref_read = (
            # Cross-responsibility host contract.
            self._materialize_summary_param_ref_read  # pyright: ignore[reportPrivateUsage]
        )
        materialize_summary_const_value = (
            # Cross-responsibility host contract.
            self._materialize_summary_const_value  # pyright: ignore[reportPrivateUsage]
        )
        param_read = materialize_summary_param_ref_read(value, key, args, env)
        if param_read is not None:
            return param_read
        summaries = (
            # Cross-responsibility host contract.
            self._summaries  # pyright: ignore[reportPrivateUsage]
        )
        summary = summaries.get(key)
        param_names = summary.param_names if summary is not None else ()
        mapped_ids, mapped_contained_object_ids, changed = map_summary_object_ids(
            value,
            key,
            args,
            materialization_site,
        )
        (
            mapped_local_ref_targets,
            mapped_ref_targets,
            mapped_param_ref_targets,
            extra_lvalue_targets,
            reference_changed,
        ) = map_summary_reference_targets(value, key, args, param_names)
        changed = changed or reference_changed
        mapped_lvalue_targets = materialize_summary_lvalue_targets(
            value.lvalue_targets,
            param_names,
            args,
        ) | frozenset(extra_lvalue_targets)
        if mapped_lvalue_targets != value.lvalue_targets:
            changed = True
        materialized_const = materialize_summary_const_value(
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
                object_ids=mapped_ids,
                contained_object_ids=mapped_contained_object_ids,
                ref_targets=mapped_ref_targets,
                lvalue_targets=mapped_lvalue_targets,
                local_ref_targets=mapped_local_ref_targets,
                param_ref_targets=mapped_param_ref_targets,
                const_value=materialized_const,
            )
        return value

    def _materialize_summary_const_value(
        self: _SummaryValuesHost,
        const_value: object,
        key: FunctionKey,
        args: list[AbstractValue],
        *,
        env: TypeEnv | None = None,
        materialization_site: str | None = None,
    ) -> object:
        materialize_summary_return = (
            # Cross-responsibility host contract.
            self._materialize_summary_return  # pyright: ignore[reportPrivateUsage]
        )
        return materialize_summary_const_value(
            const_value,
            lambda value: materialize_summary_return(
                value,
                key,
                args,
                env=env,
                materialization_site=materialization_site,
            ),
        )
