<p align="center">
  <img src="logo/cy-lang-logo.png" alt="Cy Programming Language" width="132" />
</p>

<h1 align="center">Cy 编程语言</h1>

<p align="center">
  一门融合 Python 风格语法、静态类型系统与 C++ 风格值语义（RAII / 零成本异常）的实验性编程语言，基于 LLVM / LLJIT 构建。
</p>

<p align="center">
  <a href="README.md">English</a> · <strong>简体中文</strong>
</p>

<p align="center">
  <a href="docs/user-guide.md">用户指南</a>
  ·
  <a href="docs/language/grammar.md">语法规范</a>
  ·
  <a href="docs/compiler/architecture.md">编译器架构</a>
  ·
  <a href="examples/README.md">示例集</a>
</p>

---

## 简介

Cy 致力于在保持接近 Python 的清晰缩进语法的同时，提供静态类型检查、确定性值语义、RAII 析构与原生 LLVM 代码生成。编译器采用清晰分层的流水线（`ANTLR CST -> HIR -> 语义分析 -> MIR -> LLVM IR -> LLJIT / 原生构建`），便于阅读、调试与扩展。

### 核心特性

- **Python 风格语法**：基于缩进的代码块、简洁的函数与类声明、`match` 模式匹配及迭代器协议。
- **静态类型系统**：定长有/无符号整数（`int8`..`int64`、`uint8`..`uint64`）、浮点（`float32`、`float64`）、`bool`、`str`、容器（`list`、`dict`、`set`、`tuple`、`array`）、多继承类、协议与 `vref` 动态派发、显式存储 `variant[...]`（`A | B`）、显式引用（`ref` / `cref`）以及泛型单态化。
- **C++ 风格值语义与 RAII**：确定性构造（`__init__`）与析构（`__del__`）、运算符重载，以及覆盖正常返回和异常展开的作用域/动态清理。
- **零成本异常处理**：基于 Itanium ABI 的 `invoke` / `landingpad` / `resume` 降低路径，并采用 Python 风格的不可外抛析构边界。
- **LLVM / LLJIT 与原生构建**：支持通过 ORC LLJIT 直接运行（`./cy run`）、输出优化后的 LLVM IR（`./cy ir -O0..-O3`），或构建原生可执行文件与库（`./cy build`，支持 `-g` 生成 DWARF 调试信息）。
- **TypeFlow 静态分析**：内置流敏感静态类型/效应分析器，可通过 `--typeflow-return-gate` 启用审计或门禁。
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

## 快速开始

### 环境要求

- **Python 3.14**
- **LLVM / Clang**（用于编译原生支持库 IR 及构建 `lljit`）
- **CMake** 与 **C++17 编译器**（用于构建 `lljit` 原生库）

### 克隆与安装

连同子模块一起克隆：

```bash
git clone --recursive https://github.com/bowen-xu/cy-lang.git
cd cy-lang
```

安装 Python 依赖：

```bash
pip install -r requirements.txt
```

构建并安装 `lljit`（`LLVM_DIR` 配置见 [`lljit/README.md`](lljit/README.md)）：

```bash
pip install -e ./lljit --no-build-isolation
```

### 常用命令

通过 LLJIT 运行：

```bash
./cy run examples/hello.cy
./cy run -O3 benchmarks/fibonacci/fibonacci.cy
```

查看 LLVM IR：

```bash
./cy ir examples/hello.cy
./cy ir -O3 benchmarks/fibonacci/fibonacci.cy
```

构建原生可执行文件（加 `-g` 生成 DWARF 调试符号）：

```bash
./cy build examples/hello.cy -o hello
./hello

./cy build -g examples/hello.cy -o hello_debug
```

## 生态子仓库

| 仓库 | 子模块路径 | 说明 |
| --- | --- | --- |
| [`cy-lang`](https://github.com/bowen-xu/cy-lang) | `.` | Cy 编译器核心（`cyc`）、`typeflow` 分析器、支持库、示例与测试集 |
| [`lljit`](https://github.com/bowen-xu/lljit) | `lljit/` | 基于 LLVM ORC LLJIT 的原生 C ABI 与 Python 绑定 |
| [`cy-lang-server`](https://github.com/bowen-xu/cy-lang-server) | `lsp/` | 复用 `cyc.hir` 的 Cy LSP 语言服务器 |
| [`cy-lang-dap`](https://github.com/bowen-xu/cy-lang-dap) | `dap/` | 基于 `cy build -g` 与 `lldb-dap` 的 Cy 调试适配器 |
| [`cy-vscode-extension`](https://github.com/bowen-xu/cy-vscode-extension) | `vscode-extension/` | VS Code 插件（语法高亮、LSP、F5 源码级调试） |

## 文档导航

- **入门与语言规范**：[用户指南](docs/user-guide.md) · [语法规范](docs/language/grammar.md) · [重载解析](docs/language/overload-resolution.md) · [类型推断](docs/language/type-inference.md)
- **编译器内部设计**：[代码阅读顺序](docs/compiler/code-reading-order.md) · [架构总览](docs/compiler/architecture.md) · [编译流水线](docs/compiler/pipeline.md) · [HIR](docs/compiler/hir.md) · [MIR](docs/compiler/mir.md) · [Interface ABI](docs/compiler/interface-abi.md)
- **工具链与贡献规范**：[LSP / DAP / VS Code 架构](docs/tooling/lsp-dap-vscode-architecture.md) · [Python 编码规范](docs/contributing/python-coding-standard.md) · [C++ 编码规范](docs/contributing/cpp-coding-standard.md)

## 运行测试

```bash
python -m compileall -q cyc typeflow tools
python -m pytest -q tests/unit
python -m pytest -q tests/integration
python tools/verify_example_results.py
```

## 开源许可

本项目采用 [MIT License](LICENSE) 开源。
