"""Verify the unified dynamic cleanup stack across branches, loops, short-circuiting, try/finally, and Python-style unraisable destructors."""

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

__all__: list[str] = ["DynamicCleanupStackIntegrationTests"]

ROOT = Path(__file__).resolve().parents[2]


def _run_jit_and_native(
    test_case: unittest.TestCase,
    source: str,
    module_name: str,
    expected: int,
    *,
    expected_stderr: str = "",
) -> None:
    """Verify return values and stderr under LLJIT and native O0/O2."""

    _, ir = compile_source(source)
    jit_result = run_linked_main_result_isolated(ir, module_name=module_name)
    test_case.assertEqual(jit_result.stderr, expected_stderr)
    test_case.assertEqual(jit_result.returncode, expected)
    if not check_in_process_linker_capabilities().available:
        return
    with tempfile.TemporaryDirectory() as tmp:
        directory = Path(tmp)
        source_path = directory / f"{module_name}.cy"
        _ = source_path.write_text(textwrap.dedent(source).lstrip(), encoding="utf-8")
        for opt_flag in ("-O0", "-O2"):
            executable = directory / f"{module_name}_{opt_flag.lstrip('-')}"
            build = subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "cyc.main",
                    "build",
                    str(source_path),
                    opt_flag,
                    "-o",
                    str(executable),
                ],
                cwd=ROOT,
                capture_output=True,
                text=True,
                check=False,
            )
            test_case.assertEqual(build.returncode, 0, build.stderr)
            run = subprocess.run(
                [str(executable)],
                capture_output=True,
                text=True,
                check=False,
            )
            test_case.assertEqual(run.stderr, expected_stderr)
            test_case.assertEqual(run.returncode, expected % 256, run.stderr)


class DynamicCleanupStackIntegrationTests(unittest.TestCase):
    """Cover edge paths, fault-tolerant growth, and active-exception termination contracts of the dynamic cleanup stack."""

    def test_branch_copy_init_and_unexecuted_branch_cleanup(self) -> None:
        """Both first-time copy-initialization in a later branch and unexecuted branches must preserve exact destructor order and counts."""

        source = """
            order: int64 = 0

            class Box:
                ident: int64
                values: list[int64]

                def __init__(self, ident: int64):
                    self.ident = ident
                    self.values = [ident]

                def __del__(self):
                    global order
                    order = order * 10 + self.ident

            def run_copy_branch(flag: bool) -> int64:
                seed = Box(1)
                if flag:
                    picked = Box(2)
                else:
                    picked = seed
                    picked.ident = 3
                return picked.values[0]

            def run_optional_branch(flag: bool) -> int64:
                if flag:
                    only_true = Box(4)
                return order

            def main() -> int64:
                global order
                ignored1 = run_copy_branch(False)
                first_order = order
                order = 0
                ignored2 = run_optional_branch(False)
                skipped_order = order
                ignored3 = run_optional_branch(True)
                executed_order = order
                if first_order == 31 and skipped_order == 0 and executed_order == 4:
                    return 42
                return 0
        """
        _run_jit_and_native(self, source, "dynamic_branch_copy_and_skip", 42)

    def test_try_local_survives_into_except_and_destroys_on_return_in_dynamic_function(
        self,
    ) -> None:
        """With the dynamic cleanup stack enabled, try-local user variables remain alive into except and are destroyed in reverse order on function exit."""

        source = """
            order: int64 = 0

            class Guard:
                ident: int64

                def __init__(self, ident: int64):
                    self.ident = ident

                def __del__(self):
                    global order
                    order = order * 10 + self.ident

            def evaluate(flag: bool) -> int64:
                if flag:
                    outer = Guard(1)
                else:
                    outer = Guard(9)
                try:
                    inner = Guard(2)
                    raise ValueError("boom")
                except ValueError:
                    return order
                return 0

            def main() -> int64:
                during_except = evaluate(True)
                if during_except == 0 and order == 21:
                    return 42
                return 0
        """
        _run_jit_and_native(self, source, "dynamic_try_local_timing", 42)

    def test_finally_override_raise_drains_dynamic_owners(self) -> None:
        """When finally overrides a return and raises an exception, it must not take the cold-throw fast path and skip dynamic owner cleanup."""

        source = """
            destroyed: int64 = 0

            class Base:
                @interface
                def ping(self) -> bool: ...

            class Token(Base):
                def __init__(self):
                    pass

                def __del__(self):
                    global destroyed
                    destroyed = destroyed + 1

                def ping(self) -> bool:
                    return True

            def check(item: vref[Base]) -> bool:
                return item.ping()

            def evaluate(flag: bool) -> int64:
                try:
                    if flag and check(vref[Base](Token())):
                        return 1
                    return 2
                finally:
                    raise ValueError("override")

            def main() -> int64:
                try:
                    ignored = evaluate(True)
                except ValueError:
                    return destroyed
                return 0
        """
        _run_jit_and_native(self, source, "dynamic_finally_override_drain", 1)

    def test_heap_growth_beyond_inline_capacity_drains_in_reverse_order(self) -> None:
        """Dynamic temporaries exceeding the 8-item inline capacity still drain in reverse order without leaks after growth and destructor exceptions."""

        source = """
            constructed: int64 = 0
            destroyed: int64 = 0
            last_seen: int64 = 100
            monotonic: bool = True

            class Base:
                @interface
                def ident(self) -> int64: ...

            class Item(Base):
                number: int64

                def __init__(self):
                    global constructed
                    constructed = constructed + 1
                    self.number = constructed

                def __del__(self):
                    global destroyed, last_seen, monotonic
                    destroyed = destroyed + 1
                    if self.number >= last_seen:
                        monotonic = False
                    last_seen = self.number
                    if self.number == 15:
                        raise ValueError("mid-drain")

                def ident(self) -> int64:
                    return self.number

            def keep_going(item: vref[Base]) -> bool:
                return item.ident() < 20

            def run():
                while keep_going(vref[Base](Item())):
                    pass

            def main() -> int64:
                try:
                    run()
                except ValueError:
                    return 99
                if constructed == 20 and destroyed == 20 and last_seen == 1 and monotonic:
                    return 42
                return 1
        """
        _run_jit_and_native(
            self,
            source,
            "dynamic_stack_growth_20",
            42,
            expected_stderr=(
                "Exception ignored in: Item.__del__\nValueError: mid-drain\n"
            ),
        )

    def test_multiple_destructor_throws_during_dynamic_drain_report_unraisable(
        self,
    ) -> None:
        """Multiple throwing destructors in a dynamic cleanup stack each report unraisable to stderr while completing all cleanups."""

        source = """
            constructed: int64 = 0
            destroyed: int64 = 0

            class Base:
                @interface
                def ident(self) -> int64: ...

            class DoubleThrow(Base):
                number: int64

                def __init__(self):
                    global constructed
                    constructed = constructed + 1
                    self.number = constructed

                def __del__(self):
                    global destroyed
                    destroyed = destroyed + 1
                    if self.number == 2:
                        raise ValueError("first")
                    if self.number == 1:
                        raise RuntimeError("second")

                def ident(self) -> int64:
                    return self.number

            def keep(item: vref[Base]) -> bool:
                return item.ident() < 2

            def run():
                while keep(vref[Base](DoubleThrow())):
                    pass

            def main() -> int64:
                try:
                    run()
                except BaseException:
                    return 99
                if constructed == 2 and destroyed == 2:
                    return 42
                return destroyed
        """
        _run_jit_and_native(
            self,
            source,
            "dynamic_drain_double_throw_unraisable",
            42,
            expected_stderr=(
                "Exception ignored in: DoubleThrow.__del__\nValueError: first\n"
                "Exception ignored in: DoubleThrow.__del__\nRuntimeError: second\n"
            ),
        )
