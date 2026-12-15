# Shared-cursor ref-counted iterators for Cy standard-library generic containers.
# Each iterator provides both Python-compatible __next__ (raising StopIteration)
# and the zero-EH fast cursor protocol __next_opt__(out: ptr[Elem]) -> bool.

from raw_containers import std_raw_list_copy, std_raw_list_drop
from raw_containers import std_raw_dict_copy, std_raw_dict_drop
from raw_containers import std_raw_set_copy, std_raw_set_drop


class _ListIterState[T]:
    # Prefix fields (data, len, cap) match RawListHeader (24 bytes) for std_raw_list_*.
    data: ptr[T]
    len: int64
    cap: int64
    index: int64
    refcount: int64
    owns_source: bool


class StdListIterator[T]:
    _state: ptr[_ListIterState[T]]

    @overload
    def __init__(self):
        self._state = ptr[_ListIterState[T]].null()

    @overload
    def __init__(self, src_data: ptr[T], src_len: int64, owns_source: bool):
        st: ptr[_ListIterState[T]] = alloc[_ListIterState[T]](1)
        st().data = ptr[T].null()
        st().len = 0
        st().cap = 0
        st().index = 0
        st().refcount = 1
        st().owns_source = owns_source
        if owns_source:
            try:
                std_raw_list_copy(
                    st.as_uref(),
                    src_data.as_uref(),
                    src_len,
                    type_desc[T]()
                )
            except BaseException:
                dealloc(st)
                raise
        else:
            st().data = src_data
            st().len = src_len
            st().cap = src_len
        self._state = st

    @const
    def __iter__(self) -> StdListIterator[T]:
        return self

    def __next_opt__(self, out: ptr[T]) -> bool:
        if self._state.is_null():
            return False
        idx: int64 = self._state().index
        if idx >= self._state().len:
            return False
        ptr_init[T](out, (self._state().data + idx)())
        self._state().index = idx + 1
        return True

    def __next__(self) -> T:
        if self._state.is_null():
            raise StopIteration()
        idx: int64 = self._state().index
        if idx >= self._state().len:
            raise StopIteration()
        self._state().index = idx + 1
        return (self._state().data + idx)()

    def _release(self):
        if self._state.is_null():
            return
        st: ptr[_ListIterState[T]] = self._state
        self._state = ptr[_ListIterState[T]].null()
        rc: int64 = st().refcount - 1
        st().refcount = rc
        if rc <= 0:
            if st().owns_source:
                try:
                    std_raw_list_drop(st.as_uref(), type_desc[T]())
                except BaseException:
                    dealloc(st)
                    raise
            dealloc(st)

    def __assign__(self, other: cref[StdListIterator[T]]):
        if self._state == other._state:
            return
        self._release()
        self._state = other._state
        if not self._state.is_null():
            self._state().refcount = self._state().refcount + 1

    def __del__(self):
        self._release()


class _DictIterState[K, V]:
    # Prefix fields (keys, values, states, len, cap) match RawDictHeader (40 bytes).
    keys: ptr[K]
    values: ptr[V]
    states: ptr[uint8]
    len: int64
    cap: int64
    index: int64
    refcount: int64
    owns_source: bool

    def _init_from(
        self,
        src_keys: ptr[K],
        src_values: ptr[V],
        src_states: ptr[uint8],
        src_len: int64,
        src_cap: int64,
        owns_source: bool
    ) -> None:
        self.keys = ptr[K].null()
        self.values = ptr[V].null()
        self.states = ptr[uint8].null()
        self.len = 0
        self.cap = 0
        self.index = 0
        self.refcount = 1
        self.owns_source = owns_source
        if owns_source:
            r: ref[_DictIterState[K, V]] = ref(self)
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
        else:
            self.keys = src_keys
            self.values = src_values
            self.states = src_states
            self.len = src_len
            self.cap = src_cap

    def _drop_storage(self) -> None:
        if self.owns_source:
            r: ref[_DictIterState[K, V]] = ref(self)
            hdr: uref = r
            std_raw_dict_drop(hdr, type_desc[K](), type_desc[V]())

    def _next_occupied(self) -> int64:
        if self.states.is_null():
            return self.cap
        idx: int64 = self.index
        while idx < self.cap:
            if self.states[idx] == 1:
                return idx
            idx = idx + 1
        return self.cap


class StdDictKeyIterator[K, V]:
    _state: ptr[_DictIterState[K, V]]

    @overload
    def __init__(self):
        self._state = ptr[_DictIterState[K, V]].null()

    @overload
    def __init__(
        self,
        src_keys: ptr[K],
        src_values: ptr[V],
        src_states: ptr[uint8],
        src_len: int64,
        src_cap: int64,
        owns_source: bool
    ):
        st: ptr[_DictIterState[K, V]] = alloc[_DictIterState[K, V]](1)
        try:
            st()._init_from(src_keys, src_values, src_states, src_len, src_cap, owns_source)
        except BaseException:
            dealloc(st)
            raise
        self._state = st

    @const
    def __iter__(self) -> StdDictKeyIterator[K, V]:
        return self

    def __next_opt__(self, out: ptr[K]) -> bool:
        if self._state.is_null():
            return False
        slot: int64 = self._state()._next_occupied()
        if slot >= self._state().cap:
            self._state().index = self._state().cap
            return False
        ptr_init[K](out, (self._state().keys + slot)())
        self._state().index = slot + 1
        return True

    def __next__(self) -> K:
        if self._state.is_null():
            raise StopIteration()
        slot: int64 = self._state()._next_occupied()
        if slot >= self._state().cap:
            self._state().index = self._state().cap
            raise StopIteration()
        self._state().index = slot + 1
        return (self._state().keys + slot)()

    def __assign__(self, other: cref[StdDictKeyIterator[K, V]]):
        if self._state == other._state:
            return
        old: ptr[_DictIterState[K, V]] = self._state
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

    def __del__(self):
        old: ptr[_DictIterState[K, V]] = self._state
        self._state = ptr[_DictIterState[K, V]].null()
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


class StdDictValueIterator[K, V]:
    _state: ptr[_DictIterState[K, V]]

    @overload
    def __init__(self):
        self._state = ptr[_DictIterState[K, V]].null()

    @overload
    def __init__(
        self,
        src_keys: ptr[K],
        src_values: ptr[V],
        src_states: ptr[uint8],
        src_len: int64,
        src_cap: int64,
        owns_source: bool
    ):
        st: ptr[_DictIterState[K, V]] = alloc[_DictIterState[K, V]](1)
        try:
            st()._init_from(src_keys, src_values, src_states, src_len, src_cap, owns_source)
        except BaseException:
            dealloc(st)
            raise
        self._state = st

    @const
    def __iter__(self) -> StdDictValueIterator[K, V]:
        return self

    def __next_opt__(self, out: ptr[V]) -> bool:
        if self._state.is_null():
            return False
        slot: int64 = self._state()._next_occupied()
        if slot >= self._state().cap:
            self._state().index = self._state().cap
            return False
        ptr_init[V](out, (self._state().values + slot)())
        self._state().index = slot + 1
        return True

    def __next__(self) -> V:
        if self._state.is_null():
            raise StopIteration()
        slot: int64 = self._state()._next_occupied()
        if slot >= self._state().cap:
            self._state().index = self._state().cap
            raise StopIteration()
        self._state().index = slot + 1
        return (self._state().values + slot)()

    def __assign__(self, other: cref[StdDictValueIterator[K, V]]):
        if self._state == other._state:
            return
        old: ptr[_DictIterState[K, V]] = self._state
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

    def __del__(self):
        old: ptr[_DictIterState[K, V]] = self._state
        self._state = ptr[_DictIterState[K, V]].null()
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


class StdDictItemIterator[K, V]:
    _state: ptr[_DictIterState[K, V]]

    @overload
    def __init__(self):
        self._state = ptr[_DictIterState[K, V]].null()

    @overload
    def __init__(
        self,
        src_keys: ptr[K],
        src_values: ptr[V],
        src_states: ptr[uint8],
        src_len: int64,
        src_cap: int64,
        owns_source: bool
    ):
        st: ptr[_DictIterState[K, V]] = alloc[_DictIterState[K, V]](1)
        try:
            st()._init_from(src_keys, src_values, src_states, src_len, src_cap, owns_source)
        except BaseException:
            dealloc(st)
            raise
        self._state = st

    @const
    def __iter__(self) -> StdDictItemIterator[K, V]:
        return self

    def __next_opt__(self, out: ptr[tuple[K, V]]) -> bool:
        if self._state.is_null():
            return False
        slot: int64 = self._state()._next_occupied()
        if slot >= self._state().cap:
            self._state().index = self._state().cap
            return False
        pair: tuple[K, V] = ((self._state().keys + slot)(), (self._state().values + slot)())
        ptr_init[tuple[K, V]](out, pair)
        self._state().index = slot + 1
        return True

    def __next__(self) -> tuple[K, V]:
        if self._state.is_null():
            raise StopIteration()
        slot: int64 = self._state()._next_occupied()
        if slot >= self._state().cap:
            self._state().index = self._state().cap
            raise StopIteration()
        self._state().index = slot + 1
        return ((self._state().keys + slot)(), (self._state().values + slot)())

    def __assign__(self, other: cref[StdDictItemIterator[K, V]]):
        if self._state == other._state:
            return
        old: ptr[_DictIterState[K, V]] = self._state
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

    def __del__(self):
        old: ptr[_DictIterState[K, V]] = self._state
        self._state = ptr[_DictIterState[K, V]].null()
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


class _SetIterState[T]:
    # Prefix fields (elems, states, len, cap) match RawSetHeader (32 bytes).
    elems: ptr[T]
    states: ptr[uint8]
    len: int64
    cap: int64
    index: int64
    refcount: int64
    owns_source: bool

    def _next_occupied(self) -> int64:
        if self.states.is_null():
            return self.cap
        idx: int64 = self.index
        while idx < self.cap:
            if self.states[idx] == 1:
                return idx
            idx = idx + 1
        return self.cap


class StdSetIterator[T]:
    _state: ptr[_SetIterState[T]]

    @overload
    def __init__(self):
        self._state = ptr[_SetIterState[T]].null()

    @overload
    def __init__(
        self,
        src_elems: ptr[T],
        src_states: ptr[uint8],
        src_len: int64,
        src_cap: int64,
        owns_source: bool
    ):
        st: ptr[_SetIterState[T]] = alloc[_SetIterState[T]](1)
        st().elems = ptr[T].null()
        st().states = ptr[uint8].null()
        st().len = 0
        st().cap = 0
        st().index = 0
        st().refcount = 1
        st().owns_source = owns_source
        if owns_source:
            try:
                std_raw_set_copy(
                    st.as_uref(),
                    src_elems.as_uref(),
                    src_states,
                    src_len,
                    src_cap,
                    type_desc[T]()
                )
            except BaseException:
                dealloc(st)
                raise
        else:
            st().elems = src_elems
            st().states = src_states
            st().len = src_len
            st().cap = src_cap
        self._state = st

    @const
    def __iter__(self) -> StdSetIterator[T]:
        return self

    def __next_opt__(self, out: ptr[T]) -> bool:
        if self._state.is_null():
            return False
        slot: int64 = self._state()._next_occupied()
        if slot >= self._state().cap:
            self._state().index = self._state().cap
            return False
        ptr_init[T](out, (self._state().elems + slot)())
        self._state().index = slot + 1
        return True

    def __next__(self) -> T:
        if self._state.is_null():
            raise StopIteration()
        slot: int64 = self._state()._next_occupied()
        if slot >= self._state().cap:
            self._state().index = self._state().cap
            raise StopIteration()
        self._state().index = slot + 1
        return (self._state().elems + slot)()

    def _release(self):
        if self._state.is_null():
            return
        st: ptr[_SetIterState[T]] = self._state
        self._state = ptr[_SetIterState[T]].null()
        rc: int64 = st().refcount - 1
        st().refcount = rc
        if rc <= 0:
            if st().owns_source:
                try:
                    std_raw_set_drop(st.as_uref(), type_desc[T]())
                except BaseException:
                    dealloc(st)
                    raise
            dealloc(st)

    def __assign__(self, other: cref[StdSetIterator[T]]):
        if self._state == other._state:
            return
        self._release()
        self._state = other._state
        if not self._state.is_null():
            self._state().refcount = self._state().refcount + 1

    def __del__(self):
        self._release()
