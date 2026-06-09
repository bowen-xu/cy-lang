---
title: Protocol 和 vref
summary: 了解结构化接口约束，以及显式动态引用 vref[T] 的使用方式。
guideSection: Protocol 和 vref
code: language/protocols.cy
concepts:
  - protocol 描述一组结构化方法要求。
  - 满足 protocol 的 class 不一定需要名义继承它。
  - vref[T] 是非拥有的动态引用，方法调用通过 T 的接口表面派发。
---

## 结构化接口

`protocol` 描述一组方法要求。一个 class 只要提供兼容的方法，就可以满足这个 protocol；它不一定要名义继承 protocol。

右侧的 `Speaker` 要求实现：

```python
def speak(self) -> str
```

`Dog` 提供了同名、同返回类型的方法，因此它满足 `Speaker`。

## 参数中的 protocol

`def say(speaker: Speaker) -> int64:` 表示 `speaker` 必须满足 `Speaker` 的接口。调用 `say(dog)` 时，编译器会检查 `Dog` 是否提供所需方法。

这种写法比无类型鸭子参数更明确：读者不用进入函数体才知道它需要什么能力。

## vref 的位置

`vref[T]` 是显式动态引用，内部保存对象指针和针对 `T` 的 vtable。它适合需要运行时动态派发的边界。普通 protocol 参数可以让编译器自动处理满足接口的 class value；当你想把一个对象长期以接口引用形式保存时，再显式写 `vref[ProtocolName]`。
