> **语言 / Language**: [English](mir.md) · **简体中文**

# 中间层 IR (MIR) 规范

## 1. 设计目标

MIR 是 HIR 与 LLVM IR 之间的桥梁：

- **控制流图 (CFG)**：清晰的执行路径，便于 LLVM 映射
- **三地址码**：每条指令最多两个源操作数、一个目标
- **显式类型**：所有操作数有明确的 LLVM 类型
- **接近 LLVM IR**：1:1 映射减少 codegen 复杂度

---

## 2. 核心数据结构

### 2.1 MirModule

```python
@dataclass
class MirModule:
    name: str
    functions: list[MirFunction]
    global_vars: list[MirGlobal]
    type_defs: list[MirTypeDef]       # variant/class 的类型信息
```

`functions` 依次保存声明遍历顺序下的定义和 external 声明，其后是函数值、模块生命周期函数和嵌套函数。标准库 prelude 的定义只有在已 lowering 的代码引用它、codegen 按类型解析到它、或 `vref` 见证表需要它时才在其中；其余的根本不被 lowering（见 [`pipeline.zh-CN.md`](pipeline.zh-CN.md) 的 MIR Lowering 一节）。

### 2.2 MirFunction

```python
@dataclass
class MirFunction:
    name: str
    params: list[MirVar]
    return_type: MirType
    entry_block: MirBasicBlock
    blocks: list[MirBasicBlock]
    locals: list[MirVar]              # 局部变量 & 临时变量
    exc_handlers: list[MirExcHandler] # 异常处理表
```

### 2.3 MirBasicBlock

```python
@dataclass
class MirBasicBlock:
    label: str
    instructions: list[MirInstr]
    terminator: MirTerminator | None  # 终结指令 (br/ret)
    predecessors: list[str]           # 前驱基本块标签 (分析用)
```

标签在 `MirFunction` 内唯一。标签已被占用时，`MirFunction.new_block()` 追加 `_1`、`_2`……，并从该标签上次给出的后缀之后继续，所以无论函数里只有三个基本块，还是有嵌套表达式产生的数千个同名 cleanup 块，创建块的代价都相同。`MirFunction.local_by_name(name)` 返回第一个叫这个名字的 local（虚拟寄存器或入口块槽）；它的索引随 `locals` 增长而同步，使 cleanup lowering 的存储查找保持常数时间。

### 2.4 MirInstr (三地址码)

```python
@dataclass
class MirInstr:
    opcode: Opcode
    dest: MirVar | None        # 目标变量
    lhs: MirOperand | None     # 左操作数
    rhs: MirOperand | None     # 右操作数
```

### 2.5 MirOperand

```python
@dataclass
class MirOperand:
    kind: OperandKind          # VAR, CONST, GLOBAL
    value: Any                 # 具体值
    type: MirType
```

---

## 3. 指令集 (Opcode)

### 3.1 算术/逻辑

| Opcode | 语法 | 说明 |
|--------|------|------|
| `ADD` | `d = a + b` | 整数/浮点加法 |
| `SUB` | `d = a - b` | 减法 |
| `MUL` | `d = a * b` | 乘法 |
| `DIV` | `d = a / b` | 浮点除法 |
| `IDIV` | `d = a // b` | 整数除法 |
| `MOD` | `d = a % b` | 取模 |
| `AND` | `d = a & b` | 按位与 |
| `OR`  | `d = a \| b` | 按位或 |
| `XOR` | `d = a ^ b` | 按位异或 |
| `SHL` | `d = a << b` | 左移 |
| `SHR` | `d = a >> b` | 右移 |
| `NEG` | `d = -a` | 取负 |

这些 numeric opcode 不是用户可见 primitive operator 的默认 lowering 入口。当前用户源码中的 primitive `+`、`-`、`*`、`/`、`//`、`%`、比较、位运算和 shift 应先经过 HIR overload / grounding resolution；无用户 overload 时，MIR 以 `Opcode.CALL` 调用 `GroundedFunction(kind=INLINE_PRIMITIVE, inline_policy=ALWAYS)`，例如 `_add_int64_int64`。LLVM codegen 会在该 grounded call 实际出现时按需生成 internal `alwaysinline` body，O1/O2/O3 后 residual checker 要求该 call 完全消失。

numeric opcode 仍可用于 compiler-internal 低级构造、inline builtin body 内部、地址/索引/offset 计算，或明确标注的 legacy fallback。新增用户语义路径时不应直接落到这些 opcode。

### 3.2 比较

| Opcode | 语法 | 说明 |
|--------|------|------|
| `CMP_EQ` | `d = a == b` | 等于 |
| `CMP_NE` | `d = a != b` | 不等于 |
| `CMP_LT` | `d = a < b` | 小于 |
| `CMP_LE` | `d = a <= b` | 小于等于 |
| `CMP_GT` | `d = a > b` | 大于 |
| `CMP_GE` | `d = a >= b` | 大于等于 |

### 3.3 内存

| Opcode | 语法 | 说明 |
|--------|------|------|
| `ALLOCA` | `d = alloca T` | 栈上分配 |
| `LOAD` | `d = load ptr` | 加载 |
| `STORE` | `store val, ptr` | 存储 |
| `PTR_ADD` | `d = ptr + offset` | `ref[T] +/- int64` typed GEP |
| `PTR_DIFF` | `d = left - right` | `ref[T] - ref[T]`，返回按 `sizeof(T)` 归一化后的元素距离 |
| `DEREF` | `d = deref ptr` | 解引用 ref |
| `ADDR_OF` | `d = addr_of var` | 取地址 |

### 3.4 控制流

| Opcode | 语法 | 说明 |
|--------|------|------|
| `BR` | `br label` | 无条件跳转 |
| `BR_COND` | `br cond, label1, label2` | 条件跳转 |
| `RET` | `ret val` | 返回 |
| `RET_VOID` | `ret` | 无返回值 |

### 3.5 函数调用

| Opcode | 语法 | 说明 |
|--------|------|------|
| `CALL` | `d = call func(args)` | 普通调用 |
| `CALL_INDIRECT` | `d = call_indirect func_ptr(args)` | 间接调用 (虚函数) |

### 3.6 类型操作

| Opcode | 语法 | 说明 |
|--------|------|------|
| `TRUNC` | `d = trunc a to T` | 整数截断 (int64→int32) |
| `EXT` | `d = ext a to T` | 整数扩展 |
| `SITOFP` | `d = sitofp a` | 有符号整数→浮点 |
| `FPTOSI` | `d = fptosi a` | 浮点→有符号整数 |
| `BITCAST` | `d = bitcast a to T` | 位重解释 |

### 3.7 异常

| Opcode | 语法 | 说明 |
|--------|------|------|
| `LANDINGPAD` | `d = landingpad` | 异常 landing pad |
| `RESUME` | `resume exc` | 继续传播异常 |
| `THROW` | `throw exc` | 抛出异常 |
| `EH_SLOT_STORE` | `eh_slot_store value, slot` | 把异常的一个值存进函数级的槽，供多个 landing pad 接续进入的 cleanup 体使用 |
| `EH_SLOT_LOAD` | `d = eh_slot_load slot` | cleanup 体继续传播或重新抛出异常之前，把异常的值从槽里读回来 |

### 3.8 运行时、裸指针与容器无关原语

`list[T]`、`dict[K, V]`、`set[T]`、`str`、`slice`、字典视图及迭代器不再拥有专用 MIR 容器指令，统一降低为普通标准库类方法调用（`Opcode.CALL`）、容器无关的指针/布局/类型描述符指令，以及类驱动的 RAII 清理。`MirVar` 统一携带递归 `CallableStorageAbi` 元数据（`callable`、`ref`、`array`、`tuple`、`variant` 与带环检测的 `HirClass` `fields`），同等覆盖标准库容器与用户类。

| Opcode | 语法 | 说明 |
|--------|------|------|
| `RAW_ALLOC` / `RAW_REALLOC` / `RAW_DEALLOC` | `d = raw_alloc(T, count)` | 支撑 `alloc`/`realloc`/`dealloc` 与 `ptr[T]` 的堆分配/扩容/释放 |
| `SIZEOF` / `ALIGNOF` | `d = sizeof(T)` / `alignof(T)` | 编译期目标 ABI 大小与对齐字节数 |
| `TYPE_DESC` | `d = type_desc(T)` | 获取去重 48 字节 `StdTypeDesc` 运行时类型描述符地址 |
| `PTR_MEMCPY` / `PTR_MEMMOVE` | `ptr_memcpy(dst, src, n)` | 容器无关内核使用的块内存拷贝/搬移 |
| `PTR_ZERO_SLOT` / `PTR_DESTROY` | `ptr_destroy(dst)` | 未初始化槽位清零与已初始化槽位析构 |
| `SLICE_NEW` | `d = slice_new(...)` | 由 `a:b:c` 切片字面量构造 `std.slice` 值 |
| `CALLABLE_COPY` / `CALLABLE_FREE` | `callable_copy` / `callable_free` | clean callable ABI 下的闭包环境拷贝与释放 |
| `VARIANT_NEW` | `d = variant_new(value, tag)` | 构造 `{tag, data}` variant 值 |
| `VARIANT_TAG` | `d = variant_tag(v)` | 读取 variant member tag |
| `VARIANT_TYPE_ID` | `d = variant_type_id(v)` | 根据 tag 映射到实际 member 的稳定 type id |
| `VREF_CONSTRUCT` | `d = vref_construct(obj, target, actual)` | 构造 `{object pointer, vtable pointer}` |
| `VREF_CALL` | `d = vref_call(v, method_idx, args)` | 通过 vtable slot 调用方法 |

---

## 4. HIR → MIR Lowering 规则

### 4.1 变量声明

```
HIR:  x: int64 = 42
MIR:  %x = alloca i64
      store i64 42, %x
```

### 4.2 二元运算

```
HIR:  z = x + y
MIR:  %t1 = load %x
      %t2 = load %y
      %t3 = call @_add_int64_int64(%t1, %t2)
      store %t3, %z
```

如果 `x` / `y` 的类型有用户 `__add__` overload，则 call target 是用户方法 symbol；只有无用户 overload 的 primitive fallback 才指向 grounded inline builtin。后端可以在 O0 保留 internal `alwaysinline` call，优化后必须退化为 LLVM 原生 `add` / `fadd` 等指令。

### 4.3 if/else

```
HIR:  if x > 0:
          a = 1
      else:
          a = 2

MIR:  %cond = load %x
      %cmp = cmp_gt %cond, 0
      br_cond %cmp, then_block, else_block

then_block:
      store i64 1, %a
      br merge_block

else_block:
      store i64 2, %a
      br merge_block

merge_block:
      ...
```

### 4.4 函数调用

```
HIR:  result = foo(a, b)

MIR:  %t1 = load %a
      %t2 = load %b
      %t3 = call @foo(%t1, %t2)
      store %t3, %result
```

### 4.5 variant tag/type 查询

```
HIR:  isinstance(value, int64)   # value: int64 | float64
HIR:  type(value)

MIR:  %tag = variant_tag %value
      %is_int = cmp_eq %tag, 0
      %type_id = variant_type_id %value
```

variant 方法派发仍属于后续工作；当前已支持 `{tag, data}` 构造、tag 查询和 type id 查询。

### 4.6 可能 unwind 的调用与 cleanup

可能 unwind 的调用会变成带 normal 边和 unwind 边的 invoke（`MirInvokeTerminator`）。在控制流不需要运行时 cleanup 栈的函数里（`cyc/mir/dynamic_cleanup.py` 的 `function_needs_dynamic_cleanup`），异常 region 之外调用时仍有 owned 值存活的调用点会 unwind 到一个 landing pad，该 pad 按逆序销毁所有存活的 cleanup 条目，然后 resume 异常，或把它 rethrow 给外层 region；在 `main` 里这个 region 是未捕获异常的处理者。存活值相同、所有权状态也相同的调用点需要同样的销毁，所以它们共用一个 pad（`cyc/mir/cleanup_landing_pads.py`）：只要 pad 覆盖的条目没有变化、此后新增的条目在这里都不销毁任何东西，后来的调用就可以用这个 pad。只有 class 值参与描述，所以调用时还有 owned 的 tuple、array、variant 或 callable 存活的调用点会有自己的 pad，它不服务于其他调用；构造函数一旦初始化了字段也是如此。带 `finally` 子句的 `try` 块里，各调用共用这个块的 landing pad，它在块结束时生成；只有 `except` 子句的 `try` 块里，各调用点仍有自己的 pad，由它 rethrow 给处理者。

容器字面量从 `__init__` 之后起就是 owned 的，早于其元素的 lowering，所以在它存活期间发出的每个可能 unwind 的调用都会释放它。对于 `total = g([g([… g([x]) …])])` 这样的嵌套调用，每一层的字面量在内层 lowering 期间都存活，最内层调用返回之后所有字面量也都存活。如果每层一个 pad、各自释放它的调用点处存活的所有字面量，cleanup 仍会随嵌套深度的平方增长，所以 destruction 的共享不限于需要同一个 pad 的调用点：调用点处存活的值比某个已有 pad 释放的多时，它得到的新 pad 只释放多出来的那些值，然后接续进入那个 pad 的 cleanup 体，由 cleanup 体释放其余的值并只结束一次异常。这样每层只剩一个小 pad：嵌套 50 层时 `main` 约有 1,500 条 MIR 指令，而每层一个 pad、各自释放全部字面量时约有 7,500 条，每个调用点一个 pad 时约有 51,500 条。正常路径仍是线性的。每一处销毁都是可达的：外层各 list 已经分配，内层调用抛异常时必须释放。在只有 `except` 子句的 `try` 块里、在 `except` 体里以及在 `finally` 体里，同样的嵌套调用占用的指令数相同。因为还有别的种类的 owned 值存活、pad 无法服务于其他调用的调用点，也仍然接续进入更早的 pad，并把那个值留在自己的 pad 里释放。

pad 在第一次被别的 pad 接续进入时被拆开（`cyc/mir/cleanup_landing_pads.py` 的 `separate_cleanup_landing_pad_body`）。`landingpad` 必须是所在块的第一条指令，所以 pad 所在的块保留 landing pad 和一段 prologue，prologue 把异常的一个值存进函数级的槽（`EH_SLOT_STORE`）；destruction 挪进一个新块，块名是 pad 的块名加 `_body`。pad 结束异常的地方先把值从槽里读回来（`EH_SLOT_LOAD`），因为异常可能是从这条链上任何一个 landing pad 进来的。各 pad 都 resume 的链存的是 landing pad 的结果；各 pad 都 rethrow 的链存的是各自的 pad 开始 catch 时得到的异常，这样链尾结束的那个 catch 正是进入的 pad 开始的那个。在 LLVM IR 里，这些槽是 entry 块开头的 alloca，即 `cleanup_landing_pad_slot` 和 `cleanup_caught_exception_slot`，只有存在 pad 接续进入另一个 pad 的函数才会得到一个。没有被接续进入的 pad 不会被拆开，也没有槽。

按值传递的 class 实参会被求值到一个 snapshot 槽里，由调用方守卫，直到该调用取得所有权。调用之前生成的 landing pad 会检查这个守卫，因为后面的实参可能抛异常。从该调用起，cleanup 会跳过这个 snapshot，该调用本身也可以 unwind 到 snapshot 存在之前记录的 pad。只要调用的 pad 是随调用本身生成的，这一点就成立：在异常 region 之外、只有 `except` 子句的 `try` 块里、`except` 体里，在 `finally` region 之内也是如此。以后才填充的 pad（包括 `try` 块的 unmatched 路径和外层 `finally` 的 cleanup）只会在该调用的 pad 释放完调用方仍拥有的值之后运行。带 `finally` 子句时守卫要保留：块里的各调用共用这个块的 landing pad，它在块结束时才生成，同时服务于释放之前的调用。

`finally` 子句的函数体在 `try` 块 lowering 完之后，还会为到达该子句的异常再 lowering 一遍。`try` 语句处在 `except` 体里时，`try` 块里的调用先 unwind 到 `finally`，而不是到 `except` 体的 cleanup pad 把它跳过（和带 `except` 子句的 `try` 一样）；之后离开 `try` 语句的异常仍然走到那个 pad。嵌套在该块里的 `try`，其 handler 照样先处理自己 catch 到的异常，所以它抛出的异常会先结束那个异常。此时 `try` 块在异常抛出时拥有的临时值仍然归它所有，所以这一份的 cleanup 列表以这些值开头。这一份还保留函数体里拥有资源的变量：它们是在函数体为正常路径 lowering 时注册的，而只有已注册的变量才会在被赋值时重新压入 cleanup 栈。函数体里可能 unwind 的调用有自己的 pad：先销毁函数体的临时值，再销毁 `try` 块的临时值，然后转到函数体的 landing pad。这个 pad 在函数体 lowering 之前生成，用来结束函数体为之运行的那个异常；如果那个异常本来要离开函数，它还负责销毁局部变量，然后让函数体抛出的异常继续传播。函数体里离开 `try` 语句的 `raise`、`return`、`break` 或 `continue` 先结束函数体为之运行的那个异常；仍然被拥有的值在该语句离开时销毁，该语句随后抛出的异常继续传给 `try` 语句外层的 region。只离开函数体自身循环的 `break` 或 `continue` 什么都不结束：函数体继续执行，它的异常保持 pending。`break` 或 `continue` 只有在离开外层 handler 时才结束那个 handler catch 到的异常，也就是它离开的循环套在 handler 外面的时候。没有调用直接 unwind 到函数体的 pad，函数体里的语句结束了那个异常之后也没有调用能到达它，所以函数体抛出的异常既不会让函数体再运行一遍，也不会把那个异常再结束一次。`try` 块里的裸 `raise` 仍然被拒绝；嵌套在该块里的 `try`，其 `except` 体里的裸 `raise` 交给那个 `try` 自己的检查。

---

## 5. LLVM 类型映射

| Cy 类型 | LLVM 类型 |
|---------|----------|
| `int8` | `i8` |
| `int16` | `i16` |
| `int32` | `i32` |
| `int64` | `i64` |
| `uint8..uint64` | `i8..i64` |
| `float32` | `float` |
| `float64` | `double` |
| `bool` | `i1` |
| `ref[T]` / `ptr[T]` | `ptr`（codegen 维护指向类型元数据） |
| `cref[T]` | `ptr`（只读引用视图） |
| `str` (`std.str`) | `{ptr, i64}`（16 字节内联 `{ data, len }`） |
| `list[T]` (`std.list`) | `{ptr, i64, i64}`（24 字节内联 `{ __data, __len, __cap }`） |
| `dict[K, V]` (`std.dict`) | `{ptr, ptr, ptr, i64, i64}`（40 字节内联 `{ __keys, __values, __states, __len, __cap }`） |
| `set[T]` (`std.set`) | `{ptr, ptr, i64, i64}`（32 字节内联 `{ __elems, __states, __len, __cap }`） |
| `uref` | `i8*` |
| `vref[T]` | `{i8*, {i8**, i64}*}` |
| `variant[A,B]` | `{i32, [max_size]}` (tag + union) |
| `array[T,N]` | `[N x T]` |
| `tuple[T1,T2]` | `{T1, T2}` |
| `const[T]` | same as `T` (compile-time only) |
| `NoneType` | `void*` (null) |
