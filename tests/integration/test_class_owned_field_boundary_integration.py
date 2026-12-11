"""Verify that a shared container is not prematurely destroyed before class field copying completes."""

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


class ClassOwnedFieldBoundaryTests(unittest.TestCase):
    """Keep existing runnable programs; full field copy semantics still require a separate implementation."""

    def test_variant_callable_container_remains_valid_across_copies(self) -> None:
        source = """
            def inc(x: int64) -> int64:
                return x + 1
            class A:
                funcs: list[callable[[int64], int64]]
                def __init__(self):
                    self.funcs = [inc]
                def get(self) -> ref[list[callable[[int64], int64]]]:
                    return ref(self.funcs)
            class B:
                funcs: list[callable[[int64], int64]]
                def __init__(self):
                    self.funcs = [inc]
                def get(self) -> ref[list[callable[[int64], int64]]]:
                    return ref(self.funcs)
            def run(value: variant[A, B]) -> int64:
                return value.get()()[0](41)
            def main() -> int64:
                value: variant[A, B] = A()
                return run(value)
        """
        _, ir = compile_source(source)
        result = run_linked_main_result_isolated(ir, module_name="class_owned_boundary")
        self.assertFalse(result.stderr, result.stderr)
        self.assertEqual(result.returncode, 42)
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
            self.assertEqual(native.returncode, 42, native.stderr)
