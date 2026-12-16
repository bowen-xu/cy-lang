"""Unit tests for Phase 4 Step 4.0 protocols: __contains__, Hashable, and __next_opt__."""

from __future__ import annotations

import unittest

from cyc.hir.module_load_errors import ModuleLoadError
from cyc.hir.nodes import HirClass, HirPrimitiveType, PrimitiveKind
from tests.integration.lljit_execution_helpers import run_linked_main_value
from tests.integration.ref_model_helpers import compile_source

__all__: list[str] = ["Phase4ProtocolUnitTests"]


def _eval_cy_main(source: str, module_name: str) -> tuple[str, int]:
    _, ir = compile_source(source)
    return ir, run_linked_main_value(ir, module_name=module_name)


class Phase4ProtocolUnitTests(unittest.TestCase):
    """Verify __contains__, Hashable generic constraints, and __next_opt__ zero-EH loops."""

    def test_contains_protocol_precedes_sequence_fallback_and_boxes_variants(self) -> None:
        """Verify __contains__(cref[T]) takes precedence over __len__/__getitem__ and boxes variant needles."""

        source = """
class Bag:
    target: int64
    contains_calls: int64

    def __init__(self, target: int64):
        self.target = target
        self.contains_calls = 0

    @const
    def __len__(self) -> int64:
        return 1

    @const
    def __getitem__(self, index: int64) -> int64:
        return 999

    @const
    def __contains__(self, value: cref[variant[int64, str]]) -> bool:
        v: variant[int64, str] = value
        if isinstance(v, int64):
            return v == self.target
        return False

def check_cref(b: cref[Bag]) -> int64:
    hit: int64 = 1 if (42 in b) else 0
    miss: int64 = 1 if (999 not in b) else 0
    str_miss: int64 = 1 if ("42" not in b) else 0
    return hit * 100 + miss * 10 + str_miss

def main() -> int64:
    bag = Bag(42)
    return check_cref(bag)
"""
        _, value = _eval_cy_main(source, "phase4_contains_protocol")
        self.assertEqual(value, 111)

    def test_hashable_generic_constraint_records_type_args_and_rejects_unhashable(self) -> None:
        """Verify K: Hashable accepts hashable types, records generic_type_args, and rejects unhashable ones."""

        valid_source = """
class Key:
    v: int64

    def __init__(self, v: int64 = 0):
        self.v = v

    @const
    def __hash__(self) -> int64:
        return self.v

    @const
    def __eq__(self, other: cref[Key]) -> bool:
        return self.v == other.v

class Table[K: Hashable, V]:
    count: int64

    def __init__(self):
        self.count = 0

def main() -> int64:
    t1 = Table[int64, str]()
    t2 = Table[str, int64]()
    t3 = Table[Key, int64]()
    return t1.count + t2.count + t3.count
"""
        hir_module, _ = compile_source(valid_source)
        table_i64 = next(
            decl
            for decl in hir_module.declarations
            if isinstance(decl, HirClass)
            and decl.is_generic_class_instance
            and decl.generic_class_template is not None
            and decl.generic_class_template.name == "Table"
            and len(decl.generic_type_args) == 2
            and isinstance(decl.generic_type_args[0], HirPrimitiveType)
            and decl.generic_type_args[0].kind == PrimitiveKind.INT64
        )
        self.assertEqual(len(table_i64.generic_type_args), 2)

        unhashable_class_source = """
class Unhashable:
    v: int64

class Table[K: Hashable, V]:
    count: int64

def main() -> int64:
    t = Table[Unhashable, int64]()
    return t.count
"""
        with self.assertRaisesRegex(ModuleLoadError, "must define __hash__"):
            _ = compile_source(unhashable_class_source)

        callable_key_source = """
class Table[K: Hashable, V]:
    count: int64

def main() -> int64:
    t = Table[callable[[int64], int64], int64]()
    return t.count
"""
        with self.assertRaisesRegex(ModuleLoadError, "callable type .* is not hashable"):
            _ = compile_source(callable_key_source)

    def test_next_opt_fast_cursor_eliminates_stop_iteration_eh_and_cleans_resources(self) -> None:
        """Verify __next_opt__ avoids StopIteration EH and cleans up destructible loop targets cleanly."""

        source = """
LIVE: int64 = 0

class Item:
    val: int64

    @overload
    def __init__(self):
        global LIVE
        self.val = 0
        LIVE = LIVE + 1

    @overload
    def __init__(self, v: int64):
        global LIVE
        self.val = v
        LIVE = LIVE + 1

    def __assign__(self, other: cref[Item]) -> None:
        global LIVE
        if self.val == 0:
            LIVE = LIVE + 1
        self.val = other.val

    def __del__(self) -> None:
        global LIVE
        LIVE = LIVE - 1

class FastRangeIter:
    cur: int64
    stop: int64

    def __init__(self, stop: int64):
        self.cur = 0
        self.stop = stop

    def __next__(self) -> int64:
        if self.cur >= self.stop:
            raise StopIteration()
        v: int64 = self.cur
        self.cur = self.cur + 1
        return v

    def __next_opt__(self, out: ptr[int64]) -> bool:
        if self.cur >= self.stop:
            return False
        ptr_init[int64](out, self.cur)
        self.cur = self.cur + 1
        return True

class FastRange:
    stop: int64

    def __init__(self, stop: int64):
        self.stop = stop

    def __iter__(self) -> FastRangeIter:
        return FastRangeIter(self.stop)

class ItemIter:
    cur: int64
    stop: int64

    def __init__(self, stop: int64):
        self.cur = 0
        self.stop = stop

    def __next__(self) -> Item:
        if self.cur >= self.stop:
            raise StopIteration()
        v: int64 = self.cur + 1
        self.cur = self.cur + 1
        return Item(v)

    def __next_opt__(self, out: ptr[Item]) -> bool:
        if self.cur >= self.stop:
            return False
        self.cur = self.cur + 1
        tmp = Item(self.cur)
        ptr_init[Item](out, tmp)
        return True

class ItemSeq:
    stop: int64

    def __init__(self, stop: int64):
        self.stop = stop

    def __iter__(self) -> ItemIter:
        return ItemIter(self.stop)

def sum_fast(n: int64) -> int64:
    total: int64 = 0
    for x in FastRange(n):
        total = total + x
    for idx, y in enumerate(FastRange(n)):
        total = total + idx * 10 + y
    return total

def sum_items(n: int64) -> int64:
    total: int64 = 0
    for it in ItemSeq(n):
        total = total + it.val
    # Also test zero-iteration loop leaves LIVE clean.
    for empty_it in ItemSeq(0):
        total = total + empty_it.val
    # Also test early break cleans up the active loop target without double drop.
    for brk_it in ItemSeq(n):
        total = total + brk_it.val
        if brk_it.val == 2:
            break
    return total

def main() -> int64:
    global LIVE
    a: int64 = sum_fast(4)
    b: int64 = sum_items(3)
    if LIVE != 0:
        return -LIVE
    return a * 100 + b
"""
        ir, value = _eval_cy_main(source, "phase4_next_opt_zero_eh")
        self.assertEqual(value, 7209)
        # sum_fast must have ZERO StopIteration landingpads or invokes!
        start = ir.index("define i64 @sum_fast(")
        end = ir.index("\n}\n", start)
        sum_fast_ir = ir[start:end]
        self.assertNotIn("for_iter_next_eh", sum_fast_ir)
        self.assertNotIn("landingpad", sum_fast_ir)
        self.assertNotIn("invoke ", sum_fast_ir)


if __name__ == "__main__":
    _ = unittest.main()
