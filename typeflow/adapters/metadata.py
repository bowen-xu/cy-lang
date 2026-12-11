"""Centralized compatibility boundary for Cy HIR dynamic metadata."""

from __future__ import annotations

from collections.abc import Iterable
from typing import Literal, cast, overload

from typeflow.adapters.hir import UnsupportedHIRNode

__all__: list[str] = ["metadata_sequence", "metadata_tuple", "optional_attribute"]


def metadata_sequence(value: object, owner: object) -> tuple[object, ...]:
    """Validate and materialize one external metadata sequence."""

    if isinstance(value, str) or not isinstance(value, Iterable):
        raise UnsupportedHIRNode(owner)
    return tuple(value)


@overload
def metadata_tuple(
    value: object, size: Literal[2], owner: object
) -> tuple[object, object]:
    """Validate and return 2-tuple metadata."""

    raise NotImplementedError


@overload
def metadata_tuple(
    value: object, size: Literal[3], owner: object
) -> tuple[object, object, object]:
    """Validate and return 3-tuple metadata."""

    raise NotImplementedError


@overload
def metadata_tuple(
    value: object, size: Literal[4], owner: object
) -> tuple[object, object, object, object]:
    """Validate and return 4-tuple metadata."""

    raise NotImplementedError


@overload
def metadata_tuple(
    value: object, size: Literal[5], owner: object
) -> tuple[object, object, object, object, object]:
    """Validate and return 5-tuple metadata."""

    raise NotImplementedError


def metadata_tuple(value: object, size: int, owner: object) -> tuple[object, ...]:
    """Validate one fixed-width external metadata tuple."""

    items = metadata_sequence(value, owner)
    if len(items) != size:
        raise UnsupportedHIRNode(owner)
    return items


def optional_attribute(
    node: object, name: str, default: object | None = None
) -> object | None:
    """Read an optional field from external HIR.

    Args:
        node: External HIR node or metadata object.
        name: Allowed field name to read.
        default: Default value returned when the field is absent.

    Returns:
        The field value, or the default value if the field does not exist.

    Note:
        Cy HIR may provide different optional fields across semantic phases and
        compatibility versions; all dynamic access is centralized at this adapter
        boundary so the TypeFlow core consumes only converted values.
    """

    try:
        return cast(object, getattr(node, name))
    except AttributeError:
        return default
