"""Verify that when a container element destructor raises, cleanup continues with Python unraisable semantics and the newly assigned target is preserved."""

from __future__ import annotations

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Protocol, cast

from cyc.lljit_loader import load_lljit
from tests.integration.lljit_execution_helpers import run_linked_main_result_isolated
from tests.integration.ref_model_helpers import compile_source


class _IrVerifier(Protocol):
    def verify_ir(self, ir: str, *, module_name: str) -> None: ...


class ContainerCleanupUnwindProbe(unittest.TestCase):
    def test_list_and_dict_cleanup_continue_after_throw(self) -> None:
        expected_stderr = (
            "Exception ignored in: Item.__del__\nValueError: failure\n"
        )
        for kind, declaration in {
            "list": "values: list[Item] = [a, b]",
            "dict": "values: dict[int64, Item] = {1: a, 2: b}",
            "nested": "values: list[list[Item]] = [[a, b]]",
        }.items():
            with self.subTest(kind=kind):
                _, ir = compile_source(f"""
                    count: int64 = 0
                    armed: bool = False
                    class Item:
                        def __init__(self):
                            pass
                        def __del__(self):
                            global count
                            global armed
                            count = count + 1
                            if armed:
                                armed = False
                                raise ValueError("failure")
                    def exercise():
                        global armed
                        a = Item()
                        b = Item()
                        {declaration}
                        armed = True
                    def main() -> int64:
                        try:
                            exercise()
                        except ValueError:
                            return 99
                        return count
                """)
                result = run_linked_main_result_isolated(
                    ir, module_name=f"cleanup_unwind_{kind}"
                )
                self.assertEqual(result.stderr, expected_stderr)
                self.assertEqual(result.returncode, 4)

    def test_failed_reassignment_does_not_destroy_previous_container_twice(
        self,
    ) -> None:
        _, ir = compile_source("""
            count: int64 = 0
            armed: bool = False
            class Item:
                def __init__(self):
                    pass
                def __del__(self):
                    global count
                    global armed
                    count = count + 1
                    if armed:
                        armed = False
                        raise ValueError("failure")
            def exercise():
                global armed
                global count
                a = Item()
                values: list[Item] = [a]
                replacement: list[Item] = []
                try:
                    armed = True
                    values = replacement
                except ValueError:
                    count = 99
                if len(values) != 0:
                    count = 98
            def main() -> int64:
                exercise()
                return count
        """)
        result = run_linked_main_result_isolated(
            ir, module_name="cleanup_unwind_assignment"
        )
        self.assertEqual(
            result.stderr,
            "Exception ignored in: Item.__del__\nValueError: failure\n",
        )
        self.assertEqual(result.returncode, 2)

    def test_failed_reassignment_releases_retained_replacement(self) -> None:
        _, ir = compile_source(
            """
            count: int64 = 0
            armed: bool = False
            class Item:
                def __init__(self):
                    pass
                def __del__(self):
                    global count
                    global armed
                    count = count + 1
                    if armed:
                        armed = False
                        raise ValueError("failure")
            def exercise():
                global armed
                global count
                a = Item()
                b = Item()
                values: list[Item] = [a]
                replacement: list[Item] = [b]
                try:
                    armed = True
                    values = replacement
                except ValueError:
                    count = 99
            def main() -> int64:
                exercise()
                return count
            """
        )
        result = run_linked_main_result_isolated(
            ir, module_name="cleanup_unwind_staging"
        )
        self.assertEqual(
            result.stderr,
            "Exception ignored in: Item.__del__\nValueError: failure\n",
        )
        self.assertEqual(result.returncode, 5)

    def test_external_element_destructor_unwinds_remaining_owners(self) -> None:
        dependency = """
count: int64 = 0
armed: bool = False
class Item:
    def __init__(self):
        pass
    def __del__(self):
        global count
        global armed
        count = count + 1
        if armed:
            armed = False
            raise ValueError("failure")
def arm():
    global armed
    armed = True
def destroyed() -> int64:
    return count
"""
        source = """
from dep import Item, arm, destroyed

def exercise():
    a = Item()
    b = Item()
    values: list[Item] = [a, b]
    arm()

def main() -> int64:
    try:
        exercise()
    except ValueError:
        return 99
    return destroyed()
"""
        with tempfile.TemporaryDirectory(prefix="cy-external-cleanup-") as directory:
            root = Path(directory)
            _ = (root / "dep.cy").write_text(dependency, encoding="utf-8")
            source_path = root / "main.cy"
            _ = source_path.write_text(source, encoding="utf-8")
            executable = root / "program"
            build = subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "cyc.main",
                    "build",
                    "--dependency-source-imports",
                    str(source_path),
                    "-o",
                    str(executable),
                ],
                cwd=Path(__file__).resolve().parents[2],
                capture_output=True,
                text=True,
                timeout=30,
                check=False,
            )
            self.assertEqual(build.returncode, 0, build.stderr)
            result = subprocess.run(
                [str(executable)],
                capture_output=True,
                text=True,
                timeout=10,
                check=False,
            )
            self.assertEqual(
                result.stderr,
                "Exception ignored in: Item.__del__\nValueError: failure\n",
            )
            self.assertEqual(result.returncode, 4)

    def test_unraisable_overwrite_exception_keeps_replacement_accessible(self) -> None:
        cases = {
            "list": (
                "values: list[Item] = [a]",
                "replacement: list[Item] = [b]",
                "values = replacement",
                "values[0].n",
            ),
            "dict": (
                "values: dict[int64, Item] = {1: a}",
                "replacement: dict[int64, Item] = {1: b}",
                "values = replacement",
                "values[1].n",
            ),
            "nested": (
                "values: list[list[Item]] = [[a]]",
                "replacement: list[Item] = [b]",
                "values[0] = replacement",
                "values[0][0].n",
            ),
            "redeclare": (
                "values: list[Item] = [a]",
                "replacement: list[Item] = [b]",
                "values: list[Item] = replacement",
                "values[0].n",
            ),
        }
        expected_stderr = (
            "Exception ignored in: Item.__del__\nValueError: failure\n"
        )
        for name, (initial, replacement, assignment, read) in cases.items():
            with self.subTest(name=name):
                _, ir = compile_source(
                    f"""
                    armed: bool = False
                    class Item:
                        n: int64
                        def __init__(self, n: int64):
                            self.n = n
                        def __del__(self):
                            global armed
                            if armed:
                                armed = False
                                raise ValueError("failure")
                    def main() -> int64:
                        global armed
                        a = Item(1)
                        b = Item(42)
                        {initial}
                        {replacement}
                        try:
                            armed = True
                            {assignment}
                        except ValueError:
                            return 99
                        return {read}
                    """
                )
                result = run_linked_main_result_isolated(
                    ir, module_name=f"cleanup_replace_{name}"
                )
                self.assertEqual(result.stderr, expected_stderr)
                self.assertEqual(result.returncode, 42)

    def test_module_init_rollback_emits_valid_landing_control_flow(self) -> None:
        _, ir = compile_source(
            """
            class Box:
                def __init__(self):
                    pass
                def __del__(self):
                    raise RuntimeError("rollback")
            class Fails:
                def __init__(self):
                    raise RuntimeError("initialization")
            items: list[Box] = [Box()]
            second: Fails = Fails()
            def main() -> int64:
                return 0
            """
        )
        verifier = cast(_IrVerifier, cast(object, load_lljit()))
        verifier.verify_ir(ir, module_name="module_container_rollback")
