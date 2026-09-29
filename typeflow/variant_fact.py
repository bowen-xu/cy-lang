"""TypeFlow variant 运行时 tag 事实领域对象。"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass

from typeflow.types import TypeKey, parse_type

__all__: list[str] = ["VariantFact"]


@dataclass(frozen=True)
class VariantFact:
    """保存 variant storage 成员及当前可能 tag。"""

    storage_members: tuple[TypeKey, ...]
    possible_indices: frozenset[int]
    exact: bool = True

    @classmethod
    def from_types(
        cls,
        members: Iterable[TypeKey | str],
        possible: Iterable[TypeKey | str] | None = None,
    ) -> VariantFact:
        """由 storage 成员和可能成员构造 variant 事实。"""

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
        """返回 known、one_of 或 unreachable tag 状态。"""

        if len(self.possible_indices) == 1:
            return "known"
        if self.possible_indices:
            return "one_of"
        return "unreachable"

    @property
    def known_type(self) -> TypeKey | None:
        """返回唯一已知成员类型；非唯一时返回 None。"""

        if len(self.possible_indices) != 1:
            return None
        index = next(iter(self.possible_indices))
        return self.storage_members[index]

    def join(self, other: VariantFact) -> VariantFact | None:
        """合并同 storage layout 的 variant 事实。"""

        if self.storage_members != other.storage_members:
            return None
        return VariantFact(
            storage_members=self.storage_members,
            possible_indices=self.possible_indices | other.possible_indices,
            exact=self.exact and other.exact,
        )
