> **Language**: **English** · [简体中文](support-library.zh-CN.md)

# Native C++ Support Runtime (`support/`)

This document describes the minimal native C++ support runtime under `support/` that is compiled directly into the `lljit` backend (`lljit/`).

High-level types—`slice`, `str` methods (including UTF-8 and Unicode UAX #29 grapheme segmentation), `list[T]`, `dict[K, V]`, `set[T]`, dictionary views, and container iterators—do **not** live in `support/`; they are implemented as ordinary Cy classes in `stdlib/std.cylib` (see [`docs/compiler/cylib-and-stdlib.md`](../compiler/cylib-and-stdlib.md)).

---

## 1. Role and Three-Tier Support Boundary

`cyc/support_runtime_policy.py` enforces a three-tier support boundary:

- **Tier A — Inline Primitives**: Scalar arithmetic, comparison, bitwise, and shift operations are emitted on demand as internal `alwaysinline` LLVM IR by `cyc/codegen/inline_builtins.py` and verified eliminated after O1–O3.
- **Tier B — Bitcode Fragments**: Explicit policy boundary (currently empty; no legacy precompiled support IR fallback exists).
- **Tier C — Native Runtime Symbols**: The 6 C++ implementation sources under `support/` are compiled directly into `lljit` (`liblljit_native` for JIT ORC symbol resolution via `lljit.cy_support_runtime_symbols()`, and `liblljit_cy_support_runtime.a` for in-process `cy build` linking).

`cyc/jit_backend.py` checks `lljit`'s embedded SHA-256 support source hash against `support/` on startup so stale native builds are detected immediately.

---

## 2. Source Inventory (6 Implementation Sources, 45 Exported Symbols)

| Source / Header | Responsibility |
| --- | --- |
| `support/basic_types.hpp`, `support/basic_types.cpp` | C ABI scalar typedefs, 16-byte `{ const char *ptr; int64_t len; }` string ABI struct (`cy_str_t`, layout-identical to `std.str { data: ptr[uint8], len: int64 }`), and scalar-to-string formatters (`_int8_to_str`..`_uint64_to_str`, `_float32_to_str`, `_float64_to_str`, `_bool_to_str`). |
| `support/_print.cpp` | Grounded `_print` output function writing UTF-8 bytes directly to stdout (`write(1, ...)`). |
| `support/_time.cpp` | Grounded `_time` wall-clock timestamp helper (`std::chrono::system_clock`, seconds as `float64`). |
| `support/memory.hpp`, `support/memory.cpp` | Raw heap allocation (`cy_alloc`, `cy_dealloc`) and dynamic type-object owned-result helpers (`cy_type_object_owned_result_alloc`, `cy_type_object_owned_result_destroy`). |
| `support/vref.hpp`, `support/vref.cpp` | Virtual-reference helpers (`cy_make_vref`, `cy_vref_object`, `cy_vref_vtable`) and runtime null/bounds trap (`cy_panic_null_ref`). |
| `support/eh.hpp`, `support/eh.cpp` | Itanium-ABI zero-cost exception runtime (`__cy_personality_v0`, `cy_throw`, `cy_rethrow`, `cy_terminate`, active-unwind tracking, catch helpers, built-in exception typeinfo objects, and the dynamic cleanup stack). |

`cyc/grounding/grounding_space.py` tracks the base support files in `_BASE_SUPPORT_SOURCES` (`support/basic_types.hpp`, `support/memory.hpp`, `support/memory.cpp`, `support/vref.hpp`, `support/vref.cpp`, `support/eh.cpp`), combined with grounded function sources (`support/basic_types.cpp`, `support/_print.cpp`, `support/_time.cpp`).

---

## 3. C ABI Data Layouts

### 3.1 Primitive Types

| Cy Type | C ABI Type | `sizeof` |
| --- | --- | --- |
| `int8` / `uint8` | `int8_t` / `uint8_t` | 1 |
| `int16` / `uint16` | `int16_t` / `uint16_t` | 2 |
| `int32` / `uint32` | `int32_t` / `uint32_t` | 4 |
| `int64` / `uint64` | `int64_t` / `uint64_t` | 8 |
| `float32` | `float` | 4 |
| `float64` | `double` | 8 |
| `bool` | `bool` (`i1` / 1-byte ABI) | 1 |
| `ref[T]` / `cref[T]` / `ptr[T]` / `uref` | `void*` | 8 |

### 3.2 Native ABI Structs

```cpp
// support/basic_types.hpp — matches std.str { data: ptr[uint8], len: int64 }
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

Standard library containers (`list[T]`, `dict[K, V]`, `set[T]`), `tuple[...]`, `array[T, N]`, and `variant[...]` are laid out directly by LLVM codegen and `stdlib/std.cylib` rather than C++ support structs.

---

## 4. Exported Native Runtime Symbols (45 Total)

All 45 symbols are registered in `lljit/src/native/cy_support_runtime_api.cpp` and validated by `cyc/support_runtime_policy.py`:

### 4.1 Basic I/O, Time, and Scalar-to-String Formatting (13 Symbols)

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

### 4.2 Memory Allocation and Type-Object Owned Results (4 Symbols)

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

### 4.3 Virtual References and Runtime Trap (4 Symbols)

```cpp
extern "C" {
cy_vref_t cy_make_vref(void *obj, const cy_vtable_t *vtable);
void *cy_vref_object(cy_vref_t ref);
const cy_vtable_t *cy_vref_vtable(cy_vref_t ref);
void cy_panic_null_ref(void);
}
```

### 4.4 Zero-Cost Exception Handling and Dynamic Cleanup Stack (24 Symbols)

```cpp
extern "C" {
// Throw, rethrow, terminate, and unwind state (6)
__attribute__((noreturn)) void cy_throw(cy_eh_exception_object *object);
__attribute__((noreturn)) void cy_rethrow(void *object);
__attribute__((noreturn)) void cy_terminate(void *exception_object);
int64_t cy_eh_enter_active_unwind(void);
void cy_eh_leave_active_unwind(int64_t previous);
int64_t cy_eh_is_active_unwind(void);

// Dynamic cleanup stack (7)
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

// Catch inspection (6)
void *cy_begin_catch(void *exception_object);
void cy_end_catch(void);
int64_t cy_caught_exception_type_id(void *caught_exception);
void *cy_caught_exception_message_ptr(void *caught_exception);
int64_t cy_caught_exception_message_len(void *caught_exception);
void *cy_caught_exception_payload(void *caught_exception);

// Personality and built-in exception typeinfo objects (5)
int __cy_personality_v0(...);
extern char __cy_typeinfo_BaseException;
extern char __cy_typeinfo_Exception;
extern char __cy_typeinfo_ValueError;
extern char __cy_typeinfo_StopIteration;
}
```

---

## 5. Build Integration

`lljit/CMakeLists.txt` compiles the 6 `support/*.cpp` files directly into `lljit` alongside the native ORC LLJIT engine and embeds both the source list and a SHA-256 content hash into `lljit.cy_support_runtime_info()`. Whenever a file under `support/` changes, rebuild `lljit` (see [`lljit/README.md`](../../lljit/README.md) and [`README.md`](../../README.md)) so the embedded support archive and hash remain in sync.
