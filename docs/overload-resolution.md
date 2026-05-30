# HIR 作用域敏感重载设计与当前实现

## 目标

Cy 的重载语义应是 **scope sensitive overloading**：函数重载不属于某个全局表，也不只属于 module 或 class，而是属于普通作用域。

每个 scope 都可以维护自己的重载集合；名称解析先在当前 scope 查找，找不到时再进入父 scope。global/prelude 是根 scope，module 是文件级 scope，class 也是 scope，函数体和嵌套块也可以形成 scope。

本设计需要支持：

- 每个 scope 下独立的函数重载。
- global/prelude、module、class、函数嵌套作用域使用同一套重载规则。
- 普通 `def` 覆盖当前 scope 中该名称的当前重载版本。
- `@overload` 与普通 `def` 交错定义。
- 覆盖后再次 `@overload` 时开启新的重载版本。
- 默认参数导致的候选重叠。
- 模板函数与具体函数导致的候选重叠。
- 将源码定义顺序作为语言语义：若多个候选都匹配，最后一个匹配的定义胜出。
- 保留历史重载/覆盖记录，使较早的调用点不会被后续定义破坏。
- global/prelude scope 预装载内建函数和内建类型，例如 `print`、`isinstance`、基础类型构造器等。
- import 的函数被懒加载进当前 module scope 的本地重载视图。
- 同一个被导入 module 可在多个 importer 中被继续重载，且这些重载结果彼此独立。

## 当前实现概览

当前实现已经落在 HIR 层，并尽量把重载模型和语义分析其他部分隔离：

- `cyc/hir/overloader.py`：重载模型本体，包括 `OverloadTimeline`、`OverloadGeneration`、`ImportBinding`、`ImportedSymbol` 和兼容包装 `Overloader`。
- `cyc/hir/nodes.py`：`HirScope` 持有 `overloads` 和 `imports`，并暴露 `add_definition()`、`lookup_timeline()`、`materialize_import()` 等薄封装。
- `cyc/hir/semantic_analysis/name_resolution.py`：建立 scope 链、分配源码顺序 `order`、把函数定义注册到当前 scope、把 `from ... import ...` 转成懒加载 `ImportBinding`。
- `cyc/hir/semantic_analysis/type_inference.py`：在实参类型已知后调用 `scope.lookup_timeline()` 和 `timeline.resolve()`，并把结果写入 `expr.resolved_func`。
- `cyc/hir/modules.py`：解析 import，保留 `import module` namespace，并为 `from module import name` 准备 `_resolved_imports`；HIR 推断后补充被选中的 imported dependency，供 MIR/LLVM 后端 emit。

可单独验证的模型测试在 `tests/unit/test_scope_overloader.py`。编译管线集成测试在 `tests/integration/test_scope_overloader_integration.py`。演示用例在 `examples/overload_model/`。

## 核心概念

重载表应挂在 scope 上：

```text
HirScope
  parent: HirScope | None
  overloads: dict[str, OverloadTimeline]
  imports: dict[str, ImportBinding]
```

每个名称在某个 scope 内对应一条时间线：

```text
scope.overloads[name] -> OverloadTimeline
```

`OverloadTimeline` 包含多个版本（generation）：

```text
module_scope.overloads["add"]
  generation 1: overload  [add(int64, int64), add(float64, float64)]
  generation 2: overwrite [add(any, any)]
  generation 3: overload  [add(int32, int32)]
```

每一代表示该 scope 内某个源码顺序区间生效的候选集合。

## Scope 查找语义

调用 `add(...)` 时，解析流程不是直接查 module overloader，而是从调用点所在 scope 开始查找：

```text
scope = expr.scope

while scope is not None:
  timeline = scope.lookup_timeline("add", call_order)
  if timeline exists and timeline.generation_at(call_order) exists:
    generation = timeline.generation_at(call_order)
    return generation.resolve(arg_types, kwargs)

  scope = scope.parent

报错：名称 add 不存在
```

规则：

- 如果当前 scope **没有这个名称**，继续查父 scope。
- 如果当前 scope **在调用点已经有这个名称**，只在当前 scope 的当前代中解析。
- 如果当前 scope 有该名称但没有候选匹配，报 overload mismatch，不继续查父 scope。
- 子 scope 中的同名定义遮蔽父 scope 的同名重载集合。
- class 方法查找也是 scope 查找：先查 class scope，没有再查父类或外层 scope，具体父类查找顺序由类语义决定。

这里的“没有”指 scope 内没有该名称在 `call_order` 可见的本地 timeline，也没有可懒加载的 import binding；不是指“有名称但实参类型没匹配上”。

当前实现还有一个源码顺序细节：如果子 scope 中的同名定义出现在调用点之后，它不会遮蔽这个较早调用点。这样较早调用点仍可查到父 scope 或 import 的可见版本。

## 定义规则

定义永远写入当前 scope。

当编译器看到：

```cy
@overload
def f(...): ...
```

规则：

```text
timeline = current_scope.get_or_materialize_for_definition("f")

如果当前生效代是 overload：
  追加到当前代。
否则：
  创建新的 overload 代。
```

当编译器看到：

```cy
def f(...): ...
```

规则：

```text
timeline = current_scope.get_or_create_local_timeline("f")
始终创建新的 overwrite 代。
```

注意：当前实现中，普通 `def` 不会 materialize imported timeline。它直接在当前 scope 创建本地 timeline，并从该定义位置开始遮蔽 import。相反，`@overload` 会调用 `get_or_materialize_for_definition()`；如果同名 import 存在，它会先把 imported final generation clone 到当前 scope，然后把本地 overload 追加到这个本地副本。

因此：

```cy
@overload
def f(...): ...  # A

@overload
def f(...): ...  # B

def f(...): ...  # C

@overload
def f(...): ...  # D
```

会在当前 scope 内形成：

```text
generation 1: overload  [A, B]
generation 2: overwrite [C]
generation 3: overload  [D]
```

## 覆盖与版本

普通 `def` 不追加到已有重载集合，而是覆盖当前 scope 中该名称的当前版本。

示例：

```cy
@overload
def add(x: int64, y: int64): ...

@overload
def add(x: float64, y: float64): ...

x = add(1.0, 0.9)  # 调用 float64 重载

def add(x, y): ...  # 开启 overwrite 代

x = add(1.0, 0.9)  # 调用 overwrite 定义

@overload
def add(x: int32, y: int32): ...  # 开启新的 overload 代

add(int32(5), int32(8))  # 调用 int32 重载

add(1.0, 0.5)  # 错误：当前代没有 float64 匹配
```

时间线：

```text
generation 1:
  kind = overload
  funcs = [#1, #2]

generation 2:
  kind = overwrite
  funcs = [#3]

generation 3:
  kind = overload
  funcs = [#4]
```

## 嵌套 Scope 示例

```cy
@overload
def f(x: int64) -> int64:
    return 1

def outer():
    @overload
    def f(x: float64) -> int64:
        return 2

    f(1.0)  # 调用 inner scope 中的 float64 重载
    f("x")  # 错误：当前 scope 有 f，因此不会回退到外层 int64 重载
```

如果希望内层沿用外层重载集合，需要显式导入/引入外层名称，或未来设计一个明确的 `nonlocal overload f` 之类机制。默认语义保持简单：当前 scope 定义同名函数即遮蔽外层同名函数。

## Class Scope 语义

class 是 scope。类方法定义写入 class scope 的重载时间线：

```cy
class A:
    @overload
    def foo(self, x: int64) -> int64:
        return 1

    @overload
    def foo(self, x: float64) -> int64:
        return 2
```

`obj.foo(x)` 的解析流程：

```text
obj_type -> class scope
lookup "foo" in class scope
如果没有，再根据类语义查父类 scope
resolve(arg_types, kwargs, call_order, skip_self=True)
```

`skip_self=True` 表示方法匹配时忽略第一个 `self` 参数。

如果子类 scope 中定义了同名方法，则子类 scope 的 timeline 遮蔽父类同名 timeline。只有子类 scope 没有该名称时，才向父类查找。

## Global/Prelude Scope

global/prelude scope 是所有 module scope 的父级，用于预装载语言内建符号。

典型内容包括：

- 内建函数：`print`、`isinstance`、`type`、`len`、`range` 等。
- 内建类型：`int64`、`float64`、`bool`、`str`、`list`、`dict`、`set`、`tuple`、`variant` 等。
- 基础类型构造器和必要的 intrinsic 函数。

scope 链形态：

```text
global/prelude scope
  -> module scope
      -> class scope / function body scope / nested block scope
```

内建函数也可以使用同一套 `OverloadTimeline` 表达。例如 `print` 可以在 global/prelude scope 中预注册多个 overload 或一个 static `*args` 模板。

module 中定义同名函数会遮蔽 global/prelude 中的内建符号：

```cy
def print(x: int64):
    ...

print(1)      # 调用 module scope 中的 print
print("abc")  # 错误：当前 module scope 有 print，不回退到 global/prelude
```

若未来需要允许显式访问被遮蔽的内建符号，应设计明确语法，例如 `global.print` 或 `prelude.print`，不应让 overload mismatch 自动回退父 scope。

## Module Scope 与 Import

module 是文件级 scope，不是根 scope。每个 module scope 的父级通常是 global/prelude scope。

当一个 module import 另一个 module 的函数时，语义上等价于把被导入函数纳入当前 module scope，但这个纳入是 **懒加载** 的，并且产生的是当前 module 自己的本地重载视图。

示例：

```cy
# math.cy
@overload
def add(x: int64, y: int64) -> int64: ...

@overload
def add(x: float64, y: float64) -> float64: ...
```

```cy
# a.cy
from math import add

@overload
def add(x: str, y: str) -> str: ...

add("a", "b")  # 使用 a.cy scope 中扩展后的 add
```

```cy
# b.cy
from math import add

@overload
def add(x: bool, y: bool) -> bool: ...

add(True, False)  # 使用 b.cy scope 中扩展后的 add
```

`a.cy` 和 `b.cy` 对 `add` 的继续重载互不影响，也不会修改 `math.cy` 的原始 scope。

## Import 的懒加载规则

import 产生 `ImportBinding`，不立即把所有被导入函数复制进当前 scope。

```python
class ImportBinding:
    local_name: str
    source_timeline: OverloadTimeline
    source_module: HirModule | None
    source_name: str | None
```

当当前 scope 第一次查找或定义某个 imported name 时，才 materialize：

```text
source_timeline = source_module.scope.lookup_timeline(source_name, None)
local_timeline = source_timeline.clone_exported(current_scope, local_name)
current_scope.overloads[local_name] = local_timeline
```

materialize 后：

- 当前 scope 拥有自己的 `OverloadTimeline` 副本。
- 后续本地 `@overload` 追加到这个副本。
- 后续本地普通 `def` 在这个副本上开启新的 overwrite 代。
- 其他 importer 拥有各自副本，互不干扰。
- 被导入 module 自己的内部调用仍使用它自己的 scope 和源码顺序，不会被 importer 重新绑定。

当前实现用 `source_timeline.generation_at(None)` 导出源 module 的最终生效代。历史代只服务源 module 内部调用，不跨 module 暴露。

当当前 scope 已经存在一个同名本地 timeline，但这个 timeline 在较早 `call_order` 还不可见时，`lookup_timeline()` 可以临时 materialize import 用于这个较早调用点，而不覆盖当前 scope 中后面才开始生效的本地 timeline。

## Import + Overload 示例

```cy
# math.cy
@overload
def add(x: int64, y: int64) -> int64:
    return 1

def add(x, y) -> int64:
    return 2

@overload
def add(x: float64, y: float64) -> int64:
    return 3
```

从其他 module 导入时，只看到 `math.add` 的最终代：

```cy
# user.cy
from math import add

add(1.0, 2.0)  # 3
add(1, 2)      # 错误：math 的旧 int64 代不导出

@overload
def add(x: int32, y: int32) -> int64:
    return 4

add(int32(1), int32(2))  # 4
add(1.0, 2.0)            # 3，仍在 user.cy 的本地 add timeline 中
```

如果 `user.cy` 中出现普通 `def add`：

```cy
from math import add

def add(x, y) -> int64:
    return 9

add(1.0, 2.0)  # 调用 user.cy 的 overwrite 定义

@overload
def add(x: str, y: str) -> str:
    return x + y

add("a", "b")  # 调用新的 str overload
add(1.0, 2.0)  # 错误：当前代只有 str overload
```

## 调用解析规则

调用解析需要两个信息：

```text
scope: HirScope
call_order: int
```

解析流程：

```text
timeline = scope.lookup_timeline(name, call_order)
generation = timeline.generation_at(call_order)
candidate = generation.resolve(arg_types, kwargs)
```

`scope.lookup_timeline()` 负责 scope 链查找和 import materialization；`generation.resolve()` 只负责在当前代中匹配候选。

在同一代内部：

```text
按定义顺序遍历 funcs。
如果某个函数匹配，则记住它。
返回最后一个匹配的函数。
```

伪代码：

```python
selected = None

for func in generation.funcs:
    if matches(func, arg_types, kwargs):
        selected = func

if selected is None:
    raise TypeInferError(...)

return selected
```

这支持：

- 后定义的函数覆盖较早的匹配定义。
- 默认参数重叠。
- 模板/具体函数重叠。
- 普通 `def` 对后续调用隐藏较早的重载代。
- 普通 `def` 之后的新 `@overload` 启动一组新的重载集合。

## 源码顺序

为了保留历史可见性，HIR 需要源码顺序元数据。

建议字段：

```python
order: int
```

当前实现由 `NameResolver._prepare_overload_metadata()` 和 `_assign_order()` 在 resolver 早期扫描中分配 `order`。至少以下节点会参与分配：

- `HirFunction.order`
- `HirClass.order`
- `HirVarDecl.order`
- `HirCall.order`
- call expression 及其子表达式。

更长期的方向仍可以考虑把 `order` 移到 `HirBuilder` 分配，因为 builder 更贴近源码结构；但当前实现已经在 resolver 阶段满足重载历史可见性。

## 数据结构

当前 scope API：

```python
class HirScope:
    parent: HirScope | None
    overloads: dict[str, OverloadTimeline]
    imports: dict[str, ImportBinding]

    def add_definition(self, func: HirFunction, order: int) -> None:
        ...

    def lookup_timeline(self, name: str, order: int | None) -> OverloadTimeline | None:
        ...

    def materialize_import(self, name: str) -> OverloadTimeline | None:
        ...
```

时间线 API：

```python
class OverloadTimeline:
    name: str
    owner_scope: HirScope
    generations: list[OverloadGeneration]
    imported_from: ImportedSymbol | None

    def add_definition(self, func: HirFunction, order: int) -> None:
        ...

    def generation_at(self, order: int | None) -> OverloadGeneration | None:
        ...

    def clone_exported(self, owner_scope: HirScope, local_name: str) -> OverloadTimeline:
        ...
```

代 API：

```python
class OverloadGeneration:
    kind: str  # "overload" | "overwrite"
    funcs: list[HirFunction]
    start_order: int
    end_order: int | None

    def resolve(self, arg_types, kwargs=None, skip_self=False):
        ...
```

## add_definition 伪代码

```python
def add_definition(self, func, order):
    name = func.name
    is_overload = "overload" in func.decorators

    if is_overload:
        timeline = self.get_or_materialize_for_definition(name)
        if timeline.generations and timeline.generations[-1].kind == "overload":
            timeline.generations[-1].funcs.append(func)
        else:
            timeline.close_current(order)
            timeline.generations.append(
                OverloadGeneration(
                    kind="overload",
                    funcs=[func],
                    start_order=order,
                    end_order=None,
                )
            )
    else:
        timeline = self.get_or_create_local_timeline(name)
        timeline.close_current(order)
        timeline.generations.append(
            OverloadGeneration(
                kind="overwrite",
                funcs=[func],
                start_order=order,
                end_order=None,
            )
        )
```

普通 `def` 不需要 materialize import；它可以直接创建本地 overwrite 代并遮蔽 import。`@overload` 需要 materialize import，因为它表达的是“加入当前可见的重载集合”。

## lookup_timeline 伪代码

```python
def lookup_timeline(self, name, order):
    scope = self

    while scope is not None:
        timeline = scope.overloads.get(name)
        if timeline is not None and timeline.generation_at(order) is not None:
            return timeline

        binding = scope.imports.get(name)
        if binding is not None:
            if timeline is None:
                return scope.materialize_import(name)

            # 本地 timeline 存在但在当前 call_order 还不可见。
            # 用 import 服务较早调用点，但不要覆盖后续本地 timeline。
            return binding.materialize(scope)

        scope = scope.parent

    return None
```

## generation_at 伪代码

```python
def generation_at(self, order):
    if order is None:
        return self.generations[-1] if self.generations else None

    for gen in reversed(self.generations):
        if gen.start_order <= order and (
            gen.end_order is None or order < gen.end_order
        ):
            return gen

    return None
```

`order=None` 表示查询最终导出状态，主要用于 import materialization。

## 函数匹配规则

当前实现使用静态的可赋值匹配，而不是复杂的重载排序。

匹配应检查：

- 位置实参数量合法。
- 必需参数均已提供。
- 关键字参数存在，除非函数带有 `**kwargs`。
- 同一个参数没有同时通过位置实参和关键字实参提供。
- 每个实参类型都可赋值给对应参数类型。
- 默认参数可以填补缺失实参。
- 模板函数可以成为候选，具体实例化稍后由 monomorphizer 处理。

当前实现已经覆盖：

- 普通位置实参。
- 关键字实参。
- 默认参数。
- `self` 跳过匹配，用于方法调用。
- 基础 `*args`/`**kwargs` 形状判断。
- 函数定义顺序过滤：`func.order > call_order` 的候选对该调用不可见。

当前仍暂缓：

- 完整的 `*args` 类型展开匹配。
- 完整的 `**kwargs` 类型展开匹配。
- 隐式转换排序。
- 歧义诊断。
- 泛型约束检查。

因为语言规则是“最后一个匹配的候选胜出”，当前实现不需要 specificity ranking（特异性排序）。

## TypeInferrer 集成

重载选择应发生在 `TypeInferrer`，而不是 `NameResolver`。

原因：

```text
NameResolver 知道名称和 scope。
TypeInferrer 知道实参类型。
```

普通调用的目标逻辑：

```text
infer callee
infer args
infer kwargs

if callee is HirNameRef:
  scope = expr.scope
  timeline = scope.lookup_timeline(name, call_order=expr.order)
  if timeline:
    selected = timeline.resolve(
      arg_types,
      kwargs,
      call_order=expr.order,
    )
    expr.resolved_func = selected
    expr.callee.resolved_def = selected
    expr.resolved_type = selected.return_type
```

当前实现对应 `TypeInferrer._resolve_function_call()`。方法调用对应 `HirAttr` 分支中对 `cls.scope.lookup_timeline()` 的调用。module namespace 调用，例如 `math.sub(...)`，对应 `_resolve_module_attr_call()` / `_resolve_module_function_call()`，会用目标 module 的最终 scope timeline 解析。

方法调用的目标逻辑：

```text
if callee is HirAttr:
  infer obj
  if obj is class type:
    scope = obj_type.class_scope
    timeline = scope.lookup_method_timeline(method_name, call_order=expr.order)
    selected = timeline.resolve(
      arg_types,
      kwargs,
      call_order=expr.order,
      skip_self=True,
    )
    expr.resolved_func = selected
    expr.resolved_type = selected.return_type
```

基础类型的 grounded 方法/运算符继续使用 `GroundingSpace`。当前实现没有把它们合并进 HIR 函数 overloader。

## NameResolver 集成

`NameResolver` 应负责建立 scope 链、记录定义、记录 import binding，并构建每个 scope 的重载时间线，但不应选择重载候选。

模块级设置：

```text
resolve(module)
  -> module.scope = HirScope(parent=global_scope)
  -> scan imports
  -> module.scope.imports[...] = ImportBinding(...)
  -> scan module.declarations
  -> add every top-level HirFunction into module.scope
```

global/prelude 设置：

```text
initialize_global_scope()
  -> global_scope = HirScope(parent=None)
  -> register builtin names into global_scope
```

当前 global/prelude scope 由 `NameResolver._build_global_scope()` 创建，预注册 `print`、`isinstance`、`type`、`hasattr`、`len`、`range`、基础类型名、容器类型名和 `None`/`StopIteration` 等名称。内建函数的真实 HIR 声明仍通过 `modules.inject_builtins()` 注入 module declarations，并随后像普通函数一样注册进 module scope。

类级设置：

```text
_resolve_class_body(cls)
  -> cls.scope = HirScope(parent=current_scope)
  -> scan cls.members
  -> add every HirFunction into cls.scope
```

函数体设置：

```text
_resolve_function_body(func)
  -> func.body_scope = HirScope(parent=current_scope)
  -> resolve nested declarations into func.body_scope
```

作用域仍需要定义函数名，使 `HirNameRef("add")` 能知道该名称存在；但 `resolved_def` 只能作为代表性定义，真正的 callable 由 `TypeInferrer` 写入 `expr.resolved_func`。

## Monomorphizer 集成

当前 monomorphizer 主要读取：

```python
expr.callee.resolved_def
```

重载解析后，应优先使用：

```python
expr.resolved_func
```

目标行为：

```text
如果 expr.resolved_func 是 static *args 模板：
  生成 print__va_* 或其他具体 varargs 实例
  更新 expr.resolved_func
  更新 expr.callee.resolved_def
  更新 expr.callee.name

如果 expr.resolved_func 是泛型模板：
  生成具体实例
  更新 expr.resolved_func
  更新 expr.callee.resolved_def
  更新 expr.callee.name
```

## MIR Lowerer 集成

MIR lowering 不应执行普通函数重载解析。

调用 lowering 应优先使用：

```python
expr.resolved_func
```

目标行为：

```python
if expr.resolved_func:
    callee_name = expr.resolved_func.name
else:
    callee_name = expr.callee.name
```

这能将重载选择集中在 HIR 类型推断阶段。

## 函数体绑定时机

使用静态绑定。

函数体内的调用应根据调用表达式所在 scope 和源码位置绑定，而不是根据函数运行时被调用的时机绑定。

示例：

```cy
@overload
def add(x: float64, y: float64): ...

def f():
    return add(1.0, 0.9)

def add(x, y): ...

f()
```

`f` 内部的 `add` 应绑定到 `return add(...)` 表达式所在 scope 和源码位置可见的版本。它不应在调用 `f()` 时被重新绑定到后面的覆盖定义。

这符合静态编译模型，也满足保留历史重载版本的要求。

## 错误处理

如果找不到名称：

```text
NameResolveError: name add is not defined
```

如果当前生效代中没有候选匹配：

```text
TypeInferError: no overload of add matches (float64, float64)
```

如果关键字不存在：

```text
TypeInferError: unknown keyword argument z for add
```

如果缺少必需参数：

```text
TypeInferError: missing required argument y for add
```

如果多个候选匹配：

```text
不报告歧义。选择最后一个匹配的定义。
```

## 与现有 _overloads 的关系

旧设计中 `NameResolver` 曾有过把重载集合挂在函数对象上的临时方向：

```python
existing._overloads = [...]
```

scope-sensitive 实现已经改为以 `HirScope / OverloadTimeline` 为主。`cyc/hir/overloader.py` 仍保留 `Overloader` 兼容包装和 `OverloadBinding = OverloadTimeline` alias，目的是让旧调用方或旧测试不必立刻全部迁移。

迁移原则：

```text
不要在 HirFunction 对象上存储重载集合。
改用 HirScope / OverloadTimeline。
```

## 当前实现范围

已经实现：

- `HirScope` 作为重载所有者。
- global/prelude scope。
- module scope。
- class scope。
- 函数体嵌套 scope。
- import binding 的懒 materialization。
- imported timeline 的本地副本。
- scope 链查找。
- 模块函数重载/覆盖时间线。
- 类方法重载/覆盖时间线。
- 位置实参。
- 关键字实参。
- 默认参数。
- 精确的基础类型/类类型匹配。
- 最后一个匹配候选胜出。
- 将 `expr.resolved_func` 作为普通函数/方法调用选中的 callable。

暂缓：

- 完整的 `*args` 重载匹配。
- 完整的 `**kwargs` 重载匹配。
- 重载特异性排序。
- 歧义诊断。
- 泛型约束检查。
- 隐式转换排序。
- 显式导入外层同名 overload set 的语法。
- 完整选择性导出系统。
- 父类继承方法查找顺序。

当前 `import module` namespace 仍走简单 deep-copy namespace 路径；`from module import name` 已经走懒 `ImportBinding` 路径。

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
```

## 测试用例

下面每个用例都用抽象源码顺序表示：

```text
#1, #2, #3 ... 表示 NameResolver 分配的 order 递增顺序。
```

函数名示例中的 `add__ov1`、`add__ov2` 只表示 mangled HIR 函数名；真正用于查找的源码名仍是 `source_name = "add"`。

### 同一 scope：重载 + 重载

```cy
@overload
def add(x: int64, y: int64) -> int64:
    return 1

@overload
def add(x: float64, y: float64) -> int64:
    return 2

def main() -> int64:
    return add(1.0, 2.0)  # 2
```

内部状态：

```text
module.scope.overloads["add"] =
  OverloadTimeline(name="add")
    generation 1:
      kind = "overload"
      start_order = #1
      end_order = None
      funcs = [
        add__ov1(x: int64, y: int64) -> int64,      # order #1
        add__ov2(x: float64, y: float64) -> int64,  # order #2
      ]
```

匹配过程：

```text
call = add(1.0, 2.0)
arg_types = [float64, float64]
call_order = #call

1. 从 call.scope 开始 lookup_timeline("add", #call)。
2. module scope 中存在 "add"，且 generation_at(#call) 返回 generation 1。
3. generation 1 顺序扫描 funcs：
   - add__ov1: float64 不能赋给 int64，失败。
   - add__ov2: float64 可以赋给 float64，匹配，selected = add__ov2。
4. 返回最后一个匹配：add__ov2。
```

### 同一 scope：重载 + 覆盖

```cy
@overload
def add(x: float64, y: float64) -> int64:
    return 1

a = add(1.0, 2.0)

def add(x, y) -> int64:
    return 2

def main() -> int64:
    return add(1.0, 2.0)  # 2
```

内部状态：

```text
module.scope.overloads["add"] =
  OverloadTimeline(name="add")
    generation 1:
      kind = "overload"
      start_order = #1
      end_order = #3
      funcs = [
        add__ov1(x: float64, y: float64) -> int64,  # order #1
      ]

    generation 2:
      kind = "overwrite"
      start_order = #3
      end_order = None
      funcs = [
        add__ov2(x, y) -> int64,                    # order #3
      ]
```

匹配过程：

```text
call a = add(1.0, 2.0)
call_order = #2

1. lookup_timeline("add", #2) 找到 module timeline。
2. generation_at(#2) 返回 generation 1，因为 #1 <= #2 < #3。
3. generation 1 中 add__ov1 匹配 float64 参数。
4. 该调用绑定 add__ov1。

call main return add(1.0, 2.0)
call_order = #main_call

1. lookup_timeline("add", #main_call) 找到同一条 timeline。
2. generation_at(#main_call) 返回 generation 2。
3. generation 2 只有 add__ov2，且参数无类型标注，匹配。
4. 该调用绑定 add__ov2。
```

关键点：普通 `def add` 关闭前一个 overload 代，开启 overwrite 代；但较早调用点仍通过 `call_order` 看到旧代。

### 同一 scope：覆盖 + 重载

```cy
def add(x, y) -> int64:
    return 1

@overload
def add(x: int32, y: int32) -> int64:
    return 2

def main() -> int64:
    return add(int32(1), int32(2))  # 2
```

内部状态：

```text
module.scope.overloads["add"] =
  OverloadTimeline(name="add")
    generation 1:
      kind = "overwrite"
      start_order = #1
      end_order = #2
      funcs = [
        add__ov1(x, y) -> int64,                    # order #1
      ]

    generation 2:
      kind = "overload"
      start_order = #2
      end_order = None
      funcs = [
        add__ov2(x: int32, y: int32) -> int64,      # order #2
      ]
```

匹配过程：

```text
call = add(int32(1), int32(2))
arg_types = [int32, int32]
call_order = #call

1. lookup_timeline("add", #call) 找到 module timeline。
2. generation_at(#call) 返回 generation 2。
3. generation 2 中 add__ov2 匹配 [int32, int32]。
4. 返回 add__ov2。
```

关键点：`@overload` 出现在普通 `def` 之后时，不会追加到 overwrite 代，而是新开一个 overload 代；后续调用不再看到旧的无标注 `add__ov1`。

### 同一 scope：覆盖 + 重载后旧匹配不可见

```cy
@overload
def add(x: float64, y: float64) -> int64:
    return 1

def add(x, y) -> int64:
    return 2

@overload
def add(x: int32, y: int32) -> int64:
    return 3

def main() -> int64:
    return add(1.0, 2.0)  # 错误
```

内部状态：

```text
module.scope.overloads["add"] =
  OverloadTimeline(name="add")
    generation 1:
      kind = "overload"
      start_order = #1
      end_order = #2
      funcs = [
        add__ov1(x: float64, y: float64) -> int64,  # order #1
      ]

    generation 2:
      kind = "overwrite"
      start_order = #2
      end_order = #3
      funcs = [
        add__ov2(x, y) -> int64,                    # order #2
      ]

    generation 3:
      kind = "overload"
      start_order = #3
      end_order = None
      funcs = [
        add__ov3(x: int32, y: int32) -> int64,      # order #3
      ]
```

匹配过程：

```text
call = add(1.0, 2.0)
arg_types = [float64, float64]
call_order = #call

1. lookup_timeline("add", #call) 找到 module timeline。
2. generation_at(#call) 返回 generation 3。
3. generation 3 顺序扫描 funcs：
   - add__ov3: float64 不能赋给 int32，失败。
4. generation 3 没有候选匹配。
5. 报 TypeInferError: No overload of add matches call。
```

关键点：当前 scope 已经有 `"add"` 且当前代存在，所以不会回退到旧 generation 1，也不会回退到其他父 scope。

### 同一代：最后匹配胜出

```cy
@overload
def f(x: int64, y: int64 = 0) -> int64:
    return 1

@overload
def f(x: int64) -> int64:
    return 2

def main() -> int64:
    return f(1)  # 2
```

内部状态：

```text
module.scope.overloads["f"] =
  OverloadTimeline(name="f")
    generation 1:
      kind = "overload"
      start_order = #1
      end_order = None
      funcs = [
        f__ov1(x: int64, y: int64 = 0) -> int64,    # order #1
        f__ov2(x: int64) -> int64,                  # order #2
      ]
```

匹配过程：

```text
call = f(1)
arg_types = [int64]
call_order = #call

1. lookup_timeline("f", #call) 找到 module timeline。
2. generation_at(#call) 返回 generation 1。
3. generation 1 顺序扫描 funcs：
   - f__ov1: x 接收 int64，y 缺失但有 default，匹配，selected = f__ov1。
   - f__ov2: x 接收 int64，匹配，selected = f__ov2。
4. 返回最后一个匹配：f__ov2。
```

关键点：当前规则不做 specificity ranking；候选重叠时，源码中后定义的匹配候选胜出。

### 嵌套 scope 遮蔽外层

```cy
@overload
def f(x: int64) -> int64:
    return 1

def main() -> int64:
    @overload
    def f(x: float64) -> int64:
        return 2

    return f("x")  # 错误：内层 scope 有 f，不回退外层
```

内部状态：

```text
module.scope.overloads["f"] =
  OverloadTimeline(name="f")
    generation 1:
      kind = "overload"
      funcs = [
        f__ov1(x: int64) -> int64,                  # order #1
      ]

main.scope.parent = module.scope
main.scope.overloads["f"] =
  OverloadTimeline(name="f")
    generation 1:
      kind = "overload"
      funcs = [
        f__ov2(x: float64) -> int64,                # order #inner
      ]
```

匹配过程：

```text
call = f("x")
arg_types = [str]
call.scope = main.scope

1. lookup_timeline("f", #call) 先检查 main.scope。
2. main.scope 中存在 "f"，且 generation_at(#call) 返回 inner generation 1。
3. 在 inner generation 1 中扫描：
   - f__ov2: str 不能赋给 float64，失败。
4. 因为当前 scope 已经拥有可见的 "f"，解析失败，不继续查 module.scope 的 f__ov1。
```

### class scope 方法重载

```cy
class A:
    @overload
    def foo(self, x: int64) -> int64:
        return 1

    @overload
    def foo(self, x: float64) -> int64:
        return 2
```

内部状态：

```text
module.scope.symbols["A"] = HirClass("A")

A.scope.parent = module.scope
A.scope.overloads["foo"] =
  OverloadTimeline(name="foo")
    generation 1:
      kind = "overload"
      funcs = [
        foo__ov1(self, x: int64) -> int64,          # order #1
        foo__ov2(self, x: float64) -> int64,        # order #2
      ]
```

匹配过程，以 `a.foo(1.0)` 为例：

```text
call = a.foo(1.0)
obj_type = A
arg_types = [float64]

1. TypeInferrer 识别 callee 是 HirAttr。
2. 根据 obj_type 找到 A.scope。
3. A.scope.lookup_timeline("foo", #call) 返回 foo timeline。
4. timeline.resolve(..., skip_self=True)：
   - 匹配时忽略第一个 self 参数。
   - foo__ov1: float64 不能赋给 int64，失败。
   - foo__ov2: float64 可以赋给 float64，匹配。
5. 返回 foo__ov2，并写入 expr.resolved_func。
```

当前实现尚未实现完整父类方法查找顺序；这里说明的是单 class scope 内的方法重载。

### import 后本地继续重载

```cy
# math.cy
@overload
def add(x: float64, y: float64) -> int64:
    return 1
```

```cy
# user.cy
from math import add

@overload
def add(x: int64, y: int64) -> int64:
    return 2

def main() -> int64:
    return add(1, 2) + add(1.0, 2.0)  # 3
```

源 module 内部状态：

```text
math.scope.overloads["add"] =
  OverloadTimeline(name="add")
    generation 1:
      kind = "overload"
      funcs = [
        math.add__ov1(x: float64, y: float64) -> int64,
      ]
```

`user.cy` import 后、定义本地 overload 前：

```text
user.scope.imports["add"] =
  ImportBinding(
    local_name = "add",
    source_timeline = math.scope.overloads["add"],
    source_module = math,
    source_name = "add",
  )

user.scope.overloads does not contain "add" yet.
```

处理 `@overload def add(x: int64, y: int64)` 时：

```text
1. add_definition_to_scope() 看到 decorators 包含 "overload"。
2. 调用 user.scope.get_or_materialize_for_definition("add")。
3. import binding 被 materialize：
   user.scope.overloads["add"] =
     clone of math final generation:
       funcs = [cloned math.add__ov1]
4. 当前本地 add overload 追加到同一个 overload generation。
```

最终 `user.scope` 状态：

```text
user.scope.overloads["add"] =
  OverloadTimeline(name="add", imported_from=math.add)
    generation 1:
      kind = "overload"
      funcs = [
        cloned math.add__ov1(x: float64, y: float64) -> int64,
        user.add__ov1(x: int64, y: int64) -> int64,
      ]
```

匹配过程：

```text
call = add(1, 2)
arg_types = [int64, int64]

1. lookup_timeline("add", #call) 返回 user.scope.overloads["add"]。
2. generation 1 顺序扫描：
   - cloned math.add__ov1: 若 int64 可赋给 float64，则匹配，selected = cloned math.add__ov1。
   - user.add__ov1: int64 可赋给 int64，匹配，selected = user.add__ov1。
3. 返回最后匹配的 user.add__ov1。

call = add(1.0, 2.0)
arg_types = [float64, float64]

1. lookup_timeline("add", #call) 返回同一条 user timeline。
2. generation 1 顺序扫描：
   - cloned math.add__ov1: float64 匹配，selected = cloned math.add__ov1。
   - user.add__ov1: float64 不能赋给 int64，失败。
3. 返回 cloned math.add__ov1。
```

关键点：本地 overload 扩展的是 `user.scope` 中的 import clone，不会修改 `math.scope`。

### 不同 importer 互不影响

```cy
# a.cy
from math import add

@overload
def add(x: str, y: str) -> str:
    return x + y
```

```cy
# b.cy
from math import add

@overload
def add(x: bool, y: bool) -> bool:
    return x and y
```

`a.cy` 中的 `str` overload 不会进入 `b.cy`；`b.cy` 中的 `bool` overload 也不会进入 `a.cy`。

内部状态：

```text
math.scope.overloads["add"] =
  OverloadTimeline(name="add")
    generation 1:
      funcs = [
        math.add__ov1(...)
      ]

a.scope.imports["add"] -> ImportBinding(source_timeline=math.scope.overloads["add"])
b.scope.imports["add"] -> ImportBinding(source_timeline=math.scope.overloads["add"])
```

处理 `a.cy` 的本地 `@overload add(str, str)`：

```text
a.scope.overloads["add"] =
  clone of math final generation
    generation 1:
      funcs = [
        cloned math.add__ov1(...),
        a.add__ov1(x: str, y: str) -> str,
      ]
```

处理 `b.cy` 的本地 `@overload add(bool, bool)`：

```text
b.scope.overloads["add"] =
  another clone of math final generation
    generation 1:
      funcs = [
        cloned math.add__ov1(...),
        b.add__ov1(x: bool, y: bool) -> bool,
      ]
```

匹配过程：

```text
a.cy 中 add("x", "y"):
1. lookup_timeline 从 a.scope 返回 a.scope.overloads["add"]。
2. 只扫描 a 的 funcs。
3. a.add__ov1(str, str) 匹配。
4. b.add__ov1 不存在于 a.scope timeline，因此不可能被选中。

b.cy 中 add(True, False):
1. lookup_timeline 从 b.scope 返回 b.scope.overloads["add"]。
2. 只扫描 b 的 funcs。
3. b.add__ov1(bool, bool) 匹配。
4. a.add__ov1 不存在于 b.scope timeline，因此不可能被选中。
```

关键点：两个 importer 的 `OverloadTimeline` 是不同对象；它们共享的只是源 module 的最终导出代作为 clone 来源。

## 总结

关键思想是：

```text
overload/overwrite 不是 module 全局集合。
它是 scope-local 的源码顺序时间线。
```

每个调用点使用自己的 `scope` 和 `call_order` 找到可见的重载时间线，然后在该时间线当前代内部使用规则：

```text
最后一个匹配的定义胜出
```

import 只是把外部 module 的最终导出代懒加载成当前 module scope 的本地副本。之后当前 module 可以继续重载或覆盖该名称，但这些变化只属于当前 module scope，不会污染源 module，也不会影响其他 importer。global/prelude scope 是所有 module 的共同父级，用来承载预装载的内建函数和类型。
