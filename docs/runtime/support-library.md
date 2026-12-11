> **Language**: **English** · [简体中文](support-library.zh-CN.md)

# C++ Support Library Design

## 1. Design Goals

- Implemented in C++17, leveraging the STL to reduce complexity
- Exports a C ABI via `extern "C"` for calls from LLVM-generated code
- Compiled into a static library (`.a`) linked into every Cy executable
- Minimal platform dependencies (macOS/Linux)

---

## 2. ABI Conventions

### 2.1 Calling Convention

All exported functions use the C calling convention (`extern "C"`), matching LLVM's default.

### 2.2 Primitive Type Layout

| Cy Type | C ABI Type | sizeof |
|---------|-----------|--------|
| `int8` | `int8_t` | 1 |
| `int16` | `int16_t` | 2 |
| `int32` | `int32_t` | 4 |
| `int64` | `int64_t` | 8 |
| `uint8..64` | `uint8_t..64_t` | 1..8 |
| `float32` | `float` | 4 |
| `float64` | `double` | 8 |
| `bool` | `uint8_t` | 1 |
| `NoneType` | `void*` (nullptr) | 8 |

### 2.3 Composite Type Layout

```c
// str: fat pointer
typedef struct { char* data; int64_t len; } cy_str_t;

// ref[T]: raw pointer
typedef void* cy_ref_t;

// cref[T]: raw pointer (same as ref at ABI level)
typedef void* cy_cref_t;

// variant[A,B]: tag + union
typedef struct {
    int32_t tag;
    union {
        // Aligned buffer sized for the largest member
        char _data[MAX_VARIANT_SIZE];
    };
} cy_variant_t;

// list[T]: opaque handle (heap allocated)
typedef struct { void* _impl; } cy_list_t;

// dict[K,V]: opaque handle
typedef struct { void* _impl; } cy_dict_t;

// set[T]: opaque handle
typedef struct { void* _impl; } cy_set_t;

// tuple: struct with fields in order
// (generated per type, not a support type)

// array[T,N]: [N x T] inline
// (generated per type, not a support type)
```

---

## 3. Memory Management

### 3.1 alloc / dealloc

```c
// Allocate raw heap memory (similar to malloc)
void* cy_alloc(int64_t elem_size, int64_t count);

// Release heap memory (similar to free)
void cy_dealloc(void* ptr);

// Reference-counting helpers (future phase)
void cy_incref(void* ptr);
void cy_decref(void* ptr);
```

**Implementation Strategy**: Initially wraps `malloc`/`free` directly. May be upgraded to GC or reference counting in a later phase.

### 3.2 new / del

`new ClsA()` allocates via `cy_alloc(sizeof(ClsA), 1)` and invokes the constructor.
`del p` invokes the destructor and then calls `cy_dealloc(p)`.

---

## 4. Built-in Type API

### 4.1 str

```c
// String creation
cy_str_t cy_str_from_cstr(const char* s);
cy_str_t cy_str_concat(cy_str_t a, cy_str_t b);

// Queries
int64_t cy_str_len(cy_str_t s);
char    cy_str_get(cy_str_t s, int64_t idx);

// Destruction
void cy_str_free(cy_str_t s);
```

**Internal Implementation**: `std::string`, UTF-8 encoded, immutable (operations return new objects).

### 4.2 list[T]

```c
// Creation / destruction
cy_list_t cy_list_create(int64_t elem_size);
void      cy_list_free(cy_list_t lst, void (*elem_dtor)(void*));

// Operations
void    cy_list_append(cy_list_t lst, void* elem);
void*   cy_list_get(cy_list_t lst, int64_t idx);
void    cy_list_set(cy_list_t lst, int64_t idx, void* elem);
int64_t cy_list_len(cy_list_t lst);
```

**Internal Implementation**: `std::vector<std::vector<uint8_t>>` (type-erased). Each element is serialized as a byte array.

### 4.3 dict[K,V]

```c
cy_dict_t cy_dict_create(int64_t key_size, int64_t val_size,
                         uint64_t (*hash)(const void*),
                         int (*cmp)(const void*, const void*),
                         void (*key_dtor)(void*));
void      cy_dict_free(cy_dict_t d);
void*     cy_dict_get(cy_dict_t d, void* key);
void      cy_dict_set(cy_dict_t d, void* key, void* val);
int64_t   cy_dict_len(cy_dict_t d);
bool      cy_dict_contains(cy_dict_t d, void* key);
```

**Internal Implementation**: C-style open-addressing hash table. Keys and values are stored as raw bytes; primitives use byte-level hash/equality by default, `str` uses content-based hash/equality, and class values receive compiler-generated hash, equality, and key-destructor wrappers. `free` and successful `remove` destroy live keys, while rehashing relocates raw bytes only.

### 4.4 set[T]

```c
cy_set_t cy_set_create(int64_t elem_size,
                       uint64_t (*hash)(const void*),
                       int (*cmp)(const void*, const void*),
                       void (*elem_dtor)(void*));
void     cy_set_free(cy_set_t s);
void     cy_set_add(cy_set_t s, void* elem);
bool     cy_set_contains(cy_set_t s, void* elem);
int64_t  cy_set_len(cy_set_t s);
```

**Internal Implementation**: C-style open-addressing hash table. Elements are stored as raw bytes; primitives and `str` use built-in hash/equality, while class values receive compiler-generated hash, equality, and element-destructor wrappers. `free` and successful `remove` destroy live elements, while rehashing relocates raw bytes only.

---

## 5. Exception Handling

### 5.1 Exception Structure

```c
typedef struct {
    int32_t type_id;     // Exception type ID
    cy_str_t message;    // Error message
    void* data;          // Auxiliary payload
} cy_exc_t;
```

### 5.2 API

```c
// Raise an exception (implemented via setjmp/longjmp, or C++ exceptions + boundary handler)
void cy_raise(int32_t type_id, cy_str_t message) __attribute__((noreturn));

// Exception type registration
int32_t cy_exc_register_type(const char* name);

// Current active exception
cy_exc_t* cy_exc_current(void);

// Special built-in: StopIteration
int32_t cy_exc_stop_iteration_id(void);
```

---

## 6. variant Support

```c
// Variant construction
cy_variant_t cy_variant_create(int32_t tag, void* data, int64_t size);

// Query
int32_t cy_variant_tag(cy_variant_t v);

// Value access (caller is responsible for type safety)
void* cy_variant_get(cy_variant_t* v);

// Virtual dispatch helper
void* cy_vtable_call(void* vtable, int32_t method_idx, 
                     cy_variant_t* v, void** args);
```

**vtable Structure**: A static virtual method table (array of function pointers) generated at compile time for each variant type.

---

## 7. Build

### CMakeLists.txt

```cmake
cmake_minimum_required(VERSION 3.16)
project(cy_support LANGUAGES CXX)

set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)

add_library(cy_support STATIC
    src/cy_str.cpp
    src/cy_list.cpp
    src/cy_dict.cpp
    src/cy_set.cpp
    src/cy_variant.cpp
    src/cy_gc.cpp
    src/cy_exc.cpp
)

target_include_directories(cy_support PUBLIC include)
```

### Artifacts

- `libcy_support.a` — linked into every Cy executable
- `cy_support.h` — umbrella header referenced by compiler codegen
