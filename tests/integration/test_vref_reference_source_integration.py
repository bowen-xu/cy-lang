"""Verify constructing a vref from a reference source borrows the real object address."""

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
_SOURCE = """\
destroyed: int64 = 0
class Item:
    def __init__(self):
        self.value = 42
    def __del__(self):
        global destroyed
        destroyed = destroyed + 1
    @interface
    def read(self) -> int64:
        return self.value
SOURCE
def main() -> int64:
    item: ref[Item] = new Item()
    values = make(item)
    actual: ref[Item] = ref[Item].unsafe_cast(values[0])
    if actual != item or destroyed != 0:
        return 8
    value = values[0].read()
    del item
    if destroyed == 1:
        return value
    return 9
"""
_CASES = {
    "parameter": """\
def make(item: ref[Item]) -> list[vref[Item]]:
    return [vref[Item](item)]
""",
    "function": """\
def identity(item: ref[Item]) -> ref[Item]:
    return item
def make(item: ref[Item]) -> list[vref[Item]]:
    return [vref[Item](identity(item))]
""",
    "field": """\
class Holder:
    def __init__(self, item: ref[Item]):
        self.item = item
def make(item: ref[Item]) -> list[vref[Item]]:
    holder = Holder(item)
    return [vref[Item](holder.item)]
""",
    "subscript": """\
def make(item: ref[Item]) -> list[vref[Item]]:
    items: list[ref[Item]] = [item]
    return [vref[Item](items[0])]
""",
}
_NULL_SOURCE = """\
class Item:
    def __init__(self):
        self.value = 42
    @interface
    def read(self) -> int64:
        return self.value
def main() -> int64:
    item: ref[Item] = None
    view: vref[Item] = vref[Item](item)
    return view.read()
"""
_REBIND_SOURCE = """\
class Item:
    def __init__(self, value: int64):
        self.value = value
    @interface
    def read(self) -> int64:
        return self.value
ItemRef = ref[Item]
def make(value: ItemRef) -> vref[Item]:
    return vref[Item](value)
def main() -> int64:
    a = Item(10)
    b = Item(20)
    current: ItemRef = ref(a)
    view = make(current)
    current = ref(b)
    a.value = 42
    return view.read()
"""


class VrefReferenceSourceTests(unittest.TestCase):
    """The reference variable slot and the address of the object it points to must remain distinct."""

    def test_sources_preserve_referent_address_and_lifetime(self) -> None:
        with tempfile.TemporaryDirectory() as directory_name:
            directory = Path(directory_name)
            for name, definition in _CASES.items():
                source = directory / f"{name}.cy"
                _ = source.write_text(
                    _SOURCE.replace("SOURCE", definition), encoding="utf-8"
                )
                for gate in ("off", "audit", "enforce", "apply"):
                    for level in (0, 2):
                        with self.subTest(
                            source=name, gate=gate, backend="lljit", level=level
                        ):
                            ir = compile_file(
                                str(source),
                                search_paths=[directory_name, str(_ROOT)],
                                compiled={},
                                opt_level=level,
                                typeflow_return_gate=gate,
                            )
                            result = run_linked_main_result_isolated(
                                ir,
                                module_name=f"vref_ref_{name}_{gate}_{level}",
                                opt_level=level,
                            )
                            self.assertEqual(result.returncode, 42, result.stderr)
                        if not check_in_process_linker_capabilities().available:
                            continue
                        with self.subTest(
                            source=name, gate=gate, backend="native", level=level
                        ):
                            executable = directory / f"{name}_{gate}_{level}"
                            build = subprocess.run(
                                [
                                    sys.executable,
                                    "-m",
                                    "cyc.main",
                                    "build",
                                    f"-O{level}",
                                    "--typeflow-return-gate",
                                    gate,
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
                                [str(executable)],
                                capture_output=True,
                                text=True,
                                check=False,
                            )
                            self.assertEqual(result.returncode, 42, result.stderr)

    def test_null_reference_remains_null_when_converted(self) -> None:
        with tempfile.TemporaryDirectory() as directory_name:
            source = Path(directory_name) / "null.cy"
            _ = source.write_text(_NULL_SOURCE, encoding="utf-8")
            for level in (0, 2):
                with self.subTest(level=level):
                    ir = compile_file(
                        str(source),
                        search_paths=[directory_name, str(_ROOT)],
                        compiled={},
                        opt_level=level,
                        typeflow_return_gate="off",
                    )
                    result = run_linked_main_result_isolated(
                        ir, module_name=f"vref_null_{level}", opt_level=level
                    )
                    self.assertLess(result.returncode, 0, result.stderr)

    def test_vref_keeps_referent_after_reference_rebinding(self) -> None:
        with tempfile.TemporaryDirectory() as directory_name:
            source = Path(directory_name) / "rebind.cy"
            _ = source.write_text(_REBIND_SOURCE, encoding="utf-8")
            for level in (0, 2):
                with self.subTest(level=level):
                    ir = compile_file(
                        str(source),
                        search_paths=[directory_name, str(_ROOT)],
                        compiled={},
                        opt_level=level,
                    )
                    result = run_linked_main_result_isolated(
                        ir, module_name=f"vref_rebind_{level}", opt_level=level
                    )
                    self.assertEqual(result.returncode, 42, result.stderr)
