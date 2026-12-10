# Cy LSP / DAP / VS Code 插件开发过程记录

对应计划基线：[`../plans/lsp-vscode-debugging.md`](../plans/lsp-vscode-debugging.md)

> **使用约定**：
> 1. [`../plans/lsp-vscode-debugging.md`](../plans/lsp-vscode-debugging.md) 作为冻结的目标与计划基线，非设计目标/计划变更不得修改。
> 2. 开发过程中的阶段进度、阅读笔记、关键发现、问题排查、快速测试与阶段收口全量测试结果，全部在本文件中按时间与阶段追加维护。

---

## 阶段进度总览

- [x] **Phase 0**：三个 Git 子模块（`lsp/`、`dap/`、`vscode-extension/`）接入与工程骨架初始化
- [x] **Phase 1**：主仓库全链路 `SourceSpan`、内存源码输入与多错误收集
- [x] **Phase 2**：DWARF 调试信息发射、`cy build -g` 与 `.cy-debug.json` 调试类型元数据
- [x] **Phase 3**：`dap/` 自托管 Cy Debug Adapter（对标 Python Debugger 体验）
- [x] **Phase 4**：`vscode-extension/` 前端交互与一键调试闭环
- [x] **Phase 5**：`lsp/` 查询索引层与核心语言服务落地
- [x] **Phase 6**：输入期容错补全、重载签名提示与进阶打磨

---

## 开发日志

### 2026-12-10 立项与架构定稿

- 确定采用五仓协同拓扑：主仓库 `cy-lang` + 既有 `lljit/` + 新增 `lsp/`（`cy-lang-server`）、`dap/`（`cy-lang-dap`）、`vscode-extension/`（`cy-vscode-extension`）。
- 确定日常迭代采用“快速测试（定向单测 + 单文件 lint/typecheck）”为主，仅在阶段收口或修改全局共享基类契约时运行全量回归门禁。

### 2026-12-11 Phase 0：三个 Git 子模块接入与工程骨架初始化

- 在 `cylang` 环境安装 `pygls 3.0.0` 与 `lsprotocol 2025.0.0`。
- 初始化 `lsp/`（`cy-lang-server`）工程骨架与 `--stdio` `initialize`/`shutdown` 握手单测：Ruff、BasedPyright 0 错误，`pytest -q lsp/tests` 2 passed（0.51s），初始提交 `f157e6f`。
- 初始化 `dap/`（`cy-lang-dap`）工程骨架、`Content-Length` 帧传输层、Python 风格异常过滤器能力声明与 `--stdio` 握手单测：Ruff、BasedPyright 0 错误，`pytest -q dap/tests` 4 passed（0.06s），初始提交 `7279927`。
- 初始化 `vscode-extension/`（`cy-vscode-extension`）工程骨架、从 `Cy.g4` 自动生成 `syntaxes/cy.tmLanguage.json` 的生成器、右上角 Run/Debug 菜单及 LSP/DAP 启动桥接：`npm run typecheck`、`npm run build`、`npm test`（1 passed）全部通过，初始提交 `976544d`。
- 在主仓库 `.gitmodules` 注册 `lsp`、`dap`、`vscode-extension` 三个子模块。

### 2026-12-11 Phase 1：全链路 `SourceSpan`、内存源码覆盖与多错误收集

- 切片 1A（提交 `f11da8677`）：新增 `cyc/hir/source_location.py`（`SourcePosition`、`SourceSpan`、`SYNTHETIC_SOURCE_SPAN` 及 UTF-16/UTF-8 列宽转换器），在 `HirBuilder` 及其声明/表达式/语句/类型 mixin 与单态化扫描中贯通 `span`、`name_span` 与 `instantiation_span`。
- 切片 1B：新增 `cyc/hir/diagnostics.py`（`CompilerDiagnostic`、`DiagnosticSink`、`SemanticDiagnosticError`）与 `cyc/mir/debug_location.py`（`MirDebugLocationTracker`、`MirInstructionList`）；在 `lexer.py`、`modules.py`、`NameResolver` 与 `TypeInferrer` 中支持 `source_overrides` 内存未保存文本分析与非中断多错误收集；在 MIR lowering 中自动标记用户指令位置、登记 `debug_local_slots` 用户变量栈槽，并将 RAII 析构与 cleanup 区域标记为合成位置（`line = 0`）。
- 快速验证：`test_hir_source_spans.py` + `test_ide_diagnostics_and_mir_debug_locs.py`（7 passed, 0.61s）、既有 HIR 单测回归、`examples/hello.cy` 运行冒烟、`audit_python_coding_standard`（findings=0）与 `audit_compiler_dependencies` 均通过。

### 2026-12-11 Phase 2：DWARF 调试信息发射、`cy build -g` 与 `.cy-debug.json` 侧车清单

- 切片 2A（`lljit` 子模块 `codex/goal-lsp-dap-vscode` 分支，提交 `5b5e755`）：新增 `lljit/src/native/cy_debug_info_api.cpp`，封装 `llvm::DIBuilder` 窄 C ABI（编译单元、文件、基础/指针/数组/按 `DataLayout` 精确偏移对齐的结构体 `DIType`、`DISubprogram`、`DILocation` 与 `insertDeclare` 局部变量声明），增量构建 `liblljit_native.dylib` 并通过 `lljit/tests/test_cy_debug_info_api.py`（验证 Mach-O `__debug_info` / `__debug_line` 段发射）。
- 切片 2B（主仓库）：
  - 新增 `cyc/codegen/ir_backend_debug_provider.py`、`cyc/codegen/native_ir_provider_debug_info.py`、`cyc/codegen/debug_manifest.py` 与 `cyc/codegen/debug_info_emitter.py`，并在 `cyc/hir/type_identity.py` 增加面向 IDE/调试器的 `format_cy_source_type`。
  - 通过 `_ir_builder_at` 钩子保证所有新建 `IRBuilder` 自动继承当前活跃 `DISubprogram` 的调试位置（合成 cleanup/landingpad 统一使用 `(line=0, col=0)`，内部辅助函数不挂 `DISubprogram`），对 `self` 等寄存器参数在 `entry` 块生成独立调试栈槽，并在用户 `Opcode.ALLOCA` 后紧邻插入 `dbg.declare`。
  - 打通 CLI `-g / --debug`（未显式传 `-O*` 时默认 `-O0`）；针对 macOS Mach-O `OSO` 引用 `.o` 调试段的机制，`compile_to_exe(..., debug_info=True)` 将 `.o` 持久化保存在 `<exe_dir>/.cy-debug/<exe>.o`，并写出 `<exe>.cy-debug.json`（含函数可读名、局部变量 Cy 类型表、类字段表、`variant` tag 分支表与内建异常 `type_id` 映射）。
- 快速验证：Ruff、BasedPyright（0 错误）、`audit_python_coding_standard`（findings=0）、`audit_compiler_dependencies`（passed）、`test_native_ir_provider_structure.py`、`test_compiler_ir_backend_provider.py`、`test_native_ir_provider.py` 以及驱动真实 `/opt/homebrew/opt/llvm/bin/lldb --batch` 设断点并执行 `frame variable` 的 `test_dwarf_debug_build.py`（实机命中 `.cy` 行号断点并读取局部变量）全部通过。

### 2026-12-11 Phase 3：`dap/` 自托管 Cy Debug Adapter 与内置 LLDB 格式化器

- 在 `dap/`（`codex/goal-lsp-dap-vscode` 分支）实现完整 Cy DAP 服务：
  - `manifest_loader.py`：解析 `.cy-debug.json`，还原 `ClassName.method` / `<module>` 可读栈帧名，隐藏 `_dyld`、`start`、`cy_throw`、`__cy_*` 等运行时与编译器内部帧，过滤 `__dbg_*`/`__cy_*` 合成变量并将 DWARF 类型还原为纯正 Cy 类型拼写。
  - `compiler_driver.py`：自动探测 `lldb-dap` 与 `cyc`，在 `launch` 阶段对目标 `.cy` 执行 `build -g` 增量调试构建（编译失败直接输出清晰错误并优雅终止）。
  - `lldb_formatters.py`：注入 `lldb-dap` 进程内，为 `cy_str_t`、`cy_list`、`cy_dict`、`cy_set`、`cy_tuple`、`cy_variant`（按活跃 `tag` 动态投影成员值）与 `cy_vref` 注册摘要和树状展开器；通过 `cy_throw` / `cy_terminate` 回调实现 Python 风格 `Raised Exceptions` 与 `Uncaught Exceptions`（自动跳过已捕获的 `try...except`）及 `exceptionInfo`；基于 Python `ast` 与只读 `SBFrame` 内存读取实现支持变量、属性、正负下标、`dict` 键索引与 `len()` 的安全 Cy Watch 求值器。
  - `backend_session.py` & `server.py`：全双工线程桥接 `lldb-dap --no-lldbinit --repl-mode command`，支持 `runInTerminal`（`integratedTerminal`）反向请求转发，隐藏 CPU `Registers` 作用域，支持 `setVariable` 标量改值。
- 关键问题排查与修复：
  1. `lldb-dap` 在收到 `configurationDone` 后才返回 `launch` 响应，桥接器采用异步 `launch` 回调 + `initialized` 门闩重放缓存断点，消除同步等待死锁。
  2. `cy_list` 等指针解引用到 `cy_list_storage` 时会触发合成子节点包装，`_deref_if_pointer` 统一取 `GetNonSyntheticValue()` 读取底层结构体字段。
  3. 端到端单步测试捕获到 ARM64 `-O0` `FastISel` 在物化 `alloca` 栈槽地址（`add xN, sp, #off`）时复用 `alloca` 指令自身 `!dbg` 导致单步回跳至变量声明行；对齐 Clang 做法在 `cyc/codegen/debug_info_emitter.py` 中将静态 `alloca` 指令位置置为 `line = 0`（仅在 `dbg.declare` 保留声明行），彻底消除单步回跳。
- 快速验证：Ruff、BasedPyright（`0 errors, 0 warnings`）、`audit_python_coding_standard`（`findings=0`）与 `dap/tests`（8 passed in 5.27s，含真实 `cyc build -g` + `lldb-dap` 全链路断点、容器展开、Watch、单步和异常测试）全部通过。

### 2026-12-11 Phase 4：`vscode-extension/` 前端交互与一键调试闭环

- 在 `vscode-extension/`（`codex/goal-lsp-dap-vscode` 分支）完善对标 VS Code Python 扩展的前端体验：
  - 新增 `src/inlineValuesCore.ts` 与 `src/inlineValuesProvider.ts`：注册 `InlineValuesProvider`（受 `cy.debug.showInlineValues` 控制），自动遮罩字符串与注释、定位当前停驻行所属函数范围，并为已执行源码行提取变量查找（`InlineValueVariableLookup`）与 `self.<field>` 属性求值（`InlineValueEvaluatableExpression`）。
  - 新增 `src/debugConfigCore.ts` 并升级 `src/debugProvider.ts`、`src/extension.ts`：支持零 `launch.json` 直接按 `F5` 调试当前 `.cy` 文件、动态生成 `launch.json` 模板、启动调试或右上角一键运行/调试前自动保存脏缓冲区，并在工作区目录下运行程序。
  - 升级 `src/lspClient.ts`：提供右下角 `Cy` 语言服务器运行状态栏（点击一键重启），并向 `cy-lang-server` 同步 `cy.analysis.typeflowDiagnostics` 配置变更。
- 快速验证：`npm run check:syntax`、`npm run typecheck`、`npm run build`、`npm test`（4 passed in 96ms）全部通过。

### 2026-12-11 Phase 5：`lsp/` 查询索引层与核心语言服务落地

- 在 `lsp/`（`codex/goal-lsp-dap-vscode` 分支）实现纯独立 HIR 查询索引层与核心 LSP 服务（保持 `cyc` 零编辑器耦合）：
  - `uri_coords.py`：`file://` URI 与文件系统路径互转，以及 1-based Unicode 码点 `SourceSpan` 与 LSP 0-based UTF-16 `Range`/`Position` 精确转换。
  - `hir_index.py`：在 `lsp/` 内独立遍历 `dict[Path, HirModule]` 建立空间/符号反向索引，支持特化函数回溯模板、跨模块与 `builtins` 定义跳转（`definition`）、工作区引用查找（`references`）、流敏感类型悬停与重载签名展示（`hover`）、文档大纲（`documentSymbol`）以及区分模块/类/协议/函数/参数/字段/枚举成员的语义着色（`semanticTokens/full`）。
  - `document_store.py` & `server.py`：实现未保存内存文本覆盖表、基于 SHA-256 的二级 HIR 缓存、多错误 `publishDiagnostics` 实时诊断以及按配置开关（`cy.analysis.typeflowDiagnostics`）触发的保存期 TypeFlow 静态审计诊断。
- 快速验证：Ruff、BasedPyright（`0 errors, 0 warnings`）与 `lsp/tests`（`5 passed in 1.59s`，含 `--stdio` 端到端进程交互验证）全部通过。

### 2026-12-11 Phase 6：输入期容错补全、重载签名提示与进阶打磨

- 在 `lsp/`（`codex/goal-lsp-dap-vscode` 分支）新增 `completion_and_signature.py` 并接入 `server.py`：
  - **输入期局部容错恢复（Incomplete Input Recovery）**：
    - 针对尾随点号（`vec.`、`print(ro.`、`if isinstance(v, Boxed): v.`），通过两阶段内存虚拟行修补（先以 `<indent>(<receiver>)` 括号表达式避免裸标识符被 Cy 语法解析为未标注 `HirVarDecl`，再辅以剥离点号并自动闭合同行未配对括号，最后回退至 `_last_good_index`），在不污染正式诊断缓存的前提下精确提取接收者 `resolved_type` 或命名空间 `HirModule`。
    - 在 `DocumentSnapshot` 中标记 `has_syntax_error`，防止输入期半成品语法返回的残缺模块覆盖 `_last_good_index`；针对半成品行上的词法补全与函数签名查询，自动以 `<indent>pass` 虚拟占位恢复完整模块符号表。
    - 修复 `HirQueryIndex._walk_node` 对命名空间导入 `HirModule` 的递归遍历边界，仅登记当前文件中的命名空间符号区间，避免被导入模块内部节点跨文件污染行号查询。
  - **代码补全（`textDocument/completion`）**：
    - 支持 `import <mod>` / `from <mod> import <sym>` 模块与导出符号补全、命名空间模块成员补全、类/继承链字段与方法补全（自动过滤 `cref` 非 `@const` 方法、`vref` 非接口方法与内部双下划线方法）、协议方法补全、未收窄 `variant` 各分支公共成员交集补全、`ExceptionRecord` / `slice` 字段补全、内建容器（`list` / `array` / `tuple` / `set` / `dict`）与 `PRIMITIVE_TYPES`（如 `str` 的 `byte_at`、`byte_slice`、`codepoint_at`、`codepoint_len`、`grapheme_len`）精确方法补全，以及局部/参数/全局/内建词法作用域补全。
  - **重载签名提示（`textDocument/signatureHelp`）**：
    - 支持跨行回溯最内层未闭合调用 `(` 与嵌套括号顶层逗号计数，覆盖重载自由函数、重载类构造器（自动剥离 `self`）、实例/协议方法、模块限定调用以及内建容器/基础类型方法，自动随参数个数切换最佳匹配重载并高亮活跃参数。
- 快速验证：Ruff（100 列宽）、BasedPyright（`0 errors, 0 warnings`）与 `lsp/tests`（`9 passed in 3.72s`，含 `--stdio` 实时 `didOpen` / `didChange` 补全与签名提示 JSON-RPC 往返测试）全部通过。

### 2026-12-11 全量门禁回归验证、契约对齐与架构沉淀收口

- **全量门禁发现与修复**：
  1. `audit_cyc_adhoc_contracts` 检出 `debug_manifest.py`、`debug_info_emitter.py` 与 `function_declaration_lowering.py` 中使用 `startswith("__cy_")` / `str(...type...)` 的脆弱字符串判断：在 `MirFunction` 上改为传播显式 `is_synthetic_helper` 与基于 HIR 声明 provenance 提取的 `debug_user_param_names` / `debug_local_slots`，消除所有 mangled 名称前缀猜测，`audit_cyc_adhoc_contracts` 零违规通过。
  2. 全量 `tests/unit`（4784 项）中 `test_cy_lljit_backend_audit.py` 检出新增的 12 个 `IRBackendDebugInfoProvider` 方法未登记至 `cyc/codegen/ir_backend_provider.py`、`cyc/codegen/native_ir_provider.py` 与 `tools/cy_lljit_audit_models.py` 的 `debug_info` 迁移组：补齐映射与 `_IMPLEMENTED_METHODS`（`88 -> 100`）后，相关契约与能力自检单测全部通过。
- **跨五仓全量验证结果汇总**：
  - `python -m compileall -q cyc typeflow tools lsp/src dap/src`：通过。
  - 编译器架构、编码规范与运行时优化门禁静态审计：`audit_python_coding_standard`（`modules=655 findings=0`）、`audit_compiler_dependencies`（`passed`）、`audit_cyc_adhoc_contracts`（`passed`）、`audit_exception_abi_residuals`（`Total: 0`，全部守卫 `ok`）、`audit_mir_hir_writes`（`passed`）、`compiler_runtime_optimization_gate`（`Exception ABI audit: error_files=0`、`Inline primitive registry: symbols=1798`）。
  - 模块职责单一化拆分（对齐计划约 500 行单文件目标与 `dap/src/cy_lang_dap/formatters/` 目录规划）：
    - `cyc/codegen/`：拆分为 `debug_info_types.py`（`DwarfTypeBuilder`）与 `debug_info_emitter.py`（`ModuleDebugInfoSession`）。
    - `dap/`：拆分为 `formatters/{__init__,lldb_memory,containers,exceptions_and_watch}.py`、门面 `lldb_formatters.py`、`dap_purifier.py` 与 `backend_session.py`。
    - `lsp/`：拆分为 `hir_symbol_views.py`、`hir_index.py`、`builtin_member_specs.py`、`incomplete_recovery.py`、`completion_items.py`、`signature_help.py` 与门面 `completion_and_signature.py`。
  - Ruff（100 列宽）与 BasedPyright：主仓库新增/修改模块、`lsp/`、`dap/` 全部 `0 errors, 0 warnings`。
  - 主仓库 `tests/unit`：4784 项全部通过（含实机 `/opt/homebrew/opt/llvm/bin/lldb` 断点与变量检视单测 `test_dwarf_debug_build.py`）。
  - 主仓库相关集成测试：`test_build_cli_integration.py`（`5 passed`）、`test_function_scope_integration.py` 与 `test_exception_integration.py`（`291 passed`；对 2 项遗留文本/旧块级作用域断言已通过 `git archive main` 基线复现确认为 `main` 既有状态，零新增回归）。
  - `lljit/` 子模块全量测试：`PYTHONPATH=lljit/src pytest -q lljit/tests` -> `243 passed in 1.12s`。
  - `dap/` 子模块全链路实机测试：`PYTHONPATH=dap/src:. pytest -q dap/tests` -> `8 passed`（含真实 `cy build -g` + `lldb-dap` 断点、容器/variant 树状展开、Watch 求值、单步与 Python 风格异常断点）。
  - `lsp/` 子模块全量协议测试：`PYTHONPATH=lsp/src:. pytest -q lsp/tests` -> `9 passed in 3.72s`。
  - `vscode-extension/` 构建与测试：`npm run check:syntax && npm run typecheck && npm run build && npm test` -> `4 passed in 93ms`。
- **设计文档沉淀**：已将稳定的五仓协同职责边界、DWARF + `.cy-debug.json` 调试契约、自托管 DAP 架构与 LSP 独立反向索引及输入期容错恢复机制整理至 [`../design/lsp-dap-vscode-architecture.md`](../design/lsp-dap-vscode-architecture.md)。
