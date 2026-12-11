> **Language**: **English** · [简体中文](hir.zh-CN.md)

# High-Level IR (HIR) Specification

## 1. Design Goals

HIR is the intermediate representation between the CST and MIR. Its core properties are:

- **Python class hierarchy**: each syntactic construct corresponds to a `HirNode` subclass.
- **In-place evolution**: nodes transition incrementally from an unresolved state to a resolved state.
- **Tree structure**: parent-child relationships and scope chains are traversable via node references.
- **Serializable**: supports pickle/JSON serialization for caching.

---

## 2. Node Hierarchy

```
HirNode (abstract base class)
  ├── HirModule              # Module
  ├── HirStatement           # Statement base class
  │     ├── HirVarDecl       # Variable declaration/definition
  │     ├── HirAssign        # Assignment statement
  │     ├── HirReturn        # return
  │     ├── HirExprStmt      # Expression statement
  │     ├── HirIf            # if/elif/else
  │     ├── HirWhile         # while
  │     ├── HirFor           # for
  │     ├── HirTry           # try/except
  │     ├── HirRaise         # raise
  │     ├── HirImport        # import
  │     ├── HirPass          # pass
  │     ├── HirBreak         # break
  │     └── HirContinue      # continue
  ├── HirExpression          # Expression base class
  │     ├── HirLiteral       # Literal
  │     ├── HirNameRef       # Name reference
  │     ├── HirBinOp         # Binary operation
  │     ├── HirUnaryOp       # Unary operation
  │     ├── HirCall          # Function call
  │     ├── HirSubscript     # a[index]
  │     ├── HirSlice         # a:b:c
  │     ├── HirAttr          # a.b attribute access
  │     ├── HirTernary       # x if cond else y
  │     ├── HirLambda        # lambda
  │     ├── HirListLiteral   # [ ... ]
  │     ├── HirTupleLiteral  # ( ... )
  │     ├── HirDictLiteral   # { k:v, ... }
  │     ├── HirSetLiteral    # { v, ... }
  │     ├── HirRefExpr       # ref(x)
  │     ├── HirCrefExpr      # cref(x)
  │     ├── HirNewExpr       # new Type()
  │     └── HirMoveExpr      # (reserved)
  ├── HirFunction            # Function definition
  ├── HirClass               # Class definition
  ├── HirType                # Type expression (base class)
  │     ├── HirPrimitiveType # int64, float64, ...
  │     ├── HirRefType       # ref[T]
  │     ├── HirCrefType      # cref[T]
  │     ├── HirVariantType   # variant[A, B]
  │     ├── HirUnionType     # A | B (constraint context)
  │     ├── HirListType      # list[T]
  │     ├── HirDictType      # dict[K, V]
  │     ├── HirSetType       # set[T]
  │     ├── HirTupleType     # tuple[T1, T2]
  │     ├── HirArrayType     # array[T, N]
  │     ├── HirConstType     # const[T]
  │     ├── HirFuncType      # function type
  │     ├── HirGenericParam  # T (generic parameter)
  │     └── HirUnresolvedType# Unresolved type (by name)
  └── HirScope               # Scope (non-AST node, used during semantic analysis)
```

---

## 3. Core Node Definitions

### 3.1 HirModule

```python
@dataclass
class HirModule(HirNode):
    name: str                              # Module name
    source_file: str                       # Source file path
    imports: list[HirImport]               # import statements
    declarations: list[HirNode]            # Top-level declarations (functions/classes/vars/consts)
    scope: HirScope | None = None          # Module scope (populated after resolution)
```

### 3.2 HirFunction

```python
@dataclass
class HirFunction(HirNode):
    name: str
    generic_params: list[HirGenericParam]  # [T, U: Comparable, ...]
    params: list[HirVarDecl]
    return_type: HirType | None            # None = omitted -> returns NoneType
    body: list[HirStatement]
    scope: HirScope | None = None
    # Populated during semantic analysis
    is_template: bool = True               # Whether still a template (not yet monomorphized)
    captured_vars: list[HirVarDecl] = field(default_factory=list)  # Closure captures
```

### 3.3 HirVarDecl

```python
@dataclass
class HirVarDecl(HirNode):
    name: str
    type_annotation: HirType | None        # Type annotation / constraint
    initializer: HirExpression | None      # Initializer expression
    is_const: bool = False                 # const[T]
    is_nonlocal: bool = False
    is_global: bool = False
    # Populated after resolution
    resolved_type: HirType | None = None   # Inferred concrete type
    scope_level: int = 0                   # Scope nesting level
```

### 3.4 HirLiteral

```python
@dataclass
class HirLiteral(HirExpression):
    value: int | float | str | bool | None
    kind: LiteralKind                      # INT, FLOAT, STR, BOOL, NONE
    suffix: str | None = None              # Unused (literal suffix syntax removed)
    resolved_type: HirType | None = None   # Inferred result
```

### 3.5 HirCall

```python
@dataclass
class HirCall(HirExpression):
    callee: HirExpression                  # Function name reference or expression
    args: list[HirExpression]
    # Populated after resolution
    resolved_func: HirFunction | None = None
    concrete_types: list[HirType] | None = None  # Monomorphization type arguments
    instantiated_func: HirFunction | None = None # Monomorphized function
```

---

## 4. Type System Representation

### 4.1 Two-State Resolution

```
In-place Unresolved -> Resolved transition:

HirUnresolvedType("int64")
    │
    │  Name Resolution
    ▼
HirPrimitiveType(kind=INT64)

HirUnresolvedType("MyClass")
    │
    │  Name Resolution (locate class definition)
    ▼
Reference pointing to the HirClass node
```

### 4.2 Type Nodes

```python
@dataclass
class HirPrimitiveType(HirType):
    kind: PrimitiveKind   # INT8, INT16, ..., BOOL, STR, NONETYPE

@dataclass
class HirRefType(HirType):
    inner: HirType        # ref[inner]

@dataclass
class HirVariantType(HirType):
    members: list[HirType]  # variant[A, B, C]
    vtable: dict | None = None  # Virtual method table (populated after resolution)

@dataclass
class HirUnionType(HirType):  # A | B in constraint contexts
    members: list[HirType]

@dataclass
class HirArrayType(HirType):
    element: HirType
    size: HirExpression | None   # None = ... (sentinel)
    const_size: int | None = None  # Resolved constant size

@dataclass
class HirGenericParam(HirType):
    name: str
    constraint: HirType | None = None  # T: Comparable
```

---

## 5. Scope Representation

### 5.1 HirScope

```python
@dataclass
class HirScope:
    parent: HirScope | None              # Enclosing scope
    kind: ScopeKind                      # MODULE, FUNCTION, CLASS, BLOCK
    symbols: dict[str, HirNode]          # Name -> definition node
    owner: HirNode | None                # Owning function, class, or module
```

### 5.2 Scope Hierarchy

```
ModuleScope
  ├── FunctionScope (per function)
  │     ├── BlockScope (if/while/for body)
  │     └── BlockScope
  ├── ClassScope (per class)
  │     └── FunctionScope (method)
  └── ...
```

---

## 6. Semantic Analysis Pass Outputs

Once semantic analysis completes, HIR nodes must satisfy the following invariants:

| Node | Required Populated Fields |
|------|---------------------------|
| `HirVarDecl` | `resolved_type`, `scope_level` |
| `HirLiteral` | `resolved_type` |
| `HirCall` | `resolved_func`, `concrete_types`, `instantiated_func` |
| `HirNameRef` | `resolved_def` (pointing to the definition node) |
| `HirUnresolvedType` | Replaced with the corresponding `HirType` subclass |
| `HirFunction` | `captured_vars` (if closing over outer variables) |
| `HirVariantType` | `vtable` (virtual method table) |

---

## 7. Example: HIR Transformation

Source file:
```python
x = 42
y: float64 = x + 1.5
```

**Initial HIR (unresolved)**:
```
HirModule
  ├── HirVarDecl(name="x", type=null, init=HirLiteral(42))
  │     resolved_type: null
  └── HirVarDecl(name="y", type=HirUnresolvedType("float64"),
                  init=HirBinOp(op='+',
                    left=HirNameRef("x"),      # unresolved
                    right=HirLiteral(1.5)))
        resolved_type: null
```

**Resolved HIR**:
```
HirModule
  ├── HirVarDecl(name="x", type=null, init=HirLiteral(42))
  │     resolved_type: HirPrimitiveType(INT64)
  └── HirVarDecl(name="y", type=HirPrimitiveType(FLOAT64),
                  init=HirBinOp(op='+',
                    left=HirNameRef("x") -> resolved_def=x above,
                    right=HirLiteral(1.5, type=FLOAT64)))
        resolved_type: HirPrimitiveType(FLOAT64)  # int64 + float64 -> error!
```
