"""Grounded symbols and primitive native support bindings."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum

__all__: list[str] = [
    "INLINE_PRIMITIVE_BINARY_METHODS",
    "INLINE_PRIMITIVE_UNARY_METHODS",
    "GroundedFunction",
    "GroundedFunctionKind",
    "GroundedPrimitiveType",
    "InlinePolicy",
    "Purity",
    "inline_primitive_opcode",
    "is_supported_inline_primitive",
]


class GroundedFunctionKind(str, Enum):
    """Describe whether a grounded symbol is runtime-provided or LLVM-inlined."""

    RUNTIME = "runtime"
    INLINE_PRIMITIVE = "inline_primitive"


class InlinePolicy(str, Enum):
    """Describe whether an inline primitive must always be inlined."""

    NORMAL = "normal"
    ALWAYS = "always"


class Purity(str, Enum):
    """Describe the LLVM purity attributes of a grounded function."""

    UNKNOWN = "unknown"
    READNONE = "readnone"


INLINE_PRIMITIVE_BINARY_METHODS: dict[str, str] = {
    "__add__": "add",
    "__sub__": "sub",
    "__mul__": "mul",
    "__truncdiv__": "truncdiv",
    "__div__": "div",
    "__mod__": "mod",
    "__and__": "and",
    "__or__": "or",
    "__xor__": "xor",
    "__lshift__": "shl",
    "__rshift__": "shr",
    "__eq__": "eq",
    "__ne__": "ne",
    "__lt__": "lt",
    "__le__": "le",
    "__gt__": "gt",
    "__ge__": "ge",
}

INLINE_PRIMITIVE_UNARY_METHODS: dict[str, str] = {
    "__pos__": "pos",
    "__neg__": "neg",
    "__invert__": "invert",
}


@dataclass(frozen=True)
class GroundedFunction:
    """
    Grounded functions describe native-facing symbols known to the compiler.
    Runtime functions have a C/C++ support source; inline primitives are emitted
    as internal LLVM bodies and must not rely on a support fallback.
    """

    name: str
    params: tuple[str, ...]
    return_type: str
    c_symbol: str | None = None
    support_source: str = ""
    overloadable: bool = True
    kind: GroundedFunctionKind = GroundedFunctionKind.RUNTIME
    inline_policy: InlinePolicy = InlinePolicy.NORMAL
    purity: Purity = Purity.UNKNOWN

    def __post_init__(self) -> None:
        """Normalize a single parameter name into a parameter tuple."""

        if isinstance(self.params, str):
            object.__setattr__(self, "params", (self.params,))


def inline_primitive_opcode(grounded: GroundedFunction) -> str | None:
    """Return the stable opcode name corresponding to a grounded inline primitive."""

    if grounded.kind != GroundedFunctionKind.INLINE_PRIMITIVE:
        return None
    if grounded.inline_policy != InlinePolicy.ALWAYS:
        return None
    if len(grounded.params) == 1:
        return INLINE_PRIMITIVE_UNARY_METHODS.get(grounded.name)
    if len(grounded.params) == 2:
        return INLINE_PRIMITIVE_BINARY_METHODS.get(grounded.name)
    return None


def is_supported_inline_primitive(grounded: GroundedFunction) -> bool:
    """Check whether a grounded function has a supported inline primitive opcode."""

    return inline_primitive_opcode(grounded) is not None


@dataclass(frozen=True)
class GroundedPrimitiveType:
    """Interface for primitive types.
    Each primitive type must declare its C type name and the GroundedFunction names corresponding to its magic functions (such as __str__),
    so the compiler can emit the appropriate call code when these methods are invoked.
    """

    name: str
    c_type: str
    llvm_type: str
    methods: dict[str, tuple[GroundedFunction, ...]] = field(default_factory=dict)
