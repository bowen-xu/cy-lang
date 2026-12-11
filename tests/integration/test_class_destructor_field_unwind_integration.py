"""Verify that exceptions raised in a class destructor are swallowed with Python unraisable semantics while continuing to clean up fields and other locals."""

from __future__ import annotations

import unittest

from tests.integration.lljit_execution_helpers import run_linked_main_result_isolated
from tests.integration.ref_model_helpers import compile_source


class ClassDestructorFieldUnwindIntegrationTests(unittest.TestCase):
    """A destructor failure reports unraisable to stderr and must not skip destruction of constructed fields or other local objects."""

    def test_throwing_destructor_cleans_fields_and_remaining_locals(self) -> None:
        _, ir = compile_source(
            """
            destroyed: int64 = 0

            class Inner:
                def __init__(self):
                    pass
                def __del__(self):
                    global destroyed
                    destroyed = destroyed + 1

            class Outer:
                inner: Inner
                def __init__(self):
                    self.inner = Inner()
                def __del__(self):
                    raise ValueError("outer")

            def exercise() -> int64:
                other = Inner()
                value = Outer()
                return 0

            def main() -> int64:
                try:
                    exercise()
                except ValueError:
                    return 99
                return destroyed
            """
        )
        result = run_linked_main_result_isolated(ir, module_name="class_field_unwind")
        self.assertEqual(
            result.stderr,
            "Exception ignored in: Outer.__del__\nValueError: outer\n",
        )
        self.assertEqual(result.returncode, 2)

    def test_throwing_destructor_cleans_fields_without_entering_local_catch(
        self,
    ) -> None:
        _, ir = compile_source(
            """
            destroyed: int64 = 0

            class Inner:
                def __init__(self):
                    pass
                def __del__(self):
                    global destroyed
                    destroyed = destroyed + 1

            class Outer:
                inner: Inner
                def __init__(self):
                    self.inner = Inner()
                def __del__(self):
                    raise ValueError("outer")

            def exercise() -> int64:
                try:
                    value = Outer()
                except ValueError:
                    return 99
                return 0

            def main() -> int64:
                code = exercise()
                if code != 0:
                    return code
                return destroyed
            """
        )
        result = run_linked_main_result_isolated(
            ir, module_name="class_field_local_catch"
        )
        self.assertEqual(
            result.stderr,
            "Exception ignored in: Outer.__del__\nValueError: outer\n",
        )
        self.assertEqual(result.returncode, 1)

    def test_throwing_field_destructor_cleans_earlier_fields(self) -> None:
        _, ir = compile_source(
            """
            destroyed: int64 = 0

            class Inner:
                def __init__(self):
                    pass
                def __del__(self):
                    global destroyed
                    destroyed = destroyed + 1

            class Failing:
                inner: Inner
                def __init__(self):
                    self.inner = Inner()
                def __del__(self):
                    raise ValueError("field")

            class Outer:
                first: Inner
                second: Failing
                def __init__(self):
                    self.first = Inner()
                    self.second = Failing()

            def exercise() -> int64:
                try:
                    value = Outer()
                except ValueError:
                    return 99
                return 0

            def main() -> int64:
                code = exercise()
                if code != 0:
                    return code
                return destroyed
            """
        )
        result = run_linked_main_result_isolated(
            ir, module_name="class_field_sibling_unwind"
        )
        self.assertEqual(
            result.stderr,
            "Exception ignored in: Failing.__del__\nValueError: field\n",
        )
        self.assertEqual(result.returncode, 2)
