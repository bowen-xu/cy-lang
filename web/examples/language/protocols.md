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
  - slot identity 使用 closed ABI key；默认参数只影响调用点补参，不改变 vtable layout。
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

这个声明不是“空函数”。如果普通 direct call 找到的只有继承来的 `@interface + ...` declaration，而实际类型没有 concrete override/default implementation，编译器会报错。只有显式构造 `vref[Interface](value)` 进入动态边界时，软 interface 的缺失实现才会使用 trap slot；hard `Protocol` 的缺失实现仍会在 concrete 使用点报错。

裸 ellipsis 不会隐式声明 vtable slot：

```cy
class Drawable:
    def draw(self) -> int64: ...
```

上面的 `draw` 只是没有函数体的普通方法声明，不进入 `vref[Drawable]` surface。若要声明动态派发 slot，必须写 `@interface`。

带函数体的 `@interface` 是 default implementation：

```cy
class Named:
    @interface
    def name(self) -> str:
        return "<unnamed>"
```

它既能被普通 direct call 继承调用，也能作为 `vref[Named]` 的 slot fallback。hard `Protocol` 不能提供这种默认方法体；默认实现应该放在普通 class/interface base 中。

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

`@const` 也可以和 `@interface` 组合。const receiver 是 slot identity 的一部分，因此 `@const @interface def f(...)` 不会和 mutable `@interface def f(...)` 混成同一个 slot。

## Closed ABI 参数

`@interface` 中的类型注解是实际 ABI 类型。裸 class 注解表示 exact class storage，不表示“任意子类都能传入同一个 by-value slot”：

```cy
class Base:
    pass

class Derived(Base):
    pass

class Formatter:
    @interface
    def format(self, x: Base) -> str: ...
```

这里的 `x: Base` 要求 exact `Base` value。若调用点传入 `Derived`，编译器不会隐式做 slicing。想表达“接受任意 Base 派生对象”，应显式写动态边界：

```cy
class Formatter:
    @interface
    def format(self, x: vref[Base]) -> str: ...
```

或者在封闭集合已知时写 `variant[Base, Derived]`。`ref[Base]` / `cref[Base]` 表示显式 base view 借用，遵循普通引用和 base pointer adjustment 规则。

`@interface` 签名必须是 closed 的：value 参数必须有注解，返回值必须有注解，不能使用 method-level generic、`*args` / `**kwargs`，也不能让未绑定的 generic 或 associated type 泄漏进参数、返回、container、callable、variant 或 type object 内部。若需要一组不同 concrete ABI，使用泛型 interface target 或显式 overload。

默认参数允许出现在 `@interface` 签名里，但默认值必须能赋给对应 closed 参数类型。默认值不参与 slot identity，也不改变 vtable ABI；它只是调用点补参语义。actual 普通方法比 slot 多出的参数，如果都有 closed annotation 和默认值，也可以用这些默认值来满足 slot。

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

普通函数的返回注解也保持约束语义：

```cy
def make() -> Animal:
    return Dog()
```

这条普通路径的实际返回 ABI 可以是 `Dog`，`-> Animal` 只检查返回值满足 `Animal` 约束。相反，`@interface def make(self) -> Animal: ...` 的返回值是 exact `Animal` closed storage。如果要通过 interface 返回动态派生对象，应写 `vref[Animal]` 或封闭 `variant[...]`。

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

slot identity 使用结构化 closed ABI key，大致包含：

```text
(
    method_name,
    receiver_kind,        # mutable / const / static
    closed_param_types,
    closed_return_type,
    generic_or_associated_bindings
)
```

返回类型保留在 key 中用于 ABI 一致性检查，但 Cy 不允许只靠返回类型形成 overload。associated type binding 会按名称排序，所以 `Readable[Item = int64, Error = str]` 和同一组 binding 的不同书写顺序拥有相同 ABI identity。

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

wrapper 是按 slot 签名驱动生成的。actual method 本身可以是普通约束方法，甚至参数没有显式注解；填表时编译器会用 slot 的 closed ABI 去实例化这个 ordinary method template。这样一个普通泛方法可以同时满足多个 overload slots。

## Generic 和 associated type

interface target 必须 closed。泛型 interface 要在 `vref[...]` target 里绑定类型参数，或者由默认类型参数闭合：

```cy
class Consumer[T](Protocol):
    @interface
    def consume(self, x: T) -> NoneType: ...

def use(c: vref[Consumer[int64]]) -> NoneType:
    c.consume(41)
```

associated type 也是同一原则：

```cy
class Readable(Protocol):
    type Item

    @interface
    def get(self) -> Self.Item: ...
```

`vref[Readable]` 是 open target，除非 `Item` 有默认值。需要写成 `vref[Readable[Item = int64]]`，或让子接口/实现类用 `type Item = int64` 闭合 requirement。普通参数 `x: Readable[Item = int64]` 仍是静态约束，不会隐式变成 `vref[Readable[Item = int64]]`。

## module-level @interface

`@interface` 也可以修饰 module function。它表示这个函数使用 closed ABI 参数和返回检查，但不进入任何 instance vtable，也不是 FFI export marker：

```cy
@interface
def inc(x: int64) -> int64:
    return x + 1
```

module-level `@interface` function 必须有函数体，不能写 signature-only `...`。如果它逃逸为 runtime `callable[...]`，仍要满足当前稳定 callable ABI 边界；class value by-value callable 参数/返回、`ref[Class]` / `cref[Class]` class view callable 参数/返回目前不是稳定 wrapper ABI，通常应改用 `vref[...]` 或封闭 `variant[...]`。

## type[Interface]

`type[Interface]` 保存满足 interface target 的 actual class runtime type id：

```cy
class Factory(Protocol):
    @staticmethod
    @interface
    def version() -> int64: ...
```

若某个 `t: type[Factory]` 保存 `Tool`，`t.version()` 会按 runtime type id dispatch 到 `Tool.version`。`@staticmethod @interface + ...` 是 static requirement，不是 direct callable；actual type 必须提供 compatible staticmethod 或继承 compatible static default implementation。

`t()` 这种 interface type-object dynamic construction 也走 witness table。普通 `type[Interface]()` 返回当前调用点能表示的 concrete `variant[...]` cases；`vref[Interface](t(args))` 使用 owned-erased result 主线，可以把构造出的隐藏 actual 转成 `vref[Interface]`，再按 interface vtable 调用。
