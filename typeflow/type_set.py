"""TypeFlow 有限运行时类型集合领域对象。"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field

from typeflow.type_bounds import join_top_bounds
from typeflow.types import TypeKey, parse_type, storage_type_from_members

__all__: list[str] = ["TypeSet"]


@dataclass(frozen=True)
class TypeSet:
    """保存可能运行时类型以及 bottom/top 状态。"""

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
    def bottom(cls) -> TypeSet:
        """构造 bottom 类型集合。"""

        return cls(is_bottom=True)

    @classmethod
    def top(cls, bound: TypeKey | str | None = None) -> TypeSet:
        """构造可选上界的 top 类型集合。"""

        return cls(
            is_top=True,
            top_bound=parse_type(bound) if bound is not None else None,
        )

    @classmethod
    def of(cls, *members: TypeKey | str) -> TypeSet:
        """由给定成员构造有限类型集合。"""

        return cls(frozenset(parse_type(member) for member in members))

    @classmethod
    def from_iterable(cls, members: Iterable[TypeKey | str]) -> TypeSet:
        """由可迭代成员构造有限类型集合。"""

        return cls(frozenset(parse_type(member) for member in members))

    @property
    def is_singleton(self) -> bool:
        """判断集合是否精确包含一个成员。"""

        return not self.is_top and not self.is_bottom and len(self.members) == 1

    @property
    def singleton(self) -> TypeKey | None:
        """返回唯一成员；非单例集合返回 None。"""

        if not self.is_singleton:
            return None
        return next(iter(self.members))

    def join(self, other: TypeSet, *, max_members: int | None = None) -> TypeSet:
        """合并两个类型集合，并在超限时提升为 top。"""

        if self.is_top and other.is_top:
            return TypeSet.top(join_top_bounds(self.top_bound, other.top_bound))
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

    def meet(self, other: TypeSet) -> TypeSet:
        """计算两个类型集合的交。"""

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

    def subtract(self, other: TypeSet) -> TypeSet:
        """从当前集合排除另一个集合的成员。"""

        if self.is_bottom or other.is_top:
            return TypeSet.bottom()
        if self.is_top:
            return self
        if other.is_bottom:
            return self
        return TypeSet(self.members - other.members)

    def is_subset_of(self, other: TypeSet) -> bool:
        """判断当前集合是否为另一个集合的子集。"""

        if self.is_bottom:
            return True
        if other.is_top:
            return other.top_bound is None or (
                self.is_top and self.top_bound == other.top_bound
            )
        if self.is_top:
            return other.is_top
        if other.is_bottom:
            return False
        return self.members <= other.members

    def to_storage_type(self) -> str:
        """返回稳定的存储类型文本。"""

        if self.is_top:
            return "unknown"
        if self.is_bottom:
            return "never"
        return str(storage_type_from_members(self.members))

    def member_names(self) -> frozenset[str]:
        """返回成员的稳定类型文本集合。"""

        return frozenset(str(member) for member in self.members)
