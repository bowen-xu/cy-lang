"""TypeFlow binding-fact domain objects."""

from __future__ import annotations

from dataclasses import dataclass, field, replace

from typeflow.abstract_value import AbstractValue
from typeflow.type_set import TypeSet
from typeflow.value_domain import TypeCertainty
from typeflow.value_operations import join_storage_type, top_bound_from_storage_type

__all__: list[str] = ["BindingFact"]


@dataclass(frozen=True)
class BindingFact:
    """Store type, lifetime, and escape facts for a name binding."""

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

    def join(
        self, other: BindingFact, *, max_members: int | None = None
    ) -> BindingFact:
        """Merge bindings with the same name and propagate declaration, escape, and storage facts."""

        if self.name != other.name:
            raise ValueError("cannot join different bindings")
        value = self.value.join(other.value, max_members=max_members)
        declared_type = self.declared_type or other.declared_type
        if (
            self.declared_type
            and other.declared_type
            and self.declared_type != other.declared_type
        ):
            declared_type = None
            value = AbstractValue.unknown(
                origin=f"conflicting declarations for {self.name}"
            )
        storage_type = declared_type or join_storage_type(
            self.storage_type,
            other.storage_type,
            value.type_set,
        )
        if value.type_set.is_top and value.type_set.top_bound is None:
            bound = top_bound_from_storage_type(storage_type)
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
            escaped_local_ref_targets=(
                self.escaped_local_ref_targets | other.escaped_local_ref_targets
            ),
            deleted=self.deleted and other.deleted,
            moved=self.moved and other.moved,
            version=max(self.version, other.version),
        )
