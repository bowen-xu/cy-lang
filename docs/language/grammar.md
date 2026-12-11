> **Language**: **English** · [简体中文](grammar.zh-CN.md)

# Cy Language Grammar and Design

## Design Philosophy

- **Syntax**: Python-like (indentation-sensitive, concise, readable)
- **Semantics**: C++-like (RAII, deterministic destruction, value semantics)
- **Generics**: All regular functions are template functions by default; type annotations act as constraints rather than rigid declarations; `@interface` marks an explicit closed ABI boundary
- **References / Pointers**: Explicit `ref[T]` / `cref[T]` / `uref` / `vref[T]` for references, and `variant[A, B]` for closed type sets

### Anti-Regression Rules

The following are language-level design decisions, not temporary implementation workarounds. Future changes to the parser, HIR, MIR, or tests must not regress to older semantics:

- `class C(A, B, ...)` supports multiple nominal base classes; a `class` simultaneously defines a nominal type and an interface surface. A class containing only interface slots must not be special-cased as a "layout-occupying fake base class." Implementations may emit clear diagnostics for diamonds, duplicate ancestors, or layouts lacking disambiguation syntax, but must not regress to "at most one nominal base class, with all others restricted to protocols."
- Closures with reference captures may escape—including being returned, assigned to outer variables, passed as arguments, or stored in containers such as `list`, `tuple`, or `dict` values and invoked indirectly later. `nonlocal` and explicit reference captures do not extend the target's lifetime; lifetime safety is the user's responsibility, and the compiler does not impose Rust-style borrow-escape prohibitions.
- Ordinary branch assignments do not automatically merge into a `variant`. When a single storage location must hold multiple types, its storage type must be explicitly declared at or before the first write or branch split—for example, `value: A | B`, `value: variant[A, B]`, `value: tuple[A, int64] | tuple[B, int64]`, or `value: variant[tuple[A, int64], tuple[B, int64]]`. In function formal parameters and generic constraints, `A | B` remains a static union constraint, not tagged storage.

---

## 1. Type System

### 1.1 Built-in Primitive Types

```Python
int8    int16    int32    int64
uint8   uint16   uint32   uint64
float32 float64
bool
str                  # UTF-8 encoded, immutable
NoneType             # Singleton unit/null type with unique instance None
```

### 1.2 Built-in Collection Types

```Python
list[T]              # Dynamic list (similar to std::vector / Python list)
dict[K, V]           # Dictionary / hash table
set[T]               # Set (unique elements)
tuple[T1, T2, ...]   # Tuple (heterogeneous, fixed-length)
Class[T1, T2, ...]   # Explicit generic class instance type; valid in variables, fields, returns, and container elements
ilist[T]             # Initializer list (internal type of [...] literals; final type determined by context)
slice                # Slice created via a:b or a:b:c syntax, holding start/stop/step
```

### 1.3 Reference Types

```Python
ref[T]                    # Mutable reference: nullable (None), rebindable, supports pointer arithmetic
                          #   Dereference with () operator: x() accesses the referenced value
                          #   x + 1 performs pointer arithmetic (advances to next element)
                          #   Non-owning: leaving scope does not trigger destruction
                          #   None represents a null reference

cref[T]                   # Const (read-only) reference: target fixed at initialization, non-rebindable
                          #   Auto-dereferences (like C++ const T&); no pointer arithmetic
                          #   Non-owning: leaving scope does not trigger destruction
                          #   Cannot be None

uref                      # Untyped reference: nullable, rebindable, no static type, no vtable
                          #   Cannot be directly dereferenced, field-accessed, or called
                          #   Primarily for FFI, allocators, runtime internals, and type-erased handles

vref[T]                   # Virtual reference: nullable, rebindable; object ptr + vtable for T
                          #   Non-owning: leaving scope does not trigger destruction
                          #   Can only invoke methods declared in T's instance @interface surface via vtable
                          #   T may be a regular class, soft-interface class, or hard-interface class marked with Protocol
                          #   Objects themselves carry no vptr; the vtable is attached only when constructing vref[T]
```

### 1.4 Other Composite Types

```Python
variant[A, B, ...]        # Closed type set: tagged union holding one of A, B, ...
                          #   Dispatches over a compile-time-known candidate set (static closed dispatch)
                          #   When runtime dynamic behavior is needed, dispatches via variant[...] tag lookup
                          #   Any vtable attaches to the anonymous variant[...] type rather than concrete objects
                          #
                          # Special forms:
                          #   variant[T, None]    = optional[T]
                          #   variant[A, B, None] = optional[A, B]
                          #   optional[T] is syntactic sugar for variant[T, None]

array[T, N: const[uint64] = ...]
                          # Fixed-size array where N is a compile-time constant
                          #   Default ... (sentinel) means N is inferred at instantiation
                          #   In type declarations, ... must be written explicitly: array[int64, ...]
const[T]                  # Compile-time constant: initializer must evaluate purely at compile time
```

### 1.5 Types as Constraints (Duck Typing + Structural Compatibility)

- **No type annotation** -> Pure duck typing, checked at compile-time instantiation.
- **Type annotation in regular functions/methods** -> A **constraint**; arguments must be structurally compatible with the annotated type.
- **Type annotation in `@interface` methods** -> A closed ABI type, not a constraint; parameter and return types are fixed to their exact storage/view ABI.

```python
# Pure duck typing: a and b only need to support +
def add(a, b):
    return a + b

# Constrained version: a and b must satisfy int64
def add_i64(a: int64, b: int64) -> int64:
    return a + b
```

Return annotations on regular functions also keep constraint semantics: the actual returned expression determines the return ABI of that instantiated function, while the annotation checks whether the returned value satisfies the constraint. Whenever a stable closed ABI is needed (for vtables or static interface surfaces), `@interface` must be used explicitly.

### 1.6 `|` Syntax: Constraint Context vs. Storage Type Context

`A | B` has different semantics depending on syntactic context:

**Storage type context (variable, field, or return-type declarations)**: `A | B` is equivalent to `variant[A, B]`.

```python
x: int64 | float64 = 42          # x is variant[int64, float64]
x: int64 | float64 | str          # variant[int64, float64, str]

# After explicit declaration, subsequent assignments share the same tagged storage
value: A | B
if cond:
    value = A()
else:
    value = B()

# Declaration may also appear at the first write in a complete control-flow split
if cond:
    value2: A | B = A()
else:
    value2 = B()

# Nested variants must also be explicitly declared; they are not inferred from branches
pair: tuple[A, int64] | tuple[B, int64]
if cond:
    pair = (A(), 1)
else:
    pair = (B(), 2)

pair2: variant[tuple[A, int64], tuple[B, int64]]
if cond:
    pair2 = (A(), 1)
else:
    pair2 = (B(), 2)
```

The current implementation supports `variant[A, B](value)` construction, static type checking, and primitive/value/class-value runtime lowering: `value` must be assignable to at least one member, and the constructor expression records the selected member index and lowers to `{ i64 tag, [max_member_size x i8] data }`. `None` members are also supported: `variant[T, None](None)` / `optional[T] = None` writes only the tag without writing data. Class-value members are copied by value into the variant data buffer; if a member type defines `__del__`, local variants invoke the active member's destructor based on the runtime tag upon scope exit, `return`, or exception cleanup. When the storage type of a variable declaration, reassignment, or return is `variant[...]`, `optional[...]`, or `A | B`, HIR/type inference automatically boxes ordinary member values into `HirVariantConsExpr`. `A | B` in function parameter positions does not denote a storage variant; if a parameter needs a runtime tag, it must be written explicitly as `variant[A, B]` or `optional[...]`. Nested variants/unions are normalized during type resolution: `variant[...]`, storage-context `A | B`, and `optional[...]` are recursively flattened and deduplicated in left-to-right first-occurrence order—for example, `variant[int64, variant[float64, bool], int64]` normalizes to `variant[int64, float64, bool]`, and `optional[optional[int64]]` normalizes to `variant[int64, None]`. This order also defines the runtime tag indices, so duplicate members never introduce extra tags. `type(variant_value)` returns the stable type ID of the active member based on the runtime tag, and `isinstance(variant_value, T)` performs a runtime check against the tag.

Here, "storage type context" specifically refers to type positions that actually store values: local variables, module/global storage, class fields, container elements, function return types, and reassignment targets of already-declared variables. Whenever a type position requires runtime storage, `A | B` denotes a tagged `variant[A, B]`, not a parameter-style static constraint. Branch assignments like `value = A()` / `value = B()` never merge automatically into a variant; `value: A | B`, `value: variant[A, B]`, or the corresponding nested variant type must be explicitly declared at the first write or before the branch split. "First use" means the first site where the name, field, or container element assumes multi-candidate storage semantics: the declaration may precede control flow or be combined with the first assignment inside complete control flow, but you cannot let the compiler infer a plain single type first and expect a later branch to upgrade it to a variant.

This is a language-level rule rather than a temporary implementation limitation: the compiler must not reintroduce automatic variant merging for ordinary branch assignments. Whenever tagged storage is desired, the program must establish an explicit storage type surface first, after which subsequent assignments, returns, and container element writes box into that surface. Nested forms follow the same rule—`tuple[A, int64] | tuple[B, int64]`, `list[A | B]`, and `dict[str, A | B]` are all governed by their declared storage type; nested members may be flattened and normalized, but the trigger must still be an explicit storage type declaration. Implementations must not synthesize new owned variant storage from tuple returns, container literals, or name-ref branch sources; those paths only consume an already-declared storage type and perform boxing.

Variant method dispatch currently supports phase-1 closed static dispatch: if all class members of `variant[A, B, ...]`, `variant[ref[A], ref[B], ...]`, `variant[cref[A], cref[B], ...]`, or `variant[vref[A], vref[B], ...]` statically resolve a method of the same name with compatible return types, then `value.method(args...)` unpacks the active member by runtime tag and invokes the corresponding method. If any member lacks the method or has an incompatible return type, compilation fails. When `variant[A, B]` holds class values directly, the method receiver points to the active member inside the variant's data buffer, so mutating methods update the in-place object rather than a temporary copy.

**Constraint context (function formal parameters / generic constraints)**: `A | B | C` acts as a **union of permitted types**, accepting any argument matching one of the alternatives:

```python
# Constraint: value may be int64 or float64; it is NOT a tagged variant
def f(value: int64 | float64):
    pass

f(42)                            # OK: int64
f(3.14)                          # OK: float64
f(variant[int64, float64](42))   # Error: tagged values are not implicitly unwrapped
```

For an `A | B | C` constraint, call resolution and generic bounds match the argument type against `A`, `B`, or `C` individually. This differs from variable declarations, which require actual storage and therefore use the tagged `variant[A, B, C]` representation.

If `None` is included, such as `A | None`, the parameter semantics remain "accepts `A` or `None` as an argument." To retain a runtime tag and inspect which alternative was passed inside the function body, write the parameter as `optional[A]` or `variant[A, None]`.

In regular functions, regular methods, and module-namespace calls, `A | B` parameters are statically specialized (monomorphized) per argument type: the function body sees the concrete argument type, carries no runtime tag, and does not use the `variant[A, B]` ABI. Runtime-tagged parameters must be written as `variant[A, B]` or `optional[...]`. Function-value types `callable[[A | B], R]` are a boundary exception: callable storage still records the "parameter may be `A` or `B`" constraint, but the runtime function-value ABI lowers that parameter to a tagged `variant[A, B]`. Indirect calls `f(arg)` box `arg` into a variant at the call site, and the callable thunk unpacks the active member by runtime tag and dispatches to the corresponding statically specialized instance (multiple union parameters dispatch over the Cartesian product of their tags). Direct calls thus retain monomorphized ABI, while only the function-value boundary pays for tagged dispatch.

Thus the meaning of `A | B` is determined strictly by syntactic position: in function formal parameters or generic constraints it is a static union constraint; in variables, fields, return types, container elements, type aliases, and other storage positions it is `variant[A, B]`. Implementations and documentation must not conflate the two—in particular, `def f(x: A | B)` must not be treated as a tagged-variant parameter ABI, nor may `x: A | B` be treated as a bare static constraint.

### 1.7 `None` — Singleton Null Value

- `None` is the unique global instance of `NoneType`, representing the absence of a value.
- Assignable to any `ref[T]`, `uref`, or `vref[T]` to represent a null reference.
- Not assignable to `cref[T]`.
- Allowed inside `variant`: `variant[T, None]` is `optional[T]`.
- In constraint contexts, `None` may be passed directly as an argument.

```python
# None as a null reference
p: ref[int64] = None         # null reference
if p != None:
    print(p())

u: uref = None               # null untyped reference
v: vref[Animal] = None       # null virtual reference

# None inside a variant
opt: optional[int64] = None  # equivalent to variant[int64, None](None)
opt = 42                     # now holds 42

# Use optional / variant when a parameter needs a runtime tag
def maybe(x: optional[int64]):
    if x == None:
        print("nothing")
    else:
        print("got:", x)

maybe(42)                    # "got: 42"
maybe(None)                  # "nothing"
```

### 1.8 Reflection: `type`, `isinstance`, and `hasattr`

`type(expr)` retrieves the static type of an expression at compile time, or returns the concrete active type at runtime when the type is dynamic (such as a `variant` or `vref`).

`isinstance(expr, T)` tests whether `expr`'s type is compatible with `T`:
- **Statically decidable** -> folded at compile time with zero runtime overhead.
- **Dynamically determined** (such as `variant[A, B]`) -> checked at runtime via the variant tag.

```python
def describe(x: variant[int64, float64, str]):
    if isinstance(x, int64):
        print("int:", x)
    elif isinstance(x, float64):
        print("float:", x)
    else:
        print("str:", x)

# isinstance on a variant uses a runtime tag check
v: variant[int64, float64] = 42
t = type(v)                  # returns int64 or float64 at runtime
```

The current implementation supports `type(expr)` and `isinstance(expr, T)` on static types: `type(expr)` lowers to a stable compile-time type ID, and `isinstance` statically resolves primitive types, exact class matches, and class inheritance chains (for example, `isinstance(Child(), Base)` is `True`). `type(ClassName)` returns the stable type ID of that class's runtime type object.

`Protocol` is a built-in marker class; the type object of `class Interface(Protocol): ...` is still the runtime type object of a class/interface surface rather than a separate `protocol` declaration kind. A `type[Interface]` variable stores the runtime type ID of the actual class—for example, `t: type[Speaker] = Dog` retains `Dog`'s type ID and checks the assignment against `Speaker`'s interface / hard `Protocol` requirements. `type[Interface[Assoc = T]]` filters actual classes by associated-type bindings and preserves the exact binding when assigned, passed, or returned. If a soft interface or hard `Protocol` declares a `@staticmethod @interface + ...` requirement, phase-1 `t.static_member(...)` dispatches by runtime type ID across actual classes visible in the current executable or reachable through imported dependency modules (covering direct imports, transitive imports, and namespace imports) that satisfy the interface target; arguments and return values are still checked against the requirement's closed ABI. Phase-1 dynamic construction via `t()` dispatches by runtime type ID to concrete actual class constructors visible in the current executable or reachable through imported dependency modules that satisfy the target and bindings, returning the concrete cases representable by the call site's result `variant[...]`; neither hard `Protocol` classes nor soft interface-only classes are constructible cases. Constructor actuals validated from cross-object sidecars that cannot be represented in that result `variant[...]` are not implicitly added to the return type.

For `ref[T]` and `cref[T]`, `type(expr)` and `isinstance(expr, U)` inspect the annotated `T` as the reflection surface. `vref[T]` reads the actual object's type ID stored in its vtable: thus for `vref[Base](Child())`, `type(...)` is `Child`, and both `isinstance(..., Base)` and `isinstance(..., Child)` evaluate to `True`. `isinstance(value, Interface)` evaluates compatibility via class inheritance and interface surfaces, accepting static class values, `vref[Interface]`, and variant members. Associated-type-constrained targets such as `Interface[Assoc = T]` use a keyed runtime satisfier cache so they match only actual classes satisfying that associated binding. When the subject is a `variant[...]` and only a subset of its members satisfy a constrained soft interface or hard `class ...(Protocol)` target, re-reading the same stable subject inside the `then` branch of `if isinstance(...)` or inside a `match value: case Interface[...]:` body narrows it to a smaller `variant[...]` of the matching members; `case Interface[...] as item` binds `item` with that narrowed type and boxes the active member into the subset variant. `if`/`elif`/`else` chains also perform negative narrowing: `else` and subsequent `elif` branches exclude previously failed interface member sets and may be further refined by additional `isinstance` checks. If a stable subject is overwritten along a path, prior narrowing is invalidated and subsequent reads revert to the lvalue's true storage type (currently covering names, class fields, and addressable subscripts such as `list[i]`, `dict[k]`, and `array[i]`). When only a single member matches or remains, it narrows all the way to that concrete member so its methods can be called directly. For primitive/value/class-value variants, `type` and `isinstance` inspect the runtime tag; for reference-typed class members such as `variant[ref[A], ref[B]]`, `variant[cref[A], ...]`, and `variant[vref[A], ...]`, tag checks use the annotated pointee type: `variant[ref[Child], ref[Other]]` matches `isinstance(value, Base)`, whereas storing `ref(Child())` into `variant[ref[Base], ref[Other]]` cannot recover `Child` because a plain `ref[Base]` carries no runtime type descriptor.

`hasattr(expr, "name")` is resolved statically whenever `expr`'s type is statically known. For classes, it checks fields and methods along the class and its base chain; for `ref[T]`, `cref[T]`, and `vref[T]`, it checks the visible member surface of the annotated `T`. Consequently, `hasattr(x, "child_only")` on `vref[Base](Child())` is `False` because the static surface of `vref[Base]` is `Base`, and `vref[Interface]` checks `Interface`'s interface surface without exposing concrete class fields. For constrained class interfaces such as `vref[Interface[Assoc = T]]`, `hasattr` consults the keyed surface and exposes only bound interface slots. `__str__` is always considered present on primitives, alongside primitive methods registered in grounding (for example, `str`'s `byte_at`, `byte_slice`, `codepoint_at`, `codepoint_len`, and `grapheme_len`). For supported primitive/value variants, `hasattr(variant_value, "name")` reads the runtime tag and evaluates the query against the active member; it is strictly a reflection query.

### 1.9 Reference Conversions and Lifetimes

Safe conversions:

```python
d = Dog()

r: ref[Dog] = ref(d)                 # lvalue T -> ref[T], explicit
c: cref[Dog] = d                     # lvalue T -> cref[T], binds automatically
u: uref = r                          # ref[T] -> uref, safe type erasure
v: vref[Animal] = vref[Animal](d)    # T/ref[T] -> vref[Animal], explicit dynamic reference
```

`vref[T]` constructs its dynamic dispatch table strictly from the instance `@interface` surface of the annotated type `T`. Even when given a `Dog`, the callable methods of `vref[Animal](d)` are determined by `Animal` alone and never expand into `Dog` or a variant of subclasses. `T`'s surface consists of instance `@interface` methods declared on `T` and its bases, including every callable signature produced by `@overload`; it excludes ordinary methods, bare ellipsis methods, `__init__` / `__del__`, and `@staticmethod @interface`. When `T` has overloaded methods of the same name, call sites first resolve statically against `T`'s overload set; the selected interface signature maps to an independent vtable slot, and the concrete object type supplies the latest matching override for that slot. Slot identity uses a structured closed ABI key comparing source name, receiver kind, closed parameter type keys, and closed return type key; generic class targets and associated-type-constrained targets enter the type key recursively, with associated bindings sorted by name so writing order does not affect ABI identity. Default arguments on `@interface` parameters must be assignable to the corresponding closed parameter types; if a parameter type references an associated type or class/interface generic, the keyed closed surface is formed first via target/default bindings and defaults are checked against the substituted parameter types. Defaults do not participate in slot identity or alter vtable ABI—they only supply missing arguments at call sites. Extra parameters on an actual regular method beyond the slot's parameters may also satisfy the slot if every extra parameter has a closed annotation and a default value.

If any `@interface` slot on `T` references a class associated type, the `vref[T]` target must be closed: every associated type must either have a default or be explicitly bound in the target. For example, given `class Readable: type Item; @interface def get(self) -> Self.Item: ...` (or `class Readable(Protocol): ...`), `vref[Readable]` cannot be constructed directly; you must write `vref[Readable[Item = int64]]` or close the requirement in a sub-interface or implementing class via `type Item = int64`. When multiple parent interfaces conflict on default values for the same associated type, a child interface may resolve the conflict with a local `type Item = ConcreteType`; without a local concrete binding, compilation fails. The compiler builds keyed surfaces and vtables from the bound closed signature (for example, `__cy_vtable_Box_as_Readable__Item_int64`). If `Readable` or a generic interface `Reader[T]` comes from an import, dependency collection pulls the imported owning interface surface into codegen so keyed targets like `Readable__Item_int64` or `Reader__int64` still resolve back to the original surface. Plain type annotations like `x: Readable` or `x: Readable[Item = int64]` retain constraint semantics: concrete classes satisfying the interface surface and associated bindings are passed via monomorphization of the actual class storage rather than being implicitly boxed into `vref[Readable]`. Only storage/ABI positions like `vref[Readable[...]]` require a closed target. Unbound `type Item` declarations are permitted only in hard `Protocol` classes or interface-only classes; ordinary concrete classes must write `type Item = ConcreteType`.

Generic class/interface targets must also be closed. `vref[Consumer[int64]]` instantiates the concrete interface surface of `Consumer[int64]`; if the generic parameters have defaults, `vref[Consumer]` closes the target with those defaults; otherwise `vref[Consumer]` is a compile-time error. Similarly, bare generic class annotations inside an `@interface` slot signature (such as `x: Box` instead of `x: Box[int64]`) are not closed ABI and are rejected at compile time—including when nested inside `list[Box]`, `vref[Box]`, `type[Box]`, or `callable[[Box], R]`. This check applies recursively to generic references inside slot signatures (for instance, `T` in `@interface def consume(self, xs: list[T])` must be bound by the target type or defaults). Even when `Box` can be closed via default type arguments, by-value class callables such as `callable[[Box], R]` do not yet have a stable closed interface callable ABI and are rejected during `@interface` signature validation; `ref[Box]` and `cref[Box]` class views nested inside interface callables are likewise excluded from wrapper ABI for now. Express such callable parameters using `callable[[vref[Box]], R]` or a closed `variant[...]`.

For each `(Actual, TargetSurface)` pair, the compiler generates or reuses a vtable named in the style `__cy_vtable_{Actual}_as_{Target}`. Each slot is filled as follows: if `Actual` or one of its bases provides a compatible concrete method, the slot points to a wrapper that adjusts/casts the erased object pointer to the implementing owner's receiver and calls the real method; if only an ellipsis declaration or no concrete implementation is found, the slot points to an ABI-complete unimplemented trap stub. Slots never use null pointers to represent missing implementations, avoiding extra branches on the dynamic call path. If `Target` is a hard interface (`class X(Protocol)`) and `Actual` is missing any hard requirement, compilation fails at any site requiring a concrete runtime type—instantiation, `new`, placement `new`, or `vref[Target](actual)`—without generating a usable vtable. A hard associated-type declaration is itself a requirement: even if no current instance slot directly references `Item`, a concrete actual must still bind it via a default, an inherited binding, or its own `type Item = ...`.

In the current implementation, dereferencing or calling through a null `ref[T]` or `vref[T]` inserts a runtime null check in LLVM codegen that calls the support trap on failure. `ref[T]` supports integer pointer arithmetic and subscripting: `r + i` returns an offset `ref[T]`, and `r[i]` is equivalent to `(r + i)()`, usable as a readable/writable lvalue; indices must be `int64` and share the same null check. `ref(...)` and `cref(...)` currently support addressable lvalues including local variables, object fields, fixed-array elements, tuple elements, list elements, and dict values (such as `ref(arr[i])`, `ref(t[0])`, `ref(t[i])` on homogeneous tuples, `ref(list[i])`, and `ref(dict[key])`). Dynamic indexing into a heterogeneous tuple yields a `variant[...]` value rather than a single element address, and `set` does not support indexing, so neither can form an addressable lvalue via subscript. `cref[T]` parameters automatically bind addressable lvalues—for example, `read(x)` matches `def read(x: cref[int64])`; non-lvalue expressions and `None` cannot bind to `cref[T]`. In ordinary read expressions, `cref[T]` auto-dereferences to a read-only `T`: `x: cref[int64]` can be used directly in `x + 1`; `c: cref[Box]` can read `c.field`; `a: cref[array[int64, N]]` can read `a[i]`; and `len(cref_container)`, `for item in cref_container`, `enumerate(cref_container)`, `value in cref_container`, and `cref_container.contains(...)` work on supported list, array, homogeneous tuple, dict, and set targets. Explicit `x()` remains valid for emphasis. Read-only views propagate through `cref`: assigning to `x()`, `c.field`, `a[i]`, `x().field`, or `x()[i]` is rejected. Method calls through `cref[T]` resolve only within the `@const` subset of the method's overload set (still following reverse-order "latest wins"); calling non-`@const` methods or mutating built-in container methods (such as `add`, `append`, `remove`) fails at compile time. Inside a `@const` method body, `self` is treated as read-only: writing `self.field`, assigning through a subscript on `self`, or calling a non-`@const` bound receiver method on `self` is rejected; `self.method(...)` resolves only against `@const` overloads and `@staticmethod` candidates. `@const` is currently a compile-time read-only constraint and does not alter method ABI.

Explicit unsafe conversions:

```python
r1: ref[Dog] = ref[Dog].unsafe_cast(u)    # uref -> ref[Dog]
r2: ref[Dog] = ref[Dog].unsafe_cast(v)    # vref[Animal] -> ref[Dog]
```

The checking granularity of `unsafe_cast` depends on the source: casting from `uref` merely reinterprets the address without type metadata, leaving type safety to the programmer. Casting from `vref` first checks that the object and vtable pointers are non-null, then reads the actual object's type ID from the vtable and checks it against the target `ref[T]`'s type ID and nominal subclass set, trapping at runtime on mismatch. This runtime type ID is the same actual object type reported by `type(vref_value)`. Thus `vref[Base](Child())` may be cast to `ref[Base]` or `ref[Child]`; once recovered as `ref[Base]`, it exposes only `Base`'s static ref surface and normal method calls do not become `vref` dynamic dispatch. Casting to an unrelated subclass (such as `ref[Sibling]`) triggers a runtime trap.

None of the reference types own their target or extend the lifetime of ordinary local variables. The sole exception is explicit construction `vref[T](Temporary())`: to support passing temporaries to `vref` parameters, the temporary's lifetime is extended to the end of the enclosing scope. The current implementation unifies ordinary user variables inside control-flow blocks (`if`/`elif`/`else`, `for`/`while`, `try`/`except`/`finally`, `match` case bodies) under Python-style function scope: a user variable is bound to its enclosing function scope upon first construction/assignment, is not destroyed early when leaving a control-flow block or entering a same-function `except`/`finally`, and is destroyed in reverse order only when overwritten/redefined in the same function or when exiting the function (normal return, implicit fallthrough, or uncaught exception). Only `except E as e:` bindings, `match` pattern bindings, and compiler-generated temporaries retain block/statement-level cleanup: leaving a block normally, jumping via `break`/`continue`, or dispatching a same-function `try` exception to `except`/`finally` cleans up compiler temporaries produced in that block without prematurely destroying user variables. Loop definite-assignment analysis does not infer static iteration counts: ordinary `for`/`while` loops are treated as possibly executing zero times, so a variable first assigned inside a loop cannot be read after the loop (though it may be assigned again afterward). Saved heap-backed built-in iterators (list, dict keys, dict values/items, set) take ownership of a non-lvalue temporary container source and free it upon iterator cleanup; when created from an existing lvalue, they borrow it instead.

---

## 2. Literals

### 2.1 Numeric Literals

```
42              # int64 (default)
3.14            # float64 (default)
0xFF            # hexadecimal -> int64
0b1010          # binary -> int64
0o777           # octal -> int64
```

> Integers default to `int64`; floating-point literals default to `float64`. Use an explicit annotation when an unsigned type is needed: `x: uint64 = 42`.

### 2.2 Boolean Literals

```
True
False
```

### 2.3 String Literals

```
"hello world"           # str, double quotes
'hello world'           # str, single quotes (equivalent)
"""
multi
line
"""                     # multiline string
```

In the current implementation, `str` is an immutable UTF-8 byte sequence value with ABI `{ptr, len}`. `len(s)` returns the stored byte length and works on string literals, exception messages, and ordinary `str` variables. `str` does not support indexing, slicing syntax, or in-place mutation. For byte-level reads, use explicit read-only APIs: `s.byte_at(i) -> uint8` returns the `i`-th byte, and `s.byte_slice(start, stop) -> str` returns a borrowed view of the `[start, stop)` byte range. Both require `int64` indices and trap on negative, reversed, or out-of-bounds indices. For Unicode scalar access, use `s.codepoint_at(byte_index) -> int64` and `s.codepoint_len() -> int64`: `codepoint_at` takes a UTF-8 byte offset that must point to the start of a valid scalar and returns its Unicode code point value; `codepoint_len` validates UTF-8 and counts scalar values. Any string view starting mid-scalar, offset not at a scalar boundary, truncated sequence, or invalid UTF-8 encoding triggers a runtime trap. The phase-1 grapheme cluster counting API is `s.grapheme_len() -> int64`, which validates UTF-8 scalars and merges CRLF, Prepend code points, Hangul L/V/T/LV/LVT sequences, `Grapheme_Extend`/`SpacingMark`, ZWJ, `Indic_Conjunct_Break` consonant-extend/linker-extend/consonant sequences, `Extended_Pictographic` ZWJ sequences, and `Regional_Indicator` flag pairs into clusters, while forcing breaks around Control/CR/LF (except CRLF). The Unicode 17 range tables (`GraphemeBreakProperty.txt`, `emoji-data.txt`, `DerivedCoreProperties.txt`) live in codegen's Unicode grapheme data module and can be regenerated offline from local UCD files via `tools/generate_unicode_grapheme_data.py` and verified against the official `GraphemeBreakTest.txt`. `grapheme_len()` provides user-perceived character counting without grapheme indexing or slicing; future internal upgrades to full UAX #29 rules will preserve the `grapheme_len()` API.

### 2.4 List Literals (`ilist`)

A `[ ... ]` literal has no fixed standalone type; its internal representation is `ilist[T]`, and its final type is determined by context (strongly typed, not an implicit conversion):

```
[1, 2, 3]               # defaults to list[int64]
["a", "b"]              # list[str]
[]                      # empty list; type must be provided by context
```

Context-dependent type resolution:

```python
lst: list[int64] = [1, 2, 3]             # context expects list -> list[int64]
arr = array[int64, ...]([1, 2, 3])       # context expects array -> N inferred as 3
```

User-defined classes can accept `[...]` literals via an `ilist[T]` parameter:

```python
class Vec[T]:
    def __init__(self, items: ilist[T]):
        # initialize from ilist

v = Vec[int64]([1, 2, 3])                # items has type ilist[int64]
```

Target contract for in-place replacement of class objects: destroy the old object first, then construct the new object at the same address. If destruction or construction raises an exception, side effects and field writes that already occurred are preserved without restoring the old object; cleanup must neither re-destroy an old object whose destruction already began nor destroy an incompletely constructed new object, while subobjects whose construction completed must still be cleaned up properly. This contract applies to addressable slots such as list/array elements, object fields, and reference targets; the current implementation does not yet satisfy it on every path (in particular, cleanup after a failed element construction). Readable operations on partially constructed objects are left unspecified here.

In the current implementation, `[...]` in a `list[T]` variable declaration constructs a heap-backed raw-buffer list supporting `list[T] = [values]`, `append(value)`, `len(list)`, integer subscript reads/writes, `value in list` / `value not in list`, `list.contains(value)`, `list[start:stop:step]` slicing, `list[start:stop:step] = other_list` slice assignment, `for item in list_value`, `for i, item in enumerate(list_value)`, `iter(list_value)` (creating a saveable lightweight list iterator), and `ref(list[i])` / `cref(list[i])` element references. If the static element type is `tuple[...]`, both `for a, b in list_value` and `for a, b in it` (over a saved list iterator) destructure each element by tuple arity; arity mismatches or non-tuple elements fail at compile time. List membership lowers in MIR to a linear scan using `cy_list_len` / `cy_list_get_ref`. Local lists are freed before scope exit or explicit return: if `T` is a class value with `__del__`, elements are destroyed in reverse order; if `T` is a runtime callable, closure environments are destroyed element by element; then `cy_list_free` releases the raw buffer. Overwriting a class-value element via `list[i] = value` destroys the old element before writing the new one; `list[start:stop:step] = other_list` destroys each replaced/removed element before invoking the runtime to move bytes, supporting plain, extended, and reversed slices. The list runtime copies elements bytewise and currently covers primitives, trivial values, runtime callables, and class values across scope cleanup, single-element overwrite, and slice replacement. A list iterator is a small compiler-internal object storing `{list_ptr, index, owned}` that can be stored in a local variable and used with `for` or `enumerate`: it borrows an existing lvalue list without extending its lifetime, and owns the list handle for non-lvalue temporaries like `iter(make_list())`, freeing the underlying list upon iterator cleanup. The cursor advances as each element is yielded, so re-iterating the same iterator after `break` resumes from the next element. Array and tuple iterators are small address-borrowing objects; when created from a non-lvalue aggregate value (such as a function-returned array or tuple), `iter(...)` materializes the aggregate into a private stack slot at the iterator construction site so the saved iterator never dangles. `len(array)` and `len(tuple)` fold statically to compile-time constants.

### 2.5 Tuple Literals

```
(1, "hello", True)       # tuple[int64, str, bool]
(42,)                    # single-element tuple: tuple[int64]
()                       # empty tuple: tuple[]
```

The current implementation supports multi-element tuple literals, static integer-literal subscript reads, and dynamic integer subscript reads. Static subscripts directly yield the corresponding element type; dynamic subscripts lower in MIR to an index-dispatch branch chain yielding the common element type for homogeneous tuples or `variant[...]` for heterogeneous tuples (allowing `isinstance` branching). `==` / `!=` support element-wise equality on same-arity tuples, and `<` / `<=` / `>` / `>=` support lexicographical comparison on same-arity tuples; both statically unroll in MIR and fail at compile time on arity mismatch or non-tuple operands. `value in tuple`, `value not in tuple`, and `tuple.contains(value)` likewise unroll element-wise: elements in a heterogeneous tuple whose types are incompatible with `value` are skipped, compilation fails if no element is comparable, and membership on an empty tuple is always `False`. `ref(t[i])` and `cref(t[i])` bind tuple elements: static indices take the exact element address, while dynamic indices are allowed only on non-empty homogeneous tuples (dispatching by runtime index to the element address). Dynamic indexing on heterogeneous tuples is read-only because its result is a `variant[...]` with no single addressable element type. Direct `for` / `enumerate` over tuples unrolls statically in MIR, typing the loop variable as the element type for homogeneous tuples and as `variant[...]` for heterogeneous tuples. `iter(tuple_value)` creates a lightweight `{tuple_ptr, index}` iterator that can be saved in a local variable and iterated with `for` or `enumerate`; it borrows an lvalue tuple or materializes a non-lvalue aggregate into a private stack slot, advances its cursor on yield so iteration resumes after `break`, and matches the value typing of direct tuple loops.

### 2.6 Dictionary Literals

```
{"name": "Alice", "age": 30}     # dict[str, int64]
{}                               # empty dict; type inferred from context
{"a": 1, "b": 2, "c": 3}         # dict[str, int64]
{1: 10, 2: 20}                   # dict[int64, int64]
```

In the current implementation, `{key: value, ...}` in a `dict[K, V]` variable declaration constructs a heap-backed raw-buffer dict supporting `dict[K, V] = {...}`, bytewise hashing/equality for primitive keys (integers, bools, floats), content-based hashing/equality for `str` keys, explicit hash-contract class-value keys, `d[key]` reads, `d[key] = value` writes, `ref(d[key])` / `cref(d[key])` value lvalue bindings, `len(d)`, `key in d` / `key not in d`, `d.contains(key)`, `d.remove(key) -> bool`, `for key in d`, `for value in d.values()`, `for item in d.items()` (yielding `tuple[K, V]`), direct destructuring `for key, value in d.items()` (including saved items views and items iterators), `enumerate(...)` over all of these forms, `iter(d)` for saveable key iterators, and `iter(d.values())` / `iter(d.items())` for saveable view iterators. When the static value type is `tuple[...]`, `for a, b in d.values()`, saved values views, and values iterators destructure each value by tuple arity; `for key, value in d.items()` binds key and value directly, and `enumerate(d.items())` does not expand beyond two targets. Runtime callables follow `std::function`-like value semantics without stable hash/equality, so they cannot be dict keys, though they can be stored as dict values and called indirectly. Class-value keys must define `__hash__(self) -> int64` and `__eq__(self, other: cref[SameClass]) -> bool`; the runtime invokes compiler-generated callback wrappers instead of comparing raw bytes. If the key class defines `__del__`, a key destructor wrapper is generated so `d.remove(key)` cleans up removed keys and `cy_dict_free` cleans up all live keys, while rehashing relocates bytes without destroying migrated slots. `values()` and `items()` produce lightweight `{dict_ptr, owned}` views usable directly in `for`, `enumerate`, `len(...)`, and membership tests, or saved to local variables (borrowing lvalue dicts, owning temporary dicts like `make_dict().values()` and freeing them on view cleanup). `value in d.values()` and `(key, value) in d.items()` (and their `not in` counterparts) lower in MIR to linear scans. `iter(d)`, `iter(d.values())`, and `iter(d.items())` produce `{dict_ptr, index, owned}` iterators with the same borrow/own lifetime semantics and resume-after-`break` cursor behavior. Local dicts are freed before scope exit or explicit return: if `V` is a class value with `__del__` or a runtime callable, live values are cleaned up in reverse order before `cy_dict_free`. Overwriting an existing key via `d[key] = value` or removing it via `d.remove(key)` cleans up the old class value or callable before replacing/removing it. Values are currently copied bytewise by the dict runtime.

### 2.7 Set Literals

```
{1, 2, 3}               # set[int64]
{"a", "b"}              # set[str]
{}                      # empty braces = empty dict (NOT a set)
set[int64]()            # empty set
```

In the current implementation, `{value, ...}` in a `set[T]` variable declaration constructs a heap-backed raw-buffer set supporting `set[T] = {...}`, `add(value)`, `remove(value) -> bool`, `len(set)`, `value in set` / `value not in set`, `set.contains(value)`, `for value in set`, `for i, value in enumerate(set)`, and `iter(set)` for saveable set iterators. Inserting a duplicate primitive byte value, identical string content, or equal class value under its hash contract does not increase length. Runtime callables have no stable hash/equality and cannot be set elements; `set[T]` does not support subscripting. Class-value elements must define `__hash__(self) -> int64` and `__eq__(self, other: cref[SameClass]) -> bool`, invoked via compiler-generated wrappers. If the element class defines `__del__`, an element destructor wrapper is generated so `set.remove(value)` and `cy_set_free` clean up live elements while rehashing moves bytes without destroying migrated slots. A set iterator stores `{set_ptr, index, owned}`, borrows lvalue sets, owns temporary sets like `iter(make_set())` (including live-element cleanup on destruction), and advances its cursor on yield so re-iterating after `break` continues from the next element. Local sets call `cy_set_free` before scope exit or explicit return.
`{}` is always an empty dict and is never reinterpreted as an empty set based on the left-hand type; an empty set must be written `set[T]()`.

### 2.8 Array Construction

```
array[int64, 3]([1, 2, 3])           # explicit N=3
array[int64, ...]([1, 2, 3])         # N inferred from ilist length -> 3
array[int64]([1, 2, 3])              # equivalent to the line above
array[float64, 4]()                  # default-initialized
```

The current implementation supports fixed-size array construction via `array[T, N]([values])`, length inference via `array[T]([values])` / `array[T, ...]([values])`, zero default initialization via `array[T, N]()`, subscript reads/writes, `value in array` / `value not in array`, `array.contains(value)`, `for item in array_value`, `for i, item in enumerate(array_value)`, `iter(array_value)` (lightweight saveable array iterator), and `ref(arr[i])` / `cref(arr[i])` element references. When `T` is `tuple[...]`, both direct array loops and saved array iterator loops support `for a, b in ...` destructuring by tuple arity. Array membership unrolls statically in MIR using the compile-time length. Array iterators store `{array_ptr, index}`, borrow lvalue arrays or materialize non-lvalue aggregate arrays into a private stack slot, and advance on yield so iteration resumes after `break`. If `T` is a class value with `__del__`, `arr[i] = value` destroys the old element before overwriting. `N` must be a compile-time integer expression (literal or `const[int*]` / `const[uint*]`) or `...` (inferred from the initializer list length).

### 2.9 Slice Literals

`a:b` and `a:b:c` construct `slice` instances with Python-compatible semantics:

```
1:5              # slice(1, 5)
:5               # slice(None, 5)
1:               # slice(1, None)
1:5:2            # slice(1, 5, 2)
:                # slice(None, None)
```

Slices can be used in subscript expressions: `lst[1:5]` is equivalent to `lst[slice(1, 5)]`.

The current implementation supports list slice reads returning a new `list[T]` (elements copied bytewise), with omitted bounds, negative indices, and negative steps. List slice assignment (`lst[1:3] = other`, `lst[1:1] = inserted`, `lst[1:3] = []`, `lst[::2] = other`) is also supported; the right-hand side must be a `list[T]` of the same element type. When `step == 1`, the list length may change; when `step != 1`, the length cannot change and the right-hand side length must match the number of selected elements or a runtime trap occurs.

---

## 3. Variables and Constants

### 3.1 Syntax and Scoping Rules

- **Variable definition**: The first assignment in a scope defines the variable, inferring its type from the assigned value.
- **Type inference**: Type annotations are optional by default and solved lazily—generic/template types become concrete at actual call sites.
- **Deferred initialization**: Declaring `x: T` without an initializer is allowed, but the variable must be definitely assigned before any read (definite assignment analysis).
- **Explicit initialization syntax**: Typed variable initialization always uses standard assignment syntax `x: T = T(args...)` or type-inferred `x = T(args...)` (direct declaration-site initialization `x: T(args...)` without `=` is not supported).
- **Explicit variant storage**: If a variable must hold multiple types across different paths, declare `variant[...]`, `optional[...]`, or storage-context `A | B` at or before the first write or branch split.
- **Scope lookup**: Names not defined in the current scope are looked up in enclosing scopes.
- **Scope isolation**: Both a type declaration `x: T` and a first assignment `x = ...` create a new variable in the current scope, shadowing any outer variable of the same name.
- **Explicit outer bindings**: `nonlocal x` and `global x` bind to outer-scope or module-global variables.
- **Branch ambiguity error**: If one branch in a scope reads an outer `x` while another branch creates a local `x` by assigning to it, the compiler reports an error.

User variables introduced in any control-flow block inside a function (`if`/`elif`/`else`, `for`, `while`, `match`/`case`, `try`/`except`/`finally`) uniformly belong to function scope, even in branches that exit early via `return` or `raise`. Within the same function, a variable name cannot be bound to incompatible types across different branches; use distinct variable names or explicitly declare `variant[...]`, `optional[...]`, or storage-context `A | B`.

Name resolution currently enforces branch ambiguity: within an `if`/`elif`/`else` or `try`/`except`, if one branch reads an outer binding while another implicitly creates a same-named local binding via first assignment or destructuring, compilation fails. Use `nonlocal` or `global` to write the outer variable, or declare the local variable before the branch.

Top-level non-`const` module variables lower to module-level storage. The compiler generates an internal `__cy_module_init()` that executes their initializers in module/source order, and the entry block of `main()` calls `__cy_module_init()` before executing user statements in `main()`. Reading a module global inside a function loads from that storage; writing an existing module global requires `global x`, otherwise assigning to `x` treats it as a local variable or redefinition. `global x` requires `x` to be declared at the top level of the current module—it cannot implicitly create a global or refer to a prelude/built-in name. If imported functions lowered into the current executable reference globals from their origin module, independent storage is allocated for those imported globals (so `dep.x` and `main.x` never collide) and initialized in `__cy_module_init()`, transitively including any same-module globals referenced by their initializers.

```python
# === Variable definitions (type inferred on first assignment) ===
x = 5                       # defines x: int64
y = 3.14                    # defines y: float64

# === Scope isolation via type declarations ===
z: int64 = 100              # typed declaration + initialization in current scope
w: float64                  # deferred initialization
w = 2.71                    # assigned later

# === Scoping examples ===
def outer():
    a = 10                  # defines a in outer's scope
    def inner():
        print(a)            # a not defined locally -> resolves to outer.a
        # a = 20            # If uncommented: defines local a, shadowing outer.a,
        #                   #   making print(a) above a read-before-write ambiguity error

    def inner2():
        a: int64            # explicit declaration -> local a in inner2
        a = 30              # assigns to local a; outer.a is untouched

    def inner3():
        nonlocal a          # explicitly binds outer.a
        a = 40              # modifies outer.a

    def inner4():
        global g            # explicitly binds module global g
        g = 50

# === Compile-time constants ===
PI: const[float64] = 3.14159          # compile-time constant
MAX: const[int64] = 65535             # compile-time constant
BUFFER: const[int64] = 4096           # compile-time constant, usable as array size

# === Mutable references (ref) ===
a = 42
r: ref[int64] = ref(a)      # r references a
r() = 99                    # dereference write: a is now 99
r = ref(b)                  # rebind r to b
print(r() + 1)              # dereference read: prints b + 1
print(r + 1)                # pointer arithmetic: ref to next element
print((r + 0)())            # typed GEP supported for ref[T] +/- int64
print(r - r)                # ref[T] - ref[T] returns element distance within a contiguous T buffer

# cref must be initialized (no deferred init, non-rebindable)
cr: cref[int64] = cref(a)     # read-only reference to a, auto-dereferences
# cr = 99                     # Error: cref is read-only
# cr = cref(b)                # Error: cref cannot be rebound

# ref is nullable
p: ref[int64] = None          # null reference

# uref is a type-erased address handle; cannot be directly dereferenced or called
mem: uref = None
# mem()                       # Error: cannot dereference uref
# p2: ref[int64] = mem        # Error: uref cannot implicitly recover a type
p2: ref[int64] = ref[int64].unsafe_cast(mem)

# vref is an explicit dynamic reference carrying a vtable for its annotated type
animal_ref: vref[Animal] = vref[Animal](dog)
if animal_ref != None:
    print(animal_ref.speak())

# === Lists (list) ===
lst: list[int64] = [1, 2, 3]
lst.append(4)
print(lst[0])               # 1

# === Arrays (array) ===
arr: array[int64, 3] = array[int64, 3]([1, 2, 3])
arr2: array[int64, ...] = array[int64, ...]([1, 2, 3])   # N inferred as 3
print(arr[0])               # 1

# === Dictionaries (dict) ===
d: dict[str, int64] = {"a": 1, "b": 2}
print(d["a"])               # 1

# === Sets (set) ===
s: set[int64] = {1, 2, 3}
s.add(4)

# === Tuples (tuple) ===
t: tuple[int64, str, bool] = (42, "answer", True)
a, b, c = t                 # destructuring assignment

# === variant (| in storage type context) ===
v: int64 | float64 = 42     # variant[int64, float64]
v = 3.14                    # now holds float64
w: int64 | str | bool       # variant[int64, str, bool]
```

During semantic HIR loading, all `const[T]` initializers are evaluated at compile time; they must consist of literals, references to other compile-time constants, and pure arithmetic, comparison, or boolean expressions (no runtime function calls). A `const[T]` may be used as a `T` in value contexts and cannot be reassigned or redeclared after initialization.

The compiler also performs phase-1 definite assignment analysis: a deferred local variable must be assigned along all statically reachable paths before being read. Sequential assignments propagate; after `if`/`elif`/`else`, `try`/`except`, and `match`, only variables assigned along every path that can fall through remain definitely assigned. Branches terminating in `return`, `raise`, `break`, or `continue` are excluded from the merge, so `x` is readable after `if cond: x = 1 else: return 0` or `try: x = 1 except RuntimeError: return 0`. Because `finally` always runs, assignments inside `finally` propagate after the `try` statement, while reads inside `finally` require assignment along every `try`/`except` path entering `finally`. If an `if`/`elif` condition evaluates at compile time to a boolean constant (including `const[bool]`), only the statically reachable branch is considered (`if True: x = 1` makes `x` readable afterward; `if False: x = 1` does not). The body of `while False` is statically unreachable. For `while True` with statically visible `break` exits (top-level or nested in statically visible `if`, `match`, or `try`/`except`/`finally`, including mandatory `finally` assignments), the post-loop state is the intersection across all such `break` exits; a `while True` with no visible `break` does not propagate body assignments, and if no reachable path in the body falls through, code after the loop is unreachable. Assignments inside dynamic `while`/`for` bodies do not propagate after the loop because the loop may run zero times. Statically unreachable statements after `return`/`raise`/`break`/`continue`, or after an `if`, `try`/`except`, or exhaustive `match` where every reachable branch terminates (or where `finally` terminates), are exempt from definite-assignment read checks. More advanced path-sensitive analysis is left for future work.

---

## 4. Functions

### 4.1 Syntax and Call Rules

- All functions are templates (generic) by default, solved lazily—the compiler generates specializations for each concrete combination of argument types at call sites.
- Type annotations are **constraints**, not rigid declarations.
- Omitting a parameter's type annotation makes it an unconstrained duck parameter; the compiler instantiates a concrete copy per call site and infers the body and return type.
- Explicit generic parameters `[T]` express relationships between types.
- Generic bounds take three main forms: inheritance / interface-surface constraints (a class or `class ...(Protocol)`), union constraints (`|`), and unconstrained duck parameters.
- Function overwriting and overloading are static module/class-level mechanisms; see [overload-resolution.md](overload-resolution.md).
- Static `*args` calls are supported: call sites generate fixed-arity instances, and `for x in args:` inside the body unrolls in argument order.
- Call-site tuple unpacking is supported: `foo(*tuple_name)`, `foo(*(a, b))`, and `foo(*make_tuple())` expand into positional arguments according to the tuple's static arity; non-name, non-literal unpack sources are materialized into a hidden temporary tuple so the source expression evaluates exactly once.
- Phase-1 `**kwargs: T` catch-all parameters are supported: call sites generate fixed-key instances for the passed keywords, and the body reads them via string-literal subscripts such as `kw["name"]`. Every catch-all value must be assignable to `T`, and missing keys or dynamic key lookups fail at compile time.
- Call-site `foo(**kw)` supports static expansion and phase-1 runtime `dict` expansion: `foo(**{"name": value})` and `kw = {"name": value}; foo(**kw)` expand into normal keyword arguments (keys must be string literals and must not duplicate explicit keywords). When `kw` is a runtime `dict[str, T]` and the callee signature (regular function, method, module function, or constructor) is statically known, the compiler generates `kw["param"]` reads for missing required parameters (trapping at runtime if a key is missing, while checking value types statically). If the target has a `**kwargs: T` catch-all, a runtime `dict[str, T]` can back it so `kw["literal"]` reads from that dict, with explicit keywords taking precedence. Single-candidate overload sets expand using that unique candidate; multi-candidate overload sets do not perform runtime dict-key-driven dispatch and fail at compile time.
- `ref[T]` parameters require explicit `ref(...)` at call sites; `cref[T]` parameters bind addressable lvalues automatically without `cref(...)` (non-lvalues and `None` are compile-time errors).
- `vref[T]` parameters require explicit `vref[T](...)` construction; binding a temporary extends its lifetime to the end of the enclosing scope.

**Planned call evaluation-order contract (user-approved):** At a call site, explicit arguments are evaluated strictly in source order—including positional arguments, keyword arguments, and `*` / `**` unpack sources—and only afterward are any needed default arguments evaluated. If any step raises an exception, subsequent steps do not run. Default expressions are still evaluated at call time in their defining scope. The current implementation does not yet satisfy this order: HIR splits and reorders arguments, and some defaults evaluate before explicit arguments; full compliance requires aligning semantic analysis, TypeFlow, MIR, and exception cleanup.

```python
# === Unconstrained (pure duck typing) ===
def add(a, b):
    return a + b                       # a and b only need to support +

print(add(1, 2))                       # int64
print(add(3.14, 2.72))                 # float64
print(add("hello", " world"))          # str (concatenation)

# === Constrained ===
def add_int(a: int64, b: int64) -> int64:
    return a + b                       # constraint: a and b must be compatible with int64

print(add_int(1, 2))                   # OK
print(add_int(3.14, 2.72))             # Error: float64 is not compatible with int64

# === Explicit generic parameters ===
def first[T](a: T, b: T) -> T:
    return a

# === Generic parameter constraints ===
# T: Animal (inheritance constraint) -> nominal subtyping, Animal and subclasses only
def talk[T: Animal](a: T) -> str:
    return a.speak()

# T: A | B (union constraint) -> T must be A or B
def pick[T: A | B](a: T, b: T) -> T:
    return a

# T: Scored (interface constraint) -> T must provide score(self) -> int64
class Scored(Protocol):
    @interface
    def score(self) -> int64: ...

def use_score[T: Scored](x: T) -> int64:
    return x.score()

# === Default arguments ===
def greet(name: str, greeting: str = "Hello") -> str:
    return greeting + " " + name

# === ref, cref, and vref parameters ===
def increment(x: ref[int64]):
    x() = x() + 1                    # dereference write

def read_value(x: cref[int64]) -> int64:
    return x + 1                     # cref auto-dereferences; x() not required

def dyn_speak(x: vref[Animal]) -> str:
    return x.speak()                 # vref dynamic dispatch via Animal's @interface vtable slot

dog = Dog()
dyn_speak(vref[Animal](dog))         # vref arguments must be constructed explicitly
dyn_speak(vref[Animal](Dog()))       # temporary lifetime extended to end of scope

# === | constraint: accepts multiple types ===
def square(x: int64 | float64) -> float64:
    return x * x                     # constraint: x supports *

square(3)                            # int64 -> float64
square(2.5)                          # float64 -> float64
```

### 4.2 Return Values

- `-> type` is optional; when omitted, the return type is inferred from statically reachable value `return` statements, or defaults to `None` if there are none.
- Functions with no explicit `return` return `None`.
- In a function omitting `->`, mixing `return None` / bare `return` with value `return` is currently an error; annotate the return type explicitly when such control flow is needed.
- Multiple return values are supported: `-> T1, T2` and `-> tuple[T1, T2]` are semantically equivalent.
- Multiple return values are separated by commas: `return a, b` and `return (a, b)` are equivalent.

```python
def divrem(a: int64, b: int64) -> int64, int64:
    return a // b, a % b

q, r = divrem(17, 5)       # q=3, r=2
```

`-> T1, T2` parses as `tuple[T1, T2]`, and `return a, b` returns a tuple value. Tuple returns can be destructured directly: in `q, r = divrem(...)`, targets not yet defined in the current scope become new local variables, while existing targets follow normal assignment rules (and cannot overwrite `const` or `cref`). Destructuring targets may also be writable lvalues such as object fields, `ref` dereferences, or writable subscripts (`array[i]`, `list[i]`, `dict[key]`). Destructuring participates in definite assignment analysis: newly created targets are readable afterward only if destructured along every statically reachable path.

### 4.3 Closures and Lambdas

Closures are defined inside functions with `def` using the same syntax as ordinary functions. Reference captures follow an explicit lifetime-responsibility model: closures may escape, and the programmer is responsible for ensuring captured targets outlive calls.

This is a language-level choice: Cy does not enforce Rust-style borrow/escape bans on reference-capturing closures. The compiler may diagnose obvious errors, but must not forbid returning a reference-capturing closure or storing it in a container.

**Capture rules**:
- **By value** by default (copies the variable's value at capture time).
- Outer local variables declared with `nonlocal` are captured **by reference**.
- `global x` binds module-level storage; reads and writes access that module global directly.

```python
def make_counter(start: int64):
    count = start
    def inc() -> int64:
        nonlocal count         # capture outer count by reference
        count = count + 1
        return count
    return inc                 # allowed; caller is responsible if count has expired

f = make_counter(0)

# Value capture example
def make_greeter(name: str):
    def greet() -> str:        # name captured by value by default
        return "Hello, " + name
    return greet

def store_ref_capture(xs: list[callable[[], int64]]):
    local = 1
    def read() -> int64:
        nonlocal local
        return local
    xs.append(read)            # allowed in containers; user manages local's lifetime
```

Local functions can be called directly within their defining lexical scope; MIR/LLVM lowering assigns unique internal symbol names to prevent collisions across enclosing functions. Reading an outer variable captures by value by default: direct calls pass captured values as hidden arguments, while constructing a runtime `callable` copies value captures into the closure environment. Declaring an outer variable `nonlocal` captures it C++-style by reference: the compiler stores the outer slot's address and reads/writes it directly without owning or extending its lifetime. Reference-capturing closures may escape like any other runtime callable—returned, assigned to outer variables, passed as arguments, or stored in `list`/`tuple`/`dict` values and invoked indirectly. The compiler does not perform borrow checking or extend captured locals' lifetimes; calling a closure after its referenced target has left scope is the user's responsibility. Non-capturing, value-capturing, and reference-capturing local functions can all be used as runtime `callable` values. Runtime `callable` follows C++ `std::function`-like value semantics: each owning callable owns its closure environment, and copying, passing, returning, or inserting into a container clones the closure environment rather than sharing it. Local callable variables destroy their closure environment on normal scope exit, `return`, loop exits, and exception cleanup (non-capturing callables have a null `env_ptr` and no-op cleanup). Closure-environment destruction manages only the environment itself and value-captured resources—not reference-target lifetimes or reference cycles.

Module-level `@interface` functions may also escape as runtime callables subject to closed interface callable ABI rules: `@interface def take(x: Base)` cannot be stored as `callable[[Base], int64]` because by-value class callable parameters/returns lack a stable interface function-value ABI; use `callable[[vref[Base]], int64]` or a closed `variant[...]` instead. `ref[Class]` and `cref[Class]` class views in callable parameters/returns are likewise disallowed for now.

**Lambda expressions**:

```
lambda params: expr
```

- Supports parameter type annotations: `lambda (x: int64), y: x + y`.
- Captured variables default to by-value capture.
- Reference capture uses explicit `ref(var)`: `lambda (x: int64): x + ref(z)()`.

```python
# Simple lambda
add = lambda (x: int64), (y: int64): x + y
print(add(3, 4))               # 7

# Reference capture
z = 10
f = lambda (x: int64): x + ref(z)()    # z captured by reference
```

Lambdas lower to module-prefixed anonymous regular functions. `add = lambda ...` creates a compile-time callee alias callable directly with positional or keyword arguments. Lambda aliases resolve in their defining lexical scope; reading outer locals records value captures passed as hidden arguments at direct call sites (so `base = 10; add = lambda (x: int64): x + base; add(5)` returns `15`, and reassigning `base` supplies the new value on later direct calls). Using `ref(z)` / `cref(z)` on an outer local `z` records a reference capture passing the outer slot's address so both `ref(z)()` and `z` observe the current value of the outer slot. Reference-capturing lambdas, like reference-capturing local functions, can escape as runtime callables (with lifetime safety left to the user). Regular function names can also form compile-time aliases (`f = inc; f(1)`). Regular functions, non-capturing local functions/lambdas, value-capturing local functions/lambdas, and reference-capturing local functions/lambdas can all be passed, returned, stored in variables or containers (`list`, `tuple`, `dict` values), and invoked indirectly. Function-value types are written `callable[[T1, T2], R]`, e.g., `def apply(f: callable[[int64], int64], x: int64) -> int64: return f(x)`. Because runtime callable types store only parameter and return types (not parameter names), indirect calls through non-name expressions or erased function values accept positional arguments only (`choose()(x=...)` fails at compile time). Indirect calls propagate exceptions properly so outer `try`/`except` blocks catch exceptions raised through function values. Local callable variables destroy their closure environments on scope cleanup; runtime callables define no hash/equality and cannot be `dict` keys or `set` elements.

---

## 5. Classes and RAII

### 5.1 Semantics

- C++ RAII semantics: objects are destroyed deterministically when leaving scope.
- Constructor: `__init__(self, ...)`.
- Destructor: `__del__(self)` — invoked automatically when an ordinary object leaves scope; cannot be manually triggered with `del`.
- Manual destruction: only heap objects allocated via `new` and held by `ref` support manual `del x`.
- Copy/assignment initialization: `__assign__(self, other: T)` — invoked when initializing a new variable via `=` or reassigning from an existing value. If omitted, the compiler generates field-wise copying.
- Field declarations: `field: T` in a class body declares an explicit instance field contributing to class layout. `field: T = value` initializes the field with `value` according to `T` on every instance construction before the user's `__init__` body runs. `self.field = ...` inside `__init__` may still introduce undeclared fields, checks compatibility against declared fields, and may override field defaults. To specify a storage type at first field write, write `self.field: T = value`, fixing the field type to `T`. Non-name lvalues support the same typed-assignment syntax (e.g., `obj.field: T = value` or `buffer[i]: T = value`), while plain `x: T = value` remains a local variable declaration.
- Classes support generic parameters with bounds and defaults: `class MyCls[T1, T2: int32 | float32 = int32]` or unconstrained defaults like `class Box[T = int64]`.
- Generic class instance types are written explicitly as `MyCls[int64, float64]` in variables, fields, returns, container elements, and type aliases, and constructed via `MyCls[int64, float64](...)`; type positions and constructor expressions share the same instantiation rules.
- Classes support multiple base classes: `class C(A, B):`. Bases are linearized in declaration order; interface-only classes (containing only `@interface` members, associated-type declarations/bindings, and stateless constructors, with no instance fields) contribute no object storage layout while still contributing interface surfaces and vtable slots.
- `@interface def method(self, ...) -> T: ...` declares a signature-only interface member: a closed ABI slot/requirement, not an empty function. Bare ellipsis methods do not implicitly enter vtables, and hard requirements in `class X(Protocol)` must explicitly carry `@interface`.
- `ref[T]`, `cref[T]`, `uref`, and `vref[T]` are all non-owning and do not trigger destruction when leaving scope.

```python
class File:
    def __init__(self, path: str):
        self.handle = open_native(path)
        self.path = path

    def __del__(self):
        close_native(self.handle)

    def __assign__(self, other: cref[File]):
        self.handle = dup(other.handle)
        self.path = other.path

    def read(self) -> str:
        return read_all(self.handle)

# === Usage ===
def process():
    f = File("data.txt")      # __init__
    content = f.read()
    # f is automatically destroyed here -> __del__ closes the file

# === Value assignment (invokes __assign__) ===
f1 = File("a.txt")
f2 = f1                       # f2 is newly defined; calls f2.__assign__(f1)

# === ref binding (does NOT invoke __assign__) ===
r: ref[File] = ref(f1)        # r references f1
r2 = r                        # r2 is also ref[File], referencing the same object

# === Manual memory management (new / del) ===
p: ref[File] = new File("b.txt")   # heap-allocated; not auto-destroyed on scope exit
p.read()
del p                              # manual release; triggers __del__
```

The current implementation supports the full `new T(args)` / `new (place) T(args)` / `del p` manual lifetime cycle for class objects.

`new T(args)` returns `ref[T]`, allocating heap storage via support ABI `cy_alloc(sizeof(T), 1)` and invoking `T.__init__`. `ref[class]` supports field access and method calls (`p.value`, `p.read()`), passing the referenced object as `self`. If the constructor raises a built-in exception, it propagates to an enclosing `try`/`except` or `main`'s uncaught trap path, with heap cleanup handled by the corresponding lowering path.

`new (place) T(args)` is placement `new`: for a class target, `place` may be a `ref[T]` or a writable class-value lvalue (local variable, field, or writable subscript); for an array target, `place` may be a `ref[array[T, N]]` or a writable array-value lvalue of the exact same fixed-size array type. `T` must be a concrete class or fixed-size array type; `cref`, `vref`, primitive `ref`, non-lvalue temporaries, and mismatched types are rejected. Placement `new` neither allocates memory, frees old storage, nor calls `__del__` on any previous object; it constructs in place at `place` and returns the same `ref[T]`. If `T.__init__` raises an exception, it propagates normally without calling `cy_dealloc` on `place`. Callers needing to destroy a prior object must do so explicitly beforehand.

`del` accepts `ref[class]` and, if non-null, invokes `__del__` (when defined) followed by `cy_dealloc`.

`alloc(T, count)` / `dealloc(ptr)` provide a lower-level raw buffer API: `alloc` takes a type object (typically `alloc(T, n)` in a generic function/class) and an `int64` element count, returning `ref[T]` backed by zero-initialized contiguous storage from `cy_alloc(sizeof(T), count)`; `dealloc` accepts `ref[T]` and calls `cy_dealloc`. Neither invokes `T.__init__`/`T.__del__` nor participates in definite-deletion diagnostics. Use `new array[T, N]`, placement `new`, or explicit construction/destruction when class element lifetimes are needed. `ref[T]` pointer subscripting (`p[i] = value`) works directly on runtime-sized buffers.

Copy initialization of local class values, reassignment to the same name, and by-value passing of class arguments to functions/methods resolve `__assign__` during HIR type inference: if a matching `__assign__` overload exists, MIR lowering emits a call to it; otherwise it falls back to field-wise/raw copy. `__assign__` reuses standard method overload resolution and supports signatures like `__assign__(self, other: cref[T])` by binding the right-hand lvalue as a `cref` address. By-value class parameters still pass the object's address at the ABI level, while the callee entry immediately materializes a local owned copy so reads and writes inside the body operate on the local copy; method `self` remains a receiver reference without copying.

Heap arrays `new array[T, N]()` and `new array[T, N]([values])` return `ref[array[T, N]]`. Without an initializer list, storage is zero-initialized, and if `T` is a class, `T.__init__` must be callable with no required arguments and is invoked for every element. With an initializer list, storage is zero-initialized and elements are written by index (copying class values into slots). If default construction of an element raises a built-in exception, remaining elements are not constructed, previously constructed elements are destroyed in reverse order, and the exception propagates (ordinary heap `new` frees the buffer, whereas placement `new` does not free `place`). `N` must be a compile-time integer, or `...` inferred from the initializer list. `new (place) array[T, N](...)` performs the same initialization in place on a matching `ref[array[T, N]]` or writable array lvalue. `del ref[array[T, N]]` destroys class elements in reverse order (if `__del__` exists) and frees the array via `cy_dealloc`.

When `del` targets a variable name (`del p`), the ref slot is set to `None` after freeing. Semantic analysis tracks definitely deleted ref names: a second sequential `del p` is a compile-time error unless `p` is reassigned or redeclared. Across branches, a ref name is definitely deleted after the merge only if every path deleted it; deletions inside loops do not propagate past the loop. Complex targets like `del holder.ptr` or `del factory()` free the evaluated address without writing `None` back or performing duplicate-delete diagnostics.

**Multiple base class rules**:

```python
class A:
    def __init__(self):
        self.a = 1

class B:
    def __init__(self):
        self.b = 2

class C(A, B):
    def __init__(self):
        self.a = 10
        self.b = 20
        self.c = 30
```

A class header may list multiple bases, e.g., `class C(A, B, Speaker):`. Bases are linearized in declaration order, with storage base fields laid out before derived fields. Method calls on non-first storage bases, `vref[Base]` dynamic calls, and casting from `vref` back to `ref[Base]` adjust the receiver/pointer to the corresponding base subobject. Interface-only classes contribute only interface surfaces and vtable slots without occupying storage layout; as a non-first base their field offset is 0, and pure interface diamonds do not trigger shared-ancestor storage conflicts.

Multiple base classes are a first-class class feature and must not regress to "at most one nominal base class, with all others restricted to protocols." Unsupported layouts should receive targeted diagnostics rather than forbidding `class C(A, B):` outright.

To keep flat struct layouts straightforward, the current implementation conservatively rejects duplicate direct bases, same-named fields introduced by multiple bases, shared storage ancestors across different inheritance paths, and diamond/repeated storage inheritance requiring base-subobject disambiguation. Supporting these later will require explicit disambiguation syntax or richer base-subobject layout support.

### 5.2 Value Copy vs. `ref` Binding

| Operation | Semantics |
| --- | --- |
| `y = x` (`y` newly defined or reassigned) | Value copy: calls `y.__assign__(x)` if matched, otherwise field-wise/raw copy |
| `y: ref[T] = ref(x)` | `ref` binding: `y` points to `x`, does not call `__assign__` |
| `f(x)` (argument passing) | Class-value parameter creates a local copy at callee entry (`__assign__` if matched, else field-wise/raw copy) |
| `f(ref(x))` | `ref` passing, no copy |

### 5.3 Operator Overloading

Implemented via special methods:

| Operator | Method |
| --- | --- |
| `a + b` | `__add__(self, other)` |
| `a - b` | `__sub__(self, other)` |
| `a * b` | `__mul__(self, other)` |
| `a / b` | `__div__(self, other)` |
| `a // b` | `__truncdiv__(self, other)` |
| `a % b` | `__mod__(self, other)` |
| `a == b` | `__eq__(self, other) -> bool` |
| `a != b` | `__ne__(self, other) -> bool` |
| `a < b` | `__lt__(self, other) -> bool` |
| `a <= b` | `__le__(self, other) -> bool` |
| `a > b` | `__gt__(self, other) -> bool` |
| `a >= b` | `__ge__(self, other) -> bool` |
| `a[index]` | `__getitem__(self, idx)` — `idx` may be `int64` or `slice` |
| `a[index] = value` | `__setitem__(self, idx, value)` — `idx` may be `int64` or `slice`; falls back to writing through a `ref[T]`-returning `__getitem__` if no setter matches |
| `len(a)` | `__len__(self) -> int64` |
| `iter(a)` | `__iter__(self) -> Iterator` |

Binary operator overloading for class-value left operands (`+`, `-`, `*`, `/`, `//`, `%`, `==`, `!=`, `<`, `<=`, `>`, `>=`) maps to the corresponding special method during HIR type inference using standard class method overload resolution (collecting candidates along the inheritance chain and matching in reverse order so derived and later overloads win). Arithmetic special methods determine the result type from their signature; comparison special methods must return a type assignable to `bool`. Missing matching special methods fail at compile time. `a[index] = value` resolves `__setitem__(self, index, value)` first and falls back to writing through a `ref[T]`-returning `__getitem__` lvalue. MIR/LLVM lowering consumes HIR's `resolved_func` / `resolved_setitem` directly without guessing operator targets by name, and preserves exception propagation.

### 5.4 Inheritance

Subclass methods override same-named base methods with static compile-time resolution; Cy does not use C++-style implicit virtual functions.

`class C(A, B, ...)` permits multiple bases—both regular storage classes and interface-only classes. Interface-only classes contribute only interface surfaces and vtable slots without occupying storage layout, while storage classes linearize in declaration order with base fields preceding derived fields. Implementations may diagnose duplicate storage fields, duplicate storage ancestors, storage diamonds, or layouts lacking disambiguation syntax, but must not treat pure interface diamonds as layout conflicts or regress to single nominal inheritance.

```python
class A:
    a: int64

class B:
    b: int64

class Speaker(Protocol):
    @interface
    def speak(self) -> str: ...

class C(A, B, Speaker):
    c: int64

    def speak(self) -> str:
        return "C"
```

Polymorphism is expressed via:
- **Duck typing**: Unconstrained functions specialize at compile time for each argument type.
- **`variant`**: `variant[A, B]` represents a closed set of types with static closed dispatch by tag.
- **`|` constraints**: Function parameters `A | B` accept a static set of types without tagged storage.
- **`vref`**: `vref[T]` is an explicit dynamic reference carrying a vtable for the annotated type `T`; method calls statically select an overload slot on `T` and dispatch to the actual object's override via the vtable.

```python
class Animal:
    @interface
    def speak(self) -> str:
        return "..."

class Dog(Animal):
    def speak(self) -> str:    # overrides Animal.speak
        return "Woof!"

d = Dog()
d.speak()                      # "Woof!" — resolved statically to Dog.speak

# Closed polymorphism via a variant of references:
def make_sound(a: variant[ref[Animal], ref[Dog]]):
    print(a.speak())           # static closed dispatch on variant

dog = Dog()
animal = Animal()
make_sound(ref(dog))           # "Woof!"
make_sound(ref(animal))        # "..."

# Open/dynamic polymorphism expressed explicitly via vref:
def make_sound_dyn(a: vref[Animal]):
    print(a.speak())           # vref dynamic dispatch via Animal's @interface vtable slot

d = Dog()
make_sound_dyn(vref[Animal](d))
make_sound_dyn(vref[Animal](Dog()))  # temporary lifetime extended to end of scope
```

### 5.5 Inheritance Constraints, Interface Constraints, and `vref`

In generic parameters, `T: ClassName` expresses a **nominal subtyping constraint**: `T` must be `ClassName` or a subclass.

```python
class Animal:
    @interface
    def speak(self) -> str: ...

class Dog(Animal):
    def speak(self) -> str:
        return "Woof!"

class Cat(Animal):
    def speak(self) -> str:
        return "Meow!"

# T: Animal constrains T to Animal or a subclass
def talk[T: Animal](a: T) -> str:
    return a.speak()

talk(Dog())                  # "Woof!" — Dog inherits from Animal
talk(Cat())                  # "Meow!" — Cat inherits from Animal
```

Comparison of constraint and storage forms:

| Form | Semantics | Example |
| --- | --- | --- |
| `x: Animal` (parameter type) | Accepts `Animal` or any subclass; handled via static constraint/specialization | `Animal` or any subclass instance |
| `T: Animal` (generic bound) | Nominal subtyping (inheritance) | Only `Animal` and its subclasses |
| `T: InterfaceName` (generic bound) | Class interface surface constraint; actual type must inherit or satisfy the surface's methods (unbound associated types close using the actual class's `type Item = ...`) | Any class satisfying the interface methods |
| `def f(x: A \| B)` (parameter union constraint) | Accepts `A` or `B`; carries no runtime tag | `A` or `B` |
| `x: A \| B` (storage type) | Equivalent to `variant[A, B]`; carries a runtime tag | `A`, `B`, or explicit variant value |
| `x: variant[A, B]` | Static closed dispatch on variant | `A`, `B`, or explicit variant value |
| `x: vref[Animal]` (virtual reference) | Dynamic dispatch strictly via `Animal`'s vtable; never expands into a subclass variant | Explicit `vref[Animal](value)` |

> Use `variant[...]` explicitly when a function parameter needs runtime tag dispatch; `vref[Animal]` always carries the vtable for the annotated type `Animal`.

A `class` simultaneously defines a nominal type, an object layout, and an opt-in interface surface. Ordinary instance methods are constrained templates and do not enter `vref` vtables. Only instance `@interface` members enter `vref[T]`'s dynamic dispatch surface, and their parameter and return annotations are closed ABI types rather than constraints.

```python
class Named:
    @interface
    def name(self) -> str: ...

class Speaker:
    @interface
    def speak(self) -> str: ...

class NamedSpeaker(Named, Speaker):
    @interface
    def title(self) -> str: ...
```

Bare ellipsis methods do not implicitly declare an interface slot:

```python
class Shape:
    def area(self) -> float64: ...
```

Here `area` is merely a bodyless regular method declaration and does not enter `vref[Shape]`. Only `@interface` combined with `...` declares a signature-only interface member: a closed ABI slot without a concrete implementation on that class. When a soft interface implementation is missing, the vtable slot points to a compiler/runtime trap stub rather than a no-op function—avoiding undefined return values for non-`None` returns and keeping trap behavior uniform even for `None` returns. For a no-op default implementation, write a normal body; for a default implementation that also enters the vtable, write `@interface` with a body:

```python
class Notifier:
    def notify(self):
        pass

class Named:
    @interface
    def name(self) -> str:
        return "<unnamed>"
```

An interface-only class may declare associated-type requirements; it contributes no object storage, but participates in the closed vtable surface:

```python
class Readable:
    type Item

    @interface
    def get(self) -> Item: ...

class IntReadable(Readable):
    type Item = int64
```

Both `Readable` and `IntReadable` can serve as interface targets: `vref[Readable[Item = int64]]` and `vref[IntReadable]` are closed targets, whereas `vref[Readable]` fails at compile time if `Item` has no default. Classes with fields or concrete behavior cannot leave `type Item` unbound and must provide a concrete binding.

`Protocol` is a built-in marker class that designates a class as a hard interface:

```python
class Readable(Protocol):
    @interface
    def read(self) -> str: ...

class File(Readable):
    def read(self) -> str:
        return "data"

class PendingReadable(Readable):
    pass
```

Rules for hard `Protocol` classes:

- `class X(Protocol)` may contain only `@interface ...` requirements, associated-type declarations/bindings, and other hard interface bases.
- Hard `Protocol` classes cannot declare instance fields.
- Hard `Protocol` classes cannot provide default method bodies (use a regular class for defaults).
- Unbound associated-type declarations are part of the hard requirements; a concrete class inheriting the `Protocol` without a default, inherited binding, or local `type Item = ...` fails at instantiation, `new`, placement `new`, or `vref[Protocol](actual)`.
- A class inheriting a hard `Protocol` may remain abstract (like `PendingReadable`).
- Whenever a class is instantiated, heap-allocated with `new`, placement-constructed, or used as the concrete runtime type of `vref[...]`, it must satisfy all inherited hard requirements or fail at compile time.
- `@staticmethod @interface` in a hard `Protocol` declares a closed static requirement; it does not enter the instance `vref` vtable and must be satisfied by a `@staticmethod` (not an instance method). Structural `vref[Protocol](actual)` witness sites also verify hard static requirements, and any associated types referenced by them must be closed via defaults or explicit `Protocol[Item = T]`. Hard `Protocol` requirements may declare default arguments, which supply missing arguments at call sites without changing instance vtable slot keys or static interface ABI.

Plain type annotations are not equivalent to `vref` storage. `def f(x: Readable)` is a static type constraint: arguments pass as concrete class values/refs via specialization without implicit boxing into `vref`. When runtime dynamic dispatch, heterogeneous storage, or uniform calls across multiple actual types are needed, write and construct `vref[Readable]` explicitly:

```python
def read_static(x: Readable) -> str:
    return x.read()

def read_dyn(x: vref[Readable]) -> str:
    return x.read()

file = File()
read_static(file)
read_dyn(vref[Readable](file))
```

`@interface` cannot decorate generic or variadic functions. Decorated functions may not have method-level generic parameters, `*args`/`**kwargs`, unannotated parameters, missing return annotations, or any open signature component whose ABI depends on the call site. This applies equally to `@staticmethod @interface` and module-level `@interface` functions, because they are closed ABI members rather than constrained templates (ordinary `@staticmethod` has no such restriction and remains a monomorphizable template). `@interface` may combine with `@overload` (same-named interface members with distinct callable signatures must use `@overload`; overload identity depends on receiver kind and parameter types, not return type alone), `@const` (retaining instance-slot membership, read-only receiver checks, and a distinct `const`-receiver bit in the slot key so it does not collide with a mutable slot), and `@staticmethod` (a closed static interface member excluded from the instance vtable). Calls via `Class.member(...)`, statically known `type[Class]` values `t.member(...)`, and `variant[type[A], type[B]]` (when all members share a compatible staticmethod / static interface member) check arguments against the closed ABI where class annotations mean exact storage types rather than subclass constraints. Static interface members referencing class-level generics must close the class target first (`Class[int64].member(...)` or `type[Class[int64]]`). Static dispatch on `variant[type[A], type[B]]` dispatches by type-object tag rather than instance vtable.

`@interface + ...` is a signature-only declaration with no executable body. Calling `obj.method()` directly succeeds only when the actual type defines a concrete override or inherits a concrete default implementation; inheriting only a signature-only declaration fails at compile time. An instance `@interface` method with a concrete body can be called directly via `obj.method()`, with parameters and return values still checked under closed ABI rather than constraint semantics. Runtime traps for missing soft-interface implementations occur only at explicit `vref[Interface](obj).method()` dynamic dispatch boundaries.

In `@interface` signatures, a bare class type denotes exact closed storage, not a subclass constraint. For example, `@interface def format(self, x: Base)` accepts only an exact `Base` value; `Derived(Base)` is never implicitly sliced into the by-value slot. To accept any `Base`-derived object, write `vref[Base]`; to borrow a base subobject view, write `ref[Base]` or `cref[Base]` (forming a writable view with `ref(derived)` or auto-binding an lvalue to `cref[Base]`); for a closed set, write `variant[Base, Derived, ...]`, where class values box into their exact member (`Derived` goes into the `Derived` slot, never the `Base` slot).

The method set of `vref[Target]` is determined by `Target`'s instance `@interface` surface (its own and inherited instance `@interface` methods, including each `@overload` signature; excluding ordinary methods, bare ellipsis methods, `__init__`/`__del__`, and `@staticmethod`). Slot order is merged deterministically by class linearization and source declaration order. Same-named methods in multiple inheritance are ordered by inheritance order and resolved by standard overload/override rules; distinct signatures under the same name in an interface class still require `@overload`.

Constructing `vref[Target](actual)` generates or reuses a vtable for `(Actual, TargetSurface)`. Each slot is filled independently: if `Actual` provides a compatible concrete method, the slot points to a wrapper that adjusts the erased object pointer to the implementing owner's receiver and invokes the method under the slot's closed ABI. Ordinary methods retain constraint semantics on their own and are instantiated to a closed ABI only when satisfying an interface slot (for example, a regular `def make(self) -> Animal: return Dog()` boxes `Dog` into the exact `Dog` member when satisfying `@interface def make(self) -> variant[Animal, Dog]: ...`). Backend wrappers must use the closed implementation chosen by semantic analysis for `(Actual, Slot)` rather than re-guessing from ordinary signatures. If no concrete method exists and `Target` is a soft interface, the slot points to an ABI-complete unimplemented trap stub; missing requirements on a hard `Protocol` fail at compile time at concrete actual boundaries.

The legacy standalone `protocol Name:` declaration syntax has been removed; interface surfaces are unified under `class`, with hard compile-time contracts expressed via the `Protocol` marker.

### 5.6 First-Class Types

Classes and functions are first-class citizens that can be passed as values. Type aliases are created by assignment:

```python
# Type aliases
MyInt = int64
Vec3 = array[float64, 3]

# Function alias
Sort = my_sort

# Class alias
DogAlias = Dog
d = DogAlias()              # equivalent to Dog()
```

The current implementation supports regular function names as compile-time aliases and runtime callables, as well as phase-1 class name aliases: `DogAlias = Dog` records a compile-time class alias with no runtime storage, usable in constructor calls (`DogAlias()`), type annotations, container element types, and `type(DogAlias)` reflection, semantically equivalent to `Dog`. Class aliases work at module scope and local function scope (visible only in the defining lexical scope and its nested scopes).

Both module scope and local function scope support phase-1 explicit type-expression aliases: declarations whose right-hand side begins with a primitive, `ref`/`cref`/`vref`, container, `variant`/`optional`/`const`, `callable`, or explicit generic class instance type (e.g., `MyInt = int64`, `Nums = list[int64]`, `Vec3 = array[float64, 3]`, `Op = callable[[int64], int64]`, `IntBox = Box[int64]`) are recorded as compile-time type aliases with no runtime storage. `NoneType` is valid on the RHS; bare `None` is always a value. Aliases work in type annotations, nested type positions, and alias constructor assignments (`x: MyInt = MyInt()`, `xs: Nums = Nums([1, 2])`, `box: IntBox = IntBox(42)`). If a generic class type alias comes from an import or is re-exported via `NAME = NAME`, alias construction still instantiates the template from its origin module rather than re-resolving by name in the current scope. Alias forwarding `OtherInt = MyInt` (including re-exporting imported type aliases) is also supported at module and local scopes with zero runtime storage.

Explicit `type[Class]` annotations, parameters, and return types support phase-1 class type-object values: `T: type[Dog] = Dog` lowers `Dog` (or a class alias) to a stable runtime type ID stored, passed, returned, and compared as an `int64` ABI value. When a type object's static type is a unique class, `T(args...)` resolves at compile time to that class and reuses existing constructor overloads, RAII cleanup, and exception ABI. `type[Interface]` serves as a phase-1 interface type-object constraint: `T: type[Speaker] = Dog` checks that `Dog` satisfies `Speaker` (soft interface or hard `Protocol`) and preserves `Dog`'s actual type ID at runtime; `type[Readable[Item = int64]]` filters actual classes by associated binding. Interface type objects can be stored, passed, returned, and compared. When an interface or hard `Protocol` declares `@staticmethod @interface + ...`, `T.static_requirement(...)` dispatches by runtime type ID to the matching actual class's staticmethod. Dynamic construction `T(args...)` / `T(name=value)` supports phase-1 runtime type-ID constructor dispatch: the compiler enumerates concrete actual classes visible in the current executable or reachable through imported dependency modules that satisfy the target and bindings, invokes the matching constructor, and returns the representable result `variant[...]`. The constructor-table fast path normalizes explicit positional/keyword arguments across all actual cases into a common closed ABI positional list; default arguments are filled into the table only when there is a single actual case or when all actual cases share an identical side-effect-free literal default with the same closed parameter type (otherwise it falls back conservatively, and the owned-result fast path of `vref[Interface](T(...))` rejects actual-specific defaults). Sidecar constructor actuals unrepresentable in the main module's result `variant[...]` participate in ABI validation only and are not implicitly added to the return type. Internally, the compiler already provides an owned-erased constructor result carrier, result layout lookup, cleanup helper, and `(target, actual)` witness lookup to `vref[Target]` (foundational ABI for future unknown-layout return boundaries, not a user-writable storage type). `vref[Interface](T(args...))` lowers interface type-object construction to an internal owned-erased result and constructs a non-owning `vref` view; under zero-cost EH, potentially throwing boxed constructor helpers are called via `invoke`, cleaning up the hidden owned result on the unwind edge before entering `except`/rethrow (if the constructor itself throws before completing, cleanup frees only the erased buffer without calling the actual destructor). Under `build --dependency-source-imports`, this path consumes constructor helpers, result layouts, and `(Actual, Interface)` `vref` witnesses for imported actual classes and hidden actual classes exposed only via imported `type[Interface]` returns. Linked sidecars exposing externally linkable `vref` handles or slot pointers materialize into the main module's `__cy_vref_witness_lookup_entries`; sidecars exposing only dependency-internal slot symbols are conservatively skipped.

Explicit `variant[type[A], type[B]]` annotations can store and reassign class type-object values and inspect them via `isinstance(t, type[A])`; here `type(t)` returns the type ID of the active member `type[A]` rather than the inner class `A`. If every member class in a type-object variant resolves a constructor for the same arguments, `T(args...)` dispatches by variant tag to construct the matching class value and returns `variant[A, B]`; if any member constructor does not match, compilation fails.

Same-named variables assigned different types across branches do not merge automatically. Declare variant storage explicitly at or before the first write or branch split:

```python
if cond:
    value: A | B = A()
else:
    value = B()

value2: variant[tuple[A, int64], tuple[B, int64]]
if cond:
    value2 = (A(), 1)
else:
    value2 = (B(), 2)
```

In a complete `if`/`elif`/`else` or a `match` with `case _`, explicitly declaring `variant[...]`, `optional[...]`, or storage-context `A | B` at the first write in a branch allows subsequent branches writing to the same name to share that outer storage with automatic boxing. Without an explicit declaration, `value = A()` / `value = B()` follows ordinary variable redefinition and assignment rules and never infers `variant[A, B]`. Without an explicit `type[...]` context, `DogAlias = Dog` remains a compile-time class alias.

In the full first-class type design, types of variables, functions, and classes are either inferred by the compiler or explicitly declared:
- **Concrete type known at compile time** -> static type, e.g., `type[int64]`, `type[Dog]`.
- **Multiple possible types in one storage slot** -> explicit `variant[...]` or storage-context `A | B`.

```python
if condition:
    T: variant[type[Dog], type[Cat]] = Dog
else:
    T = Cat
obj = T()             # obj has type variant[Dog, Cat]
```

`T(args...)` on an explicit type-object variant returns `variant[Dog, Cat]`. Automatic branch union inference has been removed from the current roadmap; if ever reconsidered, it would be an explicit opt-in rule rather than merging arbitrary branch types by default.

---

## 6. Control Flow

### 6.1 Conditional Statements

```python
if x > 0:
    print("positive")
elif x < 0:
    print("negative")
else:
    print("zero")
```

Conditional expression:

```python
y = x if x > 0 else -x          # ternary expression
```

### 6.2 Loops

```python
# while loop
while condition:
    do_something()
    if should_stop:
        break                     # exit loop
    if should_skip:
        continue                  # next iteration

# for loop (iterating over an iterable)
for item in lst:
    print(item)

# With index
for i, item in enumerate(lst):
    print(i, item)

# Ranges
for i in range(0, 10):            # 0..9
    print(i)

for i in range(10):               # 0..9 (starts at 0)
    print(i)

for i in range(0, 10, 2):         # step 2: 0, 2, 4, 6, 8
    print(i)
```

The current implementation supports `range(...)`, `list`, `array`, `dict` (keys, `.values()`, `.items()`, plus direct `for key, value in dict.items()` on views and iterators), `set`, and `tuple` in both `for` and `enumerate(...)`. Whenever a non-`enumerate` built-in loop yields a static `tuple[...]`, the target list may destructure by matching arity (for example, `for a, b in list_of_pairs:`, `for a, b in array_of_pairs:`, `for a, b in dict_values_of_pairs:`, or their saved iterators); `enumerate(...)` is not expanded to `for i, a, b`. List loops lower in MIR to index loops via `cy_list_len`/`cy_list_get_ref`; dict/set loops use `cy_dict_len`/`cy_dict_key_ref`/`cy_dict_value_ref` or `cy_set_len`/`cy_set_elem_ref`; fixed-array loops use compile-time length and GEP; tuple loops unroll statically per element (typing the loop variable as the element type for homogeneous tuples or `variant[...]` for heterogeneous tuples).

Any `class`/`ref`/`cref` object statically providing `__len__(self) -> int64` and `__getitem__(self, index: int64) -> T` also satisfies the sequence protocol (`vref[T]` requires `T` to declare those operations as instance `@interface` slots). `len(obj)` calls `__len__`, `obj[i]` calls `__getitem__`, and `for`/`enumerate` lower to an `i = 0..len(obj)-1` index loop calling `__getitem__` (supporting tuple destructuring when `__getitem__` returns `tuple[...]`). If `__getitem__` returns `ref[T]` or `cref[T]`, ordinary reads, `for`/`enumerate`, and membership automatically read the underlying `T`; a `ref[T]`-returning `obj[i]` also acts as a writable lvalue for `obj[i] = value` and `ref(obj[i])`, whereas `cref[T]` is read-only. If a non-read-only object provides `__setitem__(self, index, value)` (where `index` may be `int64` or `slice`), `obj[i] = value` prefers `__setitem__` (enabling custom slice writes like `obj[1:3] = value`); `cref` receivers still forbid `__setitem__`. `value in obj` / `value not in obj` also support the sequence protocol via a linear scan from `0` to `len(obj)-1` comparing with `==` and short-circuiting on first match. Sequence protocol calls preserve exception propagation (including through `vref` wrappers). The index produced by `enumerate(...)` has type `int64`.

Any `class`/`ref`/`cref`/`vref` object statically providing `__iter__(self) -> IteratorType` and `__next__(self) -> T` satisfies the iterator protocol: `for item in obj` calls `__iter__` once and repeatedly calls `__next__` (supporting tuple destructuring when `__next__` returns `tuple[...]`), ending the loop on `StopIteration` and propagating other built-in exceptions to enclosing `try`/`except`. `enumerate(iterator)` and explicit `iter(obj)` are also supported. Explicit `iter(...)` on built-in `list`, `array`, `tuple`, `dict` (keys, `.values()`, `.items()`), and `set` returns lightweight saveable built-in iterators usable with `for`/`enumerate`, while direct `for`/`enumerate` on those containers uses simpler specialized lowering. If a type implements both the sequence protocol and the iterator protocol, the sequence protocol currently takes precedence.

### 6.5 `match`/`case`

```python
match value:
    case int64 as n:
        print("int", n)
    case "ready" if is_ready():
        print("literal")
    case _:
        print("fallback")
```

The current implementation supports phase-1 lowering for statement-level `match expr:`. `expr` is evaluated exactly once: if the subject is an addressable lvalue, MIR reuses its address directly; otherwise the value is saved in a compiler temporary slot. Cases are tested in source order and the first matching branch runs; if no case matches and there is no `case _`, nothing runs. Supported patterns include:

- `case literal:`: integer, float, string, bool, and `None` literals, equivalent to `subject == literal`.
- `case TypeName:` / `case A | B:`: equivalent to `isinstance(subject, TypeName)`, checking runtime tags on `variant[...]` subjects.
- `case _:`: wildcard matching all remaining cases.
- `case (p1, p2, ...):`: tuple destructuring pattern; subject must be a tuple of matching arity or a `variant[...]` with an arity-matching tuple member. Single-element tuple patterns use `case (p,):`. Element sub-patterns support `_`, literals, type patterns, `as name` bindings, and nested tuple patterns (e.g., `case (int64 as a, (int64 as b, int64 as c) as pair):`). One variable-length rest element is supported: `case (head, *_, tail):` checks prefix/suffix only, while `case (head, *middle, tail):` binds the middle slice as a function-scoped tuple value (with type `tuple[]` if empty). On a `variant[...]` subject, a rest pattern requires exactly one tuple member to satisfy the minimum arity so `*name` has a unique static tuple type. Whole-tuple binding (`case (int64, int64) as pair:`) and nested tuple `as name` bindings are also supported and bind into the enclosing function scope.
- `case ClassName(field as name, other: Type as value):`: named-field class destructuring pattern. The subject must be a `ClassName` value, derived class value, `ref`/`cref`/`vref` of `ClassName` or derived, or a `variant[...]` with a unique class-value member assignable to `ClassName`. `ref`/`cref` subjects check nominal subtyping on the inner type and read fields from the pointee address; `vref` subjects check against the annotated surface and read fields from the `vref` object pointer. Named field patterns access fields by name independently of layout order and support `_`, literals, type patterns, tuple patterns, nested class patterns, and `as name` bindings. Because pattern bindings belong to function scope, class-value field bindings and whole-object bindings (`case Box(value as v) as box:`) copy into independent owned function-scoped slots governed by dynamic RAII cleanup rather than creating non-owning address aliases. Base-class patterns applied to derived objects see only the base field prefix without creating independent subobject slices.
- `case ClassName(p1, p2, ...):`: positional-field class destructuring pattern, mapping elements in class layout order (base fields first, derived fields after). Positional and named fields may be mixed (`case Point(int64 as x, y: int64 as y):`) as long as named fields do not duplicate positional fields and positional count does not exceed the pattern class's field count. On a `vref[Base]` subject, `case Child(...)` checks the runtime actual type ID in the vtable first and only destructures `Child` fields when the runtime object is actually a `Child`.

All `match` pattern bindings (`case TypeName as name:`, `case A | B as name:`, `case _ as name:`, `case literal as name:`, tuple/rest destructuring, and class field/whole bindings) uniformly belong to the enclosing **function scope**, with no case-local block-scope exception. Consequently, bindings with the same name across different cases must have compatible types (unless explicitly declared as an outer `variant[...]` / `A | B` for automatic boxing), and readability after `match` is governed uniformly by definite assignment analysis (readable whenever every fallthrough path assigns or binds the name). For `variant[...]`, class values, and other resource-owning types, pattern bindings store an independent owned copy in function-scoped storage managed by the dynamic cleanup stack—retiring any prior value cleanly on loop re-entry or overwrite, and remaining safe even if the match subject is a temporary expression or a `variant` that is later reassigned. To mutate an addressable matched object in place, operate on the implicitly narrowed subject name inside the case body (e.g., `match box: case Box: box.bump()`). If `TypeName` is a soft interface or hard `Protocol` and a proper subset of a variant's members satisfy it, `name` binds to the narrowed subset `variant[...]`. `case A | B as name:` binds the matched subject with its original static type (which can be refined further inside the body with `isinstance`, `match`, or type bindings).

Guards (`case pattern if guard:`) are evaluated only after the pattern matches and its pattern bindings are written, so guards may reference newly bound names (for example, `case int64 as n if n > 0:`). If the guard evaluates to `False`, the case body is skipped, subsequent cases are tried, and the unmatched guarded case does not satisfy definite assignment for subsequent reads; guards with side effects or exceptions never run when the pattern itself does not match. `match` participates in definite assignment analysis: only assignments (including pattern bindings) performed along every fallthrough path propagate after `match`, and cases terminating in `return`/`raise`/`break`/`continue` are excluded from the merge. Without a provably exhaustive `case _`, an implicit no-match fallthrough path is retained; if all statically reachable cases terminate and a provably exhaustive `case _` exists, code after `match` is unreachable. Non-lvalue temporary match subjects are automatically destroyed when `match` exits (or on early control-flow exit from `match`). On a static tuple subject, cases with mismatched tuple arity are statically unreachable and skipped by HIR and MIR (rest patterns check minimum arity); `variant[...]` subjects are not skipped because matching depends on the runtime tag. Phase-1 case-local implicit type narrowing is supported for named subjects (`match value:`), pure attribute chains (`match name.field.field:`), stable subscripts (`match stable_expr[index_expr]:` where base and index consist of names, attribute chains, subscript chains, or int/str/bool/`None` literals), and structurally identical re-written expressions (`match choose(): case int64: return choose() + 1` reuses the saved match subject slot without calling `choose()` a second time); this implicit narrowing remains local to the case body.

Coverage analysis does not assume a guarded wildcard case always matches. It currently proves boolean results only for boolean literals and `not`/`and`/`or` on normal returns, plus adjacent binding-free complementary guards reading the same boolean declaration; it never executes guards at compile time or elides runtime guard evaluation. Names (including `const`), arithmetic expressions, and function calls not provable by those rules are conservatively treated as unknown. MIR's boolean-pattern exhaustiveness check applies the same guard rules.

---

## 7. Exception Handling

### 7.1 Syntax

```
try:
    pass
except ExcType as e:
    pass
except:
    pass
finally:
    pass
```

- `try ... except ... finally` follows a Python-like control-flow model: `except` clauses match exception types in source order, and `finally` executes on normal exit, exception propagation, `return`, `break`, or `continue`.
- Bare `except:` is equivalent to `except BaseException:`, catching all built-in exceptions and user exceptions inheriting from `BaseException` without binding an exception object.
- `raise expr` raises an exception; `expr` must be a built-in exception, an exception constructor expression, or a user exception object/class constructor inheriting from `BaseException`. Types not inheriting from `BaseException` cannot be used in `raise` or `except`.
- Built-in exception types: `BaseException`, `Exception`, `TypeError`, `ValueError`, `RuntimeError`, `StopIteration`.
- `StopIteration` is a special exception; see §7.3.

```python
def div(a: int64, b: int64) -> int64:
    if b == 0:
        raise ValueError("division by zero")
    return a // b

try:
    result = div(10, 0)
except ValueError as e:
    print("error:", e)
```

The parser and lowering support `except`, bare `except:`, and `finally` (user syntax uses `except` only). Every `try` requires at least one `except` or `finally` clause. An unhandled exception in `try`/`finally` is not swallowed: after `finally` completes normally, it continues propagating to the enclosing `try`, caller, or entry trap. The `BaseException` inheritance constraint is enforced: user exception classes must inherit directly or indirectly from `BaseException`, `Exception`, another built-in exception, or a user exception subclass to be used in `raise` or `except`, and `except Exception` / `except BaseException` catch matching user exception subclasses along the inheritance chain.

### 7.2 Built-in Exception Hierarchy

```
BaseException           # Root of all exceptions
├── Exception           # Base class for regular exceptions
│   ├── TypeError       # Type error
│   ├── ValueError      # Value error
│   └── RuntimeError    # Runtime error
└── StopIteration       # Special: for-loop termination signal
```

### 7.3 `StopIteration` — Loop Termination

`StopIteration` is a special exception:

- **Raised inside a `for` loop body**: the compiler lowers it to loop `break` without entering `except`.
- **Raised outside a `for` loop**: treated as a normal exception catchable by `except`.

```python
# Inside a for loop: equivalent to break
for item in range(10):
    if item > 5:
        raise StopIteration      # lowered by compiler to break

# Outside a loop: normal exception
def generator():
    raise StopIteration          # catchable by enclosing except

try:
    generator()
except StopIteration:
    print("iteration done")
```

> This matches Python's `StopIteration` semantics, where `for` loops implicitly treat it as an iteration termination signal.

`raise StopIteration` / `raise StopIteration()` inside a `for` loop body lowers statically to `break` across `range`, `list`, `array`, `tuple`, and general `for` lowering. Outside `for` loops, `raise BuiltinException` / `raise BuiltinException()` / `raise BuiltinException("message")` can be caught by `try`/`except`, propagating the optional `str` message across regular functions, regular methods, `vref` dynamic methods, and iterator-protocol calls. Phase-1 user exception objects support `raise MyError(args...)` (and `raise MyError` if default-constructible), `raise ref_to_error` (for `ref[MyError]`), and `raise error_value` (for `MyError` or `cref[MyError]`), all requiring `MyError` to inherit from `BaseException`. The `ref` form transfers payload ownership to the exception system (subsequent `del` on that ref name is rejected by definite-deletion analysis); a named local class-value `raise err` moves the local into the payload and cancels its local RAII cleanup to prevent double destruction; non-name lvalues (fields, container elements), `cref[MyError]`, and non-lvalue expressions heap-copy into the payload while keeping the source's normal cleanup. Lowering constructs, moves, or copies `MyError` onto the heap, records its class type ID in the exception state, and stores the erased pointer in `ExceptionState.payload`. `except MyError as e` matches by class type ID and inheritance chain and binds `e` as `ref[MyError]` (allowing `e.field` or `e().field`); `except Exception` and `except BaseException` catch user exception subclasses. For backward compatibility, `e.payload` remains readable as `uref` for manual `unsafe_cast`. Inside an `except` body, bare `raise` rethrows the active caught exception, and `raise e` rethrows the exception state bound to `e` without prematurely freeing a user exception payload. Plain `ExceptionRecord` values may also be rethrown (`copy = e; raise copy` or via a helper), restoring `type_id`, `message`, and `payload` into the active exception state without prematurely freeing the active caught payload. Bare `raise` outside `except` is a compile-time error. Without an enclosing `try`/`except`, `raise` lowers to a runtime trap, and statements after `raise` in the same basic block are unreachable.

The legacy explicit exception model uses `flag + ExceptionObject`, where `ExceptionObject` carries three ABI fields: `type_id: int64`, `message: str`, and `payload: uref`:

- `raise` sets the exception flag and writes the exception type ID, `str` message (empty string if omitted), and payload into `ExceptionObject`.
- `except` clauses match in source order following class inheritance and §7.2's built-in hierarchy (`Exception` catches `TypeError`, `ValueError`, `RuntimeError`, and user `Exception` subclasses, but not `StopIteration`; `BaseException` catches all exceptions).
- `except BuiltinExc as e` binds `e` to a read-only `ExceptionRecord` value scoped to the `except` body; copying or passing it preserves `.message -> str`, `.type_id -> int64`, `.payload -> uref` (`None` for built-in exceptions), `raise record_value`, `type(record_value)`, and `isinstance(record_value, ExcType)`. It does not implicitly convert to `str` (read `e.message` explicitly). `except UserError as e` binds `e` as `ref[UserError]` while retaining read-only `.message`/`.type_id`/`.payload` compatibility views; user-defined fields of the same name take precedence over compatibility state fields. All `except` bindings support `type(e)` and `isinstance(e, ExcType)` based on the runtime type ID of the caught exception, even in base-class handlers (`except Exception as e` / `except BaseException as e`).
- In `main` or other entry points without a caller propagation channel, uncaught exceptions lower to a runtime trap.
- Ordinary user variables inside `try`/`except`/`finally` belong to the enclosing function scope: whether `try` exits normally or raises into a same-function `except`/`finally`, already-constructed user variables stay alive until overwritten or function exit; only compiler temporaries in the `try` block are cleaned up before entering `except`/`finally`, while an uncaught exception leaving the function drains all live function-local resources in reverse order.
- The `except E as e:` binding `e` stays scoped to that `except` block (released via `cy_end_catch` upon leaving `except`), whereas ordinary user variables defined inside `except` belong to the enclosing function scope and remain alive after leaving `except`; if `except` executes `return`, the active catch ends first and function-exit cleanup runs outside the EH region.
- Raising a new exception, bare `raise`, or `raise e` inside an `except` body dispatches to outer `try`/`except` (or traps if none exists) rather than being swallowed by the current handler. When a user class exception is consumed normally by `except` or the `except` body returns, its payload object's `__del__` (if any) runs and its heap storage is freed; raising a new exception inside `except` frees the old payload first; bare `raise`, `raise e`, and unhandled propagation keep the same payload alive.
- Ordinary user variables inside `finally` belong to the enclosing function scope. `finally` runs before normal exit, after a matched `except`, during unhandled exception propagation, and before `return`, `break`, or `continue` leaves the `try` statement. If `finally` itself executes `return`, `raise`, `break`, or `continue`, it overrides the pending control flow (Python-like), cleaning up and clearing any overridden propagating user exception payload first. Exceptions raised inside `finally` are not caught by the same `try`'s `except` clauses and propagate outward.
- Phase-1 unified exception-object ABI is in place: propagation carries an embedded `ExceptionObject` slot rather than scattering `type_id`, `message`, and `payload` as three top-level fields.

In the implementation, the transitional MIR layer uses `LegacyExplicitStateSlots(flag, object, type_id, message, payload)` for the legacy explicit state: `flag` and `object` are the physical top-level fields of `LegacyExplicitState`, while `type_id`/`message`/`payload` are compatibility logical slots GEP'd from the embedded `ExceptionObject` (`{flag: int64, object: {type_id: int64, message: str, payload: uref}}`). Functions/methods remaining on the legacy explicit boundary take a hidden `LegacyExplicitState*` parameter and check `flag` after calls; legacy `vref[T]` dynamic calls forward the same hidden state pointer through vtable wrappers.

Boundaries intentionally retained in phase 1:

- The hidden exception ABI is retained only as a transitional legacy boundary; the main path for regular functions, regular class methods, constructors, and dynamic calls has moved to zero-cost EH. `__del__` uses **Python-style non-throwing semantics**: HIR no longer restricts what expressions or statements may appear inside `__del__` (`print`, arbitrary helpers, local objects with cleanup, runtime callables/`vref`, explicit `del`, `try`/`except`/`finally`, and `raise` are all permitted). If an uncaught exception escapes `__del__`, the compiler catches it at the `ClassName.__del__` exit boundary, writes a CPython-style report to `stderr` (`Exception ignored in: ClassName.__del__\nExcType: message\n`, omitting `: ` when the message is empty), frees any user exception payload, and returns normally—never propagating out of `__del__` and never triggering C++-style `terminate` during active unwinding. All callers (local scopes, containers, aggregates, closures, dynamic cleanup stacks, `del`, `__cy_module_fini`) therefore treat `__del__` as non-throwing so remaining destructors and any outer exception proceed normally. Support/runtime extern calls continue to use their regular call ABI.
- User exception propagation supports `BaseException`-derived class constructors, default-constructible class names, `ref[ExceptionSubclass]`, and exception class values; `except MyError as e` binds `ref[MyError]` and supports `raise e`. Moving a named destructible exception value transfers ownership to the payload, while non-name lvalues, `cref`, and non-lvalue expressions heap-copy into the payload without double-cleaning the source.
- User exception payloads are heap-allocated on `raise MyError(...)`, preserved across propagation and rethrows, and freed upon consumption by `except` or final uncaught trap.
- Future evolution may upgrade `ExceptionState.object` from an embedded `ExceptionObject` value to a unified heap exception object pointer and upgrade `except as e` from the compatibility `ExceptionRecord` view to a full exception object binding.

---

## 8. Module System

### 8.1 Imports

```python
import math                   # import whole module; access via math.sqrt
import math as m              # module alias
from math import sqrt, sin    # import specific names
from math import *            # import all public names (not recommended)
```

Imports may appear anywhere in a module's top-level declarations section. Only declarations (`import`, `class`, `enum`, `function`, `const`, module globals, and type aliases) are permitted at module top level—top-level executable statements are not allowed. If a module defines an entry `main`, it may appear at most once and must be the very last declaration in the file (no declarations or imports may follow `main`).

Non-`const` top-level variables in the current module—and imported globals referenced by imported functions lowered into the current executable—receive dedicated runtime storage. The entry `main()` invokes `__cy_module_init()` before executing user statements in `main()`. Imported modules' `main()` functions are never executed.

Module globals support primitives, references, container handles, and class values. A class-value global (e.g., `g: Box = Box(1)`) is constructed in place on its global storage inside `__cy_module_init()` (calling `__assign__` if initialized from another class value and `__assign__` is defined, or copying otherwise). Before `main()` returns normally, local RAII objects are destroyed first and then `__cy_module_fini()` destroys class-value globals with `__del__` in reverse initialization order. If a built-in exception is raised during global initialization, `__cy_module_init()` destroys already-initialized class-value globals in reverse order (skipping the partially initialized current global) and takes the uncaught exception trap path.

In the compiler artifact pipeline, `--dependency-source-imports` automatically generates interface ABI sidecars for the non-built-in import graph reachable from the entry file and feeds them into `type[Interface]` static/constructor witness collection and `vref` witness collection. `run` and `ir` consume sidecars without linking separate import objects, whereas `build --dependency-source-imports` supports phase-1 import-graph object splitting: the main module lowers imported dependency top-level functions, class methods, and global storage to external declarations, compiles each dependency source to an independent object + sidecar, links them natively, exports public functions/overloads/constructors/methods/globals under module-qualified ABI symbols, and runs dependency module lifecycle via module-qualified global ctors/dtors. Constructor witnesses materialize only actual/result indices representable in the main module's result `variant[...]`; unrepresentable sidecar actuals are validated without expanding the main module's constructor table. Result layout metadata materializes from linkable sidecars into `__cy_type_object_result_layouts` as the size/align/drop index for owned-erased constructor calls, and v3 `vref` witness descriptors `{target_key_hash, actual_type_id, slots, clean_slots, vtable_handle}` materialize into `__cy_vref_witness_lookup_entries` whenever the sidecar exposes externally linkable vtable handles or slot pointers. Owned-erased paths such as `vref[Interface](T(args...))` can thus consume hidden actuals across object boundaries, while unknown concrete by-value storage/ownership ABI for plain `type[Interface]()` remains future work.

Top-level import statements may carry decorators:

```python
@decorator
from math import sqrt, sin

@decorator
from math import *

@decorator
import math
```

Syntactically, a decorator hands the import statement to its registered decorator handler. HIR preserves decorator names and call-argument metadata, and import selection consumes the built-in decorator handler registry. Currently the only built-in import decorator is parameterless `@overload` (`@overload` and empty-call `@overload()` are equivalent; repeating `@overload` on the same import is idempotent). Passing non-empty arguments to `@overload(...)`, using an unknown import decorator, applying a decorator that does not support import targets, or combining distinct import decorators all fail at compile time.

Function and class syntax also preserve decorator metadata and validate against the same built-in decorator handler registry. Only built-in language decorators have defined semantics:
- `@overload`: valid on imports, module functions, and class methods (rejected on local functions). On imports it sets binding mode to `append`, selects only functions, and rejects namespace imports; on functions/methods it sets binding mode to `append` instead of `replace`.
- `@const`: valid only on class methods; marks the method callable on `cref` receivers and enforces read-only `self` checks inside the body.
- `@staticmethod`: valid only on class methods; removes the leading `self` parameter from the method ABI and enables unbound calls via `obj.method(...)`, `ClassName.method(...)`, statically known `type[Class]` values, and runtime static witness dispatch on soft/hard `type[Interface]` values satisfying `@staticmethod @interface + ...`. Ordinary `@staticmethod` may still have method-level generics and monomorphize at call sites.
- `@interface`: valid on module functions and class methods; marks the function/method as a closed interface ABI whose parameter and return annotations are exact ABI types rather than constraints. Module-level `@interface` functions must have a body, enforce closed ABI on direct calls, do not enter instance vtables, and are not FFI export markers; signature-only `@interface ...` is valid only on class interface members. Instance `@interface` methods enter `vref[T]`'s vtable surface and must declare `self`; receiverless closed interface members must write `@staticmethod @interface`. `@const @interface` remains an instance slot with read-only receiver checks; `@staticmethod @interface` is a closed static interface member excluded from the instance vtable. Lifecycle methods (`__init__`, `__del__`) cannot be marked `@interface`. `@interface` accepts no arguments (even empty `@interface()` is rejected), forbids generics, `*args`/`**kwargs`, missing return annotations, and open signatures, and may combine with `@overload`, `@const`, and `@staticmethod`.

Built-in function/class decorators accept no arguments (empty-call syntax is not equivalent to a bare marker), and no class-decorator target handlers exist yet. Decorator combinations and conflicts are governed by handler metadata (for example, `@const` and `@staticmethod` cannot be combined). Unknown decorators, misusing `@const`/`@staticmethod`/`@interface` on local functions, misusing `@const`/`@staticmethod` on module functions, or applying function decorators to classes all fail during name resolution. Full user macros/decorators are left for future work and must extend the decorator handler registry rather than letting unknown decorators pass silently.

### 8.2 Visibility / Exports

- All top-level declarations are public by default.
- Names starting with `_` are module-private.

```python
# math.cy module
PI: const[float64] = 3.14159            # public compile-time constant
_INTERNAL: const[int64] = 42            # private compile-time constant

def sqrt(x: float64) -> float64:
    # ...
```

### 8.3 Module File Layout

```
./
  main.cy                     # entry point
  math.cy                     # module math
  utils/
    __init__.cy               # package initializer
    string_utils.cy           # submodule
```

Dotted module names resolve to files as follows: `import utils` checks `utils.cy` first and falls back to `utils/__init__.cy`; `from utils.string_utils import name` resolves to `utils/string_utils.cy`. Inside an imported module, `__name__` is set to its dotted module name (e.g., `utils` or `utils.string_utils`).

### 8.4 Entry Points

Cy uses an explicit entry function `def main() -> int64:` (Python-style top-level executable script statements are not supported):

```python
# my_module.cy
def run():
    print("Hello, World!")

def main() -> int64:
    if __name__ == "__main__":
        run()
    return 0
```

Entry-point and module-layout rules:
- **Explicit `main` only**: Only declarations (`import`, `class`, `enum`, `function`, `const`, module globals, type aliases) are allowed at module top level; top-level executable statements such as top-level `if __name__ == "__main__":`, bare calls, or top-level `return` are rejected.
- **`main` must appear at the very end of the file**: A module may define `main` at most once, and it must be the last top-level declaration in the file—no `import`, function, class, constant, or module global declaration may appear after `main`.
- **Runtime `__name__`**: The entry module still receives `__name__ = "__main__"`, while imported modules receive their dotted module name. Functions such as `main()` may check `if __name__ == "__main__":` as an ordinary conditional statement. An imported module's `main()` is never executed as the program entry point.
- **Top-level variables**: Top-level `NAME = expr` is always interpreted as a module global declaration; to mutate an existing global at runtime, use `global NAME` inside a function body.

---

## 9. Complete Example

This example follows the module structure rules: all imports, classes, functions, constants, and module global declarations appear first, with the explicit `main` entry function at the very end of the file.

```python
# ============================================
# Example: A simple dynamic array in Cy
# ============================================

class Vec[T]:
    def __init__(self):
        self.data: ref[T] = None
        self.len: int64 = 0
        self.cap: int64 = 0

    def __del__(self):
        if self.data != None:
            dealloc(self.data)
            self.data = None

    def push(self, value: T):
        if self.len >= self.cap:
            self._grow()
        self.data[self.len] = value
        self.len = self.len + 1

    def _grow(self):
        new_cap = 4 if self.cap == 0 else self.cap * 2
        new_data: ref[T] = alloc(T, new_cap)
        for i in range(self.len):
            new_data[i] = self.data[i]
        if self.data != None:
            dealloc(self.data)
        self.data = new_data
        self.cap = new_cap

    def __getitem__(self, idx: int64) -> ref[T]:
        return ref(self.data[idx])

    def __len__(self) -> int64:
        return self.len

# === Duck typing example ===
def twice(x):
    return x + x

# === Collection types example ===
def use_collections():
    # List
    lst: list[int64] = [1, 2, 3]
    lst.append(4)

    # Dictionary
    d: dict[str, int64] = {"a": 1, "b": 2}
    d["c"] = 3

    # Set
    s: set[int64] = {1, 2, 3, 3}   # {1, 2, 3}

    # Tuple
    t: tuple[int64, str] = (42, "answer")

    # Fixed-size array (compile-time length)
    SIZE: const[int64] = 4
    arr: array[float64, SIZE] = array[float64, SIZE]()  # default-initialized
    arr2 = array[float64, ...]([1.0, 2.0])              # ilist, N inferred as 2
    arr[0] = 3.14

# === Variant polymorphism example ===
class Dog:
    def speak(self) -> str:
        return "Woof!"

class Cat:
    def speak(self) -> str:
        return "Meow!"

def make_sound(animal: variant[Dog, Cat]):
    # Explicit variant: static closed dispatch by tag
    print(animal.speak())

# === Union constraint example ===
def safe_trunc_div[T: int64 | float64](a: T, b: T) -> T:
    if b == 0:
        return T()             # zero value
    return a // b              # truncating division returning T (/ on ints returns float)

# === Entry point (must appear at the end of the file) ===
def main() -> int64:
    v = Vec[int64]()
    v.push(10)
    v.push(20)
    v.push(30)

    for val in v:
        print(val)              # 10, 20, 30

    print(v[0])                 # 10
    print(len(v))               # 3

    r: ref[int64] = ref(v[0])   # take ref
    r() = 99                    # dereference write
    print(v[0])                 # 99

    print(twice(5))             # 10
    print(twice("ha"))          # "haha"
    print(twice([1, 2]))        # [1, 2, 1, 2]

    use_collections()

    make_sound(variant[Dog, Cat](Dog()))  # "Woof!"
    make_sound(variant[Dog, Cat](Cat()))  # "Meow!"
    make_sound(variant[Dog, Cat](Dog()))  # "Woof!"
    return 0
```

---

## 10. Open Questions for Future Discussion

1. **Concurrency model**: Not yet covered; left for future design.
2. **Class/interface extensions**: Class-as-interface is now the primary design direction; the legacy `protocol Name:` syntax has been removed and unified into `class` surfaces. Associated-type declarations, defaults, explicit runtime bindings (`vref[Readable[Item = int64]]`), interface-only class layout rules, closed surfaces, and soft/hard `type[Interface]` static witness dispatch are now part of the semantics. Stabilizing vtable/witness surface keys to an exportable ABI level and completing type-erasure and reflection mechanisms remain future work.
