# TypeFlow 完整算法研究与实现计划

本文是独立类型推断算法 `typeflow/` 的完整实现计划。它面向一个目标：把“编译期模拟程序运行过程，通过静态控制流分析推断可能类型；多个可能类型可推断为 variant；variant 在上下文中可被确定或标记为不确定”的思路，做成可验证、可扩展、可接入 Cy 的独立 Python 算法模块。

当前仓库中的独立实现已经从最小原型推进为可验证的 TypeFlow 主干：

- `typeflow/domain.py`
- `typeflow/model.py`
- `typeflow/cfg.py`
- `typeflow/engine.py`
- `typeflow/incremental.py`
- `typeflow/functions.py`
- `typeflow/classes.py`
- `typeflow/policy.py`
- `typeflow/reporting.py`
- `typeflow/cy_bridge.py`
- `typeflow/adapters/cy_hir.py`
- `tools/typeflow_gate.py`
- `.github/workflows/typeflow.yml`
- `tests/unit/test_typeflow.py`
- `tests/unit/test_typeflow_fixtures.py`
- `tests/unit/test_typeflow_cy_hir_adapter.py`
- `tests/unit/test_typeflow_cy_bridge.py`
- `tests/unit/test_typeflow_gate.py`

完成性审计入口见 `docs/typeflow-completion-audit.md`。该审计按本文第 2 节的
11 条完整性标准逐项区分：独立算法模块已满足的证据、仍需复跑的 gate、以及
不应混入当前阶段完成条件的后续 Cy 接入/compiler-layer 工作。

截至当前实现，核心单测/fixture/semantic-HIR adapter/gate-runner 套件为
`2369 tests OK`。`tests/unit` 的 Python embedded Cy corpus 已达到
`755 files / 2012 reports / 0 failures / 2006 same / 6 typeflow_more_precise`；
其中异常/cleanup 压力最大的 `tests/unit/test_codegen_eh.py` 为
`744 files / 1998 reports / 0 failures / 1994 same / 4 typeflow_more_precise`。
最近一次实际运行的完整 `ci` preset 通过：56 个 gate 全部 returncode=0，
覆盖 `unit-core`、HIR adapter coverage、source report/suggest/enforce、
focused integration corpus、integration stable chunks、selected enforcement
和 annotation apply validation；`unit-core` 为 `2369 tests OK`，真实语料
report/enforcement/apply gates 均为 0 failures / 0 diagnostics /
0 lowering issues。
本轮补齐了模块初始化期同模块函数调用、空 dict 上下文类型化、模块 namespace
函数值调用真实 function summary/effects、裸函数名函数值解析及泛型函数值
callable storage pinning、higher-rank-style callable storage / 泛型函数值在
`apply(f: callable[[T], T], value: T)` 这类外层泛型上下文中可等普通参数绑定后再实例化到具体 callable
signature，`use(f: callable[[], T], fallback: T)` 这类返回侧上下文以及
`def use(f: callable[[], T]) -> int64: return f()` 这类函数返回注解上下文
都可具体化 callable-local generic，actual-side variant/union 会展开为运行候选并合并
callable-local binding，普通 generic binding 也共享该 actual-side 候选展开以支持
higher-order visible generic callback 检查；direct mutable-container generic call
会对 `variant[list[A], list[B]] -> list[T]` 这类 actual-side variant 做受控 branch summary，
且 ordinary function、instance method、interface slot method fallback、
type-object static method、direct constructor、name-bound type-object constructor call 与 type-object invoke constructor surface
会复用同一 concrete branch 求解后 join 返回/effects；同一次调用中 `list[T]` / `dict[K, V]`
这类不变容器内绑定出的同名 generic 必须约束后续 scalar `T` 保持一致，且该 expected return 可穿过条件表达式和定长
tuple/list/set/dict/array 返回结构、静态 tuple/list/dict index access、静态 tuple/list slice access、literal/tuple/class pattern-match subject、专用 `IsInstance` / `TypeIs`、builtin `isinstance(...)` value predicate subject 与 builtin `issubclass(...)` type-object predicate subject、type-of / `type(...)` comparison subject、`type(...)` keyword / 静态 `**kwargs` subject、泛型构造 field/method access、一等 type-object 泛型构造 `Call` / `Invoke` member access、variant constructor、unsafe-cast、deref、rvalue-ref、type-of / `type(...)`、primitive unary wrapper、primitive binary wrapper、普通泛型函数 `Call`、单一可解析的泛型实例 `MethodCall`、expected concrete class 驱动的泛型构造 `NewObject` 和一等 type-object 泛型构造 `Call` / `Invoke` 下发到嵌套 `Invoke`；`x: int64 = f()` 这类声明初始化接收类型也能
反向绑定 `callable[[], T]` 的返回泛型，已声明局部变量、字段、list/dict
索引赋值和 tuple/destructuring target 上下文也会把目标 storage 传给 RHS
`Invoke`，单一普通函数/构造器/实例方法候选的位置参数、显式 keyword 参数注解、以及静态 `*args` / `**kwargs`
unpack 后的参数注解也会作为 expected type
下发到直接或容器嵌套实参 `Invoke`；单一 callable storage 签名和唯一 lambda/local-function
callable 的 `Invoke` 也会把参数签名、静态 `*args` unpack 后的参数签名、以及由 expected return 绑定后的 callable-local 泛型参数签名下发到嵌套实参；
expected callable storage 还会补齐 lambda/local-function 缺省参数/返回注解，使定义体 `return`
中的嵌套 `Invoke` 继续接收返回上下文；函数/方法/构造器的普通或 keyword 静态实参（包括可静态读取的 index/field 实参、type-literal / type-of 实参、bool literal、无 overload 风险的静态 unary/binary operator 实参、带 condition narrowing 的 branch-sensitive conditional expression、short-circuit bool operator、variant/unsafe-cast wrapper、isinstance/type-is/hasattr predicate、静态 array literal 和 slice expression）可先绑定外层泛型参数，再把替换后的 callable
参数 expected storage 下发到 lambda/local-function 定义体；固定大小 `array[T,N]` 的 `index(...)` / `count(...)`
method surface 现在复用静态数组元素事实和动态 declared storage、容器/视图/迭代器
`.contains(value=...)` keyword method surface 复用 positional membership 折叠和 saved-iterator
cursor 推进、sequence `count(value=...)` keyword layout 与只接受 value 的 transfer rule 对齐、
list/set/dict/contains 等内置方法参数会从 receiver storage 下发 expected type 到直接、
keyword、静态 `*args` 和静态 `**kwargs` 中的嵌套 `Invoke`，string
search/replace/split/partition/padding/UTF-8 index 等方法参数也会按签名下发
`str` / `int64` / `bool` 上下文，`list.sort(key=..., reverse=...)` 也会向
positional / keyword / static `**kwargs` key callable 下发元素参数上下文、
向 reverse 参数下发 `bool` 上下文，
`list.extend(...)` 和 set 的 update/union/intersection/difference 族方法会从
receiver storage 下发 source iterable 元素上下文，`str.join(...)` 会向
source iterable 下发 `str` 元素上下文，
`range(...)` / `slice(...)` / `ord(...)` / `chr(...)` 会按固定 builtin
签名下发 `int64`、`str` 或 `variant[int64, NoneType]` 参数上下文，
`list(...)` / `set(...)` source iterable 和静态 `tuple(...)` source 可从外层
expected container 下发元素/tuple 上下文，`sorted(...)` / `reversed(...)`
source iterable 也可从 expected `list[T]` 下发元素上下文，且 `sorted(...)`
的 positional / keyword / static `**kwargs` key callable 可下发元素参数上下文、
`reverse` 参数可下发 `bool` 上下文；expected callable 的 `unknown`
返回只补参数、不约束 lambda/local-function 返回体，
`map(...)` 可从 expected `iter[R]` 下发 callback 返回上下文，并按 callback
参数注解把 source iterable 元素上下文传给参数源，
`filter(...)` 可从 expected `iter[T]` 下发 source iterable 元素上下文，并把
predicate 补成 `callable[[T], bool]`；`filter(None, ...)` 则保留 `None`
predicate 语义，只向 source iterable 下发元素上下文，
`zip(...)` 可从 expected `iter[tuple[A, B, ...]]` 反推各 source iterable
的元素上下文，并覆盖 `obj` / `iterable` keyword alias、`strict` bool 上下文和静态 `*args`，
`iter(...)` 可从 expected `iter[T]` 反推 source iterable 元素上下文，
`enumerate(...)` 可从 expected `iter[tuple[int64, T]]` 反推 source iterable
元素上下文，并向 `start` 下发 `int64` 上下文，
`all(...)` / `any(...)` 可在 expected `bool` 上下文中向 source iterable
下发 `bool` 元素上下文，
`dict(...)` source dict / pair iterable 可从 expected `dict[K, V]` 下发
`dict[K, V]` 或 `iter[tuple[K, V]]` 上下文，keyword 和静态 `**kwargs`
entry values 可从 expected `dict[str, V]` 下发 `V`，
`dict.update(...)` keyword 和静态 `**kwargs` entry values 可从 receiver
`dict[K, V]` 下发 `V`，source dict / pair iterable 可从 receiver 下发
`dict[K, V]` 或 `iter[tuple[K, V]]` 上下文，
`dict.get(...)` / `dict.pop(...)` 的 `default` 参数还会从外层 expected return
下发上下文，`next(iterator, default)` 的 `default` 参数同样接收外层 expected return，
`sum(...)` 的 source iterable 和 `start` 参数可从 expected numeric return
下发上下文，
`round(...)` 的 number / ndigits、三参 `pow(...)` 的 integer modulo 参数、
以及 `divmod(...)` 的左右操作数可从 expected numeric / tuple return
反推参数上下文，
`min(...)` / `max(...)` 的 source iterable、多候选参数和单 iterable 形式的
keyword default 也可接收外层 expected return，`key=` callable 也会接收
候选/元素参数上下文且不约束 key 返回体，
type-object `dict.fromkeys(...)` 的 value 参数可从 expected `dict[K, V]`
下发 `V`，key iterable 可从同一 expected 按 source shape 下发
`list[K]` / `tuple[...]` / `set[K]` / `iter[K]`，
`tuple + tuple` 现在拼接 tuple type 参数并保留静态位置与 lifetime facts、
跨模块 function summary key 的静态参数签名会按 callee 声明模块解析参数别名，
避免 imported alias 下同 storage 不同静态实参互相污染 summary cache、
增量 session 对未变化模块更新做 no-op 短路以避免无效 revision/dirty
传播，并且 TypeFlow engine 的模块初始化/可见性检查与增量 session 的依赖闭包会从
`imports`、`import_symbols`、`import_aliases` 和 `import_wildcards`
这些完整 import metadata 共同推导，避免 from-import/namespace/wildcard
独立 IR 接入契约需要重复填 `imports` 才能触发可见性、summary 和脏传播；
`import_symbols` 中带点的导出路径会按当前 module graph 的最长已知模块名前缀切分依赖，避免把
`lib.nested.symbol` 误判为必须存在 `lib.nested` 模块；JSON fixture 输入格式也覆盖同一
from-import metadata 和 dotted exported-symbol 规则；当 importer 先进入增量 session、依赖模块稍后加入时，
增量 reverse graph 会为 dotted `import_symbols` 记录可能模块前缀候选，保证后续加入 `lib` 时能唤醒
`lib.nested.symbol` 的 importer；namespace alias 和 wildcard import 同样覆盖 importer 先加入、依赖模块后加入的
dirty 唤醒；函数泛型默认类型参数单态化、class 泛型默认类型参数补全后的
闭合 value/type-object/storage annotation 表面（包括 imported generic class 的
module-qualified surface、partial semantic-HIR mangled names、以及外层函数泛型
单态化和 method receiver 泛型替换后的 class default 参数替换），generic base
substitution 会携带默认参数补全并参与 assignability/`issubclass` 判定，泛型 class 的
`implements(Interface[Assoc=T])` associated-type binding 会随实例化和默认类型参数补全一起闭合并参与
assignability/`issubclass` 判定，且 imported generic implementor 与 imported interface
constraint 会保留 module-qualified surface，以及 constructor/type-object/storage annotation
形成路径的 bounds 校验、resolved bare imported-call 恢复、storage variant 参数/赋值、variant
receiver method dispatch（包括 built-in/class 混合成员的普通、keyword 和
mutating-effect 路径，以及 keyword 调用要求所有可能 receiver 成员均可分派）、
variant type-object constructor dispatch 和 constructor effects 分支合并、overloaded
constructor candidate selection、ordinary function/method/type-object static method overload effects 分支合并、
type-object interface static witness effects 分支合并、
callable invoke 的 variant 成员可调用性检查
和 lambda/type-object 混合返回/constructor effects 合并，以及函数/方法/callable invoke/constructor
StopIteration split 的 overload applicability pruning（包括 type-object static
method 和 type-object invoke constructor），其中 split 判定会按 statement
context 从左到右模拟参数求值，使前序实参的 summary effects 能参与后续实参
类型和 overload applicability 判断，function/method/callable/constructor/type-object static method 的
StopIteration prefix effects 只物料化可能 raise 的适用候选；以及 type-object callable invoke
constructor / name-bound type-object call constructor effects 在正常路径和
StopIteration handler/break 前缀环境中的物料化与 overload pruning；statement
context 表达式在不可达环境中不再继续模拟求值，条件表达式中不可达的
name-bound type-object constructor call 会被剪枝，而可达分支仍保留
StopIteration handler/break route；public `analyze(...)` 入口现在复用 CFG
worklist 主干，覆盖 `for`、`match`、`try` 等完整控制流，并保持 condition、
linear statement 和 abrupt/exception edge effects 与 `analyze_cfg(...)` 一致，避免独立
IR 因入口不同而丢失语义；保留的结构化 `while` fallback 也会初始化并传播
escape-site facts，避免实验入口复用结构化路径时丢失逃逸边界；普通 `bool` 条件 subject、`bool(subject)` 调用、
以及 `bool` 字面量 equality/inequality 条件会把变量、静态 index 槽位或
field facts 写回为 true/false 常量事实；class `__bool__` truthiness summary effects
也会在条件求值后、分支收窄前物料化到 true/false 分支环境和 short-circuit 后续 operand
环境；如果 `__bool__` 可能 raise `StopIteration`，条件 edge 会在 true/false
分支前分裂到 handler 或 for-break 前缀环境，并只物料化可能 raise 的 `__bool__`
候选 effects；iterator protocol 的 `next(obj)` 会按
`__next__` summary 精确剪枝 StopIteration split，并把 `__next__` receiver
effects 物料化到普通路径和 StopIteration handler/break 前缀环境，且前缀环境只物料化
可能 raise 的 `__next__` 候选；`for`
循环的 iterator-protocol 进入 body 边和 StopIteration 退出边也会携带
`__next__` receiver effects，用于模拟每轮取值前后的环境变化，其中 StopIteration
退出边同样过滤 non-raising `__next__` 候选；sequence
protocol 的 `len(obj)` 会按选中的 `__len__` summary 应用 receiver effects
并参与 StopIteration split pruning / prefix effect propagation，且前缀环境只物料化
可能 raise 的 `__len__` 候选；内建 `abs(obj)`、`bool(obj)`、`str(obj)` 和
`hash(obj)` 也会复用对应 class dunder summary，在 statement-context 普通路径物料化
receiver effects，并在 StopIteration handler/break 前缀环境只物料化可能 raise 的
dunder 候选；静态 `all(...)` / `any(...)` bool reduction、`all(...)` /
`any(...)` 消费 lazy iterator 产出元素、sequence / iterator protocol 动态元素、
以及 `filter(None, ...)` lazy iterator 消费也会在元素 truthiness 检查时物料化
class `__bool__` effects，并把可能 raise 的 `__bool__` 前缀效果路由到
StopIteration handler/for-break；sequence
protocol 的 `obj[index]` 也会把 `__getitem__` receiver effects 物料化到
statement-context 普通路径和 StopIteration handler/break 前缀环境，且 StopIteration
前缀环境只物料化可能 raise 的 `__getitem__` 候选；
split 判定会按 receiver 再 index 的 statement 顺序模拟，让 receiver effects
参与 index 类型与 `__getitem__` overload applicability 判断；sequence
protocol 的 `obj[index] = value` 会按 receiver/index/value 语句顺序模拟，
并把 `__setitem__` effects 物料化到普通路径和 StopIteration handler/break
前缀环境，同时用选中 setter summary 剪枝/保留 StopIteration split，且前缀环境过滤
non-raising `__setitem__`/fallback `__getitem__` 候选；当
sequence assignment fallback 到 `__getitem__ -> ref[T]` 时，TypeFlow 现在会把
写入真正落回返回 ref 指向的参数本体、字段或嵌套 index lvalue，并保留写入值的
local-ref lifetime facts；若返回 ref 使用动态 index 参数，而调用点已经在
statement context 中把该 index 求成静态常量，则 fallback 写回会落到该具体槽位，
不会退化为清空整个容器事实；若 fallback `__getitem__` 自身路由到 StopIteration
handler/break，异常前缀环境只应用 `__getitem__` 已发生的 summary effects，
不会把尚未返回的 ref 误当成已完成写回。普通 function/method/local callable
summary 返回 `ref(param.field)` / `ref(self.field)` 时，也会把返回 ref 的
lvalue target 物料化到调用点对象身份，使后续 `*ref = value` 写回真实 caller
field，而不是保留 callee 参数名；字段链 lvalue 如 `ref(param.inner.field)`
也会保留嵌套 owner 并写回 caller 侧对象字段；返回 `ref(param[index])` /
`ref(self.field[index])` 或更深的 `ref(param.inner.items[index])` 时同样会
恢复 caller 侧容器对象，静态 index/key 精确写回对应槽位；动态 index 参数若在
调用点 statement context 已求成静态常量，也会精确写回对应槽位，仍未知时才保守
清除容器静态 facts；直接 `return *param` / `return *cref_param` 的 summary
会在调用点读穿 caller 的 ref/lvalue target，因此动态 index 已稳定到静态槽位时
可返回该槽位的精确常量，而不是只保留声明类型。函数体内对 `param[index][...]`
这类嵌套 index receiver
的写入也会记录 root parameter mutation，调用点应用 summary effects 时会清除
caller 的 static container facts，避免保留过期元素常量；若 mutating 参数本身
是 `matrix[0]` 这类嵌套 lvalue，effect 应用会把失效后的实参值写回父容器，
同样避免后续读取复用旧槽位常量。普通 nested index assignment 和
`matrix[0].append(...)` 这类 index-held container method mutation 也会把更新后
的内层容器写回父容器，保留可静态确定的新槽位事实。显式 `Deref`、
ordinary `cref` 读取、以及 `RefAssign` 写入现在共用 lvalue-target
读写通道；`FieldAssign`、`IndexAssign`、`RefAssign` 都会按 statement
context 先求左侧接收者/ref/index 相关表达式，再求 RHS value，并在
StopIteration split prefix 上保留同样顺序；tuple/list destructuring target
和 `for` loop target 中的 field/index/ref lvalue 也复用这条
statement-context 目标求值通道，Cy HIR adapter 会把 tuple/list/attr/subscript/
no-argument ref-call targets 接入同一独立模型。因此
`ref(xs[i])` / `cref(xs[i])` 在 index 表达式含 statement
effects 时会先单次求值并固化到具体槽位，再用于后续读穿或写回；函数、
方法、构造器和 callable 的 `cref[T]` lvalue 参数自动绑定也递归识别嵌套
field/index lvalue，并复用该稳定表达式，避免动态 index 被二次求值；静态
tuple/list literal `*args` 展开现在也保留逐元素表达式/lvalue，因此
`f(*(x, xs[next(it)]))` 这类调用能按元素自动绑定 `cref` 参数，并保持动态 index
只求值一次；显式 keyword value 和直接 string-key `dict` 字面量 `**kwargs`
也按 statement-context 求值并保留稳定后的 value 表达式/lvalue，因此
`f(value=xs[next(it)])` / `f(**{"value": xs[next(it)]})` 不会在 `cref`
自动绑定时二次求值，summary effect 物料化也能用调用点 env 读穿这些值；
同一稳定化路径也覆盖普通构造器、name-bound type-object constructor call、
type-object invoke constructor 和 placement-new initializer 的 keyword 实参。
placement class/array construction 还会在 constructor/array initializer 之后按
statement context 求值 placement target；target 是 ref-returning call 时会物料化其
summary effects，target 是动态 index lvalue 时会复用稳定后的 index/lvalue target，
写入与返回 placement ref 都不会二次推进 index 表达式。
semantic-HIR report-mode 语料门禁中，
`tests/integration/test_container_integration.py` 为 `110 files / 131 reports
/ 0 failures / 131 same`，`tests/integration/test_sequence_iterator_integration.py`
为 `60 files / 74 reports / 0 failures / 74 same`，
`tests/integration/test_ref_uref_integration.py` 为 `14 files / 14 reports
/ 0 failures / 14 same`。新增 report-mode 语料门禁中，
`tests/integration/test_class_assign_integration.py` 为 `26 files / 26 reports
/ 0 failures / 26 same`，`tests/integration/test_cref_integration.py` 为
`17 files / 27 reports / 0 failures / 27 same`，
`tests/integration/test_operator_overload_integration.py` 为 `5 files / 5 reports
/ 0 failures / 5 same`，`tests/integration/test_string_integration.py` 为
`4 files / 5 reports / 0 failures / 5 same`，
`tests/integration/test_tuple_integration.py` 为 `46 files / 53 reports
/ 0 failures / 53 same`，`tests/integration/test_reflection_integration.py`
为 `65 files / 105 reports / 0 failures / 105 same`，
`tests/integration/test_heap_lifecycle_integration.py` 为 `31 files / 34 reports
/ 0 failures / 33 same / 1 current_more_precise`，
`tests/integration/test_scope_semantics_integration.py` 为 `194 files / 242 reports
/ 0 failures / 238 same / 4 typeflow_more_precise`，
`tests/integration/test_scope_overloader_integration.py` 为 `64 files / 112
reports / 0 failures / 112 same`，
`tests/integration/test_exception_integration.py` 为 `187 files / 216 reports
/ 0 failures / 215 same / 1 typeflow_more_precise`，
`tests/integration/test_ref_model_integration.py` 为 `220 files / 337 reports
/ 0 failures / 333 same / 2 policy_difference / 2 typeflow_more_precise`。
`tests/integration/test_vref_integration.py` 为 `157 files / 294 reports
/ 0 failures / 291 same / 3 policy_difference`；已清除 soft-interface effect
推断中的 `unknown interface`、generic soft-interface/vref method surface、
type-object generic static slot、associated/default generic slot、interface
trap/default-slot fallback、ordinary return concrete override field、multiple
nominal-base method surface、以及 second-base ref upcast 类失败。
`examples/` strict report gate 为 `46 files / 82 reports / 0 failures / 82
same / 0 diagnostics / 0 lowering_issues`，覆盖 semantic HIR `resolved_func`
下的 from-import 重载别名、局部函数、闭包、`nonlocal` 写回和
scope-sensitive overload shadowing；`--enforce-annotations` 为
`83 accepted / 0 violations`（all-return-site enforcement）。
`examples/overload_model/` strict report gate 为 `16 files / 41 reports
/ 0 failures / 41 same / 0 diagnostics / 0 lowering_issues`，仓库根目录
`*.cy` strict report gate 为
`2 files / 5 reports / 0 failures / 5 same / 0 diagnostics / 0 lowering_issues`；
对应 enforcement gate 分别为 `41 accepted / 0 violations` 和
`7 accepted / 0 violations`（all-return-site enforcement）；
三组真实源 gate 均已通过
`--suggest-annotations --fail-on-annotation-suggestion --all-return-sites`，
其中 `examples/` 为 `83 unchanged`，`examples/overload_model/` 为
`41 unchanged`，仓库根目录 `*.cy` 为 `7 unchanged`。这两组补齐了
`test_exception_abi_audit_integration.py` 中除 examples/builtins/web examples
外的真实 Cy source glob 在 TypeFlow report-mode 下的覆盖。
`tests/integration/test_optimization_cli.py` 的 Python embedded corpus
report gate 为 `56 files / 188 reports / 0 failures / 187 same
/ 1 typeflow_more_precise`；`--suggest-annotations` 将同类型结果归为
`unchanged`，TypeFlow-more-precise 结果归为自动写回候选。
该 gate 覆盖优化 CLI 正向语料中的声明型数值 primitive 转换、局部/跨文件
companion materialization 和 TypeFlow 与现有优化推断的策略差异定位。
`builtins/` strict report gate 为 `3 files / 1 report / 0 failures / 1 same
/ 0 diagnostics / 0 lowering_issues`，
`web/examples/` strict report gate 为 `33 files / 53 reports / 0 failures
/ 53 same / 0 diagnostics / 0 lowering_issues`，对应 enforcement gate
分别为 `1 accepted / 0 violations` 和 `65 accepted / 0 violations`
（all-return-site enforcement）；
两者也已通过 all-return-site suggestion gate，分别为 `1 unchanged` 和
`65 unchanged`，覆盖站点示例中的 `new` ref-like allocation、ref/cref/vref/uref
roundtrip、异常、match、模块、泛型、协议、继承、闭包和重载解析。
最新增量还覆盖 `--python-test-corpus` directory recursion、single-flag
multi-path corpus arguments、`--offset`/`--limit` stable corpus chunking、
non-`.cy` tempfile write filtering、directory path-var companion
materialization、以及 `tests/integration` 目录级 embedded corpus 全量 stable
chunk gates：
`offset 0 / limit 100` 为 `100 files / 116 reports / 0 failures / 116 same`，
`offset 100 / limit 100` 为 `100 files / 115 reports / 0 failures / 115 same`，
`offset 200 / limit 100` 为 `100 files / 112 reports / 0 failures /
111 same / 1 typeflow_more_precise`，
`offset 300 / limit 100` 为 `100 files / 164 reports / 0 failures /
164 same / 0 diagnostics / 0 lowering_issues`，
`offset 400 / limit 100` 为 `100 files / 212 reports / 0 failures /
207 same / 5 typeflow_more_precise / 0 diagnostics /
0 lowering_issues`，
`offset 500 / limit 100` 为 `100 files / 157 reports / 0 failures /
157 same / 0 diagnostics /
0 lowering_issues`，
`offset 600 / limit 100` 为 `100 files / 155 reports / 0 failures /
154 same / 1 typeflow_more_precise / 0 diagnostics / 0 lowering_issues`，
`offset 700 / limit 100` 为 `100 files / 162 reports / 0 failures /
162 same / 0 diagnostics / 0 lowering_issues`，
`offset 800 / limit 100` 为 `100 files / 151 reports / 0 failures /
151 same / 0 diagnostics / 0 lowering_issues`，
`offset 900 / limit 100` 为 `100 files / 112 reports / 0 failures /
108 same / 4 typeflow_more_precise / 0 diagnostics / 0 lowering_issues`，
`offset 1000 / limit 100` 为 `100 files / 117 reports / 0 failures /
116 same / 1 typeflow_more_precise / 0 diagnostics / 0 lowering_issues`，
`offset 1100 / limit 100` 为 `100 files / 182 reports / 0 failures /
181 same / 1 typeflow_more_precise / 0 diagnostics / 0 lowering_issues`，
`offset 1200 / limit 100` 为尾部 `74 files / 135 reports / 0 failures /
135 same / 0 diagnostics / 0 lowering_issues`。同时继续覆盖 tempfile/path-load Python corpus extraction
with companion-file materialization、`time.time()` 运行时 intrinsic summary、函数内 `__name__`
模块元数据读取、注解-only module global 的零初始化抽象状态、dotted submodule
from-import sidecar call lookup、子类同名 overload 不适配时回退到基类方法候选、
Cy HIR `HirNewExpr.resolved_type` 为 `ref[T]`/`cref[T]`/`vref[T]` 时的
rvalue reference 适配、fixed-size array parameter slot facts、`isinstance`
over stable indexed array/list slots、bool literal match exhaustiveness、
literal `None` match residual removal、Cy runtime `slice` field defaults、静态
zero-step slice 值应用到序列索引读写时的诊断、extended slice assignment
长度检查保留到 runtime 时的静态 facts 清除、
parameter-lifetime ref returns、primitive `cref` deref lifetime erasure、以及
report/summary 边界下参数引用经 `uref`
擦除再 unsafe 恢复后的写入效果传播。反射/收窄方面，普通函数调用形式
`type(x)`、`isinstance(x, TypeLiteral(...))`、`issubclass(TypeA, TypeB)`、`callable(x)` 和 `hasattr(x, "name")`
现在复用专用 `TypeOf`/`IsInstance`/`HasAttr` 抽象语义：`type(x)`
把 storage variant 展开为可能运行时成员 type-object facts，并保留 ref/cref/vref
表面和已知 vref 运行时目标，同时单一 type-object 结果携带类型身份常量而非被检查值常量；
`type(name) == T` / `type(name) != T`、`type(name) is T` / `is not T`、
静态 `type(name[index]) == T` / `!= T` / `is T` / `is not T`
以及 `type(name.field) == T` / `!= T` / `is T` / `is not T`
按 exact reflected runtime type 参与条件分支 narrowing，并把可静态寻址的 index
槽位或 field facts 写回分支环境；静态 index 槽位写回也覆盖
`matrix[0][1]` 这类嵌套 index receiver；`type(subject) in (A, B, ...)` /
`not in` 以及 `.contains(type(subject))` 也会从静态 type-object 容器提取多候选
target set，并按 exact reflected runtime type 写回变量、静态 index 槽位、field facts
或唯一静态 deref target；这些规则同时覆盖专用 `TypeOf` 和普通
`type(...)` 调用形式；普通 `None` equality/inequality narrowing 同样覆盖
`name[index] == None` / `!= None` 的静态 index 槽位和
`name.field == None` / `!= None` 的 field facts，identity 条件
`is None` / `is not None` 也复用同一套变量、静态 index 槽位和 field facts 收窄；
type-object 值自身的身份条件如 `ctor is T` / `ctor is not T` 也能把
变量、静态 index 槽位或 field facts 精确收窄为匹配/非匹配 type-object 分支，供后续
constructor invoke 静态分派复用；这些收窄路径对唯一静态引用目标的 `*ref`/`*cref`
subject 也会回写被引用目标事实，而多目标引用保持保守；`isinstance(...)`
要求静态 type object 或 tuple/list/set/array 静态 entries 可见的 type-object classinfo
容器并参与条件分支 narrowing，普通调用和专用 `IsInstance`
都会把变量、静态 index 槽位或 field facts 收窄写回，其中静态 index 槽位包括
嵌套 index receiver；专用 `IsInstance`
表达式同样复用该判定并在 class/interface/ref/vref 目标可判定时折叠 bool 常量；
专用 `TypeIs` 表达式按 exact type 语义、ref/cref 注解表面和已知 vref
runtime target 折叠 true/false/unknown，并在条件分支中收窄变量、静态
index 槽位或 field facts，同时保留原 ref-like storage member；`issubclass(...)`
要求 actual 为静态 type object，expected 为静态 type object 或 tuple/list/set/array
静态 entries 可见的 type-object classinfo 容器，并折叠 class inheritance、interface inheritance
和 class implements interface 关系，且能把 type-object 变量、静态 index 槽位或
field facts 收窄为 subclass/non-subclass 分支；`callable(...)` 静态折叠 callable
storage、lambda/local function、type object 和普通值的 bool 结果，并能把
变量、静态 index 槽位或 field facts 收窄为 callable/non-callable 分支；`hasattr(...)`
要求静态字符串属性名，展开 storage variant 成员并参与类/interface/内置表面过滤，
普通 `HasAttr` 和 `hasattr(...)` 调用形式都会把可静态寻址的 index 槽位或
field facts 写回分支环境，也能把唯一静态 `*ref`/`*cref` subject 的过滤结果写回
被引用目标，
且 primitive operator
dunder method surface 与显式 primitive method-call 推断保持一致。内置 primitive 构造方面，
直接 `NoneType()` 和 `type[NoneType]` 调用会折叠为静态 `None`，`type[int*]` /
`type[float*]` / `type[bool]` / `type[str]` 变量调用会复用对应直接构造器实参语义，
并且直接 numeric primitive constructor 会从目标 primitive 返回上下文向参数下发
numeric primitive 上界，`bool(...)` 会额外包含已知 `__bool__ -> bool`
class 参数候选；不会把带实参的 type-object 调用误当成零值构造；`type[A | B]`
声明存储会保留实际 `type[A]`/`type[B]` 构造器 witness 并在调用时分派；
imported interface type-object target 直接构造会枚举 actual class 并保留
module-qualified result identity；imported interface type-object static
dispatch 的 actual static method 返回值也保留 module-qualified class identity；
`bool(...)` 复用 numeric primitive coercion 和 class `__bool__` truthiness
surface，并会物料化 class `__bool__` statement effects；条件 truthiness 也会在分支
收窄前物料化 `__bool__` effects，且 `__bool__` StopIteration 会参与条件/short-circuit
split 和 for-break 路由；非平凡 numeric-to-bool 常量转换继续保持 unknown。内置数值函数方面，
`abs(...)` 保留 numeric primitive 类型和可安全折叠的静态常量，并通过 class
`__abs__` overload 推断返回类型；返回上下文会反推匹配的 numeric primitive
和已知 class `__abs__` overload 参数候选；作为语句调用时还会应用 `__abs__` summary effects，
且 `__abs__` 可能 raise `StopIteration` 时会进入 handler/for-break prefix effect
传播；
`round(...)` 现在支持一元和二元形式：一元返回 `int64`，二元对浮点保留
float 宽度、对整型返回 `int64`，并只在静态安全时折叠常量；返回上下文可反推
number / ndigits 参数上下文；`pow(...)`
支持二参指数形式和三参整数 modulo 形式，三参路径支持 `mod=` keyword、静态 modulo
常量折叠、动态常量 unknown 和静态 modulo-by-zero 诊断，并可从 expected return
反推三参 integer modulo 参数上下文；`//` 与 `%`
的静态常量折叠遵循 Cy runtime 的 trunc-div/rem 语义而非 Python floor/mod
语义，`divmod(...)` 复用同一推断并返回带静态事实的 tuple，不会绕过当前
`%` 类型表面，且可从 expected tuple return 反推左右操作数上下文；显式 primitive operator dunder method calls（如
`__add__`、`__div__`、`__truncdiv__`、`__rdiv__`、`__rtruncdiv__`、
`__pow__`、`__rpow__`、`__lt__`、`__neg__`、`__invert__`、`__abs__`）复用同一
operator inference，并按 Cy grounding 名称拒绝 Python 风格的
`__truediv__` / `__floordiv__` / `__rtruediv__` 别名；bool unary surface 也与 grounding
对齐，支持 `+bool` / `~bool` 但拒绝 `-bool` 和 `bool.__neg__()`；
bool modulo 没有 Cy primitive grounding，因此 `bool % ...`、`... % bool`
和 `bool.__mod__(...)` 均被拒绝；非 bool integer modulo 也按 Cy 语义只允许
signed/signed 或 unsigned/unsigned 组合，mixed signed/unsigned 会被拒绝。
内置调用表面方面，`print(...)` 会对每个参数执行
`str(...)`/`__str__` 可打印性检查，支持 `sep=` / `end=` keyword 并要求其为
`str` 或 `NoneType`，且在 `NoneType` 返回上下文中会把 `sep=` / `end=`
参数反推为 `variant[str, NoneType]`，最终返回 `NoneType`，作为表达式语句时不会把参数
误标为逃逸到外部调用；普通参数会按顺序物料化 `str(...)`/`__str__` effects，
若某个参数的 `__str__` 可能 raise `StopIteration`，handler/for-break 前缀环境会保留
之前参数的正常 stringification effects，并只物料化当前 raising `__str__`
候选；`alloc(T, count)` 要求静态 type object 与 `int64`
count，并可从 expected `ref[T]` 返回上下文反推 `type[T]` / `int64`
参数上下文，返回带 allocation-site/generation region identity 的 `ref[T]`；
同一 alloc site 在释放后再次执行会得到 fresh generation，旧 alias 仍保留旧
region identity；循环固定点超过 widening 阈值时，allocation generation 会折叠为
稳定 widened generation，避免抽象模拟中 generation 无界增长；`dealloc(ptr)`
接受 `ref`/`uref` 并返回 `NoneType`，对来自 `alloc` 的同 region aliases
施加 deleted effect，并在 `TypeEnv` 中保存 definite/maybe deleted region
sets，所以 tuple/list/dict/field 等静态事实中再次读出 definitely-deleted
region ref 时会触发 use-after-free 诊断；只有部分路径释放的 region 会保留
为 maybe-deleted fact，返回包含该 ref 的值会进入 lowering-readiness issue；
return-site lowering validation 会用每个 return site 对应的路径环境检查
deallocated-region/captured-field facts，避免另一条返回分支的 `dealloc` 污染未释放路径的返回值；
escape-site lowering validation 也会记录每个 `Escape(...)` 显式边界以及
declared/callable/summary effect `escapes_params` 和 policy-controlled unknown external
调用边界的路径环境，
即使 escape 后路径立即 `return` 导致最终 env 不可达，也会继续报告 escaped local-ref
或 freed-region 捕获风险；
可见函数体内 `Escape(param.field)` / `Escape(param[index])` 这类参数子值逃逸、以及
declared/callable/summary `escapes_params` 或 `unknown_external_calls=allow`
边界作用到 `param.field` / `param[index]` 这类参数子 lvalue 时，也会保守记录根参数
escape summary effect，使调用点能复用同一逃逸边界验证；
可见函数体中封装的 `dealloc(param)` 会作为 summary 参数 region deletion
回传到调用点，`dealloc(param.field)`、`dealloc(param[index])`、`dealloc(param.field[index])`、
`dealloc(param[index].field)`、`dealloc(param.field[index].field)` 以及 declared/external
delete effect 作用到这些参数子值时，也会以 summary 子路径 delete fact 回传到调用点并删除实际
field/static-index/field-index 组合 value 的 allocation region；declared/external function effects 与 callable storage
`effects[deletes=...]` 也能表达参数本身的同一 region deletion；
visible function summary 中的参数本体和参数子路径 deletion 会从 joined
effect environment 推导 definite/maybe facts：所有可达路径都删除时才回传 definite delete，
仅部分路径删除时在调用点标记 maybe-deleted region，使后续 return/escape lowering validation
报告风险但不把 caller binding 误标为已删除；
裸借用 ref 仍不被误标为堆 ownership。
迭代表面方面，`zip(...)` 现在返回
`iter[tuple[...]]`，对静态可知输入保留 shortest-length 和 tuple entry facts，
fixed-length dynamic source 会生成带 unknown 元素常量的 tuple entries，
任一输入静态为空时即使其他输入动态也会折叠为空 zip，可驱动
`len(zip(...))`、空循环剪枝、tuple-target 分布以及返回静态 zip 迭代器时的
local-ref lifetime 诊断；exact 静态 `zip(...)` 输出会按实际 tuple entries
计算返回 iterator 的 child local-ref / allocation-region facts，静态 shortest
为空时不会把未消费输入的 freed-region 风险误带到 lazy zip result；
`zip(strict=...)` 会校验 strict 的 bool 语义，
在 statement context 物料化 class `__bool__` effects，并把 strict `__bool__`
的 StopIteration 前缀效果路由到 handler/for-break；
在 `strict=True` 且所有输入静态长度可知但不一致时给出确定性诊断，动态 strict
则保守复用 shortest-length facts；`zip(...)` 包装 lazy `map(...)` / `filter(...)` 时，
若输出长度可静态确定，会按 zip 参数顺序保留有界 lazy provenance，包括前置
长 iterator 在 stop-attempt 中多推进一次的 callback/predicate effects；当完整最短
输入前有 prefix-lazy `filter(...)` 时，也会保留 limit 后的 pending rejected batch，
用于进入后续静态短输入 Stop 前的取值尝试；
`enumerate(...)` 支持可选 `start`，静态 start 会折叠
index 常量，fixed-length dynamic source 会生成带静态 index / unknown item 的
entries，动态 start 保留 iterator 长度和 item facts 但把 index 标为 unknown；
`map(...)` 支持 callable/lambda over one or more iterables，单 iterable
`map(function=..., iterable=...)` keyword layout 会复用同一推断路径，并按 shortest-length
生成 iterator item 类型和静态 entries，在静态 item 调用中保留标量参数常量，
也会对 preserved-prefix iterable 生成 mapped prefix facts，保留未知尾部为动态候选，
并用 iterable declared storage 检查动态元素是否都可被回调接受；构造
`map(...)` 本身保持惰性，不会把 callback effects 物料化到当前环境，消费
返回 iterator 的 `list(...)` / reduction / 显式 `next(...)` 等路径才会先消费
source iterable，再物料化 callback summary effects；对静态 `map(...)`
cursor，`list(...)` / reduction 等 consuming built-ins 会按全部静态参数组逐项
物料化 callback effects；exact 静态 `map(...)` 输出会按实际 mapped entries
计算返回 iterator 的 child local-ref / allocation-region facts，callback
不返回 source item 时不会把 source container 的 freed-region 风险误带到
lazy map result 上，而 identity/field-return callback 仍会保留实际返回值风险；
`filter(...)` 支持 callable/lambda 或 `None` 谓词，检查 bool 结果并在谓词静态时
保留过滤后的 entries，非 `None` 谓词同样按 iterable declared storage 验证
所有可能元素；preserved-prefix source 会保留已知 kept output prefix，并在消费
这些输出时扫描对应 rejected-before-kept predicate batch，prefix 末尾已知 rejected
项会作为 pending batch 在进入动态尾部前物料化，未知尾部不会被误当作耗尽；
exact 静态过滤结果会按实际输出 entries 计算 child local-ref / allocation-region
facts，preserved-prefix source 也会从返回 iterator 的 child facts 中移除已知
rejected prefix 的对象/字段风险，同时保留 unresolved tail 的保守 facts；当
unresolved tail 可能别名同一个 rejected prefix 对象时，该 tail 风险仍会保留，
且 prefix-preserving list method mutations 与 index/slice assignment 写回会继续携带
tail child-fact 摘要；`list(...)` constructor 和 `.copy()` 生成的 fresh prefix
container、以及 tail-reaching slice access 生成的 fresh prefix result 也会继承
source tail 摘要，
因此被静态 predicate 排除且不会从 tail 流出的 freed region 不会污染返回 iterator；
非 `None` predicate 的 callback effects 同样在 iterator 被消费时
物料化，`None` predicate 则只消费 source iterable；对静态 `filter(...)`
cursor，consuming built-ins 会按输出项扫描 batch 物料化 kept/rejected predicate
effects，并在正常耗尽前执行尾部 rejected predicate effects；`map(...)` / `filter(...)`
保存的静态 iterator entries 会进入
lowering-readiness lifetime 子值验证；
`all(...)` / `any(...)`、`sum(...)`、`min(...)` / `max(...)`
在非静态 iterable 路径上同样使用 iterable declared storage 作为动态 item
上界，同时保留静态 entries 的常量折叠和精确候选结果；单 iterable
`min(iterable=...)` / `max(iterable=...)` keyword layout 复用同一推断路径；
`min/max(key=..., default=...)` 支持 key callable 参数检查、key 返回值可排序性检查、
静态 key 折叠、空 iterable default、动态 iterable default join、statement-context key
callback effects 以及 key callback StopIteration prefix/break-edge；
`iter(...)`、`sorted(...)`、`reversed(...)`、`all(...)` 和 `any(...)`
也接受 `iterable=` alias 并复用原有静态折叠路径；`sorted(key=..., reverse=...)`
支持 key callable 参数检查、key 返回值可排序性检查和 bool-like reverse 检查，
key/reverse 静态可知时会折叠 fresh list 静态位置 facts，动态 key/reverse 会保守清除位置
facts，statement context 会物料化 reverse class `__bool__` effects 和 key callback effects，
reverse/key callback 的 StopIteration 也会进入 prefix/break-edge 可达性；mixed variant receiver 的 keyword
`list.sort(key=..., reverse=...)` 内置分支同样会物料化 reverse/key callback effects 并参与
StopIteration break-edge joining；`sorted(...)` /
`reversed(...)` 对保存的静态 iterator 会执行全量消费并写回 exhausted，
同时动态/未知 mutation 后的 freed-region 子事实会随 fresh list 结果保留；
`iter(...)` 和
`enumerate(...)` 包装 lazy `map(...)` / `filter(...)` 时会保留 lazy provenance，
所以构造 wrapper 仍保持惰性，而后续 `next(...)` / consuming built-in / `for`
继续物料化原 iterator 的 callback/predicate effects；exact 静态 `iter(...)` /
`enumerate(...)` 输出会按实际 entries 计算返回 iterator 的 child local-ref /
allocation-region facts，静态空 source 不会把 source 上残留但不会产出的
lifetime/region 风险带到返回 iterator；fixed-length dynamic source 的
`enumerate(...)` 也会保留静态 index facts，并让 saved enumerate cursor 继续按
entry facts 推进；
`list(...)` / `set(...)` / `tuple(...)` / `sorted(...)` / `reversed(...)` /
`all(...)` / `any(...)` / `sum(...)` 以及单 iterable 形式的 `min(...)` /
`max(...)` 在 statement context 中会把自定义 sequence/iterator protocol 的
`__len__` / `__getitem__` 或 `__iter__` / `__next__` summary effects
物料化为抽象状态推进；若这些协议 summary 可能 raise `StopIteration`，
handler/break 前缀环境只应用 raising-capable 候选，并保留正常 `__iter__`
之后 `__next__` 抛出这一类前缀顺序；多 iterable 参数的 consuming built-in /
built-in method 会按从左到右推进正常消费 effects，因此 `set.update(a, b)`、
`set.union(a, b)`、`dict.update(a, b)` 这类调用在后续 iterable 抛出
`StopIteration` 时，handler/break 前缀环境仍能看到前序 iterable 的正常
callback/protocol effects；
动态 `for` 绑定和 tuple-target 分发也使用 iterable declared storage 作为
循环变量上界，同时继续避免 dict key iteration 误携带 value lifetime；
`str.join(...)` 会按 iterable declared storage 验证所有动态元素均为字符串；
`list.extend(...)` 与 list slice assignment 共享的 iterable assignability
检查也会按 source iterable declared storage 验证所有动态元素；
`next(...)` 可读取 iterator / iterator protocol 的 item
类型，静态 iterator 首元素、空 iterator default、以及 `iter_len` 这类
fixed-length dynamic cursor 的 default 可达性会折叠为常量或精确 item 上界；一参
`next(...)` 参与 StopIteration CFG split，静态空 iterator / `iter_len == 0`
会剪掉普通路径并走 handler 或 loop-break 边，静态非空 iterator / `iter_len > 0`
不会制造虚假 StopIteration 边；
`next(map(...))` / `next(filter(...))` 会按 lazy provenance 消费一个抽象元素，
对非空 source 物料化 source/callback effects，对静态空 source 的 StopIteration
前缀不会误执行 callback；callback 自身可能 raise `StopIteration` 时，handler/break
前缀环境保留 callback 已发生的 summary effects；保存的静态 `map(...)` / `filter(...)`
iterator cursor 会同步推进 callback 参数组；其中 `filter(...)` 会按每个输出项
对应的源扫描 batch 物料化 rejected-prefix predicate effects，并在静态耗尽的
StopIteration 前缀中保留尾部 rejected predicate effects，因此连续 `next(...)`
会逐项物料化 callback effects，不会在第一次 `next` 时把后续静态元素也误标为已修改；
`for item in map(...)` / `for item in filter(...)` 的 body 边同样会在绑定 loop
变量前物料化 lazy source/callback effects；直接或已保存的 lazy iterator 的
after-first repeat 边会把剩余成功 batch 暴露给后续 body，并在 after-loop
边物料化剩余成功 batch 与静态 `filter(...)` 尾部 rejected predicate effects；
prefix-lazy `filter(...)` 的 after-loop 路径也会物料化 trailing rejected pending
batch，保存的 prefix-lazy `filter(...)` 在正常 after-loop 后会写回 exhausted，
因此后续 `next(filtered, default)` 不会重新暴露已消费 prefix/pending 项；非空
prefix lazy iterator 的首次 StopIteration false edge 会被剪掉，避免把零次循环环境
join 到 after-loop；
saved static/lazy iterator 在 loop target 绑定后推进 cursor，正常 after-loop
stop 边会把 cursor 写回 exhausted；`iter_len` 这类 fixed-length dynamic
saved cursor 会在 after-first repeat 边按当前长度剪枝，避免 exhausted cursor
虚假进入下一轮 body，同时普通 list/range/dict-view 这类不可写回 iterable
仍保持隐式 loop cursor 的保守 stop edge；保存的 `iter(...)` / `enumerate(...)` /
`zip(...)` 静态游标在 `next(...)`、全量消费、membership 和 `for` body 前推进路径
上共享同一写回契约；`iter_prefix` cursor 会携带 unresolved tail child-fact
metadata，推进已知 prefix 后重算剩余 iterator facts，因此已消费 prefix item 的
lifetime/region 风险不会继续污染返回的剩余 iterator，而 tail 风险仍会保留；
lazy wrapper 生成的 prefix iterator 也共享该契约，`map(...)` 会把 callback
应用到 tail element facts 后记录 output-tail facts，`filter(...)` 会按 source
tail / 未扫描 prefix facts 记录 output-tail facts，`zip(...)` 会按各输入
tail facts 记录 tuple-tail facts，因此消费掉 wrapper 的 known prefix 后返回剩余
iterator 不再携带已消费 prefix 的 local-ref/region 风险；同一事实也会穿过
`list(...)` / `set(...)` 等 consuming constructor 复制剩余 iterator 时的结果
child facts，避免已消费 wrapper prefix 在 fresh container 返回值中重新出现；
当 `enumerate(...)` / `iter(...)` 再包装这些 lazy wrapper 时，nested prefix
iterator 也会继承同一 tail metadata，已消费 prefix 对象字段里的 freed-region
风险不会污染剩余 enumerated iterator；在两个分支都推进同一个 saved prefix
wrapper iterator 后，branch join 后的剩余 iterator 也不会重新携带已消费 prefix
风险；保存的 prefix-lazy `filter(...)` 经过正常 `for` after-loop 耗尽后同样不会在
后续返回值中保留已消费 prefix 风险；
若静态非空 lazy iterator 的 callback
可能 raise `StopIteration`，for-loop 的 stop/after-loop 边不会被静态非空长度误剪掉，
而是携带 callback 的 raising-only prefix effects；
keyword/static-`**kwargs` `next` 布局也会推进保存的 static / `iter_len` iterator cursor
并参与同一 StopIteration route；全量消费型 built-ins/built-in methods 会把保存的
static iterator cursor 写回 exhausted，`all(...)` / `any(...)` 则按静态 bool
短路结果只推进已消费前缀并保留 saved lazy iterator tail；对 prefix-lazy
`filter(...)` 的非短路路径，`all(...)` / `any(...)` 会先物料化 trailing rejected
pending batch，再用无具体对象身份的动态 tail item 进入保守尾部检查，避免把动态尾部
effects 误写回已知 prefix 对象；`str.join(...)`、`list.extend(...)` 以及
type-object `dict.fromkeys(...)` 这类消费 iterable 参数的 built-in method
也会在 statement context 中物料化 lazy iterator callback/predicate effects，
并复用同一 StopIteration prefix 路径；`value in lazy_iterator` / `not in`
会按静态 membership 结果短路物料化前缀 callback effects，确定缺失时消费到
耗尽，不确定时 join 可能前缀；`iter_len` 这类 fixed-length dynamic cursor
会以 unknown entries 参与同一 membership plan，join 可能剩余 cursor 或
exhausted 状态，并同步推进 saved static/lazy iterator cursor；
`.contains(...)` 复用同一 membership effects
路径，因此 lazy receiver 的 callback/predicate effects 和 StopIteration prefix
也会一致推进；membership / `.contains(...)` 条件在实际 membership 分支上会把左侧 item
收窄到与容器元素类型相交的成员，并能写回变量、静态 index 槽位、field facts
或唯一静态 deref target，而非 membership 分支保持保守；`all(...)` / `any(...)` 对 lazy iterator 会按静态 bool 结果
短路物料化 callback/predicate effects，条件控制流中也先推进这些 effects
再分支，全真/全假时才耗尽，并保留同一
StopIteration prefix route；set literal
和 `set(...)` constructor 会按已知常量元素归一化重复项，`list(...)` / `set(...)` 可从 iterable 构造同质容器并保留
静态 entries，`list(...)` 还会把 array / `iter_len` / tuple 这类静态长度但元素值动态的
iterable 构造成固定长度 list facts；`dict(...)` 可从 existing dict、`dict.items()` view、key/value
pair iterable、array / `iter_len` 这类静态长度但 pair 值动态的 source、显式关键字、静态字典 `**kwargs` 和 unknown-shape
`dict[str, T]` 动态 `**kwargs` 构造并保留静态 key/value facts；`dict(pair_iterable)` 在
statement context 中会消费 pair iterable，因此 lazy `map(...)` 生成 pair 的
callback effects 会被物料化；重复静态 dict key 会归一化为
live key/value entries 并使用最后写入值，`dict.fromkeys(...)` 可从
iterable 构造 key/value facts、支持 type-object method keyword layout、
消费 lazy key iterator effects，并保留实际写入 entry 的显式 value lifetime；
array / `iter_len` 这类静态长度但 key 值动态的 source 会生成 dynamic-key marker，
因此可保留 value type、可能 key membership 和 saved iterator exhaustion；
静态 key source 为空时返回 dict 不会携带未写入 default value 的 freed-region 风险；
`tuple(...)` 支持空构造、静态 entries 构造，以及 array / `iter_len` 这类
静态长度但元素值动态的 iterable 构造成保守定长 tuple，未知长度路径继续保守拒绝；
固定 tuple 的 `index(...)` / `count(...)`
会复用静态 sequence facts、支持 `index` 可选 start/end 边界，并在目标与边界静态时折叠结果。
静态 list/tuple/set/dict、`dict.keys()` 和 `dict.items()` equality/inequality
会复用静态 entries 折叠 bool；tuple 字典序比较可在静态前缀已经决定大小时
折叠结果，含动态未知决定点时保持 unknown。
class 用作 dict key 或 set element 时必须提供 `__hash__(self) -> int64`
与 `__eq__(self, other: cref[SameClass]) -> bool`；definition-level
function/module/class/interface annotations、declared storage/check-mode、
literal、constructor、subscript read/write/ref、membership/`contains` 和容器
built-in method 边界都会拒绝 runtime callable key/element。`hash(...)` 复用
同一 hashability contract，返回 `int64`，并对 class 值通过 `__hash__`
summary 保留可静态确定的返回事实。
`range.index(...)` / `range.count(...)` 支持一元 int64 参数检查，静态 range bounds
下用数学 membership/index 关系折叠结果，动态 bounds 或缺失目标的 `index` 保持 unknown。
字符串/Unicode scalar 表面方面，`ord(...)` / `chr(...)`
现在会检查 `str`/`int64` 参数并返回 `int64`/`str`，对静态合法单 scalar 输入折叠常量，
对长度不为 1、surrogate 或越界等静态非法 scalar 输入报告编译期诊断，动态运行期校验场景保持 unknown；`str.find`/`rfind`/
`index`/`rindex`/`count` 和 `startswith`/`endswith` 支持可选 start/end
边界并在静态参数下折叠常量，`str.replace` 支持可选 count，`strip`/`lstrip`/
`rstrip` 与 `removeprefix`/`removesuffix` 也有类型检查和静态折叠；`lower`/`upper`/
`casefold`/`capitalize`/`title`/`swapcase` 会保留 `str` 类型并在静态 receiver
下折叠结果；字符串下标/切片语法按 Cy grammar 被拒绝，必须使用显式
`byte_at` / `byte_slice` / `codepoint_at` 等 API；`center`/`ljust`/`rjust` 支持宽度检查、静态 fill 字符长度诊断和静态折叠，`zfill` 支持宽度检查和静态折叠，`expandtabs` 支持可选 tabsize 检查和静态折叠；`str.split`/`rsplit`
支持可选 maxsplit、静态空 separator 诊断和静态 list facts，`splitlines` 支持可选 keepends，
`partition`/`rpartition` 支持静态空 separator 诊断并返回固定
`tuple[str, str, str]`；`isascii`/`isalnum`/`isalpha`/`isdecimal`/`isdigit`/
`isnumeric`/`isspace`/`islower`/`isupper`/`isidentifier`/`isprintable`/`istitle`
等字符串谓词会在 receiver 静态时折叠为
bool 常量；已建模的 ordinary builtin calls 和
string/list/dict/set/range/tuple builtin method 支持静态 keyword layout
归一化，keyword 调用会复用同一套类型检查、静态折叠、region effect 和
mutation fact write-back；`list.sort(key=..., reverse=...)` 支持 key callable 参数检查、
key 返回值可排序性检查和 bool-like reverse 检查，key/reverse 静态可知时会折叠静态位置
facts，动态 key/reverse 会保守清除位置 facts 但保留元素类型，并在 statement context 中物料化 key
callback effects 和 reverse class `__bool__` effects，key callback/reverse 的 StopIteration
也会进入 prefix/break-edge 可达性；
`dict(...)` 和 `dict.update(...)` 支持 `source=...`、显式关键字更新、
静态字典 `**kwargs` 和 unknown-shape `dict[str, T]` 动态 `**kwargs`，并按
source 后 keyword 的顺序更新静态 facts；sequence `count(value=...)` keyword layout 会复用
positional count transfer，而 `start`/`end` 这类非 count 参数会在 keyword
归一化阶段拒绝；set relation methods 会在两侧静态可见时折叠 bool facts，
并对空 set 的 `issubset`/`isdisjoint`、以及空右侧 iterable 的
`issuperset`/`isdisjoint` 做单侧确定性折叠，空 fixed-length dynamic 右侧同样参与
该折叠且 saved iterator cursor 会被耗尽；`hasattr` 也会暴露可静态调用的 type-object builtin/static method surface。独立类型身份方面，`ilist[T]`
现在不再塌缩为 `list[T]`：TypeFlow parser、Cy HIR adapter、differential
reporting、函数 summary 参数 check/coercion、只读索引/迭代/len/membership
和 `contains`/`index`/`count` 方法表面均保留 `ilist` 语义；`ilist.copy()`
返回 fresh `list[T]` 并保留静态元素 facts，同时仍拒绝
`append`/`extend`/`insert` 等 list mutation 方法。`optional[...]` 也在独立
type parser 中规范化为 `variant[..., NoneType]`，多参数 optional、嵌套
`variant`/`optional`/`A | B` 会按源码首次出现顺序展开和去重；抽象
`TypeSet` 推断报告仍保持稳定排序，避免 worklist 顺序影响 diagnostics。
函数调用/summary 方面，TypeFlow 现在保留 Cy semantic HIR 参数上的
`is_args` / `is_kwargs` 标记；`*args: T` 在函数体内绑定为固定 arity
`tuple[...]` 参数，`**kwargs: T` 绑定为 string-key `dict[...]` facts，调用点
的静态 tuple/list-like `*args`、declared tuple storage 上界的 dynamic `*args`、
array / `iter_len` 这类静态长度但元素值动态的 iterable `*args`、
且非 literal `*args` source 会在展开后物料化 iterable consumption effects 并写回
saved iterator exhausted cursor，避免后续 `next(it, default)` 重放已作为实参消费的元素；
显式实参与关键字会按签名规整后进入 ordinary function、method、
constructor 和 callable/lambda summary cache、泛型绑定、类型检查和函数体
静态 index/len 分析；直接 string-key `dict` 字面量 `**kwargs` 还会保留每个
keyword 对应的 value 表达式，使 `cref[T]` 参数在 function、method、constructor、
placement-new initializer 和 callable invoke 中仍能从内部 lvalue 自动绑定，空
`**kwargs: T` 也会保持声明 value type；unknown-shape dynamic `**kwargs`
按 declared dict key/value storage 校验和展开，避免当前窄 fact 掩盖可能的
非字符串 key 或更宽 value。summary
边界默认擦除普通参数的 value-level 常量，避免递归/跨模块 summary 按运行值展开；
summary cache key 和未注解参数绑定都会保留调用实参的 declared storage，
避免相同当前窄 fact 但不同存储上界的调用互相复用过窄 summary；
但 `variant[...]` / union constraint 参数会保留可静态安全判定的标量 literal，
使构造器写字段、selected tag 和后续 field/ref 读取能继续携带具体常量事实。
泛型函数
specialization 现在也会替换函数体 IR 中的类型注解、type object、new/variant
目标等字段，避免 `ref[T]`、`type[T]` 或局部声明在单态化后仍保留未解析泛型名；
函数体中的 `T(args...)` 也会通过泛型 type-object binding 复用对应 concrete
primitive/`str` 构造器实参语义。
身份比较方面，`is` / `is not` 现在作为非 overload 的身份操作符建模：
对 `NoneType`、静态 type object 和已知 ref-like target 可折叠 bool 常量，
对无法证明身份的 class/object value 保留动态 `bool` 结果。
声明型 primitive 数值转换现在覆盖 storage/参数/返回/callable 调用边界：
`int*`/`uint*`/`float*` 之间在显式声明上下文中按目标 primitive 建模，
非平凡转换的常量值保持 unknown，避免把编译期类型模拟误写成运行期执行。
显式 `VariantCons(..., selected_index=...)` 也使用规范化后的 source-order
tag 序，避免嵌套 optional/variant 影响 selected member 映射。
闭包 lowering-readiness 现在区分普通 by-value capture 与携带本地 ref / allocation-region
摘要的 capture：返回或逃逸闭包捕获普通 primitive/owned value 不再被误判，捕获值自身
递归携带 local-ref target 或 freed allocation region 时才继续报告生命周期/region
问题；闭包体内对捕获局部直接构造 `ref(captured_local)` 的 callable 也会把该局部
作为 lowering-readiness 的 capture target 保留下来，即使 callable 被装入容器后再返回、
或经由嵌套 lambda/local-function 返回也会递归报告，同时保留参数遮蔽的普通安全路径；
并且函数 summary 返回的 callable capture 会在调用点物料化参数 region。`isinstance`/type-case match
也会把 storage `variant[...]` 的成员展开参与 narrowing/exhaustiveness，
避免把 `variant[int64, str]` 作为单个残余成员导致虚假的 non-exhaustive
diagnostic。literal-pattern 条件 narrowing 现在也能写回静态 index 槽位（包括嵌套
index receiver）、field facts
或唯一静态 deref target，
包括 `None` residual removal 和 bool literal true/false 常量事实；tuple/class-pattern
条件 narrowing 同样展开 storage variant 成员并写回可静态寻址的 index 槽位、field facts
或唯一静态 deref target。report CLI 现在还能输出并门禁 TypeFlow diagnostics 与
lowering-readiness issues：`--include-typeflow-diagnostics`、
`--include-lowering-issues`、`--fail-on-typeflow-diagnostic` 和
`--fail-on-lowering-issue` 已用于真实源码 gate。
selected enforcement-mode 的独立审计入口也已落地：`SemanticHIREnforcementPlan`
把 annotation suggestions 提升为 accepted / pending_write / manual_review /
blocked 等决策，`--enforce-annotations` 可在不修改 HIR 的前提下把 selected
return `resolved_type` 当作 TypeFlow-authoritative 节点门禁，遇到 pending
write 或人工 review 即失败。

本文仍作为完整版本的路线图使用：已完成的部分记录实现证据，未完成的部分继续约束后续接入 Cy、扩大语料门禁、补齐未来 grammar surface 和 lowering-readiness 验证。

## 1. 目标与边界

### 1.1 最终目标

完整 TypeFlow 应是一个独立 Python 包：

```text
typeflow/
  domain.py
  lattice.py
  model.py
  cfg.py
  engine.py
  transfer.py
  expressions.py
  statements.py
  narrowing.py
  functions.py
  modules.py
  calls.py
  generics.py
  classes.py
  effects.py
  diagnostics.py
  policy.py
  adapters/
    hir.py
```

它应该可以独立运行在自己的 typed IR 上，也可以通过 adapter 运行在 Cy HIR 上。完整算法不应依赖 `cyc.hir.semantic_analysis.TypeInferrer` 的内部状态。

### 1.2 核心能力

完整 TypeFlow 必须覆盖：

- 表达式推断。
- 显式类型上下文下的 check mode。
- 变量声明、赋值、重赋值。
- 控制流：`if/elif/else`、`while`、`for`、`match`、`try/except/finally`、`break`、`continue`、`return`、`raise`。
- 嵌套控制流和循环中的不动点。
- 函数、方法、lambda、闭包、递归、互递归。
- class 字段、方法、继承、interface surface。
- variant、optional、union constraint、storage variant 的区分。
- `isinstance`、`type(x)`、`hasattr`、match pattern narrowing。
- 调用解析、重载、operator、泛型单态化。
- ref/cref/vref/uref、alias、mutation 后 narrowing 失效。
- 模块导入、跨模块函数 summary、跨模块 class/interface/type alias 可见性。
- diagnostics 和解释性 origin。
- 终止性、soundness 边界和测试验证。

### 1.3 与当前 Cy 语义的关系

当前 `docs/grammar.md` 明确规定：

- 普通分支赋值不会自动合流成 storage variant。
- storage context 中 `A | B` 是 `variant[A, B]`。
- 函数参数/泛型约束中的 `A | B` 是静态 union constraint。

TypeFlow 的研究算法默认应具备“推断 inferred variant candidate”的能力，但接入 Cy 时必须通过 policy 控制：

```text
VariantMaterializationPolicy:
  infer_and_materialize
    无显式 annotation 也允许推断出 storage variant。

  infer_but_require_annotation
    算法推断 variant candidate，但编译器报错并建议显式 annotation。

  reject_implicit
    保持当前 Cy 规则，不从普通分支自动产生 storage variant。
```

这样算法满足研究方向，同时不会强行改变当前 Cy 语言规则。

### 1.4 增量推断语义

TypeFlow 的核心执行模型必须是增量推断：分析器像在编译期模拟程序状态推进，但推进的是抽象状态，不是实际执行程序。每个程序点保存输入/输出抽象环境，transfer rule 只消费当前输入环境并产生新的输出环境；只有当某个程序点的环境发生变化时，才继续传播到后继程序点。

这一定义包含几个硬约束：

- 不能把算法实现成一次性 AST 后序遍历。
- 不能通过枚举所有具体路径来处理嵌套分支。
- 不能按运行时循环次数实际展开循环。
- 循环、递归、互递归、跨模块 summary 都必须通过单调传播和固定点求解完成。

核心形式是：

```text
Env_in[point] = joined abstract environment before point
Env_out[point] = Transfer(point, Env_in[point])

when Env_in or summary changes:
  enqueue affected point / caller / dependent module
```

循环的“模拟运行”只表示分析迭代：

```text
incoming -> loop header
header -> condition true edge -> body transfer once per analysis iteration
body/continue -> join back to header
repeat until header environment stable or widened
```

这里的 repeat 是固定点迭代，不是运行时循环执行。递归函数和跨模块调用也使用同一模型：summary 先从 bottom / declared boundary 开始，调用点依赖 summary；summary 变化时只唤醒受影响的调用点或导入方。

当前实现已把这条增量语义拆成两层：`TypeFlowEngine` 内部使用 CFG
worklist，只在 block input/out 变化时传播；`typeflow.incremental` 提供
`TypeFlowIncrementalSession`，在模块级维护 import reverse graph、module
revision、dirty set 和 `ModuleSummary` cache。模块更新会标记该模块及其
transitive import dependents dirty；内容未变化的模块更新会短路为 no-op，不递增
revision，也不唤醒 dependents；删除模块会继续唤醒旧 importer，但不会把
已删除模块本身永久保留为 dirty tombstone；对外 `module_revisions` 只暴露当前
模块，同时内部保留 tombstone revision 以便同名模块重加后继续递增；下一次分析或直接请求目标 `module_summary`
时只消费目标 import closure 中的 dirty 或 revision-vector 失配 modules，并把同一
fresh engine 得到的 reachable dirty/stale summaries 回填 cache；clean cache
seed 也会校验 summary 记录的 reachable import closure revisions，避免外部调度遗漏
dirty 标记时复用旧依赖 summary；无关 dirty module 会保持待处理。聚焦测试覆盖
clean summary 复用、`TypeFlowEngine.seed_module_summary(...)` 对 solved
function summary 的真实复用、unchanged module update 不触发无效重算、imported module 更新后 importer 重算、三层
transitive import dependent 重算、`module_summary(...)` 刷新 dirty dependency
cache、revision-vector 失配时拒绝 stale cached summary、模块删除后的 importer
invalidation、dirty tombstone 清理和 revision 视图、先注册 importer 后新增
previously-missing imported module 时 reverse-import dirty 唤醒、external
sidecar summary metadata 变更后 importer 重算、跨模块 generic actual-side
variant branch summary 的 concrete specialization replay、以及无关模块不被误重算。
semantic-HIR report-mode batch 现在会为同一组 report modules 复用
`TypeFlowIncrementalSession`；Cy HIR adapter 会过滤 entry module 中
`_imported_dependency` synthetic function aliases，并把这类 call 解析为
`origin_module.source_name`，避免旧 entry alias 遮蔽已更新的 imported module
summary。聚焦 semantic-HIR 测试覆盖同一 session 中 imported module 从
`int64` 返回更新为 `str` 后，旧 importer HIR 重新分析得到新的 TypeFlow 返回类型。
Cy compiler-entry return gate 现在也会显式为同一组 semantic report modules
创建并传入 `TypeFlowIncrementalSession`，使 `compile_file(...,
typeflow_return_gate="audit|enforce|apply")` 的审计/执行路径与 report-mode
复用同一增量 summary 机制；bridge 聚焦测试用 mock session factory 验证
compiler-entry gate 确实建立该 session。
TypeFlow CFG/worklist 结果还会记录每个 TypeFlow `Return` 语句自己的
`return_site_values`，semantic-HIR report-mode 在比较 selected return
expression 时会按 HIR/TypeFlow return 语句顺序映射到对应 return site，
不再只能使用函数整体 joined return type；聚焦测试覆盖多 return 函数中
最后一个 return expression 当前为 declared variant、TypeFlow site 精化为
具体 `str` 的场景。

## 2. 完整性的定义

所谓“完整验证的算法”不表示覆盖未来所有语言扩展，而是满足以下标准：

1. 对当前 grammar 中所有可执行语句和表达式类别有明确 transfer rule。
2. 对所有会造成控制流分叉/合流的结构有 CFG 或等价结构化分析。
3. 算法必须是增量传播式：每个程序点保存输入/输出抽象环境，状态变化才驱动后继重算。
4. 对循环、递归、互递归、跨模块依赖有终止的固定点算法，不能依赖实际执行或枚举运行次数。
5. 对 `variant` 有 storage type、possible members、current member/tag certainty 三层模型。
6. 对 narrowing 有正向、负向、嵌套、失效规则。
7. 对无法静态确定的情况有可解释 marker，而不是静默变成 `Any`。
8. 对 every unresolved placeholder / unknown / top / inferred variant candidate 有 lowering 前验证。
9. 对每个规则有单元测试、组合测试或 golden fixture。
10. 对复杂嵌套控制流有 stress tests。
11. 对算法终止性有边界测试。

## 3. 当前实现快照与剩余差距

当前 `typeflow/` 已有：

- `TypeKey` / `TypeSet` / bounded-top lattice。
- `AbstractValue`、storage type、current type、const、origin、ref/local-ref/callable/object facts。
- 结构化 IR 与 CFG/worklist 增量传播。
- 分支、循环、`try/except/finally`、`match`、`for`、`break`/`continue`/`return`/`raise`。
- 函数/方法/lambda/local function summary、递归、互递归、泛型单态化上限。
- class/interface/field/method/dispatch、operator、sequence/iterator protocol。
- type-object reflection、soft interface class surface、hard Protocol
  type-object static dispatch、generic type-object construction、variant
  type-object calls、interface-target `isinstance`/`hasattr` report-mode coverage。
- Cy semantic-HIR synthetic call-unpack temporaries are restored to static
  `*args` facts in the adapter, so hidden `__cy_unpack_tmp_*` values are
  materialized once for report-mode inference.
- Report-mode Python corpus extraction now handles common tempfile/path-load
  integration tests (`open(path).write(source)` followed by `compile_file` or
  `load_semantic_hir`) and materializes same-temporary-directory companion
  files, including dotted submodule paths such as `utils/string_utils.cy`.
- Runtime callable fallback from Cy HIR generic-call nodes is adapted as
  `Invoke`, including callable values read from indexed containers.
- Captured semantic-HIR synthetic lambdas/local functions are analyzed through
  callable bindings with captured environments instead of as environment-free
  top-level report entries. Callable `Invoke` keeps positional, keyword, and
  `**kwargs` shapes, including no-argument indexed callable calls.
- Soft-interface method effect inference now substitutes associated annotations
  through both hard Protocol interfaces and `class`/`@interface` soft-interface
  surfaces, so vref/interface compatibility checks no longer fail with
  `unknown interface` before dispatch analysis.
- Cy HIR adapter restores constructor-written fields from direct
  `self.field = value` assignments, including generic constructor parameters,
  so class fields inferred by Cy semantic analysis are available to independent
  TypeFlow summaries even when `_field_types` metadata is absent.
- Constructor effect materialization now uses all applicable overloaded
  `__init__` candidates rather than only the first visible constructor; ordinary
  `NewObject` and placement-new initializer StopIteration split edges also apply
  constructor summaries/effects before routing to handler/break environments,
  and type-object callable invoke / name-bound call constructors reuse the same
  constructor effect materialization on normal and split-prefix paths, while
  placement target writes remain restricted to normal completion.
- Function, method, and constructor `raises StopIteration` CFG split checks now
  filter overloads through the same argument completion and annotation narrowing
  path used by normal calls, so inapplicable raising overloads do not introduce
  false handler/break edges when a non-raising candidate is statically selected.
- Interface/vref slot calls can fall back to the declared slot signature when
  the concrete implementation is partial, generic, overloaded, or represented
  as a trap/default slot. Slot substitution now preserves overloads, nested
  soft-interface generic bindings such as `list[T]`, inherited soft-interface
  associated defaults, and generic type-object static method calls such as
  `type[Tool[int64]].id`.
- Generic class constructors and methods substitute receiver type arguments,
  including semantic-HIR expanded default type arguments such as
  `Pair__int64_int64`, and storage-variant container index assignment checks
  declared storage rather than only the current element fact; dynamic
  list/dict index reads and direct `dict` membership fall back to declared
  storage when no static key/index fact is decisive; static nonnegative index
  assignment into preserved dynamic list tails, negative index assignment
  tail-safe prefix facts over preserved list prefixes, tail slice assignment
  into preserved dynamic list tails, static slice assignment inside preserved
  list prefixes, positive/negative-start slice assignment safe-prefix
  preservation from preserved-prefix interiors, dynamic `list.pop`,
  dynamic-index `list.pop` shortened-prefix facts over preserved list prefixes,
  `list.pop(-k)` tail-safe prefix facts, static nonnegative `list.pop` into
  those same tails, static `list.pop(index)` return values inside preserved list
  prefixes, empty-list dynamic `list.insert`, full-static dynamic-index
  `list.insert` length/position variants, preserved-prefix dynamic-index
  `list.insert` position variants, static nonnegative
  `list.insert` over preserved list prefixes, `list.insert(-k, ...)`
  tail-safe prefix facts over preserved list prefixes, prefix-preserving
  `list.remove` over those same dynamic tails, known-hit membership/`.contains(...)`
  over preserved list prefixes, known-first-hit `list.index(...)` over preserved
  list prefixes, bounded `list.index(...)` definite-missing diagnostics inside
  preserved list prefixes, `list(...)` constructor fresh prefix facts from preserved list
  prefixes and prefix iterators, static slice access and tail-reaching /
  negative-stop fresh prefix slice results inside preserved list prefixes,
  `iter(...)` / `enumerate(...)` / `zip(...)` over preserved list prefixes carry
  independent prefix iterator facts so `next(...)` and `list(...)` can read or
  copy known prefix items, `map(...)` over preserved prefix sources carries mapped
  prefix facts while keeping callback effects lazy until consumption, `filter(...)`
  over preserved prefix sources carries known kept prefix items, scans
  rejected-before-kept predicate batches, and materializes trailing rejected
  pending batches before entering unresolved tails without treating those tails
  as exhausted; `zip(...)` keeps those pending batches for prefix-lazy sources
  before a later complete shortest input stops, membership / `.contains(...)`
  scans known prefix and pending batches before falling into dynamic tails, and
  `all(...)` / `any(...)` do the same on non-short-circuit prefix-lazy reduction
  paths while keeping dynamic tail item effects detached from known prefix objects,
  full-consuming built-ins such as `list(...)`, `set(...)`,
  `sorted(...)`, and `sum(...)` plus consuming methods such as `str.join(...)`
  exhaust saved prefix-iterator source cursors after materializing any fresh result facts,
  and `str.join(...)` folds empty fixed-length dynamic sources to the static
  empty string while leaving non-empty dynamic strings conservative,
  exact-list `list.extend(...)` with a prefix source appends the known prefix and
  preserves the unresolved tail conservatively，array / tuple / `iter_len` 这类
  fixed-length dynamic source 在 `list(...)`、`sorted(...)` 和 `reversed(...)`
  中生成 exact list facts 并保留 unknown 元素常量，并让单 iterable
  `min(...)` / `max(...)` 按静态长度裁剪 unreachable `default` 或报告静态空输入，
  saved iterator source 仍由 consumption effect 写回 exhausted cursor；`set(...)` / `set.update(...)` /
  `set.union(...)` over prefix sources keep known-present prefix members while
  modeling the unresolved tail as maybe-present，fixed-length dynamic source
  也会生成 maybe-present entries，使 known members、disjoint difference/intersection
  facts 和 dynamic membership 风险可继续保留，saved static-length iterator source
  会在 `set.update(...)` / `set.intersection_update(...)` / `set.difference_update(...)` /
  `set.union(...)` / `set.difference(...)` / `set.intersection(...)` /
  `set.symmetric_difference(...)` / `set.symmetric_difference_update(...)` 后耗尽；
  `dict(...)` / `dict.update(...)`
  over fixed-length dynamic pair sources split `tuple[K, V]` storage into dynamic-key
  markers and value facts, saved static-length pair iterator updates also exhaust
  the source cursor, and over prefix pair sources keep known prefix keys present while treating unresolved
  tail writes as possible value overwrites, `dict.fromkeys(...)` over prefix key
  sources keeps known keys present while modeling unresolved tail keys dynamically,
  membership / `.contains(...)` can fold known prefix hits and saved
  membership / `.contains(...)` checks consume the scanned prefix without treating the unknown dynamic tail as statically
  exhausted, `all(...)` / `any(...)` can short-circuit on known prefix truthiness
  and fold empty fixed-length dynamic sources to static bool constants,
  `sum(...)` folds known prefix items before joining unresolved tail additions,
  uses fixed-length dynamic source length to prune empty-source starts or
  non-empty dynamic additions, exhausts saved static-length iterator sources,
  and `min(...)` / `max(...)` over non-empty prefix or fixed-length dynamic
  sources prune unreachable `default` returns while still joining unresolved tail candidates,
  while leaving unresolved tails conservative; mixed static-shortest `zip(...)` still collapses to exact static
  exhaustion when the complete shortest input is known, list search/remove checks,
  `dict.popitem`, `dict.remove`, and dict view item/value types now use
  declared storage on non-static paths; `dict.update` source dict / pair
  iterable key-value checks and set update/relation hashability checks also
  honor declared argument storage; `dict.fromkeys` preserves and validates key
  iterable declared storage; dynamic `for` binding, `str.join`, `iter`,
  `enumerate`, `zip`, `sorted`, `reversed`,
  `map`, `filter`, `all`, `any`, `sum`, `min`, and `max` derive dynamic
  item/result upper bounds from iterable declared storage, with higher-order
  callbacks rejected when they would only accept a narrowed subset of those
  possible elements, including structural generic callback parameters such as
  `callable[[list[T]], T]` / `def f(x: list[T])` when declared dynamic item
  storage may also produce non-list elements; `list.extend` and list slice assignment validate source
  iterable declared storage through the shared iterable assignability path;
  list slice assignment accepts fixed-length dynamic replacement iterables for
  static position facts and consumes non-literal replacement iterables so saved
  iterator cursors are written back exhausted;
  dynamic-key dict index assignment preserves static entries whose key type is
  disjoint from the dynamic key while appending a dynamic-key marker for possible
  same-key lookups; `dict.update(...)` dynamic source possible-overwrite paths
  use the same marker-preserving model so disjoint static entries remain precise;
  dynamic possible-match `dict.pop(...)` / `dict.remove(...)` delete effects
  also preserve disjoint static entries while marking same-key-type lookups
  conservative via a separate dynamic-remove marker, so membership of a possibly
  deleted existing key is unknown while absent same-key-type probes are not
  fabricated as present; `dict.items()` membership uses the same ordered
  trivalent state for static-key pairs, so dynamic removals do not create
  absent pairs and dynamic writes make overwritten pairs possible instead of
  definite; `dict.values()` membership also uses ordered trivalent value-state
  simulation so dynamic removals do not create removed values and dynamic writes
  degrade overwritten values instead of leaving them definite; dict and
  dict-view iteration/list construction fall back to declared
  dynamic storage when a dynamic-remove marker is present, avoiding exact view
  entries that would either enumerate a remove marker or treat a possibly
  deleted key as definite; `dict.update(...)` from a dynamic-remove-marked
  source preserves the target's previous value as a possible result when the
  source key may be absent, and exact remove markers keep possible writes
  limited to actual static source keys rather than inventing absent same-type
  keys; `dict.copy()` and `dict(source)` preserve the same dynamic-remove
  marker semantics so actual copied keys remain possible while absent same-type
  keys stay definitely absent; `dict.popitem()` after broad or exact
  dynamic-remove markers removes the last definitely popped key and preserves
  prior keys as maybe-absent when the preceding dynamic delete could have made
  the last key unavailable; dynamic-key `dict.get(...)` / `dict.pop(...)` /
  `dict.setdefault(...)` possible result values now filter static entries by the
  dynamic key type, static-key reads after a dynamic-key marker exclude
  unrelated static keys with the same primitive key type, and default values are
  not joined when key presence is still definite; direct dynamic
  `dict` index reads reuse the same key-aware filtering while still falling
  back to declared value storage when no static facts are available;
  list/dict/set copy,
  list/set/dict constructor results, and list/ilist slice results carry
  declared storage forward for later mutation checks.
- Dict key and set element hashability is checked at definition-level
  function/module/class/interface annotations, declared storage / check-mode,
  literal, constructor, subscript read/write/ref, membership / `contains`, and
  built-in method boundaries: runtime callable values are rejected, and class
  values require `__hash__(self) -> int64` plus
  `__eq__(self, other: cref[SameClass]) -> bool`.
- Condition refinement handles `not` inversion and soft-interface
  `isinstance` targets, and explicit callable storage check-mode can pin duck
  lambda/function parameters by solving the captured callable summary against
  the expected callable signature.
- Ref-like class method calls dispatch through the referenced object surface,
  and function-parameter matching supports parameter-local ref upcasts such as
  `ref[Derived]` to `ref[Base]` without weakening ordinary assignment or
  mutable-container invariance.
- Exception report-mode support includes built-in exception record fields
  (`message`, `type_id`, `payload`), `ExceptionRecord` parameters, semantic-HIR
  except-binding annotations such as `ref[UserError]`, raised-ref exception
  surface recovery, no-return `never` differential reporting, and operator
  overload calls with `cref` parameters on exception paths.
- module summary、import alias、type alias、cross-module function/class/interface visibility。
- module runtime metadata such as `__name__` is modeled as initialized string
  state for report-mode/top-level entry analysis.
- ref/cref/vref/uref、alias mutation、borrow/escape/consume、lowering-readiness lifetime validation。
- Cy semantic-HIR adapter 与 report-mode differential tooling。
- `tools/typeflow_gate.py` 将核心单测、真实源码 report/suggestion/enforcement
  gates、`test_optimization_cli.py` embedded corpus gate、以及
  `tests/integration` focused per-file corpus gates、目录级 stable chunks、all-return-site enforcement
  稳定块和 annotation-apply validation 候选块固化为可复用的接入前门禁入口，
  并提供 `smoke`、`smoke-plus`、`source`、`integration`、
  `integration-corpus`、`integration-enforce`、`integration-apply`、`ci` preset。
- `.github/workflows/typeflow.yml` 将 `smoke-plus` preset 接入 push/pull-request
  常规检查，并支持手动触发 `smoke`、`source`、`integration`、`integration-corpus`、
  `integration-enforce`、`integration-apply` 和完整 `ci` preset。

缺口：

以下缺口均属于后续 Cy 接入、compiler-layer 或未来语言 surface 扩展，不阻塞当前
独立 TypeFlow 算法模块作为研究用、可接入模块继续使用。

- 还需要根据运行时长和稳定性继续扩大常规 CI 默认 preset，并在已落地的第一批
  `integration-enforce` 接入点基础上逐步扩大 enforcement-mode 覆盖。
- 还需要继续区分并处理接入前 residual：TypeFlow policy difference、未来新增 HIR surface、以及迁移到生产入口时暴露出的 Cy semantic-HIR parity gap。
- `tests/integration` 目录级 embedded corpus 当前以 `--offset`/`--limit`
  stable chunks 完成验证；per-file worker timeout 已强化为
  terminate 后仍存活则 kill，但无 offset 的一次性全量汇总仍比 chunk gate
  更慢，接入前常规门禁仍建议使用 stable chunks。
- 还需要补齐未来 HIR expression forms、更多 Cy built-in/operator surface、allocator region effects、path-sensitive lifetime/region 关系。
- 高阶泛型约束求解、完整 vtable slot ABI、destructor/allocator lowering 仍属于后续 Cy 接入或 compiler-layer 工作。

## 4. 语法覆盖矩阵

### 4.1 顶层

| Cy 结构 | TypeFlow 支持方式 | 验证 |
| --- | --- | --- |
| `import` / `from import` | `ModuleGraph` 加载 imported summary | 跨模块 fixture |
| `def` | `FunctionSummary` | 函数/递归测试 |
| `class` | `ClassSummary`，字段/方法 surface | class fixture |
| `type alias` | `TypeResolver` normalize | alias/cyclic alias 测试 |
| module global var | `GlobalBindingFact`，初始化顺序 | global init tests |
| 顶层执行语句 | 合成 entry function block | top-level exec tests |

### 4.2 语句

| Cy 结构 | 必要规则 |
| --- | --- |
| `return` | 终止 normal flow，join return values |
| `break` / `continue` | 汇入 loop break/continue edges |
| `raise` | 终止 normal flow，进入 exception effect/edge |
| `pass` | no-op statement，保持当前 abstract environment / CFG block |
| `del` | ref/resource state 更新，后续使用检查 |
| `nonlocal` / `global` | binding resolution，不新建 local |
| `var_decl` | declaration/storage/check mode |
| assignment | lvalue resolution，strong/weak update |
| typed assignment | explicit storage check |
| expression statement | effect/call analysis |
| `if/elif/else` | condition split，正负 narrowing，fallthrough join |
| `match/case` | pattern partition，guard split，exhaustiveness |
| `while` | loop header fixpoint，break/continue join |
| `for` | iterable summary，loop target binding，fixpoint |
| `try/except/finally` | normal/exception/abrupt control join |
| nested function | closure capture summary |

### 4.3 表达式

| Cy 结构 | 必要规则 |
| --- | --- |
| literal | singleton type + optional constant |
| name | binding lookup + current narrowing |
| lambda | expected callable 或 lazy local function summary |
| call | call resolver + effects |
| generic call | type arg inference/validation |
| attr | field/method/member-wise dispatch |
| subscript/slice | container/ref/member summary |
| unary/binary/compare | operator resolver over TypeSet pairs |
| ternary | branch split + result join |
| bool `and/or/not` | short-circuit control flow |
| list/dict/set/tuple/array literal | expected-type propagation + element join |
| `ref/cref/vref/uref` | reference fact + alias/effect |
| `new` | allocation/ownership fact |
| `variant[...]` constructor | member selection + tag known |
| `isinstance` | type-set meet/subtract |
| `type(expr)` | static singleton or runtime type object fact |
| `hasattr` | interface/member filtering |
| `*args` / `**kwargs` | call resolver expansion |

## 5. 抽象域设计

### 5.1 类型身份

完整版本不能用裸字符串当最终类型身份。需要：

```python
TypeKey:
  kind: primitive | class | ref | cref | vref | list | dict | tuple | array | variant | union_constraint | callable | type_object | generic_param | associated_type | unknown | never
  args: tuple[TypeKey, ...]
  module: str | None
  name: str | None
```

要求：

- 可 hash。
- 可稳定排序。
- 能 round-trip 到 HIR type。
- 能区分 storage `variant` 和 static `union_constraint`。

第一阶段可以保留 string adapter，但完整算法必须迁移到 `TypeKey`。

### 5.2 TypeSet

```python
TypeSet:
  bottom
  finite frozenset[TypeKey]
  top(bound: TypeKey | None)
```

操作：

- `join`
- `meet`
- `subtract`
- `less_equal`
- `widen`
- `normalize`
- `materialize_storage(policy)`
- `as_constraint()`

Top 不能只有一个无意义 `Any`，应带 bound：

```text
Top(None)              # 完全未知
Top(interface Animal)  # 知道满足 Animal surface，但不知道具体 actual
Top(class Base)        # 知道是 Base 子类集合
```

### 5.3 AbstractValue

```python
AbstractValue:
  type_set: TypeSet
  storage_type: TypeKey | None
  current_type: TypeKey | None
  const: ConstFact
  variant: VariantFact | None
  callable: CallableFact | None
  object: ObjectFact | None
  ref: RefFact | None
  ownership: OwnershipFact
  certainty: Certainty
  origins: OriginSet
```

`certainty`：

- `exact`
- `finite_union_exact`
- `bounded_conservative`
- `unknown`

### 5.4 VariantFact

```python
VariantFact:
  storage_type: TypeKey  # variant[T...]
  all_members: tuple[TypeKey, ...]
  possible_indices: frozenset[int]
  tag_certainty: known | one_of | unknown
```

规则：

- `variant[int64, str](1)` => known index。
- branch join => one_of。
- `isinstance` true branch => subset，若一员则 known。
- assignment to same storage type => new known index。
- mutation through alias may reset to full storage set if target may be changed.

### 5.5 BindingFact

```python
BindingFact:
  binding_id
  name
  scope_id
  declared_type
  storage_type
  value
  initialized: definite | maybe | no
  mutable
  escaped
  version
  location_kind: local | global | field | element | temp | captured
```

`version` 用于 narrowing invalidation。

### 5.6 TypeEnv

```python
TypeEnv:
  reachable: bool
  bindings: dict[BindingId, BindingFact]
  field_facts: FieldStore              # all paths agree
  maybe_field_facts: FieldStore         # any path / loop body / summary effect may write
  heap_facts: HeapSummary
  path_conditions: tuple[PredicateFact, ...]
  effects: EffectSet
  pending_abrupt: AbruptControl
```

`join`：

- binding by binding。
- initialized 取交集语义：所有路径 definite 才 definite。
- type facts 取 join。
- `field_facts` 只保留所有路径都存在的确定字段事实；`maybe_field_facts` 取 union/join，
  用于 lowering-readiness、heap escape、函数 summary 的可能字段写入传播，不用于普通字段读取。
- path conditions 只保留公共事实，或清空。
- effects 取 union。

## 6. 控制流算法

### 6.1 CFG 优先

完整版本应引入 CFG，不再只做结构化递归。结构化递归可以作为 CFG 构建前的中间阶段，但最终需要统一处理：

- `break`
- `continue`
- `return`
- `raise`
- `try/finally` 覆盖控制流
- 嵌套 loop/try/match

```python
BasicBlock:
  id
  statements
  terminator

Edge:
  source
  target
  kind
  refinement
  effect
```

### 6.2 Worklist

Worklist 是增量推断的执行核心。它只重新分析受输入环境变化影响的 block，并把变化继续传播给后继；没有变化的 block 不应重复计算。

```text
initialize in[entry] = initial_env
initialize all other in/out = unreachable
worklist = [entry]

while worklist:
  block = pop()
  out_new = transfer_block(block, in[block])
  out_new = widen_if_loop_header(block, out_old, out_new)
  if out_new changed:
    out[block] = out_new
    for edge in successors(block):
      edge_env = transfer_edge(edge, out_new)
      in_new = join(in[edge.target], edge_env)
      if in_new changed:
        in[edge.target] = in_new
        push(edge.target)
```

### 6.3 嵌套分支

嵌套分支复杂度来自路径数量指数增长。不能枚举所有路径。策略：

- 每个 block 保存 joined env。
- edge refinement 只保存当前 guard 对应的局部事实。
- 合流时丢弃非公共 path conditions。
- 对同一 stable subject 的连续 `if/elif` 可保留 negative narrowing chain。

例：

```cy
if isinstance(x, A):
  ...
elif isinstance(x, B):
  ...
else:
  ...
```

分析：

```text
branch1 true: x = A
branch2 true: x = original - A meet B
else: x = original - A - B
```

### 6.4 循环

循环必须以 header 为固定点。
这里的 repeat 是分析迭代，不是运行时执行循环体；每轮只把当前抽象环境经过 condition/body/continue edge 转换一次，然后 join 回 header。

```text
header_in_0 = incoming
repeat:
  condition split header_in_n
  body_out = analyze body true edge
  continue_out = collect continue edges
  header_in_next = incoming join body_out join continue_out
  header_in_next = widen(header_in_n, header_in_next)
until stable
exit = false edge from stable header join break edges
```

对嵌套循环：

- 每个 loop 有自己的 break/continue target。
- 内层 break 不流向外层 break。
- `return` / `raise` 穿透所有 loop，除非被 `finally` 改写。

### 6.5 Widening

类型集合 widening：

```text
old <= new:
  if finite size <= max_members: new
  elif declared storage variant bound exists: declared bound
  elif common class/interface bound exists: Top(bound)
  else: Top(None)
```

对循环变量可以记录 growth origin：

```text
x widened at loop header L because possible members exceeded max 8:
  int64 from line ...
  str from line ...
  ...
```

## 7. 函数、递归与互递归

### 7.1 FunctionSummary

```python
FunctionSummary:
  key: FunctionKey
  call_shape: CallShape
  params: tuple[AbstractValue, ...]
  return_value: AbstractValue
  effects: EffectSet
  captured_env_shape: CaptureShape | None
  status: unseen | in_progress | solved | failed
  dependencies: set[SummaryKey]
```

`CallShape` 包括：

- explicit generic args。
- inferred generic args。
- receiver type。
- argument TypeSet tuple。
- callable boundary ABI。
- module id。

### 7.2 递归算法

单个递归：

```text
call f(args)
  summary in_progress -> return placeholder Ret[f,args]
after body analysis:
  solve Ret placeholders by summary return
  if changed, re-run dependents
```

互递归：

```text
build call dependency graph between summaries
find SCC
for each SCC:
  initialize returns = declared return or bottom
  repeat analyze all functions in SCC
  join returns/effects
  widen if needed
  until stable
```

### 7.3 返回类型策略

有显式返回类型：

- 每个 `return` 使用 check mode。
- summary return 是 declared return。
- fallthrough 必须可赋 `NoneType`，否则报错。

无显式返回类型：

- reachable returns join。
- reachable fallthrough 加 `NoneType`。
- 多类型返回形成 inferred return variant candidate。
- policy 决定允许、建议注解、或拒绝。

### 7.4 闭包与 lambda

闭包 summary key 需要 capture shape：

```text
CaptureShape:
  captured binding ids
  captured storage types
  captured versions or escaped markers
```

规则：

- 如果 lambda 有 expected callable type，按 check mode 分析。
- 如果没有 expected type，生成 lazy local function summary。
- 捕获变量如果后续 mutation，已生成 narrowing 失效。
- ref capture 默认 escaped，函数调用可能 weak update。

## 8. 跨模块算法

### 8.1 ModuleSummary

```python
ModuleSummary:
  module_name
  exports
  imports
  type_aliases
  class_summaries
  function_summaries
  global_summaries
  interface_surfaces
  sidecar_facts
```

跨模块不应直接复制整个 env。只消费 summary。

### 8.2 导入图

```text
build import graph
topologically analyze acyclic modules
for import cycles:
  form module SCC
  solve exported summaries by fixed point
```

### 8.3 Imported function

调用 imported function 时：

- 如果函数有完整 source/HIR，可按 summary call shape 专门化。
- 如果只有 ABI/sidecar，可使用 declared signature 和 effect summary。
- 如果 imported generic，需要跨模块 specialization key。

### 8.4 Imported globals

module global 是真实 storage：

- 读取 imported global 使用 global summary storage type。
- 写 imported global 需要 global/nonlocal 权限和 effect。
- global init order 需要 module init summary。

### 8.5 跨模块 variant/interface

跨模块构造 `type[Interface]()`、`vref[Interface](...)`、variant constructor witness 时：

- TypeFlow 只负责收集可能 actual type set 和 result storage bound。
- ABI sidecar/materialization 仍由后端处理。
- 如果 result variant 无法表达 imported actual，不自动扩展主模块 storage type；给出 diagnostic 或使用 erased/dynamic boundary。

## 9. 调用、重载、泛型

### 9.1 CallResolverPort

TypeFlow 不应重新实现所有 Cy 调用规则，而是通过 port 把算法核心和语言规则隔离：

```python
CallResolverPort.resolve(query) -> CallResolution
```

输入：

- callee value。
- arg abstract values。
- expected return context。
- receiver current type。
- policy。

输出：

- selected candidates。
- expected arg types。
- return abstract value。
- effects。
- specialization dependencies。
- diagnostics。

### 9.2 TypeSet 参数

对每个参数：

```text
actual TypeSet = {A, B}
expected param = P
```

处理方式：

- 若 expected 是 union constraint，检查每个 member 是否满足。
- 若 expected 是 storage variant，调用点可装箱。
- 若 expected 是 concrete type，必须所有 possible actual 都 assignable。
- 若无法所有成员通过，但 guard 可证明路径 singleton，则在对应路径成功。

### 9.3 重载选择

```text
for each candidate:
  check viability for all possible arg combinations

if exactly one candidate viable:
  select
elif multiple viable with identical observable result:
  allow as indistinguishable
else:
  ambiguous
```

为了避免笛卡尔爆炸：

- 对参数 TypeSet 做 compatibility summary。
- 如果组合数量超过阈值，要求 narrowing 或显式 dispatch。

### 9.4 泛型

泛型推断分两层：

- 类型参数求解：约束式。
- 函数体分析：summary/fixpoint。

```text
collect mapping T -> TypeSet/TypeKey
check constraints
if mapping singleton/concrete:
  instantiate concrete summary
if mapping finite but multiple:
  either specialize per member or require explicit variant/dynamic boundary
```

泛型参数中的 `A | B` 是 static constraint，不是 storage variant。

## 10. Class、字段、方法与 interface

### 10.1 ClassSummary

```python
ClassSummary:
  name
  module
  bases
  fields: dict[name, FieldSummary]
  methods: dict[name, OverloadSet]
  interface_slots
  associated_types
  type_params
```

### 10.2 字段

字段是 storage：

- 有声明：按声明检查。
- 无声明：只允许在 `__init__` 引入，策略决定是否推断。
- 不建议从普通方法的分支赋值隐式扩展字段 storage variant。

### 10.3 variant member 方法调用

```cy
v: variant[A, B]
v.m()
```

规则：

1. 若 tag known，则按具体 member 调用。
2. 若 tag one_of：
   - 每个 member 都有兼容方法，则 member-wise dispatch，return join。
   - 任一 member 缺失或签名不兼容，报错并建议 narrowing 或 vref/interface。
3. 若 method 有 mutation effect，则写回 active member storage fact。

### 10.4 interface/vref

- `vref[T]` 是 dynamic boundary，TypeFlow 不能假设 actual concrete type，除非 `type()` / `isinstance` 能证明。
- `type[Interface]` static witness 调用返回可能 actual set，必须受 result storage bound 限制。
- associated type binding 必须 closed 后才能进入 runtime boundary。

## 11. ref、alias 与 mutation

### 11.1 Strong update 与 weak update

Strong update：

- local non-escaped binding。
- 当前路径唯一可写位置。

Weak update：

- escaped local。
- global。
- field。
- container element。
- ref/vref 传入未知函数。

Weak update 规则：

```text
new_value = old_value join assigned_value
version++
invalidate narrowing depending on old version
```

### 11.2 Narrowing invalidation

每个 narrowing fact 记录：

```python
NarrowingDependency(binding_id, version)
```

以下事件失效：

- 对同一 binding 赋值。
- 通过 ref 参数调用可能修改。
- 对对象字段写入。
- 容器元素写入。
- 调用未知 effect 函数。
- 捕获变量被 escaping closure 修改。

### 11.3 cref/ref/vref

- `cref[T]` 可保留更强 read-only fact。
- `ref[T]` 允许 mutation，调用边界要记录 write effect。
- `vref[T]` 只保留 interface surface 和 nullable fact。
- `uref` 基本是 unknown reference boundary。

## 12. match 与 pattern narrowing

### 12.1 Pattern kinds

需要覆盖 grammar：

- wildcard。
- tuple pattern。
- class pattern。
- type pattern。
- `as` binding。
- guard `if expr`。

### 12.2 算法

```text
subject_set = infer(subject)
remaining = subject_set
for case:
  matched = pattern_meet(remaining, pattern)
  case_env = bind pattern variables
  if guard:
    true_env, false_env = refine guard
    case_out = analyze body true_env
    remaining = remaining updated with false_env residual
  else:
    case_out = analyze body case_env
    remaining -= matched
join case_outs
if remaining not empty and no default:
  non-exhaustive diagnostic
```

### 12.3 Exhaustiveness

对 finite variant/enum-like set 可做 exhaustiveness。对 class/interface open world 默认不能证明 exhaustive，除非 sealed/closed surface。

## 13. try/except/finally

### 13.1 控制流

`try` 不是普通分支：

- try normal edge。
- try raise edge 到匹配 except。
- except normal edge。
- finally edge 总是执行。
- finally 可覆盖 pending return/break/continue/raise。

### 13.2 EffectSet

```python
EffectSet:
  raises: TypeSet
  returns: AbstractValue
  breaks: targets
  continues: targets
  mutates: set[Location]
  allocates
  drops
```

`raise`：

- 当前 normal env 变 unreachable。
- raised value 加入 exception effect。

`except E as e`：

- meet raised set with E。
- bind `e` 为 exception binding type。
- unmatched raise set 继续传播。

`finally`：

- 对所有 outgoing abrupt states 应用 finally body transfer。
- 如果 finally 产生新的 abrupt control，覆盖旧 control。

## 14. Policy 层

完整算法必须有 policy，不要把语言选择写死。

```python
TypeFlowPolicy:
  implicit_local_variant: allow | suggest | reject
  implicit_return_variant: allow | suggest | reject
  implicit_field_variant: allow | suggest | reject
  implicit_global_variant: allow | suggest | reject
  max_variant_members: int
  max_union_combinations: int
  unknown_external_calls: strict | allow
  allow_top_at_boundary: bool
```

`unknown_external_calls=allow` 表示允许未知外部调用边界继续分析：
调用返回值标记为 unknown/top；调用发生的 statement-context 边界会对
positional/keyword 实参按保守 escape 处理，命名 ref-like 实参也会标记为
可能逃逸，清除依赖非逃逸对象身份的字段精度。

当前 Cy adapter 初始建议：

```text
local variant: suggest/reject according to current grammar
return variant: require explicit unless existing language changes
field/global variant: reject
```

研究模式：

```text
local variant: allow
return variant: allow
field/global variant: suggest
```

## 15. Diagnostics

每个类型事实必须带 origin。

```python
Origin:
  file
  line
  column
  node_id
  reason
  path_summary
```

典型错误：

- 分支合流推断出 variant，但 policy 要求显式 annotation。
- variant receiver 调用时某些成员缺方法。
- operator 对某些 type pair 无效。
- loop widening 变成 top。
- recursive return 不收敛。
- cross-module summary 缺失。
- narrowing 因 mutation 失效。

诊断必须输出“为什么”：

```text
x possible types:
  int64 from if branch at ...
  str from else branch at ...
Use `x: variant[int64, str]` before the branch, or narrow before use.
```

## 16. 验证计划

### 16.1 单元测试

按模块测试：

- `TypeKey`
- `TypeSet`
- `VariantFact`
- `AbstractValue.join`
- `TypeEnv.join`
- narrowing meet/subtract
- policy materialization
- call resolver query/result

### 16.2 语句级 golden tests

每个 grammar statement 至少一组：

- var decl。
- assign。
- if/elif/else。
- nested if。
- while。
- nested while。
- for。
- match。
- try/except/finally。
- return。
- raise。
- break/continue。
- nested function。

### 16.3 复杂控制流 stress tests

必须覆盖：

- if inside while。
- while inside if。
- match inside loop。
- try/finally inside loop。
- break/continue through nested try/finally。
- chained elif negative narrowing。
- repeated mutation invalidating narrowing。

### 16.4 递归 tests

- direct recursive return singleton。
- direct recursive return variant。
- mutual recursion。
- recursion with explicit return annotation。
- recursion that fails to converge and widens。
- recursive generic function。

### 16.5 跨模块 tests

- simple imported function summary。
- imported generic function specialization。
- imported class method call。
- imported global read。
- import cycle with mutually recursive functions。
- sidecar-only external summary。
- imported interface/vref witness bound。

### 16.6 Differential tests

当 HIR adapter 可用后：

- 对现有 Cy tests 运行当前 `TypeInferrer` 和 TypeFlow。
- 比较 expression resolved type。
- 对差异分类：
  - TypeFlow 更精确。
  - 当前实现更精确。
  - 语义策略不同。
  - bug。

### 16.7 Property tests

无需一开始引入外部库，可先写生成器：

- 随机生成嵌套 if/while 的小程序。
- 限制类型集合为 `int64`、`str`、`bool`、`NoneType`。
- 用解释器跑所有小输入枚举，收集真实 runtime type set。
- 检查 runtime type set 是 TypeFlow type set 的子集。

这能验证 soundness。

### 16.8 Termination tests

- loop type set 单调增长到阈值。
- recursive summary 单调增长。
- import cycle summary fixed point。
- generic specialization 数量阈值。
- nested branch exponential path 不爆炸。

## 17. 实现阶段

### Phase 0：修正原型方向

目标：

- 保持 `typeflow/` 独立。
- 写 README 或计划文档。
- 明确当前原型只覆盖最小子集。

完成标准：

- `python -m unittest tests.unit.test_typeflow` 通过。
- `cyc/` 下没有 typeflow 代码。

当前状态：已完成。`typeflow/` 为独立目录，核心单测已扩展到完整三件套。

### Phase 1：抽象域升级

实现：

- `TypeKey`
- `TypeSet` with bounded top
- `Policy`
- `Diagnostic`
- `Origin`
- 完整 `VariantFact`

测试：

- lattice algebra tests。
- variant tag tests。
- policy materialization tests。

当前状态：已完成主干。`TypeKey`、bounded `TypeSet.top(bound)`、variant storage/current tag、policy 和 origin/diagnostic 已在单测与 fixture 中覆盖。

### Phase 2：完整结构化控制流

实现：

- `elif`
- `break/continue`
- `for`
- `match`
- `try/except/finally`

当前状态：已完成主干。CFG/worklist、循环不动点、异常边、`finally` abrupt-flow、`match`、静态分支剪枝、嵌套控制流 stress/property-style coverage 已落地；summary-backed 嵌套独立分支 stress 也覆盖
nested branch exponential path 不爆炸。
- bool short-circuit
- ternary

先不必构建真实 CFG，但内部结果必须能表达 abrupt control。

测试：

- 语句级 golden tests。
- nested control flow tests。

### Phase 3：CFG 和 worklist

实现：

- CFG builder。
- block transfer。
- edge refinement。
- loop header widening。
- abrupt edges。

测试：

- CFG snapshot tests。
- public `analyze(...)` CFG-backed entry 与 `analyze_cfg(...)` 对小程序结果一致。

当前状态：已完成主干。独立 CFG builder、block transfer、edge
refinement、loop header 固定点/widening、abrupt edges 已覆盖在核心单测和
fixture 中。

### Phase 4：函数 summary 与递归

实现：

- `FunctionSummary`
- call shape。
- recursive placeholder。
- SCC solver。
- lambda/closure capture shape。

测试：

- direct recursion。
- mutual recursion。
- recursive variant returns。
- closure capture mutation。

当前状态：已完成主干。函数 summary、递归 placeholder、直接/互递归固定点、
lambda/local-function capture 和调用点 materialization 已覆盖；更高阶的泛型
constraint solving 仍属于后续精化。跨模块返回的 lambda/local function 会保留
定义时模块上下文，因此 callable 被导入方调用时仍按定义模块解析参数/返回
type alias；模块 namespace 取出的函数值也会注册到 callable summary 通道，
因此通过 `Invoke` 调用时不会退化为仅按签名返回，而会应用函数体 summary
和参数写入 effects，并使用声明模块的初始化全局环境。可见函数体中的
`param[index] = value`、`param.field[index] = value`、`param[index].field_path = value`
和 `param.field[index].field_path = value` 会自动抽取为 definite/maybe
param-index / param-field-index / param-index-field / param-field-index-field
write summary；静态 index/key 在调用点精确写回，动态 index 参数在调用点静态可知时
精确写回对应槽位，未知时会把静态 container 候选位置 join 上写入类型。

### Phase 5：calls/classes/generics

实现：

- `CallResolverPort`。
- basic overload resolver。
- operator resolver。
- generic mapping solver。
- class field/method summary。
- variant member-wise method dispatch。

测试：

- overload ambiguity。
- generic inference conflict。
- class method on variant。
- field access on TypeSet。

当前状态：已完成主干。函数/方法调用、类字段/方法 summary、基础 overload、
operator overload、first-order generics、variant member-wise dispatch 已落地；
完整 Cy overload parity、高阶泛型约束和完整 built-in/operator surface 仍在
扩展范围内。

### Phase 6：module graph

实现：

- `ModuleSummary`：已实现只读摘要 API，可暴露 initialized module env、imports、globals、已求解 module-scoped function summaries。
- import graph：已实现独立模型中的显式 import、namespace alias、from-import alias、wildcard import 与歧义诊断。
- module SCC：已支持 summary-only 跨模块递归固定点；涉及 global initializer 执行的 import cycle 仍保守拒绝。
- exported function/class/global summaries：函数、class/interface/type alias/global 的独立模型可见性已覆盖；完整导出清单/ABI 物料化仍待 Cy 接入层实现。
- sidecar-only external summary stub：已支持 declared signature/effect stub、
  declared return-param / return-param-contained / return-param-index / return-param-index-param / return-param-index-param-field / return-param-index-field / return-param-field / return-param-field-path / return-param-field-index / return-param-field-index-param / return-param-field-index-param-field / return-param-field-index-field / return-param-contained-field / return-deref / param-field-write / definite/maybe param-index-write / definite/maybe param-field-index-write / definite/maybe param-index-field-write / definite/maybe param-field-index-field-write / definite/maybe contained-field-write / definite/maybe param-delete / definite/maybe param-field-delete / definite/maybe param-index-delete / definite/maybe param-field-index-delete / definite/maybe param-index-field-delete / definite/maybe param-field-index-field-delete / recursive return-field-write / definite/maybe global-write summary metadata；
  fixture 和 Cy HIR adapter 的 sidecar metadata 对 effect 参数集合、return-summary
  参数、动态 index/key 参数、以及 param-field/index/field-index/index-field/field-index-field/contained-field write facts
  均接受数字参数下标或参数名；静态 return-summary field/index getter facts、
  dynamic index-param return-summary getter facts（使用 `param:` 前缀）和
  static/dynamic-param child-delete facts 也支持
  `box.field`、`box[index]`、`box.field[index]`、`box[index].field` 和
  `box.field[index].field` 这类紧凑字符串/映射 key shorthand，例如
  `box.items[param:index]` 和 `box.items[param:index].value`，且等价 dict/list
  item sidecar 形式的 `index: "param:index"` 也会归一到同一动态 index marker；
  compact key 中的整数字面量（如 `items[1]`）会归一为静态整数槽位，而不是字符串 key；
  param-index write facts 也支持 `items[param:index]` / `index: "param:index"`，
  调用点 index 静态可知时精确写回 caller
  slot，未知时会把静态 container 候选位置 join 上写入类型；declared
  param-field-index / param-index-field / param-field-index-field write facts
  同样支持 `param:` 动态 index marker 和 compact key（如
  `box.items[param:index]`、`items[param:index].inner.value`、
  `box.items[param:index].inner.value`），并复用可见函数体 summary 的调用点
  静态槽位写回和未知 index 候选 join 语义；动态
  child-delete index 参数在调用点静态可知时精确删除 caller slot，未知时会把静态
  container 候选子值标记为 maybe-deleted 以供 lowering-readiness 检查；
  generic external summary specialization 会同步保留 return-param / dynamic-index
  getter sidecar metadata，并替换 param-field write、definite/maybe
  param-index/param-field-index/param-index-field/param-field-index-field write、
  definite/maybe contained-field write、definite/maybe param child-delete facts、recursive
  return-field graph 和 definite/maybe global-write annotations；跨模块泛型
  specialization 的参数 alias 解析使用 callee 声明模块，而不是调用模块；
  fixture 和 Cy HIR adapter 也可消费 external/generic summary 的 `generic_bindings`
  sidecar metadata，并在函数基础环境中物料化已解析类型参数；
  Cy HIR adapter 可消费函数节点上的 TypeFlow effect sidecar metadata
  （dict / EffectSet / 属性对象）、return-param / return-param-contained / return-param-index / return-param-index-param / return-param-index-param-field / return-param-index-field / return-param-field / return-param-field-path / return-param-field-index / return-param-field-index-param / return-param-field-index-param-field / return-param-field-index-field / return-param-contained-field / return summary metadata 和 definite/maybe
  param-field write / definite/maybe param-index/param-field-index/param-index-field/param-field-index-field write / definite/maybe contained-field write / definite/maybe param child-delete facts / recursive returned-object field graph / definite/maybe global-write metadata；独立模块已定义并验证可接入的 sidecar/adapter 契约，真实 Cy module-loader 格式连接保留给后续集成层，不混入当前 TypeFlow 算法模块。

测试：

- import cycle。
- cross-module recursive calls。
- imported generic specialization。
- imported interface bound。

### Phase 7：Cy HIR adapter

实现：

- HIR node -> TypeFlow model/CFG。
- HIR Type -> TypeKey。
- TypeFlow result -> optional HIR annotations。
- current `_resolve_type` / `_check_assignable` bridge。

测试：

- read-only analysis on existing Cy integration tests。
- no mutation to HIR in report mode。

当前状态：部分完成且已可作为 report-mode gate 使用。核心 HIR 表达式、语句、
函数、类、协议、import、module global、semantic sidecar metadata（包括
external summary declared effects / return summary facts / param-field/index write facts / recursive returned-object field facts / definite/maybe global-write facts）和多批
integration corpus 已覆盖；TypeFlow result 到 HIR annotation 的独立
suggestion/apply helper 已实现，可在不默认 mutation 的前提下审计
`resolved_type` 写回候选；selected enforcement decision/plan 入口已实现，
能把 selected return `resolved_type` 节点作为 TypeFlow-authoritative
门禁审计，并且 apply helper 只会写入 `pending_write` / TypeFlow-more-precise
决策，`accepted`、`current_more_precise`、`manual_review` 和 `blocked`
均保持不 mutation。`typeflow/cy_bridge.py` 进一步提供默认关闭的
Cy compiler-entry return gate，`cyc.compiler.compile_file(...,
typeflow_return_gate="off|audit|enforce|apply")` 和 `python -m cyc.main
run|ir|build --typeflow-return-gate off|audit|enforce|apply ...` 可在不替换现有
`TypeInferrer` 的情况下对 selected semantic-HIR return annotations 做审计或
强制门禁；未显式传参时也可通过 `CY_TYPEFLOW_RETURN_GATE=off|audit|enforce|apply`
统一设置进程级 opt-in 默认值，显式 `off` 仍会覆盖环境变量；CLI 路径会把该 gate 继续传给显式 `--dependency-source` 和
`--dependency-source-imports` 发现的依赖源码编译；`cyc.support.compile_to_exe(...)`
也可在内部编译 main IR 时透传同一 `typeflow_return_gate`。
`apply` 模式还会在 semantic HIR `NameResolver` 之后、当前 `TypeInferrer`
之前运行受限的 TypeFlow return bootstrap：仅当函数缺少显式 `return_type`
且 TypeFlow 能推出可转换的具体返回 storage type 时，才把
`HirFunction.return_type` 写入 HIR，再交回现有 TypeInferrer、canonicalize、
MIR lowering 和后置 return gate 验证。这使多分支返回不同具体类型的未标注
函数可在显式 apply 模式下先被推断为 `variant[...]`，并且 import 递归加载会
沿用同一 opt-in 行为；该 bootstrap 还覆盖未标注函数调用另一个未标注函数的
返回传播、类方法缺失 return annotation 的推断，以及直接递归/互递归函数在
summary 固定点下的 missing return 推断；HIR loader 会在 bootstrap 前给
入口模块建立包含 transitive imported modules 的 TypeFlow report-module set，
因此 from-import 和 namespace import 调用 imported missing-return 函数时，
入口函数也能在 TypeFlow bootstrap 阶段直接推断返回类型。直接
`load_semantic_hir(..., typeflow_return_bootstrap=True)` 仍可宽松记录 failed
decision 供调试；`compile_file(..., typeflow_return_gate="apply")` 则启用严格
bootstrap，若 TypeFlow bootstrap 产生 failed decision 会在进入当前
TypeInferrer 前失败，避免显式 apply 路径被旧推断结果掩盖。默认、`audit` 和
`enforce` 模式不启用该 pre-inference mutation。
同一 bootstrap 现在还会对函数体内已有 initializer、无显式 annotation
的 local variable 做受限 storage 推断；扫描路径包括嵌套
`if`/`elif`/`else`、loop、match 和 try block 中的局部声明，并已固化为
编译级 apply 回归的稳定接入面。当 TypeFlow 固定点结果给出有限
`variant[...]` storage 时，`apply` 模式会先写入
`HirVarDecl.type_annotation`，再交给当前 TypeInferrer 完成 variant boxing
和既有检查。这覆盖 `x = 1; if flag: x = "done"`、`while` body、`for`
body、`match` case body、`match` 跨 case 首次声明后的 joined read、以及带可见
`raise` 边的 `try/except` body 中的局部重赋值，也覆盖 `try` 中先出现可见
raise edge、后声明 local、再由 `except` 分支写入同名 local 的 joined storage
场景；local variant bootstrap 独立于 return bootstrap 运行，因此显式 `-> None`
或 bare-return/no-value-return 函数也能获得局部 storage annotation。
当可见 raise edge 出现在 try body 的 joined local 声明之前时，`try` 的 joined
local predecl 会被 HIR flow 和 MIR lowering 消费，避免 TypeFlow apply 写入后在
异常 lowering 阶段缺少 joined local address；没有可见 raise 的 `try/except`
不会为不可达 handler 强行预声明 storage，这一策略差异已有回归测试证明：
TypeFlow 只写入普通 `int64` 返回 bootstrap，不写 local variant，显式 apply
仍保持旧 TypeInferrer 的分支检查失败。该场景的生产接入策略仍需语言层决定：
是迁移旧检查到 TypeFlow 的异常可达性模型，还是在 Cy 语义中把 handler
按更保守的 may-reach 规则纳入 storage 推断。
该桥接层还提供受限的 `cy_hir_type_from_typeflow_type(...)` 与
`apply_cy_typeflow_return_gate_writes(...)`，可把 `pending_write`
决策显式写回为真实 Cy HIR type node，并对 `unknown`/`never` 等不适合写回
的 TypeFlow 类型不生成写回候选；compiler/CLI `apply` 模式会在 MIR lowering 前
只应用 `pending_write`，并在写回后重新审计同一 semantic-HIR module set，
返回收敛后的 enforcement plan；若重新审计仍出现不可 apply 的 violation，
或 pending writes 超过固定迭代上限，则保守失败。遇到 analysis failure、
`current_more_precise`、`manual_review` 或 `blocked` 仍会失败。未来 HIR expression forms、richer runtime
sidecar metadata、更大范围默认编译 mutation 策略、以及用 TypeFlow 替换 Cy 当前
推断路径仍未完成。

### Phase 8：Differential and migration

实现：

- compare current TypeInferrer vs TypeFlow：已实现 `typeflow.differential` 与
  semantic-HIR report-mode CLI，可在不修改 HIR 的情况下比较 current
  `resolved_type` 和 TypeFlow return result。
- executable report gate：已支持目录/路径列表批量、per-file timeout、
  bug/failure 退出码、`--allow-load-failure` 白名单、以及
  `--python-test-corpus` 从 Python integration 测试文件或目录递归抽取正向
  嵌入 Cy 语料；该参数可重复，也可在单个 flag 后接多个路径，且只把
  可还原为 `.cy` 的 tempfile writes 纳入 path-load corpus，用于把当前
  Cy 语义加载器已知拒绝的样例、integration 正向语料、
  和 TypeFlow 推断缺口区分开；大批次可使用 `--summary-only` 输出总计、
  非 same entries 和 failure 摘要，避免 CI/人工门禁被完整 per-file JSON
  淹没；`--suggest-annotations` 可在 JSON/report summary 中输出
  TypeFlow-to-HIR `resolved_type` 写回建议和 action 计数，默认只审计不
  mutation；`--fail-on-annotation-suggestion` 可在存在非 `unchanged`
  写回建议时让门禁失败；`--enforce-annotations` 可输出 selected
  enforcement decisions，并在 TypeFlow-authoritative 审计下发现 pending
  write、manual review、current-more-precise 或 blocked 决策时失败；
  `--all-return-sites` 可把 report/suggestion/enforcement 从历史默认的 last-return
  selection 扩展为函数内所有 resolved return expressions；
  `--validate-annotation-apply` 可在内存 semantic HIR 上应用 pending writes
  并重新分析，最多迭代到固定点，验证 TypeFlow-more-precise 候选写回后是否
  收敛为 accepted。
- config gate：`tools/typeflow_gate.py` 固化当前文档中的核心单测、真实源码
  report/suggestion/enforcement gates、optimization CLI embedded corpus gate、
  focused per-file integration corpus gates 和 `tests/integration` stable
  chunk gates，支持 `--list`、`--dry-run`、
  `--json` 结构化 run report、gate 名称选择、category 选择、preset 选择和
  `--keep-going`。新增 `integration-enforce` preset 将 all-return-site 口径下
  已全 accepted 的 integration chunks 固化为第一批 selected
  TypeFlow-authoritative enforcement 接入点，覆盖 offsets `0`、`100`、
  `200`、`300`、`500`、`700`、`800` 和 `1200`；新增 `integration-apply` preset 覆盖
  offset `400`、`600`、`900`、`1000` 和 `1100`，它们在 all-return-site enforcement 口径下暴露
  pending-write 精化候选，但通过 in-memory annotation apply validation 证明
  写回后可收敛。新增 `integration-corpus` preset 固化
  `class_assign`、`container`、`cref`、`exception`、`heap_lifecycle`、
  `operator_overload`、`reflection`、`ref_uref`、`scope_semantics`、
  `sequence_iterator`、`string` 和 `vref` 等 focused per-file embedded corpus，
  并以 per-file timeout、diagnostics 和 lowering-readiness failure gate 口径通过：
  872 files / 1179 reports / 0 failures / 0 diagnostics / 0 lowering issues /
  1173 same / 6 TypeFlow-more-precise。`.github/workflows/typeflow.yml` 复用该 runner，在
  push/pull-request 上默认运行 `smoke-plus` preset，并支持手动 `smoke`、
  `source`、`integration`、`integration-corpus`、`integration-enforce`、`integration-apply` 和完整
  `ci` preset。
  `smoke-plus` 已作为比 `smoke` 更强的轻量接入前门禁通过实际运行，覆盖
  optimization CLI embedded corpus 以及 `integration-chunk-0`、
  `integration-chunk-100`、`integration-chunk-200`、`integration-chunk-300`
  `integration-chunk-400`、`integration-chunk-500`、`integration-chunk-600`
  `integration-chunk-700`、`integration-chunk-800`、`integration-chunk-900`、
  `integration-chunk-1000`、`integration-chunk-1100` 和 `integration-chunk-1200`。
  最近一次实际运行的完整 `ci` preset 覆盖 56 个 gate 且全部通过；其中
  unit-core 为 `2369` tests OK。
- progressively route selected inference tasks through TypeFlow：已开始。第一条
  真实消费路径是 `apply` 模式下的 missing function return type bootstrap，
  它在当前 `TypeInferrer` 之前用 TypeFlow 给无显式返回类型的函数补
  `HirFunction.return_type`，典型多分支返回会落为 `variant[...]`，随后仍由
  现有 Cy TypeInferrer 和 lowering 验证；同一路径也开始接管受限 local
  variant storage bootstrap，当前已用 `if`、`while`、`for`、`match`、
  `try/except` 和 no-value-return 函数固化默认失败、显式 apply 成功的
  回归测试。

测试：

- full existing source batches in report mode：`examples/`、真实 Cy source
  globs、以及 `tests/integration` 目录级嵌入正向语料 stable chunks 均已
  strict/report gate 验证；这些命令已由 `tools/typeflow_gate.py` 固化，
  并已有常规 CI smoke 入口和手动完整 CI 入口。
- selected semantics in enforcement mode：真实 source enforcement gates 已在
  all-return-site 口径下全 accepted（examples `83`、overload_model `41`、
  builtins `1`、web/examples `65`、root `.cy` `7`）；`integration-enforce`
  preset 也已在 all-return-site 口径下通过，offset `0`/`100`/`200`/
  `300`/`500`/`700`/`800`/`1200` 分别 accepted
  `139`/`121`/`139`/`213`/`166`/`180`/`203`/`158`，均为 0 violations；
  offset `200` 包含一个 TypeFlow `never` 精化事实，但当前 Cy HIR 不写回
  bottom type annotation，因此该 return-site 保持现有 annotation 并计为 accepted；
  offset `400`、`600`、`900`、`1000` 和 `1100` 分别暴露
  `6`/`1`/`4`/`2`/`1` 个
  pending_write，并已由 `integration-apply` preset 验证：应用后分别
  accepted `249`/`167`/`172`/`157`/`193`，after violations 均为 0。
- selected pre-inference routing：`apply` 模式已覆盖无显式 return annotation
  的多分支 variant 返回 bootstrap；默认编译仍保持旧失败行为，显式
  `typeflow_return_gate="apply"` 可在入口文件和 imported modules 上先写入
  TypeFlow 推断的 `HirFunction.return_type`，再通过现有 TypeInferrer 与
  MIR lowering；local variant bootstrap 已覆盖 explicit-return、
  missing-return、no-value-return、nested branch、`while` body、`for` body、
  `match` case body、`match` cross-case joined read 和 `try/except` body 场景。

当前状态：report-mode differential 主干已完成并可严格门禁多个 corpus；
selected enforcement-mode 的独立审计层已开始，并已固化第一批 integration
接入门禁；Cy compiler-entry 和 CLI 已有默认关闭的 `typeflow_return_gate`
/ `--typeflow-return-gate` 审计/强制/显式写回入口，并在 `audit`/`enforce`
模式下保持不修改 HIR，在 `apply` 模式下只写入 `pending_write`；该 gate
会在写回后重新审计并返回最终收敛 plan；该 gate
已覆盖入口文件、同次 semantic load 的 imported modules、显式 dependency
source 和 import discovery dependency source 的编译调用，并可通过
`cyc.support.compile_to_exe(...)` 的复用 helper 路径传递；也支持
`CY_TYPEFLOW_RETURN_GATE` 作为不改调用点的 opt-in 默认接入入口；compiler-entry gate
会启用 all-return-site report 覆盖，能对多 return 函数内每个 resolved
return expression 分别审计/强制/写回；默认编译写回和 `TypeInferrer`
全面替换仍未接入，但 `apply` 模式已经有 pre-TypeInferrer selected inference
routing：missing return type bootstrap 以及 local variant annotation
bootstrap（含嵌套 branch、`while`、`for`、`match` 和 `try/except` 控制流中的
initialized local declarations；无可见 raise 的异常可达性差异仍待收敛）。

## 18. 风险与决策点

### 18.1 隐式 variant 是否改变语言

这是最大语言决策。算法可以支持，但 Cy 当前规则拒绝普通分支自动 storage variant。建议：

- 研究模式允许。
- 生产 Cy 初期只给 diagnostic suggestion。
- 若未来接受新规则，再打开 materialization。

### 18.2 精度 vs 性能

高精度路径敏感会爆炸。策略：

- block-level join。
- limited path conditions。
- bounded TypeSet。
- union combination threshold。
- summary caching。

### 18.3 ref/alias soundness

必须保守。宁可失去 narrowing，也不能错误保留具体类型。

### 18.4 跨模块 world assumption

对于 source 可见模块可 closed-world 分析；对于 sidecar/external 只能按 declared/effect summary 保守。

## 19. 近期下一步

建议下一步进入接入前收敛阶段：

1. 根据 CI 运行时长逐步把默认 preset 从 `smoke` 扩展到更大的 source/integration
   子集，并继续把新增失败归类为 TypeFlow 缺口、policy difference、或
   Cy semantic-HIR loader 前置失败。
2. 补齐影响静态推断的未来 HIR expression forms 和 richer runtime sidecar
   metadata。
3. 在已落地的 `alloc` region identity、`dealloc` alias deletion、以及
   definite/maybe deleted region sets 基础上继续扩展更复杂的
   path-sensitive region/lifetime facts，避免接入后在 ref/closure 场景产生过多保守诊断。
4. 在现有 `--enforce-annotations`、`compile_file(...,
   typeflow_return_gate="audit|enforce|apply")` 和 CLI `--typeflow-return-gate`
   审计入口上继续扩大第一批 Cy 生产接入点，保持默认 HIR mutation 关闭，
   用 report-mode、compiler-entry return gate 和 enforcement decision
   对照结果控制风险。
5. 继续补 built-in/operator surface 和 higher-rank generic constraint solving，
   但把 ABI/vtable/destructor/allocator lowering 留在 compiler-layer。

完成这些后，TypeFlow 才适合从“独立可验证主干”进入“替换 Cy 当前推断路径”的阶段。
