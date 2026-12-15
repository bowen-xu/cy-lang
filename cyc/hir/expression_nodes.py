"""HIR expression node definitions."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal, override

from cyc.hir.metadata import (
    HirMembershipDispatchMetadata,
    HirResolvedCallMetadata,
    HirRuntimeDispatchMetadata,
)
from cyc.hir.scope_contract import SemanticScopeView
from cyc.hir.type_nodes import (
    HirDictType,
    HirNode,
    HirType,
    HirVariantType,
)

__all__: list[str] = [
    "HirArrayConsExpr",
    "HirAttr",
    "HirBinOp",
    "HirCall",
    "HirCallSourceEntry",
    "HirCrefExpr",
    "HirCrefLoadExpr",
    "HirDictLiteral",
    "HirExceptionReflectionKind",
    "HirExpression",
    "HirGenericClassConsExpr",
    "HirGenericClassTypeObjectExpr",
    "HirHasattr",
    "HirIsinstance",
    "HirKwStarArg",
    "HirListLiteral",
    "HirLiteral",
    "HirNameRef",
    "HirNewExpr",
    "HirPtrIntrinsicKind",
    "HirRefExpr",
    "HirSetLiteral",
    "HirSlice",
    "HirStarArg",
    "HirSubscript",
    "HirTernary",
    "HirTupleLiteral",
    "HirTypeExpr",
    "HirUnaryOp",
    "HirUnsafeCastExpr",
    "HirVariantConsExpr",
    "HirVrefExpr",
]

type HirExceptionReflectionKind = Literal["except_exception", "exception_record"]
type HirPtrIntrinsicKind = Literal[
    "sizeof",
    "alignof",
    "type_desc",
    "type_desc_copy_init",
    "type_desc_drop",
    "type_desc_hash",
    "type_desc_eq",
    "ptr_memcpy",
    "ptr_memmove",
    "ptr_trap",
    "eh_is_active_unwind",
    "eh_terminate",
    "null",
    "init",
    "destroy",
    "alloc",
    "realloc",
    "bytes_alloc",
    "bytes_realloc",
    "dealloc",
    "is_null",
    "from_uref",
    "as_uref",
    "as_ref",
    "as_cref",
]


@dataclass
class HirExpression(HirNode):
    """Base class for expression nodes and their explicit semantic state."""

    resolved_type: HirType | None = field(
        default=None,
        init=False,
        repr=False,
        compare=False,
    )
    resolved_def: HirNode | None = field(
        default=None,
        kw_only=True,
        repr=False,
        compare=False,
    )
    declared_target_type: HirType | None = field(
        default=None,
        init=False,
        repr=False,
        compare=False,
    )
    scope: SemanticScopeView[HirNode, HirNode] | None = field(
        default=None,
        init=False,
        repr=False,
        compare=False,
    )
    call_metadata: HirResolvedCallMetadata[HirCall] = field(
        default_factory=HirResolvedCallMetadata,
        init=False,
        repr=False,
        compare=False,
    )
    function_value_target: HirNode | None = field(
        default=None,
        init=False,
        repr=False,
        compare=False,
    )
    type_object_actual_type: HirType | None = field(
        default=None,
        init=False,
        repr=False,
        compare=False,
    )
    is_readonly: bool = field(
        default=False,
        init=False,
        repr=False,
        compare=False,
    )


@dataclass
class HirArrayConsExpr(HirExpression):
    """Fixed-size array constructor: array[T, N]([values])."""

    element_type: HirType
    size: HirNode | int | str | None
    elements: list[HirExpression] = field(default_factory=list)
    default_initialized: bool = False

    @override
    def __repr__(self) -> str:
        return f"ArrayCons({self.element_type}, {self.size})"


@dataclass
class HirCallSourceEntry:
    """Record a single explicit argument or unpack source in call-site source order."""

    kind: Literal["pos", "star", "kw", "kwstar", "effect_only"]
    expr: HirExpression
    keyword: str | None = None
    unpack_temp: HirNode | None = None


@dataclass
class HirGenericClassConsExpr(HirExpression):
    """Explicit generic class construction: Class[T, ...](args...)."""

    class_name: str
    type_args: list[HirType] = field(default_factory=list)
    args: list[HirExpression] = field(default_factory=list)
    kwargs: dict[str, HirExpression] = field(default_factory=dict)
    kw_unpack_args: list[HirKwStarArg] = field(default_factory=list)
    resolved_call: HirExpression | None = None
    source_entries: list[HirCallSourceEntry] = field(
        default_factory=list,
        repr=False,
        compare=False,
    )
    intrinsic_kind: HirPtrIntrinsicKind | None = field(
        default=None,
        init=False,
        repr=False,
        compare=False,
    )

    @override
    def __repr__(self) -> str:
        return f"GenericClassCons({self.class_name})"


@dataclass
class HirVariantConsExpr(HirExpression):
    """Explicit variant construction: variant[A, B](value)."""

    variant_type: HirVariantType
    value: HirExpression
    selected_index: int | None = None

    @override
    def __repr__(self) -> str:
        return f"VariantCons({self.variant_type}, {self.value})"


@dataclass
class HirLiteral(HirExpression):
    """Integer, float, string, bool, or None literal."""

    value: int | float | str | bool | None = 0
    kind: str = "int"  # "int", "float", "str", "bool", "none"

    @override
    def __repr__(self) -> str:
        return f"Literal({self.value!r}:{self.kind})"


@dataclass
class HirNameRef(HirExpression):
    """Reference to a variable/function/class name."""

    name: str
    generic_type_object_type: HirType | None = None
    resolved_exception_constructor: HirNode | None = field(
        default=None,
        init=False,
        repr=False,
        compare=False,
    )

    @override
    def __repr__(self) -> str:
        return f"Name({self.name})"


@dataclass
class HirBinOp(HirExpression):
    """Binary operation: left op right."""

    op: str  # '+', '-', '*', '/', '==', etc.
    left: HirExpression
    right: HirExpression
    resolved_operator_function: HirNode | None = field(
        default=None,
        init=False,
        repr=False,
        compare=False,
    )
    operator_arguments: list[HirExpression] = field(
        default_factory=list,
        init=False,
        repr=False,
        compare=False,
    )
    membership_dispatch: HirMembershipDispatchMetadata[
        HirNode,
        HirExpression,
    ] = field(
        default_factory=HirMembershipDispatchMetadata,
        init=False,
        repr=False,
        compare=False,
    )

    @override
    def __repr__(self) -> str:
        return f"BinOp({self.op})"


@dataclass
class HirUnaryOp(HirExpression):
    """Unary operation: -x, +x, ~x, not x"""

    op: str
    operand: HirExpression

    @override
    def __repr__(self) -> str:
        return f"Unary({self.op})"


@dataclass
class HirCall(HirExpression):
    """Function call: callee(args)."""

    callee: HirExpression
    args: list[HirExpression]
    kwargs: dict[str, HirExpression] = field(default_factory=dict)
    kw_unpack_args: list[HirKwStarArg] = field(default_factory=list)
    resolved_func: HirNode | None = None
    resolved_ctor: HirNode | None = field(
        default=None,
        init=False,
        repr=False,
        compare=False,
    )
    type_alias_constructor_class: HirNode | None = field(
        default=None,
        init=False,
        repr=False,
        compare=False,
    )
    type_object_constructor_class: HirNode | None = field(
        default=None,
        init=False,
        repr=False,
        compare=False,
    )
    unpack_temporaries: list[HirNode] = field(
        default_factory=list,
        init=False,
        repr=False,
        compare=False,
    )
    is_type_object_zero_call: bool = field(
        default=False,
        init=False,
        repr=False,
        compare=False,
    )
    concrete_types: list[HirType] | None = None
    runtime_kwarg_sources: list[HirExpression] = field(default_factory=list)
    source_entries: list[HirCallSourceEntry] = field(
        default_factory=list,
        repr=False,
        compare=False,
    )
    runtime_kw_unpack_dicts: list[tuple[HirNode, HirDictType]] = field(
        default_factory=list,
        init=False,
        repr=False,
        compare=False,
    )
    runtime_kw_unpack_compatible_params: dict[str, set[str]] = field(
        default_factory=dict,
        init=False,
        repr=False,
        compare=False,
    )
    runtime_dispatch: HirRuntimeDispatchMetadata[
        HirNode,
        HirNode,
        HirExpression,
    ] = field(
        default_factory=HirRuntimeDispatchMetadata,
        init=False,
        repr=False,
        compare=False,
    )
    cref_protocol_receiver: HirExpression | None = field(
        default=None,
        init=False,
        repr=False,
        compare=False,
    )
    alloc_element_type: HirType | None = field(
        default=None,
        init=False,
        repr=False,
        compare=False,
    )
    dealloc_reference_type: HirType | None = field(
        default=None,
        init=False,
        repr=False,
        compare=False,
    )
    ptr_intrinsic_kind: HirPtrIntrinsicKind | None = field(
        default=None,
        init=False,
        repr=False,
        compare=False,
    )
    ptr_intrinsic_element_type: HirType | None = field(
        default=None,
        init=False,
        repr=False,
        compare=False,
    )
    class_assign_function: HirNode | None = field(
        default=None,
        init=False,
        repr=False,
        compare=False,
    )
    class_assign_arguments: list[HirExpression] = field(
        default_factory=list,
        init=False,
        repr=False,
        compare=False,
    )

    @override
    def __repr__(self) -> str:
        return f"Call({self.callee})"


@dataclass
class HirStarArg(HirExpression):
    """Call argument unpacking: f(*value)."""

    value: HirExpression


@dataclass
class HirKwStarArg(HirExpression):
    """Keyword call argument unpacking: f(**value)."""

    value: HirExpression


@dataclass
class HirSubscript(HirExpression):
    """Index access: expr[index]."""

    obj: HirExpression
    index: HirExpression
    resolved_setitem: HirNode | None = None
    resolved_getitem_function: HirNode | None = field(
        default=None,
        init=False,
        repr=False,
        compare=False,
    )
    is_slice_value_subscript: bool = field(
        default=False,
        init=False,
        repr=False,
        compare=False,
    )

    @override
    def __repr__(self) -> str:
        return "Subscript"


@dataclass
class HirAttr(HirExpression):
    """Attribute access: expr.name."""

    obj: HirExpression
    name: str

    @override
    def __repr__(self) -> str:
        return f"Attr({self.name})"


@dataclass
class HirTernary(HirExpression):
    """Ternary: true_val if cond else false_val."""

    cond: HirExpression
    true_val: HirExpression
    false_val: HirExpression

    @override
    def __repr__(self) -> str:
        return "Ternary"


@dataclass
class HirSlice(HirExpression):
    """a:b:c slice expression."""

    start: HirExpression | None = None
    stop: HirExpression | None = None
    step: HirExpression | None = None

    @override
    def __repr__(self) -> str:
        s = f"{self.start or ''}:{self.stop or ''}"
        if self.step:
            s += f":{self.step}"
        return f"Slice({s})"


@dataclass
class HirListLiteral(HirExpression):
    """[...] literal."""

    elements: list[HirExpression] = field(default_factory=list)

    @override
    def __repr__(self) -> str:
        return f"List[{len(self.elements)}]"


@dataclass
class HirTupleLiteral(HirExpression):
    """(...) literal."""

    elements: list[HirExpression] = field(default_factory=list)

    @override
    def __repr__(self) -> str:
        return f"Tuple[{len(self.elements)}]"


@dataclass
class HirDictLiteral(HirExpression):
    """{key: value, ...} literal."""

    entries: list[tuple[HirExpression, HirExpression]] = field(default_factory=list)

    @override
    def __repr__(self) -> str:
        return f"Dict[{len(self.entries)}]"


@dataclass
class HirSetLiteral(HirExpression):
    """{value, ...} literal."""

    elements: list[HirExpression] = field(default_factory=list)

    @override
    def __repr__(self) -> str:
        return f"Set[{len(self.elements)}]"


@dataclass
class HirRefExpr(HirExpression):
    """ref(x) expression."""

    target: HirExpression
    expected_reference_type: HirType | None = field(
        default=None,
        init=False,
        repr=False,
        compare=False,
    )

    @override
    def __repr__(self) -> str:
        return f"ref({self.target})"


@dataclass
class HirCrefExpr(HirExpression):
    """cref(x) expression."""

    target: HirExpression
    expected_reference_type: HirType | None = field(
        default=None,
        init=False,
        repr=False,
        compare=False,
    )

    @override
    def __repr__(self) -> str:
        return f"cref({self.target})"


@dataclass
class HirCrefLoadExpr(HirExpression):
    """Compiler-inserted rvalue load from a cref[T]."""

    source: HirExpression

    @override
    def __repr__(self) -> str:
        return f"cref_load({self.source})"


@dataclass
class HirVrefExpr(HirExpression):
    """vref[T](x) expression."""

    target_type: HirType
    target: HirExpression
    uses_owned_type_object_constructor_result: bool = field(
        default=False,
        init=False,
        repr=False,
        compare=False,
    )

    @override
    def __repr__(self) -> str:
        return f"vref[{self.target_type}]({self.target})"


@dataclass
class HirUnsafeCastExpr(HirExpression):
    """T.unsafe_cast(x) expression."""

    target_type: HirType
    value: HirExpression

    @override
    def __repr__(self) -> str:
        return f"{self.target_type}.unsafe_cast({self.value})"


@dataclass
class HirNewExpr(HirExpression):
    """Object/array lifetime expression: new T(args) or new (place) T(args)."""

    target_type: HirType
    args: list[HirExpression] = field(default_factory=list)
    kwargs: dict[str, HirExpression] = field(default_factory=dict)
    kw_unpack_args: list[HirExpression] = field(default_factory=list)
    placement: HirExpression | None = None
    resolved_ctor: HirNode | None = None
    unpack_temporaries: list[HirNode] = field(
        default_factory=list,
        init=False,
        repr=False,
        compare=False,
    )
    runtime_kwarg_sources: list[HirExpression] = field(
        default_factory=list,
        init=False,
        repr=False,
        compare=False,
    )
    source_entries: list[HirCallSourceEntry] = field(
        default_factory=list,
        repr=False,
        compare=False,
    )
    runtime_kw_unpack_dicts: list[tuple[HirNode, HirDictType]] = field(
        default_factory=list,
        init=False,
        repr=False,
        compare=False,
    )
    runtime_kw_unpack_compatible_params: dict[str, set[str]] = field(
        default_factory=dict,
        init=False,
        repr=False,
        compare=False,
    )
    resolved_element_constructor: HirNode | None = field(
        default=None,
        init=False,
        repr=False,
        compare=False,
    )

    @override
    def __repr__(self) -> str:
        if self.placement is not None:
            return f"new ({self.placement}) {self.target_type}"
        return f"new {self.target_type}"


@dataclass
class HirIsinstance(HirExpression):
    """isinstance(expr, type) check."""

    expr: HirExpression
    type: HirType
    exception_reflection_kind: HirExceptionReflectionKind | None = field(
        default=None,
        init=False,
        repr=False,
        compare=False,
    )

    @override
    def __repr__(self) -> str:
        return f"isinstance({self.expr}, {self.type})"


@dataclass
class HirHasattr(HirExpression):
    """hasattr(obj, "method_name") check."""

    obj: HirExpression
    name: str

    @override
    def __repr__(self) -> str:
        return f"hasattr({self.obj}, {self.name!r})"


@dataclass
class HirTypeExpr(HirExpression):
    """type(expr) expression."""

    expr: HirExpression
    exception_reflection_kind: HirExceptionReflectionKind | None = field(
        default=None,
        init=False,
        repr=False,
        compare=False,
    )

    @override
    def __repr__(self) -> str:
        return f"type({self.expr})"


@dataclass
class HirGenericClassTypeObjectExpr(HirExpression):
    """Runtime type object value for an explicit generic class instance type."""

    class_name: str
    type_args: list[HirType] = field(default_factory=list)
    resolved_class: HirNode | None = None
    subscript_fallback: HirSubscript | None = None

    @override
    def __repr__(self) -> str:
        args = ", ".join(repr(arg) for arg in self.type_args)
        return f"type_object({self.class_name}[{args}])"
