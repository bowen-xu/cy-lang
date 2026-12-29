> **语言 / Language**: [English](lsp-dap-vscode-architecture.md) · **简体中文**

# Cy 语言服务器（LSP）、调试适配器（DAP）与 VS Code 插件架构设计

本文描述已落地的 Cy IDE 语言服务与源码级调试架构，涵盖编译器前端、`cy-lang-server`（`lsp/`）、`cy-lang-dap`（`dap/`）与 `cy-vscode-extension`（`vscode-extension/`）。

## 1. 五仓协同拓扑与职责边界

```text
cy-lang/ (主仓库)
├── cyc/                  纯粹编译器核心：前端 SourceSpan/DiagnosticSink + 后端 DWARF/-g/.cy-debug.json
├── lljit/                Git 子模块：原生 LLVM C++ ABI，含 cy_debug_info_api.cpp (llvm::DIBuilder 封装)
├── lsp/                  Git 子模块 (cy-lang-server)：静态语言服务、HIR 反向查询索引层与输入期虚拟恢复
├── dap/                  Git 子模块 (cy-lang-dap)：自托管 Cy 调试适配器、幕后 lldb-dap 编排与内置格式化器
└── vscode-extension/     Git 子模块 (cy-vscode-extension)：TextMate 语法生成、一键运行/调试与行内变量预览
```

### 核心设计约束：纯粹编译器边界

`cyc` 编译器核心**不承载任何编辑器或调试 UI 反向索引逻辑**（无 `(line, col) -> HirNode` 查询表、无 Markdown 悬停拼装、无补全候选拼装、无 DAP JSON-RPC 逻辑），仅向下游暴露稳定的编译器基础设施：

1. **源码坐标与多错误前端契约**：
   - `cyc/hir/source_location.py`：1-based 行号 + 0-based Unicode 码点列的 `SourcePosition` / `SourceSpan`、`SYNTHETIC_SOURCE_SPAN`（`line = 0`）以及 UTF-16（LSP）与 UTF-8 字节列（DWARF）转换器。
   - `cyc/hir/diagnostics.py` & `cyc/hir/modules.py`：`load_semantic_hir(..., source_overrides=..., diagnostic_sink=...)` 支持未落盘内存缓冲区覆盖分析与跨函数/语句的非中断多错误收集。
   - `cyc/hir/type_identity.py`：`format_cy_source_type` 输出面向用户的标准 Cy 源码类型拼写。
2. **MIR 调试位置与显式用户变量表**：
   - `cyc/mir/debug_location.py`：`MirDebugLocationTracker` 与 `MirInstructionList` 在 MIR lowering 期间自动为指令与终结符打上活跃源码位置；编译器合成的 RAII 析构与异常 cleanup 区域统一压入 `SYNTHETIC_SOURCE_SPAN`，防止单步调试在作用域退出时出现行号乱跳。
   - `MirFunction` 通过显式 HIR 声明与 provenance 提取 `is_synthetic_helper`、`debug_user_param_names` 与 `debug_local_slots`，彻底避免在 codegen/调试清单中反向解析 mangled 符号前缀。
3. **DWARF 发射与 `.cy-debug.json` 侧车清单**：
   - `lljit/src/native/cy_debug_info_api.cpp`：通过窄 C ABI 暴露 `llvm::DIBuilder`（编译单元、按 `DataLayout` 精确偏移对齐的结构体 `DIType`、`DISubprogram`、`DILocation` 与 `insertDeclare`）。
   - `cyc/codegen/debug_info_types.py` & `cyc/codegen/debug_info_emitter.py`：仅在 `emit_debug_info=True`（`cy build -g / --debug`，默认 `-O0`）时激活。`DwarfTypeBuilder` 按 `DataLayout` 精确构建结构体/类/通用 `HirPtrType` 指针/variant DWARF 类型，直接发射真实源码级类名与字段（`str`、`list[T]`、`dict[K, V]`、`set[T]` 及用户泛型类），不再伪造合成容器壳；`ModuleDebugInfoSession` 将静态 `alloca` 指令统一发射为 `line = 0`（仅在 `dbg.declare` 携带变量声明行号），规避 ARM64 `-O0` `FastISel` 物化栈槽偏移时复用 `alloca` `!dbg` 导致的单步回跳。
   - `cyc/support_artifacts.py` & `cyc/codegen/debug_manifest.py`：针对 macOS Mach-O `OSO` 符号表引用 `.o` 调试段的机制，将目标文件持久化于 `<exe_dir>/.cy-debug/<exe>.o`，并在可执行文件旁输出 `<exe>.cy-debug.json`（记录函数可读名、局部变量 Cy 类型表、类字段有序布局、`variant` tag 成员映射及内建异常 63-bit `type_id` 映射）。
4. **带源码位置的编译失败与阶段进度**：
   - `cyc/_main_diagnostics.py` & `cyc/main.py`：`cy run`、`ir`、`build` 通过 `DiagnosticSink` 收集前端错误，失败时按 1-based 行列逐条输出 `<path>:<line>:<column>: error: <message>`，覆盖入口文件的多个错误、导入模块内部的错误（定位到导入处）以及语法错误；`--diagnostics-json FILE` 另将同一份列表以 JSON 写出供工具消费。异常消息与成功路径的输出保持不变。
   - `cyc/profiler.py`：`CY_PROGRESS=1` 选用 `StreamProgressCompilerProfiler`，在每个顶层流水线阶段开始时向 stderr 输出一行 `##cy-progress##{"stage": ...}`。该流按需开启，由调试适配器消费。
5. **输入消费报告**：
   - `cyc/compilation_inputs.py` 与 `cyc/hir/modules.py`：`compile_file(..., input_sink=...)` 在真正读取的位置记录一次编译消费的每个源文件、`.cylib` 归档与导入解析结果。`cyc/cache/` 中的构建驱动把这份报告与文件系统现状比对，判断 `cy build`/`cy run` 目标是否仍然最新（见 `docs/compiler/caching.md`）。
6. **进程级递归余量**：
   - `cyc/recursion_limit.py`：前端按程序的结构递归，所以 `load_semantic_hir()` 在第一次被调用时把整个进程的解释器递归上限抬到 100,000，之后不再降回。语言服务器在自己的进程里调用这个加载器，因此运行在抬高的上限下；调试适配器在子进程里运行 `cy build`，抬高只留在那个子进程里。这是余量而不是修复（见 `docs/compiler/architecture.md` 的“进程级状态：递归余量”）。

---

## 2. `dap/` 自托管 Cy 调试适配器（对标 Python Debugger）

`dap/`（`cy_lang_dap`）提供原生 `"type": "cy"` 调试会话，用户无需安装 CodeLLDB 等第三方 C++ 扩展：

- **自动构建与全双工桥接**（`compiler_driver.py`、`backend_session.py`、`server.py`）：每次收到 `launch` 请求都对目标 `.cy` 执行 `build -g`；编译器的构建驱动发现目标未变更时跳过各编译阶段（见 `docs/compiler/caching.md`），并把结果按下文*流式构建进度*所述反馈，随后后台拉起本机 `lldb-dap --no-lldbinit --repl-mode command` 并透传 `runInTerminal`（支持 `integratedTerminal` 交互式读写 `stdin`/`stdout`）。针对 `lldb-dap` 在 `configurationDone` 后才完成 `launch` 响应的握手时序，采用异步 `launch` 回调 + `initialized` 事件重放断点设计。
- **流式构建进度、失败定位与取消**（`compiler_driver.py`、`build_progress.py`、`server.py`）：`launch` 立即得到确认，工具链发现、`build -g` 与后端启动在专用线程上执行，因此编译期间 `cancel`、`disconnect`、`terminate` 仍然可用。编译器以独立进程组启动并带上 `CY_PROGRESS=1` 与 `--diagnostics-json`；每个顶层编译阶段转为一次 `progressUpdate`，VS Code 将其呈现为状态栏中可取消的进度指示。构建驱动发现目标已是最新时，编译器改为只发出 `build.up_to_date` 一个阶段，适配器将其报告为 `已是最新，跳过编译`；适配器自己从不判断是否需要构建。针对进度 id `cy-build`（或待处理的 `launch` 请求）的 `cancel` 请求会杀掉整个进程组，避免孤儿编译进程存活到会话结束之后，会话随后以 `showUser: false` 静默收场。编译出错时，适配器依次发出 `progressEnd`、每条带位置诊断一个 `output` 事件（携带 `source`、`line`、`column`，在 Debug Console 中渲染为链接）以及自定义事件 `cyBuildFailed`（载荷为 `{ message, diagnostics }`），再以简短摘要使 `launch` 失败并发送 `terminated`。
- **调用栈与作用域净化**（`manifest_loader.py`、`dap_purifier.py`）：隐藏 `_dyld`、`start`、`cy_throw` 及 `is_internal` 辅助栈帧，还原 `ClassName.method` 与 `<module>` 可读栈帧名；仅保留 `Locals` 与 `Globals` 两个作用域（隐藏 CPU `Registers`），过滤合成临时变量并将 DWARF 类型替换为源码级 Cy 类型名。
- **内置 LLDB Python Formatter、异常断点与安全 Watch 求值**（`formatters/lldb_memory.py`、`formatters/containers.py`、`formatters/exceptions_and_watch.py` 及入口门面 `lldb_formatters.py`）：
  - 在 `lldb-dap` 进程内直接按真实标准库 DWARF 类名与内联字段注册摘要与树状展开器——覆盖 `str`（`data`、`len`）、`list[T]`（`__data`、`__len`、`__cap`）、`dict[K, V]`（`__keys`、`__values`、`__states`、`__len`、`__cap`）与 `set[T]`（`__elems`、`__states`、`__len`、`__cap`），元素/键值步长直接从对应指针字段的 pointee `SBType` 获取——并配套 `cy_tuple`、`cy_variant`（按运行时 `tag` 动态投影当前活跃分支值）与 `cy_vref`（解引用底层 `storage` 时通过 `GetNonSyntheticValue()` 防止合成提供器递归遮蔽结构体字段）。
  - 仅暴露 `Raised Exceptions` 与 `Uncaught Exceptions` 两项过滤器（映射至 `cy_throw` / `cy_terminate` 内部断点回调，未勾选 `Raised` 时自动跳过已被 `try...except` 捕获的异常），并通过 `exceptionInfo` 返回真实异常类型名与消息文本。
  - 基于 Python `ast` 与只读 `SBFrame` 内存读取实现零副作用 Cy Watch 表达式求值（支持局部变量、嵌套属性、正负列表/元组下标、字典键查找与 `len()`）。

---

## 3. `lsp/` HIR 查询索引层与输入期容错恢复

`lsp/`（`cy_lang_server`，基于 `pygls 3.0` + `lsprotocol`）完全在子模块内部构建编辑器语义索引：

- **内存覆盖表与二级缓存**（`document_store.py`）：维护 `didOpen` / `didChange` / `didSave` / `didClose` 的未落盘内存 overlay；利用 SHA-256 摘要缓存跨模块与 `builtins/*.cy` 的已推导 `HirModule`，并在语法残缺时保护 `_last_good_index` 不被残缺模块覆盖；支持按 `cy.analysis.typeflowDiagnostics` 开关在保存时附加非侵入式 TypeFlow 静态审计提示。
- **反向空间与引用索引**（`hir_symbol_views.py`、`hir_index.py`）：单次遍历当前文件声明与语句（对命名空间导入 `HirModule` 严格隔离跨文件内部节点，防止行号空间串扰），支撑 `publishDiagnostics`、`hover`（含 `isinstance` 流敏感分支收窄类型与重载列表）、跨模块及跳入 `builtins/*.cy` 的 `definition`、`references`、`documentSymbol` 与 `semanticTokens/full`。
- **输入期虚拟源码恢复、补全与重载签名提示**（`incomplete_recovery.py`、`builtin_member_specs.py`、`completion_items.py`、`signature_help.py` 及门面 `completion_and_signature.py`）：
  - 点号成员补全（`expr.`）：先以保留缩进与分支作用域的 `<indent>(<receiver>)` 括号表达式修补虚拟副本（规避裸标识符被 Cy 语法识别为未标注变量声明），必要时回退至剥离点号并闭合同行未配对括号或查询 `_last_good_index`，精确覆盖命名空间模块、类与继承链成员（包含直接从 `stdlib/std.cylib` `HirClass` 声明解析的 `str`、`slice`、`list[T]`、`dict[K, V]`、`set[T]`、字典视图与迭代器，跳转定义直达 `stdlib/std.cyi`，并按 `cref` `@const` / `vref` 接口 / 静态方法自动过滤）、协议、`variant` 各分支公共成员交集、`ExceptionRecord` 字段，以及 `builtin_member_specs.py` 中的语言核心 `array`/`tuple` 与标量 `PRIMITIVE_TYPES` 方法。
  - 重载签名提示（`signatureHelp`）：支持跨行回溯最内层未闭合调用 `(` 与顶层逗号计数，展示重载自由函数、重载类构造器（剥离 `self`）、实例/协议方法与内建方法的全部候选签名并动态高亮活跃参数。

---

## 4. `vscode-extension/` 前端闭环

- **与编译器语法同步的高亮生成**（`tools/generate-tm-grammar.mjs`）：直接解析 `cyc/grammar/definition/Cy.g4` 自动生成并校验 `syntaxes/cy.tmLanguage.json`。
- **对标 Python 扩展的交互细节**（`src/extension.ts`、`src/debugProvider.ts`、`src/inlineValuesProvider.ts`、`src/lspClient.ts`）：提供 `.cy` 编辑器右上角一键运行/调试按钮、零 `launch.json` 直接按 `F5` 启动调试（启动前自动保存脏文件）、单步停驻时的源码行尾灰字变量值与 `self.<field>` 预览（`InlineValuesProvider`），以及右下角语言服务器状态栏与一键重启入口。
- **构建反馈**（`src/buildFeedback.ts`、`src/buildFeedbackCore.ts`）：构建进度本身通过标准 DAP 进度事件传递，VS Code 无需扩展代码即可呈现。适配器上报 `cyBuildFailed` 时，扩展打开 Debug Console——其中每条带位置的编译错误都是跳转到对应源码行的链接，而启动失败的弹窗只显示第一条错误。
