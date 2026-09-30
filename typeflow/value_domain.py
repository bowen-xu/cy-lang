"""TypeFlow 值域共享常量与轻量元数据。"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from typeflow.abstract_value import AbstractValue
    from typeflow.model import Expr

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
    args: tuple[AbstractValue, ...] = ()
    arg_exprs: tuple[Expr, ...] = ()
    arg_groups: tuple[tuple[AbstractValue, ...], ...] = ()
    arg_group_batches: tuple[tuple[tuple[AbstractValue, ...], ...], ...] = ()
    pending_arg_groups: tuple[tuple[AbstractValue, ...], ...] = ()
    stop_arg_groups: tuple[tuple[AbstractValue, ...], ...] = ()
    source_values: tuple[AbstractValue, ...] = ()
    source_exprs: tuple[Expr, ...] = ()
