"""Search for a cleanup landing pad that a later call site can reuse or continue into, and the
split of a landing pad into its landing pad and the body another pad continues into."""

from __future__ import annotations

import unittest
from typing import Final, cast

from cyc.codegen.function_codegen_contracts import branch_target_label
from cyc.mir.cleanup_landing_pads import (
    ClassCleanupEntryState,
    CleanupLandingPad,
    cleanup_landing_pad_entry_states,
    find_cleanup_landing_pad,
    find_cleanup_landing_pad_to_continue,
    same_class_cleanup_entry_state,
    separate_cleanup_landing_pad_body,
)
from cyc.mir.cleanup_models import ClassCleanupMetadata, CleanupEntry
from cyc.mir.eh import (
    MirBeginCatchInstr,
    MirExceptionSlot,
    MirLandingPad,
    MirResumeTerminator,
    MirRethrowTerminator,
    exception_slot,
    exception_slot_dest,
    exception_slot_source,
)
from cyc.mir.ir import (
    MirBasicBlock,
    MirFunction,
    MirInstr,
    MirOperand,
    MirVar,
    Opcode,
)

__all__: list[str] = ["CleanupLandingPadBodyTests", "CleanupLandingPadTests"]

_ITEM: Final[str] = "Item"
_EXIT: Final[str] = "function_exit"


def _entry(name: str) -> CleanupEntry:
    """Return the cleanup entry of a class value stored in ``name``."""

    return CleanupEntry(
        "class", name, ClassCleanupMetadata(_ITEM, MirVar(f"{name}_flag"))
    )


def _state(
    entry: CleanupEntry, allocation: MirVar | None = None, *, moved: bool = False
) -> ClassCleanupEntryState:
    """Return the state of a class value that lives in ``allocation``."""

    if allocation is None:
        allocation = MirVar(entry.variable_name)
    _ = allocation.mark_cleanup_ownership_moved("class", moved)
    metadata = entry.metadata
    assert isinstance(metadata, ClassCleanupMetadata)
    return ClassCleanupEntryState(
        entry=entry,
        class_name=_ITEM,
        flag=metadata.initialized_flag,
        flag_type=None,
        allocation=allocation,
        moved=moved,
        field_guard=None,
    )


class _LiveValues:
    """The cleanup list of one function and the state of each entry, kept by entry object."""

    def __init__(self, *names: str, function: MirFunction | None = None) -> None:
        self.function: MirFunction = MirFunction("f") if function is None else function
        self.entries: list[CleanupEntry] = []
        self.states: dict[int, ClassCleanupEntryState] = {}
        # Every entry ever made, so that the id of a replaced entry is not used again.
        self._created: list[CleanupEntry] = []
        for name in names:
            self.add(name)

    def add(self, name: str, *, moved: bool = False) -> None:
        entry = _entry(name)
        self.entries.append(entry)
        self._created.append(entry)
        self.states[id(entry)] = _state(entry, moved=moved)

    def reassign(self, name: str) -> None:
        """Put another value into ``name``: the list then holds another entry object."""

        index = next(
            i for i, entry in enumerate(self.entries) if entry.variable_name == name
        )
        entry = _entry(name)
        self.entries[index] = entry
        self._created.append(entry)
        self.states[id(entry)] = _state(entry)

    def release(self, name: str) -> None:
        entry = next(entry for entry in self.entries if entry.variable_name == name)
        self.states[id(entry)] = _state(entry, moved=True)

    def pad(
        self, label: str, *, parent: str | None, start: int = 0
    ) -> CleanupLandingPad:
        """Return a pad recorded for the list as it is now."""

        states = cleanup_landing_pad_entry_states(self.entries, start, self.entry_state)
        assert states is not None
        return CleanupLandingPad(
            label,
            parent,
            start,
            len(self.entries),
            states,
            function=self.function,
            end_block=MirBasicBlock(label),
        )

    def entry_state(self, entry: CleanupEntry) -> ClassCleanupEntryState | None:
        return self.states.get(id(entry))

    def skipped_at_function_exit(self, entry: CleanupEntry) -> bool:
        state = self.states.get(id(entry))
        return state is not None and state.moved

    def find(
        self, pads: list[CleanupLandingPad], *, parent: str | None, start: int = 0
    ) -> str | None:
        return find_cleanup_landing_pad(
            pads,
            self.entries,
            function=self.function,
            parent_unwind_label=parent,
            start=start,
            entry_state=self.entry_state,
            newer_entry_is_silent=self.skipped_at_function_exit,
        )

    def to_continue(
        self, pads: list[CleanupLandingPad], *, parent: str | None, start: int = 0
    ) -> CleanupLandingPad | None:
        """Return the recorded pad whose body a pad for the list as it is now continues into."""

        return find_cleanup_landing_pad_to_continue(
            pads,
            self.entries,
            function=self.function,
            parent_unwind_label=parent,
            start=start,
            entry_state=self.entry_state,
        )


class CleanupLandingPadTests(unittest.TestCase):
    """Check when a recorded landing pad may serve a call site lowered later."""

    def test_states_are_compared_by_object(self) -> None:
        # An equal value in other storage is another destruction: the entry, its flag and its
        # storage have to be the same objects, and the owner has to be moved in both or neither.
        entry = _entry("a")
        allocation = MirVar("a")
        state = _state(entry, allocation)
        self.assertTrue(
            same_class_cleanup_entry_state(state, _state(entry, allocation))
        )
        self.assertFalse(
            same_class_cleanup_entry_state(state, _state(_entry("a"), allocation))
        )
        self.assertFalse(
            same_class_cleanup_entry_state(state, _state(entry, MirVar("a")))
        )
        self.assertFalse(
            same_class_cleanup_entry_state(state, _state(entry, allocation, moved=True))
        )
        self.assertTrue(
            same_class_cleanup_entry_state(
                _state(entry, allocation, moved=True),
                _state(entry, allocation, moved=True),
            )
        )

    def test_a_pad_serves_later_calls_with_the_same_live_values(self) -> None:
        # The second call finds the same values alive as the first and unwinds to its pad.
        live = _LiveValues("a", "b")
        pads = [live.pad("pad", parent=_EXIT)]
        self.assertEqual(live.find(pads, parent=_EXIT), "pad")
        self.assertEqual([pad.label for pad in pads], ["pad"])

    def test_a_value_released_after_the_pad_does_not_block_it(self) -> None:
        # ``c`` was created after the pad was emitted and has been handed to a callee since.
        # A pad for the list as it is now skips it, exactly like the recorded pad does.
        live = _LiveValues("a")
        pads = [live.pad("pad", parent=None)]
        live.add("c", moved=True)
        self.assertEqual(live.find(pads, parent=None), "pad")

    def test_a_newer_live_value_needs_another_pad(self) -> None:
        # ``c`` is still owned by the caller, so the call has to release it. The pad stays
        # recorded for calls that do not find ``c`` alive.
        live = _LiveValues("a")
        pads = [live.pad("pad", parent=None)]
        live.add("c")
        self.assertIsNone(live.find(pads, parent=None))
        self.assertEqual([pad.label for pad in pads], ["pad"])

    def test_the_newest_matching_pad_is_used(self) -> None:
        # Both pads match the entries they cover; the one that also releases ``b`` is returned.
        live = _LiveValues("a")
        pads = [live.pad("pad_a", parent=_EXIT)]
        live.add("b")
        pads.append(live.pad("pad_ab", parent=_EXIT))
        self.assertEqual(live.find(pads, parent=_EXIT), "pad_ab")

    def test_an_older_pad_does_not_serve_a_call_with_a_newer_value_alive(self) -> None:
        # ``c`` is alive at the call. The newest pad does not release it and the older pad
        # releases even less: neither can serve the call, and both stay recorded.
        live = _LiveValues("a")
        pads = [live.pad("pad_a", parent=_EXIT)]
        live.add("b")
        pads.append(live.pad("pad_ab", parent=_EXIT))
        live.add("c")
        self.assertIsNone(live.find(pads, parent=_EXIT))
        self.assertEqual([pad.label for pad in pads], ["pad_a", "pad_ab"])

    def test_a_reassigned_value_makes_the_pads_that_cover_it_stale(self) -> None:
        # The list holds another entry for ``b``. The pad that releases ``b`` described the
        # old value: it is dropped as soon as a call site looks for a pad. While the new
        # value is alive that call needs a new pad; once it was handed away, the pad of the
        # unchanged prefix serves again.
        live = _LiveValues("a")
        pads = [live.pad("pad_a", parent=_EXIT)]
        live.add("b")
        pads.append(live.pad("pad_ab", parent=_EXIT))
        live.reassign("b")
        self.assertIsNone(live.find(pads, parent=_EXIT))
        self.assertEqual([pad.label for pad in pads], ["pad_a"])
        live.release("b")
        self.assertEqual(live.find(pads, parent=_EXIT), "pad_a")

    def test_a_shortened_list_makes_the_pads_above_it_stale(self) -> None:
        # The scope that held ``b`` has ended. A pad that described the longer list is
        # dropped, whatever the list holds now.
        live = _LiveValues("a", "b")
        pads = [live.pad("pad_ab", parent=_EXIT)]
        _ = live.entries.pop()
        self.assertIsNone(live.find(pads, parent=_EXIT))
        self.assertEqual(pads, [])

    def test_a_moved_owner_is_another_destruction(self) -> None:
        # The pad releases ``a``. At the later call its owner has moved, so unwinding to the
        # pad would destroy a value the callee owns.
        live = _LiveValues("a")
        pads = [live.pad("pad", parent=_EXIT)]
        live.release("a")
        self.assertIsNone(live.find(pads, parent=_EXIT))
        self.assertEqual(pads, [])

    def test_a_pad_serves_only_the_function_it_was_lowered_in(self) -> None:
        # Lowering another function in between keeps the list of pads. A pad that releases
        # nothing would go with any cleanup list, so a pad is offered to the call sites of its
        # own function only and stays recorded for it.
        live = _LiveValues()
        other = _LiveValues(function=MirFunction("other"))
        pads = [live.pad("pad", parent=None)]
        self.assertIsNone(other.find(pads, parent=None))
        self.assertEqual([pad.label for pad in pads], ["pad"])
        self.assertEqual(live.find(pads, parent=None), "pad")

    def test_pads_of_another_parent_or_start_are_left_alone(self) -> None:
        # A pad rethrows to its own parent and releases from its own first entry.
        live = _LiveValues("a", "b")
        pads = [
            live.pad("outer", parent=_EXIT),
            live.pad("inner", parent=_EXIT, start=1),
        ]
        self.assertEqual(live.find(pads, parent=_EXIT, start=1), "inner")
        self.assertIsNone(live.find(pads, parent="region"))
        self.assertEqual([pad.label for pad in pads], ["outer", "inner"])

    def test_an_entry_without_a_state_cannot_share(self) -> None:
        # Only class values are described. With a tuple alive no pad is recorded and none is
        # reused, so such call sites keep a pad each.
        live = _LiveValues("a")
        pads = [live.pad("pad", parent=_EXIT)]
        live.entries.append(CleanupEntry("tuple", "t", None))
        self.assertIsNone(live.find(pads, parent=_EXIT))
        self.assertIsNone(
            cleanup_landing_pad_entry_states(live.entries, 0, live.entry_state)
        )
        del live.entries[-1]
        self.assertEqual(
            len(
                cleanup_landing_pad_entry_states(live.entries, 0, live.entry_state)
                or ()
            ),
            1,
        )

    def test_a_pad_that_releases_less_is_continued_into(self) -> None:
        # ``c`` is still owned by the caller, so the call cannot unwind to the pad that
        # releases ``a`` alone. A new pad releases ``c`` itself and continues into the body of
        # that pad, which releases ``a``.
        live = _LiveValues("a")
        pads = [live.pad("pad_a", parent=None)]
        live.add("c")
        self.assertIsNone(live.find(pads, parent=None))
        continued = live.to_continue(pads, parent=None)
        self.assertEqual(continued.label if continued else None, "pad_a")
        self.assertEqual(continued.covered if continued else 0, 1)

    def test_stale_pads_are_dropped_on_the_way_to_the_pad_to_continue_into(
        self,
    ) -> None:
        # The list holds another entry for ``b``. The pad that released the old ``b`` describes
        # a value that is gone, so it is dropped; the pad that releases ``a`` only still holds.
        live = _LiveValues("a")
        pads = [live.pad("pad_a", parent=_EXIT)]
        live.add("b")
        pads.append(live.pad("pad_ab", parent=_EXIT))
        live.add("c")
        live.reassign("b")
        continued = live.to_continue(pads, parent=_EXIT)
        self.assertEqual(continued.label if continued else None, "pad_a")
        self.assertEqual([pad.label for pad in pads], ["pad_a"])

    def test_pads_of_another_function_parent_or_start_are_not_continued_into(
        self,
    ) -> None:
        live = _LiveValues("a", "b")
        other = _LiveValues(function=MirFunction("other"))
        pads = [
            live.pad("outer", parent=_EXIT),
            live.pad("inner", parent=_EXIT, start=1),
        ]
        self.assertIsNone(other.to_continue(pads, parent=_EXIT))
        self.assertIsNone(live.to_continue(pads, parent="region"))
        inner = live.to_continue(pads, parent=_EXIT, start=1)
        self.assertEqual(inner.label if inner else None, "inner")
        self.assertEqual([pad.label for pad in pads], ["outer", "inner"])

    def test_a_newer_value_no_pad_can_describe_is_released_by_the_new_pad(self) -> None:
        # Only class values are described, so with a tuple alive no pad can be recorded for
        # the list. The pad that releases ``a`` still describes ``a``: a pad for the list
        # releases the tuple itself and continues into that pad.
        live = _LiveValues("a")
        pads = [live.pad("pad_a", parent=_EXIT)]
        live.entries.append(CleanupEntry("tuple", "t", None))
        continued = live.to_continue(pads, parent=_EXIT)
        self.assertEqual(continued.label if continued else None, "pad_a")


def _destruction() -> MirInstr:
    """Return an instruction that stands for the destruction of one value."""

    return MirInstr(opcode=Opcode.CALL, lhs=MirOperand(kind="const", value="destroy"))


def _branch(target: str) -> MirInstr:
    return MirInstr(opcode=Opcode.BR, lhs=MirOperand(kind="const", value=target))


def _landing_block(function: MirFunction) -> tuple[MirBasicBlock, MirVar]:
    """Add the landing block of a cleanup pad to ``function``; return it and the pad value."""

    landing_value = MirVar("%pad_lp")
    function.landing_blocks["pad"] = MirLandingPad(
        label="pad", cleanup=True, result=landing_value
    )
    return function.new_block("pad"), landing_value


def _resume_pad(
    function: MirFunction, *, ends_where_it_lands: bool
) -> tuple[CleanupLandingPad, MirVar]:
    """Add a pad to ``function`` that destroys one value and resumes the exception.

    Return the pad and the variable that holds the result of its landing pad.
    """

    landing, landing_value = _landing_block(function)
    landing.instructions.append(_destruction())
    if ends_where_it_lands:
        end = landing
    else:
        end = function.new_block("pad_end")
        landing.terminator = _branch("pad_end")
    end.terminator = MirResumeTerminator(landing_pad=landing_value)
    pad = CleanupLandingPad("pad", None, 0, 1, (), function=function, end_block=end)
    return pad, landing_value


def _rethrow_pad(
    function: MirFunction, *, guarded: bool
) -> tuple[CleanupLandingPad, MirVar]:
    """Add a pad to ``function`` that catches the exception, destroys one value and rethrows.

    With ``guarded`` the destruction ends in a block of its own, as it does when a pad tests
    a value before it destroys it. Return the pad and the variable that holds what it caught.
    """

    landing, landing_value = _landing_block(function)
    caught = MirVar("%pad_exception")
    landing.instructions.append(
        MirBeginCatchInstr(landing_pad=landing_value, dest=caught)
    )
    landing.instructions.append(_destruction())
    ending = MirRethrowTerminator(caught_exception=caught, unwind_label="parent")
    end = landing
    if guarded:
        end = function.new_block("pad_end")
        _ = function.new_block("pad_guard")
        landing.terminator = _branch("pad_guard")
        function.blocks["pad_guard"].terminator = _branch("pad_end")
    end.terminator = ending
    pad = CleanupLandingPad("pad", "parent", 0, 1, (), function=function, end_block=end)
    return pad, caught


def _contents(block: MirBasicBlock) -> list[object]:
    """Return the class of each EH instruction of ``block`` and the opcode of each other."""

    return [
        type(item) if not isinstance(item, MirInstr) else item.opcode
        for item in block.instructions
    ]


def _slot_instruction(block: MirBasicBlock, opcode: Opcode) -> MirInstr:
    """Return the one instruction of ``block`` that keeps a value of the exception in a slot."""

    matching = [
        instruction
        for instruction in block.instructions
        if isinstance(instruction, MirInstr) and instruction.opcode is opcode
    ]
    if len(matching) != 1:
        raise AssertionError(f"{block.label} should hold one {opcode.name}: {matching}")
    return matching[0]


class CleanupLandingPadBodyTests(unittest.TestCase):
    """Check how the destruction of a landing pad is separated from its landing pad."""

    def test_a_resume_pad_ends_the_exception_with_the_value_it_kept(self) -> None:
        function = MirFunction("f")
        pad, landing_value = _resume_pad(function, ends_where_it_lands=False)
        self.assertEqual(separate_cleanup_landing_pad_body(function, pad), "pad_body")
        # The landing pad has to stay the first instruction of its block, so the block keeps
        # the value of the exception and branches to where the destruction starts.
        landing = function.blocks["pad"]
        store = _slot_instruction(landing, Opcode.EH_SLOT_STORE)
        self.assertIs(exception_slot(store), MirExceptionSlot.LANDING_PAD_VALUE)
        self.assertIs(exception_slot_source(store), landing_value)
        self.assertEqual(
            branch_target_label(cast("MirInstr", landing.terminator)), "pad_body"
        )
        self.assertNotIn("pad_body", function.landing_blocks)
        body = function.blocks["pad_body"]
        self.assertEqual(_contents(body), [Opcode.CALL])
        self.assertEqual(
            branch_target_label(cast("MirInstr", body.terminator)), "pad_end"
        )
        # The exception may have entered through any landing pad that continues into the
        # body, so the block that ends it reads the value back first.
        end = function.blocks["pad_end"]
        load = _slot_instruction(end, Opcode.EH_SLOT_LOAD)
        self.assertIs(exception_slot(load), MirExceptionSlot.LANDING_PAD_VALUE)
        self.assertIs(
            cast("MirResumeTerminator", end.terminator).landing_pad,
            exception_slot_dest(load),
        )

    def test_a_resume_pad_that_ends_where_it_lands_ends_in_its_body(self) -> None:
        function = MirFunction("f")
        pad, _ = _resume_pad(function, ends_where_it_lands=True)
        self.assertEqual(separate_cleanup_landing_pad_body(function, pad), "pad_body")
        landing = function.blocks["pad"]
        self.assertEqual(len(landing.instructions), 1)
        self.assertIsNone(landing.cleanup_emitted_start)
        self.assertNotIn("pad_end", function.blocks)
        body = function.blocks["pad_body"]
        self.assertEqual(_contents(body), [Opcode.CALL, Opcode.EH_SLOT_LOAD])
        self.assertIsInstance(body.terminator, MirResumeTerminator)

    def test_a_rethrow_pad_ends_the_exception_with_the_exception_it_kept(self) -> None:
        function = MirFunction("f")
        pad, caught = _rethrow_pad(function, guarded=False)
        self.assertEqual(separate_cleanup_landing_pad_body(function, pad), "pad_body")
        landing = function.blocks["pad"]
        # Each pad that continues into the body begins its own catch, so only the caught
        # exception it produced can be rethrown at the end of the body.
        self.assertEqual(_contents(landing), [MirBeginCatchInstr, Opcode.EH_SLOT_STORE])
        store = _slot_instruction(landing, Opcode.EH_SLOT_STORE)
        self.assertIs(exception_slot(store), MirExceptionSlot.CAUGHT_EXCEPTION)
        self.assertIs(exception_slot_source(store), caught)
        self.assertEqual(
            branch_target_label(cast("MirInstr", landing.terminator)), "pad_body"
        )
        body = function.blocks["pad_body"]
        load = _slot_instruction(body, Opcode.EH_SLOT_LOAD)
        self.assertIs(exception_slot(load), MirExceptionSlot.CAUGHT_EXCEPTION)
        ending = cast("MirRethrowTerminator", body.terminator)
        self.assertIs(ending.caught_exception, exception_slot_dest(load))
        self.assertEqual(ending.unwind_label, "parent")

    def test_only_the_block_that_ends_the_exception_reads_the_value_back(self) -> None:
        function = MirFunction("f")
        pad, _ = _rethrow_pad(function, guarded=True)
        self.assertEqual(separate_cleanup_landing_pad_body(function, pad), "pad_body")
        self.assertEqual(function.blocks["pad_guard"].instructions, [])
        self.assertEqual(
            branch_target_label(
                cast("MirInstr", function.blocks["pad_guard"].terminator)
            ),
            "pad_end",
        )
        # The destruction leaves the body where it left the landing block before.
        self.assertEqual(
            branch_target_label(
                cast("MirInstr", function.blocks["pad_body"].terminator)
            ),
            "pad_guard",
        )
        end = function.blocks["pad_end"]
        self.assertEqual(_contents(end), [Opcode.EH_SLOT_LOAD])
        self.assertIsInstance(end.terminator, MirRethrowTerminator)

    def test_a_split_pad_is_split_once(self) -> None:
        function = MirFunction("f")
        pad, _ = _resume_pad(function, ends_where_it_lands=False)
        _ = separate_cleanup_landing_pad_body(function, pad)
        blocks = dict(function.blocks)
        self.assertEqual(separate_cleanup_landing_pad_body(function, pad), "pad_body")
        self.assertEqual(function.blocks, blocks)

    def test_a_pad_without_a_value_of_the_exception_cannot_be_continued_into(
        self,
    ) -> None:
        # Nothing ends the exception in this pad and it keeps no value of the exception for
        # the pad it continues into: a branch into its destruction would lose the exception.
        function = MirFunction("f")
        landing, _ = _landing_block(function)
        landing.instructions.append(_destruction())
        _ = function.new_block("other_body")
        landing.terminator = _branch("other_body")
        pad = CleanupLandingPad(
            "pad", "parent", 0, 1, (), function=function, end_block=landing
        )
        with self.assertRaises(TypeError):
            _ = separate_cleanup_landing_pad_body(function, pad)

    def test_a_rethrow_pad_that_began_no_catch_cannot_be_continued_into(self) -> None:
        # A rethrow names the exception its pad caught. A pad that began no catch has no such
        # value to keep for the body, which rethrows what was caught in any one of the pads.
        function = MirFunction("f")
        landing, _ = _landing_block(function)
        landing.instructions.append(_destruction())
        landing.terminator = MirRethrowTerminator(
            caught_exception=MirVar("%elsewhere"), unwind_label="parent"
        )
        pad = CleanupLandingPad(
            "pad", "parent", 0, 1, (), function=function, end_block=landing
        )
        with self.assertRaises(TypeError):
            _ = separate_cleanup_landing_pad_body(function, pad)


if __name__ == "__main__":
    unittest.main()
