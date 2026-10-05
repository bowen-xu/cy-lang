"""TypeFlow 类型环境领域对象及生命周期运算。"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field, replace

from typeflow.abstract_value import AbstractValue
from typeflow.binding_fact import BindingFact
from typeflow.domain_operations import (
    join_allocation_generations,
    join_possible_field_facts,
    join_possible_field_index_field_write_facts,
    join_possible_field_index_write_facts,
    join_possible_index_field_write_facts,
    join_possible_index_write_facts,
    normalize_storage_type,
    static_child_values,
)
from typeflow.value_domain import UNKNOWN_CONST

__all__: list[str] = ["OwnershipFact", "TypeEnv"]


@dataclass(frozen=True)
class OwnershipFact:
    """保存对象身份、所有者集合和逃逸状态。"""

    object_id: str
    owners: frozenset[str] = field(default_factory=frozenset)
    escaped: bool = False

    @property
    def unique(self) -> bool:
        """判断对象是否只有一个未逃逸所有者。"""

        return len(self.owners) == 1 and not self.escaped


@dataclass(frozen=True)
class TypeEnv:
    """保存 TypeFlow 的绑定、字段、生命周期和可达性事实。"""

    bindings: dict[str, BindingFact] = field(default_factory=dict)

    field_facts: dict[tuple[str, str], AbstractValue] = field(default_factory=dict)

    maybe_field_facts: dict[tuple[str, str], AbstractValue] = field(
        default_factory=dict
    )

    param_index_write_facts: dict[tuple[str, object], AbstractValue] = field(
        default_factory=dict
    )

    maybe_param_index_write_facts: dict[tuple[str, object], AbstractValue] = field(
        default_factory=dict
    )

    param_field_index_write_facts: dict[
        tuple[str, tuple[str, ...], object], AbstractValue
    ] = field(default_factory=dict)

    maybe_param_field_index_write_facts: dict[
        tuple[str, tuple[str, ...], object], AbstractValue
    ] = field(default_factory=dict)

    param_index_field_write_facts: dict[
        tuple[str, object, tuple[str, ...]], AbstractValue
    ] = field(default_factory=dict)

    maybe_param_index_field_write_facts: dict[
        tuple[str, object, tuple[str, ...]], AbstractValue
    ] = field(default_factory=dict)

    param_field_index_field_write_facts: dict[
        tuple[str, tuple[str, ...], object, tuple[str, ...]], AbstractValue
    ] = field(default_factory=dict)

    maybe_param_field_index_field_write_facts: dict[
        tuple[str, tuple[str, ...], object, tuple[str, ...]], AbstractValue
    ] = field(default_factory=dict)

    global_declarations: frozenset[str] = frozenset()

    nonlocal_declarations: frozenset[str] = frozenset()

    deleted_object_ids: frozenset[str] = frozenset()

    maybe_deleted_object_ids: frozenset[str] = frozenset()

    deleted_param_child_paths: frozenset[tuple[object, ...]] = frozenset()

    maybe_deleted_param_child_paths: frozenset[tuple[object, ...]] = frozenset()

    allocation_generations: dict[object, int] = field(default_factory=dict)

    reachable: bool = True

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
        return TypeEnv(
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
            maybe_param_field_index_field_write_facts=(
                self.maybe_param_field_index_field_write_facts
            ),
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
        return TypeEnv(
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
            maybe_param_field_index_field_write_facts=(
                self.maybe_param_field_index_field_write_facts
            ),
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
        object_ids: frozenset[str] = (
            binding.value.object_ids if binding is not None else frozenset()
        )
        keys: tuple[tuple[str, str], ...] = tuple(
            (object_id, field_name) for object_id in object_ids
        ) or ((object_name, field_name),)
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
            _ = bindings.pop(name, None)
        return replace(self, bindings=bindings)

    def escape_value(self, value: AbstractValue) -> TypeEnv:
        """标记值及其关联对象逃逸，并清理确定字段事实。"""
        if not self.reachable or not (value.object_ids or value.contained_object_ids):
            return self
        escaped_ids = self.value_contained_object_ids(value)
        if not escaped_ids:
            return self
        escaped_local_ref_targets = self.value_local_ref_targets(value)
        bindings: dict[str, BindingFact] = {}
        for name, binding in self.bindings.items():
            escapes_same_object = bool(binding.value.object_ids & escaped_ids)
            bindings[name] = BindingFact(
                name=binding.name,
                declared_type=binding.declared_type,
                storage_type=binding.storage_type,
                value=binding.value,
                scope=binding.scope,
                initialized=binding.initialized,
                escaped=binding.escaped or escapes_same_object,
                value_escaped=binding.value_escaped,
                escaped_local_ref_targets=(
                    binding.escaped_local_ref_targets | escaped_local_ref_targets
                    if escapes_same_object
                    else binding.escaped_local_ref_targets
                ),
                deleted=binding.deleted,
                moved=binding.moved,
                version=binding.version,
            )
        field_facts = {
            key: fact
            for key, fact in self.field_facts.items()
            if key[0] not in escaped_ids
        }
        maybe_field_facts = {
            key: fact
            for key, fact in self.maybe_field_facts.items()
            if key[0] not in escaped_ids
        }
        for key, fact in self.possible_field_facts().items():
            if key[0] not in escaped_ids:
                continue
            existing = maybe_field_facts.get(key)
            maybe_field_facts[key] = fact if existing is None else existing.join(fact)
        return replace(
            self,
            bindings=bindings,
            field_facts=field_facts,
            maybe_field_facts=maybe_field_facts,
        )

    def value_local_ref_targets(self, value: AbstractValue) -> frozenset[str]:
        """递归收集值及其字段中的 local-ref 目标。"""
        return self._value_local_ref_targets(
            value,
            visited_objects=frozenset(),
            visited_values=frozenset(),
        )

    def value_contained_object_ids(self, value: AbstractValue) -> frozenset[str]:
        """递归收集值及其字段包含的对象身份。"""
        return self._value_contained_object_ids(
            value,
            visited_objects=frozenset(),
            visited_values=frozenset(),
        )

    def _value_local_ref_targets(
        self,
        value: AbstractValue,
        *,
        visited_objects: frozenset[str],
        visited_values: frozenset[int],
    ) -> frozenset[str]:
        value_id = id(value)
        if value_id in visited_values:
            return frozenset()
        next_values = frozenset((*visited_values, value_id))
        targets: set[str] = set(value.local_ref_targets)
        for _, child in self.static_child_values(value):
            targets.update(
                self._value_local_ref_targets(
                    child,
                    visited_objects=visited_objects,
                    visited_values=next_values,
                )
            )
        field_root_object_ids = self._value_field_root_object_ids(value)
        if field_root_object_ids:
            targets.update(
                self._field_local_ref_targets(
                    field_root_object_ids,
                    visited_objects=visited_objects,
                    visited_values=next_values,
                )
            )
        return frozenset(targets)

    def _value_contained_object_ids(
        self,
        value: AbstractValue,
        *,
        visited_objects: frozenset[str],
        visited_values: frozenset[int],
    ) -> frozenset[str]:
        value_id = id(value)
        if value_id in visited_values:
            return frozenset()
        next_values = frozenset((*visited_values, value_id))
        object_ids: set[str] = set(value.object_ids)
        object_ids.update(value.contained_object_ids)
        for _, child in self.static_child_values(value):
            object_ids.update(
                self._value_contained_object_ids(
                    child,
                    visited_objects=visited_objects,
                    visited_values=next_values,
                )
            )
        field_root_object_ids = self._value_field_root_object_ids(value)
        if field_root_object_ids:
            object_ids.update(
                self._field_contained_object_ids(
                    field_root_object_ids,
                    visited_objects=visited_objects,
                    visited_values=next_values,
                )
            )
        return frozenset(object_ids)

    def _value_field_root_object_ids(self, value: AbstractValue) -> frozenset[str]:
        object_ids = set(value.object_ids)
        if not self.static_child_values(value):
            object_ids.update(value.contained_object_ids)
        return frozenset(object_ids)

    def _field_local_ref_targets(
        self,
        object_ids: frozenset[str],
        *,
        visited_objects: frozenset[str],
        visited_values: frozenset[int],
    ) -> frozenset[str]:
        targets: set[str] = set()
        for object_id in sorted(object_ids):
            if object_id in visited_objects:
                continue
            next_objects = frozenset((*visited_objects, object_id))
            for (
                field_object_id,
                _,
            ), field_value in self.possible_field_facts().items():
                if field_object_id != object_id:
                    continue
                targets.update(
                    self._value_local_ref_targets(
                        field_value,
                        visited_objects=next_objects,
                        visited_values=visited_values,
                    )
                )
            for binding in self.bindings.values():
                if not binding.initialized or binding.deleted or binding.moved:
                    continue
                if object_id not in binding.value.object_ids:
                    continue
                targets.update(
                    self._value_local_ref_targets(
                        binding.value,
                        visited_objects=next_objects,
                        visited_values=visited_values,
                    )
                )
        return frozenset(targets)

    def _field_contained_object_ids(
        self,
        object_ids: frozenset[str],
        *,
        visited_objects: frozenset[str],
        visited_values: frozenset[int],
    ) -> frozenset[str]:
        contained: set[str] = set()
        for object_id in sorted(object_ids):
            if object_id in visited_objects:
                continue
            next_objects = frozenset((*visited_objects, object_id))
            for (
                field_object_id,
                _,
            ), field_value in self.possible_field_facts().items():
                if field_object_id != object_id:
                    continue
                contained.update(
                    self._value_contained_object_ids(
                        field_value,
                        visited_objects=next_objects,
                        visited_values=visited_values,
                    )
                )
            for binding in self.bindings.values():
                if not binding.initialized or binding.deleted or binding.moved:
                    continue
                if object_id not in binding.value.object_ids:
                    continue
                contained.update(
                    self._value_contained_object_ids(
                        binding.value,
                        visited_objects=next_objects,
                        visited_values=visited_values,
                    )
                )
        return frozenset(contained)

    def static_child_values(
        self, value: AbstractValue
    ) -> tuple[tuple[str, AbstractValue], ...]:
        """返回值中由常量结构编码的静态子值。"""
        return tuple(static_child_values(value))

    def mark_value_escaped(self, name: str) -> TypeEnv:
        """按绑定名称标记值逃逸并传播 local-ref 事实。"""
        if not self.reachable:
            return self
        binding = self.lookup(name)
        if binding is None:
            return self
        escaped_local_ref_targets = self.value_local_ref_targets(binding.value)
        bindings = dict(self.bindings)
        bindings[name] = BindingFact(
            name=binding.name,
            declared_type=binding.declared_type,
            storage_type=binding.storage_type,
            value=binding.value,
            scope=binding.scope,
            initialized=binding.initialized,
            escaped=binding.escaped,
            value_escaped=True,
            escaped_local_ref_targets=binding.escaped_local_ref_targets
            | escaped_local_ref_targets,
            deleted=binding.deleted,
            moved=binding.moved,
            version=binding.version,
        )
        return replace(self, bindings=bindings)

    def invalidate_value_fields(
        self, value: AbstractValue, *, preserve_possible: bool = False
    ) -> TypeEnv:
        """使值关联字段失效，并按策略保留可能事实。"""
        if not self.reachable or not value.object_ids:
            return self
        invalidated_ids = value.object_ids
        field_facts = {
            key: fact
            for key, fact in self.field_facts.items()
            if key[0] not in invalidated_ids
        }
        maybe_field_facts = {
            key: fact
            for key, fact in self.maybe_field_facts.items()
            if key[0] not in invalidated_ids
        }
        if preserve_possible:
            for key, fact in self.possible_field_facts().items():
                if key[0] not in invalidated_ids:
                    continue
                existing = maybe_field_facts.get(key)
                maybe_field_facts[key] = (
                    fact if existing is None else existing.join(fact)
                )
        return replace(
            self, field_facts=field_facts, maybe_field_facts=maybe_field_facts
        )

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
                assert right is not None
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
                assert left is not None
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
        return TypeEnv(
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

    def overlay(self, other: TypeEnv) -> TypeEnv:
        """覆盖合并两个环境并保留可能字段与生命周期事实。"""
        if not self.reachable:
            return other
        if not other.reachable:
            return self
        bindings = dict(self.bindings)
        bindings.update(other.bindings)
        field_facts = dict(self.field_facts)
        field_facts.update(other.field_facts)
        maybe_field_facts = dict(self.possible_field_facts())
        maybe_field_facts.update(other.possible_field_facts())
        param_index_write_facts = dict(self.param_index_write_facts)
        param_index_write_facts.update(other.param_index_write_facts)
        maybe_param_index_write_facts = dict(self.possible_param_index_write_facts())
        maybe_param_index_write_facts.update(other.possible_param_index_write_facts())
        param_field_index_write_facts = dict(self.param_field_index_write_facts)
        param_field_index_write_facts.update(other.param_field_index_write_facts)
        maybe_param_field_index_write_facts = dict(
            self.possible_param_field_index_write_facts()
        )
        maybe_param_field_index_write_facts.update(
            other.possible_param_field_index_write_facts()
        )
        param_index_field_write_facts = dict(self.param_index_field_write_facts)
        param_index_field_write_facts.update(other.param_index_field_write_facts)
        maybe_param_index_field_write_facts = dict(
            self.possible_param_index_field_write_facts()
        )
        maybe_param_index_field_write_facts.update(
            other.possible_param_index_field_write_facts()
        )
        param_field_index_field_write_facts = dict(
            self.param_field_index_field_write_facts
        )
        param_field_index_field_write_facts.update(
            other.param_field_index_field_write_facts
        )
        maybe_param_field_index_field_write_facts = dict(
            self.possible_param_field_index_field_write_facts()
        )
        maybe_param_field_index_field_write_facts.update(
            other.possible_param_field_index_field_write_facts()
        )
        return TypeEnv(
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
            deleted_object_ids=self.deleted_object_ids | other.deleted_object_ids,
            maybe_deleted_object_ids=self.maybe_deleted_object_ids
            | other.maybe_deleted_object_ids,
            deleted_param_child_paths=(
                self.deleted_param_child_paths | other.deleted_param_child_paths
            ),
            maybe_deleted_param_child_paths=(
                self.maybe_deleted_param_child_paths
                | other.maybe_deleted_param_child_paths
            ),
            allocation_generations=join_allocation_generations(
                self.allocation_generations,
                other.allocation_generations,
            ),
            reachable=True,
        )
