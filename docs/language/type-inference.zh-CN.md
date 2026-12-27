> **语言 / Language**: [English](type-inference.md) · **简体中文**

# Cy 类型推断机制学习笔记

Cy 的类型推断入口是 `TypeInferrer`，位于 `cyc/hir/semantic_analysis/type_inference.py`。

它运行在名称解析之后：

```text
parse source
  -> HirBuilder
  -> NameResolver
  -> TypeInferrer
  -> ConstEvaluator
  -> Monomorphizer
  -> NameResolver
  -> TypeInferrer
  -> MIR/LLVM
```

这份文档关注当前实现：它已经覆盖变量、表达式、函数、类、调用、容器、引用、协议、变体、控制流等大量语义，但它不是一个全局约束求解器。更准确地说，它是：

```text
HIR 树上的自底向上类型推断
+ 显式类型位置的 assignability 检查
+ 调用点的 overload/generic/varargs 实例化
+ 控制流上的 definite assignment 检查
```

也就是说，Cy 现在的类型推断偏“局部、结构化、编译器工程友好”，而不是 Hindley-Milner 那类全程序类型方程求解。

## 核心文件地图

`TypeInferrer` 本体很薄，真正逻辑被拆到多个 mixin 中。

```python
class TypeInferrer(
    BuiltinCallInferenceMixin,
    CallExpressionInferenceMixin,
    CallInferenceMixin,
    ClassAssignInferenceMixin,
    ClassInferenceMixin,
    ConstructorInferenceMixin,
    CrefTypeSupportMixin,
    ExceptionInferenceMixin,
    ExpressionFormInferenceMixin,
    ExpressionInferenceMixin,
    FlowInferenceMixin,
    FunctionInferenceMixin,
    LoopInferenceMixin,
    OperatorInferenceMixin,
    ProtocolInferenceMixin,
    StatementInferenceMixin,
    TupleTypeSupportMixin,
    VariantTypeSupportMixin,
    VariableInferenceMixin,
    TypeCheckSupportMixin,
):
```

可以按职责这样理解：

| 文件 | 主要职责 |
| --- | --- |
| `type_inference.py` | `TypeInferrer` 主入口、全局状态初始化、顶层声明遍历 |
| `type_checks.py` | `_resolve_type`、`_check_assignable`、类型别名/primitive/容器/引用/class interface/变体兼容检查 |
| `expressions.py` | `_infer_expr` 主表达式分发、literal、二元/一元运算 |
| `expression_forms.py` | attr/subscript/ref/cref/vref/new/list/dict/set/tuple 等具体表达式形式 |
| `statements.py` | return、assignment、if/while/for/try/match 等语句分发 |
| `variables.py` | 变量声明、初始化、重定义、class/function/type alias 绑定 |
| `function_context.py` | 函数体推断、参数/返回值状态管理、函数模板跳过逻辑 |
| `calls.py` | 函数调用解析、参数补全、参数 coercion |
| `call_expressions.py` | name call、method call、constructor call、type object call、`*args`/`**kwargs` 展开 |
| `call_resolution.py` | 从 overload set 里选择匹配函数 |
| `generic_calls.py` | 泛型、duck 参数、union 参数、`*args`、`**kwargs` 的单态化/专门化 |
| `classes.py` | 类字段类型、方法表、继承字段、`__init__` 字段收集 |
| `flow.py` | definite assignment、分支状态合并、`isinstance` narrowing |
| `loops.py` | `for` 目标变量类型推断，range/list/dict/set/tuple/protocol iterator |
| `builtin_calls.py` | `range`、`len`、`iter`、`enumerate`、`alloc`、`dealloc` 等 builtin 调用 |
| `protocol.py` | class interface/hard Protocol 满足性、closed interface surface、runtime `vref` 支持 |
| `variant.py` | `variant`/`union` 相关 boxing、member selection、narrowing |

## 总体状态

当前类型推断已经实现的核心能力包括：

- primitive 类型：`int8` 到 `uint64`、`float32/float64`、`bool`、`str`、`NoneType`。
- 字面量推断：整数默认 `int64`，浮点默认 `float64`，字符串 `str`，布尔 `bool`，`None` 为 `NoneType`。
- 显式变量类型检查：`let x: T = expr` 会检查 `expr` 是否可赋给 `T`。
- 无显式类型变量推断：`let x = expr` 使用 initializer 的 `resolved_type`。
- 函数返回类型推断：无显式返回类型时，可从 return value 推断。
- 函数调用类型推断：根据 callee、参数类型、overload set 选择目标函数。
- 方法调用：支持类方法、staticmethod、const receiver、继承方法查找。
- 构造调用：类名调用、type object 调用、类型别名构造。
- 容器类型：`list[T]`、`dict[K, V]`、`set[T]`、`tuple[...]`、`array[T, N]`。
- 引用类型：`ref[T]`、`cref[T]`、`vref[T]`、`uref`。
- class interface：`@interface` closed surface、hard `Protocol` requirement 检查、runtime `vref[Interface]`。
- union/variant：赋值兼容、boxing、`isinstance`/`match` narrowing。
- overload resolution：按参数类型选择函数候选。
- 泛型/模板函数：调用点生成单态化实例。
- `*args`、`**kwargs`：模板函数在调用点展开/专门化。
- definite assignment：变量使用前必须已赋值。
- 控制流合并：`if`/`while`/`match`/`try` 分支后合并 assigned/ref-delete 状态。

当前实现的风格是“显式类型优先，局部推断补足”。多数复杂推断发生在调用点，而不是先为整个程序建立一张大型约束图。

## `TypeInferrer.infer()` 主流程

入口函数大致做这些事：

```python
def infer(self, module: HirModule):
    reset internal state
    collect class/type alias/class-interface bindings
    resolve top-level type aliases
    infer each top-level declaration
    check hard Protocol/interface requirements
    cache runtime interface classes
    infer generated monomorphized function instances
    return module
```

更具体一点：

1. 清空本轮状态：
   - `_assigned`
   - `_deleted_refs`
   - `_mono_instances`
   - `_inferred_functions`
   - `_inferring_functions`
   - `_inferred_classes`
   - `_inferring_classes`
   - `_match_narrowing_stack`
2. 收集模块级类型环境：
   - `_classes`
   - `_type_aliases`
   - `_protocols`
3. 选择当前模块 grounding：
   - `_grounding = grounding_for_module(module.name)`
4. 把顶层变量视为已分配：
   - `_module_assigned`
   - `_assigned`
5. 先解析类型别名。
6. 遍历 `module.declarations`，调用 `_infer_decl()`。
7. 类推断完成后，检查 hard Protocol / interface requirement。
8. 推断过程中生成的单态化函数会放入 `_mono_instances`，最后逐个推断并追加进 `module.declarations`。

## 状态字段

`TypeInferrer` 不是纯函数，它会在遍历 HIR 时维护一组上下文状态。

常用状态：

| 字段 | 含义 |
| --- | --- |
| `_assigned` | 当前控制流下确定已赋值的变量名 |
| `_deleted_refs` | 当前控制流下确定已 delete 的 ref 变量 |
| `_module_assigned` | 模块级已赋值变量，用于进入函数体时初始化 `_assigned` |
| `_current_return_type` | 当前函数期望返回类型 |
| `_infer_current_return_type` | 当前函数是否需要从 return 推断返回类型 |
| `_current_class` | 当前正在推断的类 |
| `_current_function` | 当前正在推断的函数 |
| `_classes` | 当前模块可见类名到 `HirClass` 的映射 |
| `_type_aliases` | 当前模块可见类型别名映射 |
| `_protocols` | 当前模块可见的 legacy/internal protocol carrier 映射；新 surface 主要来自 class interface |
| `_grounding` | 当前模块可见的 primitive/builtin grounding |
| `_mono_instances` | 推断过程中生成的单态化函数 |
| `_match_narrowing_stack` | `isinstance`/`match` 分支里的临时类型收窄环境 |

这组状态解释了为什么 `TypeInferrer` 的实现不是简单 visitor：它还要模拟“当前控制流”和“当前函数/类上下文”。

## 类型解析：`_resolve_type`

`_resolve_type()` 位于 `type_checks.py`，它把 HIR 中的类型节点解析成更具体的形式。

常见处理：

- `HirUnresolvedType("int64")` -> `HirPrimitiveType(INT64)`
- `HirUnresolvedType("bool")` -> `HirPrimitiveType(BOOL)`
- class alias -> 原始 class 名字
- type alias -> 深拷贝目标类型并继续解析
- generic class type -> 生成或取得泛型类实例
- `ref[T]`、`cref[T]`、`list[T]`、`dict[K, V]`、`tuple[...]` 等递归解析内部类型
- `variant[...]` / `union[...]` 解析成员并 normalize

注意：很多地方会先调用 `_resolve_type()` 再比较或检查类型。这说明 HIR 中的类型可能长期保留“未解析名字”的形态，直到某个语义检查点才具体化。

## 类型兼容：`_check_assignable`

`_check_assignable(declared, inferred)` 是类型检查的核心。

它回答的问题是：

```text
一个 inferred 类型的表达式，能不能赋给 declared 类型的位置？
```

典型使用场景：

- 变量声明：`x: T = value`
- 赋值：`x = value`
- return：`return value`
- 函数调用参数：`f(value)`
- 容器元素写入：`list[i] = value`
- protocol/variant/ref/coercion 检查

它支持的主要规则：

- primitive 同类型可赋值。
- 整数之间允许赋值。
- 浮点之间允许赋值。
- `float64` 可接收部分整数类型。
- `None` 只能赋给 `NoneType` 或部分引用类类型。
- `ref[T]`、`cref[T]`、`vref[T]` 分别有自己的赋值规则。
- `list[T]`、`dict[K, V]`、`set[T]` 递归检查内部类型。
- 空容器的未知类型 `?` 可以在显式上下文中被接受。
- `tuple` 要求长度一致并逐元素兼容。
- `array[T, N]` 要求元素类型兼容，size 可为 `...` 或相等。
- `variant` 要求 inferred 是 declared 的一个成员，或两边 variant 成员完全对应。
- `union` 要求 inferred 能赋给其中一个成员。
- protocol 要求 class 满足 protocol。
- nominal class 类型要求同名或子类关系。

这个函数是 Cy 类型系统里最像“类型规则表”的地方。

## 表达式推断：`_infer_expr`

`_infer_expr(expr)` 位于 `expressions.py`，是表达式推断主分发。

它的模式是：

```text
先递归推断子表达式
再根据表达式形态给当前节点写入 expr.resolved_type
```

典型例子：

### 名字引用

`HirNameRef` 会读取名称解析阶段留下的 `resolved_def`：

- 指向变量：使用变量的 `resolved_type`。
- 指向函数：先确保函数已推断，再构造 `HirFuncType`。
- 指向类/protocol：构造 `HirTypeObjectType`。
- builtin call 名称可以先放过，留给 call 推断。
- 没找到定义则报 undefined name。

同时它会检查 definite assignment：

```text
变量名不在 _assigned 中 -> Variable used before assignment
```

### 字面量

字面量规则很直接：

```text
int   -> int64
float -> float64
str   -> str
bool  -> bool
none  -> NoneType
```

### 二元运算

`HirBinOp` 会先推断左右两边：

```python
self._infer_expr(expr.left)
self._infer_expr(expr.right)
expr.resolved_type = self._binop_type(expr)
```

`_binop_type()` 里包含：

- operator overload 优先。
- 比较和 membership 返回 `bool`。
- `and/or` 返回 `bool`。
- `ref + int64`、`ref - int64`、`ref - ref` 有专门规则。
- `str + str` 返回 `str`。
- `list[T] + list[T]` 返回 `list[T]`。
- primitive 运算查询 grounding 中的 magic method，例如 `__add__`、`__sub__`。

### 一元运算

一元 `not` 返回 `bool`。`+`、`-`、`~` 会映射到 primitive grounding 方法：

```text
+x -> __pos__
-x -> __neg__
~x -> __invert__
```

### 调用表达式

`HirCall` 交给 `_infer_call_expr()`，这是类型推断最复杂的分支之一，后面单独讲。

### attr/subscript/ref/container

这些不直接在 `expressions.py` 里展开，而是交给 `expression_forms.py`：

- `_infer_attr_expr`
- `_infer_subscript_expr`
- `_infer_ref_expr`
- `_infer_cref_expr`
- `_infer_vref_expr`
- `_infer_list_literal`
- `_infer_tuple_literal`
- `_infer_dict_literal`
- `_infer_set_literal`

这种拆法让 `_infer_expr` 保持为“分发表”，具体类型规则放到对应文件中。

## 变量声明推断

变量声明逻辑在 `variables.py`。

### 有 initializer，无显式类型

```cy
let x = 1
```

流程：

```text
infer initializer
x.resolved_type = initializer.resolved_type
mark x assigned
```

空容器例外：

```cy
let xs = []
```

会报错，因为空容器没有足够信息推断元素类型，需要显式类型：

```cy
let xs: list[int64] = []
```

### 有 initializer，有显式类型

```cy
let x: int64 = 1
```

流程：

```text
resolve declared type
infer initializer
根据 declared type 做必要 coercion
check_assignable(declared, initializer.resolved_type)
x.resolved_type = declared
```

容器 literal 在显式类型上下文中会走 storage 推断，例如 `list[int64]` 会把 `[]` 固定成 `list[int64]`。

### 无 initializer，有显式类型

```cy
let x: int64
```

流程：

```text
x.resolved_type = int64
```

但是否可使用仍受 `_assigned` 控制。类型存在不代表当前控制流已赋值。

### 重定义/重新绑定

如果名称解析阶段标记了 `_is_redefinition`，类型推断会走 `_infer_var_redefinition()`。

它会：

- 推断新 initializer。
- 如果原变量已有类型，检查新值可赋给原类型。
- 禁止重赋值 `const`。
- 禁止重赋值 `cref`。
- 保持变量最终类型与原目标一致。

## 函数推断

函数逻辑在 `function_context.py`。

### 模板函数会先跳过

如果函数包含下面特性，且当前还不是具体实例，`_infer_function()` 会先把它标成模板并返回：

- `*args`
- `**kwargs`
- union 参数模板
- duck 参数，也就是参数没有类型注解
- 泛型参数

这些函数通常要等调用点有具体参数后，再生成具体实例进行推断。

### 进入函数体时的状态

推断函数体前，`TypeInferrer` 会保存外层状态，然后设置函数内状态：

```text
_current_return_type
_infer_current_return_type
_assigned
_deleted_refs
_current_generic_params
_current_function
_current_class
_grounding
```

进入函数体时：

- `_assigned` 从 `_module_assigned` 开始。
- 函数参数会加入 `_assigned`。
- 捕获变量会加入 `_assigned`。
- 参数默认值会被推断并检查能否赋给参数类型。

函数体推断结束后，所有外层状态会恢复。这个设计避免嵌套函数、类方法、builtin 函数推断互相污染。

### 返回类型

如果函数显式写了返回类型：

```cy
def f() -> int64:
    return 1
```

`return` 会检查：

```text
check_assignable(int64, value.resolved_type)
```

如果函数没有显式返回类型：

```cy
def f():
    return 1
```

第一次非 `None` return 会设置 `_current_return_type`，函数结束后写回 `func.return_type`。

当前实现也禁止混用 bare return 和 value return：

```cy
def f():
    if cond:
        return
    return 1
```

这种会触发：

```text
Cannot mix bare return and value return in an inferred-return function
```

## 语句推断

语句主分发在 `statements.py`。

它覆盖：

- 变量声明
- 类型别名
- return
- 表达式语句
- 赋值
- del
- if
- match
- while
- for
- try
- raise
- nested function

赋值逻辑会区分目标形态：

- name assignment
- tuple destructuring
- attribute assignment
- call target assignment，也就是 ref dereference 类场景
- subscript assignment

赋值时通常都会做：

```text
infer value
infer/normalize target
check target writable
coerce value if needed
check_assignable(target_type, value_type)
mark target assigned
```

## 控制流与 definite assignment

`flow.py` 负责控制流状态。它维护两类集合：

```text
_assigned
_deleted_refs
```

### if 分支

`if` 会：

1. 推断条件表达式。
2. 保存进入 if 前的状态。
3. 分别推断 then/elif/else。
4. 对所有能 fallthrough 的分支取交集。

为什么是交集？

因为 if 结束后，只有每条可能路径都赋值过的变量，才能算“确定已赋值”。

### while

普通 `while` 结束后通常恢复进入循环前的状态，因为循环体可能一次也不执行。

如果条件是编译期常量 `True`，则会额外收集 break 出来的状态。

### isinstance narrowing

`if isinstance(x, T):` 会在 then 分支里向 `_match_narrowing_stack` 推入一层临时 narrowed type。

`_infer_expr()` 开头会先问：

```python
narrowed_type = self._match_narrowed_expr_type(expr)
```

如果当前表达式在 narrowing 环境中，就直接使用收窄后的类型。

条目靠结构化的键来匹配（`cyc/hir/match_narrowing.py`）。查找时把栈里的键和表达式逐部分比较，遇到不同就停，不为整个表达式构造键，所以一次查找的代价取决于键的长度，而不是表达式的大小。

### match narrowing

`match` 相关 narrowing 在 `match_flow.py`，机制类似：每个 case 建立自己的临时 narrowing 环境，case 结束后恢复。

## 函数调用推断

调用推断主要在 `call_expressions.py`、`calls.py`、`call_resolution.py`。

### `_infer_call_expr`

调用表达式先推断 callee 和参数：

```text
infer callee
infer positional args
infer keyword args
expand *args
expand **kwargs
```

然后按调用形态分派：

- type alias constructor
- nullary ref load：`ref_value()`
- class constructor
- type object constructor
- variant type object constructor
- builtin call
- attribute call：`obj.method(...)`
- name call：`f(...)`
- function value call

如果都无法解析，会报 unresolved call。

### name call

`_infer_name_call_expr()` 会看 `expr.callee.resolved_def`：

- `HirFunction`：普通函数调用。
- `HirClass`：构造函数调用。
- `HirVarDecl` 且是 function alias：函数值调用。
- `HirVarDecl` 且是 class alias/type object：构造调用。
- builtin 名称：交给 builtin 推断。

### method call

`_infer_class_method_call()` 会：

1. 从 receiver 类型找到 class。
2. 如果是 `cref` 或 readonly receiver，只允许 const method 或 staticmethod。
3. 查找 method overload set。
4. 根据参数类型选择 overload。
5. 对 varargs/kwargs/duck/union/generic 做单态化。
6. 参数补全和 coercion。
7. 写入：
   - `expr.resolved_func`
   - `expr.resolved_type`

### overload resolution

`call_resolution.py` 提供薄封装：

```python
resolve_call_overload(overloads, display_name, expr, ...)
```

它会提取：

```text
arg_types = [arg.resolved_type for arg in expr.args]
kwarg_types = {name: arg.resolved_type for kwargs}
```

然后调用 `Overloads.resolve(...)`。

`Overloads.resolve()` 的核心行为：

- 从候选函数里找能匹配参数类型的函数。
- 候选按反向顺序检查，因此后定义/后导入的 overload 在同等情况下更靠后参与决议。
- 如果有 specificity 比较，则选择更具体的候选。
- 找不到就报 `No overload ... matches call`。

## 泛型和调用点单态化

泛型相关逻辑在 `generic_calls.py`。

当前实现里，多类“模板函数”都会在调用点专门化：

- generic params
- duck params
- union params
- `*args`
- `**kwargs`

典型流程：

```text
发现函数仍是模板
  -> 从调用实参收集具体类型
  -> deepcopy 原函数
  -> 改名，例如 name__duck_... / name__va_...
  -> 替换参数类型或重写函数体
  -> 放入 _mono_instances 或 owner_class.members
  -> 对新实例运行 _infer_function()
```

这说明 Cy 当前的泛型不是运行时泛型，而是编译期生成具体函数实例。

## 类推断

类逻辑在 `classes.py`。

`_infer_class(cls)` 会：

1. 泛型类模板先跳过，等待实例化。
2. 解析 base types。
3. 推断 base class。
4. 检查多继承字段冲突。
5. 收集显式声明字段。
6. 推断 `__init__` overload，并从 `self.x = value` 收集字段类型。
7. 合并外部字段赋值记录。
8. 建立：
   - `cls._direct_field_types`
   - `cls._field_types`
   - `cls._method_defs`
   - `cls._associated_type_bindings`
9. 推断非 `__init__` 方法。

所以 class 字段类型的来源有两类：

- 类体中显式字段声明。
- `__init__` 中对 `self.field` 的赋值。

如果字段已经有类型，`__init__` 赋值要能赋给该类型。

## 容器和下标

容器推断分散在 `expression_forms.py`、`tuple_types.py` 和若干 helper 中。

当前大体规则：

- 非空 list literal 根据元素类型得到 `list[T]`。
- 空 list/dict/set 如果没有显式目标类型会报错。
- dict key 必须满足 hashable runtime type 检查。
- tuple 是定长异构类型：`tuple[T1, T2, ...]`。
- array 带元素类型和大小，大小可参与常量检查。
- `obj[index]` 根据 obj 类型推断：
  - `list[T]` -> `T`
  - `array[T, N]` -> `T`
  - `dict[K, V]` -> `V`
  - `tuple[...]` + int literal -> 对应位置类型
  - `ref[T]` -> `T`
  - sequence protocol -> `__getitem__` 返回值的 item type

对于下标赋值，会反过来检查写入值是否能赋给 item type。

## 引用类型

引用相关逻辑在 `refs.py` 和 `expression_forms.py`。

主要类型：

- `ref[T]`：可写引用。
- `cref[T]`：只读引用。
- `vref[T]`：虚引用，常用于 protocol/runtime dispatch。
- `uref`：unsafe/raw reference 相关场景。

典型规则：

- `ref(expr)` 要求 expr 是 addressable lvalue。
- `cref(expr)` 同样要求 lvalue，但得到只读引用。
- `cref[T]` 作为 rvalue 时可能被自动 load/coerce。
- 通过 `cref` 调用方法时，只允许 const method 或 staticmethod。
- `del` 当前只支持 `ref[class]` 和 `ref[array[T, N]]`。

## builtin 和 grounding

`TypeInferrer` 里有一个 `_grounding` 字段，来自：

```python
grounding_for_module(module.name)
```

它用于处理 primitive 和 builtin 的底层函数信息。

例如 primitive 运算不会完全靠 Python 代码硬编码返回类型，而是会查 grounding：

```text
int64.__add__(int64) -> int64
float64.__truncdiv__(...) -> ...
```

`builtin_calls.py` 处理语言层内置调用：

- `range`
- `len`
- `enumerate`
- `iter`
- `alloc`
- `dealloc`

这些调用通常不是普通用户函数调用，而是有特殊类型规则和 lowering metadata。

## class interface 和 runtime vref

interface/vref 逻辑主要在 `protocol.py`，文件名仍沿用早期实现命名；用户可见 surface 已迁移到 `class` + `@interface`，hard contract 使用 `class Interface(Protocol)`。

当前类型推断支持：

- class 是否满足 soft interface 或 hard Protocol requirement。
- `@interface` closed ABI 签名检查；普通函数/方法注解仍是约束语义。
- `vref[Interface]` 的 runtime 支持检查。
- interface method 调用的返回类型推断。
- soft interface 缺失 implementation 时的 trap slot；hard Protocol 缺失 implementation 时在 concrete actual 边界报错。

普通类型注解是类型约束：`x: Interface` 约束实参/值满足该 class interface，并不等价于 `vref[Interface]` storage。只有显式写 `vref[Interface]` 时，值才进入带 vtable 的动态边界。

## variant/union 与 narrowing

`variant.py` 和 `flow.py` 共同处理 variant/union。

核心行为：

- 赋值到 `variant[...]` 时，值可以被 box 成 variant member。
- `union` 更像约束/参数位置的多候选类型。
- `isinstance(x, T)` 可以在分支内把 variant 收窄成某一个 member。
- `match` case 也会建立临时 narrowed type。

这类 narrowing 不会永久改变变量声明的类型，只在当前控制流分支里通过 `_match_narrowing_stack` 生效。

## 错误风格

类型推断错误统一抛 `TypeInferError`，错误消息前缀是：

```text
Type error: ...
```

`load_semantic_hir()` 会捕获它并包装成：

```text
ModuleLoadError("Type error in <file>: ...")
```

常见错误包括：

- undefined name/function
- variable used before assignment
- cannot assign inferred type to declared type
- unsupported operator
- no overload matches call
- empty container initializer requires explicit type
- return type mismatch
- mixed bare return and value return
- ref/cref 写入违规
- tuple destructuring arity mismatch
- class field duplicate/conflict
- protocol not satisfied

## 一个例子：变量声明

```cy
let x: int64 = 1
let y = x + 2
```

大致流程：

```text
infer x initializer:
  literal 1 -> int64
  check_assignable(int64, int64)
  x.resolved_type = int64
  mark x assigned

infer y initializer:
  infer x -> read x.resolved_type = int64
  infer 2 -> int64
  infer x + 2:
    primitive __add__(int64, int64) -> int64
  y.resolved_type = int64
  mark y assigned
```

## 一个例子：函数调用

```cy
@overload
def pick(x: int64) -> int64:
    return x + 1

@overload
def pick(x: bool) -> int64:
    return 10

let a = pick(3)
```

大致流程：

```text
NameResolver:
  pick 绑定到 overload set

TypeInferrer:
  infer literal 3 -> int64
  resolve overload pick(int64)
  selected = pick__ov1
  infer selected function if needed
  complete/coerce args
  call.resolved_func = selected
  call.resolved_type = int64
  a.resolved_type = int64
```

## 一个例子：函数返回类型推断

```cy
def score(value: int64):
    return value + 1
```

流程：

```text
func.return_type is None
_infer_current_return_type = True
param value assigned, type int64
infer value + 1 -> int64
first value return sets _current_return_type = int64
function end writes func.return_type = int64
```

递归调用处应读取函数或方法当前有效的返回类型；若普通函数体仍在推断，已声明的返回约束必须可供调用方使用，不能把暂时缺失的推断结果当成 `NoneType`。

没有显式返回约束时，混合无值或 `None` 返回与其他值返回会报错。有显式返回约束时，`return None` 是带值返回，应交给目标类型的赋值与存储规则检查：可空 `ref[T]` 可接受它，`cref[T]` 和非空 primitive 不可接受；裸 `return` 仍按无值返回单独检查。

## 一个例子：if 后变量是否已赋值

```cy
let x: int64

if cond:
    x = 1
else:
    x = 2

print(x)
```

推断时：

```text
进入 if 前 x 不在 _assigned
then 分支结束: x 在 _assigned
else 分支结束: x 在 _assigned
if 后取交集: x 仍在 _assigned
print(x) 可以通过
```

如果没有 else：

```cy
if cond:
    x = 1
print(x)
```

if 后存在一条路径没有给 x 赋值，因此 x 不会进入交集，后续使用会报 `Variable used before assignment`。

## 当前实现的取舍

### 优点

- 结构清晰：每类 HIR 节点都有相对明确的推断入口。
- 与名称解析配合紧密：调用、字段、import、overload 都基于 `resolved_def` 和 scope。
- 易于支持编译期单态化：泛型/duck/varargs/kwargs 都能在调用点生成具体函数。
- 对后端友好：推断结果直接写回 HIR 节点，MIR lowering 可以直接读取 `resolved_type`、`resolved_func`、metadata。
- 控制流检查实用：definite assignment 和 narrowing 已经能覆盖很多真实代码。

### 代价

- 不是全局约束求解，所以跨语句、跨函数的“反向推断”能力有限。
- 复杂逻辑分散在多个 mixin，阅读时需要沿调用链跳文件。
- 很多推断会修改 HIR 本身，例如 coercion、boxing、参数补全、单态化实例追加。
- 模板函数需要调用点触发实例化，单看函数定义本身未必能看到最终类型。
- 类型规则、lowering metadata 和 runtime ABI 有时耦合，例如 builtin、exception、ref/vref、container protocol。

## 推荐阅读顺序

如果你想系统读源码，建议按这个顺序：

1. `cyc/hir/semantic_analysis/type_inference.py`
   - 看 `TypeInferrer` 组合了哪些 mixin。
   - 看 `infer()` 如何初始化状态并遍历 declarations。
2. `cyc/hir/semantic_analysis/type_checks.py`
   - 先吃透 `_resolve_type()` 和 `_check_assignable()`。
3. `cyc/hir/semantic_analysis/expressions.py`
   - 看 `_infer_expr()` 主分发。
4. `cyc/hir/semantic_analysis/variables.py`
   - 看变量声明如何从 initializer 得到类型。
5. `cyc/hir/semantic_analysis/function_context.py`
   - 看函数体状态如何进入/恢复，返回类型如何推断。
6. `cyc/hir/semantic_analysis/statements.py`
   - 看 return、assignment、if/for/try/match 如何接入。
7. `cyc/hir/semantic_analysis/call_expressions.py`
   - 看调用表达式如何分类。
8. `cyc/hir/semantic_analysis/calls.py` 和 `call_resolution.py`
   - 看 overload、参数补全和 coercion。
9. `cyc/hir/semantic_analysis/generic_calls.py`
   - 看泛型和模板函数如何单态化。
10. `cyc/hir/semantic_analysis/classes.py`
    - 看 class field/method metadata 如何建立。
11. `cyc/hir/semantic_analysis/flow.py`
    - 看 definite assignment 和 narrowing。

这条路径基本覆盖了 Cy 当前类型推断的骨架和多数“为什么这里能知道类型”的答案。

## 一句话总结

Cy 当前的类型推断机制是一个工程化的 HIR 语义 pass：它在名称解析之后，自底向上为表达式和声明写入 `resolved_type`，在显式类型边界做 assignability 检查，在调用点完成 overload 选择和模板实例化，并用控制流状态保证变量使用、引用删除、narrowing 等语义是可验证的。
