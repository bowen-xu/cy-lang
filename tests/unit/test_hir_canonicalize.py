import unittest
from contextlib import contextmanager
import os
import tempfile
import textwrap

from cyc.compiler import compile_file
from cyc.hir.canonicalize import HirCanonicalizer
from cyc.hir.nodes import (
    HirBinOp,
    HirFunction,
    HirIf,
    HirLiteral,
    HirModule,
    HirNameRef,
    HirPrimitiveType,
    HirRaise,
    HirReturn,
    HirVarDecl,
    PrimitiveKind,
)


INT64 = HirPrimitiveType(PrimitiveKind.INT64)
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


class RecordingProfiler:
    def __init__(self) -> None:
        self.stages: list[str] = []
        self.events: list[tuple[str, dict]] = []

    @contextmanager
    def stage(self, name: str, **_meta):
        self.stages.append(name)
        yield

    def event(self, name: str, **meta) -> None:
        self.events.append((name, meta))

    def snapshot(self, _name, _obj, *, kind, meta=None) -> None:
        return None


def name_ref(name: str, typ=INT64) -> HirNameRef:
    ref = HirNameRef(name)
    ref.resolved_type = typ
    return ref


def int_lit(value: int) -> HirLiteral:
    return HirLiteral(value, "int")


def identity_case(name: str, value: int) -> HirIf:
    return HirIf(
        HirBinOp("==", name_ref(name), int_lit(value)),
        [HirReturn(int_lit(value))],
    )


def reverse_identity_case(name: str, value: int) -> HirIf:
    return HirIf(
        HirBinOp("==", int_lit(value), name_ref(name)),
        [HirReturn(int_lit(value))],
    )


def negative_raise_guard(name: str) -> HirIf:
    return HirIf(
        HirBinOp("<", name_ref(name), int_lit(0)),
        [HirRaise(HirNameRef("ValueError"))],
    )


def inclusive_negative_raise_guard(name: str) -> HirIf:
    return HirIf(
        HirBinOp("<=", name_ref(name), int_lit(-1)),
        [HirRaise(HirNameRef("ValueError"))],
    )


def reverse_negative_raise_guard(name: str) -> HirIf:
    return HirIf(
        HirBinOp(">", int_lit(0), name_ref(name)),
        [HirRaise(HirNameRef("ValueError"))],
    )


def canonicalize_body(body):
    func = HirFunction(name="fibonacci", body=body)
    module = HirModule(name="test", declarations=[func])
    canonicalizer = HirCanonicalizer()
    canonicalizer.process(module)
    return func.body


def canonicalize_module(body):
    func = HirFunction(name="fibonacci", body=body)
    module = HirModule(name="test", declarations=[func])
    canonicalizer = HirCanonicalizer()
    canonicalizer.process(module)
    return module, canonicalizer


def canonicalize_changed_events(profiler: RecordingProfiler) -> list[bool]:
    return [
        bool(meta.get("changed"))
        for name, meta in profiler.events
        if name == "hir.post_inference.canonicalize.changed"
    ]


class HirCanonicalizerTests(unittest.TestCase):
    def test_rewrites_nonnegative_identity_base_cases(self):
        body = canonicalize_body(
            [
                negative_raise_guard("n"),
                identity_case("n", 0),
                identity_case("n", 1),
                HirReturn(name_ref("n")),
            ]
        )

        self.assertEqual(len(body), 3)
        rewritten = body[1]
        self.assertIsInstance(rewritten, HirIf)
        self.assertIsInstance(rewritten.cond, HirBinOp)
        self.assertEqual(rewritten.cond.op, "<")
        self.assertIsInstance(rewritten.cond.left, HirNameRef)
        self.assertEqual(rewritten.cond.left.name, "n")
        self.assertIsInstance(rewritten.cond.right, HirLiteral)
        self.assertEqual(rewritten.cond.right.value, 2)
        self.assertEqual(len(rewritten.then_body), 1)
        returned = rewritten.then_body[0]
        self.assertIsInstance(returned, HirReturn)
        self.assertIsInstance(returned.value, HirNameRef)
        self.assertEqual(returned.value.name, "n")

    def test_rewrites_reverse_comparison_forms(self):
        body = canonicalize_body(
            [
                reverse_negative_raise_guard("n"),
                reverse_identity_case("n", 0),
                reverse_identity_case("n", 1),
            ]
        )

        self.assertEqual(len(body), 2)
        rewritten = body[1]
        self.assertIsInstance(rewritten, HirIf)
        self.assertEqual(rewritten.cond.op, "<")
        self.assertEqual(rewritten.cond.left.name, "n")
        self.assertEqual(rewritten.cond.right.value, 2)

    def test_rewrites_inclusive_negative_guard(self):
        body = canonicalize_body(
            [
                inclusive_negative_raise_guard("n"),
                identity_case("n", 0),
                identity_case("n", 1),
            ]
        )

        self.assertEqual(len(body), 2)
        rewritten = body[1]
        self.assertIsInstance(rewritten, HirIf)
        self.assertEqual(rewritten.cond.op, "<")
        self.assertEqual(rewritten.cond.left.name, "n")
        self.assertEqual(rewritten.cond.right.value, 2)

    def test_rewrites_base_cases_returning_the_checked_name(self):
        body = canonicalize_body(
            [
                negative_raise_guard("n"),
                HirIf(HirBinOp("==", name_ref("n"), int_lit(0)), [HirReturn(name_ref("n"))]),
                HirIf(HirBinOp("==", name_ref("n"), int_lit(1)), [HirReturn(name_ref("n"))]),
            ]
        )

        self.assertEqual(len(body), 2)
        rewritten = body[1]
        self.assertIsInstance(rewritten, HirIf)
        self.assertEqual(rewritten.cond.op, "<")
        self.assertEqual(rewritten.cond.left.name, "n")
        self.assertEqual(rewritten.cond.right.value, 2)

    def test_rewrites_identity_base_cases_in_swapped_order(self):
        body = canonicalize_body(
            [
                negative_raise_guard("n"),
                identity_case("n", 1),
                identity_case("n", 0),
            ]
        )

        self.assertEqual(len(body), 2)
        rewritten = body[1]
        self.assertIsInstance(rewritten, HirIf)
        self.assertEqual(rewritten.cond.op, "<")
        self.assertEqual(rewritten.cond.left.name, "n")
        self.assertEqual(rewritten.cond.right.value, 2)

    def test_rewrites_inside_nonnegative_then_branch_with_reverse_condition(self):
        guarded = HirIf(
            HirBinOp("<=", int_lit(0), name_ref("n")),
            [
                identity_case("n", 0),
                identity_case("n", 1),
            ],
        )

        body = canonicalize_body([guarded])
        inner = body[0].then_body

        self.assertEqual(len(inner), 1)
        rewritten = inner[0]
        self.assertIsInstance(rewritten, HirIf)
        self.assertEqual(rewritten.cond.op, "<")
        self.assertEqual(rewritten.cond.left.name, "n")
        self.assertEqual(rewritten.cond.right.value, 2)

    def test_does_not_rewrite_without_nonnegative_fact(self):
        module, canonicalizer = canonicalize_module(
            [
                identity_case("n", 0),
                identity_case("n", 1),
            ]
        )
        body = module.declarations[0].body

        self.assertFalse(canonicalizer.changed)
        self.assertEqual(len(body), 2)
        self.assertEqual(body[0].cond.op, "==")
        self.assertEqual(body[1].cond.op, "==")

    def test_changed_tracks_actual_rewrite(self):
        _module, canonicalizer = canonicalize_module(
            [
                negative_raise_guard("n"),
                identity_case("n", 0),
                identity_case("n", 1),
            ]
        )

        self.assertTrue(canonicalizer.changed)

    def test_compiler_skips_post_canonicalize_analysis_when_unchanged(self):
        profiler = RecordingProfiler()
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    def main() -> int64:
                        return 0
                """).lstrip())

            compile_file(path, search_paths=[tmpdir, ROOT], compiled={}, opt_level=0, profiler=profiler)

        self.assertIn("hir.post_inference.canonicalize", profiler.stages)
        self.assertNotIn("hir.post_canonicalize.name_resolution", profiler.stages)
        self.assertNotIn("hir.post_canonicalize.type_inference", profiler.stages)
        self.assertIn(False, canonicalize_changed_events(profiler))

    def test_compiler_reruns_post_canonicalize_analysis_when_changed(self):
        profiler = RecordingProfiler()
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "case.cy")
            with open(path, "w") as f:
                f.write(textwrap.dedent("""
                    def fibish(n: int64) -> int64:
                        if n < 0:
                            raise ValueError
                        if n == 0:
                            return 0
                        if n == 1:
                            return 1
                        return n

                    def main() -> int64:
                        return fibish(1)
                """).lstrip())

            compile_file(path, search_paths=[tmpdir, ROOT], compiled={}, opt_level=0, profiler=profiler)

        self.assertIn("hir.post_inference.canonicalize", profiler.stages)
        self.assertIn("hir.post_canonicalize.name_resolution", profiler.stages)
        self.assertIn("hir.post_canonicalize.type_inference", profiler.stages)
        self.assertIn(True, canonicalize_changed_events(profiler))

    def test_var_decl_invalidates_nonnegative_fact(self):
        body = canonicalize_body(
            [
                negative_raise_guard("n"),
                HirVarDecl("n", type_annotation=INT64, initializer=int_lit(0)),
                identity_case("n", 0),
                identity_case("n", 1),
            ]
        )

        self.assertEqual(len(body), 4)
        self.assertEqual(body[2].cond.op, "==")
        self.assertEqual(body[3].cond.op, "==")


if __name__ == "__main__":
    unittest.main()
