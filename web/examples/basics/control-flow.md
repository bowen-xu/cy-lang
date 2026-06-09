---
title: 控制流
summary: 使用 if、elif、else 表达分支逻辑，并通过函数返回字符串。
guideSection: 控制流
code: basics/control-flow.cy
concepts:
  - Cy 的条件分支写法接近 Python。
  - 函数可以返回 str 等内建类型。
  - 缩进决定代码块范围，行尾不需要分号。
---

## 条件分支

Cy 的 `if / elif / else` 写法接近 Python。条件表达式必须产生布尔意义明确的结果，分支体由缩进确定。

右侧示例把分数转换成等级：

```python
if score >= 90:
    return "A"
elif score >= 60:
    return "pass"
else:
    return "fail"
```

这类函数很适合展示 Cy 的基本风格：代码读起来像脚本语言，但函数签名和返回类型会被编译器检查。

## 返回值让分支更清晰

每个分支都直接 `return`，可以避免在函数里维护一个临时变量。对于初学者来说，这种写法更容易确认“每条路径都会返回一个 `str`”。

你可以把 `main` 里的 `classify(87)` 改成 `classify(95)` 或 `classify(40)`，观察打印结果。
