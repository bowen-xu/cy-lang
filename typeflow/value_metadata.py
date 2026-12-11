"""Feature-neutral metadata shared by TypeFlow abstract values."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum

from typeflow.model import Expr

__all__: list[str] = [
    "DELETED_CONST",
    "UNKNOWN_CONST",
    "LazyIteratorEffect",
    "TypeCertainty",
]


class _ConstantSentinel(Enum):
    """Internal state marker for the abstract domain; preserves identity across copy or deserialization."""

    UNKNOWN = "unknown"
    DELETED = "deleted"


UNKNOWN_CONST = _ConstantSentinel.UNKNOWN

DELETED_CONST = _ConstantSentinel.DELETED


class TypeCertainty(str, Enum):
    """Represent the certainty level of an abstract value's current type fact."""

    EXACT = "exact"
    UNION_EXACT = "union_exact"
    CONSERVATIVE = "conservative"
    UNKNOWN = "unknown"


@dataclass(frozen=True)
class LazyIteratorEffect:
    """Metadata recording effects to execute when consuming a lazy iterator."""

    kind: str
    callback: object
    args: tuple[object, ...] = ()
    arg_exprs: tuple[Expr, ...] = ()
    arg_groups: tuple[tuple[object, ...], ...] = ()
    arg_group_batches: tuple[tuple[tuple[object, ...], ...], ...] = ()
    pending_arg_groups: tuple[tuple[object, ...], ...] = ()
    stop_arg_groups: tuple[tuple[object, ...], ...] = ()
    source_values: tuple[object, ...] = ()
    source_exprs: tuple[Expr, ...] = ()
