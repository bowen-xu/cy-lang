"""Mid-level IR: basic blocks with three-address code.

Reading guide: read this before any MIR lowering mixin. HIR carries language
semantics; MIR records a CFG, virtual registers/slots, opcodes, and metadata
that LLVM codegen can emit without re-running overload or type resolution.
"""

from __future__ import annotations

from contextlib import AbstractContextManager
from dataclasses import dataclass, field
from enum import Enum, auto
from typing import Literal

from cyc.exceptions import BUILTIN_EXCEPTIONS
from cyc.grounding.grounding_space import GLOBAL_FUNCTIONS, primitive_methods
from cyc.hir.nodes import HirType
from cyc.hir.source_location import SourceSpan
from cyc.mir.callable_storage_abi import CallableStorageAbi
from cyc.mir.debug_location import MirDebugLocationTracker, MirInstructionList
from cyc.mir.exception_abi_reason import ExceptionAbiFallbackReason
from cyc.mir.exception_lowering_mode import ExceptionLoweringMode
from cyc.mir.module_abi import MirCallableAbiMetadata

CleanupOwnershipKind = Literal[
    "list", "dict", "set", "array", "variant", "class", "iterator"
]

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
    # Call
    CALL = auto()
    CALL_NORETURN = auto()
    CALLABLE_COPY = auto()
    CALLABLE_FREE = auto()
    ITERATOR_COPY = auto()
    ITERATOR_FREE = auto()
    DICT_VIEW_FREE = auto()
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
    CONTAINER_FREE = auto()
    CONTAINER_FREE_SLOT = auto()
    AGGREGATE_FREE_SLOT = auto()
    # Built-in str runtime/value helpers
    STR_LEN = auto()
    STR_BYTE_AT = auto()
    STR_BYTE_SLICE = auto()
    STR_CODEPOINT_AT = auto()
    STR_CODEPOINT_LEN = auto()
    STR_GRAPHEME_LEN = auto()
    # Built-in list runtime
    LIST_NEW = auto()
    LIST_COPY = auto()
    LIST_APPEND = auto()
    LIST_GET_ADDR = auto()
    LIST_LEN = auto()
    LIST_CONCAT = auto()
    LIST_SLICE = auto()
    LIST_SET_SLICE = auto()
    LIST_ELEM_BEGIN_DESTROY = auto()
    LIST_ELEM_SET_INITIALIZED = auto()
    # Built-in dict/set runtime
    DICT_NEW = auto()
    DICT_COPY = auto()
    DICT_SET = auto()
    DICT_GET_ADDR = auto()
    DICT_KEY_ADDR = auto()
    DICT_VALUE_ADDR = auto()
    DICT_CONTAINS = auto()
    DICT_REMOVE = auto()
    DICT_LEN = auto()
    SET_NEW = auto()
    SET_COPY = auto()
    SET_ADD = auto()
    SET_ELEM_ADDR = auto()
    SET_CONTAINS = auto()
    SET_REMOVE = auto()
    SET_LEN = auto()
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
    # I/O
    PRINT_STR = auto()


@dataclass(slots=True)
class CallClassSnapshotGuard:
    """Records a by-value class snapshot created at a call-argument evaluation site and its pending-transfer cleanup guard."""

    snap_alloc: MirVar
    flag_var: MirVar | None
    released: bool = False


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
    list_elem_callable_abi: str | None = (
        None  # "clean" when list[callable] elements use clean callable layout
    )
    list_elem_list_elem_callable_abi: str | None = (
        None  # "clean" when list[list[callable]] inner elements use clean callable layout
    )
    list_elem_tuple_elem_callable_abis: tuple[str | None, ...] | None = (
        None  # list[tuple[callable]] element tuple ABI metadata
    )
    list_elem_tuple_elem_tuple_elem_callable_abis: (
        tuple[tuple[str | None, ...] | None, ...] | None
    ) = None  # list[tuple[tuple[callable]]] element tuple-tuple ABI metadata
    list_elem_tuple_elem_list_elem_callable_abis: tuple[str | None, ...] | None = (
        None  # list[tuple[list[callable]]] element tuple-list ABI metadata
    )
    list_elem_tuple_elem_dict_value_callable_abis: tuple[str | None, ...] | None = (
        None  # list[tuple[dict[..., callable]]] element tuple-dict ABI metadata
    )
    list_elem_dict_value_callable_abi: str | None = (
        None  # "clean" when list[dict[..., callable]] value layout is clean
    )
    list_elem_dict_value_list_elem_callable_abi: str | None = (
        None  # "clean" when list[dict[..., list[callable]]] value-list layout is clean
    )
    list_elem_dict_value_tuple_elem_callable_abis: tuple[str | None, ...] | None = (
        None  # list[dict[..., tuple[callable]]] value tuple ABI metadata
    )
    list_elem_dict_value_tuple_elem_list_elem_callable_abis: (
        tuple[str | None, ...] | None
    ) = None  # list[dict[..., tuple[list[callable]]]] value tuple-list ABI metadata
    list_elem_dict_value_tuple_elem_tuple_elem_callable_abis: (
        tuple[tuple[str | None, ...] | None, ...] | None
    ) = None  # list[dict[..., tuple[tuple[callable]]]] value tuple-tuple ABI metadata
    list_elem_dict_value_tuple_elem_dict_value_callable_abis: (
        tuple[str | None, ...] | None
    ) = None  # list[dict[..., tuple[dict[..., callable]]]] value tuple-dict ABI metadata
    set_elem_callable_abi: str | None = (
        None  # "clean" when set[callable] elements use clean callable layout
    )
    set_elem_list_elem_callable_abi: str | None = None
    set_elem_tuple_elem_callable_abis: tuple[str | None, ...] | None = None
    set_elem_tuple_elem_tuple_elem_callable_abis: (
        tuple[tuple[str | None, ...] | None, ...] | None
    ) = None
    set_elem_tuple_elem_list_elem_callable_abis: tuple[str | None, ...] | None = None
    set_elem_tuple_elem_dict_value_callable_abis: tuple[str | None, ...] | None = None
    set_elem_dict_value_callable_abi: str | None = None
    set_elem_dict_value_list_elem_callable_abi: str | None = None
    set_elem_dict_value_tuple_elem_callable_abis: tuple[str | None, ...] | None = None
    set_elem_dict_value_tuple_elem_list_elem_callable_abis: (
        tuple[str | None, ...] | None
    ) = None
    set_elem_dict_value_tuple_elem_tuple_elem_callable_abis: (
        tuple[tuple[str | None, ...] | None, ...] | None
    ) = None
    set_elem_dict_value_tuple_elem_dict_value_callable_abis: (
        tuple[str | None, ...] | None
    ) = None
    dict_value_callable_abi: str | None = (
        None  # "clean" when dict[..., callable] values use clean callable layout
    )
    dict_value_list_elem_callable_abi: str | None = (
        None  # "clean" when dict[..., list[callable]] value elements use clean callable layout
    )
    dict_value_tuple_elem_callable_abis: tuple[str | None, ...] | None = (
        None  # dict[..., tuple[callable]] value tuple ABI metadata
    )
    dict_value_tuple_elem_tuple_elem_callable_abis: (
        tuple[tuple[str | None, ...] | None, ...] | None
    ) = None  # dict[..., tuple[tuple[callable]]] value tuple-tuple ABI metadata
    dict_value_tuple_elem_list_elem_callable_abis: tuple[str | None, ...] | None = (
        None  # dict[..., tuple[list[callable]]] value tuple-list ABI metadata
    )
    dict_value_tuple_elem_dict_value_callable_abis: tuple[str | None, ...] | None = (
        None  # dict[..., tuple[dict[..., callable]]] value tuple-dict ABI metadata
    )
    tuple_elem_callable_abis: tuple[str | None, ...] | None = (
        None  # per-element callable ABI metadata for tuple storage
    )
    tuple_elem_tuple_elem_callable_abis: (
        tuple[tuple[str | None, ...] | None, ...] | None
    ) = None  # per-element tuple[callable] ABI metadata for tuple storage
    tuple_elem_list_elem_callable_abis: tuple[str | None, ...] | None = (
        None  # per-element list[callable] ABI metadata for tuple storage
    )
    tuple_elem_dict_value_callable_abis: tuple[str | None, ...] | None = (
        None  # per-element dict[..., callable] ABI metadata for tuple storage
    )
    tuple_elem_ref_inner_callable_abis: tuple[str | None, ...] | None = (
        None  # per-element ref[callable]/cref[callable] inner ABI metadata for tuple storage
    )
    ref_inner_callable_abi: str | None = (
        None  # "clean" when ref[callable]/cref[callable] points at clean callable storage
    )
    ref_inner_callable_storage_abi: CallableStorageAbi | None = None
    ref_inner_tuple_elem_callable_abis: tuple[str | None, ...] | None = (
        None  # ref[tuple[callable]] inner tuple ABI metadata
    )
    ref_inner_tuple_elem_list_elem_callable_abis: tuple[str | None, ...] | None = (
        None  # ref[tuple[list[callable]]] inner tuple-list ABI metadata
    )
    ref_inner_tuple_elem_tuple_elem_callable_abis: (
        tuple[tuple[str | None, ...] | None, ...] | None
    ) = None  # ref[tuple[tuple[callable]]] inner tuple-tuple ABI metadata
    ref_inner_tuple_elem_dict_value_callable_abis: tuple[str | None, ...] | None = (
        None  # ref[tuple[dict[..., callable]]] inner tuple-dict ABI metadata
    )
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
    _list_owned: bool = field(default=False, init=False, repr=False, compare=False)
    _dict_owned: bool = field(default=False, init=False, repr=False, compare=False)
    _set_owned: bool = field(default=False, init=False, repr=False, compare=False)
    _array_owned: bool = field(default=False, init=False, repr=False, compare=False)
    _variant_owned: bool = field(default=False, init=False, repr=False, compare=False)
    _class_owned: bool = field(default=False, init=False, repr=False, compare=False)
    _iterator_owned: bool = field(default=False, init=False, repr=False, compare=False)
    _list_moved: bool = field(default=False, init=False, repr=False, compare=False)
    _dict_moved: bool = field(default=False, init=False, repr=False, compare=False)
    _set_moved: bool = field(default=False, init=False, repr=False, compare=False)
    _array_moved: bool = field(default=False, init=False, repr=False, compare=False)
    _variant_moved: bool = field(default=False, init=False, repr=False, compare=False)
    _class_moved: bool = field(default=False, init=False, repr=False, compare=False)
    _iterator_moved: bool = field(default=False, init=False, repr=False, compare=False)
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
        return True

    @property
    def owns_tuple_environment(self) -> bool:
        """Reports whether this MIR value owns recursive resources within a tuple."""

        return self._tuple_env_owned

    def mark_tuple_environment_owned(self, owned: bool = True) -> None:
        """Records whether this MIR value owns recursive resources within a tuple."""

        self._tuple_env_owned = owned
        self._tuple_env_moved = False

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
        return True

    def reset_environment_ownership_transfers(self) -> None:
        """Resets callable and tuple transfer states after storage reinitialization."""

        self._callable_env_moved = False
        self._tuple_env_moved = False

    def cleanup_ownership_was_moved(self, kind: CleanupOwnershipKind) -> bool:
        """Reports whether the specified aggregate/container cleanup ownership has been transferred."""

        if kind == "list":
            return self._list_moved
        if kind == "dict":
            return self._dict_moved
        if kind == "set":
            return self._set_moved
        if kind == "array":
            return self._array_moved
        if kind == "class":
            return self._class_moved
        if kind == "iterator":
            return self._iterator_moved
        return self._variant_moved

    def owns_cleanup_resource(self, kind: CleanupOwnershipKind) -> bool:
        """Reports whether this MIR value owns the specified cleanup resource."""

        if kind == "list":
            return self._list_owned
        if kind == "dict":
            return self._dict_owned
        if kind == "set":
            return self._set_owned
        if kind == "array":
            return self._array_owned
        if kind == "class":
            return self._class_owned
        if kind == "iterator":
            return self._iterator_owned
        return self._variant_owned

    def mark_cleanup_resource_owned(
        self,
        kind: CleanupOwnershipKind,
        owned: bool = True,
    ) -> None:
        """Records whether this MIR value owns the specified cleanup resource."""

        if kind == "list":
            self._list_owned = owned
        elif kind == "dict":
            self._dict_owned = owned
        elif kind == "set":
            self._set_owned = owned
        elif kind == "array":
            self._array_owned = owned
        elif kind == "class":
            self._class_owned = owned
        elif kind == "iterator":
            self._iterator_owned = owned
        else:
            self._variant_owned = owned

    def mark_cleanup_ownership_moved(
        self,
        kind: CleanupOwnershipKind,
        moved: bool = True,
    ) -> None:
        """Records aggregate/container cleanup ownership transfer state."""

        if kind == "list":
            self._list_moved = moved
        elif kind == "dict":
            self._dict_moved = moved
        elif kind == "set":
            self._set_moved = moved
        elif kind == "array":
            self._array_moved = moved
        elif kind == "class":
            self._class_moved = moved
        elif kind == "iterator":
            self._iterator_moved = moved
        else:
            self._variant_moved = moved

    def reset_cleanup_ownership_transfers(self) -> None:
        """Resets all cleanup ownership states after storage reinitialization."""

        self.reset_environment_ownership_transfers()
        self._list_moved = False
        self._dict_moved = False
        self._set_moved = False
        self._array_moved = False
        self._variant_moved = False
        self._class_moved = False
        self._iterator_moved = False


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
    zero_cost_finally_exception_consumed: bool = False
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
        zero_cost_finally_exception_consumed: bool = False,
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
        self.zero_cost_finally_exception_consumed = (
            zero_cost_finally_exception_consumed
        )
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
    return_tuple_elem_callable_abis: tuple[str | None, ...] | None = None
    return_tuple_elem_ref_inner_callable_abis: tuple[str | None, ...] | None = None
    return_ref_inner_callable_abi: str | None = None
    return_ref_inner_callable_storage_abi: CallableStorageAbi | None = None
    return_ref_inner_tuple_elem_callable_abis: tuple[str | None, ...] | None = None
    return_ref_inner_tuple_elem_list_elem_callable_abis: (
        tuple[str | None, ...] | None
    ) = None
    return_ref_inner_tuple_elem_tuple_elem_callable_abis: (
        tuple[tuple[str | None, ...] | None, ...] | None
    ) = None
    return_ref_inner_tuple_elem_dict_value_callable_abis: (
        tuple[str | None, ...] | None
    ) = None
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
            base = label
            idx = 1
            while label in self.blocks:
                label = f"{base}_{idx}"
                idx += 1
        bb = MirBasicBlock(label=label, debug_tracker=self.debug_location_tracker)
        self.blocks[label] = bb
        return bb

    def new_var(self, prefix: str = "t") -> MirVar:
        """Creates and registers a MIR virtual variable with a stable index."""

        v = MirVar(name=f"%{prefix}{len(self.locals)}")
        self.locals.append(v)
        return v


@dataclass
class MirGlobalVar:
    """A module-level storage slot."""

    name: str
    symbol: str
    type: object | None = None
    callable_abi: str | None = None
    callable_storage_abi: CallableStorageAbi | None = None
    tuple_elem_callable_abis: tuple[str | None, ...] | None = None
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
