# Cy Compiler — TODO

## Exception runtime / ABI

- [ ] 将 Cy 异常底层机制从当前显式 `ExceptionState*` 传播模型，迁移到类似 C++ zero-cost exception 的表驱动栈展开机制。
  - Plan：`docs/zero-cost-exception-abi-plan.md`
  - Dynamic dispatch 子计划：`docs/clean-dynamic-dispatch-abi-plan.md`
  - 背景：临时禁用异常 ABI 的实验显示，递归热路径性能从约 `0.106s` 降到约 `0.073s`，当前显式异常状态参数和调用后 flag 检查是主要性能瓶颈。
  - 目标：正常路径不再为每次可能抛异常的调用传递并检查异常 flag。
  - 需要研究 LLVM EH 表达方式：`invoke`、`landingpad`/EH pads、personality function、cleanup/catch dispatch、栈展开 metadata。
  - 需要设计 Cy 异常对象 ABI、类型匹配规则、`try/except/finally` 与对象析构/cleanup 的交互。
  - 需要明确平台策略：Itanium ABI（macOS/Linux）优先，Windows SEH 可后续单独规划。
  - 迁移期间应保留当前异常语义测试，并新增正常路径性能回归测试。

## Exception runtime / ABI with LLJIT

- [x] 为 `cy run` / `cy build` 增加 native executable cache。
  - 当前原因：zero-cost EH 依赖平台 unwinder；llvmlite MCJIT 对 C++ carrier exception 穿过 JIT frame 不可靠，所以含 active `__cy_personality_v0` 的程序需要走 native object + `clang++` 链接执行路径以保证异常语义正确。
  - 已实现：按 linked IR、优化等级、target triple、platform、support runtime 版本等生成 cache key，避免重复运行同一程序时每次重新 `clang++` 链接。
  - `cy run`：含 active zero-cost EH 的程序命中 run executable cache 后跳过 object emission 和 native link。
  - `cy build`：命中 build executable cache 后复制到用户指定 output，覆盖语义保持不变。
  - 配套：`cy run/build/ir --profile` 已能记录 pipeline 耗时和 JSON snapshot，后续可用来分析 cache 效果和编译阶段热点。

- [ ] 统一 `cy run` 执行后端到 LLVM ORC JIT / LLJIT。
  - 目标：消除当前“无 active zero-cost EH 走 MCJIT、有 active zero-cost EH 走 native executable”的不统一行为。
  - 方向：迁移到 LLVM ORC JIT / LLJIT，使 JIT 生成的代码正确注册 EH frame / unwind metadata，并能参与平台 unwinder。
  - 前置条件：zero-cost exception 语义和 ABI 主体稳定，`try/except/finally`、constructor cleanup、module lifecycle 等核心路径已有充分回归测试。
  - 要求：统一后 `cy run` 对有无 exception 的程序都走同一执行模型；native executable + cache 保留为 fallback、性能对照或 `cy build` 路径。
  - 注意：不要在当前异常机制迁移未稳定前立即实施，避免同时引入 JIT 框架替换和异常 ABI 迁移两类风险。

## Grounding / primitive lowering

- [ ] 重构 grounding 路径：不要把内建操作直接 ground 到 MIR `Opcode`，而是 ground 到对应的内建 inline 函数，并标记为必须 inline。
  - Plan：`docs/grounding-inline-builtins-plan.md`
  - 目标：语义层保持“函数调用/重载解析”的统一模型，同时在 LLVM IR 生成和优化阶段强制 inline，避免运行时动态调用开销。
  - 需要为 primitive 算术、比较、转换等内建操作设计统一的 inline 函数声明/属性，例如 `alwaysinline`、`readnone`/`willreturn` 等。
  - LLVM IR 生成时应确保这些内建 inline 函数可被优化器完全展开；若未 inline，应作为编译器错误或性能回归暴露。
  - 需要增加 IR 级测试，确认 `_add_int64_int64`、`_sub_int64_int64`、`_div_*` 等热路径不会残留为普通 runtime call。
