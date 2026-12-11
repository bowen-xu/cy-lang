> **语言 / Language**: [English](overload-resolution.md) · **简体中文**

# Cy 函数重载与重写机制

本文描述 Cy 语言当前的函数重载/重写语义，以及编译器在 HIR 阶段的实现方式。除本文明确说明的规则外，其余语法规则以 [grammar.zh-CN.md](grammar.zh-CN.md) 为准。

## 设计目标

Cy 的函数重载采用静态语义。编译器在加载一个 module 时，会先收集 module 顶层函数、class、class methods 和 global declarations 的签名，再解析函数体并做类型推断。调用目标必须在编译期由实参类型静态确定；没有匹配候选时，编译报错。

核心规则：

- module 函数和 class methods 可以重载，也可以重写。
- 普通 `def name(...)` 表示重写：丢弃该 scope 中 `name` 之前的可见候选集合，并以当前函数开启新的候选集合。
- `@overload def name(...)` 表示重载：把当前函数追加到该 scope 中 `name` 的候选集合。
- `from module import name` 是普通绑定，语义上等价于 replace。
- `@overload from module import name` 是重载式 import，语义上等价于 append。
- 顶层 import 可以出现在 module 顶层的任意位置，但必须在 `main()` 之前；import 与函数定义的源码顺序会影响最终候选顺序。
- 函数体内部的局部函数不参与 overload set。局部函数只是普通局部 symbol，可遮蔽外层同名函数。
- 局部函数不允许 `@overload` 或泛型参数，参数和返回值必须显式标注。
- `main()` 是 module 作为入口运行时执行的函数；import 某个 module 时，不执行该 module 的 `main()`。

这个模型刻意不做动态 overload binding。函数体内控制流不会改变某个名字的 overload set；局部函数也不会在控制流中参与重载合并。

## Module 顶层顺序

module 顶层只强制一条顺序规则：`main()` 必须位于最后。

```text
imports / classes / functions / global variables
main function
```

也就是说，import 可以和 class/function/global declaration 混合出现：

```cy
def foo(x: int64) -> int64:
    return 1

@overload
from other import foo

@overload
def foo(x: bool) -> int64:
    return 3

def main() -> int64:
    return foo(1) + foo(True)
```

编译器会按源码顺序应用这些顶层绑定。`main()` 之后再出现 import、class、function 或 global variable declaration 会报错。

## 核心概念

每个 scope 持有三类信息：

```text
HirScope
  parent: HirScope | None
  symbols: dict[str, HirNode]
  overloads: dict[str, Overloads]
  imports: dict[str, ImportBinding | ImportBindingGroup]
```

`symbols` 负责普通名字解析。`overloads` 保存当前 scope 中已经 materialize 的最终 overload set。`imports` 保存尚未 materialize 的 lazy import binding。

### Overloads

`Overloads` 是一个源码名在某个 owner scope 中的最终候选集合：

```text
Overloads
  name: str
  funcs: list[HirFunction]
  kind: "overload" | "overwrite" | None
  imported_from: list[ImportedSymbol]
```

`funcs` 的顺序由源码中的绑定顺序决定。调用点不会改变这个顺序。匹配时对 `funcs` 反向扫描，因此后出现的匹配候选优先级更高。

`imported_from` 只记录 materialize 后的来源信息，用于说明当前本地 overload set 中有哪些 imported candidates。它不参与匹配。

### ImportBinding

普通裸名 import 不会立刻复制被导入 module 的函数集合，而是记录一个 lazy binding：

```text
ImportBinding
  local_name: str
  source_overloads: Overloads
  source_module: HirModule | None
  source_name: str | None
```

第一次需要裸名 overload resolution，或本地 `@overload def` 需要扩展该 imported name 时，`ImportBinding` 才会 materialize：编译器会 clone 源 module 的 final overload set，放入当前 module 的 `scope.overloads[local_name]`。

这个 clone 是当前 importer 独立拥有的。当前 module 继续重载它，不会影响源 module，也不会影响其他 importer。

### ImportBindingGroup

多个 `@overload from ... import ...` 可以合并到同一个本地名字：

```cy
@overload
from a import foo

@overload
from b import foo
```

内部使用 `ImportBindingGroup` 保存多个来源：

```text
ImportBindingGroup
  local_name: str
  sources: list[ImportBinding]
```

materialize 时，编译器按 import 出现顺序 clone 每个来源的 final overload set，并合并成当前 module 自己的 `Overloads(local_name)`。

### HirResolvedImport 与 ScopeBinding

import 解析阶段先把语法形式降成显式结构：

```text
HirResolvedImport
  local_name: str
  imported_module: HirModule
  source_name: str
  mode: "replace" | "overload"
```

随后，顶层函数定义和函数 import 会统一变成 scope binding：

```text
ScopeBinding
  target_name: str
  mode: "replace" | "append"
  source: HirFunction | ImportBinding
```

语法到 binding 的对应关系：

```text
def foo(...)                         -> ScopeBinding("foo", "replace", HirFunction)
@overload def foo(...)               -> ScopeBinding("foo", "append", HirFunction)
from mod import foo                  -> ScopeBinding("foo", "replace", ImportBinding)
@overload from mod import foo        -> ScopeBinding("foo", "append", ImportBinding)
from mod import foo as bar           -> ScopeBinding("bar", "replace", ImportBinding(source_name="foo"))
@overload from mod import foo as bar -> ScopeBinding("bar", "append", ImportBinding(source_name="foo"))
```

NameResolver 按 `module.body` 中的源码顺序应用这些 binding，因此本地函数和 imported 函数集合使用同一套 replace/append 规则。

## 绑定规则

绑定操作只有两种：replace 和 append。

### replace

replace 会重启该名字的可见绑定。

本地函数 replace：

```text
def foo(...)

scope.imports.pop("foo")
scope.overloads["foo"] = Overloads(
  funcs = [local foo],
  kind = "overwrite",
)
```

import replace：

```text
from mod import foo

scope.overloads.pop("foo")
scope.imports["foo"] = ImportBinding(mod.foo)
```

因此，如果先本地定义 `foo`，再普通 import `foo`，后者会覆盖前者：

```cy
def foo(x: int64) -> int64:
    return 1

from b import foo
```

之后裸名 `foo(...)` 使用的是 `b.foo` 的 lazy import binding。

### append

append 会把候选追加到当前名字的 overload set。

本地函数 append：

```text
@overload
def foo(...)

if scope.imports["foo"] exists and scope.overloads["foo"] does not exist:
  materialize imported overload set first

scope.overloads["foo"].funcs.append(local foo)
```

import append：

```text
@overload
from mod import foo

if scope.overloads["foo"] exists:
  clone mod.foo final set and append cloned funcs
else:
  merge ImportBinding(mod.foo) into scope.imports["foo"] lazily
```

因此 `@overload from ... import ...` 可以用来显式表达“当前 module 的 foo 扩展 imported foo”。

## 候选匹配

overload resolution 不做复杂 specificity ranking，也不把多个候选同时匹配视为歧义错误。规则是：

```text
对最终 funcs 反向扫描，第一个匹配候选胜出。
```

伪代码：

```python
for func in reversed(overloads.funcs):
    if matches(func, arg_types, kwargs):
        return func
return None
```

匹配检查包括：

- 位置实参数量。
- 关键字实参。
- 默认参数。
- 基础类型/类类型可赋值检查。
- 泛型类型变量绑定。
- 同一泛型类型变量的一致性。
- 泛型约束检查。
- 方法调用时跳过第一个 `self` 参数。
- 基础 `*args` / `**kwargs` 形状判断。

如果没有候选匹配，`TypeInferrer` 报错：

```text
No overload of <name> matches call
```

### 最新匹配胜出

```cy
def foo(x: int64, y: float64 = 1.0) -> int64:
    return 1

@overload
def foo(x: int64) -> int64:
    return 2

@overload
def foo(x: int64, y: bool = True) -> int64:
    return 3

def main() -> int64:
    return foo(1)
```

内部最终状态：

```text
module.scope.overloads["foo"].funcs = [
  foo__ov1(x: int64, y: float64 = 1.0),
  foo__ov2(x: int64),
  foo__ov3(x: int64, y: bool = True),
]
```

`foo(1)` 三个候选都能匹配，但反向扫描会先看到 `foo__ov3`，因此选择 `foo__ov3`。

## Module 函数重写与重载

普通 `def` 会重启同名 overload set：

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

@overload
def pick(x: int64) -> int64:
    return 40
```

最终状态：

```text
module.scope.overloads["pick"].funcs = [
  pick__ov3(x: float64),
  pick__ov4(x: int64),
]
```

`pick__ov1(bool)` 和 `pick__ov2(float64)` 仍是 HIR function definitions，但它们已经被后面的普通 `def pick(float64)` 覆盖，不在最终 overload set 中。

注意：`before_overwrite()` 虽然写在重写之前，但函数体解析发生在预扫描之后，所以它也使用最终 overload set。`before_overwrite()` 中的 `pick(1.0)` 会选择 `pick__ov3`。

## Class Method 重写与重载

class scope 使用同一套 replace/append 规则：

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

最终状态：

```text
Box.scope.overloads["value"].funcs = [
  value__ov3(self, x: str),
  value__ov4(self, x: int64),
]
```

`b.value("x")` 选择 `value__ov3`。`b.value(1)` 选择 `value__ov4`。

### 继承层级中的 method lookup

对 `obj.method(...)`，当前实现先根据对象静态类型找到 class，再沿单继承链收集同名 method overload set。候选顺序是父类在前、子类在后：

```text
Base -> Child
combined funcs = Base.method.funcs + Child.method.funcs
```

随后仍然反向扫描。因此子类候选先被检查；如果子类候选匹配，就直接胜出。如果子类没有匹配项，才会继续尝试父类候选。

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

合并后的候选：

```text
[
  Base.value__ov1(self, x: int64),
  Child.value__ov1(self, x: int64, y: int64 = 1),
]
```

`c.value(1)` 先检查 `Child.value__ov1`，`y` 使用默认值，因此选择子类方法。

如果子类方法没有默认值：

```cy
@overload
def value(self, x: int64, y: int64) -> int64:
    return 2
```

`c.value(1)` 不能匹配子类候选，会继续扫描并选择 `Base.value(self, x)`。lowering 使用 HIR 中已经解析出的 method owner，因此会生成对 `Base__value__ov1` 的调用。

## 泛型约束

泛型候选不是无条件匹配。匹配器会在检查参数时绑定泛型类型变量，并检查约束：

- `T` 第一次出现时绑定到实参类型。
- 同一候选中再次出现 `T` 时，必须和已绑定类型一致。
- `T: SomeType` 要求实参类型可赋给 `SomeType`。
- `T: A | B` 要求实参类型至少满足其中一个约束。

候选是否有效由这些约束先过滤；过滤后仍然按反向扫描选择最新匹配候选。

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
```

匹配过程：

```text
pick(1):
  pick__ov2[T: int64] matches, T = int64
  result = pick__ov2

fallback(1):
  fallback__ov2[T: bool] does not match
  fallback__ov1[T] matches, T = int64
  result = fallback__ov1
```

## Import 规则

import 分三类。

### 裸名 import

```cy
from mod import foo
from mod import foo as bar
from mod import *
```

裸名 import 是 replace 语义，并使用 lazy `ImportBinding`。它不会立刻把 `mod.foo` 拷贝进当前 module 的 `scope.overloads`。

```text
scope.imports["foo"] = ImportBinding(source_module=mod, source_name="foo")
scope.overloads["foo"] does not exist yet
```

真正复制发生在 materialize 时：

```text
scope.lookup_overloads("foo")
  local overloads["foo"] not found
  imports["foo"] found
  clone imported final funcs into overloads["foo"]
```

### 重载式 import

```cy
@overload
from a import foo

@overload
from b import foo

@overload
def foo(x: bool) -> int64:
    return 30
```

materialize 后：

```text
scope.overloads["foo"].funcs = [
  cloned a.foo candidates,
  cloned b.foo candidates,
  local foo(bool),
]
```

匹配仍然反向扫描，所以本地 `foo(bool)` 对 `bool` 实参优先；其他类型会继续尝试 `b.foo`，再尝试 `a.foo`。

alias 使用本地名作为 overload set 名：

```cy
@overload
from a import foo1 as foo, boo1 as boo
```

这会把 `a.foo1` 作为当前 module 的 `foo` 候选来源，把 `a.boo1` 作为当前 module 的 `boo` 候选来源。

`@overload from a import *` 会为 `a` 中每个 public function 创建对应的 overload import binding。非函数声明不会进入 `@overload from ... import *` 的合并集合。

`@overload import a` 是非法的，因为 namespace import 不导入任何裸名函数，没有可合并的 overload set。

### namespace import

```cy
import mod
import mod as alias
```

namespace import 不创建裸名函数 binding，也不把 imported module 的函数写入当前 module 的 `scope.overloads`。调用 `mod.foo(...)` 时，type inference 会在 namespace module 自己的 scope 中解析 `foo`：

```text
mod.foo(...)
  obj.resolved_def is HirModule("mod")
  lookup mod.scope.overloads["foo"]
  resolve inside mod
```

这和 `from mod import foo` 不同。后者会在当前 module scope 中创建 lazy naked-name binding，裸名 `foo(...)` 解析到当前 module 的独立 copy。

## 循环 Import

总体策略：

```text
允许声明循环，禁止初始化循环。
```

加载 module 时，编译器会先构建 HIR，并预声明当前 module 的 class/function/class-method/global 名字，形成 signature placeholder scope。随后把当前 module 放入 `compiled` cache 并标记 `_loading = True`，再递归处理 imports。

如果递归 import 又遇到这个正在加载的 module，会直接返回 placeholder。这样声明循环可以成立：

```cy
# a.cy
import b

def fa() -> int64:
    return 1

def use_b() -> int64:
    return b.fb()
```

```cy
# b.cy
import a

def fb() -> int64:
    return a.fa()
```

关键流程：

```text
load a:
  predeclare a.scope: fa, use_b
  compiled[a] = a placeholder, a._loading = True
  load b:
    predeclare b.scope: fb
    compiled[b] = b placeholder, b._loading = True
    import a -> returns a placeholder
    resolve b.fb body: a.fa resolves from a placeholder
    b._loading = False
  resolve a.use_b body: b.fb resolves from completed b
  a._loading = False
```

初始化循环会报错。如果 global initializer 引用了仍处于 `_loading` 状态的 imported module，就报 `Initialization cycle`。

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

处理 `b.y` initializer 时，`a` 还处于 `_loading = True`，因此报错。

## 局部函数

局部函数不参与 overload set：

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
module.scope.overloads["foo"].funcs = [foo__ov1(int64)]
main.scope.symbols["foo"] = local foo(float64)
main.scope.overloads does not contain "foo"
```

`main` 中的 `foo(1.0)` 直接绑定到局部 `foo(float64)`，不会查 `module.scope.overloads["foo"]`。

以下局部函数写法会报错：

```cy
def main() -> int64:
    @overload
    def foo(x: int64) -> int64:
        return 1
    return foo(1)
```

```text
Name resolution error: @overload function foo must be defined at module or class level
```

```cy
def main() -> int64:
    def id[T](x: T) -> T:
        return x
    return id(1)
```

```text
Name resolution error: Generic function id must be defined at module or class level
```

```cy
def main() -> int64:
    def foo(x: int64) -> int64:
        return 1
    def foo(x: float64) -> int64:
        return 2
    return foo(1)
```

```text
Name resolution error: Local function foo cannot redefine another local function
```

## Global 初始化与 const

编译器先预加载 module/class/function/class-method 签名，再处理 global variables。因此普通 global initializer 可以引用后面定义的函数：

```cy
x: int64 = value()

def value() -> int64:
    return 1
```

`const` initializer 必须能在编译期求值：

```cy
x: const[int64] = 1 + 2      # ok
y: const[int64] = value()    # error
z: int64 = value()           # ok at HIR/type stage
```

当前后端会把当前 module 的非 `const` global variable lowering 为 module-level storage。被当前 executable 实际 lower 的 imported functions 若引用其 origin module 的 global variable，也会为这些 imported globals 分配独立 storage；若这些 imported global initializer 继续引用同 module 的其它 global，编译器会闭包式收集这些传递依赖。后端会生成内部 `__cy_module_init()`，按 module/source 顺序执行这些 initializer；入口 `main()` 的 entry block 会先调用 `__cy_module_init()`，再执行用户写在 `main()` 中的语句。函数体读取 global 会从该 storage load，`global x` 后写入会 store 到同一份 storage。`global x` 必须指向当前 module 顶层已经声明的变量，不能隐式创建全局变量。

class value global 会在内部 `__cy_module_fini()` 中按初始化列表逆序析构；`main()` 正常返回前会先释放局部 RAII 对象，再调用 `__cy_module_fini()`。如果 global 初始化期间抛出 built-in exception，`__cy_module_init()` 会按逆序析构已经完成初始化的 class value globals，再走 uncaught exception trap 路径。仍然保留的边界是：imported module 的 `main()` 不执行。

## 实现位置

主要实现文件：

- [cyc/hir/overloader.py](../../cyc/hir/overloader.py)：`Overloads`、`ImportBinding`、`ImportBindingGroup`、`ScopeBinding`、候选匹配逻辑。
- [cyc/hir/nodes.py](../../cyc/hir/nodes.py)：`HirScope`、`HirImport`、`HirResolvedImport`、`HirModule`。
- [cyc/hir/modules.py](../../cyc/hir/modules.py)：module loading 主流程、builtins 注入、循环 import placeholder、global initialization cycle 检查。
- [cyc/hir/module_imports.py](../../cyc/hir/module_imports.py)：import/export 选择规则、namespace import clone、imported module 插入位置。
- [cyc/hir/module_dependencies.py](../../cyc/hir/module_dependencies.py)：global initializer 中的 loading-module 引用检查、已解析 imported call dependency 补齐。
- [cyc/hir/semantic_analysis/name_resolution.py](../../cyc/hir/semantic_analysis/name_resolution.py)：按源码顺序应用 top-level binding，建立 scope 链，检查局部函数限制。
- [cyc/hir/semantic_analysis/calls.py](../../cyc/hir/semantic_analysis/calls.py)：module/class/function call 的 overload set 查找与候选选择辅助逻辑。
- [cyc/hir/semantic_analysis/type_inference.py](../../cyc/hir/semantic_analysis/type_inference.py)：在类型推断过程中调用 overload resolution，并把结果写入 `HirCall.resolved_func`。
- [cyc/mir/lower.py](../../cyc/mir/lower.py)：lowering 直接使用 `HirCall.resolved_func`，不重新做 overload resolution。

验证入口：

- [tests/unit/test_scope_overloader.py](../../tests/unit/test_scope_overloader.py)
- [tests/integration/test_scope_overloader_integration.py](../../tests/integration/test_scope_overloader_integration.py)
- [examples/overload_model](../../examples/overload_model)

常用验证命令：

```bash
python -m unittest discover -s tests
python -m compileall cyc tests
python -m cyc.main ir examples/overload_model/import_order_user.cy
python -m cyc.main ir examples/overload_model/import_overload_user.cy
python -m cyc.main ir examples/overload_model/inherited_method_latest.cy
python -m cyc.main ir examples/overload_model/generic_constraint_latest.cy
python -m cyc.main ir examples/overload_model/import_cycle_a.cy
```

## 已知限制

- overload resolution 当前使用“最新匹配胜出”，没有更复杂的 specificity ranking。
- `*args` / `**kwargs` 只做基础形状判断，尚未完整展开类型匹配。
- 顶层运行时语句尚未作为 module body 执行；入口逻辑应放在 `main()`。
- imported module 的 `main()` 不执行；当前 executable 只从入口 module 的 `main()` 调用内部 module init/fini。
