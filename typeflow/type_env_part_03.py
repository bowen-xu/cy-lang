"""TypeEnv 的第 3 个有界方法分片。"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import replace
from typing import TYPE_CHECKING

import typeflow.domain as _domain

if TYPE_CHECKING:
    from typeflow.domain import TypeEnv

__all__: list[str] = [
    "TypeEnvPart03",
]

from typeflow.domain import UNKNOWN_CONST, AbstractValue, BindingFact
from typeflow.domain_operations import (
    join_allocation_generations,
    join_possible_field_facts,
    join_possible_field_index_field_write_facts,
    join_possible_field_index_write_facts,
    join_possible_index_field_write_facts,
    join_possible_index_write_facts,
    normalize_storage_type,
)


class TypeEnvPart03:
    """保留原值对象方法契约的内部实现。"""

    def assign(
        self,
        name: str,
        value: AbstractValue,
        *,
        declared_type: str | None = None,
        storage_type: str | None = None,
        initialized: bool = True,
        scope: str | None = None,
    ) -> TypeEnv:
        """执行 TypeEnv 的 `assign` 操作。"""

        if not self.reachable:
            return self
        existing = self.bindings.get(name)
        binding_scope = scope or (
            "captured"
            if name in self.nonlocal_declarations
            else (existing.scope if existing else "local")
        )
        inherited = (
            existing
            if existing is not None and existing.scope == binding_scope
            else None
        )
        declared_type = (
            normalize_storage_type(declared_type)
            if declared_type
            else (inherited.declared_type if inherited else None)
        )
        storage_type = (
            normalize_storage_type(storage_type)
            if storage_type
            else (
                declared_type
                or (
                    inherited.storage_type
                    if inherited and inherited.storage_type
                    else value.type_set.to_storage_type()
                )
            )
        )
        stored_value = AbstractValue.from_type_set(
            value.type_set,
            storage_type=storage_type,
            object_ids=value.object_ids,
            contained_object_ids=value.contained_object_ids,
            ref_targets=value.ref_targets,
            borrow_targets=value.borrow_targets,
            lvalue_targets=value.lvalue_targets,
            local_ref_targets=value.local_ref_targets,
            param_ref_targets=value.param_ref_targets,
            callable_ids=value.callable_ids,
            lazy_iterator_effects=value.lazy_iterator_effects,
            origin=f"assign {name}",
        )
        if value.const_value is not UNKNOWN_CONST:
            stored_value = replace(stored_value, const_value=value.const_value)
        binding = BindingFact(
            name=name,
            declared_type=declared_type,
            storage_type=storage_type,
            value=stored_value,
            scope=binding_scope,
            initialized=initialized,
            escaped=inherited.escaped if inherited else False,
            value_escaped=inherited.value_escaped if inherited else False,
            escaped_local_ref_targets=inherited.escaped_local_ref_targets
            if inherited
            else frozenset(),
            deleted=False,
            moved=False,
            version=inherited.version if inherited else 0,
        )
        bindings = dict(self.bindings)
        bindings[name] = binding
        return replace(self, bindings=bindings)

    def mark_deleted(self, name: str) -> TypeEnv:
        """执行 TypeEnv 的 `mark_deleted` 操作。"""

        if not self.reachable:
            return self
        binding = self.lookup(name)
        if binding is None:
            return self
        bindings = dict(self.bindings)
        bindings[name] = BindingFact(
            name=binding.name,
            declared_type=binding.declared_type,
            storage_type=binding.storage_type,
            value=binding.value,
            scope=binding.scope,
            initialized=binding.initialized,
            escaped=binding.escaped,
            value_escaped=binding.value_escaped,
            escaped_local_ref_targets=binding.escaped_local_ref_targets,
            deleted=True,
            moved=binding.moved,
            version=binding.version + 1,
        )
        return replace(
            self,
            bindings=bindings,
            deleted_object_ids=self.deleted_object_ids | binding.value.object_ids,
            maybe_deleted_object_ids=self.maybe_deleted_object_ids
            | binding.value.object_ids,
        )

    def mark_moved(self, name: str) -> TypeEnv:
        """执行 TypeEnv 的 `mark_moved` 操作。"""

        if not self.reachable:
            return self
        binding = self.lookup(name)
        if binding is None:
            return self
        bindings = dict(self.bindings)
        bindings[name] = BindingFact(
            name=binding.name,
            declared_type=binding.declared_type,
            storage_type=binding.storage_type,
            value=binding.value,
            scope=binding.scope,
            initialized=binding.initialized,
            escaped=binding.escaped,
            value_escaped=binding.value_escaped,
            escaped_local_ref_targets=binding.escaped_local_ref_targets,
            deleted=binding.deleted,
            moved=True,
            version=binding.version + 1,
        )
        return replace(self, bindings=bindings)

    def mark_object_ids_deleted(self, object_ids: Iterable[str]) -> TypeEnv:
        """执行 TypeEnv 的 `mark_object_ids_deleted` 操作。"""

        if not self.reachable:
            return self
        deleted_ids = frozenset(object_ids)
        if not deleted_ids:
            return self
        return replace(
            self,
            deleted_object_ids=self.deleted_object_ids | deleted_ids,
            maybe_deleted_object_ids=self.maybe_deleted_object_ids | deleted_ids,
        )

    def mark_object_ids_maybe_deleted(self, object_ids: Iterable[str]) -> TypeEnv:
        """执行 TypeEnv 的 `mark_object_ids_maybe_deleted` 操作。"""

        if not self.reachable:
            return self
        deleted_ids = frozenset(object_ids)
        if not deleted_ids:
            return self
        return replace(
            self, maybe_deleted_object_ids=self.maybe_deleted_object_ids | deleted_ids
        )

    def mark_param_child_path_deleted(self, path: tuple[object, ...]) -> TypeEnv:
        """执行 TypeEnv 的 `mark_param_child_path_deleted` 操作。"""

        if not self.reachable:
            return self
        return replace(
            self,
            deleted_param_child_paths=self.deleted_param_child_paths | {path},
            maybe_deleted_param_child_paths=self.maybe_deleted_param_child_paths
            | {path},
        )

    def allocation_generation(self, site_key: object) -> int:
        """执行 TypeEnv 的 `allocation_generation` 操作。"""

        return self.allocation_generations.get(site_key, 0)

    def with_allocation_generation(self, site_key: object, generation: int) -> TypeEnv:
        """执行 TypeEnv 的 `with_allocation_generation` 操作。"""

        if not self.reachable:
            return self
        if generation <= self.allocation_generation(site_key):
            return self
        generations = dict(self.allocation_generations)
        generations[site_key] = generation
        return replace(self, allocation_generations=generations)

    def join(self, other: TypeEnv, *, max_members: int | None = None) -> TypeEnv:
        """执行 TypeEnv 的 `join` 操作。"""

        if not self.reachable:
            return other
        if not other.reachable:
            return self
        names = set(self.bindings) | set(other.bindings)
        bindings: dict[str, BindingFact] = {}
        for name in names:
            left = self.bindings.get(name)
            right = other.bindings.get(name)
            if left is None:
                bindings[name] = BindingFact(
                    name=name,
                    declared_type=right.declared_type,
                    storage_type=right.storage_type,
                    value=right.value,
                    scope=right.scope,
                    initialized=False,
                    escaped=right.escaped,
                    value_escaped=right.value_escaped,
                    escaped_local_ref_targets=right.escaped_local_ref_targets,
                    deleted=False,
                    moved=False,
                    version=right.version,
                )
            elif right is None:
                bindings[name] = BindingFact(
                    name=name,
                    declared_type=left.declared_type,
                    storage_type=left.storage_type,
                    value=left.value,
                    scope=left.scope,
                    initialized=False,
                    escaped=left.escaped,
                    value_escaped=left.value_escaped,
                    escaped_local_ref_targets=left.escaped_local_ref_targets,
                    deleted=False,
                    moved=False,
                    version=left.version,
                )
            else:
                bindings[name] = left.join(right, max_members=max_members)
        field_keys = set(self.field_facts) | set(other.field_facts)
        field_facts: dict[tuple[str, str], AbstractValue] = {}
        for key in field_keys:
            left = self.field_facts.get(key)
            right = other.field_facts.get(key)
            if left is not None and right is not None:
                field_facts[key] = left.join(right, max_members=max_members)
        maybe_field_facts = join_possible_field_facts(
            self.possible_field_facts(),
            other.possible_field_facts(),
            max_members=max_members,
        )
        param_index_write_keys = set(self.param_index_write_facts) | set(
            other.param_index_write_facts
        )
        param_index_write_facts: dict[tuple[str, object], AbstractValue] = {}
        for key in param_index_write_keys:
            left = self.param_index_write_facts.get(key)
            right = other.param_index_write_facts.get(key)
            if left is not None and right is not None:
                param_index_write_facts[key] = left.join(right, max_members=max_members)
        maybe_param_index_write_facts = join_possible_index_write_facts(
            self.possible_param_index_write_facts(),
            other.possible_param_index_write_facts(),
            max_members=max_members,
        )
        param_field_index_write_keys = set(self.param_field_index_write_facts) | set(
            other.param_field_index_write_facts
        )
        param_field_index_write_facts: dict[
            tuple[str, tuple[str, ...], object], AbstractValue
        ] = {}
        for key in param_field_index_write_keys:
            left = self.param_field_index_write_facts.get(key)
            right = other.param_field_index_write_facts.get(key)
            if left is not None and right is not None:
                param_field_index_write_facts[key] = left.join(
                    right, max_members=max_members
                )
        maybe_param_field_index_write_facts = join_possible_field_index_write_facts(
            self.possible_param_field_index_write_facts(),
            other.possible_param_field_index_write_facts(),
            max_members=max_members,
        )
        param_index_field_write_keys = set(self.param_index_field_write_facts) | set(
            other.param_index_field_write_facts
        )
        param_index_field_write_facts: dict[
            tuple[str, object, tuple[str, ...]], AbstractValue
        ] = {}
        for key in param_index_field_write_keys:
            left = self.param_index_field_write_facts.get(key)
            right = other.param_index_field_write_facts.get(key)
            if left is not None and right is not None:
                param_index_field_write_facts[key] = left.join(
                    right, max_members=max_members
                )
        maybe_param_index_field_write_facts = join_possible_index_field_write_facts(
            self.possible_param_index_field_write_facts(),
            other.possible_param_index_field_write_facts(),
            max_members=max_members,
        )
        param_field_index_field_write_keys = set(
            self.param_field_index_field_write_facts
        ) | set(other.param_field_index_field_write_facts)
        param_field_index_field_write_facts: dict[
            tuple[str, tuple[str, ...], object, tuple[str, ...]], AbstractValue
        ] = {}
        for key in param_field_index_field_write_keys:
            left = self.param_field_index_field_write_facts.get(key)
            right = other.param_field_index_field_write_facts.get(key)
            if left is not None and right is not None:
                param_field_index_field_write_facts[key] = left.join(
                    right, max_members=max_members
                )
        maybe_param_field_index_field_write_facts = (
            join_possible_field_index_field_write_facts(
                self.possible_param_field_index_field_write_facts(),
                other.possible_param_field_index_field_write_facts(),
                max_members=max_members,
            )
        )
        return _domain.TypeEnv(
            bindings=bindings,
            field_facts=field_facts,
            maybe_field_facts=maybe_field_facts,
            param_index_write_facts=param_index_write_facts,
            maybe_param_index_write_facts=maybe_param_index_write_facts,
            param_field_index_write_facts=param_field_index_write_facts,
            maybe_param_field_index_write_facts=maybe_param_field_index_write_facts,
            param_index_field_write_facts=param_index_field_write_facts,
            maybe_param_index_field_write_facts=maybe_param_index_field_write_facts,
            param_field_index_field_write_facts=param_field_index_field_write_facts,
            maybe_param_field_index_field_write_facts=maybe_param_field_index_field_write_facts,
            global_declarations=self.global_declarations | other.global_declarations,
            nonlocal_declarations=self.nonlocal_declarations
            | other.nonlocal_declarations,
            deleted_object_ids=self.deleted_object_ids & other.deleted_object_ids,
            maybe_deleted_object_ids=self.maybe_deleted_object_ids
            | other.maybe_deleted_object_ids,
            deleted_param_child_paths=self.deleted_param_child_paths
            & other.deleted_param_child_paths,
            maybe_deleted_param_child_paths=(
                self.maybe_deleted_param_child_paths
                | other.maybe_deleted_param_child_paths
            ),
            allocation_generations=join_allocation_generations(
                self.allocation_generations, other.allocation_generations
            ),
            reachable=True,
        )
