"""Unit tests for ``sizeof``/``alignof``, ``ptr[T]``, ``ptr_init``, and ``ptr_destroy``."""

from __future__ import annotations

import unittest

from cyc.hir.module_load_errors import ModuleLoadError
from cyc.hir.nodes import (
    HirFunction,
    HirPrimitiveType,
    HirPtrType,
    PrimitiveKind,
)
from cyc.hir.semantic_analysis.type_inference import TypeInferError
from cyc.hir.type_identity import semantic_type_key, semantic_type_spelling
from tests.integration.lljit_execution_helpers import (
    run_linked_main_result_isolated,
    run_linked_main_value,
)
from tests.integration.ref_model_helpers import compile_source
from typeflow.adapters import CyHIRAdapter
from typeflow.cy_bridge_type_mapping import cy_hir_type_from_typeflow_type
from typeflow.types import parse_type

__all__: list[str] = ["PtrPrimitivesUnitTests"]

_I64 = HirPrimitiveType(PrimitiveKind.INT64)


def _eval_cy_main(source: str, module_name: str) -> int:
    _, ir = compile_source(source)
    return run_linked_main_value(ir, module_name=module_name)


class PtrPrimitivesUnitTests(unittest.TestCase):
    """Verify semantic rules, target layout queries, raw pointer ops, and slot intrinsics."""

    def test_hir_ptr_type_assignability_and_typeflow_bridge(self) -> None:
        """Verify ``ptr[T]`` identity, TypeFlow mapping, and inferred return signatures."""

        ptr_i64 = HirPtrType(inner=_I64)
        self.assertEqual(semantic_type_spelling(ptr_i64), "ptr[int64]")
        self.assertEqual(semantic_type_key(ptr_i64).kind, "ptr")

        mapped_hir = cy_hir_type_from_typeflow_type(parse_type("ptr[int64]"))
        self.assertIsInstance(mapped_hir, HirPtrType)
        self.assertEqual(mapped_hir, ptr_i64)

        module, _ = compile_source(
            """
            def step_ptr(p: ptr[int64], delta: int64) -> ptr[int64]:
                return delta + p

            def diff_ptr(a: ptr[int64], b: ptr[int64]) -> int64:
                return a - b

            def main() -> int64:
                p: ptr[int64] = None
                q = step_ptr(p, 0)
                return diff_ptr(q, p)
            """
        )
        adapter = CyHIRAdapter()
        adapted = adapter.adapt_module(module)
        self.assertIn("step_ptr", {fn.name for fn in adapted.functions})
        step_decl = next(
            decl
            for decl in module.declarations
            if isinstance(decl, HirFunction) and decl.name == "step_ptr"
        )
        self.assertEqual(step_decl.return_type, ptr_i64)

    def test_sizeof_and_alignof_match_target_datalayout(self) -> None:
        """Verify ``sizeof[T]()`` and ``alignof[T]()`` across scalars, classes, and composites."""

        code = _eval_cy_main(
            """
            class Padded:
                head: uint8
                word: int64
                tail: uint8

            class Pair[A, B]:
                first: A
                second: B

            def pair_layout[T](sample: T) -> int64:
                return sizeof[Pair[uint8, T]]() * 100 + alignof[Pair[uint8, T]]()

            def main() -> int64:
                b0: uint8 = 0
                if sizeof[bool]() != 1 or alignof[bool]() != 1:
                    return 1
                if sizeof[int8]() != 1 or sizeof[uint8]() != 1:
                    return 2
                if sizeof[int16]() != 2 or alignof[uint16]() != 2:
                    return 3
                if sizeof[int32]() != 4 or alignof[float32]() != 4:
                    return 4
                if sizeof[int64]() != 8 or alignof[float64]() != 8:
                    return 5
                if sizeof[ptr[uint8]]() != 8 or alignof[ptr[uint8]]() != 8:
                    return 6
                if sizeof[Padded]() != 24 or alignof[Padded]() != 8:
                    return 7
                if pair_layout(0) != 1608 or pair_layout(b0) != 201:
                    return 8
                if sizeof[tuple[uint8, int64]]() != 16 or alignof[tuple[uint8, int64]]() != 8:
                    return 9
                if sizeof[int64 | float64]() < 16 or alignof[int64 | float64]() != 8:
                    return 10
                if sizeof[array[int32, 5]]() != 20 or alignof[array[int32, 5]]() != 4:
                    return 11
                if (
                    sizeof[callable[[int64], int64]]() != 16
                    or alignof[callable[[int64], int64]]() != 8
                ):
                    return 12
                return 42
            """,
            module_name="unit_sizeof_alignof",
        )
        self.assertEqual(code, 42)

    def test_ptr_null_comparisons_arithmetic_deref_and_conversions(self) -> None:
        """Verify ``ptr[T]`` null semantics, strided arithmetic, indexing, and explicit casts."""

        code = _eval_cy_main(
            """
            def read_via_cref(c: cref[int64]) -> int64:
                val: int64 = c
                return val

            def mutate_via_ref(r: ref[int64], delta: int64):
                r() = r() + delta

            def main() -> int64:
                p0 = ptr[int64]()
                p1 = ptr[int64].null()
                p2: ptr[int64] = None
                if not p0.is_null() or not p1.is_null() or not p2.is_null():
                    return 1
                if p0 != p1 or not (p0 == None) or (p0 != None):
                    return 2
                if not (p0 + 0).is_null() or not (0 + p0).is_null() or not (p0 - 0).is_null():
                    return 3
                if (p0 - p1) != 0:
                    return 4

                buf: ptr[int64] = alloc[int64](4)
                if buf.is_null() or buf == None or not (buf != None):
                    return 5
                buf() = 10
                buf[1] = 20
                (buf + 2)() = 30
                (2 + buf)[1] = 40

                if (buf + 3) - buf != 3 or buf - (buf + 2) != -2:
                    dealloc(buf)
                    return 6

                mutate_via_ref(ref(buf()), 5)
                mutate_via_ref(ref(buf[1]), 7)
                mutate_via_ref((buf + 2).as_ref(), 9)
                total: int64 = (
                    read_via_cref(cref(buf()))
                    + read_via_cref(cref(buf[1]))
                    + read_via_cref((buf + 2).as_cref())
                    + buf[3]
                )
                # 15 + 27 + 39 + 40 = 121

                raw: uref = buf.as_uref()
                roundtrip: ptr[int64] = ptr[int64].from_uref(raw)
                if roundtrip != buf or roundtrip[2] != 39:
                    dealloc(buf)
                    return 7

                grown: ptr[int64] = roundtrip.realloc(8)
                grown = realloc[int64](grown, 10)
                grown = realloc(grown, 12)
                if grown[0] != 15 or grown[1] != 27 or grown[2] != 39 or grown[3] != 40:
                    dealloc(grown)
                    return 8
                freed: ptr[int64] = grown.realloc(0)
                if not freed.is_null():
                    return 9

                dealloc(ptr[int64].null())
                raw_bytes: uref = alloc(16)
                raw_bytes = realloc(raw_bytes, 32)
                bptr = ptr[uint8].from_uref(raw_bytes)
                b77: uint8 = 77
                bptr[0] = b77
                if bptr[0] != 77:
                    dealloc(raw_bytes)
                    return 10
                dealloc(raw_bytes)
                return total
            """,
            module_name="unit_ptr_ops",
        )
        self.assertEqual(code, 121)

    def test_ptr_init_on_poisoned_memory_and_ptr_destroy_across_types(self) -> None:
        """Verify ``ptr_init[T]`` avoids garbage destructors and ``ptr_destroy[T]`` cleans up."""

        code = _eval_cy_main(
            """
            live_boxes: int64 = 0
            destroyed_total: int64 = 0

            class PoisonSafeBox:
                _payload: ptr[int64]

                def __init__(self, v: int64 = 0):
                    global live_boxes
                    self._payload = ptr[int64].alloc(1)
                    self._payload[0] = v
                    live_boxes = live_boxes + 1

                def __assign__(self, other: cref[PoisonSafeBox]):
                    global live_boxes
                    global destroyed_total
                    next_ptr: ptr[int64] = ptr[int64].null()
                    if not other._payload.is_null():
                        next_ptr = ptr[int64].alloc(1)
                        next_ptr[0] = other._payload[0]
                        live_boxes = live_boxes + 1
                    if not self._payload.is_null():
                        destroyed_total = destroyed_total + self._payload[0]
                        dealloc(self._payload)
                        live_boxes = live_boxes - 1
                    self._payload = next_ptr

                @const
                def value(self) -> int64:
                    return self._payload[0]

                def __del__(self):
                    global live_boxes
                    global destroyed_total
                    if not self._payload.is_null():
                        destroyed_total = destroyed_total + self._payload[0]
                        dealloc(self._payload)
                        self._payload = ptr[int64].null()
                        live_boxes = live_boxes - 1

            def make_box(v: int64) -> PoisonSafeBox:
                return PoisonSafeBox(v)

            def poison_alloc(byte_len: int64) -> uref:
                raw: uref = alloc(byte_len)
                bytes_ptr = ptr[uint8].from_uref(raw)
                fill: uint8 = 255
                i: int64 = 0
                while i < byte_len:
                    bytes_ptr[i] = fill
                    i = i + 1
                return raw

            def test_slots() -> int64:
                # 1. Class slots (direct ctor, lvalue __assign__, and rvalue __assign__)
                raw_boxes: uref = poison_alloc(sizeof[PoisonSafeBox]() * 3)
                boxes = ptr[PoisonSafeBox].from_uref(raw_boxes)
                src = PoisonSafeBox(20)
                ptr_init[PoisonSafeBox](boxes + 0, PoisonSafeBox(10))
                ptr_init[PoisonSafeBox](boxes + 1, src)
                ptr_init[PoisonSafeBox](boxes + 2, make_box(30))
                if boxes[0].value() + boxes[1].value() + boxes[2].value() != 60:
                    return 1
                # Live: src (1) + boxes[0..2] (3) = 4 (make_box temp already cleaned up!)
                if live_boxes != 4:
                    return 2
                ptr_destroy[PoisonSafeBox](boxes + 2)
                ptr_destroy[PoisonSafeBox](boxes + 1)
                ptr_destroy[PoisonSafeBox](boxes + 0)
                dealloc(boxes)

                # 2. Tuple, variant, fixed array, closure, and scalar slots on poisoned memory
                raw_tup: uref = poison_alloc(sizeof[tuple[PoisonSafeBox, int64]]())
                tup_ptr = ptr[tuple[PoisonSafeBox, int64]].from_uref(raw_tup)
                ptr_init[tuple[PoisonSafeBox, int64]](tup_ptr, (PoisonSafeBox(40), 7))
                if tup_ptr()[0].value() != 40 or tup_ptr()[1] != 7:
                    return 3
                ptr_destroy[tuple[PoisonSafeBox, int64]](tup_ptr)
                dealloc(tup_ptr)

                raw_var: uref = poison_alloc(sizeof[PoisonSafeBox | int64]())
                var_ptr = ptr[PoisonSafeBox | int64].from_uref(raw_var)
                ptr_init[PoisonSafeBox | int64](var_ptr, PoisonSafeBox(50))
                ptr_destroy[PoisonSafeBox | int64](var_ptr)
                dealloc(var_ptr)

                raw_arr: uref = poison_alloc(sizeof[array[PoisonSafeBox, 2]]())
                arr_ptr = ptr[array[PoisonSafeBox, 2]].from_uref(raw_arr)
                ptr_init[array[PoisonSafeBox, 2]](
                    arr_ptr, array[PoisonSafeBox, 2]([PoisonSafeBox(60), PoisonSafeBox(70)])
                )
                ptr_destroy[array[PoisonSafeBox, 2]](arr_ptr)
                dealloc(arr_ptr)

                captured = PoisonSafeBox(80)
                def add_captured(x: int64) -> int64:
                    return captured.value() + x
                fn: callable[[int64], int64] = add_captured
                raw_fn: uref = poison_alloc(sizeof[callable[[int64], int64]]())
                fn_ptr = ptr[callable[[int64], int64]].from_uref(raw_fn)
                ptr_init[callable[[int64], int64]](fn_ptr, fn)
                cb = fn_ptr()
                if cb(5) != 85:
                    return 4
                ptr_destroy[callable[[int64], int64]](fn_ptr)
                dealloc(fn_ptr)

                raw_i64: uref = poison_alloc(sizeof[int64]())
                i64_ptr = ptr[int64].from_uref(raw_i64)
                ptr_init[int64](i64_ptr, 99)
                ptr_destroy[int64](i64_ptr)
                if i64_ptr[0] != 99:
                    dealloc(i64_ptr)
                    return 5
                dealloc(i64_ptr)
                return 0

            def main() -> int64:
                rc: int64 = test_slots()
                if rc != 0:
                    return rc
                if live_boxes != 0:
                    return 100 + live_boxes
                return 42
            """,
            module_name="unit_ptr_slot_lifecycle",
        )
        self.assertEqual(code, 42)

    def test_null_ptr_borrow_conversions_trap_at_runtime(self) -> None:
        """Verify ``as_ref()``, ``as_cref()``, and ``ref(p[0])`` trap on null ``ptr[T]``."""

        cases: tuple[tuple[str, str], ...] = (
            (
                "as_ref",
                """
                def main() -> int64:
                    p = ptr[int64].null()
                    r: ref[int64] = p.as_ref()
                    return r()
                """,
            ),
            (
                "as_cref",
                """
                def read_c(c: cref[int64]) -> int64:
                    val: int64 = c
                    return val

                def main() -> int64:
                    p = ptr[int64].null()
                    return read_c(p.as_cref())
                """,
            ),
            (
                "ref_subscript",
                """
                def main() -> int64:
                    p = ptr[int64].null()
                    r: ref[int64] = ref(p[0])
                    return r()
                """,
            ),
        )
        for label, source in cases:
            with self.subTest(case=label):
                _, ir = compile_source(source)
                result = run_linked_main_result_isolated(
                    ir, module_name=f"unit_ptr_null_trap_{label}"
                )
                self.assertNotEqual(result.returncode, 0)

    def test_compile_time_rejections_for_invalid_ptr_and_const_subscript_forms(self) -> None:
        """Verify static type errors for bare ``ptr``, implicit casts, and const writes."""

        invalid_programs: tuple[tuple[str, str], ...] = (
            (
                "bare_ptr_type",
                """
                def main() -> int64:
                    p: ptr = None
                    return 0
                """,
            ),
            (
                "bare_sizeof_without_type_arg",
                """
                def main() -> int64:
                    return sizeof()
                """,
            ),
            (
                "implicit_ptr_to_ref",
                """
                def main() -> int64:
                    p = ptr[int64].null()
                    r: ref[int64] = p
                    return 0
                """,
            ),
            (
                "implicit_ptr_to_uref",
                """
                def main() -> int64:
                    p = ptr[int64].null()
                    u: uref = p
                    return 0
                """,
            ),
            (
                "implicit_ref_to_ptr",
                """
                def main() -> int64:
                    x: int64 = 1
                    p: ptr[int64] = ref(x)
                    return 0
                """,
            ),
            (
                "implicit_uref_to_ptr",
                """
                def main() -> int64:
                    raw: uref = alloc(8)
                    p: ptr[int64] = raw
                    return 0
                """,
            ),
            (
                "mismatched_ptr_diff",
                """
                def main() -> int64:
                    a = ptr[int64].null()
                    b = ptr[int32].null()
                    return a - b
                """,
            ),
            (
                "mismatched_ptr_equality",
                """
                def main() -> int64:
                    a = ptr[int64].null()
                    b = ptr[int32].null()
                    return 1 if a == b else 0
                """,
            ),
            (
                "write_through_const_cref_getitem",
                """
                class CellView:
                    val: int64

                    def __init__(self, v: int64):
                        self.val = v

                    @overload
                    def __getitem__(self, i: int64) -> ref[int64]:
                        return ref(self.val)

                    @overload
                    @const
                    def __getitem__(self, i: int64) -> cref[int64]:
                        return cref(self.val)

                def bad_write(c: cref[CellView]):
                    c[0] = 99

                def main() -> int64:
                    v = CellView(1)
                    bad_write(v)
                    return v.val
                """,
            ),
            (
                "mutable_ref_bind_to_const_cref_getitem",
                """
                class CellView:
                    val: int64

                    def __init__(self, v: int64):
                        self.val = v

                    @overload
                    @const
                    def __getitem__(self, i: int64) -> cref[int64]:
                        return cref(self.val)

                    @overload
                    def __getitem__(self, i: int64) -> ref[int64]:
                        return ref(self.val)

                def bad_ref(c: cref[CellView]) -> int64:
                    r: ref[int64] = ref(c[0])
                    return r()

                def main() -> int64:
                    v = CellView(1)
                    return bad_ref(v)
                """,
            ),
        )
        for label, source in invalid_programs:
            with (
                self.subTest(case=label),
                self.assertRaises((ModuleLoadError, TypeInferError, ValueError)),
            ):
                _ = compile_source(source)


if __name__ == "__main__":
    _ = unittest.main()
