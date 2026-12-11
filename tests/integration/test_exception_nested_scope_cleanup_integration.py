"""Verify scope cleanup when an exception crosses nested blocks."""

from __future__ import annotations

import unittest

from tests.integration.lljit_execution_helpers import run_linked_main_result_isolated
from tests.integration.ref_model_helpers import compile_source


class ExceptionNestedScopeCleanupIntegrationTests(unittest.TestCase):
    """Verify that function-scoped user variables in try and inner branches stay alive upon entering an except in the same function, and are all destroyed on function exit."""

    def test_raise_and_call_unwind_keep_try_locals_alive_until_function_exit(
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

            def explode():
                raise ValueError("expected")

            def run(direct: bool) -> int64:
                outside = Guard()
                try:
                    first = Guard()
                    if direct:
                        second = Guard()
                        raise ValueError("expected")
                    else:
                        second = Guard()
                        explode()
                except ValueError:
                    return destroyed
                return 99

            def main() -> int64:
                first = run(True)
                second = run(False)
                if first == 0 and second == 3 and destroyed == 6:
                    return 42
                return first * 10 + second + destroyed
            """
        )
        result = run_linked_main_result_isolated(
            ir, module_name="nested_exception_cleanup"
        )
        self.assertFalse(result.stderr, result.stderr)
        # Round 1: 0 destroyed at catch, 3 after return; Round 2: 3 cumulative at catch, 6 after return.
        self.assertEqual(result.returncode, 42)
