"""验证析构抛异常后的当前函数 catch 和剩余 cleanup。"""

from __future__ import annotations

import unittest

from tests.integration.lljit_execution_helpers import run_linked_main_result_isolated
from tests.integration.ref_model_helpers import compile_source


class DestructorLocalCatchIntegrationTests(unittest.TestCase):
    """退出作用域时析构抛出的异常应交给仍活动的 catch。"""

    def test_destructor_exception_reaches_local_catch_without_repeated_cleanup(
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
                    return calls
                return 99
            """
        )
        result = run_linked_main_result_isolated(
            ir, module_name="destructor_local_catch"
        )
        self.assertFalse(result.stderr, result.stderr)
        self.assertEqual(result.returncode, 1)

    def test_exception_from_destructor_in_catch_reaches_outer_catch(self) -> None:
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
                    return destroyed
                return 99
            """
        )
        result = run_linked_main_result_isolated(
            ir, module_name="destructor_nested_catch"
        )
        self.assertFalse(result.stderr, result.stderr)
        self.assertEqual(result.returncode, 1)

    def test_prior_local_is_cleaned_before_exception_reaches_local_catch(self) -> None:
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
                    return destroyed
                return 99
            """
        )
        result = run_linked_main_result_isolated(
            ir, module_name="destructor_remaining_catch"
        )
        self.assertFalse(result.stderr, result.stderr)
        self.assertEqual(result.returncode, 1)

    def test_destructor_in_nested_block_cleans_enclosing_try_locals(self) -> None:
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
                return 99

            def main() -> int64:
                try:
                    return run(True)
                except ValueError:
                    return destroyed
                return 88
            """
        )
        result = run_linked_main_result_isolated(
            ir, module_name="destructor_nested_scope"
        )
        self.assertFalse(result.stderr, result.stderr)
        self.assertEqual(result.returncode, 1)

    def test_exception_cleanup_stops_at_the_catching_region(self) -> None:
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
                    return inner(flag)
                except ValueError:
                    return destroyed
                return 88

            def main() -> int64:
                before_return = run(True)
                return before_return * 10 + destroyed
            """
        )
        result = run_linked_main_result_isolated(
            ir, module_name="destructor_region_boundary"
        )
        self.assertFalse(result.stderr, result.stderr)
        self.assertEqual(result.returncode, 23)

    def test_destructor_exception_cancels_return_without_destroying_outer_local(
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
                    return 99
                except ValueError:
                    return 77

            def main() -> int64:
                try:
                    return run()
                except ValueError:
                    return destroyed
                return 88
            """
        )
        result = run_linked_main_result_isolated(
            ir, module_name="destructor_cancel_return"
        )
        self.assertFalse(result.stderr, result.stderr)
        self.assertEqual(result.returncode, 1)

    def test_return_cleanup_outside_try_does_not_enter_inner_catch(self) -> None:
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
                    return 99
                except ValueError:
                    return 7

            def main() -> int64:
                try:
                    return run(False)
                except ValueError:
                    return 40 + calls
            """
        )
        result = run_linked_main_result_isolated(
            ir, module_name="destructor_outside_try"
        )
        self.assertFalse(result.stderr, result.stderr)
        self.assertEqual(result.returncode, 41)
