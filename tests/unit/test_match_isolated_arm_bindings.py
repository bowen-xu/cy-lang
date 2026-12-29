"""Unit tests for isolated pattern bindings in non-fallthrough match arms."""

from __future__ import annotations

import os
import tempfile
import textwrap
import unittest
from pathlib import Path

from cyc.compiler import CompileError, compile_file
from cyc.hir.modules import ModuleLoadError
from tests.integration.lljit_execution_helpers import run_linked_main_result

_REPO_ROOT = str(Path(__file__).resolve().parents[2])


def _compile_and_run(source: str) -> int:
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
            return run_linked_main_result(ir, module_name="test_match_isolated").returncode
    finally:
        if previous_verify is None:
            _ = os.environ.pop("CY_CLEANUP_INDEX_VERIFY", None)
        else:
            os.environ["CY_CLEANUP_INDEX_VERIFY"] = previous_verify


class MatchIsolatedArmBindingTests(unittest.TestCase):
    """Verify non-fallthrough match arms isolate same-named bindings while fallthrough arms check types."""

    def test_non_fallthrough_arms_reuse_binding_name_across_incompatible_types(
        self,
    ) -> None:
        source = """
            def inc(x: int64) -> int64:
                return x + 1

            def dec(x: int64) -> int64:
                return x - 1

            def eval_callables(
                v: variant[tuple[callable[[int64], int64]], list[callable[[int64], int64]]]
            ) -> int64:
                match v:
                    case tuple[callable[[int64], int64]] as funcs:
                        return funcs[0](10)
                    case list[callable[[int64], int64]] as funcs:
                        funcs = [dec]
                        return funcs[0](20)
                return 0

            def eval_raise_and_loop(v: variant[int64, str]) -> int64:
                total = 0
                for step in range(0, 2):
                    match v:
                        case int64 as item:
                            total = total + item
                            continue
                        case str as item:
                            total = total + len(item)
                            break
                try:
                    match v:
                        case int64 as item:
                            raise ValueError("int")
                        case str as item:
                            raise ValueError("str")
                except ValueError:
                    total = total + 5
                return total

            def main() -> int64:
                c1: variant[tuple[callable[[int64], int64]], list[callable[[int64], int64]]] = (inc,)
                c2: variant[tuple[callable[[int64], int64]], list[callable[[int64], int64]]] = [inc]
                r1 = eval_callables(c1)
                r2 = eval_callables(c2)
                s1: variant[int64, str] = 4
                s2: variant[int64, str] = "abc"
                r3 = eval_raise_and_loop(s1)
                r4 = eval_raise_and_loop(s2)
                # r1 = 11, r2 = 19, r3 = 4 + 4 + 5 = 13, r4 = 3 + 5 = 8 -> sum = 51
                if r1 + r2 + r3 + r4 != 51:
                    return 91
                return 0
        """
        self.assertEqual(_compile_and_run(source), 0)

    def test_predeclared_outer_variant_binding_still_targets_outer_variable(self) -> None:
        source = """
            def capture_into_outer(value: variant[int64, str]) -> int64:
                out: int64 | str = 0
                try:
                    match value:
                        case int64 as out:
                            raise ValueError("captured")
                        case str as out:
                            raise ValueError("captured")
                except ValueError:
                    match out:
                        case int64 as n:
                            return n
                        case str as s:
                            return len(s)
                return 0

            def main() -> int64:
                v1: variant[int64, str] = 37
                v2: variant[int64, str] = "hello"
                if capture_into_outer(v1) + capture_into_outer(v2) != 42:
                    return 91
                return 0
        """
        self.assertEqual(_compile_and_run(source), 0)

    def test_fallthrough_arms_still_reject_incompatible_reused_binding_names(self) -> None:
        source = """
            def main() -> int64:
                value: int64 | str = 1
                match value:
                    case int64 as n:
                        pass
                    case str as n:
                        pass
                return 0
        """
        with self.assertRaises((CompileError, ModuleLoadError)):
            _ = _compile_and_run(source)


if __name__ == "__main__":
    _ = unittest.main()
