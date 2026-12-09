"""验证容器内 variant 的聚合活动成员析构 unraisable 报告与清理。"""

from __future__ import annotations

import unittest

from tests.integration.lljit_execution_helpers import run_linked_main_result_isolated
from tests.integration.ref_model_helpers import compile_source


class VariantAggregateUnwindIntegrationTests(unittest.TestCase):
    """活动成员析构抛异常后按 Python unraisable 报告，仍需清理聚合和外层 owner。"""

    def test_variant_in_list_cleans_active_tuple_members(self) -> None:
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
            value: variant[tuple[Item, Item], int64] = pair
            values: list[variant[tuple[Item, Item], int64]] = [value]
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
            ir, module_name="variant_in_list_tuple_unwind"
        )
        self.assertEqual(
            result.stderr,
            "Exception ignored in: Item.__del__\nValueError: failure\n",
        )
        self.assertEqual(result.returncode, 42)

    def test_variant_in_list_cleans_active_array_members(self) -> None:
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
            value: variant[array[Item, 2], int64] = pair
            values: list[variant[array[Item, 2], int64]] = [value]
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
            ir, module_name="variant_in_list_array_unwind"
        )
        self.assertEqual(
            result.stderr,
            "Exception ignored in: Item.__del__\nValueError: failure\n",
        )
        self.assertEqual(result.returncode, 42)
