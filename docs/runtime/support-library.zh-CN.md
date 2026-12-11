> **语言 / Language**: [English](support-library.md) · **简体中文**

# C++ 支持库设计

## 1. 设计目标

- C++17 实现，利用 STL 降低复杂度
- `extern "C"` 导出 C ABI，供 LLVM 生成的代码调用
- 编译为静态库 (`.a`)，链接到每个 Cy 可执行程序
- 最小的平台依赖（macOS/Linux）

---

## 2. ABI 约定

### 2.1 调用约定

全部使用 C 调用约定 (`extern "C"`)，LLVM 默认匹配。

### 2.2 基本类型布局

| Cy 类型 | C ABI 类型 | sizeof |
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

### 2.3 复合类型布局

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
        // 最大成员的对齐缓冲区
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

## 3. 内存管理

### 3.1 alloc / dealloc

```c
// 堆分配原始内存（类似 malloc）
void* cy_alloc(int64_t elem_size, int64_t count);

// 释放堆内存（类似 free）
void cy_dealloc(void* ptr);

// 引用计数辅助（未来阶段）
void cy_incref(void* ptr);
void cy_decref(void* ptr);
```

**实现策略**：初期直接用 `malloc`/`free` 包装。后续可升级为 GC 或引用计数。

### 3.2 new / del

`new ClsA()` 通过 `cy_alloc(sizeof(ClsA), 1)` 分配，调用构造函数。
`del p` 调用析构函数后 `cy_dealloc(p)`。

---

## 4. 内建类型 API

### 4.1 str

```c
// 创建字符串
cy_str_t cy_str_from_cstr(const char* s);
cy_str_t cy_str_concat(cy_str_t a, cy_str_t b);

// 查询
int64_t cy_str_len(cy_str_t s);
char    cy_str_get(cy_str_t s, int64_t idx);

// 销毁
void cy_str_free(cy_str_t s);
```

**内部实现**: `std::string`，UTF-8 编码，不可变（操作返回新对象）

### 4.2 list[T]

```c
// 创建/销毁
cy_list_t cy_list_create(int64_t elem_size);
void      cy_list_free(cy_list_t lst, void (*elem_dtor)(void*));

// 操作
void    cy_list_append(cy_list_t lst, void* elem);
void*   cy_list_get(cy_list_t lst, int64_t idx);
void    cy_list_set(cy_list_t lst, int64_t idx, void* elem);
int64_t cy_list_len(cy_list_t lst);
```

**内部实现**: `std::vector<std::vector<uint8_t>>`（类型擦除）。每个元素序列化为字节数组。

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

**内部实现**: C-styled open-addressing hash table。key/value 以 raw bytes 存储；primitive 默认按字节 hash/eq，`str` 使用内容 hash/eq，class value 由编译器传入 hash/eq/key destructor wrapper。`free` 和成功 `remove` 会析构 live key，rehash 只迁移字节。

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

**内部实现**: C-styled open-addressing hash table。元素以 raw bytes 存储；primitive/`str` 使用内置 hash/eq，class value 由编译器传入 hash/eq/element destructor wrapper。`free` 和成功 `remove` 会析构 live 元素，rehash 只迁移字节。

---

## 5. 异常处理

### 5.1 异常结构

```c
typedef struct {
    int32_t type_id;     // 异常类型 ID
    cy_str_t message;    // 错误消息
    void* data;          // 附加数据
} cy_exc_t;
```

### 5.2 API

```c
// 抛出异常（setjmp/longjmp 实现，或 C++ exception + boundary handler）
void cy_raise(int32_t type_id, cy_str_t message) __attribute__((noreturn));

// 异常类型注册
int32_t cy_exc_register_type(const char* name);

// 当前异常
cy_exc_t* cy_exc_current(void);

// 特殊：StopIteration
int32_t cy_exc_stop_iteration_id(void);
```

---

## 6. variant 支持

```c
// variant 构造
cy_variant_t cy_variant_create(int32_t tag, void* data, int64_t size);

// 查询
int32_t cy_variant_tag(cy_variant_t v);

// 取值（调用者负责类型安全）
void* cy_variant_get(cy_variant_t* v);

// 虚函数调用辅助
void* cy_vtable_call(void* vtable, int32_t method_idx, 
                     cy_variant_t* v, void** args);
```

**vtable 结构**：每个 variant 类型编译时生成静态虚函数表（函数指针数组）。

---

## 7. 构建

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

### 产物

- `libcy_support.a` — 链接到每个 Cy 可执行程序
- `cy_support.h` — 聚合头文件，供编译器 codegen 引用
