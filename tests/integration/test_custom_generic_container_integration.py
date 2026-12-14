"""End-to-end integration tests for pure-Cy generic containers built on ``ptr[T]``."""

from __future__ import annotations

import textwrap
import unittest

from tests.integration.lljit_execution_helpers import run_linked_main_value
from tests.integration.ref_model_helpers import compile_source

__all__: list[str] = ["CustomGenericContainerIntegrationTests"]


def _compose_cy(*sections: str) -> str:
    return "\n\n".join(textwrap.dedent(section).strip() for section in sections) + "\n"


_TRACKED_RESOURCE_PREAMBLE: str = """
live_resources: int64 = 0
destroy_order_hash: int64 = 0

class TrackedResource:
    _slot: ptr[int64]

    def __init__(self, v: int64 = 0):
        global live_resources
        if v == 888:
            raise ValueError("ctor boom")
        self._slot = alloc[int64](1)
        self._slot[0] = v
        live_resources = live_resources + 1

    def __assign__(self, other: cref[TrackedResource]):
        global live_resources
        global destroy_order_hash
        if not other._slot.is_null() and other._slot[0] == 999:
            raise ValueError("copy boom")
        next_slot: ptr[int64] = ptr[int64].null()
        if not other._slot.is_null():
            next_slot = alloc[int64](1)
            next_slot[0] = other._slot[0]
            live_resources = live_resources + 1
        if not self._slot.is_null():
            destroy_order_hash = destroy_order_hash * 131 + self._slot[0]
            dealloc(self._slot)
            live_resources = live_resources - 1
        self._slot = next_slot

    @const
    def get(self) -> int64:
        return self._slot[0]

    def set_val(self, v: int64):
        self._slot[0] = v

    def __del__(self):
        global live_resources
        global destroy_order_hash
        if not self._slot.is_null():
            destroy_order_hash = destroy_order_hash * 131 + self._slot[0]
            dealloc(self._slot)
            self._slot = ptr[int64].null()
            live_resources = live_resources - 1
"""

_MINILIST_PREAMBLE: str = """
class MiniList[T]:
    _data: ptr[T]
    _len: int64
    _cap: int64

    def __init__(self):
        self._data = ptr[T]()
        self._len = 0
        self._cap = 0

    def _grow(self, min_cap: int64):
        if alignof[T]() < 1 or sizeof[T]() < 0:
            raise ValueError("invalid layout")
        new_cap: int64 = 2 if self._cap == 0 else self._cap * 2
        while new_cap < min_cap:
            new_cap = new_cap * 2
        byte_len: int64 = sizeof[T]() * new_cap
        raw_mem: uref = alloc(byte_len if byte_len > 0 else 1)
        new_data: ptr[T] = ptr[T].from_uref(raw_mem)
        copied: int64 = 0
        try:
            while copied < self._len:
                ptr_init[T](new_data + copied, (self._data + copied)())
                copied = copied + 1
        except ValueError:
            while copied > 0:
                copied = copied - 1
                ptr_destroy[T](new_data + copied)
            dealloc(new_data)
            raise
        old_idx: int64 = self._len
        while old_idx > 0:
            old_idx = old_idx - 1
            ptr_destroy[T](self._data + old_idx)
        dealloc(self._data)
        self._data = new_data
        self._cap = new_cap

    def append(self, value: T):
        if self._len == self._cap:
            self._grow(self._len + 1)
        ptr_init[T](self._data + self._len, value)
        self._len = self._len + 1

    @const
    def __len__(self) -> int64:
        return self._len

    @overload
    def __getitem__(self, i: int64) -> ref[T]:
        if i < 0 or i >= self._len:
            raise RuntimeError("MiniList index out of range")
        return (self._data + i).as_ref()

    @overload
    @const
    def __getitem__(self, i: int64) -> cref[T]:
        if i < 0 or i >= self._len:
            raise RuntimeError("MiniList index out of range")
        return (self._data + i).as_cref()

    def __assign__(self, other: cref[MiniList[T]]):
        new_len: int64 = len(other)
        new_data: ptr[T] = ptr[T].null()
        copied: int64 = 0
        if new_len > 0:
            byte_len: int64 = sizeof[T]() * new_len
            new_data = ptr[T].from_uref(alloc(byte_len if byte_len > 0 else 1))
            try:
                while copied < new_len:
                    ptr_init[T](new_data + copied, other[copied])
                    copied = copied + 1
            except ValueError:
                while copied > 0:
                    copied = copied - 1
                    ptr_destroy[T](new_data + copied)
                dealloc(new_data)
                raise
        idx: int64 = self._len
        while idx > 0:
            idx = idx - 1
            ptr_destroy[T](self._data + idx)
        dealloc(self._data)
        self._data = new_data
        self._len = new_len
        self._cap = new_len

    def __del__(self):
        idx: int64 = self._len
        while idx > 0:
            idx = idx - 1
            ptr_destroy[T](self._data + idx)
        dealloc(self._data)
        self._data = ptr[T].null()
        self._len = 0
        self._cap = 0
"""

_MINIDICT_PREAMBLE: str = """
class MiniDict[K, V]:
    _states: ptr[uint8]
    _keys: ptr[K]
    _values: ptr[V]
    _len: int64
    _cap: int64

    def __init__(self):
        self._states = ptr[uint8]()
        self._keys = ptr[K]()
        self._values = ptr[V]()
        self._len = 0
        self._cap = 0

    @const
    def _bucket_for(self, key: K, cap: int64) -> int64:
        mask: int64 = cap - 1
        h: int64 = key * 2654435761
        if h < 0:
            h = -h
        return h & mask

    def _init_empty_tables(self, cap: int64):
        if sizeof[K]() < 0 or sizeof[V]() < 0 or alignof[V]() < 1:
            raise ValueError("invalid dict layout")
        self._states = alloc[uint8](cap)
        zero: uint8 = 0
        i: int64 = 0
        while i < cap:
            self._states[i] = zero
            i = i + 1
        self._keys = alloc[K](cap)
        self._values = alloc[V](cap)
        self._cap = cap
        self._len = 0

    def _rehash(self, new_cap: int64):
        old_states: ptr[uint8] = self._states
        old_keys: ptr[K] = self._keys
        old_values: ptr[V] = self._values
        old_cap: int64 = self._cap

        self._init_empty_tables(new_cap)
        i: int64 = 0
        while i < old_cap:
            if old_states[i] == 1:
                self[old_keys[i]] = old_values[i]
                ptr_destroy[K](old_keys + i)
                ptr_destroy[V](old_values + i)
            i = i + 1
        dealloc(old_states)
        dealloc(old_keys)
        dealloc(old_values)

    @const
    def _find_occupied(self, key: K) -> int64:
        if self._cap == 0:
            return -1
        mask: int64 = self._cap - 1
        idx: int64 = self._bucket_for(key, self._cap)
        probes: int64 = 0
        while probes < self._cap:
            st: uint8 = self._states[idx]
            if st == 0:
                return -1
            if st == 1 and self._keys[idx] == key:
                return idx
            idx = (idx + 1) & mask
            probes = probes + 1
        return -1

    @const
    def __len__(self) -> int64:
        return self._len

    @const
    def __contains__(self, key: cref[K]) -> bool:
        k: K = key
        return self._find_occupied(k) >= 0

    def __setitem__(self, key: K, value: V):
        if self._cap == 0:
            self._init_empty_tables(4)
        elif (self._len + 1) * 2 > self._cap:
            self._rehash(self._cap * 2)

        mask: int64 = self._cap - 1
        idx: int64 = self._bucket_for(key, self._cap)
        first_tombstone: int64 = -1
        probes: int64 = 0
        while probes < self._cap:
            st: uint8 = self._states[idx]
            if st == 0:
                target: int64 = first_tombstone if first_tombstone >= 0 else idx
                ptr_init[K](self._keys + target, key)
                ptr_init[V](self._values + target, value)
                occupied: uint8 = 1
                self._states[target] = occupied
                self._len = self._len + 1
                return
            if st == 1 and self._keys[idx] == key:
                (self._values + idx)() = value
                return
            if st == 2 and first_tombstone < 0:
                first_tombstone = idx
            idx = (idx + 1) & mask
            probes = probes + 1

    @overload
    @const
    def __getitem__(self, key: K) -> cref[V]:
        slot: int64 = self._find_occupied(key)
        if slot < 0:
            raise RuntimeError("missing key")
        return (self._values + slot).as_cref()

    @overload
    def __getitem__(self, key: K) -> ref[V]:
        slot: int64 = self._find_occupied(key)
        if slot < 0:
            raise RuntimeError("missing key")
        return (self._values + slot).as_ref()

    def remove(self, key: K):
        slot: int64 = self._find_occupied(key)
        if slot < 0:
            raise RuntimeError("missing key")
        ptr_destroy[K](self._keys + slot)
        ptr_destroy[V](self._values + slot)
        tomb: uint8 = 2
        self._states[slot] = tomb
        self._len = self._len - 1

    def _clear_and_free(self):
        i: int64 = 0
        while i < self._cap:
            if self._states[i] == 1:
                ptr_destroy[K](self._keys + i)
                ptr_destroy[V](self._values + i)
            i = i + 1
        dealloc(self._states)
        dealloc(self._keys)
        dealloc(self._values)
        self._states = ptr[uint8].null()
        self._keys = ptr[K].null()
        self._values = ptr[V].null()
        self._len = 0
        self._cap = 0

    def __assign__(self, other: cref[MiniDict[K, V]]):
        staging = MiniDict[K, V]()
        if other._cap > 0:
            staging._init_empty_tables(other._cap)
            i: int64 = 0
            while i < other._cap:
                if other._states[i] == 1:
                    staging[other._keys[i]] = other._values[i]
                i = i + 1
        self._clear_and_free()
        self._states = staging._states
        self._keys = staging._keys
        self._values = staging._values
        self._len = staging._len
        self._cap = staging._cap
        staging._states = ptr[uint8].null()
        staging._keys = ptr[K].null()
        staging._values = ptr[V].null()
        staging._len = 0
        staging._cap = 0

    def __del__(self):
        self._clear_and_free()
"""


class CustomGenericContainerIntegrationTests(unittest.TestCase):
    """Prove pure-Cy ``MiniList[T]`` and ``MiniDict[K, V]`` match value-semantics contracts."""

    def test_minilist_value_semantics_lvalue_subscripts_and_composites(self) -> None:
        """Verify ``MiniList[T]`` deep copy, lvalue subscripting, and composite nesting."""

        _, ir = compile_source(
            _compose_cy(
                _TRACKED_RESOURCE_PREAMBLE,
                _MINILIST_PREAMBLE,
                """
            class Holder:
                items: MiniList[TrackedResource]

                def __init__(self, src: cref[MiniList[TrackedResource]]):
                    self.items = src

            def sum_const_list(xs: cref[MiniList[TrackedResource]]) -> int64:
                total: int64 = 0
                i: int64 = 0
                while i < len(xs):
                    c: cref[TrackedResource] = cref(xs[i])
                    total = total + c.get()
                    i = i + 1
                return total

            def mutate_by_value(xs: MiniList[TrackedResource]) -> int64:
                xs[0] = TrackedResource(500)
                xs.append(TrackedResource(600))
                return sum_const_list(xs)

            def build_five() -> MiniList[TrackedResource]:
                out = MiniList[TrackedResource]()
                out.append(TrackedResource(10))
                out.append(TrackedResource(20))
                out.append(TrackedResource(30))
                out.append(TrackedResource(40))
                out.append(TrackedResource(50))
                return out

            def exercise() -> int64:
                xs = build_five()
                if len(xs) != 5 or sum_const_list(xs) != 150:
                    return 1

                # Lvalue subscripting through ref[T] return and ref(xs[i])
                xs[1] = TrackedResource(25)
                r2: ref[TrackedResource] = ref(xs[2])
                r2().set_val(35)
                if sum_const_list(xs) != 160:
                    return 2

                # Copy-init, by-value parameter isolation, and reassignment
                copied = xs
                if mutate_by_value(xs) != 1250:
                    return 3
                if sum_const_list(xs) != 160 or sum_const_list(copied) != 160:
                    return 4

                short_list = MiniList[TrackedResource]()
                short_list.append(TrackedResource(7))
                copied = short_list
                if len(copied) != 1 or sum_const_list(copied) != 7:
                    return 5
                copied = build_five()
                if len(copied) != 5 or sum_const_list(copied) != 150:
                    return 6

                # Nesting inside tuple, variant/union, and outer class
                packed: tuple[MiniList[TrackedResource], int64] = (short_list, 9)
                packed_copy = packed
                if sum_const_list(packed_copy[0]) + packed_copy[1] != 16:
                    return 7

                either: MiniList[TrackedResource] | int64 = short_list
                either_copy = either
                either_copy = 123
                if not isinstance(either_copy, int64):
                    return 8

                holder = Holder(xs)
                holder_copy = holder
                holder.items[0] = TrackedResource(1)
                if sum_const_list(holder_copy.items) != 160:
                    return 9
                return 0

            def main() -> int64:
                rc: int64 = exercise()
                if rc != 0:
                    return rc
                if live_resources != 0:
                    return 200 + live_resources
                return 42
            """,
            )
        )
        self.assertNotIn("__cy_legacy_exc_state", ir)
        self.assertEqual(run_linked_main_value(ir, module_name="minilist_value"), 42)

    def test_nested_minilist_matrix_and_reverse_destruction_order(self) -> None:
        """Verify ``MiniList[MiniList[TrackedResource]]`` and reverse RAII slot destruction."""

        _, ir = compile_source(
            _compose_cy(
                _TRACKED_RESOURCE_PREAMBLE,
                _MINILIST_PREAMBLE,
                """
            def make_matrix() -> MiniList[MiniList[TrackedResource]]:
                m = MiniList[MiniList[TrackedResource]]()
                m.append(MiniList[TrackedResource]())
                m.append(MiniList[TrackedResource]())
                m[0].append(TrackedResource(10))
                m[0].append(TrackedResource(20))
                m[1].append(TrackedResource(30))
                return m

            def check_matrix() -> int64:
                m = make_matrix()
                m_copy = m
                m[0].append(TrackedResource(40))
                ref(m[1][0])().set_val(99)

                if len(m[0]) != 3 or len(m_copy[0]) != 2:
                    return 1
                if m[1][0].get() != 99 or m_copy[1][0].get() != 30:
                    return 2
                return 0

            def push_item(xs: ref[MiniList[TrackedResource]], v: int64):
                xs().append(TrackedResource(v))

            def check_reverse_order() -> int64:
                global destroy_order_hash
                ordered = MiniList[TrackedResource]()
                push_item(ref(ordered), 1)
                push_item(ref(ordered), 2)
                push_item(ref(ordered), 3)
                # Reset hash right before scope exit so only ordered's reverse dtor runs.
                destroy_order_hash = 0
                return 0

            def main() -> int64:
                rc: int64 = check_matrix()
                if rc != 0:
                    return rc
                if live_resources != 0:
                    return 100 + live_resources
                rc2: int64 = check_reverse_order()
                if rc2 != 0:
                    return rc2
                expected_hash: int64 = ((0 * 131 + 3) * 131 + 2) * 131 + 1
                if destroy_order_hash != expected_hash:
                    return 21
                if live_resources != 0:
                    return 200 + live_resources
                return 42
            """,
            )
        )
        self.assertEqual(run_linked_main_value(ir, module_name="minilist_nested"), 42)

    def test_minilist_zero_cost_exception_unwind_leaks_nothing(self) -> None:
        """Verify mid-copy and mid-scope zero-cost EH unwinding leaks zero resources."""

        _, ir = compile_source(
            _compose_cy(
                _TRACKED_RESOURCE_PREAMBLE,
                _MINILIST_PREAMBLE,
                """
            def take_pair(
                first: MiniList[TrackedResource],
                second: MiniList[TrackedResource]
            ) -> int64:
                return len(first) + len(second)

            def throw_with_nested_matrix(finally_counter: ref[int64]):
                m = MiniList[MiniList[TrackedResource]]()
                m.append(MiniList[TrackedResource]())
                m[0].append(TrackedResource(11))
                m[0].append(TrackedResource(22))
                try:
                    m[0].append(TrackedResource(888))
                finally:
                    finally_counter() = finally_counter() + len(m[0])

            def run_unwind_suite() -> int64:
                good = MiniList[TrackedResource]()
                good.append(TrackedResource(1))
                good.append(TrackedResource(2))

                poison = MiniList[TrackedResource]()
                poison.append(TrackedResource(5))
                poison.append(TrackedResource(50))
                poison[1].set_val(999)

                # 1. Copy-initialization throws mid-copy
                caught_init: int64 = 0
                try:
                    failed_copy = poison
                    if len(failed_copy) == 99:
                        return 99
                except ValueError:
                    caught_init = 1
                if caught_init != 1:
                    return 1

                # 2. Reassignment throws mid-copy while preserving existing target
                caught_assign: int64 = 0
                survivor = good
                try:
                    survivor = poison
                except ValueError:
                    caught_assign = 1
                if caught_assign != 1 or len(survivor) != 2 or survivor[1].get() != 2:
                    return 2

                # 3. Second by-value argument snapshot throws after first snapshot succeeded
                caught_arg: int64 = 0
                try:
                    if take_pair(good, poison) < 0:
                        return 98
                except ValueError:
                    caught_arg = 1
                if caught_arg != 1:
                    return 3

                # 4. Constructor inside nested matrix throws across try/finally
                finally_seen: int64 = 0
                caught_nested: int64 = 0
                try:
                    throw_with_nested_matrix(ref(finally_seen))
                except ValueError:
                    caught_nested = 1
                if caught_nested != 1 or finally_seen != 2:
                    return 4
                return 0

            def main() -> int64:
                rc: int64 = run_unwind_suite()
                if rc != 0:
                    return rc
                if live_resources != 0:
                    return 200 + live_resources
                return 42
            """,
            )
        )
        self.assertNotIn("__cy_legacy_exc_state", ir)
        self.assertEqual(run_linked_main_value(ir, module_name="minilist_unwind"), 42)

    def test_minidict_generic_protocols_rehash_nested_values_and_unwind(self) -> None:
        """Verify pure-Cy ``MiniDict[K, V]`` indexing, ``in``, ``len``, rehash, copy, and EH."""

        _, ir = compile_source(
            _compose_cy(
                _TRACKED_RESOURCE_PREAMBLE,
                _MINILIST_PREAMBLE,
                _MINIDICT_PREAMBLE,
                """
            def lookup_const(
                d: cref[MiniDict[int64, TrackedResource]],
                k: int64
            ) -> int64:
                if k not in d:
                    return -1
                return d[k].get()

            def mutate_dict_copy(d: MiniDict[int64, TrackedResource]) -> int64:
                d[1] = TrackedResource(777)
                return d[1].get()

            def build_dict() -> MiniDict[int64, TrackedResource]:
                d = MiniDict[int64, TrackedResource]()
                i: int64 = 1
                while i <= 10:
                    d[i] = TrackedResource(i * 10)
                    i = i + 1
                return d

            def run_dict_suite() -> int64:
                d = build_dict()
                if len(d) != 10 or 5 not in d or 99 in d:
                    return 1
                if lookup_const(d, 7) != 70 or lookup_const(d, 99) != -1:
                    return 2

                # Overwrite via __setitem__, mutate via __getitem__ -> ref[V]
                d[3] = TrackedResource(333)
                r4: ref[TrackedResource] = ref(d[4])
                r4().set_val(444)
                if lookup_const(d, 3) != 333 or lookup_const(d, 4) != 444:
                    return 3

                # Removal and tombstone slot reuse
                d.remove(3)
                if 3 in d or len(d) != 9:
                    return 4
                d[3] = TrackedResource(303)
                if 3 not in d or len(d) != 10 or lookup_const(d, 3) != 303:
                    return 5

                # Deep value copy and by-value parameter isolation
                d_copy = d
                if mutate_dict_copy(d) != 777:
                    return 6
                if lookup_const(d, 1) != 10 or lookup_const(d_copy, 1) != 10:
                    return 7

                # Nested custom containers: MiniDict[int64, MiniList[TrackedResource]]
                grouped = MiniDict[int64, MiniList[TrackedResource]]()
                row = MiniList[TrackedResource]()
                row.append(TrackedResource(12))
                row.append(TrackedResource(30))
                grouped[1] = row
                grouped[1].append(TrackedResource(58))
                grouped_copy = grouped
                if len(grouped_copy[1]) != 3 or grouped_copy[1][2].get() != 58:
                    return 8

                # Missing key unwinds KeyError cleanly; poison value unwinds mid-copy cleanly
                caught_key: int64 = 0
                try:
                    missing = d[404].get()
                    if missing == 1:
                        return 97
                except RuntimeError:
                    caught_key = 1
                if caught_key != 1:
                    return 9

                d[10].set_val(999)
                caught_copy: int64 = 0
                try:
                    d_bad = d
                    if len(d_bad) == 999:
                        return 96
                except ValueError:
                    caught_copy = 1
                if caught_copy != 1:
                    return 10
                return 0

            def main() -> int64:
                rc: int64 = run_dict_suite()
                if rc != 0:
                    return rc
                if live_resources != 0:
                    return 200 + live_resources
                return 42
            """,
            )
        )
        self.assertNotIn("__cy_legacy_exc_state", ir)
        self.assertEqual(run_linked_main_value(ir, module_name="minidict_suite"), 42)


if __name__ == "__main__":
    _ = unittest.main()
