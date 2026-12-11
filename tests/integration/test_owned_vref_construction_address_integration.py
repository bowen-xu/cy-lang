"""Construct dynamic owned results in-place at the final address and preserve field state across exceptions."""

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
    "object_self": (
        """
class Speaker:
    @interface
    def speak(self) -> int64: ...
class Dog:
    me: ref[Dog]
    def __init__(self):
        self.me = ref(self)
    def speak(self) -> int64:
        if self.me == ref(self):
            return 42
        return 7
def main() -> int64:
    t: type[Speaker] = Dog
    item = vref[Speaker](t())
    return item.speak()
""",
        42,
    ),
    "field_self": (
        """
status: int64 = 0
class Speaker:
    @interface
    def speak(self) -> int64: ...
class Child:
    me: ref[Child]
    def __init__(self):
        self.me = ref(self)
    def __del__(self):
        global status
        if self.me == ref(self):
            status = 42
        else:
            status = 7
class Dog:
    child: Child
    def __init__(self):
        self.child = Child()
    def speak(self) -> int64:
        return 42
def exercise():
    t: type[Speaker] = Dog
    item = vref[Speaker](t())
    result = item.speak()
def main() -> int64:
    exercise()
    return status
""",
        42,
    ),
    "parameter": (
        """
class Speaker:
    @interface
    def speak(self) -> int64: ...
class Dog:
    me: ref[Dog]
    value: int64
    def __init__(self, value: int64):
        self.me = ref(self)
        self.value = value
    def speak(self) -> int64:
        if self.me == ref(self):
            return self.value
        return 7
def main() -> int64:
    t: type[Speaker] = Dog
    item = vref[Speaker](t(42))
    return item.speak()
""",
        42,
    ),
    "tuple_parameter": (
        """
class Speaker:
    @interface
    def speak(self) -> int64: ...
class Dog:
    n: int64
    me: ref[Dog]
    def __init__(self, values: tuple[int64, int64]):
        self.n = values[0] + values[1]
        self.me = ref(self)
    def speak(self) -> int64:
        if self.me == ref(self):
            return self.n
        return 7
def main() -> int64:
    t: type[Speaker] = Dog
    item = vref[Speaker](t((40, 2)))
    return item.speak()
""",
        42,
    ),
    "ctor_failure_self": (
        """
trace: int64 = 0
class Speaker:
    @interface
    def speak(self) -> int64: ...
class Child:
    me: ref[Child]
    def __init__(self):
        self.me = ref(self)
    def __del__(self):
        global trace
        if self.me == ref(self):
            trace = 42
        else:
            trace = 7
class Dog:
    child: Child
    def __init__(self):
        self.child = Child()
        raise ValueError("fail")
    def speak(self) -> int64:
        return 42
def exercise():
    t: type[Speaker] = Dog
    item = vref[Speaker](t())
    x = item.speak()
def main() -> int64:
    try:
        exercise()
    except ValueError:
        return trace
    return 0
""",
        42,
    ),
    "partial_fields": (
        """
trace: int64 = 0
class Speaker:
    @interface
    def speak(self) -> int64: ...
class Child:
    id: int64
    def __init__(self, n: int64):
        self.id = n
        if n == 2:
            raise ValueError("child")
    def __del__(self):
        global trace
        trace = trace * 10 + self.id
class Dog:
    first: Child
    second: Child
    def __init__(self):
        self.first = Child(1)
        self.second = Child(2)
    def __del__(self):
        global trace
        trace = trace * 10 + 9
    def speak(self) -> int64:
        return 42
def exercise():
    t: type[Speaker] = Dog
    item = vref[Speaker](t())
    x = item.speak()
def main() -> int64:
    try:
        exercise()
    except ValueError:
        return trace
    return 99
""",
        1,
    ),
}


class OwnedVrefConstructionAddressTests(unittest.TestCase):
    """Self references on objects and subfields should point to the actual constructed address."""

    def test_final_address_and_constructor_failure(self) -> None:
        for name, (source, expected) in _CASES.items():
            with self.subTest(case=name):
                _, ir = compile_source(source)
                result = run_linked_main_result_isolated(
                    ir, module_name=f"owned_address_{name}"
                )
                self.assertFalse(result.stderr, result.stderr)
                self.assertEqual(result.returncode, expected)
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
                    self.assertEqual(native.returncode, expected, native.stderr)
