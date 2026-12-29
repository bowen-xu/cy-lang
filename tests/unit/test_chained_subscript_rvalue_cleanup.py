"""Regression tests for rvalue class receiver staging in subscript lowering."""

from __future__ import annotations

import os
import tempfile
import textwrap
import unittest
from pathlib import Path

from cyc.compiler import compile_file
from tests.integration.lljit_execution_helpers import run_linked_main_result
from tests.llvm_ir_assertions import extract_ir_function

_REPO_ROOT = str(Path(__file__).resolve().parents[2])


def _compile_and_run(source: str) -> tuple[str, int]:
    """Compile Cy source with cleanup verification enabled and execute ``main``."""
    previous_verify = os.environ.get("CY_CLEANUP_INDEX_VERIFY")
    os.environ["CY_CLEANUP_INDEX_VERIFY"] = "1"
    try:
        with tempfile.TemporaryDirectory() as tmpdir:
            source_path = os.path.join(tmpdir, "case.cy")
            with open(source_path, "w", encoding="utf-8") as handle:
                _ = handle.write(textwrap.dedent(source).lstrip())
            ir = compile_file(
                source_path,
                search_paths=[tmpdir, _REPO_ROOT],
                compiled={},
                opt_level=0,
            )
            result = run_linked_main_result(ir, module_name="test_subscript_rvalue")
            return ir, result.returncode
    finally:
        if previous_verify is None:
            _ = os.environ.pop("CY_CLEANUP_INDEX_VERIFY", None)
        else:
            os.environ["CY_CLEANUP_INDEX_VERIFY"] = previous_verify


class ChainedSubscriptRvalueCleanupTests(unittest.TestCase):
    """Verify rvalue containers returned into subscripts destroy elements on exit and unwind."""

    def test_rvalue_list_and_dict_subscript_read_destroys_receiver_on_normal_and_unwind_paths(
        self,
    ) -> None:
        source = """
            live_count: int64 = 0

            class Tracked:
                value: int64
                active: int64

                def __init__(self, value: int64):
                    global live_count
                    self.value = value
                    self.active = 1
                    live_count = live_count + 1

                def __assign__(self, other: cref[Tracked]):
                    global live_count
                    if self.active == 0 and other().active == 1:
                        live_count = live_count + 1
                    elif self.active == 1 and other().active == 0:
                        live_count = live_count - 1
                    self.value = other().value
                    self.active = other().active

                def __del__(self):
                    global live_count
                    if self.active == 1:
                        live_count = live_count - 1
                        self.active = 0

                def read(self) -> int64:
                    return self.value

            def make_list() -> list[Tracked]:
                return [Tracked(10), Tracked(20)]

            def make_dict() -> dict[int64, Tracked]:
                return {0: Tracked(30), 1: Tracked(40)}

            def pick(index: int64) -> int64:
                if index < 0:
                    raise ValueError("negative index")
                return index

            def read_normal() -> int64:
                a = make_list()[pick(1)].read()
                b = make_dict()[pick(0)].read()
                return a + b

            def read_throwing_list() -> int64:
                return make_list()[pick(-1)].read()

            def read_throwing_dict() -> int64:
                return make_dict()[pick(-1)].read()

            def exercise() -> int64:
                total = read_normal()
                try:
                    total = total + read_throwing_list()
                except ValueError:
                    total = total + 1
                try:
                    total = total + read_throwing_dict()
                except ValueError:
                    total = total + 2
                return total

            def main() -> int64:
                score = exercise()
                if score != 53:
                    return 91
                if live_count != 0:
                    return 92
                return 0
        """
        ir, returncode = _compile_and_run(source)
        self.assertEqual(returncode, 0)
        for fn_name in ("read_normal", "read_throwing_list", "read_throwing_dict"):
            fn_ir = extract_ir_function(ir, fn_name)
            self.assertNotIn("by_value_arg", fn_ir)
            self.assertIn("____del__", fn_ir)

    def test_nested_chained_rvalue_container_subscript_cleans_all_temporaries(
        self,
    ) -> None:
        source = """
            live_count: int64 = 0

            class Box:
                payload: int64
                active: int64

                def __init__(self, payload: int64):
                    global live_count
                    self.payload = payload
                    self.active = 1
                    live_count = live_count + 1

                def __assign__(self, other: cref[Box]):
                    global live_count
                    if self.active == 0 and other().active == 1:
                        live_count = live_count + 1
                    elif self.active == 1 and other().active == 0:
                        live_count = live_count - 1
                    self.payload = other().payload
                    self.active = other().active

                def __del__(self):
                    global live_count
                    if self.active == 1:
                        live_count = live_count - 1
                        self.active = 0

            class Holder:
                def get_matrix(self) -> list[list[Box]]:
                    return [[Box(7), Box(8)], [Box(9)]]

                def get_table(self) -> dict[int64, list[Box]]:
                    return {3: [Box(11), Box(12)]}

            def pick(index: int64) -> int64:
                if index < 0:
                    raise RuntimeError("boom")
                return index

            def run_checks() -> int64:
                h = Holder()
                v1 = h.get_matrix()[pick(0)][pick(1)].payload
                v2 = h.get_table()[pick(3)][pick(0)].payload
                caught = 0
                try:
                    v1 = v1 + h.get_matrix()[pick(0)][pick(-1)].payload
                except RuntimeError:
                    caught = caught + 1
                try:
                    v1 = v1 + h.get_matrix()[pick(-1)][pick(1)].payload
                except RuntimeError:
                    caught = caught + 1
                try:
                    v2 = v2 + h.get_table()[pick(-1)][pick(0)].payload
                except RuntimeError:
                    caught = caught + 1
                try:
                    v2 = v2 + h.get_table()[pick(3)][pick(-1)].payload
                except RuntimeError:
                    caught = caught + 1
                if caught != 4:
                    return -1
                return v1 + v2

            def main() -> int64:
                res = run_checks()
                if res != 19:
                    return 81
                if live_count != 0:
                    return 82
                return 0
        """
        ir, returncode = _compile_and_run(source)
        self.assertEqual(returncode, 0)
        fn_ir = extract_ir_function(ir, "run_checks")
        self.assertNotIn("by_value_arg", fn_ir)


if __name__ == "__main__":
    _ = unittest.main()
