---
title: Type Alias 和类型对象
summary: 给复杂类型起别名，并在需要时使用 type(expr) 进行类型对象判断。
guideSection: Type Alias 和类型对象
code: language/type-alias.cy
concepts:
  - 类型别名可以让复杂签名更短、更稳定。
  - 别名本身不创建新的运行时类型。
  - type(expr) 可用于类型对象相关的反射场景。
---

## 类型别名

类型别名适合给复杂类型起一个更能表达业务含义的名字。右侧示例把 `int64` 命名为 `Score`，再把 `dict[str, Score]` 命名为 `NameToScore`。

```cy
Score = int64
NameToScore = dict[str, Score]
```

`NameToScore` 让函数签名更聚焦：读者能直接看出这是“名字到分数”的映射。

## 别名不是新类型

`Score` 只是 `int64` 的别名，不会创建一个新的运行时类型。它的价值是让签名和局部变量标注更清楚。

## 类型对象

`type(expr)` 返回类型对象。普通业务代码通常不需要显式操作类型对象，但在反射、调试或类型分派场景中，它可以表达“这两个值是否拥有同一类型”。
