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

### 3.8 运行时

| Opcode | 语法 | 说明 |
|--------|------|------|
| `ALLOC` | `d = alloc(T, count)` | 堆分配 → ref[T] |
| `DEALLOC` | `dealloc ptr` | 堆释放 |
| `LIST_NEW` | `d = list_new(T, values)` | 构造 heap-backed `list[T]` runtime handle |
| `LIST_APPEND` | `list_append(list, value)` | 追加元素 |
| `LIST_GET_ADDR` | `d = list_get_addr(list, index)` | 获取 list 元素地址 |
| `LIST_LEN` | `d = list_len(list)` | 读取 list 长度 |
| `LIST_SLICE` | `d = list_slice(list, start, stop, step)` | 构造 list 切片副本 |
| `LIST_SET_SLICE` | `list_set_slice(list, start, stop, step, rhs)` | list 切片赋值 |
| `DICT_NEW` | `d = dict_new(K, V, entries)` | 构造 heap-backed `dict[K, V]` runtime handle |
| `DICT_SET` | `dict_set(dict, key, value)` | 写入或覆盖 key 对应的 value |
| `DICT_GET_ADDR` | `d = dict_get_addr(dict, key)` | 获取 dict value 地址 |
| `DICT_KEY_ADDR` | `d = dict_key_addr(dict, index)` | 获取第 index 个已占用 key 的地址 |
| `DICT_CONTAINS` | `d = dict_contains(dict, key)` | key membership |
| `DICT_REMOVE` | `d = dict_remove(dict, key)` | 删除 key，返回是否存在并删除 |
| `DICT_LEN` | `d = dict_len(dict)` | 读取 dict 长度 |
| `SET_NEW` | `d = set_new(T, values)` | 构造 heap-backed `set[T]` runtime handle |
| `SET_ADD` | `set_add(set, value)` | 插入元素 |
| `SET_ELEM_ADDR` | `d = set_elem_addr(set, index)` | 获取第 index 个已占用元素的地址 |
| `SET_CONTAINS` | `d = set_contains(set, value)` | element membership |
| `SET_REMOVE` | `d = set_remove(set, value)` | 删除元素，返回是否存在并删除 |
| `SET_LEN` | `d = set_len(set)` | 读取 set 长度 |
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
| `ref[T]` | `T*` |
| `cref[T]` | `T*` (with dereferenceable attribute) |
| `str` | `{i8*, i64}` (ptr + len) |
| `list[T]` | opaque ptr (runtime handle) |
| `dict[K,V]` | opaque ptr (runtime handle) |
| `set[T]` | opaque ptr (runtime handle) |
| `uref` | `i8*` |
| `vref[T]` | `{i8*, {i8**, i64}*}` |
| `variant[A,B]` | `{i32, [max_size]}` (tag + union) |
| `array[T,N]` | `[N x T]` |
| `tuple[T1,T2]` | `{T1, T2}` |
| `const[T]` | same as `T` (compile-time only) |
| `NoneType` | `void*` (null) |
