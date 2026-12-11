> **语言 / Language**: [English](architecture.md) · **简体中文**

# Cy 编译器架构设计

本文描述当前实现中的编译器架构。若目标是系统掌握代码，先按
[`code-reading-order.md`](code-reading-order.zh-CN.md) 阅读；若只需要流水线摘要，再看
[`pipeline.zh-CN.md`](pipeline.zh-CN.md)。

## 1. 总体架构

```text
┌─────────────────────────────────────────────────────────────┐
│                         Cy Compiler                         │
│                                                             │
│  ┌────────────┐   ┌────────────┐   ┌────────────────────┐   │
│  │   Lexer    │──▶│   Parser   │──▶│    HIR Builder     │   │
│  │  (ANTLR)   │   │  (ANTLR)   │   │    (CST -> HIR)    │   │
│  └────────────┘   └────────────┘   └───────────┬────────┘   │
│                                                │            │
│  ┌─────────────────────────────────────────────▼──────────┐ │
│  │                  HIR Semantic Analysis                 │ │
│  │  Builtins/Imports -> NameResolver -> TypeInferrer      │ │
│  │  -> ConstEvaluator -> Monomorphizer                    │ │
│  │  -> NameResolver -> TypeInferrer -> Canonicalizer      │ │
│  │  -> conditional NameResolver / TypeInferrer            │ │
│  └─────────────────────────────────────────────┬──────────┘ │
│                                                │            │
│  ┌─────────────────────────────────────────────▼──────────┐ │
│  │                     MIR Lowering                       │ │
│  │  HIR expressions/statements -> CFG + three-address MIR │ │
│  │  primitive ops and grounded calls become MIR CALLs     │ │
│  └─────────────────────────────────────────────┬──────────┘ │
│                                                │            │
│  ┌─────────────────────────────────────────────▼──────────┐ │
│  │                    LLVM Codegen                        │ │
│  │  MIR -> llvmlite IR module                             │ │
│  │  declares grounded/native support functions            │ │
│  └─────────────────────────────────────────────┬──────────┘ │
└────────────────────────────────────────────────┼────────────┘
                                                 │
                                                 ▼
┌─────────────────────────────────────────────────────────────┐
│                 Native Support C++ Sources                  │
│  basic_types.hpp / basic_types.cpp                          │
│  _print.cpp                                                 │
│                                                             │
│  clang -S -emit-llvm -> support LLVM IR cache               │
└────────────────────────────────────────────────┬────────────┘
                                                 │
                                                 ▼
┌─────────────────────────────────────────────────────────────┐
│                    LLVM Module Linking                      │
│  main LLVM IR + support LLVM IR -> linked LLVM IR           │
└────────────────────────────────────────────────┬────────────┘
                                                 │
                       ┌─────────────────────────┴─────────────────────────┐
                       ▼                                                   ▼
              ┌────────────────┐                                  ┌────────────────┐
              │      JIT       │                                  │     Build      │
              │ llvmlite MCJIT │                                  │ emit object +  │
              │ call main()    │                                  │ system linker  │
              └────────────────┘                                  └────────────────┘
```

## 2. 当前编译流程

### Stage 1: Lex/Parse

- 输入：`.cy` 源文件字符串。
- 输出：ANTLR4 CST。
- 语法定义：`cyc/grammar/definition/Cy.g4`。
- 自定义缩进 lexer 支持：`cyc/grammar/definition/CyLexerBase.py`。
- 生成代码：`cyc/grammar/antlr/*`。
- 调用入口：`cyc/grammar/lexer.py` 的 `parse()`。

### Stage 2: HIR Build

- 输入：ANTLR CST。
- 输出：`HirModule`。
- 实现：`cyc/hir/builder.py`。
- HIR 节点定义：`cyc/hir/nodes.py`。

主要任务：

- CST 节点转换为 HIR 节点。
- 构造 `HirLiteral`、`HirNameRef`、`HirBinOp`、`HirCall` 等表达式。
- 构造 `HirFunction`、`HirClass`、`HirVarDecl` 等声明。
- 处理 `-16` 这类负数 literal 折叠。
- 字符串 escape 解码。
- 构造 type expression，如 primitive、tuple、ref、cref、const、array、variant 等。

### Stage 3: Builtins And Imports

实现位置：`cyc/support.py`。

当前流程在 `compile_file()` 中完成：

- `_inject_builtins()` 注入 `builtins/*.cy` 中可编译的 builtin HIR。
- import 通过 `_find_module()` 和 `_compile_hir()` 递归编译到 HIR 后合并声明。
- import 模块自己的 `main` 不合并进当前可执行模块。

当前 import 模型仍然较简单：导入声明被合并到当前模块，不是完整的命名空间模块系统。

### Stage 4: HIR Semantic Analysis

实现位置：`cyc/hir/semantic_analysis/__init__.py`、`cyc/hir/semantic_analysis/const_eval.py`、`cyc/hir/semantic_analysis/monomorphize.py`。

当前顺序：

```text
NameResolver
-> TypeInferrer
-> ConstEvaluator
-> Monomorphizer
-> NameResolver
-> TypeInferrer
```

`NameResolver` 负责把 `HirNameRef` 绑定到具体定义节点，例如参数、局部变量、函数、class、builtin、grounded function 等。

`TypeInferrer` 负责表达式类型推导和基础类型检查。primitive arithmetic 的类型推导已经通过 grounding 查询：

```text
+  -> __add__
-  -> __sub__
*  -> __mul__
// -> __truncdiv__
/  -> __div__
```

`Monomorphizer` 当前主要承担：

- static `*args` 函数实例化，例如 `print__va_2_str_int64`。
- 泛型函数的基础实例化。
- 默认参数/关键字参数相关展开。

第二轮 `NameResolver` 和 `TypeInferrer` 是必要的，因为 monomorphization 会生成新的 HIR 函数和表达式。

post-inference 不再执行 benchmark-specific canonicalization。Fibonacci 相邻 base case 由
LLVM O1/O2/O3 统一优化，并由 backend optimization gate 验证。前端只保留具有语言级语义或
通用 proof 的变换，避免源码形态白名单进入 HIR 主线。

HIR 到 backend 的稳定契约包括：

- `CanonicalTypeKey`：分别表达 semantic identity 与 storage ABI identity；`repr()` 仅用于诊断。
- `HirProvenance`、resolved call/runtime dispatch metadata：声明 owner、写入阶段和复制语义。
- `ExceptionEffectSummary`：以 sequence/branch/loop/try 组合 unwind、cleanup、payload 与动态调用 effect。
- `FunctionSymbolIdentity`：传播 source name、owner、origin module、实例种类与 capability；ABI 名只由集中 encoder 生成。

`MirFunction` 继续下沉 `source_name`、`owner_type_name`、`is_entrypoint` 和
`is_constructor`，因此 LLVM codegen 不解析 method spelling，也不按名称猜测 constructor。

### Stage 5: MIR Lowering

实现位置：`cyc/mir/ir.py`、`cyc/mir/lower.py`。

输入：已解析和推导类型的 HIR。

输出：`MirModule`，包含 `MirFunction`、`MirBasicBlock`、`MirInstr`。

主要任务：

- 函数、class method lowering。
- 表达式 lowering 到三地址码。
- `if`、`while`、`for`、`break`、`continue` lowering。
- tuple、class field、method call 的基础 lowering。
- RAII destructor 调用的基础插入。
- primitive operator lowering 到 grounded calls；其中 arithmetic / comparison / bitwise / shift 等 inline primitive 会生成 internal `alwaysinline` LLVM body，不作为 external runtime support fallback。

primitive arithmetic 当前在 `MirLowerer._primitive_binop_target()` 中查 grounding，并生成 `Opcode.CALL`，例如：

```text
i8 + i16 -> _add_int8_int16
i16 - u8 -> _sub_int16_uint8
u16 // i8 -> _truncdiv_uint16_int8
f64 / f32 -> _div_float64_float32
```

`Opcode.ADD/SUB/MUL/DIV` 仍存在，用于内部临时值、inline builtin body 内部、未迁移路径或非当前 primitive grounding 范围的操作。新增用户可见 primitive operator 语义时，默认路径应是 overload / grounding -> MIR `CALL` -> internal always-inline body，而不是直接落 numeric opcode。

### Stage 6: LLVM Codegen

实现位置：`cyc/codegen/llvm_gen.py`。

输入：`MirModule`。

输出：llvmlite `Module`。

主要任务：

- 声明所有 MIR 函数。
- 声明所有 grounded/native support 函数。
- 翻译 MIR basic blocks 和 instructions。
- 将 `Opcode.CALL` 翻译成 LLVM `call`。
- 处理 primitive/type 到 LLVM type 的映射。

grounded runtime declarations 和 inline primitive definitions 都来自：

```python
cyc.grounding.grounding_space.all_grounded_functions()
```

典型输出分两类。runtime support function 保持 external declaration，例如：

```llvm
declare void @"_print"({i8*, i64})
```

`GroundedFunction(kind=INLINE_PRIMITIVE, inline_policy=ALWAYS)` 不声明为 external runtime symbol，而是生成 internal always-inline body，例如：

```llvm
define internal i16 @"_add_int8_int16"(i8 %lhs, i16 %rhs) alwaysinline ...
```

O1/O2/O3 后，`cyc/optimization.py` 的 residual checker 会拒绝任何仍引用这些 inline primitive symbol 的 call / invoke / declaration。

### Stage 7: Native Support LLVM IR

当前 C++ support sources 位于 `support/` 目录。这个名字目前偏历史命名，它实际承担的是 native grounding/support code，不是完整 runtime library。

相关文件：

- `support/basic_types.hpp`
- `support/basic_types.cpp`
- `support/_print.cpp`
- `support/support.ll`

`cyc/support.py` 中 `ensure_support_ir()` 会：

```text
support_sources()
  -> support/_print.cpp
  -> support/basic_types.cpp

生成临时 aggregate .cpp
  -> #include support/_print.cpp
  -> #include support/basic_types.cpp

clang -S -emit-llvm
  -> support/support.ll
```

`support/support.ll` 是生成缓存，不是手写源文件。

### Stage 8: LLVM Linking

实现位置：`cyc/support.py` 的 `link_support_into_module()`。

当前不是链接 `.a` 静态库，而是把 support/support LLVM IR 直接 link 进主 LLVM module：

```python
main_mod = llvm.parse_assembly(main_ir)
runtime_mod = llvm.parse_assembly(runtime_ir)
main_mod.link_in(runtime_mod)
```

这样 support/support 函数可以作为 LLVM IR 参与后续优化和 JIT。

### Stage 9: JIT Or Build

JIT 路径：`cyc/support.py` 的 `_jit_execute()`。

```text
linked LLVM IR
  -> llvm.parse_assembly()
  -> mod.verify()
  -> Target.from_default_triple()
  -> create_mcjit_compiler()
  -> finalize_object()
  -> get_function_address("main")
  -> ctypes.CFUNCTYPE(ctypes.c_int64)
  -> main()
```

Build 路径：`compile_to_exe()`。

```text
linked LLVM IR
  -> target_machine.emit_object()
  -> system linker
  -> executable
```

在 Darwin 上当前使用 `ld`，其它平台使用 `cc`。

## 3. Grounding Architecture

Grounding 分为两侧：

```text
cyc/grounding/
  编译器侧 metadata：Cy name / magic method / primitive types -> native C++ symbol

support/
  native support implementation：C++ ABI 类型和函数实现
```

核心文件：

- `cyc/grounding/grounded.py`
- `cyc/grounding/grounding_space.py`
- `cyc/grounding/primitive_types.py`
- `generate_basictype_ops.py`
- `support/basic_types.hpp`
- `support/basic_types.cpp`
- `cyc/codegen/inline_builtins.py`
- `support/_print.cpp`

`GroundedFunction` 描述一个可由编译器引用的 native symbol：

```python
GroundedFunction(
    name="__add__",
    params=("int8", "int16"),
    return_type="int16",
    c_symbol="_add_int8_int16",
    support_source="support/basic_types.cpp",
)
```

`GroundingSpace` 负责根据当前模块决定哪些 grounded functions 可见，并提供 primitive method overload resolution。

## 4. Print Architecture

`print` 当前是 Cy builtin，不是 MIR 特判。

相关路径：

```text
builtins/print.cy
  -> Monomorphizer 生成 print__va_*
  -> print__va_* 调用 value.__str__()
  -> primitive __str__ grounding 到 _int64_to_str / _bool_to_str / ...
  -> _print(cy_str_t)
```

`_print` 只对 `print` 和 `print__va_*` 可见，避免用户代码直接调用底层 `_print`。

## 5. Primitive Arithmetic Architecture

primitive arithmetic 当前支持：

- `+`
- `-`
- `*`
- `//`
- `/`

核心流程：

```text
HIR TypeInferrer
  -> 根据 operand primitive types 查询 __add__/__sub__/...
  -> 得到 return_type

MIR Lowerer
  -> 查询同一个 grounding
  -> emit Opcode.CALL to c_symbol

LLVM Codegen
  -> declare c_symbol
  -> emit LLVM call

Runtime/support LLVM IR
  -> provide c_symbol definition
```

`examples/arith.cy` 可用于检查这些操作是否都走 magic function grounding。

## 6. 模块系统现状

当前模块系统仍然简化：

- 搜索路径主要来自当前编译文件所在目录和 `.`。
- import 时递归编译目标模块到 HIR。
- 目标模块声明被合并进当前模块。
- imported module 的 `main` 不会合并。
- 尚未实现完整 Python-style package namespace。
- 缓存主要是当前编译过程内的 dict cache，不是完整 persistent cache manager。

## 7. 当前未完全实现或与旧设计不同的部分

旧版本设计文档中有一些内容现在还不是实际实现：

- 没有完整 `CompilationContext` 对象贯穿所有阶段。
- 没有完整 persistent `CacheManager` / `DepGraph` / `TemplateCache`。
- 没有完整 escape analysis pass。
- 没有完整 variant dispatch/vtable。
- 没有完整异常 lowering；`try/raise` 仍是非常初步的 flag stub。
- 没有 C++ support `.a` 静态库链接；当前是 LLVM IR link-in。
- 没有完整 optimizer pipeline。
- `support/` 当前更像 native support / grounding implementation，不是完整语言运行时库。

## 8. 2026-10-03 模块化重构边界快照

当前实现已把以下职责边界作为稳定架构约束，而不是仅作为迁移期命名：

- HIR `TypeInferrer` 由 `TypeInferenceSession` 持有模块/函数状态；模块编排和声明级函数、类、协议、变量分派分别
  通过显式 orchestrator 与 host contract 连接。类型别名仍在模块预处理阶段解析。
- MIR `MirLowerer` 由 `MirLoweringSession` 持有模块、函数、分析、cleanup、EH、callable-storage 与 loop 状态；
  feature lowerer 只能消费窄 contract 和 resolved metadata。
- LLVM `LLVMCodeGen` 由 `CodegenSession` 持有 module/ABI/declaration state；module、instruction dispatch 和 runtime
  ABI type construction 通过显式协作者连接，provider/native IR 仍保持窄边界。
- TypeFlow summary 的 binding、delete、write/materialization 阶段通过独立模块和 typed host contract 组合；这些模块
  不反向导入 solver composition root。

上述边界保持 HIR → MIR → LLVM 的语义所有权、zero-cost EH、payload ownership、cleanup 和 native/provider ABI 不变。
三个 composition root 的全部 feature collaborator 迁移、特殊长函数/大模块拆分和最终 BasedPyright warning 门禁仍是
重构待办，不因本快照而视为完成。
