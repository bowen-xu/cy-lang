<p align="center">
  <img src="logo/cy-lang-logo.png" alt="Cy Programming Language" width="132" />
</p>

<h1 align="center">Cy Programming Language</h1>

<p align="center">
  A Python-styled, statically typed programming language with C++-styled value semantics.
</p>

<p align="center">
  <a href="User-guide.md">User Guide</a>
  ·
  <a href=".codex/design/grammar.md">Language Grammar</a>
  ·
  <a href=".codex/design/architecture.md">Architecture</a>
  ·
  <a href="web/">Website</a>
</p>

---

## Overview

Cy is an experimental programming language focused on readable syntax, explicit types, deterministic value semantics, and a compiler pipeline that is small enough to understand.

The current implementation includes:

- Python-like surface syntax with indentation-based blocks.
- Static type checking with primitive types, classes, protocols, variants, references, and generics.
- Function overloading, method dispatch, constructors, destructors, and RAII-style cleanup.
- LLVM IR generation through `llvmlite`, with JIT execution and executable build paths.
- A web learning experience with editable examples and semantic syntax highlighting.

## Quick Example

```cy
class Point:
    def __init__(self, x: int64, y: int64):
        self.x = x
        self.y = y

def main() -> int64:
    p = Point(3, 4)
    print("Hello, Cy!")
    return p.x + p.y
```

## Getting Started

Install the Python dependencies:

```bash
pip install -r requirements.txt
```

Run a Cy program:

```bash
./cy run examples/hello.cy
```

Emit LLVM IR:

```bash
./cy ir examples/hello.cy
```

Build an executable:

```bash
./cy build examples/hello.cy -o hello
```

## Learn Cy

Start with the language guide:

- [User Guide](User-guide.md)
- [Grammar Reference](.codex/design/grammar.md)
- [Overload Resolution](.codex/design/overload-resolution.md)

The `examples/` directory contains small programs that exercise individual language features. The `web/` directory contains the website and interactive learning pages.

## Project Layout

```text
cy-lang/
  cy                         # command-line wrapper
  cyc/                       # compiler implementation
    grammar/                 # ANTLR grammar and generated parser
    hir/                     # high-level IR and semantic analysis
    mir/                     # mid-level IR
    codegen/                 # LLVM code generation helpers
  .codex/
    design/                  # development design and architecture
    plans/                   # active implementation plans and open requirements
  examples/                  # runnable Cy examples
  logo/                      # project logo assets
  web/                       # Cy website and learning UI
```

## Documentation

Development design and implementation notes live under `.codex/design/`:

- [Compiler Pipeline](.codex/design/compiler-pipeline.md)
- [Architecture](.codex/design/architecture.md)
- [HIR](.codex/design/hir.md)
- [MIR](.codex/design/mir.md)
- [Caching](.codex/design/caching.md)

Grammar maintenance notes are in [cyc/grammar/definition/README.md](cyc/grammar/definition/README.md).
Open implementation requirements are tracked in
[.codex/plans/unimplemented-requirements.md](.codex/plans/unimplemented-requirements.md).

## Status

Cy is under active development. The language, compiler internals, and web learning tools are still evolving, so examples and documentation should be treated as the current working shape of the project rather than a frozen specification.
