# Cy 语言语法设计

## 设计哲学

- **句法**: 类 Python（缩进敏感、简洁可读）
- **语义**: 类 C++（RAII、确定性析构、值语义）
- **泛型**: 所有函数默认都是模板函数，类型注释 = 约束，非强制声明
- **引用/指针**: 显式 `ref[T]` / `cref[T]` / `uref` / `vref[T]` 管理引用，`variant[A,B]` 管理封闭类型集合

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

vref[T]                   # 虚引用：可空、可重新绑定，底层为 ptr + 针对 T 的 vtable
                          #   不拥有指向的对象，离开作用域不触发析构
                          #   只能调用 T 声明的方法，动态调用走 vtable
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
- **有类型注释** → 该注释是**约束**，实参必须结构化兼容约束类型

```python
# 纯鸭子类型：a, b 只要支持 + 操作即可
def add(a, b):
    return a + b

# 约束版本：a, b 必须支持 int64 的全部操作
def add_i64(a: int64, b: int64) -> int64:
    return a + b
```

### 1.6 `|` 语法：约束上下文 vs 类型上下文

`A | B` 在不同上下文中语义不同：

**类型上下文（变量声明）**: `A | B` 等价于 `variant[A, B]`

```python
x: int64 | float64 = 42          # x 是 variant[int64, float64]
x: int64 | float64 | str          # variant[int64, float64, str]
```

**约束上下文（函数参数）**: `A | B | C` 作为**可选类型组合**，编译器接受所有可能类型的并集：

```python
# 约束: value 可以是 int64, float64, 或 variant[int64, float64]
def f(value: int64 | float64):
    pass

f(42)                            # ✓ int64
f(3.14)                          # ✓ float64
f(variant[int64, float64](42))   # ✓ variant
```

对于 `A | B | C` 约束，可选类型包括：
- 单类型：`A`, `B`, `C`
- 组合类型：`variant[A, B]`, `variant[A, C]`, `variant[B, C]`, `variant[A, B, C]`

若包含 `None`，如 `A | B | None`，则：
- 等价于 `optional[A, B]`（即 `variant[A, B, None]`）
- `None` 可直接作为实参传入，编译器视为 variant 中持有 None
- `optional[T]` 是 `variant[T, None]` 的语法糖

即参数的「最宽」类型为 `variant[A, B, C]`，编译器保证在该 variant 上所有操作一致。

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

# 约束上下文中的 None
def maybe(x: int64 | None):
    if x == None:
        print("nothing")
    else:
        print("got:", x)

maybe(42)                    # "got: 42"
maybe(None)                  # "nothing"
```

### 1.8 反射：type 与 isinstance

`type(expr)` 在编译期获取表达式的静态类型；若类型不确定（如 variant），则在运行时返回实际持有的具体类型。

`isinstance(expr, T)` 判断 expr 的类型是否兼容 T：
- **编译期可确定** → 静态消解，无运行时开销
- **编译期不确定**（如 `variant[A, B]`） → 运行时通过 variant 标签动态检查

```python
def describe(x: int64 | float64 | str):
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

### 1.9 引用转换与生命周期

安全转换：

```python
d = Dog()

r: ref[Dog] = ref(d)                 # lvalue T -> ref[T]，显式
c: cref[Dog] = d                     # lvalue T -> cref[T]，可自动绑定
u: uref = r                          # ref[T] -> uref，安全擦除类型
v: vref[Animal] = vref[Animal](d)    # T/ref[T] -> vref[Animal]，显式动态引用
```

`vref[T]` 严格按照注解类型 `T` 构造动态调用表。即使传入的是 `Dog`，`vref[Animal](d)` 的可调用方法集合也由 `Animal` 决定，不会展开成 `Dog` 或其他子类的 variant。

需要显式 unsafe 的转换：

```python
r1: ref[Dog] = ref[Dog].unsafe_cast(u)    # uref -> ref[Dog]
r2: ref[Dog] = ref[Dog].unsafe_cast(v)    # vref[Animal] -> ref[Dog]
```

引用类型都不拥有目标对象，也不延长普通局部变量的生命周期。例外是 `vref[T](Temporary())` 这种显式构造：为了支持强类型传参，临时对象生命周期延长到当前作用域结束。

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

### 2.5 元组字面量

```
(1, "hello", True)       # tuple[int64, str, bool]
(42,)                   # 单元素元组 tuple[int64]
()                      # 空元组 tuple[]
```

### 2.6 字典字面量

```
{"name": "Alice", "age": 30}     # dict[str, int64]
{}                               # 空字典，类型由上下文推断
{"a": 1, "b": 2, "c": 3}         # dict[str, int64]
```

### 2.7 集合字面量

```
{1, 2, 3}               # set[int64]
{"a", "b"}              # set[str]
{}                      # 空花括号 = 空字典（非集合）
                        # 空集合需用 set[T]() 构造
```

### 2.8 数组构造

```
array[int64, 3]([1, 2, 3])           # 显式 N=3
array[int64, ...]([1, 2, 3])         # N 由 ilist 长度推断 → 3
array[int64]([1, 2, 3])              # 等价于上一行
array[float64, 4]()                   # 默认初始化
```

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

---

## 3. 变量与常量

### 3.1 语法

- **变量定义**：作用域内首次赋值即定义变量，类型由赋值对象推断
- **类型推断**：默认缺省类型声明，采用懒惰求解——泛型/模板类型在实际调用时确定具体类型
- **延迟初始化**：允许声明 `x: T` 不赋初值，但使用前必须确定赋值（definite assignment analysis）
- **作用域查找**：当前作用域未定义的变量，默认查找外层作用域
- **隔离作用域**：`x: T` 类型声明或 `x = ...` 首次赋值均在本作用域创建新变量，隔离外层同名变量
- **显式外层声明**：`nonlocal x` 或 `global x` 声明外层作用域变量
- **歧义报错**：若同一作用域内存在分支——一条分支读取 `x`（外层），另一条分支写入 `x`（本层）——编译器应报错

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

---

## 4. 函数

### 4.1 语法规则

- 所有函数默认都是模板（泛型），采用懒惰求解——实际调用时编译器对实参类型组合生成特化代码
- 类型注释为**约束**（constraint），而非强制类型
- 显式泛型参数 `[T]` 用于表达类型间关系
- 泛型参数约束主要有两种形式：继承约束（名义子类型）、联合约束（`|`）。结构化 protocol/interface 约束留待未来设计
- 函数重写与重载是 module/class 层级的静态机制，详见 [overload-resolution.md](overload-resolution.md)
- `*args` / `**kwargs` 变长参数已支持，见 §4.4
- 动态解包 `foo(*dat)` 时，`args` 元素类型为 `cref[T]`（对元组元素的常量引用）
- `ref[T]` 参数传参需显式 `ref(...)`；`cref[T]` 参数自动绑定，无需显式 `cref(...)`
- `vref[T]` 参数传参需显式构造 `vref[T](...)`，以保证类型匹配；`vref` 绑定临时对象时，临时对象生命周期延长到当前作用域结束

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

# T: A | B（联合约束）→ T 必须是 A、B 或 variant 组合
def pick[T: A | B](a: T, b: T) -> T:
    return a

# === 默认参数 ===
def greet(name: str, greeting: str = "Hello") -> str:
    return greeting + " " + name

# === 引用与 cref 参数 ===
def increment(x: ref[int64]):
    x() = x() + 1                    # 解引用修改

def read_value(x: cref[int64]) -> int64:
    return x + 1                     # cref 自动解引用，无需 x()

def dyn_speak(x: vref[Animal]) -> str:
    return x.speak()                 # vref 动态派发，调用 Animal vtable 中的方法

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

- `-> type` 可选，省略时函数返回 `None`（即不返回有意义的值）
- 无显式 `return` 时，函数返回 `None`
- 支持多返回值，`-> T1, T2` 与 `-> tuple[T1, T2]` 均可，语义等价
- return 多个值用逗号分隔，`return a, b` 与 `return (a, b)` 均可

```python
def divrem(a: int64, b: int64) -> int64, int64:
    return a // b, a % b

q, r = divrem(17, 5)       # q=3, r=2
```

### 4.3 闭包与 Lambda

函数内可通过 `def` 定义闭包，语法与普通函数一致。**程序员自行负责生命周期和安全**。

**闭包捕获规则**：
- 默认**值传递**（捕获时拷贝变量值）
- 通过 `nonlocal` / `global` 声明的变量走**引用传递**（捕获外部变量的引用）

```python
def make_counter(start: int64):
    count = start
    def inc() -> int64:
        nonlocal count         # 声明 count 为外层变量（引用传递）
        count = count + 1
        return count
    return inc                 # 返回闭包

f = make_counter(0)
print(f())                     # 1
print(f())                     # 2
print(f())                     # 3

# 值捕获示例
def make_greeter(name: str):
    def greet() -> str:        # name 默认值捕获
        return "Hello, " + name
    return greet
```

**Lambda 表达式**：

```
lambda params: expr
```

- 支持参数类型声明：`lambda (x: int64), y: x + y`
- 捕获变量默认值传递
- 引用传递需显式 `ref(var)` 标注：`lambda x, y: x + y + ref(z)`

```python
# 简单 lambda
add = lambda (x: int64), (y: int64): x + y
print(add(3, 4))               # 7

# 引用捕获
z = 10
f = lambda x: x + ref(z)       # z 引用捕获
```

---

## 5. 类与 RAII

### 5.1 语义

- 采用 C++ RAII 语义：对象离开作用域时确定性析构
- 构造函数：`__init__(self, ...)`
- 析构函数：`__del__(self)` — 普通对象离开作用域时自动调用，不可手动 `del`
- 手动析构：仅 `new` 分配后由 `ref` 持有的对象支持 `del x` 手动释放
- 拷贝赋值初始化：`__assign__(self, other: T)` — 新变量通过 `=` 从已有值初始化时调用。若未定义，编译器生成逐字段拷贝
- 字段声明：在 `__init__` 中通过 `self.field = ...` 声明
- 类支持泛型参数，可带类型约束与默认值：`class MyCls[T1, T2: int32 | float32 = int32]`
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

### 5.2 值拷贝 vs ref 绑定

| 操作 | 语义 |
|------|------|
| `y = x`（y 新定义） | 值拷贝：调用 `y.__assign__(x)` |
| `y: ref[T] = ref(x)` | ref 绑定，y 指向 x，不调用 `__assign__` |
| `f(x)` (传参) | 值传递，调用 `__assign__` 拷贝 |
| `f(ref(x))` | ref 传递，不拷贝 |

### 5.3 运算符重载

通过特殊方法实现：

| 运算符 | 方法 |
|--------|------|
| `a + b` | `__add__(self, other)` |
| `a - b` | `__sub__(self, other)` |
| `a * b` | `__mul__(self, other)` |
| `a / b` | `__div__(self, other)` |
| `a == b` | `__eq__(self, other) -> bool` |
| `a < b` | `__lt__(self, other) -> bool` |
| `a[index]` | `__getitem__(self, idx)` — idx 可为 int64 或 slice |
| `len(a)` | `__len__(self) -> int64` |
| `iter(a)` | `__iter__(self) -> Iterator` |

### 5.4 继承

子类方法覆盖父类同名方法，编译期静态决议。不采用 C++ 虚函数机制。

多态通过以下方式实现：
- **鸭子类型**：函数不加类型约束，编译期对每种实参类型生成特化
- **variant**：`variant[A, B]` 表示封闭类型集合，按 tag 和编译期已知候选做静态封闭派发
- **`|` 约束**：函数参数用 `A | B`，编译器以 `variant[A, B]` 为最宽类型
- **vref**：`vref[T]` 是显式动态引用，携带针对注解类型 `T` 的 vtable，方法调用走 vtable

```python
class Animal:
    def speak(self) -> str:
        return "..."

class Dog(Animal):
    def speak(self) -> str:    # 覆盖父类 speak
        return "Woof!"

d = Dog()
d.speak()                      # "Woof!" — 静态决议，调用 Dog.speak

# 封闭多态通过 variant + | 约束实现：
def make_sound(a: Animal | Dog):
    print(a.speak())           # variant 静态封闭派发

make_sound(Dog())              # "Woof!"
make_sound(Animal())           # "..."

# 开放/动态多态通过 vref 显式表达：
def make_sound_dyn(a: vref[Animal]):
    print(a.speak())           # vref 动态派发，调用 Animal vtable

d = Dog()
make_sound_dyn(vref[Animal](d))
make_sound_dyn(vref[Animal](Dog()))  # 临时对象生命周期延长到当前作用域结束
```

### 5.5 泛型中的继承约束

在泛型参数中，`T: ClassName` 表示**名义子类型约束**：T 必须是 ClassName 或其子类。

```python
class Animal:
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
| `x: Animal`（参数类型） | 可接受 Animal 及其任意子类；在具体调用/实例化中形成对应的 variant 候选集合 | Animal 或任意子类实例 |
| `T: Animal`（泛型约束） | 名义子类型（继承） | 仅 Animal 及其子类 |
| `x: A \| B`（联合约束） | variant 静态封闭派发 | A、B 或 variant 组合 |
| `x: vref[Animal]`（虚引用） | 严格按照注解类型 Animal 的 vtable 进行动态派发，不展开为子类 variant | 显式传入 `vref[Animal](value)` |

> 当 `x: Animal` 作为约束时，编译器可在具体调用/实例化中把实际可能出现的 `Animal` 及子类组合表示为 variant 候选集合，并走静态封闭派发。`vref[Animal]` 不按这个原则展开；它始终携带针对 `Animal` 注解类型的 vtable。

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

一等公民（变量、函数、类）的类型由编译器推断：
- **编译期可确定具体类型** → 静态类型，如 `type[int64]`、`type[Dog]`
- **编译期无法确定**（如条件分支产生不同类型） → 动态类型 `variant[type[A], type[B], ...]`

```python
if condition:
    T = Dog           # T 类型为 variant[type[Dog], type[Cat]]
else:
    T = Cat
obj = T()             # obj 类型为 variant[Dog, Cat]
```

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

---

> **match/case 模式匹配暂不支持**，未来版本引入。目前通过 `if isinstance` 实现类型分支，通过 `if/else` 实现值分支。

---

---

## 7. 异常处理

### 7.1 语法

```
try:
    ...
catch ExcType as e:
    ...
```

- `raise expr` 抛出异常，`expr` 必须继承自 `BaseException`
- 内建异常类型：`BaseException`, `Exception`, `TypeError`, `ValueError`, `RuntimeError`, `StopIteration`
- `StopIteration` 为特殊异常，见 §7.3

```python
def div(a: int64, b: int64) -> int64:
    if b == 0:
        raise ValueError("division by zero")
    return a // b

try:
    result = div(10, 0)
catch ValueError as e:
    print("error:", e)
```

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

- **在 for 循环体内 raise**：编译器将其解释为循环的 `break`（终止条件），不触发 catch 路径
- **在非 for 循环上下文 raise**：按正常异常处理，可被 `catch` 捕获

```python
# for 循环内：等价于 break
for item in range(10):
    if item > 5:
        raise StopIteration      # 编译器转换为 break

# 非循环上下文：正常异常
def generator():
    raise StopIteration          # 可被外层 catch 捕获

try:
    generator()
catch StopIteration:
    print("iteration done")
```

> 此行为与 Python 的 `StopIteration` 语义一致，for 循环内部隐式将其作为迭代终止信号处理。

---

## 8. 模块系统

### 8.1 导入

```python
import math                   # 导入整个模块，访问 math.sqrt
import math as m              # 别名
from math import sqrt, sin    # 导入指定名称
from math import *            # 导入全部（不推荐）
```

当前实现允许 import 出现在 module 顶层的任意位置，但 `main()` 必须保持为最后一个顶层函数；`main()` 之后不能继续定义 import、class、function 或 global variable。

顶层 import 语句可以带 decorator：

```python
@decorator
from math import sqrt, sin

@decorator
from math import *

@decorator
import math
```

语法层面它表示把导入语句交给对应 decorator 处理。当前编译器只内建实现了 `@overload` import 的语义；其他 import decorator 语义留给后续宏/装饰器机制。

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

### 8.4 入口点

模块本身可执行，无特殊 `main` 函数。通过 `__name__` 判断是否作为入口模块运行：

```python
# my_module.cy
def run():
    print("Hello, World!")

if __name__ == "__main__":
    run()

# 或直接顶层执行
print("Hello, World!")
```

---

## 9. 完整示例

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

    def __getitem__(self, idx: int64) -> cref[T]:
        return self.data[idx]

    def __len__(self) -> int64:
        return self.len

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

    r: ref[int64] = ref(v[0])  # 获取 ref
    r() = 99                   # 解引用写入
    print(v[0])                 # 99

# === 鸭子类型示例 ===
def twice(x):
    return x + x

print(twice(5))                # 10
print(twice("ha"))             # "haha"
print(twice([1, 2]))           # [1, 2, 1, 2]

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

def make_sound(animal: Dog | Cat):
    # | 约束：编译器生成 variant[Dog, Cat]，按 tag 静态封闭派发
    print(animal.speak())

make_sound(Dog())              # "Woof!"
make_sound(Cat())              # "Meow!"
make_sound(variant[Dog, Cat](Dog()))  # "Woof!"

# === 联合约束示例 ===
def safe_div[T: int64 | float64](a: T, b: T) -> T:
    if b == 0:
        return T()             # 零值
    return a / b
```

---

## 10. 需要进一步讨论的问题

1. **字符串可变性**: `str` 暂定为不可变
2. **闭包生命周期**: 闭包捕获外部变量后，程序员负责确保捕获的引用在闭包调用时仍然有效
3. **并发模型**: 未涉及，可作为后续扩展
4. **protocol/interface**: 暂不纳入当前核心设计。未来可引入结构化接口约束，并允许 `vref[P]` 的 `P` 来自 protocol/interface；当前 `vref[T]` 只按 class/base class 注解类型构造 vtable
