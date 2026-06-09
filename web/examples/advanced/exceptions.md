---
title: 异常
summary: 使用 raise、try 和 except 处理运行时错误路径。
guideSection: 异常
code: advanced/exceptions.cy
concepts:
  - raise 用于抛出异常。
  - try/except 可以捕获特定异常。
  - 错误路径也应返回明确 exit code。
---

## raise

`raise` 用于报告异常路径。右侧的 `checked_div` 在除数为零时抛出 `ValueError("divide by zero")`，而不是返回一个看起来像正常结果的数值。

```python
if b == 0:
    raise ValueError("divide by zero")
```

异常对象会沿调用链传播，直到被匹配的 `except` 捕获，或者成为未捕获异常。

## try / except

`try` 包裹可能失败的代码，`except ValueError as err` 捕获指定类型的异常。`err.message` 保存了异常信息。

右侧示例捕获异常后打印 message，并返回 `0`。你可以把 `checked_div(42, 0)` 改成 `checked_div(42, 6)`，观察程序如何走正常返回路径。

## 清理语义

Cy 的异常处理要和 RAII 配合：离开作用域时，该清理的局部对象仍然会被清理。也就是说，异常不是绕过生命周期规则的捷径。
