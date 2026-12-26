"""Container literals built as by-value arguments of nested calls are destroyed exactly once."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from typing import Final

from cyc.compiler import compile_file
from tests.integration.lljit_execution_helpers import (
    InProcessRunResult,
    run_linked_main_result,
    run_linked_main_result_isolated,
)

__all__: list[str] = ["NestedContainerArgumentCleanupTests"]

_SUCCESS: Final[int] = 42

# Every ``Item`` records its construction, and ``__del__`` reports both a value that is
# destroyed twice and one that is never destroyed. Lists of ``Item`` copy and destroy their
# elements, so the counters observe each literal, each by-value copy of a literal and each
# call result.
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
"""

# Calls run innermost first, so ``raise_at_call`` selects the nesting level that raises.
_G: Final[str] = """
calls: int64 = 0
raise_at_call: int64 = 0

def g(xs: list[Item]) -> Item:
    global calls
    calls = calls + 1
    if calls == raise_at_call:
        raise ValueError("boom")
    return xs[0]
"""

# Same call counting as ``g``; the literals of the loop program are siblings, not nested.
_COUNT: Final[str] = """
calls: int64 = 0
raise_at_call: int64 = 0

def count(xs: list[Item]) -> int64:
    global calls
    calls = calls + 1
    if calls == raise_at_call:
        raise ValueError("boom")
    return len(xs)
"""

_FAIL: Final[str] = """
def fail() -> Item:
    raise ValueError("boom")
"""

_AUDIT: Final[str] = """
def audit(expected_alive: int64) -> int64:
    leaked: int64 = 0
    for is_alive in alive:
        if is_alive:
            leaked = leaked + 1
    if leaked == expected_alive and destroyed_twice == 0 and created - destroyed == expected_alive:
        return 42
    return 1
"""


def _nested_expression(depth: int, leaf: str = "x") -> str:
    """Return ``g([g([… g([leaf, Item(7)]) …]), Item(7)])`` with ``depth`` calls."""

    expression = leaf
    for _ in range(depth):
        expression = f"g([{expression}, Item(7)])"
    return expression


def _exercise(expression: str) -> str:
    """Return ``exercise``, a straight-line function that lowers ``expression``.

    It has no control flow, so it is lowered without the runtime cleanup stack.
    """

    return f"""
def exercise() -> int64:
    x = Item(3)
    total = {expression}
    return total.value
"""


def _caught_in_caller(raise_at_call: int) -> str:
    return f"""
def main() -> int64:
    global raise_at_call
    raise_at_call = {raise_at_call}
    result: int64 = 0
    try:
        result = exercise()
    except ValueError:
        result = -1
    if result != -1:
        return 2
    if audit(0) != 42:
        return 3
    return 42
"""


def _normal_return_program(depth: int) -> str:
    return (
        _TRACKED_ITEM
        + _G
        + _exercise(_nested_expression(depth))
        + _AUDIT
        + """
def main() -> int64:
    result = exercise()
    if result != 3:
        return 2
    if audit(0) != 42:
        return 3
    return 42
"""
    )


def _raising_call_program(depth: int, raise_at_call: int) -> str:
    return (
        _TRACKED_ITEM
        + _G
        + _exercise(_nested_expression(depth))
        + _AUDIT
        + _caught_in_caller(raise_at_call)
    )


def _failing_element_program(depth: int) -> str:
    """The outer literal has already appended the nested result when its next element raises."""

    return (
        _TRACKED_ITEM
        + _G
        + _FAIL
        + _exercise(f"g([{_nested_expression(depth - 1)}, fail()])")
        + _AUDIT
        + _caught_in_caller(raise_at_call=0)
    )


def _repeated_program(depth: int, *, second_call_raises: bool) -> str:
    """Return a program whose ``main`` calls ``exercise`` three times.

    With ``second_call_raises``, the first call of the second ``exercise`` raises.
    """

    raise_at_call = depth + 1 if second_call_raises else 0
    expected = -1 if second_call_raises else 3 * 3
    loop = f"""
def main() -> int64:
    global raise_at_call
    raise_at_call = {raise_at_call}
    total: int64 = 0
    try:
        for i in range(3):
            total = total + exercise()
    except ValueError:
        total = -1
    if total != {expected}:
        return 2
    if audit(0) != 42:
        return 3
    return 42
"""
    return _TRACKED_ITEM + _G + _exercise(_nested_expression(depth)) + _AUDIT + loop


def _entry_program(depth: int, callee: str = _G) -> str:
    """Place the nested expression in ``main`` itself, the shape whose cleanup code is largest.

    ``main`` owns its literals until it returns, so a module-level reporter prints the audit
    from its destructor when the module is finalized.
    """

    return (
        _TRACKED_ITEM
        + callee
        + _AUDIT
        + f"""
class Reporter:
    def __init__(self):
        pass
    def __del__(self):
        print(audit(0))

reporter: Reporter = Reporter()

def main() -> int64:
    x = Item(3)
    total = {_nested_expression(depth)}
    if total.value != 3:
        return 2
    return 42
"""
    )


def _loop_program(iterations: int, raise_at_call: int) -> str:
    """Return a program that builds two literals per loop iteration of ``loop_exercise``.

    ``loop_exercise`` has no branch or loop-condition temporaries, so it is lowered without
    the runtime cleanup stack although it contains a loop. Each iteration creates its own
    literals and argument snapshots and hands them to ``count`` before the next one starts.
    """

    expected = -1 if raise_at_call else 4 * iterations
    return (
        _TRACKED_ITEM
        + _COUNT
        + _AUDIT
        + f"""
def loop_exercise(n: int64) -> int64:
    total: int64 = 0
    for i in range(n):
        total = total + count([Item(3), Item(7)]) + count([Item(5), Item(9)])
    return total

def main() -> int64:
    global raise_at_call
    raise_at_call = {raise_at_call}
    total: int64 = 0
    try:
        total = loop_exercise({iterations})
    except ValueError:
        total = -1
    if total != {expected}:
        return 2
    if audit(0) != 42:
        return 3
    return 42
"""
    )


# The same call counting as ``g``, but the result is an integer, so the nested expression can
# be assigned to a local without copying a class value that a call returned.
_TOP: Final[str] = """
def top(xs: list[Item]) -> int64:
    global calls
    calls = calls + 1
    if calls == raise_at_call:
        raise ValueError("boom")
    return len(xs)
"""

# Two by-value list arguments: each call copies both lists before it is made.
_PICK: Final[str] = """
calls: int64 = 0
raise_at_call: int64 = 0

def pick(xs: list[Item], ys: list[Item]) -> int64:
    global calls
    calls = calls + 1
    if calls == raise_at_call:
        raise ValueError("boom")
    return len(xs) + len(ys)
"""


def _checked_program(
    callee: str, body: str, *, raise_at_call: int, expected: int, expected_calls: int
) -> str:
    """Return a program that runs ``exercise`` from ``body`` and checks what it left behind.

    ``exercise`` has no control flow other than loops over integers, so the lowering gives
    its calls landing pads of their own. ``main`` catches the exception of the call selected
    by ``raise_at_call``, ``0`` for none, and checks the result, the number of calls made and
    that every ``Item`` was destroyed exactly once.
    """

    return (
        _TRACKED_ITEM
        + callee
        + _AUDIT
        + body
        + f"""
def main() -> int64:
    global raise_at_call
    raise_at_call = {raise_at_call}
    total: int64 = 0
    try:
        total = exercise()
    except ValueError:
        total = -1
    if total != {expected}:
        return 2
    if calls != {expected_calls}:
        return 3
    if audit(0) != 42:
        return 4
    return 42
"""
    )


# Both calls find ``xs`` and ``ys`` alive and so unwind to the same landing pad.
_SAME_VALUES_BODY: Final[str] = """
def exercise() -> int64:
    xs: list[Item] = [Item(1), Item(2)]
    ys: list[Item] = [Item(3)]
    total: int64 = pick(xs, ys)
    total = total + pick(xs, ys)
    return total
"""

# The call after the loop finds the same value alive as the calls of the loop body, whose
# landing pad was emitted before, at a point the loop jumps back to.
_LOOP_THEN_CALL_BODY: Final[str] = """
def exercise() -> int64:
    xs: list[Item] = [Item(1)]
    total: int64 = 0
    i: int64 = 0
    while i < 3:
        total = total + count(xs)
        i = i + 1
    total = total + count(xs)
    return total
"""

# ``xs`` holds another list at the second call than at the first.
_REASSIGNED_BODY: Final[str] = """
def exercise() -> int64:
    xs: list[Item] = [Item(1)]
    total: int64 = count(xs)
    xs = [Item(2)]
    total = total + count(xs)
    return total
"""


# The copy hook of the second argument raises, so the snapshot of the first argument is
# already alive when the copy of the second one unwinds.
_POISON: Final[str] = """
class Poison:
    def __init__(self):
        pass
    def __assign__(self, other: cref[Poison]):
        raise ValueError("boom")

def pair(a: Item, b: Poison) -> int64:
    return a.value
"""

# Where the call is lowered. The copy of ``Poison`` raises while the caller still owns the
# snapshot of ``item``, whatever exception region encloses the call.
_REGION_BODIES: Final[dict[str, str]] = {
    "finally_block": """
def exercise() -> int64:
    item: Item = Item(3)
    total: int64 = 0
    try:
        total = pair(item, Poison())
    finally:
        global handled
        handled = handled + 1
    return total
""",
    "except_block": """
def exercise() -> int64:
    item: Item = Item(3)
    total: int64 = 0
    try:
        total = pair(item, Poison())
    except ValueError:
        global handled
        handled = handled + 1
        total = -1
    return total
""",
    "except_handler": """
def fail() -> int64:
    raise ValueError("first")

def exercise() -> int64:
    item: Item = Item(3)
    total: int64 = 0
    try:
        total = fail()
    except ValueError:
        try:
            total = pair(item, Poison())
        except ValueError:
            global handled
            handled = handled + 1
            total = -1
    return total
""",
    "destructor": """
class Holder:
    item: Item
    def __init__(self):
        self.item = Item(3)
    def __del__(self):
        try:
            pair(self.item, Poison())
        except ValueError:
            global handled
            handled = handled + 1

def exercise() -> int64:
    holder: Holder = Holder()
    return 0
""",
    "loop_with_except": """
flaky_copies: int64 = 0

class Flaky:
    def __init__(self):
        pass
    def __assign__(self, other: cref[Flaky]):
        global flaky_copies
        flaky_copies = flaky_copies + 1
        if flaky_copies == 2:
            raise ValueError("boom")

def pair_flaky(a: Item, b: Flaky) -> int64:
    return a.value

def exercise() -> int64:
    item: Item = Item(3)
    total: int64 = 0
    for i in range(3):
        try:
            total = total + pair_flaky(item, Flaky())
        except ValueError:
            global handled
            handled = handled + 1
            total = total + 100
    return total
""",
    "except_in_finally": """
def exercise() -> int64:
    item: Item = Item(3)
    total: int64 = 0
    try:
        try:
            total = pair(item, Poison())
        except ValueError:
            global handled
            handled = handled + 1
            total = -1
    finally:
        total = total + 0
    return total
""",
    "except_body_in_finally": """
def fail() -> int64:
    raise ValueError("first")

def exercise() -> int64:
    item: Item = Item(3)
    total: int64 = 0
    try:
        try:
            total = fail()
        except ValueError:
            total = pair(item, Poison())
    finally:
        global handled
        handled = handled + 1
    return total
""",
    "nested_try": """
def exercise() -> int64:
    item: Item = Item(3)
    total: int64 = 0
    try:
        try:
            total = pair(item, Poison())
        except TypeError:
            total = -2
    except ValueError:
        global handled
        handled = handled + 1
        total = -1
    return total
""",
}

# What ``exercise`` returns when the exception is handled where the placement says.
_REGION_RESULTS: Final[dict[str, int]] = {
    "finally_block": -1,
    "except_block": -1,
    "except_handler": -1,
    "destructor": 0,
    "loop_with_except": 106,
    "except_in_finally": -1,
    "except_body_in_finally": -1,
    "nested_try": -1,
}

# Two by-value class arguments that are both copied without raising.
_BOTH: Final[str] = """
def both(a: Item, b: Item) -> int64:
    return a.value
"""

# ``both`` takes the ownership of its two snapshots and returns. The next call in the same
# region raises while the caller owns the snapshot of its first argument. The cleanup emitted
# for that call comes after the first release: it skips the released snapshots and destroys
# the new one. In the loop the copy of ``Flaky`` raises in the second iteration only.
_RELEASED_BODIES: Final[dict[str, str]] = {
    "try_block": """
def exercise() -> int64:
    item: Item = Item(3)
    total: int64 = 0
    try:
        total = both(item, Item(5))
        total = total + pair(item, Poison())
    except ValueError:
        global handled
        handled = handled + 1
        total = -1
    return total
""",
    "try_block_in_finally": """
def exercise() -> int64:
    item: Item = Item(3)
    total: int64 = 0
    try:
        try:
            total = both(item, Item(5))
            total = total + pair(item, Poison())
        except ValueError:
            global handled
            handled = handled + 1
            total = -1
    finally:
        total = total + 0
    return total
""",
    "except_body": """
def fail() -> int64:
    raise ValueError("first")

def exercise() -> int64:
    item: Item = Item(3)
    total: int64 = 0
    try:
        total = fail()
    except ValueError:
        try:
            total = both(item, Item(5))
            total = total + pair(item, Poison())
        except ValueError:
            global handled
            handled = handled + 1
            total = -1
    return total
""",
    "loop": """
flaky_copies: int64 = 0

class Flaky:
    def __init__(self):
        pass
    def __assign__(self, other: cref[Flaky]):
        global flaky_copies
        flaky_copies = flaky_copies + 1
        if flaky_copies == 2:
            raise ValueError("boom")

def pair_flaky(a: Item, b: Flaky) -> int64:
    return a.value

def exercise() -> int64:
    item: Item = Item(3)
    total: int64 = 0
    for i in range(3):
        try:
            total = total + both(item, Item(5))
            total = total + pair_flaky(item, Flaky())
        except ValueError:
            global handled
            handled = handled + 1
            total = total + 100
    return total
""",
}

# What ``exercise`` returns: ``3`` for every call that is made, plus ``100`` for the raise.
_RELEASED_RESULTS: Final[dict[str, int]] = {
    "try_block": -1,
    "try_block_in_finally": -1,
    "except_body": -1,
    "loop": 115,
}


def _region_program(placement: str) -> str:
    """Return a program that lowers ``pair(item, Poison())`` where ``placement`` says.

    ``item`` is copied into the snapshot of the first argument before the copy of ``Poison``
    raises. The caller still owns that snapshot at this point, so its cleanup has to run. In
    a ``finally`` region that is the landing pad of the region, emitted after the whole block
    was lowered; where the call has a pad of its own, it is that pad.
    """

    return _placement_program(
        _POISON, _REGION_BODIES[placement], _REGION_RESULTS[placement]
    )


def _placement_program(callees: str, body: str, expected: int) -> str:
    """Return a program that runs ``exercise`` from ``body`` and checks what it left behind.

    ``main`` catches the exception that leaves ``exercise`` and expects it to return
    ``expected``, the handler inside ``exercise`` to have run once, and every ``Item`` to have
    been destroyed exactly once.
    """

    return (
        _TRACKED_ITEM
        + _AUDIT
        + callees
        + "handled: int64 = 0\n"
        + body
        + f"""
def main() -> int64:
    result: int64 = 0
    try:
        result = exercise()
    except ValueError:
        result = -1
    if result != {expected}:
        return 2
    if handled != 1:
        return 3
    if audit(0) != 42:
        return 4
    return 42
"""
    )


def _compile(source: str, tmpdir: str) -> str:
    source_path = Path(tmpdir) / "case.cy"
    _ = source_path.write_text(source, encoding="utf-8")
    return compile_file(str(source_path), search_paths=[tmpdir], compiled={})


def _run(source: str, *, module_name: str, opt_level: int) -> InProcessRunResult:
    """Compile ``source`` and run its ``main`` under LLJIT, capturing what it prints."""

    with tempfile.TemporaryDirectory() as tmpdir:
        ir = _compile(source, tmpdir)
    return run_linked_main_result(ir, module_name=module_name, opt_level=opt_level)


def _assert_success(test_case: unittest.TestCase, source: str, name: str) -> None:
    for opt_level in (0, 2):
        with test_case.subTest(opt_level=opt_level):
            result = _run(
                source, module_name=f"{name}_o{opt_level}", opt_level=opt_level
            )
            test_case.assertEqual(result.returncode, _SUCCESS, result.stderr)


class NestedContainerArgumentCleanupTests(unittest.TestCase):
    """Every literal built for a nested by-value argument is destroyed once on each exit path."""

    def test_normal_return_destroys_every_constructed_value_once(self) -> None:
        _assert_success(self, _normal_return_program(depth=6), "nested_argument_normal")

    def test_exception_from_the_innermost_call_cleans_partial_literals(self) -> None:
        # Nothing has been appended when the innermost call raises: every outer literal is an
        # allocated, empty list that the caller still has to release.
        _assert_success(
            self,
            _raising_call_program(depth=6, raise_at_call=1),
            "nested_argument_raise_inner",
        )

    def test_exception_from_the_outermost_call_cleans_full_literals(self) -> None:
        # Every literal holds its elements, and the inner literals outlive their last use,
        # when the outermost call raises.
        _assert_success(
            self,
            _raising_call_program(depth=6, raise_at_call=6),
            "nested_argument_raise_outer",
        )

    def test_exception_from_a_later_element_destroys_the_appended_result(self) -> None:
        # The nested call returned and its result was copied into the outer literal before
        # the next element raised.
        _assert_success(
            self,
            _failing_element_program(depth=6),
            "nested_argument_fail_element",
        )

    def test_repeated_calls_destroy_the_literals_of_each_call(self) -> None:
        _assert_success(
            self,
            _repeated_program(depth=3, second_call_raises=False),
            "nested_argument_repeated",
        )

    def test_exception_in_a_later_call_cleans_that_calls_literals(self) -> None:
        _assert_success(
            self,
            _repeated_program(depth=3, second_call_raises=True),
            "nested_argument_repeated_raise",
        )

    def test_snapshots_rebuilt_in_a_loop_are_destroyed_once_per_iteration(self) -> None:
        # Two calls per iteration. ``raise_at_call`` 3 raises from the first call of the
        # second iteration, 4 from its second call.
        for raise_at_call in (0, 3, 4):
            with self.subTest(raise_at_call=raise_at_call):
                _assert_success(
                    self,
                    _loop_program(iterations=4, raise_at_call=raise_at_call),
                    f"nested_argument_loop_{raise_at_call}",
                )

    def test_copy_failure_in_a_region_cleans_the_earlier_snapshot(self) -> None:
        # The copy of the second argument raises while the caller still owns the snapshot of
        # the first. The call made during the copy unwinds to a landing pad emitted before the
        # release of that snapshot: its own pad in a try block, a catch body, a destructor or a
        # loop, the pad of the region in a finally block. The snapshot is destroyed and the
        # handler runs exactly once.
        for placement in _REGION_BODIES:
            with self.subTest(placement=placement):
                _assert_success(
                    self,
                    _region_program(placement),
                    f"nested_argument_region_{placement}",
                )

    def test_a_call_after_a_release_cleans_only_what_it_still_owns(self) -> None:
        # Cleanup emitted after a release skips the released snapshots wherever the call has
        # a pad of its own. The next call raises after copying its first argument: that copy
        # is destroyed once, the released ones are left to the callee that owns them.
        for placement, expected in _RELEASED_RESULTS.items():
            with self.subTest(placement=placement):
                _assert_success(
                    self,
                    _placement_program(
                        _BOTH + _POISON, _RELEASED_BODIES[placement], expected
                    ),
                    f"nested_argument_released_{placement}",
                )

    def test_calls_with_the_same_values_alive_share_one_cleanup(self) -> None:
        # Both calls find the same values alive, so they unwind to one landing pad. Either
        # call may be the one that raises; the copies made for it are destroyed as well.
        for raise_at_call, expected, calls in ((0, 6, 2), (1, -1, 1), (2, -1, 2)):
            with self.subTest(raise_at_call=raise_at_call):
                _assert_success(
                    self,
                    _checked_program(
                        _PICK,
                        _SAME_VALUES_BODY,
                        raise_at_call=raise_at_call,
                        expected=expected,
                        expected_calls=calls,
                    ),
                    f"nested_argument_same_values_{raise_at_call}",
                )

    def test_a_call_after_a_loop_shares_the_pad_of_the_loop_body(self) -> None:
        # The loop jumps back to code that was lowered before the call after it. A landing pad
        # depends only on the values alive at the call, so the call after the loop shares the
        # pad of the loop body, whichever of the four calls raises.
        for raise_at_call in (0, 2, 4):
            with self.subTest(raise_at_call=raise_at_call):
                _assert_success(
                    self,
                    _checked_program(
                        _COUNT,
                        _LOOP_THEN_CALL_BODY,
                        raise_at_call=raise_at_call,
                        expected=-1 if raise_at_call else 4,
                        expected_calls=raise_at_call or 4,
                    ),
                    f"nested_argument_loop_then_call_{raise_at_call}",
                )

    def test_a_reassigned_value_is_cleaned_once_when_a_later_call_raises(self) -> None:
        # The pad of the first call releases the old list. After the assignment the cleanup
        # list holds another entry for ``xs``, so the second call cannot unwind to that pad.
        for raise_at_call in (0, 2):
            with self.subTest(raise_at_call=raise_at_call):
                _assert_success(
                    self,
                    _checked_program(
                        _COUNT,
                        _REASSIGNED_BODY,
                        raise_at_call=raise_at_call,
                        expected=-1 if raise_at_call else 2,
                        expected_calls=2,
                    ),
                    f"nested_argument_reassigned_{raise_at_call}",
                )

    def test_nested_literals_in_a_try_block_are_cleaned_when_a_call_raises(
        self,
    ) -> None:
        # Inside a try block every landing pad releases the temporaries alive at its calls,
        # and calls that find the same temporaries alive share one. The calls run innermost
        # first, so ``raise_at_call`` 1 raises before any list holds its elements and ``depth``
        # raises from the outermost call, when all of them do. Only the calls made before the
        # raising one are counted.
        depth = 6
        body = f"""
def exercise() -> int64:
    x = Item(3)
    total: int64 = 0
    try:
        total = top([{_nested_expression(depth - 1)}, Item(7)])
    except ValueError:
        total = -1
    return total
"""
        for raise_at_call, expected in ((0, 2), (1, -1), (depth, -1)):
            with self.subTest(raise_at_call=raise_at_call):
                _assert_success(
                    self,
                    _checked_program(
                        _G + _TOP,
                        body,
                        raise_at_call=raise_at_call,
                        expected=expected,
                        expected_calls=raise_at_call or depth,
                    ),
                    f"nested_argument_in_try_{raise_at_call}",
                )

    def test_literals_in_main_are_destroyed_before_the_module_ends(self) -> None:
        source = _entry_program(depth=6)
        for opt_level in (0, 2):
            with self.subTest(opt_level=opt_level):
                result = _run(
                    source,
                    module_name=f"nested_argument_entry_o{opt_level}",
                    opt_level=opt_level,
                )
                self.assertEqual(result.returncode, _SUCCESS, result.stderr)
                self.assertEqual(result.stdout, f"{_SUCCESS}\n")

    def test_uncaught_exception_in_main_reaches_the_runtime(self) -> None:
        # Nothing can observe the cleanup once the exception leaves ``main``; what is checked
        # is that unwinding through one landing pad per call delivers that exception.
        callee = """
def g(xs: list[Item]) -> Item:
    raise ValueError("boom")
"""
        with tempfile.TemporaryDirectory() as tmpdir:
            ir = _compile(_entry_program(depth=6, callee=callee), tmpdir)
        result = run_linked_main_result_isolated(
            ir, module_name="nested_argument_uncaught"
        )
        self.assertEqual(result.returncode, 1)
        self.assertIn("uncaught Cy exception", result.stderr)


if __name__ == "__main__":
    unittest.main()
