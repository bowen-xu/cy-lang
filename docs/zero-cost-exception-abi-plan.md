# Cy Zero-Cost Exception ABI Plan

## Related TODO

对应 `todos.md`：

> 将 Cy 异常底层机制从当前显式 `ExceptionState*` 传播模型，迁移到类似 C++ zero-cost exception 的表驱动栈展开机制。

本计划描述这个 TODO 的前因后果、目标 ABI、需要修改的模块、阶段性实现顺序和验收方式。

## Executive Summary

这个计划要解决的是 Cy 当前异常 ABI 对普通热路径的系统性污染：只要函数“可能抛异常”，当前实现就会把 hidden `ExceptionState*` 放进函数签名，并在每个调用点之后检查异常 flag。Fibonacci 这类递归样例已经证明，即使实际没有异常发生，这个机制也会让优化后的代码明显慢于同等 C++。

目标不是做 no-throw 分析，也不是在少数样例上临时关掉异常参数，而是把异常底层机制迁移到类似 C++ 的 zero-cost exception：正常路径使用干净的函数 ABI；只有真正抛异常时才通过 unwinder、landing pad、catch dispatch 和 cleanup 处理异常。

优先级最高的修改顺序是：

1. 收紧旧显式 ABI 的边界，让所有 hidden exception state 逻辑只通过集中 helper 出入。
2. 固定 Cy exception object / typeinfo / ownership 规则。
3. 在 MIR 中完整表达 `invoke`、landing pad、catch、cleanup、resume。
4. 让 call lowering 在 EH region 内自动生成 `invoke`，普通区域继续生成干净 `call`。
5. 迁移 `raise`、`try/except/finally`、iterator/container/vref/callable 等边缘路径。
6. 删除旧 `ExceptionState*` ABI，并用 IR 回归测试禁止它重新进入普通热路径。

完成后，普通递归、小函数调用、无异常发生的 `try` 正常路径都不应再出现 `__cy_exc_state`、`ExceptionState*` 或调用后 flag check。

## How To Use This Plan

本文档是 `todos.md` 中 `Exception runtime / ABI` TODO 的执行计划。后续修改时建议按阶段推进：

- 每个阶段只引入一种新的 ABI 能力，避免同时修改 exception object、MIR EH、call lowering 和 runtime unwinder。
- 每个阶段都需要保留或新增 IR 级断言，确认普通热路径没有重新引入显式异常状态。
- 每个阶段完成后更新本文档的状态说明，并把关键验证命令记录到 `records.md`。
- 如果实现中发现 llvmlite 无法表达某类 EH IR，应先把绕行方案封装在 `cyc/codegen/eh.py`，不要让 LLVM 文本拼接散落到普通 codegen。

## References

实施时需要同时参考：

- `todos.md`：待办事项来源。
- `docs/architecture.md`：compiler、MIR、LLVM codegen、support/runtime 的整体结构。
- `docs/compiler-pipeline.md`：HIR 到 MIR、MIR 到 LLVM IR 的实际流水线。
- `docs/mir.md`：MIR opcode、控制流和 EH 表达的位置。
- `docs/grammar.md`：异常、`try/except/finally`、函数调用、class value cleanup 的用户语义。
- `cyc/mir/exception_abi.py`：当前异常 ABI 判断入口。
- `cyc/mir/functions.py`：函数 lowering、hidden 参数注入、函数签名生成。
- `cyc/mir/expression_calls.py`：普通调用、method call、callable call 的 MIR lowering。
- `cyc/mir/exceptions.py`：当前 `raise`、`try/except/finally` lowering。
- `cyc/mir/cleanup.py`、`cyc/mir/iterator_exceptions.py`：异常传播时的资源清理。
- `cyc/codegen/eh.py`、`cyc/eh_abi.py`、`support/eh.cpp`：后续 zero-cost EH 的 codegen/runtime 边界。

## Current Repository State

截至本文档更新时，仓库已经有部分迁移基础，后续实现应在这些入口上继续收敛，而不是另起一套临时机制：

- `cyc/mir/exception_abi.py` 已经承担显式异常 ABI 的集中判断职责。
- `MirFunction` 已具备记录 exception lowering mode 的方向。
- `cyc/mir/eh.py`、`cyc/codegen/eh.py`、`cyc/eh_abi.py`、`support/eh.cpp` 是 zero-cost EH 的目标承载位置。
- 迁移期可以保留 `EXPLICIT_STATE` 与 `ZERO_COST` 两种 mode，但所有新代码必须能说明属于哪一种 mode。
- Fibonacci 对比实验已经确认：关闭显式异常状态后，递归热路径性能明显改善，因此本 TODO 是性能关键路径，不是单纯重构。

## Source Of Truth And Document Boundary

本文档是异常 ABI TODO 的实施 source of truth。相关文档分工如下：

- `todos.md` 只保留待办事项摘要和本文档链接。
- `docs/compiler-runtime-optimization-plan.md` 只保留 compiler/runtime 优化总览和跨 TODO 状态。
- 本文档记录异常 ABI 的背景、后果、设计目标、分阶段修改计划、风险和验收标准。
- 每完成一个阶段，需要同步更新本文档的 `Current Repository State`、`Implementation Tracking Checklist`，并在 `records.md` 记录实际命令和结果。

不要把新的异常迁移细节只写进 issue、提交说明或临时代码注释；这些内容最终都应落到本文档或更底层的 `docs/mir.md` / `docs/compiler-pipeline.md` / `docs/grammar.md`。

## Background

Cy 当前异常机制采用显式状态传播模型。可能抛异常的函数会额外接收 hidden `ExceptionState*` 参数；调用者在调用之后读取异常状态，判断是否继续执行、跳转到 `except/finally`，或继续向上传播异常。

这种模型在早期实现中很实用：

- lowering 直观，不依赖平台 unwinder。
- MIR 中可以用普通 block 和 flag dispatch 表达异常。
- `try/except/finally`、cleanup、构造失败等语义更容易先跑通。

但它有一个根本性能问题：**正常路径也要持续支付异常成本**。即使程序没有抛异常，每一次可能抛异常的函数调用都要传递异常状态，并在调用后检查 flag。递归、小函数调用、迭代器、容器访问、构造函数调用都会被这个 ABI 污染。

Fibonacci 实验已经暴露了这个问题：

- 保留显式异常 ABI 时，Cy `-O3` 仍明显慢于 C++。
- 临时禁用异常 ABI 后，递归热路径性能大幅接近 C++。
- 这说明主要瓶颈不是 primitive `_add/_sub` 这类调用，而是函数签名和调用点上的异常状态传播。

C++ 的异常机制采用 zero-cost normal path：普通调用不传异常状态，也不在调用后检查异常 flag。编译器生成 unwind table；真正抛异常时，runtime unwinder 根据表信息展开栈、执行 cleanup、进入匹配的 handler。正常路径干净，异常路径更贵。

Cy 后续应迁移到同类模型：**正常路径不承担异常传播成本，只有真正抛异常时进入 unwinder 路径**。

## Consequence If Not Fixed

如果继续保留当前显式状态传播模型：

- 所有可能抛异常的函数签名都会长期携带 hidden `ExceptionState*`。
- 小函数和递归函数无法生成接近 C++ 的干净 call ABI。
- 每个调用点都要插入异常 flag 检查，优化器很难完全消除。
- `try/except/finally`、iterator、vref、callable、container callback 等路径会继续围绕旧 ABI 扩散。
- 后续即使 primitive builtin 已经 inline，函数调用密集场景仍会被异常 ABI 拖住。

因此，这不是局部 peephole 能解决的问题，需要迁移底层异常 ABI。

## Goals

- 普通 Cy 函数签名不再携带 hidden `ExceptionState*`。
- 普通调用后不再生成异常 flag 检查。
- `raise` 通过 runtime throw 进入平台 unwinder。
- `try/except/finally` 通过 LLVM EH 控制流表达。
- cleanup、析构、`finally` 能在异常展开路径上执行。
- `except T as err` 能拿到类型正确的异常对象。
- bare `raise` 能重新抛出当前 active exception。
- macOS/Linux 优先采用 Itanium-style ABI；Windows SEH 后续单独规划。
- 迁移完成后，普通热路径 IR 中不再出现 `__cy_exc_state`、`ExceptionState*`、调用后 flag check。

## Non-Goals

- 不做 no-throw 静态分析来绕过问题。目标是底层机制迁移，而不是只优化“当前看起来不会抛异常”的函数。
- 不为了性能牺牲 `try/except/finally` 语义。
- 不在第一阶段实现完整 traceback。
- 不在第一阶段覆盖 Windows SEH。
- 不一次性解决析构函数抛异常的全部复杂语义；可以先限制析构期间抛异常为 abort 或编译错误。
- 不让临时 fast path 成为最终机制。若存在“无 try 的简单模块禁用异常状态”的实验，只能作为验证性能瓶颈的过渡手段。

## Cause And Effect Chain

这个 TODO 的直接起因是 Fibonacci 对比实验：

```text
Cy -O3 with explicit exception ABI:       ~0.106s
Cy -O3 with exception ABI temporarily off: ~0.073s
C++ -O2 reference:                         ~0.086s
```

这个结果说明：

- `_add_int64_int64` / `_sub_int64_int64` 这类 primitive call 已经不是主要瓶颈。
- 真正拖慢递归热路径的是函数 ABI 被异常传播污染。
- 当前每次递归调用都要传 hidden exception state，并在调用后检查异常 flag。
- 这种成本和实际是否抛异常无关，所以正常路径也持续付费。

当前显式 ABI 的问题链路是：

```text
函数可能抛异常
-> 函数签名追加 ExceptionState*
-> 所有调用点追加 hidden 参数
-> 调用后读取 flag
-> 若 flag 表示异常则跳转到传播/handler block
-> 即使没有异常，热路径也多出参数传递、内存读写和控制流
```

目标 zero-cost ABI 的问题链路应变为：

```text
函数可能抛异常
-> 普通调用仍保持普通 ABI
-> 只有处在 handler/cleanup region 的调用点使用 invoke
-> 运行时抛异常时才进入 unwinder
-> unwinder 根据 table 跳转到 landingpad / cleanup / catch
-> 正常路径没有显式异常状态传递和调用后 flag check
```

因此，这个 TODO 的核心收益不是让异常本身更快，而是让“没有异常发生”的普通路径变干净。

## Implementation Principles

- 先收敛边界，再替换机制。旧 `ExceptionState*` ABI 必须先集中到少数 helper，避免迁移过程中旧逻辑继续扩散。
- 不用 no-throw 分析掩盖 ABI 问题。即使函数理论上可能抛异常，正常路径也应保持干净 ABI。
- MIR 必须显式表达 EH 控制流。`invoke`、landing pad、catch dispatch、cleanup、resume、throw 都应能在 MIR 中检查，不应隐藏在普通 call 的临时 flag 中。
- 旧显式 ABI 和新 zero-cost ABI 可以短期共存，但每个函数和调用点必须能明确说明使用哪种 mode。
- `main`、module init/fini、constructor、iterator、vref、callable、container 等边界路径不能靠样例特判；这些路径要逐步接入同一套 EH-aware call builder。
- 新 runtime 边界必须稳定封装在 `cyc/eh_abi.py`、`cyc/codegen/eh.py`、`support/eh.cpp`，避免 LLVM EH 细节散落到普通 codegen。

## Target Model

普通调用应生成干净 call：

```llvm
%value = call i64 @fibonacci(i64 %n)
```

当前函数需要处理异常或 cleanup 时，可能抛异常的调用使用 `invoke`：

```llvm
%value = invoke i64 @may_throw(i64 %x)
    to label %normal
    unwind label %landing
```

landing pad 进入 catch / cleanup dispatch：

```llvm
landing:
  %lp = landingpad { ptr, i32 }
      cleanup
      catch ptr @__cy_typeinfo_ValueError
```

未捕获异常继续传播：

```llvm
resume { ptr, i32 } %lp
```

第一阶段可沿 LLVM Itanium-style `invoke` / `landingpad` / `resume` 验证。若 llvmlite 表达能力不足，再局部引入 LLVM IR 文本生成或更底层 LLVM binding，但 EH codegen 必须封装在独立模块中，不能污染普通 codegen。

## Design Decisions

- 默认方向采用 C++/Itanium 风格的 zero-cost exception，而不是继续扩展显式 `ExceptionState*`。
- 不依赖 no-throw 分析消除异常 ABI。no-throw 分析可以作为未来优化，但不能成为异常机制正确性的前提。
- MIR 必须显式表达 EH region、landingpad、catch、cleanup、resume，避免把异常控制流藏在普通 `Opcode.CALL` 的 metadata 中。
- runtime ABI 负责和平台 unwinder 交互；MIR/codegen 只通过稳定 symbol 调用 runtime 边界。
- 迁移期允许旧显式 ABI 与新 EH ABI 并存，但必须有清晰边界，不能让第三套临时机制扩散。
- macOS/Linux 优先；Windows SEH 不混入第一阶段设计。

## Detailed Modification Map

### MIR Layer

需要修改或新增：

- `cyc/mir/exception_abi.py`
  - 定义异常 lowering mode。
  - 集中判断函数、方法、调用点是否仍使用旧显式 ABI。
  - 提供旧 ABI 迁移期的唯一入口。
- `cyc/mir/ir.py`
  - 在 `MirFunction` 上记录 personality、EH regions、landing blocks。
  - 增加可表达 `throw` / `resume` / `invoke` 的结构或 opcode。
- `cyc/mir/eh.py`
  - 定义 EH region、landing pad、catch clause、cleanup action。
  - 定义 active EH context 的数据结构。
- `cyc/mir/functions.py`
  - 普通函数默认不再注入 `ExceptionState*`。
  - 旧 ABI 只在明确处于 `EXPLICIT_STATE` mode 时注入。
  - zero-cost mode 下函数签名必须保持用户可见参数形状。
- `cyc/mir/expression_calls.py`
  - 建立 EH-aware call builder。
  - 在普通 region 生成普通 call。
  - 在需要 handler/cleanup 的 region 生成 invoke 形态。
  - 旧 ABI 的 hidden arg patch 只保留在 explicit mode。
- `cyc/mir/exceptions.py`
  - `raise` 改为构造异常对象并进入 `throw`。
  - `try/except/finally` 改为建立 EH region、landing block 和 dispatch block。
  - bare `raise` 改为使用 active exception context。
- `cyc/mir/cleanup.py`
  - cleanup action 可同时服务正常路径、return 路径、异常 unwind 路径。

### LLVM Codegen Layer

需要修改或新增：

- `cyc/codegen/eh.py`
  - 作为 LLVM EH 指令发射的唯一入口。
  - 发射 personality、`invoke`、`landingpad`、`resume`、`unreachable`。
  - 发射 begin/end catch、type match、rethrow runtime call。
- `cyc/codegen/functions.py`
  - 根据 `MirFunction.personality` 设置 LLVM function personality。
  - 为 EH blocks 生成正确 basic block 顺序。
- `cyc/codegen/calls.py`
  - 区分普通 call、invoke、nothrow helper call。
  - 不在 zero-cost mode 下追加 hidden exception state。
- `cyc/codegen/llvm_gen.py`
  - 确保所有 EH runtime symbols 被声明并链接。
  - 对 verifier / optimization pass 的异常 IR 兼容性加测试。

### Runtime Support Layer

需要修改或新增：

- `cyc/eh_abi.py`
  - 集中定义 runtime symbol 名称、typeinfo symbol、exception object layout。
- `support/eh.cpp`
  - 实现 `cy_throw`、`cy_rethrow`、`cy_begin_catch`、`cy_end_catch`。
  - 提供 personality function 边界。
  - 将 Cy exception object 转为平台 unwinder 可识别的对象。
  - 支持 uncaught exception 的基础诊断。
- support build/link path
  - 确保 `eh.cpp` 被纳入 runtime support。
  - object emission、executable link、CLI run 路径都能链接 EH runtime。

## First Implementation Slice

为了避免一次性重写整个异常系统，建议下一轮实施按下面的最小闭环推进：

1. **稳定模式边界**
   - 审计 `cyc/mir/exception_abi.py`、`cyc/mir/functions.py`、`cyc/mir/expression_calls.py`。
   - 确保 hidden `ExceptionState*` 注入、调用点 hidden 参数追加、调用后 flag check 只有集中 helper 能触发。
   - 给 zero-cost mode 增加负向测试：函数签名和调用点不得被旧 ABI patch。

2. **完成内建异常 zero-cost 纵切**
   - 覆盖 `raise ValueError("message")`、跨函数 catch、`except ValueError as err`、多 except dispatch、catch-all。
   - IR 断言 `try` 内调用使用 `invoke`，landing block 使用 runtime caught-field reader，未匹配路径使用 `resume`。
   - runtime 测试验证 message、type id、payload 能从 caught exception 中读回。

3. **处理 ABI 混用边界**
   - 对 explicit caller 调 zero-cost callee、zero-cost caller 调 explicit callee 建立明确规则。
   - 在迁移期宁可保守回退到 explicit mode，也不能生成会绕过 handler 或崩溃的 IR。
   - 把保守规则写进 `Current Repository State`，后续再逐步解除。

4. **把 Fibonacci 作为性能哨兵**
   - `./cy ir -O3 fibonacci.cy` 中 `fibonacci` 函数签名必须干净。
   - 热递归路径不得出现 `__cy_exc_state`、`call_exc_flag`、`_add_int64_int64`、`_sub_int64_int64`。
   - `tools/compare_fibonacci_perf.py` 记录 Cy/C++ best 和 median，写入 `records.md`。

这个 slice 完成后，不代表异常迁移结束；它只证明目标 ABI、runtime、MIR/codegen 和性能收益能形成稳定闭环。

## File-Level Implementation Order

这一节把上面的设计拆成更具体的修改顺序。后续实现时应尽量按这个顺序推进；如果某一步需要临时绕行，需要在 `records.md` 写清楚原因。

### Step 1: Lock The Old ABI Boundary

先改这些入口，不改变用户可见行为：

- `cyc/mir/exception_abi.py`
  - 把“是否使用显式异常状态 ABI”的判断收敛为唯一来源。
  - 明确区分 `EXPLICIT_STATE`、`ZERO_COST`、迁移期 fallback。
  - 暴露给函数 lowering、method lowering、call lowering 的 helper 必须命名清楚，避免后续代码继续读写裸 bool。
- `cyc/mir/functions.py`
  - 只允许通过 exception mode 决定是否注入 hidden `ExceptionState*`。
  - 函数签名生成处增加负向断言：zero-cost function 不得出现 hidden exception state 参数。
- `cyc/mir/expression_calls.py`
  - 调用点追加 hidden exception state 和调用后 flag check 的逻辑必须集中。
  - 新增调用路径不能绕过统一 helper。

阶段验收：

- 原异常语义测试不回退。
- `rg "__cy_exc_state|call_exc_flag|ExceptionState" cyc` 的结果能解释清楚归属。
- 对一个 zero-cost 样例 dump IR，函数签名和调用点都没有 hidden state。

### Step 2: Introduce The Runtime EH Boundary

这一阶段只建立 runtime 边界和最小可执行闭环，不急着迁移全部语法。

- `cyc/eh_abi.py`
  - 集中定义 personality、throw、rethrow、begin/end catch、caught field reader 的 symbol。
  - 集中定义 exception object layout/type id/typeinfo 命名规则。
- `support/eh.cpp`
  - 用 C++ carrier exception 接入 Itanium-style unwinder。
  - 提供 `cy_throw`、`cy_rethrow`、`cy_begin_catch`、`cy_end_catch`。
  - 提供 uncaught exception 的基础诊断路径。
- `cyc/support.py`
  - 确保 object emission、executable link、CLI run 都链接 EH support。

阶段验收：

- 手工构造的 EH IR 可以链接并运行。
- `cy_throw` 能被 landingpad 捕获。
- caught exception 的 type id/message/payload 能通过 runtime helper 读回。

### Step 3: Make MIR EH First-Class

这一阶段把异常控制流放进 MIR，而不是让 codegen 临时拼。

- `cyc/mir/eh.py`
  - 定义 EH region、catch clause、landing sequence、cleanup landing、catch dispatch。
  - 提供构造 landingpad/catch dispatch 的 helper，避免 `cyc/mir/exceptions.py` 内部拼散乱 block。
- `cyc/mir/ir.py`
  - 增加 `invoke`、`throw`、`resume`、caught field read 等结构。
  - `MirFunction` 记录 personality 和 exception lowering mode。
- `cyc/codegen/eh.py`
  - 统一发射 `invoke`、`landingpad`、`resume`、`cy_throw`、`cy_rethrow`。

阶段验收：

- MIR unit test 能直接检查 EH region/catch dispatch 结构。
- LLVM codegen test 能检查 personality、landingpad、resume。
- 普通无 EH 函数不携带 personality 或 landingpad。

### Step 4: Replace Flag-Based `raise` / `try`

这一阶段开始替换用户语法 lowering。

- `cyc/mir/exceptions.py`
  - `raise BuiltinException(...)` 构造 exception object 后进入 `cy_throw`。
  - `raise UserException` / `raise UserException(...)` 按 payload ownership 构造 heap payload。
  - bare `raise` 和 `raise e` 通过 active catch context 进入 rethrow。
  - `try/except` 建立 EH region，普通调用在 region 内通过 call builder 变成 `invoke`。
- `cyc/mir/expression_calls.py`
  - 所有普通函数、method、vref、callable 调用逐步接入 EH-aware call builder。
- `cyc/mir/cleanup.py`
  - cleanup action 可同时用于 normal exit、return exit 和 unwind exit。

阶段验收：

- `raise ValueError("x")`、跨函数 catch、`except ValueError as err`、bare `raise` 都可运行。
- 用户异常 no-ctor 场景可通过 zero-cost path 抛出并捕获。
- `try` 内可能抛异常的调用使用 `invoke`；`try` 外普通调用保持普通 `call`。

### Step 5: Migrate Hard Edges

最后处理容易遗漏的高级路径：

- constructor / `__init__`
  - 构造函数调用失败时，已初始化字段和临时对象必须 cleanup。
- iterator / sequence protocol
  - `__next__`、`__len__`、`__getitem__`、`__setitem__` 走 EH-aware call builder。
  - `StopIteration` 的特殊语义不能被 runtime carrier exception 破坏。
- vref / virtual dispatch
  - wrapper 与实际 method 之间不能重新引入 hidden `ExceptionState*`。
- `finally`
  - 覆盖 normal、return、break/continue、unwind 四类离开路径。

阶段验收：

- 全部异常集成测试迁移到 zero-cost 机制后仍通过。
- 普通热路径 IR 不再出现旧显式异常状态。
- Fibonacci、小函数递归、try-normal-path benchmark 保留性能收益。

### Tests And Diagnostics

需要新增或改造：

- MIR unit tests：验证 EH region、invoke、landingpad、resume 结构。
- Codegen unit tests：验证 LLVM IR 包含正确 personality 和 EH 指令。
- Runtime integration tests：验证真实 throw/catch/rethrow。
- Existing exception tests：逐步从 explicit flag 断言迁移到 zero-cost EH 断言。
- IR regression tests：普通热路径不得出现 `ExceptionState*`、`__cy_exc_state`、调用后 flag check。
- Perf tests：Fibonacci、小函数递归、try-normal-path。

## Implementation Plan

### Phase 0: Freeze Baseline And Diagnostics

目的：在改 ABI 前固定性能和语义基线。

修改计划：

- 增加或保留独立 benchmark 脚本，例如 `tools/compare_fibonacci_perf.py`。
- benchmark 产物写入临时目录，避免污染 tracked binary。
- 固定至少三组基准：
  - Fibonacci 递归。
  - 小函数密集调用。
  - `try` 存在但异常未发生的正常路径。
- 增加 IR dump / check 工具，能搜索：
  - `__cy_exc_state`
  - `ExceptionState`
  - 调用后 flag check block。

验收：

- 当前显式 ABI 的性能数据可重复记录。
- 临时禁用异常 ABI 的实验数据可作为目标上界参考。
- 后续每个阶段能比较 IR 和运行时间。

### Phase 1: Isolate Current Explicit ABI

目的：迁移前先把旧机制边界收紧，避免旧 ABI 判断散落在多个模块中。

修改计划：

- 在 `cyc/mir/exception_abi.py` 中保留集中入口：
  - `ExceptionLoweringMode`
  - `uses_explicit_exception_state_abi(...)`
  - `function_uses_exception_abi(...)`
  - `method_uses_exception_abi(...)`
- 在 `MirFunction` 上记录 `exception_lowering_mode`。
- 将 hidden `ExceptionState*` 参数注入集中到 `cyc/mir/functions.py`。
- 将调用点追加异常参数、调用后 flag check 集中到 `cyc/mir/expression_calls.py` 的 helper。
- 禁止新增裸字符串式的 `__cy_exc_state` 判断；新增代码必须通过 helper。

验收：

- 现有异常测试全部通过。
- `rg "__cy_exc_state|ExceptionState|call_exc_flag" cyc tests` 的结果集中在旧 ABI 文件和测试中。
- zero-cost mode 的 MIR/function 不会被旧 ABI patch 逻辑误处理。

交付物：

- 一组集中 helper，成为旧 ABI 的唯一入口。
- 一组负向测试，证明 zero-cost function 不会被 hidden state patch。
- 文档说明哪些路径仍然依赖旧 ABI。

### Phase 2: Define Cy Exception Object ABI

目的：在替换 lowering 前，先确定异常对象、类型匹配和 ownership。

建议第一阶段对象模型：

```text
CyExceptionObject
  typeinfo: ptr
  payload: ptr
  message: cy_str_t 或 ptr
```

需要明确：

- 内建异常类型如何导出 typeinfo。
- 用户异常 class 如何生成 typeinfo。
- `except ValueError` 是按 typeinfo identity、type id，还是继承关系匹配。
- `except ValueError as err` 绑定的是异常对象、payload，还是语言层异常实例。
- bare `raise` 如何读取当前 active exception。
- message 和 payload 的内存 ownership。
- uncaught exception 如何打印诊断信息。

修改计划：

- `cyc/eh_abi.py`
  - 集中维护 runtime symbol：
    - `__cy_personality_v0`
    - `cy_throw`
    - `cy_rethrow`
    - `cy_begin_catch`
    - `cy_end_catch`
    - `__cy_typeinfo_<TypeName>`
- `support/eh.cpp`
  - 实现或完善 exception object runtime 边界。
  - 先支持内建异常 typeinfo。
  - 提供 begin/end catch 与 rethrow API。
- codegen
  - 为用户异常类型生成 typeinfo 或注册信息。

验收：

- `raise ValueError("x")` 能构造完整 runtime exception object。
- `except ValueError as err` 能取得可用对象。
- 内建异常、用户异常、继承匹配有测试覆盖。

交付物：

- `cyc/eh_abi.py` 中的 symbol、layout、type id/typeinfo 规则。
- `support/eh.cpp` 中最小可运行 throw/catch runtime。
- 内建异常对象字段读取测试。

### Phase 3: Complete MIR EH Model

目的：让 MIR 显式表达异常控制流，而不是用 flag 模拟。

修改计划：

- `cyc/mir/eh.py`
  - `MirEHRegion`
  - `MirLandingPad`
  - `MirCatchClause`
  - `MirCleanupAction`
  - `MirInvokeTerminator`
  - `MirResumeTerminator`
  - `MirBeginCatchInstr`
  - `MirEndCatchInstr`
- `cyc/mir/ir.py`
  - `MirFunction.personality`
  - `MirFunction.eh_regions`
  - `MirFunction.landing_blocks`
- `cyc/codegen/eh.py`
  - MIR EH 到 LLVM EH 指令的唯一 codegen 入口。

设计要求：

- EH 是控制流结构，应在 MIR 上显式可见。
- 不把 EH 目标塞进普通 `Opcode.CALL` 的临时字段里。
- cleanup action 要能被正常路径、return 路径、异常路径复用。
- 普通无异常函数不应携带 EH 噪音。

验收：

- 手工 EH MIR 能生成合法 LLVM IR。
- LLVM verifier 通过。
- object emission + executable link 路径能验证真实 unwind。
- 普通函数 IR 不出现 personality / landingpad。

交付物：

- MIR EH 数据结构和终结指令。
- codegen EH 单元测试。
- 至少一个手工 MIR EH executable 测试。

### Phase 4: Introduce EH-Aware Call Builder

目的：统一决定一个调用点生成 `call` 还是 `invoke`。

修改入口：

- `cyc/mir/expression_calls.py`
- `cyc/mir/constructors.py`
- `cyc/mir/class_assign.py`
- `cyc/mir/iterator_loops.py`
- `cyc/mir/iterator_exceptions.py`
- `cyc/codegen/calls.py`
- `cyc/codegen/functions.py`

实现计划：

- 在 MIR lowering 层提供 call builder：
  - 不在 EH region 内：生成普通 `CALL`。
  - 在 EH region 内，且 callee 可能抛异常或需要 cleanup：生成 `invoke` terminator。
  - 对 known-nothrow runtime helper 可继续生成普通 `call`。
- 维护当前 active EH region stack。
- 为 normal continuation 和 unwind target 建 block。
- 对返回值、temporary、cleanup scope 做统一处理。

验收：

- `try` body 内调用可能抛异常的函数时生成 `invoke`。
- `try` 外普通调用生成干净 `call`。
- 不需要 handler 的函数签名仍无 hidden exception state。

交付物：

- 一个统一的 call/invoke lowering 入口。
- active EH region stack 的生命周期测试。
- 普通 call 与 EH call 的 IR 对比测试。

### Phase 5: Migrate `raise`

目的：`raise` 不再写 `ExceptionState`，而是构造异常对象并调用 runtime throw。

修改入口：

- `cyc/mir/exceptions.py`
  - `_lower_raise()`
  - `_lower_user_exception_raise()`
  - `_lower_exception_record_raise()`
  - `_lower_bare_raise()`
- `cyc/codegen/eh.py`
- `support/eh.cpp`

实现计划：

- `raise ValueError("x")`
  - 构造 `CyExceptionObject`。
  - 调用 `cy_throw(exception_object)`。
  - 当前 block 结束为 `unreachable`。
- bare `raise`
  - 从当前 catch context 读取 active exception。
  - 调用 `cy_rethrow(...)`。
- 无本地 handler 的函数
  - 不生成 hidden exception param。
  - 由 unwinder 自动传播。

验收：

- 无 `try` 的 `raise` 进入 uncaught exception 路径。
- `raise ValueError("x")` IR 中不出现 `ExceptionState*` 写入。
- `cy_throw` 标记为 `noreturn`。
- bare `raise` 在 catch 内可重新抛出。

交付物：

- 内建异常 direct raise 的 zero-cost lowering。
- 用户异常对象 raise 的 ownership 测试。
- `raise record_value` 与 bare `raise` 的行为测试。

### Phase 6: Migrate `try/except/finally`

目的：用 landing pad、catch dispatch、cleanup 替换旧 flag dispatch。

修改入口：

- `cyc/mir/exceptions.py`
  - `_lower_try()`
  - `_emit_except_dispatch()`
  - `_emit_try_finally_uncaught_propagation()`
  - `_emit_finally_body()`
- `cyc/mir/cleanup.py`
- `cyc/codegen/eh.py`

实现计划：

- 为 `try` 建立 EH region。
- `try` 内可能抛异常的调用生成 `invoke`。
- landing pad 中调用 `cy_begin_catch`。
- 根据 typeinfo 做 `except` dispatch。
- catch block 结束后调用 `cy_end_catch`。
- 未匹配异常使用 `resume` 继续传播。
- `finally` 覆盖：
  - 正常 fallthrough。
  - `return`。
  - `break` / `continue`。
  - 异常传播。

验收：

- 单个 `except`。
- 多个 `except`。
- `except ValueError as err`。
- bare `raise`。
- `try/finally`。
- 嵌套 `try`。
- `return` 与 `finally` 同时存在。
- 异常路径 cleanup 被执行。

交付物：

- `try/except` 的 zero-cost lowering 默认路径。
- `except ... as e` 的绑定规则测试。
- `finally` 在正常、return、break/continue、异常传播四类路径上的测试。

### Phase 7: Migrate Edge Call Paths

目的：清除旧异常 ABI 在高级语言特性中的残留。

修改入口：

- `cyc/mir/iterator_loops.py`
- `cyc/mir/iterator_exceptions.py`
- `cyc/codegen/vref_wrappers.py`
- `cyc/codegen/objects.py`
- `cyc/codegen/container_utils.py`
- callable / closure 相关 lowering。

实现计划：

- iterator next、container access、allocation、constructor、vref method call、callable indirect call 都通过 EH-aware call builder。
- 构造失败时执行已构造对象的 cleanup。
- class value / variant / optional / container 元素析构在异常路径上执行。
- 第一阶段限制析构函数抛异常：
  - 编译期拒绝，或
  - runtime abort，并给出明确诊断。

验收：

- iterator、container、vref、callable 的异常传播测试通过。
- 构造失败不会泄漏已初始化对象。
- 异常路径 cleanup 顺序正确。

交付物：

- iterator/container/vref/callable 的 EH-aware call lowering。
- 构造失败 cleanup 回归测试。
- 析构函数异常策略文档和诊断测试。

### Phase 8: Remove Explicit Exception ABI

目的：新机制稳定后删除旧实现，避免双机制长期并存。

删除或改造：

- hidden `ExceptionState*` 参数。
- `patch_exception_abi_calls()`。
- 调用后 flag check。
- 旧的 `ExceptionState` slot codegen。
- 只服务于旧 ABI 的 MIR meta 字段。

验收：

- 全量测试通过。
- 普通 IR 中不再出现：
  - `__cy_exc_state`
  - `ExceptionState`
  - `call_exc_flag`
- Fibonacci、小函数递归、try-normal-path benchmark 进入性能回归测试。

交付物：

- 删除旧 hidden state patch path。
- 删除旧 exception flag dispatch lowering。
- 更新 `docs/compiler-pipeline.md`、`docs/mir.md`、`docs/grammar.md`。

## Implementation Tracking Checklist

- [ ] 固定 Fibonacci、小函数递归、try-normal-path 的性能和 IR baseline。
- [ ] 旧显式 ABI 入口集中到 `cyc/mir/exception_abi.py` 和少数 call helper。
- [ ] 确定 Cy exception object layout、typeinfo/type id、message/payload ownership。
- [ ] MIR 可表达 `invoke`、landing pad、catch dispatch、cleanup、resume、throw。
- [ ] LLVM codegen 可生成 verifier 通过的 EH IR。
- [ ] `cy_throw`、`cy_rethrow`、`cy_begin_catch`、`cy_end_catch` runtime 可运行。
- [ ] `raise BuiltinException` 和 `raise UserException` 走 zero-cost throw。
- [ ] `try/except` 默认使用 landing pad dispatch。
- [ ] `except ... as e`、bare `raise`、`raise e` 行为与 `docs/grammar.md` 一致。
- [ ] `finally` 覆盖正常路径、return、break/continue、异常传播。
- [ ] iterator/container/vref/callable/constructor 路径接入 EH-aware call builder。
- [ ] 删除旧 `ExceptionState*` 默认 ABI。
- [ ] O1+ IR 回归测试禁止普通热路径出现 `__cy_exc_state`、`ExceptionState`、`call_exc_flag`。
- [ ] 更新相关文档并记录最终 benchmark。

## Testing Plan

单元测试：

- exception object ABI。
- typeinfo matching。
- MIR EH region / invoke / landing pad / resume。
- EH codegen。

集成测试：

- `raise`。
- `try/except`。
- `try/finally`。
- nested try。
- bare `raise`。
- iterator/container/vref/callable 异常传播。
- 构造失败 cleanup。

IR 回归测试：

- 普通函数签名无 hidden exception state。
- 普通 call 后无 flag check。
- EH 函数包含 expected personality。
- handler 函数使用 `invoke` / `landingpad` / `resume`。

性能测试：

- `fibonacci.cy` vs `fibonacci.cpp`。
- 小函数递归。
- 异常未发生的 tight loop。
- 异常实际发生的 cold path。

## Risks

- llvmlite EH API 可能不足，需要局部 LLVM IR 文本或更底层 binding。
- Itanium ABI 与 Windows SEH 差异较大，不能假设一次实现跨平台。
- `finally`、bare `raise`、嵌套异常、cleanup 顺序容易产生边缘 bug。
- JIT 和 object/executable 两条执行路径可能行为不同。
- 异常对象 ownership 若设计不清，会引入泄漏或 double free。
- 临时 fast path 若保留太久，会形成第三套异常机制，必须明确过渡期限。

## Completion Criteria

- 默认 Cy 异常机制切换到 zero-cost ABI。
- 普通热路径不再携带显式异常状态。
- 现有异常语义测试迁移并通过。
- 新增 EH IR 测试和 runtime exception tests。
- Fibonacci 和小函数递归性能稳定保留去除显式 ABI 后的收益。
- `docs/compiler-pipeline.md`、`docs/mir.md`、`docs/grammar.md` 更新为新异常机制说明。
