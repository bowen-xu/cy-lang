"""MIR exception lowering modes, runtime values, and slot helpers."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from cyc.exceptions import BUILTIN_EXCEPTIONS
from cyc.features.exceptions import (
    EXCEPTION_OBJECT_FIELDS,
    EXCEPTION_OBJECT_TYPE_NAME,
    EXCEPTION_RECORD_FIELDS,
    EXCEPTION_RECORD_TYPE_NAME,
    ExceptionValueField,
    exception_object_field,
    exception_object_field_index,
    exception_object_field_type,
    exception_object_value_type,
    exception_record_field,
    exception_record_field_index,
    exception_record_field_type,
    exception_record_value_type,
    is_exception_record_type,
)
from cyc.hir.nodes import HirType, HirUnresolvedType, HirVarDecl
from cyc.mir.exception_abi_reason import ExceptionAbiFallbackCode
from cyc.mir.exception_lowering_mode import ExceptionLoweringMode
from cyc.mir.ir import MirVar

__all__: list[str] = [
    "ALLOWED_LEGACY_EXCEPTION_ABI_BOUNDARY_REASONS",
    "DEFAULT_EXCEPTION_LOWERING_MODE",
    "EXCEPTION_OBJECT_FIELDS",
    "EXCEPTION_OBJECT_TYPE_NAME",
    "EXCEPTION_RECORD_FIELDS",
    "EXCEPTION_RECORD_TYPE_NAME",
    "ExceptionAbiField",
    "ExceptionBindingSlotsRegistry",
    "ExceptionLoweringMode",
    "ExceptionObjectSlots",
    "ExceptionObjectValues",
    "builtin_exception_type_id",
    "exception_object_field",
    "exception_object_field_index",
    "exception_object_field_type",
    "exception_object_slot",
    "exception_object_slots",
    "exception_object_value_field",
    "exception_object_value_type",
    "exception_object_values",
    "exception_record_field",
    "exception_record_field_index",
    "exception_record_field_type",
    "exception_record_value_type",
    "is_exception_record_type",
]

# Preserve legacy MIR public import names; the authoritative field model belongs to
# the exception syntax feature contract.
ExceptionAbiField = ExceptionValueField
ALLOWED_LEGACY_EXCEPTION_ABI_BOUNDARY_REASONS: frozenset[
    ExceptionAbiFallbackCode
] = frozenset()


# zero-cost is the default strategy; only registered compatibility boundaries may explicitly select legacy state.
DEFAULT_EXCEPTION_LOWERING_MODE = ExceptionLoweringMode.ZERO_COST


def _exception_object_slot_suffix(field_name: str) -> str:
    return "type" if field_name == "type_id" else field_name


@dataclass(frozen=True, slots=True)
class ExceptionObjectSlots:
    """All slots of a MIR ``ExceptionObject`` aggregate value."""

    object: MirVar
    type_id: MirVar
    message: MirVar
    payload: MirVar
    payload_class_name: str | None = None

    def as_meta(self) -> dict[str, MirVar]:
        """Return a stable slot mapping for MIR instruction metadata."""

        return {
            "object": self.object,
            "type_id": self.type_id,
            "message": self.message,
            "payload": self.payload,
        }


@dataclass(frozen=True, slots=True)
class ExceptionObjectValues:
    """Runtime values carried by the current exception object in MIR."""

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
    """Construct a complete set of exception object runtime values."""

    return ExceptionObjectValues(
        type_id=type_id,
        message=message,
        payload=payload,
        payload_class_name=payload_class_name,
    )


def exception_object_value_field(
    values: ExceptionObjectValues,
    field_name: str,
) -> int | str | MirVar | None:
    """Read an exception object runtime value by name.

    Args:
        values: Grouped exception object runtime values.
        field_name: Stable field name, or MIR-attached ``payload_class_name``.

    Returns:
        The corresponding field value.

    Raises:
        KeyError: If the field name does not belong to the exception object value model.
    """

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


def builtin_exception_type_id(
    type_id_fn: Callable[[HirType], int],
    name: str,
) -> int:
    """Return the stable type ID for a supported built-in exception.

    Args:
        type_id_fn: Callable boundary that generates a stable ID from an HIR type.
        name: Built-in exception type name.

    Returns:
        Stable integer ID of the exception type.

    Raises:
        NotImplementedError: If the name is not a currently supported built-in exception.
    """

    if name not in BUILTIN_EXCEPTIONS:
        raise NotImplementedError(
            f"raise currently supports only built-in exceptions, got {name}"
        )
    return type_id_fn(HirUnresolvedType(name=name))


def exception_object_slot(slots: ExceptionObjectSlots, field_name: str) -> MirVar | None:
    """Read an exception object slot by semantic field name, or ``None`` if unknown."""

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


class ExceptionBindingSlotsRegistry:
    """Store except binding slots for a single MIR lowering lifetime.

    The registry explicitly owns the mapping from HIR declarations to MIR slots,
    avoiding writing backend state onto HIR nodes. Entries retain strong references
    to declaration objects to prevent false hits from object ID reuse.
    """

    def __init__(self) -> None:
        self._entries: dict[int, tuple[HirVarDecl, ExceptionObjectSlots]] = {}

    def bind(
        self,
        declaration: HirVarDecl,
        slots: ExceptionObjectSlots,
        *,
        payload_class_name: str | None,
    ) -> None:
        """Record the MIR object slots for an except binding.

        Args:
            declaration: HIR except binding declaration.
            slots: Exception object slots produced by lowering.
            payload_class_name: Static class name of the user exception payload.
        """

        bound_slots = ExceptionObjectSlots(
            object=slots.object,
            type_id=slots.type_id,
            message=slots.message,
            payload=slots.payload,
            payload_class_name=payload_class_name,
        )
        self._entries[id(declaration)] = (declaration, bound_slots)

    def get(self, declaration: HirVarDecl | None) -> ExceptionObjectSlots | None:
        """Read the MIR object slots for an except binding.

        Args:
            declaration: HIR except binding declaration to look up.

        Returns:
            Bound MIR slots, or ``None`` if the declaration is empty or unbound.
        """

        if declaration is None:
            return None
        entry = self._entries.get(id(declaration))
        if entry is None or entry[0] is not declaration:
            return None
        return entry[1]


def exception_object_slots(
    prefix: str | MirVar,
    *,
    payload_class_name: str | None = None,
) -> ExceptionObjectSlots:
    """Construct a set of MIR exception object slots according to the stable field model."""

    name = prefix.name.lstrip("%") if isinstance(prefix, MirVar) else prefix
    object_var = (
        prefix
        if isinstance(prefix, MirVar)
        else MirVar(name=f"%{name}", type=exception_object_value_type())
    )
    slots = {
        field.name: MirVar(
            name=f"%{name}_{_exception_object_slot_suffix(field.name)}",
            type=field.type,
        )
        for field in EXCEPTION_OBJECT_FIELDS
    }
    return ExceptionObjectSlots(
        object=object_var,
        type_id=slots["type_id"],
        message=slots["message"],
        payload=slots["payload"],
        payload_class_name=payload_class_name,
    )
