"""Verify that class values bound by a match pattern are destroyed exactly once on every path."""

from __future__ import annotations

import textwrap
import unittest
from typing import Final

from tests.integration.lljit_execution_helpers import run_linked_main_result_isolated
from tests.integration.ref_model_helpers import compile_source

# Every copy of ``Item`` registers a new entry, and its destructor closes that entry, so
# ``created == destroyed`` with an empty ``alive`` list means each value was destroyed exactly once.
_TRACKED_ITEM: Final[str] = """
alive: list[bool] = []
created: int64 = 0
destroyed: int64 = 0
destroyed_twice: int64 = 0

class Item:
    value: int64
    id: int64
    def __init__(self, v: int64):
        global alive
        global created
        self.value = v
        self.id = len(alive)
        alive.append(True)
        created = created + 1
    def __assign__(self, other: cref[Item]):
        global alive
        global created
        self.value = other().value
        self.id = len(alive)
        alive.append(True)
        created = created + 1
    def __del__(self):
        global destroyed
        global destroyed_twice
        if alive[self.id]:
            alive[self.id] = False
            destroyed = destroyed + 1
        else:
            destroyed_twice = destroyed_twice + 1

def count(xs: list[Item], n: int64) -> int64:
    return len(xs) + n

def fail() -> int64:
    raise ValueError("boom")
"""

_AUDIT_STATUS: Final[str] = """
def audit_status(result: int64, expected: int64, minimum: int64, leaked: int64) -> int64:
    if result != expected:
        return 1
    if created < minimum:
        return 2
    if created != destroyed:
        return 3
    if destroyed_twice != 0:
        return 4
    if leaked != 0:
        return 5
    return 0
"""

_AUDIT_MAIN_HEAD: Final[str] = """
def main() -> int64:
    result: int64 = 0
    try:
        result = exercise()
    except ValueError:
        result = 901
    leaked: int64 = 0
    for is_alive in alive:
        if is_alive:
            leaked = leaked + 1
    status: int64 = audit_status(result, """

_AUDIT_MAIN_TAIL: Final[str] = """
    if status == 0:
        return 42
    print("audit: result=", result, " created=", created, " destroyed=", destroyed)
    print("        destroyed_twice=", destroyed_twice, " leaked=", leaked)
    return status
"""

# Status codes of ``audit_status``.
_STATUS_NAMES: Final[tuple[str, ...]] = (
    "passed",
    "the result differs from the expected one",
    "fewer items were created than the program must create",
    "the number of destroyed items differs from the number of created ones",
    "an item was destroyed a second time",
    "an item is still alive",
)


def _audit_main(expected_result: int, minimum_created: int) -> str:
    """Build the audit functions of a lifecycle program.

    Args:
        expected_result: Value ``exercise`` returns, or 901 when it raises ``ValueError``.
        minimum_created: Number of item values the program must create at least, so the audit
            cannot pass because nothing was created.

    Returns:
        Cy source of ``main`` and its helper. ``main`` returns 42 when the result is right and
        every item was destroyed exactly once; otherwise it prints the counters and returns the
        status code of the first failed check.
    """

    return (
        _AUDIT_STATUS
        + _AUDIT_MAIN_HEAD
        + f"{expected_result}, {minimum_created}, leaked)"
        + _AUDIT_MAIN_TAIL
    )


class MatchBindingCleanupIntegrationTests(unittest.TestCase):
    """A class value bound by ``case Item as name:`` must be destroyed once, however it is used."""

    def _assert_balanced(
        self, exercise: str, *, name: str, expected_result: int, minimum_created: int
    ) -> None:
        """Run a program at O0 and O2 and require every bound value to be destroyed exactly once.

        Args:
            exercise: Cy source of ``exercise()`` at any common indentation; it may raise
                ``ValueError``.
            name: Base of the JIT module name.
            expected_result: Value ``exercise`` returns, or 901 when it raises ``ValueError``.
            minimum_created: Number of item values the program must create at least.
        """

        exercise_source = textwrap.dedent(exercise).lstrip()
        _, ir = compile_source(
            _TRACKED_ITEM + exercise_source + "\n" + _audit_main(expected_result, minimum_created)
        )
        for opt_level in (0, 2):
            with self.subTest(opt_level=opt_level):
                result = run_linked_main_result_isolated(
                    ir, module_name=f"{name}_o{opt_level}", opt_level=opt_level
                )
                self.assertEqual(result.stderr, "", f"LLJIT O{opt_level}: {result.stderr}")
                status = 0 if result.returncode == 42 else result.returncode
                self.assertEqual(
                    result.returncode,
                    42,
                    f"LLJIT O{opt_level}: {_describe_status(status, result.stdout)}",
                )

    def test_binding_that_is_only_read_is_destroyed(self) -> None:
        self._assert_balanced(
            """
            def exercise() -> int64:
                v: variant[Item, int64] = Item(1)
                match v:
                    case Item as x:
                        return x.value
                return 0
            """,
            name="match_binding_read",
            expected_result=1,
            minimum_created=2,
        )

    def test_binding_copied_into_a_call_argument_is_destroyed(self) -> None:
        self._assert_balanced(
            """
            def exercise() -> int64:
                v: variant[Item, int64] = Item(1)
                match v:
                    case Item as x:
                        return count([x], 0)
                return 0
            """,
            name="match_binding_call_argument",
            expected_result=1,
            minimum_created=3,
        )

    def test_binding_of_a_class_subject_is_destroyed(self) -> None:
        self._assert_balanced(
            """
            def exercise() -> int64:
                item: Item = Item(1)
                match item:
                    case Item as x:
                        return count([x], 0)
                return 0
            """,
            name="match_binding_class_subject",
            expected_result=1,
            minimum_created=3,
        )

    def test_binding_matched_in_every_loop_iteration_is_destroyed_once_per_iteration(
        self,
    ) -> None:
        for use in ("total = total + x.value", "total = count([x], total)"):
            with self.subTest(use=use):
                self._assert_balanced(
                    f"""
                    def exercise() -> int64:
                        total: int64 = 0
                        for i in range(3):
                            v: variant[Item, int64] = Item(i)
                            match v:
                                case Item as x:
                                    {use}
                        return total
                    """,
                    name="match_binding_in_loop",
                    expected_result=3,
                    minimum_created=6,
                )

    def test_binding_is_destroyed_when_the_loop_is_left_from_the_case_body(self) -> None:
        self._assert_balanced(
            """
            def exercise() -> int64:
                total: int64 = 0
                for i in range(4):
                    v: variant[Item, int64] = Item(i)
                    match v:
                        case Item as x:
                            if i == 1:
                                continue
                            total = total + x.value
                            if i == 3:
                                break
                return total
            """,
            name="match_binding_loop_exit",
            expected_result=5,
            minimum_created=8,
        )

    def test_binding_of_a_rejected_guard_is_destroyed_with_the_one_that_matches(self) -> None:
        self._assert_balanced(
            """
            def exercise() -> int64:
                v: variant[Item, int64] = Item(5)
                total: int64 = 0
                match v:
                    case Item as x if x.value == 1:
                        total = 100
                    case Item as y:
                        total = y.value
                return total
            """,
            name="match_binding_guard_rejected",
            expected_result=5,
            minimum_created=3,
        )

    def test_binding_returned_from_the_function_is_destroyed_by_its_caller(self) -> None:
        self._assert_balanced(
            """
            def pick() -> Item:
                v: variant[Item, int64] = Item(1)
                match v:
                    case Item as x:
                        return x
                return Item(0)
            def exercise() -> int64:
                y: Item = pick()
                return count([y], 0)
            """,
            name="match_binding_returned",
            expected_result=1,
            minimum_created=4,
        )

    def test_binding_assigned_in_the_case_body_destroys_the_previous_value(self) -> None:
        self._assert_balanced(
            """
            def exercise() -> int64:
                v: variant[Item, int64] = Item(1)
                match v:
                    case Item as x:
                        x = Item(2)
                        return x.value
                return 0
            """,
            name="match_binding_assigned",
            expected_result=2,
            minimum_created=3,
        )

    def test_binding_is_destroyed_when_the_case_body_raises(self) -> None:
        self._assert_balanced(
            """
            def exercise() -> int64:
                v: variant[Item, int64] = Item(1)
                match v:
                    case Item as x:
                        if x.value == 1:
                            raise ValueError("boom")
                return 0
            """,
            name="match_binding_raise",
            expected_result=901,
            minimum_created=2,
        )

    def test_binding_is_destroyed_when_a_call_in_the_case_body_raises(self) -> None:
        self._assert_balanced(
            """
            def exercise() -> int64:
                v: variant[Item, int64] = Item(1)
                match v:
                    case Item as x:
                        return count([x], fail())
                return 0
            """,
            name="match_binding_call_raises",
            expected_result=901,
            minimum_created=3,
        )

    def test_binding_survives_a_caught_exception_until_it_is_rebound(self) -> None:
        self._assert_balanced(
            """
            def exercise() -> int64:
                total: int64 = 0
                try:
                    v: variant[Item, int64] = Item(1)
                    match v:
                        case Item as x:
                            total = count([x], fail())
                except ValueError:
                    total = 5
                w: variant[Item, int64] = Item(2)
                match w:
                    case Item as x:
                        total = total + x.value
                return total
            """,
            name="match_binding_caught",
            expected_result=7,
            minimum_created=6,
        )


def _describe_status(status: int, stdout: str) -> str:
    """Render the failed check of a run for an assertion message.

    Args:
        status: Value ``main`` returned, or 0 when it passed.
        stdout: Output of the run, which holds the counters when the audit failed.

    Returns:
        The name of the failed check followed by the printed counters.
    """

    name = _STATUS_NAMES[status] if 0 <= status < len(_STATUS_NAMES) else "the run aborted"
    return f"{name}; {stdout.strip()}"


if __name__ == "__main__":
    _ = unittest.main()
