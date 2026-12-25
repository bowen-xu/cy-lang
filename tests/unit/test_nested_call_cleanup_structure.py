"""MIR size and cleanup structure of nested calls whose arguments are container literals."""

from __future__ import annotations

import tempfile
import unittest
from itertools import pairwise
from pathlib import Path
from typing import Final, cast, override

from cyc.compiler import compile_file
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


def _nested_program(depth: int) -> str:
    return (
        "def g(xs: list[int64]) -> int64:\n"
        "    return xs[0]\n"
        "\n"
        "\n"
        "def main() -> int64:\n"
        "    x: int64 = 3\n"
        f"    total: int64 = {'g([' * depth}x{'])' * depth}\n"
        "    return total\n"
    )


def _lower_function(program: str, name: str, tmpdir: str) -> MirFunction:
    """Lower ``program`` and return the MIR of the function declared as ``name``.

    The MIR name of a function with typed parameters carries their types after ``__``.
    """

    source = Path(tmpdir) / "main.cy"
    _ = source.write_text(program, encoding="utf-8")
    capture = _MirCapture()
    _ = compile_file(str(source), search_paths=[tmpdir], compiled={}, profiler=capture)
    module = capture.mir
    assert module is not None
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

    def test_cleanup_keeps_argument_snapshots_inside_exception_regions(self) -> None:
        # Inside a try region the calls share one landing pad, emitted when the region ends.
        # That pad also serves the calls made before the first argument's snapshot is released,
        # such as the copy of the second argument, so it still has to test the first guard.
        with tempfile.TemporaryDirectory() as tmpdir:
            work = _lower_function(_REGION_PROGRAM, "work", tmpdir)
        self.assertGreaterEqual(_flag_loads(work, "_arg_snap"), 1)

    def test_cleanup_tests_only_the_literals_alive_at_each_call(self) -> None:
        # A literal is registered before its elements are lowered, so every may-unwind call
        # made while it is alive gets a landing pad that releases it. The ``__reserve__`` of
        # level ``k`` and the ``__init__`` of the next level's literal see ``k`` literals
        # (``depth ** 2`` tests), and the ``append``, argument copy and call of every level
        # run once all literals exist (``3 * depth ** 2``), plus one test per literal at
        # function exit. That quadratic cleanup cost is what remains for nested owned
        # temporaries. A cleanup that also tests released snapshots, or anything else that
        # is not alive at the call, ends above the bound.
        for depth in (1, 2, 4, 8):
            with self.subTest(depth=depth), tempfile.TemporaryDirectory() as tmpdir:
                main = _lower_main(_nested_program(depth), tmpdir)
                tests = _flag_loads(main, "list_lit")
                self.assertGreaterEqual(tests, 4 * depth)
                self.assertLessEqual(tests, 4 * depth * depth + depth)

    def test_function_size_grows_no_faster_than_the_cleanup_it_must_emit(self) -> None:
        # The normal path grows linearly and the cleanup quadratically, so doubling the
        # depth at most quadruples the function.
        sizes: list[int] = []
        for depth in (4, 8, 16):
            with tempfile.TemporaryDirectory() as tmpdir:
                sizes.append(_instructions(_lower_main(_nested_program(depth), tmpdir)))
        for shallow, deep in pairwise(sizes):
            self.assertLessEqual(deep, 4 * shallow)


if __name__ == "__main__":
    unittest.main()
