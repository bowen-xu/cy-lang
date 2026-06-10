---
title: 完整示例：统计分数
summary: 组合类、列表、循环、函数和异常处理，写一个完整的小程序。
guideSection: 完整示例：统计分数
code: advanced/scorebook.cy
concepts:
  - class 负责保存聚合状态。
  - list 和 for 循环适合处理多条输入。
  - 异常让错误路径从普通计算路径中分离。
---

## 组合多个语言特性

这一节不引入新语法，而是把前面章节的内容组合起来。右侧程序定义 `ScoreBook` 保存总分和数量，再通过 `average(scores)` 计算平均值。

它同时使用了：

- class 字段和方法。
- `list[int64]`。
- `for` 循环。
- 函数调用和返回值。
- `try` / `except` 异常处理。

## 错误路径

`ScoreBook.add` 会拒绝负分：

```cy
if score < 0:
    raise ValueError("negative score")
```

调用方不用在每一步都返回特殊数字表示失败，而是让异常沿调用链传播到 `except ValueError`。

## 可修改实验

把 `scores` 改成 `[90, -1]`，再运行程序。你会看到程序进入异常分支并返回 `1`。这种修改很适合理解正常路径和错误路径的边界。
