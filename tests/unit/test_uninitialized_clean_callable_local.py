"""Unit tests for uninitialized local callable slots using clean callable ABI."""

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
    """Compile and execute ``source`` with cleanup verification enabled."""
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
            result = run_linked_main_result(ir, module_name="test_uninit_clean_callable")
            return ir, result.returncode
    finally:
        if previous_verify is None:
            _ = os.environ.pop("CY_CLEANUP_INDEX_VERIFY", None)
        else:
            os.environ["CY_CLEANUP_INDEX_VERIFY"] = previous_verify


class UninitializedCleanCallableLocalTests(unittest.TestCase):
    """Verify uninitialized callable locals use clean ABI when assigned clean callables."""

    def test_uninitialized_callable_local_assigned_clean_closure_factory_and_throws(
        self,
    ) -> None:
        source = """
            def make_fail() -> callable[[int64], int64]:
                base = 1
                def fail_if(x: int64) -> int64:
                    if x >= 0:
                        raise ValueError("fail")
                    return base
                return fail_if

            def apply(flag: bool) -> int64:
                try:
                    f: callable[[int64], int64]
                    f = make_fail()
                    if flag:
                        return f(1)
                    return f(-1)
                except BaseException:
                    return 42
                return 0

            def main() -> int64:
                if apply(True) != 42:
                    return 91
                if apply(False) != 1:
                    return 92
                return 0
        """
        ir, returncode = _compile_and_run(source)
        self.assertEqual(returncode, 0)
        apply_ir = extract_ir_function(ir, "apply")
        self.assertIn("invoke_callable_code", apply_ir)
        self.assertNotIn("legacy_callable_exc_state", apply_ir)

    def test_uninitialized_callable_local_assigned_direct_function_and_branch_closure(
        self,
    ) -> None:
        source = """
            def add_one(x: int64) -> int64:
                return x + 1

            def run(use_closure: bool) -> int64:
                offset = 10
                def add_offset(x: int64) -> int64:
                    return x + offset
                fn: callable[[int64], int64]
                if use_closure:
                    fn = add_offset
                else:
                    fn = add_one
                return fn(32)

            def main() -> int64:
                if run(True) != 42:
                    return 91
                if run(False) != 33:
                    return 92
                return 0
        """
        ir, returncode = _compile_and_run(source)
        self.assertEqual(returncode, 0)
        run_ir = extract_ir_function(ir, "run")
        self.assertNotIn("legacy_callable_exc_state", run_ir)


if __name__ == "__main__":
    _ = unittest.main()
