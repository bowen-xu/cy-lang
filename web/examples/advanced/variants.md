---
title: Variant 和 Optional
summary: 用显式 tagged storage 保存多种可能类型，并用 isinstance 缩小当前分支。
guideSection: Variant 和 Optional
code: advanced/variants.cy
concepts:
  - 变量存储上下文中的 A | B 等价于 variant[A, B]。
  - 函数参数中的 A | B 是静态联合约束，不是 tagged storage。
  - optional[T] 是 variant[T, None] 的语法糖。
  - 引用 tagged storage 时写 ref[variant[A, B]]，不要把它和 ref[A] | ref[B] 混淆。
---

## A | B 在哪里出现很重要

Cy 中 `A | B` 有两种语义，取决于它出现的位置。

在变量、字段、返回值、容器元素等需要真实保存数据的地方，`A | B` 表示 tagged storage，也就是 `variant[A, B]`。右侧示例中的数组元素类型是 `int64 | float64`，所以每个元素都带有当前实际类型的 tag。

## 函数参数中的联合是约束

函数形式参数里的 `A | B` 是静态联合约束，不表示 tagged storage。右侧的 `same_numeric_kind(value: int64 | float64)` 会按调用点特化：传入 `7` 时，函数体看到的是具体的 `int64`。

如果函数真的要接收一个运行时 tagged value，应显式写 `variant[A, B]` 或 `optional[T]`。

## 嵌套位置也按上下文解释

`A | B` 不会因为出现在复杂类型里就自动失去上下文。存储位置会递归把内部 union 固定成 variant：

```cy
items: list[A | B]              # list[variant[A, B]]
pair: tuple[A, int64] | tuple[B, int64]
```

参数位置仍是约束表面：

```cy
def use_ref(x: ref[A] | ref[B]):
    pass
```

如果需要引用一块 tagged storage，直接写出 `variant` 最清楚：

```cy
def mutate_slot(x: ref[variant[A, B]]):
    ...
```

这和 `variant[ref[A], ref[B]]` 不是同一件事：前者是引用到 tagged storage，后者是 tagged storage 里保存某种引用。

## optional

`optional[T]` 是 `variant[T, None]` 的语法糖。右侧的 `score(value: optional[int64] = None)` 可以接收 `int64`，也可以接收缺省的 `None`。

`isinstance(value, NoneType)` 和 `isinstance(value, int64)` 用于判断当前 active member。这个规则让“可能没有值”的情况直接进入类型系统，而不是靠特殊数字或空字符串表示。
