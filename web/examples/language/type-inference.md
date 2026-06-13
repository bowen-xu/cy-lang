---
title: 类型推断
summary: 理解 Cy 如何从初始化表达式和调用点推断类型，以及什么时候需要显式标注。
guideSection: 类型推断
code: language/type-inference.cy
concepts:
  - 类型推断发生在编译期，推断结果会参与后续静态检查。
  - 不写参数类型的函数是模板函数，会按调用点实参类型特化。
  - A | B 在函数参数中是静态约束，在存储位置中是 tagged variant。
---

## 编译期推断，不是动态类型

Cy 会在编译期推断表达式、变量和函数调用的类型。推断的目的不是把类型检查推迟到运行时，而是让局部代码少写重复类型，同时仍然保持静态检查。

右侧示例里的 `count = 21` 会被推断为 `int64`，`label = add("Cy", " Lang")` 会被推断为 `str`。这些类型在编译阶段已经确定，后续赋值、运算和函数调用都会按这个结果检查。

因此，类型推断更像“编译器帮你补全明显的类型”，而不是“变量可以随时变成任意类型”。如果你只是想了解变量声明的基本写法，可以先看 [基本类型和变量](/learn/basics/variables)。

## 第一次写入决定局部存储

没有显式标注的局部变量通常从初始化表达式得到类型：

```cy
count = 21          # int64
name = "Cy"         # str
ok = count > 0      # bool
```

一旦局部存储类型确定，后续赋值必须能放进同一个类型表面。需要让存储位置拥有明确类型时，可以写显式标注：

```cy
total: int64 = 0
```

显式标注不是注释，它会约束后续赋值和使用方式。右侧示例中的 `explicit_total: int64` 就是把计算结果固定为 `int64` 存储。

## 字面量也会看上下文

字面量本身通常有默认类型：整数默认走 `int64`，浮点数默认走 `float64`，字符串是 `str`，比较表达式是 `bool`。但当字面量出现在一个明确的类型上下文中时，编译器会用上下文来确定最终存储类型。

容器字面量尤其依赖上下文。非空列表可以从元素得到候选类型；空列表没有元素，只能从声明处、参数处或赋值目标处获得类型：

```cy
values = [1, 2, 3]          # 可以从元素推断
empty: list[int64] = []     # 空列表需要上下文
```

这也是 `grammar.md` 中 `ilist[T]` 的实际含义：`[ ... ]` 这类初始化列表不是一个长期独立的运行时类型，它会被目标上下文落到 `list[T]`、`array[T, N]` 等具体类型上。

## 函数默认像模板

没有参数类型标注的函数会像模板一样工作。`twice(value)` 和 `add(a, b)` 没有写参数类型；编译器会根据调用点实参类型生成具体版本。

这也是 Cy “类型注解 = 约束”的核心规则：无注解表示纯鸭子类型，有注解表示调用者必须满足对应约束。

```cy
def add(a, b):
    return a + b

def add_i64(a: int64, b: int64) -> int64:
    return a + b
```

`add` 只要求 `a` 和 `b` 在当前调用点支持 `+`。`add_i64` 则要求参数兼容 `int64`，返回值也必须是 `int64`。

这和 [函数和多返回值](/learn/language/functions) 中的普通函数规则一致。需要在签名里表达“输入和输出必须共享同一类型”时，再使用 [显式泛型](/learn/language/generics)。

## A | B 的含义取决于位置

`A | B` 是类型推断里最容易误解的地方。它的含义由语法位置决定。

在函数参数中，`A | B` 是静态联合约束：调用者可以传 `A`，也可以传 `B`。普通直接调用会按实参类型特化，函数体看到的是某个具体类型，不是运行时 tagged value。

```cy
def numeric_score(value: int64 | float64) -> int64:
    if isinstance(value, int64):
        return value
    return 1
```

在变量、字段、返回值、容器元素等存储类型位置中，`A | B` 表示真正的 tagged storage，等价于 `variant[A, B]`。右侧示例中的 `stored: int64 | str` 可以保存 `int64`，也可以保存 `str`，因此读取时通常要用 `isinstance` 判断当前 active member。

这条规则和 [Variant 和 Optional](/learn/advanced/variants) 强相关。读到这里时，只要先记住一句话：参数里的 `A | B` 是约束，存储位置里的 `A | B` 是 variant。

复杂类型也遵守同一条边界。`list[A | B]` 出现在变量、字段或返回值里时，是 `list[variant[A, B]]`；`ref[A] | ref[B]` 出现在函数参数里时，是“接受两种引用形态”的静态约束。若要传入“指向 tagged storage 的引用”，应显式写 `ref[variant[A, B]]`，让读者知道被引用的位置本身有 runtime tag。

## isinstance 会暴露推断结果

`isinstance(expr, T)` 会根据表达式的类型表面做判断。对编译期已经确定的普通类型，判断可以静态消解；对 `variant[...]`、`optional[...]` 或存储位置上的 `A | B`，判断会读取当前 active member。

右侧示例里，`numeric_score(3.5)` 调用的是参数约束版本，函数体在这个调用点面对的是 `float64`。而 `stored: int64 | str` 是 tagged storage，所以后面需要用 `isinstance(stored, int64)` 和 `isinstance(stored, str)` 判断当前保存的实际类型。

这和 [反射](/learn/language/reflection) 章节里的 `type(...)`、`isinstance(...)` 是同一组机制：类型信息可以被查询，但 Cy 仍然尽量让普通路径保持静态、可检查。

## 不自动合流成 variant

Cy 不会因为不同分支写入了不同类型，就自动推断出 `variant`。这是语言级设计，不是临时限制。

```cy
if cond:
    value = 1
else:
    value = "one"      # 不要依赖这种写法自动变成 int64 | str
```

如果同一个存储位置确实需要保存多种实际类型，要在第一次写入处或分支之前把类型表面写出来：

```cy
if cond:
    value: int64 | str = 1
else:
    value = "one"
```

显式类型让编译器知道这里需要 tagged storage，后续赋值才会按这个存储表面自动装箱。

## 空字面量需要上下文

推断依赖上下文。空列表 `[]` 本身没有元素，编译器无法仅凭字面量知道它应该是 `list[int64]`、`list[str]` 还是别的类型，所以要写出存储类型：

```cy
numbers: list[int64] = []
```

同理，空字典 `{}`、空 set、复杂嵌套容器和需要长期保存的数据，也应该优先写清楚类型。非空容器字面量通常能从元素推断，但公共接口和复杂存储仍建议显式标注，方便读者和错误诊断。

## 什么时候应该主动标注

局部临时变量可以依赖推断；接口边界更适合显式标注。经验上，下面这些位置应该主动写类型：

- 函数参数和返回类型，尤其是作为公开 API 时。
- 类字段、模块级变量和会跨较长作用域保存的变量。
- 空容器、嵌套容器和需要明确元素类型的容器。
- 需要保存多种实际类型的 storage，例如 `variant[...]`、`optional[...]` 或 `A | B`。
- 希望把错误固定在声明处，而不是等到后续调用才暴露时。

如果你继续阅读后面的章节，可以把这节当作一张地图：普通推断对应 [函数和多返回值](/learn/language/functions)，类型关系更明确时看 [显式泛型](/learn/language/generics)，运行时多种可能类型看 [Variant 和 Optional](/learn/advanced/variants)，同名候选选择看 [函数重载和重写](/learn/language/overload-resolution)。
