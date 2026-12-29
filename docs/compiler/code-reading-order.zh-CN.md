> **语言 / Language**: [English](code-reading-order.md) · **简体中文**

# Cy 编译器代码阅读顺序

这份路线用于从零到能改动 Cy 编译器主线代码。阅读时不要按目录字母序看；先抓住一条可运行的编译路径，再回头补专题。

建议每读完一节都用一个最小 `.cy` 示例跑通 `python -m cyc.main ir examples/hello.cy` 或对应测试。Cy 的实现跨度很大，只有把源码、HIR、MIR 和 LLVM IR 串起来看，才能避免只理解局部。

## 0. 先建立语言语义边界

先读：

- [`docs/language/grammar.zh-CN.md`](../language/grammar.zh-CN.md)
- [`docs/compiler/architecture.zh-CN.md`](architecture.zh-CN.md)
- [`docs/compiler/pipeline.zh-CN.md`](pipeline.zh-CN.md)
- [`docs/compiler/cylib-and-stdlib.zh-CN.md`](cylib-and-stdlib.zh-CN.md)

重点记住几条防回退规则：

- `A | B` 在变量、字段、返回值、容器元素等 storage 类型位置是 `variant[A, B]`；在函数参数和泛型约束位置是静态联合约束。
- `class C(A, B, ...)` 是正式多基类语义，不能退回“一个 class + 多个 protocol”的旧模型。
- 引用捕获闭包允许逃逸，生命周期安全由用户负责。
- 异常主线目标是 zero-cost EH；旧 hidden explicit state 只能作为已标明的 unsupported/inventory 边界，不能重新变成默认回退。
- `slice`、`str`、`list[T]`、`dict[K, V]`、`set[T]`、字典视图和迭代器位于 `stdlib/std.cylib`，是基于容器无关原语（`sizeof[T]`、`alignof[T]`、`ptr[T]`、`ptr_init[T]`、`ptr_destroy[T]`、`type_desc[T]`）编写的普通 Cy 类，编译器内部不再存在硬编码容器或原始字符串 HIR 类型节点（`ilist[T]` 通过 `list[T]` 参数上的 `HirParam.literal_list_only` 表达，语言内建的定长数组/元组迭代器使用一等类型 `HirArrayIteratorType` 与 `HirTupleIteratorType`）。

读完这一节，再看代码。否则很容易把实现细节误判成语言设计。

## 1. 从命令行入口读到编译入口

先读：

- `cyc/main.py`
- `cyc/main_options.py`
- `cyc/main_cache.py` 与 `cyc/cache/`
- `cyc/compilation_inputs.py`
- `cyc/cylib/cli.py`
- `cyc/cylib/link_plan.py`
- `cyc/support.py`
- `cyc/jit_backend.py`
- `cyc/compiler.py`

阅读目标：

- 理解 `run`、`build`（含 `--emit cylib`、`--cylib-linkage`、`--cylib-dynamic`、`--no-std`）、`ir`、`inspect`、`lljit-status` 与 `cache` 如何共享参数解析与分发。
- 跟一次构建驱动：`build_file()` / `run_file()` 在编译前如何查阅构建戳、编译器在哪里报告消费的输入（`input_sink`）、什么会让构建戳过期。判定发生在导入编译器与链接器之前，这正是命中时更快的原因。
- 找到 `compile_file()`，把它当作后续所有阅读的主索引。
- 看清 `compile_file()` 的阶段边界：semantic HIR（含 `std` prelude）、post-inference HIR、MIR lowering、LLVM codegen、optimization。
- 在 `cyc/support.py` 和 `cyc/jit_backend.py` 中跟一次 JIT 路径：主模块 IR 如何经 `lljit.link_ir_modules()` 合并 `std.cylib` / 依赖 provider IR、校验原生运行时符号、按需 `dlopen` 动态 `.cylib`/`.cyd` 镜像，最后交给原生 ORC LLJIT 执行。

推荐跳转：

```text
cyc.main.main()
  -> run_file() / build_file() / emit_ir() / run_inspect()
  -> discover_cylib_link_plan()
  -> cyc.compiler.compile_file()
  -> cyc.support.link_support_into_module()
  -> cyc.support.execute_linked_ir() / cyc.support_artifacts.*
```

## 2. 读前端：源码如何变成 HIR

先读：

- `cyc/grammar/definition/Cy.g4`
- `cyc/grammar/definition/CyLexerBase.py`
- `cyc/grammar/lexer.py`
- `cyc/hir/nodes.py`
- `cyc/hir/builder.py`

阅读目标：

- 在 `Cy.g4` 中先看 `module`、`stmt`、`expr`、`type_expr`，再看 class、match、try 等扩展语法。
- 在 `nodes.py` 中理解 HIR 数据结构，而不是先读 builder 的所有 visit 方法。
- 在 `builder.py` 中选一个简单表达式追踪，例如 `x: int64 = 1 + 2`，看 CST 如何被翻译成 `HirVarDecl`、`HirBinOp`、`HirPrimitiveType`。

推荐跳转：

```text
parse(source)
  -> HirBuilder.visit(...)
  -> HirModule / HirFunction / HirClass / HirExpression nodes
```

## 3. 读模块加载、标准库 Prelude、builtin 和 `.cylib` 导入

先读：

- `cyc/hir/modules.py`
- `cyc/hir/std_prelude.py`
- `cyc/hir/hir_artifact_cache.py`
- `cyc/hir/location_pickle.py`
- `cyc/hir/module_imports.py`
- `cyc/hir/module_dependencies.py`
- `cyc/recursion_limit.py`
- `cyc/cylib/loader.py`
- `builtins/print.cy`
- `builtins/range.cy`
- `stdlib/std.cy` 与 `stdlib/std.cyi`

阅读目标：

- 理解 `load_semantic_hir()` 为什么先 build HIR，再注入 `stdlib/std.cylib` prelude 声明（除非指定 `--no-std`）、builtins、`__name__` 和入口声明。
- 看清一个进程从哪里得到 prelude 与 builtins 的声明：一个编译器的第一个进程用自带的文件推导它们并存到缓存根目录下，之后的进程直接载入。每个 prelude 声明各存一份字节，每个模块从这些字节载入自己的副本，因为名称绑定与类型推导会就地标注节点；副本之间共享源码位置。
- 看清 `.cylib` 导入如何先验证完整性再从归档内 `template` 分段物化（绝不读取 `.cyi`），同时由 `remap_hir_provenance_to_cyi()` 把 HIR 的 `SourceSpan` 重映射指向同级 `.cyi` 以支持 LSP 跳转。
- 看 import 递归如何用 shared `compiled` cache 避免循环加载。
- 看清模块加载在哪里申请解释器递归余量：构建 HIR、加载模块和编译文件都会抬高整个进程的递归上限，因为这些遍历按程序的结构递归。这是余量而不是修复（见 [`architecture.zh-CN.md`](architecture.zh-CN.md) 的“进程级状态：递归余量”）。
- 区分入口模块和被 import 模块：入口注入 `__name__ = "__main__"`，import 模块不执行自己的 `main`。
- 理解 import dependency metadata 为什么会在后续 MIR/codegen 阶段继续被消费。

## 4. 读 HIR 语义分析主线

先读：

- `cyc/hir/semantic_analysis/__init__.py`
- `cyc/hir/semantic_analysis/name_resolution.py`
- `cyc/hir/semantic_analysis/type_inference.py`
- `cyc/hir/call_resolution.py`
- `cyc/hir/semantic_analysis/calls.py`
- `cyc/hir/semantic_analysis/statements.py`
- `cyc/hir/semantic_analysis/expressions.py`
- `cyc/hir/semantic_analysis/classes.py`
- `cyc/hir/semantic_analysis/ptr_generic_intrinsics.py`
- `cyc/hir/semantic_analysis/protocol_sequence_iterators.py`

阅读目标：

- 先理解 `NameResolver` 和 `TypeInferrer` 的职责边界：前者绑定名字，后者确定类型并检查兼容性。
- 重点追踪变量声明、函数调用、方法调用、class 构造、`variant` 装箱、`isinstance` 收窄、容器无关的指针/布局原语（`sizeof[T]`、`alignof[T]`、`ptr[T]`、`ptr_init[T]`、`ptr_destroy[T]`、`type_desc[T]`）以及泛型类协议（`__len__`、`__contains__`、`Hashable`、`__for_iter__`/`__next_opt__`）。
- 每看到一个 `resolved_*` 字段，都要查它在哪里被 MIR lowering 消费。

推荐跳转：

```text
HirNameRef / HirCall / HirMethodCall
  -> name resolution sets binding/resolved target
  -> type inference sets resolved_type/resolved_call/resolved_func
  -> MIR lowering trusts these resolved fields
```

## 5. 读 post-inference passes

先读：

- `cyc/hir/const_eval.py`
- `cyc/hir/semantic_analysis/monomorphize.py`
- `cyc/hir/type_identity.py`
- `cyc/hir/exception_effects.py`
- `cyc/hir/symbol_identity.py`
- `typeflow/cy_bridge.py`
- `typeflow/reporting.py`

阅读目标：

- 理解 `ConstEvaluator` 为什么在语义信息已基本可用后运行。
- 理解 `Monomorphizer` 如何把泛型、默认参数、`*args`、builtin print 等实例化为可 lowering 的 HIR。
- 理解 semantic/storage type key、exception effect 和 symbol capability 如何跨 HIR/MIR/codegen 传播。
- 理解 Fibonacci 源码形态 rewrite 已删除，优化形态由 O1/O2/O3 backend gate 负责。
- 理解 typeflow return gate 是一个可选审计/执行门，不是常规编译必经的类型系统替代品。

## 6. 读 grounding 和 primitive 支持

先读：

- `cyc/grounding/grounded.py`
- `cyc/grounding/grounding_space.py`
- `cyc/grounding/primitive_types.py`
- `generate_basictype_ops.py`
- `cyc/codegen/inline_builtins.py`
- `support/basic_types.cpp`
- `support/_print.cpp`

阅读目标：

- 理解 primitive 操作不是散落在 MIR 里的临时特判，而是从 grounding registry 查到具体 runtime/inline target（`PRIMITIVE_TYPES` 仅覆盖机器标量 `int8`..`uint64`、`float32`、`float64`、`bool`、`NoneType`，`str` 是 `stdlib/std.cylib` 中的普通类）。
- 修改 primitive 运算规则时，优先改 generator 和 registry，不要手补大量生成项。
- 区分 external support function 和 internal always-inline primitive body。

## 7. 读 MIR 数据结构和 lowering 调度

先读：

- `cyc/mir/ir.py`
- `cyc/mir/lower.py`
- `cyc/mir/functions.py`
- `cyc/mir/expressions.py`
- `cyc/mir/expression_calls.py`
- `cyc/mir/assignments.py`
- `cyc/mir/control_flow.py`
- `cyc/mir/lifetimes.py`
- `cyc/mir/cleanup.py`
- `cyc/mir/function_module_orchestration.py`
- `cyc/mir/prelude_definition_demand.py`
- `cyc/mir/mir_references.py`

阅读目标：

- 先理解 `MirModule`、`MirFunction`、`MirBasicBlock`、`MirInstr` 和 `Opcode`。
- 再看 `MirLowerer` 的 mixin 组合：`lower.py` 是调度中心，具体语义分散在专题 mixin。
- 追踪一个函数：参数 lowering、局部变量 slot、表达式临时值、return cleanup。
- 理解 HIR 已解析信息如何被消费，MIR 阶段不应重新猜测 overload 或类型规则。
- 看一个模块最终有哪些定义：`MirModuleLoweringOrchestrator.run()` 依次 lowering 声明、函数值和生命周期函数，再由 `PreludeDefinitionDemand.resolve()` 补上 MIR 引用到的 prelude 定义。一个已 lowering 的函数引用了什么，只由 `MirReferenceScanner` 判定；codegen 按类型解析的方法和 `vref` 见证表可能调到的方法，是 `PreludeDefinitionDemand` 必须知道的例外。

## 8. 按语言特性读 MIR 专题

按需要补读：

- 标准库容器与容器无关原语：`slice`、`str`、`list[T]`、`dict[K, V]`、`set[T]`、字典视图与迭代器均实现在 `stdlib/*.cy`（`raw_containers.cy`、`iterators.cy`、`list.cy`、`dict.cy`、`set.cy`、`str.cy`、`slice.cy`）并打包进 `stdlib/std.cylib`；编译器侧对应 `cyc/mir/ptr_primitives.py`、`cyc/mir/std_container_literals.py`、`cyc/mir/iterator_loops.py`、`cyc/codegen/ptr_primitives_codegen.py` 与 `cyc/codegen/type_descriptor_codegen.py`。语言核心聚合位于 `cyc/mir/tuples.py`、`cyc/mir/tuple_*` 与 `cyc/mir/array_*`。
- 引用：`cyc/mir/lvalues.py`、`cyc/mir/ref_owner_tracking.py`、`cyc/mir/assignment_destructure_and_refs.py`，相关语义也在 expression/lvalue 辅助模块中交叉出现。
- variant：`cyc/mir/variants.py`、`cyc/codegen/variant.py`。
- match/narrowing：`cyc/mir/match_control_flow.py`、`cyc/mir/match_pattern_lowering.py`、`cyc/hir/match_narrowing.py`。
- class/object lifecycle：`cyc/mir/constructors.py`、`cyc/mir/class_assign.py`、`cyc/codegen/classes.py`、`cyc/codegen/objects.py`。
- callable clean ABI：`cyc/mir/callable_storage_abi.py`、`cyc/codegen/callable_storage_meta.py`（使用正交递归构造子 `callable`、`ref`、`array`、`tuple`、`variant` 与带环检测的 `HirClass` `fields`，统一覆盖标准库容器与用户泛型类）。同一模块里的 `CallableStorageAbiResolver` 为 lowering 与 codegen 记忆类型的 ABI；`cyc/mir/runtime_vref_targets.py` 负责找出类型提到的 vref 目标，并提供按 class 表记忆的 resolver；`cyc/mir/walk_class_entries.py` 保存这两个遍历为进入过的 class 留下的答案，供所有不经过该次遍历到过的 class 的路径使用。
- exceptions：`cyc/mir/exceptions.py`、`cyc/mir/exception_abi.py`、`cyc/mir/exception_context.py`、`cyc/codegen/eh.py`、[`docs/research/exception-handling-report.tex`](../research/exception-handling-report.tex)。

阅读目标：

- 不要一次读完所有专题。先选一个语法例子，沿 HIR -> MIR -> LLVM 追踪到底。
- 专题代码通常同时包含“已迁移主线”和“防回退边界”，读之前先看 `docs/` 中的对应设计。

## 9. 读 LLVM codegen

先读：

- `cyc/codegen/llvm_gen.py`
- `cyc/codegen/native_ir_provider.py`
- `cyc/codegen/types.py`
- `cyc/codegen/functions.py`
- `cyc/codegen/calls.py`
- `cyc/codegen/memory.py`
- `cyc/codegen/classes.py`
- `cyc/codegen/ptr_primitives_codegen.py`
- `cyc/codegen/type_descriptor_codegen.py`
- `cyc/codegen/debug_info_types.py`
- `cyc/codegen/eh.py`

阅读目标：

- 理解 MIR opcode 如何通过可插拔 IR provider（`native_ir_provider.py`）映射为 LLVM IR。
- 重点看 type lowering、function declaration/definition、call/invoke、alloca/load/store、struct layout。
- 对异常路径，区分 normal call、`invoke`、landingpad、cleanup、resume。
- 对泛型容器路径，区分 `type_descriptor_codegen.py` 生成的 48 字节 `type_desc[T]()` 描述符（`__std_typedesc_*` / `__std_td_*`）与 `stdlib/std.cylib` 中预编译的 `@interface` `std_raw_*` 内核。

## 10. 读 optimization、`.cylib` / `.cyd`、support 和测试

先读：

- `cyc/optimization.py`
- `cyc/support.py`
- `cyc/support_runtime_policy.py`
- `cyc/jit_backend.py`
- `cyc/build_backend.py`
- `cyc/cache/`（`compiler_identity.py`、`linked_libraries.py`、`target_stamp.py`、`target_store.py`、`build_target.py`、`dependency_target.py`）、`cyc/compiler_identity.py` 与 `cyc/cache_root.py`
- `cyc/atomic_file.py`（唯一的写入器：缓存条目、库归档和生成的源码文件都由它一步替换落盘）
- `cyc/cylib/`（`container.py`、`archive.py`、`builder.py`、`cyi_exporter.py`、`cyd_cache.py`、`forced_truncation.py`、`link_plan.py`）
- `tools/build_stdlib.py`
- `tools/audit_exception_abi_residuals.py`
- `tools/compiler_runtime_optimization_gate.py`
- `tests/unit/*`
- `tests/integration/*`

阅读目标：

- 理解 O1/O2/O3 后有哪些 residual check，例如 inline primitive call 不应残留。
- 理解原生 `lljit` 运行时符号校验、`stdlib/std.cylib` 按需链接、`.cyd` 增量缓存与外层收敛，以及进程内原生构建链接。
- 找到每个语言特性的集成测试，用测试反推设计边界。

## 11. 建议的实战追踪顺序

用这些样例从简单到复杂追踪：

1. `examples/hello.cy`：入口、print、support link。
2. `examples/arith.cy`：primitive grounding、MIR call、inline primitive。
3. `examples/ifelse.cy` 和 `examples/for.cy`：控制流 block 和 branch。
4. `examples/class.cy`：class field、constructor、method call、RAII cleanup。
5. `examples/ref.cy`：`ref` / `cref` lvalue 和 pointer view。
6. `examples/try.cy`：zero-cost exception path。
7. `examples/overload.cy`：overload resolution 和 monomorphization。
8. 独立仓库 `cy-lang-web`（原 `web/` 目录）中的 `examples/advanced/variants.cy`：explicit storage variant 和 narrowing。

每个样例按同一套问题读：

- Parser 产生什么 HIR node？
- NameResolver 绑定了哪些名字？
- TypeInferrer 填了哪些 `resolved_type` / `resolved_*`？
- Monomorphizer 是否生成新函数？
- MIR 有哪些 basic block、cleanup、call/invoke？
- LLVM IR 中是否出现预期 support symbol、inline body 或 EH block？
- 对应测试在哪里锁住这个行为？

## 12. 改代码前的检查清单

- 先确认改的是语言语义、HIR 语义、MIR lowering、LLVM codegen、runtime support 还是测试期 gate。
- 如果改语法，先更新 `Cy.g4`，再更新 HIR builder 和语义分析。
- 如果改类型规则，优先让 HIR 产生明确 resolved metadata，MIR/codegen 消费它，不在后端重新猜测。
- 如果改 primitive，先看 grounding registry 和 generator。
- 如果改异常或 callable ABI，先读专题计划和 residual audit，不能引入旧 hidden-state fallback。
- 修改标准库（`slice`、`str`、`list`、`dict`、`set`、视图、迭代器）时，编辑 `stdlib/*.cy` 并通过 `python tools/build_stdlib.py` 重新生成 `stdlib/std.cylib` 与 `stdlib/std.cyi`（不要手改 `.cyi`）。
- 如果改容器或 class value，必须检查 copy、destroy、assignment、return、异常 cleanup 五条路径。
- 最后跑最小相关测试，再跑能覆盖 residual/gate 的审计测试。
