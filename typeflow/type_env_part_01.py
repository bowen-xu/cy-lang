"""TypeEnv 的第 1 个有界方法分片。"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import replace
from typing import TYPE_CHECKING

import typeflow.domain as _domain

if TYPE_CHECKING:
    from typeflow.domain import TypeEnv

__all__: list[str] = [
    "TypeEnvPart01",
]

from typeflow.domain import (
    AbstractValue,
    BindingFact,
    OwnershipFact,
)


class TypeEnvPart01:
    """保留原值对象方法契约的内部实现。"""

    @classmethod
    def unreachable(cls) -> TypeEnv:
        """执行 TypeEnv 的 `unreachable` 操作。"""

        return cls(reachable=False)

    def lookup(self, name: str) -> BindingFact | None:
        """执行 TypeEnv 的 `lookup` 操作。"""

        return self.bindings.get(name)

    def lookup_field(self, object_name: str, field_name: str) -> AbstractValue | None:
        """执行 TypeEnv 的 `lookup_field` 操作。"""

        binding = self.lookup(object_name)
        if binding is None or not binding.value.object_ids:
            return self.field_facts.get((object_name, field_name))
        value = AbstractValue.bottom()
        for object_id in binding.value.object_ids:
            fact = self.field_facts.get((object_id, field_name))
            if fact is None:
                return None
            value = value.join(fact)
        return value

    def ownership_facts(
        self, value: AbstractValue | None = None
    ) -> tuple[OwnershipFact, ...]:
        """执行 TypeEnv 的 `ownership_facts` 操作。"""

        object_ids = (
            value.object_ids
            if value is not None
            else frozenset(
                object_id
                for binding in self.bindings.values()
                if not binding.deleted and not binding.moved
                for object_id in binding.value.object_ids
            )
        )
        facts: list[OwnershipFact] = []
        for object_id in sorted(object_ids):
            owners = frozenset(
                name
                for name, binding in self.bindings.items()
                if not binding.deleted
                and not binding.moved
                and object_id in binding.value.object_ids
            )
            escaped = any(
                binding.escaped
                for binding in self.bindings.values()
                if not binding.deleted
                and not binding.moved
                and object_id in binding.value.object_ids
            )
            facts.append(
                OwnershipFact(object_id=object_id, owners=owners, escaped=escaped)
            )
        return tuple(facts)

    def ownership_for(self, name: str) -> tuple[OwnershipFact, ...]:
        """执行 TypeEnv 的 `ownership_for` 操作。"""

        binding = self.lookup(name)
        if binding is None or binding.deleted or binding.moved:
            return ()
        return self.ownership_facts(binding.value)

    def unique_owned_object_ids(self, name: str) -> frozenset[str]:
        """执行 TypeEnv 的 `unique_owned_object_ids` 操作。"""

        return frozenset(
            fact.object_id for fact in self.ownership_for(name) if fact.unique
        )

    def live_ref_borrowers_for(self, name: str) -> frozenset[str]:
        """执行 TypeEnv 的 `live_ref_borrowers_for` 操作。"""

        return frozenset(
            borrower
            for borrower, binding in self.bindings.items()
            if (
                borrower != name
                and not binding.deleted
                and not binding.moved
                and (
                    name in binding.value.ref_targets
                    or name in binding.value.borrow_targets
                )
            )
        )

    def with_binding(self, binding: BindingFact) -> TypeEnv:
        """执行 TypeEnv 的 `with_binding` 操作。"""

        if not self.reachable:
            return self
        bindings = dict(self.bindings)
        bindings[binding.name] = binding
        return replace(self, bindings=bindings)

    def declare_global(self, name: str) -> TypeEnv:
        """执行 TypeEnv 的 `declare_global` 操作。"""

        if not self.reachable:
            return self
        binding = self.lookup(name)
        if binding is None or binding.scope != "global":
            raise TypeError(f"global '{name}' is not declared in module globals")
        return _domain.TypeEnv(
            bindings=self.bindings,
            field_facts=self.field_facts,
            maybe_field_facts=self.maybe_field_facts,
            param_index_write_facts=self.param_index_write_facts,
            maybe_param_index_write_facts=self.maybe_param_index_write_facts,
            param_field_index_write_facts=self.param_field_index_write_facts,
            maybe_param_field_index_write_facts=self.maybe_param_field_index_write_facts,
            param_index_field_write_facts=self.param_index_field_write_facts,
            maybe_param_index_field_write_facts=self.maybe_param_index_field_write_facts,
            param_field_index_field_write_facts=self.param_field_index_field_write_facts,
            maybe_param_field_index_field_write_facts=self.maybe_param_field_index_field_write_facts,
            global_declarations=self.global_declarations | {name},
            nonlocal_declarations=self.nonlocal_declarations,
            deleted_object_ids=self.deleted_object_ids,
            maybe_deleted_object_ids=self.maybe_deleted_object_ids,
            deleted_param_child_paths=self.deleted_param_child_paths,
            maybe_deleted_param_child_paths=self.maybe_deleted_param_child_paths,
            allocation_generations=self.allocation_generations,
            reachable=self.reachable,
        )

    def declare_nonlocal(self, name: str) -> TypeEnv:
        """执行 TypeEnv 的 `declare_nonlocal` 操作。"""

        if not self.reachable:
            return self
        binding = self.lookup(name)
        if binding is None or binding.scope not in {"local", "captured"}:
            raise TypeError(f"nonlocal '{name}' is not declared in an outer scope")
        captured = BindingFact(
            name=binding.name,
            declared_type=binding.declared_type,
            storage_type=binding.storage_type,
            value=binding.value,
            scope="captured",
            initialized=binding.initialized,
            escaped=binding.escaped,
            value_escaped=binding.value_escaped,
            escaped_local_ref_targets=binding.escaped_local_ref_targets,
            deleted=binding.deleted,
            moved=binding.moved,
            version=binding.version,
        )
        bindings = dict(self.bindings)
        bindings[name] = captured
        return _domain.TypeEnv(
            bindings=bindings,
            field_facts=self.field_facts,
            maybe_field_facts=self.maybe_field_facts,
            param_index_write_facts=self.param_index_write_facts,
            maybe_param_index_write_facts=self.maybe_param_index_write_facts,
            param_field_index_write_facts=self.param_field_index_write_facts,
            maybe_param_field_index_write_facts=self.maybe_param_field_index_write_facts,
            param_index_field_write_facts=self.param_index_field_write_facts,
            maybe_param_index_field_write_facts=self.maybe_param_index_field_write_facts,
            param_field_index_field_write_facts=self.param_field_index_field_write_facts,
            maybe_param_field_index_field_write_facts=self.maybe_param_field_index_field_write_facts,
            global_declarations=self.global_declarations,
            nonlocal_declarations=self.nonlocal_declarations | {name},
            deleted_object_ids=self.deleted_object_ids,
            maybe_deleted_object_ids=self.maybe_deleted_object_ids,
            deleted_param_child_paths=self.deleted_param_child_paths,
            maybe_deleted_param_child_paths=self.maybe_deleted_param_child_paths,
            allocation_generations=self.allocation_generations,
            reachable=self.reachable,
        )

    def with_field(
        self, object_name: str, field_name: str, value: AbstractValue
    ) -> TypeEnv:
        """执行 TypeEnv 的 `with_field` 操作。"""

        if not self.reachable:
            return self
        binding = self.lookup(object_name)
        object_ids = binding.value.object_ids if binding is not None else frozenset()
        keys = tuple((object_id, field_name) for object_id in object_ids) or (
            (object_name, field_name),
        )
        field_facts = dict(self.field_facts)
        maybe_field_facts = dict(self.maybe_field_facts)
        for key in keys:
            field_facts[key] = value
            maybe_field_facts[key] = value
        return replace(
            self, field_facts=field_facts, maybe_field_facts=maybe_field_facts
        )

    def with_value_field(
        self, object_value: AbstractValue, field_name: str, value: AbstractValue
    ) -> TypeEnv:
        """执行 TypeEnv 的 `with_value_field` 操作。"""

        if not self.reachable or not object_value.object_ids:
            return self
        field_facts = dict(self.field_facts)
        maybe_field_facts = dict(self.maybe_field_facts)
        for object_id in object_value.object_ids:
            field_facts[(object_id, field_name)] = value
            maybe_field_facts[(object_id, field_name)] = value
        return replace(
            self, field_facts=field_facts, maybe_field_facts=maybe_field_facts
        )

    def with_maybe_value_field(
        self, object_value: AbstractValue, field_name: str, value: AbstractValue
    ) -> TypeEnv:
        """执行 TypeEnv 的 `with_maybe_value_field` 操作。"""

        if not self.reachable or not object_value.object_ids:
            return self
        maybe_field_facts = dict(self.maybe_field_facts)
        for object_id in object_value.object_ids:
            key = (object_id, field_name)
            existing = maybe_field_facts.get(key)
            maybe_field_facts[key] = value if existing is None else existing.join(value)
        return replace(self, maybe_field_facts=maybe_field_facts)

    def possible_field_facts(self) -> dict[tuple[str, str], AbstractValue]:
        """执行 TypeEnv 的 `possible_field_facts` 操作。"""

        facts = dict(self.field_facts)
        for key, value in self.maybe_field_facts.items():
            existing = facts.get(key)
            facts[key] = value if existing is None else existing.join(value)
        return facts

    def with_param_index_write(
        self, name: str, index_value: object, value: AbstractValue
    ) -> TypeEnv:
        """执行 TypeEnv 的 `with_param_index_write` 操作。"""

        if not self.reachable:
            return self
        key = (name, index_value)
        facts = dict(self.param_index_write_facts)
        maybe_facts = dict(self.maybe_param_index_write_facts)
        existing = facts.get(key)
        facts[key] = value if existing is None else existing.join(value)
        maybe_existing = maybe_facts.get(key)
        maybe_facts[key] = (
            value if maybe_existing is None else maybe_existing.join(value)
        )
        return replace(
            self,
            param_index_write_facts=facts,
            maybe_param_index_write_facts=maybe_facts,
        )

    def possible_param_index_write_facts(
        self,
    ) -> dict[tuple[str, object], AbstractValue]:
        """执行 TypeEnv 的 `possible_param_index_write_facts` 操作。"""

        facts = dict(self.param_index_write_facts)
        for key, value in self.maybe_param_index_write_facts.items():
            existing = facts.get(key)
            facts[key] = value if existing is None else existing.join(value)
        return facts

    def with_param_field_index_write(
        self,
        name: str,
        field_path: tuple[str, ...],
        index_value: object,
        value: AbstractValue,
    ) -> TypeEnv:
        """执行 TypeEnv 的 `with_param_field_index_write` 操作。"""

        if not self.reachable:
            return self
        key = (name, field_path, index_value)
        facts = dict(self.param_field_index_write_facts)
        maybe_facts = dict(self.maybe_param_field_index_write_facts)
        existing = facts.get(key)
        facts[key] = value if existing is None else existing.join(value)
        maybe_existing = maybe_facts.get(key)
        maybe_facts[key] = (
            value if maybe_existing is None else maybe_existing.join(value)
        )
        return replace(
            self,
            param_field_index_write_facts=facts,
            maybe_param_field_index_write_facts=maybe_facts,
        )

    def possible_param_field_index_write_facts(
        self,
    ) -> dict[tuple[str, tuple[str, ...], object], AbstractValue]:
        """执行 TypeEnv 的 `possible_param_field_index_write_facts` 操作。"""

        facts = dict(self.param_field_index_write_facts)
        for key, value in self.maybe_param_field_index_write_facts.items():
            existing = facts.get(key)
            facts[key] = value if existing is None else existing.join(value)
        return facts

    def with_param_index_field_write(
        self,
        name: str,
        index_value: object,
        field_path: tuple[str, ...],
        value: AbstractValue,
    ) -> TypeEnv:
        """执行 TypeEnv 的 `with_param_index_field_write` 操作。"""

        if not self.reachable:
            return self
        key = (name, index_value, field_path)
        facts = dict(self.param_index_field_write_facts)
        maybe_facts = dict(self.maybe_param_index_field_write_facts)
        existing = facts.get(key)
        facts[key] = value if existing is None else existing.join(value)
        maybe_existing = maybe_facts.get(key)
        maybe_facts[key] = (
            value if maybe_existing is None else maybe_existing.join(value)
        )
        return replace(
            self,
            param_index_field_write_facts=facts,
            maybe_param_index_field_write_facts=maybe_facts,
        )

    def possible_param_index_field_write_facts(
        self,
    ) -> dict[tuple[str, object, tuple[str, ...]], AbstractValue]:
        """执行 TypeEnv 的 `possible_param_index_field_write_facts` 操作。"""

        facts = dict(self.param_index_field_write_facts)
        for key, value in self.maybe_param_index_field_write_facts.items():
            existing = facts.get(key)
            facts[key] = value if existing is None else existing.join(value)
        return facts

    def with_param_field_index_field_write(
        self,
        name: str,
        container_path: tuple[str, ...],
        index_value: object,
        field_path: tuple[str, ...],
        value: AbstractValue,
    ) -> TypeEnv:
        """执行 TypeEnv 的 `with_param_field_index_field_write` 操作。"""

        if not self.reachable:
            return self
        key = (name, container_path, index_value, field_path)
        facts = dict(self.param_field_index_field_write_facts)
        maybe_facts = dict(self.maybe_param_field_index_field_write_facts)
        existing = facts.get(key)
        facts[key] = value if existing is None else existing.join(value)
        maybe_existing = maybe_facts.get(key)
        maybe_facts[key] = (
            value if maybe_existing is None else maybe_existing.join(value)
        )
        return replace(
            self,
            param_field_index_field_write_facts=facts,
            maybe_param_field_index_field_write_facts=maybe_facts,
        )

    def possible_param_field_index_field_write_facts(
        self,
    ) -> dict[tuple[str, tuple[str, ...], object, tuple[str, ...]], AbstractValue]:
        """执行 TypeEnv 的 `possible_param_field_index_field_write_facts` 操作。"""

        facts = dict(self.param_field_index_field_write_facts)
        for key, value in self.maybe_param_field_index_field_write_facts.items():
            existing = facts.get(key)
            facts[key] = value if existing is None else existing.join(value)
        return facts

    def without_bindings(self, names: Iterable[str]) -> TypeEnv:
        """执行 TypeEnv 的 `without_bindings` 操作。"""

        if not self.reachable:
            return self
        bindings = dict(self.bindings)
        for name in names:
            bindings.pop(name, None)
        return replace(self, bindings=bindings)
