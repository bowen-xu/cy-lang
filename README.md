<p align="center">
  <img src="docs/logo/cy-lang-logo.png" alt="Cy Programming Language" width="132" />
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

> [!WARNING]
> **Experimental Project — Do Not Use in Production.**
> Cy is an active personal experiment built largely with the assistance of LLM coding agents. It is not production-ready and may contain undiscovered bugs or incomplete corner cases. See [Project Status & Author's Note](#project-status--authors-note) for context.

## Overview

Cy combines readable, indentation-based Python-like syntax with static typing, deterministic value semantics, and native LLVM compilation. The compiler pipeline (`ANTLR CST -> HIR -> Semantic Analysis -> MIR -> LLVM IR -> LLJIT / Native Build`) is designed to stay modular and inspectable end to end.

### Key Features

- **Python-like Surface Syntax**: Indentation-based blocks, clean function and class definitions, `match` expressions, and comprehensions/iterators.
- **Static Type System**: Fixed-width signed/unsigned integers (`int8`..`int64`, `uint8`..`uint64`), floats (`float32`, `float64`), `bool`, `str`, containers (`list`, `dict`, `set`, `tuple`, `array`), classes with multiple inheritance, protocols/interfaces (`vref`), explicit storage `variant[...]` (`A | B`), references (`ref` / `cref`), and generics with monomorphization.
- **C++-Style Value Semantics & RAII**: Deterministic constructors (`__init__`), destructors (`__del__`), operator overloading, and scoped/dynamic cleanup across normal returns and exception unwind paths.
- **Zero-Cost Exception Handling**: Itanium-ABI-based `invoke` / `landingpad` / `resume` lowering, with Python-style non-throwing destructor boundaries.
- **LLVM / LLJIT Backend & Native Builds**: Execute `.cy` files directly via ORC LLJIT (`./cy run`), inspect optimized IR (`./cy ir -O0..-O3`), or build native executables, object files, and libraries (`./cy build`, including `-g` DWARF debug info).
- **Unified `.cylib` Library Artifacts & Decoupled Standard Library**: Package reusable libraries with static or native dynamic linkage into a single `.cylib` format (`./cy build --emit cylib`) paired with read-only fingerprinted `.cyi` stubs (`./cy inspect`) and on-demand `.cyd` dynamic caches (`--cylib-dynamic`). Standard types (`slice`, `str`, `list[T]`, `dict[K, V]`, `set[T]`, views, iterators) ship as ordinary Cy classes in `stdlib/std.cylib`.
- **TypeFlow Type Inference Engine (WIP)**: A flow-sensitive analysis and type inference tool under development, intended to drive Cy's type inference in the future; it is not yet fully integrated into `cyc`'s main type inference pass and is currently exposed as an optional static gate (`--typeflow-return-gate off|audit|enforce|apply`).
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

## Getting Started (Manual Environment Setup)

> [!NOTE]
> Cy does **not** currently provide an automated installer or prebuilt binary packages. To run demos or develop locally, set up the toolchain manually following the steps below.

### 1. Prerequisites

- **Python 3.14** (a dedicated Conda or virtual environment is strongly recommended)
- **LLVM** (with `LLVMConfig.cmake` headers/libraries, `clang`, and `lld`; LLVM 22.x is the primary tested toolchain, and `lldb-dap` is needed if you also want DAP debugging)
- **CMake** and a **C++17 compiler** (for building the native `lljit` library)

Example system setup:

```bash
# macOS (Homebrew)
brew install llvm lld cmake

# Create and activate a Python 3.14 environment (e.g. with Conda / Miniforge)
conda create -n cylang python=3.14
conda activate cylang
```

On Linux, install `clang`, `llvm-dev`, `lld`, `cmake`, and `build-essential` (or your distribution's equivalents) and activate a Python 3.14 environment.

### 2. Clone the Repository with Submodules

```bash
git clone --recursive https://github.com/bowen-xu/cy-lang.git
cd cy-lang
```

If you already cloned without `--recursive`, initialize the submodules afterward:

```bash
git submodule update --init --recursive
```

### 3. Install Python Dependencies

```bash
pip install -r requirements.txt
```

If you also plan to run the test suite or linters:

```bash
pip install pytest ruff basedpyright
```

### 4. Build & Install the `lljit` Native Backend

Point `LLVM_DIR` to the directory containing `LLVMConfig.cmake` and build `lljit` against your active Python environment:

```bash
# macOS (Homebrew):
export LLVM_DIR="$(brew --prefix llvm)/lib/cmake/llvm"
# Linux / custom LLVM:
# export LLVM_DIR=/path/to/llvm/lib/cmake/llvm

pip install -e ./lljit --no-build-isolation
```

Verify that `lljit` loads and executes native JIT code:

```bash
python -c "from lljit.verify import verify_smoke; print(verify_smoke().format())"
```

*(Note: If you later edit C++ files under `support/`, rebuild `lljit` so its embedded support-runtime source hash stays in sync. See [`lljit/README.md`](lljit/README.md) for more build options.)*

### 5. Run Your First Demo (and Optional Global `cy` Command)

The `./cy` wrapper script runs `python -m cyc.main` using the active `python` on your `PATH`. First verify inside the repository with the built-in hello example:

```bash
./cy run examples/hello.cy
```

*(Optional)* To run `cy` from **any directory** without typing `./cy`, add the `cy-lang` checkout directory to your shell `PATH` (or symlink `cy` into a directory already on `PATH`), making sure your Python 3.14 environment is active when invoking it:

```bash
# Example for ~/.zshrc or ~/.bashrc
export PATH="/path/to/cy-lang:$PATH"
```

Now create a small demo file `demo.cy` anywhere:

```cy
class Point:
    def __init__(self, x: int64, y: int64):
        self.x = x
        self.y = y

def main() -> int64:
    p = Point(20, 22)
    print("sum =", p.x + p.y)
    return 0
```

Run it directly via LLJIT, inspect LLVM IR, or build a standalone native executable:

```bash
# Execute via LLJIT (supports -O0, -O1, -O2, -O3)
./cy run demo.cy
./cy run -O3 benchmarks/fibonacci/fibonacci.cy

# Inspect generated LLVM IR
./cy ir demo.cy
./cy ir -O3 benchmarks/fibonacci/fibonacci.cy

# Compile to a native executable (add -g for DWARF debug info)
./cy build demo.cy -o demo
./demo

./cy build -g demo.cy -o demo_debug

# Unchanged targets are skipped: build and run record their inputs and reuse the result
./cy build demo.cy -o demo            # prints "Up to date:" when nothing changed
./cy build demo.cy -o demo --force-build
./cy build demo.cy -o demo --explain     # say why the target is rebuilt or left alone
./cy build demo.cy -o demo --verify-cache # rebuild an unchanged target and compare the result
./cy cache status                     # cache location and size (also: prune [--days N], clear)

# Package a library into a unified .cylib (+ read-only .cyi) and inspect it
./cy build --emit cylib mylib.cy -o mylib.cylib
./cy build --emit cylib --cylib-linkage dynamic mylib.cy -o mylib.cylib
./cy run --cylib-dynamic mylib app.cy
./cy inspect mylib.cylib
./cy inspect --check-cyi mylib.cyi mylib.cylib
./cy inspect --emit-cyi mylib.cylib
```

`cy build` and `cy run` keep a build stamp per target under `CY_CACHE_DIR` (default `.cache/cy`). A target is rebuilt when any source it read, any import resolution, an option, the compiler distribution, or the native toolchain changed, or when its artifact was deleted or modified; otherwise it is reused as is. See [`docs/compiler/caching.md`](docs/compiler/caching.md).

## IDE & Debugging Support (LSP / DAP / VS Code)

<p align="center">
  <img src="docs/assets/vscode-debug-demo.gif" alt="Cy VS Code Debugging Demo" width="840" />
</p>

Cy ships with an integrated editor and debugging stack maintained as submodules:

- **LSP (`lsp/` — `cy-lang-server`)**: Diagnostics, semantic tokens, hover, go-to-definition, references, document symbols, completion, and signature help backed directly by `cyc.hir`.
- **DAP (`dap/` — `cy-lang-dap`)**: Source-level debugging over `cy build -g` (DWARF + sidecar debug manifest) and LLVM's `lldb-dap`, with a cancellable status-bar build progress that follows compiler stages and reports an unchanged program as already up to date, compile errors listed in the Debug Console as links to the source line, clean `Locals`/`Globals` views, container/variant/class formatters, Cy exception breakpoints, and watch evaluation.
- **VS Code Extension (`vscode-extension/`)**: TextMate syntax highlighting generated directly from `Cy.g4` (so highlighting stays in sync with the grammar), LSP integration, editor title Run/Debug buttons, zero-config `F5` debugging, and a Debug Console that opens by itself when the debug build fails.

> [!NOTE]
> Because Cy is still under active development, the VS Code extension is **not yet published to the official Visual Studio Code Marketplace**.

If you would like to try it locally, install the Python language/debug servers and package & install the extension from the submodule:

```bash
# 1. Install LSP and DAP packages into your Cy Python environment
pip install -e ./lsp -e ./dap

# 2. Build and package the VS Code extension locally
cd vscode-extension
npm install
npm run build
npx @vscode/vsce package

# 3. Install the generated .vsix into VS Code
code --install-extension cy-vscode-extension-*.vsix
```

Then configure your VS Code User Settings (`settings.json`) so the extension can locate your Python 3.14 environment, local `cy-lang` checkout, and `lldb-dap` when you open any `.cy` folder outside `cy-lang`:

```json
{
  "cy.pythonPath": "/path/to/your/cylang/bin/python",
  "cy.compilerRoot": "/path/to/cy-lang",
  "cy.lldbDapPath": "/path/to/llvm/bin/lldb-dap"
}
```

Once configured, open any `.cy` file in VS Code to get syntax highlighting, diagnostics, completion, hover, go-to-definition, the Run/Debug buttons in the editor title bar, and zero-config `F5` debugging. Alternatively, open `vscode-extension/` in VS Code and press `F5` to launch an Extension Development Host. See [`vscode-extension/README.md`](vscode-extension/README.md) for all settings.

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
  cyc/                # Compiler core (grammar, HIR, semantic analysis, MIR, LLVM codegen, cylib)
  stdlib/             # Decoupled Cy standard library (std.cylib, std.cyi, slice/str/list/dict/set)
  typeflow/           # Flow-sensitive type inference engine (WIP; not yet fully integrated into cyc)
  builtins/           # Built-in Cy modules (print, range, ...)
  support/            # Minimal native C++ support runtime embedded into lljit
  lljit/              # Submodule: LLVM ORC LLJIT bindings
  lsp/                # Submodule: Cy Language Server (LSP)
  dap/                # Submodule: Cy Debug Adapter (DAP)
  vscode-extension/   # Submodule: VS Code extension
  examples/           # Runnable Cy examples (algorithms, data structures, design patterns)
  benchmarks/         # Performance benchmarks (e.g., Fibonacci vs. C++ / Python)
  tests/              # Unit and integration test suites
  tools/              # Verification, stdlib bootstrap, audit, and optimization gate scripts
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
  - [Unified `.cylib` Artifacts & Standard Library](docs/compiler/cylib-and-stdlib.md)
  - [HIR](docs/compiler/hir.md) · [MIR](docs/compiler/mir.md) · [Module Loading](docs/compiler/load-semantic-hir.md) · [Interface ABI](docs/compiler/interface-abi.md) · [Caching](docs/compiler/caching.md)
- **Runtime & Tooling**
  - [Native Support Library](docs/runtime/support-library.md)
  - [LSP / DAP / VS Code Architecture](docs/tooling/lsp-dap-vscode-architecture.md)
  - [Grammar Maintenance](cyc/grammar/definition/README.md)

## Running Tests

```bash
python -m compileall -q cyc typeflow tools
python -m pytest -q tests/unit
python -m pytest -q tests/integration
python tools/verify_example_results.py
```

## Project Status & Author's Note

### Experimental Status & Development Pace

Cy is currently **experimental** and **must not be used for production workloads**. Language design details, ABI contracts, and tooling are still evolving; treat the codebase and documentation as a work in progress rather than a frozen specification.

Because my schedule is very tight and I have almost no dedicated time to work on Cy, progress happens only in spare moments, and **I cannot guarantee that this project will ever reach completion or production readiness**. If you genuinely want a language like this to mature quickly into a production tool, please do not wait on me to drive it forward—you are very welcome to fork the repository and build on top of this code (it is released under the **MIT License** specifically to give developers maximum freedom). Even so, I chose to open-source the project at an early stage in the hope that it can serve as a useful reference for interested developers.

### Motivation & Non-Goals

Cy is a personal project built to explore and validate my own ideas about programming language design, largely for learning (though I do hope it can eventually mature into a practical, production-capable language). Projects in a similar space—such as **Mojo** and **Codon**—have served as useful references and inspiration along the way, even though I originally conceived this idea and began early experiments before those projects existed (outside this repository).

Like most personal language projects, Cy grew out of curiosity and dissatisfaction with aspects of existing languages—something that is inevitably tied to personal taste. Plenty of people will disagree with choices made in Cy, and I regularly find myself dissatisfied with earlier design decisions in Cy and revisiting them. Cy is **not** built to compete with Mojo, Codon, or any other language; I have little interest in exhaustive feature-by-feature comparisons or proving that Cy can replace anything. Above all, this project is **for fun**—a concrete way to test ideas and deepen my understanding of programming languages and compilers.

### Compiler Implementation & Future Rewrite

The compiler is currently implemented in **Python** to maximize iteration speed and development ergonomics while the language semantics, IRs, and ABI contracts are still evolving. In the longer term—once the language design and implementation mature—I plan to rewrite the compiler in **C++, Rust, or another systems language** for faster compilation performance and lighter distribution.

### LLM-Assisted Development & Quality Roadmap

Thanks to LLM coding agents, I have been able to make steady progress on this project in small pockets of spare time alongside a busy schedule. The majority of the codebase was written with the assistance of LLM coding agents—which also means there may be subtle bugs and unreviewed edge cases lurking in the implementation.

My development plan is deliberate:

1. **Build out the full architecture first**: Establish the language design, compiler pipeline, runtime, and tooling end to end according to my architectural blueprint.
2. **Deep human review and hardening**: Once I have dedicated blocks of time at a major milestone, perform thorough manual review and refactoring to ensure code quality, soundness, and robustness.
3. **Ongoing human-in-the-loop maintenance**: Continue maintaining and evolving the project with coding agents handling localized changes under human review.

### Why Build a Programming Language in the Age of LLMs?

Some argue that LLMs have killed human programming and removed the need for new programming languages. I see a compelling positive side as well: LLMs dramatically lower the cost of building and maintaining a new language, as well as bootstrapping its surrounding ecosystem.

In many situations where code is merely a means to an end—just getting a task solved—LLM-generated code is already good enough. Yet in other domains, **the code itself is the goal**: architecture, readability, implementation details, and runtime efficiency all matter deeply. In those cases, LLMs remain an assistant—drafting code or applying edits that humans carefully review and iterate on—and the intrinsic quality of the programming language itself still matters. That belief is one of the main reasons I keep working on Cy in my spare time.

## License

Licensed under the [MIT License](LICENSE).
