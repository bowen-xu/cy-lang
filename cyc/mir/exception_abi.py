"""MIR-level exception ABI helpers.

Zero-cost exception handling is the target default. This module keeps the
migration-period explicit state layout centralized for legacy shims and
unsupported boundaries, so those paths stay searchable and removable.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum

from cyc.exceptions import BUILTIN_EXCEPTIONS
from cyc.hir.nodes import HirPrimitiveType, HirType, HirUnresolvedType, HirUrefType, PrimitiveKind
from cyc.mir.exception_abi_reason import ExceptionAbiFallbackCode
from cyc.mir.ir import MirVar


EXCEPTION_OBJECT_TYPE_NAME = "ExceptionObject"
EXCEPTION_RECORD_TYPE_NAME = "ExceptionRecord"
ALLOWED_LEGACY_EXCEPTION_ABI_BOUNDARY_REASONS: frozenset[
    ExceptionAbiFallbackCode
] = frozenset()


class ExceptionLoweringMode(Enum):
    """Compiler strategy for lowering Cy exceptions."""

    LEGACY_STATE = "explicit_state"
    ZERO_COST = "zero_cost"


# The target ABI is zero-cost by default. Lowering code must explicitly choose
# the legacy explicit-state mode only for compatibility shims or unsupported boundaries.
DEFAULT_EXCEPTION_LOWERING_MODE = ExceptionLoweringMode.ZERO_COST


@dataclass(frozen=True)
class ExceptionAbiField:
    """Named field in an exception ABI record-like value."""

    name: str
    index: int
    type: HirType


EXCEPTION_OBJECT_FIELDS = (
    ExceptionAbiField("type_id", 0, HirPrimitiveType(kind=PrimitiveKind.INT64)),
    ExceptionAbiField("message", 1, HirPrimitiveType(kind=PrimitiveKind.STR)),
    ExceptionAbiField("payload", 2, HirUrefType()),
)

_EXCEPTION_OBJECT_FIELD_TYPES = {field.name: field.type for field in EXCEPTION_OBJECT_FIELDS}


EXCEPTION_RECORD_FIELDS = (
    ExceptionAbiField("message", 0, _EXCEPTION_OBJECT_FIELD_TYPES["message"]),
    ExceptionAbiField("type_id", 1, _EXCEPTION_OBJECT_FIELD_TYPES["type_id"]),
    ExceptionAbiField("payload", 2, _EXCEPTION_OBJECT_FIELD_TYPES["payload"]),
)

_EXCEPTION_OBJECT_FIELDS_BY_NAME = {field.name: field for field in EXCEPTION_OBJECT_FIELDS}
_EXCEPTION_RECORD_FIELDS_BY_NAME = {field.name: field for field in EXCEPTION_RECORD_FIELDS}


def _exception_object_slot_suffix(field_name: str) -> str:
    return "type" if field_name == "type_id" else field_name


@dataclass(frozen=True)
class ExceptionObjectSlots:
    """Slots for the current nested ``ExceptionObject`` ABI value."""

    object: MirVar
    type_id: MirVar
    message: MirVar
    payload: MirVar
    payload_class_name: str | None = None

    def as_meta(self) -> dict[str, MirVar]:
        return {
            "object": self.object,
            "type_id": self.type_id,
            "message": self.message,
            "payload": self.payload,
        }


@dataclass(frozen=True)
class ExceptionObjectValues:
    """Runtime values representing one active exception in the current ABI."""

    type_id: int | MirVar
    message: MirVar | None
    payload: MirVar | None
    payload_class_name: str | None = None


def exception_object_values(
    *,
    type_id: int | MirVar,
    message: MirVar | None,
    payload: MirVar | None,
    payload_class_name: str | None = None,
) -> ExceptionObjectValues:
    return ExceptionObjectValues(
        type_id=type_id,
        message=message,
        payload=payload,
        payload_class_name=payload_class_name,
    )


def exception_object_value_field(values: ExceptionObjectValues, field_name: str) -> int | MirVar | None:
    if field_name == "payload_class_name":
        return values.payload_class_name
    if exception_object_field(field_name) is None:
        raise KeyError(f"Unknown exception object values field {field_name}")
    if field_name == "type_id":
        return values.type_id
    if field_name == "message":
        return values.message
    if field_name == "payload":
        return values.payload
    raise AssertionError(f"Unhandled ExceptionObject field {field_name}")


def builtin_exception_type_id(type_id_fn, name: str) -> int:
    """Return the stable type id for a currently supported built-in exception."""
    if name not in BUILTIN_EXCEPTIONS:
        raise NotImplementedError(f"raise currently supports only built-in exceptions, got {name}")
    return type_id_fn(HirUnresolvedType(name=name))


def exception_record_value_type() -> HirUnresolvedType:
    return HirUnresolvedType(name=EXCEPTION_RECORD_TYPE_NAME)


def exception_object_value_type() -> HirUnresolvedType:
    return HirUnresolvedType(name=EXCEPTION_OBJECT_TYPE_NAME)


def is_exception_record_type(typ) -> bool:
    return isinstance(typ, HirUnresolvedType) and typ.name == EXCEPTION_RECORD_TYPE_NAME


def exception_object_slot(slots: ExceptionObjectSlots, field_name: str) -> MirVar | None:
    if field_name == "object":
        return slots.object
    if exception_object_field(field_name) is None:
        return None
    if field_name == "type_id":
        return slots.type_id
    if field_name == "message":
        return slots.message
    if field_name == "payload":
        return slots.payload
    return None


def exception_object_field(field_name: str) -> ExceptionAbiField | None:
    return _EXCEPTION_OBJECT_FIELDS_BY_NAME.get(field_name)


def exception_object_field_index(field_name: str) -> int | None:
    field = exception_object_field(field_name)
    return field.index if field is not None else None


def exception_object_field_type(field_name: str) -> HirType | None:
    field = exception_object_field(field_name)
    return field.type if field is not None else None


def exception_record_field(field_name: str) -> ExceptionAbiField | None:
    return _EXCEPTION_RECORD_FIELDS_BY_NAME.get(field_name)


def exception_record_field_index(field_name: str) -> int | None:
    field = exception_record_field(field_name)
    return field.index if field is not None else None


def exception_record_field_type(field_name: str) -> HirType | None:
    field = exception_record_field(field_name)
    return field.type if field is not None else None


def set_except_binding_object_slots(
    except_decl,
    slots: ExceptionObjectSlots,
    *,
    payload_class_name: str | None,
) -> None:
    except_decl._except_object_slots = ExceptionObjectSlots(
        object=slots.object,
        type_id=slots.type_id,
        message=slots.message,
        payload=slots.payload,
        payload_class_name=payload_class_name,
    )


def except_binding_object_slots(except_decl) -> ExceptionObjectSlots | None:
    return getattr(except_decl, "_except_object_slots", None)


def exception_object_slots(prefix: str | MirVar, *, payload_class_name: str | None = None) -> ExceptionObjectSlots:
    name = prefix.name.lstrip("%") if isinstance(prefix, MirVar) else prefix
    object_var = prefix if isinstance(prefix, MirVar) else MirVar(name=f"%{name}", type=exception_object_value_type())
    slots = {
        field.name: MirVar(name=f"%{name}_{_exception_object_slot_suffix(field.name)}", type=field.type)
        for field in EXCEPTION_OBJECT_FIELDS
    }
    return ExceptionObjectSlots(
        object=object_var,
        type_id=slots["type_id"],
        message=slots["message"],
        payload=slots["payload"],
        payload_class_name=payload_class_name,
    )
