"""HIR 类型节点定义。"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum, auto
from typing import override

from cyc.hir.provenance import HirProvenance
from cyc.hir.scope_contract import SemanticScopeView
from cyc.hir.source_location import SourceSpan

__all__: list[str] = [
    "HirArrayType",
    "HirAssociatedTypeRef",
    "HirConstType",
    "HirConstrainedProtocolType",
    "HirCrefType",
    "HirDictType",
    "HirDictViewTypeMetadata",
    "HirFuncType",
    "HirGenericClassType",
    "HirIListType",
    "HirIteratorTypeMetadata",
    "HirListType",
    "HirNode",
    "HirPrimitiveType",
    "HirRefType",
    "HirSetType",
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
    """所有 HIR 节点的共同基类。"""

    provenance: HirProvenance = field(
        default_factory=HirProvenance,
        init=False,
        repr=False,
        compare=False,
    )

    @property
    def span(self) -> SourceSpan | None:
        """返回该节点在源码中的覆盖区间。"""

        return self.provenance.span

    @property
    def name_span(self) -> SourceSpan | None:
        """返回该节点主标识符（若存在）在源码中的精确区间。"""

        return self.provenance.name_span


class PrimitiveKind(Enum):
    """HIR 原始类型种类。"""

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
    STR = auto()
    NONETYPE = auto()
    VOID = auto()


@dataclass
class HirType(HirNode):
    """所有 HIR 类型节点的共同基类。"""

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


@dataclass(slots=True)
class HirDictViewTypeMetadata:
    """保存 dict view 类型的键和值类型。"""

    key: HirType | None = None
    value: HirType | None = None


@dataclass(slots=True)
class HirIteratorTypeMetadata:
    """保存内建 iterator 类型的已解析元素与容器形状。"""

    inner: HirType | None = None
    array_size: int | None = None
    key: HirType | None = None
    value: HirType | None = None
    elements: tuple[HirType, ...] | None = None
    value_type: HirType | None = None


@dataclass
class HirUnresolvedType(HirType):
    """表示尚未绑定到命名声明的类型名称。"""

    name: str
    dict_view_metadata: HirDictViewTypeMetadata = field(
        default_factory=HirDictViewTypeMetadata,
        init=False,
        repr=False,
        compare=False,
    )
    iterator_metadata: HirIteratorTypeMetadata = field(
        default_factory=HirIteratorTypeMetadata,
        init=False,
        repr=False,
        compare=False,
    )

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
    def __repr__(self) -> str:
        return f"ref[{self.inner}]"


@dataclass
class HirCrefType(HirType):
    """cref[T]"""

    inner: HirType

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
class HirVrefType(HirType):
    """vref[T]"""

    inner: HirType

    @override
    def __repr__(self) -> str:
        return f"vref[{self.inner}]"


@dataclass
class HirConstType(HirType):
    """const[T]"""

    inner: HirType

    @override
    def __repr__(self) -> str:
        return f"const[{self.inner}]"


@dataclass
class HirTypeObjectType(HirType):
    """Runtime type object value for a statically-known type."""

    inner: HirType

    @override
    def __repr__(self) -> str:
        return f"type[{self.inner}]"


@dataclass
class HirFuncType(HirType):
    """Function type: (params) -> return_type"""

    params: list[HirType] = field(default_factory=list)
    return_type: HirType | None = None


@dataclass
class HirListType(HirType):
    """可变列表类型。"""

    inner: HirType

    @override
    def __repr__(self) -> str:
        return f"list[{self.inner}]"


@dataclass
class HirIListType(HirType):
    """Initializer-list parameter surface; lowered to list[T] at callable boundaries."""

    inner: HirType

    @override
    def __repr__(self) -> str:
        return f"ilist[{self.inner}]"


@dataclass
class HirDictType(HirType):
    """键值映射类型。"""

    key: HirType
    value: HirType

    @override
    def __repr__(self) -> str:
        return f"dict[{self.key}, {self.value}]"


@dataclass
class HirSetType(HirType):
    """集合类型。"""

    inner: HirType

    @override
    def __repr__(self) -> str:
        return f"set[{self.inner}]"


@dataclass
class HirTupleType(HirType):
    """定长异构元组类型。"""

    elements: list[HirType] = field(default_factory=list)

    @override
    def __repr__(self) -> str:
        return "tuple[" + ", ".join(repr(t) for t in self.elements) + "]"


@dataclass
class HirArrayType(HirType):
    """固定长度数组类型。"""

    inner: HirType
    size: HirNode | int | str | None = None

    @override
    def __repr__(self) -> str:
        return f"array[{self.inner}, {self.size}]"


@dataclass
class HirVariantType(HirType):
    """保留成员 tag 顺序的 variant 类型。"""

    members: list[HirType] = field(default_factory=list)

    @override
    def __repr__(self) -> str:
        return "variant[" + ", ".join(repr(t) for t in self.members) + "]"


@dataclass
class HirUnionType(HirType):
    """A | B in constraint/type syntax before context-specific lowering."""

    members: list[HirType] = field(default_factory=list)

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
    def __repr__(self) -> str:
        args = ", ".join(repr(arg) for arg in self.type_args)
        return f"{self.name}[{args}]"
