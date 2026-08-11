"""异常对象与捕获记录在 HIR 层的稳定值模型。"""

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
    """描述异常 HIR 聚合值中的一个稳定字段。

    Attributes:
        name: 字段在 Cy 语义层使用的名称。
        index: 字段在对应聚合值中的稳定顺序。
        type: 字段完成语义决议后的 HIR 类型。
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
    """返回异常对象在 HIR 中使用的名义值类型。"""

    return HirUnresolvedType(name=EXCEPTION_OBJECT_TYPE_NAME)


def exception_record_value_type() -> HirUnresolvedType:
    """返回 except 绑定记录在 HIR 中使用的名义值类型。"""

    return HirUnresolvedType(name=EXCEPTION_RECORD_TYPE_NAME)


def is_exception_object_type(value_type: HirType | None) -> bool:
    """判断 HIR 类型是否为异常对象名义类型。"""

    return (
        isinstance(value_type, HirUnresolvedType)
        and value_type.name == EXCEPTION_OBJECT_TYPE_NAME
    )


def is_exception_record_type(value_type: HirType | None) -> bool:
    """判断 HIR 类型是否为 except 绑定记录名义类型。"""

    return (
        isinstance(value_type, HirUnresolvedType)
        and value_type.name == EXCEPTION_RECORD_TYPE_NAME
    )


def exception_object_field(field_name: str) -> ExceptionValueField | None:
    """按名称查找异常对象字段。"""

    return _EXCEPTION_OBJECT_FIELDS_BY_NAME.get(field_name)


def exception_object_field_index(field_name: str) -> int | None:
    """返回异常对象字段的稳定顺序；未知字段返回 ``None``。"""

    field = exception_object_field(field_name)
    return field.index if field is not None else None


def exception_object_field_type(field_name: str) -> HirType | None:
    """返回异常对象字段的 HIR 类型；未知字段返回 ``None``。"""

    field = exception_object_field(field_name)
    return field.type if field is not None else None


def exception_record_field(field_name: str) -> ExceptionValueField | None:
    """按名称查找 except 绑定记录字段。"""

    return _EXCEPTION_RECORD_FIELDS_BY_NAME.get(field_name)


def exception_record_field_index(field_name: str) -> int | None:
    """返回 except 绑定记录字段的稳定顺序；未知字段返回 ``None``。"""

    field = exception_record_field(field_name)
    return field.index if field is not None else None


def exception_record_field_type(field_name: str) -> HirType | None:
    """返回 except 绑定记录字段的 HIR 类型；未知字段返回 ``None``。"""

    field = exception_record_field(field_name)
    return field.type if field is not None else None
