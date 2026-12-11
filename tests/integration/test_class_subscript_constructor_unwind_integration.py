"""Verify that in-place replacement of class elements preserves state prior to an exception."""

from __future__ import annotations

import unittest

from tests.integration.lljit_execution_helpers import run_linked_main_result_isolated
from tests.integration.ref_model_helpers import compile_source


class ClassSubscriptConstructorUnwindIntegrationTests(unittest.TestCase):
    """Failed in-place replacement does not roll back completed destructions and field writes."""

    def test_failed_constructor_retains_written_element_state(self) -> None:
        _, ir = compile_source("""
            fail: bool = False
            class Item:
                value: int64
                def __init__(self, value: int64):
                    self.value = value
                    if fail:
                        raise ValueError("new")
                def __del__(self):
                    pass
            def main() -> int64:
                global fail
                values: list[Item] = [Item(1)]
                fail = True
                try:
                    values[0] = Item(2)
                except ValueError:
                    return values[0].value
                return 0
        """)
        result = run_linked_main_result_isolated(
            ir, module_name="class_subscript_constructor_throw"
        )
        self.assertFalse(result.stderr, result.stderr)
        self.assertEqual(result.returncode, 2)

    def test_failed_constructor_retains_written_state_for_other_targets(self) -> None:
        prefix = """
            fail: bool = False
            class Item:
                value: int64
                def __init__(self, value: int64):
                    self.value = value
                    if fail:
                        raise ValueError("new")
                def __del__(self):
                    pass
            class Holder:
                item: Item
                def __init__(self):
                    self.item = Item(1)
        """
        cases = {
            "field": ("holder = Holder()", "holder.item"),
            "reference": (
                "item = Item(1)\n                address: ref[Item] = ref(item)",
                "address()",
            ),
            "array": (
                "values: array[Item, 1] = array[Item, 1]([Item(1)])",
                "values[0]",
            ),
        }
        for name, (initialization, target) in cases.items():
            with self.subTest(target=name):
                source = (
                    prefix
                    + f"""
            def main() -> int64:
                global fail
                {initialization}
                fail = True
                try:
                    {target} = Item(2)
                except ValueError:
                    return {target}.value
                return 0
                """
                )
                _, ir = compile_source(source)
                result = run_linked_main_result_isolated(
                    ir, module_name=f"class_constructor_{name}"
                )
                self.assertFalse(result.stderr, result.stderr)
                self.assertEqual(result.returncode, 2)

    def test_failed_replacement_does_not_destroy_incomplete_element(self) -> None:
        _, ir = compile_source("""
            fail: bool = False
            failed_destroys: int64 = 0
            class Item:
                value: int64
                def __init__(self, value: int64):
                    self.value = value
                    if fail:
                        raise ValueError("new")
                def __del__(self):
                    global failed_destroys
                    if self.value == 2:
                        failed_destroys = failed_destroys + 1
            def exercise():
                global fail
                values: list[Item] = [Item(1)]
                fail = True
                try:
                    values[0] = Item(2)
                except ValueError:
                    pass
            def main() -> int64:
                exercise()
                return failed_destroys
        """)
        result = run_linked_main_result_isolated(
            ir, module_name="class_subscript_incomplete_destructor"
        )
        self.assertFalse(result.stderr, result.stderr)
        self.assertEqual(result.returncode, 0)

    def test_throwing_old_destructor_is_not_called_again(self) -> None:
        _, ir = compile_source("""
            fail: bool = False
            calls: int64 = 0
            class Item:
                value: int64
                def __init__(self, value: int64):
                    self.value = value
                def __del__(self):
                    global calls
                    if fail and self.value == 99:
                        calls = calls + 1
                        if calls == 1:
                            raise ValueError("old")
            def exercise():
                global fail
                global calls
                values: list[Item] = [Item(1)]
                values[0].value = 99
                fail = True
                try:
                    values[0] = Item(2)
                except ValueError:
                    calls = 99
            def main() -> int64:
                exercise()
                return calls
        """)
        result = run_linked_main_result_isolated(
            ir, module_name="class_subscript_old_destructor_throw"
        )
        self.assertEqual(
            result.stderr, "Exception ignored in: Item.__del__\nValueError: old\n"
        )
        self.assertEqual(result.returncode, 1)
