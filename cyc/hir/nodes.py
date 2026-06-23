"""
High-Level IR (HIR) node definitions.
All nodes inherit from HirNode. Types start unresolved and
are filled in during semantic analysis (in-place).

Reading guide: read this before ``HirBuilder`` and semantic analysis. Builder
creates these nodes from the ANTLR CST; NameResolver/TypeInferrer then attach
bindings, resolved types, and resolved call metadata that MIR lowering consumes.
"""

from dataclasses import dataclass, field
from enum import Enum, auto
from typing import Any


# ============================================================
# Base
# ============================================================

class HirNode:
    """Base class for all HIR nodes."""
    pass


# ============================================================
# Types
# ============================================================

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
    pass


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
    size: Any = None  # HirExpression | int | '...'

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


# ============================================================
# Expressions
# ============================================================

@dataclass
class HirExpression(HirNode):
    """Base for expression nodes.
    
    resolved_type is set during type inference (not a dataclass field).
    """
    def __post_init__(self):
        self.resolved_type: HirType | None = None


@dataclass
class HirArrayConsExpr(HirExpression):
    """Fixed-size array constructor: array[T, N]([values])."""
    element_type: HirType
    size: Any
    elements: list[HirExpression] = field(default_factory=list)
    default_initialized: bool = False

    def __repr__(self):
        return f"ArrayCons({self.element_type}, {self.size})"


@dataclass
class HirGenericClassConsExpr(HirExpression):
    """Explicit generic class construction: Class[T, ...](args...)."""
    class_name: str
    type_args: list[HirType] = field(default_factory=list)
    args: list[HirExpression] = field(default_factory=list)
    kwargs: dict[str, HirExpression] = field(default_factory=dict)
    kw_unpack_args: list["HirKwStarArg"] = field(default_factory=list)
    resolved_call: HirExpression | None = None

    def __repr__(self):
        return f"GenericClassCons({self.class_name})"


@dataclass
class HirVariantConsExpr(HirExpression):
    """Explicit variant construction: variant[A, B](value)."""
    variant_type: HirVariantType
    value: HirExpression
    selected_index: int | None = None

    def __repr__(self):
        return f"VariantCons({self.variant_type}, {self.value})"


@dataclass
class HirLiteral(HirExpression):
    """Integer, float, string, bool, or None literal."""
    value: int | float | str | bool | None = 0
    kind: str = "int"  # "int", "float", "str", "bool", "none"

    def __repr__(self):
        return f"Literal({self.value!r}:{self.kind})"


@dataclass
class HirNameRef(HirExpression):
    """Reference to a variable/function/class name."""
    name: str
    resolved_def: HirNode | None = None  # filled by resolver

    def __repr__(self):
        return f"Name({self.name})"


@dataclass
class HirBinOp(HirExpression):
    """Binary operation: left op right."""
    op: str  # '+', '-', '*', '/', '==', etc.
    left: HirExpression
    right: HirExpression

    def __repr__(self):
        return f"BinOp({self.op})"


@dataclass
class HirUnaryOp(HirExpression):
    """Unary operation: -x, +x, ~x, not x"""
    op: str
    operand: HirExpression

    def __repr__(self):
        return f"Unary({self.op})"


@dataclass
class HirCall(HirExpression):
    """Function call: callee(args)."""
    callee: HirExpression
    args: list[HirExpression]
    kwargs: dict[str, HirExpression] = field(default_factory=dict)
    kw_unpack_args: list["HirKwStarArg"] = field(default_factory=list)
    resolved_func: Any = None  # HirFunction after resolution
    concrete_types: list[HirType] | None = None

    def __repr__(self):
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
    resolved_setitem: Any = None

    def __repr__(self):
        return f"Subscript"


@dataclass
class HirAttr(HirExpression):
    """Attribute access: expr.name."""
    obj: HirExpression
    name: str

    def __repr__(self):
        return f"Attr({self.name})"


@dataclass
class HirTernary(HirExpression):
    """Ternary: true_val if cond else false_val."""
    cond: HirExpression
    true_val: HirExpression
    false_val: HirExpression

    def __repr__(self):
        return "Ternary"


@dataclass
class HirSlice(HirExpression):
    """a:b:c slice expression."""
    start: HirExpression | None = None
    stop: HirExpression | None = None
    step: HirExpression | None = None

    def __repr__(self):
        s = f"{self.start or ''}:{self.stop or ''}"
        if self.step: s += f":{self.step}"
        return f"Slice({s})"


@dataclass
class HirListLiteral(HirExpression):
    """[...] literal."""
    elements: list[HirExpression] = field(default_factory=list)

    def __repr__(self):
        return f"List[{len(self.elements)}]"


@dataclass
class HirTupleLiteral(HirExpression):
    """(...) literal."""
    elements: list[HirExpression] = field(default_factory=list)

    def __repr__(self):
        return f"Tuple[{len(self.elements)}]"


@dataclass
class HirDictLiteral(HirExpression):
    """{key: value, ...} literal."""
    entries: list[tuple[HirExpression, HirExpression]] = field(default_factory=list)

    def __repr__(self):
        return f"Dict[{len(self.entries)}]"


@dataclass
class HirSetLiteral(HirExpression):
    """{value, ...} literal."""
    elements: list[HirExpression] = field(default_factory=list)

    def __repr__(self):
        return f"Set[{len(self.elements)}]"


@dataclass
class HirRefExpr(HirExpression):
    """ref(x) expression."""
    target: HirExpression

    def __repr__(self):
        return f"ref({self.target})"


@dataclass
class HirCrefExpr(HirExpression):
    """cref(x) expression."""
    target: HirExpression

    def __repr__(self):
        return f"cref({self.target})"


@dataclass
class HirCrefLoadExpr(HirExpression):
    """Compiler-inserted rvalue load from a cref[T]."""
    source: HirExpression

    def __repr__(self):
        return f"cref_load({self.source})"


@dataclass
class HirVrefExpr(HirExpression):
    """vref[T](x) expression."""
    target_type: HirType
    target: HirExpression

    def __repr__(self):
        return f"vref[{self.target_type}]({self.target})"


@dataclass
class HirUnsafeCastExpr(HirExpression):
    """T.unsafe_cast(x) expression."""
    target_type: HirType
    value: HirExpression

    def __repr__(self):
        return f"{self.target_type}.unsafe_cast({self.value})"


@dataclass
class HirNewExpr(HirExpression):
    """Object/array lifetime expression: new T(args) or new (place) T(args)."""
    target_type: HirType
    args: list[HirExpression] = field(default_factory=list)
    kwargs: dict[str, HirExpression] = field(default_factory=dict)
    kw_unpack_args: list[HirExpression] = field(default_factory=list)
    placement: HirExpression | None = None
    resolved_ctor: Any = None

    def __repr__(self):
        if self.placement is not None:
            return f"new ({self.placement}) {self.target_type}"
        return f"new {self.target_type}"


@dataclass
class HirIsinstance(HirExpression):
    """isinstance(expr, type) check."""
    expr: HirExpression
    type: HirType

    def __repr__(self):
        return f"isinstance({self.expr}, {self.type})"


@dataclass
class HirHasattr(HirExpression):
    """hasattr(obj, "method_name") check."""
    obj: HirExpression
    name: str

    def __repr__(self):
        return f"hasattr({self.obj}, {self.name!r})"


@dataclass
class HirTypeExpr(HirExpression):
    """type(expr) expression."""
    expr: HirExpression

    def __repr__(self):
        return f"type({self.expr})"


@dataclass
class HirGenericClassTypeObjectExpr(HirExpression):
    """Runtime type object value for an explicit generic class instance type."""
    class_name: str
    type_args: list[HirType] = field(default_factory=list)
    resolved_class: Any = None

    def __repr__(self):
        args = ", ".join(repr(arg) for arg in self.type_args)
        return f"type_object({self.class_name}[{args}])"


# ============================================================
# Statements
# ============================================================

@dataclass
class HirStatement(HirNode):
    """Base for statement nodes."""
    pass


@dataclass
class HirVarDecl(HirStatement, HirExpression):
    """Variable declaration: name : type = init.
    
    Acts as both statement and expression (evaluates to the var ref).
    """
    name: str
    type_annotation: HirType | None = None
    initializer: HirExpression | None = None
    is_const: bool = False
    is_nonlocal: bool = False
    is_global: bool = False

    def __repr__(self):
        return f"VarDecl({self.name})"


@dataclass
class HirAssign(HirStatement):
    """Assignment: target = expr (when target already defined)."""
    target: HirExpression
    value: HirExpression

    def __repr__(self):
        return "Assign"


@dataclass
class HirDel(HirStatement):
    """Manual heap destruction: del ref_value."""
    target: HirExpression

    def __repr__(self):
        return "Del"


@dataclass
class HirReturn(HirStatement):
    """Return statement."""
    value: HirExpression | None = None

    def __repr__(self):
        return f"Return({self.value})"


@dataclass
class HirExprStmt(HirStatement):
    """Expression used as statement (e.g., function call)."""
    expr: HirExpression

    def __repr__(self):
        return f"ExprStmt({self.expr})"


@dataclass
class HirIf(HirStatement):
    """If/elif/else statement."""
    cond: HirExpression
    then_body: list[HirStatement]
    elif_clauses: list[tuple[HirExpression, list[HirStatement]]] = field(default_factory=list)
    else_body: list[HirStatement] | None = None

    def __repr__(self):
        return "If"


@dataclass
class HirWhile(HirStatement):
    """While loop."""
    cond: HirExpression
    body: list[HirStatement]

    def __repr__(self):
        return "While"


@dataclass
class HirFor(HirStatement):
    """For loop."""
    target: str
    iterable: HirExpression
    body: list[HirStatement]
    targets: list[str] = field(default_factory=list)

    def __post_init__(self):
        if not self.targets:
            self.targets = [self.target]

    def __repr__(self):
        return f"For({', '.join(self.targets)})"


@dataclass
class HirMatchCase(HirNode):
    """One match/case arm."""
    kind: str  # "wildcard", "literal", "type", "tuple", or "class"
    body: list[HirStatement]
    pattern_expr: HirExpression | None = None
    pattern_type: HirType | None = None
    pattern_elements: list[Any] = field(default_factory=list)
    pattern_fields: list[Any] = field(default_factory=list)
    field_name: str | None = None
    guard: HirExpression | None = None
    bind_name: str | None = None
    bind_decl: Any = None
    is_rest: bool = False


@dataclass
class HirMatch(HirStatement):
    """match statement with first-match case semantics."""
    subject: HirExpression
    cases: list[HirMatchCase] = field(default_factory=list)

    def __repr__(self):
        return f"Match({len(self.cases)} cases)"


@dataclass
class HirBreak(HirStatement):
    pass


@dataclass
class HirContinue(HirStatement):
    pass


@dataclass
class HirPass(HirStatement):
    pass


@dataclass
class HirNonlocal(HirStatement):
    """nonlocal x, y, z declaration."""
    names: list[str] = field(default_factory=list)


@dataclass
class HirGlobal(HirStatement):
    """global x, y, z declaration."""
    names: list[str] = field(default_factory=list)


@dataclass
class HirTry(HirStatement):
    """try/except block."""
    body: list[HirStatement]
    except_clauses: list[tuple[str, str | None, list[HirStatement]]]  # (exc_type, as_name, body)
    finally_body: list[HirStatement] = field(default_factory=list)

    def __repr__(self):
        suffix = ", finally" if self.finally_body else ""
        return f"Try({len(self.except_clauses)} excepts{suffix})"


@dataclass
class HirRaise(HirStatement):
    expr: HirExpression | None = None


# ============================================================
# Functions & Classes
# ============================================================

@dataclass
class HirParam(HirNode):
    """Function parameter."""
    name: str
    type_annotation: HirType | None = None
    default: HirExpression | None = None
    is_args: bool = False   # *args
    is_kwargs: bool = False # **kwargs

    def __repr__(self):
        prefix = '*' if self.is_args else '**' if self.is_kwargs else ''
        return f"Param({prefix}{self.name})"


@dataclass
class HirGenericParam(HirNode):
    """Generic type parameter."""
    name: str
    constraint: HirType | None = None
    default: HirType | None = None

    def __repr__(self):
        return f"Generic({self.name})"


@dataclass
class HirFunction(HirNode):
    """Function definition."""
    name: str
    generic_params: list[HirGenericParam] = field(default_factory=list)
    params: list[HirParam] = field(default_factory=list)
    return_type: HirType | None = None
    body: list[HirStatement] = field(default_factory=list)
    is_template: bool = False
    captured_vars: list[HirVarDecl] = field(default_factory=list)
    captured_by_ref: list[HirVarDecl] = field(default_factory=list)
    decorators: list[str] = field(default_factory=list)  # @decorator names
    decorator_calls: list[Any] = field(default_factory=list)
    scope: Any = None  # HirScope
    is_ellipsis_body: bool = False
    is_interface_abi: bool = False

    def __post_init__(self):
        self.source_name = self.name

    def __repr__(self):
        return f"Function({self.name})"


@dataclass
class HirDecorator(HirNode):
    """Parsed decorator call metadata."""
    name: str
    args: list[HirExpression] = field(default_factory=list)
    kwargs: dict[str, HirExpression] = field(default_factory=dict)
    called: bool = False

    def has_arguments(self) -> bool:
        return bool(self.args or self.kwargs)


@dataclass
class HirClass(HirNode):
    """Class definition."""
    name: str
    generic_params: list[HirGenericParam] = field(default_factory=list)
    base_type: HirType | None = None
    base_types: list[HirType] = field(default_factory=list)
    protocol_impls: list[HirType] = field(default_factory=list)
    members: list[HirNode] = field(default_factory=list)  # methods & field decls
    decorators: list[str] = field(default_factory=list)
    decorator_calls: list[HirDecorator] = field(default_factory=list)
    scope: Any = None

    def __repr__(self):
        return f"Class({self.name})"


@dataclass
class HirAssociatedTypeDecl(HirNode):
    """Associated type requirement or class binding."""
    name: str
    type_annotation: HirType | None = None

    def __repr__(self):
        return f"AssociatedType({self.name})"


@dataclass
class HirTypeAlias(HirStatement):
    """Compile-time type alias."""
    name: str
    target_type: HirType

    def __repr__(self):
        return f"TypeAlias({self.name})"


@dataclass
class HirProtocolMethod(HirNode):
    """One method signature required by a structural protocol."""
    name: str
    generic_params: list[HirGenericParam] = field(default_factory=list)
    params: list[HirParam] = field(default_factory=list)
    return_type: HirType | None = None
    body: list[HirStatement] = field(default_factory=list)


@dataclass
class HirProtocol(HirNode):
    """Compile-time structural protocol declaration."""
    name: str
    generic_params: list[HirGenericParam] = field(default_factory=list)
    base_types: list[HirType] = field(default_factory=list)
    associated_types: list[HirAssociatedTypeDecl] = field(default_factory=list)
    methods: list[HirProtocolMethod] = field(default_factory=list)

    def __repr__(self):
        return f"Protocol({self.name})"


# ============================================================
# Module & Scope
# ============================================================

@dataclass
class HirScope:
    """Symbol table for a scope."""
    parent: Any | None  # HirScope | None
    symbols: dict[str, HirNode] = field(default_factory=dict)
    overloads: dict[str, Any] = field(default_factory=dict)
    imports: dict[str, Any] = field(default_factory=dict)

    def lookup(self, name: str) -> HirNode | None:
        if name in self.symbols:
            return self.symbols[name]
        if self.parent:
            return self.parent.lookup(name)
        return None

    def lookup_local(self, name: str) -> HirNode | None:
        return self.symbols.get(name)

    def define(self, name: str, node: HirNode):
        self.symbols[name] = node

    def add_definition(self, func: HirFunction):
        from cyc.hir.overloader import add_definition_to_scope

        return add_definition_to_scope(self, func)

    def get_or_create_local_overloads(self, name: str):
        from cyc.hir.overloader import Overloads

        overloads = self.overloads.get(name)
        if overloads is None:
            overloads = Overloads(name, owner_scope=self)
            self.overloads[name] = overloads
        return overloads

    def get_or_materialize_for_definition(self, name: str):
        overloads = self.overloads.get(name)
        if overloads is not None:
            return overloads
        overloads = self.materialize_import(name)
        if overloads is not None:
            return overloads
        return self.get_or_create_local_overloads(name)

    def materialize_import(self, name: str):
        binding = self.imports.get(name)
        if binding is None:
            return None
        overloads = binding.materialize(self)
        self.overloads[name] = overloads
        return overloads

    def lookup_overloads(self, name: str):
        from cyc.hir.overloader import lookup_overloads

        return lookup_overloads(self, name)


@dataclass
class HirImport(HirNode):
    """Import statement."""
    module: str
    names: list[tuple[str, str | None]] = field(default_factory=list)  # (name, alias)
    is_wildcard: bool = False
    is_namespace_import: bool = False
    decorators: list[str] = field(default_factory=list)
    decorator_calls: list[HirDecorator] = field(default_factory=list)

    def __repr__(self):
        return f"Import({self.module})"


@dataclass
class HirResolvedImport:
    """One resolved import binding in a module's source order."""
    local_name: str
    imported_module: Any
    source_name: str
    mode: str = "replace"


@dataclass
class HirModule(HirNode):
    """Top-level module (compilation unit)."""
    name: str
    imports: list[HirImport] = field(default_factory=list)
    declarations: list[HirNode] = field(default_factory=list)  # HirFunction, HirClass, HirProtocol, HirVarDecl
    body: list[HirNode] = field(default_factory=list)  # Source-order top-level imports and declarations
    scope: HirScope | None = None

    def __repr__(self):
        return f"Module({self.name})"
