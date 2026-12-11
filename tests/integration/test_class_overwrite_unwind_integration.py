"""Verify storage lifetime when a destructor fails during an overwrite."""

from __future__ import annotations

import unittest

from tests.integration.lljit_execution_helpers import run_linked_main_result_isolated
from tests.integration.ref_model_helpers import compile_source


class ClassOverwriteUnwindIntegrationTests(unittest.TestCase):
    """An already-destroyed old value must not be cleaned up again after exception propagation."""

    def test_element_constructor_keeps_self_reference_at_target_address(self) -> None:
        _, ir = compile_source("""
            class Item:
                own: ref[Item]
                value: int64
                def __init__(self, value: int64):
                    self.value = value
                    self.own = ref(self)
                def get(self) -> int64:
                    return self.own().value
            def main() -> int64:
                values: list[Item] = [Item(1)]
                values[0] = Item(42)
                values[0].value = 99
                return values[0].get()
        """)
        result = run_linked_main_result_isolated(
            ir, module_name="class_element_self_address"
        )
        self.assertFalse(result.stderr, result.stderr)
        self.assertEqual(result.returncode, 99)

    def test_throwing_field_destructor_in_overwrite_cleans_siblings(self) -> None:
        _, ir = compile_source(
            """
            destroyed: int64 = 0
            raised: bool = False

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
                    global raised
                    if not raised:
                        raised = True
                        raise ValueError("field")

            class Outer:
                first: Inner
                second: Failing
                def __init__(self):
                    self.first = Inner()
                    self.second = Failing()

            def exercise() -> int64:
                value = Outer()
                try:
                    value = Outer()
                except ValueError:
                    return 99
                return destroyed

            def main() -> int64:
                before_scope_exit = exercise()
                return before_scope_exit * 10 + destroyed
            """
        )
        result = run_linked_main_result_isolated(
            ir, module_name="class_field_overwrite_unwind"
        )
        self.assertEqual(
            result.stderr,
            "Exception ignored in: Failing.__del__\nValueError: field\n",
        )
        # In-place redefinition destroys old Outer (reporting unraisable and cleaning both
        # Inner fields -> 2), then constructs replacement Outer which cleans cleanly on
        # scope exit -> 4 (24).
        self.assertEqual(result.returncode, 24)

    def test_failed_replacement_constructor_preserves_original_until_scope_exit(
        self,
    ) -> None:
        _, ir = compile_source(
            """
            destroyed: int64 = 0
            fail: bool = False

            class Item:
                def __init__(self):
                    if fail:
                        raise ValueError("replacement")
                def __del__(self):
                    global destroyed
                    destroyed = destroyed + 1

            def exercise() -> int64:
                global fail
                value = Item()
                fail = True
                try:
                    value = Item()
                except ValueError:
                    return destroyed
                return 99

            def main() -> int64:
                during_catch = exercise()
                return during_catch * 10 + destroyed
            """
        )
        result = run_linked_main_result_isolated(
            ir, module_name="class_failed_replacement"
        )
        self.assertFalse(result.stderr, result.stderr)
        # In-place redefinition destroys old Item before replacement runs; when the
        # replacement constructor throws, during_catch == 1 and final destroyed == 1 (11).
        self.assertEqual(result.returncode, 11)

    def test_assignment_branch_not_taken_keeps_initialized_value(self) -> None:
        _, ir = compile_source(
            """
            destroyed: int64 = 0

            class Item:
                def __init__(self):
                    pass
                def __del__(self):
                    global destroyed
                    destroyed = destroyed + 1

            def exercise(replace: bool) -> int64:
                value = Item()
                if replace:
                    value = Item()
                return destroyed

            def main() -> int64:
                before_exit = exercise(False)
                return before_exit * 10 + destroyed
            """
        )
        result = run_linked_main_result_isolated(
            ir, module_name="class_branch_no_replacement"
        )
        self.assertFalse(result.stderr, result.stderr)
        self.assertEqual(result.returncode, 1)
