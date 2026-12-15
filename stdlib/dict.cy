# Thin generic standard-library dict and views backed by precompiled raw_containers cores.
# Inline 40-byte layout: { keys: ptr[K], values: ptr[V], states: ptr[uint8], len: int64, cap: int64 }.

from iterators import StdDictItemIterator
from iterators import StdDictKeyIterator
from iterators import StdDictValueIterator
from raw_containers import std_raw_dict_copy
from raw_containers import std_raw_dict_drop
from raw_containers import std_raw_dict_find_slot
from raw_containers import std_raw_dict_prepare_insert
from raw_containers import std_raw_dict_remove


class _DictViewState[K, V]:
    # Prefix fields (keys, values, states, len, cap) match RawDictHeader (40 bytes).
    keys: ptr[K]
    values: ptr[V]
    states: ptr[uint8]
    len: int64
    cap: int64
    refcount: int64

    def _init_from(
        self,
        src_keys: ptr[K],
        src_values: ptr[V],
        src_states: ptr[uint8],
        src_len: int64,
        src_cap: int64
    ) -> None:
        self.keys = ptr[K].null()
        self.values = ptr[V].null()
        self.states = ptr[uint8].null()
        self.len = 0
        self.cap = 0
        self.refcount = 1
        r: ref[_DictViewState[K, V]] = ref(self)
        hdr: uref = r
        std_raw_dict_copy(
            hdr,
            src_keys.as_uref(),
            src_values.as_uref(),
            src_states,
            src_len,
            src_cap,
            type_desc[K](),
            type_desc[V]()
        )

    def _drop_storage(self) -> None:
        r: ref[_DictViewState[K, V]] = ref(self)
        hdr: uref = r
        std_raw_dict_drop(hdr, type_desc[K](), type_desc[V]())


class StdDictValues[K, V]:
    _state: ptr[_DictViewState[K, V]]

    @overload
    def __init__(self):
        self._state = ptr[_DictViewState[K, V]].null()

    @overload
    def __init__(
        self,
        src_keys: ptr[K],
        src_values: ptr[V],
        src_states: ptr[uint8],
        src_len: int64,
        src_cap: int64
    ):
        st: ptr[_DictViewState[K, V]] = alloc[_DictViewState[K, V]](1)
        try:
            st()._init_from(src_keys, src_values, src_states, src_len, src_cap)
        except BaseException:
            dealloc(st)
            raise
        self._state = st

    @const
    def __len__(self) -> int64:
        if self._state.is_null():
            return 0
        return self._state().len

    @const
    def contains(self, value: V) -> bool:
        if self._state.is_null():
            return False
        rv: ref[V] = ref(value)
        needle: uref = rv
        val_desc: uref = type_desc[V]()
        cap: int64 = self._state().cap
        i: int64 = 0
        while i < cap:
            if self._state().states[i] == 1:
                if type_desc_eq(val_desc, (self._state().values + i).as_uref(), needle):
                    return True
            i = i + 1
        return False

    @const
    def __contains__(self, value: cref[V]) -> bool:
        copied: V = value
        return self.contains(copied)

    @const
    def __iter__(self) -> StdDictValueIterator[K, V]:
        if self._state.is_null():
            return StdDictValueIterator[K, V]()
        return StdDictValueIterator[K, V](
            self._state().keys,
            self._state().values,
            self._state().states,
            self._state().len,
            self._state().cap,
            True
        )

    def __assign__(self, other: cref[StdDictValues[K, V]]) -> None:
        if self._state == other._state:
            return
        old: ptr[_DictViewState[K, V]] = self._state
        self._state = other._state
        if not self._state.is_null():
            self._state().refcount = self._state().refcount + 1
        if not old.is_null():
            rc: int64 = old().refcount - 1
            old().refcount = rc
            if rc <= 0:
                try:
                    old()._drop_storage()
                except BaseException:
                    dealloc(old)
                    raise
                dealloc(old)

    def __del__(self) -> None:
        old: ptr[_DictViewState[K, V]] = self._state
        self._state = ptr[_DictViewState[K, V]].null()
        if not old.is_null():
            rc: int64 = old().refcount - 1
            old().refcount = rc
            if rc <= 0:
                try:
                    old()._drop_storage()
                except BaseException:
                    dealloc(old)
                    raise
                dealloc(old)


class StdDictItems[K, V]:
    _state: ptr[_DictViewState[K, V]]

    @overload
    def __init__(self):
        self._state = ptr[_DictViewState[K, V]].null()

    @overload
    def __init__(
        self,
        src_keys: ptr[K],
        src_values: ptr[V],
        src_states: ptr[uint8],
        src_len: int64,
        src_cap: int64
    ):
        st: ptr[_DictViewState[K, V]] = alloc[_DictViewState[K, V]](1)
        try:
            st()._init_from(src_keys, src_values, src_states, src_len, src_cap)
        except BaseException:
            dealloc(st)
            raise
        self._state = st

    @const
    def __len__(self) -> int64:
        if self._state.is_null():
            return 0
        return self._state().len

    @const
    def contains(self, item: tuple[K, V]) -> bool:
        if self._state.is_null():
            return False
        k: K = item[0]
        v: V = item[1]
        rk: ref[K] = ref(k)
        key_ptr: uref = rk
        slot: int64 = std_raw_dict_find_slot(
            self._state().keys.as_uref(),
            self._state().states,
            self._state().cap,
            key_ptr,
            type_desc[K]()
        )
        if slot < 0:
            return False
        rv: ref[V] = ref(v)
        val_ptr: uref = rv
        return type_desc_eq(type_desc[V](), (self._state().values + slot).as_uref(), val_ptr)

    @const
    def __contains__(self, item: cref[tuple[K, V]]) -> bool:
        copied: tuple[K, V] = item
        return self.contains(copied)

    @const
    def __iter__(self) -> StdDictItemIterator[K, V]:
        if self._state.is_null():
            return StdDictItemIterator[K, V]()
        return StdDictItemIterator[K, V](
            self._state().keys,
            self._state().values,
            self._state().states,
            self._state().len,
            self._state().cap,
            True
        )

    def __assign__(self, other: cref[StdDictItems[K, V]]) -> None:
        if self._state == other._state:
            return
        old: ptr[_DictViewState[K, V]] = self._state
        self._state = other._state
        if not self._state.is_null():
            self._state().refcount = self._state().refcount + 1
        if not old.is_null():
            rc: int64 = old().refcount - 1
            old().refcount = rc
            if rc <= 0:
                try:
                    old()._drop_storage()
                except BaseException:
                    dealloc(old)
                    raise
                dealloc(old)

    def __del__(self) -> None:
        old: ptr[_DictViewState[K, V]] = self._state
        self._state = ptr[_DictViewState[K, V]].null()
        if not old.is_null():
            rc: int64 = old().refcount - 1
            old().refcount = rc
            if rc <= 0:
                try:
                    old()._drop_storage()
                except BaseException:
                    dealloc(old)
                    raise
                dealloc(old)


class StdDict[K, V]:
    keys: ptr[K]
    values: ptr[V]
    states: ptr[uint8]
    len: int64
    cap: int64

    def __init__(self):
        self.keys = ptr[K].null()
        self.values = ptr[V].null()
        self.states = ptr[uint8].null()
        self.len = 0
        self.cap = 0

    @const
    def __len__(self) -> int64:
        return self.len

    @overload
    def __getitem__(self, key: K) -> ref[V]:
        rk: ref[K] = ref(key)
        key_ptr: uref = rk
        slot: int64 = std_raw_dict_find_slot(
            self.keys.as_uref(), self.states, self.cap, key_ptr, type_desc[K]()
        )
        if slot < 0:
            ptr_trap()
        return (self.values + slot).as_ref()

    @overload
    @const
    def __getitem__(self, key: K) -> cref[V]:
        rk: ref[K] = ref(key)
        key_ptr: uref = rk
        slot: int64 = std_raw_dict_find_slot(
            self.keys.as_uref(), self.states, self.cap, key_ptr, type_desc[K]()
        )
        if slot < 0:
            ptr_trap()
        return (self.values + slot).as_cref()

    def __setitem__(self, key: K, value: V) -> None:
        r: ref[StdDict[K, V]] = ref(self)
        hdr: uref = r
        rk: ref[K] = ref(key)
        key_ptr: uref = rk
        encoded: int64 = std_raw_dict_prepare_insert(
            hdr, key_ptr, type_desc[K](), sizeof[V]()
        )
        slot: int64 = encoded // 2
        if (encoded & 1) == 1:
            (self.values + slot)() = value
            return
        ptr_init[K](self.keys + slot, key)
        try:
            ptr_init[V](self.values + slot, value)
        except BaseException:
            ptr_destroy[K](self.keys + slot)
            raise
        occ: uint8 = 1
        self.states[slot] = occ
        self.len = self.len + 1

    @const
    def contains(self, key: K) -> bool:
        rk: ref[K] = ref(key)
        key_ptr: uref = rk
        return (
            std_raw_dict_find_slot(
                self.keys.as_uref(), self.states, self.cap, key_ptr, type_desc[K]()
            )
            >= 0
        )

    @const
    def __contains__(self, key: cref[K]) -> bool:
        copied: K = key
        return self.contains(copied)

    def remove(self, key: K) -> bool:
        r: ref[StdDict[K, V]] = ref(self)
        hdr: uref = r
        rk: ref[K] = ref(key)
        key_ptr: uref = rk
        return std_raw_dict_remove(hdr, key_ptr, type_desc[K](), type_desc[V]())

    @const
    def __iter__(self) -> StdDictKeyIterator[K, V]:
        return StdDictKeyIterator[K, V](
            self.keys, self.values, self.states, self.len, self.cap, True
        )

    @const
    def values(self) -> StdDictValues[K, V]:
        return StdDictValues[K, V](
            self.keys, self.values, self.states, self.len, self.cap
        )

    @const
    def items(self) -> StdDictItems[K, V]:
        return StdDictItems[K, V](
            self.keys, self.values, self.states, self.len, self.cap
        )

    def __assign__(self, other: cref[StdDict[K, V]]) -> None:
        r: ref[StdDict[K, V]] = ref(self)
        hdr: uref = r
        std_raw_dict_copy(
            hdr,
            other.keys.as_uref(),
            other.values.as_uref(),
            other.states,
            other.len,
            other.cap,
            type_desc[K](),
            type_desc[V]()
        )

    def __del__(self) -> None:
        r: ref[StdDict[K, V]] = ref(self)
        hdr: uref = r
        std_raw_dict_drop(hdr, type_desc[K](), type_desc[V]())
