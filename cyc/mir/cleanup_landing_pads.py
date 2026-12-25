"""Share one cleanup landing pad between call sites that need the same cleanup.

A function lowered without the runtime cleanup stack gives every call site that may unwind a
landing pad of its own, which destroys every owned value alive at the call. Call sites that have
the same values alive in the same ownership state need the same destruction, so the pad of one
of them serves all of them: each pad still destroys everything alive at its calls and rethrows
once. Only class values are described (``ClassCleanupEntryState``); a call site with any other
owned value alive keeps a pad of its own. A pad serves the function it was lowered in only.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from typing import cast

from cyc.mir.cleanup_models import CleanupEntry
from cyc.mir.ir import MirFunction, MirVar

__all__: list[str] = [
    "ClassCleanupEntryState",
    "CleanupLandingPad",
    "cleanup_landing_pad_entry_states",
    "find_cleanup_landing_pad",
    "same_class_cleanup_entry_state",
]


@dataclass(frozen=True, slots=True, eq=False)
class ClassCleanupEntryState:
    """Everything the destruction of one class cleanup entry reads when it is emitted.

    Two states stand for the same destruction when their object fields are the same objects
    (``same_class_cleanup_entry_state``). Dataclass equality is switched off on purpose:
    ``CleanupEntry`` and ``MirVar`` compare by value, and an equal value in other storage is
    another destruction.
    """

    entry: CleanupEntry
    class_name: str | None
    flag: MirVar | None
    flag_type: object | None
    allocation: MirVar | None
    moved: bool
    field_guard: tuple[MirVar, MirVar, str] | None


@dataclass(frozen=True, slots=True)
class CleanupLandingPad:
    """A landing pad that destroys the class values owned at call sites of ``function``.

    The pad was emitted while the cleanup list of ``function`` held ``covered`` entries. It
    destroys the owned class values among the entries ``start .. covered - 1`` in reverse order,
    then resumes the exception or rethrows it to ``parent_unwind_label``.
    """

    label: str
    parent_unwind_label: str | None
    start: int
    covered: int
    entry_states: tuple[ClassCleanupEntryState, ...]
    # Left out of equality and of the repr: a function is compared block by block.
    function: MirFunction = field(compare=False, repr=False)


def same_class_cleanup_entry_state(
    left: ClassCleanupEntryState,
    right: ClassCleanupEntryState,
) -> bool:
    """Report whether the lowering emits the same destruction for two entry states."""

    return (
        left.entry is right.entry
        and left.class_name == right.class_name
        and left.flag is right.flag
        and left.flag_type is right.flag_type
        and left.allocation is right.allocation
        and left.moved == right.moved
        and left.field_guard is right.field_guard
    )


def cleanup_landing_pad_entry_states(
    entries: Sequence[CleanupEntry],
    start: int,
    entry_state: Callable[[CleanupEntry], ClassCleanupEntryState | None],
) -> tuple[ClassCleanupEntryState, ...] | None:
    """Return the states of ``entries[start:]``, or ``None`` when one of them has no state."""

    states = tuple(entry_state(entry) for entry in entries[start:])
    if any(state is None for state in states):
        return None
    return cast("tuple[ClassCleanupEntryState, ...]", states)


def _covers_unchanged_entries(
    pad: CleanupLandingPad,
    entries: Sequence[CleanupEntry],
    entry_state: Callable[[CleanupEntry], ClassCleanupEntryState | None],
) -> bool:
    """Report whether the entries a pad covers are in the state they had when it was emitted."""

    for offset, state in enumerate(pad.entry_states):
        current = entry_state(entries[pad.start + offset])
        if current is None or not same_class_cleanup_entry_state(state, current):
            return False
    return True


def find_cleanup_landing_pad(
    pads: list[CleanupLandingPad],
    entries: Sequence[CleanupEntry],
    *,
    function: MirFunction,
    parent_unwind_label: str | None,
    start: int,
    entry_state: Callable[[CleanupEntry], ClassCleanupEntryState | None],
    newer_entry_is_silent: Callable[[CleanupEntry], bool],
) -> str | None:
    """Return the label of a recorded pad of ``function`` that a pad for ``entries`` would repeat.

    Such a pad has the same parent and start, finds the entries it covers in the state they had
    when it was emitted, and every entry newer than those emits nothing for a pad here. Pads
    whose own entries changed are removed on the way: they describe values that are gone. A pad
    of another function, lowered in between with the same list of pads, is left alone.

    Only the newest pad of that parent and start is examined beyond its own entries: the pads
    recorded before it cover no more entries, unless the cleanup list shrank in between, so an
    entry that is live for the newest pad is live for all of them. A pad left unused for that
    reason only costs a pad of its own.
    """
    end = len(entries)
    index = len(pads)
    while index:
        index -= 1
        pad = pads[index]
        if pad.function is not function:
            continue
        if pad.parent_unwind_label != parent_unwind_label or pad.start != start:
            continue
        if pad.covered > end or not _covers_unchanged_entries(pad, entries, entry_state):
            del pads[index]
            continue
        covered = pad.covered
        if all(newer_entry_is_silent(entry) for entry in entries[covered:end]):
            return pad.label
        return None
    return None
