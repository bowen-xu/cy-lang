"""定义 exception payload 借用分析的显式状态。"""

from __future__ import annotations

from dataclasses import dataclass, field

__all__: list[str] = ["PayloadAliasState", "PayloadVisitKey"]


PayloadVisitKey = tuple[int, str, str]


@dataclass(slots=True)
class PayloadAliasState:
    """维护一条 payload 借用分析路径上的别名与递归状态。"""

    reference_names: set[str] = field(default_factory=set)
    container_names: set[str] = field(default_factory=set)
    local_alias_groups: dict[str, set[str]] = field(default_factory=dict)
    visiting: set[PayloadVisitKey] = field(default_factory=set)
