# Cy 未实现需求清单

本文件是仍未实现需求的唯一汇总入口。详细设计保存在 `.codex/design/`；只有确认需要继续实现的工作
才保留在本文件，已经完成、被新设计取代或仅属于可选设想的旧计划不继续作为待办。

最近核验：2026-12-09

## 维护规则

- 新增事项前必须检查当前源码、测试和现有设计，不能只根据旧计划判断实现状态。
- 每个事项必须记录源码证据、目标边界和完成证据；状态变化时同步更新。
- 进入实现阶段后，可在 `.codex/plans/` 新建专题计划，并从本文件链接过去。
- 完成后删除专题实施计划，把稳定结论合并到 `.codex/design/`，再从本文件移除该事项。
- 可选产品构想、未承诺的扩展和已明确的非目标，不计入未实现需求。

状态使用：

- `未实现`：当前源码没有对应主路径。
- `部分实现`：存在可用子集，但设计定义的完整边界尚未闭合。
- `待设计`：问题真实存在，但目标语义或 ABI 尚未定案。

## UR-001：持久化增量编译缓存

- 状态：`未实现`
- 设计：[`../design/caching.md`](../design/caching.md)
- 当前证据：
  - `cyc/compiler.py::compile_file()` 和 `cyc/hir/modules.py::load_semantic_hir()` 只使用调用方传入的
    `compiled` 字典，缓存生命周期不跨编译进程。
  - 源码中不存在设计文档提出的 `ModuleCacheKey`、`TemplateCacheKey`、`CacheManager` 或持久依赖图。
  - `cyc/support.py::_cy_cache_root()` 与 `cyc/_main_dependencies.py` 已有 dependency object artifact
    缓存，但它不等价于完整的 HIR/MIR/module/template 增量缓存。
- 目标边界：
  - 建立版本化、包含源码/依赖/编译选项/provider 身份的稳定缓存键。
  - 明确可序列化产物；不能直接依赖不稳定的 Python object graph 或无版本 pickle。
  - 支持依赖图失效传播、模板实例缓存和目标产物缓存。
  - 保持 import 初始化顺序、外部化依赖和 CLI 行为不变。
- 完成证据：
  - 跨进程 cache hit/miss 集成测试。
  - 源码、依赖、优化等级、TypeFlow gate、provider 和 ABI 版本变化的失效测试。
  - 损坏缓存、版本升级和并发写入的安全回退测试。

## UR-002：Tier B support bitcode fragment

- 状态：`未实现`
- 设计：[`../design/architecture.md`](../design/architecture.md)
- 当前证据：
  - `cyc/support_runtime_policy.py` 明确声明 Tier B bitcode fragment 尚未实现。
  - `materialize_required_bitcode_fragments()` 对非空 fragment 请求会报
    `bitcode materialization is not implemented yet`。
  - 当前运行时主线由 inline primitive 与 LLJIT 内建 native support symbols 承担。
- 目标边界：
  - 定义 fragment manifest、依赖关系、符号所有权、链接顺序和版本。
  - 只物化当前模块需要的 fragment，避免重新引入完整 `support.ll` 或外部链接 fallback。
  - 与 native Tier C C ABI、优化后 residual checker 和最终产物构建保持一致。
- 完成证据：
  - fragment 选择、去重、缺失依赖和符号冲突单测。
  - JIT/build 对同一 fragment 的可执行回归。
  - 审计证明未请求的 fragment 不进入最终模块。

## UR-003：完整 package namespace 与模块产物拆分

- 状态：`部分实现`
- 设计：
  - [`../design/architecture.md`](../design/architecture.md)
  - [`../design/overload-resolution.md`](../design/overload-resolution.md)
- 当前证据：
  - HIR 模块加载、裸名 import、from-import、namespace import、循环 import 检查和 imported dependency
    metadata 已实现。
  - `architecture.md` 仍明确记录“尚未实现完整 Python-style package namespace”。
  - `cyc/_main_dependencies.py` 已支持显式 dependency source/object 与 import graph sidecar，但尚未形成
    通用 package discovery、稳定 module artifact 和完整自动 object split 策略。
- 目标边界：
  - 定义 package root、模块规范名、相对导入、package initializer 和重复加载身份。
  - 将 source import graph 稳定映射为可缓存、可独立链接的模块产物。
  - 保持 global initializer/finalizer 顺序、循环依赖诊断和 externalized symbol identity。
- 完成证据：
  - 多层 package、相对导入、同名模块、循环 package 和跨 package overload 集成测试。
  - 独立 object 构建与单体构建的行为/ABI 对照。

## UR-004：跨 object 的 interface/type-object ABI 完整化

- 状态：`部分实现`
- 设计：[`../design/interface-closed-abi-design.md`](../design/interface-closed-abi-design.md)
- 当前证据：
  - closed `@interface`、keyed vtable surface、static witness、constructor witness、module manifest 和
    dependency IR materialization 已实现。
  - 当前 constructor witness 只能 materialize 主模块 result `variant[...]` 已知的 actual/result index。
    dependency 带来主模块未知 concrete layout 时只做 validation，不能扩展主模块返回 storage。
  - object sidecar 和 import graph source sidecar 已是可用入口，但完整自动 object split、native object
    discovery 和可导出 ABI 版本策略仍未闭合。
- 目标边界：
  - 为跨 object constructor result 设计不依赖调用点封闭 by-value variant 的 ownership/layout ABI。
  - 固定 manifest、descriptor、helper symbol 和 ABI version 的兼容/升级规则。
  - 完成真实 import graph object discovery、external stub 和冲突诊断。
  - 决定 module-level `@interface` 是否承担 FFI export marker；未定案前不扩大现有语义。
- 完成证据：
  - 主模块不知道 concrete actual layout 时的跨 object constructor 可执行测试。
  - 多 object static/constructor witness 合并、版本不兼容、重复 identity 和生命周期测试。
  - JIT 与 build 产物使用相同 manifest 规则。

## UR-005：TypeFlow 高阶推断与生命周期关系完整化

- 状态：`部分实现`
- 设计：
  - [`../design/type-inference-algorithm-research.md`](../design/type-inference-algorithm-research.md)
  - [`../design/typeflow-research-report.tex`](../design/typeflow-research-report.tex)
- 当前证据：
  - TypeFlow 的抽象域、CFG/worklist、函数/模块摘要、递归、容器、引用、ownership、异常和 lowering
    readiness 主体已实现并有独立测试。
  - 当前实现仍把完整 higher-rank constraint solving、与 Cy 全量 overload resolution parity、更丰富的
    region graph/path-sensitive lifetime relation 作为未闭合边界。
  - report-mode gate 只覆盖已选择的 compiler/integration 子集，尚未作为所有生产编译入口的强制语义层。
  - 跨模块同名全局的写摘要按裸名称覆盖调用方绑定，`enforce`/`apply` 可误拒正确程序；
    多个导入别名和引用也未稳定指向同一来源 storage。详见
    [`typeflow-global-binding-identity.md`](typeflow-global-binding-identity.md)。
- 目标边界：
  - 明确 higher-rank callable/generic 的约束求解范围和终止策略。
  - 与 HIR overload/generic 决议共享稳定 adapter 契约，避免两套规则漂移。
  - 扩展 region/lifetime graph，同时保持分析有限性和可解释诊断。
  - 分阶段扩大 report/enforcement gate，不在证据不足时默认改写 HIR。
- 完成证据：
  - 高阶泛型、overload parity 和复杂跨容器/对象生命周期的正负例矩阵。
  - 对选定生产入口启用 gate 后，与现有 HIR 语义结果的差异审计为零或全部已分类。

## UR-006：调用求值顺序与重推断来源

- 状态：`已完成（编译器主线）`（TypeFlow 独立计划暂缓）
- 设计：[`../design/grammar.md`](../design/grammar.md)；实施计划：
  [`call-evaluation-order.md`](call-evaluation-order.md)
- 当前证据（2026-12-09）：
  - 主仓库提交 `813a8b0bf`、`0332afa3f`、`ea3cd84c2`、`44b730d49` 已合并至 `codex/goal-compiler-unwind-lifecycle`。
  - HIR/MIR 保留源码调用项顺序（`HirCallSourceEntry`），实现展开快照、运行时 `**dict`、默认值定义域、按值 `class` 实参求值点快照与所有权移交（`CallClassSnapshotGuard`）及 `HirNewExpr` kwargs 展开；`test_call_evaluation_order_integration.py`、`test_class_argument_snapshot_integration.py` 与全量单测通过。
  - TypeFlow 侧独立增强按用户决定暂不推进。

## UR-007：原位替换的 owner 与部分构造状态

- 状态：`已完成（约定范围）`（跨函数/外部未知归属 `ref[T]` 保留受控边界）
- 设计：[`../design/grammar.md`](../design/grammar.md)、
  [`../design/compiler-pipeline.md`](../design/compiler-pipeline.md)；计划：
  [`inplace-replacement-owner.md`](inplace-replacement-owner.md)。
- 当前证据（2026-12-09）：
  - 主仓库提交 `c0e0f450c`、`9e3bb87bb` 与 `lljit` 提交 `f2ed053` 已合并至 `codex/goal-compiler-unwind-lifecycle`。
  - 已实现 `list`、局部 `array`、局部 `class` 字段及同函数已知归属 `ref` 别名的初始化状态追踪与原位替换清理；按用户决定 A2，外部 `ref[T]` 与 `class` 结构体 ABI 保持不变，跨函数未知归属 `ref[T]` 留作受控边界。

## UR-008：异常传播中的共享析构与终止

- 状态：`已演进（由 Python 风格 __del__ 不可抛异常语义取代）`
- 设计：[`../design/grammar.md`](../design/grammar.md)、
  [`../design/compiler-pipeline.md`](../design/compiler-pipeline.md)；历史归档：
  [`active-unwind-cleanup.md`](active-unwind-cleanup.md)。
- 当前证据（2026-12-09）：
  - 原 C++ 风格 `active_unwind` `terminate` 方案已演进为 Python 风格 `__del__` 不可抛异常语义：HIR 放开 `__del__` 体限制，MIR 为可能展开的 `__del__` 生成薄包装并在出口向 `stderr` 输出 CPython 风格 unraisable 报告后正常返回，编译器移除双模式 `_active_unwind` thunk 与 `cy_terminate` 发射，且不改动 `support/` 与 `lljit/` 子模块 ABI。

## UR-009：函数作用域变量与活动 owner 清理

- 状态：`已完成`
- 设计：[`../design/grammar.md`](../design/grammar.md)、
  [`../design/compiler-pipeline.md`](../design/compiler-pipeline.md)；计划：
  [`function-scope-owner-cleanup.md`](function-scope-owner-cleanup.md)。
- 当前证据（2026-12-09）：
  - 主仓库提交 `5ae040956`、`08b01140e`、`cf6528fde` 与 `lljit` 提交 `eb33c24` 已合并至 `codex/goal-compiler-unwind-lifecycle`。
  - 已引入统一动态 cleanup 栈覆盖分支变量、短路临时、循环临时、动态槽重激活与作用域水位标记；8 组基线生命周期与哈希异常清理集成测试共 `140 passed, 14 subtests passed`。

## UR-010：TypeFlow 赋值步骤与异常效果

- 状态：`待设计`
- 设计：[`../design/type-inference.md`](../design/type-inference.md)、
  [`../design/compiler-pipeline.md`](../design/compiler-pipeline.md)；计划：
  [`typeflow-assignment-effects.md`](typeflow-assignment-effects.md)。
- 当前证据：引用目标与右值顺序在不同 resolved 操作上不一致，TypeFlow 在引用重绑定、参数
  别名及异常前缀中可推断错误常量，单独交换顺序又会误拒合法程序。
- 目标边界：共享已解析赋值步骤，按正常/异常、类型、别名及实际写入顺序传播有限的效果摘要，
  并保持独立 TypeFlow IR 的既有契约。
- 完成证据：计划中的真实源码、抽象事实、异常、循环/递归与 JIT/native 对照矩阵。

## UR-011：保存的迭代器共享状态与所有权

- 状态：`已完成`
- 设计：[`../design/grammar.md`](../design/grammar.md)；计划：
  [`shared-iterator-ownership.md`](shared-iterator-ownership.md)。
- 当前证据（2026-12-09）：
  - 主仓库提交 `081a978cd`、`dcfb4abd2` 已合并至 `codex/goal-compiler-unwind-lifecycle`。
  - 保存的容器迭代器已切换为引用计数堆控制块，统一共享 cursor、别名复制、返回逃逸与非 unwind/unwind 路径清理；全量单测与相关集成回归通过。

## UR-012：TypeFlow 字典键身份与运行时一致性

- 状态：`待设计`
- 计划：[`typeflow-dict-key-identity.md`](typeflow-dict-key-identity.md)。
- 当前证据：Python 键相等性将不同 variant tag 或运行时位表示的键合并，使 TypeFlow 对
  真实 Cy 程序产生错误常量；重复字面量键的公开事实与单次展开也不一致。
- 完成边界：统一已知键的 storage 类型、tag 与运行时比较身份，迁移字典全生命周期、
  摘要与增量消费者，保持求值顺序和外部事实投影；按计划的运行时和分析矩阵验证。

## 已核验完成并从旧计划移除

以下事项曾在 `docs/`、`todos.md` 或 `records*.md` 中作为进行中计划记录，但当前源码和机器检查已证明
主目标完成，因此不继续迁移旧过程文档：

- Zero-cost exception ABI：`tools/audit_exception_abi_residuals.py` 当前报告 compiler source residual
  为 0、legacy exception ABI API usage 为 0、legacy callable adapter inventory 为空。
- Clean dynamic dispatch 主线：callable/vref 使用 clean ABI，旧 adapter 和 legacy vref slot 已进入
  removed-symbol 审计；不支持的旧 metadata 会 fail fast，而不是隐式桥接。
- Grounding always-inline primitive：registry 使用 `INLINE_PRIMITIVE` + `ALWAYS`，编译流水线在优化后调用
  `assert_no_inline_primitive_calls()`。
- LLJIT 统一执行后端：`cyc/support.py` 已移除 llvmlite/MCJIT 路径，`cyc/jit_backend.py` 统一调用 LLJIT，
  EH capability 由专项检查覆盖。
- Compiler profiler、native/dependency artifact cache、Web profiler viewer、Monaco/Markdown 统一高亮：
  对应实现和测试均已存在；旧文档中的后续可视化构想属于可选扩展，不作为未实现需求。
- TypeFlow 独立算法主体与 completion audit：核心完成条件已有实现和测试；仍有效的高级差距已合并到
  UR-005。
- Ad hoc hardening：CanonicalTypeKey、显式 HIR metadata、exception effect、symbol identity 和
  native/provider 边界门禁均已落地。
- Ref/cref/uref/vref 旧实施计划：lvalue ref、cref readonly、vref overload/temporary cleanup、
  unsafe-cast runtime type check、pointer arithmetic、heap array lifecycle 和 deleted-ref 诊断均已有源码与测试；
  旧计划的“部分实现”状态已经过期。
