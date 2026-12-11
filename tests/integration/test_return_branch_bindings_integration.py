"""Verify local bindings along function exit paths and subsequent paths."""

from __future__ import annotations

import subprocess
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path

from cyc.build_backend import check_in_process_linker_capabilities
from cyc.hir.modules import ModuleLoadError
from tests.integration.lljit_execution_helpers import run_linked_main_result_isolated
from tests.integration.ref_model_helpers import compile_source


class ReturnBranchBindingTests(unittest.TestCase):
    """Enforce unified function scope across early-exit branches and subsequent paths."""

    def _assert_execution(
        self,
        source: str,
        name: str,
        expected: int,
        *,
        native: bool = False,
        expected_stderr: str = "",
    ) -> None:
        _, ir = compile_source(source)
        result = run_linked_main_result_isolated(ir, module_name=name)
        self.assertEqual(result.stderr, expected_stderr)
        self.assertEqual(result.returncode, expected)
        if not native or not check_in_process_linker_capabilities().available:
            return
        with tempfile.TemporaryDirectory() as temporary_directory:
            directory = Path(temporary_directory)
            entry = directory / "main.cy"
            executable = directory / "program"
            _ = entry.write_text(textwrap.dedent(source).lstrip(), encoding="utf-8")
            build = subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "cyc.main",
                    "build",
                    str(entry),
                    "-o",
                    str(executable),
                ],
                cwd=Path(__file__).resolve().parents[2],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(build.returncode, 0, build.stderr)
            run = subprocess.run(
                [str(executable)], capture_output=True, text=True, check=False
            )
            self.assertEqual(run.stderr, expected_stderr)
            self.assertEqual(run.returncode, expected, run.stderr)

    def test_early_return_branch_rejects_same_name_different_type(self) -> None:
        cases = [
            (
                "class_return",
                """
                class A:
                    def __init__(self):
                        pass
                class B:
                    def __init__(self):
                        pass
                def choose(flag: bool) -> int64:
                    if flag:
                        value = A()
                        return 1
                    value = B()
                    return 2
                def main() -> int64:
                    return choose(True)
                """,
                "Cannot assign B to A",
            ),
            (
                "raise_branch",
                """
                def choose(flag: bool) -> int64:
                    if flag:
                        value = 1
                        raise ValueError("boom")
                    value = "abc"
                    return len(value)
                def main() -> int64:
                    return choose(False)
                """,
                "Cannot assign str to int64",
            ),
            (
                "elif_return",
                """
                def choose(n: int64) -> int64:
                    if n == 0:
                        value = 1
                        return value
                    elif n == 1:
                        value = 2.0
                        if value == 2.0:
                            return 2
                        return 0
                    value = "abc"
                    return len(value)
                def main() -> int64:
                    return choose(0)
                """,
                "Cannot assign float64 to int64",
            ),
            (
                "lambda_return",
                """
                def create(flag: bool) -> callable[[int64], int64]:
                    if flag:
                        value = 7
                        f: callable[[int64], int64] = lambda (x: int64): x + value
                        return f
                    value = 2.0
                    f: callable[[int64], int64] = lambda (x: int64): x + 2
                    return f
                def main() -> int64:
                    a = create(True)
                    return a(1)
                """,
                "Cannot assign float64 to int64",
            ),
        ]
        for label, source, expected_error in cases:
            with self.subTest(case=label):
                with self.assertRaisesRegex(ModuleLoadError, expected_error):
                    _ = compile_source(source)

    def test_return_paths_with_distinct_names_clean_active_branch_only(self) -> None:
        source = """
            destroyed: int64 = 0
            class A:
                def __init__(self):
                    pass
                def __del__(self):
                    global destroyed
                    destroyed = destroyed * 10 + 1
            class B:
                def __init__(self):
                    pass
                def __del__(self):
                    global destroyed
                    destroyed = destroyed * 10 + 2
            def choose(flag: bool) -> int64:
                if flag:
                    a_val = A()
                    return 1
                b_val = B()
                return 2
            def main() -> int64:
                first = choose(True)
                second = choose(False)
                return destroyed * 2 + first + second
        """
        self._assert_execution(source, "return_binding_cleanup", 27, native=True)

    def test_return_paths_with_explicit_variant_clean_active_branch(self) -> None:
        source = """
            destroyed: int64 = 0
            class A:
                def __init__(self):
                    pass
                def __del__(self):
                    global destroyed
                    destroyed = destroyed * 10 + 1
            class B:
                def __init__(self):
                    pass
                def __del__(self):
                    global destroyed
                    destroyed = destroyed * 10 + 2
            def choose(flag: bool) -> int64:
                value: A | B
                if flag:
                    value = A()
                    return 1
                value = B()
                return 2
            def main() -> int64:
                first = choose(True)
                second = choose(False)
                return destroyed * 2 + first + second
        """
        self._assert_execution(source, "return_binding_variant_cleanup", 27, native=True)

    def test_destructor_unwind_cleans_the_active_branch(self) -> None:
        source = """
            destroyed: int64 = 0
            class A:
                def __init__(self):
                    pass
                def __del__(self):
                    global destroyed
                    destroyed = destroyed * 10 + 1
                    raise ValueError("expected")
            class B:
                def __init__(self):
                    pass
                def __del__(self):
                    global destroyed
                    destroyed = destroyed * 10 + 2
                    raise ValueError("expected")
            def choose(flag: bool) -> int64:
                if flag:
                    a_val = A()
                    return 1
                b_val = B()
                return 2
            def main() -> int64:
                try:
                    first = choose(True)
                    second = choose(False)
                except ValueError:
                    return 99
                return destroyed * 10 + first + second
        """
        self._assert_execution(
            source,
            "return_binding_unwind",
            123,
            native=True,
            expected_stderr=(
                "Exception ignored in: A.__del__\nValueError: expected\n"
                "Exception ignored in: B.__del__\nValueError: expected\n"
            ),
        )

    def test_nested_and_elif_return_paths_share_same_typed_binding(self) -> None:
        self._assert_execution(
            """
            def choose(n: int64) -> int64:
                if n == 0:
                    value = 1
                    return value
                elif n == 1:
                    value = 2
                    if value == 2:
                        return value
                    return 0
                value = 3
                return value
            def main() -> int64:
                return choose(0) * 100 + choose(1) * 10 + choose(2)
        """,
            "return_binding_elif_same_type",
            123,
        )

    def test_shared_entry_binding_and_loop_break_are_preserved(self) -> None:
        self._assert_execution(
            """
            def shared(flag: bool) -> int64:
                value = 4
                if flag:
                    value = 8
                    return value
                value = 9
                return value
            def choose(n: int64) -> int64:
                while True:
                    if n == 0:
                        result = 40
                        break
                    else:
                        result = 42
                        break
                return result
            def main() -> int64:
                return shared(True) + shared(False) + choose(0) + choose(1)
        """,
            "return_binding_shared_break",
            99,
        )

    def test_enclosing_try_retains_handler_and_finally_bindings(self) -> None:
        self._assert_execution(
            """
            observed: int64 = 0
            def choose(flag: bool) -> int64:
                global observed
                value = 1
                try:
                    if flag:
                        value = 21
                        raise ValueError("expected")
                    value = 2
                    return value
                except ValueError:
                    return value
                finally:
                    observed = observed + value
            def main() -> int64:
                first = choose(True)
                second = choose(False)
                return first + second + observed
            """,
            "return_binding_try",
            46,
        )

    def test_returned_lambda_captures_active_same_typed_binding(self) -> None:
        self._assert_execution(
            """
            def create(flag: bool) -> callable[[int64], int64]:
                if flag:
                    value = 7
                    f: callable[[int64], int64] = lambda (x: int64): x + value
                    return f
                value = 2
                f: callable[[int64], int64] = lambda (x: int64): x + value
                return f
            def main() -> int64:
                a = create(True)
                b = create(False)
                return a(1) * 10 + b(0)
        """,
            "return_binding_lambda",
            82,
        )

    def test_fallthrough_values_do_not_gain_implicit_variant(self) -> None:
        with self.assertRaisesRegex(ModuleLoadError, "Cannot assign float64 to int64"):
            _ = compile_source("""
                def choose(flag: bool) -> int64:
                    if flag:
                        value = 1
                    else:
                        value = 2.0
                    return 0
                def main() -> int64:
                    return choose(True)
            """)
