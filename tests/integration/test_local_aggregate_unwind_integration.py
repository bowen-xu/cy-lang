"""Verify destructor unraisable reporting, remaining cleanup, and overwrite ownership for local tuples and arrays."""

from __future__ import annotations

import unittest

from tests.integration.lljit_execution_helpers import run_linked_main_result_isolated
from tests.integration.ref_model_helpers import compile_source


class LocalAggregateUnwindIntegrationTests(unittest.TestCase):
    """Continue cleanup under Python unraisable semantics when destructors raise, keeping the committed new target valid."""

    def test_tuple_local_cleanup_unwinds_other_locals(self) -> None:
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
            armed = True
        def main() -> int64:
            try:
                exercise()
            except ValueError:
                return 99
            if events == 2121:
                return 42
            return events
        """)
        result = run_linked_main_result_isolated(
            ir, module_name="tuple_local_cleanup_unwind"
        )
        self.assertEqual(
            result.stderr,
            "Exception ignored in: Item.__del__\nValueError: failure\n",
        )
        self.assertEqual(result.returncode, 42)

    def test_array_local_cleanup_unwinds_other_locals(self) -> None:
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
            armed = True
        def main() -> int64:
            try:
                exercise()
            except ValueError:
                return 99
            if events == 2121:
                return 42
            return events
        """)
        result = run_linked_main_result_isolated(
            ir, module_name="array_local_cleanup_unwind"
        )
        self.assertEqual(
            result.stderr,
            "Exception ignored in: Item.__del__\nValueError: failure\n",
        )
        self.assertEqual(result.returncode, 42)

    def test_tuple_and_array_replacement_keeps_committed_target_after_exception(
        self,
    ) -> None:
        cases = {
            "tuple": ("tuple[Item, Item]", "(a, a)", "(b, b)"),
            "array": (
                "array[Item, 2]",
                "array[Item, 2]([a, a])",
                "array[Item, 2]([b, b])",
            ),
        }
        expected_stderr = (
            "Exception ignored in: Item.__del__\nValueError: failure\n"
        )
        for name, (typ, old, new) in cases.items():
            with self.subTest(name=name):
                _, ir = compile_source(f"""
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
                    a = Item(1)
                    b = Item(42)
                    target: {typ} = {old}
                    replacement: {typ} = {new}
                    try:
                        armed = True
                        target = replacement
                    except ValueError:
                        return 99
                    return target[0].n
                """)
                result = run_linked_main_result_isolated(
                    ir, module_name="aggregate_replacement_" + name
                )
                self.assertEqual(result.stderr, expected_stderr)
                self.assertEqual(result.returncode, 42)

    def test_failed_return_cleanup_does_not_destroy_aggregate_twice(self) -> None:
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
                    raise ValueError("failed")
        def inner(item: cref[Item]) -> int64:
            global armed
            pair: tuple[Item, Item] = (item, item)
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
            if destroyed == 2:
                return 42
            return destroyed
        """)
        result = run_linked_main_result_isolated(
            ir, module_name="aggregate_return_guard"
        )
        self.assertEqual(
            result.stderr,
            "Exception ignored in: Item.__del__\nValueError: failed\n",
        )
        self.assertEqual(result.returncode, 42)

    def test_self_assignment_failure_keeps_aggregate_valid(self) -> None:
        cases = {
            "tuple": ("tuple[Item, Item]", "(value, value)"),
            "array": ("array[Item, 2]", "array[Item, 2]([value, value])"),
        }
        expected_stderr = (
            "Exception ignored in: Item.__del__\nValueError: failed\n"
        )
        for name, (typ, initial) in cases.items():
            with self.subTest(name=name):
                _, ir = compile_source(f"""
                armed: bool = False
                class Item:
                    n: int64
                    def __init__(self, n: int64):
                        self.n = n
                    def __del__(self):
                        global armed
                        if armed:
                            armed = False
                            raise ValueError("failed")
                def main() -> int64:
                    global armed
                    value = Item(42)
                    target: {typ} = {initial}
                    try:
                        armed = True
                        target = target
                    except ValueError:
                        return 99
                    return target[0].n
                """)
                result = run_linked_main_result_isolated(
                    ir, module_name="aggregate_self_" + name
                )
                self.assertEqual(result.stderr, expected_stderr)
                self.assertEqual(result.returncode, 42)

    def test_reference_target_keeps_aggregate_valid_after_replacement_throws(
        self,
    ) -> None:
        cases = {
            "tuple": ("tuple[Item, Item]", "(a, a)", "(b, b)"),
            "array": (
                "array[Item, 2]",
                "array[Item, 2]([a, a])",
                "array[Item, 2]([b, b])",
            ),
        }
        expected_stderr = (
            "Exception ignored in: Item.__del__\nValueError: failed\n"
        )
        for name, (typ, old, new) in cases.items():
            with self.subTest(name=name):
                _, ir = compile_source(f"""
                armed: bool = False
                class Item:
                    n: int64
                    def __init__(self, n: int64):
                        self.n = n
                    def __del__(self):
                        global armed
                        if armed:
                            armed = False
                            raise ValueError("failed")
                def main() -> int64:
                    global armed
                    a = Item(1)
                    b = Item(42)
                    target: {typ} = {old}
                    replacement: {typ} = {new}
                    alias: ref[{typ}] = ref(target)
                    try:
                        armed = True
                        alias() = replacement
                    except ValueError:
                        return 99
                    return target[0].n
                """)
                result = run_linked_main_result_isolated(
                    ir, module_name="aggregate_ref_" + name
                )
                self.assertEqual(result.stderr, expected_stderr)
                self.assertEqual(result.returncode, 42)

    def test_replacement_failure_destroys_each_owned_copy_once(self) -> None:
        cases = {
            "tuple": ("tuple[Item, Item]", "(a, a)", "(b, b)"),
            "array": (
                "array[Item, 2]",
                "array[Item, 2]([a, a])",
                "array[Item, 2]([b, b])",
            ),
        }
        expected_stderr = (
            "Exception ignored in: Item.__del__\nValueError: failed\n"
        )
        for name, (typ, old, new) in cases.items():
            with self.subTest(name=name):
                _, ir = compile_source(f"""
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
                    target: {typ} = {old}
                    replacement: {typ} = {new}
                    try:
                        armed = throw
                        target = replacement
                    except ValueError:
                        return 99
                    return target[0].n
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
                result = run_linked_main_result_isolated(
                    ir, module_name="aggregate_owners_" + name
                )
                self.assertEqual(result.stderr, expected_stderr)
                self.assertEqual(result.returncode, 42)
