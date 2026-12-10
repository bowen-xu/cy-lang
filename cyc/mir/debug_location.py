"""MIR 函数与基本块共享的源码调试位置追踪与指令自动标记列表。"""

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
    """声明 dataclass 实例的内部元数据接口。"""

    __dataclass_params__: _DataclassParams


@runtime_checkable
class _DataclassParams(Protocol):
    """声明 dataclass 参数对象上的 frozen 标记。"""

    frozen: bool


def _is_frozen_dataclass_instance(item: object) -> bool:
    if not is_dataclass(item) or isinstance(item, type):
        return False
    if isinstance(item, _DataclassWithParams):
        return item.__dataclass_params__.frozen
    return False


@runtime_checkable
class _DebugSpannedItem(Protocol):
    """声明可承载 ``debug_span`` 的 MIR 指令或终结符协议。"""

    debug_span: SourceSpan | None


@dataclass(slots=True)
class MirDebugLocationTracker:
    """维护单个 MIR 函数 lowering 期间的源码/合成位置栈与指令映射表。"""

    _stack: list[SourceSpan] = field(default_factory=list)
    _spans_by_id: dict[int, tuple[object, SourceSpan]] = field(default_factory=dict)

    @property
    def current_span(self) -> SourceSpan | None:
        """返回当前活跃的源码位置或编译器合成位置（``SYNTHETIC_SOURCE_SPAN``）。"""
        return self._stack[-1] if self._stack else None

    @contextmanager
    def push_span(self, span: SourceSpan | None) -> Generator[None]:
        """在降低某个 HIR 语句或表达式期间压入其源码区间。

        Args:
            span: 节点携带的源码区间；为 ``None`` 时保持当前外层区间不变。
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
        """在发射编译器自动生成的 RAII 析构或 cleanup 区域时压入合成标记。"""
        self._stack.append(SYNTHETIC_SOURCE_SPAN)
        try:
            yield
        finally:
            _ = self._stack.pop()

    def stamp(self, item: object | None) -> None:
        """若目标指令或终结符尚未标记位置，则记录其活跃区间。"""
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
        """查询任意 MIR 指令或冻结终结符关联的源码/合成区间。"""
        if item is None:
            return None
        entry = self._spans_by_id.get(id(item))
        if entry is not None:
            return entry[1]
        if isinstance(item, _DebugSpannedItem):
            return item.debug_span
        return None


class MirInstructionList[InstrT](list[InstrT]):
    """在追加或插入 MIR 指令时自动附带当前函数调试位置的列表。"""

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
        """关联所属 MIR 函数的调试位置追踪器。"""
        self._tracker = tracker

    def _stamp_item(self, item: InstrT) -> InstrT:
        if self._tracker is not None:
            self._tracker.stamp(item)
        return item

    @override
    def append(self, object: InstrT, /) -> None:
        """追加单条指令并自动标记当前函数活跃的调试位置。"""
        super().append(self._stamp_item(object))

    @override
    def extend(self, iterable: Iterable[InstrT], /) -> None:
        """批量追加指令序列并逐项标记当前函数活跃的调试位置。"""
        super().extend(self._stamp_item(item) for item in iterable)

    @override
    def insert(self, index: SupportsIndex, object: InstrT, /) -> None:
        """在指定索引处插入指令并标记当前函数活跃的调试位置。"""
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
