"""Provide a shared type-narrowing boundary for tool-emitted JSON values."""

from __future__ import annotations

from typing import cast

__all__: list[str] = ["int_value", "object_items", "object_map"]


def object_map(value: object) -> dict[str, object]:
    """Narrow a JSON object to a string-keyed mapping."""
    if not isinstance(value, dict) or not all(
        isinstance(key, str) for key in cast(dict[object, object], value)
    ):
        return {}
    return cast(dict[str, object], value)


def object_items(value: object) -> tuple[object, ...]:
    """Narrow a JSON array to a read-only sequence of objects."""
    if not isinstance(value, (list, tuple)):
        return ()
    return tuple(cast(list[object] | tuple[object, ...], value))


def int_value(value: object, default: int = 0) -> int:
    """Read a JSON integer, returning the default on invalid values."""
    if isinstance(value, (int, float, str)):
        try:
            return int(value)
        except ValueError:
            return default
    return default
