"""HIR types node definitions。"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum, auto

from cyc.hir.metadata import HirProvenance
from cyc.hir.scope_contract import SemanticScopeView

__all__: list[str] = [
    "HirNode",
    "PrimitiveKind",
    "HirType",
    "HirUnresolvedType",
    "HirPrimitiveType",
    "HirRefType",
    "HirCrefType",
    "HirUrefType",
    "HirVrefType",
    "HirConstType",
    "HirTypeObjectType",
    "HirFuncType",
    "HirListType",
    "HirIListType",
    "HirDictType",
    "HirSetType",
    "HirTupleType",
    "HirArrayType",
    "HirVariantType",
    "HirUnionType",
    "HirAssociatedTypeRef",
    "HirConstrainedProtocolType",
    "HirGenericClassType",
]


@dataclass
class HirNode:
    """Base class for all HIR nodes."""

    provenance: HirProvenance = field(
        default_factory=HirProvenance,
        init=False,
        repr=False,
        compare=False,
    )

class PrimitiveKind(Enum):
    INT8 = auto();  INT16 = auto();  INT32 = auto();  INT64 = auto()
    UINT8 = auto(); UINT16 = auto(); UINT32 = auto(); UINT64 = auto()
    FLOAT32 = auto(); FLOAT64 = auto()
    BOOL = auto()
    STR = auto()
    NONETYPE = auto()
    VOID = auto()  # for functions returning nothing (will map to NoneType)

@dataclass
class HirType(HirNode):
    """Base for all type nodes."""

    scope: SemanticScopeView[HirNode, HirNode] | None = field(
        default=None,
        init=False,
        repr=False,
        compare=False,
    )
    class_field_types: dict[str, HirType] = field(
        default_factory=dict,
        init=False,
        repr=False,
        compare=False,
    )

@dataclass
class HirUnresolvedType(HirType):
    """A type that has not been resolved yet (just a name)."""
    name: str

    def __repr__(self):
        return f"Unresolved({self.name})"

@dataclass
class HirPrimitiveType(HirType):
    """A resolved primitive type (int64, float64, etc.)."""
    kind: PrimitiveKind

    def __repr__(self):
        return self.kind.name.lower()

@dataclass
class HirRefType(HirType):
    """ref[T]"""
    inner: HirType

    def __repr__(self):
        return f"ref[{self.inner}]"

@dataclass
class HirCrefType(HirType):
    """cref[T]"""
    inner: HirType

    def __repr__(self):
        return f"cref[{self.inner}]"

@dataclass
class HirUrefType(HirType):
    """uref"""

    def __repr__(self):
        return "uref"

@dataclass
class HirVrefType(HirType):
    """vref[T]"""
    inner: HirType

    def __repr__(self):
        return f"vref[{self.inner}]"

@dataclass
class HirConstType(HirType):
    """const[T]"""
    inner: HirType

    def __repr__(self):
        return f"const[{self.inner}]"

@dataclass
class HirTypeObjectType(HirType):
    """Runtime type object value for a statically-known type."""
    inner: HirType

    def __repr__(self):
        return f"type[{self.inner}]"

@dataclass
class HirFuncType(HirType):
    """Function type: (params) -> return_type"""
    params: list[HirType] = field(default_factory=list)
    return_type: HirType | None = None

@dataclass
class HirListType(HirType):
    inner: HirType

    def __repr__(self):
        return f"list[{self.inner}]"

@dataclass
class HirIListType(HirType):
    """Initializer-list parameter surface; lowered to list[T] at callable boundaries."""
    inner: HirType

    def __repr__(self):
        return f"ilist[{self.inner}]"

@dataclass
class HirDictType(HirType):
    key: HirType
    value: HirType

    def __repr__(self):
        return f"dict[{self.key}, {self.value}]"

@dataclass
class HirSetType(HirType):
    inner: HirType

    def __repr__(self):
        return f"set[{self.inner}]"

@dataclass
class HirTupleType(HirType):
    elements: list[HirType] = field(default_factory=list)

    def __repr__(self):
        return "tuple[" + ", ".join(repr(t) for t in self.elements) + "]"

@dataclass
class HirArrayType(HirType):
    inner: HirType
    size: HirNode | int | str | None = None

    def __repr__(self):
        return f"array[{self.inner}, {self.size}]"

@dataclass
class HirVariantType(HirType):
    members: list[HirType] = field(default_factory=list)

    def __repr__(self):
        return "variant[" + ", ".join(repr(t) for t in self.members) + "]"

@dataclass
class HirUnionType(HirType):
    """A | B in constraint/type syntax before context-specific lowering."""
    members: list[HirType] = field(default_factory=list)

    def __repr__(self):
        return " | ".join(repr(t) for t in self.members)

@dataclass
class HirAssociatedTypeRef(HirType):
    """Reference to a protocol associated type such as Self.Item."""
    protocol_name: str
    name: str

    def __repr__(self):
        return f"{self.protocol_name}.{self.name}"

@dataclass
class HirConstrainedProtocolType(HirType):
    """Runtime protocol existential with explicit associated type bindings."""
    name: str
    associated_types: dict[str, HirType] = field(default_factory=dict)

    def __repr__(self):
        bindings = ", ".join(
            f"{name} = {typ}" for name, typ in self.associated_types.items()
        )
        return f"{self.name}[{bindings}]"

@dataclass
class HirGenericClassType(HirType):
    """Explicit generic class type: Class[T, ...]."""
    name: str
    type_args: list[HirType] = field(default_factory=list)

    def __repr__(self):
        args = ", ".join(repr(arg) for arg in self.type_args)
        return f"{self.name}[{args}]"
