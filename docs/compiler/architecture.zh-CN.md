> **语言 / Language**: [English](architecture.md) · **简体中文**

# Cy 编译器架构设计

本文描述当前实现中的编译器架构。若目标是系统掌握代码，先按
[`code-reading-order.zh-CN.md`](code-reading-order.zh-CN.md) 阅读；若只需要流水线摘要，再看
[`pipeline.zh-CN.md`](pipeline.zh-CN.md)；关于统一 `.cylib` 库产物、`.cyd` 动态缓存与标准库解耦设计，见
[`cylib-and-stdlib.zh-CN.md`](cylib-and-stdlib.zh-CN.md)。

## 1. 总体架构

```text
┌─────────────────────────────────────────────────────────────────────────┐
│                               Cy Compiler                               │
│                                                                         │
│  ┌────────────┐   ┌────────────┐   ┌────────────────────────────────┐   │
│  │   Lexer    │──▶│   Parser   │──▶│          HIR Builder           │   │
│  │  (ANTLR)   │   │  (ANTLR)   │   │          (CST -> HIR)          │   │
│  └────────────┘   └────────────┘   └───────────────┬────────────────┘   │
│                                                    │                    │
│  ┌─────────────────────────────────────────────────▼──────────────────┐ │
│  │                        HIR Semantic Analysis                       │ │
│  │  Std Prelude (stdlib/std.cylib) / Builtins / Imports (.cy, .cylib) │ │
│  │  -> NameResolver -> TypeInferrer -> ConstEvaluator                 │ │
│  │  -> Monomorphizer -> NameResolver -> TypeInferrer                  │ │
│  └─────────────────────────────────────────────────┬──────────────────┘ │
│                                                    │                    │
│  ┌─────────────────────────────────────────────────▼──────────────────┐ │
│  │                           MIR Lowering                             │ │
│  │  HIR expressions/statements -> CFG + three-address MIR             │ │
│  │  primitive ops -> grounded CALLs; ptr/type_desc intrinsics;        │ │
│  │  optional --cylib-dynamic forced truncation                        │ │
│  └─────────────────────────────────────────────────┬──────────────────┘ │
│                                                    │                    │
│  ┌─────────────────────────────────────────────────▼──────────────────┐ │
│  │                           LLVM Codegen                             │ │
│  │  MIR -> LLVM IR via pluggable IR provider (native_ir_provider)     │ │
│  │  inline primitives (alwaysinline) + type_desc[T] descriptors       │ │
│  └─────────────────────────────────────────────────┬──────────────────┘ │
└────────────────────────────────────────────────────┼────────────────────┘
                                                     │
                                                     ▼
┌─────────────────────────────────────────────────────────────────────────┐
│     Provider IR Linking, Interface ABI Validation & Runtime Policy      │
│  main LLVM IR + std.cylib / static .cylib provider IRs                  │
│  -> interface ABI manifest validation & table materialization           │
│  -> lljit.link_ir_modules() + native support runtime symbol checks      │
│  (6 support/*.cpp sources compiled directly into lljit; no IR fallback)│
└────────────────────────────────────────────────────┬────────────────────┘
                                                     │
                    ┌────────────────────────────────┴────────────────────────────────┐
                    ▼                                                                 ▼
   ┌───────────────────────────────────────┐         ┌────────────────────────────────────────────┐
   │             JIT (cy run)              │         │             Build (cy build)               │
   │  lljit native ORC LLJIT + JITLink     │         │  In-process object emit & linker (lljit)   │
   │  zero-cost EH + dlopen dynamic        │         │  -> executable / object / static-archive / │
   │  .cylib / .cyd images -> call main()  │         │     shared-library / .cylib (+ .cyi)       │
   └───────────────────────────────────────┘         └────────────────────────────────────────────┘
```

## 2. 当前编译流程

### Stage 1: Lex/Parse

- 输入：`.cy` 源文件字符串。
- 输出：ANTLR4 CST。
- 语法定义：`cyc/grammar/definition/Cy.g4`。
- 自定义缩进 lexer 支持：`cyc/grammar/definition/CyLexerBase.py`。
- 预测模式：先用 ANTLR 的 SLL 模式。Cy 语法没有 parser action 和谓词，SLL 要么返回与 LL
  相同的语法树，要么报告语法错误；只有出错的程序才会用 LL 再解析一遍。编辑器诊断使用的
  `parse_collecting_errors()` 同理。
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
- 构造 type expression，如 primitive、tuple、`ref`、`cref`、`const`、`ptr`、`uref`、`vref`、array、variant 与泛型类类型（`HirGenericClassType`）；参数位专用的 `ilist[T]` 会解析为 `HirParam(type_annotation=HirGenericClassType("list", [T]), literal_list_only=True)`，而语言内建的定长数组/元组迭代器使用一等类型节点 `HirArrayIteratorType` 与 `HirTupleIteratorType`。

### Stage 3: 标准库 Prelude、Builtins 与 Imports

实现位置：`cyc/hir/modules.py`、`cyc/hir/std_prelude.py`、`cyc/cylib/loader.py`。

前端在 `load_semantic_hir()` 中完成：

- `inject_std_prelude()`：从预编译二进制归档 `stdlib/std.cylib` 加载公开声明（`slice`、`str`、`list`、`dict`、`set`、字典视图与迭代器；传入 `--no-std` / `load_std_prelude=False` 时跳过，例如 `tools/build_stdlib.py` 自举阶段）。声明的 `SourceSpan` 仅依据已校验的 `.cylib` 清单重映射至 `stdlib/std.cyi`，绝不读取磁盘上的 `.cyi` 文本。
- `inject_builtin_declarations()`：注入 `builtins/*.cy` 中可编译的 builtin HIR（如 `print.cy`）。
- 递归解析导入（`find_module()`）：在每个搜索目录内 `.cy` 源码优先于 `.cylib`；命中 `.cylib` 时先校验完整性，再从内嵌 `template` 分段物化到 `<CY_CACHE_DIR>/cylib-templates/<fingerprint>/`（同样绝不读取 `.cyi`）。
- 被导入模块自身的 `main` 函数不合并进当前可执行模块。

当前源码 import 模型仍将导入声明合并进编译图，尚未实现完整 Python 风格 package namespace；可复用的二进制库分发统一通过 `.cylib` 归档完成（详见 [`cylib-and-stdlib.zh-CN.md`](cylib-and-stdlib.zh-CN.md)）。

### Stage 4: HIR Semantic Analysis

实现位置：`cyc/hir/semantic_analysis/__init__.py`、`cyc/hir/const_eval.py`、`cyc/hir/semantic_analysis/monomorphize.py`。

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
- 泛型函数与泛型类实例化（包含 `Hashable` 约束以及 `cyc/hir/semantic_analysis/ptr_generic_intrinsics.py` 中的容器无关原语 `sizeof[T]`、`alignof[T]`、`ptr[T]`、`ptr_init[T]`、`ptr_destroy[T]`、`type_desc[T]`）。
- 默认参数/关键字参数相关展开。

第二轮 `NameResolver` 和 `TypeInferrer` 是必要的，因为 monomorphization 会生成新的 HIR 函数和表达式。

post-inference 不再执行 benchmark-specific canonicalization。Fibonacci 相邻 base case 由
LLVM O1/O2/O3 统一优化，并由 backend optimization gate 验证。前端只保留具有语言级语义或
通用 proof 的变换，避免源码形态白名单进入 HIR 主线。

HIR 到 backend 的稳定契约包括：

- `CanonicalTypeKey`：分别表达 semantic identity 与 storage ABI identity；`repr()` 仅用于诊断。
- `structural_type_key()`：类型的结构身份，用作 MIR lowering 与 codegen 中按类型记忆的表的键；分开构造的相等类型共享同一个键。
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

- 函数、class method lowering，以及跨标准库与用户泛型类统一传播的递归 `CallableStorageAbi` 元数据（`callable`、`ref`、`array`、`tuple`、`variant` 与带环检测的类 `fields`）。一个类型的 ABI 每张 class 表只解析一次（`CallableStorageAbiResolver`），模块可能提到的运行期 vref 目标每个模块只收集一次（`cyc/mir/runtime_vref_targets.py`）。
- 按需 lowering 模块中标准库 prelude 的定义（`cyc/mir/prelude_definition_demand.py`、`cyc/mir/mir_references.py`）。标准库 prelude 的函数和方法具有 internal linkage，只有在已 lowering 的 MIR 指名它时，或 codegen 按类型解析到它时才被 lowering；codegen 对模块用到的 class 的 `__del__`、`__hash__`、`__eq__` 和 `__assign__`，以及 `vref` 的见证表这样做。用户定义和 external 声明总是就地 lowering，linkage 不变。什么算作引用见 [`pipeline.zh-CN.md`](pipeline.zh-CN.md)。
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

实现位置：`cyc/codegen/llvm_gen.py`（通过 `cyc/codegen/ir_backend_provider.py` 与 `cyc/codegen/native_ir_provider.py` 提供可插拔 IR 生成）。

输入：`MirModule`。

输出：LLVM IR 模块文本（启用 `-g` 时同时生成 DWARF 调试信息与侧车 `CyDebugManifest`）。

主要任务：

- 声明所有 MIR 函数。
- 声明所有 grounded/native support 函数。
- 翻译 MIR basic blocks 和 instructions（包含零成本异常 `invoke` / `landingpad` / `resume`、`cyc/codegen/ptr_primitives_codegen.py` 中的指针与槽位生命周期指令，以及 `cyc/codegen/type_descriptor_codegen.py` 生成的去重 48 字节 `StdTypeDesc` 运行时类型描述符）。
- 将 `Opcode.CALL` 翻译成 LLVM `call`（位于活动 EH 作用域内时翻译为 `invoke`）。
- 通过 `cyc/codegen/debug_info_types.py` 在 `-g` 下发射 DWARF 调试类型，使用通用的 `HirPtrType` 指针映射与真实的源码级类名和字段（`str`、`list[T]`、`dict[K, V]`、`set[T]` 及所有用户泛型类）。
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

### Stage 7: 原生支持运行时与 Support 分层策略

C++ 原生支持源码位于 `support/`（`basic_types.cpp`、`_print.cpp`、`_time.cpp`、`eh.cpp`、`memory.cpp`、`vref.cpp` 及对应头文件，共 6 份实现源码、导出 45 个原生运行时符号），直接编译内置进原生 `lljit` 后端（`lljit/`）。`cyc/support_runtime_policy.py` 强制执行三层支持策略：

- **Tier A — Inline Primitives**：标记为 `GroundedFunction(kind=INLINE_PRIMITIVE, inline_policy=ALWAYS)` 的原语，由 `cyc/codegen/inline_builtins.py` 按需生成内部 `alwaysinline` IR，并在 O1–O3 后由 `cyc/optimization.py` 校验完全消除。
- **Tier B — Bitcode Fragments**：显式保留的策略边界（尚未实现），明确禁止退回隐藏的旧预编译支持库 IR 兜底路径。
- **Tier C — Native Runtime Symbols**：直接编译进 `lljit`，JIT 路径通过 `lljit.cy_support_runtime_symbols()` 解析进程符号，原生构建路径由内置 support 归档提供链接符号。`cyc/jit_backend.py` 会核验 `lljit` 内嵌的支持库源码哈希与 `support/` 一致，`cyc/support.py` 明确拒绝任何旧预编译支持库 IR 回退。

### Stage 8: LLVM 链接、`.cylib` 提供方与 Interface ABI 物化

实现位置：`cyc/support.py` 的 `link_support_into_module()` 与 `cyc/cylib/link_plan.py` 的 `CylibLinkPlan`。

当前不再通过 `llvmlite` 链接旧预编译支持库 IR 文件，`link_support_into_module()` 按顺序完成：

1. **按需链接 `stdlib/std.cylib`**：若主模块声明了未解析的 `std__*` 符号（且未通过 `--cylib-dynamic std` 强制切入 `.cyd` 动态轨），`std_provider_ir_for_linking()` 自动附加 `stdlib/std.cylib` 的预编译 `provider_ir`。
2. **Interface ABI 校验与查表物化**：汇总主模块、依赖模块和 `.cylib` provider IR 中的 `@interface` 清单（`cyc/interface_abi.py`），物化跨模块 `vref` witness 查找索引、静态/构造表与结果布局表。
3. **原生 IR 模块链接**：调用 `lljit.link_ir_modules()` 按指定优化等级合并主模块与依赖 / 静态 `.cylib` provider 的 LLVM IR。
4. **运行时策略与残留检查**：通过 `validate_native_runtime_symbols()` 核对所有外部运行时符号均由 `lljit.cy_support_runtime_symbols()` 提供，并运行 `assert_no_inline_primitive_calls()` 禁止 O1–O3 后残留 Tier A 调用。

### Stage 9: 原生 ORC LLJIT 执行与进程内原生构建

**JIT 路径（`cy run`）**：`cyc/support.py` 的 `execute_linked_ir()` -> `cyc/jit_backend.py` 的 `execute_linked_ir_with_lljit()`：

```text
linked LLVM IR
  -> CylibLinkPlan.bind_jit_lifecycle()   （在 @main 前后执行静态 .cylib 全局构造/析构）
  -> CylibLinkPlan.load_dynamic_images()  （dlopen 动态 .cylib 与强制动态 .cyd 缓存镜像）
  -> lljit.run_ir()                       （ORC LLJIT + JITLink + 原生零成本 EH）
  -> @main() 退出码
```

**构建驱动（`cyc/cache/`）**：两条路径在编译之前，`build_file()` / `run_file()` 先向 `BuildTarget` 询问先前产物是否仍然最新。编译器通过 `compile_file(..., input_sink=...)` 报告一次编译消费了什么（`cyc/compilation_inputs.py`）；驱动把这份报告、目标 key（选项、编译器分发指纹、原生工具链摘要）与产物摘要写进 `CY_CACHE_DIR/targets/` 下的构建戳，并在下一次构建时重新校验每个记录的文件、导入解析结果与产物。目标最新时输出 `Up to date:` 并跳过各编译阶段；`--force-build` 跳过判定，`--explain` 指出让目标过期的那项检查，`--verify-cache` 重建最新目标并比较结果，`cy cache` 负责维护缓存。详见 [`caching.zh-CN.md`](caching.zh-CN.md)。

**构建路径（`cy build`）**：`cyc/support_artifacts.py`、`cyc/build_backend.py` 与 `cyc/cylib/builder.py`：

- `--emit executable`（默认）、`--emit object`、`--emit static-archive`、`--emit shared-library`：通过 `lljit` 输出原生目标文件（`emit_object`），并由 `lljit` 内嵌链接器**在进程内**直接完成链接（`link_executable_in_process`、`create_static_archive_in_process`、`link_shared_library_in_process`），无需拉起外部 `clang++` 或系统 `ld` 子进程。静态 `.cylib` 目标文件与收敛后的 `.cyd` 对象直接参与链接，动态 `.cylib` 镜像则以动态库形式链接。
- `--emit cylib`（`--cylib-linkage static|dynamic`）：调用 `CylibBuilder` 打包统一 `.cylib` 归档（同时自动导出只读 `.cyi` 存根），并收敛所有 `--cylib-dynamic` 依赖，确保对外分发的库不依赖本地 `.cyd` 缓存。详见 [`cylib-and-stdlib.zh-CN.md`](cylib-and-stdlib.zh-CN.md)。

### 进程级状态：递归余量

编译器的各项遍历按程序的结构递归，递归深度取决于程序。在 CPython 默认的 1,000 帧上限下：

- 同一个表达式里嵌套约 14 层调用，构建 HIR 就会溢出：每层嵌套约占 70 个解释器栈帧。
- 类型推导顺着调用图走，因为推导一次调用会先把被调用函数的函数体推导完：函数标注了返回类型时每个函数约占 34 帧，没有标注时约 25 帧，调用链分别在约 29 个、约 40 个函数处溢出。
- MIR lowering 每层嵌套调用约占 8 帧，约 130 层嵌套调用处溢出。

这些都是合法程序，所以有三个入口各自申请递归余量：`cyc/hir/modules.py` 的 `build_hir()` 与 `load_semantic_hir()`，以及 `cyc/compiler.py` 的 `compile_file()` 和它的两个变体。它们都调用 `cyc/recursion_limit.py` 的 `ensure_recursion_headroom()`，把整个进程的递归上限抬到 100,000；已经更高的上限保持不变。程序用不到时，抬高的上限不花任何代价。之后不会再降回去：嵌入编译器的进程从它第一次加载或编译模块起沿用抬高的上限。语言服务器就是这样一个进程；调试适配器在子进程里运行 `cy build`，抬高只留在那个子进程里。

这是余量，不是修复。它把溢出点从约 29 个函数的调用链推到约 2,900 个，递归本身还在。更深的程序仍会以 CPython 的 `maximum recursion depth exceeded` 失败，这条消息不指向程序里的任何位置。要让编译器有自己定义的上限并给出诊断，需要把从 HIR 构建到类型推导的这些递归遍历改成显式的工作栈。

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
  -> primitive __str__ grounding 到 _int64_to_str / _bool_to_str / ...（返回 std.str）；str.__str__ 为 std.str 上的普通方法
  -> _print(str)（按与 std.str 一致的 16 字节 {ptr, len} ABI 传值）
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
  -> 通过 cyc/codegen/inline_builtins.py 生成内部 alwaysinline 函数体
  -> 经 LLVM O1/O2/O3 内联消除，并由 assert_no_inline_primitive_calls() 校验
```

`examples/arith.cy` 可用于检查这些操作是否都走 magic function grounding。

## 6. 模块系统与库产物现状

- 搜索路径主要包含当前编译文件所在目录和 `.`（除非指定 `--no-std`，默认自动注入 `stdlib/std.cylib` 作为标准库 prelude）。
- 在同一搜索目录中，普通 `.cy` 源码优先于 `.cylib` 提供方。
- 源码 import 会递归编译目标模块到 HIR 并将声明合并进当前编译图（被导入模块的 `main` 不会合并）。
- 打包分发统一使用 `.cylib` 归档（`--cylib-linkage static|dynamic`）、只读 `.cyi` 存根（编译器绝不读取）与可选的本地 `.cyd` 增量动态缓存（`--cylib-dynamic MODULE`）；详见 [`cylib-and-stdlib.zh-CN.md`](cylib-and-stdlib.zh-CN.md)。
- 完整 Python 风格 package namespace 与面向任意 `.cy` 源码模块的跨进程 `CacheManager` 尚未实现（源码模块目前使用进程内 `compiled` 字典缓存，而 `.cylib` 模板、`std` prelude HIR 与 `.cyd` 镜像均已在 `CY_CACHE_DIR` 下实现内容寻址磁盘缓存；`cyc/cache/` 下的目标级构建戳进一步让 `cy build` / `cy run` 跳过未变更的目标）。

## 7. 当前未完全实现或与旧设计不同的部分

旧版本设计文档中有一些内容现在尚未完全实现：

- 没有贯穿所有阶段的统一 `CompilationContext` 对象。
- 没有面向任意源码模块的完整跨进程持久化 `CacheManager` / `DepGraph` / `TemplateCache`（当前持久化缓存覆盖 `.cylib` 模板、`std` prelude HIR、依赖目标产物、`.cyd` 缓存和目标级构建戳；源码一旦变更仍会整程序重编）。
- 尚未实现 Tier B support bitcode fragment 物化器（当前主线由 Tier A inline primitive 与 Tier C 原生 `lljit` 运行时符号承担）。
- 尚未实现完整 Python 风格 package namespace 以及任意源码导入图的完整自动多 object 拆分。
- 没有完整 escape analysis pass，也没有 LLVM O0–O3 之外的自定义中端优化流水线。
- 跨 object `@interface` type-object 构造在调用方未知具体返回布局时仍保留受控边界（见 [`interface-abi.zh-CN.md`](interface-abi.zh-CN.md)）。
- `support/` 当前作为内嵌于 `lljit` 的最小原生支持/grounding 层，而高层标准类型（`slice`、`str`、`list`、`dict`、`set`、视图与迭代器）统一位于 `stdlib/std.cylib`。
- 没有编译器自己的递归深度上限：各递归遍历依赖入口为整个进程抬高的解释器递归余量（见第 2 节的“进程级状态：递归余量”）。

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
- TypeFlow return gate 的 gate 模式及其归一化位于 `cyc/typeflow_return_gate.py`，该模块不导入 `typeflow` 包中的任何内容，
  由 `typeflow.cy_bridge` 再导出。因此在 gate 关闭（默认）时编译从不加载引擎，而导入引擎的耗时约为一次小型编译的十分之一。

上述边界保持 HIR → MIR → LLVM 的语义所有权、zero-cost EH、payload ownership、cleanup 和 native/provider ABI 不变。
三个 composition root 的全部 feature collaborator 迁移、特殊长函数/大模块拆分和最终 BasedPyright warning 门禁仍是
重构待办，不因本快照而视为完成。
