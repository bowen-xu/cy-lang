"""Reproduce missing class field cleanup for type-object owned results."""

from __future__ import annotations

import unittest

from tests.integration.lljit_execution_helpers import run_linked_main_result_isolated
from tests.integration.ref_model_helpers import compile_source


class OwnedVrefClassFieldCleanupTests(unittest.TestCase):
    """Dynamically constructed owned results must still recursively destroy concrete object fields."""

    def test_owned_result_cleans_class_fields(self) -> None:
        _, ir = compile_source("""
            destroyed: int64 = 0
            class Speaker:
                @interface
                def speak(self) -> int64: ...
            class Child:
                def __init__(self):
                    pass
                def __del__(self):
                    global destroyed
                    destroyed = destroyed + 1
            class Dog:
                child: Child
                def __init__(self):
                    self.child = Child()
                def speak(self) -> int64:
                    return 42
            def exercise() -> int64:
                t: type[Speaker] = Dog
                item = vref[Speaker](t())
                return item.speak()
            def main() -> int64:
                value = exercise()
                return destroyed * 10 + (value == 42)
        """)
        result = run_linked_main_result_isolated(ir, module_name="owned_vref_class_field")
        self.assertFalse(result.stderr, result.stderr)
        self.assertEqual(result.returncode, 11)

    def test_throwing_owned_result_destructor_cleans_earlier_local(self) -> None:
        _, ir = compile_source("""
            destroyed: int64 = 0
            class Speaker:
                @interface
                def speak(self) -> int64: ...
            class Guard:
                def __init__(self):
                    pass
                def __del__(self):
                    global destroyed
                    destroyed = destroyed + 1
            class Dog:
                def __init__(self):
                    pass
                def __del__(self):
                    raise ValueError("drop")
                def speak(self) -> int64:
                    return 42
            def exercise() -> int64:
                guard = Guard()
                t: type[Speaker] = Dog
                item = vref[Speaker](t())
                return item.speak()
            def main() -> int64:
                try:
                    value = exercise()
                    if value == 42:
                        return destroyed + 10
                    return value
                except ValueError:
                    return 99
        """)
        result = run_linked_main_result_isolated(ir, module_name="owned_vref_drop_throw")
        self.assertEqual(
            result.stderr, "Exception ignored in: Dog.__del__\nValueError: drop\n"
        )
        self.assertEqual(result.returncode, 11)
