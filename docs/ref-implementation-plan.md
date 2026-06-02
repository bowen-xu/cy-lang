# Cy ref/cref/uref/vref 实现计划

本文列出 `ref[T]` / `cref[T]` / `uref` / `vref[T]` 当前实现状态和后续工作。语义设计以 [grammar.md](grammar.md) 为准；本文记录实现路线、优先级和验证标准。

## 当前实现边界

已经具备的最小闭环：

- `ref[T]` 可通过 `ref(x)` 显式绑定局部变量，并用 `x()` 解引用读写
- `cref[T]` 可自动绑定可寻址 lvalue，不允许绑定 `None`，变量本身不可重新赋值
- `uref` 可绑定 `None`，可从 `ref[T]` 安全擦除类型，不允许隐式恢复类型
- `ref[T].unsafe_cast(x)` 支持从 `uref` / `vref[...]` 恢复为 `ref[T]`
- `vref[T]` 可通过 `vref[T](x)` 显式构造，底层 ABI 为 `object pointer + vtable pointer`
- `vref[T]` 方法调用走编译器生成的 vtable 和 wrapper；对象本体不携带 vptr
- `examples/ref_model.cy` 可以完成编译和 JIT 运行

当前实现仍偏向“能验证核心模型”，尚未达到完整语言语义。

## P0: 空引用运行时检查（已实现）

### 问题

`ref[T]`、`uref`、`vref[T]` 可以为 `None`，但当前对空引用解引用或空 `vref` 方法调用没有统一检查，可能直接触发 native crash。

### 目标语义

- `ref[T]()` 在指针为空时触发明确的 runtime trap
- `vref[T].method(...)` 在 object pointer 或 vtable pointer 为空时触发明确的 runtime trap
- `unsafe_cast(None)` 的结果可以是空 `ref[T]`，但后续解引用必须检查

### 实现入口

- LLVM codegen 在 `ref` 解引用/写入、`vref` object 提取、`vref` 方法调用前插入 null-check
- support 提供 C ABI trap 函数 `cy_panic_null_ref`
- 当前 trap 行为是 `abort()`；未来可替换为带错误消息的 panic

### 测试

- unit: 类型层面仍允许 `ref[T] = None`、`vref[T] = None`
- integration: 空 `ref` 解引用产生明确错误
- integration: 空 `vref` 方法调用产生明确错误
- integration: 非空路径不额外改变返回值

## P1: 完整 lvalue 引用（部分实现）

### 问题

当前 `ref(x)` 对局部变量最稳定；复杂 lvalue 还没有系统支持，例如字段、索引、元组元素、返回 lvalue 的函数。

当前已支持 `ref(local)`、`cref(local)`、`ref(obj.field)`、`cref(obj.field)`、`ref(arr[i])`、`cref(arr[i])`、`ref(t[i])`、`cref(t[i])`、`ref(list[i])`、`cref(list[i])`、`ref(dict[key])`、`cref(dict[key])`。其中 `arr` 当前限定为固定数组 `array[T, N]`，`t` 当前限定为编译期整数字面量下标的 tuple，`list` 和 `dict` 当前是 raw-buffer runtime handle；set 没有下标访问，因此不形成下标 lvalue。非 lvalue 表达式会在类型推断时报错。

### 目标语义

- `ref(obj.field)` 获取字段地址
- `ref(arr[i])` 获取固定数组元素地址
- `ref(t[i])` 获取 tuple 元素地址（`i` 必须是编译期整数字面量）
- `ref(list[i])` 获取 list raw-buffer 元素地址
- `ref(dict[key])` 获取 dict value raw-buffer 地址
- `cref(obj.field)` 可绑定只读视图
- `cref(arr[i])` 可绑定固定数组元素只读视图
- `cref(list[i])` 可绑定 list 元素只读视图
- `cref(dict[key])` 可绑定 dict value 只读视图
- 非 lvalue 表达式不能被 `ref(...)` 绑定，除非未来明确引入临时对象延寿规则

### 实现入口

- HIR: 区分 expression lowering 与 lvalue lowering
- MIR lowering: 新增 `_lower_lvalue_addr(expr)`，返回目标地址和元素类型
- codegen: 保证字段地址、索引地址、局部变量地址统一为 pointer value
- type inference: 对 `ref(expr)` 检查 `expr` 必须是可寻址 lvalue

### 测试

- `ref(local)` 保持现有行为
- `ref(obj.field)` 修改字段后对象状态改变
- `ref(arr[i])` 修改固定数组元素后数组状态改变
- `ref(t[i])` 修改 tuple 元素后 tuple 状态改变
- `ref(list[i])` 修改 list 元素后 list 状态改变
- `ref(1 + 2)` 编译时报错

## P1: `cref` 只读语义传播（部分实现）

### 问题

当前主要禁止 `cref` 变量本身重新绑定，但还没有完整阻止通过 `cref` 修改目标对象。

当前已禁止 `cref` 变量重新绑定，并禁止通过 `cref` 解引用赋值。`cref[T]` 参数会自动绑定可寻址 lvalue；非 lvalue 表达式和 `None` 不能绑定到 `cref[T]` 参数。`cref[T]` 在普通读表达式中会自动解引用为只读 `T`，例如 `x: cref[int64]` 可直接参与 `x + 1` 或传给普通 `int64` 参数；`c: cref[Box]` 可直接读 `c.field`；`a: cref[array[int64, N]]` 可直接读 `a[i]`；`len(cref_container)`、`for item in cref_container`、`enumerate(cref_container)`、`key in cref_dict`、`value in cref_set` 和 `cref_container.contains(...)` 会按目标容器类型处理，其中 `cref_container` 可为当前已支持迭代的 list、array、同构 tuple、dict 或 set。传给 `cref[T]` 参数时保持引用绑定，不会额外解引用。`cref` 解引用得到的只读视图会传播到字段和索引访问，因此 `c.field = ...`、`a[i] = ...`、`c().field = ...`、`c()[i] = ...` 会在类型检查阶段报错。当前已支持 `@const` method：通过 `cref[T]` 调用同名 method 时，只在 `@const` overload set 中解析，普通方法和内建可变容器方法（例如 `add` / `append` / `remove`）会编译时报错。

### 目标语义

- `cref[T]` 自动解引用为只读 `T`
- 不能对 `cref[T]()` 或自动解引用结果赋值
- 通过 `cref` 访问字段时，字段也应视为只读
- 通过 `cref` 调用方法时，只能调用 `@const` 方法；同名 overload 解析只在 `@const` 候选中执行

### 实现入口

- HIR type system: 为表达式增加 readonly/const-view 标记
- type inference: assignment target 检查 readonly
- method resolution: 区分普通 `self` 与只读 `self`
- docs: 已明确当前阶段引入 `@const` method 语法

### 测试

- `cref[int64]` 读取成功
- 对 `cref` 目标赋值时报错
- `cref[obj].field = ...` 报错
- 只读方法调用成功，写方法调用报错

## P1: `vref` 方法选择与 overload/override 对齐（部分实现）

### 问题

`vref[T]` 已能通过 vtable 调用方法，并需要和 Cy 的 overload/override 规则保持一致。

当前已覆盖 `vref[Base](Child())` 调用子类 override、wrapper 为实际方法补默认参数，以及 Base/Child 都存在同名多 overload 时按接口签名建立独立 vtable slots。`vref[T]` 调用点仍先在 `T` 视角做 overload resolution；选中的接口方法决定 slot，实际对象类型再为该 slot 查找最新可匹配 override。

### 目标语义

- `vref[T]` 的可调用方法集合由注解类型 `T` 决定
- 每个 vtable slot 对应 `T` 视角下解析出的方法签名
- 实际对象类型 `U <: T` 提供对应实现；若 `U` override，则 wrapper 调用 `U` 的实现
- overload resolution 仍遵循当前 overload 文档：倒序匹配，最新候选优先
- 如果实际对象类型无法提供某个 slot 的实现，编译时报错

### 实现入口

- HIR call resolution: 固化 `vref[T]` 方法解析规则
- vtable builder: 以 `T` 的方法接口顺序建立 slots
- wrapper builder: 对每个 `actual_type as T` 和每个接口签名生成实际函数调用 wrapper
- tests: 覆盖继承、重载、默认参数、override 组合；多 overload 签名必须使用不同 vtable slots

### 测试

- `vref[Base](Child()).method(...)` 调用 Child override
- Base 和 Child 都有 overload 时，调用点按 `T` 视角选择接口 slot，wrapper 内按最新原则选择 Child override
- 默认参数参与匹配
- 缺失方法时报编译错误

## P2: `vref[T](Temporary())` 生命周期延长（部分实现）

### 问题

设计要求 `vref[T](Temporary())` 可以绑定临时对象，并将临时对象生命周期延长到当前作用域结束。当前只是局部 demo 可运行，尚无统一 lifetime 模型。

当前已将表达式上下文中的 class constructor 临时对象登记为 scoped temporary，并在显式 `return` 前插入已有析构调用。更完整的作用域析构、异常路径析构和多 return 控制流仍需继续完善。

### 目标语义

- 显式 `vref[T](Ctor(...))` 时，临时对象存入当前作用域的 hidden local
- hidden local 的析构时机与普通局部变量一致
- 不延长普通局部变量生命周期；`vref` 不拥有对象
- `vref` 离开作用域不触发目标对象析构

### 实现入口

- MIR lowering: 识别临时构造表达式，并生成 hidden local
- scope/lifetime manager: 记录 hidden local 的析构顺序
- RAII/destructor lowering: 与普通局部变量统一
- codegen: hidden local 以 alloca/stack object 形式存在

### 测试

- `dyn(vref[Base](Child()))` 正常运行
- 临时对象析构发生在作用域结束
- 多个临时对象按逆序析构
- `vref` 拷贝不导致重复析构

## P2: `unsafe_cast` 边界与 debug 检查

### 问题

`unsafe_cast` 当前只恢复地址，不验证实际类型。作为 unsafe 行为可以接受，但需要明确边界；未来可提供 debug 检查。

### 目标语义

- release/默认模式：`unsafe_cast` 不做类型检查
- debug 模式可选：从 `vref` cast 时检查 runtime type id 是否兼容目标类型
- 从 `uref` cast 无法可靠检查，除非 `uref` 未来携带 metadata

### 实现入口

- docs: 明确 unsafe 的责任边界
- support: 可选 runtime type id 数据结构
- codegen: debug flag 控制是否插入检查

### 测试

- 合法 cast 保持现有行为
- 错误 cast 在默认模式下不保证安全
- debug 模式下错误 `vref -> ref[T]` cast 报错

## P2: 指针运算（部分实现）

### 问题

`grammar.md` 设计中 `ref[T]` 支持指针运算，但当前还没有系统实现和边界约束。

当前已在类型推断中收紧规则：`ref[T] +/- int64` 返回 `ref[T]`，`ref[T] - ref[T]` 返回 `int64` 且两侧必须是相同 `T`；`cref[T]` / `vref[T]` 参与指针运算会报错。`ref[T] +/- int64` 已 lower 为 typed GEP，`ref[T] - ref[T]` 已 lower 为地址差除以 `sizeof(T)` 的元素距离。连续容器上的安全边界和越界检查仍需后续完善。

### 目标语义

- `ref[T] + int` / `ref[T] - int` 返回偏移后的 `ref[T]`
- `ref[T] - ref[T]` 返回元素距离；两侧 `T` 必须相同
- `cref[T]` 不支持指针运算
- `vref[T]` 不支持指针运算
- 对非连续对象做指针运算属于 unsafe/未定义行为，需文档说明

### 实现入口

- primitive/operator resolution: 增加 ref arithmetic
- MIR: 增加 pointer offset 或复用 GEP
- codegen: `ref[T] +/- int64` 生成 typed GEP；`ref[T] - ref[T]` 生成 `ptrtoint` 地址差并按 `sizeof(T)` 归一化
- type inference: 限制参与类型

### 测试

- array/list buffer 上 `ref + n` 能访问目标元素
- array/list buffer 上 `ref - ref` 返回元素距离
- `cref + n` 编译时报错
- `vref + n` 编译时报错

## P3: FFI 与 support ABI 整理（部分实现）

### 问题

`uref` 和 `vref` 会进入 FFI/runtime 边界，需要稳定 ABI 文档和 support 头文件。

### 目标语义

- `ref[T]` / `cref[T]` ABI 为 raw pointer
- `uref` ABI 为 `void*`
- `vref[T]` ABI 为 `cy_vref_t`
- vtable ABI 为 `cy_vtable_t`
- support 侧保持 C ABI，C-styled C++，不依赖 STL

当前 support ABI 定义在 `support/vref.hpp`：

```cpp
typedef void (*cy_vfn_t)(void);

struct cy_vtable_t {
    const cy_vfn_t *slots;
    int64_t slot_count;
};

struct cy_vref_t {
    void *obj;
    const cy_vtable_t *vtable;
};
```

### 实现入口

- support headers: 保持 `basic_types.hpp`、`vref.hpp` 为最小 ABI 头
- docs: 在 compiler/runtime 文档中说明 ABI
- codegen tests: 检查生成 IR 类型

### 测试

- support symbol 定义存在
- `vref` struct layout 与 LLVM IR 一致
- FFI demo 可传入/返回 `uref` 或 `vref`

## P3: `new` / `del` 手动内存管理（部分实现）

### 问题

`grammar.md` 规定 `new T(args)` 返回堆分配对象的 `ref[T]`，`del p` 手动触发析构并释放内存。此前 parser 有 `new` / `del` 语法，但 HIR/MIR/codegen 没有闭环。

### 当前实现

- `new T(args)` 当前仅支持 class 类型，返回 `ref[T]`
- LLVM codegen 通过 support ABI `cy_alloc(sizeof(T), 1)` 分配对象，再调用 `T.__init__`
- `del p` 当前仅支持 `ref[class]`
- `del p` 会对空引用做 runtime null check，随后调用 `T.__del__`（如果存在）和 `cy_dealloc`
- 当 `del` 目标是名字（例如 `del p`）时，释放后会把该 ref slot 写为 `None`；复杂表达式形式的 `del expr` 不尝试回写来源

### 后续工作

- 重复 `del` / use-after-free 的静态诊断或更好的 debug 检查
- `new array[T, N]` 或其他非 class heap 对象
- 构造函数抛异常时的释放路径
- `del` 后自动置空或引入 move/ownership 语义的设计决策

## P3: 文档同步

### 问题

`grammar.md` 中有部分长期设计，例如 `variant`、optional、variant type descriptor、protocol/interface，当前实现尚未完成，容易让读者误解实现状态。

### 目标

- `grammar.md` 保留语言目标设计
- 新增或维护“当前实现状态”章节
- `ref/cref/uref/vref` 文档标明已实现、部分实现、未来实现
- protocol/interface 明确放入未来讨论

### 实现入口

- 更新 [grammar.md](grammar.md)
- 必要时新增 runtime ABI 文档
- 在 [compiler-pipeline.md](compiler-pipeline.md) 中补充 ref lowering 路径

### 验证

- 文档示例能编译，不能编译的示例明确标注为未来语义
- examples 中保留一个最小可运行 demo
- tests 中覆盖文档里声明为当前可用的行为

## 建议实施顺序

1. 完善 list 的元素析构和完整迭代器协议；固定数组 `ref(arr[i])`、静态 tuple `ref(t[i])`、raw-buffer list `ref(list[i])`、list slice 读取、list slice assignment、`for item in list_value`、`for i, item in enumerate(list_value)`、`for item in array_value`、`for i, item in enumerate(array_value)`、同构 tuple `for item in tuple_value` / `for i, item in enumerate(tuple_value)` 已支持
2. 已设计 `@const` method，并补齐 `cref` 字段/方法 readonly 传播
3. 完善 `vref` 多 overload 签名映射、缺失 slot 诊断和泛型方法边界
4. 完善 scoped temporary 在分支、循环、异常、多 return 下的析构路径
5. 设计 debug runtime type id，支持可选 `unsafe_cast` 检查
6. 等 list buffer 稳定后补齐连续容器上的越界检查和更完整指针距离语义
7. 继续同步 [grammar.md](grammar.md)、[compiler-pipeline.md](compiler-pipeline.md)、[mir.md](mir.md)

这个顺序优先保证错误可控、引用可用、const 可信，然后再处理生命周期和低层 ABI 的长期稳定性。
