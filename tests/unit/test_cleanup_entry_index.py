"""Answer the cleanup questions of a call site from kept readings of the entries."""

from __future__ import annotations

import unittest
from typing import Final, cast, final, override

from cyc.hir.nodes import HirClass
from cyc.mir.cleanup_entry_index import (
    CleanupEntryIndex,
    CleanupEntryList,
    WatchedVariableMap,
)
from cyc.mir.cleanup_landing_pads import (
    ClassCleanupEntryState,
    CleanupLandingPad,
    ContinuedEntryStates,
    class_cleanup_entry_state,
    cleanup_entry_has_effect,
    cleanup_entry_is_skipped_at_function_exit,
)
from cyc.mir.cleanup_models import ClassCleanupMetadata, CleanupEntry
from cyc.mir.ir import OWNERSHIP_CHANGES, MirBasicBlock, MirFunction, MirVar

__all__: list[str] = [
    "CleanupEntryIndexPadTests",
    "CleanupEntryIndexTests",
    "CleanupEntryListTests",
    "ContinuedEntryStatesTests",
    "WatchedVariableMapTests",
]

_ITEM: Final[str] = "Item"
_EXIT: Final[str] = "function_exit"
_REGION: Final[str] = "region_landing"


@final
class _Lowerer:
    """Minimal lowering host implementing ``CleanupEntryIndexHost`` via shared MIR helpers."""

    cleanup_entries: list[CleanupEntry]
    variables: dict[str, MirVar]
    current_function: MirFunction
    classes: dict[str, HirClass]
    class_field_guards: dict[str, tuple[MirVar, MirVar, str]]

    def __init__(self, variables: dict[str, MirVar] | None = None) -> None:
        self.cleanup_entries = CleanupEntryList()
        self.variables = WatchedVariableMap() if variables is None else variables
        self.current_function = MirFunction("f")
        self.classes = {_ITEM: cast("HirClass", object())}
        self.class_field_guards = {}

    def allocation_for_name(self, name: str) -> MirVar | None:
        allocation = self.variables.get(name)
        if allocation is not None:
            return allocation
        return self.current_function.local_by_name(name)

    def _class_has_cleanup_effect(self, class_name: str) -> bool:
        return class_name in self.classes

    def class_cleanup_entry_state(
        self, entry: CleanupEntry
    ) -> ClassCleanupEntryState | None:
        return class_cleanup_entry_state(
            entry,
            allocation=self.allocation_for_name(entry.variable_name),
            class_field_guards=self.class_field_guards,
        )

    def cleanup_entry_has_effect(self, entry: CleanupEntry) -> bool:
        return cleanup_entry_has_effect(
            entry,
            allocation=self.allocation_for_name(entry.variable_name),
            class_has_cleanup_effect=self._class_has_cleanup_effect,
        )

    def cleanup_entry_is_skipped_at_function_exit(self, entry: CleanupEntry) -> bool:
        return cleanup_entry_is_skipped_at_function_exit(
            entry,
            allocation=self.allocation_for_name(entry.variable_name),
        )

    def cleanup_entry_is_skipped_in_scope(self, entry: CleanupEntry) -> bool:
        return not entry.variable_name.startswith(
            "%"
        ) or not self.cleanup_entry_has_effect(entry)

    def temp_cleanup_entries_with_effect(self, start: int) -> list[CleanupEntry]:
        return [
            entry
            for entry in self.cleanup_entries[start:]
            if entry.variable_name.startswith("%")
            and self.cleanup_entry_has_effect(entry)
        ]


def _index(lowerer: _Lowerer) -> CleanupEntryIndex:
    """Return an index of the entries of ``lowerer`` that checks each of its answers."""

    return CleanupEntryIndex(lowerer, verify=True)


def _entry(name: str, *, class_name: str | None = _ITEM) -> CleanupEntry:
    """Return the cleanup entry of a class value stored in ``name``."""

    return CleanupEntry(
        "class", name, ClassCleanupMetadata(class_name, MirVar(f"{name}_flag"))
    )


def _add(lowerer: _Lowerer, name: str) -> CleanupEntry:
    """Let ``lowerer`` own a class value in a new slot ``name``."""

    lowerer.current_function.locals.append(MirVar(name))
    entry = _entry(name)
    lowerer.cleanup_entries.append(entry)
    return entry


def _allocation(lowerer: _Lowerer, name: str) -> MirVar:
    allocation = lowerer.allocation_for_name(name)
    assert allocation is not None, name
    return allocation


def _release(lowerer: _Lowerer, name: str) -> None:
    """Hand the value in slot ``name`` to a callee."""

    _allocation(lowerer, name).mark_cleanup_ownership_moved("class")


def _record(
    index: CleanupEntryIndex,
    pads: list[CleanupLandingPad],
    label: str,
    *,
    continued: CleanupLandingPad | None = None,
    start: int = 0,
    is_function_exit: bool = True,
) -> CleanupLandingPad | None:
    """Record a pad lowered with the entries as they are now."""

    return index.record_pad(
        pads,
        label,
        _EXIT if is_function_exit else _REGION,
        start,
        is_function_exit=is_function_exit,
        end_block=MirBasicBlock(label),
        continued=continued,
    )


class CleanupEntryListTests(unittest.TestCase):
    """Check what the entry list reports about its own changes."""

    def test_appending_is_not_counted(self) -> None:
        entries = CleanupEntryList()
        entries.append(CleanupEntry("class", "a", None))
        entries.extend([CleanupEntry("class", "b", None)])
        entries += [CleanupEntry("class", "c", None)]
        self.assertEqual(entries.structure_revision, 0)
        self.assertEqual(len(entries), 3)

    def test_every_other_change_is_counted(self) -> None:
        entries = CleanupEntryList([CleanupEntry("class", "a", None)])
        entries[0] = CleanupEntry("class", "b", None)
        _ = entries.pop()
        entries.append(CleanupEntry("class", "c", None))
        entries.insert(0, CleanupEntry("class", "d", None))
        del entries[0]
        entries.append(CleanupEntry("class", "e", None))
        entries.remove(entries[0])
        entries.append(CleanupEntry("class", "f", None))
        entries.reverse()
        entries.sort()
        entries.sort(key=lambda item: item.variable_name)
        entries *= 2
        entries.clear()
        self.assertEqual(entries.structure_revision, 10)
        self.assertEqual(entries, [])


class WatchedVariableMapTests(unittest.TestCase):
    """Check which changes of the variable map are reported."""

    def test_only_a_rebound_watched_name_is_reported(self) -> None:
        variables = WatchedVariableMap({"value": MirVar("value")})
        variables.watched.add("value")
        variables["other"] = MirVar("other")
        variables["value"] = variables["value"]
        self.assertEqual(variables.rebound, set())
        variables["value"] = MirVar("value")
        self.assertEqual(variables.rebound, {"value"})
        variables.rebound.clear()
        _ = variables.pop("other", None)
        self.assertEqual(variables.rebound, set())
        _ = variables.pop("value", None)
        self.assertEqual(variables.rebound, {"value"})

    def test_unbinding_and_bulk_updates_report_exact_watched_changes(self) -> None:
        initial = MirVar("value")
        variables = WatchedVariableMap({"value": initial})
        variables.watched.update({"value", "extra"})
        del variables["value"]
        self.assertEqual(variables.rebound, {"value"})
        variables.rebound.clear()
        _ = variables.setdefault("value", initial)
        self.assertEqual(variables.rebound, {"value"})
        variables.rebound.clear()
        # Calling setdefault on an already bound watched name leaves the binding unchanged.
        _ = variables.setdefault("value", MirVar("ignored"))
        self.assertEqual(variables.rebound, set())
        # popitem removes the binding before returning, and must still report watched names.
        popped_name, _ = variables.popitem()
        self.assertEqual(popped_name, "value")
        self.assertEqual(variables.rebound, {"value"})
        variables.rebound.clear()
        variables["value"] = initial
        variables.rebound.clear()
        # update with the identical object for "value" and a new binding for "extra" reports only "extra".
        extra = MirVar("extra")
        variables.update({"value": initial, "extra": extra})
        self.assertEqual(variables.rebound, {"extra"})
        variables.rebound.clear()
        variables.clear()
        self.assertEqual(variables.rebound, {"value", "extra"})


class ContinuedEntryStatesTests(unittest.TestCase):
    """Check that the states of a pad chain read like one sequence."""

    @staticmethod
    def _state(name: str) -> ClassCleanupEntryState:
        return ClassCleanupEntryState(
            _entry(name), _ITEM, None, None, None, False, None
        )

    def test_the_sequence_is_the_continued_states_then_the_own_ones(self) -> None:
        states = [self._state(name) for name in "abcde"]
        chain = ContinuedEntryStates(
            ContinuedEntryStates((states[0], states[1]), (states[2],)), (states[3],)
        )
        self.assertEqual(len(chain), 4)
        self.assertEqual(list(chain), states[:4])
        self.assertIs(chain[0], states[0])
        self.assertIs(chain[3], states[3])
        self.assertIs(chain[-1], states[3])
        self.assertEqual(chain[1:3], tuple(states[1:3]))
        self.assertEqual(chain, tuple(states[:4]))
        self.assertEqual(tuple(states[:4]), chain)
        self.assertNotEqual(chain, (states[0],))
        self.assertEqual(repr(chain), repr(tuple(states[:4])))
        with self.assertRaises(IndexError):
            _ = chain[4]
        with self.assertRaises(IndexError):
            _ = chain[-5]


class CleanupEntryIndexTests(unittest.TestCase):
    """Check the answers of the index against reading the entries again."""

    lowerer: _Lowerer
    index: CleanupEntryIndex

    def __init__(self, method_name: str = "runTest") -> None:
        super().__init__(method_name)
        self.lowerer = _Lowerer()
        self.index = _index(self.lowerer)

    @override
    def setUp(self) -> None:
        OWNERSHIP_CHANGES.variables.clear()
        self.lowerer = _Lowerer()
        self.index = _index(self.lowerer)

    def _entries(self) -> list[CleanupEntry]:
        return self.lowerer.cleanup_entries

    def test_an_appended_entry_is_seen(self) -> None:
        _ = _add(self.lowerer, "%a")
        self.assertTrue(self.index.range_has_effect(0, 1))
        self.assertTrue(self.index.scope_has_effect(0))
        self.assertEqual(self.index.temp_entries_with_effect(0), self._entries())
        _ = _add(self.lowerer, "%b")
        self.assertTrue(self.index.scope_has_effect(1))
        self.assertFalse(self.index.scope_has_effect(2))
        self.assertFalse(self.index.range_has_effect(5, 6))
        self.assertTrue(self.index.range_has_effect(1, 50))
        self.assertFalse(self.index.range_has_effect(4, 3))

    def test_a_variable_counts_at_a_function_exit_only(self) -> None:
        variable = _add(self.lowerer, "value")
        temporary = _add(self.lowerer, "%temp")
        self.assertTrue(self.index.range_has_effect(0, 2))
        self.assertTrue(self.index.scope_has_effect(0))
        self.assertEqual(self.index.temp_entries_with_effect(0), [temporary])
        self.assertFalse(
            self.index.newer_entries_are_silent(1, is_function_exit=False)
        )
        self.assertFalse(
            self.index.newer_entries_are_silent(0, is_function_exit=True)
        )
        _release(self.lowerer, "%temp")
        self.assertFalse(self.index.scope_has_effect(0))
        self.assertTrue(
            self.index.newer_entries_are_silent(1, is_function_exit=False)
        )
        self.assertTrue(self.index.newer_entries_are_silent(1, is_function_exit=True))
        self.assertFalse(
            self.index.newer_entries_are_silent(0, is_function_exit=True)
        )
        _release(self.lowerer, "value")
        self.assertTrue(self.index.newer_entries_are_silent(0, is_function_exit=True))
        self.assertIn(variable, self._entries())

    def test_a_handed_over_value_stops_counting_and_comes_back(self) -> None:
        _ = _add(self.lowerer, "%a")
        self.assertTrue(self.index.range_has_effect(0, 1))
        _release(self.lowerer, "%a")
        self.assertFalse(self.index.range_has_effect(0, 1))
        self.assertFalse(self.index.scope_has_effect(0))
        self.assertEqual(self.index.temp_entries_with_effect(0), [])
        self.assertTrue(self.index.newer_entries_are_silent(0, is_function_exit=True))
        _allocation(self.lowerer, "%a").reset_cleanup_ownership_transfers()
        self.assertTrue(self.index.range_has_effect(0, 1))
        self.assertFalse(self.index.newer_entries_are_silent(0, is_function_exit=False))

    def test_an_entry_of_a_class_without_a_destructor_has_no_effect(self) -> None:
        _ = _add(self.lowerer, "%a")
        self._entries()[0] = _entry("%a", class_name="Plain")
        self.assertFalse(self.index.range_has_effect(0, 1))
        # Nothing is destroyed, but a function exit still tests the guard of the value.
        self.assertFalse(self.index.newer_entries_are_silent(0, is_function_exit=True))
        self.assertTrue(self.index.newer_entries_are_silent(0, is_function_exit=False))
        # The class gets a destructor: from now on the entry destroys something.
        self.lowerer.classes["Plain"] = cast("HirClass", object())
        self.assertTrue(self.index.range_has_effect(0, 1))
        self.assertFalse(self.index.newer_entries_are_silent(0, is_function_exit=True))

    def test_an_entry_of_a_class_without_a_name_destroys_nothing(self) -> None:
        _ = _add(self.lowerer, "%a")
        self._entries()[0] = _entry("%a", class_name=None)
        self.assertFalse(self.index.range_has_effect(0, 1))
        self.assertTrue(self.index.newer_entries_are_silent(0, is_function_exit=True))

    def test_the_storage_a_watched_name_is_bound_to_is_followed(self) -> None:
        _ = _add(self.lowerer, "value")
        self.assertTrue(self.index.range_has_effect(0, 1))
        other = MirVar("value_copy")
        self.lowerer.variables["value"] = other
        other.mark_cleanup_ownership_moved("class")
        self.assertFalse(self.index.range_has_effect(0, 1))
        self.assertTrue(self.index.newer_entries_are_silent(0, is_function_exit=True))

    def test_the_storage_of_a_name_is_followed_without_a_reporting_map(self) -> None:
        lowerer = _Lowerer(variables={})
        index = _index(lowerer)
        _ = _add(lowerer, "value")
        self.assertTrue(index.range_has_effect(0, 1))
        other = MirVar("value_copy")
        lowerer.variables["value"] = other
        other.mark_cleanup_ownership_moved("class")
        self.assertFalse(index.range_has_effect(0, 1))

    def test_swapping_variables_or_function_without_replacing_entries_rebinds(
        self,
    ) -> None:
        _ = _add(self.lowerer, "value")
        self.assertTrue(self.index.range_has_effect(0, 1))
        moved = MirVar("value_moved")
        moved.mark_cleanup_ownership_moved("class")
        self.lowerer.variables = WatchedVariableMap({"value": moved})
        self.assertFalse(self.index.range_has_effect(0, 1))

        next_func = MirFunction("g")
        fresh_slot = MirVar("value")
        next_func.locals.append(fresh_slot)
        self.lowerer.variables = WatchedVariableMap()
        self.lowerer.current_function = next_func
        self.assertTrue(self.index.range_has_effect(0, 1))

    def test_deferred_local_allocation_updates_previously_unallocated_entry(
        self,
    ) -> None:
        # Register cleanup before the slot appears in ``current_function.locals``.
        self._entries().append(_entry("%deferred"))
        self.assertTrue(self.index.range_has_effect(0, 1))
        slot = MirVar("%deferred")
        slot.mark_cleanup_ownership_moved("class")
        self.lowerer.current_function.locals.append(slot)
        self.assertFalse(self.index.range_has_effect(0, 1))

    def test_the_position_of_an_entry_is_followed(self) -> None:
        entries = self._entries()
        _ = _add(self.lowerer, "%a")
        _ = _add(self.lowerer, "%b")
        self.assertTrue(self.index.scope_has_effect(1))
        _release(self.lowerer, "%a")
        entries[1] = _entry("%c")
        _ = entries.pop(0)
        self.assertTrue(self.index.scope_has_effect(0))
        self.assertFalse(self.index.scope_has_effect(1))
        _ = entries.pop()
        self.assertFalse(self.index.range_has_effect(0, 1))

    def test_another_entry_list_is_followed(self) -> None:
        _ = _add(self.lowerer, "%a")
        self.assertTrue(self.index.range_has_effect(0, 1))
        saved = self._entries()
        self.lowerer.cleanup_entries = CleanupEntryList(saved)
        self.assertTrue(self.index.range_has_effect(0, 1))
        _release(self.lowerer, "%a")
        self.lowerer.cleanup_entries = CleanupEntryList()
        self.assertFalse(self.index.range_has_effect(0, 1))
        self.lowerer.cleanup_entries = saved
        self.assertFalse(self.index.range_has_effect(0, 1))

    def test_a_plain_entry_list_is_followed(self) -> None:
        lowerer = _Lowerer()
        index = _index(lowerer)
        lowerer.cleanup_entries = []
        _ = _add(lowerer, "%a")
        self.assertTrue(index.range_has_effect(0, 1))
        _release(lowerer, "%a")
        _ = lowerer.cleanup_entries.pop()
        lowerer.cleanup_entries.append(_entry("%b"))
        self.assertTrue(index.range_has_effect(0, 1))
        self.assertTrue(index.scope_has_effect(0))

    def test_appending_across_fenwick_power_of_two_boundaries_after_place(
        self,
    ) -> None:
        # Place a 1-element list, then append across 2, 4, 8, 16, and 32 boundaries.
        _ = _add(self.lowerer, "param")
        self.lowerer.cleanup_entries = CleanupEntryList(self._entries())
        self.assertTrue(self.index.range_has_effect(0, 1))
        for step in range(40):
            name = f"%t{step}"
            _ = _add(self.lowerer, name)
            if step % 2 == 0:
                _release(self.lowerer, name)
            self.assertTrue(self.index.range_has_effect(0, len(self._entries())))

    def test_duplicate_entry_object_updates_all_positions(self) -> None:
        shared = _add(self.lowerer, "%shared")
        self._entries().append(shared)
        self.assertTrue(self.index.range_has_effect(0, 2))
        _release(self.lowerer, "%shared")
        self.assertFalse(self.index.range_has_effect(0, 2))
        _allocation(self.lowerer, "%shared").reset_cleanup_ownership_transfers()
        self.assertTrue(self.index.range_has_effect(0, 2))

    def test_the_record_of_ownership_changes_may_be_cut_away(self) -> None:
        _ = _add(self.lowerer, "%a")
        self.assertTrue(self.index.range_has_effect(0, 1))
        _release(self.lowerer, "%a")
        for _ in range(OWNERSHIP_CHANGES.capacity + 1):
            OWNERSHIP_CHANGES.record(MirVar("elsewhere"))
        self.assertFalse(self.index.range_has_effect(0, 1))


class CleanupEntryIndexPadTests(unittest.TestCase):
    """Check which recorded pad a call site continues into."""

    lowerer: _Lowerer
    index: CleanupEntryIndex
    pads: list[CleanupLandingPad]

    def __init__(self, method_name: str = "runTest") -> None:
        super().__init__(method_name)
        self.lowerer = _Lowerer()
        self.index = _index(self.lowerer)
        self.pads = []

    @override
    def setUp(self) -> None:
        OWNERSHIP_CHANGES.variables.clear()
        self.lowerer = _Lowerer()
        self.index = _index(self.lowerer)
        self.pads = []

    def _entries(self) -> list[CleanupEntry]:
        return self.lowerer.cleanup_entries

    def _find(
        self, *, start: int = 0, parent: str | None = _EXIT
    ) -> CleanupLandingPad | None:
        return self.index.pad_to_continue(
            self.pads,
            function=self.lowerer.current_function,
            parent_unwind_label=parent,
            start=start,
        )

    def _record(
        self,
        label: str,
        *,
        continued: CleanupLandingPad | None = None,
        start: int = 0,
        is_function_exit: bool = True,
    ) -> CleanupLandingPad | None:
        return _record(
            self.index,
            self.pads,
            label,
            continued=continued,
            start=start,
            is_function_exit=is_function_exit,
        )

    def _recorded(
        self,
        label: str,
        *,
        continued: CleanupLandingPad | None = None,
        start: int = 0,
        is_function_exit: bool = True,
    ) -> CleanupLandingPad:
        pad = self._record(
            label,
            continued=continued,
            start=start,
            is_function_exit=is_function_exit,
        )
        assert pad is not None, label
        return pad

    def _silent(self, pad: CleanupLandingPad, *, is_function_exit: bool = True) -> bool:
        return self.index.newer_entries_are_silent(
            pad.covered, is_function_exit=is_function_exit
        )

    def test_a_new_pad_refers_to_the_states_of_the_pad_it_continues_into(self) -> None:
        _ = _add(self.lowerer, "%a")
        pad_a = self._recorded("pad_a")
        _ = _add(self.lowerer, "%b")
        self.assertIs(self._find(), pad_a)
        self.assertFalse(self._silent(pad_a))
        pad_ab = self._recorded("pad_ab", continued=pad_a)
        self.assertEqual((pad_ab.start, pad_ab.covered), (0, 2))
        self.assertIsInstance(pad_ab.entry_states, ContinuedEntryStates)
        self.assertEqual(
            [state.entry for state in pad_ab.entry_states], list(self._entries())
        )
        _ = _add(self.lowerer, "%c")
        self.assertIs(self._find(), pad_ab)
        pad_abc = self._recorded("pad_abc", continued=pad_ab)
        self.assertEqual(len(pad_abc.entry_states), 3)
        self.assertEqual(
            [state.entry.variable_name for state in pad_abc.entry_states],
            ["%a", "%b", "%c"],
        )

    def test_a_newer_value_handed_over_leaves_the_pad_recorded(self) -> None:
        _ = _add(self.lowerer, "%a")
        pad_a = self._recorded("pad_a")
        _ = _add(self.lowerer, "%b")
        _release(self.lowerer, "%b")
        self.assertTrue(self._silent(pad_a))
        self.assertTrue(self._silent(pad_a, is_function_exit=False))
        self.assertIs(self._find(), pad_a)
        self.assertEqual(self.pads, [pad_a])

    def test_a_changed_entry_drops_the_pads_that_cover_it(self) -> None:
        _ = _add(self.lowerer, "%a")
        pad_a = self._recorded("pad_a")
        _ = _add(self.lowerer, "%b")
        _ = self._recorded("pad_ab", continued=pad_a)
        _release(self.lowerer, "%b")
        self.assertIs(self._find(), pad_a)
        self.assertEqual(self.pads, [pad_a])
        _release(self.lowerer, "%a")
        self.assertIsNone(self._find())
        self.assertEqual(self.pads, [])

    def test_an_entry_outside_a_pad_does_not_make_it_stale(self) -> None:
        _ = _add(self.lowerer, "%a")
        pad_a = self._recorded("pad_a")
        _ = _add(self.lowerer, "%b")
        _release(self.lowerer, "%b")
        self.assertIs(self._find(), pad_a)

    def test_a_pad_serves_again_once_its_entry_is_back_in_its_recorded_state(
        self,
    ) -> None:
        _ = _add(self.lowerer, "%a")
        pad_a = self._recorded("pad_a")
        _release(self.lowerer, "%a")
        _allocation(self.lowerer, "%a").reset_cleanup_ownership_transfers()
        self.assertIs(self._find(), pad_a)

    def test_a_replaced_entry_makes_the_pads_that_cover_it_stale(self) -> None:
        _ = _add(self.lowerer, "%a")
        pad_a = self._recorded("pad_a")
        _ = _add(self.lowerer, "%b")
        _ = self._recorded("pad_ab", continued=pad_a)
        self._entries()[1] = _entry("%c")
        self.assertIs(self._find(), pad_a)
        self.assertEqual(self.pads, [pad_a])

    def test_a_shortened_list_makes_the_pads_above_it_stale(self) -> None:
        _ = _add(self.lowerer, "%a")
        pad_a = self._recorded("pad_a")
        _ = _add(self.lowerer, "%b")
        _ = self._recorded("pad_ab", continued=pad_a)
        _ = self._entries().pop()
        self.assertIs(self._find(), pad_a)
        self.assertEqual(self.pads, [pad_a])

    def test_a_field_guard_makes_the_pads_that_cover_the_entry_stale(self) -> None:
        _ = _add(self.lowerer, "%a")
        _ = self._recorded("pad_a")
        self.lowerer.class_field_guards["%a"] = (
            MirVar("flags"),
            MirVar("desc"),
            _ITEM,
        )
        self.assertIsNone(self._find())
        self.assertEqual(self.pads, [])

    def test_pads_of_another_parent_start_or_function_are_left_alone(self) -> None:
        _ = _add(self.lowerer, "%a")
        _ = _add(self.lowerer, "%b")
        outer = self._recorded("outer")
        inner = self._recorded("inner", start=1, is_function_exit=False)
        self.assertEqual((inner.start, inner.covered), (1, 2))
        self.assertIs(self._find(start=1, parent=_REGION), inner)
        self.assertIsNone(self._find(parent="another_region"))
        self.assertIsNone(
            self.index.pad_to_continue(
                self.pads,
                function=MirFunction("other"),
                parent_unwind_label=_EXIT,
                start=0,
            )
        )
        self.assertEqual(self.pads, [outer, inner])

    def test_a_value_no_pad_can_describe_is_released_by_the_new_pad_only(self) -> None:
        _ = _add(self.lowerer, "%a")
        pad_a = self._recorded("pad_a")
        self._entries().append(CleanupEntry("tuple", "%t", None))
        self.assertIs(self._find(), pad_a)
        self.assertIsNone(self._record("pad_at", continued=pad_a))
        self.assertEqual(self.pads, [pad_a])

    def test_a_scope_pad_starts_at_the_first_temporary_of_the_scope(self) -> None:
        _ = _add(self.lowerer, "value")
        _ = _add(self.lowerer, "%a")
        pad = self._recorded("pad", start=1, is_function_exit=False)
        self.assertEqual((pad.start, pad.covered), (1, 2))
        self.assertEqual(
            [state.entry.variable_name for state in pad.entry_states], ["%a"]
        )
        self.assertIs(self._find(start=1, parent=_REGION), pad)
        self.assertIsNone(self._find())


if __name__ == "__main__":
    _ = unittest.main()
