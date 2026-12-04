# Cy 示例验证集

这些示例面向实际使用，按算法和设计模式拆分为可独立运行的 `.cy` 文件。每个程序都有 `main() -> int64`，可以直接执行：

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
| `algorithms/insertion_sort.cy` | 原地插入排序 | 发现列表下标写入触发编译器 abort，保留为 bug 复现 |
| `algorithms/sieve.cy` | 埃拉托斯特尼筛法 | 通过，返回 10 |
| `algorithms/knapsack.cy` | 一维 0/1 背包动态规划 | 通过，返回 7 |

### 设计模式

| 文件 | 内容 | 当前状态 |
| --- | --- | --- |
| `patterns/strategy.cy` | 函数值实现 Strategy | 通过，返回 29 |
| `patterns/factory.cy` | 分支工厂创建不同 class | 发现局部变量类型合并错误，保留为 bug 复现 |
| `patterns/adapter.cy` | FahrenheitAdapter 包装 CelsiusSensor | 通过，返回 68 |
| `patterns/state_machine.cy` | TrafficLight 状态转换 | 通过，返回 1 |

失败示例仍然保留在验证集里，因为它们代表用户会自然编写的程序形态。它们不通过改写 Cy 源码来规避，而是在编译器 review 记录中维护最小复现和诊断。

## 验证约定

- `PASS` 表示编译、链接和 LLJIT 执行完成。
- `BUG` 表示示例本身符合当前语言文档的写法，但编译器出现崩溃、错误诊断或错误的类型推断。
- 新增一批示例后，应逐文件运行 `conda run -n cylang python -m cyc.main run <file>`，并把结果写回本页和 `.codex/review/compiler-review.md`。
