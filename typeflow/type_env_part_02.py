"""TypeEnv 的第 2 个有界方法分片。"""

from __future__ import annotations

from dataclasses import replace
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from typeflow.domain import TypeEnv

__all__: list[str] = [
    "TypeEnvPart02",
]

from typeflow.domain import AbstractValue, BindingFact
from typeflow.domain_operations import static_child_values


class TypeEnvPart02:
    """保留原值对象方法契约的内部实现。"""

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
