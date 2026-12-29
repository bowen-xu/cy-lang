"""Nested catch and finally exits destroy enclosing caught exception payloads once."""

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

__all__: list[str] = ["NestedCatchPayloadCleanupIntegrationTests"]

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

_TRACKED_EXCEPTIONS_HEADER: Final[str] = """
items_created: int64 = 0
items_destroyed: int64 = 0
items_destroyed_twice: int64 = 0
item_alive: list[bool] = []

payloads_created: int64 = 0
payloads_destroyed: int64 = 0
payloads_destroyed_twice: int64 = 0
payload_alive: list[bool] = []
destroy_order: list[int64] = []

class Item:
    tag: int64
    slot: int64

    def __init__(self, tag: int64):
        global items_created
        global item_alive
        self.tag = tag
        self.slot = len(item_alive)
        item_alive.append(True)
        items_created = items_created + 1

    def __assign__(self, other: cref[Item]):
        global items_created
        global item_alive
        self.tag = other().tag
        self.slot = len(item_alive)
        item_alive.append(True)
        items_created = items_created + 1

    def __del__(self):
        global items_destroyed
        global items_destroyed_twice
        global item_alive
        if item_alive[self.slot]:
            item_alive[self.slot] = False
            items_destroyed = items_destroyed + 1
        else:
            items_destroyed_twice = items_destroyed_twice + 1

class OuterErr(Exception):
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
        self.items = [Item(code * 10 + 1), Item(code * 10 + 2)]

    def __del__(self):
        global payloads_destroyed
        global payloads_destroyed_twice
        global payload_alive
        global destroy_order
        if payload_alive[self.slot]:
            payload_alive[self.slot] = False
            payloads_destroyed = payloads_destroyed + 1
            destroy_order.append(self.code)
        else:
            payloads_destroyed_twice = payloads_destroyed_twice + 1

class InnerErr(Exception):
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
        self.items = [Item(code * 10 + 3)]

    def __del__(self):
        global payloads_destroyed
        global payloads_destroyed_twice
        global payload_alive
        global destroy_order
        if payload_alive[self.slot]:
            payload_alive[self.slot] = False
            payloads_destroyed = payloads_destroyed + 1
            destroy_order.append(self.code)
        else:
            payloads_destroyed_twice = payloads_destroyed_twice + 1

class OtherErr(Exception):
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
        self.items = [Item(code * 10 + 4)]

    def __del__(self):
        global payloads_destroyed
        global payloads_destroyed_twice
        global payload_alive
        global destroy_order
        if payload_alive[self.slot]:
            payload_alive[self.slot] = False
            payloads_destroyed = payloads_destroyed + 1
            destroy_order.append(self.code)
        else:
            payloads_destroyed_twice = payloads_destroyed_twice + 1

def verify_all_clean() -> int64:
    if items_destroyed_twice != 0:
        return 91
    if payloads_destroyed_twice != 0:
        return 92
    if items_created != items_destroyed:
        return 93
    if payloads_created != payloads_destroyed:
        return 94
    return 0
"""


def _compile_ir(source: str, *, opt_level: int) -> str:
    with tempfile.TemporaryDirectory() as tmp_dir:
        source_path = Path(tmp_dir) / "nested_catch_cleanup.cy"
        _ = source_path.write_text(source, encoding="utf-8")
        return compile_file(str(source_path), opt_level=opt_level)


def _run_lljit(ir: str, *, opt_level: int) -> InProcessRunResult:
    return run_linked_main_result(ir, opt_level=opt_level)


def _build_and_run_native(ir: str, *, opt_level: int) -> subprocess.CompletedProcess[str]:
    with tempfile.TemporaryDirectory() as tmp_dir:
        tmp_root = Path(tmp_dir)
        ir_path = tmp_root / f"nested_catch_cleanup_O{opt_level}.ll"
        obj_path = tmp_root / f"nested_catch_cleanup_O{opt_level}.o"
        binary_path = tmp_root / f"nested_catch_cleanup_O{opt_level}"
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


class NestedCatchPayloadCleanupIntegrationTests(unittest.TestCase):
    """Verify enclosing catch payload destruction across nested try/except/finally exits."""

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

    def test_inner_handler_raises_new_throws_from_call_and_unmatched_raises(self) -> None:
        source = (
            _TRACKED_EXCEPTIONS_HEADER
            + """
def throw_other(code: int64) -> None:
    local_guard = Item(code)
    if local_guard.tag > 0:
        raise OtherErr(code)

def inner_handler_direct_raise() -> None:
    outer_local = Item(100)
    try:
        raise OuterErr(10 + outer_local.tag - 100)
    except OuterErr as outer_err:
        handler_local = [Item(200)]
        try:
            raise InnerErr(20 + len(handler_local) - 1)
        except InnerErr as inner_err:
            raise OtherErr(outer_err().code + inner_err().code)

def inner_handler_call_throw() -> None:
    try:
        raise OuterErr(11)
    except OuterErr as outer_err:
        try:
            raise InnerErr(22)
        except InnerErr as inner_err:
            throw_other(outer_err().code + inner_err().code)

def inner_try_unmatched_call() -> None:
    try:
        raise OuterErr(12)
    except OuterErr as outer_err:
        try:
            throw_other(outer_err().code + 30)
        except InnerErr:
            pass

def inner_try_unmatched_raise() -> None:
    try:
        raise OuterErr(14)
    except OuterErr as outer_err:
        try:
            raise OtherErr(outer_err().code + 40)
        except InnerErr:
            pass

def inner_try_finally_return() -> int64:
    try:
        raise OuterErr(13)
    except OuterErr as outer_err:
        fin_step: int64 = 0
        local_guard = Item(350)
        try:
            return outer_err().code + 7 + local_guard.tag - 350
        finally:
            fin_step = fin_step + 1
    return 0

def main() -> int64:
    observed: int64 = 0
    try:
        inner_handler_direct_raise()
    except OtherErr as err1:
        observed = observed + err1().code

    try:
        inner_handler_call_throw()
    except OtherErr as err2:
        observed = observed + err2().code

    try:
        inner_try_unmatched_call()
    except OtherErr as err3:
        observed = observed + err3().code

    try:
        inner_try_unmatched_raise()
    except OtherErr as err4:
        observed = observed + err4().code

    observed = observed + inner_try_finally_return()

    check = verify_all_clean()
    if check != 0:
        return check
    if observed != 179:
        return 95
    if destroy_order[0] != 20 or destroy_order[1] != 10 or destroy_order[2] != 30:
        return 96
    return 42
"""
        )
        self._assert_all_backends(source, 42)

    def test_bare_raise_in_inner_and_outer_handlers_preserves_lifo_cleanup(self) -> None:
        source = (
            _TRACKED_EXCEPTIONS_HEADER
            + """
def inner_bare_raise() -> None:
    try:
        raise OuterErr(101)
    except OuterErr as outer_err:
        try:
            raise InnerErr(outer_err().code + 100)
        except InnerErr:
            inner_guard = Item(1)
            if inner_guard.tag == 1:
                raise

def outer_bare_raise_after_handled_inner() -> None:
    try:
        raise OuterErr(303)
    except OuterErr as outer_err:
        try:
            raise InnerErr(outer_err().code + 100)
        except InnerErr:
            inner_guard = Item(2)
            _v = inner_guard.tag
        raise

def main() -> int64:
    seen_inner: int64 = 0
    seen_outer: int64 = 0
    try:
        inner_bare_raise()
    except InnerErr as caught_inner:
        seen_inner = caught_inner().code + len(caught_inner().items)

    try:
        outer_bare_raise_after_handled_inner()
    except OuterErr as caught_outer:
        seen_outer = caught_outer().code + len(caught_outer().items)

    check = verify_all_clean()
    if check != 0:
        return check
    if seen_inner != 202:
        return 85
    if seen_outer != 305:
        return 86
    if destroy_order[0] != 101 or destroy_order[1] != 201:
        return 87
    if destroy_order[2] != 403 or destroy_order[3] != 303:
        return 88
    return 42
"""
        )
        self._assert_all_backends(source, 42)

    def test_nested_handlers_exiting_via_return_outer_break_and_inner_loop_break(
        self,
    ) -> None:
        source = (
            _TRACKED_EXCEPTIONS_HEADER
            + """
def three_level_return() -> int64:
    try:
        raise OuterErr(1)
    except OuterErr as e1:
        try:
            raise InnerErr(2)
        except InnerErr as e2:
            try:
                raise OtherErr(3)
            except OtherErr as e3:
                return e1().code + e2().code + e3().code
    return 0

def outer_loop_break_and_continue() -> int64:
    acc: int64 = 0
    for step in range(3):
        try:
            raise OuterErr(10 + step)
        except OuterErr as outer_err:
            try:
                raise InnerErr(20 + step)
            except InnerErr as inner_err:
                acc = acc + outer_err().code + inner_err().code
                if step == 0:
                    continue
                break
    return acc

def inner_loop_inside_outer_handler() -> int64:
    acc: int64 = 0
    try:
        raise OuterErr(50)
    except OuterErr as outer_err:
        for step in range(3):
            try:
                raise InnerErr(60 + step)
            except InnerErr as inner_err:
                acc = acc + inner_err().code
                if step == 1:
                    break
        acc = acc + outer_err().code + len(outer_err().items)
    return acc

def main() -> int64:
    r1 = three_level_return()
    if destroy_order[0] != 3 or destroy_order[1] != 2 or destroy_order[2] != 1:
        return 75
    r2 = outer_loop_break_and_continue()
    r3 = inner_loop_inside_outer_handler()
    check = verify_all_clean()
    if check != 0:
        return check
    if r1 != 6:
        return 76
    if r2 != 62:
        return 77
    if r3 != 173:
        return 78
    return 42
"""
        )
        self._assert_all_backends(source, 42)


if __name__ == "__main__":
    _ = unittest.main()
