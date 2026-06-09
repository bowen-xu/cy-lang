# Cy Compiler — TODO

> 当前阶段以 `docs/grammar.md` 中非并发语法为主线已经完成主要实现和回归补强。下面是后续可继续做的事项；不作为当前阶段阻塞项。

## 设计级后续

- 并发模型仍未设计/实现。`docs/grammar.md` 已明确将其作为后续扩展。
- protocol/interface 仍可继续演进更完整的 type-erasure/interface 机制；当前阶段已覆盖 runtime protocol vref、关联类型约束、默认方法和 reflection target。
- 异常对象模型后续可从当前 `ExceptionState.object` 内嵌兼容对象升级为统一 heap exception object；需要同时迁移 `except as e` 的表面绑定模型。
- 用户宏/自定义 decorator 机制仍未开放；当前只有内建 decorator registry，并会拒绝未知 decorator。
- Unicode grapheme 规则当前是第一阶段 UAX #29 子集实现；后续可替换为更完整的生成表/算法，但保持 `str.grapheme_len()` API 不变。

## 工程收尾

- 将目前仍由 `NotImplementedError` 兜底的不可达/非法路径逐步改为更明确的语义诊断，优先处理用户能直接触发的语法表面。
- 继续收拢 MIR/codegen 中按名称猜测 class/method/field 的旧路径，优先消费 HIR 已解析 metadata。
- 对多名义基类的保守拒绝边界做更细的诊断整理，例如 diamond、重复祖先、同名字段冲突和未来消歧语法。
- 关注外部 typed assignment 引入 class 字段后的继承/match positional field 顺序；当前已覆盖普通 class、variant 字段和泛型实例字段，后续可补跨模块/多基类组合测试。
- 保持 generated ANTLR 文件与 `cyc/grammar/definition/Cy.g4` 同步；后续改 grammar 后需要重新生成并提交生成物。

## 测试/验证

- 当前阶段主要使用 targeted integration tests、`py_compile` 和 `git diff --check`；完整 integration suite 未作为最终收尾运行，主要因为同进程 MCJIT/global state 历史上可能累积崩溃。
- 若要做发布级验证，建议分批运行 integration tests，必要时按测试文件隔离进程，并记录是否仍存在 MCJIT 状态问题。
- 针对 runtime callable、container ownership、exception payload cleanup、variant class-value address semantics 这些高风险路径，后续改动时优先跑对应精确回归。
- 手动修改当前阶段代码前，建议先保留当前工作树快照或提交当前变更，避免和后续人工编辑混淆。
