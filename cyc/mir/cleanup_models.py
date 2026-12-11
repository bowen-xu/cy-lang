"""Typed cleanup payload models shared by MIR cleanup fragments."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Literal, NamedTuple, NotRequired, TypedDict, cast

from cyc.hir.nodes import (
    HirArrayType,
    HirFuncType,
    HirLiteral,
    HirPrimitiveType,
    HirRefType,
    HirTupleType,
    HirType,
    HirUnionType,
    HirVariantType,
    PrimitiveKind,
)
from cyc.mir.callable_storage_abi import CallableStorageAbi
from cyc.mir.ir import MirBasicBlock, MirFunction, MirInstr, MirOperand, MirVar, Opcode

__all__: list[str] = [
    "REF_OWNER_BOOL_FLAG",
    "REF_OWNER_DYNAMIC_SLOT",
    "REF_OWNER_LIST_ELEM",
    "REF_OWNER_UNKNOWN",
    "AggregateCleanupMetadata",
    "ArrayCleanupPayload",
    "CallableCleanupPayload",
    "ClassCleanupMetadata",
    "CleanupContainerKind",
    "CleanupEntry",
    "CleanupKind",
    "CleanupLoopInfo",
    "CleanupMetadata",
    "ContainerFreePayload",
    "IteratorFreePayload",
    "TupleCleanupPayload",
    "VariantCleanupPayload",
    "init_array_elem_guard_flags",
    "init_class_field_guard_flags",
    "mir_callable_storage_abi",
    "mir_hir_type",
    "required_class_cleanup_metadata",
    "required_current_block",
    "required_current_function",
]


REF_OWNER_UNKNOWN: int = 0
REF_OWNER_BOOL_FLAG: int = 1
REF_OWNER_DYNAMIC_SLOT: int = 2
REF_OWNER_LIST_ELEM: int = 3

CleanupContainerKind = Literal["list", "dict", "set"]
CleanupKind = Literal[
    "class",
    "variant",
    "tuple",
    "list",
    "dict",
    "set",
    "array",
    "callable",
    "iterator",
    "dict_view",
    "type_object_owned_result",
]
CleanupRangeContext = tuple[int, int]


@dataclass(frozen=True, slots=True)
class ClassCleanupMetadata:
    """Record the type name and optional initialization guard for class cleanup."""

    class_name: str | None
    initialized_flag: MirVar | None = None


@dataclass(frozen=True, slots=True)
class AggregateCleanupMetadata:
    """Record aggregate type and runtime ownership state."""

    value_type: HirType
    initialized_flag: MirVar


CleanupMetadata = HirType | str | ClassCleanupMetadata | AggregateCleanupMetadata | None


class CleanupEntry(NamedTuple):
    """Record a scoped cleanup entry executed in reverse order."""

    kind: CleanupKind
    variable_name: str
    metadata: CleanupMetadata


# ``continue`` is an existing loop-info ABI key; functional TypedDict retains this keyword field.
CleanupLoopInfo = TypedDict(
    "CleanupLoopInfo",
    {
        "merge": str,
        "continue": str,
        "cleanup_start": int,
        "break_emitted": bool,
        "dynamic_mark": NotRequired[MirVar | None],
    },
)


def required_class_cleanup_metadata(entry: CleanupEntry) -> ClassCleanupMetadata:
    """Narrow class cleanup entries into a unified metadata model."""

    if isinstance(entry.metadata, ClassCleanupMetadata):
        return entry.metadata
    if entry.metadata is None or isinstance(entry.metadata, str):
        return ClassCleanupMetadata(class_name=entry.metadata)
    raise TypeError("class cleanup requires class-name metadata")


@dataclass(frozen=True, slots=True)
class ContainerFreePayload:
    """Encapsulate stable type and callable metadata for container free."""

    kind: CleanupContainerKind
    container_type: HirType
    callable_metadata: Mapping[str, object]
    active_unwind: bool = False

    def as_metadata(self) -> dict[str, object]:
        """Build metadata consumed at the existing MIR/Codegen boundary."""

        metadata: dict[str, object] = {
            "kind": self.kind,
            "type": self.container_type,
            **self.callable_metadata,
        }
        if self.active_unwind:
            # Only active-exception cleanups carry this key; regular cleanup wrapper identity stays unchanged.
            metadata["active_unwind"] = True
        return metadata


@dataclass(frozen=True, slots=True)
class IteratorFreePayload:
    """Bundle type and container callable metadata for iterator/dict-view free."""

    value_type: HirType
    callable_metadata: Mapping[str, object]

    def as_metadata(self) -> dict[str, object]:
        """Build metadata consumed at the existing MIR/Codegen boundary."""

        return {
            "type": self.value_type,
            **self.callable_metadata,
        }


class CallableCleanupPayload(TypedDict):
    """Describe the static function type for callable cleanup."""

    type: HirFuncType
    active_unwind: NotRequired[bool]


class VariantCleanupPayload(TypedDict):
    """Describe the member recursive callable ABI for variant cleanup."""

    variant_type: HirVariantType | HirUnionType
    member_callable_storage_abis: tuple[CallableStorageAbi | None, ...]
    active_unwind: NotRequired[bool]


class ArrayCleanupPayload(TypedDict):
    """Describe the cleanup boundary for constructed array elements."""

    array_type: HirArrayType
    callable_storage_abi: CallableStorageAbi | None
    constructed_count: int
    owns_storage: bool
    active_unwind: NotRequired[bool]
    guarded_elements: NotRequired[bool]


class TupleCleanupPayload(TypedDict):
    """Describe the recursive callable ABI for tuple cleanup."""

    tuple_type: HirTupleType
    callable_storage_abi: CallableStorageAbi | None
    tuple_elem_callable_abis: tuple[str | None, ...] | None
    tuple_elem_list_elem_callable_abis: tuple[str | None, ...] | None
    tuple_elem_tuple_elem_callable_abis: (
        tuple[tuple[str | None, ...] | None, ...] | None
    )
    tuple_elem_dict_value_callable_abis: tuple[str | None, ...] | None
    active_unwind: NotRequired[bool]


def mir_callable_storage_abi(variable: MirVar) -> CallableStorageAbi | None:
    """Validate the recursive callable storage ABI carried by a MIR variable."""

    value = cast(object, variable.callable_storage_abi)
    if value is None or isinstance(value, CallableStorageAbi):
        return value
    raise TypeError("MIR variable has invalid callable storage ABI metadata")


def mir_hir_type(variable: MirVar) -> HirType | None:
    """Narrow the compatibility type field of a MIR variable to an HIR type."""

    value = cast(object, variable.type)
    return value if isinstance(value, HirType) else None


def required_current_function(function: MirFunction | None) -> MirFunction:
    """Return the currently active MIR function."""

    if function is None:
        raise RuntimeError("cleanup lowering requires an active MIR function")
    return function


def required_current_block(block: MirBasicBlock | None) -> MirBasicBlock:
    """Return the currently active MIR basic block."""

    if block is None:
        raise RuntimeError("cleanup lowering requires an active MIR basic block")
    return block


def init_array_elem_guard_flags(
    function: MirFunction,
    block: MirBasicBlock,
    allocation: MirVar,
    flags_alloc: MirVar,
    desc_alloc: MirVar,
    array_type: HirArrayType,
    count: int,
) -> None:
    """Reset the per-element init bitmap and cleanup descriptor of a fixed-length array to fully initialized."""

    bool_type = HirPrimitiveType(kind=PrimitiveKind.BOOL)
    flags_type = HirArrayType(
        inner=bool_type, size=HirLiteral(value=count, kind="int")
    )
    arr_slot = function.new_var("arr_guard_ptr_slot")
    arr_slot.type = HirRefType(inner=array_type)
    flags_slot = function.new_var("arr_guard_flags_slot")
    flags_slot.type = HirRefType(inner=flags_type)
    block.instructions.extend(
        (
            MirInstr(
                opcode=Opcode.GEP,
                dest=arr_slot,
                lhs=MirOperand(kind="var", value=desc_alloc),
                rhs=MirOperand(kind="const", value=0),
            ),
            MirInstr(
                opcode=Opcode.STORE,
                lhs=MirOperand(kind="var", value=allocation),
                rhs=MirOperand(kind="var", value=arr_slot),
            ),
            MirInstr(
                opcode=Opcode.GEP,
                dest=flags_slot,
                lhs=MirOperand(kind="var", value=desc_alloc),
                rhs=MirOperand(kind="const", value=1),
            ),
            MirInstr(
                opcode=Opcode.STORE,
                lhs=MirOperand(kind="var", value=flags_alloc),
                rhs=MirOperand(kind="var", value=flags_slot),
            ),
        )
    )
    for idx in range(count):
        elem_flag = function.new_var(f"arr_elem_flag_{idx}")
        elem_flag.type = bool_type
        block.instructions.extend(
            (
                MirInstr(
                    opcode=Opcode.GEP,
                    dest=elem_flag,
                    lhs=MirOperand(kind="var", value=flags_alloc),
                    rhs=MirOperand(kind="const", value=idx),
                ),
                MirInstr(
                    opcode=Opcode.STORE,
                    lhs=MirOperand(kind="const", value=True, type=bool_type),
                    rhs=MirOperand(kind="var", value=elem_flag),
                ),
            )
        )


def init_class_field_guard_flags(
    function: MirFunction,
    block: MirBasicBlock,
    allocation: MirVar,
    flags_alloc: MirVar,
    desc_alloc: MirVar,
    class_type: HirType,
    field_count: int,
) -> None:
    """Reset the per-field init bitmap and cleanup descriptor of a local class instance to fully initialized."""

    bool_type = HirPrimitiveType(kind=PrimitiveKind.BOOL)
    flags_type = HirArrayType(
        inner=bool_type, size=HirLiteral(value=field_count, kind="int")
    )
    obj_slot = function.new_var("cls_guard_obj_slot")
    obj_slot.type = HirRefType(inner=class_type)
    flags_slot = function.new_var("cls_guard_flags_slot")
    flags_slot.type = HirRefType(inner=flags_type)
    block.instructions.extend(
        (
            MirInstr(
                opcode=Opcode.GEP,
                dest=obj_slot,
                lhs=MirOperand(kind="var", value=desc_alloc),
                rhs=MirOperand(kind="const", value=0),
            ),
            MirInstr(
                opcode=Opcode.STORE,
                lhs=MirOperand(kind="var", value=allocation),
                rhs=MirOperand(kind="var", value=obj_slot),
            ),
            MirInstr(
                opcode=Opcode.GEP,
                dest=flags_slot,
                lhs=MirOperand(kind="var", value=desc_alloc),
                rhs=MirOperand(kind="const", value=1),
            ),
            MirInstr(
                opcode=Opcode.STORE,
                lhs=MirOperand(kind="var", value=flags_alloc),
                rhs=MirOperand(kind="var", value=flags_slot),
            ),
        )
    )
    for idx in range(field_count):
        field_flag = function.new_var(f"cls_field_flag_{idx}")
        field_flag.type = bool_type
        block.instructions.extend(
            (
                MirInstr(
                    opcode=Opcode.GEP,
                    dest=field_flag,
                    lhs=MirOperand(kind="var", value=flags_alloc),
                    rhs=MirOperand(kind="const", value=idx),
                ),
                MirInstr(
                    opcode=Opcode.STORE,
                    lhs=MirOperand(kind="const", value=True, type=bool_type),
                    rhs=MirOperand(kind="var", value=field_flag),
                ),
            )
        )
