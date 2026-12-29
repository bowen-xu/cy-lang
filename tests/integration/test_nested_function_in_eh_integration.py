"""Nested functions defined inside try, except, and finally isolate EH and loop state."""

from __future__ import annotations

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Final

from cyc.build_backend import check_in_process_linker_capabilities
from cyc.compiler import compile_file
from tests.integration.lljit_execution_helpers import (
    InProcessRunResult,
    run_linked_main_result,
)

__all__: list[str] = ["NestedFunctionInEhIntegrationTests"]

_TRACKED_HEADER: Final[str] = """
created: int64 = 0
destroyed: int64 = 0
destroyed_twice: int64 = 0
alive: list[bool] = []

class Item:
    tag: int64
    slot: int64

    def __init__(self, tag: int64):
        global created
        global alive
        self.tag = tag
        self.slot = len(alive)
        alive.append(True)
        created = created + 1

    def __assign__(self, other: cref[Item]):
        global created
        global alive
        self.tag = other().tag
        self.slot = len(alive)
        alive.append(True)
        created = created + 1

    def __del__(self):
        global destroyed
        global destroyed_twice
        global alive
        if alive[self.slot]:
            alive[self.slot] = False
            destroyed = destroyed + 1
        else:
            destroyed_twice = destroyed_twice + 1

class AppErr(Exception):
    code: int64
    items: list[Item]

    def __init__(self, code: int64, seed: int64):
        self.code = code
        self.items = [Item(seed), Item(seed + 1)]
"""


def _compile_ir(source: str, *, opt_level: int) -> str:
    with tempfile.TemporaryDirectory() as tmp_dir:
        source_path = Path(tmp_dir) / "nested_fn_eh.cy"
        _ = source_path.write_text(source, encoding="utf-8")
        return compile_file(str(source_path), opt_level=opt_level)


def _run_lljit(ir: str, *, opt_level: int) -> InProcessRunResult:
    return run_linked_main_result(ir, opt_level=opt_level)


_LINK_NATIVE_SCRIPT: Final[str] = """\
import sys
from pathlib import Path
from cyc.support import emit_object, link_exe, link_support_into_module
level = int(sys.argv[4])
ir = Path(sys.argv[1]).read_text(encoding="utf-8")
linked = link_support_into_module(ir, opt_level=level)
emit_object(linked, sys.argv[2], opt_level=level)
link_exe(sys.argv[2], sys.argv[3])
"""


def _build_and_run_native(ir: str, *, opt_level: int) -> subprocess.CompletedProcess[str]:
    with tempfile.TemporaryDirectory() as tmp_dir:
        tmp_root = Path(tmp_dir)
        ir_path = tmp_root / f"nested_fn_eh_O{opt_level}.ll"
        obj_path = tmp_root / f"nested_fn_eh_O{opt_level}.o"
        binary_path = tmp_root / f"nested_fn_eh_O{opt_level}"
        _ = ir_path.write_text(ir, encoding="utf-8")
        link_proc = subprocess.run(
            [
                sys.executable,
                "-c",
                _LINK_NATIVE_SCRIPT,
                str(ir_path),
                str(obj_path),
                str(binary_path),
                str(opt_level),
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        if link_proc.returncode != 0:
            raise RuntimeError(f"native link failed:\n{link_proc.stderr}")
        return subprocess.run(
            [str(binary_path)],
            capture_output=True,
            text=True,
            check=False,
        )


class NestedFunctionInEhIntegrationTests(unittest.TestCase):
    """Verify nested function lowering inside try, except, and finally blocks."""

    def _assert_all_backends(self, source: str, expected_code: int) -> None:
        has_native_linker = check_in_process_linker_capabilities().available
        for opt_level in (0, 2):
            ir = _compile_ir(source, opt_level=opt_level)
            with self.subTest(backend="lljit", opt_level=opt_level):
                jit_result = _run_lljit(ir, opt_level=opt_level)
                self.assertEqual(jit_result.returncode, expected_code, jit_result.stderr)
            if has_native_linker:
                with self.subTest(backend="native", opt_level=opt_level):
                    native = _build_and_run_native(ir, opt_level=opt_level)
                    self.assertEqual(native.returncode, expected_code, native.stderr)

    def test_nested_def_in_except_throwing_calls_inner_eh_and_recursion(self) -> None:
        source = (
            _TRACKED_HEADER
            + """
def might_fail(x: int64) -> int64:
    guard = Item(x)
    if x < 0:
        raise AppErr(0 - x, x + 100)
    return guard.tag

def exercise_except_nested() -> int64:
    outer_guard = Item(1)
    acc: int64 = outer_guard.tag
    try:
        might_fail(-10)
    except AppErr as err:
        def unguarded_thrower(v: int64) -> int64:
            local_item = Item(v)
            return might_fail(v) + local_item.tag - v

        def recursive_probe(depth: int64) -> int64:
            step_item = Item(depth)
            if depth == 0:
                res: int64 = 0
                try:
                    res = unguarded_thrower(-7)
                except AppErr:
                    res = 7 + step_item.tag
                finally:
                    cleanup_item = Item(50)
                    res = res + cleanup_item.tag - 50
                return res
            return step_item.tag + recursive_probe(depth - 1)

        acc = acc + err().code + recursive_probe(3)
        try:
            unguarded_thrower(-5)
        except AppErr as caught_from_nested:
            acc = acc + caught_from_nested().code
    return acc

def main() -> int64:
    total = exercise_except_nested()
    if destroyed_twice != 0:
        return 91
    if created != destroyed:
        return 92
    if total != 29:
        return 93
    return 42
"""
        )
        self._assert_all_backends(source, 42)

    def test_nested_def_in_finally_across_normal_return_break_and_unwind(self) -> None:
        source = (
            _TRACKED_HEADER
            + """
def fail_when_negative(x: int64) -> int64:
    temp = Item(x)
    if x < 0:
        raise AppErr(0 - x, 200)
    return temp.tag

def run_finally_normal() -> int64:
    trace: int64 = 0
    for step in range(2):
        try:
            try_item = Item(step + 10)
            trace = trace + 1 + try_item.tag - (step + 10)
        finally:
            def nested_in_finally(n: int64) -> int64:
                fin_item = Item(n + 30)
                if n <= 0:
                    try:
                        return fail_when_negative(-4)
                    except AppErr:
                        return 4 + fin_item.tag - 30
                return n + nested_in_finally(n - 1)

            trace = trace + nested_in_finally(2)
    return trace

def run_finally_return() -> int64:
    try:
        try_item = Item(10)
        return try_item.tag + 100
    finally:
        def nested_on_return(n: int64) -> int64:
            fin_item = Item(n + 30)
            if n <= 0:
                return fin_item.tag - 30
            return n + nested_on_return(n - 1)

        ignored = nested_on_return(2)

def run_finally_break() -> int64:
    trace: int64 = 0
    for step in range(2):
        try:
            try_item = Item(step + 10)
            if step == 0:
                break
            trace = trace + try_item.tag
        finally:
            def nested_on_break(n: int64) -> int64:
                fin_item = Item(n + 30)
                if n <= 0:
                    try:
                        return fail_when_negative(-4)
                    except AppErr:
                        return 4 + fin_item.tag - 30
                return n + nested_on_break(n - 1)

            trace = trace + nested_on_break(2)
    return trace

def run_finally_unwind() -> int64:
    trace: int64 = 0
    try:
        try_item = Item(10)
        fail_when_negative(-9)
        trace = trace + try_item.tag
    finally:
        def nested_on_unwind(n: int64) -> int64:
            fin_item = Item(n + 30)
            if n <= 0:
                try:
                    return fail_when_negative(-4)
                except AppErr:
                    return 4 + fin_item.tag - 30
            return n + nested_on_unwind(n - 1)

        trace = trace + nested_on_unwind(2)
    return trace

def main() -> int64:
    normal_val = run_finally_normal()
    ret_val = run_finally_return()
    break_val = run_finally_break()
    unwind_val: int64 = 0
    try:
        run_finally_unwind()
    except AppErr as outer_err:
        unwind_val = outer_err().code

    if destroyed_twice != 0:
        return 81
    if created != destroyed:
        return 82
    if normal_val != 16:
        return 83
    if ret_val != 110:
        return 84
    if break_val != 7:
        return 85
    if unwind_val != 9:
        return 86
    return 42
"""
        )
        self._assert_all_backends(source, 42)

    def test_closures_in_except_and_finally_capturing_bindings_and_returning_callable(
        self,
    ) -> None:
        source = (
            _TRACKED_HEADER
            + """
def make_saved_code_reader(code: int64) -> callable[[], int64]:
    try:
        raise AppErr(code, 300)
    except AppErr as err:
        saved_code = err().code + len(err().items)
        def read_saved() -> int64:
            return saved_code
        return read_saved

def capture_active_handlers() -> int64:
    outer_bias: int64 = 5
    observed: int64 = 0
    try:
        raise AppErr(11, 400)
    except AppErr as user_err:
        def inspect_user_err(scale: int64) -> int64:
            held = Item(scale)
            return user_err().code * scale + len(user_err().items) + outer_bias + held.tag - scale

        observed = observed + inspect_user_err(2)
    finally:
        def add_bias(delta: int64) -> int64:
            return outer_bias + delta

        observed = observed + add_bias(3)

    try:
        raise ValueError("bad-input")
    except ValueError as builtin_err:
        def inspect_builtin() -> int64:
            return len(builtin_err.message)

        observed = observed + inspect_builtin()
    return observed

def main() -> int64:
    reader = make_saved_code_reader(15)
    from_reader = reader()
    from_captures = capture_active_handlers()
    if destroyed_twice != 0:
        return 71
    if created != destroyed:
        return 72
    if from_reader != 17:
        return 73
    if from_captures != 46:
        return 74
    return 42
"""
        )
        self._assert_all_backends(source, 42)

    def test_nested_def_inside_for_loop_in_except_and_finally_isolates_for_depth(self) -> None:
        source = """
def test_stop_iteration_isolation() -> int64:
    score: int64 = 0
    try:
        raise ValueError("trigger")
    except ValueError:
        for i in range(3):
            def raise_stop_in_except() -> int64:
                raise StopIteration()

            try:
                raise_stop_in_except()
            except StopIteration:
                score = score + i + 1
    finally:
        for j in range(2):
            def raise_stop_in_finally() -> int64:
                raise StopIteration()

            try:
                raise_stop_in_finally()
            except StopIteration:
                score = score + 10 + j
    return score

def main() -> int64:
    if test_stop_iteration_isolation() != 27:
        return 61
    return 42
"""
        self._assert_all_backends(source, 42)


if __name__ == "__main__":
    _ = unittest.main()
