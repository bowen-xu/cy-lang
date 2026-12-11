"""TypeFlow abstract runtime value domain object."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field

from typeflow.diagnostics import Origin
from typeflow.type_set import TypeSet
from typeflow.types import TypeKey, parse_type
from typeflow.value_metadata import UNKNOWN_CONST, LazyIteratorEffect, TypeCertainty
from typeflow.value_operations import (
    join_lazy_iterator_effects,
    join_origins,
    join_storage_type,
    normalize_storage_type,
    origin_tuple,
    top_bound_from_joined_values,
    type_set_may_be_iterator,
    variant_fact_for_storage,
)
from typeflow.variant_fact import VariantFact

__all__: list[str] = ["AbstractValue"]


@dataclass(frozen=True)
class AbstractValue:
    """Stores the abstract runtime value and ownership facts tracked by TypeFlow."""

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

    @classmethod
    def bottom(cls) -> AbstractValue:
        """Create a bottom abstract value representing an unreachable value."""

        return cls(TypeSet.bottom(), certainty=TypeCertainty.UNKNOWN)

    @classmethod
    def unknown(
        cls,
        *,
        origin: str | Origin | None = None,
        bound: TypeKey | str | None = None,
    ) -> AbstractValue:
        """Create an unknown value with an optional upper bound and origin note."""

        return cls(
            TypeSet.top(bound),
            storage_type="unknown",
            current_type=None,
            certainty=TypeCertainty.UNKNOWN,
            origins=origin_tuple(origin),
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
        lvalue_targets: Iterable[tuple[object, ...]] = (),
        local_ref_targets: Iterable[str] = (),
        param_ref_targets: Iterable[str] = (),
        callable_ids: Iterable[str] = (),
        lazy_iterator_effects: Iterable[LazyIteratorEffect] = (),
        const_value: object = UNKNOWN_CONST,
        origin: str | Origin | None = None,
    ) -> AbstractValue:
        """Construct an exact abstract value from a type key."""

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
            origins=origin_tuple(origin),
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
        lvalue_targets: Iterable[tuple[object, ...]] = (),
        local_ref_targets: Iterable[str] = (),
        param_ref_targets: Iterable[str] = (),
        callable_ids: Iterable[str] = (),
        lazy_iterator_effects: Iterable[LazyIteratorEffect] = (),
        origin: str | Origin | None = None,
    ) -> AbstractValue:
        """Construct a value from a type set while preserving ownership/ref metadata."""

        normalized_storage = (
            normalize_storage_type(storage_type)
            if storage_type
            else type_set.to_storage_type()
        )
        current_type = type_set.singleton
        variant = variant_fact_for_storage(normalized_storage, type_set)
        certainty = (
            TypeCertainty.EXACT if type_set.is_singleton else TypeCertainty.UNION_EXACT
        )
        if type_set.is_top:
            certainty = TypeCertainty.UNKNOWN
        return cls(
            type_set=type_set,
            storage_type=normalized_storage,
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
            origins=origin_tuple(origin),
        )

    def join(
        self, other: AbstractValue, *, max_members: int | None = None
    ) -> AbstractValue:
        """Merge type, ownership, reference, and constant facts from two values."""

        if self.type_set.is_bottom:
            return other
        if other.type_set.is_bottom:
            return self
        joined_set = self.type_set.join(other.type_set, max_members=max_members)
        if joined_set.is_top and joined_set.top_bound is None:
            bound = top_bound_from_joined_values(self, other)
            if bound is not None:
                joined_set = TypeSet.top(bound)
        if joined_set.is_top:
            storage_type = join_storage_type(
                self.storage_type, other.storage_type, joined_set
            )
            return AbstractValue(
                type_set=joined_set,
                storage_type=storage_type or "unknown",
                object_ids=self.object_ids | other.object_ids,
                contained_object_ids=self.contained_object_ids
                | other.contained_object_ids,
                ref_targets=self.ref_targets | other.ref_targets,
                borrow_targets=self.borrow_targets | other.borrow_targets,
                lvalue_targets=self.lvalue_targets | other.lvalue_targets,
                local_ref_targets=self.local_ref_targets | other.local_ref_targets,
                param_ref_targets=self.param_ref_targets | other.param_ref_targets,
                callable_ids=self.callable_ids | other.callable_ids,
                lazy_iterator_effects=join_lazy_iterator_effects(
                    self.lazy_iterator_effects,
                    other.lazy_iterator_effects,
                ),
                certainty=TypeCertainty.UNKNOWN,
                origins=tuple(
                    dict.fromkeys(
                        (
                            *self.origins,
                            *other.origins,
                            *origin_tuple(join_origins(self, other)),
                        )
                    )
                ),
            )
        storage_type = join_storage_type(
            self.storage_type, other.storage_type, joined_set
        )
        variant = (
            self.variant.join(other.variant) if self.variant and other.variant else None
        )
        if variant is None:
            variant = variant_fact_for_storage(storage_type, joined_set)
        const_value = (
            self.const_value if self.const_value == other.const_value else UNKNOWN_CONST
        )
        certainty = (
            TypeCertainty.EXACT
            if joined_set.is_singleton
            else TypeCertainty.UNION_EXACT
        )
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
            lazy_iterator_effects=join_lazy_iterator_effects(
                self.lazy_iterator_effects,
                other.lazy_iterator_effects,
            ),
            const_value=const_value,
            variant=variant,
            certainty=certainty,
            origins=tuple(dict.fromkeys((*self.origins, *other.origins))),
        )

    def with_type_set(
        self, type_set: TypeSet, *, origin: str | Origin | None = None
    ) -> AbstractValue:
        """Clone the current value with a new type set and update derived facts."""

        if type_set.is_bottom:
            return AbstractValue.bottom()
        storage_type = self.storage_type
        variant = variant_fact_for_storage(storage_type, type_set)
        certainty = (
            TypeCertainty.UNKNOWN
            if type_set.is_top
            else (
                TypeCertainty.EXACT
                if type_set.is_singleton
                else TypeCertainty.UNION_EXACT
            )
        )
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
            lazy_iterator_effects=(
                self.lazy_iterator_effects if type_set_may_be_iterator(type_set) else ()
            ),
            const_value=self.const_value
            if type_set == self.type_set
            else UNKNOWN_CONST,
            variant=variant,
            certainty=certainty,
            origins=tuple(dict.fromkeys((*self.origins, *origin_tuple(origin)))),
        )
