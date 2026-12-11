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
        result = run_linked_main_result_isolated(
            ir, module_name="owned_vref_class_field"
        )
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
        result = run_linked_main_result_isolated(
            ir, module_name="owned_vref_drop_throw"
        )
        self.assertEqual(
            result.stderr, "Exception ignored in: Dog.__del__\nValueError: drop\n"
        )
        self.assertEqual(result.returncode, 11)

    def test_throwing_field_cleans_siblings_before_propagation(self) -> None:
        _, ir = compile_source(
            """
            trace: int64 = 0
            class Speaker:
                @interface
                def speak(self) -> int64: ...
            class Child:
                id: int64
                def __init__(self, value: int64):
                    self.id = value
                def __del__(self):
                    global trace
                    trace = trace * 10 + self.id
                    if self.id == 2:
                        raise ValueError("child")
            class Dog:
                first: Child
                second: Child
                def __init__(self):
                    self.first = Child(1)
                    self.second = Child(2)
                def __del__(self):
                    global trace
                    trace = trace * 10 + 9
                def speak(self) -> int64:
                    return 42
            def exercise() -> int64:
                global trace
                t: type[Speaker] = Dog
                item = vref[Speaker](t())
                trace = 0
                return item.speak()
            def main() -> int64:
                try:
                    code = exercise()
                    if code == 42 and trace == 921:
                        return 42
                    return trace
                except ValueError:
                    return 99
            """
        )
        result = run_linked_main_result_isolated(
            ir, module_name="owned_vref_field_throw"
        )
        self.assertEqual(
            result.stderr, "Exception ignored in: Child.__del__\nValueError: child\n"
        )
        self.assertEqual(result.returncode, 42)

    def test_copied_owned_fields_keep_existing_guard(self) -> None:
        _, ir = compile_source(
            """
            class Speaker:
                @interface
                def speak(self) -> int64: ...
            class Problem(Exception):
                values: list[int64]
                def __init__(self):
                    self.values = [42]
                def speak(self) -> int64:
                    return 42
            def make_copy() -> Problem:
                t: type[Speaker] = Problem
                item = vref[Speaker](t())
                pointer: ref[Problem] = ref[Problem].unsafe_cast(item)
                return pointer()
            def main() -> int64:
                result = make_copy()
                return result.values[0]
            """
        )
        result = run_linked_main_result_isolated(
            ir, module_name="owned_vref_copy_guard"
        )
        self.assertFalse(result.stderr, result.stderr)
        self.assertEqual(result.returncode, 42)
