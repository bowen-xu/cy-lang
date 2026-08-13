"""Abstract domains for flow-sensitive type inference."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field, replace
from enum import Enum
from typing import Any

from typeflow.diagnostics import Origin
from typeflow.types import (
    TypeKey,
    TypeKind,
    parse_type,
    storage_type_from_members,
    type_members_from_storage_type,
)

UNKNOWN_CONST = object()

DELETED_CONST = object()

class TypeCertainty(str, Enum):
    EXACT = "exact"
    UNION_EXACT = "union_exact"
    CONSERVATIVE = "conservative"
    UNKNOWN = "unknown"

from ._type_set_part_01 import _TypeSetPart01


@dataclass(frozen=True)
class TypeSet(_TypeSetPart01):

    """Finite set of possible runtime types plus bottom/top sentinels."""

    members: frozenset[TypeKey] = field(default_factory=frozenset)

    is_top: bool = False

    is_bottom: bool = False

    top_bound: TypeKey | None = None

from ._variant_fact_part_01 import _VariantFactPart01


@dataclass(frozen=True)
class VariantFact(_VariantFactPart01):

    """Runtime-tag knowledge for a variant-like abstract value."""

    storage_members: tuple[TypeKey, ...]

    possible_indices: frozenset[int]

    exact: bool = True

@dataclass(frozen=True)
class LazyIteratorEffect:
    """Effect metadata that runs when a lazy iterator is consumed."""

    kind: str
    callback: Any
    args: tuple[Any, ...] = ()
    arg_exprs: tuple[Any, ...] = ()
    arg_groups: tuple[tuple[Any, ...], ...] = ()
    arg_group_batches: tuple[tuple[tuple[Any, ...], ...], ...] = ()
    pending_arg_groups: tuple[tuple[Any, ...], ...] = ()
    stop_arg_groups: tuple[tuple[Any, ...], ...] = ()
    source_values: tuple[Any, ...] = ()
    source_exprs: tuple[Any, ...] = ()

from ._abstract_value_part_01 import _AbstractValuePart01


@dataclass(frozen=True)
class AbstractValue(_AbstractValuePart01):

    """Abstract runtime value tracked by the typeflow engine."""

    type_set: TypeSet

    storage_type: str | None = None

    current_type: TypeKey | None = None

    object_ids: frozenset[str] = field(default_factory=frozenset)

    contained_object_ids: frozenset[str] = field(default_factory=frozenset)

    ref_targets: frozenset[str] = field(default_factory=frozenset)

    borrow_targets: frozenset[str] = field(default_factory=frozenset)

    lvalue_targets: frozenset[tuple[Any, ...]] = field(default_factory=frozenset)

    local_ref_targets: frozenset[str] = field(default_factory=frozenset)

    param_ref_targets: frozenset[str] = field(default_factory=frozenset)

    callable_ids: frozenset[str] = field(default_factory=frozenset)

    lazy_iterator_effects: tuple[LazyIteratorEffect, ...] = ()

    const_value: Any = UNKNOWN_CONST

    variant: VariantFact | None = None

    certainty: TypeCertainty = TypeCertainty.EXACT

    origins: tuple[Origin, ...] = ()

from ._binding_fact_part_01 import _BindingFactPart01


@dataclass(frozen=True)
class BindingFact(_BindingFactPart01):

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
    object_id: str
    owners: frozenset[str] = field(default_factory=frozenset)
    escaped: bool = False

    @property
    def unique(self) -> bool:
        return len(self.owners) == 1 and not self.escaped

from ._type_env_part_01 import _TypeEnvPart01
from ._type_env_part_02 import _TypeEnvPart02
from ._type_env_part_03 import _TypeEnvPart03
from ._type_env_part_04 import _TypeEnvPart04


@dataclass(frozen=True)
class TypeEnv(_TypeEnvPart01, _TypeEnvPart02, _TypeEnvPart03, _TypeEnvPart04):

    bindings: dict[str, BindingFact] = field(default_factory=dict)

    field_facts: dict[tuple[str, str], AbstractValue] = field(default_factory=dict)

    maybe_field_facts: dict[tuple[str, str], AbstractValue] = field(default_factory=dict)

    param_index_write_facts: dict[tuple[str, object], AbstractValue] = field(default_factory=dict)

    maybe_param_index_write_facts: dict[tuple[str, object], AbstractValue] = field(default_factory=dict)

    param_field_index_write_facts: dict[tuple[str, tuple[str, ...], object], AbstractValue] = field(default_factory=dict)

    maybe_param_field_index_write_facts: dict[tuple[str, tuple[str, ...], object], AbstractValue] = field(
        default_factory=dict
    )

    param_index_field_write_facts: dict[tuple[str, object, tuple[str, ...]], AbstractValue] = field(default_factory=dict)

    maybe_param_index_field_write_facts: dict[tuple[str, object, tuple[str, ...]], AbstractValue] = field(
        default_factory=dict
    )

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

from ._domain_helpers import (
    _join_allocation_generations,
    _join_lazy_iterator_effects,
    _join_origins,
    _join_possible_field_facts,
    _join_possible_field_index_field_write_facts,
    _join_possible_field_index_write_facts,
    _join_possible_index_field_write_facts,
    _join_possible_index_write_facts,
    _join_storage_type,
    _join_top_bounds,
    _normalize_storage_type,
    _origin_tuple,
    _static_child_values,
    _static_dict_child_values,
    _top_bound_from_joined_values,
    _top_bound_from_storage_type,
    _type_set_may_be_iterator,
    _variant_fact_for_storage,
    literal_type,
    type_members_from_storage,
)

__all__: list[str] = [
    "TypeCertainty",
    "TypeSet",
    "VariantFact",
    "LazyIteratorEffect",
    "AbstractValue",
    "BindingFact",
    "OwnershipFact",
    "TypeEnv",
    "literal_type",
    "type_members_from_storage",
]
