"""Verify Python unraisable reporting and recursive cleanup when aggregate member destructors inside containers raise exceptions."""

from __future__ import annotations

import unittest

from tests.integration.lljit_execution_helpers import run_linked_main_result_isolated
from tests.integration.ref_model_helpers import compile_source


class AggregateContainerUnwindIntegrationTests(unittest.TestCase):
    """Verify that remaining members and outer objects of tuple and array are destroyed in order without exceptions escaping."""

    def test_tuple_in_list_cleans_remaining_fields(self) -> None:
        _, ir = compile_source("""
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
                    raise ValueError("failure")
        def exercise():
            global armed
            a = Item(1)
            b = Item(2)
            pair: tuple[Item, Item] = (a, b)
            values: list[tuple[Item, Item]] = [pair]
            armed = True
        def main() -> int64:
            try:
                exercise()
            except ValueError:
                return 99
            if events == 212121:
                return 42
            return events
        """)
        result = run_linked_main_result_isolated(
            ir, module_name="tuple_in_list_cleanup_unwind"
        )
        self.assertEqual(
            result.stderr,
            "Exception ignored in: Item.__del__\nValueError: failure\n",
        )
        self.assertEqual(result.returncode, 42)

    def test_array_in_list_cleans_remaining_elements(self) -> None:
        _, ir = compile_source("""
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
                    raise ValueError("failure")
        def exercise():
            global armed
            a = Item(1)
            b = Item(2)
            pair: array[Item, 2] = array[Item, 2]([a, b])
            values: list[array[Item, 2]] = [pair]
            armed = True
        def main() -> int64:
            try:
                exercise()
            except ValueError:
                return 99
            if events == 212121:
                return 42
            return events
        """)
        result = run_linked_main_result_isolated(
            ir, module_name="array_in_list_cleanup_unwind"
        )
        self.assertEqual(
            result.stderr,
            "Exception ignored in: Item.__del__\nValueError: failure\n",
        )
        self.assertEqual(result.returncode, 42)

    def test_tuple_containing_array_in_list_cleans_owned_array(self) -> None:
        _, ir = compile_source("""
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
                    raise ValueError("failure")
        def exercise():
            global armed
            a = Item(1)
            b = Item(2)
            pair: array[Item, 2] = array[Item, 2]([a, b])
            boxed: tuple[array[Item, 2]] = (pair,)
            values: list[tuple[array[Item, 2]]] = [boxed]
            armed = True
        def main() -> int64:
            try:
                exercise()
            except ValueError:
                return 99
            if events == 21212121:
                return 42
            return 1
        """)
        result = run_linked_main_result_isolated(
            ir, module_name="tuple_array_list_unwind"
        )
        self.assertEqual(
            result.stderr,
            "Exception ignored in: Item.__del__\nValueError: failure\n",
        )
        self.assertEqual(result.returncode, 42)

    def test_middle_member_failure_preserves_reverse_cleanup_order(self) -> None:
        _, ir = compile_source(
            """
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
                    if armed and self.n == 2:
                        armed = False
                        raise ValueError("failure")
            def exercise():
                global armed
                a = Item(1)
                b = Item(2)
                c = Item(3)
                triple: tuple[Item, Item, Item] = (a, b, c)
                values: list[tuple[Item, Item, Item]] = [triple]
                armed = True
            def main() -> int64:
                try:
                    exercise()
                except ValueError:
                    return 99
                if events == 321321321:
                    return 42
                return 1
            """
        )
        result = run_linked_main_result_isolated(ir, module_name="middle_tuple_unwind")
        self.assertEqual(
            result.stderr,
            "Exception ignored in: Item.__del__\nValueError: failure\n",
        )
        self.assertEqual(result.returncode, 42)
