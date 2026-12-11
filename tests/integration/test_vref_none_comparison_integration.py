"""Verify vref comparison against None and operand evaluation."""

from __future__ import annotations

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from cyc.build_backend import check_in_process_linker_capabilities
from cyc.compiler import compile_file
from tests.integration.lljit_execution_helpers import run_linked_main_result_isolated

_ROOT = Path(__file__).resolve().parents[2]
_CASES = {
    "comparison_contexts": """\
class Item:
    def __init__(self, value: int64):
        self.value = value
    @interface
    def read(self) -> int64:
        return self.value
class Holder:
    def __init__(self, value: vref[Item]):
        self.value = value
    def get(self) -> vref[Item]:
        return self.value
View = vref[Item]
def is_empty[T](value: T) -> bool:
    return value == None
def identity(value: vref[Item]) -> vref[Item]:
    return value
def is_empty_cref(value: cref[vref[Item]]) -> bool:
    return value == None
def main() -> int64:
    obj = Item(42)
    empty: View = None
    live: View = vref[Item](obj)
    ptr: ref[View] = ref(live)
    holder = Holder(live)
    values: list[vref[Item]] = [empty, live]
    if empty != None or None != empty or live == None or None == live:
        return 1
    if is_empty(empty) and is_empty_cref(empty) and not is_empty(live) and ptr() != None and holder.get() != None and identity(values[0]) == None and None != values[1]:
        return values[1].read()
    return 2
""",
    "generic_interface": """\
class Reader:
    @interface
    def read(self) -> int64:
        return 0
class Box:
    def read(self) -> int64:
        return 42
def main() -> int64:
    obj = Box()
    empty: vref[Reader] = None
    live: vref[Reader] = vref[Reader](obj)
    if empty == None and None != live:
        return live.read()
    return 9
""",
    "generic_class": """\
class Box[T]:
    def __init__(self, value: T):
        self.value = value
    @interface
    def get(self) -> T:
        return self.value
def main() -> int64:
    obj = Box[int64](42)
    empty: vref[Box[int64]] = None
    live: vref[Box[int64]] = vref[Box[int64]](obj)
    if empty == None and None != live:
        return live.get()
    return 9
""",
    "branch_merge": """\
class Item:
    @interface
    def read(self) -> int64:
        return 42
def choose(flag: bool, obj: ref[Item]) -> vref[Item]:
    if flag:
        value: vref[Item] = vref[Item](obj)
    else:
        value: vref[Item] = None
    return value
def main() -> int64:
    obj = Item()
    if choose(False, ref(obj)) == None and None != choose(True, ref(obj)):
        return 42
    return 9
""",
    "effect_and_exception": """\
trace: int64 = 0
class Item:
    @interface
    def read(self) -> int64:
        return 42
def null_view() -> vref[Item]:
    global trace
    trace = trace * 10 + 1
    return None
def nil() -> None:
    global trace
    trace = trace * 10 + 2
    return None
def fail() -> None:
    global trace
    trace = trace * 10 + 3
    raise ValueError()
def main() -> int64:
    if not (null_view() == nil()) or not (nil() == null_view()):
        return 9
    try:
        if null_view() == fail():
            return 8
    except ValueError:
        if trace == 122113:
            return 42
    return 7
""",
    "temporary_cleanup": """\
destroyed: int64 = 0
class Item:
    def __del__(self):
        global destroyed
        destroyed = destroyed + 1
    @interface
    def read(self) -> int64:
        return 42
def inner() -> int64:
    if vref[Item](Item()) != None:
        return 1
    return 9
def main() -> int64:
    result = inner()
    if result == 1 and destroyed == 1:
        return 42
    return 9
""",
    "unrelated_comparisons": """\
class Box:
    def __init__(self, value: int64):
        self.value = value
    def __eq__(self, other: Box) -> bool:
        return self.value == other.value
def main() -> int64:
    a = Box(1)
    b = Box(1)
    pointer: ref[int64] = None
    if a == b and pointer == None and None == pointer and "x" == "x" and 3 != 4:
        return 42
    return 9
""",
}
_NULL_REFERENCE = """\
class Item:
    @interface
    def read(self) -> int64:
        return 42
def main() -> int64:
    source: ref[Item] = None
    value: vref[Item] = vref[Item](source)
    if value == None and None == value:
        return 42
    return 9
"""


class VrefNoneComparisonTests(unittest.TestCase):
    """A null vref is determined by the object address, and comparison must not skip operand side effects."""

    def test_comparisons_across_lowering_modes(self) -> None:
        with tempfile.TemporaryDirectory() as directory_name:
            directory = Path(directory_name)
            for name, source in _CASES.items():
                path = directory / f"{name}.cy"
                _ = path.write_text(source, encoding="utf-8")
                for gate in ("off", "audit", "enforce", "apply"):
                    for level in (0, 2):
                        with self.subTest(name=name, gate=gate, level=level):
                            ir = compile_file(
                                str(path),
                                search_paths=[directory_name, str(_ROOT)],
                                compiled={},
                                opt_level=level,
                                typeflow_return_gate=gate,
                            )
                            result = run_linked_main_result_isolated(
                                ir,
                                module_name=f"vref_none_{name}_{gate}_{level}",
                                opt_level=level,
                            )
                            self.assertEqual(result.returncode, 42, result.stderr)
                if not check_in_process_linker_capabilities().available:
                    continue
                for level in (0, 2):
                    with self.subTest(name=name, backend="native", level=level):
                        self._assert_native_result(path, directory, level)

    def test_null_reference_preserves_null_view(self) -> None:
        with tempfile.TemporaryDirectory() as directory_name:
            directory = Path(directory_name)
            path = directory / "null_ref.cy"
            _ = path.write_text(_NULL_REFERENCE, encoding="utf-8")
            for level in (0, 2):
                with self.subTest(level=level):
                    ir = compile_file(
                        str(path),
                        search_paths=[directory_name, str(_ROOT)],
                        compiled={},
                        opt_level=level,
                        typeflow_return_gate="off",
                    )
                    result = run_linked_main_result_isolated(
                        ir, module_name=f"vref_null_reference_{level}", opt_level=level
                    )
                    self.assertEqual(result.returncode, 42, result.stderr)
                if check_in_process_linker_capabilities().available:
                    self._assert_native_result(path, directory, level)

    def _assert_native_result(self, source: Path, directory: Path, level: int) -> None:
        executable = directory / f"{source.stem}_{level}"
        build = subprocess.run(
            [
                sys.executable,
                "-m",
                "cyc.main",
                "build",
                f"-O{level}",
                "--typeflow-return-gate",
                "off",
                str(source),
                "-o",
                str(executable),
            ],
            cwd=_ROOT,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(build.returncode, 0, build.stderr)
        result = subprocess.run(
            [str(executable)], capture_output=True, text=True, check=False
        )
        self.assertEqual(result.returncode, 42, result.stderr)
