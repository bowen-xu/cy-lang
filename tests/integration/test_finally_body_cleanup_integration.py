"""Values owned while a ``finally`` body runs are destroyed once on every way out of the body."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from typing import Final

from cyc.compiler import CompileError, compile_file
from tests.integration.lljit_execution_helpers import (
    InProcessRunResult,
    run_linked_main_result,
)

__all__: list[str] = ["FinallyBodyCleanupTests"]

_SUCCESS: Final[int] = 42

# Every ``Item`` records its construction, and ``__del__`` reports both a value that is
# destroyed twice and one that is never destroyed.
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

# A user exception owns a payload, the object its constructor made of the fields. Its
# destructor reports a payload that is destroyed twice and one that is never destroyed.
_TRACKED_FAILURE: Final[str] = """
payloads_alive: int64 = 0
payloads_destroyed: int64 = 0
payloads_destroyed_twice: int64 = 0

class Failure(Exception):
    tag: int64
    def __init__(self, v: int64):
        global payloads_alive
        self.tag = v
        payloads_alive = payloads_alive + 1
    def __del__(self):
        global payloads_alive
        global payloads_destroyed
        global payloads_destroyed_twice
        if payloads_alive > 0:
            payloads_alive = payloads_alive - 1
            payloads_destroyed = payloads_destroyed + 1
        else:
            payloads_destroyed_twice = payloads_destroyed_twice + 1

def fail_with(v: int64) -> int64:
    raise Failure(v)
    return 0
"""

# The protected block raises a ``ValueError`` and the ``finally`` body a ``TypeError``, so a
# test can tell which of the two exceptions went on. ``first`` copies its first argument and
# ``count`` receives a list by value.
_CALLEES: Final[str] = """
def fail() -> int64:
    raise ValueError("first")

def fail_type() -> int64:
    raise TypeError("second")

def make(v: int64) -> Item:
    return Item(v)

def first(a: Item, n: int64) -> int64:
    return n

def count(xs: list[Item], n: int64) -> int64:
    return len(xs) + n

def pick(n: int64) -> int64:
    return n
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

# Counts how often the ``finally`` body ran.
_BUMP: Final[str] = """
runs: int64 = 0

def bump() -> int64:
    global runs
    runs = runs + 1
    return 0
"""

_PROTECTED_RAISES: Final[str] = 'raise ValueError("first")'
_BODY_RUNS: Final[str] = "total = bump()"

# Bodies that end with an exception raised by a call, each with other values alive at the
# call: a by-value copy of a parameter, a list literal, the result of a call stored in one,
# the values of an earlier statement, and values made in a nested scope or in a loop. The
# last body declares a variable of its own, which makes the function use the runtime
# cleanup stack.
_RAISING_BODIES: Final[dict[str, str]] = {
    "argument_copy": "total = first(item, fail_type())",
    "list_literal": "total = count([Item(1), Item(2)], fail_type())",
    "call_in_a_literal": "total = count([Item(1), make(2)], fail_type())",
    "after_a_returned_call": (
        "total = count([Item(1), Item(2)], 0)\n"
        "total = total + count([Item(3), Item(4)], fail_type())"
    ),
    "in_a_nested_scope": "if total == 0:\n    total = count([Item(1), Item(2)], fail_type())",
    "in_a_loop": "for i in range(2):\n    total = count([Item(1)], fail_type())",
    "with_a_variable_of_the_body": (
        "xs: list[Item] = [Item(1), Item(2)]\ntotal = count([Item(3)], fail_type())"
    ),
}

# Protected blocks that leave temporaries behind: a list literal with its elements and their
# copies, and the temporaries of an earlier statement, which a scope keeps until it ends.
_PROTECTED_WITH_TEMPORARIES: Final[dict[str, str]] = {
    "one_statement": "total = count([Item(1), Item(2)], fail())",
    "after_a_returned_call": (
        "total = first(item, 0)\ntotal = count([Item(1), Item(2)], fail())"
    ),
}

# Bodies that raise after the protected block raised. The first two raise only under a
# condition, and the second one has made a copy of the parameter before.
_RAISING_AFTER_PROTECTED: Final[dict[str, str]] = {
    "raise": 'if total == 0:\n    raise TypeError("second")',
    "call_then_raise": 'total = first(item, 0)\nif total == 0:\n    raise TypeError("second")',
    "call": "total = count([make(5)], fail_type())",
}

# Where the exception that leaves the ``try`` is handled.
_PLACEMENTS: Final[dict[str, bool]] = {
    "leaving_function": False,
    "caught_in_function": True,
}

# Calls of the body that raise ``{raised}`` over the exception the body runs for, each with
# what the body owns at the call: nothing, a by-value copy of an argument or a list literal.
_RAISING_OVER_PENDING: Final[dict[str, str]] = {
    "nothing": "total = pick({raised})",
    "argument_copy": "total = first(Item(1), {raised})",
    "list_literal": "total = count([Item(1)], {raised})",
}

# Statements that leave the body after its exception has ended, each with a call that raises
# ``TypeError`` once the body owns a value. A ``return`` returns what its expression gives
# and a ``raise`` raises what its expression constructs.
_EXIT_WITH_A_RAISING_CALL: Final[dict[str, str]] = {
    "return_after_an_argument_copy": "return first(Item(3), fail_type())",
    "return_after_a_list_literal": "return count([Item(3)], fail_type())",
    "raise_after_an_argument_copy": "raise Failure(first(Item(4), fail_type()))",
    "raise_after_a_list_literal": "raise Failure(count([Item(4)], fail_type()))",
    "return_in_a_conditional": "return pick(fail_type()) if total == 0 else pick(2)",
}

# The exception the protected block raises and how many payloads it owns: a user exception
# owns one and a built-in one none.
_PENDING_EXCEPTIONS: Final[dict[str, int]] = {"Failure(1)": 1, 'ValueError("first")': 0}

# Protected blocks that raise from a call, so the ``try`` statement also has a normal path
# and its body is lowered for that path before it is lowered for the exception: the block,
# the exception it raises and how many payloads that exception owns.
_RAISING_CALLS: Final[dict[str, tuple[str, int]]] = {
    "failure": ("total = fail_with(1)", 1),
    "value_error": ("total = fail()", 0),
}

# Bodies with a loop whose target is bound there for the first time and owns what it is
# given: the statements and what ``main`` sees, ``None`` when the exception goes on.
_LOOP_TARGET_BODIES: Final[dict[str, tuple[str, int | None]]] = {
    "over_a_list_literal": (
        "for x in [Item(1), Item(2)]:\n    total = count([x], 0)",
        None,
    ),
    "over_a_variable": (
        "xs: list[Item] = [Item(1), Item(2)]\nfor x in xs:\n    total = count([x], 0)",
        None,
    ),
    "without_a_call": ("for x in [Item(1), Item(2)]:\n    total = total + 1", None),
    "then_a_return": (
        "for x in [Item(1), Item(2)]:\n    total = count([x], 0)\nreturn 5",
        5,
    ),
    "then_a_raise": (
        'for x in [Item(1), Item(2)]:\n    total = count([x], 0)\nraise TypeError("second")',
        -2,
    ),
}

# Bodies with a loop of their own that ``break`` or ``continue`` leaves, so the body goes on
# with the exception it ran for until a later statement or the end of the body. The
# statements, what ``main`` sees (``None``: the exception goes on) and how many payloads the
# body creates.
_INNER_LOOP_BODIES: Final[dict[str, tuple[str, int | None, int]]] = {
    "continue_then_raise": (
        'for x in range(3):\n    total = count([Item(3)], 0)\n    if x == 2:\n        raise TypeError("second")\n    continue',
        -2,
        0,
    ),
    "break_then_the_exception_goes_on": ("for x in range(2):\n    break", None, 0),
    "break_after_a_list_then_the_exception_goes_on": (
        "for x in range(2):\n    break\ntotal = count([Item(3)], 0)",
        None,
        0,
    ),
    "continue_then_the_exception_goes_on": (
        "for x in range(2):\n    continue",
        None,
        0,
    ),
    "break_then_raise": (
        'for x in range(2):\n    break\nraise TypeError("second")',
        -2,
        0,
    ),
    "break_after_a_list_then_raise": (
        'for x in range(2):\n    total = count([Item(3)], 0)\n    break\nraise TypeError("second")',
        -2,
        0,
    ),
    "break_then_return": ("for x in range(2):\n    break\nreturn 5", 5, 0),
    "break_then_raises_a_user_exception": (
        "for x in range(2):\n    break\nraise Failure(8)",
        8,
        1,
    ),
}

# Bodies that make values of their own before a statement leaves the body: the statements,
# what ``main`` sees when the leaving statement runs and how many payloads the body creates.
# A call of the body that raises lets its exception go on before the statement runs.
_LEAVING_BODIES: Final[dict[str, tuple[str, int, int]]] = {
    "raise_after_a_list": (
        'total = count([Item(3)], 0)\nraise TypeError("second")',
        -2,
        0,
    ),
    "raise_after_a_call": ("total = pick(1)\nraise Failure(8)", 8, 1),
    "return_after_a_list": ("total = count([Item(3)], 0)\nreturn 5", 5, 0),
    "return_after_a_call": ("total = first(Item(3), pick(2))\nreturn total", 2, 0),
    "call_raises_over_a_raise": (
        "total = first(Item(3), fail_type())\nraise Failure(8)",
        -2,
        0,
    ),
    "call_raises_a_user_exception": (
        'total = first(Item(3), fail_with(7))\nraise TypeError("second")',
        7,
        1,
    ),
    "if_raises": (
        'total = count([Item(3)], 0)\nif total == 1:\n    raise TypeError("a")\nelse:\n    raise Failure(8)',
        -2,
        0,
    ),
    "else_raises": (
        'total = count([Item(3)], 0)\nif total == 2:\n    raise TypeError("a")\nelse:\n    raise Failure(8)',
        8,
        1,
    ),
    "if_returns": (
        "total = count([Item(3)], 0)\nif total == 1:\n    return 6\nelse:\n    return 7",
        6,
        0,
    ),
    "else_returns": (
        "total = count([Item(3)], 0)\nif total == 2:\n    return 6\nelse:\n    return 7",
        7,
        0,
    ),
}

# Bodies that leave the loop around the try: the statements, what ``exercise`` returns and
# how many times the body runs. ``count([Item(3)], 0)`` is 1.
_LOOP_LEAVING_BODIES: Final[dict[str, tuple[str, int, int]]] = {
    "break_after_a_list": ("total = count([Item(3)], 0)\nbreak", 1, 1),
    "continue_after_a_list": ("total = count([Item(3)], 0)\ncontinue", 1, 3),
    "break_after_a_call_raises": ("total = first(Item(3), fail_type())\nbreak", -2, 1),
}

# A ``main`` for a program that is only compiled.
_UNRUN_MAIN: Final[str] = "def main() -> int64:\n    return 0\n"

# The bare raise in the block of the inner try instead of its handler: the statements of the
# block and what follows them.
_BARE_RAISE_IN_A_BLOCK: Final[dict[str, tuple[str, str]]] = {
    "then_a_finally": ("raise", "finally:\n    total = count([Item(3)], 0)"),
    "after_a_list_then_a_finally": (
        "total = count([Item(3)], 0)\nraise",
        "finally:\n    total = pick(1)",
    ),
    "then_a_bare_except": ("raise", "except:\n    total = 7"),
    "in_a_condition": (
        "if total == 0:\n    raise\ntotal = 3",
        "finally:\n    total = pick(1)",
    ),
}

# A handler that raises the exception it caught again, under a ``finally`` clause. The
# protected block of the inner ``try``, its clause, what ``main`` sees when that exception
# goes on and how many payloads it owns: a user exception has one, a built-in one none.
_RERAISED: Final[dict[str, tuple[str, str, int, int]]] = {
    "user": ("total = count([Item(1), Item(2)], fail_with(1))", "Failure as e", 1, 1),
    "builtin": ("total = count([Item(1), Item(2)], fail())", "ValueError as e", -1, 0),
}

# What the handler does before the ``finally`` clause runs.
_RERAISING_HANDLERS: Final[dict[str, str]] = {
    "raise": "raise",
    "raise_after_a_list": "total = count([Item(3)], 0)\nraise",
    "raise_the_binding": "raise e",
}

# What the ``finally`` clause does with the exception the handler let go on: its statements
# and what ``main`` sees (``None``: the exception goes on).
_RERAISE_FINALLY_BODIES: Final[dict[str, tuple[str, int | None]]] = {
    "lets_it_go_on": ("total = count([Item(4)], 0)", None),
    "raises_another": ('raise TypeError("finally")', -2),
    "returns": ("return 5", 5),
}

# A ``try``/``finally`` in the body of a handler, whose block raises from a call: the block
# and how many payloads the exception it raises owns. In a handler a call used to unwind to
# the cleanup pad of the handler and skip the ``finally``.
_BLOCKS_RAISING_FROM_A_CALL: Final[dict[str, tuple[str, int]]] = {
    "failure": ("total = pick(fail_with(1))", 1),
    "value_error": ("total = pick(fail())", 0),
    "failure_with_a_list": ("total = count([Item(1), Item(2)], fail_with(1))", 1),
    "value_error_with_a_list": ("total = count([Item(1), Item(2)], fail())", 0),
}

# What the ``finally`` body does in a handler: its statement and what ``main`` sees.
_RETURNING_IN_A_HANDLER: Final[dict[str, tuple[str, int]]] = {
    "returns": ("return 5", 5),
    "returns_a_call": ("return pick(1)", 1),
}

# What the ``finally`` body does with a loop around the ``try``: its statement, what
# ``exercise`` returns and how many times the loop runs.
_LEAVING_A_LOOP_IN_A_HANDLER: Final[dict[str, tuple[str, int, int]]] = {
    "break": ("break", 0, 1),
    "continue": ("continue", 0, 2),
}

# What the handler of a ``try`` that sits in the block of another ``try`` raises: its
# statement, what a handler around that ``try`` sees and how many payloads it owns.
_NESTED_HANDLER_RAISES: Final[dict[str, tuple[str, int, int]]] = {
    "failure": ("raise Failure(8)", 8, 1),
    "failure_from_a_call": ("total = count([Item(3)], fail_with(8))", 8, 1),
    "type_error": ('raise TypeError("second")', -2, 0),
    "value_error_from_a_call": ("total = count([Item(3)], fail())", -1, 0),
}

# The exception a handler catches: how it is raised, the clause that catches it and how
# many payloads it owns. A payload is destroyed once when the handler is left.
_OUTER_EXCEPTIONS: Final[dict[str, tuple[str, str, int]]] = {
    "value_error": ('raise ValueError("outer")', "except ValueError:", 0),
    "failure": ("raise Failure(9)", "except Failure:", 1),
}

# A loop in the body of a handler and what ``total`` is when it ends. The loop leaves
# nothing but its own iterations: the handler goes on caught.
_LOOPS_IN_A_HANDLER: Final[dict[str, tuple[str, int]]] = {
    "for_break": ("for i in range(3):\n    total = total + 1\n    break", 1),
    "for_continue": ("for i in range(3):\n    total = total + 1\n    continue", 3),
    "for_break_in_an_if": (
        "for i in range(3):\n    if i == 1:\n        break\n    total = total + 1",
        1,
    ),
    "while_break": ("while True:\n    total = total + 1\n    break", 1),
    "for_without_an_exit": ("for i in range(3):\n    total = total + 1", 3),
}

# A loop exit that leaves the handler: the statement and what ``exercise`` returns. Each
# iteration raises again, so the payload of the caught exception is destroyed per iteration.
_LEAVING_A_HANDLER_FROM_INSIDE: Final[dict[str, tuple[str, int, int]]] = {
    "break": ("break", 1, 1),
    "continue": ("continue", 2, 2),
}


def _lines(statements: str, margin: str) -> list[str]:
    """Return the lines of ``statements`` that hold something, each behind ``margin``."""

    return [margin + line for line in statements.split("\n") if line.strip()]


def _exercise(
    protected: str, body: str, *, caught: bool, takes_item: bool = True
) -> str:
    """Return ``exercise``: ``protected`` in a ``try`` whose ``finally`` body is ``body``.

    With ``caught``, ``exercise`` handles the exceptions of the ``try`` itself and returns
    ``-1`` for a ``ValueError`` and ``-2`` for a ``TypeError``; otherwise they reach ``main``.
    It takes an ``Item`` by value when ``takes_item``, so that the body can copy it again.
    """

    margin = " " * (8 if caught else 4)
    lines = [
        f"def exercise({'item: Item' if takes_item else ''}) -> int64:",
        "    total: int64 = 0",
    ]
    if caught:
        lines.append("    try:")
    lines += [margin + "try:"]
    lines += _lines(protected, margin + "    ")
    lines += [margin + "finally:"]
    lines += _lines(body, margin + "    ")
    if caught:
        lines += [
            "    except ValueError:",
            "        return -1",
            "    except TypeError:",
            "        return -2",
        ]
    lines.append("    return total")
    return "\n" + "\n".join(lines) + "\n"


def _main(expected: int, *, runs: int = 1, call: str = "exercise(item)") -> str:
    """Return a ``main`` that runs ``exercise`` and checks its result, the runs and the values.

    It owns one ``Item``, which has to stay alive, and every other ``Item`` has to have been
    destroyed exactly once. The body of the ``finally`` clause has to have run ``runs`` times.
    """

    return f"""
def main() -> int64:
    global runs
    runs = 0
    result: int64 = 0
    item: Item = Item(3)
    try:
        result = {call}
    except ValueError:
        result = -1
    except TypeError:
        result = -2
    if result != {expected}:
        return 2
    if runs != {runs}:
        return 3
    if audit(1) != 42:
        return 4
    return 42
"""


def _payload_main(expected: int, destroyed: int) -> str:
    """Return a ``main`` that runs ``exercise`` and checks its result, the payloads and the items.

    It returns the tag of a ``Failure`` that reaches it, ``-1`` for a ``ValueError`` and
    ``-2`` for a ``TypeError``.
    Exactly ``destroyed`` payloads have to have been destroyed, none twice or never, and
    every ``Item`` exactly once.
    """

    return f"""
def main() -> int64:
    result: int64 = 0
    try:
        result = exercise()
    except Failure as f:
        result = f.tag
    except ValueError:
        result = -1
    except TypeError:
        result = -2
    if result != {expected}:
        return 2
    if payloads_destroyed != {destroyed} or payloads_destroyed_twice != 0 or payloads_alive != 0:
        return 3
    if audit(0) != 42:
        return 4
    return 42
"""


def _program(declarations: str, exercise: str, main: str) -> str:
    return _TRACKED_ITEM + _CALLEES + _AUDIT + _BUMP + declarations + exercise + main


def _indented(statements: str, depth: int = 1) -> str:
    """Return ``statements`` ``depth`` blocks deeper, without the lines that hold nothing."""

    return "\n".join(_lines(statements, "    " * depth))


def _handler_exercise(handler_body: str, outer: str) -> str:
    """Return ``exercise`` whose handler catches ``outer`` and holds ``handler_body``.

    ``handler_body`` is written relative to the body of ``exercise``. The handler is still
    active while it runs.
    """

    raised, clause, _ = _OUTER_EXCEPTIONS[outer]
    return (
        "def exercise() -> int64:\n"
        "    total: int64 = 0\n"
        "    try:\n"
        f"        {raised}\n"
        f"    {clause}\n"
        f"{_indented(handler_body, 2)}\n"
        "    return total\n"
    )


def _in_a_handler(
    protected: str, body: str, *, under_a_condition: bool, outer: str = "value_error"
) -> str:
    """Return ``exercise`` whose handler holds ``protected`` under ``try``/``finally``.

    With ``under_a_condition`` the ``try`` is in an ``if`` of the handler.
    """

    statement = f"try:\n{_indented(protected)}\nfinally:\n{_indented(body)}"
    if under_a_condition:
        statement = f"if total == 0:\n{_indented(statement)}"
    return _handler_exercise(statement, outer)


def _finally_program(protected: str, body: str, *, caught: bool, expected: int) -> str:
    """Return a program running ``protected`` under ``try``/``finally`` with the body ``body``."""

    return _program(
        "",
        _exercise(protected, _BODY_RUNS + "\n" + body, caught=caught),
        _main(expected),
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


def _assert_refused(test_case: unittest.TestCase, source: str, name: str) -> None:
    with (
        test_case.subTest(shape=name),
        tempfile.TemporaryDirectory() as tmpdir,
        test_case.assertRaisesRegex(CompileError, "unsupported zero-cost"),
    ):
        _ = _compile(source, tmpdir)


class FinallyBodyCleanupTests(unittest.TestCase):
    """A ``finally`` body that runs for an exception destroys every value on its way out."""

    def test_a_call_of_the_body_destroys_what_the_body_made(self) -> None:
        # The protected block raised, so the body runs for that exception. Its own call
        # raises after earlier values of the body were made: they are destroyed, and the
        # exception of the body goes on.
        for placement, caught in _PLACEMENTS.items():
            for body, statements in _RAISING_BODIES.items():
                with self.subTest(placement=placement, body=body):
                    _assert_success(
                        self,
                        _finally_program(
                            _PROTECTED_RAISES, statements, caught=caught, expected=-2
                        ),
                        f"finally_body_raises_{placement}_{body}",
                    )

    def test_a_call_of_the_body_destroys_what_the_protected_block_owned(self) -> None:
        # The protected block stops in the middle of a statement and still owns its
        # temporaries when the body runs. The body raises: those temporaries are destroyed
        # as well, before the locals of the function.
        for placement, caught in _PLACEMENTS.items():
            for protected, block in _PROTECTED_WITH_TEMPORARIES.items():
                for body, statements in _RAISING_AFTER_PROTECTED.items():
                    with self.subTest(
                        placement=placement, protected=protected, body=body
                    ):
                        _assert_success(
                            self,
                            _finally_program(
                                block, statements, caught=caught, expected=-2
                            ),
                            f"finally_body_after_protected_{placement}_{protected}_{body}",
                        )

    def test_a_body_that_raises_after_a_returned_call_leaves_nothing_behind(
        self,
    ) -> None:
        # Nothing raised before the body, so it runs at the end of the protected block.
        for body, statements in _RAISING_BODIES.items():
            with self.subTest(body=body):
                _assert_success(
                    self,
                    _finally_program(
                        "total = first(item, 0)", statements, caught=False, expected=-2
                    ),
                    f"finally_body_raises_after_call_{body}",
                )

    def test_return_in_the_body_destroys_what_the_protected_block_owned(self) -> None:
        # The return of the body replaces the exception of the protected block, whose
        # temporaries are destroyed before the function returns.
        exercise = """
def exercise(item: Item) -> int64:
    total: int64 = 0
    try:
        total = count([Item(1), Item(2)], fail())
    finally:
        total = bump()
        return 5
    return total
"""
        _assert_success(self, _program("", exercise, _main(5)), "finally_body_return")

    def test_break_and_continue_in_the_body_destroy_what_the_protected_block_owned(
        self,
    ) -> None:
        # Either statement leaves the loop or starts its next iteration while the protected
        # block still owns its temporaries. ``break`` ends the loop after the first
        # iteration, ``continue`` runs a second one.
        for leaving, runs in (("break", 1), ("continue", 2)):
            with self.subTest(leaving=leaving):
                exercise = f"""
def exercise(item: Item) -> int64:
    total: int64 = 0
    for i in range(2):
        try:
            total = count([Item(1), Item(2)], fail())
        finally:
            total = bump()
            {leaving}
    return total
"""
                _assert_success(
                    self,
                    _program("", exercise, _main(0, runs=runs)),
                    f"finally_body_{leaving}",
                )

    def test_the_body_runs_once_when_its_call_raises(self) -> None:
        # The exception raised by the body replaces the one the body ran for; it must not
        # start the body again. ``flaky`` raises five times and then returns, so a lowering
        # that re-enters the body ends instead of hanging and fails on the count.
        flaky = """
def flaky() -> int64:
    global runs
    runs = runs + 1
    if runs > 5:
        return 0
    raise TypeError("second")
"""
        for protected, name in (
            ("return fail()", "after_a_return"),
            (_PROTECTED_RAISES, "after_a_raise"),
        ):
            for placement, caught in _PLACEMENTS.items():
                with self.subTest(protected=name, placement=placement):
                    _assert_success(
                        self,
                        _program(
                            flaky,
                            _exercise(
                                protected,
                                "total = flaky()",
                                caught=caught,
                                takes_item=False,
                            ),
                            _main(-2, call="exercise()"),
                        ),
                        f"finally_body_runs_once_{name}_{placement}",
                    )

    def test_the_body_destroys_its_own_values_before_those_of_the_block(self) -> None:
        # ``Tracked`` notes its tag when it is destroyed. The body raised while its argument
        # copy and the value the copy was made from were alive; the protected block had
        # stopped with a copy and a value of its own alive. The four values are destroyed
        # from the newest to the oldest: each copy before the value it was made from, and
        # those of the body before those of the protected block. A value destroyed twice or
        # never would change the sequence as well.
        program = """
order: list[int64] = []

class Tracked:
    tag: int64
    def __init__(self, t: int64):
        self.tag = t
    def __assign__(self, other: cref[Tracked]):
        self.tag = other().tag
    def __del__(self):
        global order
        order.append(self.tag)

def first(a: Tracked, n: int64) -> int64:
    return n

def fail() -> int64:
    raise ValueError("first")

def fail_type() -> int64:
    raise TypeError("second")

def exercise() -> int64:
    total: int64 = 0
    try:
        total = first(Tracked(1), fail())
    finally:
        total = first(Tracked(2), fail_type())
    return total

def main() -> int64:
    result: int64 = 0
    try:
        result = exercise()
    except TypeError:
        result = -2
    if result != -2:
        return 2
    code: int64 = 0
    for tag in order:
        code = code * 10 + tag
    if code != 2211:
        return 3
    return 42
"""
        _assert_success(self, program, "finally_body_destruction_order")

    def test_a_call_that_raises_over_an_exception_destroys_the_pending_payload(
        self,
    ) -> None:
        # A user exception owns a payload, the object its constructor made. A call of the body
        # raises over the exception the body ran for while the body owns values: they are
        # destroyed, then the payload of the pending exception exactly once, and the new
        # exception reaches its handler with its own payload intact. No statement of the body
        # can override an exception. So when nothing above catches what the body raises, the
        # body starts without a catch and the pending exception is caught after the body; in
        # the second placement a clause of the function catches it and the body starts with
        # one.
        for placement, caught in _PLACEMENTS.items():
            # The exception of the protected block, the call of the body that raises over it,
            # the result ``main`` expects and the payloads destroyed.
            for case, (pending, raised, expected, destroyed) in enumerate(
                (
                    ("Failure(1)", "fail_with(7)", 7, 2),
                    ("Failure(1)", "fail_type()", -2, 1),
                    ('ValueError("first")', "fail_with(7)", 7, 1),
                    ('ValueError("first")', "fail_type()", -2, 0),
                )
            ):
                for owns, statements in _RAISING_OVER_PENDING.items():
                    with self.subTest(
                        placement=placement, pending=pending, raised=raised, owns=owns
                    ):
                        _assert_success(
                            self,
                            _program(
                                _TRACKED_FAILURE,
                                _exercise(
                                    f"raise {pending}",
                                    statements.format(raised=raised),
                                    caught=caught,
                                    takes_item=False,
                                ),
                                _payload_main(expected, destroyed),
                            ),
                            f"finally_body_payload_{placement}_{case}_{owns}",
                        )

    def test_what_the_leaving_statement_raises_after_the_exception_ended_goes_on(
        self,
    ) -> None:
        # The statement that leaves the body ends the exception the body ran for first. What
        # its own expression then raises leaves the try statement as well: it must not reach
        # the landing pad that ended the pending exception, which would destroy its payload a
        # second time. The call that raises comes after another call, so the lowerer is in
        # another block by then, or in the branch of a conditional.
        for placement, caught in _PLACEMENTS.items():
            for case, (pending, owned) in enumerate(_PENDING_EXCEPTIONS.items()):
                for owns, statement in _EXIT_WITH_A_RAISING_CALL.items():
                    with self.subTest(
                        placement=placement, pending=pending, statement=owns
                    ):
                        _assert_success(
                            self,
                            _program(
                                _TRACKED_FAILURE,
                                _exercise(
                                    f"raise {pending}",
                                    statement,
                                    caught=caught,
                                    takes_item=False,
                                ),
                                _payload_main(-2, owned),
                            ),
                            f"finally_body_leaves_{placement}_{case}_{owns}",
                        )

    def test_a_loop_exit_that_stays_in_the_body_keeps_its_exception_pending(
        self,
    ) -> None:
        # A break or continue of a loop of the body leaves that loop only, so the body goes
        # on with the exception it ran for. A later statement ends that exception when it
        # leaves the body, or the exception goes on when the body ends. Either way its
        # payload is destroyed exactly once.
        for case, (pending, owned) in enumerate(_PENDING_EXCEPTIONS.items()):
            goes_on = 1 if owned else -1
            for owns, (body, expected, created) in _INNER_LOOP_BODIES.items():
                with self.subTest(pending=pending, body=owns):
                    _assert_success(
                        self,
                        _program(
                            _TRACKED_FAILURE,
                            _exercise(
                                f"raise {pending}",
                                body,
                                caught=False,
                                takes_item=False,
                            ),
                            _payload_main(
                                goes_on if expected is None else expected,
                                owned + created,
                            ),
                        ),
                        f"finally_body_inner_loop_{case}_{owns}",
                    )

    def test_a_loop_target_of_the_body_is_destroyed_when_the_body_runs_for_an_exception(
        self,
    ) -> None:
        # The protected block raises from a call, so the body is lowered for the normal path
        # first. A loop target is registered once per function, there, and that is what puts
        # each value of the target back on the cleanup stack. The copy of the body that runs
        # for the exception has to keep the registration, or every value of the target leaks.
        for raises, (protected, owned) in _RAISING_CALLS.items():
            goes_on = 1 if owned else -1
            for owns, (body, leaves_with) in _LOOP_TARGET_BODIES.items():
                with self.subTest(protected=raises, body=owns):
                    _assert_success(
                        self,
                        _program(
                            _TRACKED_FAILURE,
                            _exercise(protected, body, caught=False, takes_item=False),
                            _payload_main(
                                goes_on if leaves_with is None else leaves_with, owned
                            ),
                        ),
                        f"finally_body_loop_target_{raises}_{owns}",
                    )

    def test_a_body_that_made_values_and_then_leaves_the_try(self) -> None:
        # The body makes values of its own and then leaves the try with raise or return while
        # it runs for an exception of the protected block. That exception has ended by then:
        # its payload is destroyed once and the values of the body once, whether the leaving
        # statement runs or a call of the body raised before it.
        for placement, caught in _PLACEMENTS.items():
            for case, (pending, owned) in enumerate(_PENDING_EXCEPTIONS.items()):
                for owns, (body, expected, raised) in _LEAVING_BODIES.items():
                    with self.subTest(placement=placement, pending=pending, body=owns):
                        _assert_success(
                            self,
                            _program(
                                _TRACKED_FAILURE,
                                _exercise(
                                    f"raise {pending}",
                                    body,
                                    caught=caught,
                                    takes_item=False,
                                ),
                                _payload_main(expected, owned + raised),
                            ),
                            f"finally_body_leaves_try_{placement}_{case}_{owns}",
                        )

    def test_a_body_that_made_values_and_then_leaves_the_loop(self) -> None:
        # The body leaves the loop around the try with break or continue, or a call of the
        # body raises before. Every iteration raises the exception of the protected block
        # again, so its payload is destroyed once per run of the body.
        for case, (pending, owned) in enumerate(_PENDING_EXCEPTIONS.items()):
            for owns, (body, expected, runs) in _LOOP_LEAVING_BODIES.items():
                with self.subTest(pending=pending, body=owns):
                    statements = "\n".join(_lines(body, " " * 12))
                    exercise = f"""
def exercise() -> int64:
    total: int64 = 0
    for i in range(3):
        try:
            raise {pending}
        finally:
{statements}
    return total
"""
                    _assert_success(
                        self,
                        _program(
                            _TRACKED_FAILURE,
                            exercise,
                            _payload_main(expected, owned * runs),
                        ),
                        f"finally_body_leaves_loop_{case}_{owns}",
                    )

    def test_a_bare_raise_in_the_block_of_a_nested_try_is_still_refused(self) -> None:
        # A handler may raise the exception it caught again with a bare raise. In the block
        # of a try nested in that handler the same statement lets a user exception go on
        # without its payload being destroyed, so it is refused there.
        for pending, (protected, clause, _, _) in _RERAISED.items():
            for owns, (block, tail) in _BARE_RAISE_IN_A_BLOCK.items():
                block_lines = "\n".join(_lines(block, " " * 12))
                tail_lines = "\n".join(_lines(tail, " " * 8))
                exercise = f"""
def exercise() -> int64:
    total: int64 = 0
    try:
        {protected}
    except {clause}:
        try:
{block_lines}
{tail_lines}
    return total
"""
                _assert_refused(
                    self,
                    _program(_TRACKED_FAILURE, exercise, _UNRUN_MAIN),
                    f"finally_bare_raise_in_block_{pending}_{owns}",
                )

    def test_a_handler_that_raises_again_under_a_finally_clause(self) -> None:
        # The handler of the inner try raises the exception it caught again, by a bare raise
        # or through its binding, after it made values of its own. Those values are destroyed
        # and the payload goes on with them gone, until the finally clause lets it go on or
        # replaces it.
        for pending, (protected, clause, goes_on, owned) in _RERAISED.items():
            for owns, handler in _RERAISING_HANDLERS.items():
                for does, (body, expected) in _RERAISE_FINALLY_BODIES.items():
                    with self.subTest(pending=pending, handler=owns, body=does):
                        handler_lines = "\n".join(_lines(handler, " " * 12))
                        body_lines = "\n".join(_lines(body, " " * 12))
                        exercise = f"""
def exercise() -> int64:
    total: int64 = 0
    try:
        try:
            {protected}
        except {clause}:
{handler_lines}
        finally:
{body_lines}
    except Failure as f:
        return f.tag
    except ValueError:
        return -1
    except TypeError:
        return -2
    return total
"""
                        _assert_success(
                            self,
                            _program(
                                _TRACKED_FAILURE,
                                exercise,
                                _payload_main(
                                    goes_on if expected is None else expected, owned
                                ),
                            ),
                            f"finally_reraise_{pending}_{owns}_{does}",
                        )

    def test_a_finally_in_a_handler_runs_for_a_call_of_its_block(self) -> None:
        # The try/finally is in the body of a handler. A call of the block used to unwind to
        # the cleanup pad of the handler, which skipped the finally: the exception went on
        # although the body returns. It unwinds to the finally now, and the return ends the
        # exception being handled, whose payload is destroyed once.
        for outer, (_, _, caught) in _OUTER_EXCEPTIONS.items():
            for does, (body, expected) in _RETURNING_IN_A_HANDLER.items():
                for placement, under_a_condition in (
                    ("handler", False),
                    ("if_in_handler", True),
                ):
                    for raises, (block, owned) in _BLOCKS_RAISING_FROM_A_CALL.items():
                        with self.subTest(
                            outer=outer,
                            body=does,
                            placement=placement,
                            protected=raises,
                        ):
                            _assert_success(
                                self,
                                _program(
                                    _TRACKED_FAILURE,
                                    _in_a_handler(
                                        block,
                                        body,
                                        under_a_condition=under_a_condition,
                                        outer=outer,
                                    ),
                                    _payload_main(expected, owned + caught),
                                ),
                                f"finally_in_handler_{outer}_{does}_{placement}_{raises}",
                            )

    def test_a_finally_in_a_handler_runs_before_a_return_of_its_block(self) -> None:
        # The block returns after a call that raised. The try is lowered for that return,
        # with its block in the region of the finally; the call raises into the region and
        # the return of the body replaces what the block was going to return.
        for outer, (_, _, caught) in _OUTER_EXCEPTIONS.items():
            for raises, (block, owned) in _BLOCKS_RAISING_FROM_A_CALL.items():
                with self.subTest(outer=outer, protected=raises):
                    _assert_success(
                        self,
                        _program(
                            _TRACKED_FAILURE,
                            _in_a_handler(
                                f"{block}\nreturn 1",
                                "return 5",
                                under_a_condition=False,
                                outer=outer,
                            ),
                            _payload_main(5, owned + caught),
                        ),
                        f"finally_in_handler_before_return_{outer}_{raises}",
                    )

    def test_a_finally_in_a_handler_runs_for_a_call_of_its_block_in_a_loop(
        self,
    ) -> None:
        # The try is in a loop in the body of a handler and its finally leaves the loop.
        # The call of the block raises into the region of the finally on every iteration
        # that gets there, and break or continue ends the exception being handled there
        # and leaves only the loop: the exception the handler caught stays caught until
        # the handler ends. A block that does not raise runs the body on the normal path.
        blocks = dict(_BLOCKS_RAISING_FROM_A_CALL, nothing=("total = pick(0)", 0))
        for outer, (_, _, caught) in _OUTER_EXCEPTIONS.items():
            for leaves, (body, expected, runs) in _LEAVING_A_LOOP_IN_A_HANDLER.items():
                for raises, (block, owned) in blocks.items():
                    with self.subTest(outer=outer, body=leaves, protected=raises):
                        statement = (
                            f"try:\n{_indented(block)}\nfinally:\n{_indented(body)}"
                        )
                        _assert_success(
                            self,
                            _program(
                                _TRACKED_FAILURE,
                                _handler_exercise(
                                    f"for i in range(2):\n{_indented(statement)}",
                                    outer,
                                ),
                                _payload_main(expected, owned * runs + caught),
                            ),
                            f"finally_in_handler_loop_{outer}_{leaves}_{raises}",
                        )

    def test_a_raise_in_a_handler_nested_in_a_handler_ends_what_it_caught(self) -> None:
        # A try/except in the block of another try, which is in the body of a handler. The
        # handler of the nested try raises a new exception: the exception that handler
        # caught is ended first and its payload destroyed once, and the try around it
        # catches what was raised. The calls of the block were lowered with the consumption
        # of the catch body switched off, which the handler of the nested try must not
        # inherit: its own catch would never be ended and the payload never destroyed.
        for does, (handler, seen, raised) in _NESTED_HANDLER_RAISES.items():
            with self.subTest(handler=does):
                nested = (
                    "try:\n"
                    "    raise Failure(1)\n"
                    "except Failure:\n"
                    f"{_indented(handler)}\n"
                )
                # What the try around the nested one answers, read by the handler around it.
                clauses = "\n".join(
                    (
                        f"try:\n{_indented(nested)}",
                        "except Failure as f:\n    return f.tag",
                        "except ValueError:\n    return -1",
                        "except TypeError:\n    return -2",
                    )
                )
                exercise = _handler_exercise(clauses, "value_error")
                _assert_success(
                    self,
                    _program(
                        _TRACKED_FAILURE, exercise, _payload_main(seen, 1 + raised)
                    ),
                    f"nested_handler_in_a_handler_{does}",
                )

    def test_a_finally_in_a_handler_runs_for_what_a_nested_handler_raises(self) -> None:
        # The try around the nested try is a try/finally in the body of a handler, whose
        # block is lowered with the consumption of the catch body switched off. The handler
        # of the nested try raises: it ends the exception it caught, and what it raises
        # reaches the finally, which returns or leaves the loop in the handler.
        nested_with = _NESTED_HANDLER_RAISES
        for outer, (_, _, caught) in _OUTER_EXCEPTIONS.items():
            for does, (handler, _, raised) in nested_with.items():
                nested = (
                    "try:\n"
                    "    raise Failure(1)\n"
                    "except Failure:\n"
                    f"{_indented(handler)}\n"
                )
                statement = f"try:\n{_indented(nested)}\nfinally:\n    return 5"
                with self.subTest(outer=outer, handler=does, body="return"):
                    _assert_success(
                        self,
                        _program(
                            _TRACKED_FAILURE,
                            _handler_exercise(statement, outer),
                            _payload_main(5, 1 + raised + caught),
                        ),
                        f"finally_in_handler_nested_handler_{outer}_{does}_returns",
                    )
                for leaves, (
                    body,
                    expected,
                    runs,
                ) in _LEAVING_A_LOOP_IN_A_HANDLER.items():
                    with self.subTest(outer=outer, handler=does, body=leaves):
                        statement = (
                            f"try:\n{_indented(nested)}\nfinally:\n{_indented(body)}"
                        )
                        _assert_success(
                            self,
                            _program(
                                _TRACKED_FAILURE,
                                _handler_exercise(
                                    f"for i in range(2):\n{_indented(statement)}", outer
                                ),
                                _payload_main(expected, (1 + raised) * runs + caught),
                            ),
                            f"finally_in_handler_nested_handler_{outer}_{does}_{leaves}",
                        )

    def test_a_loop_exit_in_a_handler_does_not_end_what_it_caught(self) -> None:
        # A loop in the body of a handler with a break or a continue. The statement leaves
        # the loop and stays in the handler: the exception the handler caught is still
        # caught afterwards and its payload is destroyed once, when the handler ends. The
        # loop exit used to end it as well, which destroyed the payload a second time.
        for outer, (_, _, caught) in _OUTER_EXCEPTIONS.items():
            for leaves, (loop, after_loop) in _LOOPS_IN_A_HANDLER.items():
                with self.subTest(outer=outer, loop=leaves):
                    exercise = _handler_exercise(
                        f"{loop}\ntotal = total + count([Item(5)], 0)", outer
                    )
                    _assert_success(
                        self,
                        _program(
                            _TRACKED_FAILURE,
                            exercise,
                            _payload_main(after_loop + 1, caught),
                        ),
                        f"loop_exit_in_a_handler_{outer}_{leaves}",
                    )

    def test_a_loop_exit_that_leaves_a_handler_ends_what_it_caught(self) -> None:
        # The loop is around the try, so a break or a continue in the handler leaves the
        # handler: the exception it caught ends there and its payload is destroyed once
        # per iteration that got there.
        for outer, (raised, clause, caught) in _OUTER_EXCEPTIONS.items():
            for leaves, (
                statement,
                expected,
                runs,
            ) in _LEAVING_A_HANDLER_FROM_INSIDE.items():
                with self.subTest(outer=outer, leaves=leaves):
                    exercise = f"""
def exercise() -> int64:
    total: int64 = 0
    for i in range(2):
        try:
            {raised}
        {clause}
            total = total + 1
            {statement}
    return total
"""
                    _assert_success(
                        self,
                        _program(
                            _TRACKED_FAILURE,
                            exercise,
                            _payload_main(expected, caught * runs),
                        ),
                        f"loop_exit_leaving_a_handler_{outer}_{leaves}",
                    )


if __name__ == "__main__":
    unittest.main()
