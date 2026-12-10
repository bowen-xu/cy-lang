# Cy 语言服务器、调试适配器与 VS Code 插件实施计划

状态：`已定稿（基线冻结）`  
过程记录文件：[`../review/lsp-vscode-debugging-log.md`](../review/lsp-vscode-debugging-log.md)  
关联设计：
- [`../design/architecture.md`](../design/architecture.md)
- [`../design/compiler-pipeline.md`](../design/compiler-pipeline.md)
- [`../design/grammar.md`](../design/grammar.md)
- [`../design/cy-web-syntax-highlighting-implementation.md`](../design/cy-web-syntax-highlighting-implementation.md)
- [`../design/refactor-spec.md`](../design/refactor-spec.md)

> **文档维护约束**：本文件为已确认的设计目标与实施计划基线。**开发过程中不得随意修改本文件**（除非用户明确提出变更设计目标或实施计划）；所有阶段进展、代码阅读笔记、问题排查、实验结论与测试记录统一写入 [`../review/lsp-vscode-debugging-log.md`](../review/lsp-vscode-debugging-log.md)。

---

## 1. 目标与多仓库协同拓扑

本计划采用工业界最正统的 **LSP / DAP / VS Code Extension 三仓独立架构**，为 Cy 建立完整的 IDE 编辑体验与**对标 VS Code Python Debugger（`debugpy`）原生手感**的源码级调试闭环：

- **编辑体验（LSP）**：语法/语义高亮、实时多错误诊断、悬停推导类型与重载签名、跨模块跳转定义、大纲与引用查找、未闭合代码容错补全；
- **类 Python Debugger 调试体验（DAP）**：**不依赖 CodeLLDB 等第三方 VS Code 插件**，提供编辑器右上角一键 `Run / Debug Cy File` 按钮、零 `launch.json` 按 `F5` 直接调试、集成终端（`integratedTerminal`）输入输出、仅展示纯净 `Locals` / `Globals` 与纯正 Cy 类型名的变量树、过滤底层 C/运行时帧的干净调用栈、Cy `Raised / Uncaught Exceptions` 异常断点与红色内联异常气泡、行内变量值预览（`inlineValues`），以及支持 Cy 语法的 Watch / Debug Console 表达式检视。

### 1.1 仓库与 Git Submodule 布局

| 模块 / 仓库 | 主仓库挂载路径 | 远端仓库地址 | 技术栈与核心职责 |
| :--- | :--- | :--- | :--- |
| **`cy-lang`**（主仓库） | `/` | 现有主仓库 | 纯粹编译器核心：前端 `SourceSpan`、内存源码覆盖与多错误收集、Codegen DWARF 调试信息与轻量调试类型侧车清单、`cy build -g` 构建闭环 |
| **`lljit`**（既有子模块） | `lljit/` | `git@github.com:bowen-xu/lljit.git` | 在原生 IR Producer C ABI 上暴露窄 `llvm::DIBuilder` 调试元数据生成能力，保持进程内 `.o` 发射与链接 |
| **`cy-lang-server`**（新增子模块） | `lsp/` | `https://github.com/bowen-xu/cy-lang-server.git` | Python 3.14（`cylang` 环境，`pygls` + `lsprotocol`），纯粹负责静态语言服务与 HIR 反向查询索引层 |
| **`cy-lang-dap`**（新增子模块） | `dap/` | `https://github.com/bowen-xu/cy-lang-dap.git` | Python 3.14（`cylang` 环境），纯粹负责 Cy DAP 调试适配器、内置 LLDB Python Formatter、栈帧/变量净化、Cy Watch 表达式求值与幕后 `lldb-dap` 进程编排 |
| **`cy-vscode-extension`**（新增子模块） | `vscode-extension/` | `https://github.com/bowen-xu/cy-vscode-extension.git` | TypeScript VS Code 扩展（零外部调试插件依赖），提供自动生成的 TextMate 语法、右上角 Run/Debug 按钮、LSP Client、`"type": "cy"` 调试接入与行内变量预览 |

### 1.2 依赖方向与总体数据流

```text
                  ┌─────────────────────────────────────────────────────┐
                  │          vscode-extension/ (TypeScript)             │
                  │  - syntaxes/cy.tmLanguage.json (generated from g4)  │
                  │  - Editor Title Run / Debug Buttons & InlineValues  │
                  │  - LanguageClient (stdio) & DebugAdapter ("cy")     │
                  └──────────────┬─────────────────────────┬────────────┘
         LSP (JSON-RPC / stdio)  │                         │ 纯正 Cy DAP (JSON-RPC / stdio)
                                 ▼                         ▼
┌─────────────────────────────────────────┐   ┌───────────────────────────────────────────┐
│        lsp/ (cy-lang-server)            │   │          dap/ (cy-lang-dap)               │
│  - Document Overlay & Two-Tier Cache    │   │  - 触发 cy build -g & 集成终端 I/O 托管    │
│  - HIR 反向查询索引层 (坐标->节点/引用) │   │  - 净化 CallStack / Locals / Globals      │
│  - Hover / Def / Completion / Tokens    │   │  - Cy 类型树格式化 & Cy Watch 表达式求值  │
└────────────────────┬────────────────────┘   │  - Cy Raised/Uncaught 异常拦截与气泡映射  │
                     │                        └──────────┬────────────────────┬───────────┘
                     │ 单向复用 cyc 前端语义模型         │ 复用构建与表达式解析│ 幕后内部 DAP 驱动
                     ▼                                   ▼                    ▼
┌─────────────────────────────────────────────────────────────┐   ┌───────────────────────┐
│                   cy-lang (cyc + lljit)                     │   │    LLVM lldb-dap      │
│  CST ─▶ HIR (SourceSpan + 多错误收集 + 内存源码覆盖)        │   │  - 幕后原生执行引擎   │
│      ─▶ MIR (MirDebugLoc, 合成 cleanup = line 0)            │   │  - 硬件断点与栈回溯   │
│      ─▶ NativeIRProvider + DIBuilder (DWARF + .cy-debug)    │   │  - 读取 exe + 持久 .o │
└─────────────────────────────────────────────────────────────┘   └───────────────────────┘
```

核心架构原则：
- **职责严格正交**：`cyc` 只做编译与调试符号生成；`lsp/` 只管写代码时的静态语义服务；`dap/` 只管跑程序时的动态调试服务；`vscode-extension/` 只做 VS Code 前端交互。将来若扩展到其它编辑器（如 Zed / Neovim），`lsp/` 与 `dap/` 均可零修改直接复用。
- **底层调试引擎彻底隐藏**：VS Code 只与 `dap/` 对话，不暴露任何 C/C++ 寄存器噪音、ABI 修饰符号或底层结构体布局。

---

## 2. 架构边界与防回退约束

实施全过程严格遵守 [`AGENTS.md`](../../AGENTS.md)、[`../design/refactor-spec.md`](../design/refactor-spec.md) 与 [`../python-coding-standard.md`](../python-coding-standard.md)：

1. **保持现有编译器行为与测试契约不变**：
   - `HirNode`、`HirProvenance`、`MirInstruction` 新增的源码位置字段统一设置 `compare=False`（HIR 侧同时保持 `repr=False`），不破坏现有单测的结构相等性断言。
   - 非 `-g / --debug` 默认编译模式下不发射任何 `!dbg` 元数据，确保所有既有 IR 审计与性能/优化门禁零回退。
2. **严守 Native IR Producer 与进程内链接红线**：
   - DWARF 元数据统一通过 `lljit` 的窄 `extern "C"` IR Producer API（封装 `llvm::DIBuilder`）与 `cyc/codegen/` 的 Provider Protocol 发射，严禁回退 `llvmlite.ir` 或手拼 IR 字符串。
   - 严禁调用外部 `clang++` / `ld` / `dsymutil` 子进程回退。针对 macOS Mach-O 通过 `OSO` 符号表引用 `.o` 内 DWARF 段的特性，`cy build -g` 将 `.o` 持久化保存在确定性调试缓存目录中。
3. **屏蔽编译器合成清理代码的单步干扰**：
   - MIR/Codegen 自动插入的 RAII 析构、实参快照释放、动态 cleanup 栈（`cy_eh_cleanup_stack_*`）与异常 landingpad 指令统一标记为合成位置（`line = 0`），保证单步调试严格按用户源码行推进。
4. **编码规范**：
   - Python 模块面向 Python 3.14，遵守显式 `__all__`、完整类型注解、中文 Google Style Docstring、单模块约 500 行以内，通过 Ruff 与 BasedPyright 检查。

---

## 3. 分阶段实施路线

全流程拆分为 **7 个阶段（Phase 0 ~ Phase 6）**，每个阶段可独立测试、独立验收与独立提交。

### Phase 0：三个 Git 子模块接入与工程骨架初始化

**目标**：将 `lsp/`、`dap/`、`vscode-extension/` 三个子模块纳入主仓库，建立各自最小可运行骨架与隔离边界。

1. **注册 Git Submodules**：
   - `git submodule add https://github.com/bowen-xu/cy-lang-server.git lsp`
   - `git submodule add https://github.com/bowen-xu/cy-lang-dap.git dap`
   - `git submodule add https://github.com/bowen-xu/cy-vscode-extension.git vscode-extension`
   - 更新主仓库扫描边界（如 `tools/python_source_inventory.py`、`.gitignore`），避免主仓库静态审计误扫子模块目录或 `node_modules/`。
2. **`lsp/`（`cy-lang-server`）骨架初始化**：
   - 建立 `pyproject.toml`（Python `>=3.14`，依赖 `pygls`、`lsprotocol`）、`src/cy_lang_server/` 与 `tests/`，打通 `python -m cy_lang_server --stdio` 的 `initialize` / `shutdown` 最小握手快速单测。
3. **`dap/`（`cy-lang-dap`）骨架初始化**：
   - 建立 `pyproject.toml`（Python `>=3.14`）、`src/cy_lang_dap/`（含 DAP JSON-RPC 传输层、会话编排器与 `formatters/` 目录）与 `tests/`，打通 `python -m cy_lang_dap --stdio` 的 `initialize` / `disconnect` 最小握手快速单测。
4. **`vscode-extension/`（`cy-vscode-extension`）骨架初始化**：
   - 建立零外部调试插件依赖的 `package.json`（语言 ID `cy`、右上角运行/调试按钮贡献点、`"type": "cy"` debugger 贡献点、配置项）、`tsconfig.json` 与打包脚本，确保 `npm run typecheck` 与 `npm run build` 通过。

---

### Phase 1：主仓库全链路 `SourceSpan`、内存源码输入与多错误收集

**目标**：在保持 `cyc` 纯粹性的前提下，补齐前端到 MIR 的精确源码坐标、内存源码读取与非中断错误收集。

1. **统一源码坐标模型（`cyc/hir/source_location.py`）**：
   - 定义不可变 `SourcePosition(line: int, column: int)` 与 `SourceSpan(start: SourcePosition, end: SourcePosition)`（1-based 行号 + 0-based Unicode 码点列号），以及到 UTF-16（LSP/DAP）和 UTF-8（DWARF）的纯函数坐标转换器。
   - 在 `HirProvenance` 上挂载 `span: SourceSpan | None = None` 与 `name_span: SourceSpan | None = None`。
2. **CST → HIR → 单态化坐标贯通**：
   - 在 [`cyc/hir/builder.py`](../../cyc/hir/builder.py) 从 ANTLR Token 自动采集声明、语句、表达式、类型与模式节点的 `span` 和标识符 `name_span`；
   - 在 [`cyc/hir/semantic_analysis/monomorphize.py`](../../cyc/hir/semantic_analysis/monomorphize.py) 克隆/特化时保留模板源码位置并记录实例化调用点位置。
3. **结构化错误与可选多错误收集（`DiagnosticSink`）**：
   - 前端异常携带 `source_path` 与 `span`；
   - `NameResolver` 与 `TypeInferrer` 支持可选 `DiagnosticSink`：常规 CLI 编译保持 fail-fast；传入 sink 时收集错误并对失败局部表达式做安全占位恢复，继续完成同模块其余函数和语句的类型推导。
4. **内存源码覆盖输入（`source_overrides`）**：
   - [`cyc/hir/modules.py`](../../cyc/hir/modules.py) 支持可选 `source_overrides: Mapping[str, str] | None = None`，支持直接分析编辑器内存中未落盘的源码文本。
5. **MIR 调试位置下沉**：
   - `MirFunction`、`MirInstruction`、`MirTerminator` 携带非比较字段 `debug_span`；`MirLowerer` 将合成 RAII 析构与 cleanup 栈操作统一标记为合成位置（`line = 0`）。

---

### Phase 2：DWARF 调试信息发射、`cy build -g` 与调试类型元数据

**目标**：让 `cy build -g` 产出具备精确行号表、局部变量栈槽以及 Cy 源码类型映射的可调试原生程序。

1. **`lljit` 窄 `DIBuilder` C ABI 扩展**：
   - 在 `lljit/src/native/` 新增独立模块 `cy_debug_info_api.cpp`，封装 `llvm::DIBuilder` 窄接口：编译单元（`DICompileUnit` / `DIFile`）、函数子程序（`DISubprogram`）、当前指令位置（`DILocation`，支持 `line = 0`）、基础/指针/复合 `DIType` 及局部栈槽变量声明（`DILocalVariable` + `insertDeclare`）。
2. **Cy Codegen DWARF 与轻量调试侧车清单发射**：
   - 在 `cyc/codegen/` 新增 `IRBackendDebugInfoProvider` 并在 `NativeIRProvider` 中实现；
   - `-g / --debug` 模式下为每个函数、用户级指令以及用户参数/局部变量 `alloca` 槽发射 DWARF 元数据（剔除 `%t0` 等编译器临时槽和隐藏 cleanup 状态槽）；
   - 在调试产物目录写出轻量 JSON 侧车清单（`<target>.cy-debug.json`），记录：ABI 符号名 → Cy 源码可读函数签名、各函数用户变量名 → 精确 Cy 类型描述（如 `variant[int64, str]`、`dict[str, Point]`、`vref[Drawable]`）及 `variant` tag 分支表，供 `dap/` 零猜测还原纯正 Cy 类型视图。
3. **CLI `-g / --debug` 与持久化 `.o` 构建闭环**：
   - [`cyc/main_options.py`](../../cyc/main_options.py) 新增 `-g` / `--debug`（未显式指定优化等级时默认 `-O0`）；
   - [`cyc/support_artifacts.py`](../../cyc/support_artifacts.py) 在 debug 模式下将 `.o` 持久化保存在 `<output_dir>/.cy-debug/<exe_name>.o` 并一并写出 `.cy-debug.json`，解决 macOS Mach-O `OSO` 调试引用生命周期问题。

---

### Phase 3：`dap/` 自托管 Cy Debug Adapter（对标 Python Debugger 后端体验）

**目标**：在 `dap/`（`cy-lang-dap`）中构建专属调试适配器，将幕后 `lldb-dap` 与内置 LLDB Python Formatter 彻底封装为纯正的 Cy DAP 服务。

1. **幕后 `lldb-dap` 进程桥接与自动构建**：
   - 接收 VS Code `"type": "cy"` 的 `launch` 请求后，自动调用 `cyc` 执行增量 `build -g`（编译报错直接以清晰 Cy 错误提示终止启动）；
   - 自动探测本机 `lldb-dap`（如 `/opt/homebrew/opt/llvm/bin/lldb-dap`、系统 PATH 或用户配置项），支持 `console: "integratedTerminal"`（通过 DAP `runInTerminal` 让被调试程序在 VS Code 集成终端中自然交互读写 `stdin`/`stdout`）。
2. **调用栈与变量面板深度净化**：
   - **`stackTrace` 净化**：结合 `.cy-debug.json` 将底层 mangled 符号还原为 `ClassName.method` / `module.func`；自动隐藏 `_dyld`、C 入口跳板、`cy_eh_*` 与编译器内部 thunk 栈帧。
   - **`scopes` & `variables` 净化**：
     - 默认只返回 **`Locals`** 和 **`Globals`** 两个干净作用域（隐藏 CPU 寄存器组与 C 运行时符号）；
     - 过滤所有编译器内部辅助变量，将变量 `type` 字段统一替换为源码级 Cy 类型名（如 `int64`、`str`、`list[int64]`、`int64 | str`）；
     - 配合 `dap/` 内置的 LLDB Python Formatter（覆盖 `cy_str_t`、`list`、`dict`/`set` 哈希有效槽、`tuple`、`variant` 当前激活 tag 分支、`class` 多基类字段、`ref`/`cref`/`vref` 解引用视图），实现树状展开与基础标量 `setVariable` 改值。
3. **Python 风格异常断点与内联异常气泡**：
   - 在 DAP `initialize` 响应中仅声明 **`Raised Exceptions`** 与 **`Uncaught Exceptions`** 两项过滤器；
   - 底层映射至 Cy 异常运行时钩子（如 `cy_eh_throw` 与未捕获异常出口），停下时读取异常类型与消息，通过 DAP `exceptionInfo` 在抛出异常的 `.cy` 源码行展示红色内联异常气泡。
4. **Cy 语法的 Watch 与 Debug Console 表达式检视（`evaluate`）**：
   - 支持直接输入常见 Cy 检视表达式（变量名、属性访问 `p.x`、容器下标 `items[0]` / `d["k"]`、`len(x)` 等），结合当前帧类型元数据安全求值并返回格式化后的 Cy 值。

---

### Phase 4：`vscode-extension/` 前端交互与一键调试闭环

**目标**：在 VS Code 前端还原与官方 Python 扩展一致的操作直觉。

1. **零漂移 TextMate 语法与语言配置**：
   - 编写 `vscode-extension/tools/generate-tm-grammar.mjs`，从 [`cyc/grammar/definition/Cy.g4`](../../cyc/grammar/definition/Cy.g4) 自动生成 `syntaxes/cy.tmLanguage.json` 与 `language-configuration.json`（冒号回车自动缩进、控制流语句自动退格、`#` 注释）。
2. **Python 扩展同款调试 UI**：
   - **编辑器右上角运行/调试按钮（`editor/title/run`）**：打开 `.cy` 文件时右上角提供 `▷ Run Cy File` 与 `Debug Cy File` 一键按钮；
   - **零配置 `F5` 启动**：无需手写 `.vscode/launch.json`，按 `F5` 直接拉起 `dap/` 调试当前活动 `.cy` 文件，并提供简洁的 `"type": "cy"` `launch.json` 模板补全；
   - **行内变量值预览（`InlineValuesProvider`）**：单步调试停住时在源码行尾灰字显示当前行变量值。

---

### Phase 5：`lsp/` 查询索引层与核心语言服务落地

**目标**：在 `lsp/`（`cy-lang-server`）子模块内构建 HIR 反向查询索引层与基于 `pygls` 的核心编辑能力。

1. **文档快照、两级缓存与 HIR 查询索引层**：
   - 管理未保存文档的内存 overlay（`didOpen` / `didChange` / `didClose` / `didSave`）；被 `import` 的未修改模块与 `builtins/*.cy` 走 SHA-256 摘要级 HIR 缓存；
   - 构建**位置区间索引**（`(line, col)` → 最内层 `HirNode` 及祖先链）与**符号引用反向表**（声明身份 → 所有引用位置）。
2. **核心 LSP 特性与插件联调**：
   - 实现 `publishDiagnostics`、`semanticTokens/full`、`hover`（含 `isinstance`/`match` 分支内收窄类型与重载签名）、`definition`（支持跨模块与跳入 `builtins/*.cy`）、`references`、`documentSymbol`；
   - `vscode-extension/` 通过 `vscode-languageclient` 托管 `lsp/` 进程，提供状态栏指示与一键重启命令。

---

### Phase 6：输入期容错补全、重载签名提示与进阶打磨

**目标**：打通敲代码过程中的半成品语法补全与参数提示体验。

1. **输入期局部容错（Incomplete Input Recovery）**：
   - 在 `lsp/` 分析入口针对光标处尾随点号 `expr.`、未闭合调用 `fn(a, ` 等不完整输入，在内存副本上做轻量虚拟占位符修补后再调用 `cyc` 前端，稳定提取接收者 `resolved_type` 与词法作用域。
2. **代码补全（`completion`）与重载签名提示（`signatureHelp`）**：
   - 支持 `.` 触发的类字段/方法、`@interface` 方法、`variant` 公共操作与 `GroundingSpace` 原生基础类型/容器方法补全；支持词法作用域符号与 `import` 模块补全；
   - 输入 `(` 与 `,` 时弹出目标函数或构造器的所有重载候选签名并高亮当前参数位置。
3. **可选 TypeFlow 静态诊断增强**：
   - 提供可配置开关，在保存或空闲时运行 `typeflow` 检查并映射为编辑器提示。

---

## 4. 开发验证策略：快速测试与全量测试双轨制

为提高开发迭代效率，**开发过程中严禁盲目运行全量测试套件**，严格执行“日常快速测试 + 里程碑全量测试”双轨制：

### 4.1 快速测试（Fast Track —— 日常切片开发默认且主要使用）

每次完成一个代码切片或局部修复时，**只运行与当前改动直接相关的秒级验证**（目标耗时控制在 1~10 秒内）：

| 改动所属模块 | 日常快速测试命令 |
| :--- | :--- |
| **`cyc` 局部模块** | `ruff check <修改文件>` + `basedpyright <修改文件>` + `pytest -q tests/unit/<当前特性单测>.py -k <用例关键词>` |
| **`lljit` `DIBuilder` 扩展** | 增量编译 `lljit` + `PYTHONPATH=lljit/src pytest -q lljit/tests/test_debug_info.py` |
| **`dap/` 子模块** | `ruff check dap/src` + `basedpyright dap/src` + `pytest -q dap/tests/<当前协议或格式化单测>.py` |
| **`lsp/` 子模块** | `ruff check lsp/src` + `basedpyright lsp/src` + `pytest -q lsp/tests/<当前特性单测>.py` |
| **`vscode-extension/` 子模块** | `cd vscode-extension && npm run typecheck`（及对应纯逻辑快速单测） |

### 4.2 全量测试（Full Gate —— 仅在阶段收口或触及共享核心契约时运行）

仅当**整个 Phase 收口**、**修改了 `HirNode` / `MirInstruction` / `NativeIRProvider` 等全局共享基类契约**，或**准备最终合并交付**时，才按影响面触发全量回归：

| 验证维度 | 全量门禁命令 |
| :--- | :--- |
| **主仓库语法与静态审计** | `python -m compileall -q cyc typeflow tools`、Ruff、BasedPyright、`tools/audit_*.py` |
| **主仓库全量单测与集成门禁** | `pytest -q tests/unit`、相关 `tests/integration`、`tools/compiler_runtime_optimization_gate.py` |
| **`lljit` 全量测试** | `PYTHONPATH=lljit/src pytest -q lljit/tests` |
| **`dap/` 全链路调试测试** | `pytest -q dap/tests`（含驱动真实 `cy build -g` 与幕后 `lldb-dap` 的端到端调试会话测试） |
| **`lsp/` 全量协议测试** | `pytest -q lsp/tests` |
| **`vscode-extension/` 构建与测试** | `cd vscode-extension && npm run typecheck && npm run build && npm test` |

---

## 5. 跨仓库 Git 与文档维护规范

1. **提交流程顺序**：涉及跨仓库切片时，严格遵循“底层子模块（`lljit`）提交 → 主仓库 `cy-lang` 提交 → 上层子模块（`lsp` / `dap` / `vscode-extension`）提交 → 主仓库更新子模块 gitlink 引用”的顺序。
2. **自动提交与分支隔离**：遵守 `$auto-git-commits` 规范；Goal 模式下使用独立 `codex/goal-*` 分支与细粒度 Conventional Commits，不混入任何生成缓存或用户已有未提交修改。
3. **计划基线与过程记录分离**：
   - 本计划文件（[`.codex/plans/lsp-vscode-debugging.md`](lsp-vscode-debugging.md)）保持稳定，开发期间不向其中追加过程日志；
   - 开发过程中的所有阶段进度、决策细节、问题记录与快/慢测试结果，统一持续维护在 [`.codex/review/lsp-vscode-debugging-log.md`](../review/lsp-vscode-debugging-log.md)；
   - 全部里程碑收口后，将最终稳定的架构与契约合并沉淀至 `.codex/design/`。
