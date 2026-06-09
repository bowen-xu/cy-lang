# Cy Compiler — TODO

> 当前阶段以 `docs/grammar.md` 中非并发语法为主线已经完成主要实现和回归补强。下面是后续可继续做的事项；不作为当前阶段阻塞项。

## 设计级后续

- 并发模型仍未设计/实现。`docs/grammar.md` 已明确将其作为后续扩展。
- protocol/interface 仍可继续演进更完整的 type-erasure/interface 机制；当前阶段已覆盖 runtime protocol vref、关联类型约束、默认方法和 reflection target。
- 异常对象模型后续可从当前 `ExceptionState.object` 内嵌兼容对象升级为统一 heap exception object；需要同时迁移 `except as e` 的表面绑定模型。
- 用户宏/自定义 decorator 机制仍未开放；当前只有内建 decorator registry，并会拒绝未知 decorator。
- Unicode grapheme 规则当前是第一阶段 UAX #29 子集实现；后续可替换为更完整的生成表/算法，但保持 `str.grapheme_len()` API 不变。

## 工程收尾

- 已处理一轮用户可触发的 HIR/MIR 兜底诊断：slice/subscript assignment、subscript read、未知字段/方法、不可调用值、`ref/cref` 下标取址、lvalue lowering、普通 expression lowering 和 class method call 的若干内部 fallback 已改为明确语义错误。后续仍可继续清理其它内部 fallback。
- 已处理一处 MIR 按名称猜测路径：subscript lvalue lowering 不再通过 `Class____setitem__` 文本判断 setter-only 对象，而是消费 HIR 的 `resolved_setitem` metadata。后续仍可继续收拢其它 MIR/codegen 名称兜底。
- 已显式补齐 `range(...)` 和内建异常构造的 HIR 类型推断边界；`ValueError(...)` 等内建异常构造只允许出现在 `raise` 中，普通表达式不再拖到 LLVM codegen 失败。
- 已补齐 imported class/protocol 进入 TypeInferrer 绑定映射，避免 imported tuple/variant alias narrowing 后字段读取依赖旧的 unknown-field 兜底。
- 已补一轮多名义基类保守拒绝边界：同名字段、重复直接基类、共享祖先，以及直接/间接重复 base subobject 都有明确诊断回归。未来若支持这些布局，需要先设计显式消歧语法或更完整的 base-subobject layout。
- 已补外部 typed assignment 引入 class 字段后的继承/match positional field 顺序回归；当前覆盖普通 class、variant 字段、泛型实例字段和继承 positional match 组合。后续仍可按需补跨模块/多基类组合测试。
- 本轮收尾未修改 `cyc/grammar/definition/Cy.g4` 或 generated ANTLR 文件；当前无需重新生成。后续若改 grammar，仍需按 README 命令重新生成并提交 `cyc/grammar/antlr/*`。
- 已新增根目录 `User-guide.md` 入门指南，并修复 Quick Start 会触发的 `print`/`NoneType` 返回 lowering 与 `print(..., sep=..., end=...)` varargs keyword 特化问题。

## 测试/验证

- 2026-06-09 收尾复验：15 个 integration 测试文件已按文件级隔离进程全部跑通，共 1256 个用例；全量 unit tests 共 48 个用例通过；`python -m compileall cyc tests` 和 `git diff --check` 通过。
- 2026-06-09 用户指南复验：`User-guide.md` 中 35 个可运行/多文件示例通过；`./cy run examples/hello.cy`、`./cy run examples/print.cy` 通过；全量 unit tests、`test_scope_overloader_integration`（含新增 print 回归）、`test_ref_model_integration`、`test_exception_integration`、`python -m compileall cyc tests` 和 `git diff --check` 通过。
- 当前阶段已使用 targeted integration tests、15 个 integration 测试文件的文件级隔离验证、全量 unit tests、Python 编译检查和 `git diff --check`；完整 integration suite 未作为单一同进程命令运行，主要因为同进程 MCJIT/global state 历史上可能累积崩溃。
- 若要做发布级验证，建议继续按测试文件隔离进程或分批运行 integration tests，并记录是否仍存在同进程 MCJIT 状态问题。
- 针对 runtime callable、container ownership、exception payload cleanup、variant class-value address semantics 这些高风险路径，后续改动时优先跑对应精确回归。
- 手动修改当前阶段代码前，建议先保留当前工作树快照或提交当前变更，避免和后续人工编辑混淆。
