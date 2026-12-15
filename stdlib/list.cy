# Thin generic standard-library list backed by precompiled raw_containers cores.
# Inline 24-byte layout: { __data: ptr[T], __len: int64, __cap: int64 }.

from iterators import _StdListCursor
from iterators import list_iterator
from raw_containers import std_raw_list_concat
from raw_containers import std_raw_list_contains
from raw_containers import std_raw_list_copy
from raw_containers import std_raw_list_drop
from raw_containers import std_raw_list_grow
from raw_containers import std_raw_list_set_slice
from raw_containers import std_raw_list_slice


class list[T]:
    """Dynamically-sized value-semantic generic list."""

    __data: ptr[T]
    __len: int64
    __cap: int64

    @overload
    def __init__(self):
        self.__data = ptr[T].null()
        self.__len = 0
        self.__cap = 0

    @overload
    def __init__(self, other: cref[list[T]]):
        self.__data = ptr[T].null()
        self.__len = 0
        self.__cap = 0
        r: ref[list[T]] = ref(self)
        hdr: uref = r
        std_raw_list_copy(hdr, other.__data.as_uref(), other.__len, type_desc[T]())

    @const
    def __len__(self) -> int64:
        """Return the number of elements in the list."""
        return self.__len

    def __reserve__(self, min_cap: int64) -> None:
        if min_cap > self.__cap:
            r: ref[list[T]] = ref(self)
            hdr: uref = r
            std_raw_list_grow(hdr, min_cap, type_desc[T]())

    def __alloc_append_slot__(self) -> ptr[T]:
        if self.__len == self.__cap:
            r: ref[list[T]] = ref(self)
            hdr: uref = r
            std_raw_list_grow(hdr, self.__len + 1, type_desc[T]())
        return self.__data + self.__len

    def __commit_append_slot__(self) -> None:
        self.__len = self.__len + 1

    def append(self, value: T) -> None:
        """Append a value copy to the end of the list."""
        if self.__len == self.__cap:
            r: ref[list[T]] = ref(self)
            hdr: uref = r
            std_raw_list_grow(hdr, self.__len + 1, type_desc[T]())
        ptr_init[T](self.__data + self.__len, value)
        self.__len = self.__len + 1

    @overload
    def __getitem__(self, index: int64) -> ref[T]:
        if index < 0 or index >= self.__len:
            ptr_trap()
        return (self.__data + index).as_ref()

    @overload
    @const
    def __getitem__(self, index: int64) -> cref[T]:
        if index < 0 or index >= self.__len:
            ptr_trap()
        return (self.__data + index).as_cref()

    @overload
    @const
    def __getitem__(self, s: slice) -> list[T]:
        result = list[T]()
        r: ref[list[T]] = ref(result)
        dst_hdr: uref = r
        step: int64 = s.step if s.has_step else 1
        std_raw_list_slice(
            dst_hdr,
            self.__data.as_uref(),
            self.__len,
            s.start,
            s.stop,
            step,
            s.has_start,
            s.has_stop,
            type_desc[T]()
        )
        return result

    def __setitem__(self, s: slice, repl: cref[list[T]]) -> None:
        r: ref[list[T]] = ref(self)
        hdr: uref = r
        step: int64 = s.step if s.has_step else 1
        std_raw_list_set_slice(
            hdr,
            s.start,
            s.stop,
            step,
            s.has_start,
            s.has_stop,
            repl.__data.as_uref(),
            repl.__len,
            type_desc[T]()
        )

    @const
    def contains(self, value: cref[T]) -> bool:
        """Return whether the list contains an element equal to value."""
        needle: uref = ptr[T].from_cref(value).as_uref()
        return std_raw_list_contains(
            self.__data.as_uref(), self.__len, needle, type_desc[T]()
        )

    @const
    def __contains__(self, value: cref[T]) -> bool:
        return self.contains(value)

    @const
    def __add__(self, other: cref[list[T]]) -> list[T]:
        result = list[T]()
        r: ref[list[T]] = ref(result)
        dst_hdr: uref = r
        std_raw_list_concat(
            dst_hdr,
            self.__data.as_uref(),
            self.__len,
            other.__data.as_uref(),
            other.__len,
            type_desc[T]()
        )
        return result

    @const
    def __iter__(self) -> list_iterator[T]:
        return list_iterator[T](self.__data, self.__len, True)

    def __iter_take__(self) -> list_iterator[T]:
        data: ptr[T] = self.__data
        length: int64 = self.__len
        cap: int64 = self.__cap
        self.__data = ptr[T].null()
        self.__len = 0
        self.__cap = 0
        return list_iterator[T](data, length, cap, True)

    @const
    def __for_iter__(self) -> _StdListCursor[T]:
        return _StdListCursor[T](self.__data, self.__len)

    def __assign__(self, other: cref[list[T]]) -> None:
        r: ref[list[T]] = ref(self)
        hdr: uref = r
        std_raw_list_copy(hdr, other.__data.as_uref(), other.__len, type_desc[T]())

    def __del__(self) -> None:
        r: ref[list[T]] = ref(self)
        hdr: uref = r
        std_raw_list_drop(hdr, type_desc[T]())
