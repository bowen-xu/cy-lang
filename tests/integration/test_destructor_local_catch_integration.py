"""Verify that destructor exceptions are swallowed and reported to stderr with Python unraisable semantics, while remaining cleanup continues."""

from __future__ import annotations

import unittest

from tests.integration.lljit_execution_helpers import run_linked_main_result_isolated
from tests.integration.ref_model_helpers import compile_source


class DestructorLocalCatchIntegrationTests(unittest.TestCase):
    """Exceptions raised by destructors on scope exit do not propagate to an outer catch or interrupt cleanup or the return value."""

    def test_destructor_exception_does_not_reach_local_catch_and_runs_once(
        self,
    ) -> None:
        _, ir = compile_source(
            """
            calls: int64 = 0

            class Thrower:
                def __init__(self):
                    pass
                def __del__(self):
                    global calls
                    calls = calls + 1
                    raise ValueError("expected")

            def trigger():
                value = Thrower()

            def main() -> int64:
                try:
                    trigger()
                except ValueError:
                    return 99
                return calls
            """
        )
        result = run_linked_main_result_isolated(
            ir, module_name="destructor_local_catch"
        )
        self.assertEqual(
            result.stderr,
            "Exception ignored in: Thrower.__del__\nValueError: expected\n",
        )
        self.assertEqual(result.returncode, 1)

    def test_exception_from_destructor_in_catch_does_not_reach_outer_catch(
        self,
    ) -> None:
        _, ir = compile_source(
            """
            destroyed: int64 = 0

            class Guard:
                def __init__(self):
                    pass
                def __del__(self):
                    global destroyed
                    destroyed = destroyed + 1

            class Thrower:
                def __init__(self):
                    pass
                def __del__(self):
                    raise RuntimeError("replacement")

            def handle_inner():
                try:
                    raise ValueError("original")
                except ValueError:
                    earlier = Guard()
                    value = Thrower()

            def main() -> int64:
                try:
                    handle_inner()
                except RuntimeError:
                    return 99
                return destroyed
            """
        )
        result = run_linked_main_result_isolated(
            ir, module_name="destructor_nested_catch"
        )
        self.assertEqual(
            result.stderr,
            "Exception ignored in: Thrower.__del__\nRuntimeError: replacement\n",
        )
        self.assertEqual(result.returncode, 1)

    def test_prior_local_is_cleaned_after_unraisable_destructor_exception(self) -> None:
        _, ir = compile_source(
            """
            destroyed: int64 = 0

            class Guard:
                def __init__(self):
                    pass
                def __del__(self):
                    global destroyed
                    destroyed = destroyed + 1

            class Thrower:
                def __init__(self):
                    pass
                def __del__(self):
                    raise ValueError("expected")

            def trigger():
                earlier = Guard()
                value = Thrower()

            def main() -> int64:
                try:
                    trigger()
                except ValueError:
                    return 99
                return destroyed
            """
        )
        result = run_linked_main_result_isolated(
            ir, module_name="destructor_remaining_catch"
        )
        self.assertEqual(
            result.stderr,
            "Exception ignored in: Thrower.__del__\nValueError: expected\n",
        )
        self.assertEqual(result.returncode, 1)

    def test_destructor_in_nested_block_cleans_enclosing_try_locals_normally(
        self,
    ) -> None:
        _, ir = compile_source(
            """
            destroyed: int64 = 0

            class Guard:
                def __init__(self):
                    pass
                def __del__(self):
                    global destroyed
                    destroyed = destroyed + 1

            class Thrower:
                def __init__(self):
                    pass
                def __del__(self):
                    raise ValueError("expected")

            def run(flag: bool) -> int64:
                try:
                    earlier = Guard()
                    if flag:
                        value = Thrower()
                except ValueError:
                    return 77
                return 42

            def main() -> int64:
                try:
                    code = run(True)
                    if code == 42:
                        return destroyed
                    return code
                except ValueError:
                    return 88
            """
        )
        result = run_linked_main_result_isolated(
            ir, module_name="destructor_nested_scope"
        )
        self.assertEqual(
            result.stderr,
            "Exception ignored in: Thrower.__del__\nValueError: expected\n",
        )
        self.assertEqual(result.returncode, 1)

    def test_unraisable_destructor_preserves_normal_return_and_cleans_all_guards(
        self,
    ) -> None:
        _, ir = compile_source(
            """
            destroyed: int64 = 0

            class Guard:
                def __init__(self):
                    pass
                def __del__(self):
                    global destroyed
                    destroyed = destroyed + 1

            class Thrower:
                def __init__(self):
                    pass
                def __del__(self):
                    raise ValueError("expected")

            def inner(flag: bool) -> int64:
                inside = Guard()
                if flag:
                    nested = Guard()
                    if flag:
                        value = Thrower()
                return 99

            def run(flag: bool) -> int64:
                outside = Guard()
                try:
                    code = inner(flag)
                    if code == 99:
                        return destroyed
                    return 77
                except ValueError:
                    return 88

            def main() -> int64:
                before_return = run(True)
                return before_return * 10 + destroyed
            """
        )
        result = run_linked_main_result_isolated(
            ir, module_name="destructor_region_boundary"
        )
        self.assertEqual(
            result.stderr,
            "Exception ignored in: Thrower.__del__\nValueError: expected\n",
        )
        self.assertEqual(result.returncode, 23)

    def test_destructor_exception_does_not_cancel_return_and_cleans_outer_local(
        self,
    ) -> None:
        _, ir = compile_source(
            """
            destroyed: int64 = 0

            class Guard:
                def __init__(self):
                    pass
                def __del__(self):
                    global destroyed
                    destroyed = destroyed + 1

            class Thrower:
                def __init__(self):
                    pass
                def __del__(self):
                    raise ValueError("expected")

            def run() -> int64:
                outside = Guard()
                try:
                    value = Thrower()
                    return 42
                except ValueError:
                    return 77

            def main() -> int64:
                try:
                    code = run()
                    if code == 42:
                        return destroyed
                    return code
                except ValueError:
                    return 88
            """
        )
        result = run_linked_main_result_isolated(
            ir, module_name="destructor_cancel_return"
        )
        self.assertEqual(
            result.stderr,
            "Exception ignored in: Thrower.__del__\nValueError: expected\n",
        )
        self.assertEqual(result.returncode, 1)

    def test_return_cleanup_outside_try_preserves_return_and_reports_unraisable(
        self,
    ) -> None:
        _, ir = compile_source(
            """
            calls: int64 = 0

            class Thrower:
                def __init__(self):
                    pass
                def __del__(self):
                    global calls
                    calls = calls + 1
                    raise ValueError("expected")

            def may_throw(flag: bool):
                if flag:
                    raise RuntimeError("other")

            def run(flag: bool) -> int64:
                outside = Thrower()
                try:
                    may_throw(flag)
                    return 40
                except ValueError:
                    return 7

            def main() -> int64:
                try:
                    return run(False) + calls
                except ValueError:
                    return 99
            """
        )
        result = run_linked_main_result_isolated(
            ir, module_name="destructor_outside_try"
        )
        self.assertEqual(
            result.stderr,
            "Exception ignored in: Thrower.__del__\nValueError: expected\n",
        )
        self.assertEqual(result.returncode, 41)
