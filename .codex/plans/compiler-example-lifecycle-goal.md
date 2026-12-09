# 编译器示例生命周期缺陷 Goal

## 2026-12-09 编译器缺陷修复完成与合并记录

- 主仓库 `codex/goal-fix-compiler-bugs`（14 个提交：`d1a63b563`..`44b730d49`）与 `lljit/` 子模块（3 个提交：`bcd3093`、`eb33c24`、`f2ed053`）已完成验证并快进合并回 `codex/goal-compiler-unwind-lifecycle`。
- **关键修复**：
  - 活动异常清理（`d1a63b563`、`dcfb4abd2`、`lljit bcd3093`）：异常传播中析构再抛立即终止；补齐 native personality 与非 unwind 路径 `ITERATOR_FREE`。
  - 递归 `class` 自有字段生命周期（`c80b957a5`）：实现嵌套自有字段的递归复制、返回移动与清理。
  - 统一动态 cleanup 栈（`5ae040956`、`08b01140e`、`lljit eb33c24`）：闭合分支变量、短路临时、循环临时与作用域水位/重激活及所有权转移。
  - 原位替换状态追踪（`c0e0f450c`、`9e3bb87bb`、`lljit f2ed053`）：为 `list`、局部 `array`、局部 `class` 字段与同函数已知归属 `ref` 别名建立初始化状态追踪。
  - 保存迭代器共享所有权（`081a978cd`）：采用引用计数堆控制块管理保存的容器迭代器。
  - 调用求值顺序与按值 `class` 实参求值点快照（`813a8b0bf`、`0332afa3f`、`ea3cd84c2`、`44b730d49`）：保持源码求值顺序、展开快照、运行时 `**dict` 与默认值定义域；在实参求值点为按值 `class` 实参生成快照并向 callee 移交所有权，同时修复 `borrowed_capture` 闭包捕获冗余复制、匿名右值返回提前析构及 `HirNewExpr` kwargs 展开元数据。
- **验证结果**：
  - `tools/audit_exception_abi_residuals.py --cy-glob 'examples/**/*.cy'`：`files=166, explicit_files=0, marker_files=0, error_files=0`（原 18 个编译错误清零）。
  - `tools/verify_example_results.py`（LLJIT 与 `--build` native）：均 `99` 检查、`0` 失败。
  - 原 18 个阻塞示例在 LLJIT 下逐一实跑 `18/18` 正常返回：`union_find=1`、`dijkstra_priority_queue=4`、`stack=73`、`queue=37`、`circular_queue=1234`、`deque=132`、`adjacency_list=21`、`sparse_matrix=31`、`trie=1`、`priority_queue=102030`、`lru_cache=1`、`immutable_snapshot=33`、`object_pool=10`、`repository=132`、`prototype=23`、`container_lifecycle=1`、`min_heap=1245`、`binary_tree_traversal=16`。
  - 8 组基线生命周期与哈希异常清理集成测试（含 `test_hash_query_unwind_integration.py` 与 7 组未跟踪生命周期测试）：`140 passed, 14 subtests passed`（原基线共 28 项失败）。
  - `lljit/tests`：`242 passed`；全量单元测试（TypeFlow 与非 TypeFlow）及新增/相关 O0/O2 集成回归全部通过。
- **按用户决定保留的边界**：
  - `examples/algorithms/insertion_sort.cy` 与 `examples/algorithms/quick_sort.cy` 保持原样未修改（A4）。
  - 跨函数/外部未知归属 `ref[T]` 原位替换保持在受控边界，不改动外部 `ref[T]` 与 `class` 结构体 ABI（A2）。
  - 3 份 TypeFlow 专项计划（`typeflow-global-binding-identity.md`、`typeflow-dict-key-identity.md`、`typeflow-assignment-effects.md`）按用户要求暂不实施。

## 2026-12-08 名称绑定进展

- `bb5566af8` 修复非变量声明被当作变量重定义：局部变量遮蔽函数、class 或类型别名时先解析
  初始化表达式，再建立自己的绑定。完整 unit 4715 项、2188 子测试通过；实际工作树使用匹配
  runtime 的 72 个 JIT/native 配置与 11 个泛型用例、106 子测试通过。
- 本批未关闭 18 个异常 ABI 编译错误，也未修复活动异常中的二次析构。提交后复测用户现有分支
  生命周期与动态 cleanup 用例仍为 7 失败、1 通过，与基线一致。
- 类型别名原型会放行并错误执行此前被 gate 拒绝的同名外层变量程序；捕获遍历原型则让原本
  正确的程序错误捕获循环局部。两者均未合入，验证和反例见 compiler-review。

## 2026-12-08 类型别名及声明身份调查（候选未合入）

- TypeFlow bootstrap 和 audit 将已绑定类型别名调用误当普通函数，且在调用作用域重新解析别名
  目标会被同名局部类型遮蔽。隔离候选在 HIR 名称绑定期记录无注解别名链，以定义处作用域
  解释类型目标，并据此识别引用调用。干净快照新增 128 个 JIT/native O0/O2、四 gate 配置
  通过；完整 unit 为 4715 项、2188 子测试通过、1 条既有收集警告。
- 该候选也会使原先被 `apply` 拒绝的某些程序继续编译；局部变量与全局同名函数的既有绑定错误
  可令其调用错误函数。因此候选尚不可单独提交，须先修正该边界，并继续检查同名外层变量。
- 非变量声明遮蔽的独立候选区分函数/class/type alias 与真正变量槽，初始化式先绑定旧声明；
  旧实现的 8 个 O0/O2 对照失败，候选 72 个 JIT/native 配置及 351 个作用域测试通过。
  完整 unit 和示例验证仍在进行；此候选不修复同名外层变量的写入身份。
- 同名外层变量的完整修正需以声明身份映射 capture 槽及其传递；名称绑定后的 HIR 身份正确，
  现有 MIR 按名字选择存储会读到未初始化局部。闭包多层转发还需区分所属函数与 loop/except
  子作用域；仅扫描函数顶层 symbols 的原型造成既有捕获回归，不得合入。

对应评论：:codex-annotation{index="1" id="b447ee7f-0b82-41d8-860a-afee4e7e89cc"}

## 基线与隔离

- 2026-12-07 启动；原分支和复用 Goal 分支均为 `codex/goal-compiler-example-bugs`，起始
  HEAD `d257f322645aa3bc73bdd5bc1b70d117518036d5`。不推断更早的原分支或合并目标。
- 初始 index 为空；Web 的三个 tracked 修改及指南 untracked、七个生命周期测试均为已有工作。
  `.codex/review/compiler-review.md` 已有 82 行阅读记录增量。本任务不暂存这些既有内容。
- 基线时 `lljit/` 位于 `d99515832317ccb6cdcde1ede29a4edc8df776b8` 且干净。用户随后允许将其纳入异常终止能力的修复范围；其他子模块变更仍不在范围内。
- Python 使用 Conda `cylang`，`PYTHONPATH=.:lljit/src`；实际 LLJIT 为子模块 `src/lljit`。

## 修复路线

1. 对原始 53 项和全部 120 示例重新取证，区分历史修复、剩余缺陷、按值排序预期及未规定观察。
2. HIR 解析递归生命周期与 `__assign__`，复用现有 overload、canonical identity 和 callable ABI。
3. 统一实际 owner、完整/部分状态、作用域域、动态清理事件和正常/活动异常模式。
4. 贯通局部/参数/返回/字段/聚合的复制、别名安全覆盖与原地址构造失败。
5. hash runtime 扩容候选提交、删除撤销、回调 EH 和复制前缀回滚；独立 runtime 与 Cy 端到端均验证。
6. 仅在生命周期闭环后移除 EH/析构临时保护；全量验证后把稳定结论合回设计并清理过程计划。

各步按实际依赖交错推进，不能把先完成的 runtime 子集称为整个目标完成。C++ 规范仅保留根目录
support 既有 C++23、C ABI、文件布局与格式约定；不迁移第三方或子模块。

## 验证要求

- 每个根因先失败后通过，相关 unit/integration、JIT/native O0/O2、资源顺序和计数；异常故障子进程有界运行。
- 共享改动后完整 unit、相关 integration、runtime optimization gate、异常 ABI audit、相关 TypeFlow 四 gate。
- 示例检查器仅验证已有预期，另行核对历史未通过项；不能以旧 99 项通过替代全部缺陷验收。
- 不改例子规避问题，不扩大拒绝掩盖已放行错误，不引入 hidden-state EH 或 provider 外的 LLVM 调用。
- 每个逻辑完成的批次验证后精确暂存并自动 Conventional Commit；保留用户已有文件/hunk，不 push/merge。

## 本次执行记录

- 修改前的示例 JIT/native 基线均为 99 检查、0 失败、21 未核对预期。验证器对未设预期的条目直接跳过，
  不编译也不执行；其中 18 项是下述 EH 拒绝，2 项是按值排序预期，另 1 项为迭代修改观察。
- 18 个未开放例子逐项重新编译，全部保留 EH 拒绝：16 项 `unsupported_body_or_dynamic_abi_boundary`，
  `container_lifecycle` 为 `method_owner_storage_boundary`，`prototype` 为 `unsupported_return_type`。
- 七个已有生命周期文件只读复现：短路临时 3 失败；分支 3 失败/1 通过；class owned 字段 6 失败；
  原位构造 2 失败/2 通过/3 子测试通过；动态作用域 4 失败；异常 class 5 失败/1 通过；循环临时 1 失败。
  合计 24 失败、4 通过、3 子测试通过，均非本批新增回归。
- 首个实现批次：hash runtime 的扩容候选提交和删除状态撤销。新增独立 C++ 故障注入在 O0/O2
  修改前 12 失败/4 通过，修改后 16 全通过；连同 cleanup 结构/依赖/policy 单元共 33 通过、30 子测试通过。
- 新 Python 测试 Ruff format/check 和 BasedPyright 均通过（0 errors/0 warnings）；compileall 通过。
  原生 fault injection 的 8 个组合另经 ASan/UBSan 通过。
- 原位重建 LLJIT 被权限检查拦截；改在全新临时目录 CMake 构建成功，不覆盖现有库。复制当前源码及
  新产物到全新验证目录执行回归，不修改子模块。隔离快照容器集成 143 通过、9 子测试通过；完整
  unit 在 900 秒约 24% 时超时，未出现已报告的失败，但不能视为通过。最终源码和新 runtime 的
  隔离快照：150 项容器/事务测试和 7 个子测试通过，LLJIT/native 各 99 通过、21 未核对。
- 完整 runtime gate 使用临时目录构建的 C++ 基准重跑：Fibonacci 比值 1.004、inline registry 1798、
  external lifecycle 通过；仍因 204 个 Cy 文件中的既有 18 个 EH 边界失败而整体失败。
- 仅修复 runtime 状态不等于 Cy 已能捕获回调异常；Cy EH、部分复制回滚、活动异常与递归 class
  生命周期仍待闭合，未放宽任何 EH 资格限制。
- class 值参数 `__assign__` 缺省实参批次：原始六个 O0/O2 反例因 LLVM 参数数量错误失败；补全
  HIR 参数和 MIR 求值、异常效果、定义域绑定及跨模块依赖后，对应窄回归通过。模块身份、泛型、引用和
  参数复制等相关测试在隔离快照中 124 项及 100 个子测试通过；此前全量 unit 超时和 gate 的 18 个 EH
  基线失败仍未核销。普通调用缺省值顺序、复杂默认值所有权与递归 class 生命周期不属于此批通过结论。
- 哈希只读查询候选：运行时持有回调，异常效果保守视为未知，MIR 为借用查询显式建立异常边。新增回归
  92 项通过，包含 JIT/native O0/O2、跨模块借用、缺失键及 TypeFlow 模式；新增活动异常中析构再抛的
  4 项在 JIT/native O0/O2 均失败。此候选使旧的活动异常违例可达，不得提交；同层 finally、临时容器 owner、
  未匹配 handler 的清理和活动异常期间再次析构均未闭合。
- TypeFlow bootstrap 的值下标消歧初版在名称解析阶段物化 fallback，导致循环解构变量重绑定后丢失已推导
  类型，新增 9 项动态 tuple/vref 回归。已改为适配器依据 HIR 绑定临时生成 TypeFlow `IndexAccess`，
  不改写编译器 HIR；隔离快照最终源码的针对性测试 52 项、43 子测试通过，JIT/native 示例各检查 99 项
  通过、21 项无预期。独立审查又发现已解析类型对象被误判为下标，已增加类型优先条件；最新候选的
  隔离测试为 54 项、43 子测试通过，JIT/native 示例各检查 99 项、21 项无预期。示例 ABI 审计 166 个
  文件中仍有 18 个编译错误；仅含最新适配器变更的独立快照完整 unit 为 4721 项、2190 个子测试通过，
  该结果不覆盖哈希查询候选。闭包捕获值下标、
  带下标 callable 的 `apply` 和真实泛型工厂的部分 gate 限制均未由此修复。

## 原始 53 项逐项对应

下列“已修复”均指本次 Goal 启动前的既有实现，已由本次 99 项检查重新验证；不归功于本批改动。
LLJIT 核对完整返回值，native 可执行文件核对低 8 位退出码。18 项拒绝由本次逐项编译取证。

| 示例（省略 `.cy`） | 历史症状 | 当前基线／后续根因 |
|---|---|---|
| algorithms/gcd | segfault | 既有参数槽修复，6 |
| algorithms/prime_factors | segfault | 既有参数槽修复，2237 |
| algorithms/modular_power | 不终止 | 既有参数槽修复，24 |
| algorithms/rabin_karp | 短路越界 abort | 既有短路修复，6 |
| algorithms/run_length_encoding | 短路越界 abort | 既有短路修复，632 |
| algorithms/huffman_cost | 短路越界 abort | 既有短路修复，224 |
| algorithms/convex_hull | 短路越界 abort | 既有短路修复，4 |
| algorithms/binary_search | list 误判泛型 class | 既有名称解析修复，3 |
| algorithms/insertion_sort | 名称解析／缩减片段 abort | 编译恢复；按值参数不修改调用方，不标记排序通过 |
| algorithms/graph_bfs | list 误判泛型 class | 既有名称解析修复，2 |
| algorithms/topological_sort | list 误判泛型 class | 既有名称／存储修复，4 |
| algorithms/topological_cycle | list 误判泛型 class | 既有名称／存储修复，1 |
| algorithms/bipartite | list 误判泛型 class | 既有名称解析修复，1 |
| algorithms/dfs_iterative | list 误判泛型 class | 既有名称解析修复，4 |
| algorithms/strong_components | list 误判泛型 class | 既有名称解析修复，2 |
| algorithms/huffman_tree | list 误判／后续短路 | 既有名称／短路修复，224 |
| algorithms/quick_sort | unknown temporary address | 编译恢复；按值参数不修改调用方，不标记排序通过 |
| algorithms/quick_sort_ref | unknown temporary address | 既有局部槽修复，1 |
| algorithms/lcs | dominance | 既有局部槽修复，3 |
| algorithms/edit_distance | dominance | 既有局部槽修复，2 |
| algorithms/edit_distance_string | dominance | 既有局部槽修复，3 |
| algorithms/bellman_ford | dominance | 既有局部槽修复，5 |
| algorithms/radix_sort | 嵌套下标 | 既有 HIR 消歧修复，1 |
| algorithms/union_find | class owned 列表 | 仍拒绝；递归复制与生命周期 |
| algorithms/dijkstra_priority_queue | class owned 列表 | 仍拒绝；递归复制与生命周期 |
| data_structures/stack | class owned 列表 | 仍拒绝；递归复制与生命周期 |
| data_structures/queue | class owned 列表 | 仍拒绝；递归复制与生命周期 |
| data_structures/circular_queue | class owned 列表 | 仍拒绝；递归复制与生命周期 |
| data_structures/deque | class owned 列表 | 仍拒绝；递归复制与生命周期 |
| data_structures/adjacency_list | class owned 列表 | 仍拒绝；递归复制与生命周期 |
| data_structures/sparse_matrix | class owned 列表 | 仍拒绝；递归复制与生命周期 |
| data_structures/trie | class owned 列表 | 仍拒绝；递归复制与生命周期 |
| data_structures/priority_queue | class owned 列表 | 仍拒绝；递归复制与生命周期 |
| data_structures/lru_cache | class owned 列表 | 仍拒绝；递归复制与生命周期 |
| data_structures/immutable_snapshot | class owned 列表 | 仍拒绝；递归复制与生命周期 |
| patterns/object_pool | class owned 列表 | 仍拒绝；递归复制与生命周期 |
| patterns/repository | 疑似动态 dict | 仍拒绝；class 自有 dict，非普通动态 dict |
| patterns/prototype | class 返回 owned 列表 | 仍拒绝；返回值递归所有权 |
| data_structures/container_lifecycle | class 列表／析构 | 仍拒绝；复制闭环及独立核对析构预期 |
| data_structures/doubly_linked_list | ref 字段链 native load | 既有类型／地址 metadata 修复，444 |
| data_structures/avl_tree | ref 字段链 native load | 既有类型／地址 metadata 修复，213 |
| data_structures/bst_mutation | ref 字段链 native load | 既有类型／地址 metadata 修复，1 |
| data_structures/linked_list_lifecycle | ref 字段链 native load | 既有类型／地址 metadata 修复，1 |
| data_structures/min_heap | 下标 lowering | 现为 EH 拒绝；class owned 字段 |
| data_structures/binary_tree_traversal | 递归方法返回推断 | 推断已修，现为 class owned 字段 EH 拒绝 |
| data_structures/copy_on_write | GEP pointee 缺失 | 既有 native metadata 修复，19 |
| patterns/factory | 分支类型合流 | 既有终止分支绑定修复，50 |
| patterns/command | ref 字段调用误判 | 既有字段解引用修复，10 |
| patterns/command_replay | ref 字段调用误判 | 既有字段解引用修复，15 |
| patterns/transaction | ref 字段调用误判 | 既有字段解引用修复，100 |
| patterns/factory_method | class 子对象 vref | 既有 lvalue 地址修复，42 |
| patterns/abstract_factory | class 子对象 vref | 既有 lvalue 地址修复，12 |
| patterns/object_pool_lifecycle | 可空 ref 返回 | 既有显式约束修复，1 |

53 项中：33 项既有修复通过，18 项仍为编译器生命周期缺陷，2 项按值排序的示例预期需与语言语义区分。
本次 LLJIT 实测 insertion_sort 返回 52413、quick_sort 返回 51423；不将其标为排序通过。
`iterator_mutation_probe` 本次 LLJIT 返回 203，是额外观察项，不属于原始 53 个失败；不为其规定新语义。
