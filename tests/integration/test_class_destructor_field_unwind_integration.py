"""验证 class 析构抛异常时字段及其他局部值的清理。"""

from __future__ import annotations

import unittest

from tests.integration.lljit_execution_helpers import run_linked_main_result_isolated
from tests.integration.ref_model_helpers import compile_source


class ClassDestructorFieldUnwindIntegrationTests(unittest.TestCase):
    """析构方法失败不能跳过已构造字段的析构。"""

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
                    return destroyed
                return 99
            """
        )
        result = run_linked_main_result_isolated(ir, module_name="class_field_unwind")
        self.assertFalse(result.stderr, result.stderr)
        self.assertEqual(result.returncode, 2)

    def test_throwing_destructor_cleans_fields_before_local_catch(self) -> None:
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

            def main() -> int64:
                try:
                    value = Outer()
                except ValueError:
                    return destroyed
                return 99
            """
        )
        result = run_linked_main_result_isolated(
            ir, module_name="class_field_local_catch"
        )
        self.assertFalse(result.stderr, result.stderr)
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

            def main() -> int64:
                try:
                    value = Outer()
                except ValueError:
                    return destroyed
                return 99
            """
        )
        result = run_linked_main_result_isolated(
            ir, module_name="class_field_sibling_unwind"
        )
        self.assertFalse(result.stderr, result.stderr)
        self.assertEqual(result.returncode, 2)
