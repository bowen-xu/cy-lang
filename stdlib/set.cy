# Thin generic standard-library set backed by precompiled raw_containers cores.
# Inline 32-byte layout: { elems: ptr[T], states: ptr[uint8], len: int64, cap: int64 }.

from iterators import StdSetIterator
from raw_containers import std_raw_set_copy
from raw_containers import std_raw_set_drop
from raw_containers import std_raw_set_find_slot
from raw_containers import std_raw_set_prepare_insert
from raw_containers import std_raw_set_remove


class StdSet[T]:
    elems: ptr[T]
    states: ptr[uint8]
    len: int64
    cap: int64

    def __init__(self):
        self.elems = ptr[T].null()
        self.states = ptr[uint8].null()
        self.len = 0
        self.cap = 0

    @const
    def __len__(self) -> int64:
        return self.len

    def add(self, elem: T) -> None:
        r: ref[StdSet[T]] = ref(self)
        hdr: uref = r
        re: ref[T] = ref(elem)
        elem_ptr: uref = re
        encoded: int64 = std_raw_set_prepare_insert(hdr, elem_ptr, type_desc[T]())
        if (encoded & 1) == 1:
            return
        slot: int64 = encoded // 2
        ptr_init[T](self.elems + slot, elem)
        occ: uint8 = 1
        self.states[slot] = occ
        self.len = self.len + 1

    @const
    def contains(self, elem: T) -> bool:
        re: ref[T] = ref(elem)
        elem_ptr: uref = re
        return (
            std_raw_set_find_slot(
                self.elems.as_uref(), self.states, self.cap, elem_ptr, type_desc[T]()
            )
            >= 0
        )

    @const
    def __contains__(self, elem: cref[T]) -> bool:
        copied: T = elem
        return self.contains(copied)

    def remove(self, elem: T) -> bool:
        r: ref[StdSet[T]] = ref(self)
        hdr: uref = r
        re: ref[T] = ref(elem)
        elem_ptr: uref = re
        return std_raw_set_remove(hdr, elem_ptr, type_desc[T]())

    @const
    def __iter__(self) -> StdSetIterator[T]:
        return StdSetIterator[T](
            self.elems, self.states, self.len, self.cap, True
        )

    def __assign__(self, other: cref[StdSet[T]]) -> None:
        r: ref[StdSet[T]] = ref(self)
        hdr: uref = r
        std_raw_set_copy(
            hdr,
            other.elems.as_uref(),
            other.states,
            other.len,
            other.cap,
            type_desc[T]()
        )

    def __del__(self) -> None:
        r: ref[StdSet[T]] = ref(self)
        hdr: uref = r
        std_raw_set_drop(hdr, type_desc[T]())
