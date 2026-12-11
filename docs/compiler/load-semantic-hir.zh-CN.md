> **语言 / Language**: [English](load-semantic-hir.md) · **简体中文**

# `load_semantic_hir` 学习笔记

`load_semantic_hir` 位于 `cyc/hir/modules.py`。它是 Cy 编译器里把一个 `.cy` 源文件加载成“语义完整 HIR”的入口函数。

它做的事情不只是解析当前文件，而是把下面这些步骤串成一个完整阶段：

- 解析源码，构建初始 HIR。
- 注入当前可用的 builtin 声明。
- 注入入口相关声明，例如 `__name__` 和 lambda 辅助函数。
- 预声明当前模块的签名作用域，让 import 循环和函数重载有可见的符号表基础。
- 递归加载 import 依赖，并把 import 解析成 HIR 里的实际绑定。
- 运行名称解析、类型推断、常量求值。
- 检查全局变量初始化循环。
- 追加被 import 函数间接依赖的类和函数声明，保证后续 lowering/codegen 能看到完整依赖。

源码入口：

```python
def load_semantic_hir(
    filepath: str,
    *,
    search_paths: list[str] | None = None,
    compiled: dict | None = None,
    include_entry_declarations: bool = True,
    module_name_override: str | None = None,
) -> HirModule:
```

## 整体位置

从完整编译流程看，`load_semantic_hir` 是从源码进入 HIR 语义阶段的主入口。

```text
compile_file(filepath)
  -> load_semantic_hir(filepath)
       -> parse source
       -> HirBuilder
       -> inject builtins/imports
       -> NameResolver
       -> TypeInferrer
       -> ConstEvaluator
       -> append import dependencies
  -> post-inference HIR passes
  -> MirLowerer
  -> LLVMCodeGen
```

也就是说，`load_semantic_hir` 返回的不是“刚从语法树翻译出来的 HIR”，而是已经完成名字解析、类型推断和 import 展开的 HIR module。

## 参数含义

`filepath`

要加载的 `.cy` 文件路径。函数内部会转成绝对路径参与缓存 key。

`search_paths`

import 搜索路径。默认是当前文件所在目录和当前工作目录：

```python
[os.path.dirname(os.path.abspath(filepath)), "."]
```

后续 `find_module()` 会在这些路径以及 `builtins/` 目录里查找模块。

`compiled`

编译过程共享缓存。这个 dict 同时缓存 HIR 和 LLVM IR 等结果。`load_semantic_hir` 使用的 key 形如：

```text
hir:{abs_path}:{include_entry_declarations}:{module_name}
```

这里把 `include_entry_declarations` 和 `module_name` 放进 key 是必要的，因为同一个文件作为入口模块和作为 import 模块时，语义上不完全一样。

`include_entry_declarations`

表示当前模块是否按“程序入口模块”处理。

- `True`：入口模块，注入 `__name__ = "__main__"`。
- `False`：被 import 的模块，注入 `__name__ = module_name`。

import 递归加载时会传 `False`，避免被 import 模块表现得像主程序。

`module_name_override`

覆盖模块名。普通入口文件默认用文件名去掉 `.cy`；import 模块则使用 import 语句里的模块名，例如 `pkg.math`。

## 主流程

函数主体可以理解成下面的顺序：

```text
1. 初始化 compiled/search_paths
2. 计算 abs_path、module_name、cache_key
3. 如果缓存命中，直接返回 HirModule
4. parse + HirBuilder 生成初始 HirModule
5. 给模块声明打 origin/order 标签
6. 注入 builtin
7. 注入 __name__ 和 lambda 声明
8. 预声明签名作用域
9. 先把当前 HirModule 放入缓存，并标记 _loading=True
10. 解析并递归加载 imports
11. NameResolver
12. TypeInferrer
13. ConstEvaluator
14. 检查全局初始化循环
15. 追加 import 间接依赖声明
16. 标记 _loading=False，更新缓存，返回 HirModule
```

对应源码中的关键片段是：

```python
hir_module, builder = _build_hir(filepath, module_name)
_tag_module_origin(hir_module)
...
inject_builtins(hir_module)

runtime_name = "__main__" if include_entry_declarations else module_name
_inject_entry_declarations(hir_module, module_name, runtime_name, builder)

_predeclare_signature_scope(hir_module)
compiled[cache_key] = hir_module
hir_module._loading = True

_resolve_imports(hir_module, search_paths, compiled)
hir_module = NameResolver().resolve(hir_module)
hir_module = TypeInferrer().infer(hir_module)
hir_module = ConstEvaluator().evaluate(hir_module)
_check_global_initialization_cycles(hir_module)
append_resolved_import_dependencies(hir_module)

hir_module._loading = False
compiled[cache_key] = hir_module
return hir_module
```

## 阶段拆解

### 1. `_build_hir`

`_build_hir()` 读取源码，调用 `parse()` 得到 ANTLR CST，然后用 `HirBuilder` 把 CST 转成 HIR。

这一阶段主要是结构转换，还不是完整语义分析。

例如：

- 函数、类、变量、类型别名会变成 HIR declaration。
- import 会变成 `HirImport`。
- `HirBuilder.visitModule()` 会校验模块顶层声明顺序：如果存在 `main()`，全文件最多定义一个且必须位于最末尾。
- 类型名、变量名、函数调用等很多东西还没有完成最终绑定。

如果 parse 或 builder 阶段失败，会被包装成：

```text
ModuleLoadError("Parse error in ...")
```

### 2. `_tag_module_origin`

这个 helper 给当前模块的顶层声明打上来源信息：

- `_origin_module_name`
- `_module_order`
- 类成员还会有 `_class_member_order`

这些信息后面会用于 import 依赖、全局初始化、代码生成命名等场景。它的核心作用是保留“这个声明原本属于哪个模块、在模块里是什么顺序”。

### 3. builtin 注入

普通用户模块会调用 `inject_builtins(hir_module)`。

当前实现中，`compile_builtins()` 会预编译 `builtins/` 下支持的 builtin 文件，并缓存到 `BUILTINS_HIR`。`inject_builtins()` 再把需要默认可见的 builtin 深拷贝到当前模块最前面。

当前默认注入逻辑只把 `print` 模块里的声明注入进来：

```python
for name, decls in BUILTINS_HIR.items():
    if name != "print":
        continue
```

这里使用 `copy.deepcopy()` 很重要：builtin 声明会进入多个用户模块，每个模块都应拥有自己的 HIR 节点，避免后续语义分析阶段在同一个节点上互相污染。

如果正在加载的文件本身位于 `builtins/` 目录，函数不会把 builtin 注入给 builtin 自己，而是触发 `compile_builtins()`。

### 4. `_inject_entry_declarations`

这个阶段会额外注入：

- 全局变量 `__name__`
- builder 收集到的 lambda 辅助函数

`__name__` 的值由 `include_entry_declarations` 决定：

```python
runtime_name = "__main__" if include_entry_declarations else module_name
```

因此：

- 入口文件里的 `__name__` 是 `"__main__"`。
- 被 import 的模块里的 `__name__` 是它自己的模块名。

这让 Cy 能表达类似“当前模块是不是入口模块”的语义，同时避免 import 模块被误当作主程序。

### 5. `_predeclare_signature_scope`

这是 `load_semantic_hir` 里最容易被忽略、但很关键的一步。

它会在完整 `NameResolver` 运行前，先给模块创建一个初步作用域：

```python
scope = HirScope(parent=None)
hir_module.scope = scope
```

然后把当前模块的顶层声明预先放进去：

- 函数进入 `scope.symbols`，并进入 overload 集合。
- 类进入 `scope.symbols`，类方法也会在类作用域里预注册。
- 类型别名进入 `scope.symbols`。
- 全局变量进入 `scope.symbols`。

它还会先调用：

```python
resolver._prepare_overload_metadata(hir_module)
```

这一步会处理重复函数名和 `@overload` 函数的内部命名，例如把同一个源码名下的多个候选改成 `name__ov1`、`name__ov2` 之类，同时保留 `source_name` 作为源码层面的名字。

为什么要在 import 前预声明？

因为 import 可能形成递归关系。假设 `a.cy` import `b.cy`，`b.cy` 又 import `a.cy`。当 `b` 需要引用 `a` 的导出符号时，`a` 还没有完整解析完，但至少应该已经有一份“签名级别”的作用域可供 import 选择和 overload 绑定使用。

### 6. 先缓存并标记 `_loading`

这两行是整个 import 递归机制的核心：

```python
compiled[cache_key] = hir_module
hir_module._loading = True
```

它们发生在 `_resolve_imports()` 之前。

这样做有两个目的：

1. 如果 import 图里再次请求同一个模块，可以直接拿到当前正在构建的 `HirModule`，而不是无限递归。
2. 后续可以通过 `_loading` 判断某个全局初始化是否依赖正在加载的模块，从而发现初始化循环。

需要注意：这个时候缓存里的模块还不是最终完成版。它已经有初始 HIR 和预声明 scope，但还没有完成 import 展开、名称解析、类型推断和常量求值。

### 7. `_resolve_imports`

`_resolve_imports()` 会遍历当前模块的 `hir_module.imports`。

对每个 `HirImport`：

1. 用 `find_module()` 找到实际文件。
2. 递归调用 `load_semantic_hir()` 加载被 import 模块。
3. 用 `select_imports()` 根据 import 形式和装饰器选择导入内容。
4. 把解析结果挂回 import 节点：
   - `_resolved_modules`
   - `_resolved_imports`
5. 从 `hir_module.imports` 移除这个 import。
6. 对 namespace import，把模块对象插入当前模块的 declarations/body。

递归加载时有两个重要参数：

```python
include_entry_declarations=False
module_name_override=imp.module
```

这意味着被 import 模块：

- 不作为入口模块。
- 模块名使用 import 路径，而不是简单文件名。

### 8. `find_module`

`find_module(name, search_paths)` 支持几种查找方式。

对于 `import foo`：

```text
foo.cy
foo/__init__.cy
```

对于 `import pkg.foo`：

```text
pkg.foo.cy
pkg/foo.cy
pkg/foo/__init__.cy
```

搜索路径包括调用方传入的 `search_paths`，以及项目的 `builtins/` 目录。

这也是为什么 builtin 模块可以通过 import 路径被找到。

### 9. `select_imports`

`select_imports()` 位于 `cyc/hir/module_imports.py`。它不负责找文件，而是负责把一个已经加载好的 `HirModule` 按 import 语义选成当前模块可见的绑定。

它处理三类 import：

`import module`

生成 namespace import。当前模块得到一个 `HirModule` 形式的 namespace 符号。

`from module import name`

查找被导入模块的导出声明，生成 `HirResolvedImport`：

```python
HirResolvedImport(local_name, imported_module, source_name, mode)
```

`from module import *`

遍历导入模块的所有 public export。

这里还处理 import 装饰器，例如：

```cy
@overload
from other import choose
```

`@overload` 会让 import 的 binding mode 变成 `"append"`，普通 import 则是 `"replace"`。此外，当前 `@overload import` 要求导入目标是函数，并且不允许 namespace import。

### 10. `NameResolver`

import 解析完成后，`load_semantic_hir` 才运行完整的 `NameResolver().resolve(hir_module)`。

这个阶段会做更完整的绑定工作，包括：

- 构建模块、类、函数、块级作用域。
- 把 import 解析结果注册到当前模块 scope。
- 把 `HirNameRef` 绑定到实际定义。
- 处理函数重载/重写的最终可见集合。
- 解析类型名、类名、全局变量、函数调用等语义引用。

import 绑定进入作用域的关键逻辑在 `name_resolution_bindings.py`：

- namespace import 会把 `HirModule` 放入当前作用域。
- `from module import name` 会根据 `HirResolvedImport.mode` 走 replace 或 append。
- 函数 import 会生成延迟 materialize 的 import binding，真正 lookup overload 时再 clone/export overload set。

这个设计让“普通 import 覆盖当前可见函数集”和“`@overload import` 追加候选”走同一套 binding 机制。

### 11. `TypeInferrer`

名称解析之后，`TypeInferrer().infer(hir_module)` 进行类型推断。

这一步依赖名称解析结果。例如函数调用必须先知道 callee 可能对应哪个函数或 overload set，才能根据参数类型决定具体候选和返回类型。

失败时会包装成：

```text
ModuleLoadError("Type error in ...")
```

### 12. `ConstEvaluator`

类型推断之后，`ConstEvaluator().evaluate(hir_module)` 会计算编译期常量。

当前 `load_semantic_hir` 在这里先做一次常量求值。后面的 `compile_file()` 里还有 `_run_post_inference_hir_passes()`，会在单态化等 pass 后再跑一轮相关语义处理。

### 13. `_check_global_initialization_cycles`

这一步检查当前模块的全局变量初始化表达式是否引用了仍处于 `_loading=True` 的模块。

它会跳过：

- builtin 声明。
- imported 声明。
- imported dependency 声明。
- 没有 initializer 的全局变量。

如果发现类似“全局变量初始化依赖一个还在加载中的模块”，会报：

```text
Initialization cycle: global variable x depends on module m while it is still loading
```

这个检查比普通 import 循环更具体。import 循环本身不一定错误，但“加载阶段需要求值的全局初始化循环”会导致语义不清或运行顺序不可定义，因此要拒绝。

### 14. `append_resolved_import_dependencies`

import 一个函数时，当前模块表面上只导入了这个函数，但这个函数体内部可能还依赖：

- 它所在模块里的其他函数。
- 它使用的类。
- 它引用的全局变量 initializer。
- 类型注解里出现的类。

`append_resolved_import_dependencies()` 会从已经解析过的调用和类型引用出发，把这些间接依赖补进当前模块 declarations。

这一步对后续 MIR lowering 和 LLVM codegen 很重要：后端通常需要在当前 module 的声明列表里看到所有会被生成代码引用的函数和类。

它补进来的声明会带 `_imported_dependency=True`，便于后续阶段区分这些声明不是用户在当前模块里直接写的声明。

## import 加载模型

可以把 import 加载理解成下面这张图：

```mermaid
flowchart TD
    A["load_semantic_hir(a.cy, entry=True)"] --> B["build a initial HIR"]
    B --> C["predeclare a.scope"]
    C --> D["cache a; a._loading=True"]
    D --> E["resolve imports of a"]
    E --> F["load_semantic_hir(b.cy, entry=False)"]
    F --> G["build/predeclare/cache b"]
    G --> H["resolve imports of b"]
    H --> I{"b imports a again?"}
    I -->|yes| J["return cached a partial HIR"]
    I -->|no| K["finish b semantic passes"]
    J --> K
    K --> L["select imports from b into a"]
    L --> M["finish a semantic passes"]
    M --> N["a._loading=False"]
```

这个模型里，“缓存半成品 HIR”不是 bug，而是有意设计。

关键前提是：半成品 HIR 至少已经完成了签名级预声明，所以其他模块可以看见它导出的函数、类、类型别名和全局名字。

## 入口模块和被 import 模块的差异

同一个文件作为入口模块和作为 import 模块时，最大的差异是 `include_entry_declarations`。

入口模块：

```python
load_semantic_hir(path, include_entry_declarations=True)
```

会得到：

```cy
__name__ = "__main__"
```

被 import 模块：

```python
load_semantic_hir(path, include_entry_declarations=False, module_name_override=imp.module)
```

会得到：

```cy
__name__ = "module_name"
```

另外，`module_imports.is_exportable_decl()` 会排除 imported entry point，也就是不会把被 import 模块的 `main` 当作普通 public symbol 导出。这保证了 import 一个模块不会顺便导入并执行它的入口函数。

## 与函数重载/重写的关系

`load_semantic_hir` 本身不直接做 overload resolution，但它为 overload 机制准备了几个关键条件。

第一，`_predeclare_signature_scope()` 会提前调用 `_prepare_overload_metadata()`，把同名函数的内部名字 mangle，同时保留源码名 `source_name`。

第二，函数声明和 import 声明都被统一成 binding operation：

```text
def name                      -> replace
@overload def name            -> append
from mod import name          -> replace
@overload from mod import name -> append
```

第三，import 在 `_resolve_imports()` 阶段会变成 `HirResolvedImport`，其中的 `mode` 已经是 `"replace"` 或 `"append"`。后续 `NameResolver` 注册 import binding 时，就可以按同一套规则处理本地函数和导入函数。

所以，`load_semantic_hir` 是 overload 机制的装配点：它让“模块级导入顺序、装饰器语义、函数声明顺序、作用域绑定”进入同一个语义 HIR。

## 错误处理

`load_semantic_hir` 对外主要抛出 `ModuleLoadError`。

几类错误会被包装：

- parse/build HIR 错误：`Parse error in ...`
- import 找不到：`Import module not found: ...`
- import 选择错误：例如导入不存在的 public symbol，或 `@overload import` 导入非函数。
- 名称解析错误：`Name resolution error in ...`
- 类型推断错误：`Type error in ...`
- 常量求值错误：`Const eval error in ...`
- 全局初始化循环：`Initialization cycle: ...`

名称解析、类型推断、常量求值失败时，函数会先从 `compiled` 里移除当前 cache key：

```python
compiled.pop(cache_key, None)
```

这样可以避免失败的半成品模块留在缓存里，被后续编译错误复用。

## 读代码时的建议顺序

如果你正在顺着 `load_semantic_hir` 学编译器实现，建议按下面顺序读：

1. `cyc/hir/modules.py`
   - `load_semantic_hir`
   - `_build_hir`
   - `_predeclare_signature_scope`
   - `_resolve_imports`
2. `cyc/hir/builder.py`
   - `HirBuilder.visitModule`
   - `visitImport_stmt`
   - `_visit_import_like`
3. `cyc/hir/module_imports.py`
   - `select_imports`
   - `iter_exported_decls`
   - `insert_imported_modules`
4. `cyc/hir/semantic_analysis/name_resolution_bindings.py`
   - `_declare_top_level`
   - `_register_import_binding`
   - `_register_function_binding`
5. `cyc/hir/overloader.py`
   - `ScopeBinding`
   - `apply_binding_to_scope`
   - `lookup_overloads`
6. `cyc/hir/module_dependencies.py`
   - `append_resolved_import_dependencies`
   - `loading_module_refs`

这条路径基本覆盖了“一个文件如何变成语义 HIR、import 如何递归展开、函数重载如何进入作用域、间接依赖如何补齐”这几个核心问题。

## 一个简化例子

假设有：

```cy
# math_utils.cy
def twice(x: int64) -> int64:
    return x * 2
```

```cy
# main.cy
from math_utils import twice

def main() -> int64:
    return twice(21)
```

加载 `main.cy` 时大致发生：

1. `main.cy` 被 parse 成 HIR，`from math_utils import twice` 是一个 `HirImport`。
2. 注入 `print` builtin 和 `__name__ = "__main__"`。
3. 预声明 `main.cy` 自己的函数和变量。
4. `main.cy` 放进 `compiled`，标记 `_loading=True`。
5. `_resolve_imports()` 找到 `math_utils.cy`。
6. 递归加载 `math_utils.cy`，但它的 `include_entry_declarations=False`，所以它的 `__name__` 是 `"math_utils"`。
7. `select_imports()` 在 `math_utils` 的导出声明里找到 `twice`，生成 `HirResolvedImport(local_name="twice", source_name="twice", mode="replace")`。
8. `NameResolver` 把 `twice` 注册进 `main` 的模块作用域。
9. `TypeInferrer` 解析 `twice(21)`，确认参数和返回类型。
10. `append_resolved_import_dependencies()` 确保 `twice` 及其间接依赖在后续 codegen 可见。
11. `main.cy` 标记 `_loading=False`，返回完整语义 HIR。

## 需要记住的核心判断

`load_semantic_hir` 的设计重点是：Cy 的模块不是简单文本拼接，也不是 Python 式 import 时直接执行顶层代码。它更接近“递归加载模块声明，建立语义作用域，再生成当前编译单元需要的完整 HIR”。

因此，这个函数最核心的三个机制是：

- **预声明 scope**：让 import 循环和 overload 在语义上可处理。
- **缓存半成品模块**：避免递归 import 无限展开，并支持循环依赖检测。
- **导入后补依赖**：保证只显式 import 一个符号时，它背后的函数/类依赖也能进入后端。
