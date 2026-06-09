---
title: 循环
summary: 使用 for 遍历 range(...)，并用 while 表达条件循环。
guideSection: 循环
code: basics/loops.cy
concepts:
  - for 可以遍历 range(...)。
  - while 适合未知次数循环。
  - 修改返回值可以直接观察 exit code 的变化。
---

## for 循环

`for i in range(1, 6):` 会依次产生 `1` 到 `5`。右侧示例把这些数字累加起来，所以第一段循环结束后 `total` 是 `15`。

`range` 还可以写成 `range(10)` 或 `range(0, 10, 2)`。三参数形式分别表示起点、终点和步长。

## while 循环

`while` 适合循环次数不完全由集合或 range 决定的场景。右侧示例中，`n` 每轮减一，直到条件 `n > 0` 不再成立。

```python
while n > 0:
    print("count", n)
    n = n - 1
```

## break 和 continue

`break` 用于提前跳出循环，`continue` 用于跳过本轮剩余语句并进入下一轮。它们在 Cy 中也参与静态控制流分析，因此会影响变量是否被认为已经安全赋值。
