# Below-truncation precompiled type-erased container cores for the Cy standard library.
# All public std_raw_* entrypoints are decorated with @interface so they are compiled
# once into raw_containers.cylib and never duplicated per concrete T in callers.


class _StdTypeDesc:
    size: int64
    align: int64
    copy_init_fn: uref
    drop_fn: uref
    hash_fn: uref
    eq_fn: uref


class _RawListHeader:
    data: uref
    len: int64
    cap: int64


class _RawSliceBounds:
    start: int64
    stop: int64
    step: int64
    count: int64

    def __init__(self, start: int64, stop: int64, step: int64, count: int64):
        self.start = start
        self.stop = stop
        self.step = step
        self.count = count


class _RawDictHeader:
    keys: uref
    values: uref
    states: ptr[uint8]
    len: int64
    cap: int64


class _RawSetHeader:
    elems: uref
    states: ptr[uint8]
    len: int64
    cap: int64


def _is_null(raw: uref) -> bool:
    return ptr[uint8].from_uref(raw).is_null()


def _slot_at(base: uref, index: int64, stride: int64) -> uref:
    return (ptr[uint8].from_uref(base) + index * stride).as_uref()


def _alloc_slots(count: int64, stride: int64) -> uref:
    total: int64 = count * stride
    return alloc(total if total > 0 else 1)


def _alloc_zero_states(cap: int64) -> ptr[uint8]:
    states: ptr[uint8] = alloc[uint8](cap)
    zero: uint8 = 0
    i: int64 = 0
    while i < cap:
        states[i] = zero
        i = i + 1
    return states


def _elem_size(desc_raw: uref) -> int64:
    return ptr[_StdTypeDesc].from_uref(desc_raw)().size


def _is_trivial_copy(desc_raw: uref) -> bool:
    return _is_null(ptr[_StdTypeDesc].from_uref(desc_raw)().copy_init_fn)


def _is_trivial_drop(desc_raw: uref) -> bool:
    return _is_null(ptr[_StdTypeDesc].from_uref(desc_raw)().drop_fn)


def _drop_range_reverse_unwinding(
    data: uref,
    start_idx: int64,
    end_idx: int64,
    elem_size: int64,
    elem_desc: uref
) -> None:
    if _is_trivial_drop(elem_desc) or _is_null(data):
        return
    cur: int64 = end_idx
    while cur > start_idx:
        cur = cur - 1
        slot: uref = _slot_at(data, cur, elem_size)
        try:
            type_desc_drop(elem_desc, slot, True)
        except BaseException:
            eh_terminate()


def _drop_range_reverse(
    data: uref,
    start_idx: int64,
    end_idx: int64,
    elem_size: int64,
    elem_desc: uref,
    unwinding: bool
) -> None:
    if _is_trivial_drop(elem_desc) or _is_null(data):
        return
    if unwinding:
        _drop_range_reverse_unwinding(data, start_idx, end_idx, elem_size, elem_desc)
        return
    cur: int64 = end_idx
    while cur > start_idx:
        cur = cur - 1
        slot: uref = _slot_at(data, cur, elem_size)
        try:
            type_desc_drop(elem_desc, slot, False)
        except BaseException:
            _drop_range_reverse_unwinding(data, start_idx, cur, elem_size, elem_desc)
            raise


def _drop_range_forward_unwinding(
    data: uref,
    start_idx: int64,
    end_idx: int64,
    elem_size: int64,
    elem_desc: uref
) -> None:
    if _is_trivial_drop(elem_desc) or _is_null(data):
        return
    cur: int64 = start_idx
    while cur < end_idx:
        slot: uref = _slot_at(data, cur, elem_size)
        try:
            type_desc_drop(elem_desc, slot, True)
        except BaseException:
            eh_terminate()
        cur = cur + 1


def _drop_range_forward(
    data: uref,
    start_idx: int64,
    end_idx: int64,
    elem_size: int64,
    elem_desc: uref,
    unwinding: bool
) -> None:
    if _is_trivial_drop(elem_desc) or _is_null(data):
        return
    if unwinding:
        _drop_range_forward_unwinding(data, start_idx, end_idx, elem_size, elem_desc)
        return
    cur: int64 = start_idx
    while cur < end_idx:
        slot: uref = _slot_at(data, cur, elem_size)
        try:
            type_desc_drop(elem_desc, slot, False)
        except BaseException:
            _drop_range_forward_unwinding(
                data, cur + 1, end_idx, elem_size, elem_desc
            )
            raise
        cur = cur + 1


def _drop_dict_slots_unwinding(
    keys: uref,
    values: uref,
    states: ptr[uint8],
    start_idx: int64,
    cap: int64,
    key_size: int64,
    val_size: int64,
    key_desc: uref,
    val_desc: uref
) -> None:
    if states.is_null():
        return
    trivial_key: bool = _is_trivial_drop(key_desc)
    trivial_val: bool = _is_trivial_drop(val_desc)
    if trivial_key and trivial_val:
        return
    tomb: uint8 = 2
    idx: int64 = start_idx
    while idx < cap:
        if states[idx] == 1:
            states[idx] = tomb
            if not trivial_val:
                try:
                    type_desc_drop(val_desc, _slot_at(values, idx, val_size), True)
                except BaseException:
                    eh_terminate()
            if not trivial_key:
                try:
                    type_desc_drop(key_desc, _slot_at(keys, idx, key_size), True)
                except BaseException:
                    eh_terminate()
        idx = idx + 1


def _drop_dict_slots_from(
    keys: uref,
    values: uref,
    states: ptr[uint8],
    start_idx: int64,
    cap: int64,
    key_size: int64,
    val_size: int64,
    key_desc: uref,
    val_desc: uref,
    unwinding: bool
) -> None:
    if states.is_null():
        return
    trivial_key: bool = _is_trivial_drop(key_desc)
    trivial_val: bool = _is_trivial_drop(val_desc)
    if trivial_key and trivial_val:
        return
    if unwinding:
        _drop_dict_slots_unwinding(
            keys, values, states, start_idx, cap, key_size, val_size, key_desc, val_desc
        )
        return
    tomb: uint8 = 2
    idx: int64 = start_idx
    while idx < cap:
        if states[idx] == 1:
            states[idx] = tomb
            val_slot: uref = _slot_at(values, idx, val_size)
            key_slot: uref = _slot_at(keys, idx, key_size)
            if not trivial_val:
                try:
                    type_desc_drop(val_desc, val_slot, False)
                except BaseException:
                    if not trivial_key:
                        try:
                            type_desc_drop(key_desc, key_slot, True)
                        except BaseException:
                            eh_terminate()
                    _drop_dict_slots_unwinding(
                        keys,
                        values,
                        states,
                        idx + 1,
                        cap,
                        key_size,
                        val_size,
                        key_desc,
                        val_desc
                    )
                    raise
            if not trivial_key:
                try:
                    type_desc_drop(key_desc, key_slot, False)
                except BaseException:
                    _drop_dict_slots_unwinding(
                        keys,
                        values,
                        states,
                        idx + 1,
                        cap,
                        key_size,
                        val_size,
                        key_desc,
                        val_desc
                    )
                    raise
        idx = idx + 1


def _drop_set_slots_unwinding(
    elems: uref,
    states: ptr[uint8],
    start_idx: int64,
    cap: int64,
    elem_size: int64,
    elem_desc: uref
) -> None:
    if states.is_null() or _is_trivial_drop(elem_desc):
        return
    tomb: uint8 = 2
    idx: int64 = start_idx
    while idx < cap:
        if states[idx] == 1:
            states[idx] = tomb
            try:
                type_desc_drop(elem_desc, _slot_at(elems, idx, elem_size), True)
            except BaseException:
                eh_terminate()
        idx = idx + 1


def _drop_set_slots_from(
    elems: uref,
    states: ptr[uint8],
    start_idx: int64,
    cap: int64,
    elem_size: int64,
    elem_desc: uref,
    unwinding: bool
) -> None:
    if states.is_null() or _is_trivial_drop(elem_desc):
        return
    if unwinding:
        _drop_set_slots_unwinding(elems, states, start_idx, cap, elem_size, elem_desc)
        return
    tomb: uint8 = 2
    idx: int64 = start_idx
    while idx < cap:
        if states[idx] == 1:
            states[idx] = tomb
            slot: uref = _slot_at(elems, idx, elem_size)
            try:
                type_desc_drop(elem_desc, slot, False)
            except BaseException:
                _drop_set_slots_unwinding(elems, states, idx + 1, cap, elem_size, elem_desc)
                raise
        idx = idx + 1


# ---------------------------------------------------------------------------
# List core routines
# ---------------------------------------------------------------------------


@interface
def std_raw_list_grow(hdr_raw: uref, min_cap: int64, elem_desc: uref) -> None:
    hdr: ptr[_RawListHeader] = ptr[_RawListHeader].from_uref(hdr_raw)
    if min_cap <= hdr().cap:
        return
    new_cap: int64 = 4 if hdr().cap == 0 else hdr().cap
    while new_cap < min_cap:
        new_cap = new_cap * 2
    elem_size: int64 = _elem_size(elem_desc)
    if elem_size <= 0:
        if _is_null(hdr().data):
            hdr().data = alloc(1)
        hdr().cap = new_cap
        return
    byte_len: int64 = new_cap * elem_size
    new_data: uref = realloc(hdr().data, byte_len)
    if _is_null(new_data):
        ptr_trap()
    hdr().data = new_data
    hdr().cap = new_cap


def _std_raw_list_norm_slice(
    length: int64,
    start: int64,
    stop: int64,
    step: int64,
    has_start: bool,
    has_stop: bool
) -> _RawSliceBounds:
    if step == 0:
        ptr_trap()
    s_start: int64 = start
    s_stop: int64 = stop
    if not has_start:
        s_start = 0 if step > 0 else length - 1
    if not has_stop:
        s_stop = length if step > 0 else -1
    if s_start < 0:
        s_start = s_start + length
    if has_stop and s_stop < 0:
        s_stop = s_stop + length

    if step > 0:
        if s_start < 0:
            s_start = 0
        if s_start > length:
            s_start = length
        if s_stop < 0:
            s_stop = 0
        if s_stop > length:
            s_stop = length
        count: int64 = 0 if s_start >= s_stop else (s_stop - s_start - 1) // step + 1
        return _RawSliceBounds(s_start, s_stop, step, count)

    if s_start < -1:
        s_start = -1
    if s_start >= length:
        s_start = length - 1
    if s_stop < -1:
        s_stop = -1
    if s_stop >= length:
        s_stop = length - 1
    neg_step: int64 = -step
    count_neg: int64 = 0 if s_start <= s_stop else (s_start - s_stop - 1) // neg_step + 1
    return _RawSliceBounds(s_start, s_stop, step, count_neg)


@interface
def std_raw_list_copy(
    dst_raw: uref,
    src_data: uref,
    src_len: int64,
    elem_desc: uref
) -> None:
    dst: ptr[_RawListHeader] = ptr[_RawListHeader].from_uref(dst_raw)
    if not _is_null(src_data) and dst().data == src_data and dst().len == src_len:
        return
    elem_size: int64 = _elem_size(elem_desc)
    new_data: uref = None
    if src_len > 0:
        new_data = _alloc_slots(src_len, elem_size)
        if _is_trivial_copy(elem_desc):
            if elem_size > 0:
                ptr_memcpy(new_data, src_data, src_len * elem_size)
        else:
            copied: int64 = 0
            try:
                while copied < src_len:
                    type_desc_copy_init(
                        elem_desc,
                        _slot_at(new_data, copied, elem_size),
                        _slot_at(src_data, copied, elem_size)
                    )
                    copied = copied + 1
            except BaseException:
                _drop_range_reverse(new_data, 0, copied, elem_size, elem_desc, True)
                dealloc(new_data)
                raise

    old_data: uref = dst().data
    old_len: int64 = dst().len
    dst().data = new_data
    dst().len = src_len
    dst().cap = src_len
    if old_len > 0 and not _is_trivial_drop(elem_desc):
        try:
            _drop_range_reverse(
                old_data, 0, old_len, elem_size, elem_desc, eh_is_active_unwind()
            )
        except BaseException:
            dealloc(old_data)
            raise
    dealloc(old_data)


@interface
def std_raw_list_drop(hdr_raw: uref, elem_desc: uref) -> None:
    hdr: ptr[_RawListHeader] = ptr[_RawListHeader].from_uref(hdr_raw)
    old_data: uref = hdr().data
    old_len: int64 = hdr().len
    hdr().data = None
    hdr().len = 0
    hdr().cap = 0
    if _is_null(old_data):
        return
    elem_size: int64 = _elem_size(elem_desc)
    if old_len > 0 and not _is_trivial_drop(elem_desc):
        try:
            _drop_range_reverse(
                old_data, 0, old_len, elem_size, elem_desc, eh_is_active_unwind()
            )
        except BaseException:
            dealloc(old_data)
            raise
    dealloc(old_data)


@interface
def std_raw_list_slice(
    dst_raw: uref,
    src_data: uref,
    src_len: int64,
    start: int64,
    stop: int64,
    step: int64,
    has_start: bool,
    has_stop: bool,
    elem_desc: uref
) -> None:
    bounds: _RawSliceBounds = _std_raw_list_norm_slice(
        src_len, start, stop, step, has_start, has_stop
    )
    dst: ptr[_RawListHeader] = ptr[_RawListHeader].from_uref(dst_raw)
    dst().data = None
    dst().len = 0
    dst().cap = 0
    if bounds.count <= 0:
        return
    elem_size: int64 = _elem_size(elem_desc)
    new_data: uref = _alloc_slots(bounds.count, elem_size)
    if bounds.step == 1 and _is_trivial_copy(elem_desc):
        if elem_size > 0:
            ptr_memcpy(
                new_data,
                _slot_at(src_data, bounds.start, elem_size),
                bounds.count * elem_size
            )
    else:
        copied: int64 = 0
        try:
            while copied < bounds.count:
                src_idx: int64 = bounds.start + copied * bounds.step
                type_desc_copy_init(
                    elem_desc,
                    _slot_at(new_data, copied, elem_size),
                    _slot_at(src_data, src_idx, elem_size)
                )
                copied = copied + 1
        except BaseException:
            _drop_range_reverse(new_data, 0, copied, elem_size, elem_desc, True)
            dealloc(new_data)
            raise
    dst().data = new_data
    dst().len = bounds.count
    dst().cap = bounds.count


@interface
def std_raw_list_set_slice(
    hdr_raw: uref,
    start: int64,
    stop: int64,
    step: int64,
    has_start: bool,
    has_stop: bool,
    repl_data: uref,
    repl_len: int64,
    elem_desc: uref
) -> None:
    hdr: ptr[_RawListHeader] = ptr[_RawListHeader].from_uref(hdr_raw)
    bounds: _RawSliceBounds = _std_raw_list_norm_slice(
        hdr().len, start, stop, step, has_start, has_stop
    )
    if bounds.step != 1 and bounds.count != repl_len:
        ptr_trap()

    elem_size: int64 = _elem_size(elem_desc)

    # Step 1: Stage deep copies of replacement elements before mutating self.
    # This guarantees self-aliasing safety (e.g. xs[:] = xs) and strong exception safety.
    staged: uref = None
    if repl_len > 0:
        staged = _alloc_slots(repl_len, elem_size)
        if _is_trivial_copy(elem_desc):
            if elem_size > 0:
                ptr_memcpy(staged, repl_data, repl_len * elem_size)
        else:
            copied: int64 = 0
            try:
                while copied < repl_len:
                    type_desc_copy_init(
                        elem_desc,
                        _slot_at(staged, copied, elem_size),
                        _slot_at(repl_data, copied, elem_size)
                    )
                    copied = copied + 1
            except BaseException:
                _drop_range_reverse(staged, 0, copied, elem_size, elem_desc, True)
                dealloc(staged)
                raise

    # Step 2: Extended slice assignment (step != 1) replaces selected slots in place.
    if bounds.step != 1:
        if repl_len == 0:
            dealloc(staged)
            return
        removed_ext: uref = None
        if not _is_trivial_drop(elem_desc):
            removed_ext = _alloc_slots(repl_len, elem_size)
        k: int64 = 0
        while k < repl_len:
            target_idx: int64 = bounds.start + k * bounds.step
            target_slot: uref = _slot_at(hdr().data, target_idx, elem_size)
            if not _is_null(removed_ext) and elem_size > 0:
                ptr_memcpy(_slot_at(removed_ext, k, elem_size), target_slot, elem_size)
            if elem_size > 0:
                ptr_memcpy(target_slot, _slot_at(staged, k, elem_size), elem_size)
            k = k + 1
        dealloc(staged)
        if not _is_null(removed_ext):
            try:
                _drop_range_forward(
                    removed_ext, 0, repl_len, elem_size, elem_desc, eh_is_active_unwind()
                )
            except BaseException:
                dealloc(removed_ext)
                raise
            dealloc(removed_ext)
        return

    # Step 3: Contiguous slice assignment (step == 1).
    s_start: int64 = bounds.start
    s_stop: int64 = bounds.stop
    if s_stop < s_start:
        s_stop = s_start
    removed: int64 = s_stop - s_start
    old_len: int64 = hdr().len
    tail_count: int64 = old_len - s_stop
    new_len: int64 = old_len - removed + repl_len
    if new_len > hdr().cap:
        std_raw_list_grow(hdr_raw, new_len, elem_desc)

    removed_buf: uref = None
    if removed > 0 and not _is_trivial_drop(elem_desc):
        removed_buf = _alloc_slots(removed, elem_size)
        if elem_size > 0:
            ptr_memcpy(
                removed_buf,
                _slot_at(hdr().data, s_start, elem_size),
                removed * elem_size
            )

    if tail_count > 0 and elem_size > 0:
        ptr_memmove(
            _slot_at(hdr().data, s_start + repl_len, elem_size),
            _slot_at(hdr().data, s_stop, elem_size),
            tail_count * elem_size
        )
    if repl_len > 0 and elem_size > 0:
        ptr_memcpy(
            _slot_at(hdr().data, s_start, elem_size),
            staged,
            repl_len * elem_size
        )
    hdr().len = new_len
    dealloc(staged)

    if not _is_null(removed_buf):
        try:
            _drop_range_forward(
                removed_buf, 0, removed, elem_size, elem_desc, eh_is_active_unwind()
            )
        except BaseException:
            dealloc(removed_buf)
            raise
        dealloc(removed_buf)


@interface
def std_raw_list_contains(
    data: uref,
    length: int64,
    needle_ptr: uref,
    elem_desc: uref
) -> bool:
    if length <= 0 or _is_null(data):
        return False
    elem_size: int64 = _elem_size(elem_desc)
    i: int64 = 0
    while i < length:
        if type_desc_eq(elem_desc, _slot_at(data, i, elem_size), needle_ptr):
            return True
        i = i + 1
    return False


@interface
def std_raw_list_concat(
    dst_raw: uref,
    lhs_data: uref,
    lhs_len: int64,
    rhs_data: uref,
    rhs_len: int64,
    elem_desc: uref
) -> None:
    dst: ptr[_RawListHeader] = ptr[_RawListHeader].from_uref(dst_raw)
    total: int64 = lhs_len + rhs_len
    dst().data = None
    dst().len = 0
    dst().cap = 0
    if total <= 0:
        return
    elem_size: int64 = _elem_size(elem_desc)
    new_data: uref = _alloc_slots(total, elem_size)
    if _is_trivial_copy(elem_desc):
        if elem_size > 0:
            if lhs_len > 0:
                ptr_memcpy(new_data, lhs_data, lhs_len * elem_size)
            if rhs_len > 0:
                ptr_memcpy(
                    _slot_at(new_data, lhs_len, elem_size),
                    rhs_data,
                    rhs_len * elem_size
                )
    else:
        copied: int64 = 0
        try:
            while copied < lhs_len:
                type_desc_copy_init(
                    elem_desc,
                    _slot_at(new_data, copied, elem_size),
                    _slot_at(lhs_data, copied, elem_size)
                )
                copied = copied + 1
            j: int64 = 0
            while j < rhs_len:
                type_desc_copy_init(
                    elem_desc,
                    _slot_at(new_data, copied, elem_size),
                    _slot_at(rhs_data, j, elem_size)
                )
                copied = copied + 1
                j = j + 1
        except BaseException:
            _drop_range_reverse(new_data, 0, copied, elem_size, elem_desc, True)
            dealloc(new_data)
            raise
    dst().data = new_data
    dst().len = total
    dst().cap = total


# ---------------------------------------------------------------------------
# Hash-table shared probing & Dict core routines
# ---------------------------------------------------------------------------


def _next_hash_cap(current_cap: int64, needed: int64) -> int64:
    cap: int64 = 8 if current_cap == 0 else current_cap * 2
    while needed * 3 >= cap * 2:
        cap = cap * 2
    return cap


def _probe_key(
    keys: uref,
    states: ptr[uint8],
    cap: int64,
    key_ptr: uref,
    key_desc: uref
) -> int64:
    """Return ``(slot << 1) | 1`` if present, ``(insert_slot << 1)`` if absent, or ``-1`` if full."""

    key_size: int64 = _elem_size(key_desc)
    h: int64 = type_desc_hash(key_desc, key_ptr)
    mask: int64 = cap - 1
    idx: int64 = h & mask
    first_tomb: int64 = -1
    probes: int64 = 0
    while probes < cap:
        st: uint8 = states[idx]
        if st == 0:
            target: int64 = first_tomb if first_tomb >= 0 else idx
            return target * 2
        if st == 2:
            if first_tomb < 0:
                first_tomb = idx
        elif type_desc_eq(key_desc, _slot_at(keys, idx, key_size), key_ptr):
            return idx * 2 + 1
        idx = (idx + 1) & mask
        probes = probes + 1
    if first_tomb >= 0:
        return first_tomb * 2
    return -1


def _dict_rehash_transactional(
    hdr: ptr[_RawDictHeader],
    new_cap: int64,
    key_desc: uref,
    val_size: int64
) -> None:
    key_size: int64 = _elem_size(key_desc)
    cand_keys: uref = _alloc_slots(new_cap, key_size)
    cand_values: uref = _alloc_slots(new_cap, val_size)
    cand_states: ptr[uint8] = _alloc_zero_states(new_cap)
    occ: uint8 = 1

    old_keys: uref = hdr().keys
    old_values: uref = hdr().values
    old_states: ptr[uint8] = hdr().states
    old_cap: int64 = hdr().cap

    try:
        i: int64 = 0
        while i < old_cap:
            if old_states[i] == 1:
                src_key: uref = _slot_at(old_keys, i, key_size)
                encoded: int64 = _probe_key(cand_keys, cand_states, new_cap, src_key, key_desc)
                if encoded < 0:
                    ptr_trap()
                dst_slot: int64 = encoded // 2
                if key_size > 0:
                    ptr_memcpy(_slot_at(cand_keys, dst_slot, key_size), src_key, key_size)
                if val_size > 0:
                    ptr_memcpy(
                        _slot_at(cand_values, dst_slot, val_size),
                        _slot_at(old_values, i, val_size),
                        val_size
                    )
                cand_states[dst_slot] = occ
            i = i + 1
    except BaseException:
        # Candidate only borrows raw bytes; free without running element destructors.
        dealloc(cand_keys)
        dealloc(cand_values)
        dealloc(cand_states)
        raise

    # Commit atomically; no throwing callbacks run past this point.
    dealloc(old_keys)
    dealloc(old_values)
    dealloc(old_states)
    hdr().keys = cand_keys
    hdr().values = cand_values
    hdr().states = cand_states
    hdr().cap = new_cap


@interface
def std_raw_dict_find_slot(
    keys: uref,
    states: ptr[uint8],
    cap: int64,
    key_ptr: uref,
    key_desc: uref
) -> int64:
    if cap <= 0 or states.is_null():
        return -1
    encoded: int64 = _probe_key(keys, states, cap, key_ptr, key_desc)
    if encoded >= 0 and (encoded & 1) == 1:
        return encoded // 2
    return -1


@interface
def std_raw_dict_prepare_insert(
    hdr_raw: uref,
    key_ptr: uref,
    key_desc: uref,
    val_size: int64
) -> int64:
    hdr: ptr[_RawDictHeader] = ptr[_RawDictHeader].from_uref(hdr_raw)
    if hdr().cap == 0 or (hdr().len + 1) * 3 >= hdr().cap * 2:
        next_cap: int64 = _next_hash_cap(hdr().cap, hdr().len + 1)
        _dict_rehash_transactional(hdr, next_cap, key_desc, val_size)
    encoded: int64 = _probe_key(hdr().keys, hdr().states, hdr().cap, key_ptr, key_desc)
    if encoded < 0:
        # Table had tombstone saturation; rehash to clear tombstones and re-probe.
        next_cap2: int64 = _next_hash_cap(hdr().cap, hdr().len + 1)
        _dict_rehash_transactional(hdr, next_cap2, key_desc, val_size)
        encoded = _probe_key(hdr().keys, hdr().states, hdr().cap, key_ptr, key_desc)
        if encoded < 0:
            ptr_trap()
    return encoded


@interface
def std_raw_dict_remove(
    hdr_raw: uref,
    key_ptr: uref,
    key_desc: uref,
    val_desc: uref
) -> bool:
    hdr: ptr[_RawDictHeader] = ptr[_RawDictHeader].from_uref(hdr_raw)
    slot: int64 = std_raw_dict_find_slot(hdr().keys, hdr().states, hdr().cap, key_ptr, key_desc)
    if slot < 0:
        return False
    # Mark tombstone and decrement len BEFORE dropping elements so re-entry/unwind cannot double-drop.
    tomb: uint8 = 2
    hdr().states[slot] = tomb
    hdr().len = hdr().len - 1
    key_size: int64 = _elem_size(key_desc)
    val_size: int64 = _elem_size(val_desc)
    key_slot: uref = _slot_at(hdr().keys, slot, key_size)
    val_slot: uref = _slot_at(hdr().values, slot, val_size)
    active: bool = eh_is_active_unwind()
    if not _is_trivial_drop(val_desc):
        try:
            type_desc_drop(val_desc, val_slot, active)
        except BaseException:
            if not _is_trivial_drop(key_desc):
                try:
                    type_desc_drop(key_desc, key_slot, True)
                except BaseException:
                    eh_terminate()
            raise
    if not _is_trivial_drop(key_desc):
        type_desc_drop(key_desc, key_slot, active)
    return True


@interface
def std_raw_dict_copy(
    dst_raw: uref,
    src_keys: uref,
    src_values: uref,
    src_states: ptr[uint8],
    src_len: int64,
    src_cap: int64,
    key_desc: uref,
    val_desc: uref
) -> None:
    dst: ptr[_RawDictHeader] = ptr[_RawDictHeader].from_uref(dst_raw)
    if not _is_null(src_keys) and dst().keys == src_keys and dst().cap == src_cap:
        return
    key_size: int64 = _elem_size(key_desc)
    val_size: int64 = _elem_size(val_desc)
    new_keys: uref = None
    new_values: uref = None
    new_states: ptr[uint8] = ptr[uint8].null()
    new_cap: int64 = 0
    if src_len > 0 and src_cap > 0:
        new_cap = src_cap
        new_keys = _alloc_slots(new_cap, key_size)
        new_values = _alloc_slots(new_cap, val_size)
        new_states = _alloc_zero_states(new_cap)
        occ: uint8 = 1
        i: int64 = 0
        try:
            while i < src_cap:
                if src_states[i] == 1:
                    dst_k: uref = _slot_at(new_keys, i, key_size)
                    dst_v: uref = _slot_at(new_values, i, val_size)
                    type_desc_copy_init(key_desc, dst_k, _slot_at(src_keys, i, key_size))
                    try:
                        type_desc_copy_init(val_desc, dst_v, _slot_at(src_values, i, val_size))
                    except BaseException:
                        if not _is_trivial_drop(key_desc):
                            try:
                                type_desc_drop(key_desc, dst_k, True)
                            except BaseException:
                                eh_terminate()
                        raise
                    new_states[i] = occ
                i = i + 1
        except BaseException:
            _drop_dict_slots_from(
                new_keys,
                new_values,
                new_states,
                0,
                new_cap,
                key_size,
                val_size,
                key_desc,
                val_desc,
                True
            )
            dealloc(new_keys)
            dealloc(new_values)
            dealloc(new_states)
            raise

    old_keys: uref = dst().keys
    old_values: uref = dst().values
    old_states: ptr[uint8] = dst().states
    old_cap: int64 = dst().cap
    dst().keys = new_keys
    dst().values = new_values
    dst().states = new_states
    dst().len = src_len
    dst().cap = new_cap

    if old_cap > 0:
        try:
            _drop_dict_slots_from(
                old_keys,
                old_values,
                old_states,
                0,
                old_cap,
                key_size,
                val_size,
                key_desc,
                val_desc,
                eh_is_active_unwind()
            )
        except BaseException:
            dealloc(old_keys)
            dealloc(old_values)
            dealloc(old_states)
            raise
    dealloc(old_keys)
    dealloc(old_values)
    dealloc(old_states)


@interface
def std_raw_dict_drop(hdr_raw: uref, key_desc: uref, val_desc: uref) -> None:
    hdr: ptr[_RawDictHeader] = ptr[_RawDictHeader].from_uref(hdr_raw)
    old_keys: uref = hdr().keys
    old_values: uref = hdr().values
    old_states: ptr[uint8] = hdr().states
    old_cap: int64 = hdr().cap
    hdr().keys = None
    hdr().values = None
    hdr().states = ptr[uint8].null()
    hdr().len = 0
    hdr().cap = 0
    if old_cap <= 0:
        dealloc(old_keys)
        dealloc(old_values)
        dealloc(old_states)
        return
    key_size: int64 = _elem_size(key_desc)
    val_size: int64 = _elem_size(val_desc)
    try:
        _drop_dict_slots_from(
            old_keys,
            old_values,
            old_states,
            0,
            old_cap,
            key_size,
            val_size,
            key_desc,
            val_desc,
            eh_is_active_unwind()
        )
    except BaseException:
        dealloc(old_keys)
        dealloc(old_values)
        dealloc(old_states)
        raise
    dealloc(old_keys)
    dealloc(old_values)
    dealloc(old_states)


# ---------------------------------------------------------------------------
# Set core routines
# ---------------------------------------------------------------------------


def _set_rehash_transactional(
    hdr: ptr[_RawSetHeader],
    new_cap: int64,
    elem_desc: uref
) -> None:
    elem_size: int64 = _elem_size(elem_desc)
    cand_elems: uref = _alloc_slots(new_cap, elem_size)
    cand_states: ptr[uint8] = _alloc_zero_states(new_cap)
    occ: uint8 = 1

    old_elems: uref = hdr().elems
    old_states: ptr[uint8] = hdr().states
    old_cap: int64 = hdr().cap

    try:
        i: int64 = 0
        while i < old_cap:
            if old_states[i] == 1:
                src_elem: uref = _slot_at(old_elems, i, elem_size)
                encoded: int64 = _probe_key(cand_elems, cand_states, new_cap, src_elem, elem_desc)
                if encoded < 0:
                    ptr_trap()
                dst_slot: int64 = encoded // 2
                if elem_size > 0:
                    ptr_memcpy(_slot_at(cand_elems, dst_slot, elem_size), src_elem, elem_size)
                cand_states[dst_slot] = occ
            i = i + 1
    except BaseException:
        dealloc(cand_elems)
        dealloc(cand_states)
        raise

    dealloc(old_elems)
    dealloc(old_states)
    hdr().elems = cand_elems
    hdr().states = cand_states
    hdr().cap = new_cap


@interface
def std_raw_set_find_slot(
    elems: uref,
    states: ptr[uint8],
    cap: int64,
    elem_ptr: uref,
    elem_desc: uref
) -> int64:
    if cap <= 0 or states.is_null():
        return -1
    encoded: int64 = _probe_key(elems, states, cap, elem_ptr, elem_desc)
    if encoded >= 0 and (encoded & 1) == 1:
        return encoded // 2
    return -1


@interface
def std_raw_set_prepare_insert(
    hdr_raw: uref,
    elem_ptr: uref,
    elem_desc: uref
) -> int64:
    hdr: ptr[_RawSetHeader] = ptr[_RawSetHeader].from_uref(hdr_raw)
    if hdr().cap == 0 or (hdr().len + 1) * 3 >= hdr().cap * 2:
        next_cap: int64 = _next_hash_cap(hdr().cap, hdr().len + 1)
        _set_rehash_transactional(hdr, next_cap, elem_desc)
    encoded: int64 = _probe_key(hdr().elems, hdr().states, hdr().cap, elem_ptr, elem_desc)
    if encoded < 0:
        next_cap2: int64 = _next_hash_cap(hdr().cap, hdr().len + 1)
        _set_rehash_transactional(hdr, next_cap2, elem_desc)
        encoded = _probe_key(hdr().elems, hdr().states, hdr().cap, elem_ptr, elem_desc)
        if encoded < 0:
            ptr_trap()
    return encoded


@interface
def std_raw_set_remove(hdr_raw: uref, elem_ptr: uref, elem_desc: uref) -> bool:
    hdr: ptr[_RawSetHeader] = ptr[_RawSetHeader].from_uref(hdr_raw)
    slot: int64 = std_raw_set_find_slot(
        hdr().elems, hdr().states, hdr().cap, elem_ptr, elem_desc
    )
    if slot < 0:
        return False
    tomb: uint8 = 2
    hdr().states[slot] = tomb
    hdr().len = hdr().len - 1
    if not _is_trivial_drop(elem_desc):
        elem_size: int64 = _elem_size(elem_desc)
        type_desc_drop(elem_desc, _slot_at(hdr().elems, slot, elem_size), eh_is_active_unwind())
    return True


@interface
def std_raw_set_copy(
    dst_raw: uref,
    src_elems: uref,
    src_states: ptr[uint8],
    src_len: int64,
    src_cap: int64,
    elem_desc: uref
) -> None:
    dst: ptr[_RawSetHeader] = ptr[_RawSetHeader].from_uref(dst_raw)
    if not _is_null(src_elems) and dst().elems == src_elems and dst().cap == src_cap:
        return
    elem_size: int64 = _elem_size(elem_desc)
    new_elems: uref = None
    new_states: ptr[uint8] = ptr[uint8].null()
    new_cap: int64 = 0
    if src_len > 0 and src_cap > 0:
        new_cap = src_cap
        new_elems = _alloc_slots(new_cap, elem_size)
        new_states = _alloc_zero_states(new_cap)
        occ: uint8 = 1
        i: int64 = 0
        try:
            while i < src_cap:
                if src_states[i] == 1:
                    type_desc_copy_init(
                        elem_desc,
                        _slot_at(new_elems, i, elem_size),
                        _slot_at(src_elems, i, elem_size)
                    )
                    new_states[i] = occ
                i = i + 1
        except BaseException:
            _drop_set_slots_from(new_elems, new_states, 0, new_cap, elem_size, elem_desc, True)
            dealloc(new_elems)
            dealloc(new_states)
            raise

    old_elems: uref = dst().elems
    old_states: ptr[uint8] = dst().states
    old_cap: int64 = dst().cap
    dst().elems = new_elems
    dst().states = new_states
    dst().len = src_len
    dst().cap = new_cap

    if old_cap > 0:
        try:
            _drop_set_slots_from(
                old_elems, old_states, 0, old_cap, elem_size, elem_desc, eh_is_active_unwind()
            )
        except BaseException:
            dealloc(old_elems)
            dealloc(old_states)
            raise
    dealloc(old_elems)
    dealloc(old_states)


@interface
def std_raw_set_drop(hdr_raw: uref, elem_desc: uref) -> None:
    hdr: ptr[_RawSetHeader] = ptr[_RawSetHeader].from_uref(hdr_raw)
    old_elems: uref = hdr().elems
    old_states: ptr[uint8] = hdr().states
    old_cap: int64 = hdr().cap
    hdr().elems = None
    hdr().states = ptr[uint8].null()
    hdr().len = 0
    hdr().cap = 0
    if old_cap <= 0:
        dealloc(old_elems)
        dealloc(old_states)
        return
    elem_size: int64 = _elem_size(elem_desc)
    try:
        _drop_set_slots_from(
            old_elems, old_states, 0, old_cap, elem_size, elem_desc, eh_is_active_unwind()
        )
    except BaseException:
        dealloc(old_elems)
        dealloc(old_states)
        raise
    dealloc(old_elems)
    dealloc(old_states)
