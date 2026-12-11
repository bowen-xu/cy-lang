"""Verify immediate snapshotting at the evaluation point, exception rollback, and ownership transfer semantics for by-value ``class`` arguments."""

from __future__ import annotations

import subprocess
import tempfile
import unittest
from pathlib import Path

from cyc.build_backend import check_in_process_linker_capabilities
from cyc.compiler import compile_file
from tests.integration.lljit_execution_helpers import run_linked_main_result_isolated

_REPO_ROOT = Path(__file__).resolve().parents[2]


def _run_lljit_and_native(
    test_case: unittest.TestCase,
    source: str,
    *,
    name: str,
    expected: int = 42,
    expected_stderr: str | None = None,
    check_native: bool = True,
) -> None:
    """Verify return codes under ``-O0``/``-O2`` for LLJIT and native backends."""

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
                if expected_stderr is not None:
                    test_case.assertEqual(result.stderr, expected_stderr)

        if not check_native or not check_in_process_linker_capabilities().available:
            return

        for opt_level in (0, 2):
            with test_case.subTest(backend="native", opt_level=opt_level):
                bin_path = tmp_path / f"{name}_o{opt_level}"
                build = subprocess.run(
                    [
                        str(_REPO_ROOT / "cy"),
                        "build",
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
                if expected_stderr is not None:
                    test_case.assertEqual(run.stderr, expected_stderr)


class ClassArgumentSnapshotIntegrationTests(unittest.TestCase):
    """Cover by-value class snapshotting at argument evaluation points, rollback, and ownership transfer across call forms."""

    def test_pod_and_owned_field_class_snapshot_before_later_arg_mutation(self) -> None:
        source = """
class Pod:
    value: int64
    def __init__(self, v: int64):
        self.value = v

class Bag:
    items: list[int64]
    def __init__(self, first: int64):
        self.items = [first]

def mutate_pod(p: ref[Pod]) -> int64:
    p().value = 99
    return 1

def mutate_bag(b: ref[Bag]) -> int64:
    b().items.append(77)
    b().items[0] = 88
    return 2

def take_pod(p: Pod, tag: int64) -> int64:
    return p.value * 10 + tag

def take_bag(b: Bag, tag: int64) -> int64:
    return b.items[0] * 100 + len(b.items) * 10 + tag

def main() -> int64:
    p = Pod(3)
    r1 = take_pod(p, mutate_pod(ref(p)))
    b = Bag(5)
    r2 = take_bag(b, mutate_bag(ref(b)))
    # r1: p snapshotted as 3 before mutate -> 31; p.value is now 99
    # r2: b snapshotted as [5] before mutate -> 512; b.items is now [88, 77]
    if r1 == 31 and p.value == 99 and r2 == 512 and len(b.items) == 2 and b.items[0] == 88:
        return 42
    return 1
"""
        _run_lljit_and_native(self, source, name="pod_and_owned_arg_snapshot")

    def test_custom_assign_runs_once_at_arg_eval_point_before_mutation(self) -> None:
        source = """
trace: int64 = 0
live: int64 = 0

class Tracked:
    value: int64
    def __init__(self, v: int64):
        global live
        self.value = v
        live = live + 1
    def __assign__(self, other: cref[Tracked]):
        global trace, live
        trace = trace * 10 + 1
        live = live + 1
        self.value = other().value
    def __del__(self):
        global live
        live = live - 1

def mutate(t: ref[Tracked]) -> int64:
    global trace
    trace = trace * 10 + 2
    t().value = 99
    return 5

def consume(t: Tracked, extra: int64) -> int64:
    global trace
    trace = trace * 10 + 3
    return t.value + extra

def run_once() -> int64:
    t = Tracked(10)
    got = consume(t, mutate(ref(t)))
    if got == 15 and t.value == 99:
        return 1
    return 0

def main() -> int64:
    ok = run_once()
    # trace: 1 (assign at arg 0 eval) -> 2 (mutate at arg 1 eval) -> 3 (consume body)
    if ok == 1 and trace == 123 and live == 0:
        return 42
    return 1
"""
        _run_lljit_and_native(self, source, name="custom_assign_eval_point")

    def test_later_arg_exception_destroys_completed_snapshots_in_reverse(self) -> None:
        source = """
live: int64 = 0
order: int64 = 0

class Token:
    tag: int64
    def __init__(self, tag: int64):
        global live
        self.tag = tag
        live = live + 1
    def __assign__(self, other: cref[Token]):
        global live
        self.tag = other().tag + 10
        live = live + 1
    def __del__(self):
        global live, order
        live = live - 1
        if self.tag >= 10:
            order = order * 100 + self.tag

def fail() -> int64:
    raise ValueError("boom")

def consume(a: Token, b: Token, c: int64) -> int64:
    return a.tag + b.tag + c

def relay(a: cref[Token], b: cref[Token]) -> int64:
    return consume(a(), b(), fail())

def run_case() -> int64:
    t1 = Token(1)
    t2 = Token(2)
    try:
        ignored = relay(cref(t1), cref(t2))
        if ignored == 999:
            return 2
    except ValueError:
        return 1
    return 0

def main() -> int64:
    caught = run_case()
    # 快照按 LIFO 逆序销毁：先 b(12)，后 a(11) -> order == 1211，且 live == 0
    if caught == 1 and order == 1211 and live == 0:
        return 42
    return 1
"""
        _run_lljit_and_native(self, source, name="later_arg_throw_cleans_snapshots")

    def test_snapshot_in_loop_method_ctor_indirect_callable_and_vref(self) -> None:
        source = """
created: int64 = 0
destroyed: int64 = 0

class Box:
    value: int64
    items: list[int64]
    def __init__(self, v: int64):
        global created
        self.value = v
        self.items = [v]
        created = created + 1
    def __del__(self):
        global destroyed
        destroyed = destroyed + 1

class Pair:
    first: int64
    second: int64
    def __init__(self, b: Box, y: int64):
        self.first = b.value + b.items[0]
        self.second = y

class Receiver:
    def __init__(self):
        pass
    @interface
    def accept(self, b: Box, y: int64) -> int64:
        return 0

class Impl(Receiver):
    bias: int64
    def __init__(self, bias: int64):
        self.bias = bias
    @interface
    def accept(self, b: Box, y: int64) -> int64:
        return self.bias + b.value + b.items[0] + y

def mutate_box(b: ref[Box], next_v: int64) -> int64:
    b().value = next_v
    b().items[0] = next_v
    return 1

def direct_fn(b: Box, y: int64) -> int64:
    return b.value + b.items[0] + y

def run_all() -> int64:
    total: int64 = 0
    # 1. 循环内多次调用，验证入口槽复用无栈增长与 double-free
    for i in range(4):
        b = Box(i + 1)
        total = total + direct_fn(b, mutate_box(ref(b), 99))
    # (2+1)+(4+1)+(6+1)+(8+1) = 3+5+7+9 = 24

    # 2. 闭包按值捕获 Box 并多次调用（验证 borrowed_capture 仍独立复制而非 move）
    b2 = Box(10)
    reader: callable[[int64], int64] = lambda (y: int64): b2.value + b2.items[0] + y
    r_cb1 = reader(1)
    r_cb2 = reader(2)
    # 21 + 22 = 43

    # 3. 构造器 Pair(b, mutate(ref(b)))
    b3 = Box(5)
    p = Pair(b3, mutate_box(ref(b3), 77))
    # p.first == 10, p.second == 1

    # 4. 方法调用与 vref 接口调用
    impl = Impl(3)
    b4 = Box(4)
    r_method = impl.accept(b4, mutate_box(ref(b4), 66))
    # 3 + 4 + 4 + 1 = 12
    vr: vref[Receiver] = vref[Receiver](impl)
    b5 = Box(6)
    r_vref = vr.accept(b5, mutate_box(ref(b5), 55))
    # 3 + 6 + 6 + 1 = 16

    if total == 24 and r_cb1 == 21 and r_cb2 == 22 and p.first == 10 and p.second == 1 and r_method == 12 and r_vref == 16:
        return 1
    return 0

def main() -> int64:
    ok = run_all()
    if ok == 1 and created == 8 and destroyed == 16:
        return 42
    return 1
"""
        _run_lljit_and_native(self, source, name="loop_indirect_ctor_method_vref")

    def test_rvalue_return_passed_to_assign_and_overwrite_dtor_throw_cleans_arg_snapshot(
        self,
    ) -> None:
        source = """
live: int64 = 0
assigns: int64 = 0

class Box:
    value: int64
    def __init__(self, v: int64):
        global live
        self.value = v
        live = live + 1
    def __assign__(self, other: cref[Box]):
        global live, assigns
        self.value = other().value + 1
        live = live + 1
        assigns = assigns + 1
    def __del__(self):
        global live
        live = live - 1

class BombTarget:
    arm: bool
    inner: int64
    def __init__(self, b: Box, arm: bool):
        self.arm = arm
        self.inner = b.value
    def __del__(self):
        if self.arm:
            raise ValueError("dtor boom")

def make_box() -> Box:
    return Box(20)

def read_box(b: Box) -> int64:
    return b.value

def run_cases() -> int64:
    # 1. rvalue 函数返回值传给带 __assign__ 的按值 class 参数
    got = read_box(make_box())

    # 2. 原位覆盖 target = BombTarget(src, False)：先求值实参并快照 src，
    #    随后旧 target.__del__ 抛异常并按 Python unraisable 报告到 stderr，
    #    原位继续构造新对象且不泄漏任何快照。
    src = Box(7)
    caught: int64 = 0
    replaced_inner: int64 = 0
    try:
        t = BombTarget(src, True)
        t = BombTarget(src, False)
        replaced_inner = t.inner
    except ValueError:
        caught = 1
    if got == 21 and caught == 0 and replaced_inner == 8:
        return 1
    return 0

def main() -> int64:
    ok = run_cases()
    if ok == 1 and assigns == 3 and live == 0:
        return 42
    return 1
"""
        _run_lljit_and_native(
            self,
            source,
            name="rvalue_assign_and_overwrite_throw",
            expected_stderr=(
                "Exception ignored in: BombTarget.__del__\n"
                "ValueError: dtor boom\n"
            ),
        )


if __name__ == "__main__":
    unittest.main()
