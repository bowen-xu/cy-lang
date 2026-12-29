"""Integration tests for clean callable ABI propagation across stdlib iterators."""

from __future__ import annotations

import tempfile
import textwrap
import unittest
from pathlib import Path

from cyc.compiler import compile_file
from tests.integration.lljit_execution_helpers import run_linked_main_value

_REPO_ROOT = str(Path(__file__).resolve().parents[2])


def _compile_and_run(source: str, *, opt_level: int = 0) -> tuple[str, int]:
    with tempfile.TemporaryDirectory() as tmpdir:
        source_path = Path(tmpdir) / "case.cy"
        _ = source_path.write_text(textwrap.dedent(source).lstrip(), encoding="utf-8")
        ir_text = compile_file(
            str(source_path),
            search_paths=[tmpdir, _REPO_ROOT],
            compiled={},
            opt_level=opt_level,
        )
        result = run_linked_main_value(
            ir_text,
            module_name="stdlib_iterator_clean_callable",
            opt_level=opt_level,
        )
        return ir_text, result


class StdlibIteratorCleanCallableIntegrationTests(unittest.TestCase):
    """Verify stdlib list and dict-view iterators propagate clean callable ABI."""

    def test_list_and_saved_iter_loops_invoke_clean_callables_under_zero_cost_eh(
        self,
    ) -> None:
        source = """
            def inc(x: int64) -> int64:
                return x + 1

            def fail(x: int64) -> int64:
                raise ValueError
                return x

            def run() -> int64:
                fns: list[callable[[int64], int64]] = [inc, fail]
                saved = iter(fns)
                total: int64 = 0
                try:
                    for fn in saved:
                        total = total + fn(10)
                except ValueError:
                    total = total + 31
                return total

            def main() -> int64:
                return run()
        """
        for opt_level in (0, 2):
            with self.subTest(opt_level=opt_level):
                ir_text, result = _compile_and_run(source, opt_level=opt_level)
                self.assertNotIn("__cy_legacy_exc_state", ir_text)
                self.assertEqual(result, 42)

    def test_dict_values_and_items_saved_iterators_preserve_clean_callable_abi(
        self,
    ) -> None:
        source = """
            def add_two(x: int64) -> int64:
                return x + 2

            def fail(x: int64) -> int64:
                raise RuntimeError
                return x

            def run_values() -> int64:
                ok_handlers: dict[int64, callable[[int64], int64]] = {
                    1: add_two,
                    2: add_two,
                }
                val_iter = iter(ok_handlers.values())
                acc: int64 = 0
                for idx, fn in enumerate(val_iter):
                    acc = acc + idx + fn(8)
                fail_handlers: dict[int64, callable[[int64], int64]] = {3: fail}
                fail_iter = iter(fail_handlers.values())
                try:
                    for fn in fail_iter:
                        acc = acc + fn(1)
                except RuntimeError:
                    acc = acc + 5
                return acc

            def run_items() -> int64:
                ok_handlers: dict[int64, callable[[int64], int64]] = {
                    3: add_two,
                    4: add_two,
                }
                item_iter = iter(ok_handlers.items())
                acc: int64 = 0
                for key, fn in item_iter:
                    acc = acc + key + fn(5)
                fail_handlers: dict[int64, callable[[int64], int64]] = {5: fail}
                fail_iter = iter(fail_handlers.items())
                try:
                    for key, fn in fail_iter:
                        acc = acc + key + fn(1)
                except RuntimeError:
                    acc = acc + 7
                return acc

            def main() -> int64:
                return run_values() + run_items()
        """
        for opt_level in (0, 2):
            with self.subTest(opt_level=opt_level):
                ir_text, result = _compile_and_run(source, opt_level=opt_level)
                self.assertNotIn("__cy_legacy_exc_state", ir_text)
                self.assertEqual(result, 54)


if __name__ == "__main__":
    _ = unittest.main()
