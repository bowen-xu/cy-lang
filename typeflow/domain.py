"""Abstract domains for flow-sensitive type inference."""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from enum import Enum
from typing import Any, Iterable

from typeflow.diagnostics import Origin
from typeflow.types import TypeKey, TypeKind, parse_type, storage_type_from_members, type_members_from_storage_type


UNKNOWN_CONST = object()
DELETED_CONST = object()


class TypeCertainty(str, Enum):
    EXACT = "exact"
    UNION_EXACT = "union_exact"
    CONSERVATIVE = "conservative"
    UNKNOWN = "unknown"


@dataclass(frozen=True)
class TypeSet:
    """Finite set of possible runtime types plus bottom/top sentinels."""

    members: frozenset[TypeKey] = field(default_factory=frozenset)
    is_top: bool = False
    is_bottom: bool = False
    top_bound: TypeKey | None = None

    def __post_init__(self) -> None:
        if self.is_top and self.is_bottom:
            raise ValueError("TypeSet cannot be both top and bottom")
        if (self.is_top or self.is_bottom) and self.members:
            raise ValueError("top/bottom TypeSet cannot have concrete members")
        if not self.is_top and self.top_bound is not None:
            raise ValueError("only top TypeSet can carry a bound")
        if not self.is_top and not self.is_bottom and not self.members:
            object.__setattr__(self, "is_bottom", True)

    @classmethod
    def bottom(cls) -> "TypeSet":
        return cls(is_bottom=True)

    @classmethod
    def top(cls, bound: TypeKey | str | None = None) -> "TypeSet":
        return cls(is_top=True, top_bound=parse_type(bound) if bound is not None else None)

    @classmethod
    def of(cls, *members: TypeKey | str) -> "TypeSet":
        return cls(frozenset(parse_type(member) for member in members))

    @classmethod
    def from_iterable(cls, members: Iterable[TypeKey | str]) -> "TypeSet":
        return cls(frozenset(parse_type(member) for member in members))

    @property
    def is_singleton(self) -> bool:
        return not self.is_top and not self.is_bottom and len(self.members) == 1

    @property
    def singleton(self) -> TypeKey | None:
        if not self.is_singleton:
            return None
        return next(iter(self.members))

    def join(self, other: "TypeSet", *, max_members: int | None = None) -> "TypeSet":
        if self.is_top and other.is_top:
            return TypeSet.top(_join_top_bounds(self.top_bound, other.top_bound))
        if self.is_top:
            return self
        if other.is_top:
            return other
        if self.is_bottom:
            return other
        if other.is_bottom:
            return self
        members = self.members | other.members
        if max_members is not None and len(members) > max_members:
            return TypeSet.top()
        return TypeSet(members)

    def meet(self, other: "TypeSet") -> "TypeSet":
        if self.is_bottom or other.is_bottom:
            return TypeSet.bottom()
        if self.is_top and other.is_top:
            if self.top_bound == other.top_bound:
                return self
            if self.top_bound is None:
                return other
            if other.top_bound is None:
                return self
            return TypeSet.top()
        if self.is_top:
            return other
        if other.is_top:
            return self
        return TypeSet(self.members & other.members)

    def subtract(self, other: "TypeSet") -> "TypeSet":
        if self.is_bottom or other.is_top:
            return TypeSet.bottom()
        if self.is_top:
            return self
        if other.is_bottom:
            return self
        return TypeSet(self.members - other.members)

    def is_subset_of(self, other: "TypeSet") -> bool:
        if self.is_bottom:
            return True
        if other.is_top:
            return other.top_bound is None or (self.is_top and self.top_bound == other.top_bound)
        if self.is_top:
            return other.is_top
        if other.is_bottom:
            return False
        return self.members <= other.members

    def to_storage_type(self) -> str:
        if self.is_top:
            return "unknown"
        if self.is_bottom:
            return "never"
        return str(storage_type_from_members(self.members))

    def member_names(self) -> frozenset[str]:
        return frozenset(str(member) for member in self.members)


@dataclass(frozen=True)
class VariantFact:
    """Runtime-tag knowledge for a variant-like abstract value."""

    storage_members: tuple[TypeKey, ...]
    possible_indices: frozenset[int]
    exact: bool = True

    @classmethod
    def from_types(
        cls,
        members: Iterable[TypeKey | str],
        possible: Iterable[TypeKey | str] | None = None,
    ) -> "VariantFact":
        storage_members = tuple(parse_type(member) for member in members)
        possible_keys = tuple(parse_type(member) for member in (possible or storage_members))
        possible_indices = frozenset(
            index
            for index, member in enumerate(storage_members)
            if member in possible_keys
        )
        return cls(storage_members, possible_indices)

    @property
    def tag_state(self) -> str:
        if len(self.possible_indices) == 1:
            return "known"
        if self.possible_indices:
            return "one_of"
        return "unreachable"

    @property
    def known_type(self) -> TypeKey | None:
        if len(self.possible_indices) != 1:
            return None
        index = next(iter(self.possible_indices))
        return self.storage_members[index]

    def join(self, other: "VariantFact") -> "VariantFact | None":
        if self.storage_members != other.storage_members:
            return None
        return VariantFact(
            storage_members=self.storage_members,
            possible_indices=self.possible_indices | other.possible_indices,
            exact=self.exact and other.exact,
        )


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


@dataclass(frozen=True)
class AbstractValue:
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

    @classmethod
    def bottom(cls) -> "AbstractValue":
        return cls(TypeSet.bottom(), certainty=TypeCertainty.UNKNOWN)

    @classmethod
    def unknown(cls, *, origin: str | Origin | None = None, bound: TypeKey | str | None = None) -> "AbstractValue":
        return cls(
            TypeSet.top(bound),
            storage_type="unknown",
            current_type=None,
            certainty=TypeCertainty.UNKNOWN,
            origins=_origin_tuple(origin),
        )

    @classmethod
    def of_type(
        cls,
        typ: TypeKey | str,
        *,
        object_ids: Iterable[str] = (),
        contained_object_ids: Iterable[str] = (),
        ref_targets: Iterable[str] = (),
        borrow_targets: Iterable[str] = (),
        lvalue_targets: Iterable[tuple[Any, ...]] = (),
        local_ref_targets: Iterable[str] = (),
        param_ref_targets: Iterable[str] = (),
        callable_ids: Iterable[str] = (),
        lazy_iterator_effects: Iterable[LazyIteratorEffect] = (),
        const_value: Any = UNKNOWN_CONST,
        origin: str | Origin | None = None,
    ) -> "AbstractValue":
        type_key = parse_type(typ)
        return cls(
            TypeSet.of(type_key),
            storage_type=str(type_key),
            current_type=type_key,
            object_ids=frozenset(object_ids),
            contained_object_ids=frozenset(contained_object_ids),
            ref_targets=frozenset(ref_targets),
            borrow_targets=frozenset(borrow_targets),
            lvalue_targets=frozenset(lvalue_targets),
            local_ref_targets=frozenset(local_ref_targets),
            param_ref_targets=frozenset(param_ref_targets),
            callable_ids=frozenset(callable_ids),
            lazy_iterator_effects=tuple(lazy_iterator_effects),
            const_value=const_value,
            certainty=TypeCertainty.EXACT,
            origins=_origin_tuple(origin),
        )

    @classmethod
    def from_type_set(
        cls,
        type_set: TypeSet,
        *,
        storage_type: str | None = None,
        object_ids: Iterable[str] = (),
        contained_object_ids: Iterable[str] = (),
        ref_targets: Iterable[str] = (),
        borrow_targets: Iterable[str] = (),
        lvalue_targets: Iterable[tuple[Any, ...]] = (),
        local_ref_targets: Iterable[str] = (),
        param_ref_targets: Iterable[str] = (),
        callable_ids: Iterable[str] = (),
        lazy_iterator_effects: Iterable[LazyIteratorEffect] = (),
        origin: str | Origin | None = None,
    ) -> "AbstractValue":
        storage_type = _normalize_storage_type(storage_type) if storage_type else type_set.to_storage_type()
        current_type = type_set.singleton
        variant = _variant_fact_for_storage(storage_type, type_set)
        certainty = TypeCertainty.EXACT if type_set.is_singleton else TypeCertainty.UNION_EXACT
        if type_set.is_top:
            certainty = TypeCertainty.UNKNOWN
        return cls(
            type_set=type_set,
            storage_type=storage_type,
            current_type=current_type,
            object_ids=frozenset(object_ids),
            contained_object_ids=frozenset(contained_object_ids),
            ref_targets=frozenset(ref_targets),
            borrow_targets=frozenset(borrow_targets),
            lvalue_targets=frozenset(lvalue_targets),
            local_ref_targets=frozenset(local_ref_targets),
            param_ref_targets=frozenset(param_ref_targets),
            callable_ids=frozenset(callable_ids),
            lazy_iterator_effects=tuple(lazy_iterator_effects),
            variant=variant,
            certainty=certainty,
            origins=_origin_tuple(origin),
        )

    def join(self, other: "AbstractValue", *, max_members: int | None = None) -> "AbstractValue":
        if self.type_set.is_bottom:
            return other
        if other.type_set.is_bottom:
            return self
        joined_set = self.type_set.join(other.type_set, max_members=max_members)
        if joined_set.is_top and joined_set.top_bound is None:
            bound = _top_bound_from_joined_values(self, other)
            if bound is not None:
                joined_set = TypeSet.top(bound)
        if joined_set.is_top:
            storage_type = _join_storage_type(self.storage_type, other.storage_type, joined_set)
            return AbstractValue(
                type_set=joined_set,
                storage_type=storage_type or "unknown",
                object_ids=self.object_ids | other.object_ids,
                contained_object_ids=self.contained_object_ids | other.contained_object_ids,
                ref_targets=self.ref_targets | other.ref_targets,
                borrow_targets=self.borrow_targets | other.borrow_targets,
                lvalue_targets=self.lvalue_targets | other.lvalue_targets,
                local_ref_targets=self.local_ref_targets | other.local_ref_targets,
                param_ref_targets=self.param_ref_targets | other.param_ref_targets,
                callable_ids=self.callable_ids | other.callable_ids,
                lazy_iterator_effects=_join_lazy_iterator_effects(
                    self.lazy_iterator_effects,
                    other.lazy_iterator_effects,
                ),
                certainty=TypeCertainty.UNKNOWN,
                origins=tuple(dict.fromkeys((*self.origins, *other.origins, *_origin_tuple(_join_origins(self, other))))),
            )
        storage_type = _join_storage_type(self.storage_type, other.storage_type, joined_set)
        variant = None
        if self.variant and other.variant:
            variant = self.variant.join(other.variant)
        if variant is None:
            variant = _variant_fact_for_storage(storage_type, joined_set)
        const_value = self.const_value if self.const_value == other.const_value else UNKNOWN_CONST
        certainty = TypeCertainty.EXACT if joined_set.is_singleton else TypeCertainty.UNION_EXACT
        return AbstractValue(
            type_set=joined_set,
            storage_type=storage_type,
            current_type=joined_set.singleton,
            object_ids=self.object_ids | other.object_ids,
            contained_object_ids=self.contained_object_ids | other.contained_object_ids,
            ref_targets=self.ref_targets | other.ref_targets,
            borrow_targets=self.borrow_targets | other.borrow_targets,
            lvalue_targets=self.lvalue_targets | other.lvalue_targets,
            local_ref_targets=self.local_ref_targets | other.local_ref_targets,
            param_ref_targets=self.param_ref_targets | other.param_ref_targets,
            callable_ids=self.callable_ids | other.callable_ids,
            lazy_iterator_effects=_join_lazy_iterator_effects(
                self.lazy_iterator_effects,
                other.lazy_iterator_effects,
            ),
            const_value=const_value,
            variant=variant,
            certainty=certainty,
            origins=tuple(dict.fromkeys((*self.origins, *other.origins))),
        )

    def with_type_set(self, type_set: TypeSet, *, origin: str | Origin | None = None) -> "AbstractValue":
        if type_set.is_bottom:
            return AbstractValue.bottom()
        storage_type = self.storage_type
        variant = _variant_fact_for_storage(storage_type, type_set)
        certainty = TypeCertainty.UNKNOWN if type_set.is_top else (TypeCertainty.EXACT if type_set.is_singleton else TypeCertainty.UNION_EXACT)
        return AbstractValue(
            type_set=type_set,
            storage_type=storage_type,
            current_type=type_set.singleton,
            object_ids=self.object_ids,
            contained_object_ids=self.contained_object_ids,
            ref_targets=self.ref_targets,
            borrow_targets=self.borrow_targets,
            lvalue_targets=self.lvalue_targets,
            local_ref_targets=self.local_ref_targets,
            param_ref_targets=self.param_ref_targets,
            callable_ids=self.callable_ids,
            lazy_iterator_effects=self.lazy_iterator_effects if _type_set_may_be_iterator(type_set) else (),
            const_value=self.const_value if type_set == self.type_set else UNKNOWN_CONST,
            variant=variant,
            certainty=certainty,
            origins=tuple(dict.fromkeys((*self.origins, *_origin_tuple(origin)))),
        )


@dataclass(frozen=True)
class BindingFact:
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

    def join(self, other: "BindingFact", *, max_members: int | None = None) -> "BindingFact":
        if self.name != other.name:
            raise ValueError("cannot join different bindings")
        value = self.value.join(other.value, max_members=max_members)
        declared_type = self.declared_type or other.declared_type
        if self.declared_type and other.declared_type and self.declared_type != other.declared_type:
            declared_type = None
            value = AbstractValue.unknown(origin=f"conflicting declarations for {self.name}")
        storage_type = declared_type or _join_storage_type(self.storage_type, other.storage_type, value.type_set)
        if value.type_set.is_top and value.type_set.top_bound is None:
            bound = _top_bound_from_storage_type(storage_type)
            if bound is not None:
                value = replace(
                    value,
                    type_set=TypeSet.top(bound),
                    current_type=None,
                    variant=None,
                    certainty=TypeCertainty.UNKNOWN,
                )
        if storage_type and storage_type != value.storage_type:
            value = AbstractValue.from_type_set(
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
            )
        return BindingFact(
            name=self.name,
            declared_type=declared_type,
            storage_type=storage_type,
            value=value,
            scope=self.scope if self.scope == other.scope else "local",
            initialized=self.initialized and other.initialized,
            escaped=self.escaped or other.escaped,
            value_escaped=self.value_escaped or other.value_escaped,
            escaped_local_ref_targets=self.escaped_local_ref_targets | other.escaped_local_ref_targets,
            deleted=self.deleted and other.deleted,
            moved=self.moved and other.moved,
            version=max(self.version, other.version),
        )


@dataclass(frozen=True)
class OwnershipFact:
    object_id: str
    owners: frozenset[str] = field(default_factory=frozenset)
    escaped: bool = False

    @property
    def unique(self) -> bool:
        return len(self.owners) == 1 and not self.escaped


@dataclass(frozen=True)
class TypeEnv:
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

    @classmethod
    def unreachable(cls) -> "TypeEnv":
        return cls(reachable=False)

    def lookup(self, name: str) -> BindingFact | None:
        return self.bindings.get(name)

    def lookup_field(self, object_name: str, field_name: str) -> AbstractValue | None:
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

    def ownership_facts(self, value: AbstractValue | None = None) -> tuple[OwnershipFact, ...]:
        object_ids = value.object_ids if value is not None else frozenset(
            object_id
            for binding in self.bindings.values()
            if not binding.deleted and not binding.moved
            for object_id in binding.value.object_ids
        )
        facts: list[OwnershipFact] = []
        for object_id in sorted(object_ids):
            owners = frozenset(
                name
                for name, binding in self.bindings.items()
                if not binding.deleted and not binding.moved and object_id in binding.value.object_ids
            )
            escaped = any(
                binding.escaped
                for binding in self.bindings.values()
                if not binding.deleted and not binding.moved and object_id in binding.value.object_ids
            )
            facts.append(OwnershipFact(object_id=object_id, owners=owners, escaped=escaped))
        return tuple(facts)

    def ownership_for(self, name: str) -> tuple[OwnershipFact, ...]:
        binding = self.lookup(name)
        if binding is None or binding.deleted or binding.moved:
            return ()
        return self.ownership_facts(binding.value)

    def unique_owned_object_ids(self, name: str) -> frozenset[str]:
        return frozenset(fact.object_id for fact in self.ownership_for(name) if fact.unique)

    def live_ref_borrowers_for(self, name: str) -> frozenset[str]:
        return frozenset(
            borrower
            for borrower, binding in self.bindings.items()
            if (
                borrower != name
                and not binding.deleted
                and not binding.moved
                and (name in binding.value.ref_targets or name in binding.value.borrow_targets)
            )
        )

    def with_binding(self, binding: BindingFact) -> "TypeEnv":
        if not self.reachable:
            return self
        bindings = dict(self.bindings)
        bindings[binding.name] = binding
        return replace(self, bindings=bindings)

    def declare_global(self, name: str) -> "TypeEnv":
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

    def declare_nonlocal(self, name: str) -> "TypeEnv":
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

    def with_field(self, object_name: str, field_name: str, value: AbstractValue) -> "TypeEnv":
        if not self.reachable:
            return self
        binding = self.lookup(object_name)
        object_ids = binding.value.object_ids if binding is not None else frozenset()
        keys = tuple((object_id, field_name) for object_id in object_ids) or ((object_name, field_name),)
        field_facts = dict(self.field_facts)
        maybe_field_facts = dict(self.maybe_field_facts)
        for key in keys:
            field_facts[key] = value
            maybe_field_facts[key] = value
        return replace(self, field_facts=field_facts, maybe_field_facts=maybe_field_facts)

    def with_value_field(self, object_value: AbstractValue, field_name: str, value: AbstractValue) -> "TypeEnv":
        if not self.reachable or not object_value.object_ids:
            return self
        field_facts = dict(self.field_facts)
        maybe_field_facts = dict(self.maybe_field_facts)
        for object_id in object_value.object_ids:
            field_facts[(object_id, field_name)] = value
            maybe_field_facts[(object_id, field_name)] = value
        return replace(self, field_facts=field_facts, maybe_field_facts=maybe_field_facts)

    def with_maybe_value_field(self, object_value: AbstractValue, field_name: str, value: AbstractValue) -> "TypeEnv":
        if not self.reachable or not object_value.object_ids:
            return self
        maybe_field_facts = dict(self.maybe_field_facts)
        for object_id in object_value.object_ids:
            key = (object_id, field_name)
            existing = maybe_field_facts.get(key)
            maybe_field_facts[key] = value if existing is None else existing.join(value)
        return replace(self, maybe_field_facts=maybe_field_facts)

    def possible_field_facts(self) -> dict[tuple[str, str], AbstractValue]:
        facts = dict(self.field_facts)
        for key, value in self.maybe_field_facts.items():
            existing = facts.get(key)
            facts[key] = value if existing is None else existing.join(value)
        return facts

    def with_param_index_write(self, name: str, index_value: object, value: AbstractValue) -> "TypeEnv":
        if not self.reachable:
            return self
        key = (name, index_value)
        facts = dict(self.param_index_write_facts)
        maybe_facts = dict(self.maybe_param_index_write_facts)
        existing = facts.get(key)
        facts[key] = value if existing is None else existing.join(value)
        maybe_existing = maybe_facts.get(key)
        maybe_facts[key] = value if maybe_existing is None else maybe_existing.join(value)
        return replace(self, param_index_write_facts=facts, maybe_param_index_write_facts=maybe_facts)

    def possible_param_index_write_facts(self) -> dict[tuple[str, object], AbstractValue]:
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
    ) -> "TypeEnv":
        if not self.reachable:
            return self
        key = (name, field_path, index_value)
        facts = dict(self.param_field_index_write_facts)
        maybe_facts = dict(self.maybe_param_field_index_write_facts)
        existing = facts.get(key)
        facts[key] = value if existing is None else existing.join(value)
        maybe_existing = maybe_facts.get(key)
        maybe_facts[key] = value if maybe_existing is None else maybe_existing.join(value)
        return replace(self, param_field_index_write_facts=facts, maybe_param_field_index_write_facts=maybe_facts)

    def possible_param_field_index_write_facts(self) -> dict[tuple[str, tuple[str, ...], object], AbstractValue]:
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
    ) -> "TypeEnv":
        if not self.reachable:
            return self
        key = (name, index_value, field_path)
        facts = dict(self.param_index_field_write_facts)
        maybe_facts = dict(self.maybe_param_index_field_write_facts)
        existing = facts.get(key)
        facts[key] = value if existing is None else existing.join(value)
        maybe_existing = maybe_facts.get(key)
        maybe_facts[key] = value if maybe_existing is None else maybe_existing.join(value)
        return replace(self, param_index_field_write_facts=facts, maybe_param_index_field_write_facts=maybe_facts)

    def possible_param_index_field_write_facts(self) -> dict[tuple[str, object, tuple[str, ...]], AbstractValue]:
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
    ) -> "TypeEnv":
        if not self.reachable:
            return self
        key = (name, container_path, index_value, field_path)
        facts = dict(self.param_field_index_field_write_facts)
        maybe_facts = dict(self.maybe_param_field_index_field_write_facts)
        existing = facts.get(key)
        facts[key] = value if existing is None else existing.join(value)
        maybe_existing = maybe_facts.get(key)
        maybe_facts[key] = value if maybe_existing is None else maybe_existing.join(value)
        return replace(
            self,
            param_field_index_field_write_facts=facts,
            maybe_param_field_index_field_write_facts=maybe_facts,
        )

    def possible_param_field_index_field_write_facts(
        self,
    ) -> dict[tuple[str, tuple[str, ...], object, tuple[str, ...]], AbstractValue]:
        facts = dict(self.param_field_index_field_write_facts)
        for key, value in self.maybe_param_field_index_field_write_facts.items():
            existing = facts.get(key)
            facts[key] = value if existing is None else existing.join(value)
        return facts

    def without_bindings(self, names: Iterable[str]) -> "TypeEnv":
        if not self.reachable:
            return self
        bindings = dict(self.bindings)
        for name in names:
            bindings.pop(name, None)
        return replace(self, bindings=bindings)

    def escape_value(self, value: AbstractValue) -> "TypeEnv":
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
        return replace(self, bindings=bindings, field_facts=field_facts, maybe_field_facts=maybe_field_facts)

    def value_local_ref_targets(self, value: AbstractValue) -> frozenset[str]:
        return self._value_local_ref_targets(value, visited_objects=frozenset(), visited_values=frozenset())

    def value_contained_object_ids(self, value: AbstractValue) -> frozenset[str]:
        return self._value_contained_object_ids(value, visited_objects=frozenset(), visited_values=frozenset())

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
            for (field_object_id, _), field_value in self.possible_field_facts().items():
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
            for (field_object_id, _), field_value in self.possible_field_facts().items():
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

    def static_child_values(self, value: AbstractValue) -> tuple[tuple[str, AbstractValue], ...]:
        return tuple(_static_child_values(value))

    def mark_value_escaped(self, name: str) -> "TypeEnv":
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
            escaped_local_ref_targets=binding.escaped_local_ref_targets | escaped_local_ref_targets,
            deleted=binding.deleted,
            moved=binding.moved,
            version=binding.version,
        )
        return replace(self, bindings=bindings)

    def invalidate_value_fields(self, value: AbstractValue, *, preserve_possible: bool = False) -> "TypeEnv":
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
                maybe_field_facts[key] = fact if existing is None else existing.join(fact)
        return replace(self, field_facts=field_facts, maybe_field_facts=maybe_field_facts)

    def assign(
        self,
        name: str,
        value: AbstractValue,
        *,
        declared_type: str | None = None,
        storage_type: str | None = None,
        initialized: bool = True,
        scope: str | None = None,
    ) -> "TypeEnv":
        if not self.reachable:
            return self
        existing = self.bindings.get(name)
        binding_scope = scope or ("captured" if name in self.nonlocal_declarations else (existing.scope if existing else "local"))
        inherited = existing if existing is not None and existing.scope == binding_scope else None
        declared_type = _normalize_storage_type(declared_type) if declared_type else (inherited.declared_type if inherited else None)
        storage_type = _normalize_storage_type(storage_type) if storage_type else (
            declared_type or (inherited.storage_type if inherited and inherited.storage_type else value.type_set.to_storage_type())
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
            escaped_local_ref_targets=inherited.escaped_local_ref_targets if inherited else frozenset(),
            deleted=False,
            moved=False,
            version=inherited.version if inherited else 0,
        )
        bindings = dict(self.bindings)
        bindings[name] = binding
        return replace(self, bindings=bindings)

    def mark_deleted(self, name: str) -> "TypeEnv":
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
            maybe_deleted_object_ids=self.maybe_deleted_object_ids | binding.value.object_ids,
        )

    def mark_moved(self, name: str) -> "TypeEnv":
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

    def mark_object_ids_deleted(self, object_ids: Iterable[str]) -> "TypeEnv":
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

    def mark_object_ids_maybe_deleted(self, object_ids: Iterable[str]) -> "TypeEnv":
        if not self.reachable:
            return self
        deleted_ids = frozenset(object_ids)
        if not deleted_ids:
            return self
        return replace(self, maybe_deleted_object_ids=self.maybe_deleted_object_ids | deleted_ids)

    def mark_param_child_path_deleted(self, path: tuple[object, ...]) -> "TypeEnv":
        if not self.reachable:
            return self
        return replace(
            self,
            deleted_param_child_paths=self.deleted_param_child_paths | {path},
            maybe_deleted_param_child_paths=self.maybe_deleted_param_child_paths | {path},
        )

    def allocation_generation(self, site_key: object) -> int:
        return self.allocation_generations.get(site_key, 0)

    def with_allocation_generation(self, site_key: object, generation: int) -> "TypeEnv":
        if not self.reachable:
            return self
        if generation <= self.allocation_generation(site_key):
            return self
        generations = dict(self.allocation_generations)
        generations[site_key] = generation
        return replace(self, allocation_generations=generations)

    def join(self, other: "TypeEnv", *, max_members: int | None = None) -> "TypeEnv":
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
        maybe_field_facts = _join_possible_field_facts(
            self.possible_field_facts(),
            other.possible_field_facts(),
            max_members=max_members,
        )
        param_index_write_keys = set(self.param_index_write_facts) | set(other.param_index_write_facts)
        param_index_write_facts: dict[tuple[str, object], AbstractValue] = {}
        for key in param_index_write_keys:
            left = self.param_index_write_facts.get(key)
            right = other.param_index_write_facts.get(key)
            if left is not None and right is not None:
                param_index_write_facts[key] = left.join(right, max_members=max_members)
        maybe_param_index_write_facts = _join_possible_index_write_facts(
            self.possible_param_index_write_facts(),
            other.possible_param_index_write_facts(),
            max_members=max_members,
        )
        param_field_index_write_keys = set(self.param_field_index_write_facts) | set(
            other.param_field_index_write_facts
        )
        param_field_index_write_facts: dict[tuple[str, tuple[str, ...], object], AbstractValue] = {}
        for key in param_field_index_write_keys:
            left = self.param_field_index_write_facts.get(key)
            right = other.param_field_index_write_facts.get(key)
            if left is not None and right is not None:
                param_field_index_write_facts[key] = left.join(right, max_members=max_members)
        maybe_param_field_index_write_facts = _join_possible_field_index_write_facts(
            self.possible_param_field_index_write_facts(),
            other.possible_param_field_index_write_facts(),
            max_members=max_members,
        )
        param_index_field_write_keys = set(self.param_index_field_write_facts) | set(
            other.param_index_field_write_facts
        )
        param_index_field_write_facts: dict[tuple[str, object, tuple[str, ...]], AbstractValue] = {}
        for key in param_index_field_write_keys:
            left = self.param_index_field_write_facts.get(key)
            right = other.param_index_field_write_facts.get(key)
            if left is not None and right is not None:
                param_index_field_write_facts[key] = left.join(right, max_members=max_members)
        maybe_param_index_field_write_facts = _join_possible_index_field_write_facts(
            self.possible_param_index_field_write_facts(),
            other.possible_param_index_field_write_facts(),
            max_members=max_members,
        )
        param_field_index_field_write_keys = set(self.param_field_index_field_write_facts) | set(
            other.param_field_index_field_write_facts
        )
        param_field_index_field_write_facts: dict[
            tuple[str, tuple[str, ...], object, tuple[str, ...]], AbstractValue
        ] = {}
        for key in param_field_index_field_write_keys:
            left = self.param_field_index_field_write_facts.get(key)
            right = other.param_field_index_field_write_facts.get(key)
            if left is not None and right is not None:
                param_field_index_field_write_facts[key] = left.join(right, max_members=max_members)
        maybe_param_field_index_field_write_facts = _join_possible_field_index_field_write_facts(
            self.possible_param_field_index_field_write_facts(),
            other.possible_param_field_index_field_write_facts(),
            max_members=max_members,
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
            nonlocal_declarations=self.nonlocal_declarations | other.nonlocal_declarations,
            deleted_object_ids=self.deleted_object_ids & other.deleted_object_ids,
            maybe_deleted_object_ids=self.maybe_deleted_object_ids | other.maybe_deleted_object_ids,
            deleted_param_child_paths=self.deleted_param_child_paths & other.deleted_param_child_paths,
            maybe_deleted_param_child_paths=(
                self.maybe_deleted_param_child_paths | other.maybe_deleted_param_child_paths
            ),
            allocation_generations=_join_allocation_generations(self.allocation_generations, other.allocation_generations),
            reachable=True,
        )

    def overlay(self, other: "TypeEnv") -> "TypeEnv":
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
        maybe_param_field_index_write_facts = dict(self.possible_param_field_index_write_facts())
        maybe_param_field_index_write_facts.update(other.possible_param_field_index_write_facts())
        param_index_field_write_facts = dict(self.param_index_field_write_facts)
        param_index_field_write_facts.update(other.param_index_field_write_facts)
        maybe_param_index_field_write_facts = dict(self.possible_param_index_field_write_facts())
        maybe_param_index_field_write_facts.update(other.possible_param_index_field_write_facts())
        param_field_index_field_write_facts = dict(self.param_field_index_field_write_facts)
        param_field_index_field_write_facts.update(other.param_field_index_field_write_facts)
        maybe_param_field_index_field_write_facts = dict(self.possible_param_field_index_field_write_facts())
        maybe_param_field_index_field_write_facts.update(other.possible_param_field_index_field_write_facts())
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
            nonlocal_declarations=self.nonlocal_declarations | other.nonlocal_declarations,
            deleted_object_ids=self.deleted_object_ids | other.deleted_object_ids,
            maybe_deleted_object_ids=self.maybe_deleted_object_ids | other.maybe_deleted_object_ids,
            deleted_param_child_paths=self.deleted_param_child_paths | other.deleted_param_child_paths,
            maybe_deleted_param_child_paths=(
                self.maybe_deleted_param_child_paths | other.maybe_deleted_param_child_paths
            ),
            allocation_generations=_join_allocation_generations(self.allocation_generations, other.allocation_generations),
            reachable=True,
        )


def _join_allocation_generations(left: dict[object, int], right: dict[object, int]) -> dict[object, int]:
    keys = set(left) | set(right)
    return {key: max(left.get(key, 0), right.get(key, 0)) for key in keys}


def _join_possible_field_facts(
    left: dict[tuple[str, str], AbstractValue],
    right: dict[tuple[str, str], AbstractValue],
    *,
    max_members: int | None,
) -> dict[tuple[str, str], AbstractValue]:
    field_facts: dict[tuple[str, str], AbstractValue] = {}
    for key in set(left) | set(right):
        left_value = left.get(key)
        right_value = right.get(key)
        if left_value is None:
            field_facts[key] = right_value
        elif right_value is None:
            field_facts[key] = left_value
        else:
            field_facts[key] = left_value.join(right_value, max_members=max_members)
    return field_facts


def _join_possible_index_write_facts(
    left: dict[tuple[str, object], AbstractValue],
    right: dict[tuple[str, object], AbstractValue],
    *,
    max_members: int | None,
) -> dict[tuple[str, object], AbstractValue]:
    facts: dict[tuple[str, object], AbstractValue] = {}
    for key in set(left) | set(right):
        left_value = left.get(key)
        right_value = right.get(key)
        if left_value is None:
            facts[key] = right_value
        elif right_value is None:
            facts[key] = left_value
        else:
            facts[key] = left_value.join(right_value, max_members=max_members)
    return facts


def _join_possible_field_index_write_facts(
    left: dict[tuple[str, tuple[str, ...], object], AbstractValue],
    right: dict[tuple[str, tuple[str, ...], object], AbstractValue],
    *,
    max_members: int | None,
) -> dict[tuple[str, tuple[str, ...], object], AbstractValue]:
    facts: dict[tuple[str, tuple[str, ...], object], AbstractValue] = {}
    for key in set(left) | set(right):
        left_value = left.get(key)
        right_value = right.get(key)
        if left_value is None:
            facts[key] = right_value
        elif right_value is None:
            facts[key] = left_value
        else:
            facts[key] = left_value.join(right_value, max_members=max_members)
    return facts


def _join_possible_index_field_write_facts(
    left: dict[tuple[str, object, tuple[str, ...]], AbstractValue],
    right: dict[tuple[str, object, tuple[str, ...]], AbstractValue],
    *,
    max_members: int | None,
) -> dict[tuple[str, object, tuple[str, ...]], AbstractValue]:
    facts: dict[tuple[str, object, tuple[str, ...]], AbstractValue] = {}
    for key in set(left) | set(right):
        left_value = left.get(key)
        right_value = right.get(key)
        if left_value is None:
            facts[key] = right_value
        elif right_value is None:
            facts[key] = left_value
        else:
            facts[key] = left_value.join(right_value, max_members=max_members)
    return facts


def _join_possible_field_index_field_write_facts(
    left: dict[tuple[str, tuple[str, ...], object, tuple[str, ...]], AbstractValue],
    right: dict[tuple[str, tuple[str, ...], object, tuple[str, ...]], AbstractValue],
    *,
    max_members: int | None,
) -> dict[tuple[str, tuple[str, ...], object, tuple[str, ...]], AbstractValue]:
    facts: dict[tuple[str, tuple[str, ...], object, tuple[str, ...]], AbstractValue] = {}
    for key in set(left) | set(right):
        left_value = left.get(key)
        right_value = right.get(key)
        if left_value is None:
            facts[key] = right_value
        elif right_value is None:
            facts[key] = left_value
        else:
            facts[key] = left_value.join(right_value, max_members=max_members)
    return facts


def literal_type(value: object) -> str:
    if isinstance(value, bool):
        return "bool"
    if isinstance(value, int):
        return "int64"
    if isinstance(value, float):
        return "float64"
    if isinstance(value, str):
        return "str"
    if value is None:
        return "NoneType"
    return type(value).__name__


def type_members_from_storage(storage_type: str) -> tuple[TypeKey, ...]:
    return type_members_from_storage_type(storage_type)


def _join_lazy_iterator_effects(
    left: tuple[LazyIteratorEffect, ...],
    right: tuple[LazyIteratorEffect, ...],
) -> tuple[LazyIteratorEffect, ...]:
    joined: list[LazyIteratorEffect] = []
    for effect in (*left, *right):
        if not any(effect == existing for existing in joined):
            joined.append(effect)
    return tuple(joined)


def _type_set_may_be_iterator(type_set: TypeSet) -> bool:
    if type_set.is_top:
        return True
    if type_set.is_bottom:
        return False
    return any(member.kind == TypeKind.ITER for member in type_set.members)


def _static_child_values(value: AbstractValue) -> Iterable[tuple[str, AbstractValue]]:
    const_value = value.const_value
    if not isinstance(const_value, tuple):
        return
    if len(const_value) in {2, 4} and const_value[0] == "list_prefix" and isinstance(const_value[1], tuple):
        for index, child in enumerate(const_value[1]):
            if isinstance(child, AbstractValue):
                yield f"[{index}]", child
        return
    if len(const_value) == 3 and const_value[0] == "tuple_static" and isinstance(const_value[2], tuple):
        for index, child in enumerate(const_value[2]):
            if isinstance(child, AbstractValue):
                yield f"[{index}]", child
        return
    if len(const_value) == 3 and const_value[0] == "dict_view" and isinstance(const_value[2], tuple):
        _, view_name, entries = const_value
        if view_name == "keys":
            return
        for key, child in _static_dict_child_values(entries):
            suffix = "[1]" if view_name == "items" else ""
            yield f"[{key!r}]{suffix}", child
        return
    if len(const_value) == 2 and const_value[0] == "iter_static" and isinstance(const_value[1], tuple):
        for index, child in enumerate(const_value[1]):
            if isinstance(child, AbstractValue):
                yield f"[{index}]", child
        return
    for index, item in enumerate(const_value):
        if isinstance(item, AbstractValue):
            yield f"[{index}]", item
            continue
        if isinstance(item, tuple) and len(item) == 2 and isinstance(item[1], AbstractValue):
            yield f"[{item[0]!r}]", item[1]


def _static_dict_child_values(entries: tuple[object, ...]) -> Iterable[tuple[object, AbstractValue]]:
    for item in entries:
        if isinstance(item, tuple) and len(item) == 2 and isinstance(item[1], AbstractValue):
            yield item[0], item[1]


def _normalize_storage_type(typ: str) -> str:
    return str(parse_type(typ))


def _variant_fact_for_storage(storage_type: str | None, type_set: TypeSet) -> VariantFact | None:
    if not storage_type or type_set.is_top or type_set.is_bottom:
        return None
    members = type_members_from_storage(storage_type)
    if len(members) <= 1:
        return None
    return VariantFact.from_types(members, type_set.members)


def _join_storage_type(left: str | None, right: str | None, type_set: TypeSet) -> str | None:
    if left and right and _normalize_storage_type(left) == _normalize_storage_type(right):
        return _normalize_storage_type(left)
    if type_set.is_bottom:
        return left or right
    return type_set.to_storage_type()


def _join_top_bounds(left: TypeKey | None, right: TypeKey | None) -> TypeKey | None:
    if left == right:
        return left
    if left is None or right is None:
        return None
    return None


def _top_bound_from_joined_values(left: AbstractValue, right: AbstractValue) -> TypeKey | None:
    bound = _join_top_bounds(left.type_set.top_bound, right.type_set.top_bound)
    if bound is not None:
        return bound
    left_storage = _top_bound_from_storage_type(left.storage_type)
    right_storage = _top_bound_from_storage_type(right.storage_type)
    if left_storage is not None and left_storage == right_storage:
        return left_storage
    return None


def _top_bound_from_storage_type(storage_type: str | None) -> TypeKey | None:
    if storage_type in {None, "unknown", "never"}:
        return None
    try:
        return parse_type(storage_type)
    except ValueError:
        return None


def _join_origins(left: AbstractValue, right: AbstractValue) -> str:
    origins = tuple(dict.fromkeys((*left.origins, *right.origins)))
    return ", ".join(origin.label() for origin in origins) if origins else "join"


def _origin_tuple(origin: str | Origin | None) -> tuple[Origin, ...]:
    if origin is None:
        return ()
    if isinstance(origin, Origin):
        return (origin,)
    return (Origin(reason=origin),)
