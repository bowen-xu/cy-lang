"""定义 exception catch binding 分析的显式递归状态。"""

from __future__ import annotations

from dataclasses import dataclass, field

__all__: list[str] = [
    "ExceptionRecordAliasState",
    "ExceptionRecordIdentityState",
    "RecordIdentityVisitKey",
]

RecordIdentityVisitKey = tuple[int, str]


@dataclass(slots=True)
class ExceptionRecordAliasState:
    """维护 record view 的名称别名、容器别名与无效别名。"""

    record_names: set[str] = field(default_factory=set)
    container_names: set[str] = field(default_factory=set)
    invalid_aliases: set[str] = field(default_factory=set)
    sources: dict[str, str] = field(default_factory=dict)


@dataclass(slots=True)
class ExceptionRecordIdentityState:
    """维护 record identity 流的活动名称与递归访问集合。"""

    record_names: set[str] = field(default_factory=set)
    visiting: set[RecordIdentityVisitKey] = field(default_factory=set)
