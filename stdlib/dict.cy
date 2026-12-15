# Thin generic standard-library dict and views backed by precompiled raw_containers cores.
# Inline 40-byte layout:
# { __keys: ptr[K], __values: ptr[V], __states: ptr[uint8], __len: int64, __cap: int64 }.

from iterators import _StdDictItemCursor
from iterators import _StdDictKeyCursor
from iterators import _StdDictValueCursor
from iterators import _StdDictViewState
from iterators import dict_item_iterator
from iterators import dict_key_iterator
from iterators import dict_value_iterator
from raw_containers import std_raw_dict_copy
from raw_containers import std_raw_dict_drop
from raw_containers import std_raw_dict_find_slot
from raw_containers import std_raw_dict_prepare_insert
from raw_containers import std_raw_dict_remove


class dict_values[K, V]:
    """Ref-counted values view over a dict[K, V]."""

    __state: ptr[_StdDictViewState[K, V]]

    @overload
    def __init__(self):
        self.__state = ptr[_StdDictViewState[K, V]].null()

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
        st: ptr[_StdDictViewState[K, V]] = alloc[_StdDictViewState[K, V]](1)
        if take_ownership:
            st().__init_take__(src_keys, src_values, src_states, src_len, src_cap)
        else:
            try:
                st().__init_from__(src_keys, src_values, src_states, src_len, src_cap)
            except BaseException:
                dealloc(st)
                raise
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
        st: ptr[_StdDictViewState[K, V]] = alloc[_StdDictViewState[K, V]](1)
        try:
            st().__init_from__(src_keys, src_values, src_states, src_len, src_cap)
        except BaseException:
            dealloc(st)
            raise
        self.__state = st

    @const
    def __len__(self) -> int64:
        if self.__state.is_null():
            return 0
        return self.__state().__len

    @const
    def contains(self, value: cref[V]) -> bool:
        """Return whether the view contains a value equal to value."""
        if self.__state.is_null():
            return False
        needle: uref = ptr[V].from_cref(value).as_uref()
        val_desc: uref = type_desc[V]()
        cap: int64 = self.__state().__cap
        i: int64 = 0
        while i < cap:
            if self.__state().__states[i] == 1:
                if type_desc_eq(val_desc, (self.__state().__values + i).as_uref(), needle):
                    return True
            i = i + 1
        return False

    @const
    def __contains__(self, value: cref[V]) -> bool:
        return self.contains(value)

    @const
    def __iter__(self) -> dict_value_iterator[K, V]:
        if self.__state.is_null():
            return dict_value_iterator[K, V]()
        return dict_value_iterator[K, V](self.__state)

    @const
    def __for_iter__(self) -> _StdDictValueCursor[K, V]:
        if self.__state.is_null():
            return _StdDictValueCursor[K, V](ptr[V].null(), ptr[uint8].null(), 0)
        return _StdDictValueCursor[K, V](
            self.__state().__values, self.__state().__states, self.__state().__cap
        )

    def __release__(self) -> None:
        old: ptr[_StdDictViewState[K, V]] = self.__state
        self.__state = ptr[_StdDictViewState[K, V]].null()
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

    def __assign__(self, other: cref[dict_values[K, V]]) -> None:
        if self.__state == other.__state:
            return
        self.__release__()
        self.__state = other.__state
        if not self.__state.is_null():
            self.__state().__refcount = self.__state().__refcount + 1

    def __del__(self) -> None:
        self.__release__()


class dict_items[K, V]:
    """Ref-counted (key, value) items view over a dict[K, V]."""

    __state: ptr[_StdDictViewState[K, V]]

    @overload
    def __init__(self):
        self.__state = ptr[_StdDictViewState[K, V]].null()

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
        st: ptr[_StdDictViewState[K, V]] = alloc[_StdDictViewState[K, V]](1)
        if take_ownership:
            st().__init_take__(src_keys, src_values, src_states, src_len, src_cap)
        else:
            try:
                st().__init_from__(src_keys, src_values, src_states, src_len, src_cap)
            except BaseException:
                dealloc(st)
                raise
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
        st: ptr[_StdDictViewState[K, V]] = alloc[_StdDictViewState[K, V]](1)
        try:
            st().__init_from__(src_keys, src_values, src_states, src_len, src_cap)
        except BaseException:
            dealloc(st)
            raise
        self.__state = st

    @const
    def __len__(self) -> int64:
        if self.__state.is_null():
            return 0
        return self.__state().__len

    @const
    def contains(self, item: cref[tuple[K, V]]) -> bool:
        """Return whether the view contains the (key, value) pair item."""
        if self.__state.is_null():
            return False
        k: K = item[0]
        v: V = item[1]
        rk: ref[K] = ref(k)
        key_ptr: uref = rk
        slot: int64 = std_raw_dict_find_slot(
            self.__state().__keys.as_uref(),
            self.__state().__states,
            self.__state().__cap,
            key_ptr,
            type_desc[K]()
        )
        if slot < 0:
            return False
        rv: ref[V] = ref(v)
        val_ptr: uref = rv
        return type_desc_eq(
            type_desc[V](), (self.__state().__values + slot).as_uref(), val_ptr
        )

    @const
    def __contains__(self, item: cref[tuple[K, V]]) -> bool:
        return self.contains(item)

    @const
    def __iter__(self) -> dict_item_iterator[K, V]:
        if self.__state.is_null():
            return dict_item_iterator[K, V]()
        return dict_item_iterator[K, V](self.__state)

    @const
    def __for_iter__(self) -> _StdDictItemCursor[K, V]:
        if self.__state.is_null():
            return _StdDictItemCursor[K, V](
                ptr[K].null(), ptr[V].null(), ptr[uint8].null(), 0
            )
        return _StdDictItemCursor[K, V](
            self.__state().__keys,
            self.__state().__values,
            self.__state().__states,
            self.__state().__cap
        )

    def __release__(self) -> None:
        old: ptr[_StdDictViewState[K, V]] = self.__state
        self.__state = ptr[_StdDictViewState[K, V]].null()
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

    def __assign__(self, other: cref[dict_items[K, V]]) -> None:
        if self.__state == other.__state:
            return
        self.__release__()
        self.__state = other.__state
        if not self.__state.is_null():
            self.__state().__refcount = self.__state().__refcount + 1

    def __del__(self) -> None:
        self.__release__()


class dict[K: Hashable, V]:
    """Open-addressed value-semantic generic hash map."""

    __keys: ptr[K]
    __values: ptr[V]
    __states: ptr[uint8]
    __len: int64
    __cap: int64

    @overload
    def __init__(self):
        self.__keys = ptr[K].null()
        self.__values = ptr[V].null()
        self.__states = ptr[uint8].null()
        self.__len = 0
        self.__cap = 0

    @overload
    def __init__(self, other: cref[dict[K, V]]):
        self.__keys = ptr[K].null()
        self.__values = ptr[V].null()
        self.__states = ptr[uint8].null()
        self.__len = 0
        self.__cap = 0
        r: ref[dict[K, V]] = ref(self)
        hdr: uref = r
        std_raw_dict_copy(
            hdr,
            other.__keys.as_uref(),
            other.__values.as_uref(),
            other.__states,
            other.__len,
            other.__cap,
            type_desc[K](),
            type_desc[V]()
        )

    @const
    def __len__(self) -> int64:
        """Return the number of key-value pairs in the dict."""
        return self.__len

    @overload
    def __getitem__(self, key: cref[K]) -> ref[V]:
        key_ptr: uref = ptr[K].from_cref(key).as_uref()
        slot: int64 = std_raw_dict_find_slot(
            self.__keys.as_uref(), self.__states, self.__cap, key_ptr, type_desc[K]()
        )
        if slot < 0:
            ptr_trap()
        return (self.__values + slot).as_ref()

    @overload
    @const
    def __getitem__(self, key: cref[K]) -> cref[V]:
        key_ptr: uref = ptr[K].from_cref(key).as_uref()
        slot: int64 = std_raw_dict_find_slot(
            self.__keys.as_uref(), self.__states, self.__cap, key_ptr, type_desc[K]()
        )
        if slot < 0:
            ptr_trap()
        return (self.__values + slot).as_cref()

    def __setitem__(self, key: cref[K], value: cref[V]) -> None:
        r: ref[dict[K, V]] = ref(self)
        hdr: uref = r
        key_ptr: uref = ptr[K].from_cref(key).as_uref()
        encoded: int64 = std_raw_dict_prepare_insert(
            hdr, key_ptr, type_desc[K](), sizeof[V]()
        )
        slot: int64 = encoded // 2
        if (encoded & 1) == 1:
            (self.__values + slot)() = value
            return
        ptr_init[K](self.__keys + slot, key)
        try:
            ptr_init[V](self.__values + slot, value)
        except BaseException:
            ptr_destroy[K](self.__keys + slot)
            raise
        occ: uint8 = 1
        self.__states[slot] = occ
        self.__len = self.__len + 1

    @const
    def contains(self, key: cref[K]) -> bool:
        """Return whether key is present in the dict."""
        key_ptr: uref = ptr[K].from_cref(key).as_uref()
        return (
            std_raw_dict_find_slot(
                self.__keys.as_uref(), self.__states, self.__cap, key_ptr, type_desc[K]()
            )
            >= 0
        )

    @const
    def __contains__(self, key: cref[K]) -> bool:
        return self.contains(key)

    def remove(self, key: cref[K]) -> bool:
        """Remove key from the dict and return True if it was present."""
        r: ref[dict[K, V]] = ref(self)
        hdr: uref = r
        key_ptr: uref = ptr[K].from_cref(key).as_uref()
        return std_raw_dict_remove(hdr, key_ptr, type_desc[K](), type_desc[V]())

    @const
    def __iter__(self) -> dict_key_iterator[K, V]:
        return dict_key_iterator[K, V](
            self.__keys, self.__values, self.__states, self.__len, self.__cap
        )

    def __iter_take__(self) -> dict_key_iterator[K, V]:
        k: ptr[K] = self.__keys
        v: ptr[V] = self.__values
        st: ptr[uint8] = self.__states
        n: int64 = self.__len
        c: int64 = self.__cap
        self.__keys = ptr[K].null()
        self.__values = ptr[V].null()
        self.__states = ptr[uint8].null()
        self.__len = 0
        self.__cap = 0
        return dict_key_iterator[K, V](k, v, st, n, c, True)

    @const
    def __for_iter__(self) -> _StdDictKeyCursor[K, V]:
        return _StdDictKeyCursor[K, V](self.__keys, self.__states, self.__cap)

    @const
    def values(self) -> dict_values[K, V]:
        """Return a view of the dict's values."""
        return dict_values[K, V](
            self.__keys, self.__values, self.__states, self.__len, self.__cap
        )

    def __values_take__(self) -> dict_values[K, V]:
        k: ptr[K] = self.__keys
        v: ptr[V] = self.__values
        st: ptr[uint8] = self.__states
        n: int64 = self.__len
        c: int64 = self.__cap
        self.__keys = ptr[K].null()
        self.__values = ptr[V].null()
        self.__states = ptr[uint8].null()
        self.__len = 0
        self.__cap = 0
        return dict_values[K, V](k, v, st, n, c, True)

    @const
    def items(self) -> dict_items[K, V]:
        """Return a view of the dict's (key, value) pairs."""
        return dict_items[K, V](
            self.__keys, self.__values, self.__states, self.__len, self.__cap
        )

    def __items_take__(self) -> dict_items[K, V]:
        k: ptr[K] = self.__keys
        v: ptr[V] = self.__values
        st: ptr[uint8] = self.__states
        n: int64 = self.__len
        c: int64 = self.__cap
        self.__keys = ptr[K].null()
        self.__values = ptr[V].null()
        self.__states = ptr[uint8].null()
        self.__len = 0
        self.__cap = 0
        return dict_items[K, V](k, v, st, n, c, True)

    def __assign__(self, other: cref[dict[K, V]]) -> None:
        r: ref[dict[K, V]] = ref(self)
        hdr: uref = r
        std_raw_dict_copy(
            hdr,
            other.__keys.as_uref(),
            other.__values.as_uref(),
            other.__states,
            other.__len,
            other.__cap,
            type_desc[K](),
            type_desc[V]()
        )

    def __del__(self) -> None:
        r: ref[dict[K, V]] = ref(self)
        hdr: uref = r
        std_raw_dict_drop(hdr, type_desc[K](), type_desc[V]())
