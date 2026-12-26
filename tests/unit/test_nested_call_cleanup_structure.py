"""MIR size and cleanup structure of nested calls whose arguments are container literals."""

from __future__ import annotations

import tempfile
import unittest
from collections import Counter
from pathlib import Path
from typing import Final, cast, override

from cyc.codegen.function_codegen_contracts import (
    branch_target_label,
    conditional_branch_labels,
)
from cyc.compiler import compile_file
from cyc.mir.eh import (
    FINALLY_BODY_UNWIND_REGION_NAME,
    MirEHRegion,
    MirInvokeTerminator,
    MirLandingPad,
    MirRethrowTerminator,
)
from cyc.mir.ir import MirFunction, MirInstr, MirModule, MirVar, Opcode
from cyc.profiler import NullCompilerProfiler

__all__: list[str] = ["NestedCallCleanupStructureTests"]

_MIR_AFTER_LOWERING: Final[str] = "mir.after_lowering"
_MAIN: Final[str] = "main"

# ``work`` has no branch variables, so it keeps static cleanup, but its call sits in a finally
# region and the copy of its second argument may raise after the first one was copied.
_REGION_PROGRAM: Final[str] = (
    "finalized: int64 = 0\n"
    "\n"
    "class Item:\n"
    "    value: int64\n"
    "    def __init__(self, v: int64):\n"
    "        self.value = v\n"
    "    def __assign__(self, other: cref[Item]):\n"
    "        if other().value == 7:\n"
    '            raise ValueError("cannot copy")\n'
    "        self.value = other().value\n"
    "    def __del__(self):\n"
    "        pass\n"
    "\n"
    "def pair(a: Item, b: Item) -> int64:\n"
    "    return a.value\n"
    "\n"
    "def work(item: Item) -> int64:\n"
    "    total: int64 = 0\n"
    "    try:\n"
    "        total = pair(item, Item(7))\n"
    "    finally:\n"
    "        global finalized\n"
    "        finalized = finalized + 1\n"
    "    return total\n"
    "\n"
    "def main() -> int64:\n"
    "    return work(Item(3))\n"
)

# The finally body runs for the exception of the protected block. It copies ``Item(7)`` for
# a call whose other argument may raise, so the copy and the value it was made from are alive
# at a call that may unwind.
_FINALLY_BODY_PROGRAM: Final[str] = (
    "class Item:\n"
    "    value: int64\n"
    "    def __init__(self, v: int64):\n"
    "        self.value = v\n"
    "    def __assign__(self, other: cref[Item]):\n"
    "        self.value = other().value\n"
    "    def __del__(self):\n"
    "        pass\n"
    "\n"
    "def first(a: Item, n: int64) -> int64:\n"
    "    return n\n"
    "\n"
    "def pick() -> int64:\n"
    '    raise ValueError("second")\n'
    "\n"
    "def work(item: Item) -> int64:\n"
    "    total: int64 = 0\n"
    "    try:\n"
    '        raise ValueError("first")\n'
    "    finally:\n"
    "        total = first(Item(7), pick())\n"
    "    return total\n"
    "\n"
    "def main() -> int64:\n"
    "    return work(Item(3))\n"
)


class _MirCapture(NullCompilerProfiler):
    """Keep the MIR module that the pipeline reports after lowering."""

    def __init__(self) -> None:
        self.mir: MirModule | None = None

    @override
    def snapshot(
        self,
        name: str,
        obj: object,
        *,
        kind: str,
        meta: dict[str, object] | None = None,
    ) -> None:
        """Keep the MIR module and ignore every other snapshot."""

        if name == _MIR_AFTER_LOWERING:
            self.mir = cast(MirModule, obj)


# The nested calls on the right of an assignment, and the same calls inside a try block.
_PLAIN_STATEMENT: Final[str] = "    total: int64 = EXPR\n"
_IN_TRY_STATEMENT: Final[str] = (
    "    total: int64 = 0\n"
    "    try:\n"
    "        total = EXPR\n"
    "    except ValueError:\n"
    "        total = -1\n"
)

# The same calls where the lowering gives every may-unwind call a landing pad of its own:
# in a try block with ``except`` clauses, also when a ``finally`` region encloses it, and in
# an ``except`` body.
_PAD_PER_CALL_STATEMENTS: Final[dict[str, str]] = {
    "try_block": _IN_TRY_STATEMENT,
    "try_block_in_finally": (
        "    total: int64 = 0\n"
        "    try:\n"
        "        try:\n"
        "            total = EXPR\n"
        "        except ValueError:\n"
        "            total = -1\n"
        "    finally:\n"
        "        total = total + 0\n"
    ),
    "except_body": (
        "    total: int64 = 0\n"
        "    try:\n"
        '        raise ValueError("first")\n'
        "    except ValueError:\n"
        "        total = EXPR\n"
    ),
}


def _nested_program(depth: int) -> str:
    return _nested_body(depth, _PLAIN_STATEMENT)


def _nested_in_try_program(depth: int) -> str:
    return _nested_body(depth, _IN_TRY_STATEMENT)


def _nested_body(depth: int, statement: str) -> str:
    """Return a program whose ``main`` assigns ``depth`` nested calls where ``statement`` says."""

    expression = "g([" * depth + "x" + "])" * depth
    assignment = statement.replace("EXPR", expression)
    return (
        "def g(xs: list[int64]) -> int64:\n"
        "    return xs[0]\n"
        "\n"
        "\n"
        "def main() -> int64:\n"
        "    x: int64 = 3\n"
        f"{assignment}"
        "    return total\n"
    )


# ``main`` holds two class values across calls that take them by reference, so no argument
# snapshot is involved. The calls find ``a`` alive, then ``a`` and ``b``, then ``a``, ``b``
# and ``c``.
_LIVE_VALUES_PROGRAM: Final[str] = """
class Item:
    value: int64
    def __init__(self, v: int64):
        self.value = v
    def __del__(self):
        pass

def make(v: int64) -> Item:
    return Item(v)

def first(a: cref[Item], b: cref[Item], c: cref[Item]) -> int64:
    return a().value

def main() -> int64:
    a: Item = make(1)
    b: Item = make(2)
    total: int64 = first(a, b, a)
    c: Item = make(3)
    total = total + first(a, b, c)
    return total
"""

# The same value is alive at a call in a loop body and at a call after the loop.
_LOOP_PROGRAM: Final[str] = """
class Item:
    value: int64
    def __init__(self, v: int64):
        self.value = v
    def __del__(self):
        pass

def make(v: int64) -> Item:
    return Item(v)

def first(a: cref[Item]) -> int64:
    return a().value

def main() -> int64:
    a: Item = make(1)
    total: int64 = 0
    i: int64 = 0
    while i < 3:
        total = total + first(a)
        i = i + 1
    total = total + first(a)
    return total
"""

# A tuple is alive at both calls.
_TUPLE_PROGRAM: Final[str] = """
class Item:
    value: int64
    def __init__(self, v: int64):
        self.value = v
    def __del__(self):
        pass

def make(v: int64) -> Item:
    return Item(v)

def first(a: cref[Item], t: tuple[Item, int64]) -> int64:
    return a().value

def main() -> int64:
    a: Item = make(1)
    t: tuple[Item, int64] = (make(2), 3)
    total: int64 = first(a, t)
    total = total + first(a, t)
    return total
"""

# Two functions lowered one after the other that each keep lists alive across calls that may
# raise: ``inner`` one list and then two, ``main`` one list.
_TWO_FUNCTIONS_PROGRAM: Final[str] = """
def pick(xs: list[int64]) -> int64:
    return xs[0]

def inner() -> int64:
    xs: list[int64] = [1]
    ys: list[int64] = [2, 3]
    total: int64 = pick(xs)
    total = total + pick(ys)
    return total

def main() -> int64:
    xs: list[int64] = [1]
    total: int64 = inner()
    total = total + inner()
    return total
"""


def _lower_module(program: str, tmpdir: str) -> MirModule:
    """Lower ``program`` and return the MIR module."""

    source = Path(tmpdir) / "main.cy"
    _ = source.write_text(program, encoding="utf-8")
    capture = _MirCapture()
    _ = compile_file(str(source), search_paths=[tmpdir], compiled={}, profiler=capture)
    module = capture.mir
    assert module is not None
    return module


def _lower_function(program: str, name: str, tmpdir: str) -> MirFunction:
    """Lower ``program`` and return the MIR of the function declared as ``name``.

    The MIR name of a function with typed parameters carries their types after ``__``.
    """

    return _named_function(_lower_module(program, tmpdir), name)


def _named_function(module: MirModule, name: str) -> MirFunction:
    """Return the function of ``module`` declared as ``name``, without its parameter types."""

    return next(
        function
        for function in module.functions
        if function.name.split("__")[0] == name
    )


def _lower_main(program: str, tmpdir: str) -> MirFunction:
    """Lower ``program`` and return the MIR of its ``main`` function."""

    return _lower_function(program, _MAIN, tmpdir)


def _instructions(function: MirFunction) -> int:
    return sum(
        len(block.instructions) + (block.terminator is not None)
        for block in function.blocks.values()
    )


def _flag_loads(function: MirFunction, slot_name_part: str) -> int:
    """Count the cleanup tests of the initialization flag of slots named ``slot_name_part``."""

    loads = 0
    for block in function.blocks.values():
        for instruction in block.instructions:
            if (
                not isinstance(instruction, MirInstr)
                or instruction.opcode is not Opcode.LOAD
            ):
                continue
            source = instruction.lhs.value if instruction.lhs is not None else None
            if (
                isinstance(source, MirVar)
                and slot_name_part in source.name
                and "_initialized" in source.name
            ):
                loads += 1
    return loads


def _cleanup_pads(function: MirFunction) -> Counter[str]:
    """Count the may-unwind calls of ``function`` per cleanup landing pad they unwind to.

    The landing pads of exception regions are left out: every call of a region unwinds to
    the pad of the region by construction.
    """

    pads = {
        label
        for label, pad in function.landing_blocks.items()
        if isinstance(pad, MirLandingPad) and pad.cleanup
    } - {
        region.landing_pad.label
        for region in function.eh_regions
        if isinstance(region, MirEHRegion)
    }
    return Counter(
        terminator.unwind_label
        for block in function.blocks.values()
        if isinstance(terminator := block.terminator, MirInvokeTerminator)
        and terminator.unwind_label in pads
    )


def _branch_targets(terminator: MirInstr) -> tuple[str, ...]:
    """Return the blocks a branch goes to, one way or both; none for any other instruction."""

    if terminator.opcode is Opcode.BR:
        return (branch_target_label(terminator),)
    if terminator.opcode is Opcode.BR_COND:
        return conditional_branch_labels(terminator)
    return ()


def _continued_pads(function: MirFunction) -> dict[str, str]:
    """Return, per cleanup landing pad, the earlier pad whose body it continues into.

    A call site that owns what an earlier pad releases plus newer values gets a pad that
    releases only the newer values and then branches into the body of the earlier pad, the
    block named after it with ``_body``. The branches of a pad are followed up to the body of
    the next pad and no further, so the result holds one link of the chain per pad. The pads
    left out of it continue into no other pad and end the exception themselves.
    """

    labels = set(_cleanup_pads(function))
    bodies = {f"{label}_body": label for label in labels}
    continued: dict[str, str] = {}
    for label in labels:
        reached: set[str] = set()
        pending = [label]
        while pending:
            current = pending.pop()
            if current in reached:
                continue
            reached.add(current)
            terminator = function.blocks[current].terminator
            if not isinstance(terminator, MirInstr):
                continue
            for target in _branch_targets(terminator):
                if target in bodies and bodies[target] != label:
                    continued[label] = bodies[target]
                else:
                    pending.append(target)
    return continued


def _pads_that_end_the_exception(function: MirFunction) -> set[str]:
    """Return the cleanup landing pads that continue into no other pad."""

    continued = _continued_pads(function)
    return set(_cleanup_pads(function)) - set(continued)


def _pad_label(level: int) -> str:
    """Return the label of the pad lowered ``level`` pads after the first one of a function."""

    if level == 0:
        return "call_exception_cleanup"
    return f"call_exception_cleanup_{level}"


class NestedCallCleanupStructureTests(unittest.TestCase):
    """Check what the cleanup of nested container-literal arguments guards and how large it is."""

    def test_cleanup_skips_argument_snapshots_once_released(self) -> None:
        # A by-value class argument is copied into a snapshot that the callee owns once the
        # call is made. Its guard is live only until then, and no may-unwind call happens in
        # between here, so no cleanup in the function may test it.
        for depth in (1, 2, 4, 8):
            with self.subTest(depth=depth), tempfile.TemporaryDirectory() as tmpdir:
                main = _lower_main(_nested_program(depth), tmpdir)
                self.assertEqual(_flag_loads(main, "_arg_snap"), 0)

    def test_cleanup_keeps_argument_snapshots_inside_a_finally_region(self) -> None:
        # Inside a finally region the calls share the landing pad of the region, emitted when
        # the region ends. That pad also serves the calls made before the first argument's
        # snapshot is released, such as the copy of the second argument, so it still has to
        # test the first guard.
        with tempfile.TemporaryDirectory() as tmpdir:
            work = _lower_function(_REGION_PROGRAM, "work", tmpdir)
        self.assertGreaterEqual(_flag_loads(work, "_arg_snap"), 1)

    def test_call_sites_with_the_same_live_literals_share_one_landing_pad(self) -> None:
        # A literal is registered before its elements are lowered, so a pad has to release
        # every literal alive at the calls it serves. Call sites that have the same literals
        # alive need the same destruction and share one pad. Of nested calls ``depth`` levels
        # deep that leaves one pad per level. The pad of level ``k`` releases only the literal
        # of that level and continues into the pad of the level below it, which releases the
        # rest, so cleanup tests add up to ``2 * depth``: one per literal here and one per
        # literal at function exit. A pad per level that released every literal around it
        # needed ``depth * (depth + 3) // 2`` of them, and a pad per call site about
        # ``4 * depth ** 2``.
        for depth in (1, 2, 4, 8):
            with self.subTest(depth=depth), tempfile.TemporaryDirectory() as tmpdir:
                main = _lower_main(_nested_program(depth), tmpdir)
                self.assertEqual(len(_cleanup_pads(main)), depth)
                self.assertEqual(_flag_loads(main, "list_lit"), 2 * depth)

    def test_the_pads_of_nested_calls_form_one_chain(self) -> None:
        # The pad of each level continues into the pad of the level inside it, down to the
        # first pad, which ends the exception once for all of them. The calls of ``main`` sit
        # in an exception region, where that pad rethrows; the pads of ``inner`` resume.
        for depth in (2, 4, 8):
            with self.subTest(depth=depth), tempfile.TemporaryDirectory() as tmpdir:
                main = _lower_main(_nested_program(depth), tmpdir)
                self.assertEqual(
                    _continued_pads(main),
                    {
                        _pad_label(level): _pad_label(level - 1)
                        for level in range(1, depth)
                    },
                )
                self.assertEqual(_pads_that_end_the_exception(main), {_pad_label(0)})
        with tempfile.TemporaryDirectory() as tmpdir:
            inner = _lower_function(_TWO_FUNCTIONS_PROGRAM, "inner", tmpdir)
        self.assertEqual(
            _continued_pads(inner),
            {"function_cleanup_landing_1": "function_cleanup_landing"},
        )
        self.assertEqual(
            _pads_that_end_the_exception(inner), {"function_cleanup_landing"}
        )

    def test_function_size_grows_linearly_with_the_nesting_depth(self) -> None:
        # The normal path grows linearly, and so does the cleanup: every pad releases the one
        # literal of its level, a test of five instructions, and branches into the pad below.
        # A pad per level that released every literal around it took ``depth * (depth + 1) // 2``
        # such tests, 2.5 instructions per level squared.
        for depth in (4, 8, 16):
            with self.subTest(depth=depth), tempfile.TemporaryDirectory() as tmpdir:
                size = _instructions(_lower_main(_nested_program(depth), tmpdir))
                self.assertLessEqual(size, 32 * depth + 40)
                self.assertGreaterEqual(size, 30 * depth)

    def test_a_pad_serves_the_calls_that_find_the_same_values_alive(self) -> None:
        # ``make(2)`` finds ``a`` alive. The first ``first`` call finds ``a`` and ``b`` alive,
        # and so does ``make(3)``, which therefore unwinds to the same pad. The last call
        # finds ``c`` alive too and gets a pad of its own, which releases ``c`` and continues
        # into the pad that releases ``b``, which continues into the pad that releases ``a``.
        with tempfile.TemporaryDirectory() as tmpdir:
            main = _lower_main(_LIVE_VALUES_PROGRAM, tmpdir)
        self.assertEqual(sorted(_cleanup_pads(main).values()), [1, 1, 2])
        self.assertEqual(
            _continued_pads(main),
            {
                "call_exception_cleanup_1": "call_exception_cleanup",
                "call_exception_cleanup_2": "call_exception_cleanup_1",
            },
        )

    def test_a_pad_serves_calls_lowered_after_the_loop_it_was_made_in(self) -> None:
        # The call in the loop body and the call after the loop find the same value alive.
        # Lowering order is not execution order, but a pad only depends on the values alive
        # at the call, so both calls share it.
        with tempfile.TemporaryDirectory() as tmpdir:
            main = _lower_main(_LOOP_PROGRAM, tmpdir)
        self.assertEqual(sorted(_cleanup_pads(main).values()), [2])

    def test_a_live_tuple_keeps_one_pad_per_call_site(self) -> None:
        # Only class values are described when a pad is recorded. While a tuple is alive no
        # pad can serve another call: the two ``first`` calls find the same values alive and
        # still get a pad each. Each releases the tuple itself and continues into the pad made
        # when only ``a`` was alive, which releases ``a``.
        with tempfile.TemporaryDirectory() as tmpdir:
            main = _lower_main(_TUPLE_PROGRAM, tmpdir)
        self.assertEqual(sorted(_cleanup_pads(main).values()), [1, 1, 1])
        self.assertEqual(
            _continued_pads(main),
            {
                "call_exception_cleanup_1": "call_exception_cleanup",
                "call_exception_cleanup_2": "call_exception_cleanup",
            },
        )

    def test_each_function_keeps_the_landing_pads_of_its_own_calls(self) -> None:
        # ``inner`` shares one pad between the calls that find one list alive and another
        # between those that find two; ``main`` shares one pad between its four such calls.
        # Every call unwinds to a landing pad of its own function: a pad is offered to the
        # call sites of the function it was lowered in only.
        with tempfile.TemporaryDirectory() as tmpdir:
            module = _lower_module(_TWO_FUNCTIONS_PROGRAM, tmpdir)
        for function in module.functions:
            for block in function.blocks.values():
                if isinstance(terminator := block.terminator, MirInvokeTerminator):
                    self.assertIn(
                        terminator.unwind_label,
                        function.landing_blocks,
                        function.name,
                    )
        self.assertEqual(
            sorted(_cleanup_pads(_named_function(module, "inner")).values()), [3, 7]
        )
        self.assertEqual(
            sorted(_cleanup_pads(_named_function(module, "main")).values()), [4]
        )

    def test_calls_inside_a_try_block_share_pads(self) -> None:
        # Inside a try block each pad releases the compiler temporaries alive at its calls,
        # and calls that find the same temporaries alive share one, as outside every region.
        for depth in (1, 2, 4):
            with self.subTest(depth=depth), tempfile.TemporaryDirectory() as tmpdir:
                main = _lower_main(_nested_in_try_program(depth), tmpdir)
                pads = _cleanup_pads(main)
                self.assertEqual(len(pads), depth)
                self.assertGreaterEqual(sum(pads.values()), 4 * depth)

    def test_calls_with_a_pad_of_their_own_skip_released_snapshots(self) -> None:
        # A snapshot released by a call is owned by the callee, and the cleanup of every call
        # lowered after that point is emitted after the release. Where each call has a landing
        # pad of its own, the cleanup skips the snapshot from there on. A pad that is filled
        # in later, the cleanup of the enclosing finally included, only runs after the pad of
        # the call has released what was still owned. So these placements clean up no more
        # than a statement outside every exception region.
        for placement, statement in _PAD_PER_CALL_STATEMENTS.items():
            for depth in (1, 2, 4):
                with (
                    self.subTest(placement=placement, depth=depth),
                    tempfile.TemporaryDirectory() as tmpdir,
                ):
                    main = _lower_main(_nested_body(depth, statement), tmpdir)
                    self.assertEqual(len(_cleanup_pads(main)), depth)
                    self.assertEqual(_flag_loads(main, "_arg_snap"), 0)
                    self.assertEqual(_flag_loads(main, "list_lit"), 2 * depth)
                    # Each pad releases the literal of its level and continues into an earlier
                    # one, whatever exception region encloses the calls.
                    self.assertEqual(len(_continued_pads(main)), depth - 1)
                    self.assertEqual(len(_pads_that_end_the_exception(main)), 1)

    def test_calls_in_a_finally_body_clean_up_before_its_landing_pad(self) -> None:
        # A finally body that runs for an exception raises into a landing pad of its own,
        # which ends that exception and destroys nothing the body owns. A call of the body
        # that finds a value alive therefore unwinds to a pad that destroys the values alive
        # first and then continues to that landing pad. ``pick`` finds the copy made for the
        # call and the value it was made from alive. The copy call of ``Item`` and the call
        # of ``first`` both find one value alive, the value and the copy respectively, and
        # share a pad. The pad of ``pick`` releases the copy and continues into that pad,
        # so one rethrow to the landing pad of the body serves both.
        with tempfile.TemporaryDirectory() as tmpdir:
            work = _lower_function(_FINALLY_BODY_PROGRAM, "work", tmpdir)
        body_pads = [
            region.landing_pad.label
            for region in work.eh_regions
            if isinstance(region, MirEHRegion)
            and region.name == FINALLY_BODY_UNWIND_REGION_NAME
        ]
        self.assertEqual(len(body_pads), 1)
        cleanup_pads = _cleanup_pads(work)
        self.assertEqual(sorted(cleanup_pads.values()), [1, 2])
        self.assertEqual(
            _continued_pads(work),
            {"call_exception_cleanup_1": "call_exception_cleanup"},
        )
        rethrowing_to_body = [
            block
            for block in work.blocks.values()
            if isinstance(terminator := block.terminator, MirRethrowTerminator)
            and terminator.unwind_label == body_pads[0]
        ]
        self.assertEqual(len(rethrowing_to_body), 1)


if __name__ == "__main__":
    unittest.main()
