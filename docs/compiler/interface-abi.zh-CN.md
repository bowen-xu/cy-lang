> **语言 / Language**: [English](interface-abi.md) · **简体中文**

# `@interface` 与 closed ABI vtable 设计草案

本文是一份设计草案，目标是解决 Cy 的两个核心目标之间的张力：

- 普通类型注解保持约束语义，接近 Python 鸭子类型和 C++ template。
- `vref[T]` 需要稳定、有限、可提前布局的 vtable ABI。

结论是引入编译期 decorator `@interface`，用于显式进入 closed ABI mode。普通函数和普通方法继续是约束函数模板；只有显式 `@interface` 声明，以及 override 既有 interface slot 的方法参与 `vref` 的 vtable surface。`...` 本身不隐式声明 interface slot。

## 设计目标

- 保留“普通类型注解是约束”的语言哲学。
- 让 `vref[T]` 的 slot layout 不依赖任意调用点和全程序实例化结果。
- 让 `@interface` 显式表达“声明 vtable slot / closed ABI instance”。
- 允许 concrete class 用普通泛函数方法实现 interface slot，只有在 `vref[Interface](actual)` 或静态调用需要时才实例化。
- 明确 `@interface` 和 `Protocol`、`@overload`、`@const`、`@staticmethod` 的关系。
- 让错误发生在清晰的边界：open signature 不能进入 vtable；hard Protocol 缺失实现不能作为 concrete actual type。

## 已定案

- closed ABI marker 采用 `@interface`。
- 普通函数的参数和返回注解都是约束语义。
- 普通函数的实际返回 ABI 由函数体内返回表达式的推断类型决定，返回注解只做约束检查。
- `@interface` 修饰的参数和返回类型是 closed interface ABI，不是约束。
- `@interface` 可以和 `@staticmethod` 配合；这会声明 closed static interface member，但不进入 instance `vref` vtable。
- `@interface` 不允许修饰泛函数；被修饰的函数签名必须 closed。

## 核心模型

Cy 中同一段类型注解可以处在两种模式下。

### 约束模式

默认模式。普通函数和普通方法的参数注解是约束：

```python
def say(x: Speaker) -> int64:
    return len(x.speak())
```

这里 `x: Speaker` 表示实参必须满足 `Speaker` 约束。它可以是 `Speaker` 的子类，也可以在未来扩展为结构化满足者。`say` 不是一个固定 ABI 函数，而是约束函数模板。调用 `say(Dog("cy"))` 时，编译器生成类似 `say__Dog(x: Dog)` 的 concrete instance，函数体中的 `x.speak()` 静态解析到 `Dog.speak`。

普通方法同理：

```python
class Cat:
    def format(self, x):
        return str(x)
```

`Cat.format` 是方法模板。它可以在普通调用 `cat.format(1)` 时实例化，也可以在构造某个 vtable wrapper 时按 interface slot 签名实例化。

### Closed ABI mode

`@interface` 显式进入 closed ABI mode：

```python
class Formatter:
    @interface
    def format(self, x: Base) -> str:
        return "base"
```

在 `@interface` 方法中，参数和返回类型注解不再是约束，而是固定 storage ABI。`x: Base` 表示 slot ABI 中的参数就是 `Base` 的 closed storage/view 语义，不表示“任意 `Derived(Base)` 都可直接传入同一个 by-value 参数”。

如果需要动态接受任意 `Base` 派生对象，必须显式写动态边界：

```python
class Formatter:
    @interface
    def format(self, x: vref[Base]) -> str:
        return x.to_str()
```

调用者也必须显式构造：

```python
fmt.format(vref[Base](derived))
```

## 术语

- **约束签名**：普通 `def` 的签名。类型注解用于检查和推导调用点实例，不直接决定唯一 ABI。
- **interface ABI 签名**：`@interface` 声明的签名。类型注解在该处被解释为 closed ABI。
- **closed signature**：所有用户可见参数和返回值都有确定 storage ABI 的签名。隐藏异常状态、erased receiver pointer 等 compiler ABI 不计入用户签名。
- **open signature**：包含无注解参数、`*args` / `**kwargs`、未绑定泛型参数、未绑定 associated type、约束 union、或其它只能在调用点才能确定 ABI 的签名。
- **interface member**：由 `@interface` 声明的 closed ABI 成员，可以是 instance member 或 static member。
- **interface slot**：由 instance interface member 形成的 vtable entry。
- **witness/vtable instance**：针对 `(Actual, TargetSurface)` 生成的 vtable，例如 `__cy_vtable_Cat_as_Speaker`。

## `@interface` 语法

`@interface` 是语言内建 decorator，不是运行时 decorator。

```python
class Speaker(Protocol):
    @interface
    def speak(self) -> str: ...
```

`@interface` 有两种形式。

第一种是 signature-only declaration：

```python
class Speaker(Protocol):
    @interface
    def speak(self) -> str: ...
```

这里的 `...` 表示“不要定义新函数体”。该声明只建立一个 closed ABI interface member / requirement。若它是 instance method，则形成 instance vtable slot；它的实现来自 actual class 上同名普通方法模板在该 slot 签名下的实例化，或来自继承到的 default implementation。换句话说，`@interface + ...` 是实例化已有函数的规格，不是定义一个新的可执行函数。

普通 direct call 也遵守这一点：如果实际对象类型没有提供 concrete override，`obj.method()` 不能把继承来的 `@interface + ...` declaration 当作可执行函数调用，应在语义阶段报错。只有显式 `vref[Interface](obj).method()` 进入动态边界时，soft interface 缺失实现才会走 unimplemented trap slot；hard Protocol 缺失实现仍在具体化边界报错。

第二种是 default implementation：

```python
class Named:
    @interface
    def name(self) -> str:
        return "<unnamed>"
```

这里没有使用 `...`，所以它同时定义一个 closed ABI 方法实现，并把该 signature 放入 interface surface。actual class 没有 override 时，vtable slot 可以指向这个 default implementation 的 wrapper。

建议规则：

- `@interface` 不接受参数。
- `@interface` 可以用于 class instance method 和 `@staticmethod`。
- `@interface` module function 表示固定 ABI module function：参数和返回注解按 closed ABI 解释，直接调用也按 closed ABI 检查；它不混入 instance vtable surface，也不是 FFI export marker。若 module interface function 逃逸为 runtime `callable[...]`，当前复用 interface callable 的稳定 ABI 边界：`callable[[vref[Box]], R]` 和封闭 `variant[...]` 可用，by-value class callable 参数/返回以及 `ref[Class]` / `cref[Class]` class view callable 参数/返回会在语义阶段拒绝。
- `@interface` 不可用于 class decorator。
- `@interface` 不可用于 local function，除非未来引入明确的 runtime ABI function value 语义。
- instance `@interface` method 必须声明 `self` receiver；无 receiver 的 closed member 必须显式写 `@staticmethod @interface`。
- `@interface` 与 `@overload` 可以组合。
- `@interface` 与 `@const` 可以组合，const receiver 是 slot key 的一部分。
- `@interface` 与 `@staticmethod` 可以组合；staticmethod 不绑定 receiver，因此它是 static interface member，不是 instance vtable slot。
- `@interface` 不可用于 `__init__` / `__del__`；生命周期 hook 不进入 interface ABI surface。
- `@interface` 不允许修饰泛函数或 variadic 函数：被修饰函数不能有 method-level generic parameters、`*args` / `**kwargs`、无注解参数、无返回注解或其它 open signature 成分。这个规则同样适用于 `@staticmethod @interface` 和 module-level `@interface` function，因为它们也是 closed ABI 成员。`@interface` 可以引用 class/interface 级泛型参数或 associated type，但对应 `vref[Target]` / interface target 必须先把这些参数绑定成 closed 类型。
- 默认参数值允许出现在 closed `@interface` 签名中，但默认值必须可赋值给对应的 closed 参数类型。若参数类型引用 class associated type 或 class/interface generic，编译器先使用 target/default binding 生成 keyed closed surface，再按替换后的参数类型检查默认值；例如 `vref[Readable[Item = str]]` 会把 `x: Item = 41` 视为 `x: str = 41` 并报错。默认值不参与 slot key，也不改变 vtable ABI；它只是调用点补参语义。actual 普通方法若比 slot 多出参数，这些额外参数必须都有 closed annotation 和默认值，才可用于满足该 slot。

Decorator 顺序不影响语义。`@interface` 与 `@overload`、`@staticmethod`、`@const` 的组合按 decorator capability 解析，而不是按书写顺序改变含义。例如：

```python
class Reader:
    @interface
    @overload
    def read(self, n: int64) -> str: ...
```

等价于：

```python
class Reader:
    @overload
    @interface
    def read(self, n: int64) -> str: ...
```

## Ellipsis 与 `@interface`

Ellipsis method 本身不隐式声明 interface slot：

```python
class Speaker:
    def speak(self) -> str: ...
```

上面只是一个没有函数体的普通方法声明；它不进入 `vref[Speaker]` surface，也不产生 vtable slot。所有普通方法仍是泛函数模板，ellipsis 不改变这一点。

只有配合 `@interface` 时，ellipsis 才声明 closed ABI interface slot：

```python
class Speaker:
    @interface
    def speak(self) -> str: ...
```

此时 `...` 不表示空函数，也不表示定义一个新的函数实现。它表示：

- `@interface` 声明一个 closed ABI slot。
- 该 slot 有 closed ABI。
- 该 class 自身没有提供 concrete implementation。
- vtable 填表时，编译器会在 actual class 上查找同名普通方法模板，并按该 slot signature 实例化。
- soft interface 缺失实现时，vtable slot 指向 unimplemented trap stub。
- hard `Protocol` 缺失实现时，具体化 actual type 时报错。

因此 `@interface + ...` 的所有非 `self` 参数和返回值都必须 closed。因为 `@interface` 进入 closed ABI mode，所以裸 `Base` 在该签名里表示 closed `Base` ABI，而不是约束。

```python
class Formatter:
    @interface
    def format(self, x: Base) -> str: ...
```

这里 `x` 是 closed `Base` 参数。如果想表达“动态接受任意 Base 派生对象”，应该写：

```python
class Formatter:
    @interface
    def format(self, x: vref[Base]) -> str: ...
```

如果想表达“对每个具体 `T: Base` 分别形成一个 interface”，应使用泛型 interface：

```python
class Formatter[T: Base]:
    @interface
    def format(self, x: T) -> str: ...

f: vref[Formatter[Derived]] = vref[Formatter[Derived]](actual)
```

此时 `T` 必须在 `vref[Formatter[Derived]]` 的 target type 中被绑定，slot 才是 closed 的。

## 普通方法是否进入 vtable

为了避免“所有方法都是泛函数”与 vtable layout 冲突，普通方法一律不直接进入 vtable surface。

```python
class Scored:
    def score(self) -> int64:
        return 0
```

`score` 是普通方法模板。静态调用 `x.score()` 可以使用它，但 `vref[Scored]` 的 surface 中不会自动包含 `score`。

如果希望它成为 vref 可调用 slot，需要显式写：

```python
class Scored:
    @interface
    def score(self) -> int64:
        return 0
```

这样 `Scored.score` 同时是一个 default interface implementation。actual class 没有 override 时，vtable slot 可以指向该 default implementation 的 wrapper。

例外：如果某个 class method override 了继承来的 interface slot，则它可以不写 `@interface`：

```python
class Speaker:
    @interface
    def speak(self) -> str: ...

class Dog(Speaker):
    def speak(self) -> str:
        return "woof"
```

`Dog.speak` 是 ordinary method template，不直接进入 `vref[Dog]` surface。但它可以实现继承来的 `Speaker.speak` slot。构造 `vref[Speaker](dog)` 时，编译器按 `Speaker.speak` 的 closed slot signature 实例化 `Dog.speak` 并填表。

显式 `@interface` 可用于实现方法以固定 ABI 或改善诊断，但不是必需的：

```python
class Dog(Speaker):
    @interface
    def speak(self) -> str:
        return "woof"
```

## `Protocol` 关系

`Protocol` 仍然只是 hard interface marker：

```python
class Speaker(Protocol):
    @interface
    def speak(self) -> str: ...
```

hard Protocol class 的规则建议保持：

- 只能声明 `@interface + ...` requirements、associated type 声明/绑定，以及其它 hard Protocol base。
- 不允许字段。
- 不允许 concrete method body。
- 不允许 default implementation。
- 可以继续被 abstract class 继承，abstract class 不必立刻补齐所有 requirement。
- 当某个 class 被实例化、`new`、placement new、或作为 `vref[ProtocolTarget](actual)` 的 actual concrete runtime type 时，必须实现所有 hard requirements。

hard Protocol 中的 requirement 必须显式写 `@interface`：

```python
class Readable(Protocol):
    @interface
    def read(self) -> str: ...
```

## Soft interface

普通 class 的 `@interface + ...` slot 是 soft interface：

```python
class Drawable:
    @interface
    def draw(self) -> NoneType: ...

class Button:
    pass

d: vref[Drawable] = vref[Drawable](Button())
```

如果 `Button` 缺少 `draw`，构造 vref 可以成功，但 `draw` slot 指向 trap stub。

如果 target 是 hard Protocol：

```python
class Drawable(Protocol):
    @interface
    def draw(self) -> NoneType: ...

class Button:
    pass

d: vref[Drawable] = vref[Drawable](Button())  # compile-time error
```

hard target 要求 actual type 实现所有 requirement。

Soft interface-only class 也可以声明 required associated type：

```python
class Readable:
    type Item

    @interface
    def get(self) -> Item: ...
```

这种 `type Item` 不是具体存储类的字段或运行时成员，而是 interface surface 的 closed ABI 参数。它只有在 target type 绑定后才能进入 vtable：

```python
class Box(Readable):
    type Item = int64

    def get(self) -> int64:
        return 42

box = Box()
value = vref[Readable[Item = int64]](box).get()
```

`vref[Readable]` 仍然是 open target，除非 `Item` 有默认值。普通 concrete class 若有字段或普通方法实现，则不能只写 `type Item`，必须写 `type Item = ConcreteType`；否则会把 open associated type 泄漏到 concrete storage / method lowering 中。

## Closed signature 判定

一个 interface slot 的签名必须 closed。第一阶段建议如下判定。

Closed 类型包括：

- primitive：`int64`、`float64`、`bool` 等，以及 `str`、`slice` 等封闭标准库值类。
- `NoneType`。
- closed class value type：在 interface ABI mode 中的 `Base` 表示固定 `Base` ABI。
- `ref[T]`、`cref[T]`、`vref[T]`，其中 `T` 的 target surface 可确定。
- `variant[A, B, ...]`、`optional[T]`，所有 member closed。
- `list[T]`、`dict[K, V]`、`set[T]`、`tuple[...]`、`array[T, N]`，所有元素类型 closed，`N` 为 const。
- `callable[[...], R]`，当 callable ABI 自身有明确 lowering，且参数和返回值 closed。当前 interface callable wrapper 中的 by-value class 参数/返回，以及 `ref[Class]` / `cref[Class]` class view 参数/返回，尚未形成稳定 lowering；需要使用 `vref` 或封闭 `variant[...]` 边界。
- `type[Class]` 或其它已定义固定 runtime representation 的 type object。
- class/interface 泛型参数或 associated type，只要在 target type 中已绑定，或有默认值并可规范化为 closed type。

Open 类型包括：

- 无注解参数。
- `*args` / `**kwargs` variadic 参数。
- 方法级泛型参数，例如 `def f[T](self, x: T) -> str: ...`，除非未来定义 method generic slot expansion。
- 未绑定 class 泛型参数。
- 未绑定 associated type。
- 约束 union，例如约束模式中的 `A | B`。
- 任何包含 open 类型的 container、tuple、callable、variant。

在 `@interface` 签名中发现 open 类型，应编译时报错：

```python
class Bad(Protocol):
    @interface
    def f(self, x) -> str: ...
```

诊断示例：

```text
Interface method Bad.f has open parameter x; vtable slots require closed ABI signatures.
```

## Bare class 参数的含义

这是 `@interface` 最重要的语义变化：

```python
class Base:
    pass

class Derived(Base):
    pass

class Formatter:
    @interface
    def format(self, x: Base) -> str: ...
```

`x: Base` 在这里是 closed `Base` ABI，不是约束。因此它不表示“所有 `Derived(Base)` by-value 都可以传进同一个 slot”。不同 derived class 的大小、布局、析构和 copy/move 规则可能不同，不能共享一个 by-value vtable slot。

建议第一阶段禁止 implicit derived-to-base by-value slicing。也就是说，调用该 slot 时需要 exact `Base` value，或显式构造某种闭合边界：

```python
class Formatter:
    @interface
    def format_ref(self, x: cref[Base]) -> str: ...

    @interface
    def format_dyn(self, x: vref[Base]) -> str: ...

    @interface
    def format_sum(self, x: variant[Base, Derived]) -> str: ...
```

如果用户的真实意图是“任意 Base 派生对象”，优先推荐 `vref[Base]`：

```python
fmt.format_dyn(vref[Base](derived))
```

如果真实意图是“按 Base 子对象视图借用”，可以用 `ref[Base]` 或 `cref[Base]`，前提是语言的 base pointer adjustment 规则已经定义清楚。

## 泛型 interface

泛型 interface 用于把一组 slot family 变成具体 target 时的 closed surface：

```python
class Consumer[T](Protocol):
    @interface
    def consume(self, x: T) -> NoneType: ...
```

`Consumer` 本身不是可用 vref target，因为 `T` 未绑定：

```python
vref[Consumer](x)        # error: open interface target
```

绑定后是 closed target：

```python
c: vref[Consumer[int64]] = vref[Consumer[int64]](sink)
c.consume(42)
```

这时 slot ABI 固定为：

```text
consume(erased_self, int64, hidden_exc_state) -> NoneType
```

如果使用 associated type：

```python
class Readable(Protocol):
    type Item
    @interface
    def read(self) -> Item: ...
```

则 `vref[Readable[Item = int64]]` closed，`vref[Readable]` 只有在 `Item` 有默认值时才 closed。

## Overload 关系

Interface overload 仍必须显式 `@overload`：

```python
class Formatter(Protocol):
    @interface
    def format(self, x: int64) -> str: ...

    @overload
    @interface
    def format(self, x: str) -> str: ...
```

这会生成两个 slot：

```text
0: format(self, int64) -> str
1: format(self, str) -> str
```

同名 interface overload 必须能由 receiver kind 和参数类型区分；只改变返回类型不是一个合法 overload。return type 仍保留在 ABI signature 中用于一致性检查，但不能单独生成新 slot：

```python
class Bad(Protocol):
    @interface
    def value(self, x: int64) -> int64: ...

    @overload
    @interface
    def value(self, x: int64) -> str: ...  # error: return-only overload
```

实现 class 可以用两个 concrete overload 实现：

```python
class JsonFormatter:
    def format(self, x: int64) -> str:
        return str(x)

    @overload
    def format(self, x: str) -> str:
        return "\"" + x + "\""
```

也可以用一个普通泛函数方法模板同时满足多个 slots：

```python
class AnyFormatter:
    def format(self, x):
        return str(x)
```

构造 `vref[Formatter](AnyFormatter())` 时，编译器为每个 slot 分别尝试实例化 `AnyFormatter.format`：

```text
slot 0 -> AnyFormatter.format__int64
slot 1 -> AnyFormatter.format__str
```

如果某个 slot 实例化失败：

- soft target：该 slot 可指向 trap stub，或按实现策略给出 warning/diagnostic。
- hard Protocol target：编译时报错。

建议 hard Protocol 使用编译时报错，soft interface 保持 trap stub 语义。

## Vtable surface 计算

`vref[Target]` 的 instance surface 只包含 instance interface ABI methods：

- 显式 `@interface + ...` signature-only declarations。
- 显式 `@interface` methods with body，也就是 default interface implementations。
- 从 base surface 继承来的 slots。
- override 继承 slots 的 concrete methods，不新增 slot。

普通 methods 不自动进入 surface。
`@staticmethod @interface` 声明的是 static interface member，不进入 `vref[Target]` 的 instance vtable surface。

计算流程：

1. 规范化 `Target`。如果 `Target` 有泛型参数或 associated type，先用 target type 中的绑定/default 替换。
2. 确认 `Target` surface closed；否则 `vref[Target]` 编译时报错。
3. 对 `Target` 做 class linearization，base 在前，派生在后，直接 base 按源码顺序。
4. 遍历每个 class 自己声明的 interface ABI methods。
5. 按现有 overload/override 规则合并。
6. 同名同 closed signature override 继承 slot。
7. 同名不同 closed signature 且带 `@overload` 时新增 slot。
8. 派生类新增 interface method 追加在已有 slots 后。

slot key 至少包括：

```text
(
  method_name,
  receiver_kind,       # mut/ref/cref/future const receiver
  closed_param_abi_types,
  closed_return_abi_type,
  generic_or_associated_type_bindings
)
```

如果语言长期禁止只按返回类型 overload，return type 仍建议保留在 ABI key 中，作为一致性检查。

第一阶段的 HIR 语义 key 采用结构化 tuple，而不是直接使用 `repr(type)`：

```text
slot_key = (
  source_name,
  receiver_key,       # "ref" | "cref" | "static"
  param_type_keys,
  return_type_key,
)
```

`type_key` 递归编码类型构造器和子类型，例如 `("vref", key(T))`、`("tuple", (...))`、`("func", param_keys, return_key)`、`("constrained", name, sorted_assoc_bindings)`、`("generic", name, type_arg_keys)`。associated type binding 在 key 中按名称排序，因此 `Readable[Item = int64, Error = str]` 这类 target 的 ABI identity 不依赖源码中 binding 的书写顺序。HIR name resolution 的 interface overload 检查和 hard requirement 匹配使用同一套结构 key；codegen 仍可以把该 key 派生成当前内部符号名，但不能退回只按 method name 或未规范化 `repr(type)` 判断 slot identity。

## Vtable 填表

构造：

```python
vref[Target](actual)
```

编译器输入：

- `TargetSurface`：closed interface slots。
- `Actual`：actual expression 的静态 actual class type。

每个 slot 独立填表：

1. 根据 slot name 在 `Actual` 的 method set 中查找候选。
2. 使用 slot 的 closed signature 作为目标 ABI，尝试实例化候选方法模板。
3. 选择最匹配的 concrete implementation，遵循现有 overload/override 规则。
4. 若找到 concrete implementation，生成 wrapper：

   ```text
   wrapper(erased_obj, slot_args..., hidden_exc_state):
       self = adjust/cast erased_obj to implementation receiver type
       return Actual.method__for_slot(self, slot_args..., hidden_exc_state)
   ```

5. 若只找到 signature-only declaration 或找不到实现：
   - soft target：slot 指向 ABI 完整的 unimplemented trap stub。
   - hard Protocol target：报错。

slot 实例化会把普通方法的约束签名固定到 slot 的 closed ABI。参数按 slot 类型检查和必要的 storage coercion 进入 wrapper；返回值也按 slot 的 closed return ABI 处理。因此普通方法 `def make(self) -> Animal: return Dog()` 在静态调用路径里仍可推断为返回 `Dog`，但它用于实现 `@interface def make(self) -> variant[Animal, Dog]: ...` 时，生成的 slot instance 会返回 `variant[Animal, Dog]`，并把 `Dog` exact 装入 `Dog` member。若 slot 返回 `variant[Animal, Cat]`，`Dog` 不能被装入 `Animal` member 来切片满足 ABI，hard Protocol 会报缺失实现，soft interface 会走 trap。

MIR/runtime ABI 收集和 codegen wrapper 必须消费语义阶段为 `(Actual, Slot)` 选择出的 implementation，不能在后端再按普通方法签名重新猜测 actual method。否则普通方法的约束返回注解会绕过 closed slot instance，导致 wrapper 以 slot return ABI 调用一个实际返回 ABI 不同的函数。

注意：实现方法本身不需要 `@interface`。`@interface` 只用于声明 target surface 或显式固定某个 concrete default method 的 ABI。

## Structural vref construction

该设计自然支持结构化 vref construction：

```python
class Speaker(Protocol):
    @interface
    def speak(self) -> str: ...

class Cat:
    def speak(self) -> str:
        return "meow"

speaker: vref[Speaker] = vref[Speaker](Cat())
```

`Cat` 不必继承 `Speaker`。`vref[Speaker](Cat())` 是一个 witness 生成点：编译器按 `Speaker` 的 closed slots 检查并实例化 `Cat` 的对应方法。

这比 `call_speaker(Cat())` 更明确：

```python
def call_speaker(x: vref[Speaker]) -> str:
    return x.speak()

call_speaker(vref[Speaker](Cat()))
```

普通参数 `x: Speaker` 仍是静态约束，不隐式装箱为 vref。

## 静态约束调用与 vref 调用

三种调用边界应保持清晰：

```python
def call_duck(x):
    return x.speak()

def call_static(x: Speaker):
    return x.speak()

def call_dyn(x: vref[Speaker]):
    return x.speak()
```

- `call_duck`：纯鸭子类型，调用点实例化。
- `call_static`：带 `Speaker` 约束，调用点检查并实例化，不走 vtable。
- `call_dyn`：固定 vref ABI，运行时 slot dispatch。

`call_static(Cat())` 是否允许，取决于未来是否启用 structural constraint satisfaction。即使允许，它也仍是静态单态化，不产生 vref。

`call_dyn(vref[Speaker](Cat()))` 显式进入 dynamic boundary。

## 返回类型

普通函数的返回注解保持约束/检查语义。函数实例化后，实际返回 ABI 由函数体内的返回表达式类型推断决定；返回注解只用于检查推断出的实际返回类型是否满足约束。

```python
def make() -> Animal:
    return Dog()
```

该函数在普通静态调用路径中可以实例化为返回 `Dog`，编译器检查 `Dog` 满足 `Animal` 约束。`-> Animal` 不把返回 ABI 固定为 exact `Animal` storage，也不隐式装箱为 `vref[Animal]`。

但在 `@interface` 中，返回类型是 closed 接口 ABI，而非约束：

```python
class Factory(Protocol):
    @interface
    def make(self) -> Animal: ...        # returns exact Animal closed ABI
```

如果需要返回任意 `Animal` 派生对象，应显式使用 closed dynamic/storage type：

```python
class Factory(Protocol):
    @interface
    def make(self) -> vref[Animal]: ...

class Factory2(Protocol):
    @interface
    def make(self) -> variant[Dog, Cat]: ...
```

普通实现方法可以继续写成约束返回；当它被用来满足某个 interface return slot 时，编译器会生成一个专用 slot instance，并在该 instance 中执行 closed return ABI coercion。closed `variant[...]` 返回对 class value 成员使用 exact member storage：`Dog` 只会进入 `Dog` member，不能作为 `Animal` member 隐式切片。

## 异常 ABI

隐藏异常状态是 compiler ABI 的一部分，不影响 interface closed signature 的用户可见判定。

一个 slot：

```python
class Speaker(Protocol):
    @interface
    def speak(self) -> str: ...
```

底层 wrapper 形态可以是：

```text
str wrapper(i8* erased_self, ExceptionState* exc)
```

如果 actual method 抛出异常，wrapper 转发同一个 hidden exception state。`@interface` 不改变异常传播规则，只固定用户可见参数和返回值 ABI。

## 生命周期与 ownership

`@interface` slot 参数按其 closed storage type 的普通 ABI 传递：

- by-value class 参数按 exact class storage copy/move/destroy 规则处理。
- `ref[T]` / `cref[T]` 是借用视图，不拥有对象。
- `vref[T]` 是 object pointer + vtable pointer，不拥有对象。
- `variant[...]` 拥有 active member，并按 tag 执行 cleanup。

erased receiver pointer 不转移 ownership。`vref[T]` 本身不拥有 actual object。

## 默认实现

普通 class 可以提供 default interface implementation：

```python
class Named:
    @interface
    def name(self) -> str:
        return "<unnamed>"

class User(Named):
    pass
```

`vref[Named](User())` 的 `name` slot 可使用 `Named.name` default implementation，wrapper 需要按继承布局把 erased `User*` 调整到 `Named*` 视图。

hard Protocol 不能提供 default method：

```python
class Named(Protocol):
    @interface
    def name(self) -> str:
        return "<unnamed>"  # error
```

如果需要默认实现，应拆成普通 interface/default base：

```python
class Named:
    @interface
    def name(self) -> str:
        return "<unnamed>"

class StrictNamed(Protocol):
    @interface
    def name(self) -> str: ...
```

或让 concrete class 同时满足二者。

## `@const` 与 receiver ABI

`@const` 表示 receiver 只读。若 `@const` 方法进入 interface surface，slot key 应包含 const receiver 属性：

```python
class Inspectable:
    @const
    @interface
    def label(self) -> str:
        return "x"
```

第一阶段如果 `vref` 没有 const-vref 区分，可以选择：

- 允许 `@const @interface` 作为普通 vref 可调用 slot，但 wrapper 以只读 receiver 检查 method body。
- 或推迟 const interface slot，直到有 `cvref[T]` / readonly vref 设计。

建议第一阶段采用前者，以减少概念数量，但在 slot key 中保留 const receiver 位，避免未来 ABI 冲突。

## `@staticmethod`

`@staticmethod` 可以和 `@interface` 配合，因为 `@interface` 的核心语义是 closed interface ABI，而不是“必须进入 instance vtable”。`@staticmethod @interface` 声明 static interface member：

```python
class C:
    @staticmethod
    @interface
    def f() -> int64:
        return 1
```

这里 `f` 的参数和返回类型按 closed ABI 解释；裸 class 注解表示实际 storage 类型，不表示子类约束。普通 `@staticmethod` 仍是普通方法模板，可以有 method-level generic 并按调用点单态化；一旦叠加 `@interface`，它就不再是普通泛函数：method-level generic、无注解 value 参数和其它 open signature 成分都必须拒绝。它不绑定 `self`，因此不进入 `vref[C]` 的 instance vtable。它可以用于静态接口约束、class/type surface 检查、静态已知 `type[C]` value 上的 type-object 调用，以及 `variant[type[A], type[B]]` 这类 runtime type-object tag 分派。type-object static dispatch 只选择 static interface/member，不读取 object pointer，也不复用 instance vtable。

hard `Protocol` 中的 `@staticmethod @interface + ...` 是 hard static requirement；actual type 需要提供同名 compatible static method，或继承到 compatible static default implementation。

static interface member 不影响 object pointer adjustment、receiver constness 或 instance vtable layout。

## Diagnostics

建议诊断集中在以下位置。

Open interface slot：

```python
class Bad(Protocol):
    @interface
    def f(self, x) -> str: ...
```

```text
Interface method Bad.f has open parameter x; add a closed annotation such as int64, vref[T], ref[T], variant[...], or bind it through a generic interface target.
```

Method generic slot：

```python
class Bad(Protocol):
    @interface
    def f[T](self, x: T) -> str: ...
```

```text
@interface cannot decorate generic function Bad.f; use a generic interface class or explicit overloads.
```

Unbound target:

```python
vref[Consumer](sink)
```

```text
vref target Consumer is open because generic parameter T is not bound.
```

Hard Protocol missing implementation:

```python
class Speaker(Protocol):
    @interface
    def speak(self) -> str: ...

class Silent:
    pass

vref[Speaker](Silent())
```

```text
Silent does not implement hard interface requirement Speaker.speak(self) -> str.
```

Soft missing implementation:

```python
class Speaker:
    @interface
    def speak(self) -> str: ...

class Silent:
    pass
```

Can compile, but `vref[Speaker](Silent()).speak()` traps:

```text
unimplemented interface method Speaker.speak called through vref[Speaker] for actual type Silent
```

## 实现计划

建议按以下顺序落地。

1. Decorator registry 增加 `@interface`。
   - 无参数。
   - class method target only，包括 instance method 和 staticmethod。
   - 与 `@overload` / `@const` / `@staticmethod` 允许组合。
   - 拒绝 method-level generic parameters 和 open signature。

2. HIR 增加 method flag。
   - `HirFunction.is_interface_abi` 或等价 metadata。
   - 显式 `@interface` 设置该 flag。
   - `@interface + ...` 记录为 signature-only interface declaration，不生成普通函数体。
   - 裸 ellipsis 不设置该 flag。

3. 定义 interface ABI type context。
   - 区分 constraint context 与 interface ABI context。
   - 在 interface ABI context 中，bare class type 是 closed storage type。
   - 检查 open 类型并给出诊断。

4. 调整 vref surface collection。
   - 只收集显式 `@interface` 声明以及继承来的 interface slots。
   - 只把 instance `@interface` 放入 `vref` instance surface。
   - `@staticmethod @interface` 保存在 static interface surface，不进入 instance vtable。
   - 普通 methods 不再自动进入 vref surface。
   - concrete method override existing slot 时不新增 slot。

5. 调整 ordinary function/method monomorphization。
   - 普通参数注解作为约束。
   - `def say(x: Speaker)` 需要按调用点生成 concrete instance。
   - 这与当前 duck params、union params、explicit generic monomorphization 应统一。

6. vtable 填表改为 slot-driven instantiation。
   - 对每个 target slot，用 closed slot signature 实例化 actual method template。
   - 成功则生成 wrapper。
   - soft missing 生成 trap stub。
   - hard missing 报错。

7. 测试覆盖。
   - `def say(x: Speaker)` 静态调用 `Dog.speak`。
   - `vref[Speaker](Cat())` 结构化填表。
   - `@interface def format(self, x: Base)` 不接受 arbitrary Derived by-value。
   - `@interface def format(self, x: vref[Base])` 支持 dynamic derived。
   - 一个 generic actual method 满足多个 overload slots。
   - hard Protocol 缺失实现报错。
   - soft `@interface + ...` 缺失实现 runtime trap。

## 与现有设计文档的差异

早期 class-as-protocol 草案曾倾向于让普通 instance methods 也进入 `vref[T]` surface。引入
`@interface` 后修正为：

- 普通 methods 默认不进入 vtable surface。
- `@interface` concrete methods 才是 default interface implementation。
- 裸 ellipsis methods 不进入 surface。
- `@interface + ...` 进入 surface，但只声明 slot/requirement，不定义新函数。
- override 既有 interface slot 的 concrete method 可不显式 `@interface`。

这样才能与“所有普通方法默认是泛函数模板”兼容。

## 当前落地状态

已落地的第一阶段行为：

- `@interface` decorator 已进入语义 registry，支持 module function 和 class method target；`@interface(1)` 和空调用形式 `@interface()` 都会被拒绝，`@interface` 是 marker，不是可调用 decorator。
- `@interface` 可与 `@staticmethod` 组合；static interface member 不进入 instance `vref` vtable。
- 普通 `@staticmethod` 可作为普通泛方法按调用点单态化；`@staticmethod @interface` 的参数/返回注解同样是 closed ABI 类型，直接 `Class.member(...)` 调用也不能把 class 注解当作子类约束来匹配，method-level generic 和 open signature 会被拒绝。
- 静态已知 `type[Class]` value 可调用对应 staticmethod / static interface member，例如 `t: type[Tool]; t.version()`；该调用复用 `Class.version()` 的 staticmethod lowering 和 closed ABI 参数检查。
- `@staticmethod @interface` 可引用 class-level generic parameter，但必须通过 `Tool[int64].member(...)` 或 `type[Tool[int64]]` 这类 closed class target 绑定后调用；裸 `Tool.member(...)` 不会把 interface member 当作普通可推断泛函数。
- `variant[type[A], type[B]]` 可对所有成员共同拥有的 compatible staticmethod / static interface member 做 runtime tag 分派；每个 case 调用对应 class staticmethod，返回类型按 variant method call 的合流规则检查。
- `@interface` 可与 `@const` 组合；const interface method 作为 instance slot 进入 `vref` surface，并保留只读 receiver 检查；const receiver 位参与 interface slot key，避免与同名同参数的 mutable slot 合并。
- `@interface` 拒绝 method-level generic parameters、`*args` / `**kwargs`、无注解 value parameters、缺失返回注解，以及参数/返回/容器/type-object 内部的 open constraint 成分；裸泛型 class target（例如 `Box` 而不是 `Box[int64]`）也会被当作 open signature 拒绝，除非泛型参数可由默认值闭合。可默认闭合的裸泛型 class target 会在 interface signature 校验时重写成显式 closed generic target，例如 `Box` 规范化为 `Box[int64]`。`type[Class]` 可作为 closed interface 参数和返回值，`type[A | B]` 这类嵌套 union 会被拒绝。
- `type[Box]` 这类 type-object slot 参数若通过默认泛型参数闭合为 `type[Box[int64]]`，调用点传入裸 `Box` type object 时会按期望的 closed concrete type object 处理，而不是保留为 open template type object。
- 同一 class 内或继承 surface 中的同名 `@interface` overload 必须显式标记 `@overload`；该规则同时适用于 instance interface slot 和 `@staticmethod @interface` static interface member。未标记的第二个同名 interface member 会在 name resolution 阶段报错，包括多父类继承时后出现的 inherited interface overload。同名同 closed signature 仍按 override 处理，不要求 `@overload`。同名同 receiver/参数但返回类型不同的 return-only overload 会被拒绝，即使显式写了 `@overload`。
- `HirFunction.is_interface_abi` 标记已接入 builder、hard Protocol 校验、vref surface collection 和 MIR/codegen 跳过 signature-only declaration。
- 旧 `protocol Name:` 顶层声明语法已从 parser surface 移除；用户可见 interface surface 统一由 `class` + `@interface` 声明，hard requirement 由 `class X(Protocol)` 表达。实现内部仍沿用部分 `protocol` 命名作为 legacy carrier，不代表用户语法。
- 裸 ellipsis 不再隐式声明 vref slot；hard `Protocol` requirement 必须显式写 `@interface + ...`。
- instance `@interface + ...` signature-only declaration 不是 direct callable；普通 `obj.method()` 只有在 actual type 提供 concrete override/default implementation 时才可调用，否则语义阶段报错。soft missing runtime trap 只属于显式 `vref[...]` 动态调用边界。
- instance `@interface` 带 concrete body 是 default implementation，同时可作为普通 direct method 被继承调用，也可作为 `vref` slot wrapper 的 fallback implementation；direct call 仍按该 method 的 closed ABI 检查参数和返回值，不退回普通约束语义。
- hard `Protocol` class 的 nominal bases 必须也是 hard Protocol；不能混入普通 class/default implementation base，默认实现需要拆到普通 interface base 或 concrete class。
- `vref[T]` 的 class target surface 只收集 instance `@interface` methods；普通方法仍可作为 actual implementation 被 wrapper 调用。
- `vref[Derived]` 会继承 base class 的 instance interface surface；派生类中同名普通 override 不新增 slot，但可作为继承 slot 的 actual implementation。
- 派生类中同名同 closed signature 的 concrete `@interface` method 会 override 继承 slot，保留原 slot index，不新增 vtable entry；该 concrete body 作为 class interface default implementation 只对名义继承链上的 actual type 可用，结构化 `vref[BaseInterface](Unrelated())` 缺失实现仍走 soft trap。
- `@interface` 参数默认值必须匹配对应 closed 参数类型；若参数类型含 associated type/generic binding，则按 target surface 替换后的 closed 类型检查默认值。它不参与 slot key，也不改变 vtable ABI，只在调用点补齐实参。actual 普通方法比 slot 多出的参数若都有 closed annotation 和默认值，也可由默认值补齐后满足该 slot。该规则同样适用于 hard Protocol 的 instance requirement 和 `@staticmethod @interface` static requirement。语义阶段生成的 `_interface_slot_instance` 是填表产物，不再参与源码 declaration overload 校验。
- hard Protocol target 在 `vref[Protocol](actual)` witness 生成点会检查 actual type 的 requirements；缺失实现会编译时报错，不生成可用 vtable。
- `isinstance(value, Interface)` 已接入 interface-only / hard Protocol class 的 runtime surface：静态 class value、`vref[Interface]` 和 `variant[...]` member 会使用同一份 runtime satisfier cache 判断 actual class 是否能填满 target interface slot。soft `vref[Interface](actual)` 允许缺失 slot 并生成 trap，但 `isinstance(vref_value, Interface)` 仍按 actual class 是否真实满足 interface surface 判断，缺失实现的 actual 返回 `False`。普通 concrete class 即使声明或继承 `@interface` default method，作为 `isinstance(value, Concrete)` target 时仍保持 nominal 判断。
- `hasattr(vref[Interface], "slot")` 使用 interface target 的可见 surface，而不是 actual class 字段；constrained class interface target（例如 `vref[Readable[Item = int64]]`）会使用 keyed surface，按绑定后的 slots 判断。
- hard Protocol requirement 的匹配按 closed slot signature 判定；actual type 即使有同名方法，只要参数/返回/receiver kind 不兼容，也按缺失 requirement 报错。
- 继承 hard Protocol 但仍缺失 requirement 的 abstract class 可以通过语义分析，但不能被普通构造、`new` 或 placement new 具体化；这些路径会报 unimplemented hard protocol requirement。
- `def f(x: Class)` 这类普通 class 参数注解按约束语义单态化到实际实参 class，不隐式装箱为 `vref[Class]`。
- `def f(x: ClassProtocol)` 这类普通 hard Protocol class 参数同样是静态约束语义；继承该 Protocol 的 concrete class 会生成按实际 class storage 的函数实例，不生成 `vref[Protocol]` storage 或 vtable。
- `def f(x: SoftInterface)` 这类普通 soft class interface 参数也是静态约束语义；结构化满足该 `@interface` surface 的 concrete class 会生成按 actual class storage 的函数实例，不隐式构造 `vref[SoftInterface]`。
- 普通函数/方法的返回注解按约束语义检查，实际返回 ABI 由 return 表达式推断；例如 `def make() -> Base: return Child()` 的实际 return type 是 `Child`，不是 exact `Base` storage，也不会隐式装箱为 `vref[Base]`。
- `@staticmethod @interface + ...` 是 static requirement，不是 direct callable；普通 `Class.member(...)` 和 `variant[type[...]].member(...)` 不会把 signature-only requirement 当作 concrete callee。
- `@staticmethod @interface` hard requirement 必须由 compatible staticmethod 实现满足，不能由实例方法误满足；actual type 可以继承普通 base 上的 compatible static default implementation 来满足该 requirement。结构化 `vref[Protocol](actual)` witness 生成点同样会检查 hard static requirement；即使 target 没有 instance slots，也不会退回名义赋值规则。
- vtable 填表已支持按 slot 签名实例化 actual method template：无注解 actual 参数可从 closed interface slot 获得具体类型；actual method-level generic 参数可由 slot 参数/返回类型反推，并为不同 overload slots 生成不同实例；返回注解缺失时可使用 slot 返回类型作为 closed ABI。
- slot-driven actual method instance 在推断完成后会固定为 concrete implementation，不再被普通 duck/class-constraint 模板标记重新污染；因此由 closed slot 生成的 `__iface_...` instance 会进入 MIR/codegen lowering。
- codegen wrapper 与 MIR runtime actual-method 收集不再为 class `@interface` slot 重新按普通签名猜测 actual method；若语义阶段没有为 `(Actual, Slot)` 记录 closed implementation，soft slot 生成 trap，hard Protocol 在具体化边界报缺失 requirement。
- MIR runtime vref method collection 现在与 codegen surface 一致：class target 只收集 instance `@interface` methods，普通 methods 和 `@staticmethod @interface` 不会进入 class vref runtime method set，也不会因为同 class 存在 `vref[Class]` target 而污染 exception ABI / callable 参数 metadata。keyed class target（例如 `Runner__Item_int64`）也会映射回 owning class 的 keyed surface 来收集 actual method reachability 和 callable ABI metadata。
- clean vref wrapper 不再桥接 explicit ABI actual method。若 slot 对应 actual method 仍是 legacy explicit signature，clean slot 会生成 unsupported stub，要求 actual method 迁移到 clean ABI 或由 lowering 阶段诊断为 unsupported boundary；wrapper 内不再分配本地 exception state。
- codegen 查找 vtable slot index 时，identity fallback 已按完整 slot key 匹配：source name、receiver kind、closed 参数 ABI key 和 closed return ABI key 都参与比较，避免 cloned/keyed interface method 在 overload surface 中退化成只按方法名选 slot。
- vref dynamic call / method pointer extraction 计算 slot index 时会优先使用 `vref[Target]` 的 target surface，而不是 resolved method 的 declaring owner surface。这样 `vref[Child]` 继承多个 base interface slots 时，base 方法仍按 `Child` surface 中的继承顺序取 slot，派生类新增 overload 追加在 inherited slots 之后；当 target 与 owner 相同则保持旧路径，避免扰动普通 base target 调用。
- vtable / vref clean wrapper / clean unimplemented trap 的当前 executable 内符号命名已集中到 `cyc.vref_abi` helper：vtable 使用 `__cy_vtable_{Actual}_as_{Target}`，slots 使用 `_slots` / `_clean_slots` 后缀，clean wrapper 使用 `__cy_vref_clean_wrap_{Actual}_as_{Owner}_{Method}`；旧 `__cy_vref_wrap_*` legacy wrapper 与 `__cy_unimplemented_*` legacy stub 已退役，legacy erased slot 现在只保留 null entry。helper 会统一转义非 identifier 字符，并保留 associated binding 已排序后的 keyed target 名称，例如 `Parser__Error_str__Item_int64`。每个生成的 vtable 旁边会生成 witness descriptor global：`__cy_vtable_{Actual}_as_{Target}_descriptor`，当前 schema 为 `{abi_version, target_key_hash, slot_count, actual_type_id, legacy_slots_ptr, clean_slots_ptr, vtable_handle_ptr}`，当前 `abi_version = 3`；collector 仍能读取旧的 5 字段 version 1 descriptor 和 6 字段 version 2 descriptor，但新生成的 descriptor 都带 `target_key_hash` 与外部可引用 vtable handle，用于按 `(target, actual_type_id)` 做 runtime vtable lookup 和 support-link materialization。module 内还会生成 `__cy_vref_witness_descriptors` / `__cy_vref_witness_descriptor_count` 作为当前 executable 的 internal descriptor index，并额外生成 module-qualified external discovery index：`__cy_module_{Module}_vref_witness_descriptors` / `__cy_module_{Module}_vref_witness_descriptor_count`。descriptor 本身目前仍是 internal constant，由 external discovery index 间接暴露地址，避免多 object 中 descriptor 符号直接撞名。每个 module 还会生成 external module manifest `__cy_module_{Module}_interface_abi_manifest`，schema 为 `{manifest_version, module_hash, vref_count, vref_index_ptr, static_count, static_index_ptr, constructor_count, constructor_index_ptr}`，作为外部工具/运行时枚举本 module interface ABI indexes 的统一入口。manifest 自身也会进入 `__cy_interface_abi_manifests` / `__cy_interface_abi_manifest_count` internal index，并额外导出 module-qualified `__cy_module_{Module}_interface_abi_manifests` / `__cy_module_{Module}_interface_abi_manifest_count`，使后续跨 object collector 能以统一 index 形状收集 module manifests；`cyc.interface_abi` 已提供 IR manifest parser 和 collection merge helper，会校验 manifest version、count/null pointer 一致性，按 manifest symbol 去重/拒绝冲突 duplicate，展开 vref/static/constructor 三类 descriptor index 符号，解析 vref descriptor header 与 type-object descriptor header，并解析 static/constructor witness entry arrays。collector 同时接受 typed pointer IR 和 llvmlite 输出的 opaque `ptr` IR；opaque static witness entry 中的 `ptr @fn` 和 constructor witness entry 中的 `ptr @helper` 会从同一 IR 的函数 `define` / `declare` 推出函数类型，并规范化为主模块 materialization 需要的 erased typed bitcast。collector 还会按 type-object descriptor 的 ABI identity 合并 static dispatch group `{target_key_hash, member_key_hash}` 和 constructor dispatch group `{target_key_hash}`，合并不同 module/object 的 actual-type entries；static group 中同一 `actual_type_id` 必须指向同一个 erased function pointer，constructor group 中同一 `actual_type_id` 必须指向同一个 erased boxed constructor helper pointer。constructor entry 的 `result_variant_index` 是 callsite-local payload，不参与跨表 helper identity；merged constructor summary 会记录同一 helper 出现过的 result index 集合。不同 manifest 中相同 descriptor symbol 文本不会单独作为实体 identity，因为跨 object 内部符号文本相同不代表同一实体。`link_support_into_module` 已在 support runtime link 前调用 collector 校验主 IR；`dependency_ir_modules` 会同时参与 LLVM module link 和 ABI collection，`linkable_interface_abi_ir_modules` 表示代码由 native object 等外部输入在最终 link 阶段提供但 sidecar IR 可参与 ABI materialization，`interface_abi_ir_modules` 则作为 ABI-only 输入只参与 collection/validation。linked dependency IR 和 linkable sidecar ABI 中的 merged static witness entries 已可在 LLVM parse 前 materialize 到主模块 static witness descriptor/entry array，并为新增 erased function pointer 补外部 declaration；ABI-only IR 不会被 materialize 进 executable table。constructor witness 的 materialization 是保守的：只有主模块 constructor table 已经拥有同一 actual/result index，也就是主模块 result `variant[...]` 已能表示该 concrete layout 时，linked dependency IR 或 linkable sidecar ABI 的 constructor entry 才会被归一进主模块 table；主模块未知的 constructor actual 保持 validation-only，不扩展主模块 result storage，也不生成可调用 entry。同样的 constructor summary 作为 ABI-only 输入时仍只做 validation。CLI 的 `build` / `ir` 已提供显式 `--dependency-object FILE` 输入，并自动查找 `FILE.interface.ll`、`FILE.cyabi.ll`、去扩展名后的 `.interface.ll` 或 `.cyabi.ll` sidecar；这些 sidecar 作为 linkable ABI 输入参与 materialization，`build` 会把 object 传给 native linker 且将 object 内容纳入 build cache key。`run` 仍拒绝 `--dependency-object`，因为当前 JIT 路径不能解析外部 native object。CLI 的 `run` / `build` / `ir` 也继续支持显式 `--dependency-ir FILE` 与 `--interface-abi-ir FILE` 输入，会把这些 IR 接到同一 support link/collector 路径；`--dependency-source-imports` 已提供第一阶段 import graph ABI sidecar 自动发现：入口文件可达的非 builtin `.cy` import graph 会以 library mode 编译为 interface ABI IR，并作为 linkable ABI 输入参与 collector/materialization；`run` / `ir` 仍只消费 sidecar，不链接 import source object；`build --dependency-source-imports` 已支持 import graph object split 的第一阶段：主模块把 imported dependency top-level function、imported class method 和 imported global storage 降为 external declaration，import graph source 编译为独立 object + sidecar 并接入 native link，公开顶层函数、overloaded 顶层函数、constructor、instance method、staticmethod、overloaded class method 和 public global 以 module-qualified ABI symbol 导出，dependency module lifecycle 由 object 中的 module-qualified global ctor/dtor 执行。constructor unknown result layout 仍属于后续。回归测试已覆盖同一 module 同时存在 vref witness、type-object static witness 和 type-object constructor witness 时，manifest 会同时记录三类 module-qualified index，并能被 collector 展开成 descriptor 集合、header 元数据、type-object entries 和 merged dispatch groups；也覆盖 support link 对 dependency / ABI-only IR module 的跨 module 冲突检测、dependency IR 函数被实际 LLVM link 后执行、dependency IR static witness entry 被 materialize 后可由主模块 table dispatch 调用、opaque `ptr` dependency IR static witness 可经 CLI materialize、dependency object sidecar static witness 可经 CLI `ir` materialize、CLI `build --dependency-object` 会链接 sidecar 暴露的 external symbol、dependency IR / dependency-source constructor unknown actual 保持 validation-only 且不会扩展主模块 table，以及 CLI 显式 ABI-only IR 输入会触发 manifest collector 校验。
- 上述 constructor unknown result layout 限制特指普通 by-value `type[Interface]()` 返回 `variant[...]` 的用户可见 storage。`vref[Interface](t(args))` 已有 owned-erased result carrier，可在 linkable sidecar 提供 result layout、constructor helper 和 `(Actual, Interface)` vref witness 时消费主模块源码未直接引用的 hidden actual。
- vref witness descriptor collector 已增加 `merged_vref_descriptors` summary，按 `(target_key_hash, actual_type_id)` 合并 v2/v3 descriptor，并在同一 target/actual 的 slot count 不一致时于 support link 前报错。旧 version 1 descriptor 因没有 target identity 只保留在 raw header 集合中，不进入 merged lookup summary。`link_support_into_module()` 的 manifest profiler event 也会记录 `merged_vref_count`，用于追踪跨 object owned-result -> `vref[Target]` lookup index 是否已经具备足够 witness metadata。support link 现在会在 materialize static witness table 之后、result layout/constructor table 之前尝试 materialize linked vref witness lookup index：优先使用 v3 descriptor 中的外部 vtable handle；若没有 vtable handle，但 linkable sidecar 能提供 legacy/clean slot pointer 的外部可链接 IR，则会在主模块生成 `__cy_linked_vref_witness_{target_hash}_{actual_type_id}` vtable handle，并重写/创建 `__cy_vref_witness_lookup_entries` / `__cy_vref_witness_lookup_entry_count`。如果 dependency descriptor 只能指向 object 内部 slot array 且没有外部 handle，则当前保守跳过该 linked witness，避免主模块生成不可解析的 internal 符号引用。
- CLI 还提供 `--dependency-source FILE` 作为 source-level artifact path：该输入会以 library mode 编译依赖 `.cy` 文件，不注入入口模块声明，生成缓存中的 dependency object 和 `.interface.ll` sidecar，再把 sidecar 作为 linkable ABI 输入、object 作为 native link 输入接入同一路径。dependency-source 产物会把通用 `__cy_module_init` / `__cy_module_fini` 改写成 module-qualified lifecycle function，并通过 LLVM `global_ctors` / `global_dtors` 接到 native executable startup/shutdown；其它非 ABI-export function definition 会 internalize，避免普通 helper（例如 vararg print wrapper）在多个 object 中重复导出。`run` 与 `--dependency-object` 一样拒绝显式 `--dependency-source`。这一步已经覆盖“从源文件自动生成 object+sidecar、执行 dependency lifecycle，并参与 closed ABI materialization/link”的主路径；dependency-source 的 constructor manifest 若带来主模块 result variant 无法表示的新 actual，会被 collector 验证但不 materialize 到主模块 constructor table。`--dependency-source-imports` 则是更保守的 import 发现路径：它为入口文件可达的非 builtin import graph 生成 sidecar ABI；在 `build` 中，top-level function、imported class method 和 imported global storage 会进一步生成 object 并让主模块通过 external declaration 调用/读取这些 object，从而避免与现有 import 合入模型重复执行初始化。当前仍不是完整 import graph 自动拆分：constructor unknown result layout 还没有闭环。
- 对 `--dependency-source` / `--dependency-source-imports`，主模块 by-value result variant 无法表示的新 actual 仍只做 validation-only；但如果该 actual 只流入 `vref[Interface](t(args))`，owned-erased 路径会使用 sidecar materialized result layout 和 vref witness lookup，而不要求把 actual 加入主模块 by-value result variant。
- `skipped_linked_type_object_constructor_entries()` 会把 linkable/ABI-only constructor witness 中因主模块 by-value `variant[...]` 无对应 actual/result index 而保持 validation-only 的 entries 显式汇总为 `{target_key_hash, actual_type_id, helper, source result indices, table symbols, result layout metadata, reason}`。`link_support_into_module()` 会在 profiler 中记录 `support.interface_abi.skipped_constructor_entries` 事件，并在 manifest summary 里记录 `result_layout_count` / `merged_result_layout_count`，便于 build/ir profile 追踪 unknown constructor actual 是否已经具备 size/align/drop 信息。这不是 unknown result layout 的最终 ABI，只是后续 owned-erased result / result-layout manifest 设计的诊断和迁移入口；materializer 仍不扩展主模块 result storage。
- type-object constructor witness 已开始导出 result layout metadata：每个 constructor entry 的 actual class 会生成 `__cy_type_object_result_layout_{Module}_{Actual}`，schema 为 `{abi_version, actual_type_id, size, align, drop_fn}`，并进入 internal `__cy_type_object_result_layouts` / `__cy_type_object_result_layout_count` 与 module-qualified `__cy_module_{Module}_type_object_result_layouts` / `__cy_module_{Module}_type_object_result_layout_count` index。`drop_fn` 的 ABI 是 `void(i8*)`，只负责销毁 erased address 上的 concrete value，不负责释放 storage；当前 alignment 先按保守 8 字节导出。`cyc.interface_abi` collector 已能解析 typed pointer 和 opaque `ptr` IR 中的 result layout descriptor/header，并把它们纳入 `InterfaceAbiManifestCollection.result_layouts` / `result_layout_headers`；collector 还会按 `actual_type_id` 生成 `merged_result_layouts`，同一 actual type id 的 size、align 或 drop helper 不一致会在 support link 前报错。support link 现在会把 linkable dependency 中主模块尚未拥有的 merged result layout 克隆成主模块 internal descriptor（如 `__cy_linked_type_object_result_layout_{actual_type_id}`），并重写主模块 `__cy_type_object_result_layouts` / `__cy_type_object_result_layout_count` lookup index，使 owned-erased constructor call 能在最终 executable 中按 runtime actual type id 找到跨 object layout metadata；drop helper 以 `void(i8*)` declaration 引入，由后续 dependency object link 解析。该 merge/materialization 是后续 owned-erased result lookup 的前置索引；`type[Interface]()` 跨 object 返回主模块未知 concrete actual 时，仍需要后续 owned-erased result storage/ownership ABI，不能直接扩展 by-value `variant[...]`。
- owned-erased constructor result 的 runtime header 第一阶段已固定为 `{actual_type_id: i64, data: i8*, layout: result_layout*}`，ABI version 记为 `TYPE_OBJECT_OWNED_RESULT_ABI_VERSION = 1`。support runtime 暴露 `cy_type_object_owned_result_alloc(result*, layout*) -> i8*` 和 `cy_type_object_owned_result_destroy(result*)`：alloc 会校验 result layout ABI version、size 和 alignment，按 layout size/alignment 分配 erased storage，并写入 data / layout，但保持 `actual_type_id = 0` 直到 constructor helper 正常返回；失败时返回 null 并清零 header；destroy 会释放 data 并清零 header，且只有 `actual_type_id != 0` 时才调用 layout 的 `drop_fn` 销毁 erased value。codegen externs 已统一声明这两个 helper，LLVM codegen 也已有 `_type_object_owned_result_type`。MIR/codegen 内部已有 `__cy_type_object_owned_result` marker type、`TYPE_OBJECT_OWNED_RESULT_DESTROY`、`TYPE_OBJECT_OWNED_RESULT_FIELD`、`TYPE_OBJECT_OWNED_RESULT_VREF` 和 `TYPE_OBJECT_RESULT_LAYOUT_LOOKUP` opcode：layout lookup 会扫描当前 executable 的 `__cy_type_object_result_layouts` / `__cy_type_object_result_layout_count`，按 runtime actual type id 找到 result layout descriptor pointer；field opcode 会从 owned-result header 读取 `actual_type_id` / `data` / `layout`；vref opcode 会把 header data 指针和 actual type id 组合成 `vref[Target]` view，并通过 `__cy_vref_witness_lookup_entries` 按 `(target_key_hash, actual_type_id)` 查找 target vtable。scope cleanup 已能把 marker type 视为 owned resource，并可登记 owned result header 后复用 runtime destroy helper。`TYPE_OBJECT_CONSTRUCTOR_CALL` 现在也支持内部 `result_kind = "owned"` / `__cy_type_object_owned_result` 结果路径：命中 constructor table entry 后，用 entry 的 `actual_type_id` 查 result layout，调用 `cy_type_object_owned_result_alloc` 分配 erased storage，再复用现有 boxed constructor helper ABI 把 concrete value 写入 owned data buffer；helper 正常返回后由 callsite 把 entry 的 actual type id 写入 owned-result header。MIR lowering 侧已有一个显式内部开口：当 interface type-object constructor call 被标记为 owned result 时，会把 table-call result type 改为 `__cy_type_object_owned_result` 并在 opcode metadata 中写入 `result_kind = "owned"`；普通未标记调用仍保持 by-value `variant[...]`。该 marker 不是用户可见类型语法。这一步已经把 runtime/layout lookup/cleanup/codegen call 边界接通；语义阶段目前仍把 `type[Interface]()` 结果推断成当前可见 cases 的 by-value `variant[...]`，unknown concrete layout 的用户可见承载边界仍属于后续设计。
- `TYPE_OBJECT_OWNED_RESULT_VREF` 的 vtable 选择已经从旧的“枚举当前 HIR class map 后按 actual type id select”收缩到统一的 `__cy_vref_witness_lookup_entries` 扫描路径。该 lookup entry schema 为 `{target_key_hash, actual_type_id, vtable_ptr}`，由本模块生成 vtable 时填充；owned-result vref 会用 target key 和 header 中的 actual type id 查找 vtable，miss 时进入 `bad_type_object_owned_result_vref` trap。support link 会把可链接 sidecar 中外部可见 slot pointer 的 vref descriptor materialize 成主模块 lookup entry，使 owned-result -> `vref[Target]` 可以消费这类 linked witness。仍未完全闭环的是 native object 内部 slot array：如果 sidecar descriptor 只暴露 internal slot symbols，当前 materializer 会跳过，后续需要稳定外部 vtable handle、导出 slot array，或让 vref value 支持 descriptor-backed witness 表示。
- 分离编译的 dependency object 中，result-layout 的 canonical drop helper 可保持 internal。编译依赖时额外导出按 provider 身份和 actual type id 命名的转发函数；链接物化从 dependency IR 或可链接 sidecar 识别对应 provider，复制 descriptor 时指向该转发函数，避免丢失符号或被主模块同名 helper 抢占。已有外部 canonical 符号保持原分派；没有 provider 的旧 sidecar 继续沿用原处理。主模块需要复制 descriptor 且存在多个无法区分的 provider 时，显式诊断歧义。原 descriptor 格式与已有 canonical helper ABI 不变，新增符号作为可选能力。

- `vref[Interface](t())` / `vref[Interface](t(args))` 的第一条 owned-erased 主线已接通，其中 `t: type[Interface]`。语义阶段只在 vref construction 上把对应 interface type-object constructor call 标记为内部 owned result；普通 `type[Interface]()` 本身仍返回当前可见 concrete cases 的 by-value `variant[...]`。MIR lowering 会先把 owned constructor table call 结果写入 addressable hidden local，登记 `type_object_owned_result` cleanup，再通过 `TYPE_OBJECT_OWNED_RESULT_VREF` 生成非 owning vref view，使 view 的 object lifetime 由 hidden owned result 承担到当前 scope 结束。zero-cost EH 下，owned-result constructor table call 若候选 constructor 可能抛出，会把 boxed helper 调用 lowering 成 `invoke`，unwind edge 先执行 hidden owned result cleanup 再进入外层 catch/rethrow 路径；runtime owned-result header 用 `actual_type_id = 0` 表示 data storage 已分配但 object 尚未构造完成，因此 constructor 抛出时 cleanup 只释放 erased data，不调用 actual destructor。constructor table fast path 现在会先把每个 actual constructor case 的显式参数和 keyword 参数规范化成同一组 positional closed ABI 参数；显式参数必须消费同一批用户提供表达式且参数类型序列一致。default 参数只有在 table 只有一个 actual constructor case，或多 actual case 在同一 ABI 参数位置提供相同 side-effect-free literal 默认值且 closed 参数类型一致时，才会被补齐进 table 参数。其它多 actual case 的省略 default 参数、非 literal default 参数适配或 legacy explicit exception-state ABI 的 constructor 仍保持保守 fallback/拒绝边界。

- owned-erased constructor 可选使用版本化 fresh-storage 能力：新 provider 将旧 boxed helper 的本地身份、直接在最终存储构造的新 helper 与对应 result layout/drop 成对登记；调用方命中能力时整体选择该对，未命中时整体沿用旧 helper 和旧 layout。新 layout 的大小与对齐由目标 LLVM 常量布局表达式计算，成功构造后才激活 header 的析构。索引读取 provider 原始条目而非在调用方重建可抢占的函数地址，以避免动态符号替换后错配；旧 boxed helper 和旧 result-layout 格式保持不变。可链接 sidecar 的能力声明须校验函数签名、actual identity、provider 归属和只读表；旧 sidecar 或旧调用方继续走原路径。macOS 动态符号替换已实测，ELF/COFF 当前仅有目标文件级验证。该能力不解决普通 variant 的静态布局或含 owned 字段的 class 值复制。
- `vref[Interface](t(args))` owned-erased constructor table 若遇到多 actual 非 literal default 等不能形成统一 closed ABI 参数列表的路径，现在会在编译期报出 closed ABI constructor dispatch 诊断，而不是泄漏 MIR lowering 的内部异常。
- `build --dependency-source-imports` 已覆盖 `vref[Interface](t(args))` 消费 imported actual class 的第一条 native object 主线：主模块可以为本模块定义的 interface surface 生成 `(ImportedActual, Interface)` witness wrapper / vtable handle / lookup entry，constructor table entry 仍调用 imported actual 的 module-qualified boxed constructor helper，owned result layout 从 linkable sidecar materialize 到主模块 lookup index。因为 imported dependency object 不知道主模块的 interface slot instance，主模块 wrapper 在 externalized 路径下会优先调用 dependency 已导出的 concrete method ABI（例如 `dep__Dog__speak`），而不是引用不存在的 `dep__Dog__speak__iface_slot...` definition；非 externalized IR 路径则按当前 module 中实际存在的符号选择。若 imported actual 只能通过调用点专用泛函数实例满足 slot，而 dependency object 未导出对应 concrete ABI，仍需要后续的跨 object 泛函数实例化/export 策略。
- 同一路径也覆盖 imported `type[Interface]` 返回 hidden actual class 的情况：主模块不需要 import actual class 名称，只要 dependency sidecar 暴露 constructor helper、result layout 和 vref witness，`build --dependency-source-imports` 下的 `vref[Interface](choose()(args))` 就可构造 owned-erased object 并调用 interface slot。
- owned-result vref 作为 immediate dynamic receiver 时也进入 clean vref call 主线。`vref[Interface](t(args)).method()` 会取 clean slot 并生成 indirect `invoke`；如果当前 try scope 中有 hidden owned result cleanup，unwind edge 会先进入 `call_exception_cleanup` landing，销毁 owned result header/data，再 `cy_rethrow` 给原 active try landing 做 `except` 分发。clean wrapper 对 clean actual method 不再生成 wrapper 内 `invoke/resume`，只做直接 call/return；wrapper 本身没有 ownership cleanup，异常传播和 cleanup 由调用点的 `invoke` / cleanup landing 负责。
- HIR 语义层已有共享的 closed interface key helper：interface overload / return-only overload 检查与 hard requirement signature 匹配都使用结构化 type key，而不是各自手写 `repr(type)`。该 key 会递归编码 `vref`、`ref/cref`、container、callable、variant、generic class 和 associated type constrained target，并对 associated binding 名称排序。
- generic class/interface target 已支持显式 type argument 和默认 type argument 规范化：`vref[Consumer[int64]]` 与可默认闭合的 `vref[Consumer]` 都会落到 concrete target surface；未绑定的 `vref[Consumer]` 会编译时报错，包括 `list[T]` 这类嵌套 open signature。
- class-as-interface target 已支持 associated type runtime binding：interface-only class 可声明 required associated type，`vref[Readable[Item = int64]]` 会生成 keyed closed surface（例如 `Readable__Item_int64`），用绑定后的 slot signature 检查/实例化 actual method；`vref[Readable]` 在 required associated type 没有默认值时会编译时报错。普通 concrete class 仍不能声明未绑定 `type Item`，必须给出 `type Item = ...`。hard `@staticmethod @interface` requirement 也会参与 runtime target 的 closed 检查，并使用继承/target 中的 associated type binding 形成 closed static signature。hard associated type 声明本身也是 requirement，即使当前 instance/static slot 没有直接引用该 associated type，concrete actual 在实例化、`new`、placement new 或 `vref[Protocol](actual)` 时仍必须有默认值、base binding 或自身 `type Item = ...`。hard/soft 子接口继承父接口 associated requirement 时，可通过自身 `type Item = ...` 默认值或 `Base[Item = ...]` base binding 闭合 inherited slot；多父接口同名 associated type 默认值冲突时，本地 concrete binding 可作为显式消歧，否则报错。具体实现 class 直接继承 hard Protocol 时，也可用自身 `type Item = ...` 绑定闭合 requirement。vtable 构造和 slot index 查找都会消费同一份 keyed surface，避免后端回退 raw class surface。
- 跨模块 imported class interface / hard Protocol 的 keyed vref target 已覆盖主路径：当前 module 中出现 `vref[Readable[Item = int64]](box)` 或 `vref[Reader[int64]](box)` 这类 target 时，dependency walker 会把 imported owning interface surface 拉入 codegen class map，使 `Readable__Item_int64` / `Reader__int64` 能解析回原始 surface 并生成对应 vtable。
- 普通参数注解和泛型约束中的 associated type constrained class interface target 已按约束语义接入 class-constraint 单态化：`def f(x: Readable[Item = int64])` 接收满足该 binding 的 actual class value，并在函数体内按 actual class storage lower，而不是把参数装箱为 `vref[Readable]`。`def pick[T: Readable](x: T)` 这类未显式绑定的 generic constraint 会用 actual class 的 `type Item = ...` 闭合 requirement signature，再检查 actual method 参数/返回是否匹配。`isinstance(value, Readable[Item = int64])` 和 `match value: case Readable[Item = int64]: ...` 会使用同一份 keyed runtime satisfier cache 过滤 static class value、`vref[...]` actual type id 和 `variant[...]` active member；当 `variant[...]` subject 中只有部分 member 满足 constrained soft interface 或 hard `class ... (Protocol)` target 时，then branch / case body 内同一稳定 subject 会收窄到命中 member 组成的更小 `variant[...]`；`case Interface as item` 绑定同样使用该缩窄类型，运行期会把 active member 重新装箱进缩窄后的 subset variant。若只有一个 member 命中，则进一步收窄到该 member，可直接调用 member 的具体方法。
- associated type / generic runtime target 上的同名 overload 会保留原 method 的唯一 overload 后缀来生成 keyed interface clone，例如 `Parser__Item_int64__parse__ov1` / `Parser__Item_int64__parse__ov2`，避免多个 closed slots 在 vtable 中误指向同一个 wrapper。
- closed interface by-value class 参数已按 exact storage 检查：`@interface def f(self, x: Base)` 只接受 exact `Base` value；传入 `Derived(Base)` 需要显式使用 `vref[Base]`、`ref[Base]` / `cref[Base]` 或封闭的 `variant[...]`。vref wrapper 会把 slot ABI 的 class value spill 成真实 method lowering 所需的地址参数。
- closed interface `variant[...]` class 参数和返回值按 exact member storage 装箱：`variant[Base, Derived]` 接收或返回 `Derived` 时选择 `Derived` member，而不是先按 `Base` 子对象切片；`variant[Base, Other]` 不接受 `Derived(Base)`，除非显式加入 `Derived` member 或改用 `vref[Base]` / `ref[Base]` / `cref[Base]`。
- closed interface `ref[Base]` / `cref[Base]` 参数已覆盖显式 base view 边界：调用点可用 `ref(derived)` 显式形成 `ref[Base]` view，或让 `cref[Base]` 参数按现有只读借用规则自动绑定 `Derived(Base)` lvalue；两者都覆盖多继承非首基类场景，slot wrapper 会沿用普通 ref/cref 的 base pointer adjustment，并保持 `ref` 写回原对象的 Base 子对象。
- interface-only class layout 判定已有集中 helper：无实例字段、base 也都是 interface-only、成员只包含 `@interface` method / associated type / constructor 的 class 不贡献 object storage layout；作为非首基类时 field offset 固定为 0，纯接口 diamond 不触发 storage shared-ancestor 冲突，但仍贡献 instance interface surface 和 vtable slots。
- closed interface by-value class 返回值同样按 exact storage 检查：`@interface def make(self) -> Base` 不能直接返回 `Derived(Base)`，应显式返回 `vref[Base]` 或封闭 `variant[...]`。
- closed interface callable 参数和返回值已支持当前稳定的 runtime callable ABI：`@interface def run(self, f: callable[[int64], int64])` 可经 `vref` wrapper 传递并间接调用，`@interface def get(self) -> callable[[int64], int64]` 可经 `vref` wrapper 返回并在调用点间接调用；callable 参数/返回内部仍递归执行 closed signature 检查，包含 `A | B` union 这类 open 成分会被拒绝。`callable[[Box], R]` 或 `callable[[...], Box]` 这类 by-value class callable 即使 `Box` 可由默认泛型参数闭合，当前也会在 `@interface` 签名校验阶段拒绝；`callable[[ref[Box]], R]` / `callable[[cref[Box]], R]` 这类 class view 参数也会拒绝，避免 wrapper 转发 callable value 时丢失 ref/cref class 参数 ABI 元数据。已验证的 class callable 替代边界是 `callable[[vref[Box]], R]` 和封闭 `variant[...]`。
- module-level `@interface` function 直接调用已按 closed ABI 检查；显式存入 runtime `callable[...]` 时也会检查当前稳定 callable ABI 边界。`@interface def take(x: Base)` 不能存成 `callable[[Base], int64]` 后间接调用；应改成 `callable[[vref[Base]], int64]` 或封闭 `variant[...]`。
- `@interface def f(self, x: vref[Base])` 已覆盖显式 dynamic derived 边界：调用点必须显式构造 `vref[Base](derived)`，slot 内部再按 `Base` 的 instance interface surface 动态派发。
- `type[Interface]` 第一阶段已作为 interface type-object 约束接入：`t: type[Speaker] = Dog` 会检查 `Dog` 满足 `Speaker` 的 soft interface surface 或 hard Protocol requirements，并在运行期值中保留 `Dog` 的 actual type id；`type[Readable[Item = int64]]` 会按 associated binding 过滤 actual class。该值可存储、传参、返回和比较；同一 constrained interface type-object 值（例如局部 `t: type[Readable[Item = int64]]`）在赋值和返回时保持 exact binding，不会被重新当成 actual class 去 structural 检查。`type[Interface]` 上的 `@staticmethod @interface + ...` requirement 已支持第一阶段 static witness dispatch：MIR 会读取 runtime type id，并在当前 executable 可见、以及 imported function / imported module 依赖可达且满足 target/binding 的 actual class cases 中分派到对应 staticmethod；soft static-only interface 与 hard Protocol static requirement 都走该路径，closed ABI 参数/返回检查仍按 requirement signature 执行。interface type-object variable 上的 `t()` dynamic construction 已支持第一阶段 runtime type-id constructor dispatch：编译器枚举当前 executable 可见、以及 imported function / imported module 依赖可达且满足 target/binding 的 concrete actual class cases，按 actual type id 调用对应 constructor，并返回这些 concrete result members 组成的 `variant[...]`；hard Protocol class 和 soft interface-only class 本身都不作为可构造 case。每个使用到的 static witness dispatch site 会生成 internal static witness table descriptor：`__cy_type_object_static_witness_{Target}_{Method}_{N}`，schema 为 `{abi_version, target_key_hash, member_key_hash, entry_count, entries_ptr}`，entry 为 `{actual_type_id, erased_function_ptr}`；`target_key_hash` 和 `member_key_hash` 使用稳定 deterministic ABI hash，不依赖 Python 进程内 hash。module 内同时生成 `__cy_type_object_static_witness_tables` / `__cy_type_object_static_witness_table_count` 作为当前 executable 的 internal static witness descriptor index，并额外生成 module-qualified external discovery index：`__cy_module_{Module}_type_object_static_witness_tables` / `__cy_module_{Module}_type_object_static_witness_table_count`。每个 interface type-object constructor dispatch site 会生成 internal constructor table descriptor：`__cy_type_object_constructor_witness_{Target}_{N}`，descriptor schema 同上，其中 `member_key_hash = 0`，entry 为 `{actual_type_id, result_variant_index, erased_boxed_constructor_helper_ptr}`。boxed helper symbol 由 `type_object_constructor_helper_symbol()` 生成，identity 由 origin module、actual class 和 constructor closed argument ABI key 决定，例如 `case` module 中无参 `Dog` 构造为 `__cy_type_object_constructor_box_case_Dog_noargs`；它不包含 table ordinal 或 `result_variant_index`。当前函数 ABI 为 `void(i64* tag_ptr, i8* data_ptr, i64 result_index, ...closed_ctor_args)`：helper 写入 tag、在 actual class 所在 helper 内构造 concrete object，并把 concrete value 写入调用点提供的 variant data buffer；无显式 constructor 的 zero-init case 也会生成 helper。boxed helper definition 当前使用外部可见 linkage，供后续跨 object link 解析 helper pointer。module 内同时生成 `__cy_type_object_constructor_tables` / `__cy_type_object_constructor_table_count` 和 module-qualified external discovery index：`__cy_module_{Module}_type_object_constructor_tables` / `__cy_module_{Module}_type_object_constructor_table_count`。两类 descriptor 当前 `abi_version = 1`，descriptor 本身仍是 internal constant，由 external discovery index 间接暴露地址；module manifest 会同时记录 static/constructor index 指针和数量。当前 runtime case selection 会读取 descriptor `entry_count` 并扫描 entry array 的完整 payload，而不是按编译时 case 数展开：static dispatch 在 actual static method 与 requirement slot 具有完全一致 closed ABI、且不需要 legacy explicit exception-state ABI 时，会直接 bitcast entry 中的 erased function pointer 并调用；actual 方法需要额外默认参数适配、或调用点需要 explicit exception-state 时，仍 fallback 到当前 executable 编译期生成的 case body。constructor dispatch 在所有候选 constructor 都可由同一组规范化参数调用、且不需要 legacy explicit exception-state ABI 时，会读取 entry 的 `result_variant_index` 和 erased boxed helper pointer，匹配 actual type id 后 bitcast helper 并调用，由 helper 完成 construction 和 variant data boxing；constructor 需要非 literal default 参数适配、或需要 explicit exception-state 时仍 fallback 到当前 executable 编译期生成的 case body。support link 会把 linkable dependency IR 中同一 static ABI group 的 entries materialize 到主模块 descriptor，因此 static table 可以消费 dependency manifest discovery 的结果。constructor table 也有安全 materialization pass，但只能使用主模块 constructor table 已经拥有的 actual/result index，也就是主模块 result `variant[...]` 已能表示的 layout；它不会扩展出新的 result member。dependency IR 若暴露主模块未知的 constructor actual，因为当前 `type[Interface]()` 返回 by-value `variant[...]`，主模块没有该 concrete class layout，support link 只验证该 entry 并保留在 dependency自身表中，不把它 materialize 到主模块 table；若这样的 type id 真的流入主模块 callsite，当前边界仍会走 table miss/trap，而不是构造未知 layout。后续要完成真正跨 object constructor materialization，需要先设计能承载 unknown concrete layout 的返回/ownership 边界，或引入独立的 result-layout manifest。
- soft `@interface + ...` 缺失实现会生成 unimplemented trap stub；回归测试已覆盖可执行文件运行到该 slot 时以非零状态 abort。
- soft interface 的同名签名不兼容实现也不会误填 vtable；该 slot 会按 missing implementation 生成 unimplemented trap stub。

仍需后续补齐的深水区：

- `@interface` closed signature 检查目前覆盖 method-level generics、`*args` / `**kwargs`、无注解参数、无默认值的裸泛型 class target，以及参数/返回/容器/callable/type-object 内部的 union constraint；可默认闭合的裸泛型 class target 会规范化为显式 generic class target。更复杂的派发表面和 FFI export ABI 仍需继续补齐。
- static interface member 已支持静态已知 `type[Class]` value 调用、`variant[type[A], type[B]]` runtime tag 分派，以及 soft/hard `type[Interface]` 的第一阶段 runtime type-id static witness dispatch；`type[Interface]()` 也已支持同一类 runtime type-id constructor dispatch。当前实现枚举 current executable 可见及 imported dependency module 中的 satisfier classes 生成 static/constructor witness entries；module-qualified external discovery index、module manifest、manifest index 和 Python 侧 manifest collector 已作为跨 object 枚举入口生成。static witness dispatch 在精确 closed ABI 的常规路径下已直接调用 table entry 中的 erased function pointer；需要 wrapper/default-arg 适配或 legacy explicit exception-state ABI 的路径保留 case body fallback。dynamic constructor dispatch 在参数可规范化为同一组 closed ABI 参数、且无 legacy explicit exception-state 的常规路径下已直接使用 table entry 的 boxed constructor helper pointer 和 result index 完成构造与 variant data boxing；helper identity 稳定在 origin module + actual class + constructor argument ABI key，`result_index` 是 entry/callsite payload，helper definition 已外部可见。复杂 constructor 路径仍保留 case body fallback。static witness dispatch 与 dynamic constructor dispatch 均已覆盖 imported function、传递 imported function 和 namespace import 返回隐藏 actual `type[Interface]` 的主路径；post-inference dependency walker 也会追踪 static witness cases 中的 actual class / method owner，保证 imported function 暴露的 witness entry 有对应 method definition 可降低。Python 侧 collector 已能把多个 module/object 的 type-object static/constructor dispatch entries 按 ABI identity 合并并检测冲突：constructor merge 允许同一 helper 在不同表中带不同 result index，并把这些 index 作为 summary payload 保留。support link API 也能接收真实 dependency IR modules、可链接 object sidecar ABI modules、import graph source sidecar ABI modules 和 ABI-only IR modules；其中 dependency IR / object sidecar ABI / import graph source sidecar ABI 的 static merged entries 已可 materialize 成主模块 executable table，constructor merged entries 只在主模块已有 actual/result index 时安全归一到主模块 result index，ABI-only IR 保持 validation-only；dependency IR 或 object sidecar 若带来主模块 result variant 无法表示的 constructor new actual，会保持 validation-only 且不扩展主模块 constructor table。CLI 已有显式 IR 输入、`--dependency-object` + sidecar discovery、`--dependency-source` 自动生成 object+sidecar 并执行 dependency lifecycle，以及 `--dependency-source-imports` 的 import graph sidecar 发现；`build --dependency-source-imports` 已覆盖 top-level function、imported class method 和 imported global storage import graph 的 external declaration + object link 雏形。后续仍需把它提升为完整 import graph object split / external stub 策略，并补齐 constructor 跨 object new actual 的非 by-value-variant 安全 ABI 边界。
- vtable surface key 已有按 target/generic/associated type binding 的运行时 key，HIR 层 schema 已文档化并接入主要语义检查；imported keyed interface target 的当前 executable codegen 主路径已可解析 owning surface；当前 executable 内 vtable / wrapper / trap 符号命名、最小 witness descriptor global、internal index、module-qualified external discovery index、module manifest、manifest index 和 manifest collector 已集中到 ABI helper 并有 schema 回归，当前 support link 路径也会执行 collector 校验。collector 已有 type-object dispatch merge summary 和冲突检测，support link API 已有 dependency IR / linkable object sidecar / dependency source / import graph source sidecar / ABI-only IR modules 的消费入口；后续仍需把该入口提升到真正的 import graph 自动拆分策略，并把 ABI 版本演进策略稳定到可导出 ABI 级别。
- `isinstance(value, Interface[Assoc = T])` 与 `match value: case Interface[Assoc = T]: ...` 已覆盖普通 class value、`vref[...]` 和 `variant[...]` 主路径；HIR flow/narrowing 计算会保护当前 definite-assignment snapshot，避免 keyed interface satisfier 推断污染分支内局部变量状态。constrained soft interface 与 hard Protocol target 已支持稳定 subject 和 `case Interface as item` 绑定的分支内收窄：单 member 命中收窄到该 member，多 member 命中收窄到保持原顺序的更小 `variant[...]`。`if/elif/else` 链中的 `isinstance` 也会做路径内负向收窄：then 分支取命中 member，else / 后续 elif 路径取未命中 member，并可继续被后续 `isinstance` 细分。稳定 subject 在路径内被写入后会失效旧 narrowing，并回到该 lvalue 的真实 storage type；第一阶段覆盖 name、class field 和当前可寻址 subscript（例如 `list[i]` / `dict[k]` / `array[i]`）。后续若引入更强的 narrowing 语义，还需要单独设计分支后 binding 合并和非稳定表达式的收窄规则。

## 后续问题

- closed `Base` by-value 第一阶段已禁止隐式 derived-to-base slicing；若未来需要 slicing，应设计显式转换语法和 copy/destroy 规则。
- soft interface 缺失实现第一阶段固定为 unimplemented trap stub；后续可考虑在显式 `vref[Target](actual)` witness 生成点提供 opt-in warning，但不改变当前 ABI。
- `@const @interface` 第一阶段作为普通 `vref` 可调用 slot，并在 key 中保留 const receiver 位；后续若引入 `cvref[T]` / readonly vref，需要定义其与现有 const slot 的 ABI 兼容关系。
- module-level `@interface` 已用于固定 ABI module function；是否进一步作为 FFI export marker 仍需单独设计。
- `type[Interface]` 的第一阶段 static witness dispatch 和 dynamic constructor dispatch 已可用，并已有 internal static witness table / dynamic constructor table descriptor、当前 executable index、module-qualified external discovery index、module manifest、manifest collector merge summary 和基于 descriptor entry 的 runtime case selection；static witness 的精确 closed ABI 路径已直接调用 entry function pointer，且 linked dependency IR 的 static entries 已能 materialize 到主模块 table。constructor 的常规路径也已使用 entry boxed helper pointer 和 entry-local result index 完成 result boxing，constructor boxed helper 已采用 module-qualified external definition；support link 已有 constructor materialization 入口，但只能保留主模块已有 actual/result index，不能新增未知 result layout。跨 object 加入主模块未知 actual 仍受 by-value `variant[...]` storage 限制，这类 constructor entry 当前只做 validation，不扩展主模块 table。真实 native object 自动 discovery policy、constructor 跨 object result ABI、以及更强的分支后 binding 合并 / 非稳定表达式 narrowing 语义仍需要单独设计。
