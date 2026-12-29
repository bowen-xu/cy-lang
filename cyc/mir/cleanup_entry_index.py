"""Answer what the cleanup entries alive at a call site destroy without reading them all again.

A call site that may unwind has to know whether any entry emits a cleanup, which recorded
landing pad its own pad can continue into, and whether that pad still describes the entries it
covers. Reading the entries for each of these questions is work proportional to the number of
values alive at the call, and ``g([g([...])])`` keeps one more value alive per nesting level.
The index reads each entry once and keeps what it read (``_EntryFacts``); the sums of the
entries' flags by position answer a question about any range of them in logarithmic time
(``_PrefixSums``).

A kept reading is good only while nothing it read has changed, so every way the reading of an
entry can change makes the index read the entry again:

- an ownership flag of a variable: the variable shows up in ``OWNERSHIP_CHANGES``;
- the storage a name is bound to, or deferred local allocation: ``WatchedVariableMap`` and
  function local tracking report it;
- an entry replaced, or moved to another position: the entry list counts these changes
  (``CleanupEntryList``);
- a field guard or the classes of the module: the index counts both at every use.

A recorded pad is compared with the entries it covers only when one of them changed since the
pad was last compared, so a call site costs what the values of its own call site cost, however
many values are alive with them. With ``verify`` set, every answer is compared with what reading
the entries again gives.
"""

from __future__ import annotations

import os
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import (
    Final,
    Protocol,
    Self,
    SupportsIndex,
    TypeVar,
    cast,
    overload,
    override,
)

from cyc.hir.nodes import HirClass
from cyc.mir.cleanup_landing_pads import (
    ClassCleanupEntryState,
    CleanupLandingPad,
    ContinuedEntryStates,
    EntryStates,
    find_cleanup_landing_pad_to_continue,
    same_class_cleanup_entry_state,
)
from cyc.mir.cleanup_models import CleanupEntry
from cyc.mir.ir import OWNERSHIP_CHANGES, MirBasicBlock, MirFunction, MirVar

__all__: list[str] = [
    "CleanupEntryIndex",
    "CleanupEntryIndexHost",
    "CleanupEntryList",
    "WatchedVariableMap",
]

# Every entry carries three counts in one integer, so that the sums of a range of entries come
# from one walk of the tree: 20 bits each, for up to a million entries. The count of a range is
# shifted back down and cut to its 20 bits before it is compared with zero.
_SCOPE_SHIFT: Final[int] = 20
_EXIT_SHIFT: Final[int] = 40
_COUNT_MASK: Final[int] = (1 << _SCOPE_SHIFT) - 1
_HAS_EFFECT: Final[int] = 1
_HAS_EFFECT_IN_SCOPE: Final[int] = 1 << _SCOPE_SHIFT
_IS_DESTROYED_AT_EXIT: Final[int] = 1 << _EXIT_SHIFT
# Changes kept before every recorded pad is compared with its entries again.
_CHANGE_LIMIT: Final[int] = 4096
_VERIFY_BY_DEFAULT: Final[bool] = os.environ.get("CY_CLEANUP_INDEX_VERIFY") == "1"
_MISSING: Final[object] = object()

_DefaultT = TypeVar("_DefaultT")


class _Comparable(Protocol):
    """Protocol for rich-comparable sort keys forwarded to ``list.sort``."""

    def __lt__(self, other: object, /) -> bool: ...


class _SupportsMirVarMapItems(Protocol):
    """Structural mapping protocol accepted by ``dict.update``."""

    def keys(self) -> Iterable[str]:
        """Return variable names stored in the mapping."""
        ...

    def __getitem__(self, key: str, /) -> MirVar: ...


class CleanupEntryList(list[CleanupEntry]):
    """The cleanup entries of a function, counting changes that move or replace entries.

    Appending is left out of the count: the cleanup index sees it in the length of the list, and
    the entries before stay where they are. A list that was not made by the lowerer has no
    count; the index then places its entries again at every use.
    """

    structure_revision: int

    def __init__(self, entries: Iterable[CleanupEntry] = ()) -> None:
        super().__init__(entries)
        self.structure_revision = 0

    def _entries_moved(self) -> None:
        """Count a change that an index of the list cannot follow by its length."""

        self.structure_revision += 1

    @overload
    def __setitem__(self, index: SupportsIndex, value: CleanupEntry, /) -> None: ...

    @overload
    def __setitem__(
        self, index: slice, value: Iterable[CleanupEntry], /
    ) -> None: ...

    @override
    def __setitem__(
        self,
        index: SupportsIndex | slice,
        value: CleanupEntry | Iterable[CleanupEntry],
        /,
    ) -> None:
        self._entries_moved()
        if isinstance(index, slice):
            super().__setitem__(index, cast("Iterable[CleanupEntry]", value))
        else:
            super().__setitem__(index, cast("CleanupEntry", value))

    @override
    def __delitem__(self, index: SupportsIndex | slice, /) -> None:
        self._entries_moved()
        super().__delitem__(index)

    @override
    def __imul__(self, count: SupportsIndex, /) -> Self:
        self._entries_moved()
        _ = super().__imul__(count)
        return self

    @override
    def insert(self, index: SupportsIndex, value: CleanupEntry, /) -> None:
        """Insert ``value`` at ``index`` and record a structural revision."""

        self._entries_moved()
        super().insert(index, value)

    @override
    def pop(self, index: SupportsIndex = -1, /) -> CleanupEntry:
        """Remove and return the entry at ``index``, recording a structural revision."""

        self._entries_moved()
        return super().pop(index)

    @override
    def remove(self, value: CleanupEntry, /) -> None:
        """Remove the first matching entry and record a structural revision."""

        self._entries_moved()
        super().remove(value)

    @override
    def clear(self) -> None:
        """Remove all entries and record a structural revision."""

        self._entries_moved()
        super().clear()

    @override
    def sort(
        self,
        *,
        key: Callable[[CleanupEntry], object] | None = None,
        reverse: bool = False,
    ) -> None:
        """Sort entries in place and record a structural revision."""

        self._entries_moved()
        if key is None:
            super().sort(reverse=reverse)
        else:
            super().sort(
                key=cast("Callable[[CleanupEntry], _Comparable]", key),
                reverse=reverse,
            )

    @override
    def reverse(self) -> None:
        """Reverse entries in place and record a structural revision."""

        self._entries_moved()
        super().reverse()


class WatchedVariableMap(dict[str, MirVar]):
    """The variables of a function lowering, reporting watched names that were rebound.

    The cleanup index registers the names of tracked cleanup entries in ``watched``: the storage
    a name is bound to is part of what the index reads off an entry. A watched name that is
    bound to another variable, or unbound, is added to ``rebound``; the index reads that set and
    empties it. A map that was not made by the lowerer reports nothing; the index then looks up
    the storage of every entry again at every use.
    """

    __slots__: tuple[str, ...] = ("rebound", "watched")

    rebound: set[str]
    watched: set[str]

    def __init__(
        self, variables: Mapping[str, MirVar] | Iterable[tuple[str, MirVar]] = ()
    ) -> None:
        super().__init__(variables)
        self.watched = set()
        self.rebound = set()

    def _report_existing(self, name: str) -> None:
        """Report ``name`` when it is watched and currently bound in the map."""

        if name in self.watched and name in self:
            self.rebound.add(name)

    @override
    def __setitem__(self, name: str, variable: MirVar, /) -> None:
        # The first binding of a name counts too: an entry of that name may have read none.
        if name in self.watched and self.get(name) is not variable:
            self.rebound.add(name)
        super().__setitem__(name, variable)

    @override
    def __delitem__(self, name: str, /) -> None:
        self._report_existing(name)
        super().__delitem__(name)

    @overload
    def pop(self, name: str, /) -> MirVar:
        """Remove ``name`` and return its variable, reporting watched unbindings."""

    @overload
    def pop(self, name: str, default: MirVar, /) -> MirVar:
        """Remove ``name`` or return ``default``, reporting watched unbindings."""

    @overload
    def pop(self, name: str, default: _DefaultT, /) -> MirVar | _DefaultT:
        """Remove ``name`` or return ``default``, reporting watched unbindings."""

    @override
    def pop(
        self, name: str, default: object = _MISSING, /
    ) -> MirVar | object:
        """Remove ``name`` and report when a watched binding was removed."""

        self._report_existing(name)
        if default is _MISSING:
            return super().pop(name)
        return super().pop(name, cast("MirVar", default))

    @override
    def popitem(self) -> tuple[str, MirVar]:
        """Remove and return the last ``(name, variable)`` pair, reporting watched unbindings."""

        name, variable = super().popitem()
        if name in self.watched:
            self.rebound.add(name)
        return name, variable

    @override
    def clear(self) -> None:
        """Clear all variable bindings and mark previously bound watched names."""

        self.rebound.update(name for name in self.watched if name in self)
        super().clear()

    @override
    def setdefault(self, name: str, default: MirVar, /) -> MirVar:
        """Bind ``name`` to ``default`` if absent, reporting only newly created watched bindings."""

        had_binding = name in self
        variable = super().setdefault(name, default)
        if not had_binding and name in self.watched:
            self.rebound.add(name)
        return variable

    @overload
    def update(
        self, others: _SupportsMirVarMapItems, /, **keywords: MirVar
    ) -> None:
        """Update bindings from a mapping and keywords, reporting changed watched names."""

    @overload
    def update(
        self, others: Iterable[tuple[str, MirVar]], /, **keywords: MirVar
    ) -> None:
        """Update bindings from key-value pairs and keywords, reporting changed watched names."""

    @overload
    def update(self, /, **keywords: MirVar) -> None:
        """Update bindings from keyword arguments, reporting changed watched names."""

    @override
    def update(
        self,
        others: _SupportsMirVarMapItems | Iterable[tuple[str, MirVar]] = (),
        /,
        **keywords: MirVar,
    ) -> None:
        """Update variable bindings and report watched names whose binding changed."""

        if not self.watched:
            super().update(others, **keywords)
            return
        previous = {name: self.get(name) for name in self.watched}
        super().update(others, **keywords)
        for name, old_variable in previous.items():
            if self.get(name) is not old_variable:
                self.rebound.add(name)


class CleanupEntryIndexHost(Protocol):
    """Describe the lowering state and entry queries read by ``CleanupEntryIndex``.

    Every reading of an entry goes through these members, so an answer of the index matches what
    the lowerer reads off the entries at that moment.
    """

    @property
    def cleanup_entries(self) -> list[CleanupEntry]:
        """Return the active cleanup entry list."""
        ...

    @property
    def variables(self) -> dict[str, MirVar]:
        """Return the active variable binding map."""
        ...

    @property
    def current_function(self) -> MirFunction:
        """Return the MIR function currently being lowered."""
        ...

    @property
    def classes(self) -> dict[str, HirClass]:
        """Return the active class table."""
        ...

    @property
    def class_field_guards(self) -> dict[str, tuple[MirVar, MirVar, str]]:
        """Return per-allocation field-guard descriptors for the active function."""
        ...

    def allocation_for_name(self, name: str) -> MirVar | None:
        """Resolve the storage allocation for ``name`` in the active function."""
        ...

    def class_cleanup_entry_state(
        self, entry: CleanupEntry
    ) -> ClassCleanupEntryState | None:
        """Return the pad-sharing state for a class cleanup entry, or ``None``."""
        ...

    def cleanup_entry_has_effect(self, entry: CleanupEntry) -> bool:
        """Report whether emitting cleanup for ``entry`` produces instructions."""
        ...

    def cleanup_entry_is_skipped_at_function_exit(self, entry: CleanupEntry) -> bool:
        """Report whether full-list exit cleanup emits nothing for ``entry``."""
        ...

    def cleanup_entry_is_skipped_in_scope(self, entry: CleanupEntry) -> bool:
        """Report whether scope temporary cleanup emits nothing for ``entry``."""
        ...

    def temp_cleanup_entries_with_effect(self, start: int) -> list[CleanupEntry]:
        """Return compiler temporaries from ``start`` onward that emit cleanup."""
        ...


@dataclass(slots=True)
class _EntryFacts:
    """What the lowerer reads off one cleanup entry, and where the entry is in the list."""

    entry: CleanupEntry
    allocation: MirVar | None
    state: ClassCleanupEntryState | None
    flags: int
    # Index in the entry list; ``-1`` until the index places the entry.
    position: int = -1


class _PrefixSums:
    """Sums of the flags of the entries by position: a Fenwick tree over the entry list.

    The tree is made for a fixed number of positions (``capacity``). The sums of a longer list
    of entries come from a new tree.
    """

    __slots__: tuple[str, ...] = ("_tree", "capacity")

    _tree: list[int]
    capacity: int

    def __init__(self, flags: Sequence[int]) -> None:
        capacity = 16
        while capacity < len(flags):
            capacity *= 2
        self.capacity = capacity
        tree = [0] * (capacity + 1)
        for index, value in enumerate(flags, 1):
            tree[index] = value
        for index in range(1, capacity + 1):
            parent = index + (index & -index)
            if parent <= capacity:
                tree[parent] += tree[index]
        self._tree = tree

    def add(self, position: int, delta: int) -> None:
        """Add ``delta`` to the flags of the entry at ``position``."""

        node = position + 1
        tree = self._tree
        while node <= self.capacity:
            tree[node] += delta
            node += node & -node

    def sum(self, start: int, end: int) -> int:
        """Return the sum of the flags of the entries ``start .. end - 1``."""

        tree = self._tree
        total = 0
        while end > 0:
            total += tree[end]
            end -= end & -end
        while start > 0:
            total -= tree[start]
            start -= start & -start
        return total


@dataclass(slots=True)
class _PadWatch:
    """What a recorded pad was last compared with: which list, after which changes."""

    entries: list[CleanupEntry]
    generation: int
    changes: int


class CleanupEntryIndex:
    """Answer the cleanup questions of the call sites of the function being lowered."""

    # Compare every answer with what reading the entries again gives (tests).
    verify: bool
    _host: CleanupEntryIndexHost
    _entries: list[CleanupEntry]
    _structure_revision: int | None
    _facts: list[_EntryFacts]
    _sums: _PrefixSums
    _by_entry: dict[int, _EntryFacts]
    _by_variable: dict[int, list[_EntryFacts]]
    _by_name: dict[str, list[_EntryFacts]]
    _unallocated_names: set[str]
    _var_map: dict[str, MirVar] | None
    _function: MirFunction | None
    _local_count: int
    _guards: dict[str, tuple[MirVar, MirVar, str]] | None
    _guard_count: int
    _classes: dict[str, HirClass] | None
    _class_count: int
    _read: int
    _changes: list[tuple[int, CleanupEntry]]
    _generation: int
    _watches: dict[int, _PadWatch]

    def __init__(
        self, host: CleanupEntryIndexHost, *, verify: bool = _VERIFY_BY_DEFAULT
    ) -> None:
        self._host = host
        self.verify = verify
        self._entries = CleanupEntryList()
        self._structure_revision = 0
        self._facts = []
        self._sums = _PrefixSums(())
        self._by_entry = {}
        self._by_variable = {}
        self._by_name = {}
        self._unallocated_names = set()
        self._var_map = None
        self._function = None
        self._local_count = 0
        self._guards = None
        self._guard_count = 0
        self._classes = None
        self._class_count = 0
        self._read = OWNERSHIP_CHANGES.first + len(OWNERSHIP_CHANGES.variables)
        self._changes = []
        self._generation = 0
        self._watches = {}

    # -- what the entries destroy --------------------------------------------------

    def range_has_effect(self, start: int, end: int) -> bool:
        """Report whether the cleanup of the entries ``start .. end - 1`` emits an instruction."""

        self._sync()
        bounded_end = min(end, len(self._facts))
        answer = bounded_end > start and bool(
            self._sums.sum(start, bounded_end) & _COUNT_MASK
        )
        if self.verify:
            self._check(
                answer,
                any(
                    self._host.cleanup_entry_has_effect(entry)
                    for entry in self._entries[start:bounded_end]
                ),
            )
        return answer

    def scope_has_effect(self, start: int) -> bool:
        """Report whether a compiler temporary from ``start`` on has a cleanup."""

        self._sync()
        answer = bool(self._scope_flags(start, len(self._facts)))
        if self.verify:
            self._check(
                answer, bool(self._host.temp_cleanup_entries_with_effect(start))
            )
        return answer

    def temp_entries_with_effect(self, start: int) -> list[CleanupEntry]:
        """Return compiler temporaries from ``start`` on whose cleanup emits an instruction."""

        self._sync()
        answer = [
            facts.entry
            for facts in self._facts[start:]
            if facts.flags & _HAS_EFFECT_IN_SCOPE
        ]
        if self.verify:
            self._check(answer, self._host.temp_cleanup_entries_with_effect(start))
        return answer

    def newer_entries_are_silent(self, covered: int, *, is_function_exit: bool) -> bool:
        """Report whether the entries from ``covered`` on emit nothing for a pad lowered here.

        Args:
            covered: Number of entries a recorded pad covers; the entries after them are asked
                about.
            is_function_exit: What such a pad destroys: everything at a function exit, compiler
                temporaries elsewhere.
        """

        self._sync()
        end = len(self._facts)
        flags = self._sums.sum(min(covered, end), end)
        if is_function_exit:
            # Everything that is destroyed at a function exit has to be destroyed by the pad.
            count = (flags >> _EXIT_SHIFT) & _COUNT_MASK
        else:
            count = (flags >> _SCOPE_SHIFT) & _COUNT_MASK
        answer = count == 0
        if self.verify:
            skipped = (
                self._host.cleanup_entry_is_skipped_at_function_exit
                if is_function_exit
                else self._host.cleanup_entry_is_skipped_in_scope
            )
            self._check(answer, all(skipped(entry) for entry in self._entries[covered:end]))
        return answer

    # -- recorded landing pads ------------------------------------------------------

    def pad_to_continue(
        self,
        pads: list[CleanupLandingPad],
        *,
        function: MirFunction,
        parent_unwind_label: str | None,
        start: int,
    ) -> CleanupLandingPad | None:
        """Return the newest recorded pad of ``function`` that a pad lowered here continues into.

        The question and its effect on ``pads`` are those of
        ``find_cleanup_landing_pad_to_continue``; the entries a pad covers are compared with
        their recorded states only when one of them changed since the pad was last compared.
        """

        self._sync()
        compared = list(pads) if self.verify else None
        end = len(self._facts)
        index = len(pads)
        answer: CleanupLandingPad | None = None
        while index:
            index -= 1
            pad = pads[index]
            if pad.function is not function:
                continue
            if pad.parent_unwind_label != parent_unwind_label or pad.start != start:
                continue
            if pad.covered > end or not self._covers(pad):
                del pads[index]
                _ = self._watches.pop(id(pad), None)
                continue
            answer = pad
            break
        if len(self._watches) > 4 * len(pads) + 64:
            # Pads dropped or left behind in another function are not compared again.
            recorded = {id(pad) for pad in pads}
            self._watches = {
                identity: watch
                for identity, watch in self._watches.items()
                if identity in recorded
            }
        if compared is not None:
            expected = find_cleanup_landing_pad_to_continue(
                compared,
                self._entries,
                function=function,
                parent_unwind_label=parent_unwind_label,
                start=start,
                entry_state=self._host.class_cleanup_entry_state,
            )
            self._check(
                answer is expected,
                [id(pad) for pad in pads] == [id(pad) for pad in compared],
            )
        return answer

    def record_pad(
        self,
        pads: list[CleanupLandingPad],
        label: str,
        parent_unwind_label: str | None,
        start: int,
        *,
        is_function_exit: bool,
        end_block: MirBasicBlock,
        continued: CleanupLandingPad | None,
    ) -> CleanupLandingPad | None:
        """Record the pad that was lowered here, or ``None`` when it cannot be described.

        The pad covers every entry from the first one a pad here destroys: all of them at a
        function exit, those from ``start`` on elsewhere. Only class values are described. When
        the pad continues into ``continued``, the entries that pad covers are in the state it
        recorded, so the new pad refers to those states instead of copying them.
        """

        self._sync()
        function = self._host.current_function
        entries = self._entries
        count = len(self._facts)
        first = 0 if is_function_exit else start
        watch = self._watches.get(id(continued)) if continued is not None else None
        # A pad continues into ``continued`` when that pad was compared with this list and
        # none of the entries it covers changed since.
        continued_pad = (
            continued
            if (
                watch is not None
                and continued is not None
                and continued.start == first
                and continued.covered <= count
                and watch.entries is entries
                and watch.generation == self._generation
                and watch.changes == len(self._changes)
            )
            else None
        )
        lower = continued_pad.covered if continued_pad is not None else first
        own_list: list[ClassCleanupEntryState] = []
        for facts in self._facts[lower:]:
            if facts.state is None:
                return None
            own_list.append(facts.state)
        own = tuple(own_list)
        states: EntryStates = (
            ContinuedEntryStates(continued_pad.entry_states, own)
            if continued_pad is not None
            else own
        )
        if self.verify:
            expected = tuple(
                self._host.class_cleanup_entry_state(entry) for entry in entries[first:]
            )
            self._check(
                len(states) == count - first
                and all(
                    state is not None and same_class_cleanup_entry_state(recorded, state)
                    for recorded, state in zip(states, expected, strict=True)
                ),
                True,
            )
        pad = CleanupLandingPad(
            label,
            parent_unwind_label,
            first,
            count,
            states,
            function=function,
            end_block=end_block,
        )
        pads.append(pad)
        self._watches[id(pad)] = _PadWatch(entries, self._generation, len(self._changes))
        return pad

    # -- keeping the readings current ----------------------------------------------

    def _sync(self) -> None:
        """Bring the index up to date with the entry list and with what changed since last time."""

        host = self._host
        entries = host.cleanup_entries
        if (
            entries is not self._entries
            or host.variables is not self._var_map
            or host.current_function is not self._function
        ):
            self._bind(entries)
        elif (
            not isinstance(entries, CleanupEntryList)
            or entries.structure_revision != self._structure_revision
            or len(entries) < len(self._facts)
        ):
            self._place()
        self._index_appended()
        self._refresh()
        if self.verify:
            self._verify_facts()

    def _bind(self, entries: list[CleanupEntry]) -> None:
        """Follow lowering to another entry list, function, or variable scope."""

        host = self._host
        var_map = host.variables
        function = host.current_function
        guards = host.class_field_guards
        classes = host.classes
        if (
            var_map is not self._var_map
            or function is not self._function
            or guards is not self._guards
        ):
            # What was read off the entries so far was read in another function context.
            self._by_entry.clear()
            self._by_variable.clear()
            self._by_name.clear()
            self._unallocated_names.clear()
            self._guards = guards
            self._guard_count = len(guards)
            self._classes = classes
            self._class_count = len(classes)
            self._local_count = len(function.locals)
        self._entries = entries
        self._var_map = var_map
        self._function = function
        self._place()

    def _place(self) -> None:
        """Read the entries of the list again at the positions they have now."""

        entries = self._entries
        facts: list[_EntryFacts] = []
        for position, entry in enumerate(entries):
            item = self._facts_of(entry, placed=facts)
            item.position = position
            facts.append(item)
        self._facts = facts
        self._sums = _PrefixSums([item.flags for item in facts])
        self._structure_revision = (
            entries.structure_revision
            if isinstance(entries, CleanupEntryList)
            else None
        )
        # Positions recorded so far may mean other entries now.
        self._generation += 1
        if len(self._by_entry) > 2 * len(facts) + 64:
            # Entries of lists the lowering left behind are not read again from here on.
            self._by_entry = {id(item.entry): item for item in facts}
            self._by_variable = {}
            self._by_name = {}
            self._unallocated_names = set()
            for item in facts:
                self._follow(item)

    def _index_appended(self) -> None:
        """Read the entries appended to the list since last time."""

        facts = self._facts
        entries = self._entries
        for position in range(len(facts), len(entries)):
            item = self._facts_of(entries[position], placed=facts)
            item.position = position
            if position >= self._sums.capacity:
                # Twice the room, so that placing the entries one by one costs a bounded total.
                room = [placed.flags for placed in facts]
                self._sums = _PrefixSums(room + [0] * len(room))
            facts.append(item)
            self._sums.add(position, item.flags)

    def _facts_of(
        self, entry: CleanupEntry, *, placed: Sequence[_EntryFacts]
    ) -> _EntryFacts:
        """Return what was read off ``entry``, reading it now if not yet placed separately."""

        facts = self._by_entry.get(id(entry))
        if facts is None or facts.entry is not entry:
            facts = self._read_entry(entry)
            self._by_entry[id(entry)] = facts
            self._follow(facts)
            return facts
        if 0 <= facts.position < len(placed) and placed[facts.position] is facts:
            duplicate = self._read_entry(entry)
            self._follow(duplicate)
            return duplicate
        return facts

    def _follow(self, facts: _EntryFacts) -> None:
        """Have ``facts`` read again when its variable, its name, or its entry changes."""

        allocation = facts.allocation
        name = facts.entry.variable_name
        if allocation is not None:
            self._by_variable.setdefault(id(allocation), []).append(facts)
        else:
            self._unallocated_names.add(name)
        self._by_name.setdefault(name, []).append(facts)
        if isinstance(self._var_map, WatchedVariableMap):
            self._var_map.watched.add(name)

    def _refresh(self) -> None:
        """Read again every entry whose reading may have changed since the last use."""

        host = self._host
        # Step 1: ownership flags. A reader that fell behind the front of the record looks at
        # every entry of its own again.
        record = OWNERSHIP_CHANGES
        first = record.first
        if self._read < first:
            for facts in tuple(self._by_entry.values()):
                self._read_facts(facts)
        else:
            for variable in record.variables[self._read - first :]:
                for facts in self._by_variable.get(id(variable), ()):
                    if facts.allocation is variable:
                        self._read_facts(facts)
        self._read = first + len(record.variables)
        # Step 2: the storage names are bound to, including deferred function-local slots.
        var_map = self._var_map
        if not isinstance(var_map, WatchedVariableMap):
            for facts in tuple(self._by_entry.values()):
                if host.allocation_for_name(facts.entry.variable_name) is not facts.allocation:
                    self._read_facts(facts)
        elif var_map.rebound:
            for name in tuple(var_map.rebound):
                for facts in self._by_name.get(name, ()):
                    self._read_facts(facts)
            var_map.rebound.clear()
        locals_count = len(host.current_function.locals)
        if locals_count < self._local_count:
            self._local_count = locals_count
            for facts in tuple(self._by_entry.values()):
                self._read_facts(facts)
        elif locals_count > self._local_count:
            self._local_count = locals_count
            if self._unallocated_names:
                for name in tuple(self._unallocated_names):
                    if host.allocation_for_name(name) is not None:
                        for facts in self._by_name.get(name, ()):
                            self._read_facts(facts)
        # Step 3: field guards and classes change what a class entry reads.
        guards = host.class_field_guards
        classes = host.classes
        if (
            guards is not self._guards
            or len(guards) != self._guard_count
            or classes is not self._classes
            or len(classes) != self._class_count
        ):
            self._guards = guards
            self._guard_count = len(guards)
            self._classes = classes
            self._class_count = len(classes)
            for facts in tuple(self._by_entry.values()):
                if facts.entry.kind == "class":
                    self._read_facts(facts)

    def _read_entry(self, entry: CleanupEntry) -> _EntryFacts:
        """Return what the lowerer reads off ``entry`` now."""

        host = self._host
        return _EntryFacts(
            entry=entry,
            allocation=host.allocation_for_name(entry.variable_name),
            state=host.class_cleanup_entry_state(entry),
            flags=self._flags_of(entry),
        )

    def _flags_of(self, entry: CleanupEntry) -> int:
        """Return the three counts of ``entry`` as the lowerer reads them now."""

        host = self._host
        has_effect = host.cleanup_entry_has_effect(entry)
        return (
            _HAS_EFFECT * has_effect
            + _HAS_EFFECT_IN_SCOPE
            * (has_effect and entry.variable_name.startswith("%"))
            + _IS_DESTROYED_AT_EXIT
            * (not host.cleanup_entry_is_skipped_at_function_exit(entry))
        )

    def _read_facts(self, facts: _EntryFacts) -> None:
        """Read the entry of ``facts`` again and note what is different."""

        host = self._host
        entry = facts.entry
        name = entry.variable_name
        allocation = host.allocation_for_name(name)
        state = host.class_cleanup_entry_state(entry)
        flags = self._flags_of(entry)
        position = facts.position
        placed = 0 <= position < len(self._facts) and self._facts[position] is facts
        if allocation is not facts.allocation:
            facts.allocation = allocation
            if allocation is not None:
                self._by_variable.setdefault(id(allocation), []).append(facts)
                if all(
                    tracked.allocation is not None
                    for tracked in self._by_name.get(name, ())
                ):
                    self._unallocated_names.discard(name)
            else:
                self._unallocated_names.add(name)
        previous = facts.state
        if (
            previous is None
            or state is None
            or not same_class_cleanup_entry_state(previous, state)
        ):
            # The object of an unchanged state stays: recorded pads compare by object.
            facts.state = state
            if placed:
                self._changes.append((position, entry))
                if len(self._changes) > _CHANGE_LIMIT:
                    # Every pad is compared with its entries again before the list refills.
                    self._changes.clear()
                    self._generation += 1
        if flags != facts.flags:
            if placed:
                self._sums.add(position, flags - facts.flags)
            facts.flags = flags

    def _covers(self, pad: CleanupLandingPad) -> bool:
        """Report whether the entries a pad covers are in the state it recorded."""

        watch = self._watches.get(id(pad))
        changes = self._changes
        if (
            watch is None
            or watch.entries is not self._entries
            or watch.generation != self._generation
        ):
            return self._compare(pad)
        start = pad.start
        covered = pad.covered
        entries = self._entries
        for position, entry in changes[watch.changes :]:
            if start <= position < covered and entries[position] is entry:
                return self._compare(pad)
        watch.changes = len(changes)
        return True

    def _compare(self, pad: CleanupLandingPad) -> bool:
        """Compare a pad with the entries it covers, entry by entry."""

        facts = self._facts
        position = pad.start
        for recorded in pad.entry_states:
            if position >= len(facts):
                return False
            state = facts[position].state
            if state is None:
                return False
            if state is not recorded:
                if not same_class_cleanup_entry_state(recorded, state):
                    return False
                # The same destruction: keep the object the pad recorded.
                facts[position].state = recorded
            position += 1
        self._watches[id(pad)] = _PadWatch(
            self._entries, self._generation, len(self._changes)
        )
        return True

    # -- comparing an answer with reading the entries again -------------------------

    def _scope_flags(self, start: int, end: int) -> int:
        return (self._sums.sum(start, end) >> _SCOPE_SHIFT) & _COUNT_MASK

    def _verify_facts(self) -> None:
        """Report a kept reading that differs from what the lowerer reads now."""

        self._check(
            self._sums.sum(0, len(self._facts)),
            sum(placed.flags for placed in self._facts),
        )
        for facts in self._facts:
            self._check(
                facts.allocation
                is self._host.allocation_for_name(facts.entry.variable_name),
                True,
            )
            state = self._host.class_cleanup_entry_state(facts.entry)
            self._check(
                (facts.state is None and state is None)
                or (
                    facts.state is not None
                    and state is not None
                    and same_class_cleanup_entry_state(facts.state, state)
                ),
                True,
            )
            self._check(facts.flags, self._flags_of(facts.entry))
            self._check(self._facts[facts.position] is facts, True)

    def _check(self, actual: object, expected: object) -> None:
        """Raise when the answer of the index is not what reading the entries again gives."""

        if actual != expected:
            raise AssertionError(
                f"the cleanup entry index answered {actual!r} where the entries give {expected!r}"
            )
