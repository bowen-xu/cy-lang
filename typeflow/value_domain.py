"""TypeFlow 值域共享常量与轻量元数据。"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum

__all__: list[str] = [
    "DELETED_CONST",
    "UNKNOWN_CONST",
    "LazyIteratorEffect",
    "TypeCertainty",
]


UNKNOWN_CONST = object()

DELETED_CONST = object()


class TypeCertainty(str, Enum):
    """表示抽象值当前类型事实的确定程度。"""

    EXACT = "exact"
    UNION_EXACT = "union_exact"
    CONSERVATIVE = "conservative"
    UNKNOWN = "unknown"


@dataclass(frozen=True)
class LazyIteratorEffect:
    """记录惰性迭代器消费时需要执行的效果元数据。"""

    kind: str
    callback: object
    args: tuple[object, ...] = ()
    arg_exprs: tuple[object, ...] = ()
    arg_groups: tuple[tuple[object, ...], ...] = ()
    arg_group_batches: tuple[tuple[tuple[object, ...], ...], ...] = ()
    pending_arg_groups: tuple[tuple[object, ...], ...] = ()
    stop_arg_groups: tuple[tuple[object, ...], ...] = ()
    source_values: tuple[object, ...] = ()
    source_exprs: tuple[object, ...] = ()
