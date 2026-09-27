"""Abstract domains for flow-sensitive type inference."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum

from typeflow.diagnostics import Origin
from typeflow.types import TypeKey

UNKNOWN_CONST = object()

DELETED_CONST = object()


class TypeCertainty(str, Enum):
    """表示 TypeFlow 的 TypeCertainty 领域对象或协作职责。"""

    EXACT = "exact"
    UNION_EXACT = "union_exact"
    CONSERVATIVE = "conservative"
    UNKNOWN = "unknown"


from .type_set_part_01 import TypeSetPart01


@dataclass(frozen=True)
class TypeSet(TypeSetPart01):
    """Finite set of possible runtime types plus bottom/top sentinels."""

    members: frozenset[TypeKey] = field(default_factory=frozenset)

    is_top: bool = False

    is_bottom: bool = False

    top_bound: TypeKey | None = None


from .variant_fact_part_01 import VariantFactPart01


@dataclass(frozen=True)
class VariantFact(VariantFactPart01):
    """Runtime-tag knowledge for a variant-like abstract value."""

    storage_members: tuple[TypeKey, ...]

    possible_indices: frozenset[int]

    exact: bool = True


@dataclass(frozen=True)
class LazyIteratorEffect:
    """Effect metadata that runs when a lazy iterator is consumed."""

    kind: str
    callback: object
    args: tuple[object, ...] = ()
    arg_exprs: tuple[object, ...] = ()
    arg_groups: tuple[tuple[object, ...], ...] = ()
    arg_group_batches: tuple[tuple[tuple[object, ...], ...], ...] = ()
    pending_arg_groups: tuple[tuple[object, ...], ...] = ()
    stop_arg_groups: tuple[tuple[object, ...], ...] = ()
    source_values: tuple[object, ...] = ()
    source_exprs: tuple[object, ...] = ()


from .abstract_value_part_01 import AbstractValuePart01


@dataclass(frozen=True)
class AbstractValue(AbstractValuePart01):
    """Abstract runtime value tracked by the typeflow engine."""

    type_set: TypeSet

    storage_type: str | None = None

    current_type: TypeKey | None = None

    object_ids: frozenset[str] = field(default_factory=frozenset)

    contained_object_ids: frozenset[str] = field(default_factory=frozenset)

    ref_targets: frozenset[str] = field(default_factory=frozenset)

    borrow_targets: frozenset[str] = field(default_factory=frozenset)

    lvalue_targets: frozenset[tuple[object, ...]] = field(default_factory=frozenset)

    local_ref_targets: frozenset[str] = field(default_factory=frozenset)

    param_ref_targets: frozenset[str] = field(default_factory=frozenset)

    callable_ids: frozenset[str] = field(default_factory=frozenset)

    lazy_iterator_effects: tuple[LazyIteratorEffect, ...] = ()

    const_value: object = UNKNOWN_CONST

    variant: VariantFact | None = None

    certainty: TypeCertainty = TypeCertainty.EXACT

    origins: tuple[Origin, ...] = ()


from .binding_fact_part_01 import BindingFactPart01


@dataclass(frozen=True)
class BindingFact(BindingFactPart01):
    """表示 TypeFlow 的 BindingFact 领域对象或协作职责。"""

    name: str

    declared_type: str | None

    storage_type: str | None

    value: AbstractValue

    scope: str = "local"

    initialized: bool = True

    escaped: bool = False

    value_escaped: bool = False

    escaped_local_ref_targets: frozenset[str] = field(default_factory=frozenset)

    deleted: bool = False

    moved: bool = False

    version: int = 0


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


from .domain_operations import (
    literal_type,
    type_members_from_storage,
)

__all__: list[str] = [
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
