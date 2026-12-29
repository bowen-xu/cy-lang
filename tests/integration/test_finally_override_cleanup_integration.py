"""Nested try/finally scopes and finally overrides destroy temporaries and staged returns once."""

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

__all__: list[str] = ["FinallyOverrideCleanupIntegrationTests"]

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
destroy_tags: list[int64] = []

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
        global destroy_tags
        if alive[self.slot]:
            alive[self.slot] = False
            destroyed = destroyed + 1
            destroy_tags.append(self.tag)
        else:
            destroyed_twice = destroyed_twice + 1

class FlowErr(Exception):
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
        self.items = [Item(code * 100)]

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
        source_path = Path(tmp_dir) / "finally_override_cleanup.cy"
        _ = source_path.write_text(source, encoding="utf-8")
        return compile_file(str(source_path), opt_level=opt_level)


def _run_lljit(ir: str, *, opt_level: int) -> InProcessRunResult:
    return run_linked_main_result(ir, opt_level=opt_level)


def _build_and_run_native(ir: str, *, opt_level: int) -> subprocess.CompletedProcess[str]:
    with tempfile.TemporaryDirectory() as tmp_dir:
        tmp_root = Path(tmp_dir)
        ir_path = tmp_root / f"finally_override_cleanup_O{opt_level}.ll"
        obj_path = tmp_root / f"finally_override_cleanup_O{opt_level}.o"
        binary_path = tmp_root / f"finally_override_cleanup_O{opt_level}"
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


class FinallyOverrideCleanupIntegrationTests(unittest.TestCase):
    """Verify nested-scope temporary and staged return value cleanup across finally exits."""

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

    def test_nested_try_scope_and_finally_temporaries_cleaned_across_all_overrides(
        self,
    ) -> None:
        source = (
            _TRACKED_HEADER
            + """
def throw_after_reading(xs: list[Item], err_code: int64) -> int64:
    if len(xs) > 0:
        raise FlowErr(err_code)
    return 0

def inspect_items(xs: list[Item]) -> int64:
    return len(xs)

def propagate_without_override() -> None:
    top_local = [Item(1)]
    try:
        if len(top_local) == 1:
            _x = throw_after_reading([Item(2), Item(3)], 7)
    finally:
        if inspect_items([Item(4)]) == 1:
            pass

def override_with_return() -> int64:
    top_local = [Item(10)]
    try:
        if len(top_local) == 1:
            return throw_after_reading([Item(11), Item(12)], 8)
    finally:
        if inspect_items([Item(13), Item(14)]) == 2:
            return 55
    return 0

def override_with_break_and_continue() -> int64:
    acc: int64 = 0
    for step in range(3):
        try:
            loop_local = [Item(20 + step)]
            if len(loop_local) == 1:
                acc = acc + throw_after_reading([Item(30 + step)], 9)
        finally:
            if inspect_items([Item(40 + step)]) == 1:
                if step == 0:
                    acc = acc + 3
                    continue
                acc = acc + 4
                break
    return acc

def override_with_raise() -> None:
    try:
        if inspect_items([Item(60)]) == 1:
            _y = throw_after_reading([Item(61), Item(62)], 5)
    finally:
        if inspect_items([Item(63)]) == 1:
            raise FlowErr(6)

def main() -> int64:
    caught1: int64 = 0
    try:
        propagate_without_override()
    except FlowErr as e1:
        caught1 = e1().code

    ret_val = override_with_return()
    loop_val = override_with_break_and_continue()

    caught2: int64 = 0
    try:
        override_with_raise()
    except FlowErr as e2:
        caught2 = e2().code

    check = verify_counts()
    if check != 0:
        return check
    if caught1 != 7 or ret_val != 55 or loop_val != 7 or caught2 != 6:
        return 95
    return 42
"""
        )
        self._assert_all_backends(source, 42)

    def test_staged_owned_returns_destroyed_on_override_and_preserved_on_normal_finally(
        self,
    ) -> None:
        source = (
            _TRACKED_HEADER
            + """
def list_return_overridden_by_return() -> list[Item]:
    xs = [Item(1), Item(2)]
    try:
        return xs
    finally:
        return [Item(9)]

def list_return_overridden_by_raise() -> list[Item]:
    xs = [Item(3), Item(4)]
    try:
        return xs
    finally:
        raise FlowErr(11)

def list_return_preserved_when_finally_mutates_local() -> list[Item]:
    xs = [Item(5)]
    try:
        return xs
    finally:
        xs.append(Item(6))

def tuple_return_overridden_by_return() -> tuple[Item, int64]:
    pair = (Item(7), 70)
    try:
        return pair
    finally:
        return (Item(8), 80)

def variant_return_overridden_by_return() -> Item | int64:
    v: Item | int64 = Item(15)
    try:
        return v
    finally:
        return 99

def callable_return_overridden_by_return(seed: int64) -> callable[[], int64]:
    captured = [Item(seed)]
    def read_first() -> int64:
        return len(captured)

    fallback_items = [Item(seed + 1), Item(seed + 2)]
    def read_second() -> int64:
        return len(fallback_items)

    try:
        return read_first
    finally:
        return read_second

def exercise_staged_returns() -> int64:
    score: int64 = 0
    r_list = list_return_overridden_by_return()
    score = score + len(r_list) + r_list[0].tag

    try:
        _ignored = list_return_overridden_by_raise()
    except FlowErr as err:
        score = score + err().code

    snap_list = list_return_preserved_when_finally_mutates_local()
    if len(snap_list) != 1 or snap_list[0].tag != 5:
        return -1
    score = score + snap_list[0].tag

    tup = tuple_return_overridden_by_return()
    score = score + tup[0].tag + tup[1]

    var_res = variant_return_overridden_by_return()
    if isinstance(var_res, int64):
        score = score + var_res
    else:
        return -2

    fn = callable_return_overridden_by_return(30)
    score = score + fn()
    return score

def main() -> int64:
    score = exercise_staged_returns()
    check = verify_counts()
    if check != 0:
        return check
    if score != 215:
        return 96
    return 42
"""
        )
        self._assert_all_backends(source, 42)


if __name__ == "__main__":
    _ = unittest.main()
