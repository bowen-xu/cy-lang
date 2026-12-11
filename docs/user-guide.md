> **Language**: **English** · [简体中文](user-guide.zh-CN.md)

# Cy User Guide

This guide introduces Cy to new users so you can quickly write runnable programs and understand the main language features implemented in this repository.

Cy's syntax is close to Python: indentation defines code blocks, and functions and classes are concise. Its semantics are closer to C++: value semantics, deterministic destruction, explicit references, operator overloading, and a systems-oriented type model. For the full design specification, see
[`docs/language/grammar.md`](language/grammar.md).

## Quick Start

The repository root provides the `./cy` command. The commands below assume the Python dependencies in `requirements.txt` are installed and a local LLVM/clang toolchain is available.

Create `hello.cy`:

```python
def main() -> int64:
    print("Hello, Cy!")
    return 0
```

Run it:

```bash
./cy run hello.cy
```

Inspect LLVM IR:

```bash
./cy ir hello.cy
```

Build a native executable:

```bash
./cy build hello.cy -o hello
./hello
```

Executable programs use an explicit `main() -> int64` entry point. The return value of `main` is the process exit code.

## Program Structure

A Cy file consists of imports, top-level declarations, and function/class definitions. Indentation determines block scope, and trailing semicolons are not required.

```python
from math_utils import twice

def main() -> int64:
    value = twice(21)
    print("answer =", value)
    return 0
```

Module top level allows only declarations (imports, functions, classes, enums, constants, module globals, and type aliases), not top-level executable statements. If a file defines `main`, it may appear at most once and must be the very last declaration in the file. Module members are public by default; names starting with an underscore are private by convention.

## Comments

Single-line comments use `#`.

```python
def main() -> int64:
    # Prints a line of text
    print("Cy")
    return 0
```

## Primitive Types and Variables

Cy supports integers, floating-point numbers, booleans, strings, and `None`. Variable types can be inferred from initializers or annotated explicitly.

```python
def main() -> int64:
    count: int64 = 40
    step = 2
    ok: bool = count + step == 42
    name: str = "Cy"

    if ok:
        print(name, count + step)

    return count + step
```

Common built-in types include:

- Integers: `int8`, `int16`, `int32`, `int64`, `uint8`, `uint16`, `uint32`, `uint64`
- Floating-point: `float32`, `float64`
- Other: `bool`, `str`, `NoneType`

## Operators

Basic arithmetic, comparison, and boolean operators follow standard syntax.

```python
def main() -> int64:
    a = 17
    b = 5

    print(a + b)
    print(a - b)
    print(a * b)
    print(a // b)
    print(a % b)

    if a > b and b != 0:
        return a // b
    return 0
```

User-defined types can also overload operators via special methods; see "Operator Overloading".

## Control Flow

`if`, `elif`, and `else` work similarly to Python.

```python
def classify(score: int64) -> str:
    if score >= 90:
        return "A"
    elif score >= 60:
        return "pass"
    else:
        return "fail"

def main() -> int64:
    print(classify(87))
    return 0
```

Conditional expressions are also supported:

```python
def main() -> int64:
    x = 7
    label = "odd" if x % 2 == 1 else "even"
    print(label)
    return 0
```

## Loops

`while` is suited for loops with an unknown iteration count, and `for` iterates over `range(...)` or iterable objects.

```python
def main() -> int64:
    total = 0

    for i in range(1, 6):
        total = total + i

    n = 3
    while n > 0:
        print("count", n)
        n = n - 1

    return total
```

Raising `StopIteration` inside a `for` loop body ends iteration early:

```python
def main() -> int64:
    total = 0

    for i in range(0, 10):
        if i == 4:
            raise StopIteration()
        total = total + i

    return total
```

## Functions

Functions are generic templates by default: when annotations are omitted, the compiler instantiates them based on the argument types at each call site. Type annotations express constraints and return types.

```python
def add(a, b):
    return a + b

def divrem(a: int64, b: int64) -> int64, int64:
    return a // b, a % b

def main() -> int64:
    q, r = divrem(17, 5)
    print(add("cy", "lang"))
    return q * 10 + r
```

Default arguments, variadic arguments, and keyword arguments are also supported on regular functions.

```python
def greet(name: str = "Cy"):
    print("hello", name)

def main() -> int64:
    greet()
    greet("user")
    print("a", "b", "c", sep="-", end="\n")
    return 0
```

## Explicit Generics

Simple functions usually do not need explicit type parameters. Write them explicitly when you want to relate multiple positions in a signature with the same type variable.

```python
def identity[T](x: T) -> T:
    return x

def main() -> int64:
    return identity(42)
```

## Lambdas and Closures

Cy supports lambdas and closures. Closures can capture outer variables; use `nonlocal` when modifying an outer binding.

```python
def make_counter(start: int64):
    value = start

    def next() -> int64:
        nonlocal value
        value = value + 1
        return value

    return next

def main() -> int64:
    counter = make_counter(40)
    return counter()
```

Simple expressions can be written as lambdas:

```python
def main() -> int64:
    inc = lambda x: x + 1
    return inc(41)
```

## Built-in Containers

Common containers include `list[T]`, `dict[K, V]`, `set[T]`, and `tuple[...]`. Empty containers should be annotated explicitly.

```python
def main() -> int64:
    xs: list[int64] = [1, 2, 3]
    xs.append(4)

    total = 0
    for x in xs:
        total = total + x

    scores: dict[str, int64] = {"cy": 42}
    seen: set[str] = {"cy", "lang"}
    pair: tuple[str, int64] = ("answer", scores["cy"])

    print(pair[0], pair[1], len(seen))
    return total
```

Do not rely on type inference for empty container literals:

```python
def main() -> int64:
    xs: list[int64] = []
    table: dict[str, int64] = {}
    xs.append(42)
    table["answer"] = xs[0]
    return table["answer"]
```

## Strings

`str` is a UTF-8 string. `len(s)` returns the byte length; use string methods when you need Unicode code point or grapheme cluster counts. In the example below, `"Cy语言"` contains two ASCII characters and two 3-byte UTF-8 CJK characters (8 bytes, 4 code points, 4 grapheme clusters):

```python
def main() -> int64:
    s = "Cy语言"

    print(len(s))
    print(s.codepoint_len())
    print(s.grapheme_len())
    print(s.byte_slice(0, 2))

    return 0
```

Strings do not currently support `s[i]` indexing; choose the appropriate method depending on whether you want byte, code point, or grapheme semantics.

## References

`ref[T]` is an explicit mutable reference, dereferenced with `x()`. `cref[T]` is a read-only reference that dereferences automatically in normal read contexts.

```python
def bump(x: ref[int64]):
    x() = x() + 1

def read_plus_one(x: cref[int64]) -> int64:
    return x + 1

def main() -> int64:
    n = 40
    bump(ref(n))
    return read_plus_one(n)
```

`ref[T]` can be `None`, so check it before dereferencing:

```python
def main() -> int64:
    p: ref[int64] = None
    value = 42
    p = ref(value)

    if p != None:
        return p()
    return 0
```

`uref` is an untyped reference primarily intended for low-level interfaces. `vref[T]` is a virtual reference carrying a vtable, typically used with class interface surfaces declared with `@interface`.

## Classes and Value Semantics

Classes consist of field declarations and method definitions. `__init__` is the constructor; objects are held by value and destroyed deterministically when leaving scope.

```python
class Counter:
    value: int64

    def __init__(self, start: int64):
        self.value = start

    def bump(self):
        self.value = self.value + 1

    def get(self) -> int64:
        return self.value

def main() -> int64:
    c = Counter(40)
    c.bump()
    return c.get()
```

If a type needs to release resources, define `__del__`. Keep destructors simple and avoid calling functions that may raise exceptions. Copy/assignment behavior can be customized via `__assign__`.

```python
class LogValue:
    value: int64

    def __init__(self, value: int64):
        self.value = value

    def __del__(self):
        self.value = 0

def main() -> int64:
    x = LogValue(42)
    return x.value
```

## Inheritance

Classes can inherit from nominal base classes as well as interface-only classes that contribute only an interface surface. When compile-time conformance checking is required, define a hard `Protocol` with `class Interface(Protocol)`. The current implementation conservatively rejects storage layouts that lack disambiguation syntax, such as duplicate field names, duplicate direct bases, and shared storage ancestors.

```python
class Animal:
    def speak(self) -> str:
        return "..."

class Dog(Animal):
    def speak(self) -> str:
        return "woof"

def main() -> int64:
    d = Dog()
    print(d.speak())
    return 0
```

## Operator Overloading

User-defined types can implement special methods to support operators and container protocols.

```python
class Point:
    x: int64
    y: int64

    def __init__(self, x: int64, y: int64):
        self.x = x
        self.y = y

    def __add__(self, other: Point) -> Point:
        return Point(self.x + other.x, self.y + other.y)

    def __eq__(self, other: Point) -> bool:
        return self.x == other.x and self.y == other.y

def main() -> int64:
    a = Point(1, 2)
    b = Point(3, 4)
    c = a + b

    if c == Point(4, 6):
        return c.x + c.y
    return 0
```

Common special methods include `__add__`, `__eq__`, `__getitem__`, `__setitem__`, `__len__`, and `__iter__`.

## Interfaces and Dynamic Dispatch

A `class` defines both a nominal type and an interface surface. Plain type annotations express static constraints; when runtime dynamic dispatch is needed, use `vref[Interface]` explicitly. Methods that enter a `vref` vtable must be marked with `@interface`.

```python
class Scored:
    @interface
    def score(self) -> int64: ...

class Box:
    value: int64

    def __init__(self, value: int64):
        self.value = value

    def score(self) -> int64:
        return self.value

def total(x: vref[Scored]) -> int64:
    return x.score()

def main() -> int64:
    box = Box(42)
    return total(vref[Scored](box))
```

`class Name(Protocol)` declares a hard interface; the compiler checks all `@interface ...` requirements and associated type requirements at concrete use sites. For full interface, associated type, and vtable rules, see [`docs/language/grammar.md`](language/grammar.md).

## Variant, Optional, and `|`

When a single storage location must hold one of several possible types, use `variant[A, B]`, `optional[T]`, or `A | B` in a storage type context.

```python
def score(value: variant[int64, str]) -> int64:
    if isinstance(value, int64):
        return 40
    if isinstance(value, str):
        return 2
    return 0

def main() -> int64:
    a: variant[int64, str] = 40
    b: variant[int64, str] = "cy"
    return score(a) + score(b)
```

`optional[T]` is equivalent to `variant[T, None]`:

```python
def get_or_zero(value: optional[int64]) -> int64:
    if isinstance(value, NoneType):
        return 0
    if isinstance(value, int64):
        return 42
    return 0

def main() -> int64:
    x: optional[int64] = None
    y: optional[int64] = 7
    return get_or_zero(x) + get_or_zero(y)
```

Note: `A | B` in a function parameter is a static union constraint, not tagged storage. If the function body needs runtime tag checks, annotate the parameter as `variant[A, B]` or `optional[T]`.

## Reflection

`type(expr)` returns type information; `isinstance(expr, T)` checks type compatibility; `hasattr(expr, "name")` checks whether a field or method exists.

```python
class User:
    name: str

    def __init__(self, name: str):
        self.name = name

def main() -> int64:
    u = User("cy")

    if hasattr(u, "name"):
        print(u.name)

    value: variant[int64, str] = "hello"
    if isinstance(value, str):
        return len(value)
    return 0
```

## Match

`match`/`case` dispatches by value, type, tuple structure, or class structure. Simple example:

```python
def describe(x: int64) -> str:
    match x:
        case 0:
            return "zero"
        case 1:
            return "one"
        case _:
            return "many"

def main() -> int64:
    print(describe(2))
    return 0
```

When working with `variant`, a common pattern is to narrow the type with `isinstance` (or type `case`) before accessing the concrete value.

## Exceptions

Raise exceptions with `raise` and handle them with `try`/`except`/`finally`. Built-in exceptions include `Exception`, `ValueError`, `RuntimeError`, `TypeError`, and `StopIteration`.

```python
def checked_div(a: int64, b: int64) -> int64:
    if b == 0:
        raise ValueError("division by zero")
    return a // b

def main() -> int64:
    try:
        return checked_div(10, 0)
    except ValueError as e:
        print(e.message)
        return 0
    finally:
        print("done")
```

User-defined exceptions should inherit from `Exception` or `BaseException`:

```python
class MyError(Exception):
    code: int64

    def __init__(self, code: int64):
        self.code = code

def main() -> int64:
    try:
        raise MyError(42)
    except MyError as e:
        return e.code
```

## Modules and Imports

A `.cy` file can import public declarations from another `.cy` file.

`math_utils.cy`:

```python
def twice(x: int64) -> int64:
    return x * 2
```

`main.cy`:

```python
from math_utils import twice

def main() -> int64:
    return twice(21)
```

For introductory code, prefer `from module import name`. The `import module as alias` form is still evolving; check current test coverage for exact status.

## Decorators

Cy currently supports built-in decorators such as `@overload`, `@staticmethod`, and `@const`. Unknown decorators are rejected.

`@overload` declares overloaded functions sharing the same name:

```python
@overload
def size(x: int64) -> int64:
    return x

@overload
def size(x: str) -> int64:
    return len(x)

def main() -> int64:
    return size(40) + size("cy")
```

`@staticmethod` declares a static class method:

```python
class Math:
    @staticmethod
    def twice(x: int64) -> int64:
        return x * 2

def main() -> int64:
    return Math.twice(21)
```

## Type Aliases and Type Objects

You can alias complex types to keep signatures readable.

```python
Score = int64
NameToScore = dict[str, Score]

def get_score(scores: NameToScore, name: str) -> Score:
    return scores[name]

def main() -> int64:
    scores: NameToScore = {"cy": 42}
    return get_score(scores, "cy")
```

`type(expr)` is available for reflection scenarios requiring type objects; ordinary application code rarely needs to manipulate type objects directly.

## Memory and Low-Level Constructs

Prefer value semantics, local variables, containers, and `new` in normal code. Lower-level constructs such as `alloc`, `dealloc`, and placement `new` are primarily intended for runtime code, FFI, or resource-management experiments.

```python
class Box:
    value: int64

    def __init__(self, value: int64):
        self.value = value

def main() -> int64:
    p = new Box(42)
    value = p().value
    del p
    return value
```

When using explicit memory management, ensure every owning allocation has a matching deallocation path.

## Complete Example: Score Statistics

The following example combines classes, lists, loops, functions, and exception handling.

```python
class ScoreBook:
    total: int64
    count: int64

    def __init__(self):
        self.total = 0
        self.count = 0

    def add(self, score: int64):
        if score < 0:
            raise ValueError("negative score")
        self.total = self.total + score
        self.count = self.count + 1

    def average(self) -> int64:
        return self.total // self.count

def average(scores: list[int64]) -> int64:
    book = ScoreBook()
    for score in scores:
        book.add(score)
    return book.average()

def main() -> int64:
    try:
        scores: list[int64] = [90, 80]
        return average(scores)
    except ValueError:
        return 1
```

## Common Pitfalls

- Do not rely on automatic inference for empty `[]` or `{}` without context; write `xs: list[int64] = []` and `m: dict[str, int64] = {}`.
- When a variable must store multiple types at runtime, declare `variant[...]`, `optional[...]`, or `A | B` in a storage context upfront; ordinary branch assignments do not automatically merge into a variant.
- `A | B` in a function parameter is a static constraint, not a runtime tagged value.
- Read and write `ref[T]` via `p()`; `cref[T]` dereferences automatically in normal read contexts.
- `str` is a UTF-8 byte sequence; `len(s)` returns the byte length, not the number of Unicode characters.
- Built-in exception constructors such as `ValueError("msg")` should only be used in `raise` statements.
- Modifying the grammar requires regenerating and committing `cyc/grammar/antlr/*`; ordinary documentation and compiler implementation changes do not.
