"""Unit tests for the ``type_desc[T]()`` runtime type-descriptor intrinsic."""

from __future__ import annotations

import re
import unittest

from cyc.hir.module_load_errors import ModuleLoadError
from cyc.hir.semantic_analysis.type_inference import TypeInferError
from tests.integration.lljit_execution_helpers import run_linked_main_value
from tests.integration.ref_model_helpers import compile_source

__all__: list[str] = ["TypeDescriptorIntrinsicUnitTests"]

_DESC_HEADER: str = """
class StdTypeDesc:
    size: int64
    align: int64
    copy_init_fn: uref
    drop_fn: uref
    hash_fn: uref
    eq_fn: uref

def is_null_uref(raw: uref) -> bool:
    return ptr[uint8].from_uref(raw).is_null()

def poison_alloc(byte_len: int64) -> uref:
    raw: uref = alloc(byte_len if byte_len > 0 else 1)
    p: ptr[uint8] = ptr[uint8].from_uref(raw)
    ff: uint8 = 255
    i: int64 = 0
    while i < byte_len:
        p[i] = ff
        i = i + 1
    return raw
"""


def _eval_cy_main(source: str, module_name: str) -> int:
    _, ir = compile_source(source)
    return run_linked_main_value(ir, module_name=module_name)


class TypeDescriptorIntrinsicUnitTests(unittest.TestCase):
    """Verify ``type_desc[T]()`` layout, callbacks, hashing, equality, and unwind safety."""

    def test_scalars_strings_floats_and_pointers_emit_trivial_fast_paths(self) -> None:
        """Verify scalar descriptors have null copy/drop and accurate FNV-1a hash/eq."""

        source = (
            _DESC_HEADER
            + """
def main() -> int64:
    d_i64: ptr[StdTypeDesc] = ptr[StdTypeDesc].from_uref(type_desc[int64]())
    if d_i64().size != 8 or d_i64().align != 8:
        return 1
    if not is_null_uref(d_i64().copy_init_fn) or not is_null_uref(d_i64().drop_fn):
        return 2
    if is_null_uref(d_i64().hash_fn) or is_null_uref(d_i64().eq_fn):
        return 3

    a: int64 = 123456
    b: int64 = 123456
    c: int64 = 654321
    ra: uref = ref(a)
    rb: uref = ref(b)
    rc: uref = ref(c)
    td_i64: uref = type_desc[int64]()
    if type_desc_hash(td_i64, ra) == 0:
        return 4
    if type_desc_hash(td_i64, ra) != type_desc_hash(td_i64, rb):
        return 5
    if not type_desc_eq(td_i64, ra, rb) or type_desc_eq(td_i64, ra, rc):
        return 6

    dst_i64: ptr[int64] = ptr[int64].from_uref(poison_alloc(8))
    type_desc_copy_init(td_i64, dst_i64.as_uref(), ra)
    if dst_i64() != 123456:
        dealloc(dst_i64)
        return 7
    type_desc_drop(td_i64, dst_i64.as_uref(), False)
    dealloc(dst_i64)

    # float64: -0.0 == +0.0 and hashes equal; distinct NaNs hash canonically and eq is False.
    td_f64: uref = type_desc[float64]()
    pz: float64 = 0.0
    nz: float64 = -0.0
    rpz: uref = ref(pz)
    rnz: uref = ref(nz)
    if type_desc_hash(td_f64, rpz) != type_desc_hash(td_f64, rnz):
        return 8
    if not type_desc_eq(td_f64, rpz, rnz):
        return 9
    nan1: float64 = 0.0 / 0.0
    nan2: float64 = -(0.0 / 0.0)
    rn1: uref = ref(nan1)
    rn2: uref = ref(nan2)
    h_nan1: int64 = type_desc_hash(td_f64, rn1)
    h_nan2: int64 = type_desc_hash(td_f64, rn2)
    if h_nan1 == 0 or h_nan1 != h_nan2:
        return 10
    if type_desc_eq(td_f64, rn1, rn2):
        return 11

    # float32 layout and -0.0 normalization.
    d_f32: ptr[StdTypeDesc] = ptr[StdTypeDesc].from_uref(type_desc[float32]())
    if d_f32().size != 4 or d_f32().align != 4:
        return 12
    f32_p: float32 = 0.0
    f32_n: float32 = -0.0
    rf32_p: uref = ref(f32_p)
    rf32_n: uref = ref(f32_n)
    if type_desc_hash(type_desc[float32](), rf32_p) != type_desc_hash(
        type_desc[float32](), rf32_n
    ):
        return 13
    if not type_desc_eq(type_desc[float32](), rf32_p, rf32_n):
        return 14

    # str descriptor: trivial copy/drop, content hash & equality.
    td_str: uref = type_desc[str]()
    d_str: ptr[StdTypeDesc] = ptr[StdTypeDesc].from_uref(td_str)
    if d_str().size != 16 or d_str().align != 8:
        return 15
    if not is_null_uref(d_str().copy_init_fn) or not is_null_uref(d_str().drop_fn):
        return 16
    s1: str = "hello"
    s2: str = "hel" + "lo"
    s3: str = "world"
    rs1: uref = ref(s1)
    rs2: uref = ref(s2)
    rs3: uref = ref(s3)
    if type_desc_hash(td_str, rs1) == 0:
        return 17
    if type_desc_hash(td_str, rs1) != type_desc_hash(td_str, rs2):
        return 18
    if not type_desc_eq(td_str, rs1, rs2) or type_desc_eq(td_str, rs1, rs3):
        return 19

    # bool and ptr[int64] descriptors.
    d_bool: ptr[StdTypeDesc] = ptr[StdTypeDesc].from_uref(type_desc[bool]())
    if d_bool().size != 1 or d_bool().align != 1:
        return 20
    d_ptr: ptr[StdTypeDesc] = ptr[StdTypeDesc].from_uref(type_desc[ptr[int64]]())
    if d_ptr().size != 8 or d_ptr().align != 8:
        return 21
    return 42
"""
        )
        _, ir = compile_source(source)
        self.assertRegex(
            ir, r"@__std_typedesc_[^\s]+ = internal constant \{ i64, i64, ptr, ptr, ptr, ptr \}"
        )
        self.assertNotIn("cy_type_desc", ir)
        self.assertEqual(run_linked_main_value(ir, module_name="unit_td_scalars"), 42)

    def test_classes_custom_lifecycle_hash_eq_and_throwing_callbacks(self) -> None:
        """Verify class descriptors invoke ``__assign__``, ``__del__``, ``__hash__``, and eq."""

        source = (
            _DESC_HEADER
            + """
live_count: int64 = 0
copy_count: int64 = 0

class PaddedTrivial:
    head: uint8
    word: int64
    tail: uint8

class TrackedKey:
    _slot: ptr[int64]

    def __init__(self, v: int64 = 0):
        global live_count
        self._slot = alloc[int64](1)
        self._slot[0] = v
        live_count = live_count + 1

    def __assign__(self, other: cref[TrackedKey]):
        global live_count
        global copy_count
        if not other._slot.is_null() and other._slot[0] == 999:
            raise ValueError("assign boom")
        next_slot: ptr[int64] = ptr[int64].null()
        if not other._slot.is_null():
            next_slot = alloc[int64](1)
            next_slot[0] = other._slot[0]
            live_count = live_count + 1
            copy_count = copy_count + 1
        if not self._slot.is_null():
            dealloc(self._slot)
            live_count = live_count - 1
        self._slot = next_slot

    def __del__(self):
        global live_count
        if not self._slot.is_null():
            dealloc(self._slot)
            self._slot = ptr[int64].null()
            live_count = live_count - 1

    @const
    def __hash__(self) -> int64:
        v: int64 = self._slot[0]
        if v == 777:
            raise ValueError("hash boom")
        if v == 0:
            return 0
        return v * 31

    @const
    def __eq__(self, other: cref[TrackedKey]) -> bool:
        if self._slot[0] == 666 or other._slot[0] == 666:
            raise ValueError("eq boom")
        return self._slot[0] == other._slot[0]

    @const
    def val(self) -> int64:
        return self._slot[0]

def run_checks() -> int64:
    # Trivial padded class has exact padded size 24, align 8, all 4 callbacks NULL.
    d_pad: ptr[StdTypeDesc] = ptr[StdTypeDesc].from_uref(type_desc[PaddedTrivial]())
    if d_pad().size != 24 or d_pad().align != 8:
        return 1
    if (
        not is_null_uref(d_pad().copy_init_fn)
        or not is_null_uref(d_pad().drop_fn)
        or not is_null_uref(d_pad().hash_fn)
        or not is_null_uref(d_pad().eq_fn)
    ):
        return 2

    td_k: uref = type_desc[TrackedKey]()
    d_k: ptr[StdTypeDesc] = ptr[StdTypeDesc].from_uref(td_k)
    if d_k().size != 8 or d_k().align != 8:
        return 3
    if (
        is_null_uref(d_k().copy_init_fn)
        or is_null_uref(d_k().drop_fn)
        or is_null_uref(d_k().hash_fn)
        or is_null_uref(d_k().eq_fn)
    ):
        return 4

    k1 = TrackedKey(10)
    k2 = TrackedKey(10)
    k0 = TrackedKey(0)
    rk1: uref = ref(k1)
    rk2: uref = ref(k2)
    rk0: uref = ref(k0)

    # Copy-init onto poisoned memory must NOT drop garbage pointer!
    raw_dst: uref = poison_alloc(d_k().size)
    type_desc_copy_init(td_k, raw_dst, rk1)
    dst_k: ptr[TrackedKey] = ptr[TrackedKey].from_uref(raw_dst)
    if dst_k().val() != 10 or copy_count != 1:
        return 5
    if not type_desc_eq(td_k, raw_dst, rk2):
        return 6
    if type_desc_hash(td_k, rk1) != 310:
        return 7
    # Hash returning 0 must normalize to 1.
    if type_desc_hash(td_k, rk0) != 1:
        return 8

    type_desc_drop(td_k, raw_dst, False)
    dealloc(raw_dst)

    # Throwing callbacks unwind cleanly into caller try/except.
    bad_copy = TrackedKey(999)
    bad_hash = TrackedKey(777)
    bad_eq = TrackedKey(666)
    rbc: uref = ref(bad_copy)
    rbh: uref = ref(bad_hash)
    rbe: uref = ref(bad_eq)

    caught: int64 = 0
    tmp_slot: uref = poison_alloc(d_k().size)
    try:
        type_desc_copy_init(td_k, tmp_slot, rbc)
    except ValueError:
        caught = caught + 1
    dealloc(tmp_slot)

    try:
        ignored_h: int64 = type_desc_hash(td_k, rbh)
    except ValueError:
        caught = caught + 1

    try:
        ignored_eq: bool = type_desc_eq(td_k, rbe, rk1)
    except ValueError:
        caught = caught + 1

    if caught != 3:
        return 9
    return 42

def main() -> int64:
    rc: int64 = run_checks()
    if rc != 42:
        return rc
    if live_count != 0:
        return 100 + live_count
    return 42
"""
        )
        self.assertEqual(_eval_cy_main(source, "unit_td_classes"), 42)

    def test_nested_generics_tuples_variants_arrays_and_clean_callables(self) -> None:
        """Verify composite descriptors across generics, tuples, variants, arrays, and callables."""

        source = (
            _DESC_HEADER
            + """
live_items: int64 = 0

class Item:
    _p: ptr[int64]

    def __init__(self, v: int64 = 0):
        global live_items
        self._p = alloc[int64](1)
        self._p[0] = v
        live_items = live_items + 1

    def __assign__(self, other: cref[Item]):
        global live_items
        if not other._p.is_null() and other._p[0] == 999:
            raise ValueError("item boom")
        nxt: ptr[int64] = ptr[int64].null()
        if not other._p.is_null():
            nxt = alloc[int64](1)
            nxt[0] = other._p[0]
            live_items = live_items + 1
        if not self._p.is_null():
            dealloc(self._p)
            live_items = live_items - 1
        self._p = nxt

    def __del__(self):
        global live_items
        if not self._p.is_null():
            dealloc(self._p)
            self._p = ptr[int64].null()
            live_items = live_items - 1

    @const
    def __hash__(self) -> int64:
        return self._p[0] * 17 + 3

    @const
    def __eq__(self, other: cref[Item]) -> bool:
        return self._p[0] == other._p[0]

    @const
    def value(self) -> int64:
        return self._p[0]

    def set_val(self, v: int64):
        self._p[0] = v

class Pair[A, B]:
    first: A
    second: B

    def __init__(self, a: A, b: B):
        self.first = a
        self.second = b

def check_all() -> int64:
    # 1. Nested generic class without custom __assign__, with non-trivial fields + rollback.
    td_pair: uref = type_desc[Pair[Item, Item]]()
    d_pair: ptr[StdTypeDesc] = ptr[StdTypeDesc].from_uref(td_pair)
    if is_null_uref(d_pair().copy_init_fn) or is_null_uref(d_pair().drop_fn):
        return 1
    if not is_null_uref(d_pair().hash_fn) or not is_null_uref(d_pair().eq_fn):
        return 2
    ok_pair = Pair[Item, Item](Item(11), Item(22))
    r_ok: uref = ref(ok_pair)
    dst_pair: uref = poison_alloc(d_pair().size)
    type_desc_copy_init(td_pair, dst_pair, r_ok)
    p_view: ptr[Pair[Item, Item]] = ptr[Pair[Item, Item]].from_uref(dst_pair)
    if p_view().first.value() != 11 or p_view().second.value() != 22:
        return 3
    type_desc_drop(td_pair, dst_pair, False)
    dealloc(dst_pair)

    bad_pair = Pair[Item, Item](Item(10), Item(20))
    bad_pair.second.set_val(999)
    r_bad: uref = ref(bad_pair)
    before_bad: int64 = live_items
    rb_slot: uref = poison_alloc(d_pair().size)
    caught_pair: int64 = 0
    try:
        type_desc_copy_init(td_pair, rb_slot, r_bad)
    except ValueError:
        caught_pair = 1
    dealloc(rb_slot)
    if caught_pair != 1 or live_items != before_bad:
        return 4

    # 2. Tuple[Item, int64]: deep copy, drop, hash, eq, and mid-copy rollback.
    td_tup: uref = type_desc[tuple[Item, int64]]()
    d_tup: ptr[StdTypeDesc] = ptr[StdTypeDesc].from_uref(td_tup)
    if (
        is_null_uref(d_tup().copy_init_fn)
        or is_null_uref(d_tup().drop_fn)
        or is_null_uref(d_tup().hash_fn)
        or is_null_uref(d_tup().eq_fn)
    ):
        return 5
    t1: tuple[Item, int64] = (Item(5), 100)
    t2: tuple[Item, int64] = (Item(5), 100)
    t3: tuple[Item, int64] = (Item(6), 100)
    rt1: uref = ref(t1)
    rt2: uref = ref(t2)
    rt3: uref = ref(t3)
    if type_desc_hash(td_tup, rt1) != type_desc_hash(td_tup, rt2):
        return 6
    if not type_desc_eq(td_tup, rt1, rt2) or type_desc_eq(td_tup, rt1, rt3):
        return 7
    tup_dst: uref = poison_alloc(d_tup().size)
    type_desc_copy_init(td_tup, tup_dst, rt1)
    if not type_desc_eq(td_tup, tup_dst, rt2):
        return 8
    type_desc_drop(td_tup, tup_dst, False)
    dealloc(tup_dst)

    # 3. Variant (Item | int64): tagged copy, drop, hash, eq.
    td_var: uref = type_desc[Item | int64]()
    d_var: ptr[StdTypeDesc] = ptr[StdTypeDesc].from_uref(td_var)
    if (
        is_null_uref(d_var().copy_init_fn)
        or is_null_uref(d_var().drop_fn)
        or is_null_uref(d_var().hash_fn)
        or is_null_uref(d_var().eq_fn)
    ):
        return 9
    v1: Item | int64 = Item(33)
    v2: Item | int64 = Item(33)
    v3: Item | int64 = 33
    rv1: uref = ref(v1)
    rv2: uref = ref(v2)
    rv3: uref = ref(v3)
    if type_desc_hash(td_var, rv1) != type_desc_hash(td_var, rv2):
        return 10
    if not type_desc_eq(td_var, rv1, rv2) or type_desc_eq(td_var, rv1, rv3):
        return 11
    var_dst: uref = poison_alloc(d_var().size)
    type_desc_copy_init(td_var, var_dst, rv1)
    if not type_desc_eq(td_var, var_dst, rv2):
        return 12
    type_desc_drop(td_var, var_dst, False)
    dealloc(var_dst)

    # 4. Fixed array[Item, 2]: copy, drop, eq, null hash.
    td_arr: uref = type_desc[array[Item, 2]]()
    d_arr: ptr[StdTypeDesc] = ptr[StdTypeDesc].from_uref(td_arr)
    if (
        is_null_uref(d_arr().copy_init_fn)
        or is_null_uref(d_arr().drop_fn)
        or not is_null_uref(d_arr().hash_fn)
        or is_null_uref(d_arr().eq_fn)
    ):
        return 13
    a1: array[Item, 2] = array[Item, 2]([Item(1), Item(2)])
    ra1: uref = ref(a1)
    arr_dst: uref = poison_alloc(d_arr().size)
    type_desc_copy_init(td_arr, arr_dst, ra1)
    if not type_desc_eq(td_arr, arr_dst, ra1):
        return 14
    type_desc_drop(td_arr, arr_dst, False)
    dealloc(arr_dst)

    # 5. Clean callable closure: copy retains captured environment, drop releases it, null hash/eq.
    td_fn: uref = type_desc[callable[[int64], int64]]()
    d_fn: ptr[StdTypeDesc] = ptr[StdTypeDesc].from_uref(td_fn)
    if d_fn().size != 16 or d_fn().align != 8:
        return 15
    if (
        is_null_uref(d_fn().copy_init_fn)
        or is_null_uref(d_fn().drop_fn)
        or not is_null_uref(d_fn().hash_fn)
        or not is_null_uref(d_fn().eq_fn)
    ):
        return 16
    captured = Item(7)
    fn_val: callable[[int64], int64] = lambda x: x + captured.value()
    rfn: uref = ref(fn_val)
    fn_dst: uref = poison_alloc(d_fn().size)
    type_desc_copy_init(td_fn, fn_dst, rfn)
    copied_fn: ptr[callable[[int64], int64]] = ptr[callable[[int64], int64]].from_uref(fn_dst)
    if copied_fn()(35) != 42:
        return 17
    type_desc_drop(td_fn, fn_dst, False)
    dealloc(fn_dst)
    return 42

def main() -> int64:
    rc: int64 = check_all()
    if rc != 42:
        return rc
    if live_items != 0:
        return 200 + live_items
    return 42
"""
        )
        self.assertEqual(_eval_cy_main(source, "unit_td_composites"), 42)

    def test_descriptor_deduplication_and_diagnostics(self) -> None:
        """Verify repeated ``type_desc[T]()`` shares one constant global and rejects bad calls."""

        _, ir = compile_source(
            """
            def a() -> uref:
                return type_desc[int64]()

            def b() -> uref:
                return type_desc[int64]()

            def main() -> int64:
                da: uref = a()
                db: uref = b()
                return 0 if da == db else 1
            """
        )
        matches = re.findall(r"@__std_typedesc_int64_[0-9a-f]{16}\s*=", ir)
        self.assertEqual(len(matches), 1)

        with self.assertRaises((ModuleLoadError, TypeInferError)):
            _ = compile_source(
                """
                def main() -> int64:
                    bad: uref = type_desc()
                    return 0
                """
            )

        with self.assertRaises((ModuleLoadError, TypeInferError)):
            _ = compile_source(
                """
                def main() -> int64:
                    bad: uref = type_desc[int64](1)
                    return 0
                """
            )


if __name__ == "__main__":
    _ = unittest.main()
