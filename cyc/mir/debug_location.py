"""Shared source debug-location tracker and auto-tagging instruction list for MIR functions and basic blocks."""

from __future__ import annotations

from collections.abc import Generator, Iterable
from contextlib import contextmanager
from dataclasses import dataclass, field, is_dataclass
from typing import Protocol, SupportsIndex, cast, overload, override, runtime_checkable

from cyc.hir.source_location import SYNTHETIC_SOURCE_SPAN, SourceSpan

__all__: list[str] = [
    "MirDebugLocationTracker",
    "MirInstructionList",
]


@runtime_checkable
class _DataclassWithParams(Protocol):
    """Declare the internal metadata interface for dataclass instances."""

    __dataclass_params__: _DataclassParams


@runtime_checkable
class _DataclassParams(Protocol):
    """Declare the frozen flag on a dataclass parameter object."""

    frozen: bool


def _is_frozen_dataclass_instance(item: object) -> bool:
    if not is_dataclass(item) or isinstance(item, type):
        return False
    if isinstance(item, _DataclassWithParams):
        return item.__dataclass_params__.frozen
    return False


@runtime_checkable
class _DebugSpannedItem(Protocol):
    """Protocol for MIR instructions or terminators that can carry a ``debug_span``."""

    debug_span: SourceSpan | None


@dataclass(slots=True)
class MirDebugLocationTracker:
    """Maintain the source/synthetic span stack and instruction mapping during lowering of a single MIR function."""

    _stack: list[SourceSpan] = field(default_factory=list)
    _spans_by_id: dict[int, tuple[object, SourceSpan]] = field(default_factory=dict)

    @property
    def current_span(self) -> SourceSpan | None:
        """Return the currently active source span or compiler-synthesized span (``SYNTHETIC_SOURCE_SPAN``)."""
        return self._stack[-1] if self._stack else None

    @contextmanager
    def push_span(self, span: SourceSpan | None) -> Generator[None]:
        """Push the source span of an HIR statement or expression while lowering it.

        Args:
            span: Source span carried by the node; keeps the outer span unchanged when ``None``.
        """
        if span is not None:
            self._stack.append(span)
        try:
            yield
        finally:
            if span is not None:
                _ = self._stack.pop()

    @contextmanager
    def push_synthetic(self) -> Generator[None]:
        """Push a synthetic marker when emitting compiler-generated RAII destruction or cleanup regions."""
        self._stack.append(SYNTHETIC_SOURCE_SPAN)
        try:
            yield
        finally:
            _ = self._stack.pop()

    def stamp(self, item: object | None) -> None:
        """Record the active span on the target instruction or terminator if it is not yet tagged."""
        active = self.current_span
        if active is None or item is None:
            return
        item_id = id(item)
        if item_id in self._spans_by_id:
            return
        if isinstance(item, _DebugSpannedItem):
            if item.debug_span is not None:
                self._spans_by_id[item_id] = (item, item.debug_span)
                return
            if not _is_frozen_dataclass_instance(item):
                item.debug_span = active
        self._spans_by_id[item_id] = (item, active)

    def span_for(self, item: object | None) -> SourceSpan | None:
        """Query the source or synthetic span associated with any MIR instruction or frozen terminator."""
        if item is None:
            return None
        entry = self._spans_by_id.get(id(item))
        if entry is not None:
            return entry[1]
        if isinstance(item, _DebugSpannedItem):
            return item.debug_span
        return None


class MirInstructionList[InstrT](list[InstrT]):
    """List that automatically attaches the current function debug span when appending or inserting MIR instructions."""

    _tracker: MirDebugLocationTracker | None

    def __init__(
        self,
        items: Iterable[InstrT] = (),
        *,
        tracker: MirDebugLocationTracker | None = None,
    ) -> None:
        super().__init__()
        self._tracker = tracker
        if items:
            self.extend(items)

    def bind_tracker(self, tracker: MirDebugLocationTracker | None) -> None:
        """Bind the debug-span tracker of the owning MIR function."""
        self._tracker = tracker

    def _stamp_item(self, item: InstrT) -> InstrT:
        if self._tracker is not None:
            self._tracker.stamp(item)
        return item

    @override
    def append(self, object: InstrT, /) -> None:
        """Append a single instruction and automatically tag it with the function's active debug span."""
        super().append(self._stamp_item(object))

    @override
    def extend(self, iterable: Iterable[InstrT], /) -> None:
        """Extend with a sequence of instructions and tag each with the function's active debug span."""
        super().extend(self._stamp_item(item) for item in iterable)

    @override
    def insert(self, index: SupportsIndex, object: InstrT, /) -> None:
        """Insert an instruction at the specified index and tag it with the function's active debug span."""
        super().insert(index, self._stamp_item(object))

    @overload
    def __setitem__(self, index: SupportsIndex, value: InstrT, /) -> None: ...

    @overload
    def __setitem__(self, index: slice, value: Iterable[InstrT], /) -> None: ...

    @override
    def __setitem__(
        self,
        index: SupportsIndex | slice,
        value: InstrT | Iterable[InstrT],
        /,
    ) -> None:
        if isinstance(index, slice):
            slice_items = cast(Iterable[InstrT], value)
            super().__setitem__(index, [self._stamp_item(item) for item in slice_items])
        else:
            single_item = cast(InstrT, value)
            super().__setitem__(index, self._stamp_item(single_item))
