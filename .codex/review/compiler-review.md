# Cy 编译器 Review 与例子工作记录

本文件是编译器 review、修改和例子程序工作的长期记录入口。相关路线、计划、笔记、问题、决策、
验证结果与例子索引统一维护在这里，避免散落在临时对话或仓库根目录。

专项审计：[`grammar-implementation-audit.md`](grammar-implementation-audit.md) 逐节核对语法设计的实现状态、
受控限制、ad-hoc 边界与验证证据。

语法单元模块化重构路线见
[`../plans/syntax-unit-modularization.md`](../plans/syntax-unit-modularization.md)。初始审计确认 HIR/codegen
存在循环 facade/fragment，MIR 依赖开放式 mixin 状态；先建立依赖门禁与 typed metadata/session，
再迁移各语法单元。重构保持语言行为、ABI、LLJIT 和现有诊断边界不变。

## 1. 当前状态

- 最近更新：2026-07-28
- 当前阶段：Review 基线已建立，准备进入 R0
- 总体目标：系统 review 并改进编译器代码，同时用可运行的 Cy 例子固化语言行为和关键边界。
- 工作原则：先确认行为契约，再判断实现问题；先做窄而完整的修改，再扩展 review 范围。

## 2. 维护约定

每次相关工作都按以下顺序更新本文件：

1. 在“当前工作项”登记目标、范围、入口文件和预期验证。
2. 开始修改前记录已阅读的设计文档、测试和调用方。
3. 在“Review 笔记”记录事实、控制流、数据流、不变量和仍待确认的问题。
4. 发现问题时分配稳定编号，并写入“问题与决策日志”；不要只在对话中保留结论。
5. 修改后记录提交、行为保持依据和验证结果。
6. 新增或修改例子时更新“例子程序索引”，说明它展示或回归保护的语言行为。
7. 工作项结束后填写结论和后续动作，再将路线中的状态同步更新。

记录只保留对后续工作有复用价值的信息。一次性的命令输出、完整日志和大段 IR 不直接粘贴进来；
应记录结论，并指向稳定的测试、文件或产物。

状态统一使用：

- `待开始`
- `进行中`
- `已完成`
- `阻塞`
- `暂缓`

问题严重性统一使用：

- `P0`：会造成数据破坏、错误代码生成或无法安全发布。
- `P1`：重要语义、ABI、生命周期或异常路径错误。
- `P2`：局部正确性、可维护性、诊断或测试缺口。
- `P3`：低风险清理、命名、文档或例子改进。

## 3. Review 总路线

Review 按编译流水线推进。跨阶段问题在最早拥有该语义的阶段修复，避免在下游 emitter 中添加补丁。

| 阶段 | 范围 | Review 重点 | 状态 |
|---|---|---|---|
| R0 | 基线与入口 | CLI、模块加载、编译入口、缓存键、阶段编排 | 进行中 |
| R1 | 语法与 HIR 构建 | CST 映射、来源位置、声明预绑定、import 与初始化顺序 | 待开始 |
| R2 | HIR 语义分析 | 名称绑定、类型推导、overload、泛型、协议、常量求值 | 待开始 |
| R3 | MIR lowering | 控制流、存储身份、copy/destroy/assignment/return、cleanup | 待开始 |
| R4 | 异常与生命周期 | zero-cost EH、invoke、catch、finally、payload 与 unwind | 待开始 |
| R5 | LLVM codegen | provider metadata、opaque pointer、callable、容器、variant、vref | 待开始 |
| R6 | 运行时与 LLJIT | support C ABI、符号注册、JIT 生命周期、in-process build | 待开始 |
| R7 | TypeFlow | CFG、路径敏感事实、借用/别名、gate 与编译器适配 | 待开始 |
| R8 | 例子与文档 | 正向示例、错误诊断示例、边界回归示例 | 待开始 |

### 每阶段的固定检查

- 外部可观察行为、公共 API、ABI、CLI 和文件格式是否保持兼容。
- 语义是否在正确层次决议，是否有 MIR/codegen 重新猜测 HIR 语义。
- 状态、所有权、身份和生命周期是否由清晰的领域对象表达。
- copy、destroy、assignment、return、正常退出和异常 cleanup 是否成对闭合。
- 生成文件是否从权威来源更新。
- 测试是否验证稳定行为，而非完整 IR 文本、临时名称或排版。
- 是否能用一个最小 Cy 例子说明或回归保护本阶段的关键行为。

## 4. 当前工作项

| 字段 | 内容 |
|---|---|
| 编号 | CR-000 |
| 状态 | 已完成 |
| 目标 | 建立编译器 review 与例子工作的持久记录机制 |
| 范围 | 根 `AGENTS.md` 与本文件 |
| 入口文件 | `AGENTS.md`、`.codex/review/compiler-review.md` |
| 已读资料 | 根 `AGENTS.md`、完整项目代码阅读结果 |
| 预期验证 | Markdown 结构检查、链接目标检查、Git diff 与精确提交检查 |
| 完成条件 | 后续任务能从根 `AGENTS.md` 定位本文件，并按统一格式继续维护 |

## 5. Review 笔记

### 2026-07-28：全项目阅读基线

编译主线为：

```text
源码
  → ANTLR CST
  → HIR
  → 名称绑定、类型推导、overload 与泛型决议
  → MIR
  → LLVM IR
  → LLJIT 执行或构建
```

已确认的长期架构边界：

- HIR 负责语言语义；MIR 与 codegen 消费 resolved metadata，不重新猜测前端决议。
- primitive 行为由 grounding registry 和生成器维护，优化后由 residual gate 检查。
- 异常主线是 zero-cost EH，legacy hidden-state 只能存在于明确记录的受控边界。
- 容器、class value、引用、variant 和 callable 的 ABI review 必须覆盖完整生命周期。
- native/provider 边界负责传播 opaque-pointer 所需 metadata。
- `cy run` 和 `cy build` 的正常路径保持进程内执行与链接，不引入外部工具 fallback。
- TypeFlow 是独立的流敏感分析与 gate，不替代 HIR 类型系统。

高风险 review 区域：

1. 泛型单态化后的二次名称绑定与类型推导。
2. MIR cleanup stack 与正常/异常控制流的汇合。
3. callable、容器元素和 class value 的复制与析构闭包。
4. catch payload 的借用、保留和跨作用域逃逸。
5. native provider 的 pointee、calling convention 和返回 ABI metadata。
6. JIT/build support symbol 与 bitcode/archive 的组合。

## 6. 问题与决策日志

| 编号 | 日期 | 严重性 | 区域 | 摘要 | 状态 | 决策或后续动作 |
|---|---|---|---|---|---|---|
| CR-000 | 2026-07-28 | P3 | 协作流程 | 缺少统一的编译器 review 与例子工作记录入口 | 已完成 | 建立本文件，并由根 `AGENTS.md` 强制导航 |

新增问题时使用下一个连续编号。若问题转化为代码修改，应在同一行补充对应测试和提交。

## 7. 修改与验证日志

| 日期 | 工作项 | 修改边界 | 行为保持依据 | 验证 | 提交 |
|---|---|---|---|---|---|
| 2026-07-28 | CR-000 | 仅协作文档 | 不修改编译器、运行时、语言或 ABI | `git diff --check`；导航目标存在；精确审阅暂存区 | 见创建本文件的 `docs(review)` 提交 |

## 8. 例子程序规划与索引

例子应小而完整，并至少包含以下信息：

- 展示的语言特性或回归行为。
- 预期标准输出或预期诊断。
- 对应的 review 问题、测试或设计边界。
- 是否适合作为用户教程；纯内部 ABI 探针不混入用户示例。

计划路线：

| 编号 | 主题 | 建议内容 | 状态 | 路径 |
|---|---|---|---|---|
| EX-001 | 基础值语义 | 变量、函数、控制流与基础类型 | 待开始 | 待定 |
| EX-002 | overload 与泛型 | 静态决议和单态化的可观察行为 | 待开始 | 待定 |
| EX-003 | class 与协议 | 构造、方法、继承、协议调用 | 待开始 | 待定 |
| EX-004 | 容器生命周期 | list/dict/set 的值语义与元素析构 | 待开始 | 待定 |
| EX-005 | 引用模型 | ref、cref、vref 与所有权边界 | 待开始 | 待定 |
| EX-006 | variant 与 match | tag narrowing、穷尽分支与诊断 | 待开始 | 待定 |
| EX-007 | 异常处理 | raise、catch、finally 与 cleanup | 待开始 | 待定 |
| EX-008 | callable 与闭包 | 捕获、传递、返回和生命周期 | 待开始 | 待定 |

## 9. 下一步

1. 从 R0 开始 review `cyc/main.py`、`cyc/compiler.py`、模块加载入口及其直接测试。
2. 为 R0 选定第一个可运行例子，建立代码 review 与例子程序之间的双向索引。
