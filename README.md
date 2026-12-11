<p align="center">
  <img src="logo/cy-lang-logo.png" alt="Cy Programming Language" width="132" />
</p>

<h1 align="center">Cy Programming Language</h1>

<p align="center">
  A Python-styled, statically typed programming language with C++-styled value semantics, deterministic RAII cleanup, and an LLVM/LLJIT backend.
</p>

<p align="center">
  <strong>English</strong> · <a href="README.zh-CN.md">简体中文</a>
</p>

<p align="center">
  <a href="docs/user-guide.md">User Guide</a>
  ·
  <a href="docs/language/grammar.md">Language Grammar</a>
  ·
  <a href="docs/compiler/architecture.md">Architecture</a>
  ·
  <a href="examples/README.md">Examples</a>
</p>

---

## Overview

Cy combines readable, indentation-based Python-like syntax with static typing, deterministic value semantics, and native LLVM compilation. The compiler pipeline (`ANTLR CST -> HIR -> Semantic Analysis -> MIR -> LLVM IR -> LLJIT / Native Build`) is designed to stay modular and inspectable end to end.

### Key Features

- **Python-like Surface Syntax**: Indentation-based blocks, clean function and class definitions, `match` expressions, and comprehensions/iterators.
- **Static Type System**: Fixed-width signed/unsigned integers (`int8`..`int64`, `uint8`..`uint64`), floats (`float32`, `float64`), `bool`, `str`, containers (`list`, `dict`, `set`, `tuple`, `array`), classes with multiple inheritance, protocols/interfaces (`vref`), explicit storage `variant[...]` (`A | B`), references (`ref` / `cref`), and generics with monomorphization.
- **C++-Style Value Semantics & RAII**: Deterministic constructors (`__init__`), destructors (`__del__`), operator overloading, and scoped/dynamic cleanup across normal returns and exception unwind paths.
- **Zero-Cost Exception Handling**: Itanium-ABI-based `invoke` / `landingpad` / `resume` lowering, with Python-style non-throwing destructor boundaries.
- **LLVM / LLJIT Backend & Native Builds**: Execute `.cy` files directly via ORC LLJIT (`./cy run`), inspect optimized IR (`./cy ir -O0..-O3`), or build native executables, object files, and libraries (`./cy build`, including `-g` DWARF debug info).
- **Static TypeFlow Analysis**: Optional flow-sensitive static analysis gate (`--typeflow-return-gate off|audit|enforce|apply`).
- **IDE & Debugging Tooling**: Official [LSP server](https://github.com/bowen-xu/cy-lang-server), [DAP debugger](https://github.com/bowen-xu/cy-lang-dap), and [VS Code extension](https://github.com/bowen-xu/cy-vscode-extension) included as submodules.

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

### Prerequisites

- **Python 3.14**
- **LLVM / Clang** (for compiling the native support IR and building `lljit`)
- **CMake** and a C++17 compiler (for building the `lljit` native library)

### Clone & Install

Clone with submodules:

```bash
git clone --recursive https://github.com/bowen-xu/cy-lang.git
cd cy-lang
```

Install Python dependencies:

```bash
pip install -r requirements.txt
```

Build/install `lljit` (see [`lljit/README.md`](lljit/README.md) for `LLVM_DIR` options):

```bash
pip install -e ./lljit --no-build-isolation
```

### CLI Usage

Run a Cy program with LLJIT:

```bash
./cy run examples/hello.cy
./cy run -O3 benchmarks/fibonacci/fibonacci.cy
```

Emit LLVM IR:

```bash
./cy ir examples/hello.cy
./cy ir -O3 benchmarks/fibonacci/fibonacci.cy
```

Build a native executable (add `-g` for DWARF debug symbols):

```bash
./cy build examples/hello.cy -o hello
./hello

./cy build -g examples/hello.cy -o hello_debug
```

## Ecosystem Repositories

| Repository | Submodule Path | Description |
| --- | --- | --- |
| [`cy-lang`](https://github.com/bowen-xu/cy-lang) | `.` | Cy compiler (`cyc`), `typeflow` analyzer, runtime support, examples, and test suite |
| [`lljit`](https://github.com/bowen-xu/lljit) | `lljit/` | Native `extern "C"` ABI and Python bindings over LLVM ORC LLJIT |
| [`cy-lang-server`](https://github.com/bowen-xu/cy-lang-server) | `lsp/` | Language Server Protocol (LSP) server backed by `cyc.hir` |
| [`cy-lang-dap`](https://github.com/bowen-xu/cy-lang-dap) | `dap/` | Debug Adapter Protocol (DAP) debugger orchestrating `cy build -g` and `lldb-dap` |
| [`cy-vscode-extension`](https://github.com/bowen-xu/cy-vscode-extension) | `vscode-extension/` | VS Code extension providing syntax highlighting, LSP integration, and F5 debugging |

## Project Layout

```text
cy-lang/
  cy                  # Command-line wrapper
  cyc/                # Compiler core (grammar, HIR, semantic analysis, MIR, LLVM codegen)
  typeflow/           # Flow-sensitive static type/effect analyzer
  builtins/           # Built-in Cy modules (print, range, ...)
  support/            # Native C++ support library compiled to LLVM IR
  lljit/              # Submodule: LLVM ORC LLJIT bindings
  lsp/                # Submodule: Cy Language Server (LSP)
  dap/                # Submodule: Cy Debug Adapter (DAP)
  vscode-extension/   # Submodule: VS Code extension
  examples/           # Runnable Cy examples (algorithms, data structures, design patterns)
  benchmarks/         # Performance benchmarks (e.g., Fibonacci vs. C++ / Python)
  tests/              # Unit and integration test suites
  tools/              # Verification, audit, and optimization gate scripts
  docs/               # User guide, language specs, compiler architecture, and research reports
```

## Documentation

- **Getting Started & Language**
  - [User Guide](docs/user-guide.md)
  - [Language Grammar](docs/language/grammar.md)
  - [Overload Resolution](docs/language/overload-resolution.md)
  - [Type Inference](docs/language/type-inference.md)
- **Compiler Architecture**
  - [Code Reading Order](docs/compiler/code-reading-order.md)
  - [Compiler Architecture](docs/compiler/architecture.md)
  - [Compiler Pipeline](docs/compiler/pipeline.md)
  - [HIR](docs/compiler/hir.md) · [MIR](docs/compiler/mir.md) · [Module Loading](docs/compiler/load-semantic-hir.md) · [Interface ABI](docs/compiler/interface-abi.md) · [Caching](docs/compiler/caching.md)
- **Runtime, Tooling & Contributing**
  - [Native Support Library](docs/runtime/support-library.md)
  - [LSP / DAP / VS Code Architecture](docs/tooling/lsp-dap-vscode-architecture.md)
  - [Grammar Maintenance](cyc/grammar/definition/README.md)
  - [Python Coding Standard](docs/contributing/python-coding-standard.md) · [C++ Coding Standard](docs/contributing/cpp-coding-standard.md)

## Running Tests

```bash
python -m compileall -q cyc typeflow tools
python -m pytest -q tests/unit
python -m pytest -q tests/integration
python tools/verify_example_results.py
```

## Status

Cy is under active development. Language details, ABI contracts, and tooling are evolving; please treat the codebase and documentation as a working implementation rather than a frozen specification.

## License

Licensed under the [MIT License](LICENSE).
