---
title: 运算符重载
summary: 通过特殊方法定义自定义类型的 +、== 等运算行为。
guideSection: 运算符重载
code: language/operators.cy
concepts:
  - __add__ 对应 + 运算符。
  - 比较运算符应返回 bool。
  - 运算符重载复用普通方法解析规则。
---

## 特殊方法定义运算行为

Cy 用特殊方法把运算符映射到普通方法调用。右侧示例里的 `Vec.__add__` 对应 `+`：

```cy
def __add__(self, other: Vec) -> Vec:
    return Vec(self.x + other.x, self.y + other.y)
```

因此 `left + right` 会创建一个新的 `Vec`，而不是让编译器猜测两个对象应该如何相加。

## 比较运算符

`__eq__(self, other: Vec) -> bool` 对应 `==`，返回值必须能作为 `bool` 使用。其它比较方法还包括 `__lt__`、`__le__`、`__gt__`、`__ge__` 等。

## 仍然是静态解析

运算符重载复用普通方法解析规则。也就是说，能不能调用、参数是否匹配、返回值是否合理，都会在编译阶段检查。右侧示例中，如果你把 `Vec(13, 29)` 改成别的值，`if total == ...` 就会走不同分支。

如果同一个特殊方法需要多个候选，也可以使用普通 method 的重载规则；具体的 `def` 替换和 `@overload` 追加语义见 [函数重载和重写](/learn/language/overload-resolution)。
