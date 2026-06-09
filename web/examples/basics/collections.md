---
title: 集合类型
summary: 使用 list、tuple、dict、set 和 array 组织多值数据。
guideSection: 集合类型
code: basics/collections.cy
concepts:
  - list[T] 是动态列表，array[T, N] 是定长数组。
  - tuple 可以保存不同类型的固定长度值。
  - dict 和 set 支持 membership 检查与遍历。
---

## 什么时候用哪种集合

Cy 的集合类型覆盖了几种常见数据形态：

- `list[T]` 是动态列表，长度可以增长，适合顺序数据。
- `tuple[T1, T2, ...]` 是固定长度组合，可以保存不同类型。
- `dict[K, V]` 是键值表，适合按 key 查找。
- `set[T]` 是不重复集合，适合 membership 检查。
- `array[T, N]` 是编译期长度固定的数组，适合结构化、固定大小的数据。

## 字面量和上下文

`[1, 2, 3]` 这样的列表字面量会根据上下文确定最终类型。右侧示例写成 `values: list[int64] = [1, 2, 3]`，是为了让读者一眼看到存储类型。

集合字面量也有一个重要规则：`{}` 是空字典，不是空集合。空集合要写成 `set[int64]()` 这类显式构造。

## membership 检查

`in` 和 `not in` 可以用于列表、字典、集合等容器。对 `dict` 来说，`key in table` 检查的是 key 是否存在，而不是 value 是否存在。

你可以在右侧示例中修改列表、字典或集合的内容，观察 `total` 和打印输出如何变化。
