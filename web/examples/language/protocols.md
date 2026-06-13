---
title: Protocol 和 vref
summary: 了解 @interface、Protocol marker、普通约束注解，以及 vref[T] 的 vtable 派发方式。
guideSection: Protocol 和 vref
code: language/protocols.cy
concepts:
  - 普通函数和普通方法的类型注解是约束，调用时按实际类型特化。
  - @interface 声明 closed ABI 成员；只有 instance @interface 成员进入 vref vtable。
  - ellipsis 本身不声明 vtable slot；@interface + ellipsis 才是 signature-only interface requirement。
  - Protocol marker 把 interface requirement 升级为编译期强制检查。
  - 普通 T 注解是静态约束，vref[T] 才是动态引用 storage。
---

## @interface 和 closed ABI

Cy 的普通函数和普通方法默认都是约束函数模板。参数和返回注解用于检查调用是否满足约束，实际 ABI 由调用点和函数体推断决定。

`@interface` 显式切换到 closed ABI 语义：被修饰方法的参数和返回注解是实际 ABI 类型，不再是约束。只有 instance `@interface` 成员会进入 `vref[T]` 的 vtable surface。

```cy
class Speaker(Protocol):
    @interface
    def speak(self) -> str: ...
```

这里的 `@interface + ...` 是 signature-only interface requirement。它声明一个 closed ABI slot，但不定义新的函数体。实际实现来自具体 class 上同名兼容方法。

裸 ellipsis 不会隐式声明 vtable slot：

```cy
class Drawable:
    def draw(self) -> int64: ...
```

上面的 `draw` 只是没有函数体的普通方法声明，不进入 `vref[Drawable]` surface。若要声明动态派发 slot，必须写 `@interface`。

## 软接口与硬接口

普通 class 可以声明软 interface slot：

```cy
class Drawable:
    @interface
    def draw(self) -> int64: ...
```

缺少实现时仍可构造 `vref[Drawable](button)`，slot 会指向 trap stub；真正调用 `draw` 时才报运行时错误。

`class Speaker(Protocol)` 把 requirement 升级为硬接口。`Protocol` 是内建 marker，不是新的声明语法：

```cy
class Speaker(Protocol):
    @interface
    def speak(self) -> str: ...
```

hard Protocol class 的规则更严格：

- 只能声明 `@interface ...` requirement 等接口内容。
- 不能声明实例字段。
- 不能提供默认方法体。
- 继承它的 class 可以继续保持 abstract。
- 当某个 class 被实例化、`new`、placement new，或作为 `vref[...]` 的实际 runtime 类型时，必须已经实现所有 hard requirement。

`@staticmethod` 可以和 `@interface` 组合。这表示 closed static interface member，用于静态 requirement 和 ABI 检查，但不进入 instance `vref` vtable。

## 参数中的接口

`def say(speaker: Speaker) -> int64:` 是普通类型约束语义。调用 `say(dog)` 时，实参仍是 `Dog` 值，编译器为这个实际类型生成静态特化，函数体中的 `speaker.speak()` 直接解析到 `Dog.speak`。

这种写法不等价于把值装箱成 `vref[Speaker]`，也不会隐式改变 storage。

```cy
def say(x: Speaker) -> int64:
    return len(x.speak())

def say_dyn(x: vref[Speaker]) -> int64:
    return len(x.speak())
```

`Speaker` 注解约束“这个值必须满足 Speaker”。`vref[Speaker]` 则明确要求一个动态接口引用。

## vtable layout

`vref[T]` 是显式动态引用，内部保存对象指针和针对 `T` 的 vtable。对象本体不携带 vptr。

```text
vref[T] = {
    object_pointer,
    vtable_pointer_for_T
}
```

`vref[T]` 的 slot 顺序只由 `T` 的 instance `@interface` surface 决定。普通方法不直接进入 vtable；`@staticmethod @interface` 也不进入 instance vtable。

slot 计算按继承顺序稳定合并。遇到同名方法时，复用普通 overload/override 机制判定：子类 compatible 方法覆盖父类 slot，不兼容签名形成 overload slot。接口类里同名 overload 也需要显式使用 `@overload`。

构造 `vref[Target](actual)` 时，编译器为这对类型生成一张表：

```text
VTable[Target, Actual] = [
    wrapper_or_trap_for_slot_0,
    wrapper_or_trap_for_slot_1,
    ...
]
```

每个 slot 会寻找 `Actual` 上兼容的 concrete method：

- 找到实现时，slot 指向 wrapper，负责把 erased object pointer 转回实际 receiver 并调用 concrete method。
- 找不到实现且 target 是软 interface 时，slot 指向 trap stub。
- hard Protocol requirement 缺失时，`Actual` 不能作为 concrete runtime 类型使用，因此不会生成可用 vtable。
