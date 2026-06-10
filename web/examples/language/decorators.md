---
title: Decorator
summary: 认识 Cy 当前支持的内建 decorator，并理解它们改变声明语义的位置。
guideSection: Decorator
code: language/decorators.cy
concepts:
  - 当前 decorator 主要用于语言内建语义。
  - @overload 会把同名函数追加为候选。
  - @staticmethod 定义不绑定 self 的类方法。
---

## 内建 decorator

Cy 当前主要支持语言内建 decorator，例如 `@overload`、`@staticmethod`、`@const`。它们不是普通运行时函数调用，而是在语义分析阶段改变声明的绑定方式或调用方式。

未知 decorator 会被拒绝，而不是被静默忽略。这让声明的行为保持明确，也避免把拼写错误当成普通注解留下来。

## @overload

`@overload` 用于声明同名函数的多个候选。右侧的 `size` 同时支持 `int64` 和 `str`：

```cy
@overload
def size(value: int64) -> int64:
    return value
```

调用点会根据静态实参类型选择候选。没有匹配候选时，编译器会报错。

这一节只展示 `@overload` 的基本写法。普通 `def` 如何覆盖已有候选、`@overload from module import name` 如何合并导入候选，放在 [函数重载和重写](/learn/language/overload-resolution) 单独说明。

## @staticmethod

`@staticmethod` 定义不绑定 `self` 的类方法。右侧示例中，`Math.twice(10)` 直接通过类名调用，不需要先创建 `Math` 对象。

普通实例方法仍然放在 [类和值语义](/learn/language/classes) 中学习；如果方法来自继承关系，可以继续看 [继承](/learn/language/inheritance)。
