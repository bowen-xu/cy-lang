"""Safe reference copy boundary for dynamic owned results."""

from __future__ import annotations

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from cyc.build_backend import check_in_process_linker_capabilities
from tests.integration.lljit_execution_helpers import run_linked_main_result_isolated
from tests.integration.ref_model_helpers import compile_source

_ROOT = Path(__file__).resolve().parents[2]
_CASES = {
    "borrowed_return": """
destroyed: int64 = 0
class Speaker:
    @interface
    def speak(self) -> int64: ...
class Box:
    value: int64
    def __init__(self):
        self.value = 42
borrowed: ref[Box] = new Box()
class Child:
    p: ref[Box]
    def __init__(self):
        self.p = borrowed
    def __del__(self):
        global destroyed
        destroyed = destroyed + 1
class Dog:
    child: Child
    def __init__(self):
        self.child = Child()
    def speak(self) -> int64:
        return 42
def make_copy() -> Dog:
    global destroyed
    t: type[Speaker] = Dog
    item = vref[Speaker](t())
    pointer: ref[Dog] = ref[Dog].unsafe_cast(item)
    destroyed = 0
    return pointer()
def use_copy() -> int64:
    result = make_copy()
    if destroyed != 1:
        return 1
    return result.child.p.value
def main() -> int64:
    global borrowed
    value = use_copy()
    if destroyed != 2:
        return 2
    del borrowed
    return value
""",
    "borrowed_parameter": """
destroyed: int64 = 0
class Speaker:
    @interface
    def speak(self) -> int64: ...
class Box:
    value: int64
    def __init__(self):
        self.value = 42
borrowed: ref[Box] = new Box()
class Child:
    p: ref[Box]
    def __init__(self):
        self.p = borrowed
    def __del__(self):
        global destroyed
        destroyed = destroyed + 1
class Dog:
    child: Child
    def __init__(self):
        self.child = Child()
    def speak(self) -> int64:
        return 42
def observe(value: Dog) -> int64:
    return value.child.p.value
def statically() -> int64:
    global destroyed
    value = Dog()
    destroyed = 0
    return observe(value)
def dynamically() -> int64:
    global destroyed
    t: type[Speaker] = Dog
    item = vref[Speaker](t())
    pointer: ref[Dog] = ref[Dog].unsafe_cast(item)
    destroyed = 0
    return observe(pointer())
def main() -> int64:
    global borrowed
    x = statically()
    first = destroyed
    y = dynamically()
    second = destroyed
    del borrowed
    if x == 42 and y == 42 and first == second:
        return 42
    return first * 10 + second
""",
    "custom_copy_guard": """
class Speaker:
    @interface
    def speak(self) -> int64: ...
class Box:
    value: int64
    def __init__(self):
        self.value = 42
class Child:
    p: ref[Box]
    def __init__(self):
        self.p = new Box()
    def __assign__(self, other: cref[Child]):
        self.p = new Box()
    def __del__(self):
        del self.p
class Dog:
    child: Child
    def __init__(self):
        self.child = Child()
    def speak(self) -> int64:
        return 42
def make_copy() -> Dog:
    t: type[Speaker] = Dog
    item = vref[Speaker](t())
    pointer: ref[Dog] = ref[Dog].unsafe_cast(item)
    return pointer()
def main() -> int64:
    result = make_copy()
    return result.child.p.value
""",
}


class OwnedVrefBorrowedCopyTests(unittest.TestCase):
    """Non-owning references do not affect independent destruction of value copies."""

    def test_borrowed_references_and_custom_copy_guard(self) -> None:
        for name, source in _CASES.items():
            with self.subTest(case=name):
                _, ir = compile_source(source)
                result = run_linked_main_result_isolated(
                    ir, module_name=f"owned_borrow_{name}"
                )
                self.assertFalse(result.stderr, result.stderr)
                self.assertEqual(result.returncode, 42)
                if not check_in_process_linker_capabilities().available:
                    self.skipTest("需要 native object linker")
                with tempfile.TemporaryDirectory() as tmp:
                    directory = Path(tmp)
                    entry = directory / "main.cy"
                    _ = entry.write_text(source.lstrip(), encoding="utf-8")
                    executable = directory / "program"
                    build = subprocess.run(
                        [
                            sys.executable,
                            "-m",
                            "cyc.main",
                            "build",
                            str(entry),
                            "-o",
                            str(executable),
                        ],
                        cwd=_ROOT,
                        capture_output=True,
                        text=True,
                        check=False,
                    )
                    self.assertEqual(build.returncode, 0, build.stderr)
                    native = subprocess.run(
                        [str(executable)], capture_output=True, text=True, check=False
                    )
                    self.assertEqual(native.returncode, 42, native.stderr)
