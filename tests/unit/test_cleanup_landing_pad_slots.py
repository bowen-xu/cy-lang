"""The exception slots through which cleanup landing pads share their destruction in LLVM IR."""

from __future__ import annotations

import re
import tempfile
import unittest
from pathlib import Path
from typing import Final

from cyc.compiler import compile_file

__all__: list[str] = ["CleanupLandingPadSlotTests"]

_LANDING_PAD_VALUE_SLOT: Final[str] = "cleanup_landing_pad_slot"
_CAUGHT_EXCEPTION_SLOT: Final[str] = "cleanup_caught_exception_slot"
_LANDING_PAD_VALUE_ALLOCA: Final[str] = (
    f"%{_LANDING_PAD_VALUE_SLOT} = alloca {{ ptr, i32 }}, align 8"
)
_CAUGHT_EXCEPTION_ALLOCA: Final[str] = (
    f"%{_CAUGHT_EXCEPTION_SLOT} = alloca ptr, align 8"
)

# ``inner`` keeps ``xs`` alive across its first call and both lists across its second. The pad
# of the second call releases ``ys`` and continues into the pad of the first, which releases
# ``xs`` and resumes the exception.
_RESUME_CHAIN_PROGRAM: Final[str] = """
def pick(xs: list[int64]) -> int64:
    return xs[0]

def inner() -> int64:
    xs: list[int64] = [1]
    ys: list[int64] = [2, 3]
    total: int64 = pick(xs)
    total = total + pick(ys)
    return total

def main() -> int64:
    total: int64 = inner()
    return total
"""

# The nested calls sit in a try block of ``main``, where every call has a pad of its own. Each
# pad begins a catch, releases the literal of its level and continues into the pad inside it;
# the first pad rethrows for all of them.
_RETHROW_CHAIN_PROGRAM: Final[str] = """
def g(xs: list[int64]) -> int64:
    return xs[0]

def main() -> int64:
    x: int64 = 3
    total: int64 = 0
    try:
        total = g([g([g([x])])])
    except ValueError:
        total = -1
    return total
"""

# Both calls of ``one`` find the same list alive and unwind to one pad, which ends the
# exception where it lands.
_ONE_PAD_PROGRAM: Final[str] = """
def pick(xs: list[int64]) -> int64:
    return xs[0]

def one() -> int64:
    xs: list[int64] = [1]
    total: int64 = pick(xs)
    total = total + pick(xs)
    return total

def main() -> int64:
    total: int64 = one()
    return total
"""


def _instructions(program: str, name: str, tmpdir: str) -> list[str]:
    """Return the entries of the LLVM IR of the function ``name``, without debug metadata.

    Lower ``program`` at O0 and join every instruction into one entry, however many lines LLVM
    prints it on. The ``define`` line and every block label are entries of their own.
    """

    source = Path(tmpdir) / "main.cy"
    _ = source.write_text(program.lstrip(), encoding="utf-8")
    ir = compile_file(str(source), search_paths=[tmpdir], compiled={})
    match = re.search(rf"(?ms)^define [^\n]*@{name}\(.*?^\}}", ir)
    assert match is not None, f"function {name} not in the IR"
    entries: list[str] = []
    for line in match.group(0).splitlines():
        text = re.sub(r",? !dbg !\d+", "", line.split(";")[0]).rstrip()
        if not text:
            continue
        if text.startswith("    "):
            entries[-1] += f" {text.strip()}"
        else:
            entries.append(text.strip())
    return entries


def _is_label(entries: list[str], index: int) -> bool:
    """Report whether the entry at ``index`` starts a block."""

    return index > 0 and entries[index].endswith(":")


def _matching(entries: list[str], pattern: str) -> list[int]:
    """Return the positions of the entries that match ``pattern`` in full."""

    return [
        index for index, entry in enumerate(entries) if re.fullmatch(pattern, entry)
    ]


def _block(entries: list[str], start: int) -> list[str]:
    """Return the entries from ``start`` up to the next label."""

    end = next(
        (index for index in range(start, len(entries)) if _is_label(entries, index)),
        len(entries),
    )
    return entries[start:end]


def _block_of(entries: list[str], index: int) -> str:
    """Return the label of the block that holds the entry at ``index``."""

    start = max(
        position for position in range(index + 1) if _is_label(entries, position)
    )
    return entries[start][:-1]


def _landing_pad_blocks(entries: list[str]) -> dict[str, list[str]]:
    """Return the IR blocks that begin with a ``landingpad``, with their instructions."""

    return {
        entries[start][:-1]: _block(entries, start + 1)
        for start in range(1, len(entries) - 1)
        if _is_label(entries, start) and "landingpad" in entries[start + 1]
    }


class CleanupLandingPadSlotTests(unittest.TestCase):
    """Check the IR through which the landing pads of one chain hand the exception on."""

    def test_the_slot_is_the_first_instruction_of_the_entry_block(self) -> None:
        # Every landing pad of the function keeps its value in the slot, so the slot has to
        # exist before the first block runs, whatever is translated afterwards.
        with tempfile.TemporaryDirectory() as tmpdir:
            inner = _instructions(_RESUME_CHAIN_PROGRAM, "inner", tmpdir)
        self.assertEqual(inner[1], "entry:")
        self.assertEqual(inner[2], _LANDING_PAD_VALUE_ALLOCA)

    def test_every_pad_of_a_resume_chain_keeps_its_landing_pad_value_in_the_slot(
        self,
    ) -> None:
        # The block that resumes the exception cannot use the SSA result of the landing pad its
        # own pad was emitted with: the exception entered through one landing pad of the chain.
        # Each one keeps its own result in the slot right after the landing pad. The first pad
        # is left with nothing to release once the second continues into it, so its landing
        # block is down to the landing pad, the store and the branch into the body.
        with tempfile.TemporaryDirectory() as tmpdir:
            inner = _instructions(_RESUME_CHAIN_PROGRAM, "inner", tmpdir)
        pads = _landing_pad_blocks(inner)
        self.assertEqual(
            sorted(pads), ["function_cleanup_landing", "function_cleanup_landing_1"]
        )
        for label, block in pads.items():
            self.assertEqual(
                block[:2],
                [
                    f"%{label}_lp = landingpad {{ ptr, i32 }} cleanup",
                    f"store {{ ptr, i32 }} %{label}_lp, ptr %{_LANDING_PAD_VALUE_SLOT}, align 8",
                ],
                label,
            )
        first = pads["function_cleanup_landing"]
        self.assertEqual(first[2:], ["br label %function_cleanup_landing_body"])

    def test_the_exception_is_resumed_once_with_the_value_read_back(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            inner = _instructions(_RESUME_CHAIN_PROGRAM, "inner", tmpdir)
        slot = re.escape(_LANDING_PAD_VALUE_SLOT)
        read = _matching(
            inner, rf"%(\w+) = load \{{ ptr, i32 \}}, ptr %{slot}, align 8"
        )
        self.assertEqual(len(read), 1)
        read_back = re.fullmatch(r"%(\w+) = load .*", inner[read[0]])
        assert read_back is not None
        self.assertEqual(
            inner[read[0] + 1], f"resume {{ ptr, i32 }} %{read_back.group(1)}"
        )
        self.assertEqual(_matching(inner, r"resume \{ ptr, i32 \} %\w+"), [read[0] + 1])

    def test_the_body_a_pad_continues_into_is_entered_by_a_branch(self) -> None:
        # A block with a ``landingpad`` may only be entered by the unwind edge of an invoke.
        # The destruction the pads share lives in a block of its own, reached by a branch from
        # the first pad of the chain and from the end of the pad that continues into it.
        with tempfile.TemporaryDirectory() as tmpdir:
            inner = _instructions(_RESUME_CHAIN_PROGRAM, "inner", tmpdir)
        self.assertIn("function_cleanup_landing_body:", inner)
        self.assertNotIn("function_cleanup_landing_body", _landing_pad_blocks(inner))
        sources = sorted(
            _block_of(inner, index)
            for index in _matching(inner, r"br label %function_cleanup_landing_body")
        )
        self.assertEqual(
            sources, ["function_cleanup_landing", "guarded_cleanup_next_1"]
        )

    def test_every_pad_of_a_rethrow_chain_keeps_the_exception_it_caught(self) -> None:
        # Each pad of the chain begins its own catch, so the block that rethrows has to rethrow
        # the exception caught by the landing pad the exception entered through. The landing
        # pads of the exception regions keep nothing: no pad continues into them.
        with tempfile.TemporaryDirectory() as tmpdir:
            main = _instructions(_RETHROW_CHAIN_PROGRAM, "main", tmpdir)
        self.assertEqual(main[2], _CAUGHT_EXCEPTION_ALLOCA)
        pads = _landing_pad_blocks(main)
        slot = re.escape(_CAUGHT_EXCEPTION_SLOT)
        chain = [label for label in pads if label.startswith("call_exception_cleanup")]
        self.assertEqual(len(chain), 3)
        for label, block in pads.items():
            kept = _matching(block, rf"store ptr %(\w+), ptr %{slot}, align 8")
            if label not in chain:
                self.assertEqual(kept, [], label)
                continue
            # What is kept is what the pad caught: the pointer of its landing pad value goes
            # into ``cy_begin_catch``, and what that returns into the slot.
            self.assertEqual(kept, [3], label)
            self.assertRegex(
                block[0], rf"^%{label}_lp = landingpad \{{ ptr, i32 \}} cleanup"
            )
            self.assertRegex(
                block[1], rf"^%\w+ = extractvalue \{{ ptr, i32 \}} %{label}_lp, 0$"
            )
            caught = re.fullmatch(
                r"%(\w+) = call ptr @cy_begin_catch\(ptr %\w+\)", block[2]
            )
            self.assertIsNotNone(caught, block[2])
            assert caught is not None
            self.assertEqual(
                block[3],
                f"store ptr %{caught.group(1)}, ptr %{_CAUGHT_EXCEPTION_SLOT}, align 8",
            )
        read = _matching(main, rf"%(\w+) = load ptr, ptr %{slot}, align 8")
        self.assertEqual(len(read), 1)
        read_back = re.fullmatch(r"%(\w+) = load .*", main[read[0]])
        assert read_back is not None
        self.assertIn(f"%{read_back.group(1)}", main[read[0] + 1])

    def test_a_pad_that_no_pad_continues_into_needs_no_slot(self) -> None:
        # Both calls unwind to one pad, which ends the exception with the result of its own
        # landing pad.
        with tempfile.TemporaryDirectory() as tmpdir:
            one = _instructions(_ONE_PAD_PROGRAM, "one", tmpdir)
        self.assertFalse(any("_slot = alloca" in entry for entry in one))
        self.assertFalse(any(entry.endswith("_body:") for entry in one))
        self.assertEqual(sorted(_landing_pad_blocks(one)), ["function_cleanup_landing"])
        self.assertEqual(
            len(_matching(one, r"resume \{ ptr, i32 \} %function_cleanup_landing_lp")),
            1,
        )


if __name__ == "__main__":
    unittest.main()
