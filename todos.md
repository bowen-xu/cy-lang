# Cy Compiler — TODO

## Exception runtime / ABI

- [ ] 将 Cy 异常底层机制从当前显式 `ExceptionState*` 传播模型，迁移到类似 C++ zero-cost exception 的表驱动栈展开机制。
  - 目标：正常路径不再为每次可能抛异常的调用传递并检查异常 flag。
  - 需要研究 LLVM EH 表达方式：`invoke`、`landingpad`/EH pads、personality function、cleanup/catch dispatch、栈展开 metadata。
  - 需要设计 Cy 异常对象 ABI、类型匹配规则、`try/except/finally` 与对象析构/cleanup 的交互。
  - 需要明确平台策略：Itanium ABI（macOS/Linux）优先，Windows SEH 可后续单独规划。
  - 迁移期间应保留当前异常语义测试，并新增正常路径性能回归测试。
