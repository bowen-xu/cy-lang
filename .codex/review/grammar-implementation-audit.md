# Cy 语法设计实现审计

> 审计日期：2026-08-11
> 设计基线：`.codex/design/grammar.md`
> 审计范围：语法定义、HIR/语义分析、MIR、LLVM/LLJIT、运行时、例子与测试。
> 本报告判断的是“设计文档中的语义是否有稳定实现”，不以 ANTLR 能否接受某个写法作为唯一标准。

## 1. 结论摘要

Cy 的语法表面已经相当完整：基础类型、容器、引用、类、泛型、闭包、模式匹配、异常和模块都能进入完整编译流水线，其中大量主路径已有集成测试。当前实现不能简单归类为“尚未实现”，更准确的结论是：

- 基础表达式、控制流、数值/布尔/字符串、元组、直接联合、入口语义等主路径已经稳定实现。
- 引用、容器、类生命周期、反射、异常、接口和模块具备可工作的纵向切片，但各自仍有受控限制。
- 泛型/约束特化、闭包特化和部分 ABI 适配仍含明显的 ad-hoc 元数据与按形状分派；它们可以工作，但还没有完全收敛到稳定、声明式的阶段契约。
- `.codex/design/grammar.md` 同时混合了目标设计、当前行为和迁移历史。异常一节尤其已经过时：代码已采用 zero-cost EH，旧的显式异常状态协议已被清除。
- 真正未完成的主要边界不是 ANTLR 语法，而是跨对象接口/类型对象 ABI、完整包命名空间、TypeFlow 高阶关系和若干组合形状。

### 1.1 状态口径

| 状态 | 含义 |
|---|---|
| 完整 | 解析、语义、后端/运行时主路径均存在，并有正反测试；未发现与设计相冲突的已知缺口。 |
| 基本完整 | 文档中的核心行为已实现并测试，但存在明确、受控且会快速失败的范围限制。 |
| 部分实现 | 只实现了第一阶段、闭世界子集，或重要组合/ABI/生命周期语义仍缺失。 |
| 未实现 | 设计语义没有可用的纵向实现。 |

“实现性质”另行区分：

- **结构化**：语义在 HIR 阶段解析，并通过明确元数据传递到 MIR/codegen。
- **特化实现**：针对类型或形状分别 lowering；属于可维护的工程策略，但扩展成本较高。
- **ad-hoc/迁移态**：依赖动态属性、深拷贝模板、字符串/形状探测或跨阶段补猜语义。

## 2. 逐节实现矩阵

### 2.1 类型系统（设计文档第 1 章）

| 设计节 | 状态 | 实现性质 | 结论与主要限制 |
|---|---|---|---|
| 1.1 基础类型 | 完整 | 结构化 | `int*`、`uint*`、浮点、`bool`、`str`、`bytes`、`None` 等具备 HIR 类型、操作注册与后端 lowering。 |
| 1.2 容器类型 | 基本完整 | 特化实现 | `list`、`ilist`、`dict`、`set`、`tuple`、`array`、`slice` 均有实现；容器 ABI/生命周期主要按具体类型分别实现，`ilist` 不是完全独立的底层容器。 |
| 1.3 引用类型 | 基本完整 | 结构化为主 | `ref`、`cref`、`uref`、`vref` 及转换、赋值、生命周期测试覆盖广；`vref` 与跨对象未知布局仍受 ABI 限制。 |
| 1.4 复合类型 | 部分实现 | 混合 | `const`、数组、直接联合、variant、函数类型均存在；按值 class callable、类型对象和跨对象布局没有完全闭合。 |
| 1.5 类型即约束 | 部分实现 | ad-hoc/迁移态 | 泛型、duck/class/union 参数和单态化可用，但特化实例通过未声明的动态属性、模板深拷贝和多个分派 mixin 协作；TypeFlow 高阶关系仍在未实现清单。 |
| 1.6 联合与存储 | 基本完整 | 结构化+特化 | 直接联合、variant/tagged storage、赋值与分支收窄有测试；callable-union 和若干 ABI 路径仍为专项实现。 |
| 1.7 `None` | 完整 | 结构化 | 字面量、类型、联合和分支收窄均进入正式语义链路。 |
| 1.8 反射 | 部分实现 | 闭世界特化 | 反射集成测试覆盖广；运行时类型对象与动态构造依赖已知类型枚举，跨对象未知具体布局结果尚未实现。 |
| 1.9 引用转换与生命周期 | 基本完整 | 结构化+特化 | 转换、临时值所有权、容器元素引用和 heap lifecycle 有系统测试；借用安全仍按设计由程序员承担，部分临时值处理散布在专项 lowering 中。 |

#### 关键证据

- HIR 类型节点集中在 `cyc/hir/_nodes_types.py`，覆盖 primitive、引用、函数、容器、variant/union、约束协议和类型对象。
- `HirArrayType.size` 仍以 `Any` 表示，说明数组长度常量尚未形成严格的类型阶段契约。
- `cyc/hir/_nodes_declarations.py` 的 `HirFunction` 未声明 `_varargs_instance`、`_duck_param_instance`、`_class_constraint_param_instance`、`_union_param_instance` 等标记；这些属性由 `function_context.py`、`monomorphize.py` 和参数特化 mixin 通过 `setattr/getattr` 传播。这是本次审计最明确的 ad-hoc 实现。
- `.codex/plans/unimplemented-requirements.md` 明确记录：跨对象 interface/type-object ABI 和 TypeFlow 高阶/生命周期关系仍是部分实现。

### 2.2 内置数据类型（设计文档第 2 章）

| 设计节 | 状态 | 实现性质 | 结论与主要限制 |
|---|---|---|---|
| 2.1 数值类型 | 完整 | 结构化 | 字面量、算术、比较、转换、溢出相关 lowering 和基础类型操作注册完整。 |
| 2.2 布尔类型 | 完整 | 结构化 | 条件语义、逻辑运算和短路控制流均为正式 lowering。 |
| 2.3 字符串 | 基本完整 | 特化实现 | UTF-8 字符串、常用操作和运行时支持可用；Unicode 表已生成，grapheme 相关能力仍是第一阶段而非完整文本引擎。 |
| 2.4 列表/不可变列表 | 基本完整 | 特化实现 | 构造、索引、切片、迭代、赋值和生命周期路径成熟；底层 raw-buffer cleanup 较多，`ilist` 的独立不可变存储语义有限。 |
| 2.5 元组 | 完整 | 结构化+特化 | 构造、解包、索引、比较、返回和生命周期有大量集成测试。 |
| 2.6 字典 | 基本完整 | 特化实现 | 构造、读写、成员关系和生命周期可用；哈希/键 ABI 依赖运行时专项实现。 |
| 2.7 集合 | 基本完整 | 特化实现 | 常规构造、成员与集合操作存在；同样依赖专用运行时布局。 |
| 2.8 数组 | 基本完整 | 特化实现 | 固定长度类型、索引、赋值与生命周期存在；`builder_expressions.py` 中构造器只接受零参数或单个 list literal，关键字参数会显式拒绝。 |
| 2.9 切片 | 部分实现 | 特化实现 | `a[start:stop:step]` 和显式 `slice(...)` 可用，list 与自定义 `__getitem__/__setitem__` 路径有实现；文档所写“独立的 `a:b` 表达式”不是当前 ANTLR 表达式语法，通用容器切片也未统一。 |

#### 文档偏差

`Cy.g4` 只在下标语法中接受冒号切片；`slice(...)` 是普通构造表达式。因而设计文档第 2.9 节应改写为“下标中的切片语法产生 `slice` 值”，不应暗示 `1:5` 可以作为独立表达式。

### 2.3 变量与常量（设计文档第 3 章）

| 设计节 | 状态 | 实现性质 | 结论与主要限制 |
|---|---|---|---|
| 3.1 变量、声明与常量 | 部分实现 | 结构化+迁移态 | 作用域、声明、赋值、类型检查和 definite-assignment 主路径存在；常量求值仅覆盖字面量、名称、二元/一元表达式等纯子集，并通过动态 `_const_value` 附着结果。完整编译期解释器尚不存在。 |

`cyc/hir/semantic_analysis/const_eval.py` 是保守的有限 evaluator，这与“常量表达式第一阶段”相符，但设计文档需要明确可求值表达式集合，避免把语法可写误解为均可编译期执行。

### 2.4 函数（设计文档第 4 章）

| 设计节 | 状态 | 实现性质 | 结论与主要限制 |
|---|---|---|---|
| 4.1 函数语法、参数与泛型 | 部分实现 | ad-hoc/迁移态 | 普通参数、默认值、`*args`、`**kwargs`、重载和泛型调用均有主路径；泛型/varargs 实例身份由动态函数属性和多套 specialization 分派维护，部分重载场景仍显式不支持运行时 `**dict`。 |
| 4.2 返回语义 | 基本完整 | 结构化 | 标量、聚合、引用、联合和异常 cleanup 的返回路径均有实现；复杂按值 ABI 仍受 class/type-object 边界限制。 |
| 4.3 闭包与 lambda | 部分实现 | 混合 | capture、lambda、运行时 callable 和调用 lowering 可用；闭包特化与捕获 metadata 尚未完全声明化，按值 class/ref callable 的跨边界组合仍有限制。 |

#### ad-hoc 判定依据

这部分不是因为“代码分散”而被判为 ad-hoc，而是因为同一个语义事实没有稳定的数据模型：

1. `HirFunction` 数据类不拥有对应字段。
2. 语义分析用 `setattr(func, marker, True)` 标记模板/实例。
3. 后续名称解析、MIR 声明 lowering 和 codegen 再以 `getattr(..., False)` 判断。
4. 当前 `tools/audit_cyc_adhoc_contracts.py` 未覆盖这一组动态标记，因此“ad-hoc 审计通过”不能证明该边界已经清理。

建议将模板种类、实例来源、特化实参和 capture ABI 合并为显式的 HIR metadata 数据类，并让 MIR 只消费 resolved metadata。

### 2.5 类与面向对象（设计文档第 5 章）

| 设计节 | 状态 | 实现性质 | 结论与主要限制 |
|---|---|---|---|
| 5.1 类与 RAII | 基本完整 | 结构化+特化 | 构造、字段、方法、复制/销毁、返回和异常 cleanup 已形成纵向链路；布局为扁平化实现，少数路径仍有 raw-copy fallback，抛异常析构等复杂组合受限。 |
| 5.2 复制与引用 | 基本完整 | 结构化 | 值复制、引用赋值、容器/字段生命周期有广泛测试；按值 class ABI 仍需关注复制/销毁与跨对象一致性。 |
| 5.3 运算符重载 | 基本完整 | 结构化 | 支持的运算符集合、候选解析和 resolved metadata 路径存在；未支持目标会在语义或 lowering 阶段快速失败。 |
| 5.4 继承 | 部分实现 | 受控特化 | 单继承和受限多继承可用；`class_layout.py` 明确拒绝重复基类、菱形继承和字段冲突，不是任意 C++ 式多继承。 |
| 5.5 约束、接口与 `vref` | 部分实现 | 第一阶段/特化 | constraint、结构化匹配、witness 和 `vref` 调用已有大量测试；静态方法/构造 witness、未知 concrete layout 与跨对象接口 ABI 未完全闭合。 |
| 5.6 一等类型 | 部分实现 | 闭世界特化 | 类型别名、类型对象、反射和部分动态构造可用；动态结果仍依赖编译期已知类型集合，跨产物类型身份和布局尚未完成。 |

#### 多继承防御规则

设计文档强调的“拒绝歧义”已经落实：布局线性化阶段会拒绝重复/菱形结构和字段冲突。因此这里的“部分实现”不是静默错误，而是实现范围比文档可能暗示的通用多继承更窄。

### 2.6 控制流（设计文档第 6 章）

| 设计节 | 状态 | 实现性质 | 结论与主要限制 |
|---|---|---|---|
| 6.1 条件语句 | 完整 | 结构化 | `if/elif/else`、布尔转换、短路和分支类型收窄进入 CFG/MIR 正式路径。 |
| 6.2 循环 | 基本完整 | 结构化+特化 | `while`、`for`、`break`、`continue`、`else`、序列迭代和 iterator protocol 可用；内置容器迭代器按类型分别实现，未知协议会显式失败。 |
| 6.5 模式匹配 | 基本完整 | 结构化+形状分派 | 常量、捕获、序列/类等模式与 guard 有实现和测试；未发现完整 exhaustiveness 分析要求，若文档将其视为保证则尚未实现。 |

设计文档编号从 6.2 跳到 6.5，建议修正编号或补充缺失章节，避免把目录空洞误解为尚未实现的语法项。

### 2.7 异常（设计文档第 7 章）

| 设计节 | 状态 | 实现性质 | 结论与主要限制 |
|---|---|---|---|
| 7.1 异常语法与执行模型 | 部分实现 | zero-cost EH + 形状分类 | `raise`、`try/except/else/finally` 主路径走 LLVM zero-cost EH；旧显式状态协议已清除。但 `_exception_lowering_try_fast_path_01.py` 对未支持组合直接抛 `NotImplementedError`，说明尚非所有语法组合均能 lowering。 |
| 7.2 异常层次 | 基本完整 | 结构化 | 内建层次、用户异常继承、匹配和传播有实现与大量集成测试。 |
| 7.3 `StopIteration` | 基本完整 | 结构化+特化 | `for` 与 iterator protocol 的终止路径已接入；内置序列和用户迭代器仍分别 lowering。 |

#### 严重文档过时

设计文档第 7 章仍描述 legacy explicit-state 异常协议及其 marker。当前实现和审计证据与之相反：

- `tools/audit_exception_abi_residuals.py` 报告 exception ABI residual 为 0。
- 82 个 Cy 源文件中显式异常状态函数、marker 与 legacy callable target 均为 0。
- 当前 unsupported shape 的错误信息明确写明 legacy explicit-state try lowering 已退役。

因此该段不能继续作为“当前语法语义”保留。应改为 zero-cost EH 契约，并单列当前不支持的 `try/except/else/finally` 组合。

### 2.8 模块系统（设计文档第 8 章）

| 设计节 | 状态 | 实现性质 | 结论与主要限制 |
|---|---|---|---|
| 8.1 导入 | 部分实现 | 第一阶段 | 文件模块、名称绑定和常用导入写法可用；完整 package namespace、相对导入与模块产物身份拆分仍在未实现清单。 |
| 8.2 导出 | 基本完整 | 约定式 | 下划线私有规则和导出过滤存在；当前策略较直接，主要依赖源名称前缀，尚非完整显式导出系统。 |
| 8.3 模块文件结构 | 部分实现 | 第一阶段 | dotted lookup 和模块加载主路径存在；package、namespace、artifact/cache identity 尚未完全分离。 |
| 8.4 程序入口 | 基本完整 | 结构化 | 顶层执行、`__name__` 与入口合成已有 scope/entry 测试；未发现阻断设计示例的缺口。 |

`.codex/plans/unimplemented-requirements.md` 的 UR-003 是这里的权威未完成项；语法文档应链接该边界，而不是只描述目标行为。

### 2.9 完整示例（设计文档第 9 章）

| 项目 | 状态 | 结论 |
|---|---|---|
| 文档内完整示例 | 基本完整 | 将原样代码提取为临时 `.cy` 文件后可以编译到 LLVM IR。该示例没有作为稳定 fixture 纳入测试，本次运行探针也未形成可重复的程序输出断言，因此不能单凭“可编译”证明所有运行时行为。 |

仓库中的 `examples/hello.cy` 已通过 `./cy run` 实际执行并输出 `Hello, Cy!`。建议把第 9 章示例迁移为 integration fixture，并同时断言 stdout、退出码和异常 cleanup。

### 2.10 开放问题（设计文档第 10 章）

| 开放项 | 当前状态 | 结论 |
|---|---|---|
| 并发/异步 | 未实现 | 未发现与设计目标相当的语言级并发/async 纵向实现。 |
| 接口与 ABI 扩展 | 部分实现 | `vref`/witness 已有第一阶段；跨对象未知 concrete layout、类型对象身份和按值结果仍未闭合。 |
| 泛型与类型流深化 | 部分实现 | 单态化可用，但 TypeFlow 高阶、parity 和生命周期关系仍未完成，当前特化 metadata 也需要结构化。 |

## 3. 设计防御规则审计

| 规则 | 判定 | 说明 |
|---|---|---|
| 多继承歧义必须拒绝 | 已落实 | 布局阶段显式拒绝重复基类、菱形结构和字段冲突。 |
| 逃逸引用捕获的安全由用户承担 | 已落实 | 编译器不声称提供完整 borrow checker；引用/临时值生命周期仍有 cleanup 保护。 |
| 分支不会自动合成为 variant | 已落实 | union/variant 转换是显式类型语义，分支合流不静默创造 tagged storage。 |
| 前端解析成功不等于后端支持 | 仍需文档化 | 数组构造、异常组合、接口调度等路径存在明确的 `NotImplementedError`/语义拒绝。 |

## 4. 横向架构发现

### 4.1 已经收敛的边界

- 编译主线基本遵守“ANTLR CST → HIR → 语义分析 → MIR → LLVM IR → LLJIT”。
- overload、名称绑定和主要类型推导在 HIR 语义阶段完成，MIR 大多消费 resolved metadata。
- 异常 ABI 已从 legacy explicit-state 迁移到 zero-cost EH，残留审计为零。
- 旧的字符串化 ABI/语义探测、静默 capability fallback 等已被 ad-hoc baseline 标记为清除。
- 大量 unsupported 路径采取显式快速失败，而不是静默生成错误代码。

### 4.2 尚未收敛的边界

1. **函数特化 metadata 没有数据模型。** 动态属性跨越名称解析、单态化、MIR 和 codegen，是当前最需要优先清理的 ad-hoc 契约。
2. **常量值仍动态挂载。** `_const_value` 应成为声明节点或专用 semantic-result 表中的显式字段。
3. **异常支持按组合形状枚举。** zero-cost ABI 已稳定，但语言层的全部 `try` 组合尚未完成。
4. **容器实现高度专项化。** 这不是临时 fallback，但会造成复制/销毁/异常 cleanup 逻辑分散；任何 ABI 修改必须成组验证。
5. **模块与跨对象 ABI 仍是第一阶段。** package namespace、artifact identity、interface/type-object 跨对象布局是明确缺口。
6. **语法文档缺少“实现范围”标签。** 目标设计、已实现子集和迁移历史混写，使读者无法仅凭文档判断可用性。

### 4.3 ad-hoc 审计工具的盲区

`tools/audit_cyc_adhoc_contracts.py --json` 本次通过，只有 7 个允许的 findings、0 violations：

- raw ABI symbol namespace boundary：4
- `repr(type)` 诊断/键用途：2
- reserved source-name policy：1

但该工具没有识别 `HirFunction` 上的动态 specialization markers。因此后续应新增一条规则：禁止对 HIR/MIR 节点写入数据类未声明的语义属性，或提供一个明确的 allowlist 并逐步清零。

## 5. 验证记录

### 5.1 已执行

| 检查 | 结果 |
|---|---|
| `conda run -n cylang python tools/audit_cyc_adhoc_contracts.py --json` | 通过；0 violations，7 个已登记 findings。 |
| `conda run -n cylang python tools/audit_exception_abi_residuals.py --enforce-source-budget --summary-only --keep-going --cy-glob 'examples/**/*.cy' --cy-glob 'web/examples/**/*.cy' --cy-glob 'builtins/*.cy'` | 通过；exception ABI residual、marker、显式状态函数、legacy callable target 均为 0。 |
| `conda run --no-capture-output -n cylang python -m unittest discover -s tests/unit -q` | 通过；4,142 个测试。 |
| `conda run --no-capture-output -n cylang python -m unittest discover -s tests/integration -q` | 通过；1,736 个测试。 |
| 第 9 章完整示例提取后调用 `compile_file` | 成功生成 LLVM IR。 |
| `conda run --no-capture-output -n cylang ./cy run examples/hello.cy` | 通过；输出 `Hello, Cy!`。 |

合计 5,878 个 unit/integration 测试通过。测试数量用于说明现有行为覆盖面，不等价于每个设计组合均已证明。

### 5.2 验证限制

- `cylang` Conda 环境没有安装 `pytest`，因此使用仓库测试兼容的 `unittest discover` 运行完整 unit/integration suite。
- 第 9 章示例只建立了编译证据，未建立稳定的 stdout/退出码回归证据。
- 本报告是静态设计—实现映射和现有测试审计，没有对每个语法组合做穷举生成测试。

## 6. 建议的后续顺序

1. 修订 `.codex/design/grammar.md` 第 7 章，删除 legacy explicit-state 当前态描述，改写为 zero-cost EH 与已支持组合矩阵。
2. 将泛型、约束、varargs 和 closure 特化标记收敛为显式 HIR metadata，并扩大 ad-hoc 审计规则。
3. 为第 9 章完整示例建立持久 integration fixture，断言编译、执行、输出和清理行为。
4. 在每个设计小节增加“当前实现范围/已知限制/对应测试”链接；目标设计和实现状态分栏维护。
5. 继续完成 UR-003、UR-004、UR-005，即模块产物拆分、跨对象 interface/type-object ABI 和 TypeFlow 高阶关系。
6. 在上述边界稳定后，再统一容器/类值的 copy、destroy、assignment、return 和 exception-cleanup 复用，减少按类型重复 lowering。

## 7. 最终判定

当前 Cy 不是“只有语法壳、后端靠临时拼接”的状态。多数常用语言能力已经有真实的 HIR—MIR—LLVM/LLJIT 纵向实现和大规模测试。与此同时，也不能把 `.codex/design/grammar.md` 全文视作已经兑现的语言规范：

- **完整或基本完整**：基础类型、数值/布尔/字符串主路径、列表/元组/字典/集合主路径、直接联合、条件与循环、返回、基础类生命周期、运算符重载、入口语义。
- **部分实现且需明确标注**：泛型/约束、闭包复杂 ABI、多继承、接口/`vref`、一等类型、通用切片、异常组合、模块/package。
- **明确 ad-hoc/迁移态**：函数特化的动态 HIR 属性、常量值动态属性、若干按形状枚举的 lowering。
- **未实现或尚未形成纵向能力**：语言级并发/异步、完整 package namespace、跨对象未知布局的 interface/type-object ABI、完整 TypeFlow 高阶与生命周期关系。

因此，下一阶段工作的重点不应继续扩张 ANTLR 表面，而应把已经能工作的特化路径收敛成显式阶段契约，并让设计文档准确地区分“目标语义”“当前支持子集”和“迁移历史”。
