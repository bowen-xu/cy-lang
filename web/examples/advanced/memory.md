---
title: 内存和底层构造
summary: 了解 new、del 和显式 owning allocation 的基本形态。
guideSection: 内存和底层构造
code: advanced/memory.cy
concepts:
  - 常规代码优先使用值语义、局部变量和容器。
  - new 创建 owning allocation，使用后需要明确释放。
  - del 用于释放显式拥有的 allocation。
---

## 常规代码优先值语义

大多数 Cy 代码不需要手写底层内存管理。局部变量、class value、容器和 RAII 清理已经覆盖了普通业务代码的主要需求。

## new 和 del

当确实需要显式拥有堆上对象时，可以使用 `new`。右侧示例创建 `Box(42)`，通过 `pointer()` 解引用读取字段，然后用 `del pointer` 释放。

```cy
pointer = new Box(42)
value = pointer().value
del pointer
```

## 使用边界

`alloc`、`dealloc` 和 placement `new` 更偏 runtime、FFI 或资源管理实验。使用显式内存管理时，要保证每条 owning allocation 都有对应释放路径。
