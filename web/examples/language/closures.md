---
title: 闭包和 Lambda
summary: 在函数内部定义函数，或用 lambda 创建小型函数值。
guideSection: 闭包和 Lambda
code: language/closures.cy
concepts:
  - 局部函数可以读取外层变量。
  - lambda 适合表达很短的函数逻辑。
  - nonlocal 用于显式修改外层局部变量。
---

## 局部函数

函数内部可以继续定义函数。右侧的 `make_offset` 定义了局部函数 `apply`，它读取外层变量 `base`，然后把 `base` 加到参数 `x` 上。

默认情况下，闭包读取外层变量时按值捕获。也就是说，闭包拥有当时需要的值，而不是每次都重新查找某个全局名字。

## 函数值

`make_offset(10)` 返回的是一个可以调用的函数值。`add_ten(11)` 因此得到 `21`。

Cy 的函数值类型可以写成 `callable[[T1, T2], R]`，但简单示例中通常可以让编译器推断。

## Lambda

`lambda (x: int64): x * 2` 适合表达短小函数。它和局部函数一样可以被保存到变量中，然后通过普通调用语法执行。

右侧示例最后先调用 `add_ten(11)`，再把结果传给 `double`，返回 `42`。
