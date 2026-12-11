> **Language**: **English** · [简体中文](mir.zh-CN.md)

# Mid-Level IR (MIR) Specification

## 1. Design Goals

MIR bridges HIR and LLVM IR:

- **Control-Flow Graph (CFG)**: explicit execution paths that map cleanly to LLVM.
- **Three-address code**: at most two source operands and one destination per instruction.
- **Explicit types**: every operand carries a concrete LLVM-mappable type.
- **Close to LLVM IR**: near-1:1 correspondence keeps codegen straightforward.

---

## 2. Core Data Structures

### 2.1 MirModule

```python
@dataclass
class MirModule:
    name: str
    functions: list[MirFunction]
    global_vars: list[MirGlobal]
    type_defs: list[MirTypeDef]       # Type metadata for variants/classes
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
    locals: list[MirVar]              # Local variables and temporaries
    exc_handlers: list[MirExcHandler] # Exception handler table
```

### 2.3 MirBasicBlock

```python
@dataclass
class MirBasicBlock:
    label: str
    instructions: list[MirInstr]
    terminator: MirTerminator | None  # Terminator instruction (br/ret)
    predecessors: list[str]           # Predecessor block labels (for analysis)
```

### 2.4 MirInstr (Three-Address Code)

```python
@dataclass
class MirInstr:
    opcode: Opcode
    dest: MirVar | None        # Destination variable
    lhs: MirOperand | None     # Left operand
    rhs: MirOperand | None     # Right operand
```

### 2.5 MirOperand

```python
@dataclass
class MirOperand:
    kind: OperandKind          # VAR, CONST, GLOBAL
    value: Any                 # Concrete value
    type: MirType
```

---

## 3. Instruction Set (Opcode)

### 3.1 Arithmetic and Bitwise

| Opcode | Syntax | Description |
|--------|--------|-------------|
| `ADD` | `d = a + b` | Integer/floating-point addition |
| `SUB` | `d = a - b` | Subtraction |
| `MUL` | `d = a * b` | Multiplication |
| `DIV` | `d = a / b` | Floating-point division |
| `IDIV` | `d = a // b` | Integer division |
| `MOD` | `d = a % b` | Modulo |
| `AND` | `d = a & b` | Bitwise AND |
| `OR`  | `d = a \| b` | Bitwise OR |
| `XOR` | `d = a ^ b` | Bitwise XOR |
| `SHL` | `d = a << b` | Shift left |
| `SHR` | `d = a >> b` | Shift right |
| `NEG` | `d = -a` | Negation |

These numeric opcodes are not the default lowering entry point for user-visible primitive operators. Primitive `+`, `-`, `*`, `/`, `//`, `%`, comparisons, bitwise operations, and shifts in user source first go through HIR overload/grounding resolution; when no user overload applies, MIR emits `Opcode.CALL` targeting a `GroundedFunction(kind=INLINE_PRIMITIVE, inline_policy=ALWAYS)` such as `_add_int64_int64`. LLVM codegen emits an internal `alwaysinline` body on demand when that grounded call appears, and after O1/O2/O3 the residual checker requires the call to be completely eliminated.

Numeric opcodes remain valid for compiler-internal low-level constructs, inline builtin bodies, address/index/offset calculations, or explicitly marked legacy fallbacks. New user-visible semantic paths must not lower directly to these opcodes.

### 3.2 Comparison

| Opcode | Syntax | Description |
|--------|--------|-------------|
| `CMP_EQ` | `d = a == b` | Equal |
| `CMP_NE` | `d = a != b` | Not equal |
| `CMP_LT` | `d = a < b` | Less than |
| `CMP_LE` | `d = a <= b` | Less than or equal |
| `CMP_GT` | `d = a > b` | Greater than |
| `CMP_GE` | `d = a >= b` | Greater than or equal |

### 3.3 Memory

| Opcode | Syntax | Description |
|--------|--------|-------------|
| `ALLOCA` | `d = alloca T` | Stack allocation |
| `LOAD` | `d = load ptr` | Memory load |
| `STORE` | `store val, ptr` | Memory store |
| `PTR_ADD` | `d = ptr + offset` | `ref[T] +/- int64` typed GEP |
| `PTR_DIFF` | `d = left - right` | `ref[T] - ref[T]`, returning element distance scaled by `sizeof(T)` |
| `DEREF` | `d = deref ptr` | Dereference `ref` |
| `ADDR_OF` | `d = addr_of var` | Take address |

### 3.4 Control Flow

| Opcode | Syntax | Description |
|--------|--------|-------------|
| `BR` | `br label` | Unconditional branch |
| `BR_COND` | `br cond, label1, label2` | Conditional branch |
| `RET` | `ret val` | Return value |
| `RET_VOID` | `ret` | Return void |

### 3.5 Function Calls

| Opcode | Syntax | Description |
|--------|--------|-------------|
| `CALL` | `d = call func(args)` | Direct call |
| `CALL_INDIRECT` | `d = call_indirect func_ptr(args)` | Indirect call (virtual dispatch) |

### 3.6 Type Conversions

| Opcode | Syntax | Description |
|--------|--------|-------------|
| `TRUNC` | `d = trunc a to T` | Integer truncation (`int64` -> `int32`) |
| `EXT` | `d = ext a to T` | Integer extension |
| `SITOFP` | `d = sitofp a` | Signed integer to floating-point |
| `FPTOSI` | `d = fptosi a` | Floating-point to signed integer |
| `BITCAST` | `d = bitcast a to T` | Bitwise reinterpretation |

### 3.7 Exceptions

| Opcode | Syntax | Description |
|--------|--------|-------------|
| `LANDINGPAD` | `d = landingpad` | Exception landing pad |
| `RESUME` | `resume exc` | Resume exception propagation |
| `THROW` | `throw exc` | Throw exception |

### 3.8 Runtime Operations

| Opcode | Syntax | Description |
|--------|--------|-------------|
| `ALLOC` | `d = alloc(T, count)` | Heap allocation -> `ref[T]` |
| `DEALLOC` | `dealloc ptr` | Heap deallocation |
| `LIST_NEW` | `d = list_new(T, values)` | Construct heap-backed `list[T]` runtime handle |
| `LIST_APPEND` | `list_append(list, value)` | Append element |
| `LIST_GET_ADDR` | `d = list_get_addr(list, index)` | Get address of `list` element |
| `LIST_LEN` | `d = list_len(list)` | Read `list` length |
| `LIST_SLICE` | `d = list_slice(list, start, stop, step)` | Construct a `list` slice copy |
| `LIST_SET_SLICE` | `list_set_slice(list, start, stop, step, rhs)` | `list` slice assignment |
| `DICT_NEW` | `d = dict_new(K, V, entries)` | Construct heap-backed `dict[K, V]` runtime handle |
| `DICT_SET` | `dict_set(dict, key, value)` | Insert or overwrite value for `key` |
| `DICT_GET_ADDR` | `d = dict_get_addr(dict, key)` | Get address of `dict` value |
| `DICT_KEY_ADDR` | `d = dict_key_addr(dict, index)` | Get address of the `index`-th occupied key |
| `DICT_CONTAINS` | `d = dict_contains(dict, key)` | Key membership check |
| `DICT_REMOVE` | `d = dict_remove(dict, key)` | Remove `key`, returning whether it existed and was removed |
| `DICT_LEN` | `d = dict_len(dict)` | Read `dict` length |
| `SET_NEW` | `d = set_new(T, values)` | Construct heap-backed `set[T]` runtime handle |
| `SET_ADD` | `set_add(set, value)` | Insert element |
| `SET_ELEM_ADDR` | `d = set_elem_addr(set, index)` | Get address of the `index`-th occupied element |
| `SET_CONTAINS` | `d = set_contains(set, value)` | Element membership check |
| `SET_REMOVE` | `d = set_remove(set, value)` | Remove element, returning whether it existed and was removed |
| `SET_LEN` | `d = set_len(set)` | Read `set` length |
| `VARIANT_NEW` | `d = variant_new(value, tag)` | Construct `{tag, data}` variant value |
| `VARIANT_TAG` | `d = variant_tag(v)` | Read variant member tag |
| `VARIANT_TYPE_ID` | `d = variant_type_id(v)` | Map tag to the active member's stable type ID |
| `VREF_CONSTRUCT` | `d = vref_construct(obj, target, actual)` | Construct `{object pointer, vtable pointer}` |
| `VREF_CALL` | `d = vref_call(v, method_idx, args)` | Invoke method through a vtable slot |

---

## 4. HIR -> MIR Lowering Rules

### 4.1 Variable Declaration

```
HIR:  x: int64 = 42
MIR:  %x = alloca i64
      store i64 42, %x
```

### 4.2 Binary Operations

```
HIR:  z = x + y
MIR:  %t1 = load %x
      %t2 = load %y
      %t3 = call @_add_int64_int64(%t1, %t2)
      store %t3, %z
```

If the types of `x` and `y` define a user `__add__` overload, the call target is the user method symbol; only the primitive fallback without a user overload targets the grounded inline builtin. The backend may keep the internal `alwaysinline` call at O0, and optimization must lower it into native LLVM `add` / `fadd` instructions.

### 4.3 `if`/`else`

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

### 4.4 Function Call

```
HIR:  result = foo(a, b)

MIR:  %t1 = load %a
      %t2 = load %b
      %t3 = call @foo(%t1, %t2)
      store %t3, %result
```

### 4.5 Variant Tag and Type Queries

```
HIR:  isinstance(value, int64)   # value: int64 | float64
HIR:  type(value)

MIR:  %tag = variant_tag %value
      %is_int = cmp_eq %tag, 0
      %type_id = variant_type_id %value
```

Variant method dispatch remains future work; `{tag, data}` construction, tag queries, and type ID queries are currently supported.

---

## 5. LLVM Type Mapping

| Cy Type | LLVM Type |
|---------|-----------|
| `int8` | `i8` |
| `int16` | `i16` |
| `int32` | `i32` |
| `int64` | `i64` |
| `uint8..uint64` | `i8..i64` |
| `float32` | `float` |
| `float64` | `double` |
| `bool` | `i1` |
| `ref[T]` | `T*` |
| `cref[T]` | `T*` (with `dereferenceable` attribute) |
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
