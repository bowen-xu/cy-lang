---
title: 类和值语义
summary: 用 class 表达数据和方法，理解值语义与方法调用的基础形态。
guideSection: 类和值语义
code: language/classes.cy
concepts:
  - class 可以声明字段和方法。
  - __init__ 用于初始化对象。
  - 方法通过 self 访问和修改当前对象。
---

## class 表达数据和行为

Cy 的 `class` 同时描述对象的字段和方法。右侧的 `Counter` 有一个 `value: int64` 字段，并通过 `__init__` 初始化它。

```python
class Counter:
    value: int64

    def __init__(self, start: int64):
        self.value = start
```

`self` 表示当前对象。方法通过 `self.field` 读取或修改对象内部状态。

## 值语义

Cy 的类默认按值保存。局部对象离开作用域时会按 RAII 规则清理；传递引用时则需要显式使用 `ref[T]`、`cref[T]` 或 `vref[T]`。这种设计让所有权和借用关系在代码表面更清楚。

## 方法调用

`counter.inc()` 会把 `counter` 作为 receiver 调用 `inc`，方法内部执行 `self.value = self.value + 1`。运行示例会返回 `42`，说明对象状态已经被方法修改。
