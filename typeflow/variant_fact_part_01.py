"""VariantFact 的第 1 个有界方法分片。"""

from __future__ import annotations

from collections.abc import Iterable
from typing import TYPE_CHECKING, Self

import typeflow.domain as _domain

if TYPE_CHECKING:
    from typeflow.domain import VariantFact

__all__: list[str] = [
    "VariantFactPart01",
]

from typeflow.types import TypeKey, parse_type


class VariantFactPart01:
    """保留原值对象方法契约的内部实现。"""

    storage_members: tuple[TypeKey, ...] = ()
    possible_indices: frozenset[int] = frozenset()
    exact: bool = True

    if TYPE_CHECKING:

        def __init__(
            self,
            storage_members: tuple[TypeKey, ...],
            possible_indices: frozenset[int],
            exact: bool = True,
        ) -> None: ...

    @classmethod
    def from_types(
        cls: type[Self],
        members: Iterable[TypeKey | str],
        possible: Iterable[TypeKey | str] | None = None,
    ) -> Self:
        """提供 TypeFlow 的 from_types 操作。"""
        storage_members = tuple(parse_type(member) for member in members)
        possible_keys = tuple(parse_type(member) for member in (possible or storage_members))
        possible_indices = frozenset(
            index for index, member in enumerate(storage_members) if member in possible_keys
        )
        return cls(storage_members, possible_indices)

    @property
    def tag_state(self) -> str:
        """提供 TypeFlow 的 tag_state 操作。"""
        if len(self.possible_indices) == 1:
            return "known"
        if self.possible_indices:
            return "one_of"
        return "unreachable"

    @property
    def known_type(self) -> TypeKey | None:
        """提供 TypeFlow 的 known_type 操作。"""
        if len(self.possible_indices) != 1:
            return None
        index = next(iter(self.possible_indices))
        return self.storage_members[index]

    def join(self, other: VariantFact) -> VariantFact | None:
        """提供 TypeFlow 的 join 操作。"""
        if self.storage_members != other.storage_members:
            return None
        return _domain.VariantFact(
            storage_members=self.storage_members,
            possible_indices=self.possible_indices | other.possible_indices,
            exact=self.exact and other.exact,
        )
