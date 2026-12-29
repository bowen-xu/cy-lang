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

`functions` holds the definitions and the external declarations in the order of the declaration walk, followed by the function values, the module lifecycle functions and the nested functions. A definition of the standard-library prelude is in it only when the lowered code refers to it, when codegen resolves it from a type, or when a `vref` witness table needs it; the other ones are not lowered at all ([`pipeline.md`](pipeline.md), MIR Lowering).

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

Labels are unique within a `MirFunction`. `MirFunction.new_block()` appends `_1`, `_2`, … when a label is taken and resumes after the last suffix it handed out for that label, so creating a block costs the same in a function with three blocks as in one with the thousands of same-named cleanup blocks that nested expressions produce. `MirFunction.local_by_name(name)` returns the first local (virtual register or entry-block slot) with that name; its index follows `locals` as the list grows, which keeps the storage lookups of cleanup lowering constant time.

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
| `EH_SLOT_STORE` | `eh_slot_store value, slot` | Keep a value of the exception in a slot of the function, for a cleanup body that several landing pads continue into |
| `EH_SLOT_LOAD` | `d = eh_slot_load slot` | Read back the value of the exception before a cleanup body resumes or rethrows |

### 3.8 Runtime, Pointer, and Container-Neutral Operations

`list[T]`, `dict[K, V]`, `set[T]`, `str`, `slice`, views, and their iterators no longer have container-specific MIR opcodes; they lower to ordinary class method calls (`Opcode.CALL`), container-neutral pointer/layout/type-descriptor opcodes, and class-driven RAII cleanup. `MirVar` carries recursive `CallableStorageAbi` metadata (`callable`, `ref`, `array`, `tuple`, `variant`, and cycle-guarded `HirClass` `fields`) uniformly across stdlib and user classes.

| Opcode | Syntax | Description |
|--------|--------|-------------|
| `RAW_ALLOC` / `RAW_REALLOC` / `RAW_DEALLOC` | `d = raw_alloc(T, count)` | Heap allocation/reallocation/deallocation backing `alloc`/`realloc`/`dealloc` and `ptr[T]` |
| `SIZEOF` / `ALIGNOF` | `d = sizeof(T)` / `alignof(T)` | Compile-time target ABI size and alignment |
| `TYPE_DESC` | `d = type_desc(T)` | Address of deduplicated 48-byte `StdTypeDesc` runtime descriptor |
| `PTR_MEMCPY` / `PTR_MEMMOVE` | `ptr_memcpy(dst, src, n)` | Bulk memory copy/move for container-neutral cores |
| `PTR_ZERO_SLOT` / `PTR_DESTROY` | `ptr_destroy(dst)` | Uninitialized slot zeroing and initialized slot destruction |
| `SLICE_NEW` | `d = slice_new(...)` | Construct `std.slice` value from `a:b:c` literal syntax |
| `CALLABLE_COPY` / `CALLABLE_FREE` | `callable_copy` / `callable_free` | Closure environment copy/release on clean callable ABI |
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

### 4.6 Calls That May Unwind and Cleanup

A call that may unwind becomes an invoke with a normal edge and an unwind edge (`MirInvokeTerminator`). In a function whose control flow does not need the runtime cleanup stack (`function_needs_dynamic_cleanup` in `cyc/mir/dynamic_cleanup.py`), a call site outside an exception region that has owned values alive unwinds to a landing pad that destroys every live cleanup entry in reverse order, then resumes the exception or rethrows it to the enclosing region; in `main` that region is the uncaught-exception handler. Call sites that have the same values alive in the same ownership state need the same destruction, so they share one pad (`cyc/mir/cleanup_landing_pads.py`): a pad serves a later call while the entries it covers are unchanged and every entry added since would release nothing there. Only class values are described, so a call site with an owned tuple, array, variant or callable alive gets a pad of its own, which serves no other call, and so does a constructor once it has initialized a field. The calls of a `try` block that has a `finally` clause share the landing pad of the block, which is emitted when the block ends; the calls of a `try` block with `except` clauses only get a pad each, which rethrows to the handler.

A container literal is owned from its `__init__` on, before its elements are lowered, so every may-unwind call made while it is alive releases it. With nested calls such as `total = g([g([… g([x]) …])])`, the literal of each level is alive while the inner levels are lowered and all literals are alive once the innermost call returns. A pad per level that released every literal alive at its calls would still make the cleanup grow with the square of the nesting depth, so the destruction is shared beyond the call sites that need the same one: a call site that owns what an earlier pad releases plus newer values gets a pad that releases only the newer values and then continues into the body of the earlier pad, which releases the rest and ends the exception once. That leaves one small pad per level: 50 levels take about 1,500 MIR instructions in `main`, where a pad per level that released every literal took about 7,500 and a pad per call site about 51,500. The normal path stays linear. Each destruction is reachable: the outer lists are allocated and have to be released when an inner call raises. Inside a `try` block with `except` clauses, in an `except` body and in a `finally` body, the nested calls take as many instructions. A call site whose pad can serve no other call, because another kind of owned value is alive, still continues into an earlier pad and releases that value itself.

A pad is split the first time another one continues into it (`separate_cleanup_landing_pad_body` in `cyc/mir/cleanup_landing_pads.py`). A `landingpad` has to stay the first instruction of its block, so the block of the pad keeps the landing pad and a prologue that stores a value of the exception in a slot of the function (`EH_SLOT_STORE`), and the destruction moves to a new block named after the pad with `_body`. Where the pad ends the exception it loads the value back first (`EH_SLOT_LOAD`), because the exception may have entered through any landing pad of the chain. A chain whose pads resume stores the result of the landing pad; a chain whose pads rethrow stores the exception each pad began a catch for, so that the one catch the chain ends is the one its pad began. In LLVM IR the slots are allocas at the start of the entry block, `cleanup_landing_pad_slot` and `cleanup_caught_exception_slot`, and a function gets one only when one of its pads continues into another. A pad that no pad continues into is not split and has no slot.

A by-value class argument is evaluated into a snapshot slot that the caller guards until the call takes ownership of it. Landing pads emitted before the call test that guard, because a later argument may raise. From the call on, cleanup skips the snapshot, and the call itself can unwind to a pad recorded before the snapshot existed. This holds wherever a call gets its pad with the call itself: outside an exception region, in a `try` block with `except` clauses and in an `except` body, also below a `finally` region. A pad that is filled in later, the unmatched path of the `try` block or the cleanup of the enclosing `finally` included, runs only after the pad of the call has released what the caller still owned. With a `finally` clause the guard stays: the calls of the block share its landing pad, which is emitted when the block ends and also serves the calls made before the release.

The body of a `finally` clause is lowered a second time for an exception that reaches the clause, once the `try` block has been lowered. When the `try` statement is in the body of a handler, a call of the `try` block unwinds to the `finally` and not to the cleanup pad of the handler, which would skip it, as for a `try` with `except` clauses; what then leaves the `try` statement still goes to that pad. A handler of a `try` nested in the block consumes its own catch all the same, so what it raises ends the exception it caught first. The block still owns the temporaries it owned when the exception was raised, so the cleanup list of that copy starts with them. The copy also keeps the variables of the body that own a resource: they were registered when the body was lowered for the normal path, and only a registered variable is put back on the cleanup stack when it is stored into. A call of the body that may unwind gets a pad of its own, which destroys the temporaries of the body and then those of the block and continues to the landing pad of the body. That pad is emitted before the body is lowered: it ends the exception the body ran for, destroys the locals when that exception was on its way out of the function, and lets the exception the body raised go on. A `raise`, `return`, `break` or `continue` in the body that leaves the `try` statement ends the exception the body ran for first; the values that are still owned are destroyed as the statement leaves, and what the statement then raises goes on to the region around the `try` statement. A `break` or `continue` that leaves only a loop of the body itself ends nothing: the body goes on and its exception stays pending. It ends the exception a handler around it caught only when it leaves that handler, which it does when the loop it leaves lies around the handler. No call unwinds to the pad of the body directly, and no call reaches it once a statement of the body ended the exception, so an exception raised by the body can neither start the body a second time nor end that exception a second time. A bare `raise` in the block of a `try` is still refused; in a handler of a `try` nested in the block it is left to that `try`.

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
| `ref[T]` / `ptr[T]` | `ptr` (typed pointer metadata in codegen) |
| `cref[T]` | `ptr` (read-only reference view) |
| `str` (`std.str`) | `{ptr, i64}` (16-byte inline `{ data, len }`) |
| `list[T]` (`std.list`) | `{ptr, i64, i64}` (24-byte inline `{ __data, __len, __cap }`) |
| `dict[K, V]` (`std.dict`) | `{ptr, ptr, ptr, i64, i64}` (40-byte inline `{ __keys, __values, __states, __len, __cap }`) |
| `set[T]` (`std.set`) | `{ptr, ptr, i64, i64}` (32-byte inline `{ __elems, __states, __len, __cap }`) |
| `uref` | `i8*` |
| `vref[T]` | `{i8*, {i8**, i64}*}` |
| `variant[A,B]` | `{i32, [max_size]}` (tag + union) |
| `array[T,N]` | `[N x T]` |
| `tuple[T1,T2]` | `{T1, T2}` |
| `const[T]` | same as `T` (compile-time only) |
| `NoneType` | `void*` (null) |
