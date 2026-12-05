# Cy 示例验证集

这些示例面向实际使用，按算法、数据结构和设计模式拆分为可独立运行的 `.cy` 文件。每个程序都有 `main() -> int64`，可以直接执行：

后续待补充的算法、数据结构和设计模式见 [示例覆盖待实现清单](coverage-roadmap.md)。

```bash
./cy run examples/algorithms/knapsack.cy
```

返回值就是算法结果；需要观察中间过程时，可以在示例中加入 `print(...)`。

## 当前目录

### 算法

| 文件 | 内容 | 当前状态 |
| --- | --- | --- |
| `algorithms/gcd.cy` | 欧几里得算法 | 发现编译器段错误，保留为 bug 复现 |
| `algorithms/binary_search.cy` | 有序列表二分查找 | 发现列表参数/循环组合诊断错误，保留为 bug 复现 |
| `algorithms/insertion_sort.cy` | 原地插入排序 | 列表名称解析失败；缩减的下标写入例子触发 abort |
| `algorithms/sieve.cy` | 埃拉托斯特尼筛法 | 通过，返回 10 |
| `algorithms/knapsack.cy` | 一维 0/1 背包动态规划 | 通过，返回 7 |
| `algorithms/factorial_recursive.cy` | 递归阶乘 | 通过，返回 720 |
| `algorithms/fibonacci_iterative.cy` | 迭代 Fibonacci | 通过，返回 55 |
| `algorithms/prefix_sum.cy` | 列表前缀和 | 通过，返回 2740 |
| `algorithms/coin_change.cy` | 最少硬币数动态规划 | 通过，返回 2 |
| `algorithms/floyd_warshall.cy` | Floyd-Warshall 全源最短路 | 通过，返回 4 |
| `algorithms/graph_bfs.cy` | 邻接矩阵 BFS | 发现 `queue` 列表路径诊断错误，保留为 bug 复现 |
| `algorithms/linear_search.cy` | 线性查找 | 通过，返回 2 |
| `algorithms/count_frequency.cy` | dict 频次统计 | 通过，返回 321 |
| `algorithms/quick_sort.cy` | 原地快速排序 | 发现 LLVM codegen 的临时变量丢失，保留为 bug 复现 |
| `algorithms/dfs.cy` | 递归深度优先搜索 | 通过，使用 `ref[list[bool]]` 共享 visited，返回 4 |
| `algorithms/dijkstra.cy` | 邻接矩阵 Dijkstra | 通过，返回 4 |
| `algorithms/topological_sort.cy` | Kahn 拓扑排序 | 发现队列列表路径诊断错误，保留为 bug 复现 |
| `algorithms/union_find.cy` | 并查集 | 发现 class 列表状态触发 zero-cost EH 边界拒绝，保留为 bug 复现 |
| `algorithms/lcs.cy` | 最长公共子序列 | 发现 LLVM IR dominance 错误，保留为 bug 复现 |
| `algorithms/lis.cy` | 最长递增子序列 | 通过，返回 4 |
| `algorithms/rod_cutting.cy` | 钢条切割动态规划 | 通过，返回 22 |
| `algorithms/edit_distance.cy` | 编辑距离动态规划 | 发现 LLVM IR dominance 错误，保留为 bug 复现 |
| `algorithms/activity_selection.cy` | 活动选择贪心算法 | 通过，返回 4 |
| `algorithms/subset_sum.cy` | 子集和回溯 | 通过，返回 1 |
| `algorithms/n_queens.cy` | N 皇后回溯 | 通过，返回 1 |
| `algorithms/bellman_ford.cy` | Bellman-Ford 负权最短路 | 发现 LLVM IR dominance 错误，保留为 bug 复现 |
| `algorithms/prim.cy` | Prim 最小生成树 | 通过，返回 4 |
| `algorithms/bipartite.cy` | 二分图染色 | 发现队列列表路径诊断错误，保留为 bug 复现 |
| `algorithms/merge_sort.cy` | 归并排序 | 通过，返回 12345 |
| `algorithms/counting_sort.cy` | 计数排序 | 通过，返回 11234 |
| `algorithms/modular_power.cy` | 模快速幂 | 运行超时，保留为 bug 复现 |
| `algorithms/prime_factors.cy` | 素因数分解 | 变量除数路径触发段错误，保留为 bug 复现 |
| `algorithms/kmp.cy` | KMP 字节串查找 | 通过，返回 10 |
| `algorithms/rabin_karp.cy` | Rabin–Karp 字节串查找 | 布尔短路失效导致越界 abort，保留为 bug 复现 |
| `algorithms/byte_palindrome.cy` | 字节回文检测 | 通过，返回 1 |
| `algorithms/run_length_encoding.cy` | 字节 RLE | 布尔短路失效导致越界 abort，保留为 bug 复现 |
| `algorithms/segment_intersection.cy` | 线段相交 | 通过，返回 1 |
| `algorithms/heap_sort.cy` | 堆排序 | 通过，返回 12345 |
| `algorithms/radix_sort.cy` | 基数排序 | 嵌套下标解析失败，保留为 bug 复现 |
| `algorithms/kruskal.cy` | Kruskal 最小生成树 | 通过，返回 4 |
| `algorithms/strong_components.cy` | Kosaraju 强连通分量 | 列表名称解析失败，保留为 bug 复现 |
| `algorithms/matrix_chain.cy` | 矩阵链乘动态规划 | 通过，返回 18000 |
| `algorithms/permutations.cy` | 排列生成 | 通过，返回 61332 |
| `algorithms/huffman_cost.cy` | Huffman 合并成本 | 布尔短路失效导致越界 abort，保留为 bug 复现 |
| `algorithms/sudoku.cy` | 4×4 Sudoku 求解和完整解验证 | 通过，返回 1 |
| `algorithms/convex_hull.cy` | 单调链凸包 | 布尔短路失效导致越界 abort，保留为 bug 复现 |
| `algorithms/merge_sort_edges.cy` | 归并排序空输入和重复值 | 通过，返回 1 |
| `algorithms/merge_stability.cy` | 归并稳定性 | 通过，返回 1 |
| `algorithms/counting_sort_edges.cy` | 计数排序空输入和范围边界 | 通过，返回 1 |
| `algorithms/dfs_iterative.cy` | 显式栈 DFS | 列表名称解析失败，保留为 bug 复现 |
| `algorithms/codepoint_palindrome.cy` | Unicode 码点回文 | 通过，返回 1 |
| `algorithms/segment_intersection_edges.cy` | 共线与端点相交边界 | 通过，返回 1 |
| `algorithms/quick_sort_ref.cy` | 引用语义快速排序及空/重复值 | 临时变量的 LLVM codegen 失败，保留为 bug 复现 |
| `algorithms/dijkstra_priority_queue.cy` | 优先队列 Dijkstra | 队列 class 触发 EH 边界拒绝 |
| `algorithms/topological_cycle.cy` | 拓扑排序环检测 | 被导入的队列名称诊断阻塞 |
| `algorithms/edit_distance_string.cy` | 字节串编辑距离 | LLVM IR dominance 错误，保留为 bug 复现 |
| `algorithms/huffman_tree.cy` | Huffman 编码树与码字输出 | 列表名称解析失败，保留为 bug 复现 |
| `algorithms/sudoku9.cy` | 9×9 Sudoku 求解和完整解验证 | 通过，返回 1 |

### 数据结构

| 文件 | 内容 | 当前状态 |
| --- | --- | --- |
| `data_structures/stack.cy` | 固定容量栈 | class 列表状态触发 zero-cost EH 边界拒绝 |
| `data_structures/queue.cy` | 固定容量队列 | class 列表状态触发 zero-cost EH 边界拒绝 |
| `data_structures/circular_queue.cy` | 循环队列 | class 列表状态触发 zero-cost EH 边界拒绝 |
| `data_structures/min_heap.cy` | 最小堆 | 下标 lowering 失败，保留为问题复现 |
| `data_structures/binary_tree_traversal.cy` | 二叉树中序遍历 | 递归方法返回类型推断错误，保留为问题复现 |
| `data_structures/singly_linked_list.cy` | 单向链表和手动释放 | 通过，返回 6 |
| `data_structures/doubly_linked_list.cy` | 双向链表 | 链式引用访问的 native IR load 失败，保留为问题复现 |
| `data_structures/bst.cy` | 二叉搜索树查找 | 通过，返回 1 |
| `data_structures/adjacency_list.cy` | 图邻接表 | class 列表状态触发 EH 边界拒绝 |
| `data_structures/sparse_matrix.cy` | 稀疏矩阵行乘向量 | class 列表状态触发 EH 边界拒绝 |
| `data_structures/trie.cy` | Trie 前缀树 | class 列表状态触发 EH 边界拒绝 |
| `data_structures/deque.cy` | 双端队列 | class 列表状态触发 EH 边界拒绝 |
| `data_structures/avl_tree.cy` | AVL 插入与旋转 | 链式引用访问的 native IR load 失败 |
| `data_structures/priority_queue.cy` | 优先队列 | class 列表状态触发 EH 边界拒绝 |
| `data_structures/lru_cache.cy` | LRU 缓存 | class 列表状态触发 EH 边界拒绝 |
| `data_structures/immutable_snapshot.cy` | 值语义快照 | class 列表状态触发 EH 边界拒绝 |
| `data_structures/copy_on_write.cy` | Copy-on-write 容器 | native IR GEP 缺少 pointee 类型，保留为问题复现 |
| `data_structures/bst_mutation.cy` | BST 插入、删除与清理 | 链式引用访问的 native IR load 失败 |
| `data_structures/list_value_lifecycle.cy` | 列表返回、复制与赋值隔离 | 通过，返回 1 |
| `data_structures/linked_list_lifecycle.cy` | 链表引用、返回和析构计数 | 链式引用访问的 native IR load 失败 |
| `data_structures/exception_cleanup.cy` | 异常展开时析构 | 通过，返回 1 |
| `data_structures/container_lifecycle.cy` | 含列表 class 的复制和析构 | 析构函数触发 zero-cost EH 边界拒绝 |
| `data_structures/iterator_mutation_probe.cy` | 迭代期间追加的观察 | 当前 LLJIT 和原生构建均返回 203；语义待设计，不作为保证 |

### 设计模式

| 文件 | 内容 | 当前状态 |
| --- | --- | --- |
| `patterns/strategy.cy` | 函数值实现 Strategy | 通过，返回 29 |
| `patterns/factory.cy` | 分支工厂创建不同 class | 发现局部变量类型合并错误，保留为 bug 复现 |
| `patterns/adapter.cy` | FahrenheitAdapter 包装 CelsiusSensor | 通过，返回 68 |
| `patterns/state_machine.cy` | TrafficLight 状态转换 | 通过，返回 1 |
| `patterns/closure_factory.cy` | 闭包工厂 | 通过，返回 22 |
| `patterns/template_method.cy` | Template Method 与 `vref` hooks | 通过，返回 28 |
| `patterns/dynamic_dispatch.cy` | `vref` interface 动态派发 | 通过，返回 33 |
| `patterns/builder.cy` | Builder 链式构造 | 通过，返回 220 |
| `patterns/null_object.cy` | Null Object 配合 `vref` | 通过，返回 195 |
| `patterns/repository.cy` | dict 封装 Repository | 发现动态字典访问触发 zero-cost EH 边界拒绝，保留为 bug 复现 |
| `patterns/visitor.cy` | Visitor + `vref` 双重派发 | 通过，返回 25 |
| `patterns/decorator.cy` | 闭包 Decorator | 通过，返回 23 |
| `patterns/memento.cy` | 状态保存与恢复 | 通过，返回 4 |
| `patterns/facade.cy` | Checkout 协调库存和支付 | 通过，返回 13 |
| `patterns/bridge.cy` | Shape 与 Renderer 分离 | 通过，返回 23 |
| `patterns/proxy.cy` | 访问控制 Proxy | 通过，返回 24 |
| `patterns/chain_of_responsibility.cy` | 责任链校验 | 通过，返回 7 |
| `patterns/observer.cy` | 订阅者列表与通知 | 通过，返回 77 |
| `patterns/command.cy` | 可撤销 Command | 引用字段解引用被解析为方法，保留为问题复现 |
| `patterns/prototype.cy` | 含列表对象的 Prototype 克隆 | 返回类型触发 zero-cost EH 边界拒绝，保留为问题复现 |
| `patterns/factory_method.cy` | Factory Method | 字段转 `vref` 生成无效 LLVM IR，保留为 bug 复现 |
| `patterns/composite.cy` | Composite 对象树 | 通过，返回 12 |
| `patterns/interpreter.cy` | 表达式 Interpreter | 通过，返回 6 |
| `patterns/mediator.cy` | Dialog Mediator | 通过，返回 30 |
| `patterns/flyweight.cy` | 共享 Style Flyweight | 通过，返回 9 |
| `patterns/iterator.cy` | 自定义 Iterator 协议 | 通过，返回 10 |
| `patterns/dependency_injection.cy` | 构造注入税务策略 | 通过，返回 45 |
| `patterns/pipeline.cy` | 两阶段数据处理 | 通过，返回 14 |
| `patterns/mvc.cy` | Counter MVC | 通过，返回 20 |
| `patterns/event_bus.cy` | 事件总线 | 通过，返回 7 |
| `patterns/transaction.cy` | 事务回滚 | 引用字段解引用误解析，保留为问题复现 |
| `patterns/object_pool.cy` | 固定容量对象池 | class 列表状态触发 EH 边界拒绝，保留为问题复现 |
| `patterns/abstract_factory.cy` | Abstract Factory | 字段转 `vref` 生成无效 LLVM IR，保留为 bug 复现 |
| `patterns/layered_decorator.cy` | 多层 Decorator 与异常传播 | 通过，返回 23 |
| `patterns/ttl_cache.cy` | 注入逻辑时钟的 TTL 缓存 | 通过，返回 1 |
| `patterns/caching_proxy.cy` | 缓存 Proxy | 通过，返回 1 |
| `patterns/object_pool_lifecycle.cy` | 对象池借还与资源析构 | 可空引用返回被误判，保留为 bug 复现 |
| `patterns/command_replay.cy` | Command 撤销与重放 | 被导入的引用字段解引用问题阻塞 |
| `patterns/singleton.cy` | 显式生命周期的 Singleton | 通过，返回 42 |

失败示例仍然保留在验证集里，因为它们代表用户会自然编写的程序形态。它们不通过改写 Cy 源码来规避，而是在编译器 review 记录中维护最小复现和诊断。

## 验证约定

- `PASS` 表示编译、链接和 LLJIT 执行完成。
- `BUG` 表示示例本身符合当前语言文档的写法，但编译器出现崩溃、错误诊断或错误的类型推断。
- 新增一批示例后，应逐文件运行 `conda run -n cylang python -m cyc.main run <file>`，并把结果写回本页和 `.codex/review/compiler-review.md`。
- 运行 `conda run -n cylang python tools/verify_example_results.py` 核对 LLJIT 返回值；添加 `--build` 可构建并运行原生可执行文件。两种模式都检查索引完整性，并将已知问题与观察项计入未核对预期值的数量。默认 LLJIT 每例 20 秒、原生构建每阶段 60 秒，可用 `--timeout` 调整。
