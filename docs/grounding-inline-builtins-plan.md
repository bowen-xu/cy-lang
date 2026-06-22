# Cy Grounding To Always-Inline Builtins Plan

## 对应 TODO

`todos.md` 中的待办：

> 重构 grounding 路径：不要把内建操作直接 ground 到 MIR `Opcode`，而是 ground 到对应的内建 inline 函数，并标记为必须 inline。

本文档记录这个 TODO 的前因后果、目标 lowering 模型、需要修改的模块、分阶段实施计划和验收标准。

## 执行摘要

这个计划要解决的是 primitive operator 的语义和性能分裂问题。直接把 `+`、`-`、`*`、`/` 等操作 lower 到 MIR numeric opcode 可以得到好机器码，但会绕开 overload resolution / grounding；把它们当普通 runtime function 又能统一语义，却容易在热路径留下 `_add_int64_int64`、`_sub_int64_int64` 等调用。

目标模型是“语义上是函数，优化后不是调用”：用户表面的 primitive operator 先经过 HIR overload resolution；没有用户 overload 时解析到 `GroundedFunction(kind=INLINE_PRIMITIVE, inline_policy=ALWAYS)`；MIR 仍以 `Opcode.CALL` 表达这个 grounded builtin；LLVM codegen 为它生成 internal `alwaysinline` body；O1/O2/O3 后 residual call 必须完全消失。

实现上应先建立 inline primitive 覆盖矩阵，稳定 `GroundedFunction` metadata，然后让用户 operator 统一走 grounding。LLVM body 必须集中在 `cyc/codegen/inline_builtins.py`，runtime support 不能作为 arithmetic fallback 掩盖 body 缺失；优化后 residual call checker 应从 registry 枚举所有 always-inline symbol，而不是手写少数函数名。

当前补充：primitive registry 已经增长到千级 symbol，grounding 查询本身也必须保持可维护。`cyc/grounding/grounding_space.py` 现在缓存 `_PRIMITIVE_FUNCTIONS`、`_PRIMITIVE_FUNCTION_BY_NAME`、`_PRIMITIVE_METHOD_BY_SIGNATURE` 和 `_PRIMITIVE_SINGLE_METHOD`。`GroundingSpace.function()` 通过 symbol/name 索引查找 primitive；`GroundingSpace.primitive_method_function()` 通过 exact signature 索引查找 operator / method overload，并用 single-method 索引保留旧的 no-arg fallback。枚举入口也缓存为 `_ALL_GROUNDED_FUNCTIONS`、`_SUPPORT_SOURCES` 和 `_PRIMITIVE_METHODS`，避免 optimized residual checker、support linking 和 MIR compatibility export 反复重建同一 registry 视图；其中 `_PRIMITIVE_METHODS` 外层和内层都以只读 mapping 暴露，防止兼容导出调用方误改全局 registry snapshot。compiler/runtime 总门禁的 `primitive_grounding_lookup_index` 会锁住这条基础设施，避免后续新增 primitive 时把编译期查找退回线性扫描或暴露可变缓存。

验收重点是同时守住两条边界：新增 primitive 的语义入口可维护，热路径 IR 不退化。用户 overload 优先级不能变；`Opcode.ADD/SUB/...` 只保留给 compiler-internal 低级构造或明确 legacy fallback；`fibonacci` 和代表性 arithmetic/comparison/conversion 样例在优化后不能残留 inline primitive call 或 invoke。

## 计划产物

这个 TODO 的计划产物分为六类，后续实现时应按这些产物拆分提交或阶段性验收：

1. **inline primitive 覆盖矩阵**：能从 registry 枚举所有 `INLINE_PRIMITIVE + ALWAYS` symbol，并确认每个 symbol 都有 metadata、MIR 表达、LLVM body、O1+ residual-call 检查。
2. **grounding metadata 模型**：`GroundedFunction` 稳定表达 kind、inline policy、purity / side effect 等信息，generator、registry、HIR resolution、MIR lowering、codegen 全链路不丢 metadata。
3. **operator resolution 主路径**：用户 overload 优先；无用户 overload 时，primitive fallback 解析到 grounded inline builtin，而不是表达式 lowering 直接生成 numeric opcode。
4. **LLVM inline body 集中入口**：`cyc/codegen/inline_builtins.py` 是 inline primitive body 的唯一实现位置；inline primitive 生成 internal `alwaysinline` definition，不声明为 external runtime symbol。
5. **runtime arithmetic 双路径清理**：support runtime 不再提供 primitive arithmetic 的主要 fallback，缺 inline body 应编译失败，而不是被链接期 support symbol 掩盖。
6. **优化后残留检查与文档固化**：O1/O2/O3 后扫描所有 always-inline primitive symbol；新增 primitive 的流程写入流水线 / MIR 文档，防止未来重新走 ad-hoc opcode 或 runtime call。

最终交付不是“把几个 `_add/_sub` inline 掉”，而是一套稳定扩展路径：新增 primitive 先进入 metadata 和 grounding，再由统一 inline body 退化为 LLVM 原生指令，并由 residual checker 守住性能边界。

## 快速实施索引

这项工作应按“先固定 metadata 和覆盖矩阵，再统一语义入口，最后强制机器码结果”的顺序推进。下面的表用于真正修改代码时快速定位模块和退出条件。

| 阶段 | 核心问题 | 主要修改位置 | 阶段退出条件 |
| --- | --- | --- | --- |
| B0 覆盖矩阵 | 不知道哪些 primitive 必须 inline，就无法系统防止 runtime call 回归 | `cyc/grounding/primitive_types.py`、`cyc/grounding/grounding_space.py`、`cyc/codegen/inline_builtins.py`、`cyc/optimization.py` | 所有 `INLINE_PRIMITIVE + ALWAYS` symbol 可枚举；每个 symbol 都有 metadata、可按需生成的 body、O0 used-body 断言和 O1+ residual check |
| B1 Metadata 稳定 | 后端不能靠 symbol 名称猜这是 runtime helper 还是 inline primitive | `generate_basictype_ops.py`、`cyc/grounding/grounded.py`、`cyc/grounding/primitive_types.py` | `GroundedFunctionKind`、`InlinePolicy`、purity/side-effect metadata 从 generator 到 codegen 不丢失 |
| B2 Operator 主路径 | 直接 lower 到 `Opcode.ADD/SUB/...` 会绕过 overload / grounding | `cyc/hir/semantic_analysis/operator_calls.py`、`cyc/hir/semantic_analysis/call_resolution.py`、`cyc/mir/expressions.py` | 用户 overload 优先；无 overload 时 primitive fallback 解析为 grounded inline builtin；用户可见 operator 不新增直落 numeric opcode 分支 |
| B3 Conversion 收口 | conversion 最容易散落成 ad-hoc lowering，并引入 signedness/UB 问题 | `cyc/mir/type_helpers.py`、HIR conversion 模块、`cyc/codegen/inline_builtins.py` | integer/float/sign/width conversion 的语义和 LLVM instruction 对应关系有测试；未稳定语义保守回退 |
| B4 Inline body 集中 | inline primitive 不能同时有 codegen body 和 runtime fallback 两套实现 | `cyc/codegen/inline_builtins.py`、`cyc/codegen/externs.py`、`cyc/codegen/calls.py`、`cyc/codegen/llvm_gen.py` | O0 IR 对实际用到的 primitive 可见 internal `alwaysinline` definition；inline primitive 不声明为 external runtime symbol，也不在空模块中 eager emit 全集 body |
| B5 Runtime 双路径清理 | support symbol 不能掩盖缺失的 inline body | `support/basic_types.*`、`support/support.ll`、`cyc/support.py`、`cyc/codegen/externs.py` | 删除或遗漏 inline body 会失败；`_add_*` / `_sub_*` / `_mul_*` 等不作为 runtime arithmetic fallback |
| B6 Residual checker | 只靠人工 grep 会漏掉未来新增 primitive | `cyc/optimization.py`、`tests/integration/test_optimization_cli.py` | O1/O2/O3 后扫描 registry 中所有 always-inline symbol；残留 `call` / `invoke` 直接失败并报告 symbol 和 opt level |
| B7 文档固化 | 后续新增 primitive 不能重新走 ad-hoc 分支 | `docs/compiler-pipeline.md`、`docs/mir.md`、`docs/architecture.md`、`records.md` | 新增 primitive 的流程固定为 generator metadata -> registry -> MIR grounded call -> inline body -> residual test |

优先级上，B0-B2 是语义和元数据主线，B3-B5 是 LLVM/codegen 主线，B6-B7 是回归防线。任何阶段都必须同时满足两点：用户可见 primitive operator 仍走 overload / grounding，优化后热路径不残留 runtime call。

## 文档边界与使用方式

本文档是 grounding 到 always-inline builtin 的专题计划。`todos.md` 只保留待办摘要和本文链接；`docs/compiler-runtime-optimization-plan.md` 只保留 compiler/runtime 性能优化总览；本文件负责记录 primitive lowering 的技术原因、目标流水线、修改路径、风险和验收标准。

后续实施时按以下规则维护：

- 新增或修改 primitive operation 时，优先修改 generator metadata、grounding registry、inline body 和 IR 测试这条主路径。
- 若某个用户可见 primitive operator 暂时不能走 grounding -> inline builtin，必须在本文档或相关代码注释中说明原因和迁移目标。
- 每次扩大 inline primitive 覆盖面，需要同步更新本文档的当前状态、`records.md` 的验证记录，以及必要时更新 `docs/compiler-runtime-optimization-plan.md` 的总览。
- O1/O2/O3 优化后 residual inline primitive call 应作为失败信号处理，不作为可接受 fallback。

## 参考文档与代码入口

- `todos.md`：待办事项来源。
- `docs/grammar.md`：operator overload、primitive type、conversion 的用户语义。
- `docs/compiler-pipeline.md`：HIR、MIR、grounding、LLVM codegen 流水线。
- `docs/mir.md`：`Opcode.CALL` 与 numeric opcode 的职责边界。
- `docs/architecture.md`：grounding、support/runtime、codegen 的整体结构。
- `docs/compiler-runtime-optimization-plan.md`：两个性能 TODO 的总览。
- `generate_basictype_ops.py`：primitive operation metadata 的生成入口。
- `cyc/grounding/grounded.py`：`GroundedFunction` 元数据模型。
- `cyc/grounding/primitive_types.py`：primitive function/method registry。
- `cyc/grounding/grounding_space.py`：grounding 查询和枚举入口。
- `cyc/hir/semantic_analysis/operator_calls.py`：operator overload 和 primitive fallback 的语义解析。
- `cyc/mir/expressions.py`、`cyc/mir/expr_utils.py`、`cyc/mir/type_helpers.py`：表达式与 conversion 的 MIR lowering。
- `cyc/codegen/inline_builtins.py`：inline primitive LLVM body 的集中生成入口。
- `cyc/codegen/externs.py`、`cyc/codegen/calls.py`、`cyc/codegen/llvm_gen.py`：inline builtin 与 runtime external 的 codegen 分界。
- `cyc/optimization.py`：优化后 inline primitive residual call 检查。
- `tests/integration/test_optimization_cli.py`：IR 优化和 residual call 回归测试。

## 前因

Cy primitive operator 需要同时满足两个要求：

- **语义统一**：`+`、`-`、`*`、`/`、比较、位运算、转换等 primitive 操作应和用户 overload 一样经过 overload resolution / grounding。
- **机器码干净**：这些操作最终必须退化为 LLVM 原生指令，不能在热路径留下 `_add_int64_int64`、`_sub_int64_int64`、`_truncdiv_*` 之类 runtime call。

如果用户 primitive operator 直接 lower 到 MIR `Opcode.ADD/SUB/...`，性能容易保证，但语义层会绕开 grounding 和 overload resolution。后续泛型、用户重载、conversion、错误诊断都会有分裂。

如果 primitive operator ground 到普通 runtime function，语义统一，但热路径会被 call overhead 拖住。Fibonacci 这类递归样例会放大 `n - 1`、`left + right` 的调用成本。

正确方向是：

```text
语义上是函数，优化后不是调用
```

也就是：

```text
source operator
-> HIR overload / grounding resolution
-> GroundedFunction(kind=INLINE_PRIMITIVE, inline_policy=ALWAYS)
-> MIR Opcode.CALL
-> LLVM internal alwaysinline builtin
-> O1+ optimizer fully inline
-> final IR contains primitive instruction
```

## 后果

如果不建立统一模型：

- primitive operator 与用户 overload 会继续走两套语义入口。
- 新增 primitive 类型、conversion 或泛型实例时需要修改多个 ad-hoc 分支。
- runtime arithmetic helper 可能重新进入热路径。
- support runtime 和 inline codegen 会维护两套算术实现。
- 性能回归只能靠人工 grep 发现，无法系统锁住。
- `Opcode.ADD/SUB/...` 的职责会越来越模糊。

这个 TODO 的目标不是“把某几个 `_add/_sub` inline 掉”，而是建立一个长期可维护的 primitive builtin lowering 模型。

## 目标

- 用户可见 primitive operator 默认经过 HIR overload / grounding resolution。
- grounding 结果指向 `INLINE_PRIMITIVE + ALWAYS` 的 `GroundedFunction`。
- MIR 层以 `Opcode.CALL` 表达 grounded inline builtin，而不是用户表达式直接落到 numeric opcode。
- LLVM codegen 为该 symbol 生成 internal `alwaysinline` function body。
- O1/O2/O3 优化后，inline primitive call 必须完全消失。
- 如果 inline body 缺失或优化后仍有残留 call，应报错或测试失败。
- `Opcode.ADD/SUB/...` 保留给编译器内部地址、索引、offset、inline body 构造或迁移期 legacy helper。
- 新增 primitive operation 的扩展路径固定为：generator metadata、grounding registry、inline LLVM body、IR 测试、residual call 检查。

## 非目标

- 不删除所有 MIR numeric opcode。
- 不把 IO、分配、容器、hash table、字符串复杂处理、Unicode 处理等 runtime helper 改成 inline primitive。
- 不通过后端 peephole 偷偷替换普通 call；语义入口仍必须是 grounding。
- 不把 runtime support function 误标为 inline primitive。
- 不随意使用 `nsw`、`nuw`、`fast-math` 等可能改变语言语义的 LLVM flag。
- 不把所有 builtin 都标记为 `nounwind`；只有语义确定不会抛异常的 inline primitive 才能加。

## 当前状态

仓库已经有部分基础：

- `GroundedFunction` 已能承载 kind、inline policy、purity 等 metadata。
- `cyc/codegen/inline_builtins.py` 是 inline primitive body 的集中入口。
- primitive arithmetic、unary positive/negative/invert、comparison、bitwise、shift 已有 MIR grounded-call、O0 internal body / call 与 O1+ residual checker 回归；MIR 入口矩阵覆盖 int、float、bool 和 mixed primitive 的代表 operator，确保用户可见 primitive operator 表达为 grounded inline call 而不是 numeric opcode；comparison gate 已明确覆盖 int64 / float64 / bool 的 `==`、`!=`、`<`、`<=`、`>`、`>=` 六类 symbol；bitwise / shift 已明确覆盖 `and` / `or` / `xor` / `shl` / signed `ashr` / unsigned `lshr`。
- scalar conversion 已有集中 codegen 和源级 IR 回归；当前覆盖 integer widen/narrow、integer-to-float、显式目标类型场景中的 float-to-int/uint（变量标注初始化、返回注解、runtime callable 参数、普通 function / method / constructor 参数）、float widen/narrow，并锁住 `sext` / `zext` / `trunc` / `sitofp` / `uitofp` / saturating `llvm.fptosi.sat` / `llvm.fptoui.sat` / `fpext` / `fptrunc` 的 signedness 选择。compiler/runtime 总门禁现在也会编译代表性 conversion 源码，在 O0 IR 中检查这些 LLVM conversion op，并在 O3 后继续运行 registry-derived inline primitive residual checker。分支合并和非数值 conversion 仍是编译期错误；`float -> int/uint` 语义已定义为 `NaN -> 0`，越界 clamp 到目标整数边界。
- 旧 C++ arithmetic support header 已不应重新成为 primitive arithmetic 的主要实现；support IR 已有回归确认不会引用任何 registry-derived inline primitive fallback symbol（包括 call / invoke / declaration / definition / global reference），`INLINE_PRIMITIVE + ALWAYS` 的 registry 条目也不再携带 C++ `support_source`，`support_sources()` 对误标的 inline primitive 也会显式过滤。
- `generate_basictype_ops.py` 已生成 `GroundedFunctionKind.INLINE_PRIMITIVE`、`InlinePolicy.ALWAYS` 和 `Purity.READNONE` metadata；测试会在临时目录重新运行 generator，并和 checked-in `cyc/grounding/primitive_types.py` 做全文比较，避免 generator / registry 漂移。
- `cyc/optimization.py` 已从 grounding registry 派生 inline primitive residual symbol 集合；测试会断言 residual checker 的 symbol 集等于所有 `is_supported_inline_primitive(...)` symbol，避免未来新增 inline primitive 时漏扫。
- compiler/runtime 总门禁现在会读取 Fibonacci summary 中的 `guards.ir.checks.inline_primitive_module`、`guards.ir_extra[*].checks.inline_primitive_module` 和 `inline_primitive_symbol_count`。这把 registry-derived inline primitive residual checker 是否实际运行变成机器可读验收条件：`-O1`、`-O2`、`-O3` 都必须实际运行并通过，extra guard 的优化级集合必须精确覆盖默认 `-O1` / `-O2` 且不能重复或额外报告其它优化级，symbol count 也必须为正，不能只靠性能 ratio 或热函数局部 grep 证明 primitive lowering 干净。
- 同一总门禁还会读取 `guards.ir_o0`。`compare_fibonacci_perf.py` 会扫描 `fibonacci.cy` 的 O0 IR 中实际调用的 inline primitive symbol，要求它们都有 `internal alwaysinline` definition 且没有 external declaration。这直接锁住“语义上是 grounded call，O0 目标是 internal inline body”的 lowering 形态，而不只是在优化后观察 residual 是否消失。
- `primitive_support` 总门禁也会对代表性 primitive operator 源码运行 MIR 和 O0 IR 双层检查：MIR 层要求 arithmetic、division/modulo、unary positive/negative/invert、bitwise、shift、comparison、float 和 mixed primitive 都 lowering 为 `_add_*` / `_neg_*` / `_invert_*` / `_div_*` / `_eq_*` / `_ge_*` 等 inline primitive `CALL`，且用户函数体不残留 numeric opcode；O0 IR 层要求这组代表性 symbol 都实际出现为 used inline primitive，并拥有 internal `alwaysinline` body、没有 external declaration 或 `invoke`。这补上 Fibonacci 只覆盖热路径少数 symbol 的盲区。
- 同一 `primitive_support` 总门禁还会对 scalar conversion 运行独立 IR 形态检查，覆盖 signed/unsigned integer widen、integer narrow、signed/unsigned integer-to-float、float-to-signed/unsigned saturating conversion、float widen 和 float narrow。这样 conversion 不再只依赖 integration test，而是成为 compiler/runtime release gate 的一部分。
- O0 summary 中会同时记录 registry-derived inline primitive symbol 总数和 Fibonacci O0 IR 中实际使用的 symbol 集合。used symbol 列表必须和 used symbol count 一致，并且按字典序去重排序；used count 也不能超过 registry count。这样新增或删除 Fibonacci 热路径中的 primitive 使用时，门禁 artifact 能直接显示具体 symbol 集合和 registry 总量，而不是只给出不可审计的数量。
- `is_supported_inline_primitive(...)` / `inline_primitive_opcode(...)` 的支持性判定已经进入 `cyc/grounding/grounded.py`，规则是 grounded magic function 名称和参数 arity，例如 `__add__` / 二元、`__neg__` / 一元，而不是 C symbol 前缀。`c_symbol` 只决定 LLVM 输出名字，不再决定某个 builtin 是否拥有 inline body；generator、codegen、extern declaration 和 optimization residual checker 复用同一 grounded metadata helper。测试覆盖自定义输出 symbol 仍可 inline、前缀碰撞的 unsupported builtin 不会被误放行。
- `cyc/codegen/inline_builtins.py` 的 body 生成已经改为按需触发：`_declare_externs()` 会跳过 inline primitive，实际 `_emit_grounded_call()` 遇到 supported inline primitive 时才生成对应 internal `alwaysinline` definition。空模块不再携带 1798 个未使用 builtin body；全集 body 可生成性仍由测试显式遍历 registry 验证，residual checker 也继续扫描全集 symbol。
- opcode 边界已同步到 `docs/compiler-pipeline.md`、`docs/mir.md` 和 `docs/architecture.md`：用户可见 primitive operator 的默认路径是 overload / grounding -> MIR `CALL` -> internal always-inline body；`Opcode.ADD/SUB/...` 只保留给 compiler-internal 低级构造、inline body 内部或明确 legacy fallback。
- direct numeric opcode fallback 已改为 fail-fast：`_map_binop()` 不再把未知 operator 静默映射为 `Opcode.ADD`，`cyc/mir/expressions.py` 也会在用户可见数值 / bool primitive 的 arithmetic、division/modulo、bitwise、shift、comparison 和 unary `+` / `-` / `~` operator 没有解析到 overload 或 inline primitive builtin 时直接报错。comparison guard 只检查左右操作数类型，不用 `bool` 结果类型触发 fail-fast，避免把 list/class 等非 primitive 比较误归入 inline primitive 边界；unary guard 不覆盖 logical `not`，后者仍按布尔逻辑 lowering。这样未来新增数值 primitive operator 时，如果没有经过 overload / grounding 解析到 inline builtin 或明确内部 fallback，会在 MIR lowering 阶段暴露错误，而不是生成错误的 numeric opcode。
- 该 fail-fast guard 只覆盖数值 / bool primitive operator 主线；字符串拼接、容器拼接、引用地址算术和编译器内部 index/offset 构造不被这条 guard 扩大处理。字符串、容器、Unicode 或分配相关操作仍按各自 runtime / container lowering 边界推进，不作为 Plan B 的 numeric opcode fallback 验收项。
- compiler/runtime 总门禁的 `primitive_support` summary 已新增 `primitive_numeric_opcode_fallback_guard` source audit，锁住 `_requires_inline_primitive_binop()` / `_requires_inline_primitive_unary()` 的存在、调用位置、错误诊断、数值 / bitwise / shift / comparison / unary 覆盖、comparison 仅用 operand type 判定、unary 不覆盖 logical `not`，以及 `_map_binop()` 对 unknown operator 的 fail-fast 行为。primitive type 候选集合已集中到模块级 `INLINE_PRIMITIVE_OPERATOR_KINDS` 和 `_type_requires_inline_primitive_operator()`；总门禁要求 binop / unary 都复用该 helper，且不各自维护 `PrimitiveKind` 集合，避免新增 primitive 时两处漏改、每次调用重复构造集合，或把 `str` 纳入 numeric fallback guard。这样 direct numeric opcode fallback 的边界不只依赖局部单测。
- compiler/runtime 总门禁的 primitive support guard 已新增代表性 user primitive operator 的优化后 residual 检查。它复用 arithmetic / comparison / bitwise / shift / mixed int-float gate source，在 `-O1`、`-O2` 和 `-O3` 下编译 IR，并用 registry-derived `assert_no_inline_primitive_calls()` 扫描全部 inline primitive symbol；schema 强制 summary 必须完整报告这三个优化级，缺少任一级或报告额外优化级都会失败。因此 `_add/_sub/...` 这类 always-inline body 若在优化后仍以 call / invoke / declaration / non-internal definition / symbol reference 形式残留，会让总门禁失败，而不是只依赖 Fibonacci 热路径覆盖到的少数符号。
- primitive support summary 的 registry count 也已收口：顶层 `inline_primitive_symbol_count`、代表性 operator O0 inline body summary 中的 registry count，以及 O1/O2/O3 optimized residual summary 中的 registry count 必须一致。这样 gate artifact 不能一边报告完整 registry，一边让 O0 body 或 optimized residual checker 实际只覆盖另一份 symbol 集合。
- primitive support 的 combined schema 已加入动态兜底：`primitive_grounding_lookup_index.checks`、`primitive_conversion_ir.checks` 和 `primitive_numeric_opcode_fallback_guard.checks` 中实际出现的全部字段都必须为 true。未来扩展 lookup index、conversion lowering 或 numeric opcode fallback guard 时，如果新增子检查失败，即使还没手动加入显式 required list，总门禁也会失败。
- Fibonacci IR 哨兵已经用于确认 `_add/_sub/_mul/_div/_mod` 等 helper 不残留在热路径，并会对同一个优化后 IR 模块调用 registry-derived residual checker，拒绝 inline primitive 的 call / invoke / declaration / symbol reference 在其它模块位置残留。

当前关键约束：

- 不要为了短期性能把用户 primitive operator 重新 lower 到 numeric opcode。
- 不要为了语义统一把 primitive 留成普通 runtime call。
- registry、inline body、extern declaration、优化后检查必须保持一致。

## 本次性能试验确认的结论

这个 TODO 与异常 ABI TODO 是同一个性能问题的另一半。

Fibonacci 热路径中，`n - 1`、`n - 2`、`left + right` 这类 primitive 操作非常密集。如果它们最终是 runtime call，即使异常 ABI 完全干净，也会有明显开销。因此 primitive 操作必须在机器码层退化为 LLVM 原生指令。

但用户明确要求不要回到“直接 ground 到 MIR `Opcode.ADD/SUB/...`”的路径。原因是这会把 primitive 操作和用户 overload resolution 分裂成两套语义模型：用户自定义 `__add__`、后续泛型、conversion、错误诊断都会更难统一。

本次结论是：

- 性能目标要求 primitive arithmetic / comparison / conversion 不能保留 runtime call。
- 维护性目标要求用户表面 operator 仍走 overload / grounding 模型。
- 最终设计应是“语义上是 grounded function，优化后不是 call”。
- `Opcode.ADD/SUB/MUL/...` 仍可存在，但只作为 compiler-internal low-level instruction，不作为用户 primitive operator 的默认 lowering 入口。

因此这项工作不是简单把 `_add_int64_int64` 标成 inline，而是建立一套长期可扩展的 builtin lowering 规范：metadata、registry、HIR resolution、MIR call、LLVM internal `alwaysinline` body、优化后 residual call checker 必须连成一条链。

## 实际修改路线图

下面是后续实现时建议采用的工程路线。它偏向具体改动顺序，用于拆分后续提交。

### Step 1. 建立 inline primitive 清单和覆盖矩阵

修改目标：

- 能枚举所有 `INLINE_PRIMITIVE + ALWAYS` symbol。
- 每个 symbol 都有明确的 registry metadata、MIR 表达、LLVM inline body 和 residual checker 覆盖。
- 不再靠手写几个 `_add/_sub` symbol 做性能检查。

重点文件：

- `cyc/grounding/grounded.py`
- `cyc/grounding/primitive_types.py`
- `cyc/grounding/grounding_space.py`
- `cyc/codegen/inline_builtins.py`
- `cyc/optimization.py`
- `tests/integration/test_optimization_cli.py`

验收标准：

- arithmetic、comparison、bitwise、shift、基础 conversion 都可从 registry 枚举。
- `print`、`range`、容器、字符串复杂操作、异常 runtime 不进入 inline primitive 集合。
- 某个 symbol 标记为 `INLINE_PRIMITIVE + ALWAYS` 但缺 body 时，编译或测试失败。

### Step 2. 稳定 grounding metadata

修改目标：

- `GroundedFunction` 能稳定表达 function kind、inline policy、purity / side effect 信息。
- generator 输出 metadata，不让后端靠 symbol 名称猜测。
- `GroundingSpace` 查询、枚举、序列化测试不丢 metadata。

重点文件：

- `generate_basictype_ops.py`
- `cyc/grounding/grounded.py`
- `cyc/grounding/primitive_types.py`
- `cyc/grounding/grounding_space.py`

验收标准：

- inline primitive 与 runtime support function 在数据模型上可区分。
- `print`、容器、字符串、异常 helper 不能被误标成 inline primitive。
- 新增 primitive operation 的 metadata 来源清晰。

### Step 3. 用户 operator 统一走 overload / grounding

修改目标：

- 用户自定义 overload 优先。
- 无用户 overload 时，primitive fallback 解析为 grounded inline builtin。
- HIR / typed expression 保留 resolved grounded function，MIR 根据该结果生成 `Opcode.CALL`。
- 错误信息仍围绕源码 operator，不暴露内部 `_add_int64_int64` 名称。

重点文件：

- `cyc/hir/semantic_analysis/operator_calls.py`
- `cyc/hir/semantic_analysis/call_resolution.py`
- `cyc/hir/semantic_analysis/expressions.py`
- `cyc/mir/expressions.py`
- `cyc/mir/expr_utils.py`

验收标准：

- 用户 `__add__`、`__lt__` 等 overload 优先级不变；用户 overload 的 MIR call target 应是用户方法 symbol，不能落到 primitive fallback symbol。
- primitive fallback 在 MIR/IR 中可追踪为 grounded call。
- 用户表面 primitive operator 不再新增直接 numeric opcode path。

### Step 4. 集中生成 LLVM inline builtin body

修改目标：

- `cyc/codegen/inline_builtins.py` 成为 inline primitive body 的唯一生成入口。
- inline primitive 生成 internal function definition，而不是 external runtime declaration。
- LLVM attribute 保守且可解释：`alwaysinline` 是必须项，`readnone` / `willreturn` / `nounwind` 只在语义确定时添加。
- O0 可以保留 call 形态，但目标必须是 internal `alwaysinline` body；O1+ 后 call 必须消失。

重点文件：

- `cyc/codegen/inline_builtins.py`
- `cyc/codegen/llvm_gen.py`
- `cyc/codegen/externs.py`
- `cyc/codegen/calls.py`
- `tests/unit/test_codegen_values.py`
- `tests/integration/test_optimization_cli.py`

验收标准：

- O0 IR 可见 internal `alwaysinline` definition。
- external declarations 中不出现 inline primitive。
- 优化后 IR 不残留 inline primitive call 或 invoke。

### Step 5. 收口 conversion、除法和溢出语义

修改目标：

- conversion 不继续散落在 ad-hoc lowering 中。
- `/`、`//`、`%` 的除零、signed overflow、trunc/floor 语义在文档和测试中固定。
- 不因 inline 化引入 LLVM UB。

重点文件：

- `docs/grammar.md`
- `cyc/mir/type_helpers.py`
- conversion 相关 HIR / MIR lowering 模块
- `cyc/codegen/inline_builtins.py`
- `tests/integration/test_optimization_cli.py`

验收标准：

- signed / unsigned integer conversion 使用正确的 `sext`、`zext`、`trunc`。
- int / float conversion 使用正确的 `sitofp`、`uitofp`、`fptosi`、`fptoui`。
- float widen / narrow 使用 `fpext` / `fptrunc`。
- 除法、取模和 conversion 的边界行为有测试或明确保守 fallback。

### Step 6. 清理 runtime arithmetic 双路径

修改目标：

- support runtime 不再承担 primitive arithmetic 的主要实现。
- 链接阶段不能因为 support symbol 存在而掩盖 inline body 缺失。
- runtime 只保留真正需要 runtime state、ownership、外部系统或复杂错误处理的 helper。

重点文件：

- `support/basic_types.cpp`
- `support/basic_types.hpp`
- `support/support.ll`
- `cyc/support.py`
- `cyc/codegen/externs.py`

验收标准：

- `_add_*`、`_sub_*`、`_mul_*` 等 arithmetic helper 不作为 runtime fallback 被链接进热路径。
- 删除 inline body 会触发明确错误。
- support 侧保留 IO、容器、分配、字符串复杂处理、异常 runtime 等真正 runtime 功能。

### Step 7. 强制 residual call 检查和文档固化

修改目标：

- O1/O2/O3 后扫描所有 inline primitive symbol。
- 发现 residual call / invoke 时直接失败，报错包含 opt level 和 symbol。
- 更新 pipeline / MIR 文档，明确 numeric opcode 边界和新增 primitive 的流程。

重点文件：

- `cyc/optimization.py`
- `cyc/compiler.py`
- `docs/compiler-pipeline.md`
- `docs/mir.md`
- `docs/architecture.md`
- `records.md`

验收标准：

- `./cy ir -O3 fibonacci.cy` 不残留 `_add_*`、`_sub_*`、`_mul_*`、`_div_*`、`_truncdiv_*`、`_mod_*` call。
- 新增 primitive 的开发流程可复制：改 generator metadata、生成 registry、补 inline body、补 IR 测试、补 residual check。
- `Opcode.ADD/SUB/...` 的允许用途在文档中有窄边界。

## 边界规则

### 适合 inline primitive

- integer arithmetic：`+`、`-`、`*`。
- integer division/modulo：`/`、`//`、`%`，但需要明确除零和 signed overflow 语义。
- float arithmetic：`+`、`-`、`*`、`/`。
- scalar comparison：`==`、`!=`、`<`、`<=`、`>`、`>=`。
- bitwise / shift：`&`、`|`、`^`、`<<`、`>>`。
- scalar conversion：
  - sign extension / zero extension。
  - truncation。
  - integer / float conversion。
  - float widening / narrowing。
- 语义稳定、无 runtime state、无 ownership 副作用的小型 primitive helper。

### 应保持 runtime support

- `print`、文件、时间、环境、随机数等 IO 或外部状态相关函数。
- 内存分配、释放、容器扩容、hash table 操作。
- 字符串复杂处理、Unicode grapheme/codepoint 处理。
- 需要 runtime ownership、析构、异常对象状态的 helper。
- 依赖平台库或复杂错误处理的 helper。

### MIR opcode 边界

`Opcode.ADD/SUB/MUL/...` 可以保留，但不能作为用户 primitive operator 的默认语义入口。

允许用途：

- 编译器内部地址、索引、offset 计算。
- lowering 内部临时值处理。
- inline builtin body 生成时的低级 instruction helper。
- 明确标注的 legacy fallback。

新增用户可见 operator 时，默认路径应是 grounding -> inline builtin。只有明确证明无法通过 grounding 表达时，才允许新增直接 opcode lowering，并在文档和测试中说明。

## 目标流水线

以 `a + b` 为例：

```text
HIR: HirBinOp("+", a, b)
  -> semantic analysis 查询用户 overload
  -> 无用户 overload 时查询 primitive grounding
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

## 实施原则

- 用户可见 primitive operator 先走语义层。
- 用户 overload 优先，primitive inline builtin 作为 fallback。
- 性能不能靠绕过语义层获得。
- 语义统一不能以 runtime call 为代价。
- inline body 缺失或优化后 residual call 残留必须失败，不允许 silent fallback。
- generated registry 是长期入口；新增 primitive operation 优先改 `generate_basictype_ops.py`。
- LLVM attribute 保守添加，不改变 Cy 语言语义。
- 每完成一批 primitive 覆盖，需要更新本文档、相关流水线文档、IR 测试和 `records.md`。

## 阶段依赖与落地顺序

这个 TODO 的关键不是“把某个 helper inline 掉”，而是让 primitive 操作从语义层到机器码都只有一条可维护路径。推荐按下面顺序推进：

1. **B0 固定覆盖面**：先枚举当前所有 `INLINE_PRIMITIVE + ALWAYS` symbol，建立 registry、inline body、O0 IR、O1+ residual check 的覆盖矩阵。
2. **B1 稳定 metadata**：先让 `GroundedFunctionKind`、`InlinePolicy`、`Purity` 等信息从 generator 到 grounding 再到 codegen 全程不丢失。
3. **B2 保证用户 operator 走 grounding**：用户 overload 仍然优先；无 overload 时才落到 primitive inline builtin。此阶段重点是消除用户表达式直落 numeric opcode 的语义分裂。
4. **B3 补齐 conversion 路径**：conversion 的 signedness、float/int、truncation 规则容易出错，应在 operator 主路径稳定后统一纳入 inline builtin 模型。
5. **B4 集中生成 inline body**：`cyc/codegen/inline_builtins.py` 成为唯一 body 入口；inline primitive 不再声明成 external runtime function。
6. **B5 清理 runtime arithmetic 双路径**：support 只保留真正 runtime 功能；primitive arithmetic body 缺失必须编译失败，而不是链接时被 support 悄悄补上。
7. **B6 强制 residual call 检查**：O1/O2/O3 后扫描所有 inline primitive symbol，发现残留 call 或 invoke 就失败。
8. **B7 固化文档和扩展流程**：把 numeric opcode 的允许用途和新增 primitive 的流程写入流水线文档，避免后续回到 ad-hoc 分支。

跨阶段必须维护的不变量：

- 用户可见 primitive operator 的语义入口是 overload resolution / grounding，不是 MIR numeric opcode。
- 优化后的热路径不能残留 `_add_*`、`_sub_*`、`_mul_*`、`_div_*`、`_truncdiv_*`、`_mod_*` 等 inline primitive call 或 invoke。
- `Opcode.ADD/SUB/...` 仍可用于编译器内部低级 IR 构造，但新增用户语义路径时必须说明为什么不能走 grounding。
- runtime support function 不能因为名字像 builtin 就被标成 inline primitive；IO、容器、分配、字符串复杂处理和异常 runtime 必须保持 runtime 边界。
- 每次新增或修改 primitive metadata、inline body、residual checker，都要补测试并更新 `records.md`。

## 详细修改计划

### B0. 固定当前覆盖面

前因后果：当前已有 arithmetic/comparison/bitwise/shift 的迁移基础。如果没有覆盖清单，后续容易出现某个 primitive 回到 runtime call。

主要修改文件：

- `cyc/grounding/primitive_types.py`
- `cyc/codegen/inline_builtins.py`
- `cyc/optimization.py`
- `tests/integration/test_optimization_cli.py`

修改计划：

- 枚举所有 `INLINE_PRIMITIVE + ALWAYS` symbol。
- 建立覆盖矩阵：
  - registry metadata。
  - MIR grounded call。
  - O0 internal `alwaysinline` body。
  - O1+ no residual call。
- 对当前未覆盖但已标记 inline 的 symbol 选择补 body 或取消 inline 标记。

验收：

- 每个已登记 inline primitive 都能对应到 inline body。
- 每个已登记 inline primitive 至少有一类 IR 测试覆盖。
- residual checker 使用 registry 枚举，而不是只写死几个 symbol。

### B1. 稳定 grounding metadata

前因后果：如果 `GroundedFunction` 不能稳定区分 runtime support 和 inline primitive，后端只能靠 symbol 名称猜，维护性会变差。

主要修改文件：

- `cyc/grounding/grounded.py`
- `cyc/grounding/grounding_space.py`
- `generate_basictype_ops.py`
- `cyc/grounding/primitive_types.py`

修改计划：

- 固定 `GroundedFunctionKind`：
  - runtime support。
  - inline primitive。
  - 其它必要类别。
- 固定 `InlinePolicy`：
  - none/default。
  - always。
  - 后续可扩展 hint。
- 固定 `Purity` 或等价 metadata，用于 LLVM attribute。
- generator 负责输出 primitive operation metadata。
- `GroundingSpace` 查询和枚举必须保留 metadata。
- 增加测试，防止 `print`、容器、字符串复杂 helper 被误标 inline。

验收：

- primitive scalar ops 可枚举为 `INLINE_PRIMITIVE + ALWAYS`。
- runtime support function 不会进入 inline primitive 集合。
- metadata 从 generator 到 codegen 不丢失。

### B2. 保证用户 operator 走 grounding

前因后果：直接 lower 到 `Opcode.ADD/SUB/...` 性能好但绕开 overload/grounding；这是这个 TODO 要避免的核心问题。

主要修改文件：

- `cyc/hir/semantic_analysis/operator_calls.py`
- `cyc/hir/semantic_analysis/expressions.py`
- `cyc/hir/semantic_analysis/call_resolution.py`
- `cyc/mir/expressions.py`
- `cyc/mir/expr_utils.py`

修改计划：

- 用户 overload 继续优先。
- 无用户 overload 时选择 primitive grounded inline builtin。
- HIR/typed expression 保留 resolved grounded function 信息。
- MIR 对用户 primitive operator 生成 `Opcode.CALL` 到 grounded symbol。
- 限制用户 primitive operator 直落 numeric opcode 的旧分支。
- 错误信息仍以源码 operator 为中心，不泄漏内部 symbol。

验收：

- 用户 `__add__`、`__lt__` 等 overload 优先级不变；用户 overload 的 MIR call target 应是用户方法 symbol，不能落到 primitive fallback symbol。
- 代表性 arithmetic/comparison/division/modulo/bitwise/shift 在 MIR 中可追踪为 grounded call，且用户 primitive operator 的 MIR 函数体不残留对应 numeric opcode。
- 新增用户 primitive operator 不新增直接 numeric opcode path。

### B3. 补齐 conversion inline 路径

前因后果：conversion 的 signedness、float、truncation 规则最容易出现 ad-hoc lowering，应和 operator 一样纳入统一 metadata 和测试。

主要修改文件：

- `cyc/mir/type_helpers.py`
- HIR conversion 相关模块
- `cyc/codegen/inline_builtins.py`
- `tests/integration/test_optimization_cli.py`

修改计划：

- 明确哪些 conversion 是 inline primitive：
  - integer widening/narrowing。
  - signed/unsigned conversion。
  - int/float conversion。
  - float widen/narrow。
- 当前已开放的源级 conversion 覆盖 integer widen/narrow、integer-to-float、显式目标类型场景中的 float-to-int/uint（变量标注初始化、返回注解、runtime callable 参数、普通 function / method / constructor 参数）、float widen/narrow；`uint -> float`、`float -> signed int` 和 `float -> unsigned int` 已补 `uitofp` / saturating `llvm.fptosi.sat` / `llvm.fptoui.sat` 源级回归。分支合并和非数值 conversion 仍保留 type-error 负例。
- conversion lowering 尽量通过 grounded inline builtin 表达。
- 对暂不迁移的 conversion 明确原因和 TODO。
- 在 inline body 中选择正确 LLVM instruction：
  - `sext`、`zext`、`trunc`。
  - `sitofp`、`uitofp`。
  - saturating `llvm.fptosi.sat`、`llvm.fptoui.sat`。
  - `fpext`、`fptrunc`。

验收：

- IR 测试覆盖已开放的源级 conversion，并对未开放 conversion 保留 type-error 负例。
- conversion 不留下 runtime call。
- signedness 语义与 `docs/grammar.md` 一致。

### B4. 集中生成 LLVM inline body

前因后果：如果 inline body 分散在 codegen 多处，新增 primitive 时很难保证 body、extern、优化检查一致。

主要修改文件：

- `cyc/codegen/inline_builtins.py`
- `cyc/codegen/llvm_gen.py`
- `cyc/codegen/externs.py`
- `cyc/codegen/calls.py`

修改计划：

- `inline_builtins.py` 作为唯一 body 生成入口。
- inline primitive 生成 internal function definition。
- 添加保守 LLVM attribute：
  - `alwaysinline`。
  - `readnone` / `willreturn`。
  - 语义确定时才加 `nounwind`。
- inline primitive 不声明为 external runtime function。
- body 缺失时报明确编译错误。
- O0 可保留 call 形态，但 target 必须是 internal `alwaysinline` definition。

验收：

- O0 IR 可见 internal `alwaysinline` body。
- external declarations 中不出现 inline primitive。
- 缺 body 不会 silent fallback 到 runtime declaration。

### B5. 清理 runtime arithmetic 双路径

前因后果：如果 support 仍提供 arithmetic helper，后续链接问题可能被“补回 runtime call”掩盖，破坏性能目标。

主要修改文件：

- `support/basic_types.cpp`
- `support/basic_types.hpp`
- `support/support.ll`
- `cyc/support.py`

修改计划：

- support 只保留真正 runtime 功能：
  - IO。
  - 分配/释放。
  - 容器。
  - 字符串复杂处理。
  - Unicode。
  - runtime exception。
- primitive arithmetic 不再由 C++ support body 承担。
- 如果某 inline primitive body 缺失，应在编译期失败，而不是链接期靠 support 补上。

验收：

- support rebuild 不依赖 `_add_*`、`_sub_*`、`_mul_*` 等 arithmetic runtime body。
- 删除 inline body 会触发明确错误。
- 热路径不会因为 support symbol 存在而悄悄退回 runtime call。

### B6. 强制优化后无 residual call

前因后果：`alwaysinline` 是意图，不是回归防线。必须用 optimized IR 检查锁住结果。

主要修改文件：

- `cyc/optimization.py`
- `cyc/compiler.py`
- `tests/integration/test_optimization_cli.py`

修改计划：

- 从 `GroundingSpace` 或 registry 收集所有 `INLINE_PRIMITIVE + ALWAYS` symbol。
- O1/O2/O3 后扫描 IR。
- 如果残留 call，报错信息包含：
  - opt level。
  - symbol。
  - 可能的 source/debug 信息。
- 测试覆盖 arithmetic、comparison、division/modulo、unary positive/negative/invert、bitwise、shift、conversion；unary、bitwise / shift 需要同时断言 O0 grounded call 和 O3 原生 LLVM 指令。

验收：

- `./cy ir -O3 fibonacci.cy` 无 `_add_*`、`_sub_*`、`_mul_*`、`_div_*`、`_truncdiv_*`、`_mod_*` residual call。
- 人为制造 inline body 缺失或禁用 inline 时，测试失败。

建议命令：

```bash
./cy ir -O3 fibonacci.cy | rg '_add_int64_int64|_sub_int64_int64|_mul_int64_int64|_div_|_truncdiv_|_mod_'
python -m unittest tests.integration.test_optimization_cli
```

### B7. 固化 opcode 边界和扩展流程

前因后果：`Opcode.ADD/SUB/...` 仍有内部用途。需要文档和测试防止它重新变成用户 primitive 默认路径。

主要修改文件：

- `docs/compiler-pipeline.md`
- `docs/mir.md`
- `docs/architecture.md`
- `cyc/mir/*`
- `tests/integration/test_optimization_cli.py`

修改计划：

- 文档列出 numeric opcode 的允许用途。
- 文档明确用户 primitive operator 默认路径是 grounding -> inline builtin。
- 新增 primitive 的开发流程写入文档：
  1. 改 generator metadata。
  2. 重新生成 registry。
  3. 补 inline body。
  4. 补 MIR/IR 测试。
  5. 补 residual check。
- 对 legacy fallback 标注 TODO 和迁移目标。

验收：

- 新增 primitive 的路径清晰且测试可复制。
- 文档不再描述 primitive arithmetic 由 support C++ helper 承担。
- code review 时能直接判断某个 numeric opcode 用途是否越界。

## 首轮落地切片

首轮目标不是一次性重写所有 primitive lowering，而是先建立一条可验证的主路径：metadata 能枚举，用户 operator 能 ground 到 inline builtin，LLVM 能生成 internal `alwaysinline` body，O1+ 后 residual call 检查能兜住回归。

### Slice 1. Inline primitive 覆盖矩阵

目标：

- 所有 `INLINE_PRIMITIVE + ALWAYS` symbol 都能从 registry 枚举。
- 每个 symbol 都有明确的 LLVM inline body 或明确不应标记 inline。
- residual checker 不依赖手写少数 symbol 列表。

修改重点：

- `cyc/grounding/grounded.py`：固定 kind、inline policy、purity 等字段。
- `cyc/grounding/primitive_types.py`：确保 primitive registry 带完整 metadata。
- `cyc/grounding/grounding_space.py`：提供稳定枚举接口。
- `cyc/codegen/inline_builtins.py`：以 registry symbol 为准生成 body。
- `cyc/optimization.py`：从 registry 获取需要检查的 always-inline symbol。

完成条件：

- arithmetic、comparison、bitwise、shift、基础 conversion 都出现在覆盖矩阵中。
- `print`、`range`、容器、字符串复杂操作、异常 runtime 不进入 inline primitive 集合。
- 增加一个 inline primitive 时，缺 body 或 residual call 会被测试发现。

### Slice 2. 用户 operator 统一走 grounding

目标：

- 用户可见 `+`、`-`、`*`、`/`、`//`、`%`、比较、位运算、shift 的默认 primitive fallback 走 grounding。
- 用户 overload 仍然优先。
- MIR 中用户 primitive operator 表达为 grounded call，而不是直接由表达式 lowering 生成 numeric opcode。

修改重点：

- `cyc/hir/semantic_analysis/operator_calls.py`：operator resolution 先查用户 overload，再查 primitive grounding。
- `cyc/hir/semantic_analysis/call_resolution.py`：保持错误诊断和 overload 候选解释以源码 operator 为中心。
- `cyc/mir/expressions.py`：消费 HIR 上的 resolved grounded function，发出 `Opcode.CALL`。
- `tests/integration/test_optimization_cli.py`：既检查 O0 可见 inline builtin call/body，也检查 O1+ 无 residual call。

完成条件：

- 用户自定义 `__add__` 等 overload 不被 primitive fallback 抢走。
- primitive fallback 的 MIR/IR 可追踪到 `_add_int64_int64` 等 inline builtin symbol。
- 优化后 IR 中不残留这些 symbol 的普通 call 或 invoke。

### Slice 3. Inline body 与 LLVM attribute

目标：

- inline primitive body 由 `cyc/codegen/inline_builtins.py` 集中生成。
- inline primitive 不声明为 external runtime symbol。
- LLVM attribute 保守、可解释，不改变语言语义。

修改重点：

- `cyc/codegen/inline_builtins.py`：集中生成 arithmetic、comparison、bitwise、shift、conversion body。
- `cyc/codegen/externs.py`：避免 inline primitive 被注册为 external。
- `cyc/codegen/calls.py` / `cyc/codegen/llvm_gen.py`：调用点引用 internal definition。
- `tests/unit/test_codegen_values.py` 或 `tests/integration/test_optimization_cli.py`：检查 `alwaysinline`、body instruction 和无 external declaration。

完成条件：

- O0 IR 中 internal builtin definition 可见。
- O1+ IR 中对应 call 消失。
- body 缺失时报编译器错误，而不是链接到 support runtime。

### Slice 4. Conversion 和除法语义收口

目标：

- conversion 不继续散落在 ad-hoc lowering 中。
- `/`、`//`、`%` 的除零、signed overflow、trunc/floor 语义在文档和测试中固定。
- 不因为 inline 化引入 LLVM UB。

修改重点：

- `docs/grammar.md`：确认整数除法、取模、conversion 的用户语义。
- `cyc/mir/type_helpers.py`：把可 inline 的 conversion 接入统一路径。
- `cyc/codegen/inline_builtins.py`：使用正确 LLVM instruction，不随意添加 `nsw`、`nuw`、fast-math。
- `tests/integration/test_optimization_cli.py`：覆盖 signed/unsigned、float/int、truncation 和除法/取模。

完成条件：

- conversion 热路径没有 runtime call。
- 语言语义未定义或暂未稳定的 conversion 明确保守处理。
- residual checker 覆盖 conversion inline primitive。

## 修改边界

以下内容不应被纳入 always-inline primitive 首轮范围：

- `print`、`time`、文件、随机数、环境变量等 IO 或外部状态相关函数。
- `range`、容器扩容、hash table、iterator object、字符串复杂处理等需要 runtime state 的功能。
- 内存分配、释放、异常对象、catch context、module lifecycle helper。
- 可能涉及 ownership、析构、payload cleanup 的 helper。
- 需要平台库、locale、Unicode 复杂规则或动态错误对象的 helper。

`Opcode.ADD/SUB/MUL/...` 的允许用途应保持窄边界：

- 编译器内部地址、index、offset 计算。
- inline primitive body 内部构造 LLVM 原生指令。
- 迁移期明确标注的 legacy fallback。

用户表面的 primitive operator 默认不应直接 lower 到这些 numeric opcode。若确实需要例外，必须在代码注释、本文档和测试中说明原因。

## 风险与决策点

- **除法语义**：`/`、`//`、`%` 必须明确整数除零、signed overflow、trunc/floor 语义后再给 inline body。
- **溢出语义**：不要随意加 `nsw` / `nuw`，除非语言明确规定 UB 或 checked overflow。
- **浮点语义**：不要默认加 fast-math，除非语言明确接受 NaN/Inf/rounding 行为变化。
- **conversion 语义**：float 到 int/uint 使用 saturating LLVM intrinsic；`NaN` 转 0，越界 clamp 到目标整数类型边界，避免普通 `fptosi` / `fptoui` UB。
- **generated file 维护**：短期手改 `primitive_types.py` 可以作为过渡，但长期入口应回到 generator。
- **runtime helper 误标**：IO、容器、字符串、分配、异常 helper 不能因为名字像 builtin 就进入 inline primitive 集合。

## 验证矩阵

- 优化测试：

```bash
python -m unittest tests.integration.test_optimization_cli
```

- 真实样本 residual 审计：

```bash
python -m unittest tests.integration.test_exception_abi_audit_integration
```

该 integration 测试会对 `fibonacci.cy`、builtins、普通 examples、overload/import examples 和 web examples 执行 O3 编译；`compile_file(..., opt_level=3)` 会触发 registry-derived inline primitive residual checker，确保真实样本优化后不残留 inline primitive call、declaration 或 symbol reference。

- Fibonacci IR 哨兵：

```bash
./cy ir -O3 fibonacci.cy | rg 'define i64 @fibonacci|tail call i64 @fibonacci|_add_int64_int64|_sub_int64_int64|_mul_int64_int64|_div_|_truncdiv_|_mod_'
```

- 编译器语法检查：

```bash
python -m py_compile cyc/codegen/inline_builtins.py cyc/optimization.py cyc/grounding/grounded.py cyc/grounding/grounding_space.py
```

## 完成定义

这个 TODO 完成时，需要同时满足语义入口统一、LLVM body 集中、优化后无残留和扩展流程可复制四个条件。仅仅让 `_add_int64_int64` 在某个 benchmark 中消失，不等于完成。

必须满足：

- 用户可见 primitive operator 的默认路径是 HIR overload resolution / grounding，而不是表达式 lowering 直接生成 MIR numeric opcode。
- 用户 overload 优先级不变；primitive inline builtin 只作为无用户 overload 时的 fallback。
- 所有 `INLINE_PRIMITIVE + ALWAYS` symbol 都能从 registry 枚举，并且有明确 metadata、可按需生成的 LLVM inline body、O0 used-body 断言、全集 body 生成测试和 O1/O2/O3 residual-call 检查。
- `cyc/codegen/inline_builtins.py` 是 inline primitive body 的集中实现入口；inline primitive 不声明为 external runtime symbol。
- support runtime 不再作为 primitive arithmetic 的主要 fallback；缺 body 或 residual call 应失败，而不是静默链接到 support。
- conversion、division、modulo、signedness、overflow 和 float 行为在文档或测试中有明确边界，不因 inline 化引入 LLVM UB。
- `Opcode.ADD/SUB/MUL/...` 的用途收窄到 compiler-internal 低级构造、inline body 内部或明确 legacy fallback；新增用户语义不能默认直接落 opcode。

最终允许保留的 legacy direct-opcode lowering 必须有注释或文档说明：它服务哪个 compiler-internal 场景、为什么不能走 grounding、后续是否计划迁移。

## 阶段记录模板

每次新增或迁移一批 inline primitive，应在 `records.md` 追加记录，格式建议包含：

```text
- YYYY-MM-DD: 推进 grounding inline builtin <切片名称>：
  - 修改范围：<generator / registry / HIR / MIR / inline_builtins / optimization>
  - 覆盖 primitive：<arithmetic / comparison / bitwise / shift / conversion 等>
  - IR 形态：<O0 internal alwaysinline body、O1+ no residual call>
  - 验证命令：<optimization tests / py_compile / cy ir grep>
  - 剩余边界：<仍为 runtime support 或 legacy opcode 的路径和原因>
```

记录重点是“metadata、语义入口、inline body、residual checker 是否形成闭环”。如果某个 symbol 因语义未稳定暂不 inline，应记录为保守边界，而不是让它混在 runtime fallback 中。

## 实施检查清单

- [x] B0：列出所有 `INLINE_PRIMITIVE + ALWAYS` symbol 并建立覆盖矩阵。
- [x] B1：稳定 `GroundedFunction` metadata 和 generator 输出。
- [x] B2：用户 primitive operator 默认走 grounding，不直落 numeric opcode。
- [x] B3：conversion inline path 纳入统一 inline body/test。当前已覆盖已开放源级 conversion：integer widen/narrow、integer-to-float、显式目标类型场景中的 float-to-int/uint（变量标注初始化、返回注解、runtime callable 参数、普通 function / method / constructor 参数）、float widen/narrow；测试锁住 `sext` / `zext` / `trunc` / `sitofp` / `uitofp` / saturating `llvm.fptosi.sat` / `llvm.fptoui.sat` / `fpext` / `fptrunc`，并覆盖同名参数跨函数时 unsigned tracking 不泄漏。分支合并和非数值 conversion 仍是 type-error 边界；`float -> int/uint` 的 `NaN -> 0` 和越界 clamp 语义已有 JIT 回归。
- [x] B4：inline primitive LLVM body 集中到 `inline_builtins.py`。
- [x] B5：清理 runtime arithmetic 双路径。
- [x] B6：O1/O2/O3 residual call 检查覆盖所有 inline primitive。
- [x] B7：文档固化 MIR opcode 边界和新增 primitive 扩展流程。
- [x] B7 guard：未知 direct numeric opcode fallback fail-fast，不允许新增 operator 静默退化为 `Opcode.ADD`。
- [x] B7 import guard：跨模块 import 程序中，依赖模块和入口模块的 primitive operator 均走 inline grounded builtin；O3 后由 registry-derived residual checker 确认无 call / invoke / symbol reference 残留。
