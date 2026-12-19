<p align="center">
  <img src="docs/logo/cy-lang-logo.png" alt="Cy Programming Language" width="132" />
</p>

<h1 align="center">Cy 编程语言</h1>

<p align="center">
  一门融合 Python 风格语法、静态类型系统与 C++ 风格值语义（RAII / 零成本异常）的实验性编程语言，基于 LLVM / LLJIT 构建。
</p>

<p align="center">
  <a href="README.md">English</a> · <strong>简体中文</strong>
</p>

<p align="center">
  <a href="docs/user-guide.zh-CN.md">用户指南</a>
  ·
  <a href="docs/language/grammar.zh-CN.md">语法规范</a>
  ·
  <a href="docs/compiler/architecture.zh-CN.md">编译器架构</a>
  ·
  <a href="examples/README.zh-CN.md">示例集</a>
</p>

---

> [!WARNING]
> **实验性项目，请勿用于生产环境。**
> Cy 是一个正在演进中的个人实验项目，大部分代码是在 LLM Coding Agents 辅助下完成的，可能存在尚未发现的漏洞与边界问题。详情见下方 [项目状态与作者的话](#项目状态与作者的话)。

## 简介

Cy 致力于在保持接近 Python 的清晰缩进语法的同时，提供静态类型检查、确定性值语义、RAII 析构与原生 LLVM 代码生成。编译器采用清晰分层的流水线（`ANTLR CST -> HIR -> 语义分析 -> MIR -> LLVM IR -> LLJIT / 原生构建`），便于阅读、调试与扩展。

### 核心特性

- **Python 风格语法**：基于缩进的代码块、简洁的函数与类声明、`match` 模式匹配及迭代器协议。
- **静态类型系统**：定长有/无符号整数（`int8`..`int64`、`uint8`..`uint64`）、浮点（`float32`、`float64`）、`bool`、`str`、容器（`list`、`dict`、`set`、`tuple`、`array`）、多继承类、协议与 `vref` 动态派发、显式存储 `variant[...]`（`A | B`）、显式引用（`ref` / `cref`）以及泛型单态化。
- **C++ 风格值语义与 RAII**：确定性构造（`__init__`）与析构（`__del__`）、运算符重载，以及覆盖正常返回和异常展开的作用域/动态清理。
- **零成本异常处理**：基于 Itanium ABI 的 `invoke` / `landingpad` / `resume` 降低路径，并采用 Python 风格的不可外抛析构边界。
- **LLVM / LLJIT 与原生构建**：支持通过 ORC LLJIT 直接运行（`./cy run`）、输出优化后的 LLVM IR（`./cy ir -O0..-O3`），或构建原生可执行文件与库（`./cy build`，支持 `-g` 生成 DWARF 调试信息）。
- **统一 `.cylib` 库产物与标准库解耦**：支持将可复用库以静态或原生动态形态统一打包为 `.cylib`（`./cy build --emit cylib`），配套带指纹的只读 `.cyi` 存根（`./cy inspect`）与按需派生的本地 `.cyd` 动态缓存（`--cylib-dynamic`）。`slice`、`str`、`list[T]`、`dict[K, V]`、`set[T]`、字典视图与迭代器均作为普通 Cy 类封装在 `stdlib/std.cylib` 中。
- **TypeFlow 类型推断引擎（开发中）**：计划用于 Cy 类型推断的流敏感分析工具，目前尚未完全融合到 `cyc` 编译器的主线类型推断机制中，现阶段以可选静态分析门禁（`--typeflow-return-gate off|audit|enforce|apply`）形式接入。
- **完整 IDE 与调试生态**：配套官方 [LSP 语言服务器](https://github.com/bowen-xu/cy-lang-server)、[DAP 调试器](https://github.com/bowen-xu/cy-lang-dap) 与 [VS Code 扩展](https://github.com/bowen-xu/cy-vscode-extension)（均以 Git 子模块形式集成）。

## 快速示例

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

## 快速开始（手动配置开发环境）

> [!NOTE]
> 目前项目**尚未提供自动安装脚本或预编译二进制包**。如果你想在本地跑通 Demo 或尝试开发，请按以下步骤手动配置环境。

### 1. 准备前置工具链

- **Python 3.14**（强烈建议使用 Conda / Miniforge 或独立虚拟环境）
- **LLVM**（需包含 `LLVMConfig.cmake` 开发文件、`clang` 与 `lld`；当前主要在 LLVM 22.x 下测试；如需使用 DAP 调试，还需 `lldb-dap`）
- **CMake** 与 **C++17 编译器**（用于编译 `lljit` 原生库）

环境准备示例：

```bash
# macOS（Homebrew）
brew install llvm lld cmake

# 创建并激活 Python 3.14 环境（以 Conda / Miniforge 为例）
conda create -n cylang python=3.14
conda activate cylang
```

Linux 用户请通过系统包管理器安装 `clang`、`llvm-dev`、`lld`、`cmake` 和 `build-essential`（或对应发行版包），并激活 Python 3.14 环境。

### 2. 克隆仓库（含子模块）

```bash
git clone --recursive https://github.com/bowen-xu/cy-lang.git
cd cy-lang
```

如果克隆时忘了加 `--recursive`，可以在仓库根目录补拉子模块：

```bash
git submodule update --init --recursive
```

### 3. 安装 Python 依赖

```bash
pip install -r requirements.txt
```

如果还需要运行测试或静态检查，可额外安装：

```bash
pip install pytest ruff basedpyright
```

### 4. 编译并安装 `lljit` 原生后端

将 `LLVM_DIR` 指向包含 `LLVMConfig.cmake` 的目录，并在当前 Python 环境中构建安装 `lljit`：

```bash
# macOS（Homebrew）：
export LLVM_DIR="$(brew --prefix llvm)/lib/cmake/llvm"
# Linux 或自定义 LLVM 路径：
# export LLVM_DIR=/path/to/llvm/lib/cmake/llvm

pip install -e ./lljit --no-build-isolation
```

运行冒烟测试确认 `lljit` 加载正常：

```bash
python -c "from lljit.verify import verify_smoke; print(verify_smoke().format())"
```

*（提示：如果之后修改了 `support/` 下的 C++ 源码，需要重新编译一次 `lljit` 以同步内置的支持库源码哈希。更多构建说明见 [`lljit/README.zh-CN.md`](lljit/README.zh-CN.md)。）*

### 5. 编写并运行第一个 Demo（及可选配置全局 `cy` 命令）

仓库根目录的 `./cy` 脚本会直接调用当前 `PATH` 中的 `python -m cyc.main`。先在仓库根目录运行自带的 hello 示例验证整条链路：

```bash
./cy run examples/hello.cy
```

*（可选）* 如果希望在**电脑任意目录**直接输入 `cy`（而不用每次切回仓库目录写 `./cy`），可以把 `cy-lang` 根目录加入 shell 的 `PATH`（或软链到 `/usr/local/bin/cy`），使用时保持对应的 Python 3.14 环境处于激活状态即可：

```bash
# 写入 ~/.zshrc 或 ~/.bashrc
export PATH="/path/to/cy-lang:$PATH"
```

接着在任意目录新建一个 `demo.cy`：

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

使用 `./cy`（或配置 `PATH` 后的 `cy`）直接通过 LLJIT 运行、查看 LLVM IR 或编译成独立原生可执行文件：

```bash
# 通过 LLJIT 直接运行（支持 -O0 / -O1 / -O2 / -O3）
./cy run demo.cy
./cy run -O3 benchmarks/fibonacci/fibonacci.cy

# 查看生成的 LLVM IR
./cy ir demo.cy
./cy ir -O3 benchmarks/fibonacci/fibonacci.cy

# 编译为原生可执行文件（加 -g 生成 DWARF 调试符号）
./cy build demo.cy -o demo
./demo

./cy build -g demo.cy -o demo_debug

# 未变更的目标会被跳过：build 与 run 记录输入并复用结果
./cy build demo.cy -o demo            # 没有变化时输出 "Up to date:"
./cy build demo.cy -o demo --force-build
./cy build demo.cy -o demo --explain     # 说明目标为何重建或保持不变
./cy build demo.cy -o demo --verify-cache # 重建未变更的目标并比较结果
./cy cache status                     # 缓存位置与占用（另有 prune [--days N]、clear）

# 将库打包为统一 .cylib（自动导出只读 .cyi）并进行检查
./cy build --emit cylib mylib.cy -o mylib.cylib
./cy build --emit cylib --cylib-linkage dynamic mylib.cy -o mylib.cylib
./cy run --cylib-dynamic mylib app.cy
./cy inspect mylib.cylib
./cy inspect --check-cyi mylib.cyi mylib.cylib
./cy inspect --emit-cyi mylib.cylib
```

`cy build` 与 `cy run` 在 `CY_CACHE_DIR`（默认 `.cache/cy`）下为每个目标保留一份构建戳。当它读过的任何源文件、任何导入解析结果、某个选项、编译器分发或原生工具链发生变化，或者产物被删除、被修改时，目标会重新构建；否则原样复用。详见 [`docs/compiler/caching.zh-CN.md`](docs/compiler/caching.zh-CN.md)。

## IDE 与调试支持（LSP / DAP / VS Code）

<p align="center">
  <img src="docs/assets/vscode-debug-demo.gif" alt="Cy VS Code 调试演示" width="840" />
</p>

Cy 配套了一整套编辑器语言服务与源码级调试工具，均以子模块形式维护：

- **LSP（`lsp/` — `cy-lang-server`）**：直接复用 `cyc.hir` 前端，提供实时诊断、语义高亮、悬停提示、跳转定义、查找引用、文档大纲、代码补全与签名帮助。
- **DAP（`dap/` — `cy-lang-dap`）**：串联 `cy build -g`（DWARF 调试信息 + 侧车清单）与 LLVM `lldb-dap`，提供随编译阶段变化、可取消的状态栏构建进度（程序未变更时报告为已是最新），编译错误在 Debug Console 中以源码行链接列出，并提供干净的 `Locals`/`Globals` 变量视图、容器/variant/class 树形格式化、Cy 异常断点以及 Watch 表达式求值。
- **VS Code 插件（`vscode-extension/`）**：直接从 `Cy.g4` 语法定义自动生成的 TextMate 语法高亮（与编译器语法保持同步）、LSP 集成、编辑器右上角 Run/Debug 按钮、零配置 `F5` 调试，以及调试构建失败时自动打开的 Debug Console。

> [!NOTE]
> 由于当前项目仍处于早期发展阶段，VS Code 插件**尚未上架 VS Code 官方插件市场**。

如果开发者有兴趣抢先体验，可以在本地自行构建、打包 `.vsix` 并安装到 VS Code：

```bash
# 1. 在 Cy 所用的 Python 环境中安装 LSP 与 DAP
pip install -e ./lsp -e ./dap

# 2. 本地构建并打包 VS Code 插件
cd vscode-extension
npm install
npm run build
npx @vscode/vsce package

# 3. 将生成的 .vsix 安装到 VS Code
code --install-extension cy-vscode-extension-*.vsix
```

安装完成后，在 VS Code 用户配置（`settings.json`）中指明你的 Python 3.14 解释器、本地 `cy-lang` 路径与 `lldb-dap` 路径，即可在任意外部项目目录中直接使用：

```json
{
  "cy.pythonPath": "/path/to/your/cylang/bin/python",
  "cy.compilerRoot": "/path/to/cy-lang",
  "cy.lldbDapPath": "/path/to/llvm/bin/lldb-dap"
}
```

配置完毕后，在 VS Code 中打开任意 `.cy` 文件即可直接使用语法高亮、实时诊断、补全、悬停、跳转定义、右上角 Run/Debug 按钮以及零配置 `F5` 单步调试。你也可以直接在 VS Code 中打开 `vscode-extension/` 目录并按 `F5` 启动扩展调试宿主。更多配置项见 [`vscode-extension/README.zh-CN.md`](vscode-extension/README.zh-CN.md)。

## 生态子仓库

| 仓库 | 子模块路径 | 说明 |
| --- | --- | --- |
| [`cy-lang`](https://github.com/bowen-xu/cy-lang) | `.` | Cy 编译器核心（`cyc`）、`typeflow` 类型推断引擎（开发中）、支持库、示例与测试集 |
| [`lljit`](https://github.com/bowen-xu/lljit) | `lljit/` | 基于 LLVM ORC LLJIT 的原生 C ABI 与 Python 绑定 |
| [`cy-lang-server`](https://github.com/bowen-xu/cy-lang-server) | `lsp/` | 复用 `cyc.hir` 的 Cy LSP 语言服务器 |
| [`cy-lang-dap`](https://github.com/bowen-xu/cy-lang-dap) | `dap/` | 基于 `cy build -g` 与 `lldb-dap` 的 Cy 调试适配器 |
| [`cy-vscode-extension`](https://github.com/bowen-xu/cy-vscode-extension) | `vscode-extension/` | VS Code 插件（语法高亮、LSP、F5 源码级调试） |

## 目录结构

```text
cy-lang/
  cy                  # 命令行入口脚本
  cyc/                # 编译器核心（语法、HIR、语义分析、MIR、LLVM 代码生成、cylib）
  stdlib/             # 解耦后的 Cy 标准库（std.cylib、std.cyi 及 slice/str/list/dict/set 源码）
  typeflow/           # 流敏感类型推断引擎（开发中，尚未完全接入 cyc 主线）
  builtins/           # 内建 Cy 模块（print、range 等）
  support/            # 内嵌于 lljit 的最小原生 C++ 支持运行时源码
  lljit/              # 子模块：LLVM ORC LLJIT 绑定
  lsp/                # 子模块：Cy 语言服务器（LSP）
  dap/                # 子模块：Cy 调试适配器（DAP）
  vscode-extension/   # 子模块：VS Code 插件
  examples/           # 可运行 Cy 示例（算法、数据结构、设计模式）
  benchmarks/         # 性能基准测试（如 Fibonacci 对比 C++ / Python）
  tests/              # 单元测试与集成测试集
  tools/              # 验证、标准库自举构建、审计与优化门禁脚本
  docs/               # 用户指南、语言规范、编译器架构与研究报告
```

## 文档导航

- **入门与语言规范**：[用户指南](docs/user-guide.zh-CN.md) · [语法规范](docs/language/grammar.zh-CN.md) · [重载解析](docs/language/overload-resolution.zh-CN.md) · [类型推断](docs/language/type-inference.zh-CN.md)
- **编译器内部设计**：[代码阅读顺序](docs/compiler/code-reading-order.zh-CN.md) · [架构总览](docs/compiler/architecture.zh-CN.md) · [编译流水线](docs/compiler/pipeline.zh-CN.md) · [统一 `.cylib` 产物与标准库](docs/compiler/cylib-and-stdlib.zh-CN.md) · [HIR](docs/compiler/hir.zh-CN.md) · [MIR](docs/compiler/mir.zh-CN.md) · [模块加载](docs/compiler/load-semantic-hir.zh-CN.md) · [Interface ABI](docs/compiler/interface-abi.zh-CN.md) · [缓存设计](docs/compiler/caching.zh-CN.md)
- **运行时与工具链**：[原生支持库](docs/runtime/support-library.zh-CN.md) · [LSP / DAP / VS Code 架构](docs/tooling/lsp-dap-vscode-architecture.zh-CN.md) · [语法维护说明](cyc/grammar/definition/README.zh-CN.md)

## 运行测试

```bash
python -m compileall -q cyc typeflow tools
python -m pytest -q tests/unit
python -m pytest -q tests/integration
python tools/verify_example_results.py
```

## 项目状态与作者的话

### 实验性声明与开发节奏

Cy 目前仍处于**实验阶段**，**请勿用于任何生产用途**。语言细节、ABI 契约和周边工具仍在持续演进，请将当前代码库和文档视为进行中的实现，而非定稿规范。

由于我的日常时间非常紧张，几乎没有精力专门投入推进这个项目，只能偶尔抽空做一点，因此**无法保证这个项目最终能够完成或走向成熟**。如果你真的希望这样一门语言能尽快成熟并成为生产力工具，最好不要等待我来开发和推进；如果有兴趣，非常欢迎直接基于我的代码继续开发（本项目采用 **MIT 协议**，正是为了给开发者最大的自由度）。尽管如此，我仍然选择在早期阶段公开代码，希望能给有兴趣的开发者提供一些参考。

### 初衷与非目标

这是一个个人项目，初衷是实现并验证我自己对编程语言设计的一些想法，很大程度上出于学习目的（当然，我也希望它有朝一日能成熟为一门真正可用的生产力语言）。类似方向的项目包括 **Mojo**、**Codon** 等，开发过程中我参考并受到了它们的启发——尽管我产生这一想法并着手做早期尝试，实际上还要早于 Mojo 和 Codon（只是并不在当前这个仓库里）。

和许多个人语言项目一样，Cy 源于学习热情以及对现有编程语言某些方面的不满——这在很大程度上关乎个人品味。必然会有人对 Cy 的设计不满，我自己也时常对 Cy 某个阶段的设计感到不满并推翻重来。这个项目并不是为了与 Mojo、Codon 或其他任何语言竞争而生的，因此我对做详尽的横向对比或证明“能替代谁”并没有兴趣。归根结底，做 Cy 主要是 **for fun**，借此验证想法、深化对编程语言与编译器的理解。

### 编译器实现语言与未来重写规划

为了在早期探索阶段追求更高的开发与迭代效率，当前编译器采用 **Python** 实现。按照长期规划，待语言设计与核心实现相对成熟稳定后，未来计划使用 **C++、Rust 或其他系统级语言**进行重写，以获得更好的编译期性能与更轻量的分发体验。

### 借助 LLM Coding Agents 的开发方式与质量路线

多亏了 LLM Coding Agents，我才能在繁忙日程中利用零碎的业余时间持续推进这个项目。项目的大部分代码是在 LLM Coding Agents 的辅助下完成的，但也正因如此，实现中可能潜藏着不少漏洞与未覆盖的边界情况。

我的整体推进思路很明确：

1. **先搭完整框架**：按照我设计的整体架构，先把语言特性、编译流水线、运行时与周边工具链跑通成形；
2. **阶段性人工深度审阅与加固**：等有大块空闲时间时，在关键阶段对核心代码进行系统的人工 Review 与重构，确保代码本身的质量与健壮性；
3. **人机协同维护**：在基础稳固之后，再由 Coding Agents 配合人工审核，负责日常维护与局部迭代。

### 为什么在 LLM 时代还要做一门新语言？

有人觉得 LLM 终结了人类编程，也让新编程语言失去了存在的必要。但我反而看到了它积极的一面：开发和维护一门新编程语言变得容易得多，构建周边生态的成本也在大幅下降。

在许多“代码只是手段、解决问题才是目的”的场景下，LLM 直接生成的代码已经足够好用；但在另一些场景里，**代码本身就是目的**——架构设计、代码质量、实现方式与细节都至关重要。此时 LLM 仍然只能扮演辅助角色（帮忙打草稿，或按指令修改并由人审阅和反复打磨），而编程语言本身的设计质量（包括易读性、运行效率等）依然举足轻重。这也是我在闲暇时持续推进 Cy 的原因之一。

## 开源许可

本项目采用 [MIT License](LICENSE) 开源。
