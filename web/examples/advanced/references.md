---
title: 引用
summary: 区分 ref、cref、uref、vref，以及引用类型和 A | B / variant 组合时的含义。
guideSection: 引用
code: advanced/references.cy
concepts:
  - ref[T] 是可空、可重新绑定、可写的非拥有引用。
  - cref[T] 是只读借用，参数处会自动绑定 addressable lvalue。
  - uref 是类型擦除地址句柄，恢复类型必须显式 unsafe_cast。
  - vref[T] 是 ptr + 针对 T 的 vtable，用于显式动态派发。
  - 参数中的 ref[A | B] 是引用参数约束；引用 tagged storage 时写 ref[variant[A, B]]。
---

## ref 是显式可变引用

`ref[T]` 表示一个可为空、可重新绑定的非拥有引用。它不拷贝对象，也不负责对象生命周期。读取或写入引用目标时，用 `()` 解引用：

```cy
x() = x() + 1
```

右侧示例中的 `bump` 接收 `ref[int64]`，并把引用指向的整数加一。调用处必须显式写 `ref(value)`，这样读代码时可以清楚看到这里发生了可写借用。

`ref[T]` 还支持空值和重新绑定：

```cy
p: ref[int64] = None
p = ref(value)
```

空引用解引用会进入运行时 trap；它不是“默认零值”。

## cref 是只读借用

`cref[T]` 是只读引用，不可为空，也不可重新绑定。作为参数时，调用者通常不用写 `cref(value)`；编译器会把 addressable lvalue 自动绑定成只读借用：

```cy
def read_only(x: cref[int64]) -> int64:
    return x + 1

read_only(value)
```

`cref` 在普通读表达式中会自动解引用，所以 `x + 1` 等价于读取 `x()` 后再加一。通过 `cref` 不能写字段、下标或解引用目标，也不能调用非 `@const` 的可变方法。

## uref 是类型擦除句柄

`uref` 只保存地址，不保存静态类型，也没有 vtable。`ref[T]` 可以安全擦除成 `uref`，但从 `uref` 恢复成 `ref[T]` 必须显式写 unsafe cast：

```cy
erased: uref = ref(value)
restored: ref[int64] = ref[int64].unsafe_cast(erased)
```

这一步不会从 `uref` 里检查真实类型。它适合 runtime、allocator、FFI 或非常底层的类型擦除场景，不适合普通业务代码。

## vref 是显式动态引用

`vref[T]` 保存对象指针和针对 `T` 的 vtable。对象本体不携带 vptr，只有构造 `vref[T](obj)` 时才选择接口表面：

```cy
def dynamic_speak(x: vref[Animal]) -> int64:
    return x.speak()

dynamic_speak(vref[Animal](dog))
```

`vref[T]` 可以为空、可以重新绑定、也不拥有目标对象。它只能调用 `T` 表面声明的方法；即使实际对象是 `Dog`，`vref[Animal]` 也不会暴露 `Dog` 独有字段。

## 和 A | B / variant 组合

`A | B` 的含义仍由位置决定。函数参数中的 `A | B` 是静态联合约束，不是 tagged storage。因此：

```cy
def borrowed_choice(x: ref[Dog] | ref[Cat]) -> int64:
    return x.speak()
```

这个函数可以直接接收 `ref(dog)` 或 `ref(cat)`；普通直接调用会按实参类型特化，`x` 本身不是运行时 tagged value。

`ref[A | B]` 也出现在函数参数表面时，里面的 `A | B` 仍是参数约束的一部分；它表示“这个引用参数可以匹配指向 A 或 B 的引用”。如果你真正需要“一个引用，指向一块已经 tagged 的 storage”，要显式写：

```cy
def inspect_slot(slot: ref[variant[Dog, Cat]]):
    pass

stored: variant[Dog, Cat] = Dog(2)
inspect_slot(ref(stored))
```

这里 `slot` 指向的是同一个 `variant[Dog, Cat]` 存储位置；tag 属于被引用的 storage，而不是函数参数自己在 `ref[Dog]` 和 `ref[Cat]` 之间静态选择。

同理，`variant[ref[Dog], ref[Cat]]` 是“tagged value 里保存某种引用”；`ref[variant[Dog, Cat]]` 是“一个引用，指向 tagged storage”。这两个类型不等价。

## 生命周期责任

引用不会延长普通局部变量生命周期。把引用保存到更长生命周期的位置时，程序员要保证目标仍然有效。Cy 选择把这件事写在类型表面，而不是隐式复制对象。
