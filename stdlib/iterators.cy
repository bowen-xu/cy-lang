# Zero-alloc borrowed for-loop cursors and shared-cursor ref-counted iterators
# for Cy standard-library generic containers.
# Each public iterator provides both Python-compatible __next__ (raising StopIteration)
# and the zero-EH fast cursor protocol __next_opt__(out: ptr[Elem]) -> bool.

from raw_containers import std_raw_list_copy, std_raw_list_drop
from raw_containers import std_raw_dict_copy, std_raw_dict_drop
from raw_containers import std_raw_set_copy, std_raw_set_drop


class _StdListCursor[T]:
    __data: ptr[T]
    __len: int64
    __index: int64

    def __init__(self, data: ptr[T], length: int64):
        self.__data = data
        self.__len = length
        self.__index = 0

    def __next_opt__(self, out: ptr[T]) -> bool:
        idx: int64 = self.__index
        if idx >= self.__len:
            return False
        ptr_init[T](out, (self.__data + idx)())
        self.__index = idx + 1
        return True


class _StdListIterState[T]:
    # Prefix fields (__data, __len, __cap) match _RawListHeader (24 bytes) for std_raw_list_*.
    __data: ptr[T]
    __len: int64
    __cap: int64
    __index: int64
    __refcount: int64
    __owns_source: bool


class list_iterator[T]:
    """Shared-cursor iterator over a list[T]."""

    __state: ptr[_StdListIterState[T]]

    @overload
    def __init__(self):
        self.__state = ptr[_StdListIterState[T]].null()

    @overload
    def __init__(self, src_data: ptr[T], src_len: int64, src_cap: int64, take_ownership: bool):
        st: ptr[_StdListIterState[T]] = alloc[_StdListIterState[T]](1)
        st().__data = src_data
        st().__len = src_len
        st().__cap = src_cap
        st().__index = 0
        st().__refcount = 1
        st().__owns_source = take_ownership
        self.__state = st

    @overload
    def __init__(self, src_data: ptr[T], src_len: int64, owns_source: bool):
        st: ptr[_StdListIterState[T]] = alloc[_StdListIterState[T]](1)
        st().__data = ptr[T].null()
        st().__len = 0
        st().__cap = 0
        st().__index = 0
        st().__refcount = 1
        st().__owns_source = owns_source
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
            st().__data = src_data
            st().__len = src_len
            st().__cap = src_len
        self.__state = st

    @const
    def __iter__(self) -> list_iterator[T]:
        return self

    def __next_opt__(self, out: ptr[T]) -> bool:
        if self.__state.is_null():
            return False
        idx: int64 = self.__state().__index
        if idx >= self.__state().__len:
            return False
        ptr_init[T](out, (self.__state().__data + idx)())
        self.__state().__index = idx + 1
        return True

    def __next__(self) -> T:
        if self.__state.is_null():
            raise StopIteration()
        idx: int64 = self.__state().__index
        if idx >= self.__state().__len:
            raise StopIteration()
        self.__state().__index = idx + 1
        return (self.__state().__data + idx)()

    def __release__(self) -> None:
        if self.__state.is_null():
            return
        st: ptr[_StdListIterState[T]] = self.__state
        self.__state = ptr[_StdListIterState[T]].null()
        rc: int64 = st().__refcount - 1
        st().__refcount = rc
        if rc <= 0:
            if st().__owns_source:
                try:
                    std_raw_list_drop(st.as_uref(), type_desc[T]())
                except BaseException:
                    dealloc(st)
                    raise
            dealloc(st)

    def __assign__(self, other: cref[list_iterator[T]]) -> None:
        if self.__state == other.__state:
            return
        self.__release__()
        self.__state = other.__state
        if not self.__state.is_null():
            self.__state().__refcount = self.__state().__refcount + 1

    def __del__(self) -> None:
        self.__release__()


class _StdDictKeyCursor[K, V]:
    __keys: ptr[K]
    __states: ptr[uint8]
    __cap: int64
    __index: int64

    def __init__(self, keys: ptr[K], states: ptr[uint8], cap: int64):
        self.__keys = keys
        self.__states = states
        self.__cap = cap
        self.__index = 0

    def __next_opt__(self, out: ptr[K]) -> bool:
        if self.__states.is_null():
            return False
        idx: int64 = self.__index
        while idx < self.__cap:
            if self.__states[idx] == 1:
                ptr_init[K](out, (self.__keys + idx)())
                self.__index = idx + 1
                return True
            idx = idx + 1
        self.__index = self.__cap
        return False


class _StdDictValueCursor[K, V]:
    __values: ptr[V]
    __states: ptr[uint8]
    __cap: int64
    __index: int64

    def __init__(self, values: ptr[V], states: ptr[uint8], cap: int64):
        self.__values = values
        self.__states = states
        self.__cap = cap
        self.__index = 0

    def __next_opt__(self, out: ptr[V]) -> bool:
        if self.__states.is_null():
            return False
        idx: int64 = self.__index
        while idx < self.__cap:
            if self.__states[idx] == 1:
                ptr_init[V](out, (self.__values + idx)())
                self.__index = idx + 1
                return True
            idx = idx + 1
        self.__index = self.__cap
        return False


class _StdDictItemCursor[K, V]:
    __keys: ptr[K]
    __values: ptr[V]
    __states: ptr[uint8]
    __cap: int64
    __index: int64

    def __init__(
        self,
        keys: ptr[K],
        values: ptr[V],
        states: ptr[uint8],
        cap: int64
    ):
        self.__keys = keys
        self.__values = values
        self.__states = states
        self.__cap = cap
        self.__index = 0

    def __next_opt__(self, out: ptr[tuple[K, V]]) -> bool:
        if self.__states.is_null():
            return False
        idx: int64 = self.__index
        while idx < self.__cap:
            if self.__states[idx] == 1:
                ptr_init[tuple[K, V]](
                    out, ((self.__keys + idx)(), (self.__values + idx)())
                )
                self.__index = idx + 1
                return True
            idx = idx + 1
        self.__index = self.__cap
        return False


class _StdDictViewState[K, V]:
    # Prefix fields (__keys, __values, __states, __len, __cap) match _RawDictHeader (40 bytes).
    __keys: ptr[K]
    __values: ptr[V]
    __states: ptr[uint8]
    __len: int64
    __cap: int64
    __refcount: int64

    def __init_from__(
        self,
        src_keys: ptr[K],
        src_values: ptr[V],
        src_states: ptr[uint8],
        src_len: int64,
        src_cap: int64
    ) -> None:
        self.__keys = ptr[K].null()
        self.__values = ptr[V].null()
        self.__states = ptr[uint8].null()
        self.__len = 0
        self.__cap = 0
        self.__refcount = 1
        r: ref[_StdDictViewState[K, V]] = ref(self)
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

    def __init_take__(
        self,
        src_keys: ptr[K],
        src_values: ptr[V],
        src_states: ptr[uint8],
        src_len: int64,
        src_cap: int64
    ) -> None:
        self.__keys = src_keys
        self.__values = src_values
        self.__states = src_states
        self.__len = src_len
        self.__cap = src_cap
        self.__refcount = 1

    def __drop_storage__(self) -> None:
        r: ref[_StdDictViewState[K, V]] = ref(self)
        hdr: uref = r
        std_raw_dict_drop(hdr, type_desc[K](), type_desc[V]())

    def __next_occupied__(self, start_idx: int64) -> int64:
        if self.__states.is_null():
            return self.__cap
        idx: int64 = start_idx
        while idx < self.__cap:
            if self.__states[idx] == 1:
                return idx
            idx = idx + 1
        return self.__cap


class _StdDictViewIterState[K, V]:
    __view: ptr[_StdDictViewState[K, V]]
    __index: int64
    __refcount: int64

    def __release_view__(self) -> None:
        old: ptr[_StdDictViewState[K, V]] = self.__view
        self.__view = ptr[_StdDictViewState[K, V]].null()
        if not old.is_null():
            rc: int64 = old().__refcount - 1
            old().__refcount = rc
            if rc <= 0:
                try:
                    old().__drop_storage__()
                except BaseException:
                    dealloc(old)
                    raise
                dealloc(old)


class dict_key_iterator[K, V]:
    """Shared-cursor iterator over the keys of a dict[K, V]."""

    __state: ptr[_StdDictViewIterState[K, V]]

    @overload
    def __init__(self):
        self.__state = ptr[_StdDictViewIterState[K, V]].null()

    @overload
    def __init__(
        self,
        src_keys: ptr[K],
        src_values: ptr[V],
        src_states: ptr[uint8],
        src_len: int64,
        src_cap: int64,
        take_ownership: bool
    ):
        view: ptr[_StdDictViewState[K, V]] = alloc[_StdDictViewState[K, V]](1)
        view().__init_take__(src_keys, src_values, src_states, src_len, src_cap)
        st: ptr[_StdDictViewIterState[K, V]] = alloc[_StdDictViewIterState[K, V]](1)
        st().__view = view
        st().__index = 0
        st().__refcount = 1
        self.__state = st

    @overload
    def __init__(
        self,
        src_keys: ptr[K],
        src_values: ptr[V],
        src_states: ptr[uint8],
        src_len: int64,
        src_cap: int64
    ):
        view: ptr[_StdDictViewState[K, V]] = alloc[_StdDictViewState[K, V]](1)
        try:
            view().__init_from__(src_keys, src_values, src_states, src_len, src_cap)
        except BaseException:
            dealloc(view)
            raise
        st: ptr[_StdDictViewIterState[K, V]] = alloc[_StdDictViewIterState[K, V]](1)
        st().__view = view
        st().__index = 0
        st().__refcount = 1
        self.__state = st

    @const
    def __iter__(self) -> dict_key_iterator[K, V]:
        return self

    def __next_opt__(self, out: ptr[K]) -> bool:
        if self.__state.is_null():
            return False
        view: ptr[_StdDictViewState[K, V]] = self.__state().__view
        if view.is_null():
            return False
        slot: int64 = view().__next_occupied__(self.__state().__index)
        if slot >= view().__cap:
            self.__state().__index = view().__cap
            return False
        ptr_init[K](out, (view().__keys + slot)())
        self.__state().__index = slot + 1
        return True

    def __next__(self) -> K:
        if self.__state.is_null():
            raise StopIteration()
        view: ptr[_StdDictViewState[K, V]] = self.__state().__view
        if view.is_null():
            raise StopIteration()
        slot: int64 = view().__next_occupied__(self.__state().__index)
        if slot >= view().__cap:
            self.__state().__index = view().__cap
            raise StopIteration()
        self.__state().__index = slot + 1
        return (view().__keys + slot)()

    def __release__(self) -> None:
        old: ptr[_StdDictViewIterState[K, V]] = self.__state
        self.__state = ptr[_StdDictViewIterState[K, V]].null()
        if not old.is_null():
            rc: int64 = old().__refcount - 1
            old().__refcount = rc
            if rc <= 0:
                try:
                    old().__release_view__()
                except BaseException:
                    dealloc(old)
                    raise
                dealloc(old)

    def __assign__(self, other: cref[dict_key_iterator[K, V]]) -> None:
        if self.__state == other.__state:
            return
        self.__release__()
        self.__state = other.__state
        if not self.__state.is_null():
            self.__state().__refcount = self.__state().__refcount + 1

    def __del__(self) -> None:
        self.__release__()


class dict_value_iterator[K, V]:
    """Shared-cursor iterator over the values of a dict[K, V]."""

    __state: ptr[_StdDictViewIterState[K, V]]

    @overload
    def __init__(self):
        self.__state = ptr[_StdDictViewIterState[K, V]].null()

    @overload
    def __init__(self, shared_view: ptr[_StdDictViewState[K, V]]):
        if shared_view.is_null():
            self.__state = ptr[_StdDictViewIterState[K, V]].null()
            return
        shared_view().__refcount = shared_view().__refcount + 1
        st: ptr[_StdDictViewIterState[K, V]] = alloc[_StdDictViewIterState[K, V]](1)
        st().__view = shared_view
        st().__index = 0
        st().__refcount = 1
        self.__state = st

    @const
    def __iter__(self) -> dict_value_iterator[K, V]:
        return self

    def __next_opt__(self, out: ptr[V]) -> bool:
        if self.__state.is_null():
            return False
        view: ptr[_StdDictViewState[K, V]] = self.__state().__view
        if view.is_null():
            return False
        slot: int64 = view().__next_occupied__(self.__state().__index)
        if slot >= view().__cap:
            self.__state().__index = view().__cap
            return False
        ptr_init[V](out, (view().__values + slot)())
        self.__state().__index = slot + 1
        return True

    def __next__(self) -> V:
        if self.__state.is_null():
            raise StopIteration()
        view: ptr[_StdDictViewState[K, V]] = self.__state().__view
        if view.is_null():
            raise StopIteration()
        slot: int64 = view().__next_occupied__(self.__state().__index)
        if slot >= view().__cap:
            self.__state().__index = view().__cap
            raise StopIteration()
        self.__state().__index = slot + 1
        return (view().__values + slot)()

    def __release__(self) -> None:
        old: ptr[_StdDictViewIterState[K, V]] = self.__state
        self.__state = ptr[_StdDictViewIterState[K, V]].null()
        if not old.is_null():
            rc: int64 = old().__refcount - 1
            old().__refcount = rc
            if rc <= 0:
                try:
                    old().__release_view__()
                except BaseException:
                    dealloc(old)
                    raise
                dealloc(old)

    def __assign__(self, other: cref[dict_value_iterator[K, V]]) -> None:
        if self.__state == other.__state:
            return
        self.__release__()
        self.__state = other.__state
        if not self.__state.is_null():
            self.__state().__refcount = self.__state().__refcount + 1

    def __del__(self) -> None:
        self.__release__()


class dict_item_iterator[K, V]:
    """Shared-cursor iterator over the (key, value) pairs of a dict[K, V]."""

    __state: ptr[_StdDictViewIterState[K, V]]

    @overload
    def __init__(self):
        self.__state = ptr[_StdDictViewIterState[K, V]].null()

    @overload
    def __init__(self, shared_view: ptr[_StdDictViewState[K, V]]):
        if shared_view.is_null():
            self.__state = ptr[_StdDictViewIterState[K, V]].null()
            return
        shared_view().__refcount = shared_view().__refcount + 1
        st: ptr[_StdDictViewIterState[K, V]] = alloc[_StdDictViewIterState[K, V]](1)
        st().__view = shared_view
        st().__index = 0
        st().__refcount = 1
        self.__state = st

    @const
    def __iter__(self) -> dict_item_iterator[K, V]:
        return self

    def __next_opt__(self, out: ptr[tuple[K, V]]) -> bool:
        if self.__state.is_null():
            return False
        view: ptr[_StdDictViewState[K, V]] = self.__state().__view
        if view.is_null():
            return False
        slot: int64 = view().__next_occupied__(self.__state().__index)
        if slot >= view().__cap:
            self.__state().__index = view().__cap
            return False
        ptr_init[tuple[K, V]](
            out, ((view().__keys + slot)(), (view().__values + slot)())
        )
        self.__state().__index = slot + 1
        return True

    def __next__(self) -> tuple[K, V]:
        if self.__state.is_null():
            raise StopIteration()
        view: ptr[_StdDictViewState[K, V]] = self.__state().__view
        if view.is_null():
            raise StopIteration()
        slot: int64 = view().__next_occupied__(self.__state().__index)
        if slot >= view().__cap:
            self.__state().__index = view().__cap
            raise StopIteration()
        self.__state().__index = slot + 1
        return ((view().__keys + slot)(), (view().__values + slot)())

    def __release__(self) -> None:
        old: ptr[_StdDictViewIterState[K, V]] = self.__state
        self.__state = ptr[_StdDictViewIterState[K, V]].null()
        if not old.is_null():
            rc: int64 = old().__refcount - 1
            old().__refcount = rc
            if rc <= 0:
                try:
                    old().__release_view__()
                except BaseException:
                    dealloc(old)
                    raise
                dealloc(old)

    def __assign__(self, other: cref[dict_item_iterator[K, V]]) -> None:
        if self.__state == other.__state:
            return
        self.__release__()
        self.__state = other.__state
        if not self.__state.is_null():
            self.__state().__refcount = self.__state().__refcount + 1

    def __del__(self) -> None:
        self.__release__()


class _StdSetCursor[T]:
    __elems: ptr[T]
    __states: ptr[uint8]
    __cap: int64
    __index: int64

    def __init__(self, elems: ptr[T], states: ptr[uint8], cap: int64):
        self.__elems = elems
        self.__states = states
        self.__cap = cap
        self.__index = 0

    def __next_opt__(self, out: ptr[T]) -> bool:
        if self.__states.is_null():
            return False
        idx: int64 = self.__index
        while idx < self.__cap:
            if self.__states[idx] == 1:
                ptr_init[T](out, (self.__elems + idx)())
                self.__index = idx + 1
                return True
            idx = idx + 1
        self.__index = self.__cap
        return False


class _StdSetIterState[T]:
    # Prefix fields (__elems, __states, __len, __cap) match _RawSetHeader (32 bytes).
    __elems: ptr[T]
    __states: ptr[uint8]
    __len: int64
    __cap: int64
    __index: int64
    __refcount: int64
    __owns_source: bool

    def __next_occupied__(self) -> int64:
        if self.__states.is_null():
            return self.__cap
        idx: int64 = self.__index
        while idx < self.__cap:
            if self.__states[idx] == 1:
                return idx
            idx = idx + 1
        return self.__cap


class set_iterator[T]:
    """Shared-cursor iterator over a set[T]."""

    __state: ptr[_StdSetIterState[T]]

    @overload
    def __init__(self):
        self.__state = ptr[_StdSetIterState[T]].null()

    @overload
    def __init__(
        self,
        src_elems: ptr[T],
        src_states: ptr[uint8],
        src_len: int64,
        src_cap: int64,
        owns_source: bool,
        take_ownership: bool
    ):
        st: ptr[_StdSetIterState[T]] = alloc[_StdSetIterState[T]](1)
        st().__elems = src_elems
        st().__states = src_states
        st().__len = src_len
        st().__cap = src_cap
        st().__index = 0
        st().__refcount = 1
        st().__owns_source = owns_source or take_ownership
        self.__state = st

    @overload
    def __init__(
        self,
        src_elems: ptr[T],
        src_states: ptr[uint8],
        src_len: int64,
        src_cap: int64,
        owns_source: bool
    ):
        st: ptr[_StdSetIterState[T]] = alloc[_StdSetIterState[T]](1)
        st().__elems = ptr[T].null()
        st().__states = ptr[uint8].null()
        st().__len = 0
        st().__cap = 0
        st().__index = 0
        st().__refcount = 1
        st().__owns_source = owns_source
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
            st().__elems = src_elems
            st().__states = src_states
            st().__len = src_len
            st().__cap = src_cap
        self.__state = st

    @const
    def __iter__(self) -> set_iterator[T]:
        return self

    def __next_opt__(self, out: ptr[T]) -> bool:
        if self.__state.is_null():
            return False
        slot: int64 = self.__state().__next_occupied__()
        if slot >= self.__state().__cap:
            self.__state().__index = self.__state().__cap
            return False
        ptr_init[T](out, (self.__state().__elems + slot)())
        self.__state().__index = slot + 1
        return True

    def __next__(self) -> T:
        if self.__state.is_null():
            raise StopIteration()
        slot: int64 = self.__state().__next_occupied__()
        if slot >= self.__state().__cap:
            self.__state().__index = self.__state().__cap
            raise StopIteration()
        self.__state().__index = slot + 1
        return (self.__state().__elems + slot)()

    def __release__(self) -> None:
        if self.__state.is_null():
            return
        st: ptr[_StdSetIterState[T]] = self.__state
        self.__state = ptr[_StdSetIterState[T]].null()
        rc: int64 = st().__refcount - 1
        st().__refcount = rc
        if rc <= 0:
            if st().__owns_source:
                try:
                    std_raw_set_drop(st.as_uref(), type_desc[T]())
                except BaseException:
                    dealloc(st)
                    raise
            dealloc(st)

    def __assign__(self, other: cref[set_iterator[T]]) -> None:
        if self.__state == other.__state:
            return
        self.__release__()
        self.__state = other.__state
        if not self.__state.is_null():
            self.__state().__refcount = self.__state().__refcount + 1

    def __del__(self) -> None:
        self.__release__()
