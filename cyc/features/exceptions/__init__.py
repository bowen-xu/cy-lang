"""Cross-phase HIR contract for the exception language feature."""

from cyc.features.exceptions.contract import (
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
    is_exception_object_type,
    is_exception_record_type,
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
