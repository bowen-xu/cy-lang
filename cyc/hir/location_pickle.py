"""Pickling that stores source locations by value and loads them as shared objects.

``SourcePosition`` and ``SourceSpan`` are immutable values, but pickling a node graph copies
them like everything else. The declarations of the standard prelude are loaded once for
every module of a program, and more than half of the objects in such a copy are source
locations. Looking a location up in one table per process, instead of building it again,
makes a copy about half as expensive. The builtin declarations, which every compile loads
from the disk cache, are stored and loaded the same way for the same reason. Because a
location never changes, sharing it is invisible to the code that reads it.
"""

from __future__ import annotations

import io
import pickle
from typing import BinaryIO, Final, TypeGuard, cast, override

from cyc.hir.source_location import SYNTHETIC_SOURCE_SPAN, SourcePosition, SourceSpan

__all__: list[str] = ["dumps", "loads"]

_POSITION: Final[str] = "position"
_SPAN: Final[str] = "span"
# Every location loaded so far, by the values that identify it. The synthesized span
# starts in the table, so that a location equal to ``SYNTHETIC_SOURCE_SPAN`` loads as it.
_SHARED: dict[tuple[object, ...], SourcePosition | SourceSpan] = {
    (_SPAN, 0, 0, 0, 0, True): SYNTHETIC_SOURCE_SPAN
}


class _LocationPickler(pickle.Pickler):
    """A pickler that stores a source location as the values that identify it."""

    @override
    def persistent_id(self, obj: object) -> tuple[object, ...] | None:
        """Return what identifies a source location, or ``None`` for any other object."""

        if isinstance(obj, SourcePosition):
            return (_POSITION, obj.line, obj.column)
        if isinstance(obj, SourceSpan):
            return (
                _SPAN,
                obj.start.line,
                obj.start.column,
                obj.end.line,
                obj.end.column,
                obj.is_synthetic,
            )
        return None


class _LocationUnpickler(pickle.Unpickler):
    """An unpickler that loads each source location as the one shared object of its values."""

    def __init__(self, file: BinaryIO) -> None:
        super().__init__(file)

    @override
    def persistent_load(self, pid: object) -> object:
        """Return the shared location that ``persistent_id`` stored for ``pid``."""

        if not isinstance(pid, tuple):
            raise pickle.UnpicklingError(f"not a source location: {pid!r}")
        key = cast(tuple[object, ...], pid)
        location = _SHARED.get(key)
        if location is None:
            location = _location(key)
            _SHARED[key] = location
        return location


def dumps(obj: object) -> bytes:
    """Return ``obj`` pickled, with its source locations stored by value."""

    buffer = io.BytesIO()
    _LocationPickler(buffer, protocol=pickle.HIGHEST_PROTOCOL).dump(obj)
    return buffer.getvalue()


def loads(data: bytes) -> object:
    """Return what ``dumps`` stored, with every source location shared in this process.

    Data that ``pickle`` wrote without this module loads as well; its locations are
    then stored the usual way.

    Raises:
        pickle.UnpicklingError: If the data names a source location of an unknown shape.
    """

    return cast(object, _LocationUnpickler(io.BytesIO(data)).load())


def _location(key: tuple[object, ...]) -> SourcePosition | SourceSpan:
    """Return the location that ``key`` names."""

    if not key:
        raise pickle.UnpicklingError("empty source location")
    kind, *values = key
    lines_and_columns = values[:4]
    if kind == _POSITION and len(values) == 2 and _are_integers(values):
        return SourcePosition(line=values[0], column=values[1])
    if (
        kind == _SPAN
        and len(values) == 5
        and _are_integers(lines_and_columns)
        and isinstance(values[4], bool)
    ):
        return SourceSpan(
            start=SourcePosition(
                line=lines_and_columns[0], column=lines_and_columns[1]
            ),
            end=SourcePosition(line=lines_and_columns[2], column=lines_and_columns[3]),
            is_synthetic=values[4],
        )
    raise pickle.UnpicklingError(f"not a source location: {key!r}")


def _are_integers(values: list[object]) -> TypeGuard[list[int]]:
    return all(
        isinstance(value, int) and not isinstance(value, bool) for value in values
    )
