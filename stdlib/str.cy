# Cy standard library UTF-8 string value type.
# Heavy UTF-8 decoding and Unicode UAX #29 grapheme segmentation live behind
# `@interface` boundaries so they are compiled once inside `std.cylib`.

from unicode_tables import (
    _std_unicode_is_control,
    _std_unicode_is_cr,
    _std_unicode_is_ep,
    _std_unicode_is_extend,
    _std_unicode_is_hangul_l,
    _std_unicode_is_hangul_t,
    _std_unicode_is_hangul_v,
    _std_unicode_is_incb_consonant,
    _std_unicode_is_incb_extend,
    _std_unicode_is_incb_linker,
    _std_unicode_is_lf,
    _std_unicode_is_prepend,
    _std_unicode_is_ri,
    _std_unicode_is_zwj,
)


def _std_utf8_is_cont(b: int64) -> bool:
    return b >= 0x80 and b <= 0xBF


def _std_utf8_decode(data: ptr[uint8], index: int64, length: int64) -> tuple[int64, int64]:
    b0: int64 = data[index]
    if b0 < 0x80:
        return (b0, 1)
    if b0 >= 0xC2 and b0 <= 0xDF:
        if index + 2 > length:
            _std_trap()
        b1: int64 = data[index + 1]
        if not _std_utf8_is_cont(b1):
            _std_trap()
        cp2: int64 = ((b0 & 0x1F) << 6) | (b1 & 0x3F)
        return (cp2, 2)
    if b0 >= 0xE0 and b0 <= 0xEF:
        if index + 3 > length:
            _std_trap()
        b1: int64 = data[index + 1]
        b2: int64 = data[index + 2]
        if not _std_utf8_is_cont(b1) or not _std_utf8_is_cont(b2):
            _std_trap()
        if b0 == 0xE0 and b1 < 0xA0:
            _std_trap()
        if b0 == 0xED and b1 > 0x9F:
            _std_trap()
        cp3: int64 = ((b0 & 0x0F) << 12) | ((b1 & 0x3F) << 6) | (b2 & 0x3F)
        return (cp3, 3)
    if b0 >= 0xF0 and b0 <= 0xF4:
        if index + 4 > length:
            _std_trap()
        b1: int64 = data[index + 1]
        b2: int64 = data[index + 2]
        b3: int64 = data[index + 3]
        if not _std_utf8_is_cont(b1) or not _std_utf8_is_cont(b2) or not _std_utf8_is_cont(b3):
            _std_trap()
        if b0 == 0xF0 and b1 < 0x90:
            _std_trap()
        if b0 == 0xF4 and b1 > 0x8F:
            _std_trap()
        cp4: int64 = ((b0 & 0x07) << 18) | ((b1 & 0x3F) << 12) | ((b2 & 0x3F) << 6) | (b3 & 0x3F)
        return (cp4, 4)
    _std_trap()
    return (0, 1)


def _std_hangul_category(cp: int64) -> int64:
    # 0 none, 1 L, 2 V, 3 T, 4 LV, 5 LVT.
    if _std_unicode_is_hangul_l(cp):
        return 1
    if _std_unicode_is_hangul_v(cp):
        return 2
    if _std_unicode_is_hangul_t(cp):
        return 3
    if cp >= 0xAC00 and cp <= 0xD7A3:
        if (cp - 0xAC00) % 28 == 0:
            return 4
        return 5
    return 0


def _std_hangul_no_break(prev: int64, curr: int64) -> bool:
    if prev == 1 and (curr == 1 or curr == 2 or curr == 4 or curr == 5):
        return True
    if (prev == 4 or prev == 2) and (curr == 2 or curr == 3):
        return True
    if (prev == 5 or prev == 3) and curr == 3:
        return True
    return False


def _std_next_incb_state(
    previous: int64,
    is_consonant: bool,
    is_extend: bool,
    is_linker: bool,
    starts_cluster: bool
) -> int64:
    # 0 none, 1 trailing InCB consonant, 2 consonant + linker.
    if starts_cluster:
        if is_consonant:
            return 1
        return 0
    has_incb: bool = previous == 1 or previous == 2
    next_state: int64 = 0
    if has_incb and is_extend:
        next_state = previous
    if is_consonant:
        next_state = 1
    if has_incb and is_linker:
        next_state = 2
    return next_state


class str:
    """Immutable UTF-8 encoded byte-slice string."""
    data: ptr[uint8]
    len: int64

    @overload
    def __init__(self):
        self.data = ptr[uint8].null()
        self.len = 0

    @overload
    def __init__(self, data: ptr[uint8], length: int64):
        self.data = data
        self.len = length

    @const
    def __len__(self) -> int64:
        """Return the UTF-8 byte length of the string."""
        return self.len

    @const
    def byte_at(self, index: int64) -> uint8:
        """Return the UTF-8 byte at 0-based byte offset index, trapping if out of range."""
        if index < 0 or index >= self.len:
            _std_trap()
        return self.data[index]

    @const
    def byte_slice(self, start: int64, stop: int64) -> str:
        """Return a zero-copy borrowed byte slice [start, stop), trapping if out of range."""
        if start < 0 or stop < 0 or start > stop or stop > self.len:
            _std_trap()
        if start == stop:
            return str(ptr[uint8].null(), 0)
        return str(self.data + start, stop - start)

    @const
    def __add__(self, other: str) -> str:
        """Concatenate two strings into a newly allocated UTF-8 buffer."""
        total: int64 = self.len + other.len
        if total == 0:
            return str(ptr[uint8].null(), 0)
        buf: ptr[uint8] = alloc[uint8](total)
        if self.len > 0:
            _std_memcpy(buf.as_uref(), self.data.as_uref(), self.len)
        if other.len > 0:
            _std_memcpy((buf + self.len).as_uref(), other.data.as_uref(), other.len)
        return str(buf, total)

    @overload
    @const
    def __eq__(self, other: str) -> bool:
        """Compare two strings for exact UTF-8 byte equality."""
        if self.len != other.len:
            return False
        if self.len == 0:
            return True
        if self.data.is_null() or other.data.is_null():
            return False
        return _std_memcmp(self.data.as_uref(), other.data.as_uref(), self.len) == 0

    @overload
    @const
    def __eq__(self, other: cref[str]) -> bool:
        """Compare two strings by readonly reference for hash containers."""
        if self.len != other.len:
            return False
        if self.len == 0:
            return True
        if self.data.is_null() or other.data.is_null():
            return False
        return _std_memcmp(self.data.as_uref(), other.data.as_uref(), self.len) == 0

    @const
    def __ne__(self, other: str) -> bool:
        """Return whether two strings differ in UTF-8 bytes."""
        return not self.__eq__(other)

    @const
    def __hash__(self) -> int64:
        """Compute the 64-bit FNV-1a hash matching Cy's hash table runtime."""
        h: int64 = 1469598103934665603
        i: int64 = 0
        while i < self.len:
            b: int64 = self.data[i]
            h = (h ^ b) * 1099511628211
            i = i + 1
        if h == 0:
            return 1
        return h

    @const
    def __str__(self) -> str:
        """Return a value copy of this string."""
        return str(self.data, self.len)

    @interface
    @const
    def codepoint_at(self, byte_offset: int64) -> int64:
        """Decode and return the Unicode scalar value at UTF-8 byte_offset, trapping on invalid UTF-8."""
        if byte_offset < 0 or byte_offset >= self.len:
            _std_trap()
        cp, _width = _std_utf8_decode(self.data, byte_offset, self.len)
        return cp

    @interface
    @const
    def codepoint_len(self) -> int64:
        """Validate UTF-8 and return the number of Unicode scalar values."""
        index: int64 = 0
        count: int64 = 0
        while index < self.len:
            _cp, width = _std_utf8_decode(self.data, index, self.len)
            index = index + width
            count = count + 1
        return count

    @interface
    @const
    def grapheme_len(self) -> int64:
        """Validate UTF-8 and return the count of UAX #29 extended grapheme clusters."""
        index: int64 = 0
        count: int64 = 0
        prev_zwj_ep: bool = False
        cluster_ep: bool = False
        ri_odd: bool = False
        prev_cr: bool = False
        prev_control: bool = False
        prev_hangul: int64 = 0
        prev_prepend: bool = False
        prev_incb: int64 = 0
        while index < self.len:
            cp, width = _std_utf8_decode(self.data, index, self.len)
            is_first: bool = count == 0
            is_extend: bool = _std_unicode_is_extend(cp)
            is_zwj: bool = _std_unicode_is_zwj(cp)
            is_ri: bool = _std_unicode_is_ri(cp)
            is_cr: bool = _std_unicode_is_cr(cp)
            is_lf: bool = _std_unicode_is_lf(cp)
            is_control: bool = _std_unicode_is_control(cp)
            is_boundary_control: bool = is_control or is_cr or is_lf
            hangul_cat: int64 = _std_hangul_category(cp)
            is_prepend: bool = _std_unicode_is_prepend(cp)
            is_ep: bool = _std_unicode_is_ep(cp)
            is_incb_consonant: bool = _std_unicode_is_incb_consonant(cp)
            is_incb_extend: bool = _std_unicode_is_incb_extend(cp)
            is_incb_linker: bool = _std_unicode_is_incb_linker(cp)

            is_ri_pair: bool = is_ri and ri_odd
            is_crlf_pair: bool = prev_cr and is_lf
            is_hangul_pair: bool = _std_hangul_no_break(prev_hangul, hangul_cat)
            is_zwj_ep_pair: bool = prev_zwj_ep and is_ep
            is_incb_extend_pair: bool = prev_incb != 0 and is_incb_extend
            is_incb_pair: bool = prev_incb == 2 and is_incb_consonant

            is_attached: bool = (
                is_extend
                or is_zwj
                or is_zwj_ep_pair
                or is_ri_pair
                or is_crlf_pair
                or is_hangul_pair
                or prev_prepend
                or is_incb_extend_pair
                or is_incb_pair
            )
            break_after_control: bool = prev_control and not is_crlf_pair
            break_before_control: bool = is_boundary_control and not is_crlf_pair
            starts_cluster: bool = (not is_attached) or break_after_control or break_before_control
            if is_first or starts_cluster:
                count = count + 1

            index = index + width
            next_cluster_ep: bool = is_ep if starts_cluster else (cluster_ep or is_ep)
            cluster_ep = next_cluster_ep
            prev_zwj_ep = is_zwj and next_cluster_ep
            ri_odd = is_ri and not ri_odd
            prev_cr = is_cr
            prev_control = is_boundary_control
            prev_hangul = hangul_cat
            prev_prepend = is_prepend
            prev_incb = _std_next_incb_state(
                prev_incb,
                is_incb_consonant,
                is_incb_extend,
                is_incb_linker,
                starts_cluster
            )
        return count
