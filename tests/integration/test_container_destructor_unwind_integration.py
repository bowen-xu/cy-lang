"""Verify that when a container element destructor raises, it is reported with Python unraisable semantics and enclosing local objects are still cleaned up."""

from __future__ import annotations

import subprocess
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path

from cyc.build_backend import check_in_process_linker_capabilities
from tests.integration.lljit_execution_helpers import run_linked_main_result_isolated
from tests.integration.ref_model_helpers import compile_source


class ContainerDestructorUnwindIntegrationTests(unittest.TestCase):
    """When an element destructor raises during container cleanup, report it as unraisable to stderr and continue cleaning up outer local values."""

    def test_throwing_element_destructor_cleans_remaining_locals(self) -> None:
        source = """
            children: int64 = 0
            guards: int64 = 0
            raised: bool = False
            class Guard:
                def __init__(self):
                    pass
                def __del__(self):
                    global guards
                    guards = guards + 1
            class Child:
                def __init__(self):
                    pass
                def __del__(self):
                    global children
                    children = children + 1
            class Parent:
                child: Child
                def __init__(self):
                    self.child = Child()
                def __del__(self):
                    global raised
                    if not raised:
                        raised = True
                        raise ValueError("parent")
            def exercise():
                guard = Guard()
                value = Parent()
                values: list[Parent] = [value]
            def main() -> int64:
                try:
                    exercise()
                except ValueError:
                    return 99
                return children * 10 + guards
            """
        expected_stderr = (
            "Exception ignored in: Parent.__del__\nValueError: parent\n"
        )
        _, ir = compile_source(source)
        result = run_linked_main_result_isolated(
            ir, module_name="container_outer_unwind"
        )
        self.assertEqual(result.stderr, expected_stderr)
        self.assertEqual(result.returncode, 21)
        if not check_in_process_linker_capabilities().available:
            return
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            path = directory / "main.cy"
            path.write_text(textwrap.dedent(source).lstrip(), encoding="utf-8")
            executable = directory / "program"
            build = subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "cyc.main",
                    "build",
                    str(path),
                    "-o",
                    str(executable),
                ],
                cwd=Path(__file__).resolve().parents[2],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(build.returncode, 0, build.stderr)
            native = subprocess.run(
                [str(executable)], capture_output=True, text=True, check=False
            )
            self.assertEqual(native.stderr, expected_stderr)
            self.assertEqual(native.returncode, 21, native.stderr)
