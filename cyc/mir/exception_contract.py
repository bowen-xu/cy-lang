"""Shared data contracts between pure exception analysis and zero-cost EH."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from enum import Enum
from typing import TypedDict

__all__: list[str] = [
    "DYNAMIC_PAYLOAD_CLEANUP_CLASS_NAME",
    "RECORD_ONLY_BINDING_FIELDS",
    "CleanCallableAnalysisContext",
    "ExceptBindingUseKind",
    "TryCallableContext",
    "ZeroCostSupportContext",
]

DYNAMIC_PAYLOAD_CLEANUP_CLASS_NAME = "__cy_dynamic_payload_cleanup__"
RECORD_ONLY_BINDING_FIELDS = frozenset({"message", "type_id"})


class ExceptBindingUseKind(Enum):
    """Describe the strongest usage pattern of an except binding in a catch body."""

    UNUSED = "unused"
    ZERO_COST_RECORD_VIEW = "zero_cost_record_view"
    PAYLOAD_FIELD = "payload_field"
    DYNAMIC_PAYLOAD = "dynamic_payload"


class CleanCallableAnalysisContext(TypedDict):
    """Store the name sets required for try/catch callable storage analysis."""

    clean_callable_names: set[str]
    clean_callable_list_names: set[str]
    clean_callable_dict_names: set[str]
    clean_callable_set_names: set[str]
    clean_callable_tuple_names: set[str]
    clean_callable_array_names: set[str]
    clean_callable_list_iterator_names: set[str]
    clean_callable_set_iterator_names: set[str]
    clean_callable_tuple_iterator_names: set[str]
    clean_callable_array_iterator_names: set[str]
    clean_callable_dict_view_iterator_names: set[str]
    legacy_callable_boundary_names: set[str]


class ZeroCostSupportContext(TypedDict):
    """Store normalized name sets consumed by zero-cost support helpers."""

    callable: set[str]
    callable_list: set[str]
    callable_dict: set[str]
    callable_set: set[str]
    callable_tuple: set[str]
    callable_array: set[str]
    callable_list_iterator: set[str]
    callable_set_iterator: set[str]
    callable_tuple_iterator: set[str]
    callable_array_iterator: set[str]
    callable_dict_view_iterator: set[str]
    legacy_callable_boundary: set[str]
    vref_list_iterator: set[str]
    vref_dict_view_iterator: set[str]


@dataclass(slots=True)
class TryCallableContext:
    """Maintain callable storage proofs along a try/catch control-flow path."""

    clean_callable_names: set[str]
    clean_callable_list_names: set[str]
    clean_callable_dict_names: set[str]
    clean_callable_set_names: set[str]
    clean_callable_tuple_names: set[str]
    clean_callable_array_names: set[str]
    clean_callable_list_iterator_names: set[str]
    clean_callable_set_iterator_names: set[str]
    clean_callable_tuple_iterator_names: set[str]
    clean_callable_array_iterator_names: set[str]
    clean_callable_dict_view_iterator_names: set[str]
    legacy_callable_boundary_names: set[str]

    @classmethod
    def from_normalized_context(
        cls,
        clean_context: CleanCallableAnalysisContext,
        legacy_callable_boundary_names: set[str] | None,
    ) -> TryCallableContext:
        """Create an independent mutable path state from normalized results."""

        legacy_names = (
            clean_context["legacy_callable_boundary_names"]
            if legacy_callable_boundary_names is None
            else legacy_callable_boundary_names
        )
        return cls(
            clean_callable_names=set(clean_context["clean_callable_names"]),
            clean_callable_list_names=set(clean_context["clean_callable_list_names"]),
            clean_callable_dict_names=set(clean_context["clean_callable_dict_names"]),
            clean_callable_set_names=set(clean_context["clean_callable_set_names"]),
            clean_callable_tuple_names=set(clean_context["clean_callable_tuple_names"]),
            clean_callable_array_names=set(clean_context["clean_callable_array_names"]),
            clean_callable_list_iterator_names=set(
                clean_context["clean_callable_list_iterator_names"]
            ),
            clean_callable_set_iterator_names=set(
                clean_context["clean_callable_set_iterator_names"]
            ),
            clean_callable_tuple_iterator_names=set(
                clean_context["clean_callable_tuple_iterator_names"]
            ),
            clean_callable_array_iterator_names=set(
                clean_context["clean_callable_array_iterator_names"]
            ),
            clean_callable_dict_view_iterator_names=set(
                clean_context["clean_callable_dict_view_iterator_names"]
            ),
            legacy_callable_boundary_names=set(legacy_names),
        )

    def copy(self) -> TryCallableContext:
        """Clone path state to prevent branch proofs from leaking into sibling paths."""

        return TryCallableContext.from_normalized_context(
            self.as_support_kwargs(),
            self.legacy_callable_boundary_names,
        )

    def as_support_kwargs(self) -> CleanCallableAnalysisContext:
        """Copy into keyword arguments for the support predicate API."""

        return {
            "clean_callable_names": set(self.clean_callable_names),
            "clean_callable_list_names": set(self.clean_callable_list_names),
            "clean_callable_dict_names": set(self.clean_callable_dict_names),
            "clean_callable_set_names": set(self.clean_callable_set_names),
            "clean_callable_tuple_names": set(self.clean_callable_tuple_names),
            "clean_callable_array_names": set(self.clean_callable_array_names),
            "clean_callable_list_iterator_names": set(
                self.clean_callable_list_iterator_names
            ),
            "clean_callable_set_iterator_names": set(
                self.clean_callable_set_iterator_names
            ),
            "clean_callable_tuple_iterator_names": set(
                self.clean_callable_tuple_iterator_names
            ),
            "clean_callable_array_iterator_names": set(
                self.clean_callable_array_iterator_names
            ),
            "clean_callable_dict_view_iterator_names": set(
                self.clean_callable_dict_view_iterator_names
            ),
            "legacy_callable_boundary_names": set(self.legacy_callable_boundary_names),
        }

    def as_mutable_support_kwargs(self) -> CleanCallableAnalysisContext:
        """Return name sets that the current recursive branch can advance in place."""

        return {
            "clean_callable_names": self.clean_callable_names,
            "clean_callable_list_names": self.clean_callable_list_names,
            "clean_callable_dict_names": self.clean_callable_dict_names,
            "clean_callable_set_names": self.clean_callable_set_names,
            "clean_callable_tuple_names": self.clean_callable_tuple_names,
            "clean_callable_array_names": self.clean_callable_array_names,
            "clean_callable_list_iterator_names": self.clean_callable_list_iterator_names,
            "clean_callable_set_iterator_names": self.clean_callable_set_iterator_names,
            "clean_callable_tuple_iterator_names": self.clean_callable_tuple_iterator_names,
            "clean_callable_array_iterator_names": self.clean_callable_array_iterator_names,
            "clean_callable_dict_view_iterator_names": (
                self.clean_callable_dict_view_iterator_names
            ),
            "legacy_callable_boundary_names": self.legacy_callable_boundary_names,
        }

    def retain_common_proofs(self, paths: Sequence[TryCallableContext]) -> None:
        """Retain only callable storage proofs that hold across all successor paths."""

        self.clean_callable_names.intersection_update(
            *(path.clean_callable_names for path in paths)
        )
        self.clean_callable_list_names.intersection_update(
            *(path.clean_callable_list_names for path in paths)
        )
        self.clean_callable_dict_names.intersection_update(
            *(path.clean_callable_dict_names for path in paths)
        )
        self.clean_callable_set_names.intersection_update(
            *(path.clean_callable_set_names for path in paths)
        )
        self.clean_callable_tuple_names.intersection_update(
            *(path.clean_callable_tuple_names for path in paths)
        )
        self.clean_callable_array_names.intersection_update(
            *(path.clean_callable_array_names for path in paths)
        )
        self.clean_callable_list_iterator_names.intersection_update(
            *(path.clean_callable_list_iterator_names for path in paths)
        )
        self.clean_callable_set_iterator_names.intersection_update(
            *(path.clean_callable_set_iterator_names for path in paths)
        )
        self.clean_callable_tuple_iterator_names.intersection_update(
            *(path.clean_callable_tuple_iterator_names for path in paths)
        )
        self.clean_callable_array_iterator_names.intersection_update(
            *(path.clean_callable_array_iterator_names for path in paths)
        )
        self.clean_callable_dict_view_iterator_names.intersection_update(
            *(path.clean_callable_dict_view_iterator_names for path in paths)
        )
        self.legacy_callable_boundary_names.intersection_update(
            *(path.legacy_callable_boundary_names for path in paths)
        )

    def as_zero_cost_support_context(self) -> ZeroCostSupportContext:
        """Return the short-key context used by exception-effect support helpers."""

        return {
            "callable": self.clean_callable_names,
            "callable_list": self.clean_callable_list_names,
            "callable_dict": self.clean_callable_dict_names,
            "callable_set": self.clean_callable_set_names,
            "callable_tuple": self.clean_callable_tuple_names,
            "callable_array": self.clean_callable_array_names,
            "callable_list_iterator": self.clean_callable_list_iterator_names,
            "callable_set_iterator": self.clean_callable_set_iterator_names,
            "callable_tuple_iterator": self.clean_callable_tuple_iterator_names,
            "callable_array_iterator": self.clean_callable_array_iterator_names,
            "callable_dict_view_iterator": (
                self.clean_callable_dict_view_iterator_names
            ),
            "legacy_callable_boundary": self.legacy_callable_boundary_names,
            "vref_list_iterator": set(),
            "vref_dict_view_iterator": set(),
        }
