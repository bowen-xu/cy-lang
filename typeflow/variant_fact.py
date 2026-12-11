"""TypeFlow domain object for variant runtime tag facts."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass

from typeflow.types import TypeKey, parse_type

__all__: list[str] = ["VariantFact"]


@dataclass(frozen=True)
class VariantFact:
    """Store variant storage members and currently possible tags."""

    storage_members: tuple[TypeKey, ...]
    possible_indices: frozenset[int]
    exact: bool = True

    @classmethod
    def from_types(
        cls,
        members: Iterable[TypeKey | str],
        possible: Iterable[TypeKey | str] | None = None,
    ) -> VariantFact:
        """Construct a variant fact from storage members and possible members."""

        storage_members = tuple(parse_type(member) for member in members)
        possible_keys = tuple(
            parse_type(member) for member in (possible or storage_members)
        )
        possible_indices = frozenset(
            index
            for index, member in enumerate(storage_members)
            if member in possible_keys
        )
        return cls(storage_members, possible_indices)

    @property
    def tag_state(self) -> str:
        """Return the tag status: known, one_of, or unreachable."""

        if len(self.possible_indices) == 1:
            return "known"
        if self.possible_indices:
            return "one_of"
        return "unreachable"

    @property
    def known_type(self) -> TypeKey | None:
        """Return the sole known member type, or None if not unique."""

        if len(self.possible_indices) != 1:
            return None
        index = next(iter(self.possible_indices))
        return self.storage_members[index]

    def join(self, other: VariantFact) -> VariantFact | None:
        """Join variant facts with the same storage layout."""

        if self.storage_members != other.storage_members:
            return None
        return VariantFact(
            storage_members=self.storage_members,
            possible_indices=self.possible_indices | other.possible_indices,
            exact=self.exact and other.exact,
        )
