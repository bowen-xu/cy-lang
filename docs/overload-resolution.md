# HIR 函数重载设计与当前实现

## 目标

当前阶段采用预扫描后的静态重载语义：

- 编译器加载 module 时，先预加载当前 module 的所有函数、class、class methods，并获取签名。
- 函数和 class methods 都可以发生重写和重载。
- module/class 中同名函数只保留“最终可见 overload set”。
- 普通 `def` 表示 overwrite：丢弃该名字之前的候选集合，并以当前函数开启新的候选集合。
- `@overload def` 表示 overload：追加到当前候选集合；如果当前名字来自 import，会先 materialize imported final set 的本地副本，再追加。
- 函数体内的局部函数不参与 overload set；它只作为普通局部 symbol，允许遮蔽外部函数名。
- 局部函数不允许 `@overload` 或泛型参数，参数和返回值必须显式标注。
- 全局变量在函数/class 签名预加载后初始化；普通全局变量 initializer 可以调用已预加载的函数。只有 `const` initializer 必须编译期可求值。
- module 的运行入口是 `main()`。被 import 时不会执行源 module 的 `main()`。

除本文明确列出的 overload/overwrite 规则、module 声明顺序、`main()` 入口语义之外，其余语法和普通语言规则以 [grammar.md](grammar.md) 为准。这里保留 module 顺序和 `main()` 规则，是因为当前编译管线已经按该模型组织 import、预扫描、初始化和入口执行。

这个模型刻意避免动态 overload binding。调用目标在 HIR type inference 阶段由最终候选集合静态确定；无法匹配则编译时报错。

## 当前实现概览

相关代码：

- `cyc/hir/overloader.py`：最终 overload set 模型。核心容器名为 `Overloads`，内部保存当前最终 `funcs`。
- `cyc/hir/nodes.py`：`HirScope` 持有 `overloads` 和 `imports`，并提供 `add_definition()`、`lookup_overloads()`、`materialize_import()`。
- `cyc/hir/semantic_analysis/name_resolution.py`：建立 scope 链、预注册 module/class 函数签名、注册 import binding、检查局部函数限制。
- `cyc/hir/semantic_analysis/type_inference.py`：根据实参类型解析最终 overload set，并把选择结果写入 `expr.resolved_func`。
- `cyc/hir/semantic_analysis/const_eval.py`：只检查 `const` initializer；普通全局变量 initializer 不要求编译期求值。
- `cyc/hir/modules.py`：解析 import，`from module import name` 使用懒 `ImportBinding`；导入时不导出源 module 的 `main`。
- `cyc/mir/lower.py`：lowering 阶段直接使用 `expr.resolved_func`，不重新做 overload resolution。

验证用例：

- `tests/unit/test_scope_overloader.py`
- `tests/integration/test_scope_overloader_integration.py`
- `examples/overload_model/`

## 核心数据结构

每个 owner scope 上可以挂最终 overload set：

```text
HirScope
  parent: HirScope | None
  symbols: dict[str, HirNode]
  overloads: dict[str, Overloads]
  imports: dict[str, ImportBinding]
```

一个源码名对应一条最终集合：

```text
scope.overloads["add"] -> Overloads(name="add")
```

`Overloads` 是当前 scope 中某个源码名的最终候选集合：

```text
Overloads
  name: str
  funcs: list[HirFunction]
  kind: "overload" | "overwrite" | None
  imported_from: ImportedSymbol | None
```

`funcs` 就是当前最终候选集合。源码顺序位置不参与 overload resolution；预扫描完成后，所有调用都看这个最终集合。

## 定义规则

`@overload def`：

```text
overloads = current_scope.get_or_materialize_for_definition(name)
overloads.funcs.append(func)
if overloads.kind is None:
  overloads.kind = "overload"
```

普通 `def`：

```text
overloads = current_scope.get_or_create_local_overloads(name)
overloads.funcs = [func]
overloads.kind = "overwrite"
```

关键区别是 import materialization：

- `@overload def name(...)` 使用 `get_or_materialize_for_definition()`。如果当前 scope 只有 import binding，没有本地 overload set，它会复制 imported final set，再追加当前候选。
- 普通 `def name(...)` 使用 `get_or_create_local_overloads()`。它不复制 imported set，而是直接开启本地新集合，覆盖 imported name 在当前 module 的使用。

## Module 函数重写与重载

示例：

```cy
@overload
def pick(x: bool) -> int64:
    return 10

@overload
def pick(x: float64) -> int64:
    return 20

def before_overwrite() -> int64:
    return pick(1.0)

def pick(x: float64) -> int64:
    return 30

def after_overwrite() -> int64:
    return pick(1.0)

@overload
def pick(x: int64) -> int64:
    return 40
```

预扫描后的内部状态：

```text
module.scope.overloads["pick"] =
  Overloads(
    kind = "overwrite",
    funcs = [
      pick__ov3(x: float64) -> int64,
      pick__ov4(x: int64) -> int64,
    ]
  )
```

`pick__ov1(bool)` 和 `pick__ov2(float64)` 仍是 HIR function definitions，但它们已经被后面的普通 `def pick(float64)` 覆盖，不在最终 overload set 中。

匹配过程：

```text
before_overwrite 中 pick(1.0)
lookup_overloads("pick") -> final set [pick__ov3(float64), pick__ov4(int64)]
扫描 funcs:
  pick__ov3(float64) 匹配，selected = pick__ov3
  pick__ov4(int64) 不匹配
结果：pick__ov3

after_overwrite 中 pick(1.0)
同样使用最终 set
结果：pick__ov3

pick(1)
使用最终 set
pick__ov4(int64) 匹配
结果：pick__ov4
```

注意：较早函数体也会使用 module 预扫描得到的最终 overload set。

## Class Method 重写与重载

class scope 使用同一套最终 overload set 规则。class methods 可以重写和重载。

```cy
class Box:
    @overload
    def value(self, x: bool) -> int64:
        return 1

    @overload
    def value(self, x: float64) -> int64:
        return 2

    def value(self, x: str) -> int64:
        return 3

    @overload
    def value(self, x: int64) -> int64:
        return 4
```

内部状态：

```text
Box.scope.overloads["value"] =
  Overloads(
    kind = "overwrite",
    funcs = [
      value__ov3(self, x: str) -> int64,
      value__ov4(self, x: int64) -> int64,
    ]
  )
```

匹配过程：

```text
b.value("x")
obj_type -> Box
lookup Box.scope.overloads["value"]
resolve(..., skip_self=True)
扫描 funcs:
  value__ov3(str) 匹配
  value__ov4(int64) 不匹配
结果：value__ov3

b.value(1)
扫描同一 final set
结果：value__ov4
```

### 继承层级中的 Method 查找

class method lookup 也服从同一套 overload 规则。对 `obj.method(...)`，当前实现先从对象静态类型得到 class，再沿单继承链收集同名 method overload set：

```text
Base -> Child
candidate funcs = Base.method.funcs + Child.method.funcs
```

随后仍然对合并后的 `funcs` 做反向扫描。因此子类 method 位于候选列表后方，会先被检查；如果子类候选匹配，就直接胜出。如果子类没有匹配项，才会继续尝试父类候选。

示例：

```cy
class Base:
    def __init__(self):
        pass

    @overload
    def value(self, x: int64) -> int64:
        return 1

class Child(Base):
    def __init__(self):
        pass

    @overload
    def value(self, x: int64, y: int64 = 1) -> int64:
        return 2

def main() -> int64:
    c = Child()
    return c.value(1)
```

内部候选：

```text
combined value funcs = [
  Base.value__ov1(self, x: int64) -> int64,
  Child.value__ov1(self, x: int64, y: int64 = 1) -> int64,
]
```

匹配过程：

```text
c.value(1)
反向扫描 combined funcs:
  Child.value__ov1 匹配：x 接收 1，y 使用默认值 1
结果：Child.value__ov1
```

如果子类最新候选缺少默认值：

```cy
class Child(Base):
    def __init__(self):
        pass

    @overload
    def value(self, x: int64, y: int64) -> int64:
        return 2
```

`c.value(1)` 不能匹配 `Child.value(self, x, y)`，会继续向前扫描并选择 `Base.value(self, x)`。lowering 使用 HIR 中已解析出的 method owner，因此这里会生成对 `Base__value__ov1` 的调用，而不是错误地按 receiver 静态类型拼成 `Child__value__ov1`。

对应 demo：

```bash
python -m cyc.main ir examples/overload_model/inherited_method_latest.cy
```

## 候选选择

当前实现不做复杂 specificity ranking，也不把多个候选同时匹配视为错误。规则是“最新匹配胜出”：

```text
按 funcs 定义顺序反向扫描。
第一个匹配候选就是结果。
```

伪代码：

```python
for func in reversed(overloads.funcs):
    if matches(func, arg_types, kwargs):
        return func
return None
```

例如：

```cy
def foo(x: int64, y: float64 = 1.0) -> int64:
    return 1

@overload
def foo(x: int64) -> int64:
    return 2

@overload
def foo(x: int64, y: int64 = 3) -> int64:
    return 3

def main() -> int64:
    return foo(1)
```

内部状态：

```text
module.scope.overloads["foo"].funcs = [
  foo__ov1(x: int64, y: float64 = 1.0) -> int64,
  foo__ov2(x: int64) -> int64,
  foo__ov3(x: int64, y: int64 = 3) -> int64,
]
```

匹配过程：

```text
foo(1)
反向扫描 funcs:
  foo__ov3 匹配：x 接收 1，y 使用默认值
结果：foo__ov3
```

这类情况不会报 overload ambiguity；后定义的匹配候选会先被检查，因此直接胜出。

匹配检查包括：

- 位置实参数量。
- 关键字实参。
- 默认参数。
- 基础类型/类类型可赋值检查。
- 泛型类型变量绑定、同一类型变量一致性、泛型约束检查。
- 方法调用可跳过第一个 `self` 参数。
- 基础 `*args` / `**kwargs` 形状判断。

### 泛型约束参与匹配

泛型候选不是无条件匹配。匹配器会在检查参数时绑定泛型类型变量，并检查约束：

- `T` 第一次出现时绑定到实参类型。
- 同一个候选中再次出现 `T` 时，必须和已绑定类型一致。
- `T: SomeType` 要求实参类型可赋给 `SomeType`。
- `T: A | B` 要求实参类型至少满足其中一个约束。

候选是否有效由这些约束先过滤；过滤后仍然按“反向扫描、最新匹配胜出”选择。

示例：

```cy
@overload
def pick[T](x: T) -> int64:
    return 1

@overload
def pick[T: int64](x: T) -> int64:
    return 2

@overload
def fallback[T](x: T) -> int64:
    return 10

@overload
def fallback[T: bool](x: T) -> int64:
    return 20

def use_int() -> int64:
    return pick(1)

def use_fallback() -> int64:
    return fallback(1)

def main() -> int64:
    return use_int() + use_fallback()
```

匹配过程：

```text
pick(1)
反向扫描 funcs:
  pick__ov2[T: int64] 匹配：T = int64
结果：pick__ov2

fallback(1)
反向扫描 funcs:
  fallback__ov2[T: bool] 不匹配：int64 不满足 bool
  fallback__ov1[T] 匹配：T = int64
结果：fallback__ov1
```

对应 demo：

```bash
python -m cyc.main ir examples/overload_model/generic_constraint_latest.cy
```

如果没有候选匹配，`TypeInferrer` 报错：

```text
No overload of <name> matches call
```

## Module 顺序与 Import 规则

module 源码必须按固定顺序组织：

```text
Imports
Class / Functions / Global variables
Main function
```

当前 builder 会检查这个顺序：

- import 必须出现在所有 class/function/global declarations 之前。
- `main` 只能定义一次。
- `main` 之后不能再定义 class/function/global variables。

违反顺序会在 HIR build/load 阶段报 `ModuleLoadError`。

这个顺序是当前 overload 预扫描和 module 初始化模型的一部分，不从 `grammar.md` 的普通语法推导：

- import 区域只声明依赖关系，不执行被导入 module 的 `main()`。
- class/function/class-method 会先被预扫描签名，随后才做函数体解析和类型推断。
- global variables 在签名预扫描之后处理；普通 global initializer 可以调用当前 module 中后面定义的函数。
- `main()` 是当前 module 作为入口运行时执行的函数；它必须位于 module 末尾，避免入口逻辑之后再出现新的声明。

当前 import 有两条不同路径：

- `from module import name` / `from module import *`：裸名导入，走 lazy `ImportBinding`。
- `import module` / `import module as alias`：namespace 导入，插入一个 imported namespace module；通过 `module.name(...)` 访问，不把被导入函数作为裸名写入当前 module 的 `scope.overloads`。

### `from module import name`：Lazy Binding

`from module import name` 不立即复制函数，也不立即写入当前 module 的 `scope.overloads`。它只在当前 module scope 中记录 `ImportBinding`：

```text
module.scope.imports[name] = ImportBinding(
  local_name = name,
  source_overloads = imported_module.scope.lookup_overloads(name),
  source_module = imported_module,
  source_name = name,
)
```

同时，name resolver 会把一个 representative export 写进 `scope.symbols`，让裸名解析能找到这个名字：

```text
module.scope.symbols[name] = representative imported declaration
```

因此 import 后的初始状态是：

```text
module.scope.imports[name]    has ImportBinding
module.scope.symbols[name]    has representative declaration
module.scope.overloads[name]  does not exist yet
```

真正复制 overload set 发生在 materialize 时。触发点有两个：

1. 裸名调用需要 overload resolution：

```text
scope.lookup_overloads(name)
  local scope.overloads[name] 不存在
  scope.imports[name] 存在
  -> scope.materialize_import(name)
```

2. 本地首个同名定义是 `@overload def`：

```text
scope.add_definition(@overload name)
  -> get_or_materialize_for_definition(name)
  -> materialize imported set first
  -> append local overload candidate
```

materialize 后才会出现本地 overload copy：

```text
source final funcs -> clone_exported()
current module gets its own Overloads copy in scope.overloads[name]
```

这个 copy 是当前 importer 独立拥有的。之后当前 module 对这个名字继续 `@overload`，只会修改当前 module 的 copy，不会影响 source module，也不会影响其他 importer。

### 显式扩展 Imported Overload

```cy
from base import mix

@overload
def mix(x: str) -> int64:
    return 20
```

内部状态：

```text
base.scope.overloads["mix"].funcs = [base.mix__ov1(float64)]

user.scope.imports["mix"] -> ImportBinding(base.mix final set)

user.scope.overloads["mix"].funcs = [
  cloned base.mix__ov1(float64),
  user.mix__ov1(str),
]
```

另一个 importer 会得到另一份 clone：

```text
user_a.scope.overloads["mix"] is not user_b.scope.overloads["mix"]
```

因此 importer 之间的重载互不干扰。

### 重启本地 Overload Set

```cy
from base import *

def foo(x: str) -> int64:
    return 10

@overload
def foo(x: bool) -> int64:
    return 20
```

普通 `def foo` 使用 `get_or_create_local_overloads()`，不会 materialize `base.foo`：

```text
base.scope.overloads["foo"].funcs = [base.foo__ov1(float64)]

user.scope.imports["foo"] -> ImportBinding(base.foo final set)

user.scope.overloads["foo"].funcs = [
  user.foo__ov1(str),
  user.foo__ov2(bool),
]
```

匹配过程：

```text
user 中 foo("x")
扫描 user final set -> user.foo__ov1

user 中 foo(True)
扫描 user final set -> user.foo__ov2

user 中 foo(1.0)
扫描 user final set，无匹配
不会回退到 imported base.foo(float64)
```

只要当前 scope 已有本地 overload set，查找就以本地 set 为准。

### `import module`：Namespace Module

`import module` 不创建裸名函数 binding，也不把 imported module 的函数拷贝进当前 module 的 `scope.overloads`。当前实现会 deepcopy imported module，作为一个 namespace declaration 插入当前 module：

```text
import math

current_module.declarations contains imported namespace module "math"
current_module.scope.symbols["math"] = HirModule(name="math", _imported=True)
```

调用：

```cy
math.add(1, 2)
```

走 module attribute call：

```text
TypeInferrer._resolve_module_attr_call()
  obj.resolved_def is HirModule("math")
  lookup "add" inside math.scope
  resolve math.scope.overloads["add"]
```

也就是说，`math.add(...)` 使用的是 namespace module 自己的 overload set；当前 module 不会产生：

```text
current_module.scope.overloads["add"]
```

这和裸名导入不同：

```cy
from math import add
add(1, 2)
```

这里 `add` 是当前 module scope 中的 lazy `ImportBinding`，第一次裸名 overload lookup 或本地 `@overload def add(...)` 会 materialize 到当前 module 的 `scope.overloads["add"]`。

### 两种 Import 混用

同一个 module 可以同时使用 namespace import 和裸名 import：

```cy
import import_cycle_b
from import_cycle_b import f_ov

@overload
def f_ov(x: bool) -> int64:
    return f_ov(1) + 2

def use_b() -> int64:
    return import_cycle_b.fb()
```

内部行为分开：

```text
import_cycle_b.fb()
  使用 namespace module import_cycle_b 自己的 scope.overloads["fb"]

裸名 f_ov(1)
  使用当前 module 的 scope.lookup_overloads("f_ov")
  如果还未 materialize，则从 ImportBinding clone imported f_ov overload set
  当前 @overload def f_ov(bool) 追加到当前 module 的本地 copy
```

因此，namespace import 负责 `module.name(...)`，裸名 import 负责当前 scope 中的 `name(...)`；两者不会共享同一个 `current_module.scope.overloads[name]` 入口。

## 循环 Import 策略

总体规则：

```text
允许声明循环，禁止初始化循环。
```

加载一个 module 时，编译器会先构建 HIR，并预声明当前 module 的 class/function/class-method/global 名字，形成一个 signature placeholder scope。然后把当前 module 放入 `compiled` cache 并标记 `_loading = True`，再递归处理 imports。

如果递归 import 又遇到这个正在加载的 module，会直接返回 placeholder。这样以下声明循环可以成立：

```cy
# examples/overload_model/import_cycle_a.cy
import import_cycle_b

def fa() -> int64:
    return 1

def use_b() -> int64:
    return import_cycle_b.fb()

def main() -> int64:
    return use_b()
```

```cy
# examples/overload_model/import_cycle_b.cy
import import_cycle_a

def fb() -> int64:
    return import_cycle_a.fa()
```

关键内部状态：

```text
load a:
  predeclare a.scope: fa, use_b
  compiled[a] = a placeholder, a._loading = True
  load b:
    predeclare b.scope: fb
    compiled[b] = b placeholder, b._loading = True
    import a -> returns a placeholder
    resolve b.fb body: a.fa can resolve from a placeholder declarations
    b._loading = False
  resolve a.use_b body: b.fb resolves from completed b
  a._loading = False
```

对应 demo：

```bash
python -m cyc.main ir examples/overload_model/import_cycle_a.cy
```

初始化循环会报错。当前检测点是 module 自身 global initializer：如果 initializer 引用了仍处于 `_loading` 状态的 imported module，就报 `Initialization cycle`。

```cy
# a.cy
import b

x: int64 = b.y
```

```cy
# b.cy
import a

y: int64 = a.fa()
```

处理 `b.y` initializer 时，`a` 还处于 `_loading = True`，因此报错：

```text
Initialization cycle: global variable y depends on module a while it is still loading
```

## 局部函数规则

为了避免函数体内部控制流产生动态 overload binding，当前规则把“可重载函数”和“局部函数”分开：

- module 函数和 class methods 可以重写/重载。
- 函数体内部的 `def` 是普通局部函数，不进入 `scope.overloads`。
- 局部函数允许重写或遮蔽外部同名函数，但同一个函数体 scope 内不允许再次定义同名局部函数。
- 局部函数不允许 `@overload` 或泛型参数。
- 局部函数必须有显式返回类型，所有参数也必须有显式类型。

示例：

```cy
@overload
def foo(x: int64) -> int64:
    return 1

def main() -> int64:
    def foo(x: float64) -> int64:
        return 2

    return foo(1.0)
```

内部状态：

```text
module.scope.overloads["foo"].funcs = [foo__ov1(x: int64) -> int64]

main.scope.symbols["foo"] = local function foo(x: float64) -> int64
main.scope.overloads does not contain "foo"
local function foo has _local_function = True
```

匹配过程：

```text
main 中 foo(1.0)
callee.resolved_def -> main.scope.symbols["foo"]
target 是 _local_function
TypeInferrer 不调用 _resolve_function_call()
直接检查 local foo(float64) 的参数和返回类型
结果：绑定到局部 foo，不查 module.scope.overloads["foo"]
```

禁止：

```cy
def main() -> int64:
    @overload
    def foo(x: int64) -> int64:
        return 1
    return foo(1)
```

错误：

```text
Name resolution error: @overload function foo must be defined at module or class level
```

禁止：

```cy
def main() -> int64:
    def id[T](x: T) -> T:
        return x
    return id(1)
```

错误：

```text
Name resolution error: Generic function id must be defined at module or class level
```

禁止：

```cy
def main() -> int64:
    def foo(x: int64) -> int64:
        return 1
    def foo(x: float64) -> int64:
        return 2
    return foo(1)
```

错误：

```text
Name resolution error: Local function foo cannot redefine another local function
```

## Global 初始化

编译器先预加载 module/class/function/class-method 签名，再初始化全局变量。因此普通全局变量 initializer 可以引用后面定义的函数：

```cy
x: int64 = value()

def value() -> int64:
    return 1
```

HIR 状态：

```text
module.scope.symbols["value"] = function value
x.initializer = HirCall(value)
x.initializer.resolved_func = value
```

`ConstEvaluator` 只要求 `const` initializer 可编译期求值。普通 global initializer 不再被 const evaluator 强制静态求值。

```cy
x: const[int64] = 1 + 2      # ok
y: const[int64] = value()    # error: const initializer cannot call runtime function
z: int64 = value()           # ok at HIR/type stage
```

注意：当前后端对 module global variable 的完整 runtime storage/lowering 仍有限；本文描述的是 HIR/name/type 阶段的初始化语义。

## Main 与 Import 执行语义

当前约定：

- `main()` 是当前 module 作为入口运行时要执行的内容。
- import 某个 module 时，不执行该 module 的 `main()`。
- import 选择导出声明时会排除 `main`，见 `modules._is_imported_entry_point()`。

当前 grammar 不支持任意顶层表达式语句作为运行时语句；顶层执行逻辑应放入 `main()`。

## Scope 的当前角色

虽然当前重载语义主要是 module/class final-set，但实现仍保留 `HirScope`：

- module scope 管理 module 级函数最终 overload set。
- class scope 管理 class methods 的最终 overload set。
- 函数体 scope 管理局部变量和局部函数；局部函数只进入 `symbols`，不进入 `overloads`。
- global/prelude scope 是 module scope 的父级，预置内建名称。

函数体内同名局部函数会遮蔽外层函数名；因为局部函数不参与 overload set，所以不会产生控制流合并后的动态 overload binding。

## 当前验证方式

纯模型测试：

```bash
python -m unittest tests.unit.test_scope_overloader
```

集成测试：

```bash
python -m unittest tests.integration.test_scope_overloader_integration
```

完整测试：

```bash
python -m unittest discover -s tests
```

demo IR：

```bash
python -m cyc.main ir examples/overload_model/scope_sensitive.cy
python -m cyc.main ir examples/overload_model/import_user_a.cy
python -m cyc.main ir examples/overload_model/import_user_b.cy
python -m cyc.main ir examples/overload_model/module_wise_self_call.cy
python -m cyc.main ir examples/overload_model/ambiguous_latest.cy
python -m cyc.main ir examples/overload_model/inherited_method_latest.cy
python -m cyc.main ir examples/overload_model/generic_constraint_latest.cy
python -m cyc.main ir examples/overload_model/import_cycle_a.cy
```

## 暂缓事项

- 更完整的 overload specificity ranking。
- 完整 `*args` / `**kwargs` 类型展开匹配。
- 顶层运行时语句。
- module global variables 的完整 runtime lowering。
