"""Verify Phase 4C nothrow convergence for trivial stdlib container operations."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from typing import Final, cast

from cyc.compiler import compile_file
from cyc.hir.modules import load_semantic_hir
from cyc.hir.nodes import HirFunction
from cyc.mir.exception_analysis_host import ExceptionAnalysisHost
from cyc.mir.lower import MirLowerer

_REPO_ROOT: Final[Path] = Path(__file__).resolve().parents[2]

_PROBE_SOURCE: Final[str] = """
class ThrowingBox:
    val: int64
    def __init__(self, v: int64):
        if v < 0:
            raise ValueError("bad box")
        self.val = v
    def __assign__(self, other: cref[ThrowingBox]):
        if other().val == 99:
            raise ValueError("bad copy")
        self.val = other().val
    def __hash__(self) -> int64:
        if self.val == 88:
            raise ValueError("bad hash")
        return self.val
    def __eq__(self, other: cref[ThrowingBox]) -> bool:
        if self.val == 77:
            raise ValueError("bad eq")
        return self.val == other().val
    def __del__(self):
        pass

def make_empty_bundle() -> int64:
    xs: list[int64] = []
    ys: dict[int64, int64] = {}
    zs: set[int64] = set[int64]()
    s: str = str()
    return len(xs) + len(ys) + len(zs) + len(s)

def make_nonempty_list() -> list[int64]:
    return [1, 2]

def exercise_under_cleanup(guard: list[int64], x: int64) -> int64:
    empty_l: list[int64] = []
    empty_d: dict[int64, int64] = {}
    empty_s: set[int64] = set[int64]()
    empty_str: str = str()
    nonempty_l: list[int64] = [x]
    box = ThrowingBox(x)
    return (
        make_empty_bundle()
        + len(guard)
        + len(empty_l)
        + len(empty_d)
        + len(empty_s)
        + len(empty_str)
        + nonempty_l[0]
        + box.val
    )

def main() -> int64:
    return exercise_under_cleanup([10], 5) + len(make_nonempty_list())
"""


def _extract_ir_function(ir: str, symbol: str) -> str:
    lines = ir.splitlines()
    header_prefixes = ("define ",)
    start_idx: int | None = None
    for idx, line in enumerate(lines):
        if line.startswith(header_prefixes) and (
            f"@{symbol}(" in line or f'@"{symbol}"(' in line
        ):
            start_idx = idx
            break
    if start_idx is None:
        raise AssertionError(f"Function {symbol!r} not found in IR")
    end_idx = start_idx
    while end_idx < len(lines) and lines[end_idx] != "}":
        end_idx += 1
    return "\n".join(lines[start_idx : end_idx + 1])


class NothrowContainerEffectSummaryTests(unittest.TestCase):
    """Verify effect-summary convergence and ``invoke`` -> ``call`` lowering."""

    def test_stdlib_container_effect_summaries_separate_nothrow_from_may_unwind(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            src_path = Path(tmp_dir) / "probe.cy"
            _ = src_path.write_text(_PROBE_SOURCE, encoding="utf-8")
            hir = load_semantic_hir(
                str(src_path),
                search_paths=[tmp_dir, str(_REPO_ROOT)],
                compiled={},
            )
            lowerer = MirLowerer()
            _ = lowerer.lower_module(hir)
            analysis_host = cast(ExceptionAnalysisHost, cast(object, lowerer))

            def method_summaries(cls_name: str) -> dict[str, bool]:
                cls = analysis_host._classes[cls_name]
                methods: list[HirFunction] = []
                if cls.scope is not None:
                    for ov in cls.scope.overloads.values():
                        methods.extend(ov.funcs)
                for fn in cls.method_definitions.values():
                    if fn not in methods:
                        methods.append(fn)
                return {
                    fn.name: analysis_host._function_exception_effect_summary(
                        fn
                    ).may_unwind
                    for fn in methods
                }

            str_map = method_summaries("str")
            self.assertFalse(str_map["__init____ov1"])
            self.assertFalse(str_map["__init____ov2"])
            self.assertFalse(str_map["__len__"])
            self.assertTrue(str_map["__add__"])
            self.assertTrue(str_map["byte_at"])
            self.assertTrue(str_map["byte_slice"])

            list_map = method_summaries("list__int64")
            self.assertFalse(list_map["__init____ov1"])
            self.assertFalse(list_map["__len__"])
            self.assertFalse(list_map["__commit_append_slot__"])
            self.assertFalse(list_map["__for_iter__"])
            self.assertFalse(list_map["__del__"])
            self.assertTrue(list_map["__init____ov2"])
            self.assertTrue(list_map["__reserve__"])
            self.assertTrue(list_map["__alloc_append_slot__"])
            self.assertTrue(list_map["append"])
            self.assertTrue(list_map["__getitem____ov1"])
            self.assertTrue(list_map["__getitem____ov2"])
            self.assertTrue(list_map["__getitem____ov3"])
            self.assertTrue(list_map["__setitem__"])
            self.assertTrue(list_map["__add__"])
            self.assertTrue(list_map["__iter__"])
            self.assertTrue(list_map["__iter_take__"])
            self.assertTrue(list_map["__assign__"])

            dict_map = method_summaries("dict__int64_int64")
            self.assertFalse(dict_map["__init____ov1"])
            self.assertFalse(dict_map["__len__"])
            self.assertFalse(dict_map["__for_iter__"])
            self.assertFalse(dict_map["__del__"])
            self.assertTrue(dict_map["__init____ov2"])
            self.assertTrue(dict_map["__getitem____ov1"])
            self.assertTrue(dict_map["__setitem__"])
            self.assertTrue(dict_map["remove"])
            self.assertTrue(dict_map["__iter__"])
            self.assertTrue(dict_map["__iter_take__"])
            self.assertTrue(dict_map["__assign__"])

            set_map = method_summaries("set__int64")
            self.assertFalse(set_map["__init____ov1"])
            self.assertFalse(set_map["__len__"])
            self.assertFalse(set_map["__for_iter__"])
            self.assertFalse(set_map["__del__"])
            self.assertTrue(set_map["__init____ov2"])
            self.assertTrue(set_map["add"])
            self.assertTrue(set_map["remove"])
            self.assertTrue(set_map["__iter__"])
            self.assertTrue(set_map["__iter_take__"])
            self.assertTrue(set_map["__assign__"])

            top_funcs: dict[str, HirFunction] = {
                decl.name: decl
                for decl in hir.declarations
                if isinstance(decl, HirFunction)
            }
            self.assertFalse(
                analysis_host._function_exception_effect_summary(
                    top_funcs["make_empty_bundle"]
                ).may_unwind
            )
            self.assertTrue(
                analysis_host._function_exception_effect_summary(
                    top_funcs["make_nonempty_list"]
                ).may_unwind
            )

    def test_nothrow_constructors_emit_call_while_throwing_ops_keep_invoke(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            src_path = Path(tmp_dir) / "probe.cy"
            _ = src_path.write_text(_PROBE_SOURCE, encoding="utf-8")
            ir = compile_file(
                str(src_path),
                search_paths=[tmp_dir, str(_REPO_ROOT)],
                compiled={},
                opt_level=0,
            )

        fn_ir = _extract_ir_function(ir, "exercise_under_cleanup")
        for nothrow_sym in (
            "list__int64____init____ov1",
            "dict__int64_int64____init____ov1",
            "set__int64____init____ov1",
            "str____init____ov1",
            "make_empty_bundle",
        ):
            self.assertRegex(fn_ir, rf"call [^\n]*@\"?{nothrow_sym}\"?\(")
            self.assertNotRegex(fn_ir, rf"invoke [^\n]*@\"?{nothrow_sym}\"?\(")

        for may_unwind_sym in (
            "list__int64____reserve__",
            "list__int64__append",
            "list__int64____getitem____ov1",
            "ThrowingBox____init__",
        ):
            self.assertRegex(fn_ir, rf"invoke [^\n]*@\"?{may_unwind_sym}\"?\(")


if __name__ == "__main__":
    _ = unittest.main()
