"""Verify Python unraisable reporting and cleanup order when element destructors raise during nested container slice overwrite."""

from __future__ import annotations

import unittest

from tests.integration.lljit_execution_helpers import run_linked_main_result_isolated
from tests.integration.ref_model_helpers import compile_source


class OwnedSliceUnwindIntegrationTests(unittest.TestCase):
    """Destructor exceptions on replaced elements report Python unraisable to stderr without entering outer try, keeping the target valid."""

    def test_nested_element_destructor_exception_reaches_handler(self) -> None:
        _, ir = compile_source(
            """
            raised: bool = False

            class Item:
                def __init__(self):
                    pass
                def __del__(self):
                    global raised
                    if not raised:
                        raised = True
                        raise ValueError("cleanup")

            def main() -> int64:
                values: list[list[Item]] = [[Item()]]
                try:
                    values[:] = values
                except ValueError:
                    return 99
                return 42
            """
        )
        result = run_linked_main_result_isolated(ir, module_name="nested_slice_unwind")
        self.assertEqual(
            result.stderr,
            "Exception ignored in: Item.__del__\nValueError: cleanup\n",
        )
        self.assertEqual(result.returncode, 42)

    def test_replaced_elements_are_cleaned_in_order_and_target_stays_valid(
        self,
    ) -> None:
        cases = {"forward": ("[:]", 12, 12), "reverse": ("[::-1]", 21, 21)}
        expected_stderr = "Exception ignored in: Item.__del__\nValueError: failed\n"
        for name, (target, expected_events, expected_values) in cases.items():
            with self.subTest(name=name):
                _, ir = compile_source(f"""
                    events: int64 = 0
                    armed: bool = False
                    class Item:
                        n: int64
                        def __init__(self, n: int64):
                            self.n = n
                        def __del__(self):
                            global events
                            global armed
                            events = events * 10 + self.n
                            if armed:
                                armed = False
                                raise ValueError("failed")
                    def main() -> int64:
                        global armed
                        a = Item(1)
                        b = Item(2)
                        values: list[Item] = [a, b]
                        try:
                            armed = True
                            values{target} = values
                        except ValueError:
                            return 99
                        if events == {expected_events} and values[0].n * 10 + values[1].n == {expected_values}:
                            return 42
                        return 1
                """)
                result = run_linked_main_result_isolated(
                    ir, module_name="owned_slice_exception_" + name
                )
                self.assertEqual(result.stderr, expected_stderr)
                self.assertEqual(result.returncode, 42)

    def test_saved_slice_value_routes_exception(self) -> None:
        _, ir = compile_source("""
            armed: bool = False
            class Item:
                def __init__(self):
                    pass
                def __del__(self):
                    global armed
                    if armed:
                        armed = False
                        raise ValueError("failure")
            def main() -> int64:
                global armed
                value = Item()
                values: list[Item] = [value]
                selected = slice(0, 1, 1)
                try:
                    armed = True
                    values[selected] = values
                except ValueError:
                    return 99
                return 42
        """)
        result = run_linked_main_result_isolated(
            ir, module_name="saved_slice_exception"
        )
        self.assertEqual(
            result.stderr,
            "Exception ignored in: Item.__del__\nValueError: failure\n",
        )
        self.assertEqual(result.returncode, 42)

    def test_partial_and_extended_slice_replacement_survive_cleanup_exception(
        self,
    ) -> None:
        cases = {
            "partial": ("[1:3]", "[d]", 23, 144),
            "stride": ("[::2]", "[d, b]", 13, 4224),
            "reverse_stride": ("[3:0:-2]", "[a, c]", 42, 1331),
        }
        expected_stderr = "Exception ignored in: Item.__del__\nValueError: failed\n"
        for name, (
            target,
            replacement,
            expected_events,
            expected_values,
        ) in cases.items():
            with self.subTest(name=name):
                _, ir = compile_source(f"""
                    events: int64 = 0
                    armed: bool = False
                    class Item:
                        n: int64
                        def __init__(self, n: int64):
                            self.n = n
                        def __del__(self):
                            global events
                            global armed
                            events = events * 10 + self.n
                            if armed:
                                armed = False
                                raise ValueError("failed")
                    def main() -> int64:
                        global armed
                        a = Item(1)
                        b = Item(2)
                        c = Item(3)
                        d = Item(4)
                        values: list[Item] = [a, b, c, d]
                        replacement: list[Item] = {replacement}
                        try:
                            armed = True
                            values{target} = replacement
                        except ValueError:
                            return 99
                        observed = 0
                        for value in values:
                            observed = observed * 10 + value.n
                        if events == {expected_events} and observed == {expected_values}:
                            return 42
                        return 1
                """)
                result = run_linked_main_result_isolated(
                    ir, module_name="slice_partial_" + name
                )
                self.assertEqual(result.stderr, expected_stderr)
                self.assertEqual(result.returncode, 42)

    def test_caller_catches_slice_exception_after_global_replacement(self) -> None:
        _, ir = compile_source("""
            armed: bool = False
            class Item:
                def __init__(self):
                    pass
                def __del__(self):
                    global armed
                    if armed:
                        armed = False
                        raise ValueError("failed")
            values: list[Item] = [Item()]
            def get_size() -> int64:
                return len(values)
            def replace() -> None:
                global values
                values[:] = []
            def main() -> int64:
                global armed
                try:
                    armed = True
                    replace()
                except ValueError:
                    return 99
                return len(values) + 42
        """)
        result = run_linked_main_result_isolated(ir, module_name="slice_caller_catch")
        self.assertEqual(
            result.stderr,
            "Exception ignored in: Item.__del__\nValueError: failed\n",
        )
        self.assertEqual(result.returncode, 42)

    def test_empty_selection_never_destroys_retained_items(self) -> None:
        _, ir = compile_source("""
            armed: bool = False
            class Item:
                def __init__(self):
                    pass
                def __del__(self):
                    global armed
                    if armed:
                        armed = False
                        raise ValueError("unexpected")
            def main() -> int64:
                global armed
                item = Item()
                values: list[Item] = [item, item]
                try:
                    armed = True
                    values[2:1] = []
                    armed = False
                    return len(values) + 40
                except ValueError:
                    return 1
        """)
        result = run_linked_main_result_isolated(ir, module_name="slice_empty_no_dtor")
        self.assertFalse(result.stderr, result.stderr)
        self.assertEqual(result.returncode, 42)

    def test_old_destructor_observes_committed_global_slice(self) -> None:
        _, ir = compile_source("""
            armed: bool = False
            observed: int64 = -1
            values: list[Item] = []
            class Item:
                def __init__(self):
                    pass
                def __del__(self):
                    global armed
                    global observed
                    if armed:
                        observed = len(values)
                        armed = False
                        raise ValueError("failed")
            def replace() -> None:
                global values
                values[:] = []
            def main() -> int64:
                global armed
                global values
                values = [Item()]
                try:
                    armed = True
                    replace()
                except ValueError:
                    return 99
                return observed + 42
        """)
        result = run_linked_main_result_isolated(
            ir, module_name="slice_observe_new_value"
        )
        self.assertEqual(
            result.stderr,
            "Exception ignored in: Item.__del__\nValueError: failed\n",
        )
        self.assertEqual(result.returncode, 42)

    def test_multiple_throwing_slice_operations_in_same_function(self) -> None:
        _, ir = compile_source("""
            armed: bool = False
            class Item:
                def __init__(self):
                    pass
                def __del__(self):
                    global armed
                    if armed:
                        armed = False
                        raise ValueError("failed")
            def main() -> int64:
                global armed
                item = Item()
                left: list[Item] = [item]
                right: list[Item] = [item]
                try:
                    left[:] = []
                    armed = True
                    right[:] = []
                except ValueError:
                    return 99
                return len(left) * 10 + len(right) + 42
        """)
        result = run_linked_main_result_isolated(
            ir, module_name="multiple_slice_unwind"
        )
        self.assertEqual(
            result.stderr,
            "Exception ignored in: Item.__del__\nValueError: failed\n",
        )
        self.assertEqual(result.returncode, 42)
