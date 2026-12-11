"""Verify that distinct return paths each execute their own scope cleanup."""

from __future__ import annotations

import unittest

from tests.integration.lljit_execution_helpers import run_linked_main_result_isolated
from tests.integration.ref_model_helpers import compile_source


class CleanupBranchReturnsIntegrationTests(unittest.TestCase):
    """Check cleanup state across branches via destructor side effects."""

    def test_outer_local_is_destroyed_on_each_return_path(self) -> None:
        _, ir = compile_source(
            """
            destroyed: int64 = 0

            class Guard:
                def __init__(self):
                    pass
                def __del__(self):
                    global destroyed
                    destroyed = destroyed + 1

            def choose(flag: bool) -> int64:
                guard = Guard()
                if flag:
                    return 1
                return 2

            def main() -> int64:
                first = choose(False)
                second = choose(True)
                return destroyed * 10 + first + second
            """
        )
        result = run_linked_main_result_isolated(ir, module_name="branch_return_cleanup")
        self.assertEqual(result.returncode, 23)

    def test_branch_local_and_outer_values_are_destroyed_once(self) -> None:
        _, ir = compile_source(
            """
            destroyed: int64 = 0

            class Guard:
                def __init__(self):
                    pass
                def __del__(self):
                    global destroyed
                    destroyed = destroyed + 1

            def choose(flag: bool) -> int64:
                outer = Guard()
                if flag:
                    inner = Guard()
                    return 1
                return 2

            def main() -> int64:
                first = choose(True)
                second = choose(False)
                return destroyed * 10 + first + second
            """
        )
        result = run_linked_main_result_isolated(ir, module_name="nested_return_cleanup")
        self.assertEqual(result.returncode, 33)

    def test_raise_and_return_paths_both_clean_outer_value(self) -> None:
        _, ir = compile_source(
            """
            destroyed: int64 = 0

            class Guard:
                def __init__(self):
                    pass
                def __del__(self):
                    global destroyed
                    destroyed = destroyed + 1

            def choose(flag: bool) -> int64:
                guard = Guard()
                if flag:
                    raise ValueError("expected")
                return 1

            def main() -> int64:
                try:
                    value = choose(True)
                except ValueError:
                    pass
                value = choose(False)
                return destroyed * 10 + value
            """
        )
        result = run_linked_main_result_isolated(ir, module_name="raise_return_cleanup")
        self.assertEqual(result.returncode, 21)
