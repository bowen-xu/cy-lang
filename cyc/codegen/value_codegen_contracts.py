"""定义 LLVM value codegen 使用的最小 backend 对象契约。"""

from __future__ import annotations

from typing import Protocol, cast

__all__: list[str] = [
    "IRNamedValueLike",
    "constant_payload",
    "integer_type_width",
    "ir_value_type",
    "literal_struct_elements",
    "optional_ir_value_name",
    "optional_ir_value_type",
    "optional_pointer_pointee",
]


class _IRValueLike(Protocol):
    @property
    def type(self) -> object:
        """返回 backend value 类型。"""

        ...


class IRNamedValueLike(_IRValueLike, Protocol):
    """声明带名称的 backend value 最小表面。"""

    @property
    def name(self) -> str:
        """返回 backend value 名称。"""

        ...


class _IRConstantLike(_IRValueLike, Protocol):
    @property
    def constant(self) -> object:
        """返回 backend constant 载荷。"""

        ...


class _IRPointerTypeLike(Protocol):
    @property
    def pointee(self) -> object:
        """返回 Cy provider 传播的 pointee metadata。"""

        ...


class _IRIntegerTypeLike(Protocol):
    width: int


class _IRLiteralStructTypeLike(Protocol):
    elements: tuple[object, ...]


def ir_value_type(value: object) -> object:
    """返回已经由 backend capability 确认为 IR value 的类型。"""

    return cast(_IRValueLike, value).type


def optional_ir_value_name(value: object) -> str | None:
    """返回 backend value 的可选名称。"""

    try:
        return cast(IRNamedValueLike, value).name
    except AttributeError:
        return None


def optional_ir_value_type(value: object) -> object | None:
    """返回 backend value 的可选类型。"""

    try:
        return cast(_IRValueLike, value).type
    except AttributeError:
        return None


def constant_payload(value: object) -> object:
    """返回已经由 backend capability 确认为 constant 的载荷。"""

    return cast(_IRConstantLike, value).constant


def optional_pointer_pointee(typ: object) -> object | None:
    """返回 provider 可选传播的 opaque pointer pointee metadata。"""

    try:
        return cast(_IRPointerTypeLike, typ).pointee
    except AttributeError:
        return None


def integer_type_width(typ: object) -> int:
    """返回已经由 backend capability 确认为 integer type 的位宽。"""

    return cast(_IRIntegerTypeLike, typ).width


def literal_struct_elements(typ: object) -> tuple[object, ...]:
    """返回已经由 provider 确认为 literal struct 的字段类型。"""

    return tuple(cast(_IRLiteralStructTypeLike, typ).elements)
