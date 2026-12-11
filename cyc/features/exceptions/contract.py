"""Stable value model for exception objects and catch records at the HIR layer."""

from __future__ import annotations

from dataclasses import dataclass

from cyc.hir.nodes import (
    HirPrimitiveType,
    HirType,
    HirUnresolvedType,
    HirUrefType,
    PrimitiveKind,
)

__all__: list[str] = [
    "EXCEPTION_OBJECT_FIELDS",
    "EXCEPTION_OBJECT_TYPE_NAME",
    "EXCEPTION_RECORD_FIELDS",
    "EXCEPTION_RECORD_TYPE_NAME",
    "ExceptionValueField",
    "exception_object_field",
    "exception_object_field_index",
    "exception_object_field_type",
    "exception_object_value_type",
    "exception_record_field",
    "exception_record_field_index",
    "exception_record_field_type",
    "exception_record_value_type",
    "is_exception_object_type",
    "is_exception_record_type",
]

EXCEPTION_OBJECT_TYPE_NAME = "ExceptionObject"
EXCEPTION_RECORD_TYPE_NAME = "ExceptionRecord"


@dataclass(frozen=True, slots=True)
class ExceptionValueField:
    """Describe a stable field in an exception HIR aggregate value.

    Attributes:
        name: Field name used at the Cy semantic layer.
        index: Stable ordinal index of the field in the corresponding aggregate value.
        type: Resolved HIR type of the field after semantic analysis.
    """

    name: str
    index: int
    type: HirType


EXCEPTION_OBJECT_FIELDS: tuple[ExceptionValueField, ...] = (
    ExceptionValueField("type_id", 0, HirPrimitiveType(kind=PrimitiveKind.INT64)),
    ExceptionValueField("message", 1, HirPrimitiveType(kind=PrimitiveKind.STR)),
    ExceptionValueField("payload", 2, HirUrefType()),
)

_EXCEPTION_OBJECT_FIELDS_BY_NAME: dict[str, ExceptionValueField] = {
    field.name: field for field in EXCEPTION_OBJECT_FIELDS
}

EXCEPTION_RECORD_FIELDS: tuple[ExceptionValueField, ...] = (
    ExceptionValueField("message", 0, _EXCEPTION_OBJECT_FIELDS_BY_NAME["message"].type),
    ExceptionValueField("type_id", 1, _EXCEPTION_OBJECT_FIELDS_BY_NAME["type_id"].type),
    ExceptionValueField("payload", 2, _EXCEPTION_OBJECT_FIELDS_BY_NAME["payload"].type),
)

_EXCEPTION_RECORD_FIELDS_BY_NAME: dict[str, ExceptionValueField] = {
    field.name: field for field in EXCEPTION_RECORD_FIELDS
}


def exception_object_value_type() -> HirUnresolvedType:
    """Return the nominal value type used for exception objects in HIR."""

    return HirUnresolvedType(name=EXCEPTION_OBJECT_TYPE_NAME)


def exception_record_value_type() -> HirUnresolvedType:
    """Return the nominal value type used for except binding records in HIR."""

    return HirUnresolvedType(name=EXCEPTION_RECORD_TYPE_NAME)


def is_exception_object_type(value_type: HirType | None) -> bool:
    """Determine whether an HIR type is the nominal type of an exception object."""

    return (
        isinstance(value_type, HirUnresolvedType)
        and value_type.name == EXCEPTION_OBJECT_TYPE_NAME
    )


def is_exception_record_type(value_type: HirType | None) -> bool:
    """Determine whether an HIR type is the nominal type of an except binding record."""

    return (
        isinstance(value_type, HirUnresolvedType)
        and value_type.name == EXCEPTION_RECORD_TYPE_NAME
    )


def exception_object_field(field_name: str) -> ExceptionValueField | None:
    """Look up an exception object field by name."""

    return _EXCEPTION_OBJECT_FIELDS_BY_NAME.get(field_name)


def exception_object_field_index(field_name: str) -> int | None:
    """Return the stable ordinal index of an exception object field, or ``None`` for an unknown field."""

    field = exception_object_field(field_name)
    return field.index if field is not None else None


def exception_object_field_type(field_name: str) -> HirType | None:
    """Return the HIR type of an exception object field, or ``None`` for an unknown field."""

    field = exception_object_field(field_name)
    return field.type if field is not None else None


def exception_record_field(field_name: str) -> ExceptionValueField | None:
    """Look up an except binding record field by name."""

    return _EXCEPTION_RECORD_FIELDS_BY_NAME.get(field_name)


def exception_record_field_index(field_name: str) -> int | None:
    """Return the stable ordinal index of an except binding record field, or ``None`` for an unknown field."""

    field = exception_record_field(field_name)
    return field.index if field is not None else None


def exception_record_field_type(field_name: str) -> HirType | None:
    """Return the HIR type of an except binding record field, or ``None`` for an unknown field."""

    field = exception_record_field(field_name)
    return field.type if field is not None else None
