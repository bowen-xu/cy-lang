"""Pure constant-value mapping for TypeFlow summary materialization."""

from __future__ import annotations

from collections.abc import Callable
from typing import cast

from typeflow.domain import UNKNOWN_CONST, AbstractValue

__all__: list[str] = ["materialize_summary_const_value"]


def materialize_summary_const_value(
    const_value: object,
    materialize_value: Callable[[AbstractValue], AbstractValue],
) -> object:
    """Recursively map abstract values and list-prefix tuples in a summary const value."""

    if const_value is UNKNOWN_CONST:
        return const_value
    if isinstance(const_value, AbstractValue):
        return materialize_value(const_value)
    if isinstance(const_value, tuple):
        const_value = cast(tuple[object, ...], const_value)
        if (
            len(const_value) in {2, 4}
            and const_value[0] == "list_prefix"
            and isinstance(const_value[1], tuple)
        ):
            nested_const_value = cast(tuple[object, ...], const_value[1])
            materialized_entries = materialize_summary_const_value(
                nested_const_value, materialize_value
            )
            if materialized_entries is const_value[1]:
                return const_value
            if len(const_value) == 4:
                return (
                    const_value[0],
                    materialized_entries,
                    const_value[2],
                    const_value[3],
                )
            return (const_value[0], materialized_entries)
        changed = False
        items: list[object] = []
        for item in const_value:
            materialized = materialize_summary_const_value(item, materialize_value)
            if materialized is not item:
                changed = True
            items.append(materialized)
        return tuple(items) if changed else const_value
    return const_value
