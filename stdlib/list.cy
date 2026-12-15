# Thin generic standard-library list backed by precompiled raw_containers cores.
# Inline 24-byte layout: { data: ptr[T], len: int64, cap: int64 }.

from iterators import StdListIterator
from raw_containers import std_raw_list_concat
from raw_containers import std_raw_list_contains
from raw_containers import std_raw_list_copy
from raw_containers import std_raw_list_drop
from raw_containers import std_raw_list_grow
from raw_containers import std_raw_list_set_slice
from raw_containers import std_raw_list_slice


class StdList[T]:
    data: ptr[T]
    len: int64
    cap: int64

    def __init__(self):
        self.data = ptr[T].null()
        self.len = 0
        self.cap = 0

    @const
    def __len__(self) -> int64:
        return self.len

    def reserve(self, min_cap: int64) -> None:
        if min_cap > self.cap:
            r: ref[StdList[T]] = ref(self)
            hdr: uref = r
            std_raw_list_grow(hdr, min_cap, type_desc[T]())

    def append(self, value: T) -> None:
        if self.len == self.cap:
            r: ref[StdList[T]] = ref(self)
            hdr: uref = r
            std_raw_list_grow(hdr, self.len + 1, type_desc[T]())
        ptr_init[T](self.data + self.len, value)
        self.len = self.len + 1

    @overload
    def __getitem__(self, index: int64) -> ref[T]:
        if index < 0 or index >= self.len:
            ptr_trap()
        return (self.data + index).as_ref()

    @overload
    @const
    def __getitem__(self, index: int64) -> cref[T]:
        if index < 0 or index >= self.len:
            ptr_trap()
        return (self.data + index).as_cref()

    @overload
    @const
    def __getitem__(self, s: slice) -> StdList[T]:
        result = StdList[T]()
        r: ref[StdList[T]] = ref(result)
        dst_hdr: uref = r
        step: int64 = s.step if s.has_step else 1
        std_raw_list_slice(
            dst_hdr,
            self.data.as_uref(),
            self.len,
            s.start,
            s.stop,
            step,
            s.has_start,
            s.has_stop,
            type_desc[T]()
        )
        return result

    @overload
    def __setitem__(self, index: int64, value: T) -> None:
        if index < 0 or index >= self.len:
            ptr_trap()
        (self.data + index)() = value

    @overload
    def __setitem__(self, s: slice, repl: cref[StdList[T]]) -> None:
        r: ref[StdList[T]] = ref(self)
        hdr: uref = r
        step: int64 = s.step if s.has_step else 1
        std_raw_list_set_slice(
            hdr,
            s.start,
            s.stop,
            step,
            s.has_start,
            s.has_stop,
            repl.data.as_uref(),
            repl.len,
            type_desc[T]()
        )

    @const
    def contains(self, value: T) -> bool:
        rv: ref[T] = ref(value)
        needle: uref = rv
        return std_raw_list_contains(self.data.as_uref(), self.len, needle, type_desc[T]())

    @const
    def __contains__(self, value: cref[T]) -> bool:
        copied: T = value
        return self.contains(copied)

    @const
    def __add__(self, other: cref[StdList[T]]) -> StdList[T]:
        result = StdList[T]()
        r: ref[StdList[T]] = ref(result)
        dst_hdr: uref = r
        std_raw_list_concat(
            dst_hdr,
            self.data.as_uref(),
            self.len,
            other.data.as_uref(),
            other.len,
            type_desc[T]()
        )
        return result

    @const
    def __iter__(self) -> StdListIterator[T]:
        return StdListIterator[T](self.data, self.len, True)

    def __assign__(self, other: cref[StdList[T]]) -> None:
        r: ref[StdList[T]] = ref(self)
        hdr: uref = r
        std_raw_list_copy(hdr, other.data.as_uref(), other.len, type_desc[T]())

    def __del__(self) -> None:
        r: ref[StdList[T]] = ref(self)
        hdr: uref = r
        std_raw_list_drop(hdr, type_desc[T]())
