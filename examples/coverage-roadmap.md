# Cy 示例覆盖待实现清单

这份清单记录算法、数据结构、设计模式和工程模式的示例覆盖缺口。它只描述待补充的示例与验证工作，不改变 Cy 的语言语义，也不把示例失败通过改写源码来规避。

## 当前基线

- 当前验证集：`examples/algorithms/`、`examples/data_structures/` 与 `examples/patterns/` 共 120 个示例。
- 当前状态：66 个通过，53 个暴露编译器或运行时边界问题，1 个为无规范预期的观察项。
- 运行命令：`conda run -n cylang python -m cyc.main run <file.cy>`。
- 当前 66 个通过示例均已验证原生 `build` 和可执行文件退出码；大于 255 的返回值按进程退出码低 8 位比较。

清单中的具体算法、数据结构和模式均已有独立示例或观察程序。53 个失败/超时示例保留为实现问题或受控边界复现；迭代器修改语义和并发模型仍需语言设计，不能把当前观察当成稳定保证。后续复测与编译器修复不属于本轮示例实现。

状态含义：

- `待新增`：尚未创建示例。
- `待验证`：已有示例或草稿，但尚未完成目标验证。
- `被 bug 阻塞`：示例写法符合当前文档，失败原因已经判断为编译器/运行时问题。
- `待设计`：所需语言语义尚未规定，不能给示例设定可靠预期。
- `观察`：记录当前实现结果，不将其视为稳定语义或通过条件。
- `可作为参考`：已有通过示例，但仍可补充边界输入或其他后端验证。

## P0：记录已有 bug，并在后续修复后重跑

这些问题会影响后续大量算法示例。当前任务只保留原始复现、记录证据并继续独立示例；编译器修复由后续单独任务处理：

| 编号 | 复现示例 | 问题 | 处理要求 |
| --- | --- | --- | --- |
| BUG-ALG-001 | `examples/algorithms/gcd.cy` | 变量作除数的 `%` 在 LLJIT 执行时触发 Python 进程段错误 | 保留最小复现，检查 MIR/LLVM 的变量除法路径和零除数保护 |
| BUG-ALG-002 | `examples/algorithms/binary_search.cy` | 列表参数、`len`、循环和动态下标组合误报 `Undefined generic class: xs` | 对比简单列表参数和同类控制流，修复语义分析诊断/类型解析 |
| BUG-ALG-003 | 下方缩减的插入排序片段 | 原始 `insertion_sort.cy` 报 `Undefined generic class: xs`；缩减的循环下标写入程序运行时 abort | 检查 lvalue、容器写入、cleanup 和异常边界，并分别保留两种诊断 |
| BUG-ALG-004 | `examples/algorithms/graph_bfs.cy` | `queue` 列表配合 `append`、`len` 和循环误报 `Undefined generic class: queue` | 与 BUG-ALG-002 合并分析，确认不是变量名专属问题 |
| BUG-ALG-005 | `examples/algorithms/quick_sort.cy` | 列表交换的 LLVM codegen 报 `Unknown variable during LLVM codegen: %temporary_addr` | 检查临时变量地址的 MIR/LLVM 映射和分支生命周期 |
| BUG-ALG-006 | `examples/algorithms/union_find.cy` | class 内部列表状态触发 `unsupported zero-cost exception boundary` | 检查 class method 的容器访问 effect 和 zero-cost EH contract |
| BUG-ALG-007 | `examples/algorithms/lcs.cy` | 嵌套列表 DP 生成不满足 LLVM dominance 的 alloca/load/store | 检查循环 block 中局部变量地址的 placement 和 CFG 支配关系 |
| BUG-ALG-008 | `examples/algorithms/edit_distance.cy` | 编辑距离的嵌套列表 DP 复现 `Instruction does not dominate all uses` | 与 BUG-ALG-007 合并修复局部地址和循环 CFG 生成 |
| BUG-ALG-009 | `examples/algorithms/modular_power.cy` | 运行超过 46 秒仍占用 CPU；循环中重新赋值函数参数的简化例子 5 秒内不退出 | 对比等价局部变量循环，检查参数存储和循环回边；模运算仍需单独验证 |
| BUG-ALG-010 | `examples/algorithms/rabin_karp.cy`、`run_length_encoding.cy`、`huffman_cost.cy`、`convex_hull.cy` | `and`/`or` 的右侧在应短路时仍执行，导致越界 abort | 检查布尔表达式 lowering 的短路 CFG 与有副作用或 trap 的右操作数 |
| BUG-ALG-011 | `examples/algorithms/radix_sort.cy` | 嵌套下标赋值 `output[counts[digit]]` 报 `not a generic class form or expression subscript` | 检查嵌套 subscript 的语义解析和赋值目标 lowering |
| BUG-PAT-001 | `examples/patterns/factory.cy` | 互斥分支中不同 class 绑定同名局部变量时错误报告 `Cannot assign Square to Circle` | 修复分支 flow state 的类型合并或明确诊断限制 |
| BUG-PAT-002 | `examples/patterns/repository.cy` | class 中动态字典访问被拒绝为 `unsupported zero-cost exception boundary` | 明确 dict lookup 的异常 effect，并接入 zero-cost EH lowering |
| BUG-PAT-003 | `examples/patterns/command.cy` | `self.counter()` 对 `ref[Counter]` 字段解引用时误报 `IncrementCommand has no method counter` | 检查引用字段的显式解引用与方法调用解析边界 |
| BUG-PAT-004 | `examples/patterns/prototype.cy` | 返回包含 `list[int64]` 字段的 class value 被拒绝为 `unsupported_return_type` | 确认 class 返回的 zero-cost EH 支持边界和 copy/cleanup |
| BUG-PAT-005 | `examples/patterns/factory_method.cy` | 将 class value 字段构造成 `vref[Product]` 生成无效 `insertvalue`，把对象值而不是指针写入 vref 对象槽 | 检查字段 lvalue 地址、vref 构造和 LLVM IR 验证 |
| BUG-PAT-006 | `examples/patterns/object_pool_lifecycle.cy` | 显式 `-> ref[Resource]` 的函数在分支返回对象和 `None` 时误报混用裸返回和值返回 | 检查 `return None` 与可空 ref 的返回类型推导；独立最小复现具有相同诊断 |
| BUG-DS-001 | `examples/data_structures/stack.cy`、`queue.cy`、`circular_queue.cy` | class 的列表状态访问被拒绝为 `unsupported_body_or_dynamic_abi_boundary` | 对照 BUG-ALG-006 检查容器字段方法和调用方的异常 effect |
| BUG-DS-002 | `examples/data_structures/min_heap.cy` | 最小堆下标操作报 `subscript lowering not implemented for this type` | 检查 class 列表字段的动态下标类型和 MIR lowering |
| BUG-DS-003 | `examples/data_structures/binary_tree_traversal.cy` | 有 `-> int64` 的递归方法调用被推断为 `NoneType`，导致 `Unsupported primitive operator nonetype + int64` | 检查递归方法返回类型和调用绑定 |
| BUG-DS-004 | `examples/data_structures/doubly_linked_list.cy` | 链式引用字段访问报 `native Cy IR load currently supports alloca/global pointer values only` | 检查 ref 字段投影后的地址表达和 native IR load 支持 |
| BUG-DS-005 | `examples/data_structures/copy_on_write.cy` | 引用字段上的容器访问报 `native Cy IR GEP requires a value with known pointee type` | 检查 ref 字段投影、pointee 类型传播和 copy/destroy |
| BUG-DS-006 | `examples/data_structures/container_lifecycle.cy` | 含列表字段的 class 析构函数被拒绝为 `method_owner_storage_boundary` | 检查 destructor owner storage 的 zero-cost EH、copy 和 cleanup 契约 |

后续修复后应重新运行原示例，并补充负面测试，证明修复没有把异常、ownership 或容器 cleanup 推回旧 fallback。

BUG-ALG-003 的缩减复现（`python -m cyc.main run <file>` 以 abort 退出）：

```cy
def sort(xs: list[int64]):
    index = 1
    current = xs[index]
    position = index - 1
    while position >= 0 and xs[position] > current:
        xs[position + 1] = xs[position]
        position = position - 1

def main() -> int64:
    values: list[int64] = [2, 1]
    sort(values)
    return values[0] * 10 + values[1]
```

`insertion_sort.cy` 和 `quick_sort.cy` 当前还以值参数接收待排序列表；依照 Cy 值语义，后续要验证调用方原地排序时应使用显式引用。现阶段保留原文件作为编译器失败复现，不将它们计为可用排序示例。

BUG-ALG-009 的独立最小复现如下；预期 `steps(10)` 返回 4，实际运行 5 秒未结束。同样的循环若把 `value = 10` 放在 `main` 的局部变量中，则返回 4。

```cy
def steps(value: int64) -> int64:
    count = 0
    while value > 0:
        value = value // 2
        count = count + 1
    return count

def main() -> int64:
    return steps(10)
```

BUG-ALG-010 的独立最小复现：`text = "a"; index = 1; if index < len(text) and text.byte_at(index) == 97: ...`。左侧为 false，预期跳过右侧；实际以 abort 退出。TypeFlow 现有测试也将 `and` 建模为短路。
`or` 也可用 `values = [5]; first = -1; if first == -1 or values[first] > 0: ...` 复现：左侧为 true，右侧仍访问越界并 abort。

## 算法示例

### P1：排序、查找和数值算法

| 状态 | 示例 | 备注 |
| --- | --- | --- |
| 被 bug 阻塞 | 二分查找 | 已有 `binary_search.cy`，等待 BUG-ALG-002 |
| 被 bug 阻塞 | 插入排序 | 已有 `insertion_sort.cy`，等待 BUG-ALG-003 |
| 被 bug 阻塞 | 快速排序 | `quick_sort.cy` 和引用版本 `quick_sort_ref.cy` 均复现 BUG-ALG-005；后者包含重复值和空列表 |
| 可作为参考 | 归并排序 | `merge_sort.cy` 返回 12345；`merge_sort_edges.cy` 和 `merge_stability.cy` 覆盖空输入、重复值和稳定归并 |
| 可作为参考 | 堆排序 | `heap_sort.cy` 使用 `ref` 原地排序，返回 12345 |
| 可作为参考 | 计数排序 | `counting_sort.cy` 返回 11234；`counting_sort_edges.cy` 覆盖空输入和 0/最大值 |
| 被 bug 阻塞 | 基数排序 | 已有 `radix_sort.cy`，等待 BUG-ALG-011 |
| 可作为参考 | 线性查找 | 已有 `linear_search.cy` |
| 被 bug 阻塞 | 模快速幂 | 已有 `modular_power.cy`，等待 BUG-ALG-009 |
| 被 bug 阻塞 | 素因数分解 | 已有 `prime_factors.cy`，复现 BUG-ALG-001 的变量除数段错误 |

### P1：图算法

| 状态 | 示例 | 备注 |
| --- | --- | --- |
| 可作为参考 | DFS | `dfs.cy` 递归版返回 4；`dfs_iterative.cy` 显式栈版复现 BUG-ALG-004 的列表名称诊断 |
| 可作为参考 | Dijkstra | `dijkstra.cy` 邻接矩阵版返回 4；优先队列版 `dijkstra_priority_queue.cy` 复现 BUG-DS-001 |
| 被 bug 阻塞 | Bellman-Ford | 已有 `bellman_ford.cy`，复现 BUG-ALG-007 的 LLVM dominance 错误 |
| 被 bug 阻塞 | 拓扑排序 | `topological_sort.cy` 和环检测 `topological_cycle.cy` 均等待 BUG-ALG-004 |
| 可作为参考 | Prim 最小生成树 | `prim.cy` 邻接矩阵版返回 4 |
| 可作为参考 | Kruskal 最小生成树 | `kruskal.cy` 使用预排序边，返回 4 |
| 被 bug 阻塞 | 强连通分量 | 已有 `strong_components.cy`，复现 BUG-ALG-004 的列表名称诊断 |
| 被 bug 阻塞 | 二分图判定 | 已有 `bipartite.cy`，复现 BUG-ALG-004 的队列诊断 |
| 被 bug 阻塞 | BFS | 已有 `graph_bfs.cy`，等待 BUG-ALG-004 |
| 可作为参考 | 全源最短路 | `floyd_warshall.cy` 通过 `ref` 原地更新，返回 4 |

### P1：动态规划、贪心与回溯

| 状态 | 示例 | 备注 |
| --- | --- | --- |
| 被 bug 阻塞 | LCS 最长公共子序列 | 已有 `lcs.cy`，等待 BUG-ALG-007 |
| 被 bug 阻塞 | 编辑距离 | 整数序列 `edit_distance.cy` 和字节串 `edit_distance_string.cy` 均等待 BUG-ALG-008 |
| 可作为参考 | LIS 最长递增子序列 | 已有 `lis.cy`，返回 4 |
| 可作为参考 | 矩阵链乘 | `matrix_chain.cy` 返回 18000 |
| 可作为参考 | 钢条切割 | 已有 `rod_cutting.cy`，返回 22 |
| 可作为参考 | 0/1 背包 | 已有 `knapsack.cy` |
| 可作为参考 | 硬币兑换 | 已有 `coin_change.cy` |
| 可作为参考 | 活动选择/区间调度 | 已有 `activity_selection.cy`，输入按结束时间排序 |
| 被 bug 阻塞 | Huffman 编码 | `huffman_cost.cy` 等待 BUG-ALG-010；编码树与码字输出 `huffman_tree.cy` 报 `Undefined generic class: nodes`，属 BUG-ALG-004 同类诊断 |
| 可作为参考 | N 皇后 | 已有 `n_queens.cy`，4x4 实例返回 1 |
| 可作为参考 | 子集和 | 已有 `subset_sum.cy`，返回 1 |
| 可作为参考 | 排列生成 | `permutations.cy` 生成 6 个排列，编码和为 1332 |
| 可作为参考 | Sudoku 求解 | `sudoku.cy` 和 `sudoku9.cy` 分别求解并验证 4×4、9×9 行、列与宫格，均返回 1 |

### P2：字符串、几何和数据处理

| 状态 | 示例 | 备注 |
| --- | --- | --- |
| 可作为参考 | KMP | `kmp.cy` 按 UTF-8 字节查找，返回 10 |
| 被 bug 阻塞 | Rabin-Karp | 已有 `rabin_karp.cy`，等待 BUG-ALG-010 |
| 被 bug 阻塞 | Trie | 已有 `data_structures/trie.cy`，复现 BUG-DS-001 |
| 可作为参考 | 回文检测 | `byte_palindrome.cy` 覆盖字节；`codepoint_palindrome.cy` 覆盖 UTF-8 码点，均返回 1 |
| 被 bug 阻塞 | RLE/简单压缩 | 已有 `run_length_encoding.cy`，等待 BUG-ALG-010 |
| 可作为参考 | 线段相交 | `segment_intersection.cy` 和 `segment_intersection_edges.cy` 覆盖相交、共线、端点和分离，均返回 1 |
| 被 bug 阻塞 | 凸包 | 已有 `convex_hull.cy`，复现 BUG-ALG-010 |

## 数据结构示例

这些示例既是算法实现，也是对 Cy value semantics、容器 ownership 和 cleanup 的验证：

- `被 bug 阻塞`：固定容量栈、队列和循环队列已有示例，等待 BUG-DS-001。
- `被 bug 阻塞`：双端队列已有 `deque.cy`，复现 BUG-DS-001。
- `可作为参考`：单向链表已有 `singly_linked_list.cy`，返回 6，并显式释放节点。
- `被 bug 阻塞`：双向链表已有 `doubly_linked_list.cy`，等待 BUG-DS-004。
- `被 bug 阻塞`：LRU 缓存已有 `lru_cache.cy`，复现 BUG-DS-001。
- `被 bug 阻塞`：二叉树遍历与最小堆已有示例，分别等待 BUG-DS-003 和 BUG-DS-002。
- `可作为参考`：BST `bst.cy` 验证查找和节点释放，返回 1；插入/删除 `bst_mutation.cy` 复现 BUG-DS-004。
- `被 bug 阻塞`：AVL 树已有 `avl_tree.cy`，复现 BUG-DS-004；优先队列已有 `priority_queue.cy`，复现 BUG-DS-001。
- `被 bug 阻塞`：并查集已有 `union_find.cy`，等待 BUG-ALG-006。
- `被 bug 阻塞`：`adjacency_list.cy` 与 `sparse_matrix.cy` 复现 BUG-DS-001。
- `被 bug 阻塞`：Trie 已有 `trie.cy`，复现 BUG-DS-001。
- `被 bug 阻塞`：不可变快照已有 `immutable_snapshot.cy`，复现 BUG-DS-001；copy-on-write 已有 `copy_on_write.cy`，等待 BUG-DS-005。
- `待设计`：迭代器遍历期间修改容器的失效语义；`iterator_mutation_probe.cy` 当前 LLJIT 和原生构建均观察到 203（遍历 2 个元素、和为 3），但用户文档和语法设计未规定可依赖结果，不把观察当作保证。
- `被 bug 影响`：动态字典封装 Repository，等待 BUG-PAT-002；独立 dict 频次统计已通过。

每个可变数据结构至少需要验证：创建、复制、更新、删除、返回、异常路径和离开作用域后的 cleanup。

当前生命周期证据：`list_value_lifecycle.cy` 验证列表返回、复制、更新和赋值隔离；`exception_cleanup.cy` 验证异常展开析构，均返回 1。`linked_list_lifecycle.cy` 的引用返回、更新与析构计数被 BUG-DS-004 阻塞；`container_lifecycle.cy` 的含列表 class 复制和析构被 BUG-DS-006 阻塞。其余被拒绝的数据结构要在对应问题修复后逐项补齐生命周期路径。

| 结构 | 当前功能证据 | 生命周期证据与剩余边界 |
| --- | --- | --- |
| 单向链表 | `singly_linked_list.cy` 返回 6，显式释放三个节点 | 引用返回、别名更新和析构计数由 `linked_list_lifecycle.cy` 覆盖，但被 BUG-DS-004 阻塞；异常路径待复测 |
| BST | `bst.cy` 查找和显式释放通过 | 插入/删除/递归清理 `bst_mutation.cy` 被 BUG-DS-004 阻塞；复制和异常路径待复测 |
| 栈、队列、双端队列、最小堆、优先队列 | 各有独立示例 | 主路径被 BUG-DS-001/002 阻塞，复制、返回、删除和异常 cleanup 尚无法验证 |
| AVL、双向链表 | 各有独立示例 | 主路径被 BUG-DS-004 阻塞，旋转/删除与生命周期待复测 |
| 邻接表、稀疏矩阵、Trie、并查集 | 各有独立示例 | 主路径被 BUG-DS-001/ALG-006 阻塞，容器元素 copy/destroy 和异常路径待复测 |
| 快照、copy-on-write、LRU | 各有独立示例 | 主路径被 BUG-DS-001/005 阻塞，所有权转移和最终释放待复测 |
| 普通列表值 | `list_value_lifecycle.cy` 返回、复制、赋值和更新通过 | 异常展开析构由 `exception_cleanup.cy` 验证；含列表 class 的析构被 BUG-DS-006 阻塞 |

## 设计模式示例

当前已经覆盖 Strategy、Adapter、State、Template Method、Decorator、Visitor、Memento、Builder、Null Object、Repository 雏形、闭包工厂和 `vref` 动态派发。下面是仍待补齐的主流模式：

### 创建型

- `可作为参考`：Singleton 已有 `singleton.cy`，共享实例并显式释放，返回 42。
- `被 bug 阻塞`：Factory Method 已有 `factory_method.cy`，等待 BUG-PAT-005。
- `被 bug 阻塞`：Abstract Factory 已有 `abstract_factory.cy`，复现 BUG-PAT-005。
- `被 bug 阻塞`：Prototype 已有 `prototype.cy`，等待 BUG-PAT-004；仍需验证深浅拷贝边界。
- `被 bug 阻塞`：Object Pool 已有 `object_pool.cy` 和资源析构 `object_pool_lifecycle.cy`，分别等待 BUG-DS-001、BUG-PAT-006。

### 结构型

- `可作为参考`：Bridge 已有 `bridge.cy`，返回 23。
- `可作为参考`：Composite 已有 `composite.cy`，返回 12。
- `可作为参考`：Facade 已有 `facade.cy`，返回 13。
- `可作为参考`：Flyweight 已有 `flyweight.cy`，返回 9。
- `可作为参考`：访问控制 `proxy.cy` 返回 24；缓存 `caching_proxy.cy` 返回 1，验证重复请求只调用底层服务一次。
- `可作为参考`：多层 Decorator 与异常传播已有 `layered_decorator.cy`，返回 23。

### 行为型

- `可作为参考`：Chain of Responsibility 已有 `chain_of_responsibility.cy`，返回 7。
- `被 bug 阻塞`：Command 与撤销/重放 `command_replay.cy` 均等待 BUG-PAT-003。
- `可作为参考`：Interpreter 已有 `interpreter.cy`，返回 6。
- `可作为参考`：Iterator 已有 `iterator.cy`，返回 10；仍需失效边界。
- `可作为参考`：Mediator 已有 `mediator.cy`，返回 30。
- `可作为参考`：Observer 已有 `observer.cy`，两个订阅者收到两次通知后返回 77。
- `可作为参考`：State、Strategy、Template Method、Visitor、Memento 已有基础版本。

## 工程模式示例

这些不是 GoF 23 个模式的一部分，但更接近真实项目使用：

- `可作为参考`：MVC 已有 `mvc.cy`，返回 20。
- `可作为参考`：构造注入已有 `dependency_injection.cy`，返回 45。
- `可作为参考`：事件总线已有 `event_bus.cy`，返回 7。
- `可作为参考`：Pipeline 已有 `pipeline.cy`，返回 14。
- `被 bug 阻塞`：LRU 缓存已有 `lru_cache.cy`，复现 BUG-DS-001；`ttl_cache.cy` 使用注入逻辑时钟验证过期边界，返回 1。
- `被 bug 影响`：Repository 的完整 CRUD 和异常路径，等待 BUG-PAT-002。
- `被 bug 阻塞`：事务回滚已有 `transaction.cy`，复现 BUG-PAT-003。
- `待设计`：生产者/消费者和并发语义。当前 [语法设计](../.codex/design/grammar.md) 将并发模型列为未涉及的后续扩展，暂不伪造线程/异步示例。

## 每个新增示例的完成标准

1. 示例使用当前用户文档支持的写法，包含明确的 `main() -> int64` 和可复核结果。
2. 至少通过一次 `conda run -n cylang python -m cyc.main run <file.cy>`。
3. 适合时再通过 `./cy build <file.cy>` 和构建产物执行。
4. 失败时保留最小自然写法，记录完整命令、错误输出和判断依据；不通过改写示例绕开编译器问题。
5. 涉及容器、class、引用、variant、异常或动态派发时，同时检查 copy/destroy/assignment/return/cleanup 路径。
6. 完成一批后同步更新本清单、[`examples/README.md`](README.md) 和 [`compiler-review.md`](../.codex/review/compiler-review.md)。
7. 运行 `conda run -n cylang python tools/verify_example_results.py` 核对 LLJIT，添加 `--build` 核对原生构建；已知问题仍单独记录与复现。
