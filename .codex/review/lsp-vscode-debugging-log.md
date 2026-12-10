# Cy LSP / DAP / VS Code 插件开发过程记录

对应计划基线：[`../plans/lsp-vscode-debugging.md`](../plans/lsp-vscode-debugging.md)

> **使用约定**：
> 1. [`../plans/lsp-vscode-debugging.md`](../plans/lsp-vscode-debugging.md) 作为冻结的目标与计划基线，非设计目标/计划变更不得修改。
> 2. 开发过程中的阶段进度、阅读笔记、关键发现、问题排查、快速测试与阶段收口全量测试结果，全部在本文件中按时间与阶段追加维护。

---

## 阶段进度总览

- [x] **Phase 0**：三个 Git 子模块（`lsp/`、`dap/`、`vscode-extension/`）接入与工程骨架初始化
- [ ] **Phase 1**：主仓库全链路 `SourceSpan`、内存源码输入与多错误收集
- [ ] **Phase 2**：DWARF 调试信息发射、`cy build -g` 与 `.cy-debug.json` 调试类型元数据
- [ ] **Phase 3**：`dap/` 自托管 Cy Debug Adapter（对标 Python Debugger 体验）
- [ ] **Phase 4**：`vscode-extension/` 前端交互与一键调试闭环
- [ ] **Phase 5**：`lsp/` 查询索引层与核心语言服务落地
- [ ] **Phase 6**：输入期容错补全、重载签名提示与进阶打磨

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
