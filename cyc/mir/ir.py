"""Mid-level IR: basic blocks with three-address code.

Reading guide: read this before any MIR lowering mixin. HIR carries language
semantics; MIR records a CFG, virtual registers/slots, opcodes, and metadata
that LLVM codegen can emit without re-running overload or type resolution.
"""

from __future__ import annotations

from contextlib import AbstractContextManager
from dataclasses import dataclass, field
from enum import Enum, auto
from typing import Literal, cast

from cyc.exceptions import BUILTIN_EXCEPTIONS
from cyc.grounding.grounding_space import GLOBAL_FUNCTIONS, primitive_methods
from cyc.hir.nodes import HirType
from cyc.hir.source_location import SourceSpan
from cyc.mir.callable_storage_abi import CallableStorageAbi
from cyc.mir.debug_location import MirDebugLocationTracker, MirInstructionList
from cyc.mir.exception_abi_reason import ExceptionAbiFallbackReason
from cyc.mir.exception_lowering_mode import ExceptionLoweringMode
from cyc.mir.module_abi import MirCallableAbiMetadata

CleanupOwnershipKind = Literal["array", "variant", "class"]

# -- shared constants ---------------------------------------------------------

# Compatibility exports. New code should use cyc.grounding directly.
GROUNDED_FUNCTIONS = frozenset(GLOBAL_FUNCTIONS)
PRIMITIVE_METHODS = primitive_methods()

# Compiler intrinsics that are legal to reference without prior definition
COMPILER_INTRINSICS = (
    frozenset(
        {
            "range",
            "alloc",
            "realloc",
            "dealloc",
            "sizeof",
            "alignof",
            "type_desc",
            "type_desc_copy_init",
            "type_desc_drop",
            "type_desc_hash",
            "type_desc_eq",
            "ptr_init",
            "ptr_destroy",
            "ptr_memcpy",
            "ptr_memmove",
            "ptr_trap",
            "eh_is_active_unwind",
            "eh_terminate",
        }
    )
    | BUILTIN_EXCEPTIONS
    | GROUNDED_FUNCTIONS
)

__all__: list[str] = [
    "COMPILER_INTRINSICS",
    "GROUNDED_FUNCTIONS",
    "OWNERSHIP_CHANGES",
    "PRIMITIVE_METHODS",
    "CallClassSnapshotGuard",
    "CleanupOwnershipKind",
    "MirBasicBlock",
    "MirFunction",
    "MirGlobalVar",
    "MirInstr",
    "MirInstruction",
    "MirModule",
    "MirOperand",
    "MirTerminator",
    "MirTypeObjectConstructorEntry",
    "MirTypeObjectConstructorTable",
    "MirTypeObjectStaticWitnessEntry",
    "MirTypeObjectStaticWitnessTable",
    "MirVar",
    "Opcode",
    "OwnershipChanges",
]


# -- opcodes ------------------------------------------------------------------


class Opcode(Enum):
    """Defines stable opcodes between MIR lowering and LLVM codegen."""

    # These opcodes are the contract between MIR lowering and LLVM codegen.
    # When adding a user-visible feature, prefer carrying resolved HIR metadata
    # into a specific opcode payload over making codegen rediscover semantics.
    # Arithmetic
    ZERO = auto()
    ADD = auto()
    SUB = auto()
    MUL = auto()
    DIV = auto()
    IDIV = auto()
    MOD = auto()
    NEG = auto()
    # Bitwise
    AND = auto()
    OR = auto()
    XOR = auto()
    SHL = auto()
    SHR = auto()
    # Comparison
    CMP_EQ = auto()
    CMP_NE = auto()
    CMP_LT = auto()
    CMP_LE = auto()
    CMP_GT = auto()
    CMP_GE = auto()
    # Memory
    ALLOCA = auto()
    LOAD = auto()
    STORE = auto()
    BITCAST = auto()
    PTR_ADD = auto()
    PTR_DIFF = auto()
    DEREF = auto()
    RAW_ALLOC = auto()
    RAW_REALLOC = auto()
    RAW_DEALLOC = auto()
    SIZEOF = auto()
    ALIGNOF = auto()
    TYPE_DESC = auto()
    TYPE_DESC_ENSURE_HELPER = auto()
    PTR_MEMCPY = auto()
    PTR_MEMMOVE = auto()
    EH_IS_ACTIVE_UNWIND = auto()
    PTR_ZERO_SLOT = auto()
    PTR_DESTROY = auto()
    # Control flow
    BR = auto()
    BR_COND = auto()
    RET = auto()
    RET_VOID = auto()
    TRAP = auto()
    THROW = auto()
    # Destructor re-threw during active exception cleanup: bind secondary exception and call std::terminate.
    EH_TERMINATE = auto()
    # Keep a value of the exception in a slot of the function, and read it back: a cleanup body
    # reached from several landing pads cannot use the landingpad result of any one of them.
    EH_SLOT_STORE = auto()
    EH_SLOT_LOAD = auto()
    # Call
    CALL = auto()
    CALL_NORETURN = auto()
    CALLABLE_COPY = auto()
    CALLABLE_FREE = auto()
    # Struct
    GEP = auto()
    SLICE_NEW = auto()
    CLASS_BASE_ADDR = auto()
    # Heap objects
    NEW_OBJECT = auto()
    NEW_ARRAY = auto()
    PLACEMENT_ARRAY = auto()
    ARRAY_COPY = auto()
    ARRAY_CTOR_CLEANUP = auto()
    DELETE_OBJECT = auto()
    DELETE_ARRAY = auto()
    AGGREGATE_FREE_SLOT = auto()
    # Variant runtime
    VARIANT_NEW = auto()
    VARIANT_TAG = auto()
    VARIANT_TYPE_ID = auto()
    VARIANT_HASATTR = auto()
    VARIANT_UNWRAP = auto()
    VARIANT_MEMBER_ADDR = auto()
    VARIANT_COPY = auto()
    VARIANT_DESTROY = auto()
    TUPLE_COPY = auto()
    TUPLE_DESTROY = auto()
    CLASS_COPY = auto()
    # Dynamic runtime cleanup stack & heap-backed temporary storage
    CLEANUP_STACK_INIT = auto()
    CLEANUP_STACK_MARK = auto()
    CLEANUP_STACK_PUSH = auto()
    CLEANUP_STACK_DEACTIVATE = auto()
    HEAP_ALLOC_TEMP = auto()
    HEAP_DEALLOC_TEMP = auto()
    # Dynamic vref dispatch
    VREF_CONSTRUCT = auto()
    VREF_CALL = auto()
    TYPE_OBJECT_TABLE_DISPATCH = auto()
    TYPE_OBJECT_STATIC_CALL = auto()
    TYPE_OBJECT_CONSTRUCTOR_CALL = auto()
    TYPE_OBJECT_RESULT_LAYOUT_LOOKUP = auto()
    TYPE_OBJECT_OWNED_RESULT_FIELD = auto()
    TYPE_OBJECT_OWNED_RESULT_VREF = auto()
    TYPE_OBJECT_OWNED_RESULT_DESTROY = auto()


@dataclass(slots=True)
class CallClassSnapshotGuard:
    """Records a by-value class snapshot created at a call-argument evaluation site and its pending-transfer cleanup guard."""

    snap_alloc: MirVar
    flag_var: MirVar | None
    released: bool = False


class OwnershipChanges:
    """The MIR variables whose ownership flags changed, oldest first.

    A ``MirVar`` puts itself here whenever it changes an ownership flag. The cleanup lowering
    keeps what it read off those flags and follows this record instead of reading every variable
    again at every call site (``cyc.mir.cleanup_entry_index``). A reader remembers how far it
    has read. The record keeps a bounded part of the history: a reader that fell behind its
    front looks at every variable of its own again.
    """

    __slots__: tuple[str, ...] = ("capacity", "first", "variables")

    capacity: int
    first: int
    variables: list[MirVar]

    def __init__(self, capacity: int) -> None:
        self.capacity = capacity
        # Index of ``variables[0]`` in the whole history.
        self.first = 0
        self.variables = []

    def record(self, variable: MirVar) -> None:
        """Append ``variable`` to the bounded ownership-change history."""

        variables = self.variables
        if len(variables) >= self.capacity:
            dropped = self.capacity // 2
            del variables[:dropped]
            self.first += dropped
        variables.append(variable)


# The variables do not know who reads their ownership flags: MIR lowering and codegen change
# them on the same variables, so the record belongs to the module.
OWNERSHIP_CHANGES: OwnershipChanges = OwnershipChanges(capacity=4096)


@dataclass
class MirVar:
    """Represents a MIR virtual register or stack slot and holds value ownership state."""

    name: str
    type: object | None = None  # HIR type during MIR; LLVM handle at codegen boundary
    type_hint: str | None = None  # Class name for struct types
    callable_abi: str | None = (
        None  # "clean" for zero-cost callable values; None keeps legacy ABI
    )
    legacy_callable_boundary: bool = (
        False  # True only for callable values known to require legacy storage
    )
    callable_storage_abi: CallableStorageAbi | None = None
    ref_inner_callable_abi: str | None = (
        None  # "clean" when ref[callable]/cref[callable] points at clean callable storage
    )
    ref_inner_callable_storage_abi: CallableStorageAbi | None = None
    vref_abi: str | None = (
        None  # "clean" when vref dynamic dispatch may use clean slots
    )
    vref_actual_type: object | None = None
    _address_value: bool = field(default=False, init=False, repr=False, compare=False)
    _callable_env_owned: bool = field(
        default=False, init=False, repr=False, compare=False
    )
    _callable_env_moved: bool = field(
        default=False, init=False, repr=False, compare=False
    )
    _tuple_env_owned: bool = field(default=False, init=False, repr=False, compare=False)
    _tuple_env_moved: bool = field(default=False, init=False, repr=False, compare=False)
    _array_owned: bool = field(default=False, init=False, repr=False, compare=False)
    _variant_owned: bool = field(default=False, init=False, repr=False, compare=False)
    _class_owned: bool = field(default=False, init=False, repr=False, compare=False)
    _array_moved: bool = field(default=False, init=False, repr=False, compare=False)
    _variant_moved: bool = field(default=False, init=False, repr=False, compare=False)
    _class_moved: bool = field(default=False, init=False, repr=False, compare=False)
    borrowed_container_slot: bool = field(
        default=False, init=False, repr=False, compare=False
    )
    call_class_snapshot_guard: CallClassSnapshotGuard | None = field(
        default=None, init=False, repr=False, compare=False
    )

    @property
    def is_address_value(self) -> bool:
        """Reports whether this MIR value represents an aggregate storage address."""

        return self._address_value

    def mark_as_address_value(self) -> None:
        """Marks this MIR value as an aggregate storage address."""

        self._address_value = True

    @property
    def owns_callable_environment(self) -> bool:
        """Reports whether this MIR value owns a callable environment."""

        return self._callable_env_owned

    def mark_callable_environment_owned(self, owned: bool = True) -> None:
        """Records whether this MIR value owns a callable environment."""

        self._callable_env_owned = owned
        self._callable_env_moved = False
        OWNERSHIP_CHANGES.record(self)

    @property
    def callable_environment_was_moved(self) -> bool:
        """Reports whether callable environment ownership has been transferred."""

        return self._callable_env_moved

    def consume_callable_environment_ownership(self) -> bool:
        """Transfers callable environment ownership at most once.

        Returns:
            ``True`` if this call actually completed the ownership transfer.
        """

        if not self._callable_env_owned or self._callable_env_moved:
            return False
        self._callable_env_moved = True
        OWNERSHIP_CHANGES.record(self)
        return True

    @property
    def owns_tuple_environment(self) -> bool:
        """Reports whether this MIR value owns recursive resources within a tuple."""

        return self._tuple_env_owned

    def mark_tuple_environment_owned(self, owned: bool = True) -> None:
        """Records whether this MIR value owns recursive resources within a tuple."""

        self._tuple_env_owned = owned
        self._tuple_env_moved = False
        OWNERSHIP_CHANGES.record(self)

    @property
    def tuple_environment_was_moved(self) -> bool:
        """Reports whether ownership of recursive tuple resources has been transferred."""

        return self._tuple_env_moved

    def consume_tuple_environment_ownership(self) -> bool:
        """Transfers ownership of recursive tuple resources at most once.

        Returns:
            ``True`` if this call actually completed the ownership transfer.
        """

        if not self._tuple_env_owned or self._tuple_env_moved:
            return False
        self._tuple_env_moved = True
        OWNERSHIP_CHANGES.record(self)
        return True

    def reset_environment_ownership_transfers(self) -> None:
        """Resets callable and tuple transfer states after storage reinitialization."""

        self._callable_env_moved = False
        self._tuple_env_moved = False
        OWNERSHIP_CHANGES.record(self)

    def cleanup_ownership_was_moved(self, kind: CleanupOwnershipKind) -> bool:
        """Reports whether the specified aggregate cleanup ownership has been transferred."""

        if kind == "array":
            return self._array_moved
        if kind == "class":
            return self._class_moved
        if cast(object, kind) == "variant":
            return self._variant_moved
        return False

    def owns_cleanup_resource(self, kind: CleanupOwnershipKind) -> bool:
        """Reports whether this MIR value owns the specified cleanup resource."""

        if kind == "array":
            return self._array_owned
        if kind == "class":
            return self._class_owned
        if cast(object, kind) == "variant":
            return self._variant_owned
        return False

    def mark_cleanup_resource_owned(
        self,
        kind: CleanupOwnershipKind,
        owned: bool = True,
    ) -> None:
        """Records whether this MIR value owns the specified cleanup resource."""

        if kind == "array":
            self._array_owned = owned
        elif kind == "class":
            self._class_owned = owned
        elif kind == "variant":
            self._variant_owned = owned

    def mark_cleanup_ownership_moved(
        self,
        kind: CleanupOwnershipKind,
        moved: bool = True,
    ) -> None:
        """Records aggregate cleanup ownership transfer state."""

        if kind == "array":
            self._array_moved = moved
        elif kind == "class":
            self._class_moved = moved
        elif kind == "variant":
            self._variant_moved = moved
        OWNERSHIP_CHANGES.record(self)

    def reset_cleanup_ownership_transfers(self) -> None:
        """Resets all cleanup ownership states after storage reinitialization."""

        self.reset_environment_ownership_transfers()
        self._array_moved = False
        self._variant_moved = False
        self._class_moved = False


@dataclass
class MirOperand:
    """An instruction operand."""

    kind: str  # 'var', 'const', 'global'
    value: object
    type: object | None = None


class MirInstruction:
    """Base class for all MIR instructions that can appear in a basic block instruction sequence."""

    debug_span: SourceSpan | None = None


@dataclass
class MirInstr(MirInstruction):
    """A single three-address code instruction."""

    opcode: Opcode
    dest: MirVar | None = None
    lhs: MirOperand | None = None
    rhs: MirOperand | None = None


class MirTerminator:
    """Shared MIR domain base class for all non-ordinary-instruction terminators."""

    debug_span: SourceSpan | None = None


def _new_mir_instruction_list() -> list[MirInstruction]:
    return MirInstructionList()


@dataclass
class MirBasicBlock:
    """A basic block: linear sequence of instructions ending with a terminator."""

    label: str
    instructions: list[MirInstruction] = field(default_factory=_new_mir_instruction_list)
    _terminator: MirInstr | MirTerminator | None = field(
        default=None, init=False, repr=False, compare=True
    )
    predecessors: list[str] = field(default_factory=list)
    cleanup_emitted_start: int | None = None
    _debug_tracker: MirDebugLocationTracker | None = field(
        default=None, init=False, repr=False, compare=False
    )

    def __init__(
        self,
        label: str,
        instructions: list[MirInstruction] | None = None,
        terminator: MirInstr | MirTerminator | None = None,
        predecessors: list[str] | None = None,
        cleanup_emitted_start: int | None = None,
        *,
        debug_tracker: MirDebugLocationTracker | None = None,
    ) -> None:
        self.label = label
        self._debug_tracker = debug_tracker
        self.instructions = MirInstructionList(
            instructions or (), tracker=debug_tracker
        )
        self._terminator = None
        self.terminator = terminator
        self.predecessors = list(predecessors) if predecessors is not None else []
        self.cleanup_emitted_start = cleanup_emitted_start

    @property
    def terminator(self) -> MirInstr | MirTerminator | None:
        """Returns the terminator instruction of the basic block."""
        return self._terminator

    @terminator.setter
    def terminator(self, value: MirInstr | MirTerminator | None) -> None:
        """Updates the basic block terminator and tags the current function's debug location if unspecified."""
        if value is not None and self._debug_tracker is not None:
            self._debug_tracker.stamp(value)
        self._terminator = value

    def bind_debug_tracker(self, tracker: MirDebugLocationTracker) -> None:
        """Associates the current block and its instruction list with the owning function's debug location tracker."""
        self._debug_tracker = tracker
        if isinstance(self.instructions, MirInstructionList):
            self.instructions.bind_tracker(tracker)


@dataclass
class MirFunction:
    """A compiled function in MIR form."""

    name: str
    source_name: str | None = None
    owner_type_name: str | None = None
    is_entrypoint: bool = False
    is_constructor: bool = False
    params: list[MirVar] = field(default_factory=list)
    return_type: HirType | None = None
    return_callable_abi: str | None = None
    return_callable_storage_abi: CallableStorageAbi | None = None
    return_ref_inner_callable_abi: str | None = None
    return_ref_inner_callable_storage_abi: CallableStorageAbi | None = None
    exception_lowering_mode: ExceptionLoweringMode | None = None
    explicit_exception_abi_reason: ExceptionAbiFallbackReason | None = None
    personality: str | None = None
    eh_regions: list[object] = field(default_factory=list)
    landing_blocks: dict[str, object] = field(default_factory=dict)
    is_method: bool = False
    binds_receiver: bool = False
    entry_block: MirBasicBlock | None = None
    blocks: dict[str, MirBasicBlock] = field(default_factory=dict)
    locals: list[MirVar] = field(default_factory=list)
    decl_allocs: dict[int, MirVar] = field(default_factory=dict, repr=False)
    attributes: set[str] = field(default_factory=set)
    is_external_declaration: bool = False
    is_internal_linkage: bool = False
    is_synthetic_helper: bool = False
    debug_source_path: str | None = field(default=None, repr=False, compare=False)
    debug_span: SourceSpan | None = field(default=None, repr=False, compare=False)
    debug_user_param_names: tuple[str, ...] = field(
        default=(), repr=False, compare=False
    )
    debug_local_slots: dict[str, MirVar] = field(
        default_factory=dict, repr=False, compare=False
    )
    debug_location_tracker: MirDebugLocationTracker = field(
        default_factory=MirDebugLocationTracker, init=False, repr=False, compare=False
    )
    # Blocks are never removed, so the lowest free "<base>_<n>" suffix only moves
    # forward. Resuming from the last handed-out suffix keeps label uniquing
    # independent of how many same-named blocks (cleanup chains, landing pads) a
    # function already holds.
    _block_label_counters: dict[str, int] = field(
        default_factory=dict, init=False, repr=False, compare=False
    )
    # ``locals`` only ever grows in practice (``new_var`` and the landing-pad builders append
    # to it), so a name index synced up to the current length on each lookup stays exact and
    # keeps the storage lookups of cleanup lowering constant time in functions with thousands
    # of slots. It records where a name first appears, so a lookup still returns whatever
    # object the list holds at that position. A shorter list was replaced: rebuild the index.
    _local_name_positions: dict[str, int] = field(
        default_factory=dict, init=False, repr=False, compare=False
    )
    _local_name_indexed_count: int = field(default=0, init=False, repr=False, compare=False)

    def push_debug_span(
        self, span: SourceSpan | None
    ) -> AbstractContextManager[None]:
        """Pushes the source span of the specified syntax unit while lowering it in the current function."""
        return self.debug_location_tracker.push_span(span)

    def push_synthetic_debug_span(self) -> AbstractContextManager[None]:
        """Pushes a synthetic span while emitting compiler-synthesized destruction or cleanup in the current function."""
        return self.debug_location_tracker.push_synthetic()

    def debug_span_for(self, item: object | None) -> SourceSpan | None:
        """Queries the debug location corresponding to any ordinary instruction or frozen terminator in the current function."""
        return self.debug_location_tracker.span_for(item)

    def new_block(self, label: str) -> MirBasicBlock:
        """Creates a basic block with a stable unique label and registers it in the current function."""

        if label in self.blocks:
            label = self._unused_block_label(label)
        bb = MirBasicBlock(label=label, debug_tracker=self.debug_location_tracker)
        self.blocks[label] = bb
        return bb

    def _unused_block_label(self, base: str) -> str:
        """Return the lowest unused ``<base>_<n>`` label without rescanning earlier suffixes."""

        next_index = self._block_label_counters.get(base, 1)
        while f"{base}_{next_index}" in self.blocks:
            next_index += 1
        self._block_label_counters[base] = next_index + 1
        return f"{base}_{next_index}"

    def new_var(self, prefix: str = "t") -> MirVar:
        """Creates and registers a MIR virtual variable with a stable index."""

        v = MirVar(name=f"%{prefix}{len(self.locals)}")
        self.locals.append(v)
        return v

    def local_by_name(self, name: str) -> MirVar | None:
        """Return the first local (virtual register or storage slot) with ``name``, or ``None``."""

        locals_ = self.locals
        count = len(locals_)
        if count < self._local_name_indexed_count:
            self._local_name_positions.clear()
            self._local_name_indexed_count = 0
        positions = self._local_name_positions
        for index in range(self._local_name_indexed_count, count):
            _ = positions.setdefault(locals_[index].name, index)
        self._local_name_indexed_count = count
        position = positions.get(name)
        return None if position is None else locals_[position]


@dataclass
class MirGlobalVar:
    """A module-level storage slot."""

    name: str
    symbol: str
    type: object | None = None
    callable_abi: str | None = None
    callable_storage_abi: CallableStorageAbi | None = None
    is_external_declaration: bool = False


@dataclass
class MirTypeObjectStaticWitnessEntry:
    """A type[Interface].staticmethod dispatch row."""

    actual_type_id: int
    function_name: str


@dataclass
class MirTypeObjectStaticWitnessTable:
    """A closed ABI table for one type[Interface] static requirement dispatch site."""

    symbol: str
    target_name: str
    method_name: str
    entries: list[MirTypeObjectStaticWitnessEntry] = field(default_factory=list)


@dataclass
class MirTypeObjectConstructorEntry:
    """A type[Interface]() constructor dispatch row."""

    actual_type_id: int
    result_index: int
    constructor_name: str | None = None
    class_name: str | None = None
    helper_name: str | None = None
    arg_types: tuple[HirType | None, ...] = ()
    arg_callable_abis: tuple[str | None, ...] = ()
    arg_callable_storage_abis: tuple[CallableStorageAbi | None, ...] = ()


@dataclass
class MirTypeObjectConstructorTable:
    """A closed ABI table for one type[Interface]() constructor dispatch site."""

    symbol: str
    target_name: str
    entries: list[MirTypeObjectConstructorEntry] = field(default_factory=list)


@dataclass
class MirModule:
    """Top-level MIR module."""

    name: str
    callable_abi_metadata: MirCallableAbiMetadata = field(
        default_factory=MirCallableAbiMetadata
    )
    functions: list[MirFunction] = field(default_factory=list)
    global_vars: list[MirGlobalVar] = field(default_factory=list)
    type_object_static_witness_tables: list[MirTypeObjectStaticWitnessTable] = field(
        default_factory=list
    )
    type_object_constructor_tables: list[MirTypeObjectConstructorTable] = field(
        default_factory=list
    )
    legacy_callable_storage_target_names: tuple[str, ...] = ()
    external_dependency_value_type_origins: tuple[tuple[str, str], ...] = ()
