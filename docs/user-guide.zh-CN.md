> **语言 / Language**: [English](user-guide.md) · **简体中文**

# Cy User Guide

本文是一份面向新用户的 Cy 入门指南，目标是让你快速写出能运行的小程序，并理解当前仓库实现中的主要语言特性。

Cy 的语法接近 Python：使用缩进组织代码，函数和类写法简洁。语义更接近 C++：值语义、确定性析构、显式引用、可重载运算符，以及面向系统编程的类型模型。更完整的设计说明见
[`docs/language/grammar.md`](language/grammar.zh-CN.md)。

## Quick Start

仓库根目录提供 `./cy` 命令。下面的命令默认已经安装 `requirements.txt` 中的 Python 依赖，并且本机 LLVM/clang 环境可用。

创建 `hello.cy`：

```python
def main() -> int64:
    print("Hello, Cy!")
    return 0
```

运行：

```bash
./cy run hello.cy
```

查看 LLVM IR：

```bash
./cy ir hello.cy
```

构建可执行文件：

```bash
./cy build hello.cy -o hello
./hello
```

可执行程序通过显式定义 `main() -> int64` 作为入口。`main` 的返回值就是进程退出码。

## 程序结构

Cy 文件由 import、顶层声明和函数/类定义组成。缩进决定代码块范围，行尾不需要分号。

```python
from math_utils import twice

def main() -> int64:
    value = twice(21)
    print("answer =", value)
    return 0
```

模块顶层只允许声明语句（import、函数、类、枚举、常量、全局变量与类型别名），不支持顶层可执行语句；如果文件定义了 `main`，它最多出现一次且必须位于文件最末尾。模块成员默认公开；以下划线开头的名字约定为私有。

## 注释

单行注释使用 `#`。

```python
def main() -> int64:
    # 这里会输出一行文本
    print("Cy")
    return 0
```

## 基本类型和变量

Cy 支持整数、浮点、布尔、字符串和 `None`。变量可以由初始化表达式推断类型，也可以显式标注类型。

```python
def main() -> int64:
    count: int64 = 40
    step = 2
    ok: bool = count + step == 42
    name: str = "Cy"

    if ok:
        print(name, count + step)

    return count + step
```

常用内建类型包括：

- 整数：`int8`、`int16`、`int32`、`int64`、`uint8`、`uint16`、`uint32`、`uint64`
- 浮点：`float32`、`float64`
- 其他：`bool`、`str`、`NoneType`

## 运算符

基础算术、比较和布尔运算按常见写法使用。

```python
def main() -> int64:
    a = 17
    b = 5

    print(a + b)
    print(a - b)
    print(a * b)
    print(a // b)
    print(a % b)

    if a > b and b != 0:
        return a // b
    return 0
```

自定义类型也可以通过特殊方法重载运算符，见“运算符重载”。

## 控制流

`if`、`elif`、`else` 和 Python 类似。

```python
def classify(score: int64) -> str:
    if score >= 90:
        return "A"
    elif score >= 60:
        return "pass"
    else:
        return "fail"

def main() -> int64:
    print(classify(87))
    return 0
```

也可以使用条件表达式：

```python
def main() -> int64:
    x = 7
    label = "odd" if x % 2 == 1 else "even"
    print(label)
    return 0
```

## 循环

`while` 适合未知次数循环，`for` 可以遍历 `range(...)` 或可迭代对象。

```python
def main() -> int64:
    total = 0

    for i in range(1, 6):
        total = total + i

    n = 3
    while n > 0:
        print("count", n)
        n = n - 1

    return total
```

在 `for` 循环体中抛出 `StopIteration` 可以提前结束遍历：

```python
def main() -> int64:
    total = 0

    for i in range(0, 10):
        if i == 4:
            raise StopIteration()
        total = total + i

    return total
```

## 函数

函数默认就是泛型模板：不写类型时，编译器会按调用处实际类型实例化。类型注解表示约束和返回类型。

```python
def add(a, b):
    return a + b

def divrem(a: int64, b: int64) -> int64, int64:
    return a // b, a % b

def main() -> int64:
    q, r = divrem(17, 5)
    print(add("cy", "lang"))
    return q * 10 + r
```

默认参数、可变参数和关键字参数也可用于普通函数。

```python
def greet(name: str = "Cy"):
    print("hello", name)

def main() -> int64:
    greet()
    greet("user")
    print("a", "b", "c", sep="-", end="\n")
    return 0
```

## 显式泛型

简单函数通常不需要写泛型参数；当你希望在签名中复用同一个类型变量时，可以显式写出。

```python
def identity[T](x: T) -> T:
    return x

def main() -> int64:
    return identity(42)
```

## Lambda 和闭包

Cy 支持 lambda 和闭包。闭包可以捕获外层变量；如果需要修改外层绑定，使用 `nonlocal`。

```python
def make_counter(start: int64):
    value = start

    def next() -> int64:
        nonlocal value
        value = value + 1
        return value

    return next

def main() -> int64:
    counter = make_counter(40)
    return counter()
```

简单表达式可以写成 lambda：

```python
def main() -> int64:
    inc = lambda x: x + 1
    return inc(41)
```

## 内建容器

常用容器包括 `list[T]`、`dict[K, V]`、`set[T]`、`tuple[...]`。空容器建议显式标注类型。

```python
def main() -> int64:
    xs: list[int64] = [1, 2, 3]
    xs.append(4)

    total = 0
    for x in xs:
        total = total + x

    scores: dict[str, int64] = {"cy": 42}
    seen: set[str] = {"cy", "lang"}
    pair: tuple[str, int64] = ("answer", scores["cy"])

    print(pair[0], pair[1], len(seen))
    return total
```

不要依赖空字面量自动推断：

```python
def main() -> int64:
    xs: list[int64] = []
    table: dict[str, int64] = {}
    xs.append(42)
    table["answer"] = xs[0]
    return table["answer"]
```

## 字符串

`str` 是 UTF-8 字符串。`len(s)` 返回字节长度；如需 Unicode 码点或 grapheme 数量，使用字符串方法。

```python
def main() -> int64:
    s = "Cy语言"

    print(len(s))
    print(s.codepoint_len())
    print(s.grapheme_len())
    print(s.byte_slice(0, 2))

    return 0
```

当前字符串不使用 `s[i]` 取字符；需要按字节、码点或 grapheme 语义选择对应方法。

## 引用

`ref[T]` 是显式可变引用，解引用使用 `x()`；`cref[T]` 是只读引用，通常自动解引用。

```python
def bump(x: ref[int64]):
    x() = x() + 1

def read_plus_one(x: cref[int64]) -> int64:
    return x + 1

def main() -> int64:
    n = 40
    bump(ref(n))
    return read_plus_one(n)
```

`ref[T]` 可以是 `None`，使用前需要判断：

```python
def main() -> int64:
    p: ref[int64] = None
    value = 42
    p = ref(value)

    if p != None:
        return p()
    return 0
```

`uref` 是无类型引用，主要用于底层接口；`vref[T]` 是带 vtable 的虚引用，常和 `@interface` 声明的 class interface surface 一起使用。

## 类和值语义

类使用字段声明和方法定义。`__init__` 是构造函数；对象按值持有，离开作用域时会按规则析构。

```python
class Counter:
    value: int64

    def __init__(self, start: int64):
        self.value = start

    def bump(self):
        self.value = self.value + 1

    def get(self) -> int64:
        return self.value

def main() -> int64:
    c = Counter(40)
    c.bump()
    return c.get()
```

如果类型需要释放资源，可以定义 `__del__`。析构函数应保持简单，不要调用可能抛出异常的函数；赋值行为可以通过 `__assign__` 定制。

```python
class LogValue:
    value: int64

    def __init__(self, value: int64):
        self.value = value

    def __del__(self):
        self.value = 0

def main() -> int64:
    x = LogValue(42)
    return x.value
```

## 继承

类可以继承名义基类，也可以继承只贡献 interface surface 的 interface-only class；需要强制实现检查时，使用 `class Interface(Protocol)` 定义 hard Protocol。当前实现会保守拒绝同名字段、重复直接基类、共享祖先等尚无消歧语法的 storage 布局。

```python
class Animal:
    def speak(self) -> str:
        return "..."

class Dog(Animal):
    def speak(self) -> str:
        return "woof"

def main() -> int64:
    d = Dog()
    print(d.speak())
    return 0
```

## 运算符重载

自定义类型可以实现特殊方法来支持运算符和容器协议。

```python
class Point:
    x: int64
    y: int64

    def __init__(self, x: int64, y: int64):
        self.x = x
        self.y = y

    def __add__(self, other: Point) -> Point:
        return Point(self.x + other.x, self.y + other.y)

    def __eq__(self, other: Point) -> bool:
        return self.x == other.x and self.y == other.y

def main() -> int64:
    a = Point(1, 2)
    b = Point(3, 4)
    c = a + b

    if c == Point(4, 6):
        return c.x + c.y
    return 0
```

常见特殊方法包括 `__add__`、`__eq__`、`__getitem__`、`__setitem__`、`__len__`、`__iter__`。

## Interface 和动态派发

class 同时定义名义类型和 interface surface。普通类型注解是静态约束语义；需要运行期动态派发时显式使用 `vref[Interface]`。进入 `vref` vtable 的方法必须标记 `@interface`。

```python
class Scored:
    @interface
    def score(self) -> int64: ...

class Box:
    value: int64

    def __init__(self, value: int64):
        self.value = value

    def score(self) -> int64:
        return self.value

def total(x: vref[Scored]) -> int64:
    return x.score()

def main() -> int64:
    box = Box(42)
    return total(vref[Scored](box))
```

`class Name(Protocol)` 表示 hard interface，编译器会在 concrete 使用点检查所有 `@interface ...` requirement
和 associated type requirement。更完整的接口、associated type 和 vtable 规则见
`docs/language/grammar.md`。

## Variant、Optional 和 `|`

当一个存储位置需要保存多种可能类型时，使用 `variant[A, B]`、`optional[T]` 或存储类型中的 `A | B`。

```python
def score(value: variant[int64, str]) -> int64:
    if isinstance(value, int64):
        return 40
    if isinstance(value, str):
        return 2
    return 0

def main() -> int64:
    a: variant[int64, str] = 40
    b: variant[int64, str] = "cy"
    return score(a) + score(b)
```

`optional[T]` 等价于 `variant[T, None]`：

```python
def get_or_zero(value: optional[int64]) -> int64:
    if isinstance(value, NoneType):
        return 0
    if isinstance(value, int64):
        return 42
    return 0

def main() -> int64:
    x: optional[int64] = None
    y: optional[int64] = 7
    return get_or_zero(x) + get_or_zero(y)
```

注意：函数参数中的 `A | B` 是静态联合约束，不是 tagged storage。如果函数体需要运行时标签判断，参数应写成 `variant[A, B]` 或 `optional[T]`。

## 反射

`type(expr)` 返回类型信息；`isinstance(expr, T)` 判断类型兼容性；`hasattr(expr, "name")` 判断字段或方法是否存在。

```python
class User:
    name: str

    def __init__(self, name: str):
        self.name = name

def main() -> int64:
    u = User("cy")

    if hasattr(u, "name"):
        print(u.name)

    value: variant[int64, str] = "hello"
    if isinstance(value, str):
        return len(value)
    return 0
```

## Match

`match`/`case` 可以按值、类型、元组或类结构分派。简单用法如下：

```python
def describe(x: int64) -> str:
    match x:
        case 0:
            return "zero"
        case 1:
            return "one"
        case _:
            return "many"

def main() -> int64:
    print(describe(2))
    return 0
```

结合 `variant` 时，常见做法是先用 `isinstance` 缩窄类型，再访问具体值。

## 异常

使用 `raise` 抛出异常，用 `try`/`except`/`finally` 处理。内建异常包括 `Exception`、`ValueError`、`RuntimeError`、`TypeError`、`StopIteration` 等。

```python
def checked_div(a: int64, b: int64) -> int64:
    if b == 0:
        raise ValueError("division by zero")
    return a // b

def main() -> int64:
    try:
        return checked_div(10, 0)
    except ValueError as e:
        print(e.message)
        return 0
    finally:
        print("done")
```

用户自定义异常应继承 `Exception` 或 `BaseException`：

```python
class MyError(Exception):
    code: int64

    def __init__(self, code: int64):
        self.code = code

def main() -> int64:
    try:
        raise MyError(42)
    except MyError as e:
        return e.code
```

## 模块和导入

一个 `.cy` 文件可以导入另一个 `.cy` 文件中的公开声明。

`math_utils.cy`：

```python
def twice(x: int64) -> int64:
    return x * 2
```

`main.cy`：

```python
from math_utils import twice

def main() -> int64:
    return twice(21)
```

当前入门路径建议优先使用 `from module import name`。`import module as alias` 语法仍在演进中，后续以测试覆盖状态为准。

## Decorator

当前主要支持内建 decorator，例如 `@overload`、`@staticmethod`、`@const`。未知 decorator 会被拒绝。

`@overload` 用于声明同名重载函数：

```python
@overload
def size(x: int64) -> int64:
    return x

@overload
def size(x: str) -> int64:
    return len(x)

def main() -> int64:
    return size(40) + size("cy")
```

`@staticmethod` 用于类静态方法：

```python
class Math:
    @staticmethod
    def twice(x: int64) -> int64:
        return x * 2

def main() -> int64:
    return Math.twice(21)
```

## Type Alias 和类型对象

可以给复杂类型起别名，让签名更清晰。

```python
Score = int64
NameToScore = dict[str, Score]

def get_score(scores: NameToScore, name: str) -> Score:
    return scores[name]

def main() -> int64:
    scores: NameToScore = {"cy": 42}
    return get_score(scores, "cy")
```

`type(expr)` 可用于需要类型对象的反射场景；普通业务代码通常不需要显式操作类型对象。

## 内存和底层构造

常规代码优先使用值语义、局部变量、容器和 `new`。更底层的 `alloc`、`dealloc`、placement `new` 主要用于 runtime、FFI 或资源管理实验。

```python
class Box:
    value: int64

    def __init__(self, value: int64):
        self.value = value

def main() -> int64:
    p = new Box(42)
    value = p().value
    del p
    return value
```

使用显式内存管理时，确保每个 owning allocation 都有对应释放路径。

## 完整示例：统计分数

下面的例子组合了类、列表、循环、函数和异常处理。

```python
class ScoreBook:
    total: int64
    count: int64

    def __init__(self):
        self.total = 0
        self.count = 0

    def add(self, score: int64):
        if score < 0:
            raise ValueError("negative score")
        self.total = self.total + score
        self.count = self.count + 1

    def average(self) -> int64:
        return self.total // self.count

def average(scores: list[int64]) -> int64:
    book = ScoreBook()
    for score in scores:
        book.add(score)
    return book.average()

def main() -> int64:
    try:
        scores: list[int64] = [90, 80]
        return average(scores)
    except ValueError:
        return 1
```

## 常见坑

- 空 `[]`、`{}` 缺少上下文时不要依赖自动推断，写成 `xs: list[int64] = []`、`m: dict[str, int64] = {}`。
- 需要运行时保存多种类型时，先声明 `variant[...]`、`optional[...]` 或存储上下文的 `A | B`；普通分支赋值不会自动合流为 variant。
- 函数参数里的 `A | B` 是静态约束，不是 runtime tagged value。
- `ref[T]` 读写要用 `p()`；`cref[T]` 通常自动解引用。
- `str` 是 UTF-8 字节串；`len(s)` 是字节长度，不是 Unicode 字符数量。
- 内建异常构造如 `ValueError("msg")` 只应在 `raise` 中使用。
- 修改 grammar 后需要重新生成并提交 `cyc/grammar/antlr/*`，普通文档和编译器实现修改不需要。
