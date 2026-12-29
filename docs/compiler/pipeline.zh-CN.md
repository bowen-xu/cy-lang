> **语言 / Language**: [English](pipeline.md) · **简体中文**

下面是当前最值得读和改的代码路径，按编译流水线梳理。完整学习顺序
见 [`code-reading-order.zh-CN.md`](code-reading-order.zh-CN.md)；关于 `.cylib` 库产物、`.cyd` 增量动态缓存与 `stdlib/std.cylib` 解耦设计见 [`cylib-and-stdlib.zh-CN.md`](cylib-and-stdlib.zh-CN.md)；本文更适合作为流水线速查。

**总入口**
- `cyc/main.py` 与 `cyc/main_options.py`：CLI 子命令（`run`、`build`、`ir`、`inspect`、`lljit-status`、`cache`）及公共参数（`-O0`..`-O3`、`-g`、`--typeflow-return-gate`、`--cylib-dynamic MODULE`、`--no-std`、`--force-build`）
- `cyc/cylib/cli.py` 与 `cyc/cylib/link_plan.py`：`build --emit cylib [--cylib-linkage static|dynamic]`、`inspect [--json | --emit-cyi | --check-cyi]` 以及 `.cylib` / `.cyd` 链接计划
- `cyc/compiler.py`：`compile_file(filepath)` 与 `compile_file_with_debug_manifest(filepath)`
- `cyc/support.py` 与 `cyc/jit_backend.py`：`link_support_into_module(main_ir)` 与 `execute_linked_ir(ir_str, module_name)`（ORC LLJIT）
- `cyc/support_artifacts.py` 与 `cyc/build_backend.py`：进程内原生目标文件生成与链接（`executable`、`object`、`static-archive`、`shared-library`、`cylib`）
- `cyc/compilation_inputs.py` 与 `cyc/cache/`（配合 `cyc/main_cache.py`）：输入消费报告与目标级构建驱动；构建戳仍然匹配时，`cy build` / `cy run` 跳过该目标（见 [`caching.zh-CN.md`](caching.zh-CN.md)）

核心流程：

```text
python -m cyc.main run [--cylib-dynamic MODULE] [--no-std] examples/arith.cy
  -> cyc.main.run_file()
  -> discover_cylib_link_plan()
  -> compile_file()
     -> load_semantic_hir()
        -> parse() -> HirBuilder
        -> inject_std_prelude() (stdlib/std.cylib) + inject_builtin_declarations() + imports
        -> NameResolver -> TypeInferrer -> ConstEvaluator
     -> Monomorphizer -> NameResolver -> TypeInferrer
     -> MirLowerer（传入 --cylib-dynamic 时在 forced_dynamic_session 内执行）
     -> LLVMCodeGen -> optimize_ir()
  -> link_support_into_module()（std.cylib provider IR + interface ABI + lljit.link_ir_modules()）
  -> CylibLinkPlan.bind_jit_lifecycle() + load_dynamic_images()（动态 .cylib / .cyd）
  -> execute_linked_ir()（lljit 原生 ORC LLJIT + 零成本 EH）
```

库打包与检查常用 CLI：

```bash
./cy build --emit cylib [--cylib-linkage static|dynamic] [--cylib-dynamic MODULE] [--no-std] foo.cy [-o foo.cylib]
./cy inspect foo.cylib [--json]
./cy inspect --emit-cyi foo.cylib [-o out.cyi]
./cy inspect --check-cyi foo.cyi foo.cylib
```

**前端**
- `cyc/grammar/definition/Cy.g4`
- `cyc/grammar/definition/CyLexerBase.py`
- `cyc/grammar/antlr/*`
- `cyc/grammar/lexer.py`
- `cyc/hir/builder.py`
- `cyc/hir/nodes.py`

你主要读：

- `Cy.g4`：语法定义，`expr`、`arith`、`term`、`unary`、`literal` 都在这里。
- `cyc/grammar/lexer.py`：把源码 parse 成 ANTLR CST。
- `HirBuilder`：ANTLR CST 到 HIR。
- `HirBinOp` / `HirUnaryOp` / `HirCall` / `HirLiteral`：HIR 表达式节点。

刚改过的负 literal 折叠在：

```python
cyc/hir/builder.py
def visitUnary(...)
```

现在 `-16` 会折成 `HirLiteral(value=-16, kind='int')`，而不是 `HirUnaryOp('-', 16)`。

**HIR 语义分析**
- `cyc/hir/modules.py` 与 `cyc/hir/std_prelude.py`（从 `stdlib/std.cylib` 加载 prelude 与 `.cylib` 导入模板物化）
- `cyc/hir/semantic_analysis/__init__.py`
- `cyc/hir/semantic_analysis/monomorphize.py`
- `cyc/hir/semantic_analysis/ptr_generic_intrinsics.py` 与 `ptr_intrinsic_calls.py`
- `cyc/hir/semantic_analysis/protocol_sequence_iterators.py`
- `cyc/hir/const_eval.py`
- `cyc/hir/type_identity.py`
- `cyc/hir/exception_effects.py`
- `cyc/hir/symbol_identity.py`

重点读：

```python
NameResolver
TypeInferrer
TypeInferrer._infer_expr()
TypeInferrer._binop_type()
TypeInferrer._primitive_method_target()
TypeInferrer._grounded_call_type()
```

四则运算 primitive 类型推导现在在：

```python
TypeInferrer._binop_type()
```

逻辑是：

```text
HirBinOp('+', left, right)
  -> infer left/right type
  -> 如果是 primitive + primitive
  -> op 转成 magic function name
  -> 查 GroundingSpace.primitive_method_function(...)
  -> 用 GroundedFunction.return_type 作为表达式类型
```

op 到 magic function 映射：

```python
'+': '__add__'
'-': '__sub__'
'*': '__mul__'
'//': '__truncdiv__'
'/': '__div__'
```

post-inference 不再包含针对 Fibonacci 源码形态的 HIR rewrite。相邻 base case
直接交给 LLVM O1/O2/O3；`tests/unit/test_fibonacci_backend_optimization.py` 保证三个 gate
级别都形成无符号 `n < 2` hot path，避免把 benchmark 形态写进语言前端。

跨阶段契约集中在三个模型：`CanonicalTypeKey` 提供 semantic/storage ABI identity，
`ExceptionEffectSummary` 统一描述 unwind、cleanup、payload 与动态调用 effect，
`FunctionSymbolIdentity` 显式传播 source/owner/origin/instance/capability。MIR 与 codegen
消费这些 metadata，不从 `repr(type)` 或最终 mangled spelling 反推语义。

按类型记忆的表以同一模块里的 `structural_type_key()` 为键：它生成普通的元组，结构相等的类型键也相等。遍历能依赖的只有这一点，因为类型节点不可哈希，而同一个类型通常对应多个相等的对象（每个泛型实例都持有其类型实参的副本）。根模块经 import 可达的模块集合在类型推导开始前就已解析完；`TypeInferenceModuleSession.reachable_modules` 每趟推导只收集一次，因为每次 class 推导都要在其中查找 origin module，模块准备阶段又要对每一对 class 发问。

**Print**
- `builtins/print.cy`
- `cyc/hir/modules.py` 与 `cyc/hir/module_load_setup.py`
- `cyc/hir/semantic_analysis/monomorphize.py`
- `cyc/mir/lower.py`
- `cyc/grounding/grounding_space.py`
- `support/_print.cpp`
- `support/basic_types.cpp`

当前 print 不是 MIR 特判，而是正常 Cy builtin。

流程：

```text
compile_file()
  -> load_semantic_hir()
  -> inject_builtin_declarations()（注入 builtins/print.cy）
  -> Monomorphizer
  -> print(...) 静态展开成 varargs 实例并标记 VARIADIC_PRINT capability
  -> MirLowerer 正常 lower function call
  -> print__va_* 内部调用 _print 和 x.__str__()
```

`_print` 的可见性在：

```python
cyc/grounding/grounding_space.py
MODULE_FUNCTIONS = {
    "print": {
        "_print": GroundedFunction(...)
    }
}
```

普通 `print` builtin 通过 provenance 获得该可见性；varargs 实例通过
`FunctionSymbolIdentity.grounding_module="print"` 显式继承，不解析实例名。

标量 primitive 的 `__str__` 注册在 `cyc/grounding/primitive_types.py`（其 `"str"` 返回类型解析为 `std.str`），而 `str.__str__` 则是 `stdlib/std.cylib` 中 `std.str` 的普通方法。

support 实现在：

```cpp
support/basic_types.cpp
_int8_to_str(...) .. _int64_to_str(...)
_uint8_to_str(...) .. _uint64_to_str(...)
_float32_to_str(...) / _float64_to_str(...)
_bool_to_str(...)
```

真正输出函数位于 `support/_print.cpp`（`_print`），接收与 `std.str` 布局一致的 16 字节 `{ptr, len}` 字符串 ABI 结构体。

**Grounding**
- `cyc/grounding/grounded.py`
- `cyc/grounding/grounding_space.py`
- `cyc/grounding/primitive_types.py`
- `generate_basictype_ops.py`
- `support/basic_types.hpp`
- `support/basic_types.cpp`
- `cyc/codegen/inline_builtins.py`

数据结构：

```python
GroundedFunction
GroundedPrimitiveType
GroundingSpace
```

重点读：

```python
GroundingSpace.function(...)
GroundingSpace.primitive_method(...)
GroundingSpace.primitive_method_function(...)
all_grounded_functions()
support_sources()
```

primitive op 的 registry 在：

```python
cyc/grounding/primitive_types.py
```

例如：

```python
GroundedFunction(
    "__add__",
    ("int8", "int16"),
    "int16",
    "_add_int8_int16",
    support_source="support/basic_types.cpp",
)
```

生成来源：

```python
generate_basictype_ops.py
```

它生成：

```text
cyc/grounding/primitive_types.py
```

目前如果要系统性改 primitive op 规则，应该优先改 `generate_basictype_ops.py`，然后重新生成，而不是手改大量 generated 内容。
primitive arithmetic / comparison 的 native body 不再由 C++ support header 提供，而是在 LLVM codegen 中通过 `cyc/codegen/inline_builtins.py` 生成 internal `alwaysinline` 函数。

**MIR Lowering**

名称解析可将有歧义的语句替换为已绑定的 HIR 节点；所有嵌套语句体必须保留替换结果，供类型推导和后续阶段消费。泛型形式与下标共用语法时，名称解析和类型推断按词法绑定使用同一转换规则递归还原嵌套表达式。引用字段的无参解引用应按字段类型解析；可寻址 class 子对象构造 vref 时借用其原地址；来源为 `ref[T]` 时先求引用值，再以其指向的对象地址和 `T` 构造 vref，而不是使用引用变量自身的存储槽。MIR 投影 class 成员时保留原对象地址，避免对临时副本写入，`cref` 仍保持只读。写入后的表达式收窄须保留地址链子表达式的类型；重新绑定引用时先从槽加载引用值。native opaque pointer 的 pointee 元数据须与 MIR 已解析布局一致，递归类型的前向占位不应覆盖实际布局。

HIR 运行时语法遍历须覆盖引用目标、删除目标、切片边界、反射的求值表达式、数组及泛型构造实参；不沿已解析定义、scope 或其它反向语义链接递归。函数默认值与 match 分支保留调用方现有的遍历契约，不可把未调用的默认表达式擅自加入运行时依赖。

模块下降之前，MIR 先收集可能仍以 legacy ABI 存储的 callable 目标函数（`cyc/mir/function_callable_scan_core.py`）。收集在每个表达式被期望的类型下扫描它。call、构造与容器的规则把期望类型交给实参和元素；被期望为 callable 的表达式是边界，记录它的目标。其余后代（包括 call 的 callee）由通用遍历以无期望类型到达并扫描。收集到哪些函数只取决于被扫描的（表达式、期望类型、是否允许 clean callable ABI）组合的集合，所以每个组合每个模块只扫描一次；通用遍历不进入更早的遍历已到达过的子树，被遍历到达的表达式不再自己走一遍。开销因此随表达式数量线性增长。

普通局部声明的固定大小栈槽在函数入口分配，以支配所有跨分支或循环的后续访问；初始化、构造和清理仍在原有控制流和作用域执行。match 右值主体物化到槽、从槽加载主体以及将 tuple 绑定值写入槽时，沿实际来源传播递归 `CallableStorageAbi` 元数据（`cyc/mir/callable_storage_abi.py` 中的 `callable`、`ref`、`array`、`tuple`、`variant` 与带环检测的类 `fields`）；该 metadata 不包含所有权或 cleanup 状态，不能从不完整类型重新猜测 ABI。

lowering 对每个 MIR 值请求一次类型的存储 ABI，codegen 再对每个 LLVM 类型请求一次。`CallableStorageAbiResolver`（`cyc/mir/callable_storage_abi.py`）针对一张 class 表对每个类型只解析一次，并按结构键与环检测路径记忆；lowering session 与 codegen session 各保留一个 resolver，并在 class 表被替换时重建它。`clean_callable_storage_abi_for_type()` 仍然每次调用都从空的记忆开始，供一次性的调用方使用。出于同样的原因，模块准备阶段只收集一次所有声明类型和表达式类型的运行期 vref 目标（`cyc/mir/runtime_vref_targets.py` 中的 `RuntimeVrefTargetResolver`），并由三个使用方共享这份集合，而不是每个使用方各遍历一遍模块。

这两个遍历还各为自己进入的每个 class 保留一份答案（`cyc/mir/walk_class_entries.py` 中的 `ClassWalkEntries`）。遍历遇到路径上已经进入过的 class 时停下，递归 class 因此能够结束，所以一个 class 的答案取决于这条路径。保留的答案带着它的遍历到过的 class（进入的和停下的），只在路径不含其中任何一个时再次使用；遍历曾因自己路径上的 class 而停下的答案，只对那条路径保留。vref 目标遍历把各层帧放在列表上而不是解释器栈上，所以深度嵌套的类型不会以递归方式遍历。

这两个阶段每条生成指令的成本必须与类型的嵌套深度无关：每遇到一个值就从根类型重新遍历一次，会使它随深度增长；上面每多一层就把该层的 class 再进入一次，也是一样。

模块 lowering 按需处理标准库 prelude 的定义。prelude 会复制进每个模块，其函数和方法以 internal linkage 输出，模块之外无法到达它们，而其中绝大多数从未被调用。`MirModuleLoweringOrchestrator.run()` 在模块准备之后创建 `PreludeDefinitionDemand`（`cyc/mir/prelude_definition_demand.py`），并把它交给各个声明处的 lowering。不属于 prelude 的定义照常就地 lowering，linkage 不变。prelude 定义先被留下不 lowering，除非它的符号会在任何函数体之前被读取：存入 legacy callable storage 的目标，以及运行期 `vref` 调用可以分派到的方法。函数值和模块生命周期函数 lowering 完成后，`resolve()` 用 `MirReferenceScanner`（`cyc/mir/mir_references.py`）读取 MIR，并 lowering 它引用到的定义。满足以下任一条件的定义会被 lowering：

- 它的符号或 `HirFunction` 被写在某个函数、全局量或分派表里。
- 它是 MIR 用到的某个 class 的 `__del__`、`__hash__`、`__eq__` 或 `__assign__` 方法。codegen 按值的类型解析这四个方法，没有任何指令写出它们的名字，所以 class 会带入它的基类、字段类型和类型实参，codegen 沿同样的路径到达它们。
- 它是某个 `vref` 目标的接口方法，而 `VREF_CONSTRUCT` 或 `TYPE_OBJECT_OWNED_RESULT_VREF` 指令指名了该目标；它是对应槽位生成的特化版本；或者它是任意 class 里与这种接口方法同名的方法。codegen 从构造背后的 HIR class 而不是从 MIR 填充 `vref` 的见证表，而按值的类型在运行期查表时会把模块里的每个 class 都当作实际 class 尝试一遍，所以这条规则不区分 class。

被延迟 lowering 的定义可能引用另一个定义，因此这一过程持续到没有新的请求为止；随后 `mir.functions` 恢复为声明遍历的顺序。签名照常解析，类型推导和调用方的零成本异常资格判定不依赖于函数体是否被 lowering。被跳过的只是没有到达的函数体的 lowering 和 codegen，以及该函数体本来会生成的东西：析构函数体、throw 辅助函数，以及只有它调用的 inline builtin。`MirReferenceScanner` 没有报告的引用会表现为 `Unknown function during LLVM codegen` 或链接时缺符号；没有被请求的 `__hash__` 或 `__eq__` 会表现为 descriptor 回调为空；运行期查表的见证表缺了方法则表现为 trap，而 codegen 不会报告它。所以 MIR 新增一种指名函数的方式，或 codegen 新增一种按类型解析函数的方式时，都必须在那里补上。

函数形参若已分配局部存储，名称读取必须从当前绑定的存储加载，而不能直接复用函数入口 SSA 值；对形参的重新赋值应在后续读取中可见。只有名称仍直接绑定入口变量、没有物化存储时才读取入口值。cleanup 因 match 等收窄绑定回退查找原 owner 时，也必须优先使用物化存储槽，而不能选择仍保存在 locals 中的旧参数 SSA 值。引用、聚合和方法接收者继续遵循各自的存储与 ABI 规则。

跨模块 class 布局依赖闭包须包含已解析 class 的基类和字段类型，保证独立编译的使用方和定义方得到相同的继承字段顺序。多重继承的 base-view 调整以派生类完整 LLVM struct 的目标字段 GEP 计算地址，避免手工累加字段大小而漏掉对齐；末尾无字段基类使用 struct 末端地址。

class 方法在 HIR 名称绑定时记录其声明 class 的符号身份；泛型 class 具体化时将模板 owner 更新为具体 class。继承方法的调用诊断可以显示实际接收者，但依赖收集和 ABI 符号仍使用声明身份。

可能 unwind 的调用及其触发的 cleanup 在 `mir.md` §4.6 中说明。在不用运行时 cleanup 栈 lowering 的函数里，异常 region 之外调用时仍有 owned 值存活的调用点会 unwind 到一个销毁所有存活 cleanup 条目的 landing pad，存活值相同的调用点共用一个 pad。调用点处存活的值比某个已有 pad 释放的多时，它得到的 pad 只销毁多出来的值，然后接续进入更早的 pad，所以像 `g([g([…])])` 这样嵌套的 owned 临时值每层只留下一个小 pad，cleanup 代码随嵌套深度增长，而不是随它的平方增长。按值传递的 class 实参 snapshot 只守卫到调用取得所有权为止，只有在带 `finally` 子句的 `try` 块里例外，那里的各调用共用一个 landing pad。

函数是否支持零成本异常 lowering、`try` 语句是否属于可零成本 lowering 的形状，由相互递归询问的 HIR 分析决定：每个可能到达某函数的调用点都会分析该函数，每条 `try` 语句也会被外围语句的各个分析各分析一次。在最外层分析运行期间，同一个问题被再次询问时直接沿用先前的答案：函数的资格判定和 `try` 语句的形状分析（`cyc/mir/zero_cost_analysis_memo.py`）会被记住，直到该分析返回；返回后不保留任何结果。若某个答案依赖于“正在被检查的函数被假定为合格”，则不记住它；实参携带内容之外状态的分析（例如带有静态 callable 目标的 unwind visiting state）每次被询问都重新计算。

- `cyc/mir/ir.py`
- `cyc/mir/lower.py`

重点读：

```python
MirInstr
Opcode
MirLowerer._lower_expr()
MirLowerer._primitive_binop_target()
MirLowerer._get_operator_method()
MirLowerer._emit_grounded_call()
```

primitive arithmetic 的实际 lowering 在：

```python
cyc/mir/lower.py
elif isinstance(expr, HirBinOp):
```

当前顺序大致是：

```text
lower left/right
-> 如果 HIR 已解析 class operator overload，使用 HirBinOp.resolved_func 发 method CALL
-> 如果是 primitive binop，查 grounding
-> emit Opcode.CALL 到 _add_* / _sub_* / _mul_* / _truncdiv_* / _div_* 等 grounded inline builtin
-> 用户可见 primitive operator 不应新增直落 Opcode.ADD/SUB/MUL/DIV... 的路径
```

所以 `examples/arith.cy` 里的这些：

```cy
a = i8 + i16
b = i16 - u8
c = u8 * u16
d = u16 // i8
e = i16 / u8
```

会变成 MIR CALL，而不是 MIR `Opcode.ADD` 等。

**LLVM Codegen**
- `cyc/codegen/llvm_gen.py`

重点读：

```python
LLVMCodeGen.generate()
LLVMCodeGen._declare_externs()
LLVMCodeGen._declare_function()
LLVMCodeGen._generate_function()
LLVMCodeGen._translate_instr()
LLVMCodeGen._llvm_type()
LLVMCodeGen._llvm_type_name()
LLVMCodeGen._get_operand()
```

grounded runtime support function 声明在：

```python
LLVMCodeGen._declare_externs()
```

它遍历：

```python
all_grounded_functions()
```

然后声明类似：

```llvm
declare void @"_print"({i8*, i64})
```

对于 `GroundedFunction(kind=INLINE_PRIMITIVE, inline_policy=ALWAYS)` 的 primitive operator，`_declare_externs()` 不生成 external declaration；`_emit_grounded_call()` 在实际用到该 primitive 时通过 `cyc/codegen/inline_builtins.py` 按需生成 internal `alwaysinline` definition。O0 IR 可以保留对已用 internal function 的 `call`，O1/O2/O3 后 residual checker 会要求这些 call / invoke / external declaration 全部消失。

MIR CALL 到 LLVM CALL 在：

```python
LLVMCodeGen._translate_instr()
elif instr.opcode == Opcode.CALL:
```

primitive arithmetic 在 O0 现在会生成 internal always-inline call，例如：

```llvm
%"popcall19" = call i16 @"_add_int8_int16"(i8 %"load17", i16 %"load18")
```

不是：

```llvm
add i8 ...
sub ...
mul ...
sdiv ...
fdiv ...
```

O1+ 优化后，上面的 call 必须被展开成 LLVM 原生指令。注意：`Opcode.ADD/SUB/MUL/DIV` 仍然存在，但用途收窄为 compiler-internal 低级构造、inline builtin body 内部或明确标注的 legacy fallback。不要把新的用户 primitive operator 语义直接 lower 到这些 numeric opcode。

**原生支持运行时、`.cylib` / `.cyd` 链接与 LLJIT**
- `cyc/support.py`
- `cyc/support_runtime_policy.py`
- `cyc/jit_backend.py`
- `cyc/build_backend.py` 与 `cyc/support_artifacts.py`
- `cyc/compilation_inputs.py`、`cyc/compiler_identity.py`、`cyc/cache_root.py` 与 `cyc/cache/`（`compiler_identity.py`、`target_stamp.py`、`target_store.py`、`build_target.py`）
- `cyc/cylib/`（`archive.py`、`builder.py`、`cyd_cache.py`、`cyi_exporter.py`、`forced_truncation.py`、`link_plan.py`、`loader.py`）
- `stdlib/`（`std.cylib`、`std.cyi`、`std.cy`、`slice.cy`、`str.cy`、`unicode_tables.cy`、`raw_containers.cy`、`iterators.cy`、`list.cy`、`dict.cy`、`set.cy`）与 `tools/build_stdlib.py`
- `support/*.cpp` / `support/*.hpp`（直接编译内置于 `lljit`）

支持层链接在：

```python
cyc.support.link_support_into_module(main_ir, ...)
```

当前逻辑：

```text
main_ir + dependency_ir_modules + 静态 .cylib provider_ir
  -> 若仍有未解析的 std__* 声明，自动附加 stdlib/std.cylib 的 provider_ir
     （当 --cylib-dynamic std 将 std 切到 std.cyd 动态轨时跳过）
  -> 校验并物化 @interface ABI 清单与查表
  -> 检查 lljit 原生能力与 cy_support_runtime_symbols()（6 份 support/*.cpp 源码、45 个导出符号；拒绝旧预编译支持库 IR 回退）
  -> lljit.link_ir_modules(main_ir, linked_modules, opt_level=...)
  -> validate_native_runtime_symbols() + assert_no_inline_primitive_calls()
```

**JIT 与原生构建**
- JIT：`cyc/support.py`（`execute_linked_ir`）-> `cyc/jit_backend.py`（`execute_linked_ir_with_lljit`）
- 构建：`cyc/support_artifacts.py`（`compile_to_exe`、`compile_to_object`、`compile_to_static_archive`、`compile_to_shared_library`、`compile_to_cylib`）与 `cyc/build_backend.py`

JIT 流程：

```text
linked LLVM IR
  -> CylibLinkPlan.bind_jit_lifecycle()   （在 @main 前后运行静态 .cylib 全局构造/析构）
  -> CylibLinkPlan.load_dynamic_images()  （dlopen 动态 .cylib 与强制动态 .cyd 缓存）
  -> lljit.run_ir()                       （ORC LLJIT + JITLink + 原生零成本 EH）
  -> @main() 退出码
```

所以当前 `run` 要求模块中存在：

```cy
def main() -> int64:
    ...
```

**建议阅读顺序**
1. `cyc/main.py` 与 `cyc/compiler.py`
2. `cyc/hir/modules.py` 与 `cyc/hir/std_prelude.py`
3. `cyc/hir/nodes.py` 与 `cyc/hir/builder.py`
4. `cyc/hir/semantic_analysis/__init__.py` 与 `ptr_generic_intrinsics.py`
5. `cyc/hir/semantic_analysis/monomorphize.py`
6. `cyc/grounding/grounded.py`、`grounding_space.py` 与 `primitive_types.py`
7. `cyc/mir/ir.py`、`cyc/mir/lower.py`、`cyc/mir/ptr_primitives.py` 与 `cyc/mir/std_container_literals.py`
8. `cyc/codegen/llvm_gen.py`、`inline_builtins.py`、`ptr_primitives_codegen.py` 与 `type_descriptor_codegen.py`
9. `cyc/cylib/archive.py`、`builder.py`、`loader.py`、`cyi_exporter.py`、`cyd_cache.py` 与 `link_plan.py`
10. `cyc/support.py`、`cyc/support_runtime_policy.py`、`cyc/jit_backend.py` 与 `cyc/build_backend.py`
11. `stdlib/*.cy` 与 `tools/build_stdlib.py`
12. `support/basic_types.hpp`、`support/basic_types.cpp`、`support/_print.cpp` 与 `generate_basictype_ops.py`

**你最可能要改的点**
- 新增语法：改 `Cy.g4`、重新生成 ANTLR、改 `HirBuilder`。
- 新增 HIR 节点：改 `cyc/hir/nodes.py`。
- 新增类型规则或泛型类协议：改 `TypeInferrer`（以及 `ptr_generic_intrinsics.py` / `protocol_sequence_iterators.py`）。
- 修改 `slice`、`str`、`list`、`dict`、`set`、视图或迭代器：改 `stdlib/*.cy` 并运行 `python tools/build_stdlib.py` 重新生成 `stdlib/std.cylib` 与 `stdlib/std.cyi`（切勿手改 `stdlib/std.cyi`）。
- 修改 `.cylib` 打包、`.cyi` 导出或 `.cyd` 缓存逻辑：改 `cyc/cylib/`。
- 新增 primitive magic function：优先改 `generate_basictype_ops.py`，生成 `primitive_types.py`；若属于 inline primitive，同时在 `cyc/codegen/inline_builtins.py` 中补 LLVM body。
- 新增 grounded support function：改 `grounding_space.py` 或 `primitive_types.py`，再改 `support/*.cpp` 并重新编译 `lljit`。
- 改 print 行为：优先看 `builtins/print.cy` 和 `monomorphize.py`。
- 改 operator lowering：看 `MirLowerer._lower_expr()` 和 `_primitive_binop_target()`。
- 改 LLVM ABI/type mapping：看 `LLVMCodeGen._llvm_type_name()`、`_llvm_type()`、`type_descriptor_codegen.py` 与 `support/basic_types.hpp`。

函数退出时的 cleanup 发射属于当前控制流路径，不得清空其他分支仍需使用的词法 cleanup 栈；已发射范围记录在后继基本块，以防离开作用域时重复清理。入口函数在局部清理后执行模块 finalizer 时，其正常和异常路径均不得再次清理这些局部值。函数退出清理在所有 active `finally` 与 `end_catch` 完成后执行，期间会屏蔽已结束的 `catch_cleanup_landing` 与函数内 `try` 区域（仅保留 `main_uncaught`），避免退出析构期间误入本函数处理器。

Python 风格 `__del__` 不可抛异常语义在编译器各阶段闭合：HIR 全面解除 `__del__` 体内的调用、构造、callable 与 `raise` 限制；MIR 异常效应分析将 `__del__` 对外视为 `no_effect()`（`nothrow`），若 `__del__` 函数体静态证明不展开则直接降低为 `ClassName____del__`（零包装、零 personality、零开销），若函数体可能展开则将方法体降低为普通内部方法 `__cy_dtor_body__ClassName____del__` 并为 `ClassName____del__` 生成薄包装（`invoke` 方法体并在 catch-all landingpad 中通过 `MirReportUnraisableInstr` 经标准 libc `write(2, ...)` 输出 CPython 风格 `stderr` 报告、释放用户异常 payload、调用 `cy_end_catch` 后 `ret void`）。所有容器、聚合、closure、class 字段及动态 cleanup stack 均只保留单一非终止析构路径（对既有 `lljit/` runtime ABI 传 `active_unwind=0` 与同一 `dtor`，不再生成 `_active_unwind` 重复 thunk 或 `cy_terminate` 分支）。同时，`MirRethrowTerminator` 在函数出口重抛时经 `invoke @cy_rethrow` + cleanup `cy_end_catch` + `resume`、在同函数内重抛至外层 landingpad 时先读取异常四字段并调用 `cy_end_catch` 再 `invoke @cy_throw`，严格维持 Itanium C++ ABI catch-stack 配对平衡，确保活动异常展开期间析构内部包含未匹配 `try`/`except` 时也不破坏外围异常状态。

控制流块（`if`/`match`/`for`/`while`/`try`/`except`/`finally`）的用户变量与 `match` 模式绑定统一归属函数作用域：HIR 仅通过 `HirScope.is_lexical_subscope` / `binding_scope()` 将 `except ... as e` 与 `match` 隐式主体收窄隔离在子作用域，普通用户变量声明、`for` 循环目标、`match` 模式绑定及合流预声明均绑定至函数作用域（即使分支会通过 `return` / `raise` 提前退出也不做独立类型特例）；MIR 的 `_leave_scope()`、循环 `break`/`continue` 清理与同函数 `try` 异常传播仅清理 `%` 前缀编译器临时值（包括非左值 `match` 主体临时槽），用户变量和 `match` 模式绑定槽则由统一动态 cleanup stack 在重定义、循环覆写与函数退出（含未捕获异常离开函数与 `main_uncaught`）时按真实构造逆序销毁。

`while` 条件求值产生的 scoped temporary 属于外围词法作用域；循环体的 break/continue 清理边界应在条件 lowering 后记录，既不能提前销毁条件临时值，也不能跳过循环体自己的临时资源。`range` 循环将内部递增计数槽与用户目标变量槽分离，保证 0 次迭代不覆写外层同名变量且正常结束时保留最后一个产出值。

直接构造的 class 局部槽应携带构造表达式已解析的实际类型，继承约束不能替代具体对象布局；class 返回值物化后须保留 MIR 函数返回类型，供后续所有权与 ABI 阶段消费。

native provider 加载 `str` 值时，字段 GEP 可能保留 `{ptr, i64}` 的聚合形状而丢失内部字节指针的 pointee metadata。MIR 已解析的 `str` 类型确定其固定 ABI；codegen 在源地址的聚合布局结构等价时用该 ABI 重新标注地址，再生成 load，供后续字节和 Unicode 操作消费。未知或不完整 callable ABI 的其他聚合不能据此推断布局，仍沿既有路径处理。

`and` / `or` 依据左操作数生成条件分支，右操作数只在需要时求值，结果槽位于函数入口；`&` / `|` 保持两侧求值。对能够安全证明会短路的布尔字面量、静态 `isinstance` 和布尔组合，仍求值左侧以保留副作用和异常，但不 lowering 不可达右侧；涉及数值算术或动态反射时保留动态分支。若运行时可能求值的右侧产生必须延长至外围词法作用域的 owned 临时值，当前 MIR 会明确拒绝：这些临时值可能只在分支中构造，也可能在循环中构造多次，须由运行时所有权登记按实际构造顺序和异常路径清理，不能把单次静态 cleanup 当作完整实现。

对具有递归 owned 资源的容器、tuple、array、variant 和 callable，覆盖已有存储前应先将右值 retain 或 move 到独立临时 owner，避免目标 cleanup 销毁与来源别名的资源；覆盖期间该临时 owner 登记在 MIR 异常 cleanup 栈，成功写入后其所有权转移给目标。目标登记在动态 cleanup 栈上且其 cleanup 可能调用用户析构函数时，提交右值的那次写入只生成一次，放在退休旧值的路径和为未初始化槽位登记的路径共用的块里：codegen 只在 owned 临时值遇到的第一个 `STORE` 处 move，之后的每个 `STORE` 都改为拷贝；若每条路径各写一次，第二条路径上的拷贝会一直归临时 owner 所有，不再被销毁。由于用户 `__del__` 均在自身边界捕获异常并以 CPython 风格写入 `stderr`，所有析构对外均为 `nothrow`，不再生成析构异常传播边或活动异常终止包装。对于清理可能执行用户析构回调（自定义 `__del__`、未知外部类或可能捕获析构对象的 callable）的容器/聚合整体赋值，先将旧值转移到独立退休槽并提交新值，再清理旧槽；对于同类的 list 切片替换，先保留替换值并转移被移除元素，再提交新切片并按原切片次序清理移除的元素，使析构回调始终观察到已提交的目标。能静态证明清理不含用户析构回调时保留原有原地清理路径。list、dict、set、tuple、array 与 variant 的成员清理均按既定顺序完成所有剩余成员与容器释放。分支预分配的 variant 在首次实际写入前保持未初始化，异常及循环路径只清理已构造的值。动态 type-object owned result 统一接入动态 cleanup 栈（当函数启用动态栈时）并通过 runtime destroy 清理，未构造和已销毁的 header 均可重复安全处理。

哈希容器扩容在独立候选存储中重新计算槽位；所有 hash/equality 回调成功后才提交新缓冲区，失败时只释放候选缓冲区，旧项仍由原容器持有。dict/set 删除在开始元素析构前将槽标记为已删除并减少长度，因此即使析构报告 unraisable 异常也不会再次作为完整活跃项销毁。

外部函数签名中的递归聚合类型可能仅间接引用 class；HIR 依赖收集必须保留这些 class 声明及其来源，供布局与生命周期分析使用。codegen 对外部 class 清理只在已解析声明确有 `__del__` 时引用该析构符号；声明缺失时拒绝生成，而不猜测符号或静默跳过析构。

容器值及 tuple、array、variant 成员的 class cleanup 使用共享递归 wrapper：先调用对象自身析构（其内部已隔离未捕获异常），再按逆序清理字段；析构 wrapper 按 class 缓存函数壳以允许递归类型引用。

显式删除 class 或 array 的引用时，若析构可能抛异常，MIR 显式连接外围 unwind，codegen 在释放堆存储后恢复原异常；数组元素继续完成剩余 cleanup。对于局部或 module/global 名称，析构回调执行时仍能观察原引用，销毁后无论正常或异常都清空其存储槽；其他别名不被自动清空。

class 的自定义 `__assign__` 可能管理引用指向的资源，聚合 class 的浅拷贝不能据此视为可安全递归析构；在递归值复制完成前，字段清理边界还须检查具体 class 及其继承链中的复制方法，缺少声明时保守处理。这不替代完整的复制和析构语义。

动态 type-object owned result 的析构回调可能抛异常；MIR 在正常 cleanup 中必须将销毁连接到剩余作用域 cleanup 与现有 zero-cost unwind。当前 runtime 在回调抛异常后的存储释放及具体对象字段清理仍待闭合。

跨模块 HIR 的复制声明不应依赖 Python 对象身份比较来源。模块加载记录源文件路径、解析文本摘要及声明顺序，用于编译图内识别同一源声明；来源信息缺失时保持保守。泛型 class 模板在需要判断模板来源的语义路径可使用该身份，但不同具体实例仍需各自的结构化类型实参，不能用模板来源身份合并；此内部身份不作为可链接 ABI 名称。

独立依赖对象在 LLVM 优化前先确定公开函数与全局导出、模块生命周期和结果析构 provider，再按请求的优化等级优化；否则仅由其他对象引用的内部全局可能被提前删除。依赖准备使用独立 HIR/IR 编译图，避免准备回调与普通共享缓存交叉污染；fresh constructor 的 provider-local alias 仍在优化完成后绑定。普通 `compile_file` 的接口与缓存行为保持不变。

已绑定的局部 class 变量直接以同类型构造调用重赋值时，先求值构造实参，再根据初始化标记析构旧值，并在原槽构造；旧析构开始前撤销标记，新构造成功后才重新登记。未初始化局部 class 的首次直接构造使用初始为 false 的标记。构造失败保留已写入状态，不对未完成对象调用完整析构。已有 `__assign__` 解析优先级保持不变；普通浅复制初始化及经引用、字段和容器元素的地址级状态尚未闭合。

泛型函数、class、interface 槽及后置单态化实例需要在独立复制后的参数默认表达式中替换类型参数，并复用语法遍历处理嵌套构造、反射和数组等节点；模板本身不得被修改。此替换不替代默认表达式的定义域绑定，也不扩展现有 type-object 带参构造、泛型变参组合或 interface wrapper 默认参数的支持边界。

函数异常效果必须包括进入函数体前执行的已解析 class 值参数复制 hook 及其实际缺省实参；函数体内的 catch 不捕获参数复制异常。HIR 记录复制源之后的缺省表达式，MIR 按形参顺序求值，完成复制后才登记目标 cleanup。继承的复制 hook 接收声明 owner 的基类子对象地址，值参数的复制源按 hook 已解析的引用形参调整为对应基类视图；复用 class-base 地址调整以保留对齐及末尾空基类布局。普通赋值的来源继续使用 HIR 已解析的转换，不重复调整。默认表达式沿用声明处的绑定，其全局与调用依赖须在模块 lowering 之前保留；模块内联的同名函数以来源区分，外部 ABI 命名不变。递归调用分析与 callable 参数绑定路径共享异常汇总，未知或只有声明的目标保守视为可能展开。普通调用的完整默认值求值契约、复杂默认值所有权及完整 class 复制仍需另行闭合。
