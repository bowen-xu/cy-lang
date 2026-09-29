"""Abstract domains for flow-sensitive type inference."""

from __future__ import annotations

from dataclasses import dataclass, field

from typeflow.abstract_value import AbstractValue
from typeflow.binding_fact import BindingFact
from typeflow.type_set import TypeSet
from typeflow.value_domain import (
    DELETED_CONST,
    UNKNOWN_CONST,
    LazyIteratorEffect,
    TypeCertainty,
)
from typeflow.variant_fact import VariantFact


@dataclass(frozen=True)
class OwnershipFact:
    """表示 TypeFlow 的 OwnershipFact 领域对象或协作职责。"""

    object_id: str
    owners: frozenset[str] = field(default_factory=frozenset)
    escaped: bool = False

    @property
    def unique(self) -> bool:
        """提供 TypeFlow 的 unique 操作。"""
        return len(self.owners) == 1 and not self.escaped


from .type_env_part_01 import TypeEnvPart01
from .type_env_part_02 import TypeEnvPart02
from .type_env_part_03 import TypeEnvPart03
from .type_env_part_04 import TypeEnvPart04


@dataclass(frozen=True)
class TypeEnv(TypeEnvPart01, TypeEnvPart02, TypeEnvPart03, TypeEnvPart04):
    """表示 TypeFlow 的 TypeEnv 领域对象或协作职责。"""

    bindings: dict[str, BindingFact] = field(default_factory=dict)

    field_facts: dict[tuple[str, str], AbstractValue] = field(default_factory=dict)

    maybe_field_facts: dict[tuple[str, str], AbstractValue] = field(default_factory=dict)

    param_index_write_facts: dict[tuple[str, object], AbstractValue] = field(default_factory=dict)

    maybe_param_index_write_facts: dict[tuple[str, object], AbstractValue] = field(
        default_factory=dict
    )

    param_field_index_write_facts: dict[tuple[str, tuple[str, ...], object], AbstractValue] = field(
        default_factory=dict
    )

    maybe_param_field_index_write_facts: dict[
        tuple[str, tuple[str, ...], object], AbstractValue
    ] = field(default_factory=dict)

    param_index_field_write_facts: dict[tuple[str, object, tuple[str, ...]], AbstractValue] = field(
        default_factory=dict
    )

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


from .domain_operations import (
    literal_type,
    type_members_from_storage,
)

__all__: list[str] = [
    "DELETED_CONST",
    "UNKNOWN_CONST",
    "AbstractValue",
    "BindingFact",
    "LazyIteratorEffect",
    "OwnershipFact",
    "TypeCertainty",
    "TypeEnv",
    "TypeSet",
    "VariantFact",
    "literal_type",
    "type_members_from_storage",
]
