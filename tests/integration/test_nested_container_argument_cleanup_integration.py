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


# The copy hook of the second argument raises, so the snapshot of the first argument is
# already alive when the call unwinds.
_POISON: Final[str] = """
class Poison:
    def __init__(self):
        pass
    def __assign__(self, other: cref[Poison]):
        raise ValueError("boom")

def pair(a: Item, b: Poison) -> int64:
    return a.value
"""

# Where the call is lowered. Every placement puts it inside an exception region, whose
# landing pad is emitted after the call and also serves it.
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
}

# What ``exercise`` returns when the exception is handled where the placement says.
_REGION_RESULTS: Final[dict[str, int]] = {
    "finally_block": -1,
    "except_block": -1,
    "except_handler": -1,
    "destructor": 0,
    "loop_with_except": 106,
}


def _region_program(placement: str) -> str:
    """Return a program that lowers ``pair(item, Poison())`` inside an exception region.

    ``item`` is copied into the snapshot of the first argument before the copy of ``Poison``
    raises. The caller still owns that snapshot at this point, so its cleanup has to run;
    the landing pad that handles the call is emitted after the whole region was lowered.
    """

    return (
        _TRACKED_ITEM
        + _AUDIT
        + _POISON
        + "handled: int64 = 0\n"
        + _REGION_BODIES[placement]
        + f"""
def main() -> int64:
    result: int64 = 0
    try:
        result = exercise()
    except ValueError:
        result = -1
    if result != {_REGION_RESULTS[placement]}:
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
        # The calls in a try block, a catch body, a destructor or a loop body share the landing
        # pad of their region, which is emitted after the call. That pad also serves the call, so
        # it has to release the snapshot of the first argument; the handler runs exactly once.
        for placement in _REGION_BODIES:
            with self.subTest(placement=placement):
                _assert_success(
                    self,
                    _region_program(placement),
                    f"nested_argument_region_{placement}",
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
