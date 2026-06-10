# Cy Grounding To Always-Inline Builtins Plan

## Related TODO

对应 `todos.md`：

> 重构 grounding 路径：不要把内建操作直接 ground 到 MIR `Opcode`，而是 ground 到对应的内建 inline 函数，并标记为必须 inline。

本计划描述这个 TODO 的前因后果、目标 lowering 模型、需要修改的模块、阶段性实现顺序和验收方式。

## Executive Summary

这个计划要解决的是 primitive operator 的语义模型和性能模型分裂问题。Cy 需要让 `+`、`-`、`*`、`/`、比较、位运算、转换等 primitive 操作和用户 overload 一样走 grounding / overload resolution；但最终生成机器码时，这些 primitive 操作又必须退化为 LLVM 原生指令，不能留下 `_add_int64_int64`、`_sub_int64_int64` 之类 runtime call。

目标模型是：**语义上是函数，优化后不是调用**。

```text
source operator
-> HIR overload / grounding resolution
-> GroundedFunction(kind=INLINE_PRIMITIVE, inline_policy=ALWAYS)
-> MIR Opcode.CALL
-> LLVM internal alwaysinline builtin
-> O1+ optimizer fully inline
-> final IR contains primitive instruction
```

这不是要删除 MIR numeric opcode。`Opcode.ADD/SUB/...` 仍可服务编译器内部地址、索引、offset 或 legacy helper；但用户可见 primitive operator 的默认入口应是 grounded inline builtin，避免语义特判散落在 HIR/MIR/codegen。

优先级最高的修改顺序是：

1. 在 `GroundedFunction` metadata 中正式区分 runtime support function 与 inline primitive。
2. 让用户 primitive operator 和 conversion 统一通过 grounding 产生 `Opcode.CALL`。
3. 在 `cyc/codegen/inline_builtins.py` 集中生成 internal `alwaysinline` LLVM body。
4. 从 support runtime 中清理 arithmetic helper，避免 runtime 路径和 inline 路径双重维护。
5. 在 O1+ 后扫描 IR，任何 inline primitive call 残留都应失败。
6. 在 `docs/compiler-pipeline.md` / `docs/mir.md` 明确 opcode 与 grounded builtin 的边界。

完成后，新增 primitive operation 的扩展路径应稳定为：修改 generator metadata、补 inline LLVM body、补 IR 测试，而不是到多个 lowering 层写 ad-hoc 特判。

## How To Use This Plan

本文档是 `todos.md` 中 `Grounding / primitive lowering` TODO 的执行计划。后续修改时建议按以下原则推进：

- 所有用户可见 primitive operator 都应先经过语义解析和 grounding，再进入 MIR。
- 新增 primitive operation 时，优先修改 generator 和 registry，不长期手写 patch generated file。
- `Opcode.ADD/SUB/...` 可以保留，但新增用户语义时需要先证明不能用 grounding 表达。
- O1+ 优化后 inline primitive call 残留应视为错误或性能回归，而不是可接受 fallback。
- 每完成一批 primitive，应更新本文档、`docs/compiler-pipeline.md` 和对应 IR 测试。

## References

实施时需要同时参考：

- `todos.md`：待办事项来源。
- `docs/architecture.md`：compiler pipeline、grounding、support/runtime 的整体结构。
- `docs/compiler-pipeline.md`：HIR、MIR、grounding、LLVM codegen 的实际流水线。
- `docs/mir.md`：MIR `Opcode.CALL` 和 primitive opcode 的职责边界。
- `docs/grammar.md`：operator overload、primitive 类型、conversion 的用户语义。
- `generate_basictype_ops.py`：primitive operation metadata 的生成入口。
- `cyc/grounding/grounded.py`：`GroundedFunction` 元数据模型。
- `cyc/grounding/primitive_types.py`：primitive function/method registry。
- `cyc/grounding/grounding_space.py`：grounding 查询入口。
- `cyc/hir/semantic_analysis/operator_calls.py`：operator overload 和 primitive operator 的语义解析。
- `cyc/mir/expressions.py`、`cyc/mir/expr_utils.py`：用户表达式到 MIR 的 lowering。
- `cyc/codegen/inline_builtins.py`：inline primitive LLVM body 的集中生成入口。
- `cyc/codegen/externs.py`、`cyc/codegen/calls.py`、`cyc/codegen/llvm_gen.py`：inline builtin 与 runtime external 的 codegen 分界。
- `cyc/optimization.py`：优化后 inline primitive call 残留检查。

## Current Repository State

截至本文档更新时，仓库已经开始向这个模型迁移：

- `GroundedFunction` 已经具备承载 kind、inline policy、purity 等 metadata 的方向。
- `cyc/codegen/inline_builtins.py` 是 inline primitive LLVM body 的目标集中入口。
- O1+ 后扫描 inline primitive residual call 是必要防线，应继续保留并扩展。
- `support/basic_types_arith.hpp` 不应重新成为 primitive arithmetic 的主要实现位置。
- `Opcode.ADD/SUB/...` 仍存在，但应被视为低级 MIR/codegen 工具，而不是用户 primitive operator 的默认语义入口。

当前最重要的约束是：**不能为了短期性能直接把用户 primitive operator 重新 lower 到 opcode，也不能为了语义统一把 primitive 留成普通 runtime call。**

## Source Of Truth And Document Boundary

本文档是 grounding / inline primitive TODO 的实施 source of truth。相关文档分工如下：

- `todos.md` 只保留待办事项摘要和本文档链接。
- `docs/compiler-runtime-optimization-plan.md` 只保留 compiler/runtime 优化总览和跨 TODO 状态。
- 本文档记录 primitive grounding 的背景、后果、目标 lowering 模型、分阶段修改计划、风险和验收标准。
- `docs/compiler-pipeline.md` 和 `docs/mir.md` 负责记录已经落地后的编译流水线和 MIR 边界，不替代本文档的实施计划。
- 每完成一批 primitive 覆盖，需要同步更新本文档的 `Current Repository State`、`Implementation Tracking Checklist`，并在 `records.md` 记录验证命令和 IR/perf 结果。

不要把新增 primitive 的规则只写进 generated file 或某个 lowering 分支。长期可维护入口应是 generator metadata、grounding registry、inline LLVM body 和 IR 测试四件套。

## Background

Cy 的 primitive operator 曾经在两种实现方向之间摇摆：

- 直接 lower 到 MIR `Opcode.ADD/SUB/MUL/...`。
- 通过 grounding 解析到 `_add_int64_int64`、`_sub_int64_int64` 等函数。

直接 opcode 的优点是性能直接，但问题是它绕开了语义层的 grounding / overload resolution。随着 Cy 支持用户 operator overload、primitive conversion、泛型和更多内建类型，如果 primitive operator 单独走 opcode 特判，语义模型会分裂。

grounded function 的优点是语义统一：primitive operator 和用户 overload 都可以看成函数解析的结果。但如果 `_add_*`、`_sub_*` 这类函数以普通 runtime call 留在 IR 或机器码里，热路径会出现额外调用成本。递归 Fibonacci 中的 `n - 1` 和 `left + right` 会把这种开销放大。

目标模型应当是：

```text
operator syntax
-> overload / grounding resolution
-> grounded inline builtin function
-> MIR CALL
-> LLVM internal alwaysinline function
-> optimizer inline
-> primitive LLVM instruction
```

也就是说，**语义层是函数，机器码层是 primitive instruction**。

## Consequence If Not Fixed

如果 primitive operator 继续混用 opcode 特判和 runtime support call：

- primitive operator 与用户 overload 的语义入口会继续分裂。
- 新增 primitive 类型或 conversion 时容易漏改多个路径。
- runtime arithmetic helper 容易重新进入热路径。
- 测试只能覆盖局部行为，难以保证最终 IR 没有残留 call。
- 后续性能问题会被迫靠 peephole 修补，而不是靠稳定模型解决。

因此，这个 TODO 的核心不是“把某几个 `_add/_sub` inline 掉”，而是建立一个可维护的 primitive builtin lowering 模型。

## Goals

- primitive operator 统一进入 grounding / overload resolution。
- primitive arithmetic、comparison、bitwise、shift、conversion 等由 `GroundedFunction` 表达。
- inline primitive 明确标记为 `INLINE_PRIMITIVE` 和 `ALWAYS` inline。
- LLVM IR 中生成 internal `alwaysinline` builtin body。
- O1+ 优化后不残留 `_add_*`、`_sub_*`、`_div_*` 等 primitive inline call。
- inline 失败应成为编译器错误或性能回归测试失败。
- MIR `Opcode.ADD/SUB/...` 保留给编译器内部 helper，但不作为用户 primitive operator 的主要语义入口。
- 新增 primitive operation 时有清晰扩展步骤：改 metadata generator、补 inline body、补 IR 测试。

## Non-Goals

- 不删除全部 MIR numeric opcode。内部 lowering、地址计算、常量处理、legacy fallback 仍可使用。
- 不把 IO、容器、分配、hash table、字符串复杂处理等 runtime support 改成 inline。
- 不通过后端 peephole 偷偷替换 call。语义入口仍必须是 grounding。
- 不随意使用 `nsw`、`nuw`、`fast-math` 等可能改变语言语义的 LLVM flag。
- 不把所有 builtin 都标记为 `nounwind`；只有语义确定不会抛异常的 primitive inline body 才能使用。

## Cause And Effect Chain

这个 TODO 的直接起因是性能和语义模型之间的矛盾：

- 如果 primitive operator 直接 lower 到 `Opcode.ADD/SUB/MUL/...`，性能很好，但语义上绕过 grounding、overload resolution 和函数调用模型。
- 如果 primitive operator ground 到 `_add_int64_int64` 这类普通 runtime function，语义统一，但热路径可能保留函数调用。
- 如果后续新增用户 operator overload、primitive conversion、泛型实例化和更多内建类型，前两种路径并存会不断扩大维护成本。

当前希望建立的链路是：

```text
Cy source operator / builtin conversion
-> HIR semantic analysis
-> overload resolution / grounding
-> GroundedFunction(kind=INLINE_PRIMITIVE, inline_policy=ALWAYS)
-> MIR Opcode.CALL
-> LLVM internal alwaysinline builtin body
-> O1+ optimizer fully inlines it
-> final IR contains primitive LLVM instruction, not runtime call
```

也就是说：

- 对语义层来说，primitive operator 是普通函数解析结果。
- 对 codegen 来说，primitive operator 是可内联 builtin。
- 对最终机器码来说，primitive operator 应退化为 LLVM 原生指令。

这个模型可以同时避免两个问题：

- 避免把 primitive operator 特判散落到 HIR/MIR/codegen。
- 避免 `_add_*`、`_sub_*`、`_div_*` 等 helper 留在热路径里。

## Implementation Principles

- 用户可见 primitive operator 先走语义层。HIR/type inference/overload resolution 应先决定它对应哪个 `GroundedFunction`。
- 性能不能靠绕过语义层获得。不要为了让 `+` 更快而重新把用户表达式直接 lower 成 `Opcode.ADD`。
- 语义统一不能以 runtime call 为代价。`INLINE_PRIMITIVE + ALWAYS` 的 grounded function 在 O1+ 后必须完全 inline。
- 不允许 silent fallback。如果 inline body 缺失或优化后 call 残留，应报明确错误或让测试失败。
- generated registry 是长期入口。新增 primitive operation 应优先改 `generate_basictype_ops.py`，再生成 `cyc/grounding/primitive_types.py`。
- `Opcode.ADD/SUB/...` 可以保留，但只用于编译器内部 helper、地址/offset/索引等低级构造，不能重新成为用户 primitive operator 的默认语义入口。
- LLVM attribute 必须保守。只有语义确定的 primitive 才能加 `nounwind`、`readnone`、`willreturn`；不要使用可能改变溢出、NaN 或除法语义的 flag。

## Boundary Rules

### Should Be Inline Primitive

适合做 `INLINE_PRIMITIVE + ALWAYS` 的操作：

- 纯 scalar arithmetic：
  - integer `+`、`-`、`*`
  - integer `/`、`//`、`%`，但必须明确除零语义和 signed overflow 语义。
  - float `+`、`-`、`*`、`/`。
- scalar comparison：
  - `==`、`!=`、`<`、`<=`、`>`、`>=`。
- bitwise / shift：
  - `&`、`|`、`^`、`<<`、`>>`。
- scalar conversion：
  - sign/zero extension。
  - truncation。
  - int/float conversion。
  - float widening/narrowing。
- 语义稳定且没有 runtime state 的小型 primitive helper。

### Should Stay Runtime Support

不应进入 inline primitive 的操作：

- `print`、文件、时间、环境、随机数等 IO 或外部状态相关函数。
- 内存分配、容器扩容、hash table 操作。
- 字符串复杂处理、Unicode 处理。
- 需要 runtime ownership、引用计数、析构或异常对象状态的操作。
- 可能依赖平台库或需要复杂错误处理的 helper。

### MIR Opcode Boundary

`Opcode.ADD/SUB/MUL/...` 不应作为用户 primitive operator 的默认语义入口。

允许保留的用途：

- 编译器内部生成的地址、索引、offset 计算。
- lowering 内部临时值处理。
- 已有 legacy fallback，且必须标出后续迁移 TODO。
- codegen 内部构造 inline builtin body 时使用的低级 instruction helper。

新增用户可见 operator 时，默认路径必须是 grounding -> inline builtin。只有明确证明无法通过 grounding 表达时，才允许新增直接 opcode lowering，并在文档和测试中说明原因。

## Target Pipeline

以 `a + b` 为例：

```text
HIR: HirBinOp("+", a, b)
  -> semantic analysis 查询 primitive __add__
  -> GroundingSpace.primitive_method_function(...)
  -> GroundedFunction(
       c_symbol="_add_int64_int64",
       kind=INLINE_PRIMITIVE,
       inline_policy=ALWAYS,
       purity=READNONE,
     )
  -> MIR: Opcode.CALL _add_int64_int64
  -> LLVM: internal alwaysinline define @_add_int64_int64(...)
  -> O1+: call 被完全 inline
  -> final IR / machine code: add instruction
```

这个模型保留函数调用和 overload resolution 的统一语义，同时保证热路径不会退化为 runtime call。

## Detailed Modification Map

### Grounding Layer

需要修改或维护：

- `cyc/grounding/grounded.py`
  - `GroundedFunctionKind`
  - `InlinePolicy`
  - `Purity`
  - `GroundedFunction` 的 metadata 字段。
- `cyc/grounding/grounding_space.py`
  - 保证查询 primitive function 时保留 inline metadata。
  - 提供枚举所有 inline primitive symbol 的入口。
- `generate_basictype_ops.py`
  - 由 generator 生成 primitive operation registry。
  - generator 是新增 primitive operation 的主要入口。
- `cyc/grounding/primitive_types.py`
  - 作为 generated registry，避免长期手写维护。

### HIR Semantic Layer

需要修改或维护：

- `cyc/hir/semantic_analysis/operator_calls.py`
  - primitive operator 和用户 overload 走同一套解析框架。
  - 用户 overload 优先；无用户 overload 时选择 primitive inline builtin。
- `cyc/hir/semantic_analysis/expressions.py`
  - 将表达式类型推导结果绑定到 grounded function。
- `cyc/hir/semantic_analysis/call_resolution.py`
  - 确保 primitive builtin 与普通函数调用解析之间的边界明确。

### MIR Lowering Layer

需要修改或维护：

- `cyc/mir/expressions.py`
  - 用户 primitive operator 生成 `Opcode.CALL` 到 grounded inline builtin。
- `cyc/mir/expr_utils.py`
  - 避免新增用户 operator 直落 numeric opcode。
- `cyc/mir/type_helpers.py`
  - conversion lowering 需要通过 grounded inline builtin 表达。
- `cyc/mir/call_builtins.py`
  - 内建函数、primitive helper、runtime helper 的分界要显式。

### LLVM Codegen Layer

需要修改或维护：

- `cyc/codegen/inline_builtins.py`
  - 所有 inline primitive body 的唯一生成入口。
  - 根据 symbol/type/op metadata 选择 LLVM 指令。
- `cyc/codegen/externs.py`
  - inline primitive 不声明为 external runtime function。
- `cyc/codegen/calls.py`
  - 普通 CALL 到 inline primitive 在 O0 可保留 call，但必须指向 internal alwaysinline body。
- `cyc/codegen/values.py`
  - conversion、scalar value materialization 不绕过 inline builtin 边界。
- `cyc/optimization.py`
  - O1+ 后检查 inline primitive call 残留。

### Runtime Support Layer

需要修改或维护：

- `support/basic_types.cpp`
  - 不再承载 arithmetic runtime helper。
- `support/basic_types.hpp`
  - 只保留 runtime 需要的类型和 helper 声明。
- `support/basic_types_arith.hpp`
  - 迁移完成后删除或保持不存在。
- `support/support.ll`
  - 不应要求 `_add_*`、`_sub_*` 等 arithmetic helper。
- `cyc/support.py`
  - support 链接链路不再依赖 primitive arithmetic C++ body。

## First Implementation Slice

为了让这项重构可控，建议下一轮实施按下面的最小闭环推进：

1. **锁定 metadata 模型**
   - 审计 `GroundedFunction` 是否完整记录 `kind`、`inline_policy`、`purity`、`c_symbol`。
   - 确认 `GroundingSpace` 查询和枚举不会丢失这些 metadata。
   - 给 runtime support function 与 inline primitive 的区分增加单元测试。

2. **覆盖最热 primitive**
   - 优先覆盖 Fibonacci 和常见 tight loop 中的 `+`、`-`、`*`、比较、`//`、`%`。
   - 其次覆盖 bitwise、shift 和 scalar conversion。
   - 每个 symbol 都要有 inline body、O0 IR 形状测试和 O1+ residual call 测试。

3. **清理 runtime arithmetic 双路径**
   - 确认 `support/` 不再提供 arithmetic helper 的主要实现。
   - `externs` 不应把 inline primitive 声明成 external runtime function。
   - support 链接失败不能靠重新加 C++ arithmetic helper 解决；应修 inline body 或 symbol registration。

4. **建立优化后强制检查**
   - 从 grounding registry 收集所有 `INLINE_PRIMITIVE + ALWAYS` symbol。
   - O1/O2/O3 后扫描 IR，若仍有 call 直接失败。
   - 错误信息必须包含 opt level 和残留 symbol，便于定位。

5. **用 Fibonacci 和 IR grep 作为哨兵**
   - `./cy ir -O3 fibonacci.cy` 的热路径不应出现 `_add_int64_int64`、`_sub_int64_int64`、`_mul_*`、`_div_*` 残留 call。
   - 若性能回退，先查是否 residual call 或异常 ABI 又进入热路径。

这个 slice 完成后，新增 primitive 的扩展方式应固定为：更新 generator metadata，补 `inline_builtins.py` body，补 IR 测试，补 residual call 检查。

## File-Level Implementation Order

这一节把 grounding / inline builtin 的修改拆成可执行顺序。核心原则是：先让语义 metadata 稳定，再移动 lowering，最后用 IR 检查锁住优化结果。

### Step 1: Stabilize Grounding Metadata

先让 registry 可以准确表达“这是 runtime support function”还是“这是必须 inline 的 primitive builtin”。

- `cyc/grounding/grounded.py`
  - 固定 `GroundedFunctionKind`、`InlinePolicy`、`Purity`。
  - `GroundedFunction` 必须携带 `kind`、`inline_policy`、`purity`、`c_symbol`。
  - runtime support function 默认不能被误标为 inline primitive。
- `generate_basictype_ops.py`
  - primitive operation 的 inline metadata 从 generator 产生。
  - 新增 primitive 时优先改 generator，而不是长期手写 generated file。
- `cyc/grounding/primitive_types.py`
  - 作为 generated registry 保存 metadata。
  - 如果短期手动补丁不可避免，需要在 `records.md` 标出后续回归 generator 的 TODO。
- `cyc/grounding/grounding_space.py`
  - 查询 primitive function 时保留完整 metadata。
  - 提供枚举所有 `INLINE_PRIMITIVE + ALWAYS` symbol 的入口，供 codegen 和优化检查使用。

阶段验收：

- `print`、分配、字符串复杂 helper、容器 helper 保持 runtime kind。
- `+`、`-`、`*`、比较、位运算、shift、基础 conversion 可被标记为 inline primitive。
- 单元测试能断言 metadata 不丢失。

### Step 2: Keep HIR Semantics Unified

这一阶段处理“语义层为什么是函数”的问题。

- `cyc/hir/semantic_analysis/operator_calls.py`
  - 用户 overload 继续优先。
  - 无用户 overload 时，primitive operator 解析到对应 grounded inline builtin。
  - 不在 HIR 层为 primitive operator 引入新的 opcode 特判。
- `cyc/hir/semantic_analysis/expressions.py`
  - 表达式类型推导使用 grounded function 的 return type。
  - conversion 语义如果需要走 inline builtin，也应在这里保留可追踪 metadata。
- `cyc/hir/semantic_analysis/call_resolution.py`
  - 明确普通函数调用、runtime builtin、inline primitive builtin 的边界。

阶段验收：

- 用户重载 `__add__` 等仍然优先于 primitive fallback。
- primitive fallback 的目标能在 HIR/typed expression 中追踪到 `GroundedFunction`。
- 错误信息仍以用户源码 operator 为中心，而不是泄漏内部 symbol。

### Step 3: Lower User Primitive Operators To MIR Calls

这一阶段处理“不要直接 ground 到 opcode”的要求。

- `cyc/mir/expressions.py`
  - 用户可见 primitive operator lower 为 `Opcode.CALL` 到 grounded inline builtin。
  - 保留 source span / debug 信息，便于后续诊断 residual call。
- `cyc/mir/expr_utils.py`
  - 删除或限制用户 primitive operator 直落 `Opcode.ADD/SUB/...` 的分支。
  - 内部地址、索引、offset 计算仍可使用 numeric opcode，但要和用户表达式路径分开。
- `cyc/mir/type_helpers.py`
  - scalar conversion 尽量通过 inline primitive metadata 表达。
  - 如果某类 conversion 暂不能迁移，需要明确留 TODO 和测试保护。

阶段验收：

- 代表性 arithmetic/comparison/bitwise/shift 表达式在 MIR 中是 grounded call。
- 用户可见 primitive operator 不新增直接 numeric opcode path。
- 内部 helper 仍可生成 numeric opcode，不影响编译器自身构造 IR。

### Step 4: Emit Internal Always-Inline LLVM Bodies

这一阶段处理“语义上是调用，机器码上不是调用”的关键。

- `cyc/codegen/inline_builtins.py`
  - 所有 inline primitive body 的唯一入口。
  - 按 symbol/type/op 生成 internal function definition。
  - 使用保守 LLVM attribute：`alwaysinline`、`readnone`、`willreturn`、必要时 `nounwind`。
- `cyc/codegen/externs.py`
  - inline primitive 不声明成 external runtime function。
  - runtime support function 继续走 external declaration。
- `cyc/codegen/calls.py`
  - MIR `Opcode.CALL` 到 inline primitive 时，目标必须是 internal body。
  - O0 可保留 call 形状，但 call target 必须是 internal alwaysinline definition。
- `cyc/codegen/llvm_gen.py`
  - 编译单元生成前收集所需 inline primitive definitions。
  - 缺失 inline body 时直接报编译错误，不 silent fallback。

阶段验收：

- O0 IR 中能看到 `_add_int64_int64` 等 internal `alwaysinline` body。
- `extern` 声明中不出现这些 inline primitive。
- 缺失 body 的 primitive 会产生明确错误。

### Step 5: Remove Runtime Arithmetic Double Path

这一阶段清理旧实现，避免未来维护两套来源。

- `support/basic_types.cpp`
  - 不再维护 primitive arithmetic 的主要实现。
- `support/basic_types_arith.hpp`
  - 迁移完成后保持删除状态，或只作为历史文件不再被 include。
- `support/support.ll`
  - 不要求链接 `_add_*`、`_sub_*`、`_div_*` 等 arithmetic runtime helper。
- `cyc/support.py`
  - support build/link path 不再依赖 arithmetic helper object。

阶段验收：

- support 重新构建后不需要旧 arithmetic helper。
- 如果移除 inline body，编译失败发生在 inline builtin 检查，而不是链接期找不到 runtime symbol。
- 文档说明 `support/` 只承载真正 runtime state 相关功能。

### Step 6: Enforce Optimized IR Cleanliness

最后用优化后检查防止性能回归。

- `cyc/optimization.py`
  - 从 `GroundingSpace` 或 registry 收集所有 `INLINE_PRIMITIVE + ALWAYS` symbol。
  - O1/O2/O3 后扫描 IR 中是否仍存在对这些 symbol 的 call。
  - 发现残留时抛出明确错误，包含 opt level、symbol、可能的 function name。
- `cyc/compiler.py`
  - 把 residual call 检查接入 CLI 编译路径。
- `tests/integration/test_optimization_cli.py`
  - 增加正向测试：Fibonacci / arithmetic tight loop 不残留 primitive call。
  - 增加负向测试：模拟 inline 失败时能报错。

阶段验收：

- `./cy ir -O3 fibonacci.cy` 中不出现 `_add_int64_int64`、`_sub_int64_int64`、`_mul_*`、`_div_*`、`_mod_*` call。
- O1/O2/O3 都执行 residual call 检查。
- O0 保持可调试，但不作为性能验收目标。

### Step 7: Document The Permanent Extension Path

完成第一批迁移后，文档要让后续新增 primitive 有固定路径。

- 新增 primitive operation 的顺序：
  - 修改 `generate_basictype_ops.py` metadata。
  - 重新生成或同步 `cyc/grounding/primitive_types.py`。
  - 在 `cyc/codegen/inline_builtins.py` 添加 LLVM body。
  - 添加 MIR/IR 测试。
  - 添加 O1+ residual call 检查覆盖。
- 不适合 inline 的 builtin 必须说明原因：
  - 依赖 IO。
  - 依赖 allocator/runtime state。
  - 可能需要复杂异常语义。
  - 语义不稳定。

阶段验收：

- `docs/compiler-pipeline.md` 记录 grounding -> inline builtin -> optimizer 的新流水线。
- `docs/mir.md` 记录 `Opcode.ADD/SUB/...` 的内部用途边界。
- `records.md` 记录最终 Fibonacci IR/perf 验证结果。

## Implementation Plan

### Phase 1: Formalize `GroundedFunction` Metadata

目的：让 grounding 层明确区分 runtime support function、inline primitive、未来 intrinsic。

修改计划：

- `cyc/grounding/grounded.py`
  - 定义或完善：

```python
class GroundedFunctionKind(Enum):
    RUNTIME = "runtime"
    INLINE_PRIMITIVE = "inline_primitive"

class InlinePolicy(Enum):
    DEFAULT = "default"
    ALWAYS = "always"
    NEVER = "never"

class Purity(Enum):
    UNKNOWN = "unknown"
    READNONE = "readnone"
    READONLY = "readonly"
```

- `GroundedFunction` 字段应明确包含：
  - `c_symbol`
  - `kind`
  - `inline_policy`
  - `purity`
  - `support_source` 或等价 runtime 来源信息。
- `cyc/grounding/grounding_space.py`
  - `all_grounded_functions()` 能枚举 inline primitive。
  - 查询结果不丢失 inline metadata。
- `generate_basictype_ops.py`
  - 由 generator 决定哪些 primitive op 是 inline primitive。
  - 禁止手写修改 generated `primitive_types.py` 作为长期方案。

验收：

- inline primitive 和 runtime function 在 registry 中可区分。
- generated file 可重复生成，diff 稳定。
- `print`、容器、字符串复杂 helper、内存分配等 runtime function 不会被误标记。

交付物：

- `GroundedFunctionKind`、`InlinePolicy`、`Purity` 的稳定定义。
- primitive registry 中 runtime function 与 inline primitive 的可测试区分。
- generator 输出稳定性测试或最小 diff 检查。

### Phase 2: Route User Primitive Operators Through Grounding

目的：用户写出的 primitive operator 不再绕过 grounding。

修改入口：

- `cyc/hir/semantic_analysis/operator_calls.py`
- `cyc/hir/semantic_analysis/expressions.py`
- `cyc/mir/expressions.py`
- `cyc/mir/expr_utils.py`

覆盖范围：

- arithmetic：
  - `+`
  - `-`
  - `*`
  - `/`
  - `//`
  - `%`
- comparison：
  - `==`
  - `!=`
  - `<`
  - `<=`
  - `>`
  - `>=`
- bitwise / shift：
  - `&`
  - `|`
  - `^`
  - `<<`
  - `>>`
- conversion：
  - integer widening/narrowing。
  - signed/unsigned conversion。
  - int/float conversion。
  - float widening/narrowing。

实现要求：

- 类型推导阶段使用 `GroundedFunction.return_type`。
- MIR lowering 对用户 primitive operator 生成 `Opcode.CALL` 到 grounded inline builtin。
- 用户 operator overload 继续优先走 overload resolution。
- 只有编译器内部 helper 可在必要时直接使用 numeric opcode。

验收：

- primitive operator 的类型推导和用户 overload 的路径一致。
- 代表表达式在 MIR 中表现为 grounded call。
- 不再新增用户 primitive operator 到 opcode 的直接分支。

交付物：

- arithmetic/comparison/bitwise/shift/conversion 的 grounded call 覆盖。
- 用户 overload 优先级测试。
- MIR 层确认用户 primitive operator 不直接生成 numeric opcode 的回归测试。

### Phase 3: Generate Inline LLVM Builtin Bodies Centrally

目的：所有 inline primitive 的 LLVM body 都由一个模块生成，避免散落实现。

修改入口：

- `cyc/codegen/inline_builtins.py`
- `cyc/codegen/llvm_gen.py`
- `cyc/codegen/externs.py`
- `cyc/codegen/calls.py`
- `cyc/codegen/values.py`

实现计划：

- `inline_builtins.py` 根据 `GroundedFunction` 生成 internal function。
- inline builtin 的 function name 与 grounding `c_symbol` 一一对应。
- function attributes 依据语义添加：
  - `alwaysinline`
  - `readnone` 或等价 attribute。
  - `willreturn`。
  - `nounwind`，仅限确定不会抛异常的 primitive。
- arithmetic lowering：
  - 根据 Cy 类型规则选择 signed/unsigned 指令。
  - `/`、`//`、`%` 区分 float div、signed div、unsigned div。
- comparison lowering：
  - int signedness 决定 `icmp` predicate。
  - float 使用符合 Cy 语义的 `fcmp` predicate。
- conversion lowering：
  - `sext`
  - `zext`
  - `trunc`
  - `sitofp`
  - `uitofp`
  - `fptosi`
  - `fptoui`
  - `fpext`
  - `fptrunc`

错误处理：

- inline primitive 不走 external runtime declaration。
- 如果 inline body 不支持某个 `GroundedFunction`，编译器应明确报错。
- 不允许静默 fallback 到 external call。

验收：

- O0 IR 中可看到 internal `alwaysinline` definition。
- support 链接后不依赖旧 arithmetic C++ support。
- conversion 的 signedness 有 IR 测试覆盖。

交付物：

- `cyc/codegen/inline_builtins.py` 中的集中 body generator。
- 每一类 primitive 的最小 IR 测试。
- 不支持 inline body 时的明确编译错误。

### Phase 4: Split Runtime Support From Inline Primitive Support

目的：清理旧 runtime arithmetic support，减少双路径维护成本。

修改入口：

- `support/basic_types.cpp`
- `support/basic_types.hpp`
- `support/basic_types_arith.hpp`
- `support/support.ll`
- `cyc/support.py`
- `cyc/codegen/externs.py`

实现计划：

- 移除 arithmetic runtime helper 的 C++ 实现和 include。
- runtime support 只保留无法 inline 或不应 inline 的功能：
  - `print`
  - 内存分配。
  - 容器。
  - 字符串复杂处理。
  - 文件、时间、环境相关函数。
- inline primitive body 只由 Python/LLVM codegen 生成。
- 文档明确 `support/` 是 runtime support，不再承担 primitive arithmetic body。

验收：

- support rebuild 后无旧 arithmetic helper。
- 旧 `_add_int64_int64` 不再作为 external runtime function 声明。
- 全量测试通过。

交付物：

- support runtime 中只保留真正需要 runtime state 的 helper。
- arithmetic helper 不再由 C++ header/body 提供。
- `cyc/support.py` 和 support link path 不依赖旧 arithmetic object。

### Phase 5: Enforce Inline Result After Optimization

目的：inline primitive 一旦残留为 call，要被立即发现。

修改入口：

- `cyc/optimization.py`
- `cyc/compiler.py`
- `tests/integration/test_optimization_cli.py`

实现计划：

- 从 grounding registry 收集所有 `INLINE_PRIMITIVE + ALWAYS` 的 symbol。
- O1/O2/O3 优化后扫描 LLVM IR。
- 如果仍存在对这些 symbol 的普通 call，抛出编译器错误或测试失败。
- O0 允许残留 call，便于 debug；但文档中明确 O0 不作为性能验收目标。
- error message 输出残留 symbol 和 opt level。

验收：

- O1+ 编译代表程序不残留 inline primitive call。
- 故意移除 `alwaysinline` 或跳过优化时测试能失败。
- 失败信息可定位到具体 symbol。

交付物：

- 从 grounding registry 收集 inline primitive symbol 的扫描逻辑。
- O1/O2/O3 的 residual call 测试。
- 面向用户或开发者的清晰错误信息。

### Phase 6: Keep Opcode Boundary Explicit

目的：保留 MIR numeric opcode 的内部用途，但防止它再次成为用户 primitive operator 的默认路径。

修改入口：

- `cyc/mir/expressions.py`
- `cyc/mir/expr_utils.py`
- `cyc/codegen/numeric.py`
- `docs/compiler-pipeline.md`
- `docs/mir.md`

实现计划：

- 文档列出 `Opcode.ADD/SUB/...` 的允许用途：
  - 编译器内部地址/索引计算。
  - lowering 生成的临时 arithmetic。
  - 尚未迁移的 legacy fallback，需标 TODO。
- 用户可见 primitive operator 必须优先走 grounded inline builtin。
- 新增直接 opcode lowering 时需要说明为什么不能走 grounding。

验收：

- 搜索用户表达式 lowering 路径，不存在新的 primitive operator opcode 特判。
- 文档说明清楚 opcode 与 grounded builtin 的边界。

交付物：

- `docs/compiler-pipeline.md` 和 `docs/mir.md` 中的边界说明。
- 新增 opcode 使用点必须能在注释或测试中说明用途。
- 对用户 primitive operator lowering 的结构性测试。

### Phase 7: Expand Coverage Conservatively

目的：第一批 arithmetic/comparison 稳定后，再纳入更多可内联 builtin。

候选：

- bool operator。
- 部分 pointer/ref 辅助操作。
- 小型 primitive helper。
- 语义稳定后的部分 intrinsic。

不建议纳入：

- `print`。
- 文件、时间、随机数等 IO 或环境相关函数。
- 容器分配、hash table 操作、字符串复杂处理。
- 可能抛异常且需要 runtime 状态的复杂 helper。

每新增一类 inline primitive，都必须同时添加：

- grounding metadata。
- inline LLVM body。
- IR 级测试。
- O1+ 后无残留 call 检查。
- 文档说明。

交付物：

- 新增 primitive 的 metadata、body、IR test 三件套。
- 对不适合 inline 的 builtin 保留 runtime support 的理由说明。
- 维护一个已覆盖/未覆盖 primitive operation 列表。

## Implementation Tracking Checklist

- [ ] `GroundedFunction` metadata 能区分 runtime support、inline primitive 和未来 intrinsic。
- [ ] generator 能稳定产出 primitive inline metadata。
- [ ] arithmetic operator 通过 grounding 进入 MIR call。
- [ ] comparison operator 通过 grounding 进入 MIR call。
- [ ] bitwise / shift operator 通过 grounding 进入 MIR call。
- [ ] scalar conversion 通过 grounding 或等价 inline primitive metadata 表达。
- [ ] 用户 overload 优先级不被 primitive inline builtin 破坏。
- [ ] `cyc/codegen/inline_builtins.py` 覆盖所有已登记 inline primitive。
- [ ] inline primitive 不被声明为 external runtime function。
- [ ] `support/` 中不再维护 primitive arithmetic runtime body。
- [ ] O1/O2/O3 后扫描残留 inline primitive call。
- [ ] IR 测试覆盖 signed/unsigned integer、float、conversion、comparison。
- [ ] MIR opcode 边界写入 `docs/compiler-pipeline.md` 和 `docs/mir.md`。
- [ ] Fibonacci 和 arithmetic tight loop 无 `_add_*`、`_sub_*`、`_div_*` 残留 call。

## Testing Plan

单元测试：

- `GroundedFunction` metadata。
- inline primitive symbol 枚举。
- inline builtin LLVM body 生成。
- conversion signedness。

集成测试：

- arithmetic。
- comparison。
- bitwise / shift。
- integer conversion。
- float conversion。
- operator overload 与 primitive operator 共存。

IR 回归测试：

- O0 中可见 internal `alwaysinline` definition。
- O1+ 后不残留：
  - `_add_*`
  - `_sub_*`
  - `_mul_*`
  - `_div_*`
  - `_truncdiv_*`
  - `_mod_*`
- final IR 中出现预期 primitive LLVM instruction。
- support IR 中不再要求 arithmetic runtime helper。

性能测试：

- Fibonacci。
- arithmetic tight loop。
- conversion-heavy loop。
- 小函数递归。

## Risks

- signed/unsigned 规则如果分散定义，comparison 和 conversion 容易出错。
- LLVM attributes 使用过强可能改变语言语义。
- O0 与 O1+ 行为不同，需要文档明确，避免误判。
- inline body 和 grounding metadata 如果分散维护，后续新增 primitive 时容易漏测试。
- 如果允许 silent fallback 到 external runtime call，性能回归会很难发现。

## Completion Criteria

- 用户 primitive operator 默认走 grounded inline builtin。
- O1+ 优化后不残留 primitive inline call。
- 旧 arithmetic runtime support 从 support 链路清理。
- IR 测试覆盖 arithmetic、comparison、conversion、bitwise、shift。
- `docs/compiler-pipeline.md` 和 `docs/mir.md` 明确记录新流水线。
- 后续新增 primitive operation 有清晰扩展入口：
  - 修改 generator。
  - 添加 inline body。
  - 添加 IR 测试。
