"""Verify pure-rvalue by-value class/container argument move elision across all lifecycle paths."""

from __future__ import annotations

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Final

from cyc.build_backend import check_in_process_linker_capabilities
from cyc.compiler import compile_file
from tests.integration.lljit_execution_helpers import run_linked_main_result_isolated

_REPO_ROOT: Final[Path] = Path(__file__).resolve().parents[2]
_SUCCESS: Final[int] = 42


def _run_lljit_and_native(
    test_case: unittest.TestCase,
    source: str,
    *,
    name: str,
    expected: int = _SUCCESS,
) -> None:
    """Verify identical return codes under ``-O0`` and ``-O2`` in both LLJIT and native builds."""

    with tempfile.TemporaryDirectory() as tmp_dir:
        tmp_path = Path(tmp_dir)
        src_path = tmp_path / f"{name}.cy"
        _ = src_path.write_text(source, encoding="utf-8")
        for opt_level in (0, 2):
            with test_case.subTest(backend="lljit", opt_level=opt_level):
                ir = compile_file(
                    str(src_path),
                    search_paths=[tmp_dir, str(_REPO_ROOT)],
                    compiled={},
                    opt_level=opt_level,
                )
                result = run_linked_main_result_isolated(
                    ir,
                    module_name=f"{name}_o{opt_level}",
                    opt_level=opt_level,
                )
                test_case.assertEqual(result.returncode, expected, result.stderr)

        if not check_in_process_linker_capabilities().available:
            return

        for opt_level in (0, 2):
            with test_case.subTest(backend="native", opt_level=opt_level):
                bin_path = tmp_path / f"{name}_o{opt_level}"
                build = subprocess.run(
                    [
                        sys.executable,
                        "-m",
                        "cyc.main",
                        "build",
                        "--force-build",
                        f"-O{opt_level}",
                        str(src_path),
                        "-o",
                        str(bin_path),
                    ],
                    cwd=_REPO_ROOT,
                    capture_output=True,
                    text=True,
                    check=False,
                )
                test_case.assertEqual(build.returncode, 0, build.stderr or build.stdout)
                run = subprocess.run(
                    [str(bin_path)],
                    capture_output=True,
                    text=True,
                    check=False,
                )
                test_case.assertEqual(run.returncode, expected, run.stderr)


_TRACKED_FIXTURE: Final[str] = """
elem_inits: int64 = 0
elem_copies: int64 = 0
elem_destroys: int64 = 0
elem_double_destroys: int64 = 0
elem_alive: list[bool] = []

class Elem:
    val: int64
    slot: int64
    def __init__(self, v: int64):
        global elem_inits, elem_alive
        self.val = v
        self.slot = len(elem_alive)
        elem_alive.append(True)
        elem_inits = elem_inits + 1
    def __assign__(self, other: cref[Elem]):
        global elem_copies, elem_alive
        self.val = other().val
        self.slot = len(elem_alive)
        elem_alive.append(True)
        elem_copies = elem_copies + 1
    def __del__(self):
        global elem_destroys, elem_double_destroys, elem_alive
        if elem_alive[self.slot]:
            elem_alive[self.slot] = False
            elem_destroys = elem_destroys + 1
        else:
            elem_double_destroys = elem_double_destroys + 1

holder_inits: int64 = 0
holder_destroys: int64 = 0
destroy_order: int64 = 0

class Holder:
    tag: int64
    items: list[Elem]
    def __init__(self, tag: int64, v: int64):
        global holder_inits
        self.tag = tag
        self.items = [Elem(v)]
        holder_inits = holder_inits + 1
    def __del__(self):
        global holder_destroys, destroy_order
        holder_destroys = holder_destroys + 1
        destroy_order = destroy_order * 10 + self.tag

def reset_counters() -> None:
    global elem_inits, elem_copies, elem_destroys, elem_double_destroys
    global holder_inits, holder_destroys, destroy_order
    elem_inits = 0
    elem_copies = 0
    elem_destroys = 0
    elem_double_destroys = 0
    holder_inits = 0
    holder_destroys = 0
    destroy_order = 0

def all_balanced() -> bool:
    if elem_double_destroys != 0:
        return False
    if elem_inits + elem_copies != elem_destroys:
        return False
    return holder_inits == holder_destroys
"""


class RvalueClassArgMoveIntegrationTests(unittest.TestCase):
    """Verify pure-rvalue move elision across copy, destroy, assign, return, and EH unwind."""

    def test_pure_rvalue_containers_and_classes_move_without_extra_copy_or_del(
        self,
    ) -> None:
        source = (
            _TRACKED_FIXTURE
            + """
def sum_list(xs: list[Elem]) -> int64:
    return xs[0].val + xs[1].val

def sum_dict(d: dict[int64, Elem]) -> int64:
    return d[1].val

def sum_set(s: set[int64]) -> int64:
    return len(s)

def take_holder(h: Holder) -> int64:
    return h.tag * 100 + h.items[0].val

def make_holder(tag: int64, v: int64) -> Holder:
    return Holder(tag, v)

def make_elem_list(a: int64, b: int64) -> list[Elem]:
    return [Elem(a), Elem(b)]

def step_rvalue_list() -> int64:
    return sum_list([Elem(10), Elem(20)])

def step_lvalue_list() -> int64:
    xs = [Elem(10), Elem(20)]
    return sum_list(xs)

def step_ctor_holder() -> int64:
    return take_holder(Holder(3, 7))

def step_call_holder() -> int64:
    return take_holder(make_holder(4, 9))

def step_call_list() -> int64:
    return sum_list(make_elem_list(5, 6))

def step_add_list() -> int64:
    chained = [Elem(1)] + [Elem(2)] + [Elem(4)]
    return sum_list([Elem(1)] + [Elem(2)]) + chained[2].val

def step_dict_and_set() -> int64:
    return sum_dict({1: Elem(77)}) + sum_set({10, 20, 30})

def main() -> int64:
    # 1. Pure-rvalue list literal: no extra list.__assign__ copy of its 2 elements at call boundary.
    reset_counters()
    r1 = step_rvalue_list()
    copies_after_rvalue_list = elem_copies
    if r1 != 30 or not all_balanced():
        return 1

    # Compare against lvalue list argument, which must copy all 2 elements via list.__assign__.
    reset_counters()
    r1_lval = step_lvalue_list()
    copies_during_lvalue_call = elem_copies - copies_after_rvalue_list
    if r1_lval != 30 or copies_during_lvalue_call != 2 or not all_balanced():
        return 2

    # 2. Pure-rvalue user class without custom __assign__ (direct ctor + by-value call return):
    #    constructed once and destroyed once by callee (zero extra deep copy, one __del__ each).
    reset_counters()
    r2 = step_ctor_holder()
    if r2 != 307 or holder_inits != 1 or holder_destroys != 1 or not all_balanced():
        return 3

    reset_counters()
    r3 = step_call_holder()
    if r3 != 409 or holder_inits != 1 or holder_destroys != 1 or not all_balanced():
        return 4

    # 3. Pure-rvalue list returned by call and by list + list concatenation: zero extra copy.
    reset_counters()
    r4 = step_call_list()
    if r4 != 11 or elem_copies != copies_after_rvalue_list or not all_balanced():
        return 5

    reset_counters()
    r5 = step_add_list()
    if r5 != 7 or not all_balanced():
        return 6

    # 4. Pure-rvalue dict and set literals move cleanly and destroy once.
    reset_counters()
    r6 = step_dict_and_set()
    if r6 != 80 or not all_balanced():
        return 7

    return 42
"""
        )
        _run_lljit_and_native(self, source, name="pure_rvalue_move_zero_copy")

    def test_mid_arg_and_in_callee_exceptions_destroy_moved_rvalues_once(self) -> None:
        source = (
            _TRACKED_FIXTURE
            + """
def boom(should_throw: bool) -> int64:
    if should_throw:
        raise ValueError("mid-arg boom")
    return 5

def take_all(a: Holder, xs: list[Elem], b: Holder, flag: int64) -> int64:
    if flag < 0:
        raise ValueError("in-callee boom")
    return a.tag + xs[0].val + b.tag + flag

def exercise_static_mid_arg() -> int64:
    return take_all(Holder(1, 10), [Elem(20)], Holder(2, 30), boom(True))

def exercise_static_in_callee() -> int64:
    return take_all(Holder(3, 10), [Elem(20)], Holder(4, 30), -1)

def exercise_finally_mid_arg(fin_count: ref[int64]) -> int64:
    try:
        return take_all(Holder(5, 10), [Elem(20)], Holder(6, 30), boom(True))
    finally:
        fin_count() = fin_count() + 1

def exercise_finally_in_callee(fin_count: ref[int64]) -> int64:
    try:
        return take_all(Holder(7, 10), [Elem(20)], Holder(8, 30), -1)
    finally:
        fin_count() = fin_count() + 1

def exercise_dynamic_cleanup(branch: bool, mid_throw: bool, callee_throw: bool) -> int64:
    # Conditional owned local forces dynamic cleanup stack mode for this function.
    if branch:
        guard_local = Holder(9, 99)
    flag_val: int64 = -1 if callee_throw else 1
    return take_all(Holder(1, 11), [Elem(22)], Holder(2, 33), boom(mid_throw) * flag_val)

def main() -> int64:
    # (a) Mid-arg throw in static cleanup mode: Holder(2) then Holder(1) destroyed LIFO (21).
    reset_counters()
    caught: int64 = 0
    unused: int64 = 0
    try:
        unused = exercise_static_mid_arg()
    except ValueError:
        caught = 1
    if caught != 1 or holder_inits != 2 or destroy_order != 21 or not all_balanced():
        return 1

    # (b) In-callee throw after ownership release: callee destroys parameters once, caller 0 times.
    reset_counters()
    caught = 0
    try:
        unused = exercise_static_in_callee()
    except ValueError:
        caught = 1
    if caught != 1 or holder_inits != 2 or holder_destroys != 2 or not all_balanced():
        return 2

    # (c) Mid-arg and in-callee throws inside try/finally regions.
    reset_counters()
    fin: int64 = 0
    caught = 0
    try:
        unused = exercise_finally_mid_arg(ref(fin))
    except ValueError:
        caught = 1
    if caught != 1 or fin != 1 or destroy_order != 65 or not all_balanced():
        return 3

    reset_counters()
    fin = 0
    caught = 0
    try:
        unused = exercise_finally_in_callee(ref(fin))
    except ValueError:
        caught = 1
    if caught != 1 or fin != 1 or holder_inits != 2 or not all_balanced():
        return 4

    # (d) Dynamic cleanup stack mode: normal, mid-arg throw, and in-callee throw.
    reset_counters()
    ok_val = exercise_dynamic_cleanup(True, False, False)
    if ok_val != 30 or holder_inits != 3 or not all_balanced():
        return 5

    reset_counters()
    caught = 0
    try:
        unused = exercise_dynamic_cleanup(True, True, False)
    except ValueError:
        caught = 1
    if caught != 1 or holder_inits != 3 or not all_balanced():
        return 6

    reset_counters()
    caught = 0
    try:
        unused = exercise_dynamic_cleanup(True, False, True)
    except ValueError:
        caught = 1
    if caught != 1 or holder_inits != 3 or not all_balanced() or unused != 0:
        return 7

    return 42
"""
        )
        _run_lljit_and_native(self, source, name="rvalue_move_unwind_paths")

    def test_lvalues_projections_custom_assign_and_vref_preserve_semantics(self) -> None:
        source = (
            _TRACKED_FIXTURE
            + """
custom_assigns: int64 = 0

class CustomHook:
    val: int64
    def __init__(self, v: int64):
        self.val = v
    def __assign__(self, other: cref[CustomHook]):
        global custom_assigns
        self.val = other().val + 100
        custom_assigns = custom_assigns + 1

class Outer:
    inner: list[Elem]
    holder: Holder
    def __init__(self, v: int64):
        self.inner = [Elem(v)]
        self.holder = Holder(1, v)

class ListSink:
    def __init__(self):
        pass
    @interface
    def accept(self, xs: list[Elem], h: Holder) -> int64:
        return 0
    @interface
    def __contains__(self, xs: list[int64]) -> bool:
        return False

class ListSinkImpl(ListSink):
    bias: int64
    def __init__(self, bias: int64):
        self.bias = bias
    @interface
    def accept(self, xs: list[Elem], h: Holder) -> int64:
        xs.append(Elem(99))
        return self.bias + len(xs) * 10 + h.items[0].val
    @interface
    def __contains__(self, xs: list[int64]) -> bool:
        return len(xs) == 2 and xs[0] == 7 and xs[1] == 8

def mutate_callee_copy(xs: list[Elem], h: Holder) -> int64:
    xs.append(Elem(88))
    h.items.append(Elem(77))
    return len(xs) + len(h.items)

def consume_custom(c: CustomHook) -> int64:
    return c.val

def make_custom(v: int64) -> CustomHook:
    return CustomHook(v)

def forward_nested(xs: list[Elem]) -> list[Elem]:
    xs.append(Elem(xs[len(xs) - 1].val + 1))
    return xs

def check_ternary_isolation() -> int64:
    xs = [Elem(5)]
    h = Holder(2, 6)
    choose_first: bool = True
    if mutate_callee_copy(xs if choose_first else [Elem(99)], h) != 4 or len(xs) != 1:
        return 5
    return 42

def run_checks() -> int64:
    # 1. Lvalue arguments, cref deref, and field projection keep full copy isolation.
    xs = [Elem(5)]
    h = Holder(2, 6)
    if mutate_callee_copy(xs, h) != 4 or len(xs) != 1 or len(h.items) != 1:
        return 1

    rx: cref[list[Elem]] = cref(xs)
    rh: cref[Holder] = cref(h)
    if mutate_callee_copy(rx(), rh()) != 4 or len(xs) != 1 or len(h.items) != 1:
        return 2

    outer = Outer(9)
    if mutate_callee_copy(outer.inner, outer.holder) != 4:
        return 3
    if len(outer.inner) != 1 or len(outer.holder.items) != 1:
        return 4

    # 2. User class with custom __assign__ still executes its hook on rvalue ctor and call return.
    c1 = consume_custom(CustomHook(3))
    c2 = consume_custom(make_custom(4))
    if c1 != 103 or c2 != 104 or custom_assigns != 2:
        return 6

    # 3. vref interface method and sequence protocol (`in`) with pure-rvalue by-value arguments.
    impl = ListSinkImpl(5)
    vr: vref[ListSink] = vref[ListSink](impl)
    if vr.accept([Elem(3)], Holder(4, 3)) != 28:
        return 7
    if not ([7, 8] in vr) or ([7, 9] in vr):
        return 8

    # 4. Assignment + return chain with nested pure-rvalue containers.
    chained = forward_nested(forward_nested([Elem(10)]))
    chained = forward_nested([Elem(chained[2].val)])
    if len(chained) != 2 or chained[0].val != 12 or chained[1].val != 13:
        return 9

    return 42

def main() -> int64:
    reset_counters()
    code = run_checks()
    if code != 42:
        return code
    if elem_double_destroys != 0 or elem_inits + elem_copies != elem_destroys:
        return 10
    reset_counters()
    t_code = check_ternary_isolation()
    if t_code != 42 or elem_double_destroys != 0:
        return 11
    return 42
"""
        )
        _run_lljit_and_native(self, source, name="rvalue_move_isolation_and_vref")


if __name__ == "__main__":
    _ = unittest.main()
