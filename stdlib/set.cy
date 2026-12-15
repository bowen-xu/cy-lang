# Thin generic standard-library set backed by precompiled raw_containers cores.
# Inline 32-byte layout: { __elems: ptr[T], __states: ptr[uint8], __len: int64, __cap: int64 }.

from iterators import _StdSetCursor
from iterators import set_iterator
from raw_containers import std_raw_set_copy
from raw_containers import std_raw_set_drop
from raw_containers import std_raw_set_find_slot
from raw_containers import std_raw_set_prepare_insert
from raw_containers import std_raw_set_remove


class set[T: Hashable]:
    """Open-addressed value-semantic generic hash set."""

    __elems: ptr[T]
    __states: ptr[uint8]
    __len: int64
    __cap: int64

    @overload
    def __init__(self):
        self.__elems = ptr[T].null()
        self.__states = ptr[uint8].null()
        self.__len = 0
        self.__cap = 0

    @overload
    def __init__(self, other: cref[set[T]]):
        self.__elems = ptr[T].null()
        self.__states = ptr[uint8].null()
        self.__len = 0
        self.__cap = 0
        r: ref[set[T]] = ref(self)
        hdr: uref = r
        std_raw_set_copy(
            hdr,
            other.__elems.as_uref(),
            other.__states,
            other.__len,
            other.__cap,
            type_desc[T]()
        )

    @const
    def __len__(self) -> int64:
        """Return the number of elements in the set."""
        return self.__len

    def add(self, elem: cref[T]) -> None:
        """Insert elem into the set if not already present."""
        r: ref[set[T]] = ref(self)
        hdr: uref = r
        elem_ptr: uref = ptr[T].from_cref(elem).as_uref()
        encoded: int64 = std_raw_set_prepare_insert(hdr, elem_ptr, type_desc[T]())
        if (encoded & 1) == 1:
            return
        slot: int64 = encoded // 2
        ptr_init[T](self.__elems + slot, elem)
        occ: uint8 = 1
        self.__states[slot] = occ
        self.__len = self.__len + 1

    @const
    def contains(self, elem: cref[T]) -> bool:
        """Return whether elem is a member of the set."""
        elem_ptr: uref = ptr[T].from_cref(elem).as_uref()
        return (
            std_raw_set_find_slot(
                self.__elems.as_uref(), self.__states, self.__cap, elem_ptr, type_desc[T]()
            )
            >= 0
        )

    @const
    def __contains__(self, elem: cref[T]) -> bool:
        return self.contains(elem)

    def remove(self, elem: cref[T]) -> bool:
        """Remove elem from the set and return True if it was present."""
        r: ref[set[T]] = ref(self)
        hdr: uref = r
        elem_ptr: uref = ptr[T].from_cref(elem).as_uref()
        return std_raw_set_remove(hdr, elem_ptr, type_desc[T]())

    @const
    def __iter__(self) -> set_iterator[T]:
        return set_iterator[T](
            self.__elems, self.__states, self.__len, self.__cap, True
        )

    def __iter_take__(self) -> set_iterator[T]:
        elems: ptr[T] = self.__elems
        states: ptr[uint8] = self.__states
        length: int64 = self.__len
        cap: int64 = self.__cap
        self.__elems = ptr[T].null()
        self.__states = ptr[uint8].null()
        self.__len = 0
        self.__cap = 0
        return set_iterator[T](elems, states, length, cap, True, True)

    @const
    def __for_iter__(self) -> _StdSetCursor[T]:
        return _StdSetCursor[T](self.__elems, self.__states, self.__cap)

    def __assign__(self, other: cref[set[T]]) -> None:
        r: ref[set[T]] = ref(self)
        hdr: uref = r
        std_raw_set_copy(
            hdr,
            other.__elems.as_uref(),
            other.__states,
            other.__len,
            other.__cap,
            type_desc[T]()
        )

    def __del__(self) -> None:
        r: ref[set[T]] = ref(self)
        hdr: uref = r
        std_raw_set_drop(hdr, type_desc[T]())
