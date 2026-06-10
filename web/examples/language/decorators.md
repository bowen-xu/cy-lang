---
title: Decorator
summary: 使用内建 decorator 表达重载、静态方法和方法约束。
guideSection: Decorator
code: language/decorators.cy
concepts:
  - 当前主要支持语言内建 decorator。
  - @overload 用于声明同名重载函数。
  - @staticmethod 用于不绑定 self 的类方法。
---

## 内建 decorator

Cy 当前主要支持内建 decorator，例如 `@overload`、`@staticmethod`、`@const`。未知 decorator 会在语义阶段被拒绝，而不是被静默忽略。

## @overload

`@overload` 用于声明同名函数的多个候选。右侧的 `size` 同时支持 `int64` 和 `str`：

```cy
@overload
def size(value: int64) -> int64:
    return value
```

调用点会根据实参类型选择候选。没有匹配候选时，编译器会报错。

## @staticmethod

`@staticmethod` 定义不绑定 `self` 的类方法。右侧示例中，`Math.twice(10)` 直接通过类名调用，不需要先创建 `Math` 对象。
