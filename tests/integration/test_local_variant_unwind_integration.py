"""Verify destructor unraisable reporting, cleanup, and active-member replacement for local variants."""

from __future__ import annotations

import unittest

from tests.integration.lljit_execution_helpers import run_linked_main_result_isolated
from tests.integration.ref_model_helpers import compile_source


class LocalVariantUnwindIntegrationTests(unittest.TestCase):
    """Verify active-member ownership and target validity after unraisable destructor exceptions."""

    def test_variant_tuple_local_cleans_remaining_members(self) -> None:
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
            ir, module_name="variant_tuple_cleanup_unwind"
        )
        self.assertEqual(
            result.stderr,
            "Exception ignored in: Item.__del__\nValueError: failure\n",
        )
        self.assertEqual(result.returncode, 42)

    def test_variant_replacement_commits_new_active_member_before_cleanup(self) -> None:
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
            item = Item()
            pair: tuple[Item, Item] = (item, item)
            value: variant[tuple[Item, Item], int64] = pair
            replacement: variant[tuple[Item, Item], int64] = 42
            try:
                armed = True
                value = replacement
            except ValueError:
                return 99
            if isinstance(value, int64):
                return value
            return 1
        """)
        result = run_linked_main_result_isolated(
            ir, module_name="variant_replacement_unwind"
        )
        self.assertEqual(
            result.stderr,
            "Exception ignored in: Item.__del__\nValueError: failure\n",
        )
        self.assertEqual(result.returncode, 42)

    def test_variant_self_assignment_keeps_active_value_after_cleanup_exception(
        self,
    ) -> None:
        _, ir = compile_source("""
        armed: bool = False
        class Item:
            n: int64
            def __init__(self, n: int64):
                self.n = n
            def __del__(self):
                global armed
                if armed:
                    armed = False
                    raise ValueError("failure")
        def main() -> int64:
            global armed
            item = Item(42)
            pair: tuple[Item, Item] = (item, item)
            value: variant[tuple[Item, Item], int64] = pair
            try:
                armed = True
                value = value
            except ValueError:
                return 99
            if isinstance(value, tuple[Item, Item]):
                return value[0].n
            return 1
        """)
        result = run_linked_main_result_isolated(ir, module_name="variant_self_unwind")
        self.assertEqual(
            result.stderr,
            "Exception ignored in: Item.__del__\nValueError: failure\n",
        )
        self.assertEqual(result.returncode, 42)

    def test_variant_reference_replacement_keeps_committed_value(self) -> None:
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
            item = Item()
            pair: tuple[Item, Item] = (item, item)
            value: variant[tuple[Item, Item], int64] = pair
            replacement: variant[tuple[Item, Item], int64] = 42
            alias: ref[variant[tuple[Item, Item], int64]] = ref(value)
            try:
                armed = True
                alias() = replacement
            except ValueError:
                return 99
            if isinstance(value, int64):
                return value
            return 1
        """)
        result = run_linked_main_result_isolated(ir, module_name="variant_ref_unwind")
        self.assertEqual(
            result.stderr,
            "Exception ignored in: Item.__del__\nValueError: failure\n",
        )
        self.assertEqual(result.returncode, 42)

    def test_variant_replacement_destroys_each_owned_copy_once(self) -> None:
        _, ir = compile_source("""
        destroyed: int64 = 0
        armed: bool = False
        class Item:
            n: int64
            def __init__(self, n: int64):
                self.n = n
            def __del__(self):
                global destroyed
                global armed
                destroyed = destroyed + self.n
                if armed:
                    armed = False
                    raise ValueError("failed")
        def exercise(throw: bool) -> int64:
            global armed
            a = Item(1)
            b = Item(2)
            first: tuple[Item, Item] = (a, a)
            second: tuple[Item, Item] = (b, b)
            value: variant[tuple[Item, Item], int64] = first
            replacement: variant[tuple[Item, Item], int64] = second
            try:
                armed = throw
                value = replacement
            except ValueError:
                return 99
            if isinstance(value, tuple[Item, Item]):
                return value[0].n
            return 0
        def main() -> int64:
            global destroyed
            normal = exercise(False)
            baseline = destroyed
            destroyed = 0
            recovered = exercise(True)
            if normal == 2 and recovered == 2 and destroyed == baseline:
                return 42
            return destroyed
        """)
        result = run_linked_main_result_isolated(ir, module_name="variant_owned_copies")
        self.assertEqual(
            result.stderr,
            "Exception ignored in: Item.__del__\nValueError: failed\n",
        )
        self.assertEqual(result.returncode, 42)

    def test_variant_primitive_active_member_does_not_run_destructor(self) -> None:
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
            value: variant[tuple[Item, Item], int64] = 1
            replacement: variant[tuple[Item, Item], int64] = 42
            try:
                armed = True
                value = replacement
                armed = False
                if isinstance(value, int64):
                    return value
            except ValueError:
                return 1
            return 0
        """)
        result = run_linked_main_result_isolated(
            ir, module_name="variant_primitive_member"
        )
        self.assertFalse(result.stderr, result.stderr)
        self.assertEqual(result.returncode, 42)

    def test_branch_predeclared_variant_is_not_cleaned_before_initial_write(
        self,
    ) -> None:
        _, ir = compile_source("""
        destroyed: int64 = 0
        class Item:
            def __init__(self):
                pass
            def __del__(self):
                global destroyed
                destroyed = destroyed + 1
        def fail() -> bool:
            raise ValueError("condition")
        def main() -> int64:
            try:
                if fail():
                    value: variant[tuple[Item, Item], int64] = (Item(), Item())
                else:
                    value = 42
            except ValueError:
                return destroyed + 42
            return 0
        """)
        result = run_linked_main_result_isolated(
            ir, module_name="variant_branch_not_initialized"
        )
        self.assertFalse(result.stderr, result.stderr)
        self.assertEqual(result.returncode, 42)

    def test_branch_predeclared_variant_tracks_first_write_in_both_branches(
        self,
    ) -> None:
        _, ir = compile_source("""
        destroyed: int64 = 0
        class Item:
            n: int64
            def __init__(self, n: int64):
                self.n = n
            def __del__(self):
                global destroyed
                destroyed = destroyed + 1
        def choose(flag: bool) -> int64:
            item = Item(42)
            pair: tuple[Item, Item] = (item, item)
            if flag:
                value: variant[tuple[Item, Item], int64] = pair
            else:
                value = 42
            if isinstance(value, tuple[Item, Item]):
                return value[0].n
            if isinstance(value, int64):
                return value
            return 0
        def main() -> int64:
            first = choose(True)
            second = choose(False)
            if first == 42 and second == 42 and destroyed == 8:
                return 42
            return destroyed
        """)
        result = run_linked_main_result_isolated(
            ir, module_name="variant_branch_first_write"
        )
        self.assertFalse(result.stderr, result.stderr)
        self.assertEqual(result.returncode, 42)

    def test_variant_cleanup_on_failed_return_preserves_scope_ownership(self) -> None:
        _, ir = compile_source("""
        destroyed: int64 = 0
        armed: bool = False
        class Item:
            def __init__(self):
                pass
            def __del__(self):
                global destroyed
                global armed
                destroyed = destroyed + 1
                if armed:
                    armed = False
                    raise ValueError("failure")
        def inner(item: cref[Item]) -> int64:
            global armed
            pair: tuple[Item, Item] = (item, item)
            value: variant[tuple[Item, Item], int64] = pair
            armed = True
            return 0
        def main() -> int64:
            item = Item()
            try:
                code = inner(item)
                if code != 0:
                    return code
            except ValueError:
                return 99
            if destroyed == 4:
                return 42
            return destroyed
        """)
        result = run_linked_main_result_isolated(ir, module_name="variant_return_guard")
        self.assertEqual(
            result.stderr,
            "Exception ignored in: Item.__del__\nValueError: failure\n",
        )
        self.assertEqual(result.returncode, 42)

    def test_predeclared_variant_is_reinitialized_each_loop_iteration(self) -> None:
        _, ir = compile_source("""
        destroyed: int64 = 0
        class Item:
            def __init__(self):
                pass
            def __del__(self):
                global destroyed
                destroyed = destroyed + 1
        def main() -> int64:
            item = Item()
            index = 0
            while index < 3:
                if index == 1:
                    value: variant[tuple[Item, Item], int64] = (item, item)
                else:
                    value = 42
                index = index + 1
            if destroyed == 2:
                return 42
            return destroyed
        """)
        result = run_linked_main_result_isolated(
            ir, module_name="variant_loop_first_write"
        )
        self.assertFalse(result.stderr, result.stderr)
        self.assertEqual(result.returncode, 42)
