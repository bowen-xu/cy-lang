"""Share the destruction of cleanup landing pads between the call sites of a function.

A function lowered without the runtime cleanup stack gives every call site that may unwind a
landing pad of its own, which destroys every owned value alive at the call. Call sites that have
the same values alive in the same ownership state need the same destruction, so the pad of one
of them serves all of them: each pad still destroys everything alive at its calls and ends the
exception once.

A call site that owns those values plus newer ones gets a pad that destroys only the newer
values and then continues into the body of the earlier pad, which destroys the rest
(``separate_cleanup_landing_pad_body``). Only class values are described
(``ClassCleanupEntryState``): a pad is recorded, and looked up, only while every value it covers
is a class value, but the newer values a pad destroys itself may be of any kind. A pad serves
the function it was lowered in only.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from typing import cast, overload, override

from cyc.hir.nodes import HirUrefType
from cyc.mir.cleanup_models import (
    CleanupEntry,
    CleanupKind,
    mir_hir_type,
    required_class_cleanup_metadata,
)
from cyc.mir.eh import (
    MirBeginCatchInstr,
    MirExceptionSlot,
    MirLandingPad,
    MirResumeTerminator,
    MirRethrowTerminator,
    is_exception_slot_instruction,
    load_exception_slot,
    store_exception_slot,
)
from cyc.mir.ir import (
    MirBasicBlock,
    MirFunction,
    MirInstr,
    MirInstruction,
    MirOperand,
    MirVar,
    Opcode,
)

__all__: list[str] = [
    "ClassCleanupEntryState",
    "CleanupLandingPad",
    "ContinuedEntryStates",
    "EntryStates",
    "class_cleanup_entry_state",
    "cleanup_entry_has_effect",
    "cleanup_entry_is_skipped_at_function_exit",
    "cleanup_landing_pad_entry_states",
    "cleanup_owner_moved",
    "find_cleanup_landing_pad",
    "find_cleanup_landing_pad_to_continue",
    "same_class_cleanup_entry_state",
    "separate_cleanup_landing_pad_body",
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


class ContinuedEntryStates(Sequence[ClassCleanupEntryState]):
    """The entry states a pad covers when it continues into another pad.

    The states of the entries the other pad covers are that pad's ``entry_states``, not a copy
    of them: a pad holds the states of the entries it destroys itself only, so recording a
    chain of pads takes time that does not grow with the length of the chain. The sequence
    reads like the tuple it stands for and compares equal to it.
    """

    __slots__: tuple[str, ...] = ("_continued", "_own")

    _continued: EntryStates
    _own: tuple[ClassCleanupEntryState, ...]

    def __init__(
        self, continued: EntryStates, own: tuple[ClassCleanupEntryState, ...]
    ) -> None:
        self._continued = continued
        self._own = own

    def _chunks(self) -> list[tuple[ClassCleanupEntryState, ...]]:
        """Return the tuples of states, from the pad that ends the chain up to this one."""

        chunks = [self._own]
        continued = self._continued
        while isinstance(continued, ContinuedEntryStates):
            chunks.append(continued._own)
            continued = continued._continued
        chunks.append(continued)
        chunks.reverse()
        return chunks

    @override
    def __len__(self) -> int:
        return len(self._continued) + len(self._own)

    @override
    def __iter__(self) -> Iterator[ClassCleanupEntryState]:
        for chunk in self._chunks():
            yield from chunk

    @overload
    def __getitem__(self, index: int) -> ClassCleanupEntryState: ...

    @overload
    def __getitem__(
        self, index: slice
    ) -> tuple[ClassCleanupEntryState, ...]: ...

    @override
    def __getitem__(
        self, index: int | slice
    ) -> ClassCleanupEntryState | tuple[ClassCleanupEntryState, ...]:
        if isinstance(index, slice):
            return tuple(self)[index]
        length = len(self)
        if index < 0:
            index += length
        if not 0 <= index < length:
            raise IndexError("entry state index out of range")
        for chunk in self._chunks():
            if index < len(chunk):
                return chunk[index]
            index -= len(chunk)
        raise IndexError("entry state index out of range")

    @override
    def __eq__(self, other: object) -> bool:
        if isinstance(other, ContinuedEntryStates):
            other = tuple(other)
        if isinstance(other, tuple):
            return tuple(self) == other
        return NotImplemented

    @override
    def __repr__(self) -> str:
        return repr(tuple(self))


# The states a pad covers: one tuple, or the states of another pad followed by its own.
EntryStates = tuple[ClassCleanupEntryState, ...] | ContinuedEntryStates


@dataclass(slots=True)
class CleanupLandingPad:
    """A cleanup landing pad of ``function`` that later call sites may use.

    The pad was emitted while the cleanup list of ``function`` held ``covered`` entries. What it
    destroys comes from the entries ``start .. covered - 1``, in reverse order: all of them when
    it continues into no other pad, only those above the pad it continues into otherwise. The
    destruction may run through several blocks; ``end_block`` is the one that ends the exception
    or branches into the body of that other pad.

    Once a later pad continues into it, the block of the landing pad holds the landing pad and a
    prologue only, and the destruction starts in the block ``body_label``
    (``separate_cleanup_landing_pad_body``).
    """

    label: str
    parent_unwind_label: str | None
    start: int
    covered: int
    entry_states: EntryStates
    # Left out of equality and of the repr: a function is compared block by block.
    function: MirFunction = field(compare=False, repr=False)
    end_block: MirBasicBlock = field(compare=False, repr=False)
    body_label: str | None = None


def cleanup_owner_moved(kind: CleanupKind, allocation: MirVar | None) -> bool:
    """Report whether cleanup ownership for ``kind`` has already been transferred."""

    if allocation is None:
        return False
    if kind == "array":
        return allocation.cleanup_ownership_was_moved("array")
    if kind == "variant":
        return allocation.cleanup_ownership_was_moved("variant")
    if kind == "class":
        return allocation.cleanup_ownership_was_moved("class")
    if kind == "callable":
        return allocation.callable_environment_was_moved
    if kind == "tuple":
        return allocation.tuple_environment_was_moved
    return False


def class_cleanup_entry_state(
    entry: CleanupEntry,
    *,
    allocation: MirVar | None,
    class_field_guards: Mapping[str, tuple[MirVar, MirVar, str]],
) -> ClassCleanupEntryState | None:
    """Describe the destruction of a class cleanup entry, or ``None`` for other kinds."""

    if entry.kind != "class":
        return None
    metadata = required_class_cleanup_metadata(entry)
    flag = metadata.initialized_flag
    return ClassCleanupEntryState(
        entry=entry,
        class_name=metadata.class_name,
        flag=flag,
        flag_type=None if flag is None else mir_hir_type(flag),
        allocation=allocation,
        moved=cleanup_owner_moved("class", allocation),
        field_guard=(
            None if allocation is None else class_field_guards.get(allocation.name)
        ),
    )


def cleanup_entry_has_effect(
    entry: CleanupEntry,
    *,
    allocation: MirVar | None,
    class_has_cleanup_effect: Callable[[str], bool],
) -> bool:
    """Report whether emitting cleanup for ``entry`` produces instructions."""

    if cleanup_owner_moved(entry.kind, allocation):
        return False
    if entry.kind == "class":
        class_name = required_class_cleanup_metadata(entry).class_name
        return class_name is not None and class_has_cleanup_effect(class_name)
    return True


def cleanup_entry_is_skipped_at_function_exit(
    entry: CleanupEntry,
    *,
    allocation: MirVar | None,
) -> bool:
    """Report whether full-list exit cleanup emits nothing for ``entry``."""

    if cleanup_owner_moved(entry.kind, allocation):
        return True
    return (
        entry.kind == "class"
        and required_class_cleanup_metadata(entry).class_name is None
    )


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


def find_cleanup_landing_pad_to_continue(
    pads: list[CleanupLandingPad],
    entries: Sequence[CleanupEntry],
    *,
    function: MirFunction,
    parent_unwind_label: str | None,
    start: int,
    entry_state: Callable[[CleanupEntry], ClassCleanupEntryState | None],
) -> CleanupLandingPad | None:
    """Return the newest recorded pad of ``function`` that a pad for ``entries`` would build on.

    Such a pad has the same parent and start, finds the entries it covers in the state they had
    when it was emitted, and covers no more entries than ``entries`` holds. A pad for ``entries``
    unwinds to it when nothing newer is left to destroy, and otherwise destroys what is newer
    itself and continues into its body. Pads whose own entries changed are removed on the way:
    they describe values that are gone. A pad of another function, lowered in between with the
    same list of pads, is left alone.

    Only the newest pad of that parent and start is returned. The pads recorded before it cover
    no more entries, unless the cleanup list shrank in between; leaving them alone costs nothing
    but a few more instructions in the pad that continues into the newest one.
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
        return pad
    return None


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
    when it was emitted, and every entry newer than those emits nothing for a pad here, so the
    call can unwind to it. Pads whose own entries changed are removed on the way: they describe
    values that are gone. A pad of another function, lowered in between with the same list of
    pads, is left alone.

    Only the newest pad of that parent and start is examined beyond its own entries: the pads
    recorded before it cover no more entries, unless the cleanup list shrank in between, so an
    entry that is live for the newest pad is live for all of them. A pad left unused for that
    reason only costs a pad of its own.
    """
    pad = find_cleanup_landing_pad_to_continue(
        pads,
        entries,
        function=function,
        parent_unwind_label=parent_unwind_label,
        start=start,
        entry_state=entry_state,
    )
    if pad is None:
        return None
    if not all(newer_entry_is_silent(entry) for entry in entries[pad.covered :]):
        return None
    return pad.label


def separate_cleanup_landing_pad_body(function: MirFunction, pad: CleanupLandingPad) -> str:
    """Split the block of ``pad`` into its landing pad and its body; return the body label.

    The first call leaves the landing pad in the block of ``pad`` with a prologue that keeps a
    value of the exception in its slot, and moves the destruction into a new block that goes on
    to the blocks it ran through before. Where the pad ends the exception it now reads the value
    back, because the exception may have entered through any landing pad that continues into the
    body. A pad that already continues into another one keeps the prologue it was emitted with.
    Later calls return the label of the body.

    Raises:
        TypeError: If the block of the pad does not have the shape the pad builders give it.
    """
    if pad.body_label is not None:
        return pad.body_label
    landing_block = function.blocks[pad.label]
    end_block = pad.end_block
    instructions = landing_block.instructions
    landing_terminator = landing_block.terminator
    # What is added here belongs to the pad, not to the call site whose pad continues into it,
    # so it takes the location of what the pad was emitted with.
    span = function.debug_span_for(instructions[0] if instructions else landing_terminator)
    body = function.new_block(f"{pad.label}_body")
    with function.push_debug_span(span):
        split = _prepare_prologue(function, pad, landing_block)
        # Step 1: The landing pad has to stay the first instruction of its block, so the
        # prologue stays with it and only the destruction moves.
        moved = list(instructions[split.prologue_length :])
        del instructions[split.prologue_length :]
        landing_block.terminator = MirInstr(
            opcode=Opcode.BR, lhs=MirOperand(kind="const", value=body.label)
        )
        # Step 2: The destruction starts in the body and goes on where it went on before. Where
        # the pad ends the exception that block now reads the value back first, whether it is
        # the body itself or a block the destruction reaches.
        body.terminator = landing_terminator
        # Appending stamps an instruction with the location that is active now. That is the
        # location of the pad, which the moved instructions carry or never had one at all.
        body.instructions.extend(moved)
        if split.end is not None:
            if end_block is landing_block:
                end_block = body
                body.cleanup_emitted_start = landing_block.cleanup_emitted_start
                landing_block.cleanup_emitted_start = None
            end_block.instructions.append(split.end.load)
            end_block.terminator = split.end.terminator
    pad.body_label = body.label
    return body.label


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


def _prologue_length(instructions: Sequence[MirInstruction]) -> int:
    """Return how many leading instructions of a landing block pass a value of the exception on."""

    count = 0
    for instruction in instructions:
        if not isinstance(instruction, MirBeginCatchInstr) and not (
            isinstance(instruction, MirInstr) and instruction.opcode is Opcode.EH_SLOT_STORE
        ):
            break
        count += 1
    return count


@dataclass(frozen=True, slots=True)
class _ExceptionEnd:
    """How a split landing pad ends the exception: the value it reads back, then the terminator."""

    load: MirInstr
    terminator: MirResumeTerminator | MirRethrowTerminator


@dataclass(frozen=True, slots=True)
class _SplitPad:
    """How a landing pad continues once its block is split into the landing pad and a body."""

    prologue_length: int
    # ``None`` for a pad that continues into another pad and ends no exception itself.
    end: _ExceptionEnd | None


def _prepare_prologue(
    function: MirFunction, pad: CleanupLandingPad, landing_block: MirBasicBlock
) -> _SplitPad:
    """Complete the prologue of ``landing_block`` and build how the pad ends the exception.

    A pad that ends the exception itself gets a prologue that keeps the value of the exception
    and an ending that reads it back. A pad that continues into another one already has such a
    prologue and ends no exception.
    """

    instructions = landing_block.instructions
    prologue_length = _prologue_length(instructions)
    ending = pad.end_block.terminator
    if isinstance(ending, MirResumeTerminator):
        landing_pad = cast("MirLandingPad", function.landing_blocks[pad.label])
        if landing_pad.result is None:
            raise TypeError(f"landing pad {pad.label!r} has no result to resume with")
        instructions.insert(
            0, store_exception_slot(MirExceptionSlot.LANDING_PAD_VALUE, landing_pad.result)
        )
        entered = function.new_var(f"{pad.label}_entered")
        return _SplitPad(
            prologue_length + 1,
            _ExceptionEnd(
                load_exception_slot(MirExceptionSlot.LANDING_PAD_VALUE, dest=entered),
                MirResumeTerminator(landing_pad=entered),
            ),
        )
    if isinstance(ending, MirRethrowTerminator):
        first = instructions[0] if instructions else None
        if not isinstance(first, MirBeginCatchInstr) or first.dest is None:
            raise TypeError(f"landing pad {pad.label!r} rethrows without a caught exception")
        instructions.insert(1, store_exception_slot(MirExceptionSlot.CAUGHT_EXCEPTION, first.dest))
        entered = function.new_var(f"{pad.label}_entered")
        entered.type = HirUrefType()
        return _SplitPad(
            prologue_length + 1,
            _ExceptionEnd(
                load_exception_slot(MirExceptionSlot.CAUGHT_EXCEPTION, dest=entered),
                MirRethrowTerminator(
                    caught_exception=entered,
                    unwind_label=ending.unwind_label,
                    normal_label=ending.normal_label,
                ),
            ),
        )
    if prologue_length == 0 or not any(
        is_exception_slot_instruction(instruction) for instruction in instructions[:prologue_length]
    ):
        raise TypeError(
            f"landing pad {pad.label!r} ends the exception in an unknown way and keeps no value "
            + "of it for the landing pad it continues into"
        )
    return _SplitPad(prologue_length, None)
