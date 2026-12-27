"""Search for a cleanup landing pad that a later call site can reuse."""

from __future__ import annotations

import unittest
from typing import Final

from cyc.mir.cleanup_landing_pads import (
    ClassCleanupEntryState,
    CleanupLandingPad,
    cleanup_landing_pad_entry_states,
    find_cleanup_landing_pad,
    same_class_cleanup_entry_state,
)
from cyc.mir.cleanup_models import ClassCleanupMetadata, CleanupEntry
from cyc.mir.ir import MirFunction, MirVar

__all__: list[str] = ["CleanupLandingPadTests"]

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
            label, parent, start, len(self.entries), states, function=self.function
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


if __name__ == "__main__":
    unittest.main()
