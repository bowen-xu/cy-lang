---
title: 字面量
summary: 认识整数、浮点数、布尔值、字符串和三引号多行字符串。
guideSection: 字面量
code: basics/literals.cy
concepts:
  - 整数默认推断为 int64，浮点数默认推断为 float64。
  - 字符串是不可变 UTF-8 值，可以用 len(...) 获取字节长度。
  - True、False、None 是语言内建字面量。
---

## 默认字面量类型

Cy 的数字字面量有清晰的默认类型：整数默认是 `int64`，浮点数默认是 `float64`。你可以直接写十进制，也可以写十六进制、二进制或八进制整数：

```python
42
0x10
0b11
0o77
```

如果需要更窄或无符号的整数类型，应通过变量标注或参数签名明确写出，例如 `x: uint64 = 42`。

## 布尔值和字符串

布尔值写作 `True` 和 `False`。字符串是不可变的 `str`，按 UTF-8 保存。`len(s)` 当前返回字符串保存的字节长度，所以它适合解释底层存储；如果要表达 Unicode code point 或 grapheme，语言也提供专门的字符串 API。

右侧示例同时展示了普通字符串和三引号多行字符串。你可以修改 `message` 的内容，观察 `len(message)` 如何变化。

## None 的位置

`None` 表示“无值”。它可以作为空引用、无类型引用、虚引用的空值，也可以出现在 `optional[T]` 或 `variant[T, None]` 中。为了保持本节聚焦，`None` 的实际用法会放到 Variant 和引用章节再展开。
