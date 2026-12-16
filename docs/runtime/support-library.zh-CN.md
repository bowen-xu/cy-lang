> **语言 / Language**: [English](support-library.md) · **简体中文**

# 原生 C++ 支持运行时（`support/`）

本文描述位于 `support/`、直接编译内嵌进 `lljit` 后端（`lljit/`）的极简原生 C++ 支持运行时。

所有高层标准类型——`slice`、`str` 方法（含 UTF-8 解码与 Unicode UAX #29 字素簇切分）、`list[T]`、`dict[K, V]`、`set[T]`、字典视图与容器迭代器——均**不在** `support/` 中，而是作为普通 Cy 类实现在 `stdlib/std.cylib` 中（详见 [`docs/compiler/cylib-and-stdlib.zh-CN.md`](../compiler/cylib-and-stdlib.zh-CN.md)）。

---

## 1. 定位与三层支持策略

`cyc/support_runtime_policy.py` 强制执行三层支持边界：

- **Tier A — Inline Primitives**：标量算术、比较、位运算和移位由 `cyc/codegen/inline_builtins.py` 按需生成内部 `alwaysinline` LLVM IR，并在 O1–O3 后校验完全消除。
- **Tier B — Bitcode Fragments**：显式保留的策略边界（当前为空；不存在任何旧预编译支持库 IR 兜底路径）。
- **Tier C — Native Runtime Symbols**：`support/` 中的 6 份 C++ 实现源码直接编译进 `lljit`（JIT 路径通过 `lljit.cy_support_runtime_symbols()` 在 `liblljit_native` 中提供进程内 ORC 符号解析，原生构建路径由 `liblljit_cy_support_runtime.a` 参与进程内链接）。

`cyc/jit_backend.py` 在启动时会核验 `lljit` 内嵌的支持库源码 SHA-256 哈希与 `support/` 一致，确保过期的原生构建会被立即拦截。

---

## 2. 源码清单（6 份实现源码，45 个导出符号）

| 源码 / 头文件 | 职责 |
| --- | --- |
| `support/basic_types.hpp`、`support/basic_types.cpp` | C ABI 标量类型别名、16 字节 `{ const char *ptr; int64_t len; }` 字符串 ABI 结构（`cy_str_t`，与 `std.str { data: ptr[uint8], len: int64 }` 布局一致），以及标量转字符串函数（`_int8_to_str`..`_uint64_to_str`、`_float32_to_str`、`_float64_to_str`、`_bool_to_str`）。 |
| `support/_print.cpp` | Grounded `_print` 输出函数，直接通过 `write(1, ...)` 向标准输出写入 UTF-8 字节。 |
| `support/_time.cpp` | Grounded `_time` 系统时钟辅助函数（`std::chrono::system_clock`，以 `float64` 秒数返回）。 |
| `support/memory.hpp`、`support/memory.cpp` | 原始堆内存分配（`cy_alloc`、`cy_dealloc`）及动态类型对象持有结果辅助函数（`cy_type_object_owned_result_alloc`、`cy_type_object_owned_result_destroy`）。 |
| `support/vref.hpp`、`support/vref.cpp` | 虚引用辅助函数（`cy_make_vref`、`cy_vref_object`、`cy_vref_vtable`）及运行时空指针/越界 trap（`cy_panic_null_ref`）。 |
| `support/eh.hpp`、`support/eh.cpp` | Itanium ABI 零成本异常运行时（`__cy_personality_v0`、`cy_throw`、`cy_rethrow`、`cy_terminate`、活动展开追踪、catch 辅助函数、内建异常 typeinfo 对象及动态 cleanup 栈）。 |

`cyc/grounding/grounding_space.py` 在 `_BASE_SUPPORT_SOURCES` 中维护基础支持文件列表（`support/basic_types.hpp`、`support/memory.hpp`、`support/memory.cpp`、`support/vref.hpp`、`support/vref.cpp`、`support/eh.cpp`），并与 grounded 函数源码（`support/basic_types.cpp`、`support/_print.cpp`、`support/_time.cpp`）合并校验。

---

## 3. C ABI 数据布局

### 3.1 基本类型

| Cy 类型 | C ABI 类型 | `sizeof` |
| --- | --- | --- |
| `int8` / `uint8` | `int8_t` / `uint8_t` | 1 |
| `int16` / `uint16` | `int16_t` / `uint16_t` | 2 |
| `int32` / `uint32` | `int32_t` / `uint32_t` | 4 |
| `int64` / `uint64` | `int64_t` / `uint64_t` | 8 |
| `float32` | `float` | 4 |
| `float64` | `double` | 8 |
| `bool` | `bool`（`i1` / 1 字节 ABI） | 1 |
| `ref[T]` / `cref[T]` / `ptr[T]` / `uref` | `void*` | 8 |

### 3.2 原生 ABI 结构体

```cpp
// support/basic_types.hpp —— 与 std.str { data: ptr[uint8], len: int64 } 布局一致
struct cy_str_t {
    const char *ptr;
    int64_t len;
};

// support/vref.hpp
typedef void (*cy_vfn_t)(void);
struct cy_vtable_t {
    const cy_vfn_t *slots;
    int64_t slot_count;
};
struct cy_vref_t {
    void *obj;
    const cy_vtable_t *vtable;
};

// support/eh.hpp
struct cy_eh_exception_object {
    int64_t type_id;
    struct { void *ptr; int64_t len; } message;
    void *payload;
};
```

标准库容器（`list[T]`、`dict[K, V]`、`set[T]`）、`tuple[...]`、`array[T, N]` 与 `variant[...]` 均直接由 LLVM codegen 与 `stdlib/std.cylib` 定义布局，不再由 C++ 支持库结构体承载。

---

## 4. 导出的原生运行时符号（共 45 个）

全部 45 个符号均在 `lljit/src/native/cy_support_runtime_api.cpp` 中注册，并受 `cyc/support_runtime_policy.py` 校验：

### 4.1 基础输出、时间与标量转字符串（13 个符号）

```cpp
extern "C" {
void _print(cy_str_t s);
double _time(void);

cy_str_t _int8_to_str(int8_t val);
cy_str_t _int16_to_str(int16_t val);
cy_str_t _int32_to_str(int32_t val);
cy_str_t _int64_to_str(int64_t val);
cy_str_t _uint8_to_str(uint8_t val);
cy_str_t _uint16_to_str(uint16_t val);
cy_str_t _uint32_to_str(uint32_t val);
cy_str_t _uint64_to_str(uint64_t val);
cy_str_t _float32_to_str(float val);
cy_str_t _float64_to_str(double val);
cy_str_t _bool_to_str(bool val);
}
```

### 4.2 内存分配与类型对象持有结果（4 个符号）

```cpp
extern "C" {
void *cy_alloc(int64_t elem_size, int64_t count);
void cy_dealloc(void *ptr);
void *cy_type_object_owned_result_alloc(
    cy_type_object_owned_result_t *result,
    const cy_type_object_result_layout_t *layout
);
void cy_type_object_owned_result_destroy(cy_type_object_owned_result_t *result);
}
```

### 4.3 虚引用与运行时 Trap（4 个符号）

```cpp
extern "C" {
cy_vref_t cy_make_vref(void *obj, const cy_vtable_t *vtable);
void *cy_vref_object(cy_vref_t ref);
const cy_vtable_t *cy_vref_vtable(cy_vref_t ref);
void cy_panic_null_ref(void);
}
```

### 4.4 零成本异常处理与动态 Cleanup 栈（24 个符号）

```cpp
extern "C" {
// 抛出、重抛、终止与活动展开状态（6）
__attribute__((noreturn)) void cy_throw(cy_eh_exception_object *object);
__attribute__((noreturn)) void cy_rethrow(void *object);
__attribute__((noreturn)) void cy_terminate(void *exception_object);
int64_t cy_eh_enter_active_unwind(void);
void cy_eh_leave_active_unwind(int64_t previous);
int64_t cy_eh_is_active_unwind(void);

// 动态 cleanup 栈（7）
void cy_cleanup_stack_init(void *stack_raw);
int64_t cy_cleanup_stack_mark(void *stack_raw);
int64_t cy_cleanup_stack_push(
    void *stack_raw, void *ptr,
    void (*normal_dtor)(void *), void (*active_dtor)(void *), int64_t owns_heap
);
void cy_cleanup_stack_deactivate(void *stack_raw, int64_t slot_id);
void cy_cleanup_stack_destroy_slot(void *stack_raw, int64_t *slot_id_ptr, int64_t active_unwind);
void cy_cleanup_stack_drain(void *stack_raw, int64_t target_mark, int64_t active_unwind);
void cy_cleanup_stack_drain_and_destroy(void *stack_raw, int64_t active_unwind);

// Catch 异常查询（6）
void *cy_begin_catch(void *exception_object);
void cy_end_catch(void);
int64_t cy_caught_exception_type_id(void *caught_exception);
void *cy_caught_exception_message_ptr(void *caught_exception);
int64_t cy_caught_exception_message_len(void *caught_exception);
void *cy_caught_exception_payload(void *caught_exception);

// Personality 与内建异常 typeinfo 对象（5）
int __cy_personality_v0(...);
extern char __cy_typeinfo_BaseException;
extern char __cy_typeinfo_Exception;
extern char __cy_typeinfo_ValueError;
extern char __cy_typeinfo_StopIteration;
}
```

---

## 5. 构建集成

`lljit/CMakeLists.txt` 将 6 份 `support/*.cpp` 源码连同原生 ORC LLJIT 引擎直接编入 `lljit`，并在 `lljit.cy_support_runtime_info()` 中内嵌源码清单与 SHA-256 哈希。修改 `support/` 下的任何源码后，须重新编译 `lljit`（参见 [`lljit/README.zh-CN.md`](../../lljit/README.zh-CN.md) 与 [`README.zh-CN.md`](../../README.zh-CN.md)），以保持内置支持归档与哈希同步。
