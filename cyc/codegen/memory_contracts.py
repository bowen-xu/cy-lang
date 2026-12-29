"""Define static capability and metadata contracts for memory codegen fragments."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol, TypedDict, cast

from cyc.hir.nodes import HirType
from cyc.mir.callable_storage_abi import CallableStorageAbi
from cyc.mir.ir import MirInstr, MirOperand, MirVar

__all__: list[str] = [
    "ClassBaseAddressLayout",
    "IRIntegerTypeLike",
    "IRLiteralStructTypeLike",
    "IRPointerTypeLike",
    "IRValueLike",
    "SliceConstructorMetadata",
    "TupleChildCallableMetadata",
    "class_base_address_layout",
    "constant_index",
    "ir_integer_width",
    "ir_pointer_pointee",
    "ir_struct_element_count",
    "ir_value_type",
    "mir_var_from_operand",
    "optional_ir_pointer_pointee",
    "required_dest",
    "required_lhs",
    "required_rhs",
    "slice_constructor_metadata",
]


class IRValueLike(Protocol):
    """Declare the minimal backend value interface consumed by memory lowering."""

    type: object
    name: str


class IRIntegerTypeLike(Protocol):
    """Declare the ABI width interface for an integer type."""

    width: int


class IRPointerTypeLike(Protocol):
    """Declare the pointer interface when the provider propagates pointee metadata."""

    @property
    def pointee(self) -> object:
        """Return the pointee type propagated by the Cy producer."""

        ...


class IRLiteralStructTypeLike(Protocol):
    """Declare the literal struct interface exposing field types."""

    elements: tuple[object, ...]


class SliceConstructorMetadata(TypedDict, total=False):
    """Describe the fixed MIR payload for ``SLICE_NEW``."""

    start: MirVar
    stop: MirVar
    step: MirVar
    has_start: bool
    has_stop: bool
    has_step: bool


class TupleChildCallableMetadata(TypedDict):
    """Describe resolved callable storage metadata for a tuple child."""

    callable_storage_abi: CallableStorageAbi | None
    callable_abi: str | None
    ref_inner_callable_abi: str | None


class _ClassBaseAddressMetadata(TypedDict, total=False):
    actual_type: HirType
    target_type: HirType
    field_offset: int


@dataclass(frozen=True, slots=True)
class ClassBaseAddressLayout:
    """Store the resolved source and target types for ``CLASS_BASE_ADDR``."""

    actual_type: HirType | None
    target_type: HirType | None


def ir_value_type(value: object) -> object:
    """Return the type of a value already verified as an IR value by backend capability."""

    return cast(IRValueLike, value).type


def ir_integer_width(typ: object) -> int:
    """Return the bit width of a type already verified as an integer type by backend capability."""

    return cast(IRIntegerTypeLike, typ).width


def ir_pointer_pointee(typ: object) -> object:
    """Return the pointee type of a pointer that must carry Cy pointee metadata."""

    return cast(IRPointerTypeLike, typ).pointee


def ir_struct_element_count(typ: object) -> int:
    """Return the field count of a type already verified as a literal struct."""

    return len(cast(IRLiteralStructTypeLike, typ).elements)


def optional_ir_pointer_pointee(typ: object) -> object | None:
    """Read optional Cy pointee metadata from an opaque pointer.

    Valid opaque pointers from the native provider raise ``AttributeError`` when
    metadata is not propagated; callers should recover it from the resolved
    HIR/MIR layout.
    """

    try:
        return cast(IRPointerTypeLike, typ).pointee
    except AttributeError:
        return None


def required_dest(instruction: MirInstr) -> MirVar:
    """Return the required destination variable of a memory instruction."""

    if instruction.dest is None:
        raise TypeError(f"{instruction.opcode.name} requires a destination variable")
    return instruction.dest


def required_lhs(instruction: MirInstr) -> MirOperand:
    """Return the required left operand of a memory instruction."""

    if instruction.lhs is None:
        raise TypeError(f"{instruction.opcode.name} requires a left operand")
    return instruction.lhs


def required_rhs(instruction: MirInstr) -> MirOperand:
    """Return the required right operand of a memory instruction."""

    if instruction.rhs is None:
        raise TypeError(f"{instruction.opcode.name} requires a right operand")
    return instruction.rhs


def mir_var_from_operand(operand: MirOperand | None) -> MirVar | None:
    """Return the MIR variable carried by a ``var`` operand."""

    if operand is None or operand.kind != "var":
        return None
    value = operand.value
    if not isinstance(value, MirVar):
        raise TypeError("var operand must carry MirVar")
    return value


def constant_index(operand: MirOperand | None, *, default: int = 0) -> int:
    """Return the integer index of a GEP constant operand."""

    if operand is None:
        return default
    value = operand.value
    if not isinstance(value, int):
        raise TypeError("constant GEP index must be an integer")
    return value


def slice_constructor_metadata(operand: MirOperand | None) -> SliceConstructorMetadata:
    """Parse the typed payload for ``SLICE_NEW``."""

    if operand is None:
        return SliceConstructorMetadata()
    value = operand.value
    if not isinstance(value, dict):
        return SliceConstructorMetadata()
    return cast(SliceConstructorMetadata, cast(object, value))


def class_base_address_layout(operand: MirOperand | None) -> ClassBaseAddressLayout:
    """Parse the typed payload for ``CLASS_BASE_ADDR``."""

    if operand is None:
        return ClassBaseAddressLayout(None, None)
    value = operand.value
    if not isinstance(value, dict):
        return ClassBaseAddressLayout(None, None)
    metadata = cast(_ClassBaseAddressMetadata, cast(object, value))
    return ClassBaseAddressLayout(
        metadata.get("actual_type"),
        metadata.get("target_type"),
    )
