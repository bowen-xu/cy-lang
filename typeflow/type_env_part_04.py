"""TypeEnv 的第 4 个有界方法分片。"""

from __future__ import annotations

from typing import TYPE_CHECKING

import typeflow.domain as _domain

if TYPE_CHECKING:
    from typeflow.domain import TypeEnv

__all__: list[str] = [
    "TypeEnvPart04",
]

from typeflow.domain_operations import join_allocation_generations


class TypeEnvPart04:
    """保留原值对象方法契约的内部实现。"""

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
