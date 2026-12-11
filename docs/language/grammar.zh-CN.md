> **语言 / Language**: [English](grammar.md) · **简体中文**

# Cy 语言语法设计

## 设计哲学

- **句法**: 类 Python（缩进敏感、简洁可读）
- **语义**: 类 C++（RAII、确定性析构、值语义）
- **泛型**: 所有普通函数默认都是模板函数，类型注释 = 约束，非强制声明；`@interface` 是显式 closed ABI 边界
- **引用/指针**: 显式 `ref[T]` / `cref[T]` / `uref` / `vref[T]` 管理引用，`variant[A,B]` 管理封闭类型集合

### 防回退规则

下面几条是语言级设计决定，不是当前实现的临时 workaround；后续修改 parser、HIR、MIR 或测试时不应退回旧语义：

- `class C(A, B, ...)` 支持多个名义基类；`class` 同时定义名义类型和接口表面。只包含接口 slot 的 class 不应被当作“占 layout 的假基类”来特殊回退；实现可以对 diamond、重复祖先或无消歧语法的布局给出明确诊断，但不能整体退回“最多一个名义基类，其余只能是 protocol”。
- 引用捕获闭包可以逃逸，包括作为返回值、赋值给外层变量、传参、进入 `list` / `tuple` / `dict` value 等容器后再间接调用。`nonlocal` / 显式引用捕获不延长目标生命周期，安全由用户负责；编译器不做 Rust 式借用逃逸禁止。
- 不做普通分支赋值的自动 variant 合流。需要同一 storage 保存多种类型时，必须在第一次写入或分支前显式声明存储类型，例如 `value: A | B`、`value: variant[A, B]`、`value: tuple[A, int64] | tuple[B, int64]` 或 `value: variant[tuple[A, int64], tuple[B, int64]]`。函数形式参数和泛型约束中的 `A | B` 仍是静态联合约束，不是 tagged storage。

---

## 1. 类型系统

### 1.1 内建基本类型

```Python
int8    int16    int32    int64
uint8   uint16   uint32   uint64
float32 float64
bool
str                  # UTF-8 编码，不可变
NoneType             # 多义类型，全局唯一实例 None
```

### 1.2 内建集合类型

```Python
list[T]              # 动态列表（类似 std::vector / Python list）
dict[K, V]           # 字典 / 哈希表
set[T]               # 集合（不重复元素）
tuple[T1, T2, ...]   # 元组（异构定长）
Class[T1, T2, ...]   # 显式泛型类实例类型，可嵌入变量、字段、返回值和容器元素注解
ilist[T]             # 初始化列表（[ ... ] 字面量的内部类型，无独立类型，由上下文决定最终类型）
slice                # 切片：通过 a:b、a:b:c 语法创建，持有 start/stop/step
```

### 1.3 引用类型

```Python
ref[T]                    # 引用：可空 (None)、可重新绑定、支持指针运算
                          #   解引用使用 () 操作符：x() 获取指向的值
                          #   x + 1 做指针运算（移动到下一元素）
                          #   不拥有指向的对象，离开作用域不触发析构
                          #   None 表示空引用

cref[T]                   # 常量引用：编译期确定绑定目标，不可重新绑定
                          #   自动解引用（像 C++ T&），不可做指针运算
                          #   不拥有指向的对象，离开作用域不触发析构
                          #   不可为 None

uref                      # 无类型引用：可空、可重新绑定、无静态类型、无 vtable
                          #   不可直接解引用、访问字段或调用方法
                          #   主要用于 FFI、allocator、runtime 内部和类型擦除句柄

vref[T]                   # 虚引用：可空、可重新绑定，底层为 object ptr + 针对 T 的 vtable
	                          #   不拥有指向的对象，离开作用域不触发析构
	                          #   只能调用 T 的 instance @interface surface 中声明的方法，动态调用走 vtable
                          #   T 可以是普通 class、软接口 class 或 Protocol marker 标记的硬接口 class
                          #   对象本体不携带 vptr；只在构造 vref[T] 时携带 vtable
```

### 1.4 其他复合类型

```Python
variant[A, B, ...]        # 封闭类型集合：带标签的联合体，持有 A、B… 之一
                          #   分派基于编译期已知的候选集合，语义上是静态封闭派发
                          #   若需要运行期动态行为，可通过 variant[...] 的类型描述查表
                          #   vtable attached 到匿名 variant[...] 类型上，而非具体对象上
                          #
                          # 特殊形式：
                          #   variant[T, None]  = optional[T]
                          #   variant[A, B, None] = optional[A, B]
                          #   optional[T] 是 variant[T, None] 的语法糖

array[T, N: const[uint64] = ...]
                          # 定长数组，N 为编译期常量
                          #   缺省值为 ...（哨兵），表示由实例化时确定
                          #   类型声明中不可省略 ...：array[int64, ...]
const[T]                  # 编译期常量：初始化表达式必须纯编译期求值
```

### 1.5 类型即约束（Duck Typing + 结构类型）

- **无类型注释** → 纯鸭子类型，编译期在实例化时检查
- **普通函数/普通方法中的类型注释** → 该注释是**约束**，实参必须结构化兼容约束类型
- **`@interface` 方法中的类型注释** → 该注释是 closed ABI 类型，不是约束；参数和返回值按注解的实际 storage/view ABI 固定

```python
# 纯鸭子类型：a, b 只要支持 + 操作即可
def add(a, b):
    return a + b

# 约束版本：a, b 必须支持 int64 的全部操作
def add_i64(a: int64, b: int64) -> int64:
    return a + b
```

普通函数的返回注解也保持约束语义：函数体实际返回表达式决定该函数实例的返回 ABI，注解只检查返回值是否满足约束。若需要稳定、可放入 vtable 或静态接口表面的 closed ABI，必须显式使用 `@interface`。

### 1.6 `|` 语法：约束上下文 vs 类型上下文

`A | B` 在不同上下文中语义不同：

**存储类型上下文（变量/字段/返回值声明）**: `A | B` 等价于 `variant[A, B]`

```python
x: int64 | float64 = 42          # x 是 variant[int64, float64]
x: int64 | float64 | str          # variant[int64, float64, str]

# 显式声明后，后续赋值共享同一份 tagged storage
value: A | B
if cond:
    value = A()
else:
    value = B()

# 也可以在完整控制流的第一次写入处声明
if cond:
    value2: A | B = A()
else:
    value2 = B()

# 嵌套 variant 同样必须显式声明；不会从分支自动推断
pair: tuple[A, int64] | tuple[B, int64]
if cond:
    pair = (A(), 1)
else:
    pair = (B(), 2)

pair2: variant[tuple[A, int64], tuple[B, int64]]
if cond:
    pair2 = (A(), 1)
else:
    pair2 = (B(), 2)
```

当前实现已支持 `variant[A, B](value)` 的构造、静态类型检查和 primitive/value/class-value runtime lowering：`value` 必须可赋给至少一个 member，构造表达式会记录选中的 member index，并 lower 为 `{ i64 tag, [max_member_size x i8] data }` 值。`None` member 也已支持：`variant[T, None](None)` / `optional[T] = None` 只写入对应 tag，不写 data。class value member 会按值拷贝进 variant data；若 member 类型定义了 `__del__`，局部 variant 在作用域退出、`return` 或异常 cleanup 路径上会按 runtime tag 调用当前 member 的析构函数。变量声明、重赋值和 return 的存储类型若是 `variant[...]`、`optional[...]` 或 `A | B`，HIR/type inference 会把普通 member value 自动装箱为 `HirVariantConsExpr`；函数参数位置的 `A | B` 不表示存储型 variant，若参数需要 runtime tag，必须显式写 `variant[A, B]` 或 `optional[...]`。嵌套 variant/union 会在类型解析阶段规范化：递归展开 `variant[...]`、存储上下文中的 `A | B` 和 `optional[...]`，并按从左到右的首次出现顺序去重；例如 `variant[int64, variant[float64, bool], int64]` 等价于 `variant[int64, float64, bool]`，`optional[optional[int64]]` 等价于 `variant[int64, None]`。这个顺序也是 runtime tag 的顺序，因此重复 member 不会引入新的 tag。当前 `type(variant_value)` 会根据 tag 返回实际 member 的稳定 type id，`isinstance(variant_value, T)` 会根据 tag 做运行时判断。

这里的“存储类型上下文”特指需要真实保存值的类型位置，包括局部变量、module/global storage、class field、容器元素、函数返回类型以及已经显式声明过的变量重赋值目标。只要类型位置需要 runtime storage，`A | B` 就是 tagged `variant[A, B]`，不是函数参数那种静态约束。分支中的 `value = A()` / `value = B()` 不会自动合流推断为 variant；必须在第一次写入处或路径分叉前显式声明 `value: A | B`、`value: variant[A, B]` 或对应的嵌套 variant 类型。所谓“第一次使用”指第一次让该名字/字段/容器元素承担多候选 storage 语义的位置：声明可以单独出现在控制流之前，也可以和完整控制流中的第一次赋值合并出现，但不能先让编译器推断成普通单一类型，再期待后续分支自动升级为 variant。

这是一条语言级规则，不是当前实现的临时限制：编译器不应为了“更聪明”而重新引入普通分支赋值的自动 variant 合流。需要 tagged storage 时，程序必须先有显式类型表面，之后的赋值、return、容器元素写入再按该表面装箱。嵌套形态同样如此，例如 `tuple[A, int64] | tuple[B, int64]`、`list[A | B]`、`dict[str, A | B]` 都以声明处的存储类型为准；嵌套 member 可以继续展开和规范化，但触发点仍必须是显式 storage 类型声明。实现层也不得从 tuple return、container literal 或 name-ref 分支来源自动合成新的 owned variant storage；这些路径只能消费已经声明好的 storage 类型并执行装箱。

variant 方法派发当前支持第一阶段的封闭静态派发：若 `variant[A, B, ...]`、`variant[ref[A], ref[B], ...]`、`variant[cref[A], cref[B], ...]` 或 `variant[vref[A], vref[B], ...]` 的所有 class member 都能静态解析同名方法，且返回类型一致，则 `value.method(args...)` 会按 runtime tag 解出 active member 并调用对应方法；如果任一 member 缺少该方法或返回类型不兼容，编译期报错。`variant[A, B]` 直接持有 class value 时，method receiver 会指向 variant data 中的 active member，因此可变 method 会写回 variant 内对象，而不是写入临时副本。

**约束上下文（函数形式参数/泛型约束）**: `A | B | C` 作为**可选类型组合**，编译器接受所有可能类型的并集：

```python
# 约束: value 可以是 int64 或 float64；它本身不是 tagged variant
def f(value: int64 | float64):
    pass

f(42)                            # ✓ int64
f(3.14)                          # ✓ float64
f(variant[int64, float64](42))   # 错误：不会隐式 unwrap tagged value
```

对于 `A | B | C` 约束，调用解析和泛型约束可把实参类型分别匹配到 `A`、`B` 或 `C`。这和变量声明中的 `A | B | C` 不同：变量声明需要实际存储一个值，因此使用 `variant[A, B, C]` 的 tagged representation。

若包含 `None`，如 `A | None`，函数参数语义仍是“允许 `A` 或 `None` 作为实参”；若要在函数体内保存并通过 tag 判断当前是哪一种，参数应写成 `optional[A]` 或 `variant[A, None]`。

当前普通函数、普通方法和 module namespace 调用中的参数 `A | B` 会按实参类型做静态特化/monomorphization：函数体内看到的是具体实参类型，不携带 runtime tag，也不使用 `variant[A, B]` ABI。运行时 tagged 参数必须写成 `variant[A, B]` / `optional[...]`。函数值类型 `callable[[A | B], R]` 是边界特例：callable storage 中仍记录“参数可为 A 或 B”的约束，但实际函数值 ABI 会把该参数 lowering 为 tagged `variant[A, B]`；间接调用 `f(arg)` 会在调用点把 `arg` 装箱为 variant，callable thunk 再按 runtime tag 解包 active member，并分派到对应的静态特化函数实例。多个 union 参数按各自 tag 的笛卡尔组合分派。这样普通直接调用仍保持 monomorphized ABI，只有函数值边界承担 tagged dispatch 成本。

因此同一个文本 `A | B` 的含义由语法位置决定：出现在函数形式参数或泛型约束中是静态联合约束；出现在变量、字段、返回值、容器元素、type alias 等存储类型位置中是 `variant[A, B]`。后续实现和文档示例不得把这两种语义混写；尤其不能把 `def f(x: A | B)` 解释成“参数 ABI 是 tagged variant”，也不能把 `x: A | B` 解释成“只是接受 A 或 B 的静态约束”。

### 1.7 None — 多义空值

- `None` 是 `NoneType` 的全局唯一实例，表示「无值」
- 可赋值给任意 `ref[T]`、`uref`、`vref[T]` 表示空引用
- 不可赋值给 `cref[T]`
- 可出现在 `variant` 中：`variant[T, None]` 即 `optional[T]`
- 在约束上下文中，`None` 可直接作为实参传入

```python
# None 作为空引用
p: ref[int64] = None        # 空引用
if p != None:
    print(p())

u: uref = None              # 空无类型引用
v: vref[Animal] = None      # 空虚引用

# None 在 variant 中
opt: optional[int64] = None  # 等价于 variant[int64, None](None)
opt = 42                     # 现在持有 42

# 参数中需要 runtime tag 时使用 optional / variant
def maybe(x: optional[int64]):
    if x == None:
        print("nothing")
    else:
        print("got:", x)

maybe(42)                    # "got: 42"
maybe(None)                  # "nothing"
```

### 1.8 反射：type、isinstance 与 hasattr

`type(expr)` 在编译期获取表达式的静态类型；若类型不确定（如 variant），则在运行时返回实际持有的具体类型。

`isinstance(expr, T)` 判断 expr 的类型是否兼容 T：
- **编译期可确定** → 静态消解，无运行时开销
- **编译期不确定**（如 `variant[A, B]`） → 运行时通过 variant 标签动态检查

```python
def describe(x: variant[int64, float64, str]):
    if isinstance(x, int64):
        print("int:", x)
    elif isinstance(x, float64):
        print("float:", x)
    else:
        print("str:", x)

# variant 的 isinstance 走动态检查
v: variant[int64, float64] = 42
t = type(v)                  # 运行时返回 int64 或 float64
```

当前实现已支持静态类型上的 `type(expr)` 和 `isinstance(expr, T)`：`type(expr)` lower 为稳定的编译期 type id；`isinstance` 在编译期消解 primitive、class 同类型和 class 继承链兼容关系，例如 `isinstance(Child(), Base)` 为 `True`。`type(ClassName)` 返回对应 runtime type object 的稳定 type id。

`Protocol` 是内建 marker class；`class Interface(Protocol): ...` 的 type object 仍是 class/interface surface 的 runtime type object，而不是独立 `protocol` 声明对象。`type[Interface]` 变量保存 actual class 的 runtime type id，例如 `t: type[Speaker] = Dog` 会保留 `Dog` 的 type id，并按 `Speaker` 的 interface / hard Protocol requirement 检查赋值；`type[Interface[Assoc = T]]` 会按 associated binding 过滤 actual class，并在同一 constrained type-object 值赋值、传参或返回时保留 exact binding。若 soft interface 或 hard Protocol 声明了 `@staticmethod @interface + ...` requirement，则 `t.static_member(...)` 第一阶段会按 runtime type id 在当前 executable 可见、以及 imported dependency module 可达且满足该 interface target 的 actual class cases 中分派到对应 staticmethod；该 imported 主路径覆盖直接 imported function、传递 imported function 和 namespace import。参数和返回值仍按 requirement 的 closed ABI 检查。`t()` 这种 interface type-object dynamic construction 第一阶段会按 runtime type id 分派到当前 executable 可见或 imported dependency module 可达、且满足 target/binding 的 concrete actual class constructor，并返回当前调用点 result `variant[...]` 能表示的 concrete cases；hard Protocol class 和 soft interface-only class 本身都不作为可构造 case。跨 object sidecar 中只验证但无法放入该 result `variant[...]` 的 constructor actual 不会被隐式加入返回类型。

对 `ref[T]` / `cref[T]`，`type(expr)` 和 `isinstance(expr, U)` 使用 annotation 中的 `T` 作为反射表面。`vref[T]` 会读取 vtable 中记录的实际对象 type id：因此 `vref[Base](Child())` 的 `type(...)` 是 `Child`，`isinstance(..., Base)` 和 `isinstance(..., Child)` 都为 `True`。`isinstance(value, Interface)` 会按 class inheritance / interface surface 兼容关系判断；静态 class value、`vref[Interface]` 和 variant member 都可作为判断来源。`Interface[Assoc = T]` 这类 associated type constrained target 会使用 keyed runtime satisfier cache，因此只匹配满足对应 associated binding 的 actual class；当 subject 是 `variant[...]` 且只有部分 member 满足该 constrained soft interface 或 hard `class ... (Protocol)` target 时，`if isinstance(...)` then branch 或 `match value: case Interface[...]:` case body 内再次读取同一稳定 subject，会收窄到命中 member 组成的更小 `variant[...]`；`case Interface[...] as item` 的绑定也使用该缩窄类型，并把 active member 装入缩窄后的 subset variant。`if/elif/else` 链也会做路径内负向收窄：else 和后续 elif 路径会排除前面已失败的 interface member 集合，并可继续被新的 `isinstance` 细分。若稳定 subject 在路径内被重新写入，旧 narrowing 会失效，后续读取回到该 lvalue 的真实 storage type；当前覆盖 name、class field 和可寻址 subscript（例如 `list[i]` / `dict[k]` / `array[i]`）。若只有一个 member 命中或剩余，则进一步收窄到该 member，可直接调用 member 的具体方法。对于 primitive/value/class-value variant，`type` / `isinstance` 会读取 runtime tag；对于 `variant[ref[A], ref[B]]`、`variant[cref[A], ...]`、`variant[vref[A], ...]` 这类引用形态的 class member，tag 判断基于 member annotation 的对象类型：`variant[ref[Child], ref[Other]]` 可被 `isinstance(value, Base)` 命中，但 `variant[ref[Base], ref[Other]]` 中装入 `ref(Child())` 时不会反推出 `Child`，因为普通 `ref[Base]` 不携带实际对象 type descriptor。

`hasattr(expr, "name")` 对静态类型可确定的表达式会静态消解。对 class 类型，它检查该类型以及基类链上的字段和方法；对 `ref[T]` / `cref[T]` / `vref[T]`，它使用注解中的 `T` 作为可见成员表面。也就是说，`vref[Base](Child())` 上的 `hasattr(x, "child_only")` 为 `False`，因为 `vref[Base]` 的静态可见接口是 `Base`；`vref[Interface]` 按 `Interface` 的 class interface surface 判断，不暴露实际 class 字段。若 target 是 `vref[Interface[Assoc = T]]` 这类 constrained class interface，`hasattr` 使用 keyed surface，只暴露绑定后的 interface slots。primitive 的 `__str__` 视为总是存在，此外会按 grounding 中登记的 primitive method 表面判断，例如 `str` 的 `byte_at` / `byte_slice` / `codepoint_at` / `codepoint_len` / `grapheme_len`。对当前已支持的 primitive/value variant，`hasattr(variant_value, "name")` 会读取 runtime tag，并按当前持有 member 的规则返回结果；这只是反射查询。

### 1.9 引用转换与生命周期

安全转换：

```python
d = Dog()

r: ref[Dog] = ref(d)                 # lvalue T -> ref[T]，显式
c: cref[Dog] = d                     # lvalue T -> cref[T]，可自动绑定
u: uref = r                          # ref[T] -> uref，安全擦除类型
v: vref[Animal] = vref[Animal](d)    # T/ref[T] -> vref[Animal]，显式动态引用
```

`vref[T]` 严格按照注解类型 `T` 的 instance `@interface` surface 构造动态调用表。即使传入的是 `Dog`，`vref[Animal](d)` 的可调用方法集合也由 `Animal` 决定，不会展开成 `Dog` 或其他子类的 variant。`T` 的 surface 包括自身和基类声明的 instance `@interface` methods，以及 overload 后形成的每个可调用签名；不包括普通方法、裸 ellipsis 方法、`__init__` / `__del__` 和 `@staticmethod @interface`。若 `T` 上存在同名 overload，调用点先按 `T` 的 overload set 做静态解析；选中的接口签名对应一个独立 vtable slot，实际对象类型再为该 slot 查找最新可匹配 override。slot identity 使用结构化 closed ABI key：source name、receiver kind、closed 参数 type key 和 closed 返回 type key 都参与比较；generic class target 和 associated type constrained target 会递归进入 type key，associated binding 按名称排序，因此 binding 书写顺序不改变 ABI identity。`@interface` 参数默认值必须可赋值给对应 closed 参数类型；若参数类型引用 associated type 或 class/interface generic，先用 target/default binding 形成 keyed closed surface，再按替换后的参数类型检查默认值。默认值不参与 slot identity，也不改变 vtable ABI，只在调用点补齐实参。actual 普通方法比 slot 多出的参数若都有 closed annotation 和默认值，也可由默认值补齐后满足该 slot。

如果 `T` 的 `@interface` slot 使用 class associated type，则 `vref[T]` target 必须是 closed 的：associated type 要么有默认值，要么在 target 中显式绑定。例如 `class Readable: type Item; @interface def get(self) -> Self.Item: ...` 或 `class Readable(Protocol): ...` 都不能直接构造 `vref[Readable]`；必须写 `vref[Readable[Item = int64]]`，或让子接口/实现类用 `type Item = int64` 闭合该 requirement。多父接口带来同名 associated type 默认值冲突时，子接口可以用本地 `type Item = ConcreteType` 明确解决；若没有本地 concrete binding，则编译期报冲突。编译器会用绑定后的 closed signature 生成 keyed surface 和 vtable，例如 `__cy_vtable_Box_as_Readable__Item_int64`。若 `Readable` 或泛型 interface `Reader[T]` 来自 import，当前 executable 的 dependency collection 会把 imported owning interface surface 拉入 codegen，使 `Readable__Item_int64` / `Reader__int64` 这类 keyed target 仍能解析回原始 surface。普通类型注解 `x: Readable` 或 `x: Readable[Item = int64]` 仍是类型约束语义：满足该 interface surface / associated binding 的 concrete class 会按 actual class storage 单态化传参，不隐式装箱为 `vref[Readable]`。只有 `vref[Readable[...]]` 这种 storage/ABI 位置需要 closed target。未绑定 `type Item` 只允许出现在 hard Protocol 或 interface-only class 中；普通 concrete class 必须写成 `type Item = ConcreteType`。

泛型 class/interface target 也必须 closed。`vref[Consumer[int64]]` 会先实例化 `Consumer[int64]` 的 concrete interface surface；若泛型参数有默认值，`vref[Consumer]` 会使用默认参数闭合 target；若没有默认值，则 `vref[Consumer]` 编译时报错。同样，`@interface` slot 签名中的裸泛型 class 注解（例如 `x: Box` 而不是 `x: Box[int64]`）不是 closed ABI，会编译时报错；嵌套在 `list[Box]`、`vref[Box]`、`type[Box]`、`callable[[Box], R]` 等类型内部也一样。这个检查递归覆盖 slot signature 内部的泛型引用，例如 `@interface def consume(self, xs: list[T])` 中的 `T` 也必须通过 target type 或默认值绑定。即使 `Box` 可通过默认类型参数闭合，`callable[[Box], R]` 这种 by-value class callable 目前仍没有稳定 closed interface callable ABI，会在 `@interface` 签名校验时报错；嵌套在 interface callable 内的 `ref[Box]` / `cref[Box]` class view 也暂不进入 wrapper ABI。需要把 callable 参数写成 `callable[[vref[Box]], R]` 或封闭 `variant[...]` 这类已定义动态/storage 边界。

对每个 `(Actual, TargetSurface)`，编译器生成或复用一张 `__cy_vtable_{Actual}_as_{Target}` 风格的 vtable。slot 填表规则是：若 `Actual` 或其基类提供兼容 concrete method，则 slot 指向 wrapper，wrapper 把 erased object pointer 调整/转换到实现 owner 的 receiver 并调用真实 method；若只找到 ellipsis declaration 或完全找不到 concrete implementation，则 slot 指向 ABI 完整的 unimplemented trap stub。slot 不使用 null 表示缺失实现，因此动态调用路径不需要额外分支。若 `Target` 是 `class X(Protocol)` 这类 hard interface，且 `Actual` 仍缺少 hard requirement，则在实例化、`new`、placement new 或构造 `vref[Target](actual)` 这类需要 concrete runtime type 的位置编译时报错，不生成可用 vtable。hard associated type 声明本身也是 requirement：即使当前 instance slot 没有直接引用 `Item`，concrete actual 仍必须通过默认值、继承 binding 或自身 `type Item = ...` 给出绑定。

当前实现中，`ref[T]` / `vref[T]` 的空引用解引用或调用会在 LLVM codegen 中插入 runtime null check，失败时调用 support trap。`ref[T]` 支持整数指针算术和下标访问：`r + i` 返回偏移后的 `ref[T]`，`r[i]` 等价于 `(r + i)()`，可作为读写 lvalue 使用；下标表达式要求为 `int64`，并沿用同一 null check。`ref(...)` / `cref(...)` 目前支持局部变量、对象字段、固定数组元素、tuple 元素、list 元素和 dict value（如 `ref(arr[i])`、`ref(t[0])`、同构 tuple 的 `ref(t[i])`、`ref(list[i])`、`ref(dict[key])`）这类可寻址 lvalue；异构 tuple 的动态下标结果是 `variant[...]` 值，不是单一元素地址；set 没有下标访问，因此不能通过下标形成 lvalue。`cref[T]` 参数会自动绑定可寻址 lvalue，例如 `read(x)` 可匹配 `def read(x: cref[int64])`；非 lvalue 表达式和 `None` 不能绑定到 `cref[T]` 参数。`cref[T]` 在普通读表达式中会自动解引用为只读 `T`，例如 `x: cref[int64]` 可直接写 `x + 1`；`c: cref[Box]` 可直接读 `c.field`；`a: cref[array[int64, N]]` 可直接读 `a[i]`；`len(cref_container)`、`for item in cref_container`、`enumerate(cref_container)`、`value in cref_container` 和 `cref_container.contains(...)` 会按目标容器类型处理，其中 `cref_container` 可为当前已支持迭代或 membership 的 list、array、同构 tuple、dict 或 set。显式 `x()` 仍可用于强调解引用。`cref` 的只读视图会传播：不能给 `x()`、`c.field`、`a[i]`、`x().field` 或 `x()[i]` 赋值；通过 `cref[T]` 调用 class method 时，只在带 `@const` 的同名 method overload set 中做解析，仍遵循倒序匹配的“最新原则”；普通方法和内建可变容器方法（例如 `add` / `append` / `remove`）会编译时报错。`@const` 方法体内的 `self` 视为只读，因此不能写 `self.field`、经由 `self` 的下标目标赋值，或通过 `self` 调用非 `@const` 的绑定 receiver 方法；`self.method(...)` 只在 `@const` overload 和不绑定 receiver 的 `@staticmethod` 候选中解析。当前 `@const` 是编译期只读约束，不改变 method ABI。

需要显式 unsafe 的转换：

```python
r1: ref[Dog] = ref[Dog].unsafe_cast(u)    # uref -> ref[Dog]
r2: ref[Dog] = ref[Dog].unsafe_cast(v)    # vref[Animal] -> ref[Dog]
```

`unsafe_cast` 的检查粒度取决于来源：从 `uref` 恢复时仍只是重新解释地址，不携带也不检查类型信息，错误 cast 的行为由程序员负责；从 `vref` 恢复时会先检查 object pointer / vtable pointer 非空，再读取 vtable 中记录的实际对象 type id，并与目标 `ref[T]` 的 type id 及其名义子类集合比较，不匹配时触发 runtime trap。这个 runtime type id 与 `type(vref_value)` 使用的是同一个实际对象类型。因此 `vref[Base](Child())` 可以恢复为 `ref[Base]` 或 `ref[Child]`；恢复为 `ref[Base]` 后仍只拥有 `Base` 的静态 ref 表面，普通方法调用不会变成 vref 动态派发。恢复为无关子类（例如 `ref[Sibling]`）会触发 runtime trap。

引用类型都不拥有目标对象，也不延长普通局部变量的生命周期。例外是 `vref[T](Temporary())` 这种显式构造：为了支持强类型传参，临时对象生命周期延长到当前作用域结束。当前实现已统一控制流块（`if`/`elif`/`else`、`for`/`while`、`try`/`except`/`finally`、`match` case 体）的普通用户变量为 Python 风格函数作用域：用户变量在首次构造/赋值时绑定至所属函数作用域，离开控制流块或进入同函数 `except`/`finally` 时不提前析构，仅在被同函数内重定义/覆盖或函数退出（正常返回、隐式落出或未捕获异常离开函数）时逆序释放。仅 `except E as e:` 的异常绑定 `e`、`match` 的模式绑定，以及编译器产生的临时值保持局部/语句级清理：正常离开块、`break` / `continue` 跳转、以及同函数 `try` 异常派发至 `except` / `finally` 前都会清理当前块产生的编译器临时值，而不提前销毁用户变量。循环的确定赋值分析不推断静态迭代次数：普通 `for`/`while` 仍按可能执行 0 次处理，循环后不能直接读取仅在循环内首次赋值的变量，但可以在循环后重新赋值。保存的 heap-backed 内建 iterator（list、dict key、dict values/items、set）若来源是非 lvalue 临时容器，会拥有该容器并在 iterator cleanup 时释放；若来源是已有 lvalue，则仍按借用处理。

---

## 2. 字面量

### 2.1 数值字面量

```
42              # int64（默认）
3.14            # float64（默认）
0xFF            # 十六进制 → int64
0b1010          # 二进制 → int64
0o777           # 八进制 → int64
```

> 整数默认推断为 `int64`；浮点数默认推断为 `float64`。若需无符号类型，使用显式类型注解 `x: uint64 = 42`。

### 2.2 布尔字面量

```
True
False
```

### 2.3 字符串字面量

```
"hello world"           # str，双引号
'hello world'           # str，单引号（等价）
"""
multi
line
"""                     # 多行字符串
```

当前实现中，`str` 是不可变 UTF-8 字节序列值，ABI 形态为 `{ptr, len}`；`len(s)` 返回保存的字节长度，字符串字面量、异常 message 和普通 `str` 变量都可直接使用 `len(...)`。`str` 不支持下标或切片语法，也不支持任何原地修改；需要按 UTF-8 byte 读取时应使用显式只读 API：`s.byte_at(i) -> uint8` 返回第 `i` 个 byte，`s.byte_slice(start, stop) -> str` 返回 `[start, stop)` byte 区间的借用视图。两者都要求 index 为 `int64`，并在负数、反向区间或越界时走当前 runtime trap。需要按 Unicode scalar 读取时应使用 `s.codepoint_at(byte_index) -> int64` 和 `s.codepoint_len() -> int64`；`codepoint_at` 的参数仍是 UTF-8 byte offset，必须指向一个合法 scalar 的起始 byte，返回 Unicode code point 数值。`codepoint_len` 会校验 UTF-8 并统计 scalar 数量；若字符串 view 从半个 UTF-8 scalar 中间开始、byte offset 不在 scalar 起点、序列截断或编码非法，都会走当前 runtime trap。第一阶段 grapheme cluster 计数 API 为 `s.grapheme_len() -> int64`，会先按 UTF-8 scalar 校验，再把 CRLF、Prepend codepoint、Hangul L/V/T/LV/LVT 序列、Grapheme_Extend/SpacingMark、ZWJ、Indic_Conjunct_Break consonant-extend/linker-extend/consonant 序列、Extended_Pictographic ZWJ 序列，以及 Regional_Indicator 成对 flag 合并到当前 cluster；Control/CR/LF 除 CRLF 特例外会在前后强制断开。当前 CR/LF/Control、Regional_Indicator、Hangul L/V/T、Grapheme_Extend、Prepend、ZWJ、Indic_Conjunct_Break 和 Extended_Pictographic range 表集中在 codegen 的 Unicode grapheme data 模块中，并由 Unicode 17 的 `GraphemeBreakProperty.txt`、`emoji-data.txt` 和 `DerivedCoreProperties.txt` 生成；`tools/generate_unicode_grapheme_data.py` 可从本地 UCD 文件离线重新生成同形态 Python 表，并可用官方 `GraphemeBreakTest.txt` 校验生成表和离线 UAX #29 reference 规则。它用于用户可见字符计数，不提供 grapheme 下标或切片。完整 UAX #29 断词规则仍可在后续替换内部算法，但不改变 `grapheme_len()` 的表面 API。

### 2.4 列表字面量（ilist）

`[ ... ]` 字面量本身无固定类型，其内部表示为 `ilist[T]`，最终类型由上下文决定（非隐式转换，强类型）：

```
[1, 2, 3]               # 默认 → list[int64]
["a", "b"]              # list[str]
[]                      # 空列表，类型由上下文推断
```

不同上下文中的类型决议：

```python
lst: list[int64] = [1, 2, 3]             # 上下文期望 list → 类型为 list[int64]
arr: array[int64, ...]([1, 2, 3])        # 上下文期望 array → N 推断为 3
```

自定义类可通过 `ilist[T]` 参数接受 `[...]` 字面量：

```python
class Vec[T]:
    def __init__(self, items: ilist[T]):
        # 通过 ilist 初始化

v = Vec[int64]([1, 2, 3])                # items 类型为 ilist[int64]
```

原位替换 class 对象的目标契约：先析构原对象，再在同一地址构造新对象。若析构或构造抛异常，保留此前已发生的副作用和字段写入，不恢复旧对象；清理时不得再次完整析构已经开始析构的旧对象或未构造完成的新对象，已完成构造的子对象仍须正确清理。该契约涉及列表及数组元素、对象字段、引用目标等可寻址位置；当前实现尚未在所有路径满足这一契约，特别是失败元素的后续 cleanup。此处不另行规定未完成对象可供哪些读取操作使用。

当前实现中，`[...]` 可在 `list[T]` 变量声明上下文中构造成 heap-backed raw-buffer list；已支持 `list[T] = [values]`、`append(value)`、`len(list)`、整数下标读写、`value in list` / `value not in list`、`list.contains(value)`、`list[start:stop:step]` 切片、`list[start:stop:step] = other_list` 切片赋值、`for item in list_value` 值迭代、`for i, item in enumerate(list_value)` 带索引迭代、`iter(list_value)` 创建可保存的轻量 list iterator，以及 `ref(list[i])` / `cref(list[i])` 绑定元素。若 list 元素静态类型是 `tuple[...]`，直接 `for a, b in list_value` 和 saved list iterator 的 `for a, b in it` 可按 tuple arity 解构本轮元素；arity 不匹配或元素不是 tuple 会编译时报错。list membership 会在 MIR 中生成基于 `cy_list_len` / `cy_list_get_ref` 的线性扫描。局部 list 变量会在作用域退出或显式 return 前释放：若 `T` 是带 `__del__` 的 class value，编译器会先按逆序逐元素调用析构；若 `T` 是 runtime callable，编译器会逐元素销毁闭包环境；然后调用 `cy_list_free` 释放 raw buffer。`list[i] = value` 覆盖 class value 元素时，会在写入新值前先析构旧元素；`list[start:stop:step] = other_list` 会按实际被替换/删除的旧元素集合逐个析构，再调用 runtime 完成字节移动，支持普通切片、扩展切片和反向切片。当前 list runtime 按元素字节拷贝，已覆盖 primitive、平凡值、runtime callable 和 class value 的作用域 cleanup/单元素覆盖/切片替换。list iterator 是编译器内部小对象，保存 `{list_ptr, index, owned}`，可赋给局部变量后用于 `for item in it` 或 `for i, item in enumerate(it)`；它对已有 lvalue list 只借用，不延长该 list 生命周期；对 `iter(make_list())` 这类非 lvalue 临时 list 则拥有 list handle，并在 iterator 作用域 cleanup 时释放底层 list。元素在取出时推进 cursor，因此 `break` 后再次遍历同一个 iterator 会从下一个元素继续。array/tuple iterator 是借用地址的小对象；若来源是函数返回 array/tuple 等非 lvalue aggregate value，`iter(...)` 会先把该 aggregate materialize 到 iterator 构造点的私有栈槽，再让 saved iterator 借用该槽，避免指向瞬时 aggregate rvalue。`len(array)` 和 `len(tuple)` 当前会静态折叠为编译期已知长度。

### 2.5 元组字面量

```
(1, "hello", True)       # tuple[int64, str, bool]
(42,)                   # 单元素元组 tuple[int64]
()                      # 空元组 tuple[]
```

当前实现支持多元素 tuple 字面量、tuple 变量的静态整数字面量下标读取，以及动态整数下标读取。静态下标会直接读取对应元素类型；动态下标会在 MIR 中生成按 index 分派的分支链：同构 tuple 的结果类型为公共元素类型，异构 tuple 的结果类型为 `variant[...]`，因此可配合 `isinstance` 做类型分支。`==` / `!=` 支持同 arity tuple 的元素级比较，`<` / `<=` / `>` / `>=` 支持同 arity tuple 的字典序比较；这些比较都会在 MIR 中静态展开为逐元素比较，若 arity 不同、或一侧不是 tuple，会编译时报错。`value in tuple` / `value not in tuple` 和 `tuple.contains(value)` 也会静态展开为逐元素比较；异构 tuple 中与 `value` 类型不兼容的元素会被跳过，若没有任何可比较元素则编译时报错，空 tuple 的 membership 恒为 false。`ref(t[i])` / `cref(t[i])` 可绑定 tuple 元素：静态下标按精确元素类型取地址；动态下标只在非空同构 tuple 上允许，lowering 会按 runtime index 分派到实际元素地址。异构 tuple 的动态下标只能读值，因为其结果类型是 `variant[...]`，没有单一可返回的元素地址类型。tuple 的直接 `for` / `enumerate` 会在 MIR 中静态展开；同构 tuple 的循环变量使用元素类型，异构 tuple 的循环变量使用 `variant[...]` 包装每个元素值。`iter(tuple_value)` 会创建可保存的轻量 tuple iterator，内部保存 `{tuple_ptr, index}`，可赋给局部变量后用于 `for item in it` 或 `for i, item in enumerate(it)`；它对已有 lvalue tuple 借用原 tuple，不延长 tuple 生命周期；对函数返回 tuple 等非 lvalue aggregate value，会先 materialize 到 iterator 构造点的私有栈槽再借用该槽。元素在取出时推进 cursor，因此 `break` 后再次遍历同一个 iterator 会从下一个元素继续。tuple iterator 的 value typing 与直接 tuple 循环一致：同构 tuple 返回元素类型，异构 tuple 返回 `variant[...]`。

### 2.6 字典字面量

```
{"name": "Alice", "age": 30}     # dict[str, int64]
{}                               # 空字典，类型由上下文推断
{"a": 1, "b": 2, "c": 3}         # dict[str, int64]
{1: 10, 2: 20}                   # dict[int64, int64]
```

当前实现中，`{key: value, ...}` 可在 `dict[K, V]` 变量声明上下文中构造成 heap-backed raw-buffer dict；已支持 `dict[K, V] = {...}`、整数/布尔/浮点等 primitive key 的字节级哈希与比较、`str` key 的内容级哈希与比较、带显式 hash contract 的 class value key、`d[key]` 读取、`d[key] = value` 写入、`ref(d[key])` / `cref(d[key])` 绑定 value lvalue、`len(d)`、`key in d` / `key not in d`、`d.contains(key)`、`d.remove(key) -> bool`、`for key in d` 遍历 key、`for value in d.values()` 遍历 value、`for item in d.items()` 遍历 `tuple[K, V]`、`for key, value in d.items()` / saved items view / items iterator 中直接解构 item，以及这些形式的 `enumerate(...)` 带索引遍历、`iter(d)` 创建可保存的 dict key iterator，以及 `iter(d.values())` / `iter(d.items())` 创建可保存的 dict view iterator。若 dict value 静态类型是 `tuple[...]`，`for a, b in d.values()`、saved values view 和 values iterator 可按 tuple arity 解构本轮 value；`for key, value in d.items()` 仍直接绑定 key/value，不把 `enumerate(d.items())` 扩展为多于两个目标。runtime callable 接近 `std::function` 值语义，不定义稳定 hash/equality，因此不能作为 dict key；它仍可作为 dict value 保存和间接调用。class value 作为 key 时，class 必须定义 `__hash__(self) -> int64` 和 `__eq__(self, other: cref[SameClass]) -> bool`；runtime 会通过编译器生成的回调 wrapper 调用这两个方法，而不是按对象字节比较。若 key class 定义了 `__del__`，编译器会生成 key 析构 wrapper；`d.remove(key)` 成功删除时 runtime 会清理被移除 key，`cy_dict_free` 会清理所有 live key，rehash 迁移只搬迁字节、不析构旧 buffer 中的迁移副本。`values()` / `items()` 当前是保存 `{dict_ptr, owned}` 的轻量 view：既可直接写在 `for` / `enumerate` / `len(...)` / membership 中，也可保存到局部变量后继续遍历或取长度，例如 `view = d.values(); for value in view: ...; n = len(view)`；对已有 lvalue dict 创建的 view 只借用 dict，不延长该 dict 生命周期；对 `make_dict().values()` / `make_dict().items()` 这类非 lvalue 临时 dict 来源创建的 saved view 会拥有 dict handle，并在 view 作用域 cleanup 时释放底层 dict。`value in d.values()` / `value not in d.values()` 会在 MIR 中生成按 value 线性扫描的静态 lowering，`(key, value) in d.items()` / `not in` 会生成按 key/value pair 扫描的静态 lowering。`iter(d)` 返回的 dict key iterator、`iter(d.values())` 返回的 value iterator 和 `iter(d.items())` 返回的 item iterator 都是编译器内部小对象，保存 `{dict_ptr, index, owned}`，可赋给局部变量后用于 `for` 或 `enumerate`；它们对已有 lvalue dict 只借用，对 `iter(make_dict())`、`iter(make_dict().values())` 和 `iter(make_dict().items())` 这类非 lvalue 临时 dict 来源则拥有 dict handle，并在 iterator cleanup 时释放底层 dict。元素在取出时推进 cursor，因此 `break` 后再次遍历同一个 iterator 会从下一个元素继续。局部 dict 变量会在作用域退出或显式 return 前释放：若 `V` 是带 `__del__` 的 class value 或 runtime callable，编译器会先按逆序遍历 live values 并执行对应析构/闭包释放，再调用 `cy_dict_free` 释放 raw buffer。`d[key] = value` 覆盖已存在 key 的 class value 或 runtime callable value 时，会在写入新 value 前先清理旧 value；`d.remove(key)` 成功删除时，会在 runtime remove 前先清理对应 value。当前 dict runtime 仍按 value 字节拷贝。

### 2.7 集合字面量

```
{1, 2, 3}               # set[int64]
{"a", "b"}              # set[str]
{}                      # 空花括号 = 空字典（非集合）
set[int64]()            # 空集合
```

当前实现中，`{value, ...}` 可在 `set[T]` 变量声明上下文中构造成 heap-backed raw-buffer set；已支持 `set[T] = {...}`、`add(value)`、`remove(value) -> bool`、`len(set)`、`value in set` / `value not in set`、`set.contains(value)`、`for value in set` 遍历元素、`for i, value in enumerate(set)` 带索引遍历元素，以及 `iter(set)` 创建可保存的 set iterator。重复插入同一 primitive 字节值、同一字符串内容，或 class value hash contract 判等的元素不会增加长度；runtime callable 接近 `std::function` 值语义，不定义稳定 hash/equality，因此不能作为 set 元素；`set[T]` 不支持下标访问。class value 作为 set 元素时，class 必须定义 `__hash__(self) -> int64` 和 `__eq__(self, other: cref[SameClass]) -> bool`；runtime 会通过编译器生成的回调 wrapper 调用这两个方法。若元素 class 定义了 `__del__`，编译器会生成元素析构 wrapper；`set.remove(value)` 成功删除时 runtime 会清理被移除元素，`cy_set_free` 会清理所有 live 元素，rehash 迁移只搬迁字节、不析构旧 buffer 中的迁移副本。set iterator 是编译器内部小对象，保存 `{set_ptr, index, owned}`，可赋给局部变量后用于 `for value in it` 或 `for i, value in enumerate(it)`；它对已有 lvalue set 只借用，对 `iter(make_set())` 这类非 lvalue 临时 set 则拥有 set handle，并在 iterator cleanup 时释放底层 set，包括带 `__del__` class value 元素的 live-element cleanup。元素在取出时推进 cursor，因此 `break` 后再次遍历同一个 iterator 会从下一个元素继续。局部 set 变量会在作用域退出或显式 return 前调用 `cy_set_free` 释放 raw buffer。当前 set runtime 对 primitive 使用字节哈希/比较，对 `str` 使用内容哈希/比较，对符合 hash contract 的 class value 使用 `__hash__` / `__eq__`。
`{}` 始终是空 dict，不会根据左侧类型重解释为空 set；空集合必须写 `set[T]()`。

### 2.8 数组构造

```
array[int64, 3]([1, 2, 3])           # 显式 N=3
array[int64, ...]([1, 2, 3])         # N 由 ilist 长度推断 → 3
array[int64]([1, 2, 3])              # 等价于上一行
array[float64, 4]()                   # 默认初始化
```

当前实现已支持 `array[T, N]([values])` 的固定数组构造、`array[T]([values])` / `array[T, ...]([values])` 的长度推断、`array[T, N]()` 的零值默认初始化、读写下标、`value in array` / `value not in array`、`array.contains(value)`、`for item in array_value` 值迭代、`for i, item in enumerate(array_value)` 带索引迭代、`iter(array_value)` 创建可保存的轻量 array iterator，以及 `ref(arr[i])` / `cref(arr[i])` 绑定数组元素。若 array 元素静态类型是 `tuple[...]`，直接 array 循环和 saved array iterator 循环也支持 `for a, b in ...` 按 tuple arity 解构。array membership 会按编译期长度在 MIR 中静态展开为逐元素比较。array iterator 是编译器内部小对象，保存 `{array_ptr, index}`，可赋给局部变量后用于 `for item in it` 或 `for i, item in enumerate(it)`；它对已有 lvalue array 借用原 array，不延长 array 生命周期；对函数返回 array 等非 lvalue aggregate value，会先 materialize 到 iterator 构造点的私有栈槽再借用该槽。元素在取出时推进 cursor，因此 `break` 后再次遍历同一个 iterator 会从下一个元素继续。若 `T` 是带 `__del__` 的 class value，`arr[i] = value` 覆盖元素时会先析构旧元素。`N` 必须是编译期整数表达式或 `...`：可直接写整数字面量，也可引用 `const[int*]` / `const[uint*]` 常量；`...` 会由初始化列表长度推断。

### 2.9 切片字面量

`a:b` 和 `a:b:c` 语法创建 `slice` 实例，与 Python 语义一致：

```
1:5              # slice(1, 5)
:5               # slice(None, 5)
1:               # slice(1, None)
1:5:2            # slice(1, 5, 2)
:                # slice(None, None)
```

切片可用于下标访问：`lst[1:5]` 等价于 `lst[slice(1, 5)]`。

当前实现已支持 list 切片读取，结果是新建的 `list[T]`，元素按字节拷贝；支持省略边界、负下标和负步长。list 切片赋值（如 `lst[1:3] = other`、`lst[1:1] = inserted`、`lst[1:3] = []`、`lst[::2] = other`）已支持，右侧必须是同元素类型的 `list[T]`。当 `step == 1` 时允许改变 list 长度；当 `step != 1` 时不改变长度，右侧长度必须与切片选中的元素数一致，否则运行时 trap。

---

## 3. 变量与常量

### 3.1 语法

- **变量定义**：作用域内首次赋值即定义变量，类型由赋值对象推断
- **类型推断**：默认缺省类型声明，采用懒惰求解——泛型/模板类型在实际调用时确定具体类型
- **延迟初始化**：允许声明 `x: T` 不赋初值，但使用前必须确定赋值（definite assignment analysis）
- **声明处直接初始化**：`x: T(args...)` 是 `x: T = T(args...)` 的语法糖，用于按声明类型调用构造/默认初始化，例如 `arr: array[float64, SIZE]()`；若 `T` 是 type alias，也必须按 alias 的目标类型处理，覆盖 primitive/container/ref-like/variant/optional/const 以及泛型 class 实例类型
- **显式 variant storage**：若同一变量需要在不同路径保存多种类型，必须在首次写入或路径分叉前显式声明 `variant[...]`、`optional[...]` 或存储上下文 `A | B`
- **作用域查找**：当前作用域未定义的变量，默认查找外层作用域
- **隔离作用域**：`x: T` 类型声明或 `x = ...` 首次赋值均在本作用域创建新变量，隔离外层同名变量
- **显式外层声明**：`nonlocal x` 或 `global x` 声明外层作用域变量
- **歧义报错**：若同一作用域内存在分支——一条分支读取 `x`（外层），另一条分支写入 `x`（本层）——编译器应报错

在函数内，若编译器证明某个分支只会以 `return` 或向函数外传播的异常结束，该分支首次创建的局部绑定不进入其它分支或后续路径；分支前已有的同名绑定仍沿用原存储。不同路径上的独立绑定可以有不同类型，这不构成同一存储的隐式 variant 合流。目前只对可证明的简单退出路径实施该规则：包含未建模的循环控制、局部函数或异常区域时保守保留原有绑定；`break` 和 `continue` 可能抵达函数内后继，不能按函数退出处理。

当前实现会在 name resolution 阶段检查这个分支歧义：同一个 `if` / `elif` / `else` 或 `try` / `except` 结构中，只要某个分支读取外层 binding，而另一个分支通过首次赋值或解构赋值在当前作用域隐式创建同名 binding，就会报错。需要明确写外层变量时应使用 `nonlocal` 或 `global`；需要本地变量时，应在分支前显式建立本地 binding。

当前实现中，module 顶层的普通变量会 lowering 为 module-level storage。编译器会生成内部 `__cy_module_init()`，按 module/source 顺序执行这些 storage 的 initializer；入口 `main()` 的 entry block 会先调用 `__cy_module_init()`，再执行用户写在 `main()` 中的语句。函数体内读取 module 全局变量会从该 storage `load`；若要写入已有 module 全局变量，必须先写 `global x`，否则同名赋值会按普通局部变量/重定义规则处理。`global x` 要求 `x` 已在当前 module 顶层声明，不能隐式创建全局变量，也不能指向 prelude/builtin 名字。被当前 executable 实际 lower 的 imported functions 若引用其 origin module 的 global variable，编译器会为这些 imported globals 分配独立 storage（例如 `dep.x` 和 `main.x` 不冲突），并在 `__cy_module_init()` 中初始化；若 imported global 的 initializer 又引用同 module 的其它 global，这些传递依赖也会一起纳入 storage 和初始化序列。

```python
# === 变量定义（首次赋值确定类型） ===
x = 5                       # 定义 x: int64
y = 3.14                    # 定义 y: float64

# === 类型声明隔离作用域 ===
z: int64 = 100              # 类型声明 + 初始化，本作用域定义
w: float64                  # 类型声明延迟初始化
w = 2.71                    # 后续赋值

# === 作用域示例 ===
def outer():
    a = 10                  # 定义 a 在 outer 作用域
    def inner():
        print(a)            # a 未在本作用域定义 → 查找外层，找到 outer.a
        # a = 20            # 若取消注释：本作用域定义 a，隔离外层
        #                  #   但上面 print(a) 报错：先读后写歧义

    def inner2():
        a: int64            # 类型声明 → 明确在本作用域定义 a
        a = 30              # 赋值给本作用域 a，不影响 outer.a

    def inner3():
        nonlocal a          # 显式声明 a 来自外层
        a = 40              # 修改 outer.a

    def inner4():
        global g            # 声明全局变量
        g = 50

# === 编译期常量 ===
PI: const[float64] = 3.14159          # 编译期常量
MAX: const[int64] = 65535            # 编译期常量
BUFFER: const[int64] = 4096          # 编译期常量，可用于数组大小

# === 引用 (ref) ===
a = 42
r: ref[int64] = ref(a)      # r 引用 a
r() = 99                    # 解引用写入: a 现在为 99
r = ref(b)                  # 重新绑定到 b
print(r() + 1)              # 解引用读取: 打印 100 (b的值 + 1)
print(r + 1)                # 指针运算: 返回 ref 指向下一元素
print((r + 0)())            # 当前实现支持 ref[T] +/- int64 typed GEP
print(r - r)                # 当前实现支持 ref[T] - ref[T]，返回同一 T 连续区域中的元素距离

# cref 必须初始化（不可延迟，不可重新绑定）
cr: cref[int64] = cref(a)     # cr 是 a 的常量引用，自动解引用
# cr = 99                   # 错误: cref 是只读借用，不能写入目标
# cr = cref(b)              # 错误: cref 不可重新绑定

# ref 可为空
p: ref[int64] = None         # 空引用

# uref 是类型擦除地址句柄，不能直接解引用或调用方法
mem: uref = None
# mem()                         # 错误：uref 无法直接解引用
# p2: ref[int64] = mem          # 错误：uref 不能隐式恢复类型
p2: ref[int64] = ref[int64].unsafe_cast(mem)

# vref 是显式动态引用，携带针对注解类型的 vtable
animal_ref: vref[Animal] = vref[Animal](dog)
if animal_ref != None:
    print(animal_ref.speak())

# === 列表 (list) ===
lst: list[int64] = [1, 2, 3]
lst.append(4)
print(lst[0])               # 1

# === 数组 (array) ===
arr: array[int64, 3] = array[int64, 3]([1, 2, 3])
arr2: array[int64, ...] = array[int64, ...]([1, 2, 3])   # N 推断为 3
print(arr[0])               # 1

# === 字典 (dict) ===
d: dict[str, int64] = {"a": 1, "b": 2}
print(d["a"])               # 1

# === 集合 (set) ===
s: set[int64] = {1, 2, 3}
s.add(4)

# === 元组 (tuple) ===
t: tuple[int64, str, bool] = (42, "answer", True)
a, b, c = t                 # 解构赋值

# === variant（类型上下文中的 |） ===
v: int64 | float64 = 42     # variant[int64, float64]
v = 3.14                    # 现在持有 float64
w: int64 | str | bool       # variant[int64, str, bool]
```

当前实现会在 semantic HIR 加载阶段求值所有 `const[T]` 初始化表达式；初始化必须由字面量、编译期常量引用、纯算术表达式、比较表达式和布尔逻辑表达式组成，不能调用运行时函数。`const[T]` 在普通值上下文中可作为 `T` 使用；初始化后不能通过赋值或同名变量声明再次写入。

当前实现也会做第一阶段 definite assignment analysis：延迟声明的局部变量在读取前必须沿所有静态可见路径完成赋值。顺序赋值会传播；`if` / `elif` / `else`、`try` / `except` 和 `match` 后只保留所有可落到后续代码路径都已赋值的变量；已经以 `return` / `raise` / `break` / `continue` 结束的分支不会参与后续合并，因此 `if cond: x = 1 else: return 0` 或 `try: x = 1 except RuntimeError: return 0` 后可安全读取 `x`。`finally` 是必执行路径，因此 `finally` 中的赋值会传播到 try 语句之后；`finally` 自身读取变量时仍要求所有进入 finally 的 try/except 路径都已赋值。`if` / `elif` 条件若能由编译期常量表达式求成 bool，则 analysis 会只考虑静态可达分支，例如 `if True: x = 1` 后可读取 `x`，`if False: x = 1` 后仍不可读取 `x`，`const[bool]` 条件也按同样规则处理。`while False` 的循环体视为静态不可达；`while True` 若存在静态可见的 `break` 出口，则循环后只保留所有这类 `break` 出口处都已赋值的变量；`break` 出口可以来自循环体顶层，也可以来自静态可见的 `if`、`match` 或 `try/except/finally` 嵌套路径，且 `finally` 中的必执行赋值会纳入对应 break 出口状态；没有可见 `break` 出口的 `while True` 不向循环后传播循环体赋值，但如果循环体自身所有静态可达路径都不能 fallthrough，则循环后的代码视为不可达。其它动态 `while` / `for` 循环体内的赋值不会传播到循环后，因为循环可能不执行。`return` / `raise` / `break` / `continue` 后的静态不可达后续语句不参与读取前赋值检查；若 `if`、`try/except` 或带 `case _` 的 `match` 的所有静态可达分支都终止，或 `finally` 自身以这些控制流结束，则后续代码同样视为不可达。更复杂的路径敏感控制流分析留待后续增强。

---

## 4. 函数

### 4.1 语法规则

- 所有函数默认都是模板（泛型），采用懒惰求解——实际调用时编译器对实参类型组合生成特化代码
- 类型注释为**约束**（constraint），而非强制类型
- 参数省略类型注解时表示无约束鸭子参数；编译器按每个调用点的实参类型生成具体实例并推断函数体和返回类型
- 显式泛型参数 `[T]` 用于表达类型间关系
- 泛型参数约束主要有三种形式：继承/interface surface 约束（class 或 `class ... (Protocol)`）、联合约束（`|`）和无注解鸭子约束
- 函数重写与重载是 module/class 层级的静态机制，详见 [overload-resolution.zh-CN.md](overload-resolution.zh-CN.md)
- `*args` 静态调用已支持：调用点会生成固定 arity 实例，函数体内 `for x in args:` 会按传入实参顺序展开
- 调用点 tuple 解包已支持：`foo(*tuple_name)`、`foo(*(a, b))` 和 `foo(*make_tuple())` 都会按 tuple 静态 arity 展开为位置实参；非名字/非 literal 的 unpack 源会先 materialize 到隐藏临时 tuple，保证源表达式只求值一次
- `**kwargs: T` catch-all 参数第一阶段已支持：调用点会按实际 keyword 集合生成固定 key 实例，函数体内可用字符串字面量下标读取，例如 `kw["name"]`；所有 catch-all value 必须可赋给 `T`，缺失 key 或动态 key 访问会编译时报错
- 调用点 `foo(**kw)` 已支持静态展开和第一阶段运行时 dict 展开：`foo(**{"name": value})` 和 `kw = {"name": value}; foo(**kw)` 可展开为普通 keyword 参数；key 必须是字符串字面量，展开后不能与显式 keyword 重名。若 `kw` 是 `dict[str, T]` 运行时值，且被调普通函数、method、module 函数或 constructor 目标签名已经静态确定，编译器会按缺失的必需参数名生成 `kw["param"]` 读取；缺失 key 走当前 dict runtime trap，value type 仍按参数类型静态检查。若目标函数有 `**kwargs: T` catch-all，运行时 `dict[str, T]` 可作为 catch-all backing，函数体内 `kw["literal"]` 会读取该 dict；显式 keyword 仍优先生成静态参数。单候选 overload set 可按该唯一候选展开；多候选 overload set 仍不做运行时 dict key 驱动的动态选择，会编译时报错
- `ref[T]` 参数传参需显式 `ref(...)`；`cref[T]` 参数自动绑定可寻址 lvalue，无需显式 `cref(...)`；非 lvalue 和 `None` 会编译时报错
- `vref[T]` 参数传参需显式构造 `vref[T](...)`，以保证类型匹配；`vref` 绑定临时对象时，临时对象生命周期延长到当前作用域结束

**待实现的调用求值契约（用户已确认）：** 调用时先按源码出现顺序依次求值显式实参，
包括位置参数、关键字参数及 `*` / `**` 展开来源；之后才求值需要补入的默认参数。某一步
抛异常时，后续步骤不执行。默认值仍在调用时及其定义域中求值。当前实现尚未满足该顺序：
HIR 会拆分并重排实参，部分默认值还会先于显式实参求值；须贯通语义解析、TypeFlow、MIR
与异常清理后才能把它视为现有行为。

```python
# === 无约束（纯鸭子类型） ===
def add(a, b):
    return a + b                       # a, b 只需支持 +

print(add(1, 2))                       # int64
print(add(3.14, 2.72))                 # float64
print(add("hello", " world"))          # str（拼接）

# === 带约束 ===
def add_int(a: int64, b: int64) -> int64:
    return a + b                       # 约束: a,b 必须兼容 int64

print(add_int(1, 2))                   # ✓
print(add_int(3.14, 2.72))            # 错误: float64 不兼容 int64

# === 显式泛型参数 ===
def first[T](a: T, b: T) -> T:
    return a

# === 泛型参数约束 ===
# T: Animal（继承约束）→ 名义子类型，仅 Animal 及其子类
def talk[T: Animal](a: T) -> str:
    return a.speak()

# T: A | B（联合约束）→ T 必须是 A 或 B
def pick[T: A | B](a: T, b: T) -> T:
    return a

# T: Scored（接口约束）→ T 必须提供 score(self) -> int64
class Scored(Protocol):
    @interface
    def score(self) -> int64: ...

def use_score[T: Scored](x: T) -> int64:
    return x.score()

# === 默认参数 ===
def greet(name: str, greeting: str = "Hello") -> str:
    return greeting + " " + name

# === 引用与 cref 参数 ===
def increment(x: ref[int64]):
    x() = x() + 1                    # 解引用修改

def read_value(x: cref[int64]) -> int64:
    return x + 1                     # cref 自动解引用，无需 x()

def dyn_speak(x: vref[Animal]) -> str:
    return x.speak()                 # vref 动态派发，调用 Animal 的 @interface vtable slot

dog = Dog()
dyn_speak(vref[Animal](dog))         # vref 参数必须显式构造
dyn_speak(vref[Animal](Dog()))       # 临时对象生命周期延长到当前作用域结束

# === | 约束：接受多类型组合 ===
def square(x: int64 | float64) -> float64:
    return x * x                     # 约束: x 支持 * 操作

square(3)                            # int64 → float64
square(2.5)                          # float64 → float64
```

### 4.2 返回值

- `-> type` 可选；省略时若存在 `return value`，返回类型按静态可达的 value return 推断；若没有 value return，则函数返回 `None`
- 无显式 `return` 时，函数返回 `None`
- 省略 `->` 的函数中，`return None` / 裸 `return` 与 value return 混用当前报错；需要这种控制流时应显式写返回类型并保证所有返回值可赋给该类型
- 支持多返回值，`-> T1, T2` 与 `-> tuple[T1, T2]` 均可，语义等价
- return 多个值用逗号分隔，`return a, b` 与 `return (a, b)` 均可

```python
def divrem(a: int64, b: int64) -> int64, int64:
    return a // b, a % b

q, r = divrem(17, 5)       # q=3, r=2
```

当前实现会把 `-> T1, T2` 解析为 `tuple[T1, T2]`，把 `return a, b` 解析为 tuple 值返回。函数调用得到的 tuple 值可直接用于解构赋值：`q, r = divrem(...)` 中若 `q` / `r` 尚未在当前作用域定义，则会作为当前作用域的新局部变量创建；若目标已存在，则按普通赋值规则检查类型，且不能重写 `const` 或 `cref` 目标。解构目标也可使用已有可写 lvalue，包括对象字段、`ref` 解引用目标和当前已支持写入的下标目标（如 `array[i]`、`list[i]`、`dict[key]`）。解构赋值仍参与 definite assignment analysis：只有沿所有静态可见路径都执行了解构赋值，解构出的新局部变量才可在后续读取。

### 4.3 闭包与 Lambda

函数内可通过 `def` 定义闭包，语法与普通函数一致。引用捕获采用显式生命周期责任模型：闭包可以逃逸，但引用目标生命周期安全由用户负责。

这也是语言级选择：引用捕获闭包不做 Rust 式借用/逃逸禁止。编译器可以在明显错误处诊断，但不能把“返回引用捕获闭包”或“把引用捕获闭包放入容器”作为默认非法语义。

**闭包捕获规则**：
- 默认**值传递**（捕获时拷贝变量值）
- 通过 `nonlocal` 声明的局部外层变量走**引用传递**（捕获外部变量的引用）
- `global x` 绑定 module-level storage；函数内读写的是同一份 module 全局变量

```python
def make_counter(start: int64):
    count = start
    def inc() -> int64:
        nonlocal count         # 声明 count 为外层变量（引用传递）
        count = count + 1
        return count
    return inc                 # 允许；若 count 已失效后再调用，安全自负

f = make_counter(0)

# 值捕获示例
def make_greeter(name: str):
    def greet() -> str:        # name 默认值捕获
        return "Hello, " + name
    return greet

def store_ref_capture(xs: list[callable[[], int64]]):
    local = 1
    def read() -> int64:
        nonlocal local
        return local
    xs.append(read)            # 允许进入容器；local 生命周期安全由用户负责
```

当前实现支持局部函数定义后在同一词法作用域内直接调用；MIR/LLVM lowering 会给局部函数生成唯一内部符号名，避免不同外层函数中的同名局部函数冲突。局部函数读取外层变量时，默认按值捕获：直接调用点会把捕获变量作为隐藏实参传入局部函数；构造成 runtime `callable` 时，值捕获会复制到闭包环境中。若局部函数内使用 `nonlocal` 声明外层变量，则按 C++ 风格引用捕获：编译器只保存外层变量 slot 地址，闭包调用时直接读写该地址，不拥有也不延长被引用对象生命周期。引用捕获闭包可以和其它 runtime callable 一样逃逸：可返回、赋给外层变量、传参、放入 list / tuple / dict value 等容器并在之后间接调用。编译器不会为这类引用捕获做借用检查或自动延长被捕获局部的生命周期；如果闭包在引用目标析构或离开作用域后被调用，行为属于用户责任。无捕获、只按值捕获、以及引用捕获的局部函数都可作为 runtime `callable` 函数值传参、存入局部变量或容器并间接调用，也可作为返回值返回。runtime `callable` 接近 C++ `std::function` 的值语义：每个 owning callable value 拥有自己的 closure env；复制、传参、返回或插入容器会复制 closure env，而不是共享 closure env 生命周期。局部 callable 变量拥有自己的闭包环境，作用域正常退出、`return`、循环控制流和异常 cleanup 路径都会销毁该环境；无捕获 callable 的 `env_ptr` 为 null，cleanup 是空操作。闭包 env 的析构只管理 env 自身和值捕获资源，不解决引用目标生命周期，也不解决循环引用回收机制。

module-level `@interface` function 也可以按 runtime callable 形式逃逸，但仍受 closed interface callable ABI 限制：`@interface def take(x: Base)` 不能存成 `callable[[Base], int64]`，因为 by-value class callable 参数/返回尚无稳定 interface function value ABI；应写成 `callable[[vref[Base]], int64]` 或封闭 `variant[...]`。`ref[Class]` / `cref[Class]` class view callable 参数/返回同样暂不允许。

**Lambda 表达式**：

```
lambda params: expr
```

- 支持参数类型声明：`lambda (x: int64), y: x + y`
- 捕获变量默认值传递
- 引用传递需显式 `ref(var)` 标注：`lambda (x: int64): x + ref(z)()`

```python
# 简单 lambda
add = lambda (x: int64), (y: int64): x + y
print(add(3, 4))               # 7

# 引用捕获
z = 10
f = lambda (x: int64): x + ref(z)()    # z 引用捕获
```

当前实现支持 lambda 的直接调用闭环：lambda 会 lower 为带 module 前缀的匿名普通函数，`add = lambda ...` 创建的是编译期 callee alias，随后可直接写 `add(args...)` 或 keyword 形式调用。lambda alias 在定义处词法作用域内解析；若 lambda body 读取外层局部变量，编译器会把这些变量记录为值捕获，并在每个直接调用点把当前值作为隐藏实参传入匿名函数。因此 `base = 10; add = lambda (x: int64): x + base; add(5)` 会返回 `15`，若之后 `base` 被重新赋值，后续调用会传入调用点处的新值。若 lambda body 中出现 `ref(z)` / `cref(z)` 这类显式引用构造，且 `z` 是外层局部变量，则 `z` 会记录为引用捕获；直接调用 alias 时会传入外层 slot 地址，因此 lambda 内读取 `ref(z)()` 或直接读取 `z` 都会看到调用时外层 slot 的当前值。引用捕获 lambda 和引用捕获局部函数一样可以作为 runtime callable 返回或保存进容器，但编译器不保证被引用对象仍然存活。普通函数名也可用同样方式创建编译期别名，例如 `f = inc; f(1)`。普通函数、无捕获局部函数、无捕获 lambda、只按值捕获的局部函数/lambda，以及引用捕获局部函数/lambda 都可作为 runtime 函数值在局部变量间传递、作为普通参数传入并间接调用，例如 `f = inc; g = f; g(1)`、`return inc`、`return lambda (x: int64): x + 1`，或 `base = 10; return lambda (x: int64): x + base`。函数值类型注解当前写作 `callable[[T1, T2], R]`，例如 `def apply(f: callable[[int64], int64], x: int64) -> int64: return f(x)`。runtime callable 类型只保存参数类型和返回类型，不保存参数名；因此非名字表达式或已经擦除到纯函数值边界的间接调用只支持位置实参，`choose()(x=...)` 这类 keyword 调用会编译时报错。函数值调用会携带当前隐藏异常状态，因此通过函数值间接调用的普通 Cy 函数抛出 built-in exception 时，外层 `try/except` 可以正常捕获。函数值可作为普通平凡值放入 list、tuple 或 dict value 并在取出后调用，例如 `funcs: list[callable[[int64], int64]] = [inc]`、`funcs: list[callable[[int64], int64]] = [lambda (x: int64): x + 1]` 或 `funcs = (inc, dec)`。局部 callable 变量会在作用域清理时销毁其闭包环境；runtime callable 不定义 hash/equality，不能作为 dict key 或 set 元素。

---

## 5. 类与 RAII

### 5.1 语义

- 采用 C++ RAII 语义：对象离开作用域时确定性析构
- 构造函数：`__init__(self, ...)`
- 析构函数：`__del__(self)` — 普通对象离开作用域时自动调用，不可手动 `del`
- 手动析构：仅 `new` 分配后由 `ref` 持有的对象支持 `del x` 手动释放
- 拷贝赋值初始化：`__assign__(self, other: T)` — 新变量通过 `=` 从已有值初始化时调用。若未定义，编译器生成逐字段拷贝
- 字段声明：类体中的 `field: T` 是显式实例字段声明，会参与 class layout；`field: T = value` 表示每次构造实例时先按声明类型初始化该实例字段，然后再执行用户 `__init__` body；`__init__` 中的 `self.field = ...` 仍可引入未显式声明的新字段，也会校验对已声明字段的赋值兼容性并可覆盖字段默认值。若首次字段写入需要显式指定 storage 类型，可写 `self.field: T = value`；这会按 `T` 检查并固定该字段类型，后续写入必须兼容。非名字 lvalue 也支持同样的 typed assignment 约束，例如 `obj.field: T = value` 或 `buffer[i]: T = value`；普通 `x: T = value` 仍是局部变量声明。
- 类支持泛型参数，可带类型约束与默认值：`class MyCls[T1, T2: int32 | float32 = int32]`；无约束默认值也可直接写作 `class Box[T = int64]`
- 泛型类实例类型显式写作 `MyCls[int64, float64]`，可用于局部变量、字段、函数返回值、容器元素和 type alias 等类型位置；显式构造写作 `MyCls[int64, float64](...)`，类型位置和构造表达式共享同一 concrete class 实例化规则。
- 类支持多个基类：`class C(A, B):`，基类按声明顺序线性化；只包含 `@interface` 成员、associated type 声明/绑定和无状态 constructor，且没有实例字段的 interface-only class 不贡献 object storage layout，但仍贡献 interface surface 和 vtable slots
- `@interface def method(self, ...) -> T: ...` 在 class body 中声明 signature-only interface member：它是 closed ABI slot/requirement，不是空函数。裸 ellipsis method 不隐式进入 vtable；`class X(Protocol)` 中的 hard requirement 必须显式写 `@interface`
- `ref[T]`、`cref[T]`、`uref`、`vref[T]` 都不拥有引用目标，离开作用域时不触发析构

```python
class File:
    def __init__(self, path: str):
        self.handle = open_native(path)
        self.path = path

    def __del__(self):
        close_native(self.handle)

    def __assign__(self, other: cref[File]):
        self.handle = dup(other.handle)
        self.path = other.path

    def read(self) -> str:
        return read_all(self.handle)

# === 使用 ===
def process():
    f = File("data.txt")      # __init__
    content = f.read()
    # f 在此自动析构 → __del__ 被调用 → 文件关闭

# === 值赋值（走 __assign__） ===
f1 = File("a.txt")
f2 = f1                      # f2 新定义，调用 f2.__assign__(f1)

# === ref 传递（不走 __assign__） ===
r: ref[File] = ref(f1)       # r 引用 f1，只是 ref 绑定
r2 = r                       # r2 也是 ref[File]，绑定同一个对象

# === 手动内存管理（new / del） ===
p: ref[File] = new File("b.txt")   # 堆分配，不受作用域自动析构
p.read()
del p                           # 手动释放，触发 __del__
```

当前实现支持 class 对象的 `new T(args)` / `new (place) T(args)` / `del p` 手动生命周期闭环。

`new T(args)` 返回 `ref[T]`，通过 support ABI `cy_alloc(sizeof(T), 1)` 分配堆对象并调用 `T.__init__`。`ref[class]` 支持字段读取和方法调用（如 `p.value`、`p.read()`），调用时以引用目标作为 `self`。如果构造函数抛出 built-in exception，异常会交给外层 `try/except` 或 main 的 uncaught trap 路径处理；堆对象构造失败时的释放策略由对应 lowering 路径负责。

`new (place) T(args)` 是 placement new：`place` 对 class 目标可以是静态类型为 `ref[T]` 的引用，也可以是可写的 class value lvalue（例如局部变量、字段或可写下标元素）；对 array 目标可以是同一固定长度 array 类型的 `ref[array[T, N]]`，也可以是可写的 array value lvalue。`T` 必须是具体 class 类型或固定长度 array 类型；当前不允许 `place` 是 `cref`、`vref`、primitive ref、非 lvalue 临时表达式，或和目标类型不完全一致的 `ref[Other]` / class value / array value。placement new 不分配内存、不释放旧对象，也不会自动调用旧对象的 `__del__`；它只在 `place` 指向的已有存储上原地初始化，并返回同一个 `ref[T]`。对 class，原地初始化就是调用 `T.__init__`；如果构造函数抛出异常，异常正常传播，placement new 本身不会额外 `cy_dealloc` 这块存储。需要销毁旧对象时，调用方必须在 placement new 之前显式安排析构/释放策略。

`del` 接受 `ref[class]`，会在对象非空时调用 `__del__`（如果存在）并通过 `cy_dealloc` 释放内存。

`alloc(T, count)` / `dealloc(ptr)` 是更底层的 raw buffer API：`alloc` 的第一个参数必须是类型对象（典型用法是在泛型函数或泛型类方法内写 `alloc(T, n)`），第二个参数必须是 `int64` 元素个数，返回 `ref[T]` 并通过 support ABI `cy_alloc(sizeof(T), count)` 分配连续零初始化存储；`dealloc` 接受 `ref[T]` 并直接调用 `cy_dealloc` 释放该 buffer。它不调用 `T.__init__` / `T.__del__`，也不参与 definite-deleted 诊断；需要 class 元素生命周期时应使用 `new array[T, N]`、placement new 或调用方显式安排构造/析构。`ref[T]` 指针下标可配合它读写运行时长度 buffer，例如 `p[i] = value`。

局部 class value 的拷贝初始化、同名重新赋值和函数/普通方法参数值传递当前都会在 HIR type inference 阶段解析 `__assign__`：如果目标 class 存在可匹配的 `__assign__` overload，则 MIR lowering 按已解析出的函数目标发射方法调用；如果没有 `__assign__`，仍保持逐字段/raw copy fallback。`__assign__` 的参数匹配复用普通 method overload resolution，支持 `__assign__(self, other: cref[T])` 这类签名，调用点会把右侧 lvalue 绑定为 `cref` 地址。class value 参数的 ABI 仍是调用方传对象地址，但 callee entry 会立即建立本地 owned copy，函数体内读写参数都作用于本地副本；method 的 `self` 仍是接收者引用，不按值拷贝。

数组 `new array[T, N]()` / `new array[T, N]([values])` 当前也已支持，返回 `ref[array[T, N]]`；无初始化列表时零初始化固定长度数组，若 `T` 是 class，则要求 `T.__init__` 可无参调用（允许全部参数都有默认值），并对每个元素调用默认构造；有初始化列表时先零初始化再按下标写入元素，class 构造表达式会按值拷贝进数组槽位。若某个 class 元素默认构造抛出 built-in exception，后续元素不会继续构造，已完成构造的前序元素会按逆序析构，随后把异常交给外层 `try/except`；普通 heap array new 会释放刚分配的数组存储，array placement new 不释放 `place` 指向的存储。`N` 必须是编译期具体整数；若写 `new array[T, ...]([values])`，`...` 会由初始化列表长度推断。`new (place) array[T, N]()` / `new (place) array[T, N]([values])` 要求 `place` 是同一 array 类型的 `ref[array[T, N]]` 或可写 array value lvalue，会在已有存储上执行同样的零初始化、元素默认构造或初始化列表写入。`del ref[array[T, N]]` 会释放整块数组内存；若元素类型是带 `__del__` 的 class，会在 `cy_dealloc` 前按逆序逐元素调用析构。

若 `del` 的目标是名字（例如 `del p`），释放后会把该 ref slot 写为 `None`；语义分析会跟踪 definite-deleted ref 名字，顺序代码中的重复 `del p` 会编译时报错，重新赋值或重新声明后可再次 `del`。分支中只有当所有路径都 definite 删除同一个 ref 名字时，分支后才视为已删除；循环体中的删除不会传播到循环后，因为循环可能不执行。复杂表达式形式的 `del expr`，例如 `del holder.ptr` 或 `del factory()` 返回的 `ref[T]`，只释放当前求得的地址，不尝试把来源字段/表达式写回 `None`，也不做重复删除静态诊断。

**多基类规则**：

```python
class A:
    def __init__(self):
        self.a = 1

class B:
    def __init__(self):
        self.b = 2

class C(A, B):
    def __init__(self):
        self.a = 10
        self.b = 20
        self.c = 30
```

class 头部可以声明多个基类，例如 `class C(A, B, Speaker):`。基类按声明顺序线性化，storage class 的字段排在派生类字段之前；非首 storage 基类的方法调用、`vref[Base]` 动态调用和从 vref cast 回 `ref[Base]` 时，receiver/pointer 会调整到对应 base 子对象。interface-only class 只贡献 interface surface 和 vtable slots，不占 object storage layout；它作为非首基类时 field offset 固定为 0，纯接口 diamond 不触发 storage shared-ancestor 冲突。

多基类是正式 class 语义，不应退回到“最多一个名义基类，其余只能是 protocol”的旧规则。若某个多继承布局暂时无法表达，应针对该形态给出明确诊断，而不是整体禁止 `class C(A, B):`。

当前实现为保持 flat struct layout 可解释，保守拒绝以下多基类形态：重复直接基类；多个基类引入同名字段；不同继承路径共享同一个祖先 class；需要通过字段名区分两个 base subobject 的 diamond/重复继承。后续若要支持这些形态，需要引入显式消歧语法或更完整的 base-subobject layout。

### 5.2 值拷贝 vs ref 绑定

| 操作 | 语义 |
|------|------|
| `y = x`（y 新定义或同名重新赋值） | 值拷贝：若可匹配则调用 `y.__assign__(x)`，否则逐字段/raw copy |
| `y: ref[T] = ref(x)` | ref 绑定，y 指向 x，不调用 `__assign__` |
| `f(x)` (传参) | class value 参数在 callee entry 建立本地副本：若可匹配则调用 `__assign__`，否则逐字段/raw copy |
| `f(ref(x))` | ref 传递，不拷贝 |

### 5.3 运算符重载

通过特殊方法实现：

| 运算符 | 方法 |
|--------|------|
| `a + b` | `__add__(self, other)` |
| `a - b` | `__sub__(self, other)` |
| `a * b` | `__mul__(self, other)` |
| `a / b` | `__div__(self, other)` |
| `a // b` | `__truncdiv__(self, other)` |
| `a % b` | `__mod__(self, other)` |
| `a == b` | `__eq__(self, other) -> bool` |
| `a != b` | `__ne__(self, other) -> bool` |
| `a < b` | `__lt__(self, other) -> bool` |
| `a <= b` | `__le__(self, other) -> bool` |
| `a > b` | `__gt__(self, other) -> bool` |
| `a >= b` | `__ge__(self, other) -> bool` |
| `a[index]` | `__getitem__(self, idx)` — idx 可为 int64 或 slice |
| `a[index] = value` | `__setitem__(self, idx, value)` — idx 可为 int64 或 slice；若无匹配 setter，仍可通过返回 `ref[T]` 的 `__getitem__` 写入 |
| `len(a)` | `__len__(self) -> int64` |
| `iter(a)` | `__iter__(self) -> Iterator` |

当前实现已支持 class value 左操作数的二元运算符重载：`+`、`-`、`*`、`/`、`//`、`%`、`==`、`!=`、`<`、`<=`、`>`、`>=` 会在 HIR type inference 阶段映射到对应特殊方法，并复用 class method overload resolution。方法查找与普通方法一致：沿继承链收集候选，按倒序匹配执行“最新原则”，因此子类和后定义的 overload 会优先命中。算术类特殊方法返回类型由方法签名决定；比较类特殊方法必须返回可赋给 `bool` 的类型，否则编译时报错。若 class value 使用某个运算符但没有可匹配的特殊方法，也会在编译期报错。`a[index] = value` 会先按 `__setitem__(self, index, value)` 解析；若无匹配 setter，再回退到返回 `ref[T]` 的 `__getitem__` lvalue 写入。MIR/LLVM lowering 不再按名称猜测 operator 目标，而是消费 HIR 中已解析出的 `resolved_func` / `resolved_setitem`，并按普通 method call ABI 发射调用；若该 method 使用当前异常 ABI，调用点仍会检查隐藏异常状态。

### 5.4 继承

子类方法覆盖父类同名方法，编译期静态决议。不采用 C++ 虚函数机制。

`class C(A, B, ...)` 允许多个基类。基类既可以是有 storage layout 的普通 class，也可以是 interface-only class。interface-only class 只贡献 interface 表面和 vtable slots，不占用对象字段布局；storage class 仍按声明顺序线性化并把基类字段放在派生类字段之前。实现可以对 storage 同名字段、storage 重复祖先、storage diamond 或缺少消歧语法的布局报错，但不能把纯接口 diamond 当作对象布局冲突，也不能把语言规则退回成“最多一个名义基类，其余只能是 protocol”。

```python
class A:
    a: int64

class B:
    b: int64

class Speaker(Protocol):
    @interface
    def speak(self) -> str: ...

class C(A, B, Speaker):
    c: int64

    def speak(self) -> str:
        return "C"
```

多态通过以下方式实现：
- **鸭子类型**：函数不加类型约束，编译期对每种实参类型生成特化
- **variant**：`variant[A, B]` 表示封闭类型集合，按 tag 和编译期已知候选做静态封闭派发
- **`|` 约束**：函数参数用 `A | B` 表示可接受的静态类型集合；它不是 tagged storage
- **vref**：`vref[T]` 是显式动态引用，携带针对注解类型 `T` 的 vtable；方法调用先在 `T` 视角静态选中 overload slot，再通过 vtable 调用实际对象类型的 override

```python
class Animal:
    @interface
    def speak(self) -> str:
        return "..."

class Dog(Animal):
    def speak(self) -> str:    # 覆盖父类 speak
        return "Woof!"

d = Dog()
d.speak()                      # "Woof!" — 静态决议，调用 Dog.speak

# 封闭多态通过引用形态的 variant 实现：
def make_sound(a: variant[ref[Animal], ref[Dog]]):
    print(a.speak())           # variant 静态封闭派发

dog = Dog()
animal = Animal()
make_sound(ref(dog))           # "Woof!"
make_sound(ref(animal))        # "..."

# 开放/动态多态通过 vref 显式表达：
def make_sound_dyn(a: vref[Animal]):
    print(a.speak())           # vref 动态派发，调用 Animal 的 @interface vtable slot

d = Dog()
make_sound_dyn(vref[Animal](d))
make_sound_dyn(vref[Animal](Dog()))  # 临时对象生命周期延长到当前作用域结束
```

### 5.5 继承约束、接口约束与 vref

在泛型参数中，`T: ClassName` 表示**名义子类型约束**：T 必须是 ClassName 或其子类。

```python
class Animal:
    @interface
    def speak(self) -> str: ...

class Dog(Animal):
    def speak(self) -> str:
        return "Woof!"

class Cat(Animal):
    def speak(self) -> str:
        return "Meow!"

# T: Animal 约束 T 必须是 Animal 或子类
def talk[T: Animal](a: T) -> str:
    return a.speak()

talk(Dog())                  # "Woof!"  — Dog 继承自 Animal
talk(Cat())                  # "Meow!" — Cat 继承自 Animal
```

与鸭子类型的区别：

| 约束形式 | 语义 | 示例 |
|---------|------|------|
| `x: Animal`（参数类型） | 可接受 Animal 及其任意子类；按普通静态约束或特化规则处理 | Animal 或任意子类实例 |
| `T: Animal`（泛型约束） | 名义子类型（继承） | 仅 Animal 及其子类 |
| `T: InterfaceName`（泛型约束） | class interface surface 约束；实际类型需继承或满足该 surface 的方法要求；若 interface requirement 使用 associated type，未显式绑定的约束会用 actual class 的 `type Item = ...` 闭合后匹配 | 满足接口方法集合的 class |
| `def f(x: A \| B)`（函数参数联合约束） | 可接受 A 或 B；不携带 runtime tag | A 或 B |
| `x: A \| B`（存储类型） | 等价于 `variant[A, B]`；携带 runtime tag | A、B 或显式 variant value |
| `x: variant[A, B]` | variant 静态封闭派发 | A、B 或显式 variant value |
| `x: vref[Animal]`（虚引用） | 严格按照注解类型 Animal 的 vtable 进行动态派发，不展开为子类 variant | 显式传入 `vref[Animal](value)` |

> 当函数参数需要 runtime tag 分派时，应显式使用 `variant[...]`；`vref[Animal]` 始终携带针对 `Animal` 注解类型的 vtable。

class 同时定义名义类型、对象 layout 和可被显式选择的 interface surface。普通 instance method 是约束函数模板，不直接进入 `vref` vtable。只有 instance `@interface` member 会进入 `vref[T]` 的动态派发表面；`@interface` 中的参数和返回注解是 closed ABI 类型，不再是约束。

```python
class Named:
    @interface
    def name(self) -> str: ...

class Speaker:
    @interface
    def speak(self) -> str: ...

class NamedSpeaker(Named, Speaker):
    @interface
    def title(self) -> str: ...
```

裸 ellipsis method 不隐式声明 interface slot：

```python
class Shape:
    def area(self) -> float64: ...
```

上面的 `area` 只是没有函数体的普通方法声明；它不会进入 `vref[Shape]` surface。只有 `@interface + ...` 才表示 signature-only interface member：slot 已声明、签名是 closed ABI、当前 class 不提供 concrete implementation。soft interface 缺失实现时，vtable slot 指向 compiler/runtime 生成的 trap stub，而不是作为空函数返回。对非 `None` 返回类型，这避免了“空函数返回什么”的不确定性；即使返回 `None`，也保持统一 trap 语义。如果需要 no-op 默认实现，应写普通函数体；如果需要默认实现同时进入 vtable，应给该方法加 `@interface` 且提供函数体：

```python
class Notifier:
    def notify(self):
        pass

class Named:
    @interface
    def name(self) -> str:
        return "<unnamed>"
```

interface-only class 可以只声明 associated type requirement；它不贡献 object storage，但会影响 closed vtable surface：

```python
class Readable:
    type Item

    @interface
    def get(self) -> Item: ...

class IntReadable(Readable):
    type Item = int64
```

这里 `Readable` 和 `IntReadable` 都可以作为 interface target；`vref[Readable[Item = int64]]` 或 `vref[IntReadable]` 是 closed target，`vref[Readable]` 在 `Item` 没有默认值时会编译时报错。带字段或普通 concrete 行为的 class 不能只写 `type Item`，必须给出具体绑定。

`Protocol` 是内建 marker class，用于把 class 标记为硬接口：

```python
class Readable(Protocol):
    @interface
    def read(self) -> str: ...

class File(Readable):
    def read(self) -> str:
        return "data"

class PendingReadable(Readable):
    pass
```

hard Protocol class 的规则：

- `class X(Protocol)` 本身只能声明 `@interface ...` requirement、associated type 声明/绑定，以及其它 hard interface base。
- hard Protocol class 不允许声明实例字段。
- hard Protocol class 不允许提供默认 method body；默认实现应使用普通 class 表达。
- 未绑定 associated type 声明是 hard requirement 的一部分；继承该 Protocol 的 concrete class 若没有获得默认值、base binding 或自身 `type Item = ...`，在实例化、`new`、placement new 或 `vref[Protocol](actual)` 时编译期报错。
- 继承 hard Protocol 的 class 可以继续保持 abstract，例如 `PendingReadable`。
- 当一个 class 被实例化、`new`、placement new、或作为 `vref[...]` 的 actual runtime type 使用时，它必须实现继承来的所有 hard requirements，否则编译时报错。
- `@staticmethod @interface` 在 hard Protocol 中表示 closed static requirement；它合法，但不进入 instance `vref` vtable，并且必须由 staticmethod 实现满足，不能由实例方法误满足。结构化 `vref[Protocol](actual)` witness 生成点也会检查 hard static requirement；若 static requirement 使用 associated type，`vref` target 必须通过默认值或显式 `Protocol[Item = T]` 绑定为 closed signature。hard Protocol requirement 可以声明默认参数值；默认值只做调用点补参，不改变 instance vtable slot key 或 static interface ABI。

普通类型注解和 `vref` storage 不等价。`def f(x: Readable)` 是静态类型约束语义：实参仍按具体 class value / ref / specialization 处理，不会隐式装箱成 vref。需要 runtime dynamic dispatch、长期保存接口引用或跨多个实际类型统一调用时，必须显式写 `vref[Readable]` 并显式构造：

```python
def read_static(x: Readable) -> str:
    return x.read()

def read_dyn(x: vref[Readable]) -> str:
    return x.read()

file = File()
read_static(file)
read_dyn(vref[Readable](file))
```

`@interface` 不允许修饰泛函数或 variadic 函数。被修饰的函数不能有 method-level generic parameters、`*args` / `**kwargs`、无注解参数、缺失返回注解或其它只能在调用点才能确定 ABI 的 open signature 成分；这个限制同样适用于 `@staticmethod @interface` 和 module-level `@interface` function，因为 static interface member 和 module interface function 也都是 closed ABI 成员，不是普通约束泛函数。普通 `@staticmethod` 没有这个限制，仍按普通方法模板处理，可以在调用点单态化。`@interface` 可以和 `@overload` 组合；同名不同可调用签名的 interface member 必须显式使用 `@overload`，其中可调用签名由 receiver kind 和参数类型决定，不能只靠返回类型重载。`@interface` 可以和 `@const` 组合；const receiver 仍是 instance interface member，并按只读 receiver 规则检查 method body，且 const receiver 位参与 interface slot key，不会和同名同参数的 mutable slot 合并。`@interface` 可以和 `@staticmethod` 组合；staticmethod 不绑定 receiver，因此只是 static interface member，不进入 instance vtable；直接 `Class.member(...)`、静态已知 `type[Class]` value 上的 `t.member(...)`，以及 `variant[type[A], type[B]]` 上所有成员共同拥有的 compatible staticmethod / static interface member 调用，都按 closed ABI 参数检查，class 注解表示 exact storage 类型而不是子类约束。若 static interface member 引用 class-level generic parameter，必须先通过 `Class[int64].member(...)` 或 `type[Class[int64]]` 闭合 class target；裸 generic class 上的 static interface member 不作为普通可推断泛函数调用。`variant[type[A], type[B]]` 的 static dispatch 通过 type-object tag 分派到对应 class staticmethod，不由 instance vtable 提供。

`@interface + ...` 是 signature-only declaration，不定义普通可执行函数体。普通 `obj.method()` 只有在 actual type 提供 concrete override 或继承到 concrete default implementation 时才可直接调用；如果只继承到 signature-only interface declaration，会编译时报错。带 concrete body 的 instance `@interface` method 可以被普通 `obj.method()` 直接调用，但该 direct call 的参数和返回值仍按 closed ABI 解释，不退回普通约束语义。soft interface 缺失实现的 runtime trap 只发生在显式 `vref[Interface](obj).method()` 动态边界。

在 `@interface` 签名中，裸 class 类型是 exact closed storage 类型，不是子类约束。例如 `@interface def format(self, x: Base)` 的 slot 参数只能接收 exact `Base` value；`Derived(Base)` 不会被隐式切片后传入同一个 by-value slot。如果需要表达“任意 Base 派生对象”，应显式写 `vref[Base]`；如果需要借用 base 子对象视图，应在 slot 中写 `ref[Base]` / `cref[Base]`，调用点用 `ref(derived)` 形成可写 base view，或让 `cref[Base]` 参数按只读借用规则自动绑定 lvalue；如果需要封闭集合，应写 `variant[Base, Derived, ...]`，并且 class value 参数和返回值都会按 exact member storage 装箱：`Derived` 会进入 `Derived` member，不会被装成 `Base` member。

`vref[Target]` 的 method 集合由 `Target` 的 instance `@interface` surface 决定：包括 `Target` 自己和继承 surface 中的 instance `@interface` methods，以及 overload 后形成的每个可调用签名；不包括普通方法、裸 ellipsis 方法、`__init__` / `__del__` 和 `@staticmethod`。slot 顺序按 class linearization 和源码声明顺序稳定合并。多继承中出现同名函数时，先按继承顺序排列候选，再交给普通 overload/override 规则判定；接口 class 中如果声明同名不同签名，也必须使用 `@overload` 标记，不能为 vtable 单独开后门。

构造 `vref[Target](actual)` 时，编译器基于 `(Actual, TargetSurface)` 生成或复用 vtable。每个 slot 独立填表：若 `Actual` 找到兼容 concrete method，则 slot 指向 wrapper；wrapper 负责把 erased object pointer 调整到实现 owner class 的 receiver，再按 slot 的 closed ABI 调用真实 method。普通方法本身仍保持约束语义；只有用于满足 interface slot 时，编译器才生成按 slot 参数和返回类型固定的 closed ABI instance，例如普通 `def make(self) -> Animal: return Dog()` 可在 `@interface def make(self) -> variant[Animal, Dog]: ...` 的 slot instance 中把 `Dog` exact 装入 `Dog` member。后端 wrapper 必须使用语义阶段为 `(Actual, Slot)` 选出的 closed implementation，不能再按普通签名重新猜测 actual method。若找不到 concrete method 且 target 是 soft interface，则 slot 指向 ABI 完整的 unimplemented trap stub。hard Protocol 缺失 requirement 时不会生成可用 vtable，而是在需要 concrete actual type 的位置报错。

旧的 `protocol Name:` 独立声明语法已移除；interface surface 统一由 `class` 定义，hard compile-time contract 由 `Protocol` marker 表达。

### 5.6 类型作为一等公民

类和函数均为一等公民，可作为值传递。类型别名通过赋值实现：

```python
# 类型别名
MyInt = int64
Vec3 = array[float64, 3]

# 函数别名
Sort = my_sort

# 类别名
DogAlias = Dog
d = DogAlias()              # 等价于 Dog()
```

当前实现已支持普通函数名作为编译期别名和 runtime callable 值，也支持 class 名称别名第一阶段：`DogAlias = Dog` 会被记录为编译期 class alias，不分配运行时 storage；别名可用于构造调用 `DogAlias()`、变量/参数/返回类型注解、容器元素类型等类型位置，以及 `type(DogAlias)` 这类 class type object 反射，语义等价于原始 class `Dog`。class alias 支持 module scope 和函数局部词法 scope；局部 alias 只在定义所在 scope 及其后续可见子 scope 内解析，不泄漏到其它函数。

module scope 和函数局部词法 scope 都支持显式 type-expression alias 第一阶段：`MyInt = int64`、`Nums = list[int64]`、`Vec3 = array[float64, 3]`、`Op = callable[[int64], int64]`、`IntBox = Box[int64]` 等 RHS 以 primitive、ref/cref/vref、container、variant/optional/const、callable 或显式泛型 class 实例类型构造开头的声明会记录为编译期类型别名，不分配运行时 storage；`NoneType` 可作为类型别名 RHS，裸 `None` 始终按值处理。别名可用于变量/参数/返回类型注解和嵌套类型位置，也可用于声明处直接初始化和 alias constructor 形式，例如 `x: MyInt()`、`xs: Nums([1, 2])`、`box: IntBox = IntBox(42)`。若泛型 class type alias 来自显式 import 或经过本模块 `NAME = NAME` 再导出，声明处直接初始化和 alias constructor 仍必须使用源模块中的泛型 class 模板实例化，而不能按当前 scope 的同名查找重新解析。module scope 和函数局部词法 scope 都支持类型别名之间的 `NAME = NAME` 转发，例如 `OtherInt = MyInt`，包括显式导入的 type alias 再导出；这类声明同样不分配 runtime storage，局部 alias 只在当前词法 scope 内可见。

显式 `type[Class]` 类型注解、参数和返回类型也已支持第一阶段 class type object 值：`T: type[Dog] = Dog` 会把 `Dog` 或 class alias lower 为稳定 runtime type id，并可作为普通 `int64` ABI 值存储、传参、返回和比较；若 type object 的静态类型是唯一 class，`T(args...)` 会在编译期解析回该 class 并复用现有 constructor overload、RAII cleanup 和异常 ABI。`type[Interface]` 也可作为第一阶段 interface type-object 约束：`T: type[Speaker] = Dog` 会检查 `Dog` 是否满足 `Speaker` 的 interface surface 或 hard Protocol requirement，并在运行期值中保留 `Dog` 的 actual type id；`type[Readable[Item = int64]]` 会按 associated binding 过滤 actual class。interface type-object 可存储、传参、返回和比较；若 interface 或 hard Protocol 声明了 `@staticmethod @interface + ...` requirement，`T.static_requirement(...)` 会按 runtime type id 分派到满足该 requirement 的 actual class staticmethod。`T(args...)` / `T(name=value)` 这类 interface type-object dynamic construction 已支持第一阶段 runtime type-id constructor dispatch：编译器枚举当前 executable 可见、以及 imported dependency module 可达且满足 target/binding 的 concrete actual class cases，调用匹配 actual class 的 constructor，并返回当前调用点可表示的 result `variant[...]`。constructor table fast path 会把所有 actual case 的显式 positional/keyword 参数规范化为同一组 closed ABI positional 参数；default 参数只有在 table 只有一个 actual constructor case，或多 actual case 在同一 ABI 参数位置提供相同的 side-effect-free literal 默认值且 closed 参数类型一致时，才会被补齐进 table 参数。其它多 actual case 省略 default 参数时仍保守走非 table fallback，`vref[Interface](T(...))` 的 owned-result fast path 也会拒绝这类 actual-specific default。sidecar 中主模块 result `variant[...]` 无法表示的 constructor actual 只参与 ABI validation，不会被隐式加入返回类型。编译器内部已经有 owned-erased constructor result carrier、result layout lookup、cleanup helper，以及 owned-result 到 `vref[Target]` 的 target+actual witness lookup；这些是后续 unknown concrete layout 返回边界的 ABI 基础，不是当前用户可写的 storage 类型。`vref[Interface](T(args...))` 会把 interface type-object construction 降到内部 owned-erased result，再构造非 owning `vref` view；zero-cost EH 路径下，若 actual constructor 可能抛出，boxed constructor helper 会通过 `invoke` 调用，异常边先清理 hidden owned result，再进入外层 `except` / rethrow。constructor 抛出且对象尚未构造完成时，owned-result cleanup 只释放 erased data，不调用 actual destructor。在 `build --dependency-source-imports` 中，该路径已可消费 imported actual class、以及只经 imported `type[Interface]` 返回值暴露的 hidden actual class 的 constructor helper、result layout 和 `(Actual, Interface)` vref witness。linked sidecar 若暴露外部可链接的 vref handle 或 slot pointer，可 materialize 到主模块 `__cy_vref_witness_lookup_entries`；若只暴露 dependency 内部 slot symbols，则当前保守跳过。

显式 `variant[type[A], type[B]]` 注解下也可存储和重赋值 class type object 值，并用 `isinstance(t, type[A])` 按 active variant member 判断当前持有哪个 type object；此时 `type(t)` 返回的是 active member `type[A]` 的 type id，而不是内层 class `A` 的 type id。若 type object variant 的所有成员 class 都能用同一组参数解析 constructor，则 `T(args...)` 会按 type-object variant tag 动态分派构造对应 class value，并返回 `variant[A, B]`；任一成员 constructor 不匹配都会编译时报错。

分支中产生不同类型的同名变量不再自动合流。需要 variant storage 时，必须在第一次写入或分支前显式声明：

```python
if cond:
    value: A | B = A()
else:
    value = B()

value2: variant[tuple[A, int64], tuple[B, int64]]
if cond:
    value2 = (A(), 1)
else:
    value2 = (B(), 2)
```

完整覆盖的 `if` / `elif` / `else` 和带 `case _` 的 `match` 中，只要某个分支第一次写入处显式声明了 `variant[...]`、`optional[...]` 或存储上下文的 `A | B`，后续分支对同名变量的写入会共享这份外层 storage 并自动装箱。没有显式声明时，`value = A()` / `value = B()` 会按普通变量重定义和赋值规则处理，不会推断成 `variant[A, B]`。无显式 `type[...]` 上下文的 `DogAlias = Dog` 仍保持编译期 class alias 语义。

完整一等类型设计中，变量、函数、类的类型由编译器推断或由用户显式声明：
- **编译期可确定具体类型** → 静态类型，如 `type[int64]`、`type[Dog]`
- **需要在同一 storage 中保存多种可能类型** → 显式 `variant[...]` 或存储上下文的 `A | B`

```python
if condition:
    T: variant[type[Dog], type[Cat]] = Dog
else:
    T = Cat
obj = T()             # obj 类型为 variant[Dog, Cat]
```

显式 type-object variant 上的 `T(args...)` 已支持，返回 `variant[Dog, Cat]`。自动 branch union inference 已从当前路线中移除；后续若重新引入，也应作为独立的可控推断规则，而不是默认把所有不同分支类型合成 variant。

---

## 6. 控制流

### 6.1 条件语句

```python
if x > 0:
    print("positive")
elif x < 0:
    print("negative")
else:
    print("zero")
```

表达式形式：

```python
y = x if x > 0 else -x          # 三元表达式
```

### 6.2 循环

```python
# while 循环
while condition:
    do_something()
    if should_stop:
        break                     # 跳出
    if should_skip:
        continue                  # 继续下一次迭代

# for 循环（遍历可迭代对象）
for item in lst:
    print(item)

# 带索引
for i, item in enumerate(lst):
    print(i, item)

# 范围
for i in range(0, 10):           # 0..9
    print(i)

for i in range(10):              # 0..9（从0开始）
    print(i)

for i in range(0, 10, 2):        # 步长为2: 0,2,4,6,8
    print(i)
```

当前实现已支持 `range(...)` 循环、`for item in list_value`、`for i, item in enumerate(list_value)`、`for item in array_value`、`for i, item in enumerate(array_value)`、`for key in dict_value`、`for value in dict_value.values()`、`for item in dict_value.items()`、`for key, value in dict_value.items()` / saved items view / items iterator 中直接解构 item、这些 dict 形式的 `enumerate(...)`、`for item in set_value`、`for i, item in enumerate(set_value)`，以及 tuple 的 `for item in tuple_value` / `for i, item in enumerate(tuple_value)`。若非 enumerate 的内建循环每轮 value 静态类型是 `tuple[...]`，可直接写与 tuple arity 相同的目标列表，例如 `for a, b in list_of_pairs:`、`for a, b in array_of_pairs:`、`for a, b in dict_values_of_pairs:` 或对应 saved iterator；这只是对本轮 value 的 tuple 解构，不会把 `enumerate(...)` 扩展为 `for i, a, b`。list 循环和 `enumerate(list)` 会在 MIR 中展开为基于 `cy_list_len` / `cy_list_get_ref` 的 index loop；dict/set 循环和 `enumerate(dict/set)` 会展开为基于 `cy_dict_len` / `cy_dict_key_ref` / `cy_dict_value_ref` 或 `cy_set_len` / `cy_set_elem_ref` 的 index loop；固定数组循环和 `enumerate(array)` 会展开为基于编译期长度和 GEP 的 index loop；tuple 循环会在 MIR 中静态展开为逐元素读取并重复 lower 循环体：同构 tuple 的循环变量类型为元素类型，异构 tuple 的循环变量类型为 `variant[...]`。

class/ref/cref 对象若静态提供 `__len__(self) -> int64` 和 `__getitem__(self, index: int64) -> T`，当前也可作为 sequence protocol 使用；`vref[T]` 对象要使用同一路径时，`T` 必须把对应 operation 显式声明为 instance `@interface` slot。`len(obj)` 调用 `__len__`，`obj[i]` 调用 `__getitem__`，`for item in obj` 和 `for i, item in enumerate(obj)` 会 lower 为 `i = 0..len(obj)-1` 的 index loop，并在每轮调用 `__getitem__`。若 `__getitem__` 返回的本轮 value 静态类型是 `tuple[...]`，非 enumerate 的 `for a, b in obj` 也可按 tuple arity 解构。若 `__getitem__` 返回 `ref[T]` 或 `cref[T]`，普通读、`for` / `enumerate` 和 membership 会自动读取底层 `T` 值；返回 `ref[T]` 的 `obj[i]` 也可作为可写 lvalue，用于 `obj[i] = value` 或 `ref(obj[i])`；返回 `cref[T]` 的 `obj[i]` 只提供只读借用，不能赋值或绑定为 `ref[T]`。若非只读对象提供 `__setitem__(self, index, value)`，`obj[i] = value` 会优先调用 setter；setter 的 index 参数可为 `int64` 或 `slice`，因此 class 可实现 `obj[1:3] = value` 这类自定义切片写入。`cref` receiver 仍按只读视图处理，不允许通过 `__setitem__` 写入。`value in obj` / `value not in obj` 同样支持 sequence protocol：语义检查要求 `value` 可赋值给 sequence item type `T`，MIR 中生成从 `0` 到 `len(obj)-1` 的线性扫描，逐项调用 `__getitem__` 后做 `==` 比较，首次匹配即结束；`not in` 是该结果的布尔取反。sequence protocol 调用使用当前 method 异常 ABI，因此 `__len__` / `__getitem__` / `__setitem__` 抛出的 built-in exception 可以被调用侧 `try/except` 捕获；若对象类型是 `vref[T]`，调用会走 `T` 的 `@interface` vtable 槽，vref wrapper 会继续透传隐藏异常状态。`enumerate(...)` 的 index 类型为 `int64`。

class/ref/cref/vref 对象若静态提供 `__iter__(self) -> IteratorType` 和 `__next__(self) -> T`，也可作为 iterator protocol 使用：`for item in obj` 会先调用 `__iter__` 获得 iterator 对象，然后重复调用 `__next__`；若 `__next__` 返回的本轮 value 静态类型是 `tuple[...]`，非 enumerate 的 `for a, b in obj` 也可按 tuple arity 解构；`__next__` 抛出 `StopIteration` 时结束循环，抛出其它 built-in exception 时按当前异常 ABI 传播到外层 `try/except`。`enumerate(iterator)` 同样支持，index 类型为 `int64`。显式 `iter(obj)` 也支持这类 class/ref/cref/vref protocol 对象，返回 `__iter__` 的结果，可保存到局部变量后继续用于 `for` / `enumerate`。显式 `iter(list_value)`、`iter(array_value)`、`iter(tuple_value)`、`iter(dict_value)`、`iter(dict_value.values())`、`iter(dict_value.items())` 和 `iter(set_value)` 当前返回内建 iterator 小对象，可保存后用于 `for` / `enumerate`；`iter(dict_value)` 遍历 key。直接 `for item in list_value` / `enumerate(list_value)`、`for item in array_value` / `enumerate(array_value)`、`for item in tuple_value` / `enumerate(tuple_value)`、`for key in dict_value` / `enumerate(dict_value)` 和 `for item in set_value` / `enumerate(set_value)` 仍使用更简单的内建特化 lowering。如果一个类型同时满足 sequence protocol 和 iterator protocol，当前优先使用 sequence protocol；iterator protocol 主要覆盖只提供 `__iter__` / `__next__` 的对象。

### 6.5 match/case

```python
match value:
    case int64 as n:
        print("int", n)
    case "ready" if is_ready():
        print("literal")
    case _:
        print("fallback")
```

当前实现支持 statement-level `match expr:` 的第一阶段 lowering。`expr` 只会求值一次：若 subject 是可寻址 lvalue，MIR 直接使用原地址作为 match subject；否则会把表达式值保存到编译器临时 slot。随后按源码顺序测试 `case`，第一个匹配的分支执行；若没有任何分支匹配且没有 `case _`，则整个 `match` 不执行任何分支。已支持的 pattern 包括：

- `case literal:`：支持整数、浮点、字符串、bool 和 `None` 字面量，语义等价于 `subject == literal`
- `case TypeName:` / `case A | B:`：语义等价于 `isinstance(subject, TypeName)`；对 `variant[...]` subject 会按 runtime tag 判断
- `case _:`：通配分支，匹配所有剩余情况
- `case (p1, p2, ...):`：tuple 解构 pattern；subject 必须是对应 arity 的 tuple，或 `variant[...]` 中 arity 匹配的 tuple member。单元素 tuple pattern 使用 `case (p,):`，与单元素 tuple literal 保持一致。元素 pattern 当前支持 `_`、literal、type pattern、对应的 `as name` 绑定，以及递归嵌套 tuple pattern，例如 `case (int64 as a, (int64 as b, int64 as c) as pair):`。tuple subject 还支持一个可变长度 rest 元素：`case (head, *_, tail):` 只检查 prefix/suffix，`case (head, *middle, tail):` 会把中间段绑定为 case-local tuple 值；若中间段为空，则绑定类型为 `tuple[]`。若 subject 是 `variant[...]`，rest pattern 要求恰好一个 tuple member 满足最小 arity，否则 `*name` 的静态 tuple 类型不唯一，编译时报错。tuple pattern 也支持整体绑定：`case (int64, int64) as pair:` 命中后 `pair` 是匹配到的 tuple 值；若 subject 是 variant tuple member，则先 unwrap active member 再绑定。嵌套 tuple pattern 作为元素时也可用 `as name` 绑定中间 tuple。pattern 命中后绑定名只在该 case body 内有效
- `case ClassName(field as name, other: Type as value):`：class 具名字段解构 pattern。subject 必须是 `ClassName` class value、其派生 class value、`ref[ClassName-or-derived]`、`cref[ClassName-or-derived]`、`vref[ClassName-or-derived]`，或 `variant[...]` 中唯一可赋给 `ClassName` 的 class value member。`ref` / `cref` subject 会先按引用内层类型检查名义子类型关系，再从被引用对象地址读取字段；`vref` subject 只按 annotation 中的类型表面参与这个检查，随后从 vref object pointer 读取字段，不根据 runtime concrete type 选择其它布局。字段 pattern 通过字段名访问，不依赖字段布局顺序；字段子 pattern 支持 `_`、literal、type pattern、tuple pattern、嵌套 class pattern 以及对应的 `as name` 绑定。字段若是 class value，绑定会保持地址别名，不复制对象；primitive / 普通 value 字段绑定为 case-local 值 slot。class pattern 也支持整体绑定：`case Box(value as v) as box:` 中 `box` 是匹配对象的地址别名。继承字段已纳入 class layout：基类字段在前，派生类新增字段在后；基类 pattern 作用于派生对象时，只能看见并解构基类字段前缀，不会复制对象，也不会创建独立子对象切片
- `case ClassName(p1, p2, ...):`：class 位置字段解构 pattern。位置元素按 class layout 字段顺序映射到字段，例如 `case Point(int64 as x, int64 as y):` 等价于按 `Point` 的前两个字段分别匹配。若 class 存在继承，字段顺序为基类字段优先、派生类新增字段随后；基类 pattern 作用于派生对象时，位置字段按基类字段顺序解释。位置元素同样支持 `_`、literal、type pattern、tuple pattern、嵌套 class pattern 和 `as name` 绑定。同一个 class pattern 中也可混用位置字段和具名字段，例如 `case Point(int64 as x, y: int64 as y):`；具名字段仍按字段名访问，且不能重复匹配已经由位置元素映射到的字段。位置元素数量超过 pattern class 的字段数量时编译时报错。`vref[Base]` subject 使用 `case Child(...)` 时会先读取 vtable 中记录的 runtime actual type id：只有实际对象类型正好是 `Child` 时才继续按 `Child` 布局解构 object pointer 并测试字段子 pattern；若实际对象是其它 `Base` 子类则不会读取 `Child` 字段，直接继续测试后续 case。runtime 子类 class pattern 支持与普通 class pattern 相同的字段子 pattern，包括 literal、tuple、嵌套 class pattern 和绑定

`case TypeName as name:` 支持类型绑定：pattern 命中后，`name` 在该 case body 的独立局部作用域中绑定为匹配到的 `TypeName` 值，且不会泄漏到其它 case 或 `match` 之后。若 subject 是 `variant[...]`，primitive / 普通 value member 会从 active member 中 unwrap 出值并存入 case-local slot；class value member 使用 address-preserving binding，`name` 是指向 variant data 中 active member 的 case-local alias。若 subject 本身就是匹配的 class value lvalue，`name` 同样绑定为原对象地址别名。上述 class value binding 不复制对象、不转移所有权，也不注册额外析构。因此 `name.method()` 会直接作用于被匹配对象；如果 subject 是原变量，这类修改会写回原对象或原 variant，如果 subject 是临时表达式，则只作用于 match 临时 slot。若 `TypeName` 是 soft interface 或 hard Protocol target，且 variant subject 有多个但非全部 member 满足该 interface，`name` 会绑定为由命中 member 组成的 subset `variant[...]` 值。`case A | B as name:` 作为 union type pattern binding 时不会把 `name` 绑定为某个单一 member，也不会根据当前 tag 合成子 variant；它绑定整个已匹配 subject，静态类型保持 subject 原类型，case body 内可继续用 `isinstance(name, A)`、`match name:` 或显式 type binding 细分。`case _ as name:` 用于绑定整个 subject：class value lvalue subject 会绑定为原对象地址别名，primitive / 普通 value subject 会绑定为 case-local 值 slot。`case literal as name:` 也已支持，literal pattern 命中后把整个 subject value 绑定到 `name`，绑定类型使用 subject 的静态类型；guard 为 false 时 case body 不执行，绑定也不会泄漏。当前 binding 支持 type、union type、wildcard、literal、tuple 和 class pattern。

`case pattern if guard:` 也已支持。guard 表达式只会在 pattern 命中后求值；guard 为 false 时继续测试后续 case。因此有副作用或可能抛出异常的 guard 不会在 pattern 不匹配时执行。`match` 参与 definite assignment analysis：只有所有可落到后续代码的匹配路径都完成赋值，后续读取才被认为安全；已经以 `return` / `raise` / `break` / `continue` 结束的 case body 不参与后续合并。没有可证明覆盖剩余情况的 `case _` 时，analysis 会保留“无分支匹配”的隐式 fallthrough 路径；若所有静态可达 case 都终止且存在可证明覆盖剩余情况的 `case _`，则 match 后续代码视为不可达。若 subject 静态类型就是 tuple，且某个 tuple pattern 的 arity 与 subject arity 不匹配，该 case 会被视为静态不可达，HIR flow/type inference 和 MIR lowering 都会跳过其 body；带 rest 的 tuple pattern 以最小 arity 判断可达性，例如 `(head, *_, tail)` 可匹配任意长度大于等于 2 的 tuple。`variant[...]` subject 不按这个规则跳过，因为仍需根据 runtime tag 判断可能匹配的 tuple member。当前已支持 named subject 的第一阶段 case 局部类型收窄：若写 `match value:` 且某个分支是 `case TypeName:` / `case TypeName as name:`，则该 case body 内直接读取 `value` 会按 `TypeName` 推断和 lowering；对 variant subject 会 unwrap active member，对 class value subject 会保持 address-preserving alias。该收窄只作用于 case-local scope，不影响其它 case 或 `match` 之后。纯属性链 subject 的第一阶段收窄也已支持：若写 `match name.field:` 或 `match name.field.field...:`，case body 内再次读取同一属性链表达式时，会映射到 match subject slot，并按当前 type pattern 的类型推断和 lowering；对 variant 字段同样会按 tag unwrap，对 class value member 保持地址语义。稳定下标 subject 的第一阶段收窄也已支持：`match stable_expr[index_expr]:` 中的 `stable_expr` 和 `index_expr` 都必须由名字、属性链、下标链或 int/str/bool/`None` 字面量组成；case body 内再次读取同一表达式时按 pattern type 处理。例如 `match values[i]: case int64: return values[i] + 1` 和 `match dict_obj[holder.key]: ...` 都会复用 match subject slot。函数调用、算术表达式、三元表达式和其它可结构化记录的 subject 也会求值一次并保存到 match subject slot；case body 内若重新书写完全相同的表达式，编译器会映射到该 subject slot，并按当前 type pattern 的类型推断和 lowering。例如 `match choose(): case int64: return choose() + 1` 不会再次调用 `choose()`，而是读取已保存的 match subject。也可继续写 `case TypeName as name:` 显式绑定收窄后的值。

覆盖分析不会因为 wildcard pattern 本身就假定带 guard 的 case 必然匹配。当前只证明 bool 字面量及 `not` / `and` / `or` 在正常返回时的布尔结果，并识别相邻、无绑定且纯读取同一 bool 声明的互补 guard；分析不会为了证明覆盖而执行 guard 或省略运行时的 guard 求值。名称（包括 `const`）、算术表达式及函数调用结果本身若无法由上述规则证明，则保守视为未知。因此部分实际总为真的 guard 仍可能使后续读取被静态拒绝；修复引用只读能力和扩展可靠证明之前，不依赖通用常量求值或未经验证的函数摘要。MIR 的布尔 pattern 穷尽检查使用相同的 guard 原则。

---

## 7. 异常处理

### 7.1 语法

```
try:
    pass
except ExcType as e:
    pass
except:
    pass
finally:
    pass
```

- `try ... except ... finally` 遵循类似 Python 的控制流模型：`except` 按源码顺序匹配异常类型，`finally` 无论正常离开、异常传播、`return`、`break` 或 `continue` 都会执行
- 裸 `except:` 等价于 `except BaseException:`，会捕获所有内建异常和继承自 `BaseException` 的用户异常；它不绑定异常对象
- `raise expr` 抛出异常，`expr` 必须是内建异常、异常构造表达式，或继承自 `BaseException` 的用户异常对象/class 构造；非 `BaseException` 子类不能被 `raise` 或 `except`
- 内建异常类型：`BaseException`, `Exception`, `TypeError`, `ValueError`, `RuntimeError`, `StopIteration`
- `StopIteration` 为特殊异常，见 §7.3

```python
def div(a: int64, b: int64) -> int64:
    if b == 0:
        raise ValueError("division by zero")
    return a // b

try:
    result = div(10, 0)
except ValueError as e:
    print("error:", e)
```

当前 parser/lowering 已支持 `except`、裸 `except:` 和 `finally`，并且用户语法只保留 `except`。`try` 至少需要一个 `except` 或 `finally` 子句；`try/finally` 没有匹配异常处理时不会吞掉原异常，而是在 finally 正常结束后继续向外层 `try`、调用者或入口 trap 路径传播。当前实现已经执行 `BaseException` 继承约束：用户异常 class 必须直接或间接继承 `BaseException` / `Exception` / 其它内建异常或用户异常子类，才能用于 `raise` 或 `except`；`except Exception` 与 `except BaseException` 会按继承链捕获用户异常子类。

### 7.2 内建异常层次

```
BaseException           # 所有异常的根
├── Exception           # 常规异常基类
│   ├── TypeError       # 类型错误
│   ├── ValueError      # 值错误
│   └── RuntimeError    # 运行时错误
└── StopIteration       # 特殊：for 循环终止信号
```

### 7.3 StopIteration — 循环终止

`StopIteration` 是特殊异常：

- **在 for 循环体内 raise**：编译器将其解释为循环的 `break`（终止条件），不触发 except 路径
- **在非 for 循环上下文 raise**：按正常异常处理，可被 `except` 捕获

```python
# for 循环内：等价于 break
for item in range(10):
    if item > 5:
        raise StopIteration      # 编译器转换为 break

# 非循环上下文：正常异常
def generator():
    raise StopIteration          # 可被外层 except 捕获

try:
    generator()
except StopIteration:
    print("iteration done")
```

> 此行为与 Python 的 `StopIteration` 语义一致，for 循环内部隐式将其作为迭代终止信号处理。

当前实现已支持在 `for` 循环体内将 `raise StopIteration` / `raise StopIteration()` 静态 lower 为 `break`，适用于 `range`、list、array、tuple 及后续通用 for lowering。非 `for` 上下文中的 `raise BuiltinException` / `raise BuiltinException()` / `raise BuiltinException("message")` 可在当前函数内的 `try/except` 中捕获；可选 message 必须是 `str`，会作为第一阶段 payload 随异常跨普通函数、普通 method、vref 动态 method 和 iterator protocol 调用传播。第一阶段用户异常对象也已支持 `raise MyError(args...)` 这类 class 构造调用形式，其中 `MyError` 必须直接或间接继承 `BaseException`；若 `MyError` 可无参构造（无 `__init__`，或 `__init__` 的非 `self` 参数都有默认值），也可写 `raise MyError`。也可 `raise ref_to_error` 抛出静态类型为 `ref[MyError]` 的已有 heap 异常对象，或 `raise error_value` 抛出静态类型为 `MyError` / `cref[MyError]` 的异常 value；二者同样要求 `MyError` 继承 `BaseException`。`ref` 形式会把 payload ownership 转移给异常系统，后续再次 `del` 同一 ref name 会被 definite-deletion analysis 拒绝；具名 class value 形式会把该局部值 move 到异常 payload，移除原局部 RAII cleanup，避免同一对象被源局部和 payload 双重析构；非名字 lvalue（例如 class field 或 list/dict/array/tuple 元素）和 `cref[MyError]` 形式会从对应地址 heap-copy 到 payload，源 owner 仍按自身正常生命周期清理；非 lvalue 的 value 表达式会按当前值返回/表达式 ABI 先求得源值，再 heap-copy 到 payload，源表达式自身的正常生命周期清理仍会发生。lowering 会在 heap 上构造、移动或复制 `MyError`，把 class type id 写入异常状态，并把擦除后的对象指针写入 `ExceptionState.payload`；`except MyError as e` 可按 class type id 和异常继承链匹配，并把 `e` 绑定为 `ref[MyError]`，except body 可直接写 `e.field` 或 `e().field` 读取异常对象。`except Exception` / `except BaseException` 可捕获对应用户异常子类。为兼容早期 payload 视图，`e.payload` 仍可作为 `uref` 读取并手动 `unsafe_cast`。`except` body 内可写裸 `raise` 重抛当前捕获的异常，也可写 `raise e` 重抛当前 `except ... as e` 绑定；后者会复制该 binding 关联的 exception state，用户异常 payload 对象不会在重抛前释放。静态类型为 `ExceptionRecord` 的普通值也可被 `raise`，例如 `copy = e; raise copy` 或把 `ExceptionRecord` 作为参数传给 helper 后重抛；它会按记录中的 `type_id`、`message` 和 `payload` 写回当前异常状态。若 record 保存的是用户异常 payload，且在当前 except body 内重抛的正是当前捕获 payload，lowering 不会提前释放该对象，payload 会继续交给外层捕获、传播或最终 trap cleanup。except 外裸 `raise` 会编译时报错。若没有可用的本地 `try/except`，则 lower 为运行时 trap。`raise` 后同一基本块内的后续语句不会继续执行。

当前异常 lowering 是 `flag + ExceptionObject` 状态模型；`ExceptionObject` 当前包含 `type_id: int64`、`message: str` 和 `payload: uref` 三个 ABI 字段：

- `raise` 记录异常 flag，并把内建异常 type id、`str` message 与 payload 写入当前 `ExceptionObject`；无 message 的内建异常使用空字符串
- `except` 按源码顺序匹配异常类型；用户异常匹配遵循 class 继承链，内建 `Exception` / `BaseException` 也可捕获对应用户异常子类
- 匹配规则遵循 §7.2 的内建异常层次：`Exception` 捕获 `TypeError`、`ValueError`、`RuntimeError`，不捕获 `StopIteration`；`BaseException` 捕获所有内建异常
- `except BuiltinExc as e` 当前会把 `e` 绑定为本次异常的第一阶段内建异常记录，作用域仅限 except body；该记录是普通只读 record value，拷贝到局部变量或传参后仍支持只读的 `.message -> str`、`.type_id -> int64` 和 `.payload -> uref` 字段访问，并且可用 `raise record_value` 按记录内容重抛，也可用 `type(record_value)` 和 `isinstance(record_value, ExcType)` 按记录中的 runtime type id 反射，但不会在普通值上下文中隐式转换为 `str`，读取 message 必须显式写 `e.message`；built-in exception 的 `payload` 当前为 `None`。`except UserError as e` 若 `UserError` 是 class 异常类型，则把 `e` 绑定为 `ref[UserError]`，同时保留只读的 `e.message` / `e.type_id` / `e.payload` 这些异常状态字段作为兼容视图；用户异常对象自己的普通字段仍按 `ref[UserError]` 读写，且同名对象字段优先于兼容状态字段，因此用户类可以定义并读写自己的 `message` 字段。所有 except binding 都支持基于当前捕获异常 runtime type id 的 `type(e)` 和 `isinstance(e, ExcType)`；父类 except（如 `except Exception as e` / `except BaseException as e`）中也会按实际抛出的内建异常或用户异常子类判断
- `main` 或其它无调用者传播通道的入口中，未匹配异常会编译为运行时 trap
- `try` / `except` / `finally` 体内的普通用户变量均归属所属函数作用域：无论 `try` 正常退出还是抛出异常并被同函数 `except` / `finally` 接管，已构造的普通用户变量都不提前析构，存活至被覆写或函数退出；只有当前 `try` 体内的编译器临时值会在进入 `except` / `finally` 前清理，未捕获异常离开当前函数时则按逆序排空全部存活的函数局部资源
- `except E as e:` 的异常绑定 `e` 保持 `except` 子作用域（离开该 `except` 后失效并随 `cy_end_catch` 释放 payload），而 `except` 体内的普通用户变量归属外层函数作用域，正常离开 `except` 跳往 `after_except` 后仍保持存活，直到被覆写或函数退出；若 `except` 内直接 `return`，先结束当前 catch，再在脱离函数内部 EH 区域后执行函数退出清理
- `except` body 中显式 `raise SomeException`、裸 `raise` 或 `raise e` 重抛 except binding 时，都会按外层 `try/except` 上下文处理；若没有外层 `try/except` 可接收，则 lower 为 runtime trap，不会被当前已经匹配的 except 静默吞掉。若 class 用户异常被 except 正常消费，或 except body 直接 `return`，payload 对象会在离开 except 前调用 `__del__`（若存在）并释放 heap storage；若 except body 抛出新的异常覆盖当前异常，也会先释放旧 payload；裸 `raise`、`raise e` 重抛同一 except binding 和未匹配向外传播不会释放 payload，因为同一异常对象仍继续传播
- `finally` 体内的普通用户变量归属所属函数作用域；正常完成 try body、匹配 except 后继续执行、未匹配异常向外传播、`return`、`break` 和 `continue` 离开 try 语句前都会执行 finally。若 finally 自身执行 `return` / `raise` / `break` / `continue`，会按 Python-like 规则覆盖原先正在离开的控制流；如果被覆盖的是正在传播的用户异常，旧 payload 会先按当前异常状态清理并清空，避免析构遗漏或重复清理。finally 中调用函数抛出的异常不会被同一个 try 的 except 子句捕获，而是交给外层上下文
- 统一异常对象 ABI 的第一阶段已落地：当前传播通道携带 `ExceptionObject` 兼容对象槽，而不是把 exception type id、`str` message 和 `uref` payload 作为 `ExceptionState` 的三个顶层字段散放。built-in `except as e` 仍绑定为内建 `ExceptionRecord` 只读兼容 record value，支持 `e.message -> str`、`e.type_id -> int64`、`e.payload -> uref`、`type(e)` 和 `isinstance(e, ExcType)`；`copy = e` 这类普通值拷贝会保留三个只读字段，`type(copy)` / `isinstance(copy, ExcType)` 会按记录中的 runtime type id 判断，`raise copy` 会按 record 字段重抛；如果 record 重抛的是同一 caught 用户异常 payload，不会在重抛前清理该 payload。用户 class 异常的 `except as e` 绑定为对应 `ref[Class]`，并保留只读异常状态字段兼容视图。同名 class 字段优先于兼容状态字段，因此用户异常对象不会因为定义 `message` / `type_id` / `payload` 字段而丢失普通对象字段访问。built-in exception 的 `payload` 为 `None`，用户 class 构造异常的 `payload` 为对应 heap 对象指针。它还不是最终的可继承/可扩展 heap 异常对象绑定。

实现上，迁移期 MIR 层用 `LegacyExplicitStateSlots(flag, object, type_id, message, payload)` 表达旧显式异常状态槽：`flag` 和 `object` 是 `LegacyExplicitState` 的物理顶层槽，`type_id` / `message` / `payload` 是从内嵌 `ExceptionObject` 二级 GEP 出来的兼容逻辑槽。LLVM ABI 中对应一个隐藏的 `LegacyExplicitState*` 参数，当前结构字段为 `{flag: int64, object: ExceptionObject}`，其中 `ExceptionObject` 为 `{type_id: int64, message: str, payload: uref}`。`except ... as e` 的 MIR binding metadata 也保留当前 `ExceptionObject` 槽以及三个兼容字段槽；用户表面仍按当前阶段暴露为 built-in `ExceptionRecord` 兼容值或用户异常 `ref[Class]`，但后续升级为对象绑定时不应再丢失 object 槽。`main` 保持无参数外部入口 ABI，并在 entry 内部分配本地 legacy explicit state；普通 Cy 函数和普通 class method 若仍处于 legacy explicit boundary，会额外接受一个隐藏的 `LegacyExplicitState*` 参数，并在函数 entry 通过字段 GEP 得到内部 `flag` 和内嵌 object，再从 object 得到 `type_id` / `message` / `payload` 兼容槽。legacy explicit 函数/method 之间的 `CALL` 会追加同一个 hidden state 指针，并在调用后检查 `flag`：若有异常且当前函数有本地 `try/except`，则跳入本地 except dispatch；若没有本地 except 但当前函数也有隐藏异常状态，则执行当前函数 cleanup 后返回默认值，把异常继续留给调用者处理。`vref[T]` 的 legacy 动态 method 调用会把同一个隐藏异常状态传入 vtable wrapper，wrapper 再转发给实际 method，因此迁移期 legacy vref 动态派发不会截断 built-in exception 传播。

当前第一阶段有意保留的边界：

- 隐藏异常 ABI 当前只作为迁移期 legacy boundary 保留；普通函数、普通 class method、constructor 和基础动态调用主线已经转向 zero-cost EH。`__del__` 采用 **Python 风格不可抛异常语义**：HIR 语义阶段不再限制 `__del__` 内部可执行的表达式或语句（允许 `print`、调用任意 helper、构造含清理逻辑的对象、调用 runtime callable / `vref`、显式 `del`、`try`/`except`/`finally` 与 `raise`）；若 `__del__` 体存在未捕获异常逃逸，编译器在 `ClassName.__del__` 出口边界统一捕获该异常，向标准错误流（`stderr`）输出 CPython 风格报告（`Exception ignored in: ClassName.__del__\nExcType: message\n`，无消息时不带 `: `），释放用户异常 payload 后正常返回，绝不向外层传播异常，也不再在活动异常展开期间触发 C++ 风格 `terminate`。因此所有调用方（局部作用域、容器、聚合、closure、动态 cleanup stack、`del`、`__cy_module_fini`）都将 `__del__` 视为对外不抛异常，其余析构与外层原始异常均正常继续。support/runtime extern 调用仍按普通调用 ABI 处理
- 当前支持继承 `BaseException` 的 class 构造调用形式、可无参构造 class name、`ref[ExceptionSubclass]` 以及 exception class value 的用户异常对象传播；`except MyError as e` 会将 `e` 绑定为 `ref[MyError]`，且可用 `raise e` 重抛该 except binding。具名 destructible exception value 的 `raise err` 会 move ownership 到 payload；字段/容器元素等非名字 lvalue、`cref[ExceptionSubclass]` 和函数返回等非 lvalue value 表达式仍按当前值 ABI 产生源地址或源值并 heap-copy 到 payload，源对象的正常析构不等同于 payload double-clean
- 用户异常 payload 对象当前由 `raise MyError(...)` heap 分配并随异常状态传播；被匹配 except 消费或最终 uncaught trap 前会释放，向外传播和裸重抛保留同一 payload 对象
- 后续若继续演进异常对象模型，`ExceptionState.object` 可从当前内嵌 `ExceptionObject` 值升级为统一 heap 异常对象指针；`except as e` 也可从当前的内建 `ExceptionRecord` 兼容视图升级为异常对象绑定

---

## 8. 模块系统

### 8.1 导入

```python
import math                   # 导入整个模块，访问 math.sqrt
import math as m              # 别名
from math import sqrt, sin    # 导入指定名称
from math import *            # 导入全部（不推荐）
```

当前实现允许 import 出现在 module 顶层 declarations 区域；若模块使用顶层可执行语句合成入口，则第一条可执行语句之后不能再出现 import、class、function、const 或 module global 声明。显式 `main()` 与顶层可执行语句不能混用。

当前 module 自己的非 `const` 顶层变量有真实 runtime storage；被实际拉入当前 executable 的 imported functions 所依赖的 imported globals 也会有独立 runtime storage。入口 `main()` 会先调用内部 `__cy_module_init()` 初始化这些 storage，再执行用户写在 `main()` 中的语句。imported module 的 `main()` 不会执行。

module global 支持 primitive、ref-like、container handle 以及 class value。class value global（例如 `g: Box = Box(1)`）在 `__cy_module_init()` 中直接在全局 storage 上调用构造函数；如果 initializer 是另一个 class value 且目标类型定义了 `__assign__`，则初始化会调用 `__assign__`，否则使用普通存储/拷贝路径。`main()` 正常返回前会先释放局部 RAII 对象，再调用内部 `__cy_module_fini()`；`__cy_module_fini()` 会按初始化列表逆序调用 class value global 的 `__del__`（若类型定义了析构方法）。若 global 初始化期间抛出 built-in exception，`__cy_module_init()` 会按逆序析构已经完成初始化的 class value globals，然后走原有 uncaught exception trap 路径；未完成初始化的当前 global 不会被析构。

编译器 artifact 管线中，`--dependency-source-imports` 可为入口文件可达的非 builtin import graph 自动生成 interface ABI sidecar，并把这些 sidecar 作为 linkable ABI 输入参与 `type[Interface]` static/constructor witness collection 和 vref witness collection。`run` / `ir` 仍只消费 sidecar，不链接 import source object；`build --dependency-source-imports` 已支持 import graph object split 的第一阶段：主模块把 imported dependency top-level function、imported class method 和 imported global storage 降为 external declaration，dependency source 编译为独立 object + sidecar 并接入 native link，公开顶层函数、overloaded 顶层函数、constructor、instance method、staticmethod、overloaded class method 和 public global 以 module-qualified ABI symbol 导出，dependency module lifecycle 由 object 中的 module-qualified global ctor/dtor 执行。constructor witness 只会 materialize 主模块 result `variant[...]` 已能表示的 actual/result index；sidecar 中主模块 by-value result `variant[...]` 无法表示的 constructor actual 只做 validation，不扩展主模块 constructor table。result layout metadata 已可从 linkable sidecar materialize 到主模块 `__cy_type_object_result_layouts` lookup index，作为 owned-erased result constructor call 的 size/align/drop 前置索引；vref witness descriptor 当前为 v3 `{target_key_hash, actual_type_id, slots, clean_slots, vtable_handle}`，linkable sidecar 若暴露外部可链接 vtable handle 或外部可链接 slot pointer，就可 materialize 到主模块 `__cy_vref_witness_lookup_entries`。因此 `vref[Interface](T(args...))` 这类 owned-erased 结果路径可跨 object 消费 hidden actual；但普通 `type[Interface]()` 的 unknown concrete by-value storage/ownership ABI 仍属于后续工作。

顶层 import 语句可以带 decorator：

```python
@decorator
from math import sqrt, sin

@decorator
from math import *

@decorator
import math
```

语法层面它表示把导入语句交给对应 decorator handler 处理。当前 HIR 会保留 decorator 名称和调用参数元数据，import selection 阶段也消费同一份内建 decorator handler registry；目前唯一内建 import decorator 是无参数 `@overload`，`@overload` 和空调用形式 `@overload()` 等价。同一 import 上重复叠加 `@overload` 是幂等的，语义仍是 overload import。带非空参数的 `@overload(...)`、未知 import decorator、把已知但不支持 import target 的 decorator 用在 import 上，以及不同 import decorator 的组合目前都会编译时报错。

函数和 class 语法也会保留 decorator metadata，并统一通过同一份内建 decorator handler registry 校验；当前只有语言内建 decorator 有定义语义：`@overload` 可用于 import、module function 和 class method，局部函数上仍会报错；用于 import 时 handler 语义会把 import binding mode 设为 append、只选择导入模块中的函数并拒绝 namespace import；用于函数/method 时 handler 语义会把函数绑定模式设为 append 而不是 replace。`@const` 只用于 class method，其 handler 语义会把 method 标记为可通过 `cref` receiver 调用，调用解析和 method body 只读检查都消费这个 capability；`@staticmethod` 只用于 class method，其 handler 语义会把首个 `self` 参数从方法 ABI 中移除，并支持 `obj.method(...)`、`ClassName.method(...)`、静态已知 `type[Class]` value 上的 `t.method(...)`、以及 soft/hard `type[Interface]` value 上满足 `@staticmethod @interface + ...` requirement 的 runtime static witness dispatch，且都不绑定 receiver；普通 `@staticmethod` 仍可带 method-level generic，并按调用点单态化。`@interface` 可用于 module function 和 class method，其 handler 语义会把该 function/method 标记为 closed interface ABI：参数和返回注解是实际 ABI 类型，不再是普通约束。module-level `@interface` function 必须提供函数体，直接调用时按 closed ABI 检查参数和返回值，不进入 instance vtable，也不是 FFI export marker；signature-only `@interface ...` 只用于 class interface member。instance `@interface` method 进入 `vref[T]` 的 vtable surface，且必须声明 `self` receiver；无 receiver 的 closed interface member 必须显式写 `@staticmethod @interface`。`@const @interface` 仍是 instance slot 且保留只读 receiver 检查，`@staticmethod @interface` 是 closed static interface member 但不进入 instance vtable，且同样不能是泛函数、variadic 函数或 open signature 方法；`__init__` / `__del__` 这类生命周期 method 不能标记为 `@interface`。`@interface` 不接受参数，空调用形式 `@interface()` 也会被拒绝；它不允许修饰泛函数、`*args` / `**kwargs` variadic 函数、缺失返回注解或 open signature 方法；可与 `@overload`、`@const` 和 `@staticmethod` 组合。内建 function/class decorator 目前都不接受参数，空调用语法也不等价于无参数 marker，且当前没有任何 class decorator target handler；decorator 组合和冲突也由 handler metadata 定义，例如 `@const` 与 `@staticmethod` 不能叠加。未知 function decorator、未知 class decorator、local function 上误用 `@const`、`@staticmethod` 或 `@interface`、module function 上误用 `@const` 或 `@staticmethod`、以及把已知 function decorator 用在 class 上，都会在 name resolution 阶段明确报错。完整用户宏/装饰器机制留给后续实现，后续实现必须扩展 decorator handler registry，而不是让未知 decorator 静默穿过语义阶段。

### 8.2 导出

- 默认所有顶层公有（public）
- 以下划线 `_` 开头的名称为模块私有

```python
# math.cy 模块
PI: const[float64] = 3.14159            # public 编译期常量
_INTERNAL: const[int64] = 42           # private 编译期常量

def sqrt(x: float64) -> float64:
    # ...
```

### 8.3 模块文件结构

```
./
  main.cy                     # 入口
  math.cy                     # 模块 math
  utils/
    __init__.cy               # 包初始化
    string_utils.cy           # 子模块
```

当前实现已支持按 dotted module name 查找文件：`import utils` 会优先查找 `utils.cy`，找不到时查找 `utils/__init__.cy`；`from utils.string_utils import name` 会查找 `utils/string_utils.cy`。导入模块内的 `__name__` 使用对应 dotted module name，例如 `utils` 或 `utils.string_utils`。

### 8.4 入口点

模块本身可执行，通过 `__name__` 判断是否作为入口模块运行：

```python
# my_module.cy
def run():
    print("Hello, World!")

if __name__ == "__main__":
    run()

# 或直接顶层执行
print("Hello, World!")
```

当前实现中，入口模块会注入 `__name__ = "__main__"`，导入模块会注入自身 dotted module name；module 顶层支持在 declarations/imports 之后书写可执行语句，编译器会把这些语句按源码顺序合成为入口 `main() -> int64`，因此 `if __name__ == "__main__": ...` guard、顶层函数调用表达式和顶层 `return` 都可直接作为入口执行路径。被 import 的模块即使包含同样的顶层可执行语句，也只作为该模块的普通导入入口函数存在，不会覆盖当前 executable 的入口。显式 `def main() -> int64` 仍保持支持；当前显式 `main` 和顶层可执行语句不能混用，并且第一条顶层可执行语句之后不能再出现 import、function、class、const 或 module global 声明。顶层 `NAME = expr` 仍按 module global 声明解释，不是 Python 式运行时重赋值；需要运行时修改已有 global 时，应在顶层调用的函数体内使用 `global NAME` 后赋值，或使用其它非裸名字 assignment 形式。

---

## 9. 完整示例

完整示例同样遵守当前 module 文件结构规则：所有 import、class、function、const 和 module global 声明必须出现在顶层可执行语句之前；入口执行块放在文件末尾。

```python
# ============================================
# 示例：用 Cy 实现一个简单的动态数组
# ============================================

class Vec[T]:
    def __init__(self):
        self.data: ref[T] = None
        self.len: int64 = 0
        self.cap: int64 = 0

    def __del__(self):
        if self.data != None:
            dealloc(self.data)
            self.data = None

    def push(self, value: T):
        if self.len >= self.cap:
            self._grow()
        self.data[self.len] = value
        self.len = self.len + 1

    def _grow(self):
        new_cap = 4 if self.cap == 0 else self.cap * 2
        new_data: ref[T] = alloc(T, new_cap)
        for i in range(self.len):
            new_data[i] = self.data[i]
        if self.data != None:
            dealloc(self.data)
        self.data = new_data
        self.cap = new_cap

    def __getitem__(self, idx: int64) -> ref[T]:
        return ref(self.data[idx])

    def __len__(self) -> int64:
        return self.len

# === 鸭子类型示例 ===
def twice(x):
    return x + x

# === 集合类型示例 ===
def use_collections():
    # 列表
    lst: list[int64] = [1, 2, 3]
    lst.append(4)

    # 字典
    d: dict[str, int64] = {"a": 1, "b": 2}
    d["c"] = 3

    # 集合
    s: set[int64] = {1, 2, 3, 3}   # {1, 2, 3}

    # 元组
    t: tuple[int64, str] = (42, "answer")

    # 定长数组（编译期大小）
    SIZE: const[int64] = 4
    arr: array[float64, SIZE]()              # 默认初始化
    arr2: array[float64, ...]([1.0, 2.0])    # ilist，N 推断为 2
    arr[0] = 3.14

# === variant 多态示例 ===
class Dog:
    def speak(self) -> str:
        return "Woof!"

class Cat:
    def speak(self) -> str:
        return "Meow!"

def make_sound(animal: variant[Dog, Cat]):
    # 显式 variant：按 tag 静态封闭派发
    print(animal.speak())

# === 联合约束示例 ===
def safe_trunc_div[T: int64 | float64](a: T, b: T) -> T:
    if b == 0:
        return T()             # 零值
    return a // b              # 截断除法，返回同一 T；/ 对整数会返回 float

# === 使用 ===
if __name__ == "__main__":
    v = Vec[int64]()
    v.push(10)
    v.push(20)
    v.push(30)

    for val in v:
        print(val)              # 10, 20, 30

    print(v[0])                 # 10
    print(len(v))               # 3

    r: ref[int64] = ref(v[0])   # 获取 ref
    r() = 99                    # 解引用写入
    print(v[0])                 # 99

    print(twice(5))             # 10
    print(twice("ha"))          # "haha"
    print(twice([1, 2]))        # [1, 2, 1, 2]

    use_collections()

    make_sound(variant[Dog, Cat](Dog()))  # "Woof!"
    make_sound(variant[Dog, Cat](Cat()))  # "Meow!"
    make_sound(variant[Dog, Cat](Dog()))  # "Woof!"
```

---

## 10. 需要进一步讨论的问题

1. **并发模型**: 未涉及，可作为后续扩展
2. **class/interface 扩展**: class-as-interface 已成为主设计方向；旧 `protocol Name:` 声明语法已移除，语义迁移到 `class` surface。class interface associated type 的声明、默认值、显式 runtime binding（如 `vref[Readable[Item = int64]]`）、interface-only class layout 判定、对应 closed surface，以及 soft/hard `type[Interface]` static witness dispatch 已进入当前语义。后续仍需稳定 vtable/witness surface key 到可导出 ABI 级别，并补齐更完整的 type-erasure/reflection 机制
