"""Inner for/while exits inside finally do not override pending exceptions while outer exits do."""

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
    run_linked_main_result_isolated,
)

__all__: list[str] = ["FinallyLoopOverrideIntegrationTests"]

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

_TRACKED_HEADER: Final[str] = """
created: int64 = 0
destroyed: int64 = 0
destroyed_twice: int64 = 0
alive: list[bool] = []

payloads_created: int64 = 0
payloads_destroyed: int64 = 0
payloads_destroyed_twice: int64 = 0
payload_alive: list[bool] = []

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

class LoopErr(Exception):
    code: int64
    slot: int64
    items: list[Item]

    def __init__(self, code: int64):
        global payloads_created
        global payload_alive
        self.code = code
        self.slot = len(payload_alive)
        payload_alive.append(True)
        payloads_created = payloads_created + 1
        self.items = [Item(code * 10)]

    def __del__(self):
        global payloads_destroyed
        global payloads_destroyed_twice
        global payload_alive
        if payload_alive[self.slot]:
            payload_alive[self.slot] = False
            payloads_destroyed = payloads_destroyed + 1
        else:
            payloads_destroyed_twice = payloads_destroyed_twice + 1

def verify_counts() -> int64:
    if destroyed_twice != 0:
        return 91
    if payloads_destroyed_twice != 0:
        return 92
    if created != destroyed:
        return 93
    if payloads_created != payloads_destroyed:
        return 94
    return 0
"""


def _compile_ir(source: str, *, opt_level: int) -> str:
    with tempfile.TemporaryDirectory() as tmp_dir:
        source_path = Path(tmp_dir) / "finally_loop_override.cy"
        _ = source_path.write_text(source, encoding="utf-8")
        return compile_file(str(source_path), opt_level=opt_level)


def _extract_llvm_function_body(ir: str, func_name: str) -> str:
    marker = "define "
    for chunk in ir.split("\n}\n"):
        for line in chunk.splitlines():
            if line.startswith(marker) and f"@{func_name}(" in line:
                return chunk + "\n}\n"
    raise AssertionError(f"Function @{func_name} not found in IR")


def _build_and_run_native(ir: str, *, opt_level: int) -> subprocess.CompletedProcess[str]:
    with tempfile.TemporaryDirectory() as tmp_dir:
        tmp_root = Path(tmp_dir)
        ir_path = tmp_root / f"finally_loop_override_O{opt_level}.ll"
        obj_path = tmp_root / f"finally_loop_override_O{opt_level}.o"
        binary_path = tmp_root / f"finally_loop_override_O{opt_level}"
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


class FinallyLoopOverrideIntegrationTests(unittest.TestCase):
    """Verify inner vs outer loop break/continue precision across finally lowering."""

    def _assert_all_backends(self, source: str, expected_code: int) -> None:
        has_native_linker = check_in_process_linker_capabilities().available
        for opt_level in (0, 2):
            ir = _compile_ir(source, opt_level=opt_level)
            with self.subTest(backend="lljit", opt_level=opt_level):
                jit_result: InProcessRunResult = run_linked_main_result(
                    ir, opt_level=opt_level
                )
                self.assertEqual(jit_result.returncode, expected_code, jit_result.stderr)
            if has_native_linker:
                with self.subTest(backend="native", opt_level=opt_level):
                    native = _build_and_run_native(ir, opt_level=opt_level)
                    self.assertEqual(native.returncode, expected_code, native.stderr)

    def test_ir_landingpad_cleanup_only_for_inner_loops_and_catch_all_for_outer_loops(
        self,
    ) -> None:
        source = """
def might_fail(x: int64) -> None:
    if x < 0:
        raise ValueError("boom")

def inner_loops_do_not_override(x: int64) -> int64:
    acc: int64 = 0
    try:
        might_fail(x)
        acc = acc + 1
    finally:
        for i in range(4):
            if i == 1:
                continue
            if i == 3:
                break
            acc = acc + i
        j: int64 = 0
        while j < 4:
            j = j + 1
            if j == 1:
                continue
            if j == 3:
                break
            acc = acc + j
    return acc

def outer_loop_break_does_override(x: int64) -> int64:
    acc: int64 = 0
    for step in range(2):
        try:
            might_fail(x)
            acc = acc + 10
        finally:
            if step == 0:
                break
    return acc

def main() -> int64:
    return outer_loop_break_does_override(1) + inner_loops_do_not_override(1)
"""
        ir = _compile_ir(source, opt_level=0)
        inner_fn_ir = _extract_llvm_function_body(ir, "inner_loops_do_not_override")
        outer_fn_ir = _extract_llvm_function_body(ir, "outer_loop_break_does_override")

        self.assertIn("cleanup", inner_fn_ir)
        self.assertNotIn("catch ptr null", inner_fn_ir)
        self.assertIn("resume ", inner_fn_ir)

        self.assertIn("catch ptr null", outer_fn_ir)

    def test_for_and_while_inside_and_outside_finally_caught_matrix(self) -> None:
        source = (
            _TRACKED_HEADER
            + """
finally_trace: int64 = 0

def fail_with(code: int64) -> int64:
    guard = Item(code)
    if guard.tag > 0:
        raise LoopErr(code)
    return 0

def keep_going(step: int64, limit: int64) -> bool:
    probe = Item(step + 500)
    return probe.tag - 500 < limit

def inner_for_and_while_on_return_and_unwind(should_throw: bool) -> int64:
    global finally_trace
    local_hold = [Item(1), Item(2)]
    try:
        if should_throw:
            return fail_with(7) + len(local_hold)
        return 30 + len(local_hold)
    finally:
        for idx in range(5):
            iter_item = Item(idx + 100)
            if idx == 1:
                continue
            if idx == 3:
                break
            finally_trace = finally_trace + iter_item.tag - 100
        w: int64 = 0
        while keep_going(w, 4):
            w_item = Item(w + 200)
            w = w + 1
            if w == 1:
                continue
            if w == 3:
                break
            finally_trace = finally_trace + (w_item.tag - 200)

def outer_for_and_while_overridden_by_finally() -> int64:
    acc: int64 = 0
    for f_step in range(4):
        try:
            _a = fail_with(11 + f_step)
        finally:
            for inner in range(2):
                if inner == 1:
                    break
                acc = acc + 1
            if f_step < 2:
                continue
            break

    w_step: int64 = 0
    while w_step < 4:
        w_step = w_step + 1
        try:
            _b = fail_with(20 + w_step)
        finally:
            k: int64 = 0
            while k < 3:
                k = k + 1
                if k == 2:
                    break
                acc = acc + 10
            if w_step < 2:
                continue
            break
    return acc

def outer_for_and_while_exited_from_try_with_inner_finally_loops() -> int64:
    acc: int64 = 0
    for f_step in range(3):
        try:
            hold = Item(f_step + 300)
            if hold.tag - 300 == 0:
                continue
            break
        finally:
            n: int64 = 0
            while n < 3:
                n = n + 1
                if n == 1:
                    continue
                if n == 3:
                    break
                acc = acc + n

    w_step: int64 = 0
    while w_step < 3:
        w_step = w_step + 1
        try:
            hold2 = Item(w_step + 400)
            if hold2.tag - 400 == 1:
                continue
            break
        finally:
            for m in range(4):
                if m == 0:
                    continue
                if m == 2:
                    break
                acc = acc + m * 5
    return acc

def main() -> int64:
    ret_ok = inner_for_and_while_on_return_and_unwind(False)
    caught_code: int64 = 0
    try:
        _u = inner_for_and_while_on_return_and_unwind(True)
    except LoopErr as err:
        caught_code = err().code

    override_acc = outer_for_and_while_overridden_by_finally()
    try_exit_acc = outer_for_and_while_exited_from_try_with_inner_finally_loops()

    check = verify_counts()
    if check != 0:
        return check
    if ret_ok != 32:
        return 81
    if caught_code != 7:
        return 82
    if finally_trace != 6:
        return 83
    if override_acc != 23:
        return 84
    if try_exit_acc != 14:
        return 85
    return 42
"""
        )
        self._assert_all_backends(source, 42)

    def test_uncaught_exception_is_not_swallowed_by_inner_loops_in_finally(self) -> None:
        source = """
def fail_uncaught() -> None:
    try:
        raise ValueError("must remain uncaught")
    finally:
        for i in range(3):
            if i == 1:
                break
        j: int64 = 0
        while j < 3:
            j = j + 1
            if j == 1:
                continue
            break

def main() -> int64:
    fail_uncaught()
    return 0
"""
        has_native_linker = check_in_process_linker_capabilities().available
        for opt_level in (0, 2):
            ir = _compile_ir(source, opt_level=opt_level)
            with self.subTest(backend="lljit", opt_level=opt_level):
                jit_res = run_linked_main_result_isolated(ir, opt_level=opt_level)
                self.assertNotEqual(jit_res.returncode, 0)
            if has_native_linker:
                with self.subTest(backend="native", opt_level=opt_level):
                    native_res = _build_and_run_native(ir, opt_level=opt_level)
                    self.assertNotEqual(native_res.returncode, 0)


if __name__ == "__main__":
    _ = unittest.main()
