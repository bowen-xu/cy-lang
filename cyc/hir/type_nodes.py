"""HIR type node definitions."""

from __future__ import annotations

import copy
from dataclasses import dataclass, field
from enum import Enum, auto
from typing import Self, cast, override

from cyc.hir.provenance import HirProvenance
from cyc.hir.scope_contract import (
    CLONE_BOUNDARY_SCOPE_KEY,
    CLONE_EXTERNAL_DECLARATION_KEY,
    CloneKeepsRule,
    CloneScopeBoundary,
    SemanticScopeView,
    scope_is_within,
)
from cyc.hir.source_location import SourceSpan

__all__: list[str] = [
    "HirArrayIteratorType",
    "HirArrayType",
    "HirAssociatedTypeRef",
    "HirConstType",
    "HirConstrainedProtocolType",
    "HirCrefType",
    "HirFuncType",
    "HirGenericClassType",
    "HirNode",
    "HirPrimitiveType",
    "HirPtrType",
    "HirRefType",
    "HirTupleIteratorType",
    "HirTupleType",
    "HirType",
    "HirTypeObjectType",
    "HirUnionType",
    "HirUnresolvedType",
    "HirUrefType",
    "HirVariantType",
    "HirVrefType",
    "PrimitiveKind",
]


@dataclass
class HirNode:
    """Common base class for all HIR nodes."""

    provenance: HirProvenance = field(
        default_factory=HirProvenance,
        init=False,
        repr=False,
        compare=False,
    )

    @property
    def span(self) -> SourceSpan | None:
        """Return the source span covered by this node."""

        return self.provenance.span

    @property
    def name_span(self) -> SourceSpan | None:
        """Return the exact source span of this node's primary identifier, if present."""

        return self.provenance.name_span

    def __deepcopy__(self, memo: dict[int, object]) -> Self:
        """Copy this node; a clone keeps the declarations around its subtree by identity.

        ``clone_hir_subtree`` puts a rule in its memo under ``CLONE_EXTERNAL_DECLARATION_KEY``.
        A declaration the copy reaches and the rule names is kept by identity instead of
        being copied, so the clone never copies a declaration around it. Without the rule
        the node is copied the way ``copy.deepcopy`` copies any object.
        """

        keeps = cast("CloneKeepsRule | None", memo.get(CLONE_EXTERNAL_DECLARATION_KEY))
        if keeps is not None and keeps(memo, self):
            memo[id(self)] = self
            return self
        # What copy.deepcopy does for an object without __deepcopy__: a shallow copy whose
        # fields are deep-copied as one state. The state is written back through vars(),
        # which only reaches fields the node already has.
        cloned = copy.copy(self)
        memo[id(self)] = cloned
        vars(cloned).update(copy.deepcopy(vars(self), memo))
        return cloned


class PrimitiveKind(Enum):
    """HIR primitive type kinds."""

    INT8 = auto()
    INT16 = auto()
    INT32 = auto()
    INT64 = auto()
    UINT8 = auto()
    UINT16 = auto()
    UINT32 = auto()
    UINT64 = auto()
    FLOAT32 = auto()
    FLOAT64 = auto()
    BOOL = auto()
    NONETYPE = auto()
    VOID = auto()


@dataclass
class HirType(HirNode):
    """Common base class for all HIR type nodes."""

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

    @override
    def __deepcopy__(self, memo: dict[int, object]) -> Self:
        """Clone this type tree without deep-copying ambient external scopes."""

        if self.scope is not None and id(self.scope) not in memo:
            boundary = memo.get(CLONE_BOUNDARY_SCOPE_KEY)
            if not (
                isinstance(boundary, CloneScopeBoundary)
                and scope_is_within(self.scope, boundary.root_scope)
            ):
                memo[id(self.scope)] = self.scope
        cloned = copy.copy(self)
        memo[id(self)] = cloned
        cloned.provenance = copy.deepcopy(self.provenance, memo)
        cloned.scope = copy.deepcopy(self.scope, memo)
        cloned.class_field_types = copy.deepcopy(self.class_field_types, memo)
        cloned._deepcopy_type_fields(memo)
        return cloned

    def _deepcopy_type_fields(self, memo: dict[int, object]) -> None:
        del memo


@dataclass
class HirUnresolvedType(HirType):
    """Represent a type name not yet bound to a named declaration."""

    name: str

    @override
    def __repr__(self) -> str:
        return f"Unresolved({self.name})"


@dataclass
class HirPrimitiveType(HirType):
    """A resolved primitive type (int64, float64, etc.)."""

    kind: PrimitiveKind

    @override
    def __repr__(self) -> str:
        return self.kind.name.lower()


@dataclass
class HirRefType(HirType):
    """ref[T]"""

    inner: HirType

    @override
    def _deepcopy_type_fields(self, memo: dict[int, object]) -> None:
        self.inner = copy.deepcopy(self.inner, memo)

    @override
    def __repr__(self) -> str:
        return f"ref[{self.inner}]"


@dataclass
class HirCrefType(HirType):
    """cref[T]"""

    inner: HirType

    @override
    def _deepcopy_type_fields(self, memo: dict[int, object]) -> None:
        self.inner = copy.deepcopy(self.inner, memo)

    @override
    def __repr__(self) -> str:
        return f"cref[{self.inner}]"


@dataclass
class HirUrefType(HirType):
    """uref"""

    @override
    def __repr__(self) -> str:
        return "uref"


@dataclass
class HirPtrType(HirRefType):
    """Unowned, nullable typed raw pointer: ptr[T].

    ``ptr[T]`` deliberately shares the typed-pointer storage representation of
    ``ref[T]`` so MIR and codegen reuse one load/store/GEP path.  The subclass
    relation is a representation detail only: HIR semantics checks
    ``HirPtrType`` first to keep nullability, explicit ``as_ref``/``as_uref``
    conversion, and null-tolerant arithmetic distinct from checked references.
    """

    @override
    def __repr__(self) -> str:
        return f"ptr[{self.inner}]"


@dataclass
class HirVrefType(HirType):
    """vref[T]"""

    inner: HirType

    @override
    def _deepcopy_type_fields(self, memo: dict[int, object]) -> None:
        self.inner = copy.deepcopy(self.inner, memo)

    @override
    def __repr__(self) -> str:
        return f"vref[{self.inner}]"


@dataclass
class HirConstType(HirType):
    """const[T]"""

    inner: HirType

    @override
    def _deepcopy_type_fields(self, memo: dict[int, object]) -> None:
        self.inner = copy.deepcopy(self.inner, memo)

    @override
    def __repr__(self) -> str:
        return f"const[{self.inner}]"


@dataclass
class HirTypeObjectType(HirType):
    """Runtime type object value for a statically-known type."""

    inner: HirType

    @override
    def _deepcopy_type_fields(self, memo: dict[int, object]) -> None:
        self.inner = copy.deepcopy(self.inner, memo)

    @override
    def __repr__(self) -> str:
        return f"type[{self.inner}]"


@dataclass
class HirFuncType(HirType):
    """Function type: (params) -> return_type"""

    params: list[HirType] = field(default_factory=list)
    return_type: HirType | None = None

    @override
    def _deepcopy_type_fields(self, memo: dict[int, object]) -> None:
        self.params = copy.deepcopy(self.params, memo)
        self.return_type = copy.deepcopy(self.return_type, memo)


@dataclass
class HirTupleType(HirType):
    """Fixed-length heterogeneous tuple type."""

    elements: list[HirType] = field(default_factory=list)

    @override
    def _deepcopy_type_fields(self, memo: dict[int, object]) -> None:
        self.elements = copy.deepcopy(self.elements, memo)

    @override
    def __repr__(self) -> str:
        return "tuple[" + ", ".join(repr(t) for t in self.elements) + "]"


@dataclass
class HirArrayType(HirType):
    """Fixed-length array type."""

    inner: HirType
    size: HirNode | int | str | None = None

    @override
    def _deepcopy_type_fields(self, memo: dict[int, object]) -> None:
        self.inner = copy.deepcopy(self.inner, memo)
        self.size = copy.deepcopy(self.size, memo)

    @override
    def __repr__(self) -> str:
        return f"array[{self.inner}, {self.size}]"


@dataclass
class HirArrayIteratorType(HirType):
    """Built-in iterator type for fixed-length arrays."""

    inner: HirType
    array_size: int
    is_storage: bool = False

    @override
    def _deepcopy_type_fields(self, memo: dict[int, object]) -> None:
        self.inner = copy.deepcopy(self.inner, memo)

    @override
    def __repr__(self) -> str:
        suffix = ".storage" if self.is_storage else ""
        return f"array.iterator{suffix}[{self.inner}, {self.array_size}]"


@dataclass
class HirTupleIteratorType(HirType):
    """Built-in iterator type for fixed-length tuples."""

    elements: tuple[HirType, ...]
    value_type: HirType
    is_storage: bool = False

    @override
    def _deepcopy_type_fields(self, memo: dict[int, object]) -> None:
        self.elements = tuple(copy.deepcopy(element, memo) for element in self.elements)
        self.value_type = copy.deepcopy(self.value_type, memo)

    @override
    def __repr__(self) -> str:
        suffix = ".storage" if self.is_storage else ""
        elems = ", ".join(repr(element) for element in self.elements)
        return f"tuple.iterator{suffix}[{elems}]"


@dataclass
class HirVariantType(HirType):
    """Variant type preserving member tag order."""

    members: list[HirType] = field(default_factory=list)

    @override
    def _deepcopy_type_fields(self, memo: dict[int, object]) -> None:
        self.members = copy.deepcopy(self.members, memo)

    @override
    def __repr__(self) -> str:
        return "variant[" + ", ".join(repr(t) for t in self.members) + "]"


@dataclass
class HirUnionType(HirType):
    """A | B in constraint/type syntax before context-specific lowering."""

    members: list[HirType] = field(default_factory=list)

    @override
    def _deepcopy_type_fields(self, memo: dict[int, object]) -> None:
        self.members = copy.deepcopy(self.members, memo)

    @override
    def __repr__(self) -> str:
        return " | ".join(repr(t) for t in self.members)


@dataclass
class HirAssociatedTypeRef(HirType):
    """Reference to a protocol associated type such as Self.Item."""

    protocol_name: str
    name: str

    @override
    def __repr__(self) -> str:
        return f"{self.protocol_name}.{self.name}"


@dataclass
class HirConstrainedProtocolType(HirType):
    """Runtime protocol existential with explicit associated type bindings."""

    name: str
    associated_types: dict[str, HirType] = field(default_factory=dict)

    @override
    def _deepcopy_type_fields(self, memo: dict[int, object]) -> None:
        self.associated_types = copy.deepcopy(self.associated_types, memo)

    @override
    def __repr__(self) -> str:
        bindings = ", ".join(
            f"{name} = {typ}" for name, typ in self.associated_types.items()
        )
        return f"{self.name}[{bindings}]"


@dataclass
class HirGenericClassType(HirType):
    """Explicit generic class type: Class[T, ...]."""

    name: str
    type_args: list[HirType] = field(default_factory=list)

    @override
    def _deepcopy_type_fields(self, memo: dict[int, object]) -> None:
        self.type_args = copy.deepcopy(self.type_args, memo)

    @override
    def __repr__(self) -> str:
        args = ", ".join(repr(arg) for arg in self.type_args)
        return f"{self.name}[{args}]"
