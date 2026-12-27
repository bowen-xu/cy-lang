"""Cleanup landing pads that continue into an earlier one destroy every value exactly once."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from string import Template
from typing import Final

from cyc.compiler import compile_file
from tests.integration.lljit_execution_helpers import (
    InProcessRunResult,
    run_linked_main_result,
)

__all__: list[str] = ["CleanupLandingPadChainTests"]

_SUCCESS: Final[int] = 42
_DEPTH: Final[int] = 4
# Every call returns the first element of its literal, so the leaf comes out on top.
_RETURNED: Final[int] = 3
# What ``total`` holds in each placement when the nested calls raised before assigning to it.
_LEFT_AS: Final[dict[str, int]] = {
    "try_block": -1,
    "except_body": -1,
    "finally_body": 0,
    "called_function": -1,
}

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
"""

# Calls run innermost first, so ``raise_at_call`` selects the nesting level that raises.
_G: Final[Template] = Template(
    """
calls: int64 = 0
raise_at_call: int64 = 0

def g(xs: list[Item]) -> Item:
    global calls
    calls = calls + 1
    if calls == raise_at_call:
        raise $raised
    return xs[0]
"""
)

_INSPECT: Final[str] = """
def inspect(value: int64, expected_value: int64) -> int64:
    if value != expected_value:
        return 2
    return 0
"""

_AUDIT: Final[str] = """
def audit() -> int64:
    leaked: int64 = 0
    for is_alive in alive:
        if is_alive:
            leaked = leaked + 1
    if leaked == 0 and destroyed_twice == 0 and created == destroyed:
        return 42
    return 4
"""

# ``main`` audits once ``run`` has returned and nothing it made is owned any more. The
# handlers of ``run`` count themselves, so that each exception is seen to be handled once;
# ``inspect`` only tells whether the nested calls left the value they should.
_MAIN: Final[Template] = Template(
    """
def main() -> int64:
    global raise_at_call
    raise_at_call = $raise_at
    code: int64 = run()
    if code != 0:
        return code
    if calls != $expected_calls:
        return 3
    if handled != $expected_handled:
        return 5
    return audit()
"""
)

# Where the nested calls are lowered. Each call finds the literals around it alive, so every
# call site has a landing pad of its own: one chain of pads per placement. The result of the
# nested calls goes to a variable that is new at that point: a call result assigned over
# another value is not released until the function ends.
_RUN_FUNCTIONS: Final[dict[str, str]] = {
    # Every pad begins a catch and releases the literal of its level; the first one rethrows
    # into the handler of the block.
    "try_block": """
def run() -> int64:
    x = Item(3)
    try:
        total = $nested
    except ValueError:
        global handled
        handled = handled + 1
        total = Item(-1)
    return inspect(total.value, $expected_value)
""",
    # The first pad rethrows into the handler of the except body.
    "except_body": """
def run() -> int64:
    x = Item(3)
    try:
        raise ValueError("first")
    except ValueError:
        try:
            total = $nested
        except ValueError:
            global handled
            handled = handled + 1
            total = Item(-1)
    return inspect(total.value, $expected_value)
""",
    # The body runs for a pending exception. What its calls leave behind is destroyed by the
    # chain when a call raises and on the way out when none does. The exception that leaves
    # the body, the pending one or the new one, reaches the handler around the statement.
    "finally_body": """
def run() -> int64:
    x = Item(3)
    outcome: int64 = 0
    code: int64 = 0
    try:
        try:
            raise ValueError("first")
        finally:
            made = $nested
            code = inspect(made.value, $expected_value)
        outcome = 1
    except ValueError:
        global handled
        handled = handled + 1
        outcome = 2
    if outcome != 2:
        return 7
    return code
""",
    # ``build`` has no branch of its own, so its pads destroy whole lists and resume the
    # exception, which the handler of ``run`` receives.
    "called_function": """
def build() -> Item:
    x = Item(3)
    total = $nested
    return total

def run() -> int64:
    try:
        total = build()
    except ValueError:
        global handled
        handled = handled + 1
        total = Item(-1)
    return inspect(total.value, $expected_value)
""",
}

# The finally body runs for a user exception and its nested calls raise another one. The
# handler around the statement tells the two apart by the tag of the one that reaches it.
_PAYLOAD_RUN: Final[Template] = Template(
    """
def run() -> int64:
    x = Item(3)
    code: int64 = 0
    try:
        try:
            raise Failure(1)
        finally:
            made = $nested
            code = inspect(made.value, $expected_value)
    except Failure as f:
        if f.tag != $expected_tag:
            return 7
        return code
    return 8
"""
)

_PAYLOAD_MAIN: Final[Template] = Template(
    """
def main() -> int64:
    global raise_at_call
    raise_at_call = $raise_at
    code: int64 = run()
    if code != 0:
        return code
    if calls != $expected_calls:
        return 3
    if payloads_destroyed != $expected_payloads:
        return 5
    if payloads_destroyed_twice != 0 or payloads_alive != 0:
        return 6
    return audit()
"""
)


def _nested(depth: int) -> str:
    """Return ``g([g([… g([x, Item(7)]) …]), Item(7)])`` with ``depth`` calls."""

    expression = "x"
    for _ in range(depth):
        expression = f"g([{expression}, Item(7)])"
    return expression


def _expected(placement: str, raise_at_call: int) -> tuple[int, int]:
    """Return the value and the number of calls a placement ends with for ``raise_at_call``."""

    if raise_at_call == 0:
        return _RETURNED, _DEPTH
    return _LEFT_AS[placement], raise_at_call


def _expected_handled(placement: str, raise_at_call: int) -> int:
    """Return how many handlers a placement runs for ``raise_at_call``."""

    if placement == "finally_body":
        # The handler around the statement, once for the exception that leaves the body.
        return 1
    return 1 if raise_at_call else 0


def _program(placement: str, raise_at_call: int) -> str:
    """Return a program that lowers ``_DEPTH`` nested calls where ``placement`` says."""

    expected_value, expected_calls = _expected(placement, raise_at_call)
    run_functions = Template(_RUN_FUNCTIONS[placement]).substitute(
        nested=_nested(_DEPTH),
        expected_value=expected_value,
    )
    main = _MAIN.substitute(
        raise_at=raise_at_call,
        expected_calls=expected_calls,
        expected_handled=_expected_handled(placement, raise_at_call),
    )
    return (
        _TRACKED_ITEM
        + _G.substitute(raised='ValueError("boom")')
        + "handled: int64 = 0\n"
        + _INSPECT
        + _AUDIT
        + run_functions
        + main
    )


def _payload_program(raise_at_call: int) -> str:
    """Return a program whose finally body lowers ``_DEPTH`` nested calls over an exception.

    With ``raise_at_call`` 0 the body completes and the exception it ran for goes on;
    otherwise one of its calls raises another user exception over it.
    """

    run = _PAYLOAD_RUN.substitute(
        nested=_nested(_DEPTH),
        expected_value=_RETURNED if raise_at_call == 0 else 0,
        expected_tag=1 if raise_at_call == 0 else 7,
    )
    main = _PAYLOAD_MAIN.substitute(
        raise_at=raise_at_call,
        expected_calls=raise_at_call or _DEPTH,
        expected_payloads=1 if raise_at_call == 0 else 2,
    )
    return (
        _TRACKED_ITEM
        + _TRACKED_FAILURE
        + _G.substitute(raised="Failure(7)")
        + _INSPECT
        + _AUDIT
        + run
        + main
    )


def _compile(source: str, tmpdir: str, *, debug_info: bool = False) -> str:
    source_path = Path(tmpdir) / "case.cy"
    _ = source_path.write_text(source, encoding="utf-8")
    return compile_file(
        str(source_path),
        search_paths=[tmpdir],
        compiled={},
        debug_info=debug_info,
    )


def _run(ir: str, module_name: str, opt_level: int) -> InProcessRunResult:
    """Run the ``main`` of a linked module under LLJIT, capturing what it prints."""

    return run_linked_main_result(ir, module_name=module_name, opt_level=opt_level)


class CleanupLandingPadChainTests(unittest.TestCase):
    """Landing pads that share their destruction clean up once on every exit path."""

    def test_every_placement_cleans_up_once_wherever_the_call_raises(self) -> None:
        # A call site that owns what an earlier pad releases plus newer values gets a pad that
        # releases only the newer values and continues into the earlier pad. The exception is
        # handed on through a slot, so the catch that the pad it entered began is the one that
        # is ended, and the handler runs exactly once.
        for placement in _RUN_FUNCTIONS:
            for raise_at_call in (0, 1, _DEPTH // 2, _DEPTH):
                with tempfile.TemporaryDirectory() as tmpdir:
                    ir = _compile(_program(placement, raise_at_call), tmpdir)
                for opt_level in (0, 2):
                    with self.subTest(
                        placement=placement,
                        raise_at_call=raise_at_call,
                        opt_level=opt_level,
                    ):
                        result = _run(
                            ir,
                            f"chain_{placement}_{raise_at_call}_o{opt_level}",
                            opt_level,
                        )
                        self.assertEqual(result.returncode, _SUCCESS, result.stderr)

    def test_a_chain_in_a_finally_body_ends_the_exception_it_ran_for(self) -> None:
        # The body runs for a user exception, whose payload is a value, and its nested calls
        # raise another one. The chain of the body destroys the literals of the body; the pad
        # it continues into ends the pending exception and with it its payload once, and the
        # new exception reaches its handler with its own payload intact.
        for raise_at_call in (0, 1, _DEPTH // 2, _DEPTH):
            with tempfile.TemporaryDirectory() as tmpdir:
                ir = _compile(_payload_program(raise_at_call), tmpdir)
            for opt_level in (0, 2):
                with self.subTest(raise_at_call=raise_at_call, opt_level=opt_level):
                    result = _run(
                        ir, f"chain_payload_{raise_at_call}_o{opt_level}", opt_level
                    )
                    self.assertEqual(result.returncode, _SUCCESS, result.stderr)

    def test_the_chain_also_runs_in_a_build_with_debug_info(self) -> None:
        # The destruction a body shares keeps the location of the pad it was emitted for.
        with tempfile.TemporaryDirectory() as tmpdir:
            plain_ir = _compile(_program("try_block", _DEPTH), tmpdir)
            debug_ir = _compile(_program("try_block", _DEPTH), tmpdir, debug_info=True)
        self.assertNotEqual(plain_ir, debug_ir)
        for opt_level in (0, 2):
            with self.subTest(opt_level=opt_level):
                result = _run(debug_ir, f"chain_debug_o{opt_level}", opt_level)
                self.assertEqual(result.returncode, _SUCCESS, result.stderr)


if __name__ == "__main__":
    unittest.main()
