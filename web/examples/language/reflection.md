---
title: 反射
summary: 使用 type(...)、isinstance(...) 和 hasattr(...) 做类型相关判断。
guideSection: 反射
code: language/reflection.cy
concepts:
  - type(expr) 返回表达式的类型对象。
  - isinstance(expr, T) 判断值是否兼容某个类型。
  - hasattr(expr, "name") 查询静态可见成员。
---

## isinstance

`isinstance(value, T)` 判断一个值是否兼容类型 `T`。对类来说，子类实例兼容父类；对 `variant` 这类运行时 tagged storage，它会读取当前 tag 再判断 active member。

右侧示例中，`Child` 继承 `Base`，所以 `isinstance(child, Base)` 为真。

## type

`type(expr)` 返回表达式的类型对象。对静态类型明确的表达式，这通常会在编译期消解；对某些运行时 tagged 值，则可能根据当前实际成员返回类型对象。

示例里的 `left` 和 `right` 都是 `int64`，因此 `type(left) == type(right)` 为真。

## hasattr

`hasattr(value, "name")` 查询类型表面是否提供某个字段或方法。它不是随意扫描对象内部，而是基于编译器已知的静态表面做判断。对 `vref[T]` 来说，可见成员由注解中的 `T` 决定。
