"""Unit tests verifying function-local variables do not rebind to outer globals without ``global``."""

from __future__ import annotations

import os
import tempfile
import textwrap
import unittest
from pathlib import Path

from cyc.compiler import compile_file
from tests.integration.lljit_execution_helpers import run_linked_main_result

_REPO_ROOT = str(Path(__file__).resolve().parents[2])


def _run_source(source: str) -> int:
    """Compile and execute ``source`` via LLJIT, returning ``main``'s exit code."""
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
        return run_linked_main_result(ir, module_name="test_local_global_isolation").returncode


class FunctionLocalGlobalIsolationTests(unittest.TestCase):
    """Ensure function-scoped variable declarations stay isolated from module globals."""

    def test_user_module_globals_named_a_and_b_do_not_collide_with_merged_stdlib_locals(
        self,
    ) -> None:
        source = """
            class Box:
                value: int64

                def __init__(self, value: int64):
                    self.value = value

                def __assign__(self, other: cref[Box]):
                    self.value = other().value + 10

            a: Box = Box(1)
            b: Box = a

            def main() -> int64:
                s1 = "alpha"
                s2 = "alpha"
                if s1 != s2:
                    return 90
                return b.value
        """
        self.assertEqual(_run_source(source), 11)

    def test_local_declaration_shadows_module_global_without_mutating_it(self) -> None:
        source = """
            shared: int64 = 35

            def shadow_local() -> int64:
                shared = 7
                shared = shared + 1
                return shared

            def mutate_global() -> None:
                global shared
                shared = shared + 2

            def main() -> int64:
                local_val = shadow_local()
                if shared != 35:
                    return 81
                mutate_global()
                return local_val + shared
        """
        self.assertEqual(_run_source(source), 45)


if __name__ == "__main__":
    _ = unittest.main()
