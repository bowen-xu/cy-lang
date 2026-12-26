"""MIR data structures for zero-cost exception lowering.

These structures model exception control flow directly: invoke edges, landing
pads, catch dispatch, cleanup, and resume edges live in MIR instead of being
encoded as ordinary post-call status checks.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import TypeGuard

from cyc.eh_abi import EH_PERSONALITY_SYMBOL
from cyc.hir.nodes import HirPrimitiveType, HirType, HirUrefType, PrimitiveKind
from cyc.mir.cleanup_models import (
    ArrayCleanupPayload,
    TupleCleanupPayload,
    VariantCleanupPayload,
)
from cyc.mir.ir import (
    MirBasicBlock,
    MirFunction,
    MirInstr,
    MirInstruction,
    MirOperand,
    MirTerminator,
    MirVar,
    Opcode,
)

DEFAULT_EH_PERSONALITY = EH_PERSONALITY_SYMBOL

# Region a ``finally`` body is lowered in when it runs for an exception that reached the clause
# and it contains calls that may unwind. Its landing pad ends the pending exception and
# forwards what the body raised; it destroys nothing the body owns.
FINALLY_BODY_UNWIND_REGION_NAME = "zero_finally_call"

__all__: list[str] = [
    "DEFAULT_EH_PERSONALITY",
    "FINALLY_BODY_UNWIND_REGION_NAME",
    "MirAggregateFreeInvokeTerminator",
    "MirBeginCatchInstr",
    "MirBuildStrValueInstr",
    "MirCatchClause",
    "MirCatchCleanupLayout",
    "MirCatchDispatchTerminator",
    "MirCatchLandingSequence",
    "MirCaughtExceptionField",
    "MirCaughtExceptionFieldInstr",
    "MirCleanupAction",
    "MirCleanupKind",
    "MirEHRegion",
    "MirEndCatchInstr",
    "MirExceptionSlot",
    "MirHeapDeleteInvokeTerminator",
    "MirInvokeTerminator",
    "MirIteratorNextEHLayout",
    "MirLandingPad",
    "MirReportUnraisableInstr",
    "MirResumeTerminator",
    "MirRethrowTerminator",
    "MirThrowTerminator",
    "MirTryCatchLayout",
    "build_catch_cleanup_layout",
    "build_catch_landing_sequence",
    "build_iterator_next_eh_layout",
    "build_try_catch_layout",
    "exception_slot",
    "exception_slot_dest",
    "exception_slot_source",
    "is_exception_slot_instruction",
    "load_exception_slot",
    "store_exception_slot",
]


class MirCleanupKind(Enum):
    """Cleanup action that can run on normal and/or exceptional exits."""

    DESTROY_LOCAL = "destroy_local"
    DESTROY_TEMPORARY = "destroy_temporary"
    FINALLY_BODY = "finally_body"
    CUSTOM = "custom"


@dataclass(frozen=True)
class MirCleanupAction:
    """One cleanup action owned by an EH region."""

    kind: MirCleanupKind
    target: MirVar | str | None = None
    type: HirType | None = None
    label: str | None = None


@dataclass(frozen=True)
class MirCatchClause:
    """One catch clause in MIR EH metadata."""

    type_name: str | None
    type_id: int | None
    target_label: str
    binding_name: str | None = None

    @property
    def catches_all(self) -> bool:
        """Report whether this catch accepts all exception types."""

        return self.type_name is None and self.type_id is None


@dataclass
class MirLandingPad:
    """Landing block metadata for one EH region."""

    label: str
    result: MirVar | None = None
    cleanup: bool = False
    catches: list[MirCatchClause] = field(default_factory=list)
    resume_label: str | None = None

    def catches_type(self, type_name: str | None, type_id: int | None = None) -> bool:
        """Report whether the landing pad contains matching catch clauses."""

        for clause in self.catches:
            if clause.catches_all:
                return True
            if type_name is not None and clause.type_name == type_name:
                return True
            if type_id is not None and clause.type_id == type_id:
                return True
        return False


@dataclass
class MirEHRegion:
    """Structured EH region containing catch and cleanup metadata."""

    name: str
    landing_pad: MirLandingPad
    cleanup_actions: list[MirCleanupAction] = field(default_factory=list)
    parent: str | None = None
    cleanup_start: int | None = None

    @property
    def landing_label(self) -> str:
        """Return the basic block label of the current region's landing pad."""

        return self.landing_pad.label


@dataclass(frozen=True)
class MirInvokeTerminator(MirTerminator):
    """Terminator form for a call that may unwind in zero-cost EH mode."""

    callee: MirOperand
    args: tuple[MirVar, ...]
    normal_label: str
    unwind_label: str
    dest: MirVar | None = None
    return_type: HirType | None = None


@dataclass(frozen=True)
class MirHeapDeleteInvokeTerminator(MirTerminator):
    """A heap deletion with explicit normal and exception control-flow edges."""

    instruction: MirInstr
    normal_label: str
    unwind_label: str


@dataclass(frozen=True)
class MirAggregateFreeInvokeTerminator(MirTerminator):
    """An aggregate cleanup with explicit normal and unwind edges."""

    slot: MirVar
    payload: TupleCleanupPayload | ArrayCleanupPayload | VariantCleanupPayload
    normal_label: str
    unwind_label: str


@dataclass(frozen=True)
class MirResumeTerminator(MirTerminator):
    """Terminator form for resuming exception propagation from a landing pad."""

    landing_pad: MirVar


@dataclass(frozen=True)
class MirThrowTerminator(MirTerminator):
    """Terminator form for throwing through the active zero-cost EH region."""

    exception_object: MirVar | None
    unwind_label: str | None
    normal_label: str | None = None


@dataclass(frozen=True)
class MirRethrowTerminator(MirTerminator):
    """Terminator form for rethrowing the current caught exception."""

    caught_exception: MirVar
    unwind_label: str | None = None
    normal_label: str | None = None


@dataclass(frozen=True)
class MirCatchDispatchTerminator(MirTerminator):
    """Terminator form for dispatching a caught exception by stable type id."""

    type_id: MirVar
    catches: tuple[MirCatchClause, ...]
    unmatched_label: str

    @property
    def catch_all_label(self) -> str | None:
        """Return the catch-all branch label, or ``None`` if absent."""

        for clause in self.catches:
            if clause.catches_all:
                return clause.target_label
        return None

    @property
    def default_label(self) -> str:
        """Return the default target label for catch dispatch."""

        return self.catch_all_label or self.unmatched_label

    def exact_type_cases(self) -> tuple[tuple[int, str], ...]:
        """Return the exact branch table with stable exception type IDs."""

        return tuple(
            (clause.type_id, clause.target_label)
            for clause in self.catches
            if clause.type_id is not None
        )


@dataclass(frozen=True)
class MirBeginCatchInstr(MirInstruction):
    """Instruction form for entering a catch block from a landing pad value."""

    landing_pad: MirVar
    dest: MirVar | None = None


class MirExceptionSlot(Enum):
    """Function-level slot in which a landing pad keeps a value of the exception for a cleanup body.

    A cleanup body reached from several landing pads cannot use the SSA result of the
    ``landingpad`` or ``begin_catch`` of any one of them. Each landing pad keeps the value
    in the slot of its function before it branches into the body, and the body reads it back.
    """

    LANDING_PAD_VALUE = "landing_pad_value"
    CAUGHT_EXCEPTION = "caught_exception"


class MirCaughtExceptionField(Enum):
    """Field that can be read from a runtime caught exception object."""

    TYPE_ID = "type_id"
    MESSAGE_PTR = "message_ptr"
    MESSAGE_LEN = "message_len"
    PAYLOAD = "payload"


@dataclass(frozen=True)
class MirCaughtExceptionFieldInstr(MirInstruction):
    """Instruction form for reading one field from a caught exception object."""

    caught_exception: MirVar
    field: MirCaughtExceptionField
    dest: MirVar


@dataclass(frozen=True)
class MirBuildStrValueInstr(MirInstruction):
    """Instruction form for building a Cy str value from ptr and length."""

    ptr: MirVar
    length: MirVar
    dest: MirVar


@dataclass(frozen=True)
class MirEndCatchInstr(MirInstruction):
    """Instruction form for leaving the current catch block."""


@dataclass(frozen=True)
class MirReportUnraisableInstr(MirInstruction):
    """Instruction form for reporting an uncaught exception from a destructor."""

    context: str
    type_id: MirVar
    message_ptr: MirVar
    message_len: MirVar
    exception_type_names: tuple[tuple[int, str], ...]


@dataclass(frozen=True)
class MirCatchLandingSequence:
    """Standard MIR values produced while entering a zero-cost catch dispatch."""

    landing_pad: MirLandingPad
    caught_exception: MirVar
    type_id: MirVar
    message_ptr: MirVar
    message_len: MirVar
    payload: MirVar


@dataclass(frozen=True)
class MirTryCatchLayout:
    """Blocks and metadata for a zero-cost ``try`` / ``except`` region."""

    region: MirEHRegion
    landing_block: MirBasicBlock
    after_block: MirBasicBlock
    unmatched_block: MirBasicBlock
    catch_blocks: tuple[MirBasicBlock, ...]
    catches: tuple[MirCatchClause, ...]
    landing_sequence: MirCatchLandingSequence


@dataclass(frozen=True)
class MirCatchCleanupLayout:
    """Landing block that exits the current catch before propagating further."""

    region: MirEHRegion
    landing_block: MirBasicBlock
    landing_pad: MirLandingPad


@dataclass(frozen=True)
class MirIteratorNextEHLayout:
    """EH layout for iterator protocol ``__next__`` calls."""

    region: MirEHRegion
    landing_block: MirBasicBlock
    stop_block: MirBasicBlock
    unmatched_block: MirBasicBlock
    landing_sequence: MirCatchLandingSequence


def _append_local_once(func: MirFunction, var: MirVar) -> None:
    if var not in func.locals:
        func.locals.append(var)


def build_catch_landing_sequence(
    func: MirFunction,
    landing_block: MirBasicBlock,
    *,
    landing_pad: MirLandingPad,
    catches: tuple[MirCatchClause, ...],
    unmatched_label: str,
    name_prefix: str = "caught",
) -> MirCatchLandingSequence:
    """Populate a landing block with begin-catch, field reads, and dispatch.

    The function only builds MIR. It deliberately does not lower catch bodies or
    cleanup actions, so the statement lowerer can compose those pieces around a
    stable catch-entry sequence.
    """

    if landing_pad.result is None:
        landing_pad.result = MirVar(name=f"%{name_prefix}_lp")
    if landing_pad.label != landing_block.label:
        raise ValueError(
            f"Landing pad label {landing_pad.label!r} does not match block {landing_block.label!r}"
        )
    if func.personality is None:
        func.personality = DEFAULT_EH_PERSONALITY
    if not landing_pad.catches:
        landing_pad.catches = list(catches)
    func.landing_blocks[landing_block.label] = landing_pad

    caught_exception = MirVar(name=f"%{name_prefix}_exception", type=HirUrefType())
    type_id = MirVar(
        name=f"%{name_prefix}_type", type=HirPrimitiveType(kind=PrimitiveKind.INT64)
    )
    message_ptr = MirVar(name=f"%{name_prefix}_message_ptr", type=HirUrefType())
    message_len = MirVar(
        name=f"%{name_prefix}_message_len",
        type=HirPrimitiveType(kind=PrimitiveKind.INT64),
    )
    payload = MirVar(name=f"%{name_prefix}_payload", type=HirUrefType())
    for local in (
        landing_pad.result,
        caught_exception,
        type_id,
        message_ptr,
        message_len,
        payload,
    ):
        _append_local_once(func, local)

    landing_block.instructions.extend(
        [
            MirBeginCatchInstr(landing_pad=landing_pad.result, dest=caught_exception),
            MirCaughtExceptionFieldInstr(
                caught_exception=caught_exception,
                field=MirCaughtExceptionField.TYPE_ID,
                dest=type_id,
            ),
            MirCaughtExceptionFieldInstr(
                caught_exception=caught_exception,
                field=MirCaughtExceptionField.MESSAGE_PTR,
                dest=message_ptr,
            ),
            MirCaughtExceptionFieldInstr(
                caught_exception=caught_exception,
                field=MirCaughtExceptionField.MESSAGE_LEN,
                dest=message_len,
            ),
            MirCaughtExceptionFieldInstr(
                caught_exception=caught_exception,
                field=MirCaughtExceptionField.PAYLOAD,
                dest=payload,
            ),
        ]
    )
    landing_block.terminator = MirCatchDispatchTerminator(
        type_id=type_id,
        catches=catches,
        unmatched_label=unmatched_label,
    )

    return MirCatchLandingSequence(
        landing_pad=landing_pad,
        caught_exception=caught_exception,
        type_id=type_id,
        message_ptr=message_ptr,
        message_len=message_len,
        payload=payload,
    )


def build_try_catch_layout(
    func: MirFunction,
    *,
    name_prefix: str,
    catch_names: tuple[str, ...],
    catches: tuple[MirCatchClause, ...],
    cleanup: bool = False,
) -> MirTryCatchLayout:
    """Create the standard CFG shell for a zero-cost ``try`` / ``except``.

    Statement lowering owns filling the try body and catch bodies. This helper
    owns the reusable EH shape: landing block, catch blocks, unmatched/rethrow
    block, after block, EH region metadata, and the standard landing sequence.
    """

    landing_block = func.new_block(f"{name_prefix}_landing")
    unmatched_block = func.new_block(f"{name_prefix}_unmatched")
    after_block = func.new_block(f"{name_prefix}_after")
    catch_blocks = tuple(
        func.new_block(f"{name_prefix}_catch_{catch_name}")
        for catch_name in catch_names
    )

    catch_by_label = {block.label for block in catch_blocks}
    missing = [
        clause.target_label
        for clause in catches
        if clause.target_label not in catch_by_label
    ]
    if missing:
        raise ValueError(
            "Catch clauses target labels that were not created by layout: "
            + ", ".join(missing)
        )

    # The current runtime throws one internal C++ carrier type and stores the
    # Cy exception identity in the payload. Catch all carrier exceptions here;
    # Cy-level type filtering is performed by MirCatchDispatchTerminator.
    landing_pad = MirLandingPad(
        label=landing_block.label,
        cleanup=cleanup,
        catches=[
            MirCatchClause(
                type_name=None, type_id=None, target_label=unmatched_block.label
            )
        ],
        resume_label=unmatched_block.label,
    )
    region = MirEHRegion(name=name_prefix, landing_pad=landing_pad)
    func.eh_regions.append(region)
    sequence = build_catch_landing_sequence(
        func,
        landing_block,
        landing_pad=landing_pad,
        catches=catches,
        unmatched_label=unmatched_block.label,
        name_prefix=name_prefix,
    )
    unmatched_block.terminator = MirRethrowTerminator(
        caught_exception=sequence.caught_exception
    )
    return MirTryCatchLayout(
        region=region,
        landing_block=landing_block,
        after_block=after_block,
        unmatched_block=unmatched_block,
        catch_blocks=catch_blocks,
        catches=catches,
        landing_sequence=sequence,
    )


def build_catch_cleanup_layout(
    func: MirFunction,
    *,
    name_prefix: str,
) -> MirCatchCleanupLayout:
    """Create a landing block for exceptions thrown while inside a catch body.

    A catch body has already entered the runtime catch context with
    ``cy_begin_catch``. If a nested call throws, control must leave that context
    before propagating the new exception to an outer handler.
    """

    landing_block = func.new_block(f"{name_prefix}_catch_cleanup_landing")
    landing_pad = MirLandingPad(
        label=landing_block.label,
        cleanup=True,
        catches=[],
    )
    if landing_pad.result is None:
        landing_pad.result = MirVar(name=f"%{name_prefix}_catch_cleanup_lp")
    _append_local_once(func, landing_pad.result)
    if func.personality is None:
        func.personality = DEFAULT_EH_PERSONALITY
    func.landing_blocks[landing_block.label] = landing_pad

    landing_block.instructions.append(MirEndCatchInstr())
    landing_block.terminator = MirResumeTerminator(landing_pad=landing_pad.result)

    region = MirEHRegion(name=f"{name_prefix}_catch_cleanup", landing_pad=landing_pad)
    func.eh_regions.append(region)
    return MirCatchCleanupLayout(
        region=region,
        landing_block=landing_block,
        landing_pad=landing_pad,
    )


def build_iterator_next_eh_layout(
    func: MirFunction,
    *,
    name_prefix: str,
    stop_type_id: int,
) -> MirIteratorNextEHLayout:
    """Create a catch-all landingpad that routes StopIteration to loop merge.

    The runtime uses one carrier exception type, so this catches all carrier
    exceptions and dispatches by Cy type id. The StopIteration block is filled by
    iterator lowering; unmatched exceptions are rethrown or resumed there.
    """

    landing_block = func.new_block(f"{name_prefix}_landing")
    stop_block = func.new_block(f"{name_prefix}_stop")
    unmatched_block = func.new_block(f"{name_prefix}_unmatched")
    catches = (
        MirCatchClause(
            type_name="StopIteration",
            type_id=stop_type_id,
            target_label=stop_block.label,
        ),
    )
    landing_pad = MirLandingPad(
        label=landing_block.label,
        cleanup=False,
        catches=[
            MirCatchClause(
                type_name=None, type_id=None, target_label=unmatched_block.label
            )
        ],
        resume_label=unmatched_block.label,
    )
    region = MirEHRegion(name=name_prefix, landing_pad=landing_pad)
    func.eh_regions.append(region)
    sequence = build_catch_landing_sequence(
        func,
        landing_block,
        landing_pad=landing_pad,
        catches=catches,
        unmatched_label=unmatched_block.label,
        name_prefix=name_prefix,
    )
    return MirIteratorNextEHLayout(
        region=region,
        landing_block=landing_block,
        stop_block=stop_block,
        unmatched_block=unmatched_block,
        landing_sequence=sequence,
    )


def store_exception_slot(slot: MirExceptionSlot, value: MirVar) -> MirInstr:
    """Return the instruction that keeps ``value`` of the exception in ``slot``.

    The value is one the landing pad being emitted produced for the exception that entered it.
    """

    return MirInstr(
        opcode=Opcode.EH_SLOT_STORE,
        lhs=MirOperand(kind="var", value=value),
        rhs=MirOperand(kind="const", value=slot),
    )


def load_exception_slot(slot: MirExceptionSlot, dest: MirVar) -> MirInstr:
    """Return the instruction that reads what ``slot`` keeps into ``dest``."""

    return MirInstr(
        opcode=Opcode.EH_SLOT_LOAD,
        dest=dest,
        rhs=MirOperand(kind="const", value=slot),
    )


def is_exception_slot_instruction(instruction: object) -> TypeGuard[MirInstr]:
    """Report whether ``instruction`` keeps a value of the exception in a slot or reads one back."""

    return isinstance(instruction, MirInstr) and instruction.opcode in (
        Opcode.EH_SLOT_STORE,
        Opcode.EH_SLOT_LOAD,
    )


def exception_slot(instruction: MirInstr) -> MirExceptionSlot:
    """Return the slot that an exception slot instruction keeps a value in or reads one from."""

    if instruction.rhs is None or not isinstance(
        instruction.rhs.value, MirExceptionSlot
    ):
        raise TypeError(f"{instruction.opcode.name} requires an exception slot")
    return instruction.rhs.value


def exception_slot_source(instruction: MirInstr) -> MirVar:
    """Return the value of the exception that an exception slot store keeps in its slot."""

    if instruction.lhs is None or not isinstance(instruction.lhs.value, MirVar):
        raise TypeError(
            f"{instruction.opcode.name} requires a variable as its left operand"
        )
    return instruction.lhs.value


def exception_slot_dest(instruction: MirInstr) -> MirVar:
    """Return the variable that an exception slot load reads its slot into."""

    if instruction.dest is None:
        raise TypeError(f"{instruction.opcode.name} requires a destination variable")
    return instruction.dest
