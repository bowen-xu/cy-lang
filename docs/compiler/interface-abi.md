> **Language**: **English** · [简体中文](interface-abi.zh-CN.md)

# `@interface` and Closed ABI Vtable Design Draft

This document is a design draft addressing the tension between two core goals of Cy:

- Ordinary type annotations retain constraint semantics, close to Python duck typing and C++ templates.
- `vref[T]` requires a stable, finite, ahead-of-time vtable ABI layout.

The resolution is to introduce the compile-time decorator `@interface` to explicitly enter closed ABI mode. Ordinary functions and methods remain constrained function templates; only explicit `@interface` declarations—and methods that override an existing interface slot—participate in the `vref` vtable surface. Ellipsis (`...`) alone does not implicitly declare an interface slot.

## Design Goals

- Preserve the language philosophy that ordinary type annotations act as constraints.
- Ensure `vref[T]` slot layouts do not depend on arbitrary call sites or whole-program instantiation results.
- Use `@interface` to explicitly express "declare a vtable slot / closed ABI instance".
- Allow concrete classes to implement interface slots with ordinary generic method templates, instantiated only when `vref[Interface](actual)` or a static call requires them.
- Clarify how `@interface` interacts with `Protocol`, `@overload`, `@const`, and `@staticmethod`.
- Report errors at clear boundaries: open signatures cannot enter a vtable, and a hard `Protocol` with missing implementations cannot be materialized as a concrete actual type.

## Settled Decisions

- The closed ABI marker is `@interface`.
- Parameter and return annotations on ordinary functions carry constraint semantics.
- The actual return ABI of an ordinary function is determined by the inferred type of the return expressions in its body; the return annotation only performs constraint checking.
- Parameter and return types on `@interface` declarations specify closed interface ABIs rather than constraints.
- `@interface` may be combined with `@staticmethod`; this declares a closed static interface member that does not enter the instance `vref` vtable.
- `@interface` cannot decorate generic functions; the decorated signature must be closed.

## Core Model

The same type annotation syntax in Cy can operate in two distinct modes.

### Constraint Mode

This is the default mode. Parameter annotations on ordinary functions and methods act as constraints:

```python
def say(x: Speaker) -> int64:
    return len(x.speak())
```

Here `x: Speaker` states that the argument must satisfy the `Speaker` constraint. It may be a subclass of `Speaker`, or in the future a structural satisfier. `say` is not a fixed-ABI function, but a constrained function template. When calling `say(Dog("cy"))`, the compiler generates a concrete instance akin to `say__Dog(x: Dog)`, and `x.speak()` inside the body resolves statically to `Dog.speak`.

The same applies to ordinary methods:

```python
class Cat:
    def format(self, x):
        return str(x)
```

`Cat.format` is a method template. It can be instantiated at an ordinary call site such as `cat.format(1)`, or instantiated against an interface slot signature when constructing a vtable wrapper.

### Closed ABI Mode

`@interface` explicitly enters closed ABI mode:

```python
class Formatter:
    @interface
    def format(self, x: Base) -> str:
        return "base"
```

In an `@interface` method, parameter and return annotations are no longer constraints—they specify fixed storage ABIs. `x: Base` means the slot ABI parameter is the closed storage/view representation of `Base`, not "any `Derived(Base)` may be passed by value into the same parameter".

To dynamically accept any object derived from `Base`, an explicit dynamic boundary must be written:

```python
class Formatter:
    @interface
    def format(self, x: vref[Base]) -> str:
        return x.to_str()
```

Callers must also construct the dynamic view explicitly:

```python
fmt.format(vref[Base](derived))
```

## Terminology

- **Constraint signature**: The signature of an ordinary `def`. Type annotations check and guide call-site instantiation rather than fixing a single ABI.
- **Interface ABI signature**: The signature declared with `@interface`. Type annotations here are interpreted as closed ABIs.
- **Closed signature**: A signature in which every user-visible parameter and return value has a definite storage ABI. Compiler-internal ABI parameters such as hidden exception state or erased receiver pointers do not count against the user signature.
- **Open signature**: A signature containing unannotated parameters, `*args` / `**kwargs`, unbound generic parameters, unbound associated types, constraint unions, or any other component whose ABI can only be determined at a call site.
- **Interface member**: A closed ABI member declared with `@interface`, either an instance member or a static member.
- **Interface slot**: A vtable entry formed by an instance interface member.
- **Witness/vtable instance**: A vtable generated for a `(Actual, TargetSurface)` pair, such as `__cy_vtable_Cat_as_Speaker`.

## `@interface` Syntax

`@interface` is a built-in language decorator, not a runtime decorator.

```python
class Speaker(Protocol):
    @interface
    def speak(self) -> str: ...
```

`@interface` has two forms.

The first is a signature-only declaration:

```python
class Speaker(Protocol):
    @interface
    def speak(self) -> str: ...
```

Here `...` means "do not define a new function body". The declaration only establishes a closed ABI interface member or requirement. If it is an instance method, it forms an instance vtable slot; its implementation comes from instantiating a same-named ordinary method template on the actual class under that slot signature, or from an inherited default implementation. In other words, `@interface + ...` specifies how to instantiate an existing function rather than defining a new executable function.

Direct calls obey the same rule: if the actual object type does not provide a concrete override, `obj.method()` cannot invoke an inherited `@interface + ...` declaration as an executable function and must fail during semantic analysis. Only when explicitly crossing into the dynamic boundary via `vref[Interface](obj).method()` does a missing soft interface implementation route to an unimplemented trap slot; a missing hard `Protocol` implementation still fails at the materialization boundary.

The second form is a default implementation:

```python
class Named:
    @interface
    def name(self) -> str:
        return "<unnamed>"
```

Because `...` is not used, this simultaneously defines a closed ABI method implementation and places its signature on the interface surface. When an actual class does not override it, the vtable slot can point to a wrapper around this default implementation.

Proposed rules:

- `@interface` takes no arguments.
- `@interface` can be applied to class instance methods and `@staticmethod`.
- A module-level `@interface` function denotes a fixed-ABI module function: parameter and return annotations are interpreted as closed ABIs, and direct calls are checked against those closed ABIs; it does not enter any instance vtable surface and is not an FFI export marker. If a module interface function escapes into a runtime `callable[...]`, it reuses the current stable interface callable ABI boundary: `callable[[vref[Box]], R]` and closed `variant[...]` are supported, whereas by-value class callable parameters/returns and `ref[Class]` / `cref[Class]` class view callable parameters/returns are rejected during semantic analysis.
- `@interface` cannot be used as a class decorator.
- `@interface` cannot be used on local functions unless explicit runtime ABI function value semantics are introduced in the future.
- An instance `@interface` method must declare a `self` receiver; a receiverless closed member must explicitly use `@staticmethod @interface`.
- `@interface` may be combined with `@overload`.
- `@interface` may be combined with `@const`; receiver constness is part of the slot key.
- `@interface` may be combined with `@staticmethod`; static methods do not bind a receiver, so they form static interface members rather than instance vtable slots.
- `@interface` cannot be used on `__init__` or `__del__`; lifecycle hooks do not enter the interface ABI surface.
- `@interface` cannot decorate generic or variadic functions: the decorated function cannot have method-level generic parameters, `*args` / `**kwargs`, unannotated parameters, missing return annotations, or other open signature components. This rule also applies to `@staticmethod @interface` and module-level `@interface` functions, since they are closed ABI members as well. An `@interface` declaration may reference class/interface-level generic parameters or associated types, provided the corresponding `vref[Target]` / interface target binds them to closed types first.
- Default parameter values are permitted in closed `@interface` signatures, provided each default value is assignable to its closed parameter type. If a parameter type references a class associated type or class/interface generic parameter, the compiler first substitutes target/default bindings to produce the keyed closed surface and then checks default values against the substituted types; for example, `vref[Readable[Item = str]]` checks `x: Item = 41` as `x: str = 41` and rejects it. Default values are not part of the slot key and do not alter the vtable ABI; they only govern call-site argument filling. If an actual ordinary method declares extra parameters beyond the slot signature, all extra parameters must have closed annotations and default values in order to satisfy that slot.

Decorator order does not affect semantics. Combinations of `@interface` with `@overload`, `@staticmethod`, and `@const` are resolved by decorator capability rather than syntactic order. For example:

```python
class Reader:
    @interface
    @overload
    def read(self, n: int64) -> str: ...
```

is equivalent to:

```python
class Reader:
    @overload
    @interface
    def read(self, n: int64) -> str: ...
```

## Ellipsis and `@interface`

An ellipsis method by itself does not implicitly declare an interface slot:

```python
class Speaker:
    def speak(self) -> str: ...
```

The declaration above is merely an ordinary bodyless method declaration; it does not enter the `vref[Speaker]` surface and produces no vtable slot. All ordinary methods remain generic method templates, and ellipsis does not change that.

Only when combined with `@interface` does ellipsis declare a closed ABI interface slot:

```python
class Speaker:
    @interface
    def speak(self) -> str: ...
```

Here `...` neither represents an empty function nor defines a new function implementation. Instead, it means:

- `@interface` declares a closed ABI slot.
- The slot has a closed ABI.
- The declaring class itself provides no concrete implementation.
- During vtable population, the compiler searches the actual class for a same-named ordinary method template and instantiates it against the slot signature.
- For a soft interface with a missing implementation, the vtable slot points to an unimplemented trap stub.
- For a hard `Protocol` with a missing implementation, materializing the actual type produces a compile-time error.

Consequently, every non-`self` parameter and the return type of `@interface + ...` must be closed. Because `@interface` enters closed ABI mode, a bare `Base` in such a signature means closed `Base` ABI rather than a constraint.

```python
class Formatter:
    @interface
    def format(self, x: Base) -> str: ...
```

Here `x` is a closed `Base` parameter. To express "dynamically accept any object derived from `Base`", write:

```python
class Formatter:
    @interface
    def format(self, x: vref[Base]) -> str: ...
```

To express "form a separate interface for each concrete `T: Base`", use a generic interface:

```python
class Formatter[T: Base]:
    @interface
    def format(self, x: T) -> str: ...

f: vref[Formatter[Derived]] = vref[Formatter[Derived]](actual)
```

Here `T` must be bound in the target type `vref[Formatter[Derived]]` for the slot to be closed.

## Whether Ordinary Methods Enter the Vtable

To prevent conflicts between "all methods are generic templates" and fixed vtable layouts, ordinary methods never enter the vtable surface automatically.

```python
class Scored:
    def score(self) -> int64:
        return 0
```

`score` is an ordinary method template. Static calls `x.score()` can invoke it, but the `vref[Scored]` surface does not automatically include `score`.

To expose it as a `vref`-callable slot, annotate it explicitly:

```python
class Scored:
    @interface
    def score(self) -> int64:
        return 0
```

`Scored.score` is now also a default interface implementation. When an actual class does not override it, the vtable slot can point to a wrapper for this default implementation.

Exception: when a class method overrides an inherited interface slot, it does not need to repeat `@interface`:

```python
class Speaker:
    @interface
    def speak(self) -> str: ...

class Dog(Speaker):
    def speak(self) -> str:
        return "woof"
```

`Dog.speak` is an ordinary method template and does not directly enter the `vref[Dog]` surface, yet it can implement the inherited `Speaker.speak` slot. When constructing `vref[Speaker](dog)`, the compiler instantiates `Dog.speak` against `Speaker.speak`'s closed slot signature and fills the vtable.

Explicitly writing `@interface` on an implementing method is allowed to pin its ABI or improve diagnostics, but is not required:

```python
class Dog(Speaker):
    @interface
    def speak(self) -> str:
        return "woof"
```

## Relationship with `Protocol`

`Protocol` remains strictly a hard interface marker:

```python
class Speaker(Protocol):
    @interface
    def speak(self) -> str: ...
```

The rules for hard `Protocol` classes remain:

- May only declare `@interface + ...` requirements, associated type declarations/bindings, and other hard `Protocol` bases.
- No fields.
- No concrete method bodies.
- No default implementations.
- May be inherited by abstract classes, which do not need to fulfill every requirement immediately.
- Whenever a class is instantiated, allocated with `new` or placement new, or used as the actual concrete runtime type of `vref[ProtocolTarget](actual)`, it must satisfy all hard requirements.

Requirements inside a hard `Protocol` must explicitly write `@interface`:

```python
class Readable(Protocol):
    @interface
    def read(self) -> str: ...
```

## Soft Interfaces

An `@interface + ...` slot on an ordinary class forms a soft interface:

```python
class Drawable:
    @interface
    def draw(self) -> NoneType: ...

class Button:
    pass

d: vref[Drawable] = vref[Drawable](Button())
```

If `Button` lacks `draw`, constructing the `vref` succeeds, and the `draw` slot points to a trap stub.

If the target is a hard `Protocol`:

```python
class Drawable(Protocol):
    @interface
    def draw(self) -> NoneType: ...

class Button:
    pass

d: vref[Drawable] = vref[Drawable](Button())  # compile-time error
```

A hard target requires the actual type to implement every requirement.

A soft interface-only class may also declare required associated types:

```python
class Readable:
    type Item

    @interface
    def get(self) -> Item: ...
```

Such a `type Item` is neither a field nor a runtime member of a concrete storage class; it is a closed ABI parameter of the interface surface. It can enter a vtable only after the target type binds it:

```python
class Box(Readable):
    type Item = int64

    def get(self) -> int64:
        return 42

box = Box()
value = vref[Readable[Item = int64]](box).get()
```

`vref[Readable]` remains an open target unless `Item` has a default. An ordinary concrete class with fields or ordinary method implementations cannot declare an unbound `type Item`—it must write `type Item = ConcreteType`, otherwise an open associated type would leak into concrete storage or method lowering.

## Closed Signature Classification

Every interface slot signature must be closed. Phase 1 uses the following classification.

Closed types include:

- Primitives: `int64`, `float64`, `bool`, etc., as well as closed stdlib value classes such as `str` and `slice`.
- `NoneType`.
- Closed class value types: in interface ABI mode, `Base` denotes the fixed `Base` ABI.
- `ref[T]`, `cref[T]`, and `vref[T]`, where `T`'s target surface is determined.
- `variant[A, B, ...]` and `optional[T]`, when all members are closed.
- `list[T]`, `dict[K, V]`, `set[T]`, `tuple[...]`, and `array[T, N]`, when all element types are closed and `N` is a compile-time constant.
- `callable[[...], R]`, when the callable ABI itself has a defined lowering and all parameter and return types are closed. Currently, by-value class parameters/returns and `ref[Class]` / `cref[Class]` class view parameters/returns inside interface callable wrappers do not have a stable lowering; use `vref` or a closed `variant[...]` boundary instead.
- `type[Class]` or other type objects with a defined fixed runtime representation.
- Class/interface generic parameters or associated types, provided they are bound in the target type or have defaults that normalize to closed types.

Open types include:

- Unannotated parameters.
- `*args` / `**kwargs` variadic parameters.
- Method-level generic parameters, e.g., `def f[T](self, x: T) -> str: ...`, unless method generic slot expansion is defined in the future.
- Unbound class generic parameters.
- Unbound associated types.
- Constraint unions, such as `A | B` in constraint mode.
- Any container, tuple, callable, or variant containing an open type.

Encountering an open type in an `@interface` signature produces a compile-time error:

```python
class Bad(Protocol):
    @interface
    def f(self, x) -> str: ...
```

Example diagnostic:

```text
Interface method Bad.f has open parameter x; vtable slots require closed ABI signatures.
```

## Semantics of Bare Class Parameters

This is the single most important semantic shift introduced by `@interface`:

```python
class Base:
    pass

class Derived(Base):
    pass

class Formatter:
    @interface
    def format(self, x: Base) -> str: ...
```

Here `x: Base` is the closed `Base` ABI, not a constraint. It does not mean "any `Derived(Base)` can be passed by value into the same slot". Different derived classes may have different sizes, layouts, destructors, and copy/move rules, so they cannot share a single by-value vtable slot.

Phase 1 forbids implicit derived-to-base by-value slicing. Calling this slot requires an exact `Base` value, or an explicit closed boundary:

```python
class Formatter:
    @interface
    def format_ref(self, x: cref[Base]) -> str: ...

    @interface
    def format_dyn(self, x: vref[Base]) -> str: ...

    @interface
    def format_sum(self, x: variant[Base, Derived]) -> str: ...
```

When the user's intent is "any object derived from `Base`", `vref[Base]` is recommended:

```python
fmt.format_dyn(vref[Base](derived))
```

When the intent is "borrow a `Base` subobject view", `ref[Base]` or `cref[Base]` can be used, relying on the language's base pointer adjustment rules.

## Generic Interfaces

A generic interface turns a family of slots into a closed surface once instantiated with a concrete target:

```python
class Consumer[T](Protocol):
    @interface
    def consume(self, x: T) -> NoneType: ...
```

`Consumer` itself is not a valid `vref` target because `T` is unbound:

```python
vref[Consumer](x)        # error: open interface target
```

Once bound, it becomes a closed target:

```python
c: vref[Consumer[int64]] = vref[Consumer[int64]](sink)
c.consume(42)
```

Its slot ABI is then fixed as:

```text
consume(erased_self, int64, hidden_exc_state) -> NoneType
```

With an associated type:

```python
class Readable(Protocol):
    type Item
    @interface
    def read(self) -> Item: ...
```

`vref[Readable[Item = int64]]` is closed, whereas `vref[Readable]` is closed only if `Item` has a default value.

## Relationship with `@overload`

Interface overloads still require explicit `@overload`:

```python
class Formatter(Protocol):
    @interface
    def format(self, x: int64) -> str: ...

    @overload
    @interface
    def format(self, x: str) -> str: ...
```

This generates two slots:

```text
0: format(self, int64) -> str
1: format(self, str) -> str
```

Same-named interface overloads must be distinguishable by receiver kind and parameter types; differing only in return type is not a valid overload. The return type is still retained in the ABI signature for consistency checking, but cannot create a new slot on its own:

```python
class Bad(Protocol):
    @interface
    def value(self, x: int64) -> int64: ...

    @overload
    @interface
    def value(self, x: int64) -> str: ...  # error: return-only overload
```

An implementing class may provide two concrete overloads:

```python
class JsonFormatter:
    def format(self, x: int64) -> str:
        return str(x)

    @overload
    def format(self, x: str) -> str:
        return "\"" + x + "\""
```

Or satisfy multiple slots with a single ordinary generic method template:

```python
class AnyFormatter:
    def format(self, x):
        return str(x)
```

When constructing `vref[Formatter](AnyFormatter())`, the compiler attempts to instantiate `AnyFormatter.format` separately for each slot:

```text
slot 0 -> AnyFormatter.format__int64
slot 1 -> AnyFormatter.format__str
```

If instantiation fails for a slot:

- Soft target: the slot points to a trap stub (or emits an optional warning/diagnostic depending on policy).
- Hard `Protocol` target: compile-time error.

Hard `Protocol` targets must fail at compile time, while soft interfaces retain trap-stub semantics.

## Vtable Surface Computation

The instance surface of `vref[Target]` includes only instance interface ABI methods:

- Explicit `@interface + ...` signature-only declarations.
- Explicit `@interface` methods with a body (default interface implementations).
- Slots inherited from base surfaces.
- Concrete methods overriding inherited slots (without adding new slots).

Ordinary methods do not automatically enter the surface.
`@staticmethod @interface` declares a static interface member and does not enter the `vref[Target]` instance vtable surface.

Computation steps:

1. Normalize `Target`. If `Target` has generic parameters or associated types, substitute bindings/defaults from the target type first.
2. Verify that `Target`'s surface is closed; otherwise `vref[Target]` fails at compile time.
3. Linearize `Target`'s class hierarchy with bases before derived classes and direct bases in source order.
4. Traverse the interface ABI methods declared on each class.
5. Merge according to existing overload/override rules.
6. Same name and same closed signature overrides the inherited slot.
7. Same name, different closed signature, and `@overload` adds a new slot.
8. New interface methods declared on a derived class are appended after existing slots.

A slot key includes at least:

```text
(
  method_name,
  receiver_kind,       # mut/ref/cref/future const receiver
  closed_param_abi_types,
  closed_return_abi_type,
  generic_or_associated_type_bindings
)
```

Even though the language forbids return-only overloads, keeping the return type in the ABI key ensures consistency checks.

In Phase 1, the HIR semantic key uses a structured tuple rather than raw `repr(type)`:

```text
slot_key = (
  source_name,
  receiver_key,       # "ref" | "cref" | "static"
  param_type_keys,
  return_type_key,
)
```

`type_key` recursively encodes type constructors and child types, such as `("vref", key(T))`, `("tuple", (...))`, `("func", param_keys, return_key)`, `("constrained", name, sorted_assoc_bindings)`, and `("generic", name, type_arg_keys)`. Associated type bindings are sorted by name inside the key, so the ABI identity of targets such as `Readable[Item = int64, Error = str]` does not depend on binding order in source. HIR name resolution's interface overload checks and hard requirement matching share this exact structured key; codegen may still derive internal symbol names from it, but must never regress to identifying slots solely by method name or unnormalized `repr(type)`.

## Vtable Population

Construction:

```python
vref[Target](actual)
```

Compiler inputs:

- `TargetSurface`: the closed interface slots.
- `Actual`: the static actual class type of the `actual` expression.

Each slot is populated independently:

1. Look up candidates matching the slot name in `Actual`'s method set.
2. Attempt to instantiate candidate method templates using the slot's closed signature as the target ABI.
3. Select the best concrete implementation according to existing overload/override rules.
4. If a concrete implementation is found, generate a wrapper:

   ```text
   wrapper(erased_obj, slot_args..., hidden_exc_state):
       self = adjust/cast erased_obj to implementation receiver type
       return Actual.method__for_slot(self, slot_args..., hidden_exc_state)
   ```

5. If only a signature-only declaration or no implementation is found:
   - Soft target: point the slot to an ABI-complete unimplemented trap stub.
   - Hard `Protocol` target: report a compile-time error.

Slot instantiation pins an ordinary method's constraint signature to the slot's closed ABI. Parameters enter the wrapper with slot-type checking and any required storage coercion, and the return value is lowered according to the slot's closed return ABI. Thus, an ordinary method `def make(self) -> Animal: return Dog()` still infers `Dog` on static call paths, yet when used to implement `@interface def make(self) -> variant[Animal, Dog]: ...`, the generated slot instance returns `variant[Animal, Dog]` and boxes `Dog` into the exact `Dog` member. If the slot returns `variant[Animal, Cat]`, `Dog` cannot be sliced into the `Animal` member to satisfy the ABI: a hard `Protocol` reports a missing implementation, and a soft interface routes to a trap stub.

MIR/runtime ABI collection and codegen wrappers must consume the `(Actual, Slot)` implementation chosen during semantic analysis rather than re-guessing the actual method from ordinary signatures in the backend. Otherwise, an ordinary method's constraint return annotation could bypass the closed slot instance, causing the wrapper to invoke a function with a mismatched return ABI.

Note: implementing methods do not themselves need `@interface`. `@interface` is only used to declare a target surface or explicitly pin the ABI of a concrete default method.

## Structural `vref` Construction

This design naturally supports structural `vref` construction:

```python
class Speaker(Protocol):
    @interface
    def speak(self) -> str: ...

class Cat:
    def speak(self) -> str:
        return "meow"

speaker: vref[Speaker] = vref[Speaker](Cat())
```

`Cat` does not need to inherit from `Speaker`. `vref[Speaker](Cat())` acts as a witness generation site: the compiler checks and instantiates `Cat`'s corresponding methods against `Speaker`'s closed slots.

This is more explicit than `call_speaker(Cat())`:

```python
def call_speaker(x: vref[Speaker]) -> str:
    return x.speak()

call_speaker(vref[Speaker](Cat()))
```

An ordinary parameter `x: Speaker` remains a static constraint and does not implicitly box into a `vref`.

## Static Constraint Calls vs. `vref` Calls

Three call boundaries remain distinct:

```python
def call_duck(x):
    return x.speak()

def call_static(x: Speaker):
    return x.speak()

def call_dyn(x: vref[Speaker]):
    return x.speak()
```

- `call_duck`: pure duck typing, instantiated at the call site.
- `call_static`: constrained by `Speaker`, checked and monomorphized at the call site without a vtable.
- `call_dyn`: fixed `vref` ABI with runtime slot dispatch.

Whether `call_static(Cat())` is allowed depends on whether structural constraint satisfaction is enabled. Even when allowed, it remains static monomorphization and does not produce a `vref`.

`call_dyn(vref[Speaker](Cat()))` explicitly enters the dynamic boundary.

## Return Types

Return annotations on ordinary functions retain constraint/checking semantics. After instantiation, the actual return ABI is inferred from the return expressions in the body, while the return annotation verifies that the inferred return type satisfies the constraint:

```python
def make() -> Animal:
    return Dog()
```

On ordinary static call paths, this function can be instantiated to return `Dog`, with the compiler verifying that `Dog` satisfies `Animal`. `-> Animal` neither fixes the return ABI to exact `Animal` storage nor implicitly boxes into `vref[Animal]`.

Inside `@interface`, however, the return type is a closed interface ABI rather than a constraint:

```python
class Factory(Protocol):
    @interface
    def make(self) -> Animal: ...        # returns exact Animal closed ABI
```

To return arbitrary `Animal` subclasses, explicitly use a closed dynamic or sum storage type:

```python
class Factory(Protocol):
    @interface
    def make(self) -> vref[Animal]: ...

class Factory2(Protocol):
    @interface
    def make(self) -> variant[Dog, Cat]: ...
```

An ordinary implementing method can continue using a constraint return annotation; when used to satisfy an interface return slot, the compiler generates a dedicated slot instance that performs closed return ABI coercion. Closed `variant[...]` returns use exact member storage for class value members: `Dog` only enters a `Dog` member and is never implicitly sliced into an `Animal` member.

## Exception ABI

Hidden exception state is part of the compiler ABI and does not affect the user-visible closedness of an interface signature.

For a slot:

```python
class Speaker(Protocol):
    @interface
    def speak(self) -> str: ...
```

The underlying wrapper may take the form:

```text
str wrapper(i8* erased_self, ExceptionState* exc)
```

If the actual method throws an exception, the wrapper forwards the same hidden exception state. `@interface` does not alter exception propagation rules; it only fixes the user-visible parameter and return ABIs.

## Lifetime and Ownership

`@interface` slot parameters follow the ordinary ABI of their closed storage types:

- By-value class parameters follow exact class storage copy/move/destroy rules.
- `ref[T]` / `cref[T]` are borrowed views and do not own the object.
- `vref[T]` is an object pointer plus a vtable pointer and does not own the object.
- `variant[...]` owns its active member and runs cleanup according to its tag.

The erased receiver pointer does not transfer ownership. `vref[T]` itself does not own the actual object.

## Default Implementations

Ordinary classes may provide default interface implementations:

```python
class Named:
    @interface
    def name(self) -> str:
        return "<unnamed>"

class User(Named):
    pass
```

The `name` slot of `vref[Named](User())` can use the default implementation `Named.name`, with the wrapper adjusting the erased `User*` to a `Named*` view according to the inheritance layout.

Hard `Protocol` classes cannot provide default methods:

```python
class Named(Protocol):
    @interface
    def name(self) -> str:
        return "<unnamed>"  # error
```

When a default implementation is desired, split it into an ordinary interface/default base:

```python
class Named:
    @interface
    def name(self) -> str:
        return "<unnamed>"

class StrictNamed(Protocol):
    @interface
    def name(self) -> str: ...
```

or have the concrete class satisfy both.

## `@const` and Receiver ABI

`@const` marks the receiver as read-only. When a `@const` method enters an interface surface, the slot key includes the const-receiver attribute:

```python
class Inspectable:
    @const
    @interface
    def label(self) -> str:
        return "x"
```

In Phase 1, before a separate const-vref type exists, there are two options:

- Allow `@const @interface` as a regular `vref`-callable slot while checking the method body with a read-only receiver.
- Defer const interface slots until `cvref[T]` / read-only `vref` is designed.

Phase 1 adopts the former to keep the concept count low while reserving the const-receiver bit in the slot key to prevent future ABI collisions.

## `@staticmethod`

`@staticmethod` can be combined with `@interface` because the core meaning of `@interface` is closed interface ABI rather than "must enter an instance vtable". `@staticmethod @interface` declares a static interface member:

```python
class C:
    @staticmethod
    @interface
    def f() -> int64:
        return 1
```

Here `f`'s parameter and return types are interpreted as closed ABIs; a bare class annotation denotes the exact storage type rather than a subclass constraint. An ordinary `@staticmethod` remains a method template that may have method-level generics and monomorphizes per call site; once combined with `@interface`, it is no longer an ordinary generic function, so method-level generics, unannotated value parameters, and other open signature components are rejected. Because it binds no `self`, it does not enter `vref[C]`'s instance vtable. It can be used for static interface constraints, class/type surface checks, type-object calls on statically known `type[C]` values, and runtime type-object tag dispatch on `variant[type[A], type[B]]`. Type-object static dispatch only selects static interface/members, never reads an object pointer, and does not reuse instance vtables.

A `@staticmethod @interface + ...` declaration inside a hard `Protocol` is a hard static requirement: the actual type must provide a compatible same-named static method or inherit a compatible static default implementation.

Static interface members do not affect object pointer adjustment, receiver constness, or instance vtable layout.

## Diagnostics

Recommended diagnostics focus on the following cases.

Open interface slot:

```python
class Bad(Protocol):
    @interface
    def f(self, x) -> str: ...
```

```text
Interface method Bad.f has open parameter x; add a closed annotation such as int64, vref[T], ref[T], variant[...], or bind it through a generic interface target.
```

Method-generic slot:

```python
class Bad(Protocol):
    @interface
    def f[T](self, x: T) -> str: ...
```

```text
@interface cannot decorate generic function Bad.f; use a generic interface class or explicit overloads.
```

Unbound target:

```python
vref[Consumer](sink)
```

```text
vref target Consumer is open because generic parameter T is not bound.
```

Hard `Protocol` missing implementation:

```python
class Speaker(Protocol):
    @interface
    def speak(self) -> str: ...

class Silent:
    pass

vref[Speaker](Silent())
```

```text
Silent does not implement hard interface requirement Speaker.speak(self) -> str.
```

Soft missing implementation:

```python
class Speaker:
    @interface
    def speak(self) -> str: ...

class Silent:
    pass
```

Can compile, but `vref[Speaker](Silent()).speak()` traps:

```text
unimplemented interface method Speaker.speak called through vref[Speaker] for actual type Silent
```

## Implementation Plan

Recommended rollout order:

1. Add `@interface` to the decorator registry.
   - No arguments.
   - Class method targets (instance methods and static methods) as well as module functions.
   - Composable with `@overload`, `@const`, and `@staticmethod`.
   - Reject method-level generic parameters and open signatures.

2. Add HIR method flags.
   - `HirFunction.is_interface_abi` or equivalent metadata.
   - Explicit `@interface` sets the flag.
   - `@interface + ...` is recorded as a signature-only interface declaration without generating an ordinary function body.
   - Bare ellipsis does not set the flag.

3. Define the interface ABI type context.
   - Distinguish constraint context from interface ABI context.
   - In interface ABI context, bare class types represent closed storage types.
   - Check for open types and report diagnostics.

4. Adjust `vref` surface collection.
   - Collect only explicit `@interface` declarations and inherited interface slots.
   - Place only instance `@interface` methods into the `vref` instance surface.
   - Store `@staticmethod @interface` in the static interface surface, outside instance vtables.
   - Ordinary methods no longer enter the `vref` surface automatically.
   - Concrete methods overriding an existing slot do not add new slots.

5. Align ordinary function/method monomorphization.
   - Ordinary parameter annotations act as constraints.
   - `def say(x: Speaker)` generates concrete instances per call site.
   - Unify this with duck parameters, union parameters, and explicit generic monomorphization.

6. Switch vtable population to slot-driven instantiation.
   - For each target slot, instantiate the actual method template using the closed slot signature.
   - Generate a wrapper on success.
   - Emit a trap stub on soft missing implementations.
   - Emit a compile-time error on hard missing implementations.

7. Test coverage.
   - `def say(x: Speaker)` statically calls `Dog.speak`.
   - `vref[Speaker](Cat())` structural vtable population.
   - `@interface def format(self, x: Base)` rejects arbitrary `Derived` by value.
   - `@interface def format(self, x: vref[Base])` supports dynamic derived objects.
   - A single generic actual method satisfies multiple overload slots.
   - Hard `Protocol` missing implementation produces a compile-time error.
   - Soft `@interface + ...` missing implementation triggers a runtime trap.

## Differences from Earlier Design Documents

Earlier class-as-protocol drafts tended to include ordinary instance methods in the `vref[T]` surface. Introducing `@interface` revises this as follows:

- Ordinary methods do not enter the vtable surface by default.
- Concrete `@interface` methods serve as default interface implementations.
- Bare ellipsis methods do not enter the surface.
- `@interface + ...` enters the surface as a slot/requirement declaration without defining a new function.
- Concrete methods overriding an existing interface slot do not need to repeat `@interface`.

This keeps the design compatible with "all ordinary methods are generic templates by default".

## Current Implementation Status

Phase 1 behaviors currently implemented:

- The `@interface` decorator is registered in the semantic registry for module functions and class method targets; both `@interface(1)` and empty call form `@interface()` are rejected because `@interface` is a marker, not a callable decorator.
- `@interface` composes with `@staticmethod`; static interface members do not enter instance `vref` vtables.
- Ordinary `@staticmethod` remains a generic method template monomorphized per call site; `@staticmethod @interface` treats parameter and return annotations as closed ABI types, direct `Class.member(...)` calls do not treat class annotations as subclass constraints, and method-level generics or open signatures are rejected.
- Statically known `type[Class]` values can invoke corresponding static methods / static interface members (e.g., `t: type[Tool]; t.version()`), reusing `Class.version()` staticmethod lowering and closed ABI argument checking.
- `@staticmethod @interface` may reference class-level generic parameters, but must be invoked through a closed class target such as `Tool[int64].member(...)` or `type[Tool[int64]]`; bare `Tool.member(...)` does not treat an interface member as an inferable generic function.
- `variant[type[A], type[B]]` supports runtime tag dispatch for compatible static methods / static interface members shared by all variant members; each case calls the corresponding class staticmethod and reconciles return types via variant method call join rules.
- `@interface` composes with `@const`; const interface methods enter the `vref` surface as instance slots while preserving read-only receiver checks, and the const-receiver bit participates in the interface slot key so it does not collide with a mutable slot of the same name and parameters.
- `@interface` rejects method-level generic parameters, `*args` / `**kwargs`, unannotated value parameters, missing return annotations, and open constraint components nested inside parameters, returns, containers, or type objects. Bare generic class targets (e.g., `Box` instead of `Box[int64]`) are also rejected as open signatures unless default type arguments close them; default-closable bare generic class targets are normalized to explicit closed generic targets (e.g., `Box` -> `Box[int64]`) during interface signature validation. `type[Class]` is accepted as a closed interface parameter or return type, while nested unions such as `type[A | B]` are rejected.
- When a type-object slot parameter such as `type[Box]` is closed to `type[Box[int64]]` via default generic arguments, passing a bare `Box` type object at a call site treats it as the expected closed concrete type object rather than leaving it as an open template type object.
- Same-named `@interface` overloads within a class or across an inherited surface must be explicitly marked `@overload`; this applies to both instance interface slots and `@staticmethod @interface` static interface members. An unmarked second same-named interface member fails during name resolution, including inherited interface overloads introduced via multiple inheritance. Same name and same closed signature still counts as an override and does not require `@overload`. Return-only overloads (same name, receiver, and parameters, different return type) are rejected even with explicit `@overload`.
- The `HirFunction.is_interface_abi` flag is wired into the HIR builder, hard `Protocol` validation, `vref` surface collection, and MIR/codegen skipping of signature-only declarations.
- The legacy top-level `protocol Name:` syntax has been removed from the parser surface; user-visible interface surfaces are declared uniformly with `class` + `@interface`, and hard requirements are expressed with `class X(Protocol)`. Internal implementation still retains some `protocol` naming as legacy carriers, which does not represent user syntax.
- Bare ellipsis no longer implicitly declares a `vref` slot; hard `Protocol` requirements must explicitly write `@interface + ...`.
- Instance `@interface + ...` signature-only declarations are not directly callable; ordinary `obj.method()` succeeds only when the actual type provides a concrete override or default implementation, otherwise semantic analysis reports an error. Soft missing runtime traps belong strictly to explicit `vref[...]` dynamic call boundaries.
- Instance `@interface` methods with concrete bodies serve as default implementations: they can be inherited and called directly as ordinary methods and also act as fallback implementations for `vref` slot wrappers; direct calls still check arguments and return values against the closed ABI rather than falling back to constraint semantics.
- Nominal bases of a hard `Protocol` class must themselves be hard `Protocol` classes; ordinary classes or default-implementation bases cannot be mixed in and must be split into an ordinary interface base or concrete class.
- `vref[T]` class target surface collection gathers only instance `@interface` methods; ordinary methods can still serve as actual implementations invoked by wrappers.
- `vref[Derived]` inherits the base class's instance interface surface; a same-named ordinary override on the derived class adds no new slot, but can implement the inherited slot.
- A concrete `@interface` method in a derived class with the same name and closed signature overrides the inherited slot, preserving the original slot index without adding a vtable entry; its concrete body acts as a class interface default implementation only along the nominal inheritance chain, whereas structural `vref[BaseInterface](Unrelated())` with a missing implementation still traps.
- Default parameter values on `@interface` declarations must match their closed parameter types; when a parameter type contains an associated type or generic binding, the default is checked against the substituted closed type on the target surface. Defaults are excluded from the slot key and vtable ABI and only fill missing call-site arguments. Extra parameters on an actual ordinary method beyond the slot signature can satisfy the slot if they all have closed annotations and default values. This applies equally to hard `Protocol` instance requirements and `@staticmethod @interface` static requirements. Semantically generated `_interface_slot_instance` nodes are vtable population artifacts and do not participate in source-declaration overload checks.
- Hard `Protocol` targets validate actual-type requirements at `vref[Protocol](actual)` witness generation sites; missing implementations fail at compile time without producing a usable vtable.
- `isinstance(value, Interface)` is wired to the runtime surface of interface-only and hard `Protocol` classes: static class values, `vref[Interface]`, and `variant[...]` members share the same runtime satisfier cache to test whether the actual class satisfies all target interface slots. Although soft `vref[Interface](actual)` allows missing slots via traps, `isinstance(vref_value, Interface)` still checks whether the actual class genuinely satisfies the interface surface and returns `False` when slots are missing. Ordinary concrete classes—even those declaring or inheriting `@interface` default methods—retain nominal checks as `isinstance(value, Concrete)` targets.
- `hasattr(vref[Interface], "slot")` queries the visible surface of the interface target rather than actual class fields; constrained class interface targets (e.g., `vref[Readable[Item = int64]]`) use the keyed surface with bound slots.
- Hard `Protocol` requirement matching checks the full closed slot signature; even if an actual type has a same-named method, incompatible parameter types, return type, or receiver kind are reported as a missing requirement.
- An abstract class inheriting a hard `Protocol` with unfulfilled requirements passes semantic analysis, but cannot be materialized via ordinary construction, `new`, or placement new; those paths report unimplemented hard protocol requirements.
- Ordinary class parameter annotations such as `def f(x: Class)` monomorphize to the actual argument class under constraint semantics rather than implicitly boxing into `vref[Class]`.
- Ordinary hard `Protocol` class parameters such as `def f(x: ClassProtocol)` likewise use static constraint semantics: concrete subclasses generate instances over their actual class storage without creating `vref[Protocol]` storage or vtables.
- Ordinary soft class interface parameters such as `def f(x: SoftInterface)` also use static constraint semantics: concrete classes structurally satisfying the `@interface` surface generate instances over their actual class storage without implicitly constructing `vref[SoftInterface]`.
- Return annotations on ordinary functions and methods are checked as constraints while the actual return ABI is inferred from return expressions; e.g., `def make() -> Base: return Child()` has actual return type `Child`, not exact `Base` storage or an implicit `vref[Base]`.
- `@staticmethod @interface + ...` is a static requirement and not directly callable; ordinary `Class.member(...)` and `variant[type[...]].member(...)` never treat a signature-only requirement as a concrete callee.
- Hard `@staticmethod @interface` requirements must be satisfied by a compatible static method and cannot be satisfied by an instance method; actual types may inherit a compatible static default implementation from an ordinary base. Structural `vref[Protocol](actual)` witness generation sites also check hard static requirements even when the target has no instance slots, without falling back to nominal assignment rules.
- Vtable population supports slot-driven instantiation of actual method templates: unannotated actual parameters receive concrete types from the closed interface slot; actual method-level generic parameters are inferred from slot parameter/return types and produce distinct instances per overload slot; missing return annotations adopt the slot return type as their closed ABI.
- Once inferred, slot-driven actual method instances are finalized as concrete implementations and are not re-tainted by ordinary duck/class-constraint template flags, so `__iface_...` instances generated from closed slots proceed through MIR/codegen lowering.
- Codegen wrappers and MIR runtime actual-method collection no longer re-guess actual methods from ordinary signatures for class `@interface` slots; if semantic analysis recorded no closed implementation for `(Actual, Slot)`, soft slots emit trap stubs and hard `Protocol` targets fail at the materialization boundary.
- MIR runtime `vref` method collection now matches the codegen surface: class targets collect only instance `@interface` methods; ordinary methods and `@staticmethod @interface` do not enter the class `vref` runtime method set and do not pollute exception ABI or callable parameter metadata merely because `vref[Class]` exists. Keyed class targets (e.g., `Runner__Item_int64`) also map back to the owning class's keyed surface for actual method reachability and callable ABI metadata.
- Clean `vref` wrappers no longer bridge explicit-ABI actual methods. If a slot's actual method still has a legacy explicit signature, the clean slot emits an unsupported stub requiring migration to the clean ABI or diagnostic rejection during lowering; wrappers no longer allocate local exception state.
- Codegen vtable slot-index lookup uses the full structured slot key as its identity fallback: source name, receiver kind, closed parameter ABI key, and closed return ABI key all participate so cloned/keyed interface methods never degenerate to name-only matching in overload surfaces.
- Dynamic `vref` calls and method-pointer extraction compute slot indices primarily from `vref[Target]`'s target surface rather than the resolved method's declaring owner surface. When `vref[Child]` inherits multiple base interface slots, base methods keep their inherited slot order in `Child`'s surface and derived overloads append afterward; when target equals owner, the existing path is preserved.
- Within the current executable, vtable, clean wrapper, and clean unimplemented trap symbol naming is centralized in `cyc.vref_abi`: vtables use `__cy_vtable_{Actual}_as_{Target}`, slot arrays use `_slots` / `_clean_slots` suffixes, and clean wrappers use `__cy_vref_clean_wrap_{Actual}_as_{Owner}_{Method}`; legacy `__cy_vref_wrap_*` wrappers and `__cy_unimplemented_*` stubs are retired, leaving legacy erased slots as null entries. Helpers escape non-identifier characters uniformly and preserve sorted associated-binding keyed target names such as `Parser__Error_str__Item_int64`. Alongside each generated vtable, a witness descriptor global `__cy_vtable_{Actual}_as_{Target}_descriptor` is emitted with schema `{abi_version, target_key_hash, slot_count, actual_type_id, legacy_slots_ptr, clean_slots_ptr, vtable_handle_ptr}` (`abi_version = 3`). The collector remains backward-compatible with 5-field version 1 and 6-field version 2 descriptors, while newly emitted descriptors always carry `target_key_hash` and an externally referable vtable handle for runtime `(target, actual_type_id)` lookup and support-link materialization. Each module also emits internal index globals `__cy_vref_witness_descriptors` / `__cy_vref_witness_descriptor_count`, module-qualified external discovery indexes `__cy_module_{Module}_vref_witness_descriptors` / `__cy_module_{Module}_vref_witness_descriptor_count`, and an external module manifest `__cy_module_{Module}_interface_abi_manifest` with schema `{manifest_version, module_hash, vref_count, vref_index_ptr, static_count, static_index_ptr, constructor_count, constructor_index_ptr}`. Manifests themselves are indexed via internal `__cy_interface_abi_manifests` / `__cy_interface_abi_manifest_count` and module-qualified `__cy_module_{Module}_interface_abi_manifests` / `__cy_module_{Module}_interface_abi_manifest_count`. `cyc.interface_abi` provides the IR manifest parser and collection-merge helpers: validating manifest versions and count/null-pointer consistency, deduplicating or rejecting conflicting manifest symbols, expanding vref/static/constructor descriptor indexes, parsing vref and type-object descriptor headers, and parsing static/constructor witness entry arrays. The collector accepts both typed-pointer IR and opaque `ptr` IR emitted by `llvmlite`; opaque `ptr @fn` static witness entries and `ptr @helper` constructor witness entries infer their function types from `define` / `declare` statements in the same IR and normalize into erased typed bitcasts for main-module materialization. The collector merges static dispatch groups by `{target_key_hash, member_key_hash}` and constructor dispatch groups by `{target_key_hash}` across modules/objects, requiring each `actual_type_id` within a group to map consistently to a single erased function pointer or boxed constructor helper pointer; `result_variant_index` is treated as callsite-local payload and tracked as a set in the merged constructor summary. Matching internal descriptor symbol names across different manifests are never conflated as the same entity. `link_support_into_module` invokes the collector before support runtime linking: `dependency_ir_modules` participate in both LLVM module linking and ABI collection, `linkable_interface_abi_ir_modules` represent sidecar IR whose code is supplied by external native objects at final link time and participate in ABI materialization, and `interface_abi_ir_modules` act as ABI-only inputs for validation. Merged static witness entries from linked dependency IR or linkable sidecar ABI can be materialized into the main module's static witness descriptors/arrays prior to LLVM parsing with external declarations added for new erased function pointers, whereas ABI-only IR is never materialized into executable tables. Constructor witness materialization is conservative: entries from linked dependency IR or linkable sidecar ABI are normalized into the main module's constructor table only when the main module already has the corresponding actual/result index in its result `variant[...]`; unknown constructor actuals remain validation-only without expanding main-module result storage. CLI `build` / `ir` support `--dependency-object FILE` with automatic sidecar discovery (`FILE.interface.ll`, `FILE.cyabi.ll`, stem `.interface.ll`, stem `.cyabi.ll`), passing the object to the native linker and hashing it into the build cache key; `run` rejects `--dependency-object` because the JIT path cannot link external native objects. CLI `run` / `build` / `ir` also accept explicit `--dependency-ir FILE` and `--interface-abi-ir FILE`, and `--dependency-source-imports` provides Phase 1 import-graph ABI sidecar discovery by compiling reachable non-builtin `.cy` imports in library mode as linkable sidecar ABI (`build --dependency-source-imports` further splits top-level functions, imported class methods, and imported global storage into separate objects with module-qualified ABI exports and global ctor/dtor lifecycle hooks, leaving unknown constructor result layouts for later). Regression tests cover combined vref/static/constructor manifests, cross-module conflict detection, linked dependency IR execution, materialized static witness dispatch (including opaque `ptr` and object sidecar paths), CLI `build --dependency-object` linking, validation-only handling of unknown constructor actuals, and explicit ABI-only IR validation.
- The unknown constructor result layout limitation above applies specifically to ordinary by-value `type[Interface]()` returning a user-visible `variant[...]`. `vref[Interface](t(args))` already has an owned-erased result carrier that can consume hidden actuals not directly referenced in the main module's source whenever linkable sidecars supply the result layout, constructor helper, and `(Actual, Interface)` vref witness.
- The vref witness descriptor collector includes `merged_vref_descriptors`, merging v2/v3 descriptors by `(target_key_hash, actual_type_id)` and failing before support link if slot counts disagree for the same target and actual. Legacy v1 descriptors lack target identity and remain only in the raw header set. `link_support_into_module()` records `merged_vref_count` in its manifest profiler event. During support link—after static witness table materialization and before result-layout/constructor table materialization—the linker attempts to materialize the linked vref witness lookup index: preferring external vtable handles from v3 descriptors, or synthesizing `__cy_linked_vref_witness_{target_hash}_{actual_type_id}` in the main module when linkable sidecars expose externally linkable legacy/clean slot pointers, and rewriting/creating `__cy_vref_witness_lookup_entries` / `__cy_vref_witness_lookup_entry_count`. Dependency descriptors that reference only internal object slot arrays without external handles are conservatively skipped so the main module never emits unresolvable internal symbol references.
- The CLI also provides `--dependency-source FILE` as a source-level artifact path: it compiles the dependency `.cy` file in library mode (without entry declarations) into a cached dependency object and `.interface.ll` sidecar, feeding the sidecar as linkable ABI input and the object to the native linker. Dependency-source artifacts rewrite `__cy_module_init` / `__cy_module_fini` into module-qualified lifecycle functions hooked into LLVM `global_ctors` / `global_dtors` and internalize non-ABI-export definitions to avoid duplicate symbol collisions (such as vararg print wrappers). `run` rejects `--dependency-source` just like `--dependency-object`. `--dependency-source-imports` is the more conservative import-discovery path: it generates sidecar ABIs for the reachable non-builtin import graph, and under `build` lowers imported top-level functions, imported class methods, and imported global storage to external declarations backed by compiled dependency objects to avoid duplicate initialization; full automatic import-graph splitting for unknown constructor result layouts remains follow-up work.
- For `--dependency-source` and `--dependency-source-imports`, new actuals that cannot be represented in the main module's by-value result `variant[...]` remain validation-only for ordinary `type[Interface]()`, whereas if such an actual flows strictly into `vref[Interface](t(args))`, the owned-erased path uses the sidecar-materialized result layout and vref witness lookup without requiring the actual in the main module's by-value result variant.
- `skipped_linked_type_object_constructor_entries()` explicitly summarizes linkable/ABI-only constructor witness entries kept validation-only due to missing actual/result indices in the main module's by-value `variant[...]` as `{target_key_hash, actual_type_id, helper, source result indices, table symbols, result layout metadata, reason}`. `link_support_into_module()` logs `support.interface_abi.skipped_constructor_entries` and records `result_layout_count` / `merged_result_layout_count` in the manifest summary for profiling and migration tracking without expanding main-module result storage.
- Type-object constructor witnesses export result layout metadata: each constructor entry's actual class emits `__cy_type_object_result_layout_{Module}_{Actual}` with schema `{abi_version, actual_type_id, size, align, drop_fn}`, indexed under internal `__cy_type_object_result_layouts` / `__cy_type_object_result_layout_count` and module-qualified `__cy_module_{Module}_type_object_result_layouts` / `__cy_module_{Module}_type_object_result_layout_count`. `drop_fn` has ABI `void(i8*)` and destroys the concrete value in place without freeing storage; alignment is conservatively exported as 8 bytes for now. `cyc.interface_abi` parses result-layout descriptors/headers from both typed-pointer and opaque `ptr` IR into `InterfaceAbiManifestCollection.result_layouts` / `result_layout_headers` and builds `merged_result_layouts` keyed by `actual_type_id`, failing before support link if size, align, or drop helper conflicts. Support link clones missing merged result layouts from linkable dependencies into internal descriptors in the main module (e.g., `__cy_linked_type_object_result_layout_{actual_type_id}`), rewrites `__cy_type_object_result_layouts` / `__cy_type_object_result_layout_count`, and declares the drop helper as `void(i8*)` for resolution against dependency objects.
- Phase 1 of the owned-erased constructor result runtime header is fixed as `{actual_type_id: i64, data: i8*, layout: result_layout*}` with `TYPE_OBJECT_OWNED_RESULT_ABI_VERSION = 1`. The support runtime exposes `cy_type_object_owned_result_alloc(result*, layout*) -> i8*` and `cy_type_object_owned_result_destroy(result*)`: `alloc` validates the layout ABI version, size, and alignment, allocates erased storage, and writes `data` and `layout` while keeping `actual_type_id = 0` until the constructor helper returns normally (returning null and zeroing the header on failure); `destroy` frees `data`, zeroes the header, and invokes `layout->drop_fn` only when `actual_type_id != 0`. Codegen externs declare both helpers, and LLVM codegen defines `_type_object_owned_result_type`. MIR/codegen provide internal marker type `__cy_type_object_owned_result` and opcodes `TYPE_OBJECT_OWNED_RESULT_DESTROY`, `TYPE_OBJECT_OWNED_RESULT_FIELD`, `TYPE_OBJECT_OWNED_RESULT_VREF`, and `TYPE_OBJECT_RESULT_LAYOUT_LOOKUP`. Scope cleanup treats the marker type as an owned resource and runs runtime destroy on scope exit. `TYPE_OBJECT_CONSTRUCTOR_CALL` supports `result_kind = "owned"` / `__cy_type_object_owned_result`: after matching a constructor table entry, it looks up the result layout by `actual_type_id`, allocates erased storage via `cy_type_object_owned_result_alloc`, invokes the existing boxed constructor helper into the owned data buffer, and writes `actual_type_id` into the header upon normal return. Ordinary unmarked calls still return by-value `variant[...]`. This marker is not user-visible type syntax.
- `TYPE_OBJECT_OWNED_RESULT_VREF` vtable selection is consolidated onto the unified `__cy_vref_witness_lookup_entries` scan (`{target_key_hash, actual_type_id, vtable_ptr}`), trapping via `bad_type_object_owned_result_vref` on miss. Support link materializes linked vref descriptors with externally visible slot pointers into main-module lookup entries; dependency descriptors exposing only internal slot arrays are currently skipped until stable external vtable handles, exported slot arrays, or descriptor-backed witnesses are finalized.
- In separately compiled dependency objects, canonical result-layout drop helpers may remain internal. Dependency compilation exports an additional forwarding function named by provider identity and `actual_type_id`; link materialization identifies the provider from dependency IR or linkable sidecars and points cloned descriptors to that forwarder, preventing missing symbols or preemption by same-named main-module helpers. Existing external canonical symbols retain direct dispatch, legacy sidecars without providers keep prior behavior, and ambiguous providers are explicitly diagnosed. The descriptor format and canonical helper ABI remain unchanged, with the new symbol acting as an optional capability.
- The first owned-erased mainline for `vref[Interface](t())` / `vref[Interface](t(args))` (where `t: type[Interface]`) is end-to-end connected. Semantic analysis marks only the constructor call directly inside `vref` construction as an internal owned result; standalone `type[Interface]()` continues returning by-value `variant[...]` over visible concrete cases. MIR lowering stores the owned constructor table result in an addressable hidden local, registers `type_object_owned_result` cleanup, and builds the non-owning `vref` view via `TYPE_OBJECT_OWNED_RESULT_VREF` so the hidden owned result governs lifetime until scope exit. Under zero-cost EH, throwing constructor candidates lower boxed helper calls to `invoke` so unwind edges run hidden owned-result cleanup before entering outer catch/rethrow handlers; because `actual_type_id` stays `0` until construction completes, cleanup frees the erased buffer without running the actual destructor on throw. The constructor table fast path normalizes explicit positional and keyword arguments across all actual constructor cases into a single positional closed ABI argument sequence; default arguments are filled into table arguments only when there is a single actual case or all actual cases supply the same side-effect-free literal default with matching closed parameter types. Other multi-actual omitted defaults, non-literal default adapters, or legacy explicit exception-state ABI constructors remain on conservative fallback/rejection boundaries.
- Owned-erased constructors can optionally use a versioned fresh-storage capability: new providers pair the local identity of the legacy boxed helper, a new direct-in-storage constructor helper, and the corresponding result layout/drop function; callers matching the capability select the pair atomically, falling back as a unit to the legacy helper and layout otherwise. New layout sizes and alignments are computed via target LLVM constant layout expressions, and destructor activation in the header occurs only after successful construction. Lookup tables read original provider entries rather than reconstructing preemptible function addresses in the caller, preventing mismatches under dynamic symbol interposition; legacy boxed helper and result-layout formats remain unchanged. Linkable sidecar capability declarations validate function signatures, actual identity, provider ownership, and read-only tables. Dynamic symbol interposition has been verified on macOS, while ELF/COFF currently have object-file-level verification only. This capability does not address static layout of ordinary `variant[...]` or value copies of classes with owned fields.
- When `vref[Interface](t(args))` owned-erased constructor tables encounter paths that cannot form a unified closed ABI argument list (such as multi-actual non-literal defaults), the compiler now reports a compile-time closed ABI constructor dispatch diagnostic instead of leaking an internal MIR lowering error.
- `build --dependency-source-imports` covers the first native-object mainline for `vref[Interface](t(args))` consuming an imported actual class: the main module can emit `(ImportedActual, Interface)` witness wrappers, vtable handles, and lookup entries for a locally defined interface surface, constructor table entries invoke the imported actual's module-qualified boxed constructor helper, and owned result layouts materialize from linkable sidecars into the main module's lookup index. Because the imported dependency object is unaware of main-module interface slot instances, externalized main-module wrappers call the dependency's exported concrete method ABI (e.g., `dep__Dog__speak`) rather than a non-existent `dep__Dog__speak__iface_slot...` definition; non-externalized IR paths select whichever symbol exists in the current module. Cross-object generic instantiation/export remains future work when an imported actual satisfies a slot only via a callsite-specific generic method instantiation not exported by the dependency object.
- The same path supports imported `type[Interface]` returning a hidden actual class: the main module need not import the actual class name—as long as the dependency sidecar exposes the constructor helper, result layout, and vref witness, `vref[Interface](choose()(args))` under `build --dependency-source-imports` constructs the owned-erased object and dispatches interface slots.
- Owned-result `vref` values used as immediate dynamic receivers also enter the clean `vref` call mainline. `vref[Interface](t(args)).method()` loads the clean slot and emits an indirect `invoke`; if the enclosing `try` scope holds hidden owned-result cleanup, the unwind edge routes through `call_exception_cleanup` to destroy the owned-result header/data before calling `cy_rethrow` into the active `try` landing pad. Clean wrappers around clean actual methods emit direct call/return without internal `invoke/resume` or ownership cleanup, leaving exception propagation and cleanup to the callsite `invoke` and landing pads.
- The HIR semantic layer shares a centralized closed interface key helper: interface overload / return-only overload checks and hard requirement signature matching all use structured type keys instead of ad-hoc `repr(type)`. The key recursively encodes `vref`, `ref`/`cref`, containers, callables, variants, generic classes, and associated-type constrained targets with sorted associated binding names.
- Generic class/interface targets support explicit and default type-argument normalization: both `vref[Consumer[int64]]` and default-closable `vref[Consumer]` lower to concrete target surfaces, while unbound `vref[Consumer]` fails at compile time (including nested open signatures such as `list[T]`).
- Class-as-interface targets support runtime associated-type bindings: interface-only classes may declare required associated types, `vref[Readable[Item = int64]]` generates a keyed closed surface (e.g., `Readable__Item_int64`) to check and instantiate actual methods against bound slot signatures, and `vref[Readable]` fails at compile time when a required associated type lacks a default. Ordinary concrete classes still cannot declare unbound `type Item` and must write `type Item = ...`. Hard `@staticmethod @interface` requirements also participate in closed runtime target checks using inherited/target associated-type bindings. Hard associated-type declarations are requirements in their own right: even if no current instance or static slot directly references the associated type, concrete actuals must satisfy it via a default, base binding, or local `type Item = ...` when instantiated, allocated via `new`/placement new, or passed to `vref[Protocol](actual)`. Sub-interfaces may close inherited associated requirements through their own `type Item = ...` default or `Base[Item = ...]` base binding; conflicting defaults from multiple parent interfaces require explicit local disambiguation or fail at compile time. Both vtable construction and slot-index lookup consume the same keyed surface rather than falling back to the raw class surface.
- Cross-module imported class interfaces and hard `Protocol` keyed `vref` targets cover the main path: when `vref[Readable[Item = int64]](box)` or `vref[Reader[int64]](box)` appears in a module, the dependency walker pulls the imported owning interface surface into the codegen class map so `Readable__Item_int64` / `Reader__int64` resolve back to the owning surface and emit vtables.
- Associated-type constrained class interface targets in ordinary parameter annotations and generic constraints are wired into class-constraint monomorphization: `def f(x: Readable[Item = int64])` accepts an actual class satisfying that binding and lowers over actual class storage rather than boxing into `vref[Readable]`. Unbound generic constraints such as `def pick[T: Readable](x: T)` close the requirement signature using the actual class's `type Item = ...` before verifying method parameter/return compatibility. `isinstance(value, Readable[Item = int64])` and `match value: case Readable[Item = int64]: ...` share the same keyed runtime satisfier cache across static class values, `vref[...]` actual type IDs, and `variant[...]` active members; when only a subset of `variant[...]` members satisfies a constrained soft interface or hard `class ...(Protocol)` target, the `then` branch / `case` body narrows the stable subject to the matching subset `variant[...]` (re-boxing `case Interface as item` bindings into the narrowed variant), or directly to the single matching member when only one matches.
- Same-named overloads on associated-type / generic runtime targets preserve the original method's unique overload suffix when creating keyed interface clones (e.g., `Parser__Item_int64__parse__ov1` / `Parser__Item_int64__parse__ov2`), preventing multiple closed slots in a vtable from pointing to the same wrapper.
- Closed interface by-value class parameters enforce exact storage: `@interface def f(self, x: Base)` accepts only exact `Base` values; passing `Derived(Base)` requires explicit `vref[Base]`, `ref[Base]` / `cref[Base]`, or a closed `variant[...]`. `vref` wrappers spill by-value class slot parameters into the address arguments expected by lowered methods.
- Closed interface `variant[...]` class parameters and returns box by exact member storage: `variant[Base, Derived]` selects the `Derived` member when receiving or returning `Derived` rather than slicing into `Base`; `variant[Base, Other]` rejects `Derived(Base)` unless `Derived` is explicitly listed or `vref[Base]` / `ref[Base]` / `cref[Base]` is used.
- Closed interface `ref[Base]` / `cref[Base]` parameters cover explicit base-view boundaries: call sites can form `ref[Base]` via `ref(derived)` or let `cref[Base]` borrow a `Derived(Base)` lvalue under existing read-only borrow rules; both handle non-primary bases in multiple inheritance, with slot wrappers applying standard base pointer adjustment and preserving `ref` write-through to the original object's `Base` subobject.
- Interface-only class layout classification uses a centralized helper: classes with no instance fields, only interface-only bases, and only `@interface` methods / associated types / constructors contribute no object storage layout; as non-primary bases their field offset is fixed at 0, and pure-interface diamonds do not trigger shared-ancestor storage conflicts while still contributing instance interface surfaces and vtable slots.
- Closed interface by-value class return values enforce exact storage as well: `@interface def make(self) -> Base` cannot directly return `Derived(Base)` and must explicitly return `vref[Base]` or a closed `variant[...]`.
- Closed interface callable parameters and returns support the current stable runtime callable ABI: `@interface def run(self, f: callable[[int64], int64])` can be passed through a `vref` wrapper and invoked indirectly, and `@interface def get(self) -> callable[[int64], int64]` can be returned through a `vref` wrapper and invoked at the call site; closed signature validation recurses into callable parameter and return types and rejects open components such as `A | B`. By-value class callables (`callable[[Box], R]` or `callable[[...], Box]`) are currently rejected during `@interface` validation even when `Box` can be closed via default generic arguments, and `callable[[ref[Box]], R]` / `callable[[cref[Box]], R]` are also rejected so forwarding callable values through wrappers cannot drop `ref`/`cref` class-parameter ABI metadata. Verified alternatives are `callable[[vref[Box]], R]` and closed `variant[...]`.
- Direct calls to module-level `@interface` functions enforce closed ABI checking, and storing them into runtime `callable[...]` enforces the stable callable ABI boundary: `@interface def take(x: Base)` cannot be stored as `callable[[Base], int64]` for indirect calls and must instead use `callable[[vref[Base]], int64]` or a closed `variant[...]`.
- `@interface def f(self, x: vref[Base])` covers the explicit dynamic derived boundary: callers must explicitly construct `vref[Base](derived)`, and the slot body dispatches dynamically via `Base`'s instance interface surface.
- Phase 1 of `type[Interface]` is integrated as an interface type-object constraint: `t: type[Speaker] = Dog` verifies that `Dog` satisfies `Speaker`'s soft interface surface or hard `Protocol` requirements and preserves `Dog`'s runtime actual type ID; `type[Readable[Item = int64]]` filters actual classes by associated bindings. Such values can be stored, passed, returned, and compared, and constrained interface type-object values (e.g., local `t: type[Readable[Item = int64]]`) retain exact bindings across assignments and returns without being re-checked structurally as actual classes. `@staticmethod @interface + ...` requirements on `type[Interface]` support Phase 1 static witness dispatch: MIR reads the runtime type ID and dispatches across actual class cases visible in the current executable or reachable through imported functions/modules that satisfy the target and bindings, enforcing closed ABI checks against the requirement signature for both soft static-only interfaces and hard `Protocol` static requirements. Dynamic construction `t()` on an interface type-object variable supports Phase 1 runtime type-id constructor dispatch: the compiler enumerates concrete actual class cases visible in the current executable or reachable via imported functions/modules that satisfy the target/bindings, invokes the matching constructor by actual type ID, and returns a `variant[...]` over those concrete members (excluding hard `Protocol` and soft interface-only classes). Each static witness dispatch site emits an internal descriptor `__cy_type_object_static_witness_{Target}_{Method}_{N}` with schema `{abi_version, target_key_hash, member_key_hash, entry_count, entries_ptr}` and entries `{actual_type_id, erased_function_ptr}`, using deterministic ABI hashes independent of Python process hashing, indexed under `__cy_type_object_static_witness_tables` / `__cy_type_object_static_witness_table_count` and module-qualified `__cy_module_{Module}_type_object_static_witness_tables` / `__cy_module_{Module}_type_object_static_witness_table_count`. Each interface type-object constructor dispatch site emits an internal descriptor `__cy_type_object_constructor_witness_{Target}_{N}` with the same header schema (`member_key_hash = 0`) and entries `{actual_type_id, result_variant_index, erased_boxed_constructor_helper_ptr}`. Boxed helper symbols are generated by `type_object_constructor_helper_symbol()` from origin module, actual class, and closed constructor argument ABI key (e.g., `__cy_type_object_constructor_box_case_Dog_noargs`), excluding table ordinals and `result_variant_index`, with ABI `void(i64* tag_ptr, i8* data_ptr, i64 result_index, ...closed_ctor_args)` and external linkage (including zero-init cases without explicit constructors), indexed under `__cy_type_object_constructor_tables` / `__cy_type_object_constructor_table_count` and module-qualified external discovery indexes. Both descriptor families use `abi_version = 1`, remain internal constants exposed indirectly via external discovery indexes, and are referenced from the module manifest. Runtime case selection scans `entry_count` entries directly: exact closed-ABI static dispatch (without legacy explicit exception state or extra default adapters) bitcasts and invokes the erased function pointer directly, falling back to compile-time case bodies otherwise; constructor dispatch with unified normalized arguments and no legacy explicit exception state reads `result_variant_index` and bitcasts/invokes the boxed helper directly, falling back to compile-time case bodies for non-literal defaults or explicit exception state. Support link materializes merged static entries from linkable dependency IR into main-module descriptors, and safely normalizes constructor entries only when the main module already includes the actual/result index in its result `variant[...]`; unknown constructor actuals remain validation-only in their dependency table and trap if their type ID reaches a main-module by-value callsite. Full cross-object constructor materialization for unknown concrete layouts requires an owned-erased return/ownership boundary or independent result-layout manifest.
- Missing implementations on soft `@interface + ...` slots emit unimplemented trap stubs; regression tests verify that executing such a slot aborts with a non-zero exit status.
- Incompatible same-named methods on soft interfaces do not populate the vtable; the slot emits an unimplemented trap stub as a missing implementation.

Areas requiring further work:

- `@interface` closed signature validation currently covers method-level generics, `*args` / `**kwargs`, unannotated parameters, bare generic class targets without defaults, and union constraints nested in parameters, returns, containers, callables, and type objects (with default-closable bare generic targets normalized to explicit generic targets). More complex dispatch surfaces and FFI export ABIs remain to be completed.
- Static interface members support statically known `type[Class]` calls, `variant[type[A], type[B]]` runtime tag dispatch, and Phase 1 runtime type-id static witness dispatch on soft/hard `type[Interface]`; `type[Interface]()` supports parallel runtime type-id constructor dispatch. Witness entries are generated from satisfier classes visible in the current executable and imported dependency modules, with module-qualified external discovery indexes, module manifests, manifest indexes, and the Python manifest collector providing cross-object enumeration. Exact closed-ABI static dispatch calls erased function pointers directly (retaining case-body fallback for wrapper/default-arg adaptation or legacy explicit exception state), and unified-argument constructor dispatch calls externally visible boxed constructor helpers directly with stable identity (origin module + actual class + constructor argument ABI key, keeping `result_index` as callsite payload and falling back to case bodies for complex paths). Both dispatch forms cover imported functions, transitive imported functions, and namespace imports returning hidden actual `type[Interface]`, with the post-inference dependency walker tracking actual classes and method owners for static witness cases. The Python collector merges cross-module static/constructor dispatch entries by ABI identity and detects conflicts, and support link consumes dependency IR, linkable object sidecars, import-graph source sidecars, and ABI-only IR modules—materializing static entries into executable tables, safely normalizing known constructor entries, and keeping unknown by-value constructor actuals validation-only. CLI supports explicit IR inputs, `--dependency-object` with sidecar discovery, `--dependency-source` object+sidecar generation with dependency lifecycle execution, and `--dependency-source-imports` (with Phase 1 external declarations and object linking under `build` for top-level functions, imported class methods, and imported global storage). Elevating this to a full import-graph object-split / external-stub strategy and closing cross-object unknown constructor actuals beyond by-value variants remain future work.
- Vtable surface keys include runtime target/generic/associated-type bindings, the HIR schema is documented and wired into core semantic checks, imported keyed interface targets resolve owning surfaces in current-executable codegen, and symbol naming, witness descriptors, internal/external indexes, module manifests, and collector validation are centralized and regression-tested. Advancing the support-link entry point to a full automatic import-graph splitting policy and stabilizing ABI versioning to an exportable ABI level remain future work.
- `isinstance(value, Interface[Assoc = T])` and `match value: case Interface[Assoc = T]: ...` cover ordinary class values, `vref[...]`, and `variant[...]`, with HIR flow/narrowing preserving definite-assignment snapshots so keyed satisfier inference does not corrupt local variable state inside branches. Constrained soft interfaces and hard `Protocol` targets narrow stable subjects and `case Interface as item` bindings to a single member or an order-preserving subset `variant[...]`, and `if`/`elif`/`else` `isinstance` chains apply negative narrowing along `else`/`elif` paths while invalidating stale narrowing on writes to stable lvalues (names, class fields, and addressable subscripts such as `list[i]`, `dict[k]`, and `array[i]`). Post-branch binding merges and narrowing for non-stable expressions require separate design.

## Follow-Up Questions

- Phase 1 forbids implicit derived-to-base slicing for closed `Base` by-value parameters; if slicing is needed in the future, explicit conversion syntax and copy/destroy rules should be designed.
- Missing implementations on soft interfaces are fixed to unimplemented trap stubs in Phase 1; opt-in warnings at explicit `vref[Target](actual)` witness sites may be considered later without changing the ABI.
- `@const @interface` is exposed as a normal `vref`-callable slot in Phase 1 while reserving the const-receiver bit in the slot key; if `cvref[T]` / read-only `vref` is introduced later, its ABI compatibility with existing const slots must be defined.
- Module-level `@interface` currently denotes fixed-ABI module functions; whether it should also serve as an FFI export marker requires separate design.
- Phase 1 static witness dispatch and dynamic constructor dispatch on `type[Interface]` are functional end-to-end with descriptors, discovery indexes, manifests, collector merge summaries, direct erased function/helper dispatch, and conservative support-link materialization. Cross-object unknown constructor actuals remain bounded by by-value `variant[...]` storage (validation-only without expanding main-module tables). Automatic native-object discovery policies, cross-object unknown constructor result ABIs, and richer post-branch binding merges / non-stable expression narrowing remain to be designed separately.
