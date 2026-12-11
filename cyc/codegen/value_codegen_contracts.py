"""Define the minimal backend object contract used by LLVM value codegen."""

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
        """Return the backend value type."""

        ...


class IRNamedValueLike(_IRValueLike, Protocol):
    """Declare the minimal surface for a named backend value."""

    @property
    def name(self) -> str:
        """Return the backend value name."""

        ...


class _IRConstantLike(_IRValueLike, Protocol):
    @property
    def constant(self) -> object:
        """Return the backend constant payload."""

        ...


class _IRPointerTypeLike(Protocol):
    @property
    def pointee(self) -> object:
        """Return the pointee metadata propagated by the Cy provider."""

        ...


class _IRIntegerTypeLike(Protocol):
    width: int


class _IRLiteralStructTypeLike(Protocol):
    elements: tuple[object, ...]


def ir_value_type(value: object) -> object:
    """Return the type already verified as an IR value by backend capabilities."""

    return cast(_IRValueLike, value).type


def optional_ir_value_name(value: object) -> str | None:
    """Return the optional name of the backend value."""

    try:
        return cast(IRNamedValueLike, value).name
    except AttributeError:
        return None


def optional_ir_value_type(value: object) -> object | None:
    """Return the optional type of the backend value."""

    try:
        return cast(_IRValueLike, value).type
    except AttributeError:
        return None


def constant_payload(value: object) -> object:
    """Return the payload confirmed as a constant by the backend capability."""

    return cast(_IRConstantLike, value).constant


def optional_pointer_pointee(typ: object) -> object | None:
    """Return the opaque pointer pointee metadata optionally propagated by the provider."""

    try:
        return cast(_IRPointerTypeLike, typ).pointee
    except AttributeError:
        return None


def integer_type_width(typ: object) -> int:
    """Return the bit width confirmed as an integer type by the backend capability."""

    return cast(_IRIntegerTypeLike, typ).width


def literal_struct_elements(typ: object) -> tuple[object, ...]:
    """Return the field types confirmed as a literal struct by the provider."""

    return tuple(cast(_IRLiteralStructTypeLike, typ).elements)
