# Class-as-Protocol 与 vref vtable 设计草案

> **已被新设计取代。** 当前实现和语言文档以
> [`interface-closed-abi-design.md`](interface-closed-abi-design.md) 与
> [`grammar.md`](grammar.md) 为准：普通 `...` 方法不再隐式声明 vtable
> slot，只有显式 `@interface + ...` 或带函数体的 `@interface` instance
> method 才进入 `vref[T]` 的 instance interface surface。

本文记录一个替代现有 `protocol` 关键字的设计方向：完全舍弃独立 `protocol` 声明，让 `class` 同时承担名义类型、对象布局和接口表面的定义。`vref[T]` 的动态派发仍以 `T` 的接口表面为准；`...` 方法用于声明 vtable slot。

这是一份设计草案，不表示当前实现已经采用该模型。

## 设计目标

- 删除 `protocol` 关键字，减少语言概念数量。
- 让 `class` 自然表达“可实例化对象”、“抽象基类”和“接口表面”。
- 保留当前 `vref[T]` 的核心优点：对象本体不携带 vptr，动态引用由 `object pointer + interface vtable pointer` 组成。
- 让 vtable layout 由 class interface surface 决定，而不是由单独 protocol AST 决定。
- 支持软接口和硬接口两种需求：
  - 软接口：提供 vtable slot，但不强制子类实现。
  - 硬接口：编译期强制实现所有 requirement。

## 基本语法

```python
class Named:
    def name(self) -> str: ...

class Speaker:
    def speak(self) -> str: ...

class NamedSpeaker(Named, Speaker):
    def title(self) -> str: ...
```

这里 `...` 方法表示“声明一个接口 slot，但没有函数体实现”。它会进入 `vref[Named]`、`vref[Speaker]` 或 `vref[NamedSpeaker]` 的 vtable 布局。

## Ellipsis 方法语义

`def f(...): ...` 不应被解释为普通空函数。更稳妥的语义是：

- 它声明一个 callable interface slot。
- 它没有 concrete implementation。
- 若某个运行时对象没有提供对应实现，但该 slot 被动态调用，调用会进入 compiler/runtime 生成的 trap stub。
- trap stub 的错误应明确说明：`unimplemented interface method T.f called through vref[T]`。

因此，ellipsis 方法不是“空函数”，而是“未实现 slot”。这对非 `None` 返回值尤其重要：

```python
class Named:
    def name(self) -> str: ...
```

如果把它当成空函数，`str` 返回值无法定义。即使返回类型是 `None`，也建议保持统一 trap 语义，避免把缺失实现静默吞掉。未来如果需要 no-op 默认实现，应显式写普通函数体：

```python
class Notifier:
    def notify(self):
        pass
```

## 软接口

普通 class 中的 ellipsis 方法默认是软接口 slot：

```python
class Drawable:
    def draw(self): ...

class Button(Drawable):
    pass
```

`Button` 不实现 `draw` 仍然可以通过编译。构造 `vref[Drawable](button)` 也允许成功；但调用 `draw` 时会进入 trap stub。

这适合表达“这个 vref surface 有这个 slot，但实现可以稍后补齐或由运行时路径决定”的场景。

## 硬接口：内建 Protocol marker

引入内建类 `Protocol`，用于把 class 标记为严格接口：

```python
class Named(Protocol):
    def name(self) -> str: ...

class User(Named):
    def name(self) -> str:
        return "cy"

class Bad(Named):
    pass  # 允许：Bad 继续保持 abstract，直到被具体实例化或要求 concrete 时才报错
```

`Protocol` 的规则：

- 直接或间接继承 `Protocol` 的 class 是 hard protocol class。
- hard protocol class 只能声明 ellipsis 方法、associated type、以及其它 hard protocol base。
- hard protocol class 不允许声明实例字段。
- hard protocol class 不允许声明普通 concrete method body。
- 继承 hard protocol class 的 class 可以继续保持 abstract，不要求在该 class 定义处立刻补齐所有 requirement。
- 如果一个 class 仍包含来自 hard protocol 的未实现 requirement，则它不能被当作 concrete class 使用；实例化、作为具体 runtime actual type 构造 `vref[...]`，或其它需要 concrete object 的位置应编译期报错。
- 一旦某个 class 被具体实例化，它必须实现所有 hard protocol requirement。

这让 `Protocol` 只承担“编译期严格检查”的角色，而不是引入新的声明语法。

## 类型注解与 vref storage

interface-only class 可以用于普通类型注解，但普通类型注解仍保持 Cy 的约束语义，不等价于 `vref[Interface]` storage。

```python
class Named:
    def name(self) -> str: ...

class User(Named):
    def name(self) -> str:
        return "cy"

def greet(x: Named) -> str:
    return x.name()
```

这里 `x: Named` 表示静态约束：实参类型必须满足 `Named` 的接口/继承表面。它包括 `Named` 的继承类，也可按后续规则扩展到结构化满足者。普通直接调用仍应走静态解析/monomorphization，不隐式装箱成 `vref[Named]`。

需要 runtime dynamic dispatch 或长期保存接口引用时，必须显式写 `vref[Named]`：

```python
def dyn_name(x: vref[Named]) -> str:
    return x.name()
```

因此，`class` 统一 interface surface 后，仍保留两种边界：

- `T` 注解：静态约束，编译期选择具体类型。
- `vref[T]` 注解：runtime interface reference，通过 vtable dispatch。

## vref 表面与 slot 来源

`vref[T]` 的可见方法集合由 `T` 的 interface surface 决定。该 surface 包括：

- `T` 自己声明的普通方法。
- `T` 自己声明的 ellipsis 方法。
- `T` 的 nominal base class 的可见方法。
- `T` 的 interface-only base 的可见方法。

对于 `vref[T]`：

- 调用点先在 `T` 的 surface 上做静态 overload resolution。
- 选中的 interface method 决定 vtable slot index 和 wrapper ABI。
- 实际对象类型再为这个 slot 查找最匹配的 concrete implementation。
- 如果找不到 concrete implementation，slot 指向 trap stub。

## vtable layout

建议 vtable 继续采用当前方向：

```text
vref[T] = {
    obj: i8*,
    vtable: *VTable[T, Actual]
}

VTable = {
    slots: i8**,
    slot_count: i64,
    actual_type_id: i64
}
```

其中 `actual_type_id` 用于：

- `type(vref_value)`
- `isinstance(vref_value, Target)`
- `ref[T].unsafe_cast(vref_value)`
- match class pattern
- 多名义基类场景下的 base pointer adjustment

vtable global 仍建议是 per actual class + per target surface：

```text
__cy_vtable_Dog_as_Speaker
__cy_vtable_Entry_as_NamedSpeaker
```

### Slot 顺序

slot 顺序必须稳定。建议规则：

1. 对目标 class `T` 做 class linearization。
2. 按线性化顺序收集 base surface。
3. 每个 class 内按源码声明顺序收集可进入 vtable 的方法。
4. 同名函数按现有 overload/override 机制处理。
5. 同名同签名 override 占用继承来的 slot，不新增 slot。
6. 同名不同签名 overload 是不同 slot，但仍必须遵守 `@overload` 标记规则。
7. 派生 class 新增方法追加在已有 slot 之后。
8. 多继承中出现同名函数时，按继承顺序排列候选，再交给重载/重写规则判定；不引入另一套 protocol 专用冲突规则。

接口类中的同名函数重载也必须使用 `@overload` 标记：

```python
class Parser:
    def parse(self, text: str) -> int64: ...

    @overload
    def parse(self, bytes: list[uint8]) -> int64: ...
```

示例：

```python
class Named:
    def name(self) -> str: ...

class Speaker:
    def speak(self) -> str: ...

class NamedSpeaker(Named, Speaker):
    def title(self) -> str: ...
```

`vref[NamedSpeaker]` 的建议 slot 顺序：

```text
0: Named.name(self) -> str
1: Speaker.speak(self) -> str
2: NamedSpeaker.title(self) -> str
```

如果 `Actual` 缺少 `title`，则 slot 2 指向 `unimplemented NamedSpeaker.title` trap stub。

### Layout 计算输入

计算 `vref[Target](actual)` 的 vtable 时，编译器需要两个类型：

- `Target`：`vref[...]` 注解中的目标 class/interface surface。
- `Actual`：被装箱对象的实际静态 class；如果来源是 `ref[Actual]`，使用 ref inner type。

输出是一个全局 vtable：

```text
__cy_vtable_{Actual}_as_{Target}
```

其内容是：

```text
VTable {
    slots = &__cy_vtable_{Actual}_as_{Target}_slots[0],
    slot_count = len(TargetSurface.slots),
    actual_type_id = type_id(Actual),
}
```

`slots[i]` 的 ABI 由 `TargetSurface.slots[i]` 决定，而不是由 `Actual` 的实现函数决定。这样调用点只需要知道 `Target` 的 slot index 和 wrapper type。

### Target surface 计算

`TargetSurface` 是 `Target` 作为 vref 目标时暴露的 interface method list。建议用如下流程计算：

1. 计算 `Target` 的继承线性化，base 在前，派生类在后，直接 base 按源码从左到右。
2. 遍历线性化结果中的每个 class。
3. 读取该 class 自己声明的 vtable-eligible methods。
4. 按现有 overload/override 规则把 method 合并进 surface。
5. 最终 surface 中每个 entry 对应一个稳定 slot index。

vtable-eligible methods：

- 包括普通 instance method。
- 包括 ellipsis instance method。
- 不包括 `__init__` / `__del__`。
- `@staticmethod` 默认不进入 instance vtable，除非未来单独定义 static dispatch table。
- `@const` 不独立产生 slot；它是 method candidate 的 receiver constness 属性，仍参与同名 overload set。

### Slot key

每个 slot 应有稳定 key，用于判断 override 还是 overload。建议 key 至少包含：

```text
SlotKey {
    source_name,
    receiver_kind,
    value_param_types,
    return_type,
    constness,
    associated_type_bindings_if_any,
}
```

说明：

- `source_name` 使用用户源码方法名，不使用 mangled symbol name。
- `self` 不作为普通 value param，但 receiver kind / constness 要进入 key。
- 参数类型在当前 `Target` surface 下解析并规范化；associated type 必须先替换成 runtime surface 绑定。
- 返回类型进入 key，可以避免两个同名同参但返回 ABI 不同的方法被误认为同一 slot。
- 如果语言层长期禁止只按返回类型 overload，那么这类冲突仍应在 overload resolution 阶段报错；key 中保留 return type 是 ABI 防线。

### Surface 合并规则

将 method 加入 `TargetSurface` 时：

1. 若没有同名 method，追加为新 slot。
2. 若同名且同签名，按现有 override 规则处理，占用原 slot。
3. 若同名但签名不同，要求新声明带 `@overload`，追加为新 overload slot。
4. 若未带 `@overload` 却引入同名不同签名，按现有函数定义规则处理：覆盖或报错由当前 overload/overwrite 语义决定，不能为 vtable 单独开后门。
5. 多个 base 贡献同名同签名 slot 时，按继承顺序先形成候选，再交给现有 override 规则；如果存在二义性，要求派生类显式 override。
6. 派生类的 ellipsis method 可以 override base 的 ellipsis method，仍表示“该 slot 继续未实现”。
7. 派生类的 concrete method override base ellipsis method，表示该 slot 有默认/具体实现。

示例：

```python
class A:
    def f(self, x: int64) -> int64: ...

class B:
    def f(self, x: int64) -> int64:
        return 1

class C(A, B):
    pass
```

`C` 的 `f(int64) -> int64` slot 来源按继承顺序先看到 `A.f`，再看到 `B.f`。由于二者同名同签名，`B.f` 可按 override 规则成为该 slot 的实现候选；如果现有多继承规则认为该形态二义，则 `C` 必须显式 override。

接口类中的 overload 也必须显式标记：

```python
class Reader:
    def read(self, key: int64) -> str: ...

    @overload
    def read(self, key: str) -> str: ...
```

这会生成两个 slot，调用点选择哪个 slot 由 `vref[Reader]` 上的静态 overload resolution 决定。

### Actual implementation 填表

有了 `TargetSurface.slots` 后，`__cy_vtable_{Actual}_as_{Target}` 的每个 slot 独立填充：

1. 取 `TargetSlot[i]` 的 method name 和 ABI signature。
2. 在 `Actual` 的继承线性化中查找同名 method overload set，base 在前、派生在后，最终使用现有“最新匹配”/override 规则。
3. 只接受 ABI 兼容的实现：
   - 参数类型必须可按 slot ABI 接收。
   - 返回类型必须可赋给 slot 返回类型，且 LLVM ABI 可安全 coercion。
   - 缺省参数可以由 wrapper 补齐。
4. 如果找到 concrete implementation，slot 指向 wrapper。
5. 如果只找到 ellipsis declaration，或者完全找不到实现，slot 指向 unimplemented trap stub。
6. 如果 `Target` 是 hard protocol surface，且 `Actual` 仍有未实现 hard requirement，则不生成可用 vtable，直接在需要 concrete actual type 的位置报错。

wrapper 的职责：

- 接收 erased `obj: i8*`。
- 根据 `Actual` 和实现 owner class 调整 receiver pointer。
- bitcast 到实现函数需要的 self pointer type。
- 按 slot ABI 转换参数。
- 补齐实现函数的默认参数。
- 调用实际函数。
- 将返回值转换回 slot ABI。

如果实现来自 `Target` 或某个 base 的普通默认方法，wrapper 仍按同一规则生成；receiver pointer 调整到该默认方法所属 base subobject。

### Trap slot 填充

缺失实现不应在 vtable 中留下 null slot。每个缺失 slot 都应填入 ABI 完整的 trap stub：

```text
slots[i] = bitcast(__cy_unimplemented_{Actual}_as_{Target}_{slot_key})
```

trap stub 的函数签名与 `TargetSlot[i]` wrapper signature 完全一致。它不返回正常值；body 为：

```text
call cy_panic_unimplemented_method(target_name, method_name, actual_type_id)
unreachable
```

这样动态调用无需额外判断 slot 是否为空，调用成本和普通 vref dispatch 一致。

### Associated type 与 constrained surface

如果 `Target` 含 associated type 且 associated type 出现在 method ABI 中，必须先得到具体 surface key：

```python
class Readable:
    type Item
    def get(self) -> Self.Item: ...

def read_i64(x: vref[Readable[Item = int64]]) -> int64:
    return x.get()
```

这里 `TargetSurface` 不是裸 `Readable`，而是 `Readable[Item = int64]`：

```text
SurfaceKey = Readable__Item_int64
Slot 0 = get(self) -> int64
VTable = __cy_vtable_IntBox_as_Readable__Item_int64
```

规则：

- associated type 不出现在任何 slot ABI 中时，可以不具体化。
- associated type 出现在 slot ABI 中时，必须来自 default 或显式 binding。
- class 的 actual associated type binding 必须与 constrained surface 匹配。
- 同一个 class 可以为不同 constrained surface 生成不同 vtable。

### 指针调整

由于多名义基类和 interface-only base 共存，vtable slot wrapper 不能假设 `obj` 一定是完整 object 的首地址对应实现 owner。

建议约定：

- `vref[Target](actual)` 中保存的 `obj` 是 `Actual` 完整对象地址。
- 每个 slot wrapper 根据 implementation owner class 计算 receiver pointer。
- 如果实现属于非首名义基类，wrapper 执行 base offset adjustment。
- interface-only class 不占 layout，因此它本身不产生 object pointer offset。
- `actual_type_id` 保持完整 `Actual` 类型 id，不因 pointer adjustment 改成 base type id。

这与当前 `type(vref_value)` 返回 runtime actual class 的语义一致，也让 `unsafe_cast` 可以基于完整 actual type id 再调整到目标 base pointer。

### 缓存与一致性

编译器应缓存以下中间结果：

- `ClassSurfaceKey(Target, associated_bindings)` -> `TargetSurface`
- `(Actual, TargetSurfaceKey)` -> vtable global
- `(Actual, implementation_owner, SlotKey)` -> wrapper function
- `SlotKey` -> unimplemented trap stub

任何 pass 中只要看到同一个 `(Actual, TargetSurfaceKey)`，都应复用同一个 vtable global，保证 pointer identity 和 IR 体积稳定。

## 普通方法、默认实现与 ellipsis 的关系

普通方法体是默认实现：

```python
class Scored:
    def score(self) -> int64:
        return 0
```

如果实际 class 没有 override，`vref[Scored]` 的 `score` slot 可以指向 `Scored.score`。这和 ellipsis 方法不同：

```python
class Scored:
    def score(self) -> int64: ...
```

这里没有默认实现。缺失 override 时 slot 指向 trap stub。

## Layout 规则

为了保留当前 protocol“不占对象布局”的优点，建议区分 storage class 和 interface-only class。

### Interface-only class

满足以下条件的 class 是 interface-only class：

- 没有实例字段。
- 没有需要对象状态的 constructor/destructor。
- 只包含 ellipsis 方法，或 hard protocol 允许的 associated type 声明。
- base 也都是 interface-only，或显式 `Protocol` marker。

interface-only class 不占 object storage layout，只贡献 interface surface 和 vtable slots。

### Storage class

如果 class 有字段、concrete lifecycle、或普通方法依赖对象 layout，则它是 storage class。它参与名义继承 layout。

storage class 也可以声明 ellipsis 方法：

```python
class Widget:
    x: int64

    def draw(self): ...

    def id(self) -> int64:
        return self.x
```

这里 `Widget` 是有状态抽象基类：它参与 layout，同时 `draw` 贡献一个可 override 的 vtable slot。

## 构造 vref 的检查策略

软接口场景：

```python
class Drawable:
    def draw(self): ...

class Button(Drawable):
    pass

b = Button()
d: vref[Drawable] = vref[Drawable](b)  # 允许
d.draw()                              # runtime trap
```

普通 soft ellipsis class 可以实例化。即使它是 interface-only class、没有字段或 constructor，只要不是 hard protocol class，也可以作为零状态值实例化；其缺失 ellipsis slot 只在通过 `vref` 动态调用时 trap。

硬接口场景：

```python
class Drawable(Protocol):
    def draw(self): ...

class Button(Drawable):
    pass  # 允许继续保持 abstract

Button()  # 编译期错误：Button has unimplemented hard protocol requirement Drawable.draw
```

这样 `vref` 构造本身不需要承载过多 policy。policy 主要由目标 class 是否是 hard protocol，以及 actual class 是否仍 abstract 决定。

## Trap stub ABI

每个未实现 slot 可以指向一个按 interface method ABI 生成的 wrapper/stub：

```text
__cy_unimplemented_{Target}_{method}_{signature}
```

stub 参数和返回类型必须与 interface slot 完全一致，保证 vtable slots 是 ABI homogeneous by slot。stub body：

1. 可读取 method name、target name、actual type id。
2. 调用 runtime panic/trap。
3. 对非 `void` 返回类型，trap 后插入 `unreachable`，不需要构造 dummy return value。

在 LLVM IR 中，这类函数可以 `call cy_panic_unimplemented_method(...)` 后 `unreachable`。如果当前 runtime 只有 `abort()` 风格 trap，也可以先复用统一 panic 函数。

## Associated type

如果保留 associated type 能力，建议仍允许 class 内声明：

```python
class Readable(Protocol):
    type Item

    def get(self) -> Self.Item: ...

class IntBox(Readable):
    type Item = int64

    def get(self) -> int64:
        return 1
```

规则沿用当前实现中的关键限制：

- associated type 出现在 vtable method ABI 中时，必须在 runtime surface 上具体化。
- 如果 `Readable` 没有 `Item` default，则不能直接作为 runtime vref target。
- 需要写 `Readable[Item = int64]` 或给 `Item` 默认值。

示例：

```python
def read(x: vref[Readable[Item = int64]]) -> int64:
    return x.get()
```

对应 vtable key 应继续包含 associated type binding：

```text
__cy_vtable_IntBox_as_Readable__Item_int64
```

## 与当前实现的迁移关系

当前实现已有：

- `HirProtocol`
- `HirProtocolMethod`
- `HirAssociatedTypeDecl`
- protocol inheritance
- protocol default method
- protocol runtime key
- `vref[Protocol]` dynamic dispatch
- per actual/target vtable generation
- wrapper-based erased dispatch

迁移到 class-as-protocol 后，建议分阶段做：

1. Parser 支持 ellipsis function body，形成 `HirFunction` 上的 `is_ellipsis_body` 标记。
2. 引入内建 `Protocol` class symbol。
3. 将 `HirProtocol` 语义逐步折叠到 `HirClass`：
   - protocol methods 变成 ellipsis class methods。
   - protocol associated types 变成 class associated type declarations。
   - protocol inheritance 变成 class inheritance / interface-only class inheritance。
4. vref interface collection 从 “class or protocol” 双入口改成统一 class surface collection。
5. 为 ellipsis slot 生成 unimplemented trap stub。
6. 保留兼容期：旧 `protocol` 可以先报 deprecation warning，最后删除。

## 已定规则

1. hard protocol class 不允许拥有默认方法。默认方法用普通 class 表达，`Protocol` 只做 strict requirement marker。

2. 允许继承 hard protocol 的 class 继续保持 abstract。缺失 requirement 不在 class 定义处报错；当它被实例化、被当作 concrete actual type 使用，或其它位置要求 concrete object 时再报错。

3. interface-only class 可以用于普通值类型注解，但 storage/参数语义不等价于 `vref[Interface]`。普通类型注解是静态约束语义，约束包含继承类；需要 runtime dynamic dispatch 时必须显式写 `vref[Interface]`。

4. 普通 `class A: def f(...): ...` 可以实例化。它是 soft interface class；缺失实现只在对应 `vref` slot 被调用时 trap。

5. 多继承冲突按照现有重载/重写机制判定，按继承顺序排列和处理。接口类中的同名函数重载也必须用 `@overload` 标记。

## 结论

`class` 统一 protocol surface 是自然的方向，但 ellipsis 方法不应是空函数。更合理的模型是：

- ellipsis 方法声明 vtable slot。
- 软接口允许缺失实现，缺失 slot 调用 trap。
- `Protocol` marker 把软接口升级为硬编译期 contract。
- 继承 hard protocol 的 class 可以继续保持 abstract；需要 concrete object 时必须补齐实现。
- 普通 class/interface-only class 注解是静态约束，不隐式变成 `vref` storage。
- interface-only class 不占 object layout，只贡献 vtable surface。
- storage class 可以同时拥有字段、默认方法和 ellipsis virtual slots。

这样能保留当前 `vref` 设计的优势，同时减少一个顶层语言关键字，并让接口、抽象基类和动态派发表面统一在 class 机制下。
