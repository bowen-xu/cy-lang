# Cy Compiler — TODO

> 基于当前代码、`docs/grammar.md`、`docs/plan.md` 重新整理。语法文件已经覆盖很多未来语法，但不少后端仍是 placeholder 或半实现。

## P0：当前正确性缺口

- [ ] **消除剩余异常 stub** — `try/raise` 仍是 flag stub，缺异常对象、类型匹配、`except as` 绑定和跨函数传播；循环内 `raise StopIteration` 已支持为 break。
- [ ] **补齐动态类型反射** — `isinstance/type` 目前仅支持静态 primitive/class，variant/继承动态场景仍待实现。

## 类型系统与语义分析

- [ ] **复合类型后端语义** — `list/dict/set/tuple/array/variant/optional/A|B` 已有真实 HIR 类型节点和解析；list/tuple/dict/set 字面量已有基础类型推断。tuple struct 返回、tuple literal lowering 与 tuple 解构赋值已有基础实现；list/dict/set/array/variant 后端仍未完成。
- [ ] **array[T, N]** — 支持编译期定长数组、`array[T, ...]` 从 ilist 推断长度、下标读写和默认初始化。
- [ ] **variant/optional** — 实现 tag + union 表示、构造、赋值、`isinstance/type` 动态检查与 vtable/switch dispatch。
- [ ] **协议类型检查** — 将 `ProtocolChecker` 接入类型推断/泛型约束，真实验证 `Iterable`/`Iterator`/用户协议的方法集合。
- [ ] **泛型单态化** — 合并 `TypeInferrer._monomorphize()` 与 `passes/monomorphize.py` 两套逻辑，实现类型参数替换、实例缓存、约束/default 校验和调用点重写。
- [ ] **`@overload` 决议** — 当前只收集 overload，需按参数类型、继承/子类关系、最近定义规则选择候选。
- [ ] **定值分析（部分完成）** — 函数 `return` 类型、普通变量赋值/redefinition 类型已检查；声明后延迟初始化变量的直线 use-before-assignment 已诊断，仍需跨 if/while/try 分支的路径敏感 definite-assignment。
- [ ] **类成员语义分析（部分完成）** — `__init__` 字段类型已推断并用于 HirAttr 访问；`obj.method()` 已使用方法参数/返回类型做基础检查；仍需继承/重载/泛型方法场景的完整解析。

## HIR/语法占位

- [ ] **实现 `new`** — 当前已移除 `0:int` 占位并显式报错；仍需 HIR 节点、类型检查、MIR lowering、malloc/free/析构链。
- [ ] **实现 `array(...)` 构造** — 当前已移除 `0:int` 占位并显式报错，后端仍未实现。
- [ ] **实现 `variant(...)` 构造** — 当前已移除 `0:int` 占位并显式报错，后端仍未实现。
- [ ] **实现 slice lowering** — builder 已生成 `HirSlice`，但 slice 下标/赋值的 lowering 和运行时仍未实现。
- [ ] **实现关键字参数与动态解包语法** — `arglist` 当前只有普通 `expr`，尚无 `name=value`、`*args`、`**kwargs` 调用语义。

## MIR Lowering

- [ ] **补齐未 lowering 的 HIR 节点** — `HirSubscript`/`HirSlice` 仅支持 class `__getitem__/__setitem__`；list/dict/set literal 仍未实现。
- [ ] **顶层变量与模块全局** — `MirModule.global_vars` 基本未接入，顶层 `HirVarDecl` 没有完整 lowering/codegen。
- [ ] **方法调用** — 支持 `obj.method(...)`、方法绑定、`self`/receiver 类型解析；当前属性访问主要按字段 load 处理。
- [ ] **完整运算符重载** — 支持 `__add__`、`__sub__`、`__eq__`、`__getitem__`、`__len__`、`__iter__` 等 dispatch，不只左侧简单 `HirNameRef` 的部分路径。
- [ ] **class field layout** — 按接收者类型解析字段索引，保留字段类型，支持继承布局；当前字段扫描和索引是简化全局查找。
- [ ] **RAII 作用域析构（部分完成）** — if/elif/else/while/for/try 各分支 body 内已有块级析构；仍需 early return、break/continue、异常路径上的析构。
- [ ] **`__assign__` 拷贝语义** — 新变量 `y = x`、参数值传递、默认逐字段拷贝和自定义 `__assign__` 仍不完整。
- [ ] **`del` 语义** — parser 接收 `del`，builder 只转 expr/pass，需支持堆对象手动析构和释放。
- [ ] **`nonlocal/global` lowering** — resolver 有基础绑定，MIR 当前直接 `pass`，需支持跨函数/全局读写。
- [ ] **闭包对象与引用捕获** — 当前嵌套函数通过追加隐式参数传值/地址，缺少闭包对象、生命周期、`nonlocal` 引用捕获语义。

## 控制流与异常

- [ ] **真实异常模型** — `try/raise` 当前是 flag stub；需异常对象、类型匹配、`except ... as` 绑定、传播和 cleanup。
- [ ] **StopIteration 语义** — for 循环体内 `raise StopIteration` 应等价 break；iterator `__next__` 抛出 StopIteration 应正常终止。
- [ ] **通用迭代器 for** — `_lower_for_general()` 只裸调用 `__iter__`/`__next__`，需接入协议检查和结束条件。
- [ ] **range 语义（部分完成）** — 已支持字面量/动态负步长和编译期 step=0 诊断；动态 step=0 当前表现为空迭代，长期考虑切换到 `builtins/range.cy` 的 Iterator 实现。

## 内建类型、运行时与字符串

- [ ] **str 一等类型** — `{ptr, len}` struct 需要能作为普通值传递、存储、返回，并支持比较、拼接、切片和生命周期/所有权规则。
- [ ] **list/dict/set runtime** — 实现集合运行时或 LLVM IR lowering，包含构造、下标、append/add、len、迭代。
- [ ] **`__str__` 方法体系（部分完成）** — primitive `__str__` 已通过 `cyc/grounding.py` 方法表解析到 grounded `_X_to_str`，普通 primitive 表达式可调用 `x.__str__()`；`print(obj)` 已支持用户类 `__str__`；仍需协议化/动态 dispatch。
- [x] **`print` 纯 Cy 化（静态 args）** — 静态 `*args` 调用会实例化固定参数版本，并展开 `for v in values`；`print` 不再走 MIR inline 特判。动态 `func(*x)` 参数包延期实现。
- [x] **print 参数语义（静态 args）** — 静态 `print(a, b, c, sep="...", end="...")` 已通过 `builtins/print.cy` 输出；动态参数包 `print(*x)` 延期实现。
- [ ] **runtime 字符串所有权** — `_print` 已明确接收 lowered `(ptr, len)` 且不 free；仍需为 `_X_to_str` malloc 字符串、`_bool_to_str` 静态字符串和字符串字面量制定统一所有权/释放规则。
- [ ] **float to str 健壮性** — `_float*_to_str()` 固定 32 字节 buffer，需处理长度、格式和内存错误。

## 模块、包与缓存

- [ ] **模块导入语义** — 当前 import 主要通过 HIR 合并实现，需支持命名空间、alias、`from ... import ...`、private/export 规则。
- [ ] **包系统** — 支持 dotted module 到路径映射、目录 `__init__.cy`、包搜索路径；当前 `_find_module()` 只找 `name.cy`。
- [ ] **统一 builtins 加载** — 当前只自动注入 `builtins/print.cy`，需要明确并加载 `builtins/range.cy` 等内建模块。
- [ ] **持久增量编译缓存** — `cyc/cache/__init__.py` 为空，当前仅 `compile_file()` 内有进程内 dict/hash cache。
- [ ] **导入 pipeline 一致性** — `_compile_hir()` 只到 HIR/infer，未跑 const eval/monomorphize/MIR；需要明确导入模块和主模块的处理边界。

## 反射与内建函数

- [ ] **`isinstance`** — 当前 lowering 恒 true，需要静态可判定时消解，variant/继承场景走运行时 tag/type check。
- [ ] **`type(expr)`** — 当前 lowering 恒 0，需要定义类型值表示和静态/动态类型返回语义。
- [ ] **`hasattr`** — 当前只查字段和 primitive `__str__`，需查方法、继承链、protocol/variant 分发能力。

## 测试与文档同步

- [ ] **建立自动化测试** — 目前主要依赖 `examples/`，需要单元/集成测试覆盖 parser、HIR、MIR、LLVM、运行时。
- [ ] **补充示例覆盖** — 增加真实 multi-return、container、slice、generic、const、from import、decorator、keyword args、negative range step 测试。
- [ ] **标记 experimental 示例** — 对依赖半实现能力的 try/RAII/opover/ref/nonlocal/lambda/isinstance/hasattr 示例明确状态。
- [ ] **更新 `docs/plan.md` 状态** — Phase 表仍全部写“待开始”，已严重过期。
- [ ] **同步 `docs/grammar.md` 与实现** — 标注 parser-level-only 的语法，避免把尚未 lowering/codegen 的功能写成已支持。

## 代码质量（本轮已完成部分）

- [x] **集中 grounded registry** — `cyc/grounding.py` 统一管理 grounded 函数、模块可见性、primitive 方法表和 runtime source；HIR/MIR/LLVM 均从 registry 查询。
- [x] **删除死代码 `_lower_binop_as_call`** — 逻辑已在 `_lower_expr` 的 HirBinOp 分支中内联，定义为未调用。
- [x] **删除死代码 `__str__` intrinsic stub** — HirNameRef 分支中 unreachable 的 `_btoa/_ftoa/_itoa` 调用已删除（由 HirAttr 分支覆盖）。
- [x] **提取 `_emit_grounded_call`** — grounded call 发射提取为独立方法；旧 `_is_print_call` 已随 inline print 清理删除。
- [x] **类成员字段类型推断** — TypeInferrer 扫描 `__init__` 中 `self.x = ...` 赋值推断字段类型并用于 HirAttr 类型推断。
- [x] **RAII 块级作用域析构** — if/elif/else/while/for/try 各分支 body 内新增块级析构，`_leave_scope()` 反向发射作用域内析构。
- [x] **range 负步长/step=0** — 识别 `range(a, b, -n)` 生成 CMP_GT，编译期 step=0 报错 ValueError。
- [x] **tuple 解构赋值** — `a, b = pair()` / `a, b = (1, 2)` 生成 tuple GEP+LOAD 并逐目标 STORE，带基础 arity/type 检查。
- [x] **HirPass lowering** — `pass` 语句在 MIR lowering 中作为显式 no-op 处理。
- [x] **range 动态步长方向** — `range(start, end, step_var)` 根据运行时 step 正负选择 `< end` / `> end` 条件，避免动态负步长空循环。
- [x] **直线 use-before-assignment 诊断** — `x: int64; return x` 现在在类型推断阶段报错，后续 `x = ...` 会标记为已赋值。
- [x] **类方法调用类型推断** — `obj.method()` 现在解析类方法定义，检查显式参数类型，并使用声明返回类型。
- [x] **ANTLR 缩进 token 化** — `CyLexer` 直接生成 `INDENT`/`DEDENT`，`Cy.g4` 的 block 改为缩进 token，不再通过 `preprocess()` 注入 `{}`。
- [x] **清理 `Cy.g4` 过期文件头** — 移除 minimal bootstrap / `{}` block 的旧说明。
- [x] **抽离 lexer 缩进逻辑** — 缩进栈、EOF DEDENT、括号内换行跳过等 Python 逻辑移到 `antlr/CyLexerBase.py`，`Cy.g4` 只保留导入/绑定。
- [x] **primitive `__str__` 方法表** — `int*/uint*/float*/bool/str.__str__` 通过共享 `PRIMITIVE_METHODS` 解析，`_print(str)` 也可接收普通 str 值。
- [x] **用户类 `__str__` 打印** — `print(obj)` 通过类方法表查找 `Class____str__`，缺失时编译期报错。
- [x] **静态 `*args` 单态化** — `func(a, b, c)` 调用 `def func(*values)` 时生成固定参数实例，并将 `for v in values` 静态展开。
- [x] **`print.cy` lowering 路径** — `print` 调用现在使用静态 `*args` 实例化后的 `builtins/print.cy` 函数体，移除调用点 MIR inline print 特判。
- [x] **通用 string literal 值** — 字符串字面量可作为普通 `str` 值传参/返回，不再只服务于 print inline 特判。
- [x] **清理旧 print inline 代码** — 删除 `_emit_print_arg/_emit_print_sep/_emit_print_end/_is_print_call` 和 LLVM `_print(STR/STR_VAL, ...)` tag ABI；runtime `_print` 签名改为 `(char*, int64_t)`。
- [x] **关键字参数调用** — parser/HIR/类型检查/lowering 支持 `name=value` 调用参数，静态 `*args` 单态化会用关键字覆盖默认参数。

## 代码质量（后续建议）

- [ ] **拆分 `_translate_instr` 长方法** — LLVM codegen 指令翻译 ~400 行，按 opcode 分组提取子方法。
- [ ] **拆分 `_lower_expr` HirCall 分支** — constructor/defarg/capture 逻辑可提取为独立方法。
- [ ] **统一 monomorphization 两套逻辑** — `TypeInferrer._monomorphize` 与 `Monomorphizer` 有重复功能。

## 延期方向

- [ ] 优化 pass（常量折叠、DCE、内联）
- [ ] 调试信息（DWARF）
- [ ] LSP 语言服务器
- [ ] 编译器自举
- [ ] 标准库扩展
- [ ] 并发模型
